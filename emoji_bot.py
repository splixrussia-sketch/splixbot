"""Бот, который подставляет премиум-эмодзи во все исходящие тексты (из Belyash Bot)."""
from aiogram import Bot
from premoji import USE_CUSTOM_EMOJI, emj

TEXT_METHODS = {"SendMessage", "EditMessageText", "EditMessageCaption", "SendPhoto", "SendDocument", "CopyMessage"}


class EmojiBot(Bot):
    async def __call__(self, method, request_timeout=None):
        if USE_CUSTOM_EMOJI and type(method).__name__ in TEXT_METHODS:
            upd = {}
            for a in ("text", "caption"):
                v = getattr(method, a, None)
                if isinstance(v, str) and v:
                    nv = emj(v)
                    if nv != v:
                        upd[a] = nv
            if upd:
                method = method.model_copy(update=upd)
        return await super().__call__(method, request_timeout=request_timeout)
