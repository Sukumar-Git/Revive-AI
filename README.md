# 🔁 Revive AI - finds the hidden money in local shops

An AI agent for small shops and service businesses. It does 3 jobs:

| Job | What it does |
|---|---|
| 🎯 **Lost sales** | Customer wanted an item you didn't have → tells them when it arrives |
| 🛠️ **After-sales** | Reminds old customers when their AC / purifier / battery needs service |
| 📦 **Dead stock** | Items stuck 60+ days → makes a clearance offer |

**Features**
- 💬 Telegram bot: type normally, send a 📷 bill photo or a 🎤 voice note (Telugu / Hindi / English)
- ☀️ Every morning at 9 AM: ready-made customer messages → tap **Send on WhatsApp**
- 🚀 Optional auto-send through the WhatsApp Cloud API
- 📊 Every Sunday 7 PM: weekly report ("Revive AI brought back ₹X")
- 🌐 Website: landing page, live demo, and each shop's private dashboard
- 🔐 Owner login with a one-time code sent on Telegram (free, no SMS needed)
- 🗄️ Permanent database on Supabase (Postgres), or a local file on your laptop

---

## ▶️ Run on your laptop

1. Get a bot token from **@BotFather** and a free key from **aistudio.google.com/apikey**
2. Install:
```bash
python -m venv .venv
.venv\Scripts\activate          # Mac/Linux: source .venv/bin/activate
pip install -r requirements.txt
```
3. Rename `.env.example` → `.env` and fill in `TELEGRAM_TOKEN`, `BOT_USERNAME`, `GEMINI_API_KEY`
4. Start: `python main.py` → open http://localhost:8000

Leave `DATABASE_URL` empty on your laptop. It then uses a local `revive.db` file.

⚠️ Never run the bot on your laptop and on Render at the same time (Telegram "Conflict" error).

---

## 🗄️ Permanent database (Supabase, free)

1. **supabase.com** → New project → set a database password (save it!) → choose region **Mumbai**
2. Click **Connect** (top of the project) → choose **Session pooler** → copy the link
3. Replace `[YOUR-PASSWORD]` in the link with your password
4. Add it on Render → Environment → `DATABASE_URL`

Use the **Session pooler** link, not "Direct connection": Render can't reach the direct one.
If your password has symbols like `@ # /`, change it to letters and numbers only.

Check: `https://your-app.onrender.com/health` should show `"db":"postgres"`.

---

## 🚀 WhatsApp auto-send (optional)

Without this, owners use the free **Send on WhatsApp** button (opens WhatsApp with the message ready).
With it, an extra **🚀 Auto-send now** button sends the message by itself.

1. **developers.facebook.com** → create an app → add **WhatsApp**
2. Copy the **access token** → `WHATSAPP_TOKEN`, and the **Phone number ID** → `WHATSAPP_PHONE_ID`
3. To message customers first, create a message **template** with a body like `Update from your shop: {{1}}`,
   wait for approval, and put its name in `WHATSAPP_TEMPLATE`

Meta charges per message for business-started chats, so build that into your price.
The test token from Meta expires in 24 hours; make a permanent one (System User) for real use.

---

## 🔐 Owner login
- Bot: `/myid` shows the owner's login ID
- Website → **Owner login** → type the ID → a 6-digit code arrives on Telegram → log in
- Codes last 5 minutes, work once, and lock after 5 wrong tries
- `/dashboard` in the bot still gives a direct login link

---

## 💬 Try in Telegram
```
Sold water purifier to Ravi 9876543210, 12999
Sita wanted black jeans size 40, 9123456789
10 black jeans size 40 came, price 1299
check
summary
```
🎤 Or send a voice note: "Ravi ki water purifier ammanu, 12999"
📷 Or send a photo of a stock bill.

No Gemini key? Use commands: `/sale` `/want` `/stock` `/check` (see `/help`).

---

## 🌐 Deploy on Render
- Build: `pip install -r requirements.txt` · Start: `python main.py`
- Environment: `TELEGRAM_TOKEN`, `BOT_USERNAME`, `GEMINI_API_KEY`, `PUBLIC_URL`, `DATABASE_URL`
- Keep it awake: on **cron-job.org**, open `https://your-app.onrender.com/health` every 10 minutes

## 🗂️ Files
```
main.py              start everything
revive/core.py       the 3 money-finding jobs, weekly report, OTP
revive/agent.py      Gemini agent (tools, bill photos, voice notes)
revive/bot.py        Telegram bot + 9 AM daily and Sunday weekly jobs
revive/web.py        website routes + owner login
revive/db.py         database (SQLite on laptop, Postgres online)
revive/wa.py         optional WhatsApp auto-send
revive/tg.py         sends login codes on Telegram
revive/templates/    website pages
```
