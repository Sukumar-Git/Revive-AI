"""Extra features: customers, birthdays, festivals, win-back, udhaar (credit), staff, plans, reports."""
from datetime import date, timedelta
from urllib.parse import quote

from . import config, core
from .db import conn

# fixed-date festivals (month, day, name). The owner gets a "share on WhatsApp status" card 3 days before.
FESTIVALS = [(1, 1, "New Year"), (1, 14, "Sankranti"), (1, 26, "Republic Day"),
             (8, 15, "Independence Day"), (10, 2, "Gandhi Jayanti"), (12, 25, "Christmas")]


# festivals that move every year (dates from the 2027 Government of India holiday list / panchang).
# Add future years in Render without changing code: FESTIVAL_DATES=2028-10-17 Diwali, 2028-03-27 Ugadi
DATED = [("2027-03-10", "Ramzan"), ("2027-03-22", "Holi"), ("2027-04-07", "Ugadi"),
         ("2027-09-04", "Vinayaka Chavithi"), ("2027-10-09", "Dussehra"), ("2027-10-29", "Diwali")]


def _festivals_for(year: int) -> list:
    out = []
    for m, d, name in FESTIVALS:
        out.append((date(year, m, d), name))
    extra = [x.strip() for x in config.FESTIVAL_DATES.split(",") if x.strip()]
    for item in DATED + [(e.split(" ", 1)[0], e.split(" ", 1)[1] if " " in e else "festival") for e in extra]:
        try:
            dd = date.fromisoformat(item[0])
        except ValueError:
            continue
        if dd.year == year:
            out.append((dd, item[1]))
    return out


def _shop_name(c, sid):
    r = c.execute("SELECT name FROM shops WHERE id=?", (sid,)).fetchone()
    return (r["name"] if r else "") or "our shop"


def _has_action(c, sid, kind, ref_id, within_days=None):
    rows = c.execute("SELECT created_on FROM actions WHERE shop_id=? AND kind=? AND ref_id=?",
                     (sid, kind, ref_id)).fetchall()
    if not rows:
        return False
    if within_days is None:
        return True
    cutoff = (core.today() - timedelta(days=within_days)).isoformat()
    return any(r["created_on"] >= cutoff for r in rows)


# ---------- customers ----------
def sync_customers(c, sid):
    """Make sure everyone who bought or asked for something has a customer row."""
    have = {((r["phone"] or "").strip() or r["name"].strip().lower()) for r in
            c.execute("SELECT name, phone FROM customers WHERE shop_id=?", (sid,))}
    seen = []
    for r in c.execute("SELECT customer, phone, MIN(sold_on) AS d FROM sales WHERE shop_id=? GROUP BY customer, phone", (sid,)):
        seen.append((r["customer"], r["phone"] or "", r["d"]))
    for r in c.execute("SELECT customer, phone, MIN(asked_on) AS d FROM requests WHERE shop_id=? GROUP BY customer, phone", (sid,)):
        seen.append((r["customer"], r["phone"] or "", r["d"]))
    new = []
    for name, phone, d in seen:
        name = (name or "").strip()
        if not name:
            continue
        key = phone.strip() or name.lower()
        if key in have:
            continue
        have.add(key)
        new.append((sid, name, phone.strip(), d))
    if new:
        c.executemany("INSERT INTO customers(shop_id,name,phone,created_on) VALUES(?,?,?,?)", new)


def note_customer(c, sid, name, phone, day):
    """Called when a sale/request is saved: add the person to the customer book if new."""
    name, phone = (name or "").strip(), (phone or "").strip()
    if not name:
        return
    if phone:
        hit = c.execute("SELECT 1 FROM customers WHERE shop_id=? AND phone=?", (sid, phone)).fetchone()
    else:
        hit = c.execute("SELECT 1 FROM customers WHERE shop_id=? AND LOWER(name)=? AND phone=''", (sid, name.lower())).fetchone()
    if not hit:
        c.execute("INSERT INTO customers(shop_id,name,phone,created_on) VALUES(?,?,?,?)", (sid, name, phone, day))


