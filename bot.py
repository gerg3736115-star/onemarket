"""
OneMarket: Telegram-бот + мини-приложение (один сервис для Railway).
 - /start       -> приветствие и кнопка «Открыть магазин»
 - заказ из мини-приложения -> менеджеру (с @username) и копия покупателю
 - раздаёт webapp/index.html по https (адрес Railway)
"""
import asyncio, hashlib, hmac, html, json, logging, os, time
from urllib.parse import parse_qsl
from pathlib import Path

from aiohttp import web
from aiogram import Bot, Dispatcher, F
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode
from aiogram.filters import CommandStart
from aiogram.types import KeyboardButton, Message, ReplyKeyboardMarkup, WebAppInfo

logging.basicConfig(level=logging.INFO)

BOT_TOKEN  = os.environ["BOT_TOKEN"]
MANAGER_ID = int(os.environ["MANAGER_ID"])
PORT       = int(os.environ.get("PORT", 8080))
_domain    = os.environ.get("RAILWAY_PUBLIC_DOMAIN", "")
WEBAPP_URL = os.environ.get("WEBAPP_URL") or (f"https://{_domain}" if _domain else "")
WEBAPP_DIR = Path(__file__).parent / "webapp"

bot = Bot(BOT_TOKEN, default=DefaultBotProperties(parse_mode=ParseMode.HTML))
dp = Dispatcher()

WELCOME = (
    "👋 <b>Добро пожаловать в OneMarket!</b>\n\n"
    "Мы продаём цифровые товары — быстро, удобно и по выгодным ценам:\n\n"
    "⭐ <b>Telegram Premium</b>\n"
    "🌟 <b>Telegram Stars</b>\n"
    "🎮 <b>Пополнение Steam</b>\n\n"
    "🎁 В магазине есть <b>колесо удачи</b> — крутите и выигрывайте скидки и бонусные звёзды!\n\n"
    "Как заказать: выберите товар, оформите заказ — менеджер сразу получит его и свяжется с вами для оплаты и выдачи.\n\n"
    "Нажмите кнопку ниже 👇"
)

def shop_kb() -> ReplyKeyboardMarkup:
    # sendData из мини-приложения работает только с кнопки обычной клавиатуры
    return ReplyKeyboardMarkup(
        keyboard=[[KeyboardButton(text="Открыть магазин", web_app=WebAppInfo(url=WEBAPP_URL))]],
        resize_keyboard=True,
    )

def build_order_text(order: dict) -> tuple[str, int]:
    """Собираем текст заказа заново из позиций (пересчитываем сумму сами)."""
    items = order.get("items") or []
    if not isinstance(items, list) or not items or len(items) > 30:
        raise ValueError("bad items")
    lines, subtotal = [], 0
    for it in items:
        name = str(it["name"])[:80]
        qty = max(1, min(int(it["qty"]), 99))
        price = max(0, int(it["price"]))
        subtotal += price * qty
        lines.append(f"• {html.escape(name)} × {qty} — {price * qty} ₽")
    discount = int(order.get("discount") or 0)
    if discount not in (0, 10, 25):
        discount = 0
    bonus = int(order.get("bonusStars") or 0)
    total = int(subtotal * (100 - discount) / 100 + 0.5)
    text = "<b>Товары:</b>\n" + "\n".join(lines)
    if discount:
        text += f"\n\nСкидка: {discount}%"
    if bonus:
        text += f"\nБонус: {min(bonus, 100)} Звёзд"
    text += f"\n\n<b>Сумма: {total} ₽</b>"
    return text, total

@dp.message(CommandStart())
async def start(m: Message):
    await m.answer(WELCOME, reply_markup=shop_kb())

