"""Business logic: the 3 money-finding jobs.

1. After-sales -> remind customers when their product needs service
2. Lost sales  -> when a wanted item arrives, tell the customer who asked
3. Dead stock  -> items stuck too long get a clearance offer

Every job creates an "action": a ready-to-send message the owner approves.
"""
import re
import secrets
from datetime import date, datetime, timedelta
from urllib.parse import quote
from zoneinfo import ZoneInfo

from . import config
from .db import conn

IST = ZoneInfo("Asia/Kolkata")


# ---------- small helpers ----------
def today() -> date:
    return datetime.now(IST).date()


def _day(days_ago: int = 0) -> str:
    return (today() - timedelta(days=days_ago)).isoformat()


FILLER = {"size", "the", "a", "an", "of", "for", "pcs", "pc", "piece", "pieces", "new", "one", "colour", "color"}


def _words(s: str) -> set:
    return {w for w in re.findall(r"[a-z0-9]+", (s or "").lower()) if w not in FILLER}


def match(a: str, b: str) -> bool:
    """Loose match: 'black jeans 40' == 'Black Jeans size 40'."""
    aw, bw = _words(a), _words(b)
    if not aw or not bw:
        return False
    small = min(aw, bw, key=len)
    need = len(small) if len(small) <= 2 else len(small) - 1  # allow 1 missing word
    return len(aw & bw) >= need


def clean_phone(p: str) -> str:
    d = re.sub(r"\D", "", p or "")
    return "91" + d if len(d) == 10 else d


def wa_link(phone: str, text: str) -> str:
    """Tap-to-send WhatsApp link (free, no WhatsApp API needed)."""
    p = clean_phone(phone)
    return f"https://wa.me/{p}?text={quote(text)}" if p else f"https://wa.me/?text={quote(text)}"


def rupees(n) -> str:
    return f"₹{int(n or 0):,}"


# ---------- shops ----------
def ensure_shop(shop_id: int, name: str = "My Shop") -> dict:
    with conn() as c:
        row = c.execute("SELECT * FROM shops WHERE id=?", (shop_id,)).fetchone()
        if row:
            return dict(row)
        token = secrets.token_urlsafe(16)
        c.execute("INSERT INTO shops VALUES(?,?,?,?)", (shop_id, name, token, _day()))
        return {"id": shop_id, "name": name, "token": token, "created_on": _day()}


def rename_shop(shop_id: int, name: str):
    with conn() as c:
        c.execute("UPDATE shops SET name=? WHERE id=?", (name.strip()[:60], shop_id))


def shop_by_token(token: str):
    if not token:
        return None
    with conn() as c:
        row = c.execute("SELECT * FROM shops WHERE token=?", (token,)).fetchone()
        return dict(row) if row else None


def all_shop_ids() -> list:
    with conn() as c:
        return [r["id"] for r in c.execute("SELECT id FROM shops WHERE id>0")]


# ---------- actions ----------
def _add_action(c, shop_id, kind, ref_id, customer, phone, message, value):
    c.execute("""INSERT INTO actions(shop_id,kind,ref_id,customer,phone,message,value,created_on)
                 VALUES(?,?,?,?,?,?,?,?)""",
              (shop_id, kind, ref_id, customer, phone, message, int(value or 0), _day()))


def _lost_sale_actions(c, shop_id) -> int:
    """Open requests whose item is now in stock -> message for that customer."""
    stock = c.execute("SELECT item, price FROM stock WHERE shop_id=? AND qty>0", (shop_id,)).fetchall()
    made = 0
    for r in c.execute("SELECT * FROM requests WHERE shop_id=? AND status='open'", (shop_id,)).fetchall():
        for s in stock:
            if match(r["item"], s["item"]):
                msg = (f"Hi {r['customer']}! Good news - the {s['item']} you asked for is now in stock "
                       f"at {rupees(s['price'])}. Shall we keep one aside for you?")
                _add_action(c, shop_id, "lost", r["id"], r["customer"], r["phone"], msg, s["price"])
                c.execute("UPDATE requests SET status='informed' WHERE id=?", (r["id"],))
                made += 1
                break
    return made


