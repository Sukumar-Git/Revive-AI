"""Telegram bot: the shop owner's main screen."""
import asyncio
import html
import re
import logging
import time
from urllib.parse import quote
from datetime import time as dtime

from telegram import (BotCommand, InlineKeyboardButton, InlineKeyboardMarkup, ReplyKeyboardMarkup, Update)
from telegram.ext import (Application, CallbackQueryHandler, CommandHandler, ContextTypes,
                          MessageHandler, filters)

from . import extras, agent, config, core, wa

log = logging.getLogger("revive.bot")

KIND = {
    "service": ("🛠️", "Service due"),
    "lost": ("🎯", "Lost sale - item now in stock"),
    "dead": ("📦", "Dead stock - clearance offer"),
    "winback": ("💌", "Win back an old customer"),
    "birthday": ("🎂", "Birthday today"),
    "festival": ("🎉", "Festival offer - share it"),
    "udhaar": ("💸", "Udhaar reminder"),
}

MENU = ReplyKeyboardMarkup(
    [["🔍 Find money", "📊 Summary"], ["📦 Stock", "🎯 Waiting"], ["💸 Udhaar", "👥 Customers"], ["🌐 Dashboard", "❓ Help"]],
    resize_keyboard=True, input_field_placeholder="Type: Sold purifier to Ravi 98765...")
MENU_MAP = {"🔍 Find money": "check", "📊 Summary": "summary", "📦 Stock": "stock",
            "🎯 Waiting": "wants", "🌐 Dashboard": "dashboard", "❓ Help": "help", "💸 Udhaar": "owed", "👥 Customers": "customers"}
PAGE = 6          # cards sent at once
_last_alert = [0.0]
_known = set()
_owner = {}      # chat id -> shop id (staff use their owner's shop)

HELP = """<b>How to use Revive AI</b>

Just type normally{ai}:
• <i>Sold water purifier to Ravi 9876543210</i>
• <i>Sita wanted black jeans size 40, 9123456789</i>
• <i>10 black jeans size 40 came, price 1299</i>
• 🎤 Send a voice note in Telugu / Hindi / English{ai_short}
• 📷 Send a photo of a stock bill{bill}

Or use commands (commas between parts):
/sale Ravi, 9876543210, Water Purifier, 12999, 90
   (name, phone, product, price, service days)
/want Sita, 9123456789, black jeans 40
/stock Black jeans 40, 10, 1299
   (item, qty, price - adds stock)

/check - find money now
/pending - actions waiting for you
/summary - your numbers
/stock - what is on your shelf
/wants - customers waiting for items
/sales - recent sales
/dead - stock stuck 60+ days
/top - most asked items
/owed - udhaar to collect
/udhaar Ravi, 1500, for fan - add udhaar
/paid Ravi - mark udhaar paid
/customers - your best customers
/birthday Ravi, 14-02 - save a birthday
/staff 123456789 - let a helper use your shop
/report - monthly report
/dashboard - open your website dashboard
/myid - your login ID for the website (OTP login)
/name Sri Lakshmi Stores - set shop name

Every morning at {hour}:00 I send you today's actions, and every Sunday evening your weekly report."""


def _help_text() -> str:
    ai = "" if agent.enabled() else " (needs Gemini key - use commands for now)"
    bill = "" if agent.enabled() else " (needs Gemini key)"
    ai_short = "" if agent.enabled() else " (needs Gemini key)"
    return HELP.format(ai=ai, ai_short=ai_short, bill=bill, hour=config.DAILY_HOUR)


def _shop(update: Update) -> int:
    chat = update.effective_chat
    name = chat.title or (update.effective_user.full_name + "'s Shop" if update.effective_user else "My Shop")
    if chat.id not in _known:          # only touch the database the first time we see a chat
        sid = extras.resolve_shop(chat.id)
        if sid == chat.id:
            core.ensure_shop(chat.id, name)
        _known.add(chat.id)
        _owner[chat.id] = sid
    return _owner.get(chat.id, chat.id)


