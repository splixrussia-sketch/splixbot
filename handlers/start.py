from aiogram import Router
from aiogram.filters import CommandStart, CommandObject
from aiogram.types import Message
from database import db
from keyboards import main_kb
from texts import T
from media import send_photo

router = Router()

@router.message(CommandStart())
async def start(m: Message, command: CommandObject):
    uid = m.from_user.id
    if not db.execute("SELECT 1 FROM users WHERE id=?", (uid,)).fetchone():
        ref = None
        a = command.args or ""
        if a.startswith("ref_") and a[4:].isdigit() and int(a[4:]) != uid:
            ref = int(a[4:])
        db.execute("INSERT INTO users(id, ref_by) VALUES(?,?)", (uid, ref))
        db.commit()
    await send_photo(m, "menu.jpg", T("greet"), main_kb())
