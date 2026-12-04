"""All settings come from the .env file."""
import os
from dotenv import load_dotenv

load_dotenv()

TELEGRAM_TOKEN = os.getenv("TELEGRAM_TOKEN", "").strip()
BOT_USERNAME = os.getenv("BOT_USERNAME", "").strip().lstrip("@")
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "").strip()
GEMINI_MODEL = os.getenv("GEMINI_MODEL", "gemini-3.8-flash").strip()
PUBLIC_URL = os.getenv("PUBLIC_URL", "http://localhost:8000").strip().rstrip("/")
DB_PATH = os.getenv("DB_PATH", "revive.db")

DEAD_DAYS = int(os.getenv("DEAD_DAYS", "60"))            # days on shelf = dead stock
DEAD_DISCOUNT = int(os.getenv("DEAD_DISCOUNT", "15"))    # % off for clearance offers
SERVICE_CHARGE = int(os.getenv("SERVICE_CHARGE", "500"))  # default service visit value (Rs)
DAILY_HOUR = int(os.getenv("DAILY_HOUR", "9"))            # daily check time (IST)