def customers(sid: int) -> list:
    """Customer book: who they are, what they spent, when they last came."""
    with conn() as c:
        rows = [dict(r) for r in c.execute("SELECT * FROM customers WHERE shop_id=? ORDER BY name", (sid,))]
        sales = c.execute("SELECT customer, phone, amount, sold_on FROM sales WHERE shop_id=?", (sid,)).fetchall()
    t = core.today()
    for r in rows:
        mine = [s for s in sales if (r["phone"] and s["phone"] == r["phone"]) or
                (not r["phone"] and (s["customer"] or "").strip().lower() == r["name"].lower())]
        r["visits"] = len(mine)
        r["spent"] = sum(int(s["amount"] or 0) for s in mine)
        r["last"] = max((s["sold_on"] for s in mine), default="")
        r["away"] = (t - date.fromisoformat(r["last"])).days if r["last"] else None
        r["bday_label"] = _bday_label(r["birthday"])
        r["bday_dm"] = r["birthday"][3:] + "-" + r["birthday"][:2] if r["birthday"] else ""
    return sorted(rows, key=lambda r: -r["spent"])


def _bday_label(b: str) -> str:
    try:
        m, d = (int(x) for x in b.split("-"))
        return f"{d} {date(2000, m, 1):%b}"
    except Exception:
        return ""


def set_birthday(sid: int, customer_id: int, value: str) -> bool:
    """value: 'YYYY-MM-DD', 'MM-DD' or 'DD-MM' (Telegram) - stored as MM-DD. Empty clears it."""
    v = (value or "").strip()
    mmdd = ""
    if v:
        parts = [p for p in v.replace("/", "-").replace(" ", "-").split("-") if p]
        try:
            if len(parts) == 2 and parts[1][:3].isalpha():           # "14 Feb"
                parts = [parts[0], str(["jan","feb","mar","apr","may","jun","jul","aug","sep","oct","nov","dec"].index(parts[1][:3].lower()) + 1)]
            if len(parts) == 3:
                mmdd = f"{int(parts[1]):02d}-{int(parts[2]):02d}"
            elif len(parts) == 2:
                mmdd = f"{int(parts[1]):02d}-{int(parts[0]):02d}"   # typed as DD-MM
            date(2000, int(mmdd[:2]), int(mmdd[3:]))
        except Exception:
            return False
    with conn() as c:
        c.execute("UPDATE customers SET birthday=? WHERE id=? AND shop_id=?", (mmdd, customer_id, sid))
    return True


def find_customer(sid: int, text: str):
    t = (text or "").strip().lower()
    for r in customers(sid):
        if t and (t in r["name"].lower() or (r["phone"] and t in r["phone"])):
            return r
    return None


# ---------- udhaar (money owed by customers) ----------
def udhaar_add(sid, customer, amount, phone="", note="", days_ago=0) -> str:
    amount = int(amount or 0)
    if amount <= 0:
        return "Please tell me how much they owe."
    with conn() as c:
        c.execute("INSERT INTO udhaar(shop_id,customer,phone,amount,note,given_on) VALUES(?,?,?,?,?,?)",
                  (sid, customer, phone, amount, note, core._day(days_ago)))
    return (f"Udhaar saved: {customer} owes {core.rupees(amount)}. I'll remind them politely after "
            f"{config.UDHAAR_DAYS} days.")


def udhaar_list(sid: int, open_only=True, shop_name: str = "") -> list:
    t = core.today()
    q = "SELECT * FROM udhaar WHERE shop_id=?" + (" AND paid=0" if open_only else "") + " ORDER BY given_on"
    with conn() as c:
        rows = [dict(r) for r in c.execute(q, (sid,))]
        shop = shop_name or (_shop_name(c, sid) if rows else "")
    for r in rows:
        r["days"] = (t - date.fromisoformat(r["given_on"])).days
        r["message"] = _udhaar_msg(r, shop)
    return rows


def udhaar_total(sid: int) -> int:
    with conn() as c:
        return c.execute("SELECT SUM(amount) FROM udhaar WHERE shop_id=? AND paid=0", (sid,)).fetchone()[0] or 0


def udhaar_paid(sid: int, uid: int = 0, name: str = "") -> str:
    with conn() as c:
        if not uid:
            r = c.execute("SELECT id FROM udhaar WHERE shop_id=? AND paid=0 AND LOWER(customer) LIKE ? ORDER BY id LIMIT 1",
                          (sid, f"%{name.strip().lower()}%")).fetchone()
            uid = r["id"] if r else 0
        r = c.execute("SELECT * FROM udhaar WHERE id=? AND shop_id=? AND paid=0", (uid, sid)).fetchone()
        if not r:
            return "I couldn't find that pending udhaar."
        c.execute("UPDATE udhaar SET paid=1, paid_on=? WHERE id=?", (core._day(), uid))
        # a pending reminder for it is no longer needed
        c.execute("UPDATE actions SET status='won', done_on=? WHERE shop_id=? AND kind='udhaar' AND ref_id=? AND status='pending'",
                  (core._day(), sid, uid))
    return f"Marked paid: {r['customer']} paid {core.rupees(r['amount'])}. 🎉"


