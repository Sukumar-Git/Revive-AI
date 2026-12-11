"""Business logic: the 3 money-finding jobs.

1. After-sales -> remind customers when their product needs service
2. Lost sales  -> when a wanted item arrives, tell the customer who asked
3. Dead stock  -> items stuck too long get a clearance offer

Every job creates an "action": a ready-to-send message the owner approves.
"""
import hashlib
import hmac
import re
import secrets
import time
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

        # 4. Udhaar reminders, birthdays, festivals, win-back
        from . import extras
        made += extras.daily(c, shop_id)
    return made


def _fmt_day(d: str) -> str:
    x = date.fromisoformat(d)
    return f"{x.day} {x:%b %Y}"


def _detail(c, a: dict) -> str:
    """One plain line saying WHY this action exists (date, product, days)."""
    try:
        if a["kind"] == "service":
            r = c.execute("SELECT * FROM sales WHERE id=?", (a["ref_id"],)).fetchone()
            if r:
                due = date.fromisoformat(r["sold_on"]) + timedelta(days=r["service_days"])
                late = (today() - due).days
                when = "due today" if late == 0 else (f"{late} days overdue" if late > 0 else f"due in {-late} days")
                return (f"Bought {r['product']} on {_fmt_day(r['sold_on'])}. Needs service every "
                        f"{r['service_days']} days, so service is {when} ({_fmt_day(due.isoformat())}).")
        elif a["kind"] == "dead":
            r = c.execute("SELECT * FROM stock WHERE id=?", (a["ref_id"],)).fetchone()
            if r:
                age = (today() - date.fromisoformat(r["added_on"])).days
                return f"On your shelf since {_fmt_day(r['added_on'])} ({age} days). Stock arrived that day and has not sold."
        elif a["kind"] == "lost":
            r = c.execute("SELECT * FROM requests WHERE id=?", (a["ref_id"],)).fetchone()
            if r:
                return f"Asked for {r['item']} on {_fmt_day(r['asked_on'])}. You did not have it then. Now you do."
    except Exception:
        pass
    return ""


def pending_actions(shop_id: int, only_new: bool = False) -> list:
    q = "SELECT * FROM actions WHERE shop_id=? AND status='pending'"
    if only_new:
        q += " AND notified=0"
    with conn() as c:
        from . import extras
        rows = [dict(r) for r in c.execute(q + " ORDER BY id", (shop_id,))]
        replied = extras.replied_ids(c, shop_id)
        for a in rows:
            a["detail"] = _detail(c, a) or extras.detail(c, a)
            a["replied"] = a["id"] in replied
        return rows


def mark_notified(shop_id: int, ids: list):
    with conn() as c:
        c.executemany("UPDATE actions SET notified=1 WHERE shop_id=? AND id=?", [(shop_id, i) for i in ids])


def get_action(shop_id: int, action_id: int):
    with conn() as c:
        a = c.execute("SELECT * FROM actions WHERE id=? AND shop_id=?", (action_id, shop_id)).fetchone()
        return dict(a) if a else None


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
        if status == "won":
            from . import extras
            extras.on_won(c, dict(a))
        out = dict(a)
        out["status"] = status
        return out


# ---------- the owner's inputs ----------
def log_sale(shop_id, customer, product, phone="", amount=0, service_days=0, service_charge=0, days_ago=0,
             adjust_stock=True) -> str:
    amount, service_days, service_charge = int(amount or 0), int(service_days or 0), int(service_charge or 0)
    price_note = ""
    with conn() as c:
        for s in (c.execute("SELECT id,item,price FROM stock WHERE shop_id=? AND qty>0 ORDER BY added_on",
                            (shop_id,)).fetchall() if adjust_stock else []):
            if match(s["item"], product):
                c.execute("UPDATE stock SET qty=qty-1 WHERE id=?", (s["id"],))
                if amount and s["price"] and amount != s["price"]:
                    price_note = (f" Note: your stock price for {s['item']} is {rupees(s['price'])}, "
                                  f"you sold it for {rupees(amount)}.")
                amount = amount or s["price"]
                break
        if service_days and not service_charge:
            service_charge = config.SERVICE_CHARGE
        c.execute("""INSERT INTO sales(shop_id,customer,phone,product,amount,sold_on,service_days,service_charge)
                     VALUES(?,?,?,?,?,?,?,?)""",
                  (shop_id, customer, phone, product, amount, _day(days_ago), service_days, service_charge))
    msg = f"Saved: {product} sold to {customer}" + (f" for {rupees(amount)}" if amount else "") + "." + price_note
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


