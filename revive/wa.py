"""Optional: send WhatsApp messages automatically (WhatsApp Cloud API by Meta).

Needs a Meta business account. If the variables are empty, the bot simply keeps
using free tap-to-send links, so nothing breaks.

Note: WhatsApp only lets a business message a customer FIRST with an approved
template. Create one in Meta with a body like:  "Update from your shop: {{1}}"
and put its name in WHATSAPP_TEMPLATE. Without a template, only customers who
messaged you in the last 24 hours can receive the message.
"""
import logging

import httpx

from . import config
from .core import clean_phone

log = logging.getLogger("revive.wa")


def enabled() -> bool:
    return bool(config.WHATSAPP_TOKEN and config.WHATSAPP_PHONE_ID)


def send(phone: str, text: str):
    """Returns (ok, detail)."""
    to = clean_phone(phone)
    if not to:
        return False, "no phone number"
    if config.WHATSAPP_TEMPLATE:
        body = {"messaging_product": "whatsapp", "to": to, "type": "template",
                "template": {"name": config.WHATSAPP_TEMPLATE, "language": {"code": config.WHATSAPP_LANG},
                             "components": [{"type": "body",
                                             "parameters": [{"type": "text", "text": text.replace("\n", " ")[:900]}]}]}}
    else:
        body = {"messaging_product": "whatsapp", "to": to, "type": "text", "text": {"body": text}}
    try:
        r = httpx.post(f"https://graph.facebook.com/v21.0/{config.WHATSAPP_PHONE_ID}/messages",
                       headers={"Authorization": f"Bearer {config.WHATSAPP_TOKEN}"}, json=body, timeout=20)
        if r.status_code == 200:
            return True, "sent"
        log.warning("WhatsApp error %s: %s", r.status_code, r.text[:300])
        try:
            return False, r.json().get("error", {}).get("message", "WhatsApp refused the message")
        except Exception:
            return False, "WhatsApp refused the message"
    except Exception:
        log.exception("WhatsApp send failed")
        return False, "network error"
