import os
try:
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:
    pass
OWNER_ID = int(os.getenv("OWNER_ID") or 8018644395)   # свой Telegram ID (числом) — или впиши сюда
TOKEN = os.getenv("BOT_TOKEN") or "9288267564:AAFH9bUcogpYSRdPDIrMd9L-Wzn57t_ZV0E"   # токен от @BotFather — или впиши сюда
REF_PERCENT = 15
LIMITS = {"jni": 3, "apk": 1, "ftp": 5, "sql": 3}  # запусков за 24 ч
# id -> (название, цена ₽, цена Stars)
PRODUCTS = {
    "ultra": ("Belyash Bot ULTIMATE", 999, 800),
    "pro": ("Belyash Bot PRO", 399, 320),
}

# Мини-приложение «Бесплатный проект»
WEBAPP_URL = ""      # оставь пустым — адрес подставится автоматически (AUTO_TUNNEL)
AUTO_TUNNEL = False  # туннель Cloudflare не работает на Android (ET_EXEC) — мини-приложение отключено
WEBAPP_PORT = 8080   # локальный порт, на котором бот отдаёт мини-приложение
VIDEO_URL = ""       # ссылка на видео «запуск от А до Я» (кнопка в итоговом сообщении), можно пусто
HELPER_URL = ""      # ссылка на «Спросить помощника», можно пусто

# ── Магазин / оплата ──
KZT_RATE = 6                 # ₸ за 1 ₽ (кнопка Kaspi)
STARS_RATE = 0.7             # ⭐ за 1 ₽ (приватка, пополнение)
RUB_PER_USDT = 95            # курс для Crypto Bot
CRYPTO_TOKEN = ""            # токен Crypto Pay из @CryptoBot → Crypto Pay (пусто = кнопка скрыта)
# Ручная оплата: реквизиты показываются, владелец подтверждает кнопкой. Пусто = кнопки скрыты.
MANUAL_PAY = {}              # {"sbp": ("СБП · QR", "Переведи на карту ... и нажми «Я оплатил»"), "kaspi": ("Kaspi", "...")}
# Приватка: id -> (название, цена ₽, дней; None = навсегда)
PRIVATE = {"1m": ("1 месяц", 500, 30), "3m": ("3 месяца", 1000, 90), "life": ("навсегда", 2500, None)}
PRIVATE_CHANNEL_ID = 0       # id закрытого канала (бот — админ с правом приглашать пользователей)
TOPUP = [100, 300, 500, 1000]  # суммы пополнения баланса, ₽
# ── FAQ / инструменты ──
BASE_APK_URL = ""            # ссылка на базовый APK (кнопка «Получить базовый APK»)
HOSTING_URL = ""             # ссылка на хостинг (кнопка в FAQ)
ADMIN_TABLE, ADMIN_COL, NICK_COL = "accounts", "admin", "name"   # таблица игроков вашего мода для «Выдать админку»

PAY_DM = ""         # оплата лично владельцу в лс (без @). Пусто = обычные способы оплаты в боте
STARS_ON = True     # показывать оплату Telegram Stars (меняется в /admin)
BALANCE_ON = True   # показывать оплату с баланса (меняется в /admin)

# ── Карточка товара (цифры в шапке) ──
RATING, REVIEWS, SERVERS, ONLINE = "4,97", 61, 192, 319
REVIEWS_URL = ""             # ссылка на канал с отзывами (кнопка «Отзывы»), пусто = кнопка скрыта
# ── Поддержка ──
AGREEMENT_URL = ""           # ссылка на пользовательское соглашение
PRIVACY_URL = ""             # ссылка на политику конфиденциальности
GEMINI_KEY = ""              # ключ Google Gemini (aistudio.google.com). Пусто = все вопросы идут владельцу
GEMINI_MODEL = "gemini-2.0-flash"