def run_check(shop_id: int) -> int:
    """The daily agent run. Returns how many new actions were created."""
    t = today()
    made = 0
    with conn() as c:
        # 1. After-sales
        for s in c.execute("""SELECT * FROM sales WHERE shop_id=? AND service_days>0 AND reminded=0""",
                           (shop_id,)).fetchall():
            due = date.fromisoformat(s["sold_on"]) + timedelta(days=s["service_days"])
            if due <= t:
                msg = (f"Hi {s['customer']}, it's time for the regular service of the {s['product']} "
                       f"you bought from us. Shall we book a visit this week?")
                _add_action(c, shop_id, "service", s["id"], s["customer"], s["phone"], msg, s["service_charge"])
                c.execute("UPDATE sales SET reminded=1 WHERE id=?", (s["id"],))
                made += 1

        # 2. Lost sales
        made += _lost_sale_actions(c, shop_id)

        # 3. Dead stock
        for s in c.execute("SELECT * FROM stock WHERE shop_id=? AND qty>0 AND flagged=0", (shop_id,)).fetchall():
            age = (t - date.fromisoformat(s["added_on"])).days
            if age >= config.DEAD_DAYS:
                offer = round(s["price"] * (100 - config.DEAD_DISCOUNT) / 100)
                msg = (f"Special offer! {s['item']} - now just {rupees(offer)} (was {rupees(s['price'])}). "
                       f"Only {s['qty']} left. Visit us today!")
                _add_action(c, shop_id, "dead", s["id"], "", "", msg, offer * s["qty"])
                c.execute("UPDATE stock SET flagged=1 WHERE id=?", (s["id"],))
                made += 1
    return made


def pending_actions(shop_id: int, only_new: bool = False) -> list:
    q = "SELECT * FROM actions WHERE shop_id=? AND status='pending'"
    if only_new:
        q += " AND notified=0"
    with conn() as c:
        return [dict(r) for r in c.execute(q + " ORDER BY id", (shop_id,))]


def mark_notified(shop_id: int, ids: list):
    with conn() as c:
        c.executemany("UPDATE actions SET notified=1 WHERE shop_id=? AND id=?", [(shop_id, i) for i in ids])


def set_action(shop_id: int, action_id: int, status: str):
    """status: 'won' (customer bought / stock cleared) or 'skipped'."""
    if status not in ("won", "skipped"):
        return None
    with conn() as c:
        a = c.execute("SELECT * FROM actions WHERE id=? AND shop_id=?", (action_id, shop_id)).fetchone()
        if not a or a["status"] != "pending":
            return dict(a) if a else None
        c.execute("UPDATE actions SET status=?, done_on=? WHERE id=?", (status, _day(), action_id))
        if a["kind"] == "dead" and status == "won":
            c.execute("UPDATE stock SET qty=0 WHERE id=?", (a["ref_id"],))
        out = dict(a)
        out["status"] = status
        return out


# ---------- the owner's inputs ----------
def log_sale(shop_id, customer, product, phone="", amount=0, service_days=0, service_charge=0, days_ago=0) -> str:
    amount, service_days, service_charge = int(amount or 0), int(service_days or 0), int(service_charge or 0)
    with conn() as c:
        for s in c.execute("SELECT id,item,price FROM stock WHERE shop_id=? AND qty>0 ORDER BY added_on",
                           (shop_id,)).fetchall():
            if match(s["item"], product):
                c.execute("UPDATE stock SET qty=qty-1 WHERE id=?", (s["id"],))
                amount = amount or s["price"]
                break
        if service_days and not service_charge:
            service_charge = config.SERVICE_CHARGE
        c.execute("""INSERT INTO sales(shop_id,customer,phone,product,amount,sold_on,service_days,service_charge)
                     VALUES(?,?,?,?,?,?,?,?)""",
                  (shop_id, customer, phone, product, amount, _day(days_ago), service_days, service_charge))
    msg = f"Saved: {product} sold to {customer}" + (f" for {rupees(amount)}" if amount else "") + "."
    if service_days:
        due = today() - timedelta(days=days_ago) + timedelta(days=service_days)
        msg += f" I'll remind them about service on {due:%d %b %Y}."
    return msg


def log_request(shop_id, customer, item, phone="", days_ago=0) -> str:
    with conn() as c:
        c.execute("INSERT INTO requests(shop_id,customer,phone,item,asked_on) VALUES(?,?,?,?,?)",
                  (shop_id, customer, phone, item, _day(days_ago)))
        ready = _lost_sale_actions(c, shop_id)
    if ready:
        return f"Noted {customer} wants '{item}'. It's already in stock - message ready to send!"
    return f"Noted: {customer} wants '{item}'. I'll tell them the moment it arrives."


def add_stock(shop_id, item, qty, price, days_ago=0) -> str:
    qty, price = int(qty or 0), int(price or 0)
    with conn() as c:
        c.execute("INSERT INTO stock(shop_id,item,qty,price,added_on) VALUES(?,?,?,?,?)",
                  (shop_id, item, qty, price, _day(days_ago)))
        waiting = _lost_sale_actions(c, shop_id)
    msg = f"Stock added: {qty} x {item} at {rupees(price)}."
    if waiting:
        msg += f" {waiting} customer(s) were waiting for this - messages ready!"
    return msg


