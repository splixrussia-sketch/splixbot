import time
from aiogram import Router, F
from aiogram.types import Message
from keyboards import ik
import config
from database import db, ensure_user
from loader import bot
from texts import T

router = Router()

def _sum(uid, since=None, until=None):
    q, a = "SELECT COALESCE(SUM(amount),0) FROM earnings WHERE user=?", [uid]
    if since is not None:
        q += " AND created>=?"; a.append(since)
    if until is not None:
        q += " AND created<?"; a.append(until)
    return db.execute(q, a).fetchone()[0]


def _midnight():
    t = time.localtime()
    return time.mktime((t.tm_year, t.tm_mon, t.tm_mday, 0, 0, 0, 0, 0, -1))

@router.message(F.text == "Партнёрка")
async def partner(m: Message):
    uid = m.from_user.id
    ensure_user(uid)
    bal = db.execute("SELECT balance FROM users WHERE id=?", (uid,)).fetchone()[0]
    refs = db.execute("SELECT COUNT(*) FROM users WHERE ref_by=?", (uid,)).fetchone()[0]
    link = f"https://t.me/{(await bot.get_me()).username}?start=ref_{uid}"
    t0 = _midnight()
    await m.answer(
        T("partner", pct=config.REF_PERCENT, total=_sum(uid), month=_sum(uid, time.time() - 30*86400),
          week=_sum(uid, time.time() - 7*86400), yday=_sum(uid, t0 - 86400, t0), day=_sum(uid, t0),
          bal=bal, refs=refs, link=link),
        reply_markup=ik([("📤 Отправить другу", f"url:https://t.me/share/url?url={link}")]))
