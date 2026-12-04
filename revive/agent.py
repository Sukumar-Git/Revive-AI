"""The AI agent: Gemini reads the owner's message and calls the right tool."""
import json
import logging

from . import config, core

log = logging.getLogger("revive.agent")

RULES = """You are Revive AI, a smart helper for a small Indian shop owner (clothing, electronics,
mobile, hardware shops and service businesses). The owner writes short, messy messages in English,
Telugu, Hindi or a mix. Understand them and call the right tool:

- Owner sold something           -> log_sale
    Guess service_days when it makes sense: water purifier 90, AC 180, inverter/battery 180,
    washing machine 180, fridge 365, generator 90. Clothes, phones, small items: 0.
- A customer wanted something the shop did NOT have -> log_request
- New stock arrived              -> add_stock
- "check", "today", "what to do" -> check_today
- "report", "summary", "how much" -> shop_summary

Rules:
- Phone numbers are optional; use "" if not given.
- One message can contain many items: call the tool once per item.
- Never invent prices. If a needed number is missing, ask one short question.
- Reply in the owner's language, short and friendly (1-3 lines). Use ₹ for money.
- You only prepare messages. The owner always taps the button to send them."""


def enabled() -> bool:
    return bool(config.GEMINI_API_KEY)


_client = None
_chats = {}   # shop_id -> (chat, turns)


def _get_client():
    global _client
    if _client is None:
        from google import genai
        _client = genai.Client(api_key=config.GEMINI_API_KEY)
    return _client


def _tools(shop_id: int):
    """Tools bound to one shop. Gemini reads the docstrings to know when to use them."""

    def log_sale(customer: str, product: str, phone: str = "", amount: int = 0,
                 service_days: int = 0, service_charge: int = 0) -> str:
        """Save a sale. amount = price in rupees (0 if unknown). service_days = after how many
        days the product needs servicing (0 if never). service_charge = rupees for one service visit."""
        return core.log_sale(shop_id, customer, product, phone, amount, service_days, service_charge)

    def log_request(customer: str, item: str, phone: str = "") -> str:
        """Save an item a customer asked for that the shop did NOT have (a lost sale)."""
        return core.log_request(shop_id, customer, item, phone)

    def add_stock(item: str, qty: int, price: int) -> str:
        """Add new stock that arrived. price = selling price per piece in rupees."""
        return core.add_stock(shop_id, item, qty, price)

    def check_today() -> str:
        """Run the daily check: service reminders, waiting customers and dead stock."""
        core.run_check(shop_id)
        acts = core.pending_actions(shop_id)
        if not acts:
            return "Nothing to do right now."
        return f"{len(acts)} actions ready (they are shown to the owner as buttons)."

    def shop_summary() -> str:
        """Report: money revived, actions waiting, customers waiting, dead stock, sales."""
        return core.summary_text(shop_id)

    return [log_sale, log_request, add_stock, check_today, shop_summary]


def _send(shop_id: int, message) -> str:
    from google.genai import types

    chat, turns = _chats.get(shop_id, (None, 0))
    if chat is None or turns > 30:  # fresh memory every 30 messages
        chat = _get_client().chats.create(
            model=config.GEMINI_MODEL,
            config=types.GenerateContentConfig(system_instruction=RULES, tools=_tools(shop_id)),
        )
        turns = 0
    resp = chat.send_message(message)
    _chats[shop_id] = (chat, turns + 1)
    return (resp.text or "Done ✅").strip()


def ask(shop_id: int, text: str) -> str:
    return _send(shop_id, text)


VOICE_PROMPT = """The shop owner sent this voice note (Telugu, Hindi, English or a mix).
Listen carefully, understand it, and do what it asks using your tools.
Reply briefly in the same language the owner spoke (Telugu in Telugu script)."""


def ask_voice(shop_id: int, audio: bytes, mime: str = "audio/ogg") -> str:
    from google.genai import types

    return _send(shop_id, [types.Part.from_bytes(data=audio, mime_type=mime), VOICE_PROMPT])


BILL_PROMPT = """This is a photo of a shop's purchase bill / invoice / stock list.
Return ONLY a JSON list like:
[{"item": "Black Jeans size 40", "qty": 10, "price": 1299}]
price = MRP or selling price per piece if shown, otherwise the unit rate. Use whole rupees.
Skip totals, taxes and anything that is not a product. If unreadable, return []."""


def read_bill(image: bytes, mime: str = "image/jpeg") -> list:
    from google.genai import types

    resp = _get_client().models.generate_content(
        model=config.GEMINI_MODEL,
        contents=[types.Part.from_bytes(data=image, mime_type=mime), BILL_PROMPT],
        config=types.GenerateContentConfig(response_mime_type="application/json"),
    )
    try:
        items = json.loads(resp.text or "[]")
        return [i for i in items if i.get("item") and int(i.get("qty") or 0) > 0]
    except Exception:
        log.exception("Could not parse bill: %s", resp.text)
        return []