def _udhaar_msg(r, shop):
    what = f" for {r['note']}" if r.get("note") else ""
    return (f"Hi {r['customer']}, a gentle reminder from {shop}: {core.rupees(r['amount'])} is pending{what}. "
            f"Kindly pay when convenient. Thank you!")


# ---------- daily checks that create actions ----------
def daily(c, sid: int) -> int:
    """Called by core.run_check. Creates win-back, birthday, festival and udhaar actions."""
    t = core.today()
    made = 0
    shop = _shop_name(c, sid)
    sync_customers(c, sid)

    # udhaar older than N days, not reminded in the last N days
    for u in c.execute("SELECT * FROM udhaar WHERE shop_id=? AND paid=0", (sid,)).fetchall():
        if (t - date.fromisoformat(u["given_on"])).days >= config.UDHAAR_DAYS and \
                not _has_action(c, sid, "udhaar", u["id"], within_days=config.UDHAAR_DAYS):
            core._add_action(c, sid, "udhaar", u["id"], u["customer"], u["phone"], _udhaar_msg(dict(u), shop), u["amount"])
            made += 1

    # birthdays today (once a year per customer)
    key = f"{t.month:02d}-{t.day:02d}"
    sales = c.execute("SELECT customer, phone, amount, sold_on FROM sales WHERE shop_id=?", (sid,)).fetchall()
    for cu in c.execute("SELECT * FROM customers WHERE shop_id=? AND birthday=?", (sid, key)).fetchall():
        ref = cu["id"] * 10000 + t.year
        if _has_action(c, sid, "birthday", ref):
            continue
        mine = [s["amount"] or 0 for s in sales if s["phone"] == cu["phone"] and cu["phone"] or s["customer"] == cu["name"]]
        value = round(sum(mine) / len(mine)) if mine else 1000
        msg = f"Happy Birthday {cu['name']}! 🎉 Enjoy 10% off on your next purchase this week at {shop}."
        core._add_action(c, sid, "birthday", ref, cu["name"], cu["phone"], msg, value)
        made += 1

    # festival coming in the next 3 days (one broadcast card per festival per year)
    for fd, name in _festivals_for(t.year) + _festivals_for(t.year + 1):
        if 0 <= (fd - t).days <= 3:
            ref = t.year * 1000 + fd.timetuple().tm_yday
            if not _has_action(c, sid, "festival", ref):
                msg = f"Happy {name} from {shop}! 🎉 Special festival offers in the shop this week. Visit us!"
                core._add_action(c, sid, "festival", ref, "", "", msg, 0)
                made += 1

    # win-back: good customers not seen for a long time (and nothing else pending for them)
    last = {}
    for s in sales:
        k = s["phone"] or s["customer"]
        if k and (k not in last or s["sold_on"] > last[k]["sold_on"]):
            last[k] = s
    busy = {a["customer"] for a in c.execute(
        "SELECT customer FROM actions WHERE shop_id=? AND (status='pending' OR created_on>=?)",
        (sid, (t - timedelta(days=30)).isoformat())).fetchall()}
    sid_by = {(s["phone"] or s["customer"]): s for s in sales}
    for k, s in last.items():
        away = (t - date.fromisoformat(s["sold_on"])).days
        if away < config.WINBACK_DAYS or s["customer"] in busy:
            continue
        row = c.execute("SELECT id FROM sales WHERE shop_id=? AND customer=? AND sold_on=? ORDER BY id DESC LIMIT 1",
                        (sid, s["customer"], s["sold_on"])).fetchone()
        if not row or _has_action(c, sid, "winback", row["id"]):
            continue
        spent = [x["amount"] or 0 for x in sales if (x["phone"] or x["customer"]) == k]
        msg = (f"Hi {s['customer']}, we haven't seen you for a while! 😊 Come visit {shop}. "
               f"We have new stock and a special 10% off for you this week.")
        core._add_action(c, sid, "winback", row["id"], s["customer"], s["phone"], msg,
                         round(sum(spent) / len(spent)) if spent else 0)
        made += 1
    return made