def add_stock_with_id(shop_id, item, qty, price, days_ago=0):
    """Returns (message, new stock row id)."""
    qty, price = int(qty or 0), int(price or 0)
    with conn() as c:
        row = c.execute("INSERT INTO stock(shop_id,item,qty,price,added_on) VALUES(?,?,?,?,?) RETURNING id",
                        (shop_id, item, qty, price, _day(days_ago))).fetchone()
        waiting = _lost_sale_actions(c, shop_id)
    msg = f"Stock added: {qty} x {item} at {rupees(price)}."
    if waiting:
        msg += f" {waiting} customer(s) were waiting for this - messages ready!"
    return msg, row["id"]


def add_stock(shop_id, item, qty, price, days_ago=0) -> str:
    return add_stock_with_id(shop_id, item, qty, price, days_ago)[0]


def delete_stock(shop_id, ids) -> int:
    n = 0
    with conn() as c:
        for i in ids:
            c.execute("DELETE FROM stock WHERE shop_id=? AND id=?", (shop_id, int(i)))
            n += 1
    return n


# ---------- edit / delete ----------
_TABLES = {"stock", "sales", "requests", "udhaar", "customers"}


def edit_stock(shop_id: int, row_id: int, qty: int, price: int) -> bool:
    with conn() as c:
        c.execute("UPDATE stock SET qty=?, price=? WHERE id=? AND shop_id=?", (max(0, int(qty)), max(0, int(price)), row_id, shop_id))
    return True


def delete_row(shop_id: int, table: str, row_id: int) -> bool:
    if table not in _TABLES:
        return False
    with conn() as c:
        c.execute(f"DELETE FROM {table} WHERE id=? AND shop_id=?", (row_id, shop_id))
    return True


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
            "owed": one("SELECT SUM(amount) FROM udhaar WHERE shop_id=? AND paid=0"),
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
    if s["owed"]:
        lines.append(f"💸 Udhaar to collect: {rupees(s['owed'])}")
    if s["top_asked"]:
        lines.append("🔥 Most asked items: " + ", ".join(f"{t['item']} ({t['n']})" for t in s["top_asked"]))
    return "\n".join(lines)


# ---------- weekly report ----------
def weekly_report(shop_id: int):
    """Sunday message: what Revive AI earned this week. None if the shop has no data yet."""
    since = (today() - timedelta(days=7)).isoformat()
    with conn() as c:
        one = lambda q, *a: c.execute(q, (shop_id, *a)).fetchone()[0] or 0
        revived = one("SELECT SUM(value) FROM actions WHERE shop_id=? AND status='won' AND done_on>=?", since)
        wins = one("SELECT COUNT(*) FROM actions WHERE shop_id=? AND status='won' AND done_on>=?", since)
        sales_n = one("SELECT COUNT(*) FROM sales WHERE shop_id=? AND sold_on>=?", since)
        sales_amt = one("SELECT SUM(amount) FROM sales WHERE shop_id=? AND sold_on>=?", since)
        asked = one("SELECT COUNT(*) FROM requests WHERE shop_id=? AND asked_on>=?", since)
        anything = one("SELECT COUNT(*) FROM sales WHERE shop_id=?") + one("SELECT COUNT(*) FROM stock WHERE shop_id=?") \
            + one("SELECT COUNT(*) FROM requests WHERE shop_id=?")
    if not anything:
        return None
    s = stats(shop_id)
    lines = ["📊 <b>Your week with Revive AI</b>", ""]
    if revived:
        lines.append(f"💰 Revive AI brought back <b>{rupees(revived)}</b> ({wins} wins)")
    else:
        lines.append("💰 No wins marked yet. Tap ✅ on a card when a customer buys!")
    lines += [f"🧾 Sales logged: {sales_n} ({rupees(sales_amt)})",
              f"🎯 New customer requests: {asked}",
              f"📋 Actions still waiting: {s['pending']}",
              f"📦 Dead stock items: {s['dead']}"]
    if s["top_asked"]:
        t = s["top_asked"][0]
        lines.append(f"🔥 Most asked item: {t['item']} ({t['n']}×). Consider stocking it!")
    return "\n".join(lines)


