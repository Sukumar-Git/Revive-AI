"""Send a Telegram message from the website side (used for OTP codes)."""
import logging

import httpx

from . import config

log = logging.getLogger("revive.tg")


def send(chat_id: int, text: str) -> bool:
    if not config.TELEGRAM_TOKEN:
        return False
    try:
        r = httpx.post(f"https://api.telegram.org/bot{config.TELEGRAM_TOKEN}/sendMessage",
                       json={"chat_id": chat_id, "text": text}, timeout=15)
        return r.status_code == 200
    except Exception:
        log.exception("telegram send failed")
        return False
