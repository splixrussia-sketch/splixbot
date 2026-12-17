"""Система премиум-эмодзи (перенесена из Belyash Bot).

Эмодзи в ТЕКСТАХ: обычный эмодзи заменяется на премиум во всех сообщениях бота (EMOJI_TXT).
Эмодзи на КНОПКАХ: значок слева от текста кнопки (EMOJI_BTN, ключ = callback_data / "r:Текст" / "url:Текст").
ID хранятся в emoji.json. Нужен Telegram Premium у ВЛАДЕЛЬЦА бота.
"""
import json
import re

from config import PRODUCTS

EMOJI_FILE = "emoji.json"
USE_CUSTOM_EMOJI = True     # премиум-эмодзи (нужен Telegram Premium у ВЛАДЕЛЬЦА бота)
USE_BUTTON_STYLES = True    # цвета кнопок
DEFAULT_STYLE = "primary"   # все inline-кнопки синие ("" — без цвета)
STYLES = {"cancel": "danger", "wizard": "success", "wz:ok": "success", "wz:cancel": "danger",
          "wz:back": "", "wz:redo": "", "buy:*": "", "buy:ultra": "success", "buy:pro": "primary",
          "pay:stars:*": "success", "open_shop:g": "success", "t:*": "success", "t:menu": "primary",  # "" — кнопка без цвета
          "adm:*": "", "bc:*": "", "ug:*": "", "ub": "", "te:*": "", "tw:*": "", "tz:*": "",
          "emt:*": "", "emb:*": "", "ems:*": ""}

KNOWN_KEYS = [   # ключи кнопок для назначения эмодзи
    # нижнее меню
    "r:Магазин", "r:Бесплатный проект", "r:Собрать проект", "r:Мои проекты",
    "r:Поддержка", "r:Инструменты", "r:Партнёрка",
    # inline-кнопки
    "buy:*", *[f"buy:{k}" for k in PRODUCTS],
    "diff", "balance", "open_shop", "open_shop:g", "menu", "ai:set", "feat:*", "faq", "wizard", "cancel", "t:menu", "wz:*", "wz:ok", "wz:back", "wz:host", "wz:redo", "wz:cancel",
    "t:*", "t:apk", "t:ftp", "t:admin", "t:jni", "t:tasks",
    "url:Отправить другу",
    # админ-панель
    "adm:*", "adm:stats", "adm:bc", "adm:user", "adm:emoji", "adm:texts", "adm:close", "adm:menu",
]


# ---------------- JSON storage ----------------
def load_json(path, default):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return default


def save_json(path, data):
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)


_e = load_json(EMOJI_FILE, {})
if "buttons" in _e or "text" in _e:
    EMOJI_BTN, EMOJI_TXT = _e.get("buttons", {}), _e.get("text", {})
else:
    EMOJI_BTN, EMOJI_TXT = _e, {}      # старый формат (только кнопки)

_TXT_RE = None


def rebuild_txt():
    global _TXT_RE
    keys = sorted(EMOJI_TXT, key=len, reverse=True)
    _TXT_RE = re.compile("|".join(re.escape(k) + "\ufe0f?" for k in keys)) if keys else None


def emoji_save():
    save_json(EMOJI_FILE, {"buttons": EMOJI_BTN, "text": EMOJI_TXT})
    rebuild_txt()


rebuild_txt()


def emj(t):
    """подменяет обычные эмодзи в тексте на премиум (по таблице EMOJI_TXT)"""
    if not _TXT_RE or "<tg-emoji" in t:
        return t

    def r(m):
        eid = EMOJI_TXT.get(m.group().replace("\ufe0f", ""))
        return f'<tg-emoji emoji-id="{eid}">{m.group()}</tg-emoji>' if eid else m.group()
    return _TXT_RE.sub(r, t)


# ---------------- кнопки ----------------
def strip_lead(t):
    """'🔥 Текст' -> 'Текст'"""
    return re.sub(r"^[^\w«(@]+\s*", "", t) or t


def lookup(table, key):
    """точный ключ, затем маски: adm:stats -> adm:*"""
    if key in table:
        return table[key]
    parts = key.split(":")
    for i in range(len(parts) - 1, 0, -1):
        k = ":".join(parts[:i]) + ":*"
        if k in table:
            return table[k]
    return None


def btn_extra(key, text, inline=False):
    kw = {}
    eid = lookup(EMOJI_BTN, key) if USE_CUSTOM_EMOJI else None
    if USE_CUSTOM_EMOJI and not eid and EMOJI_TXT:
        # если эмодзи в начале текста кнопки задан как премиум для текстов — берём его и для кнопки
        mm = re.match(r"^(\S+)\s", text)
        if mm and not re.search(r"\w", mm.group(1)):
            eid = EMOJI_TXT.get(mm.group(1).replace("\ufe0f", ""))
    if eid:
        kw["icon_custom_emoji_id"] = eid
        text = strip_lead(text)
    st = lookup(STYLES, key) if USE_BUTTON_STYLES else None
    if st is None and inline and USE_BUTTON_STYLES:
        st = DEFAULT_STYLE
    if st:
        kw["style"] = st
    return text, kw
