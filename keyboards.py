from aiogram.types import (ReplyKeyboardMarkup, KeyboardButton,
                           InlineKeyboardMarkup, InlineKeyboardButton, WebAppInfo)
from premoji import btn_extra, strip_lead

MENU_LAYOUT = [["Магазин", "Бесплатный проект"],
               ["Мои проекты", "Поддержка"],
               ["Инструменты", "Партнёрка"]]


def main_kb():
    """Нижнее меню (собирается заново при каждом показе — эмодзи кнопок подхватываются сразу)."""
    rows = []
    for row in MENU_LAYOUT:
        line = []
        for label in row:
            t, kw = btn_extra("r:" + strip_lead(label), label)
            line.append(KeyboardButton(text=t, **kw))
        rows.append(line)
    return ReplyKeyboardMarkup(resize_keyboard=True, keyboard=rows, input_field_placeholder="Выберите раздел…")


def ik(*rows):
    """ik([("Текст","data"),("Текст2","url:https://...")], [...])"""
    out = []
    for row in rows:
        line = []
        for t, d in row:
            key = "url:" + strip_lead(t) if d.startswith("url:") else ("wizard" if d.startswith("webapp:") else d)
            t, kw = btn_extra(key, t, True)
            if d.startswith("webapp:"):
                line.append(InlineKeyboardButton(text=t, web_app=WebAppInfo(url=d[7:]), **kw))
            elif d.startswith("url:"):
                line.append(InlineKeyboardButton(text=t, url=d[4:], **kw))
            else:
                line.append(InlineKeyboardButton(text=t, callback_data=d, **kw))
        out.append(line)
    return InlineKeyboardMarkup(inline_keyboard=out)