def detail(c, a: dict, refs=None) -> str:
    t = core.today()
    refs = refs or {}
    try:
        if a["kind"] == "winback":
            r = refs.get(("sales", a["ref_id"])) or c.execute("SELECT * FROM sales WHERE id=?", (a["ref_id"],)).fetchone()
            n = (t - date.fromisoformat(r["sold_on"])).days
            return f"Last bought {r['product']} on {core._fmt_day(r['sold_on'])} ({n} days ago). Has not visited since."
        if a["kind"] == "birthday":
            return "Today is their birthday."
        if a["kind"] == "festival":
            return "Festival coming up. Share this on your WhatsApp status or send to your regulars."
        if a["kind"] == "udhaar":
            r = refs.get(("udhaar", a["ref_id"])) or c.execute("SELECT * FROM udhaar WHERE id=?", (a["ref_id"],)).fetchone()
            n = (t - date.fromisoformat(r["given_on"])).days
            return f"Took goods on credit on {core._fmt_day(r['given_on'])} ({n} days ago)." + (f" Note: {r['note']}." if r["note"] else "")
    except Exception:
        pass
    return ""


def on_won(c, a: dict):
    if a["kind"] == "udhaar":
        c.execute("UPDATE udhaar SET paid=1, paid_on=? WHERE id=?", (core._day(), a["ref_id"]))


# ---------- replies ----------
def mark_replied(sid: int, action_id: int) -> bool:
    with conn() as c:
        if not c.execute("SELECT id FROM actions WHERE id=? AND shop_id=?", (action_id, sid)).fetchone():
            return False
        if not c.execute("SELECT 1 FROM replies WHERE action_id=?", (action_id,)).fetchone():
            c.execute("INSERT INTO replies(action_id,shop_id,at) VALUES(?,?,?)", (action_id, sid, core._day()))
    return True


def replied_ids(c, sid) -> set:
    return {r["action_id"] for r in c.execute("SELECT action_id FROM replies WHERE shop_id=?", (sid,))}


# ---------- stock more (reorder hints) ----------
def reorder_hints(sid: int) -> list:
    since = (core.today() - timedelta(days=30)).isoformat()
    with conn() as c:
        rows = c.execute("""SELECT LOWER(item) AS item, COUNT(*) AS n FROM requests
                            WHERE shop_id=? AND asked_on>=? GROUP BY LOWER(item) HAVING COUNT(*)>=2
                            ORDER BY n DESC LIMIT 4""", (sid, since)).fetchall()
    return [dict(r) for r in rows]


# ---------- plans ----------
def plan(sid: int) -> dict:
    t = core.today()
    with conn() as c:
        r = c.execute("SELECT * FROM plans WHERE shop_id=?", (sid,)).fetchone()
        if not r:
            until = (t + timedelta(days=config.TRIAL_DAYS)).isoformat()
            c.execute("INSERT INTO plans(shop_id,trial_until) VALUES(?,?)", (sid, until))
            r = {"trial_until": until, "paid_until": ""}
    if r["paid_until"] and r["paid_until"] >= t.isoformat():
        return {"state": "active", "until": r["paid_until"], "days": (date.fromisoformat(r["paid_until"]) - t).days}
    left = (date.fromisoformat(r["trial_until"]) - t).days
    return {"state": "trial" if left >= 0 else "expired", "until": r["trial_until"], "days": left}


def extend_plan(sid: int, days: int = 30):
    plan(sid)
    t = core.today()
    with conn() as c:
        r = c.execute("SELECT paid_until FROM plans WHERE shop_id=?", (sid,)).fetchone()
        base = max(t, date.fromisoformat(r["paid_until"])) if r["paid_until"] else t
        c.execute("UPDATE plans SET paid_until=? WHERE shop_id=?", ((base + timedelta(days=days)).isoformat(), sid))


def upi_link() -> str:
    if not config.UPI_ID:
        return ""
    return f"upi://pay?pa={quote(config.UPI_ID)}&pn={quote('Revive AI')}&am={config.PLAN_PRICE}&cu=INR&tn={quote('Revive AI plan')}"


# ---------- staff (more than one person can use a shop) ----------
def resolve_shop(chat_id: int) -> int:
    with conn() as c:
        r = c.execute("SELECT shop_id FROM staff WHERE chat_id=?", (chat_id,)).fetchone()
    return r["shop_id"] if r else chat_id


