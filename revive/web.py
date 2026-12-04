"""Website: landing page + each shop's private dashboard. Also starts the Telegram bot."""
import logging
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Form, Request
from fastapi.responses import RedirectResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

from . import agent, config, core, db, tg, wa
from .bot import build_bot

log = logging.getLogger("revive.web")
HERE = Path(__file__).parent
COOKIE = "revive_token"


@asynccontextmanager
async def lifespan(app: FastAPI):
    db.init()
    log.info("Database: %s", "Postgres (permanent)" if db.IS_PG else "SQLite file (resets on free hosting)")
    bot = build_bot()
    if bot:
        await bot.initialize()
        await bot.start()
        await bot.updater.start_polling(drop_pending_updates=True)
        log.info("Telegram bot is running.")
    yield
    if bot:
        await bot.updater.stop()
        await bot.stop()
        await bot.shutdown()
    db.close()


app = FastAPI(title="Revive AI", lifespan=lifespan)
app.mount("/static", StaticFiles(directory=HERE / "static"), name="static")
templates = Jinja2Templates(directory=HERE / "templates")
templates.env.globals.update(rupees=core.rupees, wa_link=core.wa_link, config=config)


def _set_login(resp, token: str, max_age: int):
    resp.set_cookie(COOKIE, token, max_age=max_age, httponly=True, samesite="lax",
                    secure=config.PUBLIC_URL.startswith("https"))


def _shop(request: Request):
    return core.shop_by_token(request.cookies.get(COOKIE))


def _home(anchor: str = "") -> RedirectResponse:
    return RedirectResponse("/" + (f"#{anchor}" if anchor else ""), status_code=303)


@app.get("/")
def home(request: Request):
    shop = _shop(request)
    if not shop:
        return templates.TemplateResponse(request, "landing.html", {"ai": agent.enabled()})
    sid = shop["id"]
    return templates.TemplateResponse(request, "dashboard.html", {
        "shop": shop,
        "demo": sid == core.DEMO_ID,
        "s": core.stats(sid),
        "actions": core.pending_actions(sid),
        "stock": core.list_stock(sid),
        "requests": core.list_requests(sid),
        "sales": core.list_sales(sid),
        "dead_days": config.DEAD_DAYS,
    })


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
    if shop := _shop(request):
        core.set_action(shop["id"], action_id, status)
    return _home("actions")


@app.get("/health")
def health():
    return {"ok": True, "bot": bool(config.TELEGRAM_TOKEN), "ai": agent.enabled(),
            "db": "postgres" if db.IS_PG else "sqlite", "whatsapp_auto": wa.enabled()}
