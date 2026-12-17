from aiogram import Router, F
from aiogram.exceptions import TelegramBadRequest
from aiogram.types import Message, CallbackQuery
from config import LIMITS
from database import db, add_job, left
from keyboards import ik
from texts import T

router = Router()

NAV = [[("🔧 К инструментам", "t:menu")], [("❌ Отмена", "cancel")]]


async def show_tools(msg: Message, u: int):
    q = db.execute("SELECT COUNT(*) FROM jobs WHERE status='queued'").fetchone()[0]
    await msg.answer(
        T("tools", jni=left(u, "jni"), apk=left(u, "apk"), ftp=left(u, "ftp"),
          sql=left(u, "sql"), queue="свободна" if q == 0 else q),
        reply_markup=ik([("📱 Изменить APK", "t:apk"), ("💾 Загрузить на сервер", "t:ftp")],
                        [("👑 Админка", "t:admin"), ("💻 Собрать JNI", "t:jni")],
                        [("📋 Мои задачи", "t:tasks")]))


@router.message(F.text == "Инструменты")
async def tools(m: Message):
    await show_tools(m, m.from_user.id)


@router.callback_query(F.data == "t:menu")
async def tools_menu(c: CallbackQuery):
    await show_tools(c.message, c.from_user.id); await c.answer()


@router.callback_query(F.data == "cancel")
async def cancel(c: CallbackQuery):
    try:
        await c.message.delete()
    except TelegramBadRequest:
        pass
    await c.answer()


@router.callback_query(F.data.startswith("t:"))
async def tool_cb(c: CallbackQuery):
    kind, uid = c.data[2:], c.from_user.id
    kb = ik(*NAV)
    if kind == "tasks":
        rows = db.execute("SELECT id, kind, status FROM jobs WHERE user=? "
                          "ORDER BY id DESC LIMIT 10", (uid,)).fetchall()
        await c.message.answer(
            T("tasks", rows="\n".join(f"#{i} · {k} · {s}" for i, k, s in rows)) if rows else T("no_tasks"),
            reply_markup=kb)
    elif kind in LIMITS:
        if left(uid, kind) <= 0:
            await c.message.answer(T("limit"), reply_markup=kb)
        else:
            add_job(uid, kind)
            await c.message.answer(T("queued_task"), reply_markup=kb)
    else:
        await c.message.answer(T("nick"), reply_markup=kb)
    await c.answer()
