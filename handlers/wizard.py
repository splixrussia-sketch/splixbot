"""Мастер «Бесплатный проект»: 6 шагов — сервер, FTP логин/пароль, БД логин/пароль, проверка.

Одно сообщение редактируется от шага к шагу; сообщения пользователя (особенно с паролями) удаляются сразу.
"""
import html
import re
import time

from aiogram import Router, F
from aiogram.dispatcher.event.bases import SkipHandler
from aiogram.exceptions import TelegramBadRequest
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import Message, CallbackQuery
from database import db, add_job
from keyboards import ik, MENU_LAYOUT
from loader import bot
from texts import T

router = Router()


class WZ(StatesGroup):
    input = State()


SERVER_RE = re.compile(r"^(?:\d{1,3}(?:\.\d{1,3}){3}|[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)+):\d{2,5}$")


def chk_server(v):
    return None if SERVER_RE.match(v) else "Нужен адрес с портом: 185.207.214.14:4233"


def chk_login(v):
    return None if re.match(r"^\S{1,64}$", v) else "Логин — одним словом, без пробелов (до 64 символов)"


def chk_pass(v):
    return None if 1 <= len(v) <= 128 else "Пароль должен быть от 1 до 128 символов"


# key, заголовок, подзаголовок, подпись поля, проверка, секрет?, (заголовок подсказки, текст подсказки, пример)
STEPS = [
    ("server", "Сервер", "Куда будут подключаться игроки", "Адрес сервера с портом", chk_server, False,
     ("Где взять адрес",
      "Открой свой сервер на хостинге. На главной странице найди строку «Адрес» и скопируй её целиком вместе с портом.",
      "Статус   Запущен\nАдрес    185.207.214.14:4233\nСлоты    50")),
    ("ftp_login", "FTP логин", "Доступ по FTP, чтобы бот залил файлы на сервер", "Логин от FTP", chk_login, False,
     ("Где взять FTP логин",
      "В панели хостинга открой раздел FTP — логин указан там вместе с адресом и портом FTP.", None)),
    ("ftp_pass", "FTP пароль", "Пароль от того же FTP-доступа", "Пароль от FTP", chk_pass, True,
     ("Где взять FTP пароль",
      "Пароль задаётся в разделе FTP в панели хостинга. Если забыл — сбрось и задай новый.", None)),
    ("db_login", "БД логин", "Логин от базы данных MySQL", "Логин от базы данных", chk_login, False,
     ("Где взять логин БД",
      "В панели хостинга открой раздел MySQL — логин и название базы указаны там.", None)),
    ("db_pass", "БД пароль", "Пароль от базы данных MySQL", "Пароль от базы данных", chk_pass, True,
     ("Где взять пароль БД",
      "Пароль задаётся в разделе MySQL в панели хостинга. Если забыл — сбрось и задай новый.", None)),
]
N = len(STEPS) + 1          # последний шаг — проверка
MENU_TEXTS = {t for row in MENU_LAYOUT for t in row}


def render(d, error=None):
    i, vals = d["step"], d["vals"]
    srv = vals.get("server")
    out = "🗂 <b>МОЙ ПРОЕКТ</b>" + (f"\n<code>{html.escape(srv)}</code>" if srv else "")
    out += f"\n<code>{'▰' * (i + 1)}{'▱' * (N - i - 1)}</code>  <b>{i + 1}/{N}</b>\n\n<i>Шаг {i + 1} из {N}</i>\n"
    if i < len(STEPS):
        _, title, sub, label, _, secret, (ht, htxt, ex) = STEPS[i]
        out += f"<b>{title}</b>\n{sub}\n\n🟡 <b>Нужно</b>\n✏️ {label}"
        if secret:
            out += "\n🔐 <i>Сообщение с паролем удалю сразу.</i>"
        if error:
            out += f"\n\n🔴 <b>{html.escape(error)}</b>"
        out += f"\n\n<blockquote>❓ <b>{ht}</b>\n{htxt}"
        if ex:
            out += f"\n<code>{ex}</code>"
        out += "</blockquote>"
    else:
        mask = lambda v: "•" * min(len(v), 8) if v else "—"
        out += ("<b>Проверка</b>\nВсё верно? Нажми «Создать проект».\n\n🟢 <b>Готово</b>\n\n"
                f"<blockquote>Сервер  <code>{html.escape(vals.get('server', '—'))}</code>\n"
                f"FTP логин  <code>{html.escape(vals.get('ftp_login', '—'))}</code>\n"
                f"FTP пароль  {mask(vals.get('ftp_pass', ''))}\n"
                f"БД логин  <code>{html.escape(vals.get('db_login', '—'))}</code>\n"
                f"БД пароль  {mask(vals.get('db_pass', ''))}</blockquote>")
    return out