async def _cards_for(bot, shop_id: int, acts: list, to=None):
    to = to or shop_id
    demo = core.is_demo(shop_id)
    for a in acts:
        icon, title = KIND.get(a["kind"], ("💡", "Action"))
        who = f"\n👤 {html.escape(a['customer'], quote=False)} {html.escape(a['phone'] or '', quote=False)}" if a["customer"] else ""
        why = f"\n🗓 {html.escape(a['detail'], quote=False)}" if a.get("detail") else ""
        text = (f"{icon} <b>{title}</b>{who}\n💰 Worth {core.rupees(a['value'])}{why}\n\n"
                f"<i>{html.escape(a['message'], quote=False)}</i>")
        send_label = "📢 Share on WhatsApp" if a["kind"] in ("dead", "festival") else "📲 Send on WhatsApp"
        done_label = {"dead": "✅ Cleared", "udhaar": "✅ Paid", "festival": "✅ Shared"}.get(a["kind"], "✅ Sold / Booked")
        rows = [[InlineKeyboardButton(send_label, url=core.wa_link("" if demo else a["phone"], a["message"]))]]
        if wa.enabled() and a["phone"] and a["kind"] not in ("dead", "festival") and not demo:
            rows.append([InlineKeyboardButton("🚀 Auto-send now", callback_data=f"send:{a['id']}")])
        rows.append([InlineKeyboardButton(done_label, callback_data=f"won:{a['id']}"),
                     InlineKeyboardButton("❌ Skip", callback_data=f"skipped:{a['id']}")])
        if a["kind"] not in ("dead", "festival"):
            rows.append([InlineKeyboardButton("💬 Customer replied", callback_data=f"replied:{a['id']}")])
        await bot.send_message(to, text, parse_mode="HTML", reply_markup=InlineKeyboardMarkup(rows))


async def send_cards(bot, shop_id: int, only_new: bool = True, to=None) -> int:
    """Send new actions as cards (max PAGE at a time)."""
    allacts = await asyncio.to_thread(core.pending_actions, shop_id, only_new)
    acts = allacts[:PAGE]
    await _cards_for(bot, shop_id, acts, to)
    await asyncio.to_thread(core.mark_notified, shop_id, [a["id"] for a in acts])
    if len(allacts) > PAGE:
        await bot.send_message(to or shop_id, f"➕ {len(allacts) - PAGE} more waiting. Send /pending to see the next ones.")
    return len(acts)


