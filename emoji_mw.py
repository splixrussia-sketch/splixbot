"""Перехватывает исходящие запросы бота и подставляет премиум-эмодзи."""
from aiogram.client.session.middlewares.base import BaseRequestMiddleware
from aiogram.exceptions import TelegramBadRequest
from aiogram.methods import SendMessage, EditMessageText, EditMessageReplyMarkup
from aiogram.types import InlineKeyboardMarkup, ReplyKeyboardMarkup
from premoji import (apply_global, strip_custom, button_icon, split_leading,
                     remember_button)

WATCH = (SendMessage, EditMessageText, EditMessageReplyMarkup)


def _btn(b, custom: bool, inline: bool):
    if isinstance(b, str):
        return b
    remember_button(b.text)
    if not custom or getattr(b, "icon_custom_emoji_id", None):
        return b
    cid, text = button_icon(b.text), b.text
    if not cid and inline:                 # обычный эмодзи в начале inline-кнопки
        r = split_leading(b.text)
        if r:
            cid, text = r
    if not cid:
        return b
    return b.model_copy(update={"icon_custom_emoji_id": cid, "text": text})


def _patch(method, custom: bool):
    upd = {}
    if isinstance(method, (SendMessage, EditMessageText)) and isinstance(method.text, str):
        upd["text"] = apply_global(method.text) if custom else strip_custom(method.text)
        upd["parse_mode"] = "HTML"
    mk = getattr(method, "reply_markup", None)
    if isinstance(mk, InlineKeyboardMarkup):
        upd["reply_markup"] = mk.model_copy(update={"inline_keyboard": [
            [_btn(b, custom, True) for b in row] for row in mk.inline_keyboard]})
    elif isinstance(mk, ReplyKeyboardMarkup):
        upd["reply_markup"] = mk.model_copy(update={"keyboard": [
            [_btn(b, custom, False) for b in row] for row in mk.keyboard]})
    return method.model_copy(update=upd) if upd else method


class EmojiMW(BaseRequestMiddleware):
    async def __call__(self, make_request, bot, method):
        if not isinstance(method, WATCH):
            return await make_request(bot, method)
        try:
            return await make_request(bot, _patch(method, True))
        except TelegramBadRequest:
            # например, у владельца нет Premium — шлём без премиум-эмодзи
            return await make_request(bot, _patch(method, False))