# ---------- website login with OTP (code arrives on Telegram, free) ----------
OTP_TTL, OTP_COOLDOWN, OTP_MAX_TRIES = 300, 30, 5


def _otp_hash(shop_id: int, code: str, salt: str) -> str:
    return hashlib.sha256(f"{shop_id}:{code}:{salt}".encode()).hexdigest()


def _valid_id(shop_id) -> bool:
    return isinstance(shop_id, int) and 0 < shop_id < 2 ** 62


def otp_create(shop_id: int):
    """Returns (code, None) or (None, 'no_shop' | 'wait')."""
    if not _valid_id(shop_id):
        return None, "no_shop"
    now = time.time()
    with conn() as c:
        shop = c.execute("SELECT token FROM shops WHERE id=?", (shop_id,)).fetchone()
        if not shop:
            return None, "no_shop"
        old = c.execute("SELECT sent_at FROM otps WHERE shop_id=?", (shop_id,)).fetchone()
        if old and now - old["sent_at"] < OTP_COOLDOWN:
            return None, "wait"
        code = f"{secrets.randbelow(1_000_000):06d}"
        c.execute("DELETE FROM otps WHERE shop_id=?", (shop_id,))
        c.execute("INSERT INTO otps(shop_id,code_hash,expires_at,tries,sent_at) VALUES(?,?,?,0,?)",
                  (shop_id, _otp_hash(shop_id, code, shop["token"]), now + OTP_TTL, now))
    return code, None


def otp_verify(shop_id: int, code: str):
    """Right code -> returns the shop's login token. Wrong/expired -> None."""
    if not _valid_id(shop_id):
        return None
    code = re.sub(r"\D", "", code or "")
    with conn() as c:
        shop = c.execute("SELECT token FROM shops WHERE id=?", (shop_id,)).fetchone()
        row = c.execute("SELECT * FROM otps WHERE shop_id=?", (shop_id,)).fetchone()
        if not shop or not row or row["expires_at"] < time.time() or row["tries"] >= OTP_MAX_TRIES:
            return None
        c.execute("UPDATE otps SET tries=tries+1 WHERE shop_id=?", (shop_id,))
        if hmac.compare_digest(row["code_hash"], _otp_hash(shop_id, code, shop["token"])):
            c.execute("DELETE FROM otps WHERE shop_id=?", (shop_id,))
            return shop["token"]
    return None


# ---------- dashboard widgets ----------
def due_soon(shop_id: int, days: int = 14) -> list:
    """Service visits coming up (not yet reminded), soonest first."""
    t = today()
    out = []
    for r in list_sales(shop_id):
        if r["service_days"] and not r["reminded"]:
            d = date.fromisoformat(r["due"])
            left = (d - t).days
            if left <= days:
                out.append({"customer": r["customer"], "product": r["product"], "in_days": left, "charge": r["service_charge"]})
    return sorted(out, key=lambda x: x["in_days"])[:6]


def stock_health(shop_id: int) -> dict:
    """How much shelf value is fresh / ageing / stuck."""
    fresh = aging = dead = 0
    for r in list_stock(shop_id):
        v = r["qty"] * r["price"]
        if r["qty"] <= 0:
            continue
        if r["age"] >= config.DEAD_DAYS:
            dead += v
        elif r["age"] >= config.DEAD_DAYS // 2:
            aging += v
        else:
            fresh += v
    return {"fresh": fresh, "aging": aging, "dead": dead}


# ---------- charts, feed, export ----------
def is_demo(shop_id: int) -> bool:
    return shop_id < 0


