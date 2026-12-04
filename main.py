"""Start Revive AI: website + Telegram bot together.
Run:  python main.py   then open http://localhost:8000
"""
import logging
import os

import uvicorn

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s: %(message)s")
logging.getLogger("httpx").setLevel(logging.WARNING)

if __name__ == "__main__":
    uvicorn.run("revive.web:app", host="0.0.0.0", port=int(os.getenv("PORT", "8000")))