def add_staff(owner_id: int, chat_id: int) -> str:
    if chat_id == owner_id:
        return "That is your own ID."
    with conn() as c:
        if c.execute("SELECT 1 FROM shops WHERE id=?", (chat_id,)).fetchone():
            return "That person already runs their own shop in Revive AI."
        c.execute("DELETE FROM staff WHERE chat_id=?", (chat_id,))
        c.execute("INSERT INTO staff(chat_id,shop_id) VALUES(?,?)", (chat_id, owner_id))
    return f"Added. Tell them to open the bot and send any message. They can now use your shop ({chat_id})."


def remove_staff(owner_id: int, chat_id: int) -> str:
    with conn() as c:
        c.execute("DELETE FROM staff WHERE chat_id=? AND shop_id=?", (chat_id, owner_id))
    return "Removed."


def staff_of(owner_id: int) -> list:
    with conn() as c:
        return [r["chat_id"] for r in c.execute("SELECT chat_id FROM staff WHERE shop_id=?", (owner_id,))]


# ---------- admin overview ----------
def admin_overview() -> list:
    out = []
    with conn() as c:
        for s in c.execute("SELECT id, name, created_on FROM shops WHERE id>0 ORDER BY created_on DESC").fetchall():
            sid = s["id"]
            one = lambda q: c.execute(q, (sid,)).fetchone()[0] or 0
            last = c.execute("SELECT MAX(d) FROM (SELECT MAX(sold_on) d FROM sales WHERE shop_id=? UNION ALL "
                             "SELECT MAX(asked_on) FROM requests WHERE shop_id=? UNION ALL "
                             "SELECT MAX(added_on) FROM stock WHERE shop_id=?) x", (sid, sid, sid)).fetchone()[0] or ""
            out.append({"id": sid, "name": s["name"], "created": s["created_on"], "last": last,
                        "sales": one("SELECT COUNT(*) FROM sales WHERE shop_id=?"),
                        "revived": one("SELECT SUM(value) FROM actions WHERE shop_id=? AND status='won'"),
                        "pending": one("SELECT COUNT(*) FROM actions WHERE shop_id=? AND status='pending'")})
    for o in out:
        o["plan"] = plan(o["id"])
    return out


# ---------- monthly report ----------
def report(sid: int, month: str = "") -> dict:
    t = core.today()
    try:
        y, m = (int(x) for x in month.split("-"))
        start = date(y, m, 1)
    except Exception:
        start = t.replace(day=1)
    end = (start.replace(day=28) + timedelta(days=4)).replace(day=1)
    a, b = start.isoformat(), end.isoformat()
    with conn() as c:
        one = lambda q, *args: c.execute(q, (sid, *args)).fetchone()[0] or 0
        wins = [dict(r) for r in c.execute(
            "SELECT kind, COUNT(*) AS n, SUM(value) AS v FROM actions WHERE shop_id=? AND status='won' "
            "AND done_on>=? AND done_on<? GROUP BY kind", (sid, a, b))]
        rep = c.execute("SELECT COUNT(*) FROM replies WHERE shop_id=? AND at>=? AND at<?", (sid, a, b)).fetchone()[0]
        data = {
            "month": f"{start:%B %Y}", "start": a,
            "sales_total": one("SELECT SUM(amount) FROM sales WHERE shop_id=? AND sold_on>=? AND sold_on<?", a, b),
            "sales_count": one("SELECT COUNT(*) FROM sales WHERE shop_id=? AND sold_on>=? AND sold_on<?", a, b),
            "requests": one("SELECT COUNT(*) FROM requests WHERE shop_id=? AND asked_on>=? AND asked_on<?", a, b),
            "sent": one("SELECT COUNT(*) FROM actions WHERE shop_id=? AND created_on>=? AND created_on<?", a, b),
            "wins": wins, "revived": sum(int(w["v"] or 0) for w in wins), "won": sum(w["n"] for w in wins),
            "replied": rep,
            "owed": one("SELECT SUM(amount) FROM udhaar WHERE shop_id=? AND paid=0"),
            "collected": one("SELECT SUM(amount) FROM udhaar WHERE shop_id=? AND paid=1 AND paid_on>=? AND paid_on<?", a, b),
        }
        data["name"] = _shop_name(c, sid)
    data["top"] = core.stats(sid)["top_asked"]
    data["dead_value"] = core.stock_health(sid)["dead"]
    return data
