"""Demo shops: rich sample data plus a simulator so visitors can play with the agent."""
import random
from . import core, extras
from .db import conn

SHOPS = {
    "electronics": (-1, "Sri Lakshmi Electronics (Demo)", "Home appliances, RO and AC service"),
}

# stock: item, qty, price, days on shelf
STOCK = {
    "electronics": [
        ("Kent RO Water Purifier", 4, 14500, 12), ("Samsung 1.5 Ton Split AC", 2, 38500, 20),
        ("Prestige Induction Cooktop", 6, 2899, 30), ("Bajaj Ceiling Fan 1200mm", 9, 1850, 15),
        ("Havells 15L Water Heater", 3, 6200, 9), ("LG 7kg Washing Machine", 2, 24900, 25),
        ("Philips Mixer Grinder 750W", 5, 3499, 40), ("Usha Table Fan", 7, 1650, 95),
        ("Orient Room Heater", 6, 2450, 130), ("Crompton Iron Box", 8, 1199, 78),
        ("Syska LED Bulb Pack of 4", 20, 480, 85), ("Voltas Air Cooler 35L", 3, 11500, 72),
    ],
    "fashion": [
        ("Kanchipuram Silk Saree", 5, 8900, 18), ("Cotton Kurti Set", 14, 1190, 10),
        ("Banarasi Dupatta", 6, 1650, 35), ("Bridal Lehenga", 2, 32000, 22),
        ("Men's Silk Kurta", 8, 2100, 28), ("Chiffon Party Saree", 7, 2750, 92),
        ("Winter Woollen Shawl", 10, 1450, 110), ("Kids Ethnic Frock", 9, 899, 66),
        ("Embroidered Salwar Suit", 6, 3250, 75), ("Pochampally Ikat Saree", 4, 4200, 14),
    ],
    "mobile": [
        ("Redmi Note 13 5G", 6, 17999, 11), ("Samsung Galaxy M35", 4, 19999, 16),
        ("Realme Narzo 70", 5, 15499, 33), ("iPhone 15 128GB", 2, 62999, 21),
        ("Boat Bluetooth Earbuds", 18, 1299, 45), ("20W Fast Charger", 25, 599, 70),
        ("Tempered Glass Pack", 40, 199, 100), ("Oppo A58", 3, 14499, 88),
        ("Power Bank 20000mAh", 8, 1899, 64), ("Mobile Back Cover Assorted", 30, 249, 120),
    ],
}

# sales: customer, phone, product, amount, days ago, service every, service charge
SALES = {
    "electronics": [
        ("Ramesh Babu", "9848012345", "Kent RO Water Purifier", 14500, 95, 90, 500),
        ("Lakshmi Devi", "9701123456", "Samsung 1.5 Ton Split AC", 38500, 190, 180, 900),
        ("Srinivas Rao", "9440223344", "LG 7kg Washing Machine", 24900, 185, 180, 700),
        ("Padma Kumari", "9885098765", "Kent RO Water Purifier", 14500, 91, 90, 500),
        ("Venkat Reddy", "9908112233", "Voltas Air Cooler 35L", 11500, 40, 0, 0),
        ("Sita Mahalakshmi", "9866554433", "Havells 15L Water Heater", 6200, 300, 365, 400),
        ("Anil Kumar", "9553667788", "Samsung 1.5 Ton Split AC", 38500, 60, 180, 900),
        ("Suresh Varma", "9000112233", "Prestige Induction Cooktop", 2899, 12, 0, 0),
        ("Bhavani", "9949887766", "Kent RO Water Purifier", 14500, 30, 90, 500),
        ("Gopal Krishna", "9291445566", "Bajaj Ceiling Fan 1200mm", 1850, 8, 0, 0),
        ("Jyothi", "9347112299", "LG 7kg Washing Machine", 24900, 20, 180, 700),
        ("Narayana Murthy", "9701334455", "Philips Mixer Grinder 750W", 3499, 5, 0, 0),
        ("Kavitha", "9440667788", "Kent RO Water Purifier", 14500, 92, 90, 500),
        ("Prasad", "9848776655", "Orient Room Heater", 2450, 3, 0, 0),
    ],
    "fashion": [
        ("Swathi", "9848011122", "Kanchipuram Silk Saree", 8900, 15, 0, 0),
        ("Meena Kumari", "9701223344", "Bridal Lehenga", 32000, 50, 0, 0),
        ("Harika", "9440556677", "Cotton Kurti Set", 1190, 7, 0, 0),
        ("Sirisha", "9885112233", "Banarasi Dupatta", 1650, 22, 0, 0),
        ("Radha", "9908445566", "Pochampally Ikat Saree", 4200, 9, 0, 0),
        ("Vijaya", "9866778899", "Men's Silk Kurta", 2100, 18, 0, 0),
        ("Deepthi", "9553221100", "Chiffon Party Saree", 2750, 4, 0, 0),
        ("Anusha", "9000334455", "Kids Ethnic Frock", 899, 11, 0, 0),
    ],
    "mobile": [
        ("Rakesh", "9848099887", "Redmi Note 13 5G", 17999, 10, 0, 0),
        ("Mounika", "9701445566", "Samsung Galaxy M35", 19999, 21, 0, 0),
        ("Charan", "9440112200", "Boat Bluetooth Earbuds", 1299, 6, 0, 0),
        ("Sandeep", "9885667788", "iPhone 15 128GB", 62999, 35, 0, 0),
        ("Pavan", "9908334422", "Realme Narzo 70", 15499, 14, 0, 0),
        ("Teja", "9866001122", "Tempered Glass Pack", 199, 2, 0, 0),
    ],
}

