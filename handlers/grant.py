"""Инструменты → Админка: выдать 13 уровень нику через доступы MySQL (пароль не сохраняется)."""
import asyncio, re
from aiogram import Router, F
from aiogram.dispatcher.event.bases import SkipHandler
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import Message, CallbackQuery
import config
from keyboards import ik, MENU_LAYOUT
from texts import T

router = Router()
MENU_TEXTS = {t for row in MENU_LAYOUT for t in row}
NAV = [[("К инструментам", "t:menu")], [("Отмена", "cancel")]]
NICK = re.compile(r"^[A-Za-z][A-Za-z0-9]*_[A-Za-z][A-Za-z0-9]*$")
IDENT = re.compile(r"^[A-Za-z0-9_]+$")


class G(StatesGroup):
    db = State()
    nick = State()


def do_grant(host, port, user, pw, dbname, nick):
    import pymysql
    for ident in (config.ADMIN_TABLE, config.ADMIN_COL, config.NICK_COL):
        assert IDENT.match(ident), "Неверные имена таблицы или колонок в config.py"
    con = pymysql.connect(host=host, port=port, user=user, password=pw, database=dbname, connect_timeout=10)
    try:
        with con.cursor() as cur:
            n = cur.execute(f"UPDATE `{config.ADMIN_TABLE}` SET `{config.ADMIN_COL}`=%s WHERE `{config.NICK_COL}`=%s", (13, nick))
        con.commit()
        return n
    finally:
        con.close()


@router.callback_query(F.data == "t:admin")
async def start(c: CallbackQuery, state: FSMContext):
    await state.clear()
    await c.message.answer(T("grant"), reply_markup=ik([("Ввести доступы MySQL", "g:db")], *NAV)); await c.answer()


@router.callback_query(F.data == "g:db")
async def ask_db(c: CallbackQuery, state: FSMContext):
    await state.set_state(G.db)
    await c.message.answer(T("mysql"), reply_markup=ik(*NAV)); await c.answer()


@router.message(G.db, F.text & (F.text.in_(MENU_TEXTS) | F.text.startswith("/")))
@router.message(G.nick, F.text & (F.text.in_(MENU_TEXTS) | F.text.startswith("/")))
async def leave(m: Message, state: FSMContext):
    await state.clear()
    raise SkipHandler


@router.message(G.db, F.text)
async def got_db(m: Message, state: FSMContext):
    try:
        await m.delete()                      # сообщение с паролем удаляем сразу
    except Exception:
        pass
    p = m.text.split()
    hp = p[0].rsplit(":", 1) if p else []
    if len(p) != 4 or not (len(hp) == 1 or hp[1].isdigit()):
        await m.answer("❌ Нужно 4 слова: <code>host:port логин пароль база</code>", reply_markup=ik(*NAV)); return
    await state.update_data(db=[hp[0], int(hp[1]) if len(hp) == 2 else 3306, p[1], p[2], p[3]])
    await state.set_state(G.nick)
    await m.answer(T("grant_nick"), reply_markup=ik(*NAV))


@router.message(G.nick, F.text)
async def got_nick(m: Message, state: FSMContext):
    nick = m.text.strip()
    if not NICK.match(nick):
        await m.answer("❌ Ник в формате <code>Имя_Фамилия</code>, латиницей.", reply_markup=ik(*NAV)); return
    d = (await state.get_data())["db"]
    await state.clear()
    wait = await m.answer("⏳ Подключаюсь к базе…")
    try:
        n = await asyncio.to_thread(do_grant, *d, nick)
        text = T("grant_ok", nick=nick) if n else T("grant_none", nick=nick)
    except Exception as e:
        text = T("grant_err", err=f"{type(e).__name__}: {str(e)[:150]}")
    await wait.edit_text(text, reply_markup=ik(*NAV))
