"""The AI agent: Gemini reads the owner's message and calls the right tool."""
import json
import logging
import time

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
- A customer took goods on credit / owes money -> log_udhaar
- A customer paid their credit back  -> udhaar_paid
- "check", "today", "what to do" -> check_today
- "report", "summary", "how much" -> shop_summary

Rules:
- Phone numbers are optional; use "" if not given.
- One message can contain many items: call the tool once per item.
- Never invent prices. If a needed number is missing, ask one short question.
- Reply in the owner's language, short and friendly (1-3 lines). Use ₹ for money.
- You only prepare messages. The owner always taps the button to send them."""


def enabled() -> bool:
    return bool(config.GEMINI_API_KEYS)


# Models to try, in order. If one fails (not found, quota, busy) the next one is used.
MODELS = list(dict.fromkeys([config.GEMINI_MODEL] + config.GEMINI_FALLBACKS))
COOLDOWN = 180   # seconds to skip a model after it fails

_clients = {}
_no_think = [False]   # set if a model rejects the "no thinking" speed setting
_chats = {}       # shop_id -> (chat, turns, model)
_bad_until = {}   # model -> time until we skip it
_ran = {}         # shop_id -> how many tools have run (so a retry never saves the same thing twice)


class AIUnavailable(Exception):
    """Every Gemini model failed. `reason` is one of: key, quota, busy, partial."""

    def __init__(self, reason: str):
        super().__init__(reason)
        self.reason = reason


def _classify(e: Exception) -> str:
    t = f"{type(e).__name__} {e}".lower()
    if any(w in t for w in ("api key", "api_key", "unauthenticated", "permission_denied", "401", "403")):
        return "key"
    if any(w in t for w in ("429", "quota", "resource_exhausted", "rate limit")):
        return "quota"
    return "busy"


def _worst(reasons: list) -> str:
    for r in ("key", "quota", "busy"):
        if r in reasons:
            return r
    return "busy"


def _combos() -> list:
    """(model, key number) pairs: every model with every key. Quota is per key, so more keys = more room."""
    return [(m, k) for m in MODELS for k in range(max(1, len(config.GEMINI_API_KEYS)))]


def _order() -> list:
    now = time.time()
    allc = _combos()
    good = [c for c in allc if _bad_until.get(c, 0) <= now]
    return good or allc   # if all are cooling down, just try them all again


def _get_client(k: int = 0):
    if k not in _clients:
        from google import genai
        from google.genai import types
        keys = config.GEMINI_API_KEYS
        _clients[k] = genai.Client(api_key=keys[k % len(keys)], http_options=types.HttpOptions(timeout=25000))
    return _clients[k]


def _cfg(shop_id: int = 0, **extra):
    """Gemini settings. Thinking is switched off for speed (replies come back much faster)."""
    from google.genai import types
    if not _no_think[0]:
        try:
            extra["thinking_config"] = types.ThinkingConfig(thinking_budget=0)
        except Exception:
            _no_think[0] = True
    return types.GenerateContentConfig(**extra)


def _tools(shop_id: int):
    """Tools bound to one shop. Gemini reads the docstrings to know when to use them."""

    def log_sale(customer: str, product: str, phone: str = "", amount: int = 0,
                 service_days: int = 0, service_charge: int = 0) -> str:
        """Save a sale. amount = price in rupees (0 if unknown). service_days = after how many
        days the product needs servicing (0 if never). service_charge = rupees for one service visit."""
        _ran[shop_id] = _ran.get(shop_id, 0) + 1
        return core.log_sale(shop_id, customer, product, phone, amount, service_days, service_charge)

    def log_request(customer: str, item: str, phone: str = "") -> str:
        """Save an item a customer asked for that the shop did NOT have (a lost sale)."""
        _ran[shop_id] = _ran.get(shop_id, 0) + 1
        return core.log_request(shop_id, customer, item, phone)

    def add_stock(item: str, qty: int, price: int) -> str:
        """Add new stock that arrived. price = selling price per piece in rupees."""
        _ran[shop_id] = _ran.get(shop_id, 0) + 1
        return core.add_stock(shop_id, item, qty, price)

    def log_udhaar(customer: str, amount: int, phone: str = "", note: str = "") -> str:
        """Save money a customer owes the shop (udhaar / credit). amount in rupees. note = what for."""
        _ran[shop_id] = _ran.get(shop_id, 0) + 1
        from . import extras
        return extras.udhaar_add(shop_id, customer, amount, phone, note)

    def udhaar_paid(customer: str) -> str:
        """The customer paid back their udhaar (credit). Marks it paid."""
        _ran[shop_id] = _ran.get(shop_id, 0) + 1
        from . import extras
        return extras.udhaar_paid(shop_id, name=customer)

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

    return [log_sale, log_request, add_stock, log_udhaar, udhaar_paid, check_today, shop_summary]


def _fail(combo, e: Exception):
    _bad_until[combo] = time.time() + COOLDOWN
    log.warning("Gemini %s (key %d) failed (%s: %s). Trying the next one.", combo[0], combo[1] + 1,
                type(e).__name__, str(e)[:200])


def _thinking_rejected(e: Exception) -> bool:
    t = str(e).lower()
    return "thinking" in t and not _no_think[0]


def _send(shop_id: int, message) -> str:
    reasons = []
    for combo in _order():
        model, k = combo
        for attempt in (1, 2):            # attempt 2 = same model again without the speed setting
            chat, turns, chat_combo = _chats.get(shop_id, (None, 0, None))
            if chat is None or turns > 12 or chat_combo != combo:   # fresh chat every 12 turns (shorter history = faster, cheaper)
                chat = _get_client(k).chats.create(
                    model=model, config=_cfg(system_instruction=RULES, tools=_tools(shop_id)))
                turns = 0
            ran_before = _ran.get(shop_id, 0)
            try:
                resp = chat.send_message(message)
            except Exception as e:
                _chats.pop(shop_id, None)
                if attempt == 1 and _thinking_rejected(e):
                    _no_think[0] = True
                    continue
                _fail(combo, e)
                if _ran.get(shop_id, 0) > ran_before:   # something was already saved: do not repeat it
                    raise AIUnavailable("partial") from e
                reasons.append(_classify(e))
                break
            _chats[shop_id] = (chat, turns + 1, combo)
            return (resp.text or "Done ✅").strip()
    raise AIUnavailable(_worst(reasons))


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

    resp = None
    reasons = []
    for combo in _order():
        model, k = combo
        for attempt in (1, 2):
            try:
                resp = _get_client(k).models.generate_content(
                    model=model,
                    contents=[types.Part.from_bytes(data=image, mime_type=mime), BILL_PROMPT],
                    config=_cfg(response_mime_type="application/json"),
                )
                break
            except Exception as e:
                if attempt == 1 and _thinking_rejected(e):
                    _no_think[0] = True
                    continue
                _fail(combo, e)
                reasons.append(_classify(e))
                break
        if resp is not None:
            break
    if resp is None:
        raise AIUnavailable(_worst(reasons))
    try:
        items = json.loads(resp.text or "[]")
        return [i for i in items if i.get("item") and int(i.get("qty") or 0) > 0]
    except Exception:
        log.exception("Could not parse bill: %s", resp.text)
        return []