def check_init_data(init_data: str) -> dict:
    """Проверка подписи Telegram: возвращает данные пользователя или бросает ошибку."""
    pairs = dict(parse_qsl(init_data, keep_blank_values=True))
    got_hash = pairs.pop("hash", "")
    check = "\n".join(f"{k}={v}" for k, v in sorted(pairs.items()))
    secret = hmac.new(b"WebAppData", BOT_TOKEN.encode(), hashlib.sha256).digest()
    calc = hmac.new(secret, check.encode(), hashlib.sha256).hexdigest()
    if not hmac.compare_digest(calc, got_hash):
        raise ValueError("bad signature")
    if time.time() - int(pairs.get("auth_date", 0)) > 86400:
        raise ValueError("expired")
    return json.loads(pairs["user"])

async def process_order(u: dict, order: dict):
    body, _ = build_order_text(order)
    num = int(order.get("id") or 0)
    uid = u["id"]
    if u.get("username"):
        who = f"@{u['username']}"
    else:
        name = html.escape((u.get("first_name", "") + " " + u.get("last_name", "")).strip() or "Покупатель")
        who = f'<a href="tg://user?id={uid}">{name}</a> (username нет)'

    # менеджеру (если не получится — вернём ошибку приложению)
    await bot.send_message(
        MANAGER_ID,
        f"<b>Новый заказ #{num}</b>\n\n{body}\n\nПокупатель: {who}\nID: <code>{uid}</code>",
    )
    # покупателю: поздравление + копия заказа
    try:
        await bot.send_message(
            uid,
            f"<b>Поздравляем, вы успешно сделали заказ #{num}!</b>\n\n"
            f"Ваш заказ:\n{body}\n\n"
            f"Ожидайте ответа менеджера — он свяжется с вами в ближайшее время.",
            reply_markup=shop_kb(),
        )
    except Exception:
        logging.exception("не удалось написать покупателю")

# ---------- веб-сервер для мини-приложения ----------
async def index(_):
    return web.FileResponse(WEBAPP_DIR / "index.html")

async def order_api(request: web.Request):
    try:
        data = await request.json()
        user = check_init_data(data["initData"])
        await process_order(user, data["order"])
        return web.json_response({"ok": True})
    except Exception as e:
        logging.exception("ORDER FAILED (проверьте MANAGER_ID и что менеджер нажал /start у бота)")
        return web.json_response({"ok": False, "error": type(e).__name__}, status=500)

@web.middleware
async def cors(request, handler):
    # нужно, когда магазин лежит на другом домене (например GitHub Pages)
    resp = await handler(request)
    resp.headers["Access-Control-Allow-Origin"] = "*"
    resp.headers["Access-Control-Allow-Methods"] = "POST, OPTIONS"
    resp.headers["Access-Control-Allow-Headers"] = "Content-Type"
    return resp

async def order_options(_):
    return web.Response()

async def health(_):
    return web.Response(text="ok")

async def main():
    app = web.Application(middlewares=[cors])
    app.router.add_get("/", index)
    app.router.add_get("/health", health)
    app.router.add_post("/order", order_api)
    app.router.add_route("OPTIONS", "/order", order_options)
    runner = web.AppRunner(app)
    await runner.setup()
    await web.TCPSite(runner, "0.0.0.0", PORT).start()
    logging.info("Web on :%s, WEBAPP_URL=%s", PORT, WEBAPP_URL or "(не задан!)")
    if not WEBAPP_URL:
        logging.warning("WEBAPP_URL пуст: включите домен в Railway или задайте переменную WEBAPP_URL")
    # самопроверка: дойдёт ли сообщение менеджеру
    try:
        await bot.send_message(MANAGER_ID, "Бот запущен. Заказы будут приходить сюда.")
    except Exception as e:
        logging.error("!!! Не могу написать менеджеру (MANAGER_ID=%s): %s. "
                      "Менеджер должен нажать /start у бота, а ID должен быть числовым.", MANAGER_ID, e)
    await bot.delete_webhook(drop_pending_updates=False)
    await dp.start_polling(bot)

if __name__ == "__main__":
    asyncio.run(main())
