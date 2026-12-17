"""Поддержка: FAQ, вопрос владельцу (с ответом прямо в чат), /support и /paysupport."""
import html, base64, re
import aiohttp
from aiogram import Router, F
from aiogram.dispatcher.event.bases import SkipHandler
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import Message, CallbackQuery
import config
from database import db
from faqdata import FAQ
from keyboards import ik, MENU_LAYOUT
from texts import T
from media import send_photo
from loader import bot
from faqdata import FAQ as _FAQ

router = Router()
MENU_TEXTS = {t for row in MENU_LAYOUT for t in row}
NAV = [[("Назад", "cancel")]]


class Ask(StatesGroup):
    msg = State()


def helper_btn():
    return ("Не помогло — спросить помощника", "url:" + config.HELPER_URL) if config.HELPER_URL \
        else ("Не помогло — спросить помощника", "ask:owner")


def extra_btn(kind):
    return {
        "video": ("Видео: запуск от А до Я", "url:" + config.VIDEO_URL) if config.VIDEO_URL else None,
        "upload": ("Загрузить на сервер", "t:ftp"),
        "sql": ("Загрузить на сервер", "t:sql"),
        "apk": ("Получить базовый APK", "url:" + config.BASE_APK_URL) if config.BASE_APK_URL else None,
        "admin": ("Выдать админку", "t:admin"),
        "host": ("Хостинг", "url:" + config.HOSTING_URL) if config.HOSTING_URL else None,
        "owner": ("Написать владельцу", "ask:owner"),
        "tools": ("К инструментам", "t:menu"),
        "shop": ("Магазин", "open_shop"),
    }.get(kind)


def faq_list_kb():
    rows = [[(t, f"faq:{i}")] for i, (_, t, _, _) in enumerate(FAQ)]
    return ik(*rows, [("Задать свой вопрос", "ask:owner")], [("Назад", "cancel")])


def docs():
    ag = f'<a href="{config.AGREEMENT_URL}">соглашение</a>' if config.AGREEMENT_URL else "соглашение"
    pr = f'<a href="{config.PRIVACY_URL}">политика конфиденциальности</a>' if config.PRIVACY_URL else "политика конфиденциальности"
    return {"agreement": ag, "privacy": pr}


@router.message(F.text == "Поддержка")
@router.message(Command("support"))
async def support(m: Message, state: FSMContext):
    await state.set_state(Ask.msg)          # следующее сообщение — вопрос
    await send_photo(m, "support.jpg", T("support", **docs()),
                     ik([("ℹ️ Частые вопросы", "faq")], [("🤖 Настройки ИИ", "ai:set")]))


@router.message(Command("paysupport"))
async def paysupport(m: Message, state: FSMContext):
    await state.set_state(Ask.msg)
    await m.answer(T("ask_owner"), reply_markup=ik(*NAV))


@router.callback_query(F.data == "faq")
async def faq(c: CallbackQuery):
    await c.message.answer(T("faq"), reply_markup=faq_list_kb()); await c.answer()


@router.callback_query(F.data.startswith("faq:"))
async def faq_item(c: CallbackQuery):
    i = int(c.data[4:])
    rows = [[b] for b in (extra_btn(k) for k in FAQ[i][3]) if b]
    rows += [[helper_btn()], [("Все вопросы", "faq")]]
    await c.message.answer(T(f"faq_{i}"), reply_markup=ik(*rows)); await c.answer()


# ───────── вопрос владельцу ─────────
@router.callback_query(F.data == "ask:owner")
async def ask(c: CallbackQuery, state: FSMContext):
    await state.set_state(Ask.msg)
    await c.message.answer(T("ask_owner"), reply_markup=ik(*NAV)); await c.answer()


@router.message(Ask.msg, F.text & (F.text.in_(MENU_TEXTS) | F.text.startswith("/")))
async def leave(m: Message, state: FSMContext):
    await state.clear()
    raise SkipHandler


# ───────── ИИ-помощник (Google Gemini) ─────────
LAST_Q: dict[int, Message] = {}


def consent(uid) -> bool:
    r = db.execute("SELECT ok FROM ai_consent WHERE user=?", (uid,)).fetchone()
    return bool(r and r[0])


def ai_kb(uid):
    on = consent(uid)
    return ik([("🚫 Выключить помощника" if on else "✅ Включить помощника", "ai:off" if on else "ai:on")],
              [("Назад", "cancel")])


