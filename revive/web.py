"""Website: landing page + each shop's private dashboard. Also starts the Telegram bot."""
import logging
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Form, Request
import csv
import io
import json

from fastapi.responses import JSONResponse, RedirectResponse, Response
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

from . import agent, config, core, db, demo as demo_mod, tg, wa
from .bot import build_bot

log = logging.getLogger("revive.web")
HERE = Path(__file__).parent
COOKIE = "revive_token"


async def _keep_awake():
    """Ping our own public address every 10 min so Render's free server doesn't fall asleep."""
    import asyncio, httpx
    while True:
        await asyncio.sleep(600)
        try:
            async with httpx.AsyncClient(timeout=20) as c:
                await c.get(config.PUBLIC_URL + "/health")
        except Exception:
            pass


@asynccontextmanager
async def lifespan(app: FastAPI):
    import asyncio
    db.init()
    if config.PUBLIC_URL.startswith("https"):
        keep = asyncio.create_task(_keep_awake())
    log.info("Database: %s", "Postgres (permanent)" if db.IS_PG else "SQLite file (resets on free hosting)")
    bot = build_bot()
    if bot:
        await bot.initialize()
        await bot.start()
        await bot.updater.start_polling(drop_pending_updates=True)
        log.info("Telegram bot is running.")
    yield
    if config.PUBLIC_URL.startswith("https"):
        keep.cancel()
    if bot:
        await bot.updater.stop()
        await bot.stop()
        await bot.shutdown()
    db.close()


class CachedStatic(StaticFiles):
    async def get_response(self, path, scope):
        r = await super().get_response(path, scope)
        r.headers["Cache-Control"] = "public, max-age=86400"
        return r


app = FastAPI(title="Revive AI", lifespan=lifespan)
app.add_middleware(GZipMiddleware, minimum_size=800)


@app.middleware("http")
async def timing(request: Request, call_next):
    import time as _t
    t0 = _t.perf_counter()
    resp = await call_next(request)
    ms = (_t.perf_counter() - t0) * 1000
    resp.headers["Server-Timing"] = f"app;dur={ms:.0f}"
    if ms > 800:
        log.warning("SLOW %s %s took %.0f ms", request.method, request.url.path, ms)
    return resp
app.mount("/static", CachedStatic(directory=HERE / "static"), name="static")
templates = Jinja2Templates(directory=HERE / "templates")
templates.env.globals.update(rupees=core.rupees, wa_link=core.wa_link, config=config, fmt_day=core._fmt_day)


def _set_login(resp, token: str, max_age: int):
    resp.set_cookie(COOKIE, token, max_age=max_age, httponly=True, samesite="lax",
                    secure=config.PUBLIC_URL.startswith("https"))


def _shop(request: Request):
    return core.shop_by_token(request.cookies.get(COOKIE))


def _home(anchor: str = "") -> RedirectResponse:
    return RedirectResponse("/" + (f"#{anchor}" if anchor else ""), status_code=303)


def _ctx(shop):
    with db.conn():           # ONE database connection for the whole page (much faster)
        return _ctx_inner(shop)


def _ctx_inner(shop):
    sid = shop["id"]
    isdemo = core.is_demo(sid)
    chart = {"weeks": core.weekly_revived(sid)}
    return {
        "shop": shop, "demo": isdemo, "sid": sid,
        
        "s": core.stats(sid),
        "actions": core.pending_actions(sid),
        "stock": core.list_stock(sid),
        "requests": core.list_requests(sid),
        "sales": core.list_sales(sid),
        "chart_json": json.dumps(chart),
        "dead_days": config.DEAD_DAYS,
        "bot_username": config.BOT_USERNAME,
    }


@app.get("/")
def home(request: Request):
    shop = _shop(request)
    if not shop:
        return templates.TemplateResponse(request, "landing.html", {"ai": agent.enabled()})
    return templates.TemplateResponse(request, "dashboard.html", _ctx(shop))


@app.get("/api/stats")
def api_stats(request: Request):
    shop = _shop(request)
    if not shop:
        return JSONResponse({"error": "login"}, status_code=401)
    sid = shop["id"]
    with db.conn():
        return {"stats": core.stats(sid), "weeks": core.weekly_revived(sid), "pending": len(core.pending_actions(sid))}


