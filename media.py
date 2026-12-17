"""Отправка сообщений с баннером (картинки лежат в папке img/)."""
from pathlib import Path
from aiogram.types import FSInputFile, Message

IMG = Path(__file__).parent / "img"


async def send_photo(msg: Message, name: str, caption: str, reply_markup=None):
    """Фото + подпись. Если подпись длиннее лимита Telegram (1024) — текст уходит отдельным сообщением."""
    ph = FSInputFile(IMG / name)
    if len(caption) <= 1024:
        return await msg.answer_photo(ph, caption=caption, reply_markup=reply_markup)
    await msg.answer_photo(ph)
    return await msg.answer(caption, reply_markup=reply_markup)