def weekly_revived(shop_id: int, weeks: int = 8) -> list:
    """Money revived per week, oldest first (for the bar chart)."""
    with conn() as c:
        rows = [(r["done_on"], r["value"]) for r in
                c.execute("SELECT done_on, value FROM actions WHERE shop_id=? AND status='won' AND done_on IS NOT NULL",
                          (shop_id,))]
    t = today()
    out = []
    for i in range(weeks):
        newest = 7 * (weeks - 1 - i)           # days ago, newest day of this week
        lo, hi = t - timedelta(days=newest + 6), t - timedelta(days=newest)
        total = sum(int(v or 0) for d, v in rows if lo <= date.fromisoformat(d) <= hi)
        out.append({"label": f"{lo.day} {lo:%b}", "value": total})
    return out


def kind_breakdown(shop_id: int) -> dict:
    out = {"service": 0, "lost": 0, "dead": 0}
    with conn() as c:
        for r in c.execute("SELECT kind, SUM(value) AS v FROM actions WHERE shop_id=? AND status='won' GROUP BY kind",
                           (shop_id,)):
            out[r["kind"]] = int(r["v"] or 0)
    return out


def _ago(day: str) -> str:
    n = (today() - date.fromisoformat(day)).days
    return "today" if n <= 0 else "yesterday" if n == 1 else f"{n} days ago"


def activity(shop_id: int, limit: int = 9) -> list:
    """A mixed feed of the latest things that happened in the shop."""
    ev = []
    with conn() as c:
        for r in c.execute("SELECT * FROM sales WHERE shop_id=? ORDER BY sold_on DESC, id DESC LIMIT 6", (shop_id,)):
            ev.append((r["sold_on"], "sale", f"Sold {r['product']} to {r['customer']}"))
        for r in c.execute("SELECT * FROM requests WHERE shop_id=? ORDER BY asked_on DESC, id DESC LIMIT 6", (shop_id,)):
            ev.append((r["asked_on"], "request", f"{r['customer']} asked for {r['item']}"))
        for r in c.execute("SELECT * FROM stock WHERE shop_id=? ORDER BY added_on DESC, id DESC LIMIT 5", (shop_id,)):
            ev.append((r["added_on"], "stock", f"{r['qty']} x {r['item']} added to stock"))
        for r in c.execute("SELECT * FROM actions WHERE shop_id=? AND status='won' AND done_on IS NOT NULL "
                           "ORDER BY done_on DESC, id DESC LIMIT 6", (shop_id,)):
            who = r["customer"] or "Clearance offer"
            ev.append((r["done_on"], "win", f"{who} brought in {rupees(r['value'])}"))
    ev.sort(key=lambda e: e[0], reverse=True)
    return [{"kind": k, "text": t, "when": _ago(d)} for d, k, t in ev[:limit]]


def export_rows(shop_id: int, what: str):
    """(header, rows) for a CSV download, or None."""
    with conn() as c:
        if what == "sales":
            q = "SELECT customer,phone,product,amount,sold_on,service_days FROM sales WHERE shop_id=? ORDER BY sold_on DESC"
            head = ["Customer", "Phone", "Product", "Amount", "Sold on", "Service every (days)"]
        elif what == "requests":
            q = "SELECT customer,phone,item,asked_on,status FROM requests WHERE shop_id=? ORDER BY id DESC"
            head = ["Customer", "Phone", "Item wanted", "Asked on", "Status"]
        elif what == "stock":
            q = "SELECT item,qty,price,added_on FROM stock WHERE shop_id=? ORDER BY added_on"
            head = ["Item", "Quantity", "Price", "Added on"]
        else:
            return None
        return head, [list(dict(r).values()) for r in c.execute(q, (shop_id,))]


def shift_dates(shop_id: int, days: int):
    """Demo only: move every date back, as if `days` days had passed."""
    spec = (("sales", "sold_on"), ("requests", "asked_on"), ("stock", "added_on"))
    with conn() as c:
        for table, col in spec:
            for r in c.execute(f"SELECT id, {col} AS d FROM {table} WHERE shop_id=?", (shop_id,)).fetchall():
                new = (date.fromisoformat(r["d"]) - timedelta(days=days)).isoformat()
                c.execute(f"UPDATE {table} SET {col}=? WHERE id=?", (new, r["id"]))


# ---------- demo data (lives in demo.py) ----------
DEMO_ID = -1


def seed_demo(kind: str = "electronics") -> str:
    from . import demo
    return demo.seed(kind)
