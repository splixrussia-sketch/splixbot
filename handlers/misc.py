"""Команды бота (/menu /projects /promo /help /cancel /addpromo) и меню команд Telegram."""
from aiogram import Router, F
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import Message, BotCommand
import config
from database import db, ensure_user
from keyboards import main_kb, MENU_LAYOUT
from texts import T
from media import send_photo
from aiogram.types import CallbackQuery

router = Router()
MENU_TEXTS = {t for row in MENU_LAYOUT for t in row}
COMMANDS = [("start", "Запустить бота"), ("shop", "Магазин проектов"), ("projects", "Мои проекты"),
            ("promo", "Ввести промокод"), ("balance", "Баланс и пополнение"), ("help", "Помощь и правовая информация"),
            ("prices", "Цены и тарифы"), ("support", "Связаться с поддержкой"), ("paysupport", "Вопрос по оплате"),
            ("menu", "Главное меню"), ("cancel", "Отменить текущее действие")]


async def set_commands(bot):
    await bot.set_my_commands([BotCommand(command=c, description=d) for c, d in COMMANDS])


class Promo(StatesGroup):
    code = State()


@router.message(Command("menu"))
async def menu(m: Message):
    await send_photo(m, "menu.jpg", T("greet"), main_kb())


@router.message(Command("cancel"))
async def cancel(m: Message, state: FSMContext):
    await state.clear()
    await m.answer("↩️ Действие отменено.", reply_markup=main_kb())


@router.message(Command("help"))
async def help_(m: Message):
    await m.answer(T("help"))


@router.message(Command("projects"))
async def projects(m: Message):
    from handlers.projects import my_projects
    await my_projects(m)


@router.message(Command("promo"))
async def promo(m: Message, state: FSMContext):
    await state.set_state(Promo.code)
    await m.answer(T("promo_ask"))


@router.message(Promo.code, F.text & (F.text.in_(MENU_TEXTS) | F.text.startswith("/")))
async def promo_leave(m: Message, state: FSMContext):
    await state.clear()
    from aiogram.dispatcher.event.bases import SkipHandler
    raise SkipHandler


@router.message(Promo.code, F.text)
async def promo_code(m: Message, state: FSMContext):
    await state.clear()
    code, uid = m.text.strip().upper(), m.from_user.id
    r = db.execute("SELECT amount, uses FROM promo WHERE code=?", (code,)).fetchone()
    if not r or r[1] <= 0:
        await m.answer(T("promo_bad")); return
    if db.execute("SELECT 1 FROM promo_used WHERE code=? AND user=?", (code, uid)).fetchone():
        await m.answer(T("promo_used")); return
    ensure_user(uid)
    db.execute("UPDATE promo SET uses=uses-1 WHERE code=?", (code,))
    db.execute("INSERT INTO promo_used(code, user) VALUES(?,?)", (code, uid))
    db.execute("UPDATE users SET balance=balance+? WHERE id=?", (r[0], uid)); db.commit()
    await m.answer(T("promo_ok", amount=f"{r[0]:.0f}"))


@router.message(Command("addpromo"), F.from_user.id == config.OWNER_ID)
async def addpromo(m: Message):
    p = m.text.split()
    if len(p) != 4 or not p[2].replace(".", "", 1).isdigit() or not p[3].isdigit():
        await m.answer("Формат: <code>/addpromo КОД СУММА_₽ СКОЛЬКО_АКТИВАЦИЙ</code>"); return
    db.execute("INSERT OR REPLACE INTO promo(code, amount, uses) VALUES(?,?,?)", (p[1].upper(), float(p[2]), int(p[3])))
    db.commit()
    await m.answer(f"✅ Промокод <code>{p[1].upper()}</code>: {p[2]} ₽, активаций: {p[3]}")


@router.callback_query(F.data == "menu")
async def menu_cb(c: CallbackQuery):
    await send_photo(c.message, "menu.jpg", T("greet"), main_kb()); await c.answer()