# requests: customer, phone, item, days ago  (items not in stock = waiting)
REQUESTS = {
    "electronics": [
        ("Mohan Rao", "9848455667", "Daikin 1 Ton Inverter AC", 6),
        ("Sarala", "9701889900", "Kent RO Water Purifier", 4),
        ("Rajesh", "9440334411", "Godrej 190L Refrigerator", 9),
        ("Hari Prasad", "9885223311", "Bosch Front Load Washing Machine", 3),
        ("Lavanya", "9701556677", "Daikin 1 Ton Inverter AC", 2),
    ],
    "fashion": [
        ("Pallavi", "9848667788", "Red Bridal Banarasi Saree", 5),
        ("Rekha", "9701334400", "Cotton Kurti Set", 2),
        ("Soumya", "9440998877", "Silk Dhoti Set for Boys", 7),
    ],
    "mobile": [
        ("Naveen", "9848223344", "OnePlus Nord CE4", 4),
        ("Lavanya", "9701556677", "iPhone 15 128GB", 3),
        ("Kiran", "9440778899", "Type-C Fast Charger 65W", 8),
    ],
}

# money won back per week, oldest -> newest (a rising story for the chart)
HISTORY = {"electronics": [900, 2400, 1800, 4600, 3900, 7200, 9800, 12400],
           "fashion":     [0, 1200, 2750, 1900, 5200, 4400, 8900, 7600],
           "mobile":      [599, 0, 1899, 2400, 1299, 4100, 3300, 6200]}

_WON_MSG = {"service": "Time for your {p} service.", "lost": "Good news, your item is back in stock.",
            "dead": "Special clearance offer."}


def kind_of(shop_id: int):
    for k, (sid, _, _) in SHOPS.items():
        if sid == shop_id:
            return k
    return None