@router.callback_query(F.data == "ai:set")
async def ai_set(c: CallbackQuery):
    await c.message.answer(T("ai_settings", state="включён" if consent(c.from_user.id) else "выключен"),
                           reply_markup=ai_kb(c.from_user.id)); await c.answer()


@router.callback_query(F.data.in_({"ai:on", "ai:off"}))
async def ai_toggle(c: CallbackQuery):
    db.execute("INSERT INTO ai_consent(user, ok) VALUES(?,?) ON CONFLICT(user) DO UPDATE SET ok=excluded.ok",
               (c.from_user.id, 1 if c.data == "ai:on" else 0)); db.commit()
    await c.message.edit_text(T("ai_settings", state="включён" if c.data == "ai:on" else "выключен"),
                              reply_markup=ai_kb(c.from_user.id))
    await c.answer("Готово")


def _kb_text():
    return "\n\n".join(f"{t}: {re.sub('<[^>]+>', '', a)}" for _, t, a, _ in _FAQ)


async def gemini(m: Message) -> str | None:
    """Ответ помощника или None, если не получилось (тогда вопрос уйдёт владельцу)."""
    if not config.GEMINI_KEY:
        return None
    parts = []
    if m.photo:
        buf = await bot.download(m.photo[-1])
        parts.append({"inline_data": {"mime_type": "image/jpeg", "data": base64.b64encode(buf.read()).decode()}})
    q = m.text or m.caption or "Помоги разобраться со скриншотом."
    parts.append({"text": q})
    body = {"system_instruction": {"parts": [{"text":
            "Ты помощник поддержки BELYASH BOT: бот, который собирает проекты Black Russia под сервер владельца. "
            "Отвечай кратко, по-русски, простым текстом без разметки. Опирайся на базу знаний ниже. "
            "Если не уверен — честно скажи и предложи написать владельцу.\n\nБАЗА ЗНАНИЙ:\n" + _kb_text()}]},
            "contents": [{"role": "user", "parts": parts}]}
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{config.GEMINI_MODEL}:generateContent"
    try:
        async with aiohttp.ClientSession() as ses:
            async with ses.post(url, params={"key": config.GEMINI_KEY}, json=body,
                                timeout=aiohttp.ClientTimeout(total=40)) as r:
                data = await r.json()
        return data["candidates"][0]["content"]["parts"][0]["text"].strip() or None
    except Exception:
        return None


@router.message(Ask.msg, F.text | F.photo | F.document)
async def got_question(m: Message, state: FSMContext):
    if consent(m.from_user.id) and config.GEMINI_KEY:
        wait = await m.answer("⏳ Думаю над ответом…")
        ans = await gemini(m)
        try:
            await wait.delete()
        except Exception:
            pass
        if ans:
            LAST_Q[m.from_user.id] = m
            await m.answer(ans[:4000], parse_mode=None,
                           reply_markup=ik([("Не помогло — написать владельцу", "ai:fwd")]))
            return
    await send_to_owner(m, state)


@router.callback_query(F.data == "ai:fwd")
async def ai_forward(c: CallbackQuery, state: FSMContext):
    q = LAST_Q.pop(c.from_user.id, None)
    if not q:
        await c.answer("Напиши вопрос ещё раз", show_alert=True); return
    await send_to_owner(q, state)
    await c.answer()


async def send_to_owner(m: Message, state: FSMContext):
    u = m.from_user
    head = await m.bot.send_message(
        config.OWNER_ID, f"💬 Вопрос от <b>{html.escape(u.full_name)}</b> "
                         f"(<code>{u.id}</code>{' @' + u.username if u.username else ''})\nОтветь реплаем на это сообщение.")
    cp = await m.copy_to(config.OWNER_ID)
    for mid in (head.message_id, cp.message_id):
        db.execute("INSERT OR REPLACE INTO support_map(mid, user) VALUES(?,?)", (mid, u.id))
    db.commit()
    await m.answer(T("ask_sent"))


@router.message(F.from_user.id == config.OWNER_ID, F.reply_to_message)
async def owner_reply(m: Message):
    r = db.execute("SELECT user FROM support_map WHERE mid=?", (m.reply_to_message.message_id,)).fetchone()
    if not r:
        raise SkipHandler
    await m.copy_to(r[0])
    await m.answer("✅ Отправлено")
