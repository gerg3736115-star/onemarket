"""
OneMarket: Telegram-бот + мини-приложение (один сервис для Railway).
 - /start       -> приветствие и кнопка «Открыть магазин»
 - заказ из мини-приложения -> менеджеру (с @username) и копия покупателю
 - раздаёт webapp/index.html по https (адрес Railway)
"""
import asyncio, html, json, logging, os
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
    "⭐ <b>Telegram Premium</b> — на 1, 3, 6 и 12 месяцев\n"
    "🌟 <b>Telegram Stars</b> — от 50 до 500 звёзд\n"
    "🎮 <b>Пополнение Steam</b> — от $1 до $10\n\n"
    "🎁 В магазине есть <b>колесо удачи</b> — крутите и выигрывайте скидки и бонусные звёзды!\n\n"
    "Как заказать: выберите товар, оформите заказ — менеджер сразу получит его и свяжется с вами "
    "для оплаты и выдачи.\n\n"
    "Нажмите кнопку ниже 👇"
)

def shop_kb() -> ReplyKeyboardMarkup:
    # sendData из мини-приложения работает только с кнопки обычной клавиатуры
    return ReplyKeyboardMarkup(
        keyboard=[[KeyboardButton(text="🛒 Открыть магазин", web_app=WebAppInfo(url=WEBAPP_URL))]],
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
        text += f"\n\n🏷 Скидка: {discount}%"
    if bonus:
        text += f"\n🎁 Бонус: {min(bonus, 100)} Звёзд"
    text += f"\n\n💰 <b>Сумма: {total} ₽</b>"
    return text, total

@dp.message(CommandStart())
async def start(m: Message):
    await m.answer(WELCOME, reply_markup=shop_kb())

@dp.message(F.web_app_data)
async def got_order(m: Message):
    try:
        order = json.loads(m.web_app_data.data)
        body, _ = build_order_text(order)
        num = int(order.get("id") or 0)
    except Exception:
        logging.exception("bad order")
        await m.answer("😕 Не удалось обработать заказ. Попробуйте оформить ещё раз.", reply_markup=shop_kb())
        return

    u = m.from_user
    if u.username:
        who = f"@{u.username}"
    else:
        who = f'<a href="tg://user?id={u.id}">{html.escape(u.full_name)}</a> (username нет)'

    # менеджеру
    await bot.send_message(
        MANAGER_ID,
        f"🛒 <b>Новый заказ #{num}</b>\n\n{body}\n\n👤 Покупатель: {who}\n🆔 ID: <code>{u.id}</code>",
    )
    # покупателю: поздравление + копия заказа
    await m.answer(
        f"🎉 <b>Поздравляем, вы успешно сделали заказ #{num}!</b>\n\n"
        f"Ваш заказ:\n{body}\n\n"
        f"⏳ Ожидайте ответа менеджера — он свяжется с вами в ближайшее время.",
        reply_markup=shop_kb(),
    )

# ---------- веб-сервер для мини-приложения ----------
async def index(_):
    return web.FileResponse(WEBAPP_DIR / "index.html")

async def health(_):
    return web.Response(text="ok")

async def main():
    app = web.Application()
    app.router.add_get("/", index)
    app.router.add_get("/health", health)
    runner = web.AppRunner(app)
    await runner.setup()
    await web.TCPSite(runner, "0.0.0.0", PORT).start()
    logging.info("Web on :%s, WEBAPP_URL=%s", PORT, WEBAPP_URL or "(не задан!)")
    if not WEBAPP_URL:
        logging.warning("WEBAPP_URL пуст: включите домен в Railway или задайте переменную WEBAPP_URL")
    await bot.delete_webhook(drop_pending_updates=False)
    await dp.start_polling(bot)

if __name__ == "__main__":
    asyncio.run(main())