# ---------- commands ----------
async def start(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    _shop(update)
    await update.message.reply_text(
        "🙏 Namaste! I'm <b>Revive AI</b> - I find the hidden money in your shop:\n\n"
        "🛠️ Remind old customers when service is due\n"
        "🎯 Tell customers when the item they wanted arrives\n"
        "📦 Clear stock that is stuck on the shelf\n\n" + _help_text(),
        parse_mode="HTML", reply_markup=MENU)


async def myid(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    shop_id = _shop(update)
    await update.message.reply_text(
        f"🆔 Your login ID: {shop_id}\n\nOn the website click \"Owner login\", type this ID, "
        f"and I'll send you a 6-digit code here.")


async def help_cmd(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    _shop(update)
    await update.message.reply_text(_help_text(), parse_mode="HTML")


async def check(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    shop_id = _shop(update)
    core.run_check(shop_id)
    n = await send_cards(ctx.bot, shop_id, to=update.effective_chat.id)
    if not n:
        left = len(core.pending_actions(shop_id))
        msg = f"✅ No new actions. {left} older action(s) still waiting above." if left else "✅ All clear - nothing to do right now."
        await update.message.reply_text(msg)


async def summary(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    shop_id = _shop(update)
    await update.message.reply_text(core.summary_text(shop_id))


async def dashboard(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    shop_id = _shop(update)
    token = core.ensure_shop(shop_id)["token"]
    url = f"{config.PUBLIC_URL}/login?token={token}"
    await update.message.reply_text(f"🔐 Your private dashboard link (don't share it):\n{url}")


async def name_cmd(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    shop_id = _shop(update)
    if not ctx.args:
        await update.message.reply_text("Usage: /name Sri Lakshmi Stores")
        return
    core.rename_shop(shop_id, " ".join(ctx.args))
    await update.message.reply_text("✅ Shop name saved.")


def _parts(ctx, n_min: int):
    # split on commas, but keep money like 1,299 or 12,999 together
    parts = [p.strip() for p in re.split(r",(?!\d{3}(?!\d))", " ".join(ctx.args))]
    return parts if len(parts) >= n_min and all(parts[:n_min]) else None


def _num(s, default=0) -> int:
    try:
        return int("".join(ch for ch in str(s) if ch.isdigit()) or default)
    except ValueError:
        return default


async def sale_cmd(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    shop_id = _shop(update)
    p = _parts(ctx, 3)
    if not p:
        await update.message.reply_text("Usage: /sale Ravi, 9876543210, Water Purifier, 12999, 90")
        return
    msg = core.log_sale(shop_id, p[0], p[2], p[1], _num(p[3]) if len(p) > 3 else 0,
                        _num(p[4]) if len(p) > 4 else 0)
    await update.message.reply_text("✅ " + msg)
    await send_cards(ctx.bot, shop_id, to=update.effective_chat.id)


async def want_cmd(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    shop_id = _shop(update)
    p = _parts(ctx, 3)
    if not p:
        await update.message.reply_text("Usage: /want Sita, 9123456789, black jeans 40")
        return
    await update.message.reply_text("🎯 " + core.log_request(shop_id, p[0], p[2], p[1]))
    await send_cards(ctx.bot, shop_id, to=update.effective_chat.id)


async def stock_cmd(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    shop_id = _shop(update)
    if not ctx.args:
        rows = [r for r in core.list_stock(shop_id) if r["qty"] > 0]
        if not rows:
            await update.message.reply_text("📦 No stock yet. Add some: /stock Black jeans 40, 10, 1299\nOr send a photo of your bill.")
            return
        lines = [f"{'⚠️' if r['dead'] else '•'} {html.escape(r['item'], quote=False)} - {r['qty']} pcs, "
                 f"{core.rupees(r['price'])}, {r['age']}d on shelf" for r in rows[-25:]]
        extra = f"\n(showing last 25 of {len(rows)})" if len(rows) > 25 else ""
        await update.message.reply_text("📦 <b>Your stock</b>  (⚠️ = stuck 60+ days)\n" + "\n".join(lines) + extra,
                                        parse_mode="HTML")
        return
    p = _parts(ctx, 3)
    if not p:
        await update.message.reply_text("To add: /stock Black jeans 40, 10, 1299\nTo see your shelf: just /stock")
        return
    await update.message.reply_text("📦 " + core.add_stock(shop_id, p[0], _num(p[1]), _num(p[2])))
    await send_cards(ctx.bot, shop_id, to=update.effective_chat.id)


async def owed_cmd(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    rows = extras.udhaar_list(_shop(update))
    if not rows:
        await update.effective_message.reply_text("💸 Nobody owes you anything. Add one: /udhaar Ravi, 1500, for fan")
        return
    total = sum(r["amount"] for r in rows)
    lines = [f"• {html.escape(r['customer'], quote=False)} - {core.rupees(r['amount'])} ({r['days']} days)" for r in rows[:25]]
    await update.effective_message.reply_text(
        f"💸 <b>Udhaar to collect: {core.rupees(total)}</b>\n" + "\n".join(lines) +
        "\n\nWhen someone pays: /paid Ravi", parse_mode="HTML")


async def udhaar_cmd(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    p = _parts(ctx, 2)
    if not p or len(p) < 2:
        await update.message.reply_text("Usage: /udhaar Ravi, 1500, for ceiling fan\n(name, amount, what for - optional)")
        return
    note = ", ".join(p[2:]) if len(p) > 2 else ""
    await update.message.reply_text("💸 " + extras.udhaar_add(_shop(update), p[0], _num(p[1]), note=note))


async def paid_cmd(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    name = " ".join(ctx.args or [])
    if not name:
        await update.message.reply_text("Usage: /paid Ravi")
        return
    await update.message.reply_text(extras.udhaar_paid(_shop(update), name=name))


async def customers_cmd(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    rows = extras.customers(_shop(update))[:15]
    if not rows:
        await update.effective_message.reply_text("👥 No customers yet. They appear when you save a sale or request.")
        return
    lines = []
    for r in rows:
        extra = f", last visit {r['away']}d ago" if r["away"] is not None else ""
        bd = f", 🎂 {r['bday_label']}" if r["bday_label"] else ""
        lines.append(f"• {html.escape(r['name'], quote=False)} - spent {core.rupees(r['spent'])}{extra}{bd}")
    await update.effective_message.reply_text("👥 <b>Your best customers</b>\n" + "\n".join(lines) +
                                              "\n\nAdd a birthday: /birthday Ravi, 14-02", parse_mode="HTML")


async def birthday_cmd(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    p = _parts(ctx, 2)
    if not p or len(p) < 2:
        await update.message.reply_text("Usage: /birthday Ravi, 14-02  (day-month)")
        return
    cu = extras.find_customer(_shop(update), p[0])
    if not cu:
        await update.message.reply_text("I don't know that customer yet. Save a sale for them first.")
        return
    ok = extras.set_birthday(_shop(update), cu["id"], p[1])
    await update.message.reply_text(f"🎂 Saved: {cu['name']}'s birthday." if ok else "I couldn't read that date. Use day-month, like 14-02.")


async def staff_cmd(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    sid = _shop(update)
    if update.effective_chat.id != sid:
        await update.message.reply_text("Only the shop owner can add or remove helpers.")
        return
    if ctx.args and ctx.args[0].isdigit():
        await update.message.reply_text("👤 " + extras.add_staff(sid, int(ctx.args[0])))
        _owner.pop(int(ctx.args[0]), None); _known.discard(int(ctx.args[0]))
        return
    people = extras.staff_of(sid)
    await update.message.reply_text("👤 Helpers: " + (", ".join(map(str, people)) if people else "none") +
                                    "\nTo add one: /staff 123456789 (they send /myid to the bot to get it)\nTo remove: /unstaff 123456789")


async def unstaff_cmd(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    sid = _shop(update)
    if ctx.args and ctx.args[0].isdigit() and update.effective_chat.id == sid:
        await update.message.reply_text("👤 " + extras.remove_staff(sid, int(ctx.args[0])))
        _owner.pop(int(ctx.args[0]), None); _known.discard(int(ctx.args[0]))


async def report_cmd(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(f"📄 Your monthly report: {config.PUBLIC_URL}/report\n(Log in first with /dashboard. Use Print to save as PDF.)")


async def pending_cmd(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    shop_id = _shop(update)
    acts = core.pending_actions(shop_id)
    if not acts:
        await update.message.reply_text("✅ Nothing waiting. Send /check to look again.")
        return
    core.mark_notified(shop_id, [a["id"] for a in acts[:PAGE]])  # these are shown now
    await _cards_for(ctx.bot, shop_id, acts[:PAGE], update.effective_chat.id)
    if len(acts) > PAGE:
        await update.message.reply_text(f"➕ {len(acts) - PAGE} more. Mark these Sold/Skip, then send /pending again.")


async def wants_cmd(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    rows = [r for r in core.list_requests(_shop(update)) if r["status"] == "open"]
    if not rows:
        await update.message.reply_text("🎯 Nobody is waiting for an item right now.")
        return
    await update.message.reply_text("🎯 <b>Customers waiting</b>\n" + "\n".join(
        f"• {html.escape(r['customer'], quote=False)} wants {html.escape(r['item'], quote=False)} ({r['asked_on']})"
        for r in rows[:25]), parse_mode="HTML")


async def sales_cmd(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    rows = core.list_sales(_shop(update))[:12]
    if not rows:
        await update.message.reply_text("🧾 No sales saved yet. Try: Sold purifier to Ravi 9876543210")
        return
    await update.message.reply_text("🧾 <b>Recent sales</b>\n" + "\n".join(
        f"• {html.escape(r['customer'], quote=False)} - {html.escape(r['product'], quote=False)} "
        f"{core.rupees(r['amount'])} ({r['sold_on']})" + (f", service {r['due']}" if r["due"] else "")
        for r in rows), parse_mode="HTML")


async def dead_cmd(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    rows = [r for r in core.list_stock(_shop(update)) if r["dead"]]
    if not rows:
        await update.message.reply_text(f"📦 Nothing stuck for {config.DEAD_DAYS}+ days. 👍")
        return
    await update.message.reply_text(f"📦 <b>Stuck {config.DEAD_DAYS}+ days</b>\n" + "\n".join(
        f"• {html.escape(r['item'], quote=False)} - {r['qty']} pcs, {r['age']} days" for r in rows[:25])
        + "\n\nSend /check and I'll make clearance offers.", parse_mode="HTML")


async def top_cmd(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    top = core.stats(_shop(update))["top_asked"]
    if not top:
        await update.message.reply_text("🔥 No customer requests saved yet.")
        return
    await update.message.reply_text("🔥 <b>Most asked items</b>\n" + "\n".join(
        f"• {html.escape(t['item'], quote=False)} - {t['n']}x" for t in top), parse_mode="HTML")


# ---------- free text + photos (AI) ----------
FAIL_TEXT = {
    "quota": "⏳ The AI has hit its free limit for now.",
    "busy": "⏳ The AI is very busy right now.",
    "key": "🔑 The AI is not connected properly right now.",
    "partial": "⚠️ I saved your entry, but couldn't finish my reply. Send /summary to check.",
    "off": "🤖 The AI is not switched on yet.",
}
_alerted = {}      # shop id -> time of last alert to the admin


def _support_button():
    if not config.OWNER_PHONE:
        return None
    return InlineKeyboardButton("💬 Contact support on WhatsApp",
                                url=f"https://wa.me/{config.OWNER_PHONE}?text=" + quote("Hi, Revive AI is not replying."))


async def _ai_failed(update, ctx, e, kind, payload):
    reason = getattr(e, "reason", "busy")
    log.warning("AI unavailable (%s)", reason)
    text = FAIL_TEXT.get(reason, FAIL_TEXT["busy"])
    rows = []
    if reason in ("quota", "busy") and kind in ("text", "voice"):
        ctx.user_data["retry"] = (kind, payload)
        text += "\nYour message is saved. Tap Retry in a minute."
        rows.append([InlineKeyboardButton("🔁 Retry", callback_data="retry:0")])
    if reason != "partial":
        text += "\nYou can still use /sale, /want and /stock now."
        if config.OWNER_PHONE:
            text += "\nIf you need help, contact support below. We have also been told."
        sb = _support_button()
        if sb:
            rows.append([sb])
    await update.effective_message.reply_text(text, reply_markup=InlineKeyboardMarkup(rows) if rows else None)
    await _alert_admin(update, ctx, reason, kind, payload)


async def _alert_admin(update, ctx, reason, kind, payload):
    """Tell the admin personally, with who is stuck and what they wrote (once per shop every 10 minutes)."""
    sid = update.effective_chat.id
    if not config.ADMIN_CHAT_ID or reason == "partial" or time.time() - _alerted.get(sid, 0) < 600:
        return
    _alerted[sid] = time.time()
    name = (update.effective_user.full_name if update.effective_user else "") or "shop owner"
    said = f'\nThey wrote: "{payload[:200]}"' if kind == "text" and isinstance(payload, str) else f"\n(sent a {kind})"
    try:
        await ctx.bot.send_message(config.ADMIN_CHAT_ID,
                                   f"🚨 Revive AI could not reply ({reason}).\n👤 {name} (shop id {sid}){said}\n"
                                   f"Contact them: tg://user?id={sid}")
    except Exception:
        log.exception("admin alert failed")


async def _run_text(update, ctx, text):
    shop_id = _shop(update)
    await ctx.bot.send_chat_action(update.effective_chat.id, "typing")
    try:
        reply = await asyncio.to_thread(agent.ask, shop_id, text)
    except agent.AIUnavailable as e:
        await _ai_failed(update, ctx, e, "text", text)
        return
    except Exception:
        log.exception("agent failed")
        await update.effective_message.reply_text("⚠️ Something went wrong. Please try again, or use /sale /want /stock.")
        return
    await update.effective_message.reply_text(reply)
    await send_cards(ctx.bot, shop_id, to=update.effective_chat.id)


async def _run_voice(update, ctx, data, mime):
    shop_id = _shop(update)
    await ctx.bot.send_chat_action(update.effective_chat.id, "typing")
    try:
        reply = await asyncio.to_thread(agent.ask_voice, shop_id, data, mime)
    except agent.AIUnavailable as e:
        await _ai_failed(update, ctx, e, "voice", (data, mime))
        return
    except Exception:
        log.exception("voice failed")
        await update.effective_message.reply_text("⚠️ Couldn't understand that voice note. Please try again or type it.")
        return
    await update.effective_message.reply_text(reply)
    await send_cards(ctx.bot, shop_id, to=update.effective_chat.id)


async def on_text(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    shop_id = _shop(update)
    text = update.message.text.strip()
    cmd = MENU_MAP.get(text)
    if cmd:                                    # a menu button was tapped
        ctx.args = []
        await {"check": check, "summary": summary, "stock": stock_cmd, "wants": wants_cmd,
               "dashboard": dashboard, "help": help_cmd, "owed": owed_cmd, "customers": customers_cmd}[cmd](update, ctx)
        return
    if not agent.enabled():
        await _ai_failed(update, ctx, agent.AIUnavailable("off"), "text", text)
        return
    await _run_text(update, ctx, text)


async def on_photo(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    shop_id = _shop(update)
    if not agent.enabled():
        await update.message.reply_text("📷 Bill reading needs a Gemini key. Use /stock for now.")
        return
    await update.message.reply_text("🧾 Reading your bill...")
    try:
        f = await update.message.photo[-1].get_file()
        data = bytes(await f.download_as_bytearray())
        items = await asyncio.to_thread(agent.read_bill, data)
    except agent.AIUnavailable as e:
        await _ai_failed(update, ctx, e, "photo", None)
        return
    except Exception:
        log.exception("bill failed")
        items = []
    if not items:
        await update.message.reply_text("😕 Couldn't read that bill. Try a clearer photo, or use /stock.")
        return
    lines, ids = [], []
    for i in items:
        msg, sid = core.add_stock_with_id(shop_id, i["item"], _num(i.get("qty"), 1), _num(i.get("price")))
        lines.append(msg)
        ids.append(str(sid))
    kb = InlineKeyboardMarkup([[InlineKeyboardButton("↩️ Undo this import", callback_data="undo:" + ",".join(ids))]])
    await update.message.reply_text("✅ Added from bill:\n" + "\n".join("• " + l for l in lines), reply_markup=kb)
    await send_cards(ctx.bot, shop_id, to=update.effective_chat.id)


async def on_voice(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    shop_id = _shop(update)
    if not agent.enabled():
        await update.message.reply_text("🎤 Voice needs a Gemini key. Please type for now.")
        return
    media = update.message.voice or update.message.audio
    if media and media.file_size and media.file_size > 10_000_000:
        await update.message.reply_text("🎤 That voice note is too long. Please keep it under 1 minute.")
        return
    try:
        f = await media.get_file()
        data = bytes(await f.download_as_bytearray())
    except Exception:
        log.exception("voice download failed")
        await update.message.reply_text("⚠️ Couldn't download that voice note. Please try again.")
        return
    await _run_voice(update, ctx, data, getattr(media, "mime_type", None) or "audio/ogg")


async def error_handler(update, ctx: ContextTypes.DEFAULT_TYPE):
    log.error("Unhandled error", exc_info=ctx.error)
    try:
        if isinstance(update, Update) and update.effective_chat:
            await ctx.bot.send_message(update.effective_chat.id, "⚠️ Something went wrong on my side. Please try again.")
    except Exception:
        pass


def _without_send(markup):
    """Remove the Auto-send button after a successful send."""
    if not markup:
        return None
    rows = [[b for b in row if not (b.callback_data or "").startswith("send:")] for row in markup.inline_keyboard]
    return InlineKeyboardMarkup([r for r in rows if r])


async def on_button(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    await q.answer()
    status, aid = q.data.split(":", 1)
    if status == "retry":
        saved = ctx.user_data.pop("retry", None)
        if not saved:
            await q.edit_message_text("Nothing to retry. Please send it again.")
            return
        await q.edit_message_reply_markup(None)
        kind, payload = saved
        if kind == "text":
            await _run_text(update, ctx, payload)
        elif kind == "voice":
            await _run_voice(update, ctx, *payload)
        return
    if status == "undo":
        n = core.delete_stock(q.message.chat.id, [i for i in aid.split(",") if i.isdigit()])
        await q.edit_message_text(f"↩️ Undone. Removed {n} item(s) from stock.")
        return
    aid = int(aid) if aid.isdigit() else 0
    if status == "replied":
        extras.mark_replied(q.message.chat.id if False else _owner.get(q.message.chat.id, q.message.chat.id), aid)
        await q.answer("Noted: customer replied 👍")
        return
    if status == "send":
        a = core.get_action(q.message.chat.id, aid)
        if not a or a["status"] != "pending":
            return
        ok, detail = await asyncio.to_thread(wa.send, a["phone"], a["message"])
        note = "\n\n📨 <b>Sent on WhatsApp ✅</b>" if ok else f"\n\n⚠️ <b>Not sent:</b> {html.escape(detail, quote=False)}. Use the WhatsApp button instead."
        await q.edit_message_text(q.message.text_html + note, parse_mode="HTML",
                                  reply_markup=q.message.reply_markup if not ok else _without_send(q.message.reply_markup))
        return
    a = core.set_action(q.message.chat.id, aid, status)
    if not a:
        return
    tag = (f"\n\n✅ <b>Done - {core.rupees(a['value'])} revived!</b>" if a["status"] == "won"
           else "\n\n❌ <b>Skipped</b>")
    await q.edit_message_text(q.message.text_html + tag, parse_mode="HTML")


# ---------- daily job ----------
async def daily(ctx: ContextTypes.DEFAULT_TYPE):
    for shop_id in core.all_shop_ids():
        try:
            if core.run_check(shop_id) or core.pending_actions(shop_id, only_new=True):
                await ctx.bot.send_message(shop_id, "☀️ <b>Good morning!</b> Here's today's hidden money 👇",
                                           parse_mode="HTML")
                await send_cards(ctx.bot, shop_id, to=update.effective_chat.id)
        except Exception:
            log.exception("daily check failed for %s", shop_id)


async def weekly(ctx: ContextTypes.DEFAULT_TYPE):
    for shop_id in core.all_shop_ids():
        try:
            text = core.weekly_report(shop_id)
            if text:
                await ctx.bot.send_message(shop_id, text, parse_mode="HTML")
        except Exception:
            log.exception("weekly report failed for %s", shop_id)


def build_bot():
    if not config.TELEGRAM_TOKEN:
        log.warning("No TELEGRAM_TOKEN - bot is off (website still works).")
        return None
    async def post_init(application):
        try:
            await application.bot.set_my_commands([
                BotCommand("check", "Find money now"), BotCommand("pending", "Actions waiting"),
                BotCommand("summary", "Your numbers"), BotCommand("stock", "Your shelf / add stock"),
                BotCommand("wants", "Customers waiting"), BotCommand("sales", "Recent sales"),
                BotCommand("dead", "Stuck stock"), BotCommand("top", "Most asked items"),
                BotCommand("owed", "Udhaar to collect"), BotCommand("udhaar", "Add udhaar"), BotCommand("paid", "Mark udhaar paid"),
                BotCommand("customers", "Best customers"), BotCommand("birthday", "Save a birthday"), BotCommand("report", "Monthly report"),
                BotCommand("dashboard", "Open website dashboard"), BotCommand("help", "How to use")])
        except Exception:
            log.exception("set_my_commands failed")

    app = Application.builder().token(config.TELEGRAM_TOKEN).concurrent_updates(True).post_init(post_init).build()
    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("help", help_cmd))
    app.add_handler(CommandHandler("myid", myid))
    app.add_handler(CommandHandler("check", check))
    app.add_handler(CommandHandler("summary", summary))
    app.add_handler(CommandHandler("dashboard", dashboard))
    app.add_handler(CommandHandler("name", name_cmd))
    app.add_handler(CommandHandler("sale", sale_cmd))
    app.add_handler(CommandHandler("want", want_cmd))
    app.add_handler(CommandHandler("stock", stock_cmd))
    app.add_handler(CommandHandler("pending", pending_cmd))
    for name_, fn_ in (("owed", owed_cmd), ("udhaar", udhaar_cmd), ("paid", paid_cmd), ("customers", customers_cmd),
                       ("birthday", birthday_cmd), ("staff", staff_cmd), ("unstaff", unstaff_cmd), ("report", report_cmd)):
        app.add_handler(CommandHandler(name_, fn_))
    app.add_handler(CommandHandler("wants", wants_cmd))
    app.add_handler(CommandHandler("sales", sales_cmd))
    app.add_handler(CommandHandler("dead", dead_cmd))
    app.add_handler(CommandHandler("top", top_cmd))
    app.add_error_handler(error_handler)
    app.add_handler(CallbackQueryHandler(on_button))
    app.add_handler(MessageHandler(filters.PHOTO, on_photo))
    app.add_handler(MessageHandler(filters.VOICE | filters.AUDIO, on_voice))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, on_text))
    app.job_queue.run_daily(daily, time=dtime(hour=config.DAILY_HOUR, tzinfo=core.IST))
    # every Sunday 7 PM IST (python-telegram-bot: day 0 = Sunday)
    app.job_queue.run_daily(weekly, time=dtime(hour=19, tzinfo=core.IST), days=(0,))
    return app