def seed(kind: str = "electronics") -> str:
    """(Re)build one demo shop from scratch and return its token."""
    kind = kind if kind in SHOPS else "electronics"
    sid, name, _ = SHOPS[kind]
    with conn() as c:
        for t in ("sales", "requests", "stock", "actions"):
            c.execute(f"DELETE FROM {t} WHERE shop_id=?", (sid,))
        c.execute("DELETE FROM shops WHERE id=?", (sid,))
    shop = core.ensure_shop(sid, name)
    for item, qty, price, age in STOCK[kind]:
        core.add_stock(sid, item, qty, price, days_ago=age)
    for cust, ph, prod, amt, ago, sd, ch in SALES[kind]:
        core.log_sale(sid, cust, prod, ph, amt, sd, ch, days_ago=ago, adjust_stock=False)
    for cust, ph, item, ago in REQUESTS[kind]:
        core.log_request(sid, cust, item, ph, days_ago=ago)
    _history(sid, kind)
    extras.udhaar_add(sid, "Narayana Murthy", 3500, "9701334455", "mixer grinder", days_ago=20)
    extras.udhaar_add(sid, "Gopal Krishna", 1200, "9291445566", "ceiling fan", days_ago=9)
    extras.udhaar_add(sid, "Prasad", 800, "9848776655", "room heater", days_ago=3)
    with conn() as c:
        extras.sync_customers(c, sid)
    t = core.today()
    cu = extras.find_customer(sid, "Jyothi")          # birthday today, so the demo shows a birthday card
    if cu:
        extras.set_birthday(sid, cu["id"], f"{t.month:02d}-{t.day:02d}".replace("-", "-") if False else f"2000-{t.month:02d}-{t.day:02d}")
    core.run_check(sid)
    return shop["token"]


def _history(sid: int, kind: str):
    """Insert already-won actions across the last 8 weeks so the chart has a story."""
    rnd = random.Random(sid)
    kinds = ["service", "lost", "dead"]
    t = core.today()
    with conn() as c:
        for i, total in enumerate(HISTORY[kind]):
            if not total:
                continue
            day = t - core.timedelta(days=7 * (7 - i) + rnd.randint(0, 5))
            k = kinds[i % 3]
            cust = "" if k == "dead" else rnd.choice(["Ravi", "Sunitha", "Madhu", "Kalyani", "Bhaskar"])
            c.execute("""INSERT INTO actions(shop_id,kind,ref_id,customer,phone,message,value,status,notified,created_on,done_on)
                         VALUES(?,?,?,?,?,?,?,?,?,?,?)""",
                      (sid, k, 0, cust, "", _WON_MSG[k].format(p="appliance"), total, "won", 1,
                       day.isoformat(), day.isoformat()))


# ---------- simulator (what the visitor can try) ----------
def simulate(sid: int, what: str) -> str:
    kind = kind_of(sid)
    if not kind:
        return "Not a demo shop."
    rnd = random.Random()
    if what == "request":
        names = ["Anitha", "Ravi Teja", "Suman", "Dhanalakshmi", "Prakash"]
        want = {"electronics": ["Panasonic 1.5 Ton AC", "Whirlpool Refrigerator 265L", "Ifb Microwave Oven"],
                "fashion": ["Green Pattu Pavadai", "Designer Blouse Piece", "Linen Shirt for Men"],
                "mobile": ["Vivo T3 5G", "Samsung Galaxy S24", "Wireless Charger"]}[kind]
        item = rnd.choice(want)
        who = rnd.choice(names)
        core.log_request(sid, who, item, "98480" + str(rnd.randint(10000, 99999)))
        return f"{who} asked for {item}. Not in stock, so the agent is now waiting."
    if what == "stock":
        with conn() as c:
            row = c.execute("SELECT item FROM requests WHERE shop_id=? AND status='open' ORDER BY id LIMIT 1",
                            (sid,)).fetchone()
        item = row["item"] if row else STOCK[kind][0][0]
        msg = core.add_stock(sid, item, 3, 9999)
        return msg
    if what == "sale":
        item, qty, price, _ = rnd.choice([s for s in STOCK[kind] if s[1] > 0])
        who = rnd.choice(["Vamsi", "Haritha", "Chaitanya", "Sravani"])
        sd = 90 if "RO" in item or "Purifier" in item else 0
        core.log_sale(sid, who, item, "9848" + str(rnd.randint(100000, 999999)), price, sd, 500 if sd else 0)
        return f"Sale saved: {item} to {who}." + (" Service reminder set for 90 days." if sd else "")
    if what == "check":
        n = core.run_check(sid)
        return f"Morning check done. {n} new chance(s) to win money." if n else "Checked everything. Nothing new today."
    if what == "time":
        core.shift_dates(sid, 30)
        n = core.run_check(sid)
        return f"30 days passed. The agent found {n} new thing(s) to act on."
    if what == "reset":
        seed(kind)
        return "Demo reset to the starting data."
    return "Unknown action."