@app.get("/export/{what}.csv")
def export(request: Request, what: str):
    shop = _shop(request)
    data = core.export_rows(shop["id"], what) if shop else None
    if not data:
        return Response("Not found", status_code=404)
    out = io.StringIO()
    w = csv.writer(out)
    w.writerow(data[0])
    w.writerows(data[1])
    return Response("\ufeff" + out.getvalue(), media_type="text/csv",
                    headers={"Content-Disposition": f"attachment; filename=revive-{what}.csv"})


@app.get("/login")
def login(token: str = ""):
    resp = RedirectResponse("/", status_code=303)
    if core.shop_by_token(token):
        _set_login(resp, token, 60 * 60 * 24 * 90)
    return resp


def _parse_id(s: str):
    s = (s or "").strip()
    return int(s) if s.isdigit() and len(s) < 19 else None


@app.get("/signin")
def signin_page(request: Request):
    return templates.TemplateResponse(request, "signin.html", {"step": "id", "msg": "", "sid": ""})


@app.post("/signin/send")
def signin_send(request: Request, shop_id: str = Form("")):
    sid = _parse_id(shop_id)
    msg = "If this ID is registered, a 6-digit code was sent to your Telegram."
    if sid:
        code, err = core.otp_create(sid)
        if code:
            tg.send(sid, f"🔐 Your Revive AI login code: {code}\nValid for 5 minutes. Don't share it with anyone.")
        elif err == "wait":
            msg = "A code was sent just now. Please wait 30 seconds before asking again."
    return templates.TemplateResponse(request, "signin.html", {"step": "code", "msg": msg, "sid": sid or shop_id})


@app.post("/signin/verify")
def signin_verify(request: Request, shop_id: str = Form(""), code: str = Form("")):
    sid = _parse_id(shop_id)
    token = core.otp_verify(sid, code) if sid else None
    if not token:
        return templates.TemplateResponse(request, "signin.html",
                                          {"step": "code", "msg": "Wrong or expired code. Try again.", "sid": shop_id},
                                          status_code=400)
    resp = RedirectResponse("/", status_code=303)
    _set_login(resp, token, 60 * 60 * 24 * 90)
    return resp


@app.get("/demo")
def demo():
    token = core.seed_demo()
    resp = RedirectResponse("/", status_code=303)
    _set_login(resp, token, 60 * 60 * 2)
    return resp


@app.post("/demo/simulate/{what}")
def demo_simulate(request: Request, what: str):
    shop = _shop(request)
    if not shop or not core.is_demo(shop["id"]):
        return JSONResponse({"error": "demo only"}, status_code=403)
    msg = demo_mod.simulate(shop["id"], what)
    return {"message": msg, "pending": len(core.pending_actions(shop["id"]))}


@app.get("/logout")
def logout():
    resp = RedirectResponse("/", status_code=303)
    resp.delete_cookie(COOKIE)
    return resp


@app.post("/sale")
def add_sale(request: Request, customer: str = Form(...), product: str = Form(...), phone: str = Form(""),
             amount: int = Form(0), service_days: int = Form(0), service_charge: int = Form(0)):
    if shop := _shop(request):
        core.log_sale(shop["id"], customer, product, phone, amount, service_days, service_charge)
    return _home("sales")


@app.post("/request")
def add_request(request: Request, customer: str = Form(...), item: str = Form(...), phone: str = Form("")):
    if shop := _shop(request):
        core.log_request(shop["id"], customer, item, phone)
    return _home("requests")


@app.post("/stock")
def add_stock(request: Request, item: str = Form(...), qty: int = Form(...), price: int = Form(...)):
    if shop := _shop(request):
        core.add_stock(shop["id"], item, qty, price)
    return _home("stock")


@app.post("/check")
def check(request: Request):
    if shop := _shop(request):
        core.run_check(shop["id"])
    return _home("actions")


@app.post("/action/{action_id}/{status}")
def action(request: Request, action_id: int, status: str):
    shop = _shop(request)
    a = core.set_action(shop["id"], action_id, status) if shop else None
    if request.headers.get("x-requested-with") == "fetch":
        if not a:
            return JSONResponse({"ok": False}, status_code=404)
        with db.conn():
            return {"ok": True, "status": a["status"], "value": a["value"], "stats": core.stats(shop["id"]),
                    "weeks": core.weekly_revived(shop["id"])}
    return _home("actions")


@app.get("/health")
def health():
    return {"ok": True, "bot": bool(config.TELEGRAM_TOKEN), "ai": agent.enabled(),
            "db": "postgres" if db.IS_PG else "sqlite", "whatsapp_auto": wa.enabled(),
            "models": agent.MODELS if agent.enabled() else []}
