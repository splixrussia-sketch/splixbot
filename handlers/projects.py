from aiogram import Router, F
from aiogram.types import Message, CallbackQuery
import config
from config import PRODUCTS
from database import db, add_job, left
from keyboards import ik
from texts import T
from media import send_photo

router = Router()

@router.message(F.text == "Мои проекты")
async def my_projects(m: Message):
    rows = db.execute("SELECT id, product, status FROM projects WHERE user=?",
                      (m.from_user.id,)).fetchall()
    if not rows:
        await send_photo(m, "projects.jpg", T("no_projects"),
                         ik([("Открыть магазин", "open_shop:g")], [("Главное меню", "menu")]))
        return
    await m.answer("\n".join(f"#{i} · {PRODUCTS[p][0]} · {s}" for i, p, s in rows))

@router.message(F.text == "Собрать проект")
async def build(m: Message):
    n = db.execute("SELECT COUNT(*) FROM projects WHERE user=?",
                   (m.from_user.id,)).fetchone()[0]
    if not n:
        await m.answer(T("no_launches"),
                       reply_markup=ik([("Купить проект", "open_shop")]))
        return
    if left(m.from_user.id, "apk") <= 0:
        await m.answer(T("limit")); return
    add_job(m.from_user.id, "apk")
    await m.answer(T("queued_build"))

@router.message(F.text == "Бесплатный проект")
async def free(m: Message):
    await m.answer(T("free"), reply_markup=ik([("Открыть мастер", f"webapp:{config.WEBAPP_URL}" if config.WEBAPP_URL else "wizard")]))