def keyboard(i):
    if i >= len(STEPS):
        return ik([("✅ Создать проект", "wz:ok")], [("🔄 Заполнить заново", "wz:redo")],
                  [("◀️ Назад", "wz:back")], [("❌ Отмена", "wz:cancel")])
    rows = []
    if i == 0:
        rows.append([("🛒 Сервера ещё нет? Где взять", "wz:host")])
    if i > 0:
        rows.append([("◀️ Назад", "wz:back")])
    rows.append([("❌ Отмена", "wz:cancel")])
    return ik(*rows)


async def draw(d, error=None):
    try:
        await bot.edit_message_text(render(d, error), chat_id=d["chat"], message_id=d["mid"],
                                    reply_markup=keyboard(d["step"]))
    except TelegramBadRequest:
        pass


async def fresh(c: CallbackQuery, state: FSMContext):
    d = await state.get_data()
    if "step" not in d:
        await c.answer("Форма устарела — открой мастер заново", show_alert=True)
        return None
    return d


# ───────────── старт ─────────────
@router.callback_query(F.data == "wizard")
async def start_wizard(c: CallbackQuery, state: FSMContext):
    d = {"step": 0, "vals": {}}
    msg = await c.message.answer(render(d), reply_markup=keyboard(0))
    d.update(chat=msg.chat.id, mid=msg.message_id)
    await state.set_state(WZ.input)
    await state.set_data(d)
    await c.answer()


# ───────────── пользователь нажал кнопку меню / команду — форма отменяется ─────────────
@router.message(WZ.input, F.text & (F.text.in_(MENU_TEXTS) | F.text.startswith("/")))
async def leave(m: Message, state: FSMContext):
    d = await state.get_data()
    await state.clear()
    try:
        await bot.edit_message_text(T("wizard_cancel"), chat_id=d["chat"], message_id=d["mid"])
    except Exception:
        await m.answer(T("wizard_cancel"))
    raise SkipHandler            # сама кнопка меню отработает дальше как обычно


# ───────────── ввод значения ─────────────
@router.message(WZ.input, F.text)
async def got_value(m: Message, state: FSMContext):
    if await state.get_state() is None:      # форма только что отменена (нажали кнопку меню)
        raise SkipHandler
    d = await state.get_data()
    try:
        await m.delete()
    except TelegramBadRequest:
        pass
    if "step" not in d or d["step"] >= len(STEPS):
        return
    key, _, _, _, check, _, _ = STEPS[d["step"]]
    v = m.text.strip()
    err = check(v)
    if err:
        await draw(d, err)
        return
    d["vals"][key] = v
    d["step"] += 1
    await state.set_data(d)
    await draw(d)


# ───────────── кнопки ─────────────
@router.callback_query(F.data == "wz:back")
async def back(c: CallbackQuery, state: FSMContext):
    d = await fresh(c, state)
    if not d: return
    d["step"] = max(0, d["step"] - 1)
    await state.set_data(d); await draw(d); await c.answer()


@router.callback_query(F.data == "wz:redo")
async def redo(c: CallbackQuery, state: FSMContext):
    d = await fresh(c, state)
    if not d: return
    d["step"], d["vals"] = 0, {}
    await state.set_data(d); await draw(d); await c.answer()


@router.callback_query(F.data == "wz:host")
async def host(c: CallbackQuery):
    await c.message.answer(T("wizard_host")); await c.answer()


@router.callback_query(F.data == "wz:cancel")
async def cancel(c: CallbackQuery, state: FSMContext):
    await state.clear()
    try:
        await c.message.edit_text(T("wizard_cancel"))
    except TelegramBadRequest:
        pass
    await c.answer()


@router.callback_query(F.data == "wz:ok")
async def ok(c: CallbackQuery, state: FSMContext):
    d = await fresh(c, state)
    if not d: return
    v = d["vals"]
    if len(v) < len(STEPS):
        await c.answer("Заполни все шаги", show_alert=True); return
    db.execute("INSERT OR REPLACE INTO wizard_data(user, server, ftp_login, ftp_pass, db_login, db_pass, created) "
               "VALUES(?,?,?,?,?,?,?)",
               (c.from_user.id, v["server"], v["ftp_login"], v["ftp_pass"], v["db_login"], v["db_pass"], time.time()))
    db.commit()
    add_job(c.from_user.id, "setup")          # worker.py подхватит задачу
    await state.clear()
    try:
        await c.message.edit_text(T("wizard_done"))
    except TelegramBadRequest:
        pass
    await c.answer()
