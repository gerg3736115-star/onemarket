# OneMarket — бот + мини-приложение (Railway)

## Деплой
1. Залей папку в GitHub-репозиторий → Railway → New Project → Deploy from GitHub.
2. Variables: `BOT_TOKEN`, `MANAGER_ID` (числовой ID менеджера, узнать в @userinfobot).
3. Settings → Networking → **Generate Domain** (получишь https-адрес). Он подставится сам
   (`RAILWAY_PUBLIC_DOMAIN`); если нет — добавь переменную `WEBAPP_URL` с этим адресом.
4. Менеджер один раз нажимает /start у бота — иначе бот не сможет ему писать.
5. Открой бота → /start → кнопка «Открыть магазин».

Файлы: `bot.py` (бот + сервер), `webapp/index.html` (магазин), `requirements.txt`, `Procfile`.
