# 🔁 Revive AI - finds the hidden money in local shops

An AI agent for small shops and service businesses. It does 3 jobs:

| Job | What it does |
|---|---|
| 🎯 **Lost sales** | Customer wanted an item you didn't have → tells them when it arrives |
| 🛠️ **After-sales** | Reminds old customers when their AC / purifier / battery needs service |
| 📦 **Dead stock** | Items stuck 60+ days → makes a clearance offer |

The owner uses a **Telegram bot** (type normally, or send a bill photo).
Every morning at 9 AM the agent sends ready-made messages → owner taps **Send on WhatsApp**.
There's also a **website**: landing page + each shop's private dashboard.

---

## ▶️ Run it (10 minutes)

**1. Get 2 free keys**
- Telegram: open **@BotFather** → `/newbot` → copy the **token** and **username**
- Gemini: https://aistudio.google.com/apikey → **Create API key**

**2. Install** (Python 3.10+)
```bash
cd revive-ai
python -m venv .venv
.venv\Scripts\activate          # Windows   (Mac/Linux: source .venv/bin/activate)
pip install -r requirements.txt
```

**3. Add your keys**
Copy `.env.example` → rename to `.env` → paste your token, bot username and Gemini key.

**4. Start**
```bash
python main.py
```
- Website: http://localhost:8000 (click **Live demo** to see sample data)
- Telegram: open your bot → `/start`

---

## 💬 Try in Telegram
```
Sold water purifier to Ravi 9876543210, 12999
Sita wanted black jeans size 40, 9123456789
10 black jeans size 40 came, price 1299
check
summary
```
📷 Or send a photo of a stock bill.
`/dashboard` gives your private website login link.

No Gemini key? Use commands: `/sale` `/want` `/stock` `/check` (see `/help`).

---

## 🗂️ Files
```
main.py              start everything
revive/core.py       the 3 money-finding jobs (business logic)
revive/agent.py      Gemini AI agent (tools + bill photo reader)
revive/bot.py        Telegram bot + daily 9 AM job
revive/web.py        website routes
revive/db.py         SQLite database
revive/templates/    website pages
```

## 🌐 Put it online (free)
1. Push this folder to GitHub (the `.env` file is ignored, good).
2. On **render.com** → New → Web Service → pick the repo.
   - Build: `pip install -r requirements.txt`  - Start: `python main.py`
   - Add your `.env` values under **Environment**, and set `PUBLIC_URL` to your Render link.

⚠️ Free Render sleeps when idle and resets the database on redeploy, so use it for demos.
For real shops, use a small paid server (or Railway / a VPS) so the bot runs 24/7.
