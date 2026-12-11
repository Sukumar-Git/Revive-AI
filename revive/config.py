"""All settings come from the .env file."""
import os
from dotenv import load_dotenv

load_dotenv()

TELEGRAM_TOKEN = os.getenv("TELEGRAM_TOKEN", "").strip()
BOT_USERNAME = os.getenv("BOT_USERNAME", "").strip().lstrip("@")
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "").strip()
# Extra keys (comma separated). If one key hits its free limit, the next key is used.
GEMINI_API_KEYS = [k.strip() for k in ([GEMINI_API_KEY] + os.getenv("GEMINI_API_KEYS", "").split(",")) if k.strip()]
GEMINI_API_KEYS = list(dict.fromkeys(GEMINI_API_KEYS))
GEMINI_MODEL = os.getenv("GEMINI_MODEL", "gemini-3.8-flash").strip()
# If a model fails (not found, quota, busy), the agent tries the next one automatically.
GEMINI_FALLBACKS = [m.strip() for m in os.getenv("GEMINI_FALLBACK_MODELS", "gemini-3.6-flash,gemini-2.5-flash").split(",") if m.strip()]
PUBLIC_URL = os.getenv("PUBLIC_URL", "http://localhost:8000").strip().rstrip("/")
DB_PATH = os.getenv("DB_PATH", "revive.db")              # used when DATABASE_URL is empty (SQLite)
DATABASE_URL = os.getenv("DATABASE_URL", "").strip()      # Supabase/Postgres link (keeps data forever)
if DATABASE_URL.startswith("postgres://"):
    DATABASE_URL = "postgresql://" + DATABASE_URL[len("postgres://"):]

# Optional: WhatsApp Cloud API (auto-send). Leave empty to use tap-to-send links.
WHATSAPP_TOKEN = os.getenv("WHATSAPP_TOKEN", "").strip()
WHATSAPP_PHONE_ID = os.getenv("WHATSAPP_PHONE_ID", "").strip()
WHATSAPP_TEMPLATE = os.getenv("WHATSAPP_TEMPLATE", "").strip()   # approved template name (needed to message customers first)
WHATSAPP_LANG = os.getenv("WHATSAPP_LANG", "en").strip()

# Optional: your own Telegram ID (send /myid to the bot). You get an alert when the AI is down.
ADMIN_CHAT_ID = int(os.getenv("ADMIN_CHAT_ID", "0") or 0)

# Your own WhatsApp number, shown to shop owners when the AI is down (digits, e.g. 919876543210).
OWNER_PHONE = "".join(ch for ch in os.getenv("OWNER_PHONE", "") if ch.isdigit())

# Optional: your UPI id (like name@upi) so shops can pay the monthly plan from the website.
UPI_ID = os.getenv("UPI_ID", "").strip()
PLAN_PRICE = int(os.getenv("PLAN_PRICE", "499"))
TRIAL_DAYS = int(os.getenv("TRIAL_DAYS", "14"))
WINBACK_DAYS = int(os.getenv("WINBACK_DAYS", "120"))      # not seen for this long = win-back message
FESTIVAL_DATES = os.getenv("FESTIVAL_DATES", "")       # extra festivals: "2028-10-17 Diwali, 2028-03-27 Ugadi"
UDHAAR_DAYS = int(os.getenv("UDHAAR_DAYS", "7"))          # remind about credit after this many days

DEAD_DAYS = int(os.getenv("DEAD_DAYS", "60"))            # days on shelf = dead stock
DEAD_DISCOUNT = int(os.getenv("DEAD_DISCOUNT", "15"))    # % off for clearance offers
SERVICE_CHARGE = int(os.getenv("SERVICE_CHARGE", "500"))  # default service visit value (Rs)
DAILY_HOUR = int(os.getenv("DAILY_HOUR", "9"))            # daily check time (IST)
