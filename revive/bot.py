"""Telegram bot: the shop owner's main screen."""
import asyncio
import html
import re
import logging
from datetime import time as dtime

from telegram import InlineKeyboardButton, InlineKeyboardMarkup, Update
from telegram.ext import (Application, CallbackQueryHandler, CommandHandler, ContextTypes,
                          MessageHandler, filters)

from . import agent, config, core, wa

log = logging.getLogger("revive.bot")

KIND = {
    "service": ("🛠️", "Service due"),
    "lost": ("🎯", "Lost sale - item now in stock"),
    "dead": ("📦", "Dead stock - clearance offer"),
}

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
   (item, qty, price)

/check - find money now
/summary - your numbers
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
    core.ensure_shop(chat.id, name)
    return chat.id


async def send_cards(bot, shop_id: int) -> int:
    """Send every new action as a card with WhatsApp + Sold/Skip buttons."""
    acts = core.pending_actions(shop_id, only_new=True)
    for a in acts:
        icon, title = KIND.get(a["kind"], ("💡", "Action"))
        who = f"\n👤 {html.escape(a['customer'], quote=False)} {html.escape(a['phone'] or '', quote=False)}" if a["customer"] else ""
        text = (f"{icon} <b>{title}</b>{who}\n💰 Worth {core.rupees(a['value'])}\n\n"
                f"<i>{html.escape(a['message'], quote=False)}</i>")
        send_label = "📢 Share offer on WhatsApp" if a["kind"] == "dead" else "📲 Send on WhatsApp"
        done_label = "✅ Cleared" if a["kind"] == "dead" else "✅ Sold / Booked"
        rows = [[InlineKeyboardButton(send_label, url=core.wa_link(a["phone"], a["message"]))]]
        if wa.enabled() and a["phone"] and a["kind"] != "dead":
            rows.append([InlineKeyboardButton("🚀 Auto-send now", callback_data=f"send:{a['id']}")])
        rows.append([InlineKeyboardButton(done_label, callback_data=f"won:{a['id']}"),
                     InlineKeyboardButton("❌ Skip", callback_data=f"skipped:{a['id']}")])
        kb = InlineKeyboardMarkup(rows)
        await bot.send_message(shop_id, text, parse_mode="HTML", reply_markup=kb)
    core.mark_notified(shop_id, [a["id"] for a in acts])
    return len(acts)


# ---------- commands ----------
async def start(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    _shop(update)
    await update.message.reply_text(
        "🙏 Namaste! I'm <b>Revive AI</b> - I find the hidden money in your shop:\n\n"
        "🛠️ Remind old customers when service is due\n"
        "🎯 Tell customers when the item they wanted arrives\n"
        "📦 Clear stock that is stuck on the shelf\n\n" + _help_text(),
        parse_mode="HTML")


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
    n = await send_cards(ctx.bot, shop_id)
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
    await send_cards(ctx.bot, shop_id)


async def want_cmd(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    shop_id = _shop(update)
    p = _parts(ctx, 3)
    if not p:
        await update.message.reply_text("Usage: /want Sita, 9123456789, black jeans 40")
        return
    await update.message.reply_text("🎯 " + core.log_request(shop_id, p[0], p[2], p[1]))
    await send_cards(ctx.bot, shop_id)


async def stock_cmd(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    shop_id = _shop(update)
    p = _parts(ctx, 3)
    if not p:
        await update.message.reply_text("Usage: /stock Black jeans 40, 10, 1299")
        return
    await update.message.reply_text("📦 " + core.add_stock(shop_id, p[0], _num(p[1]), _num(p[2])))
    await send_cards(ctx.bot, shop_id)


# ---------- free text + photos (AI) ----------
async def on_text(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    shop_id = _shop(update)
    if not agent.enabled():
        await update.message.reply_text(_help_text(), parse_mode="HTML")
        return
    await ctx.bot.send_chat_action(shop_id, "typing")
    try:
        reply = await asyncio.to_thread(agent.ask, shop_id, update.message.text)
    except Exception:
        log.exception("agent failed")
        reply = "⚠️ AI is busy right now. Please try again, or use /sale /want /stock."
    await update.message.reply_text(reply)
    await send_cards(ctx.bot, shop_id)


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
    except Exception:
        log.exception("bill failed")
        items = []
    if not items:
        await update.message.reply_text("😕 Couldn't read that bill. Try a clearer photo, or use /stock.")
        return
    lines = [core.add_stock(shop_id, i["item"], _num(i.get("qty"), 1), _num(i.get("price"))) for i in items]
    await update.message.reply_text("✅ Added from bill:\n" + "\n".join("• " + l for l in lines))
    await send_cards(ctx.bot, shop_id)


async def on_voice(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    shop_id = _shop(update)
    if not agent.enabled():
        await update.message.reply_text("🎤 Voice needs a Gemini key. Please type for now.")
        return
    media = update.message.voice or update.message.audio
    if media and media.file_size and media.file_size > 10_000_000:
        await update.message.reply_text("🎤 That voice note is too long. Please keep it under 1 minute.")
        return
    await ctx.bot.send_chat_action(shop_id, "typing")
    try:
        f = await media.get_file()
        data = bytes(await f.download_as_bytearray())
        mime = getattr(media, "mime_type", None) or "audio/ogg"
        reply = await asyncio.to_thread(agent.ask_voice, shop_id, data, mime)
    except Exception:
        log.exception("voice failed")
        reply = "⚠️ Couldn't understand that voice note. Please try again or type it."
    await update.message.reply_text(reply)
    await send_cards(ctx.bot, shop_id)


def _without_send(markup):
    """Remove the Auto-send button after a successful send."""
    if not markup:
        return None
    rows = [[b for b in row if not (b.callback_data or "").startswith("send:")] for row in markup.inline_keyboard]
    return InlineKeyboardMarkup([r for r in rows if r])


async def on_button(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    await q.answer()
    status, aid = q.data.split(":")
    if status == "send":
        a = core.get_action(q.message.chat.id, int(aid))
        if not a or a["status"] != "pending":
            return
        ok, detail = await asyncio.to_thread(wa.send, a["phone"], a["message"])
        note = "\n\n📨 <b>Sent on WhatsApp ✅</b>" if ok else f"\n\n⚠️ <b>Not sent:</b> {html.escape(detail, quote=False)}. Use the WhatsApp button instead."
        await q.edit_message_text(q.message.text_html + note, parse_mode="HTML",
                                  reply_markup=q.message.reply_markup if not ok else _without_send(q.message.reply_markup))
        return
    a = core.set_action(q.message.chat.id, int(aid), status)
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
                await send_cards(ctx.bot, shop_id)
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
    app = Application.builder().token(config.TELEGRAM_TOKEN).build()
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
    app.add_handler(CallbackQueryHandler(on_button))
    app.add_handler(MessageHandler(filters.PHOTO, on_photo))
    app.add_handler(MessageHandler(filters.VOICE | filters.AUDIO, on_voice))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, on_text))
    app.job_queue.run_daily(daily, time=dtime(hour=config.DAILY_HOUR, tzinfo=core.IST))
    # every Sunday 7 PM IST (python-telegram-bot: day 0 = Sunday)
    app.job_queue.run_daily(weekly, time=dtime(hour=19, tzinfo=core.IST), days=(0,))
    return app
