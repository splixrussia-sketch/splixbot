import asyncio, html
from database import db
from loader import bot

async def process_job(job_id: int, user: int, kind: str) -> str:
    """СЮДА — логика твоего собственного продукта."""
    await asyncio.sleep(1)
    return f"Задача #{job_id} ({kind}) выполнена (заглушка)."

async def run():
    while True:
        j = db.execute("SELECT id, user, kind FROM jobs WHERE status='queued' "
                       "ORDER BY id LIMIT 1").fetchone()
        if not j:
            await asyncio.sleep(2); continue
        db.execute("UPDATE jobs SET status='running' WHERE id=?", (j[0],)); db.commit()
        try:
            res, st = await process_job(*j), "done"
        except Exception as e:
            res, st = f"Ошибка: {e}", "error"
        db.execute("UPDATE jobs SET status=? WHERE id=?", (st, j[0])); db.commit()
        await bot.send_message(j[1], html.escape(res))