# ---------- reports ----------
def stats(shop_id: int) -> dict:
    month_start = today().replace(day=1).isoformat()
    with conn() as c:
        one = lambda q, *a: c.execute(q, (shop_id, *a)).fetchone()[0] or 0
        return {
            "revived": one("SELECT SUM(value) FROM actions WHERE shop_id=? AND status='won'"),
            "won": one("SELECT COUNT(*) FROM actions WHERE shop_id=? AND status='won'"),
            "pending": one("SELECT COUNT(*) FROM actions WHERE shop_id=? AND status='pending'"),
            "waiting": one("SELECT COUNT(*) FROM requests WHERE shop_id=? AND status='open'"),
            "dead": one("SELECT COUNT(*) FROM stock WHERE shop_id=? AND qty>0 AND added_on<=?",
                        (today() - timedelta(days=config.DEAD_DAYS)).isoformat()),
            "month_sales": one("SELECT SUM(amount) FROM sales WHERE shop_id=? AND sold_on>=?", month_start),
            "top_asked": [dict(r) for r in c.execute(
                """SELECT LOWER(item) AS item, COUNT(*) AS n FROM requests WHERE shop_id=?
                   GROUP BY LOWER(item) ORDER BY n DESC LIMIT 5""", (shop_id,))],
        }


def list_stock(shop_id):
    t = today()
    with conn() as c:
        rows = [dict(r) for r in c.execute("SELECT * FROM stock WHERE shop_id=? ORDER BY added_on", (shop_id,))]
    for r in rows:
        r["age"] = (t - date.fromisoformat(r["added_on"])).days
        r["dead"] = r["qty"] > 0 and r["age"] >= config.DEAD_DAYS
    return rows


def list_requests(shop_id):
    with conn() as c:
        return [dict(r) for r in c.execute("SELECT * FROM requests WHERE shop_id=? ORDER BY id DESC", (shop_id,))]


def list_sales(shop_id):
    with conn() as c:
        rows = [dict(r) for r in c.execute("SELECT * FROM sales WHERE shop_id=? ORDER BY sold_on DESC, id DESC",
                                           (shop_id,))]
    for r in rows:
        r["due"] = ((date.fromisoformat(r["sold_on"]) + timedelta(days=r["service_days"])).isoformat()
                    if r["service_days"] else "")
    return rows


def summary_text(shop_id: int) -> str:
    s = stats(shop_id)
    lines = [f"💰 Money revived: {rupees(s['revived'])} ({s['won']} wins)",
             f"📋 Actions waiting: {s['pending']}",
             f"🎯 Customers waiting for items: {s['waiting']}",
             f"📦 Dead stock items: {s['dead']}",
             f"🧾 Sales this month: {rupees(s['month_sales'])}"]
    if s["top_asked"]:
        lines.append("🔥 Most asked items: " + ", ".join(f"{t['item']} ({t['n']})" for t in s["top_asked"]))
    return "\n".join(lines)


# ---------- demo data ----------
DEMO_ID = -1


def seed_demo() -> str:
    """Fresh demo shop for showing the website. Returns its login token."""
    with conn() as c:
        for t in ("sales", "requests", "stock", "actions"):
            c.execute(f"DELETE FROM {t} WHERE shop_id=?", (DEMO_ID,))
    shop = ensure_shop(DEMO_ID, "Sri Lakshmi Electronics & Fashion (Demo)")
    d = DEMO_ID
    add_stock(d, "Black Jeans size 40", 6, 1299, days_ago=3)
    add_stock(d, "Red Silk Kurti", 5, 899, days_ago=82)
    add_stock(d, "Bluetooth Speaker", 4, 1499, days_ago=70)
    add_stock(d, "Cotton Saree", 12, 1199, days_ago=10)
    add_stock(d, "Water Purifier RO", 3, 12999, days_ago=20)
    log_sale(d, "Ravi", "Water Purifier RO", "9876543210", amount=12999, service_days=90, service_charge=800, days_ago=96)
    log_sale(d, "Lakshmi", "Split AC 1.5 ton", "9876500011", amount=34000, service_days=180, service_charge=1200, days_ago=185)
    log_sale(d, "Kiran", "Inverter Battery", "9988776655", amount=14500, service_days=180, days_ago=40)
    log_sale(d, "Anil", "Cotton Saree", "9123400001", days_ago=2)
    log_request(d, "Sita", "black jeans 40", "9123456789", days_ago=6)
    log_request(d, "Manoj", "boAt earbuds", "9000011111", days_ago=4)
    log_request(d, "Priya", "boat earbuds", "9000022222", days_ago=1)
    log_request(d, "Divya", "kids school shoes size 3", "9000033333", days_ago=2)
    run_check(d)
    with conn() as c:  # a couple of past wins so the numbers look alive
        for kind, cust, val in (("service", "Suresh", 800), ("lost", "Ramesh", 1499), ("lost", "Geetha", 2299)):
            c.execute("""INSERT INTO actions(shop_id,kind,customer,message,value,status,notified,created_on,done_on)
                         VALUES(?,?,?,?,?,'won',1,?,?)""", (d, kind, cust, "(past win)", val, _day(9), _day(8)))
    return shop["token"]
