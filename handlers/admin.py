"""Админ-панель (/admin) + настройка премиум-эмодзи. Только для OWNER_ID."""
import asyncio, html, string, time
from aiogram import Router, F
from aiogram.exceptions import TelegramBadRequest, TelegramRetryAfter
from aiogram.filters import Command, CommandObject, StateFilter
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import Message, CallbackQuery
import config
import settings
from config import OWNER_ID, PRODUCTS
from database import db, is_free, set_free
from keyboards import ik
from loader import bot
from premoji import EMOJI_BTN, EMOJI_TXT, KNOWN_KEYS, emoji_save
from texts import TEXTS, template

router = Router()
router.message.filter(F.from_user.id == OWNER_ID)
router.callback_query.filter(F.from_user.id == OWNER_ID)


class S(StatesGroup):
    bc = State()      # ждём сообщение для рассылки
    wait = State()    # ждём премиум-эмодзи (/setemoji, /settxt)
    uid = State()     # ждём ID пользователя
    bal = State()     # ждём сумму баланса
    text = State()    # ждём новый текст
    cfg = State()     # ждём значение настройки магазина


def menu_kb():
    return ik([("📊 Статистика", "adm:stats"), ("📣 Рассылка", "adm:bc")],
              [("💲 Продажи и оплата", "adm:shop")],
              [("👤 Пользователь", "adm:user"), ("✨ Эмодзи", "adm:emoji")],
              [("📝 Тексты", "adm:texts")],
              [("🟢 Всё бесплатно: ВКЛ" if is_free() else "⚪ Всё бесплатно: ВЫКЛ", "adm:free")],
              [("✖️ Закрыть", "adm:close")])
BACK = ik([("‹ Назад", "adm:menu")])
HEAD = ("<b>Админ-панель</b>\n\nПремиум-эмодзи: просто пришли его сюда в чат — "
        "я спрошу, куда его поставить.")


async def show(c: CallbackQuery, text: str, kb=None):
    try:
        await c.message.edit_text(text, reply_markup=kb)
    except TelegramBadRequest:
        await c.message.answer(text, reply_markup=kb)


def cnt(sql, *a):
    return db.execute(sql, a).fetchone()[0]


# ───────────── меню ─────────────
@router.message(Command("admin"))
async def admin(m: Message, state: FSMContext):
    await state.clear()
    await m.answer(HEAD, reply_markup=menu_kb())


@router.callback_query(F.data == "adm:menu")
async def adm_menu(c: CallbackQuery, state: FSMContext):
    await state.clear()
    await show(c, HEAD, menu_kb()); await c.answer()


@router.callback_query(F.data == "adm:close")
async def adm_close(c: CallbackQuery, state: FSMContext):
    await state.clear()
    try:
        await c.message.delete()
    except TelegramBadRequest:
        pass
    await c.answer()


# ───────────── статистика ─────────────
@router.callback_query(F.data == "adm:stats")
async def stats(c: CallbackQuery):
    per = db.execute("SELECT product, COUNT(*) FROM projects GROUP BY product").fetchall()
    rev = sum(PRODUCTS[p][1] * n for p, n in per if p in PRODUCTS)
    jobs = dict(db.execute("SELECT status, COUNT(*) FROM jobs GROUP BY status").fetchall())
    lines = "\n".join(f"  {PRODUCTS[p][0] if p in PRODUCTS else p}: {n}" for p, n in per) or "  —"
    await show(c,
        "<b>📊 Статистика</b>\n\n"
        f"Пользователей: {cnt('SELECT COUNT(*) FROM users')}\n"
        f"Покупали: {cnt('SELECT COUNT(*) FROM users WHERE purchased=1')}\n"
        f"Проектов выдано: {cnt('SELECT COUNT(*) FROM projects')}\n{lines}\n"
        f"Выручка по прайсу: ~{rev} ₽\n"
        f"Начислено партнёрам: {cnt('SELECT COALESCE(SUM(amount),0) FROM earnings'):.0f} ₽\n\n"
        f"Задачи: в очереди {jobs.get('queued', 0)} · идут {jobs.get('running', 0)} · "
        f"готово {jobs.get('done', 0)} · ошибок {jobs.get('error', 0)}", BACK)
    await c.answer()


# ───────────── рассылка ─────────────
@router.callback_query(F.data == "adm:bc")
async def bc_start(c: CallbackQuery, state: FSMContext):
    await state.set_state(S.bc)
    await show(c, "<b>📣 Рассылка</b>\n\nПришли сообщение (текст, фото, с премиум-эмодзи — "
                  "уйдёт как есть).", ik([("Отмена", "adm:menu")]))
    await c.answer()


@router.message(S.bc)
async def bc_got(m: Message, state: FSMContext):
    await state.update_data(chat=m.chat.id, mid=m.message_id)
    await state.set_state(None)
    n = cnt("SELECT COUNT(*) FROM users")
    await m.answer(f"Отправить это сообщение {n} пользователям?",
                   reply_markup=ik([("✅ Отправить", "bc:go"), ("Отмена", "adm:menu")]))


@router.callback_query(F.data == "bc:go")
async def bc_go(c: CallbackQuery, state: FSMContext):
    d = await state.get_data(); await state.clear()
    if "mid" not in d:
        await c.answer("Устарело, начни заново", show_alert=True); return
    ids = [r[0] for r in db.execute("SELECT id FROM users")]
    await show(c, f"Рассылка идёт… ({len(ids)} чел.)"); await c.answer()
    ok = bad = 0
    for uid in ids:
        for _ in range(2):
            try:
                await bot.copy_message(uid, d["chat"], d["mid"]); ok += 1; break
            except TelegramRetryAfter as e:
                await asyncio.sleep(e.retry_after)
            except Exception:
                bad += 1; break
        await asyncio.sleep(0.05)
    await c.message.answer(f"Готово. Доставлено: {ok}, не доставлено: {bad}.", reply_markup=BACK)


# ───────────── пользователь ─────────────
async def card(m: Message, uid: int):
    r = db.execute("SELECT balance, purchased, ref_by FROM users WHERE id=?", (uid,)).fetchone()
    if not r:
        await m.answer("Такого пользователя нет (он не нажимал /start).", reply_markup=BACK)
        return
    rows = [[(f"Выдать {PRODUCTS[k][0]}", f"ug:{k}")] for k in PRODUCTS]
    rows += [[("💰 Изменить баланс", "ub")], [("‹ Назад", "adm:menu")]]
    await m.answer(
        f"<b>Пользователь {uid}</b>\nБаланс: {r[0]:.0f} ₽\n"
        f"Покупал: {'да' if r[1] else 'нет'}\nПриглашён: {r[2] or '—'}\n"
        f"Проектов: {cnt('SELECT COUNT(*) FROM projects WHERE user=?', uid)}",
        reply_markup=ik(*rows))


@router.callback_query(F.data == "adm:user")
async def u_start(c: CallbackQuery, state: FSMContext):
    await state.set_state(S.uid)
    await show(c, "Пришли Telegram ID пользователя (число).", ik([("Отмена", "adm:menu")]))
    await c.answer()


@router.message(S.uid)
async def u_got(m: Message, state: FSMContext):
    t = (m.text or "").strip()
    if not t.isdigit():
        await m.answer("Нужен числовой ID."); return
    await state.set_state(None)
    await state.update_data(uid=int(t))
    await card(m, int(t))


@router.callback_query(F.data.startswith("ug:"))
async def u_give(c: CallbackQuery, state: FSMContext):
    d, key = await state.get_data(), c.data[3:]
    if "uid" not in d or key not in PRODUCTS:
        await c.answer("Устарело, открой пользователя заново", show_alert=True); return
    db.execute("INSERT INTO projects(user, product, created) VALUES(?,?,?)",
               (d["uid"], key, time.time()))
    db.execute("UPDATE users SET purchased=1 WHERE id=?", (d["uid"],))
    db.commit()
    try:
        await bot.send_message(d["uid"], f"Тебе выдан проект {PRODUCTS[key][0]}. Открой «Мои проекты».")
    except Exception:
        pass
    await c.answer(f"Выдан {PRODUCTS[key][0]}", show_alert=True)


@router.callback_query(F.data == "ub")
async def u_bal(c: CallbackQuery, state: FSMContext):
    if "uid" not in await state.get_data():
        await c.answer("Устарело, открой пользователя заново", show_alert=True); return
    await state.set_state(S.bal)
    await c.message.answer("Пришли число: сколько ₽ добавить (отрицательное — списать).")
    await c.answer()


@router.message(S.bal)
async def u_bal_got(m: Message, state: FSMContext):
    try:
        v = float((m.text or "").replace(",", ".").strip())
    except ValueError:
        await m.answer("Нужно число, например 100 или -50."); return
    uid = (await state.get_data())["uid"]
    db.execute("UPDATE users SET balance=balance+? WHERE id=?", (v, uid)); db.commit()
    await state.set_state(None)
    await card(m, uid)


# ───────────── премиум-эмодзи (система из Belyash Bot) ─────────────
EMO_HELP = ("<b>Премиум-эмодзи</b>\n"
            "• Пришли мне премиум-эмодзи — я отвечу его ID и предложу, куда его поставить: "
            "<b>в тексты</b> (заменит этот эмодзи во всех сообщениях бота) или <b>на кнопку</b>.\n\n"
            "<b>Команды:</b>\n"
            "<code>/setemoji ключ ID</code> — кнопке (ключ или номер из списка)\n"
            "<code>/settxt ⚡ ID</code> — в текстах вместо обычного эмодзи\n"
            "<code>/delemoji ключ</code> · <code>/deltxt ⚡</code> — убрать\n"
            "<code>/emojis</code> — списки\n\n"
            "• Если эмодзи в начале текста кнопки задан «в тексты», на кнопке он станет премиум автоматически.\n"
            "• Маски: <code>adm:*</code> — вся админ-панель, <code>buy:*</code> — все кнопки покупки.\n\n"
            "<i>Работает, если у владельца бота есть Telegram Premium.</i>")


@router.callback_query(F.data == "adm:emoji")
async def emoji_menu(c: CallbackQuery):
    await show(c, "<b>✨ Премиум-эмодзи</b>\n\n" + EMO_HELP,
               ik([("🔘 Эмодзи кнопок", "adm:eml")], [("📝 Эмодзи в текстах", "adm:emt")],
                  [("‹ Назад", "adm:menu")]))
    await c.answer()


def emo_list_btn():
    lines = []
    for i, k in enumerate(KNOWN_KEYS, 1):
        e = EMOJI_BTN.get(k)
        mark = f'<tg-emoji emoji-id="{e}">⭐</tg-emoji> <code>{e}</code>' if e else "—"
        lines.append(f"{i}. <code>{html.escape(k)}</code> → {mark}")
    lines += [f"• <code>{html.escape(k)}</code> → <code>{v}</code>" for k, v in EMOJI_BTN.items() if k not in KNOWN_KEYS]
    return "\n".join(lines)


def emo_list_txt():
    return "\n".join(f'{k} → <tg-emoji emoji-id="{v}">{k}</tg-emoji> <code>{v}</code>'
                     for k, v in EMOJI_TXT.items()) or "Пока пусто."


@router.callback_query(F.data == "adm:eml")
async def emoji_list_btn(c: CallbackQuery):
    await show(c, "<b>🔘 Эмодзи кнопок</b>\n\n" + emo_list_btn(), ik([("‹ Назад", "adm:emoji")]))
    await c.answer()


@router.callback_query(F.data == "adm:emt")
async def emoji_list_txt(c: CallbackQuery):
    await show(c, "<b>📝 Эмодзи в текстах</b>\n\n" + emo_list_txt(), ik([("‹ Назад", "adm:emoji")]))
    await c.answer()


PENDING = {}     # admin_id -> (emoji_id, fallback_char)
CANCEL = [("Отмена", "adm:close")]


def emo_ids(m: Message):
    out = []
    for text, ents in ((m.text, m.entities), (m.caption, m.caption_entities)):
        for e in (ents or []):
            if e.type == "custom_emoji":
                out.append((e.custom_emoji_id, e.extract_from(text or "")))
    if m.sticker and m.sticker.custom_emoji_id:
        out.append((m.sticker.custom_emoji_id, m.sticker.emoji or "⭐"))
    return out


def resolve_key(raw):
    raw = raw.strip()
    if raw.isdigit() and 1 <= int(raw) <= len(KNOWN_KEYS):
        return KNOWN_KEYS[int(raw) - 1]
    return raw


@router.message(Command("emojis"))
async def emojis_cmd(m: Message):
    await m.answer(EMO_HELP + "\n\n<b>Кнопки:</b>\n" + emo_list_btn() + "\n\n<b>Тексты:</b>\n" + emo_list_txt())


@router.message(Command("setemoji"))
async def setemoji(m: Message, command: CommandObject, state: FSMContext):
    args = (command.args or "").split()
    if not args:
        return await m.answer(EMO_HELP)
    if len(args) >= 2 and args[-1].isdigit() and len(args[-1]) >= 8:
        key = resolve_key(" ".join(args[:-1]))
        EMOJI_BTN[key] = args[-1]
        emoji_save()
        return await m.answer(f'✅ <code>{html.escape(key)}</code> → <tg-emoji emoji-id="{args[-1]}">⭐</tg-emoji>\n'
                              "Нижнее меню обновится после /start.")
    key = resolve_key(" ".join(args))
    await state.set_state(S.wait)
    await state.update_data(kind="btn", key=key)
    await m.answer(f"Пришли премиум-эмодзи для кнопки <code>{html.escape(key)}</code> (или /admin для отмены)")


@router.message(Command("settxt"))
async def settxt(m: Message, command: CommandObject, state: FSMContext):
    args = (command.args or "").split()
    if not args:
        return await m.answer(EMO_HELP)
    char = args[0].replace("\ufe0f", "")
    if len(args) >= 2 and args[-1].isdigit() and len(args[-1]) >= 8:
        EMOJI_TXT[char] = args[-1]
        emoji_save()
        return await m.answer(f'✅ {char} → <tg-emoji emoji-id="{args[-1]}">{char}</tg-emoji> во всех текстах бота')
    await state.set_state(S.wait)
    await state.update_data(kind="txt", key=char)
    await m.answer(f"Пришли премиум-эмодзи, которым заменить {char} в текстах (или /admin для отмены)")


@router.message(S.wait)
async def emo_wait(m: Message, state: FSMContext):
    ids = emo_ids(m)
    if not ids:
        return await m.answer("Нужен именно премиум-эмодзи. Пришли его или /admin для отмены")
    d = await state.get_data()
    await state.clear()
    eid = ids[0][0]
    if d["kind"] == "btn":
        EMOJI_BTN[d["key"]] = eid
    else:
        EMOJI_TXT[d["key"]] = eid
    emoji_save()
    await m.answer(f'✅ <code>{html.escape(d["key"])}</code> → <tg-emoji emoji-id="{eid}">⭐</tg-emoji> <code>{eid}</code>')


@router.message(Command("delemoji"))
async def delemoji(m: Message, command: CommandObject):
    if command.args:
        key = resolve_key(command.args)
        if EMOJI_BTN.pop(key, None):
            emoji_save()
            return await m.answer(f"🗑 Убрано: <code>{html.escape(key)}</code>")
        await m.answer("Такой кнопке эмодзи не назначен.")


@router.message(Command("deltxt"))
async def deltxt(m: Message, command: CommandObject):
    if command.args:
        if EMOJI_TXT.pop(command.args.strip().replace("\ufe0f", ""), None):
            emoji_save()
            return await m.answer("🗑 Убрано.")
        await m.answer("Для этого эмодзи замена не задана.")


@router.message(StateFilter(None), lambda m: bool(emo_ids(m)))
async def show_emoji_id(m: Message):
    ids = emo_ids(m)
    PENDING[m.from_user.id] = ids[0]
    eid, ch = ids[0]
    lines = "\n".join(f"{c} <code>{i}</code>" for i, c in ids)
    await m.answer(f"🆔 <b>ID премиум-эмодзи:</b>\n{lines}\n\nКуда поставить первый?",
                   reply_markup=ik([(f"📝 В тексты вместо {ch}", "emt:go")], [("🔘 На кнопку", "emb:0")],
                                   [("✖️ Ничего", "adm:close")]))


@router.callback_query(F.data == "emt:go")
async def emt_go(c: CallbackQuery):
    p = PENDING.get(c.from_user.id)
    if not p:
        return await c.answer("Пришли эмодзи заново", show_alert=True)
    EMOJI_TXT[p[1].replace("\ufe0f", "")] = p[0]
    emoji_save()
    await c.answer("Готово")
    await show(c, f'✅ {p[1]} теперь премиум-эмодзи <tg-emoji emoji-id="{p[0]}">{p[1]}</tg-emoji> во всех текстах бота.')


PAGE = 8


@router.callback_query(F.data.startswith("emb:"))
async def emb_page(c: CallbackQuery):
    page = int(c.data.split(":")[1])
    chunk = KNOWN_KEYS[page * PAGE:(page + 1) * PAGE]
    rows = [[(k, f"ems:{KNOWN_KEYS.index(k)}")] for k in chunk]
    nav = []
    if page > 0:
        nav.append(("◀️", f"emb:{page - 1}"))
    if (page + 1) * PAGE < len(KNOWN_KEYS):
        nav.append(("▶️", f"emb:{page + 1}"))
    await c.answer()
    await show(c, "🔘 На какую кнопку поставить?", ik(*rows, nav, CANCEL) if nav else ik(*rows, CANCEL))


@router.callback_query(F.data.startswith("ems:"))
async def ems_pick(c: CallbackQuery):
    p = PENDING.get(c.from_user.id)
    if not p:
        return await c.answer("Пришли эмодзи заново", show_alert=True)
    key = KNOWN_KEYS[int(c.data.split(":")[1])]
    EMOJI_BTN[key] = p[0]
    emoji_save()
    await c.answer("Готово")
    await show(c, f'✅ <code>{html.escape(key)}</code> → <tg-emoji emoji-id="{p[0]}">⭐</tg-emoji>\n'
                  "Нижнее меню обновится после /start.")


# ───────────── редактор текстов ─────────────
@router.callback_query(F.data == "adm:texts")
async def texts_menu(c: CallbackQuery, state: FSMContext):
    await state.clear()
    rows = [[(t, f"te:{k}")] for k, (t, _) in TEXTS.items()]
    await show(c, "<b>📝 Тексты бота</b>\nВыбери, какой изменить.", ik(*rows, [("‹ Назад", "adm:menu")]))
    await c.answer()


def placeholders(tpl: str):
    return [f for _, f, _, _ in string.Formatter().parse(tpl) if f]


@router.callback_query(F.data.startswith("te:"))
async def text_open(c: CallbackQuery):
    key = c.data[3:]
    await show(c, f"<b>{TEXTS[key][0]}</b>\n\n<code>{html.escape(template(key))}</code>",
               ik([("✏️ Изменить", f"tw:{key}")], [("↩️ Сбросить на стандартный", f"tz:{key}")],
                  [("‹ Назад", "adm:texts")]))
    await c.answer()


@router.callback_query(F.data.startswith("tw:"))
async def text_edit(c: CallbackQuery, state: FSMContext):
    key = c.data[3:]
    await state.set_state(S.text); await state.update_data(tkey=key)
    ph = ", ".join("{" + p + "}" for p in placeholders(TEXTS[key][1])) or "нет"
    await show(c, f"Пришли новый текст одним сообщением (можно жирный шрифт и премиум-эмодзи).\n"
                  f"Подстановки, которые надо оставить как есть: {ph}",
               ik([("Отмена", "adm:texts")])); await c.answer()


@router.message(S.text)
async def text_save(m: Message, state: FSMContext):
    key = (await state.get_data())["tkey"]
    new = m.html_text
    try:
        new.format(**{p: 0 for p in placeholders(TEXTS[key][1])})
    except Exception:
        await m.answer("В тексте ошибка с подстановками в {скобках}. Пришли ещё раз."); return
    db.execute("INSERT OR REPLACE INTO text_over(tkey, html) VALUES(?,?)", (key, new)); db.commit()
    await state.clear()
    await m.answer("Сохранено ✅", reply_markup=BACK)


@router.callback_query(F.data.startswith("tz:"))
async def text_reset(c: CallbackQuery):
    db.execute("DELETE FROM text_over WHERE tkey=?", (c.data[3:],)); db.commit()
    await c.answer("Сброшено", show_alert=True)


@router.callback_query(F.data == "adm:free")
async def adm_free(c: CallbackQuery):
    set_free(not is_free())
    await show(c, HEAD, menu_kb())
    await c.answer("Всё бесплатно — ВКЛ: покупки выдаются без оплаты" if is_free()
                   else "Цены вернулись", show_alert=True)


# ───────────── продажи: цены, оплата, скидки, промокоды ─────────────
CFG = {
    "name_ultra":    ("Название ULTIMATE", "text"),
    "ultra_rub":     ("Цена ULTIMATE, ₽", "int"),
    "ultra_stars":   ("Цена ULTIMATE, ⭐", "int"),
    "name_pro":      ("Название PRO", "text"),
    "pro_rub":       ("Цена PRO, ₽", "int"),
    "pro_stars":     ("Цена PRO, ⭐", "int"),
    "priv_1m_rub":   ("Приватка · 1 месяц, ₽", "int"),
    "priv_3m_rub":   ("Приватка · 3 месяца, ₽", "int"),
    "priv_life_rub": ("Приватка · навсегда, ₽", "int"),
    "topup":         ("Суммы пополнения (через запятую)", "text"),
    "discount":      ("Скидка на всё, % (0 = выкл)", "int"),
    "stars_rate":    ("Курс: ⭐ за 1 ₽", "float"),
    "kzt_rate":      ("Курс: ₸ за 1 ₽", "float"),
    "rub_usdt":      ("Курс: ₽ за 1 USDT", "float"),
    "ref_percent":   ("Партнёрка, %", "int"),
    "pay_dm":        ("Оплата в лс: ник (без @, пусто = выкл)", "text"),
    "sbp_title":     ("СБП: заголовок", "text"),
    "sbp_text":      ("СБП: реквизиты", "text"),
    "kaspi_title":   ("Kaspi: заголовок", "text"),
    "kaspi_text":    ("Kaspi: реквизиты", "text"),
    "crypto_token":  ("Токен Crypto Bot (пусто = выкл)", "text"),
    "private_channel_id": ("ID приват-канала (0 = выкл)", "int"),
    "reviews_url":   ("Ссылка «Отзывы»", "text"),
    "video_url":     ("Ссылка «Видео»", "text"),
    "helper_url":    ("Ссылка «Помощник»", "text"),
    "agreement_url": ("Ссылка: соглашение", "text"),
    "privacy_url":   ("Ссылка: политика", "text"),
}

_PAGE_MAP = {}
for _k in ("name_ultra", "ultra_rub", "ultra_stars", "name_pro", "pro_rub", "pro_stars", "topup"):
    _PAGE_MAP[_k] = "price"
for _k in ("priv_1m_rub", "priv_3m_rub", "priv_life_rub", "private_channel_id"):
    _PAGE_MAP[_k] = "priv"
for _k in ("sbp_title", "sbp_text", "kaspi_title", "kaspi_text", "crypto_token", "pay_dm"):
    _PAGE_MAP[_k] = "pay"
_PAGE_MAP["discount"] = "disc"
for _k in ("stars_rate", "kzt_rate", "rub_usdt", "ref_percent"):
    _PAGE_MAP[_k] = "rates"
for _k in ("reviews_url", "video_url", "helper_url", "agreement_url", "privacy_url"):
    _PAGE_MAP[_k] = "links"


def _page_of(key):
    return _PAGE_MAP.get(key, "price")


def _cur(key):
    if key == "name_ultra":  return config.PRODUCTS["ultra"][0]
    if key == "ultra_rub":   return config.PRODUCTS["ultra"][1]
    if key == "ultra_stars": return config.PRODUCTS["ultra"][2]
    if key == "name_pro":    return config.PRODUCTS["pro"][0]
    if key == "pro_rub":     return config.PRODUCTS["pro"][1]
    if key == "pro_stars":   return config.PRODUCTS["pro"][2]
    if key.startswith("priv_") and key.endswith("_rub"):
        return config.PRIVATE.get(key[5:-4], ("", 0, 0))[1]
    if key == "topup":       return ", ".join(map(str, config.TOPUP))
    if key == "discount":    return settings.discount()
    if key == "stars_rate":  return config.STARS_RATE
    if key == "kzt_rate":    return config.KZT_RATE
    if key == "rub_usdt":    return config.RUB_PER_USDT
    if key == "ref_percent": return config.REF_PERCENT
    if key == "pay_dm":      return config.PAY_DM or "—"
    if key == "sbp_title":   return config.MANUAL_PAY.get("sbp", ("СБП · QR",))[0]
    if key == "sbp_text":    return config.MANUAL_PAY["sbp"][1] if "sbp" in config.MANUAL_PAY else "—"
    if key == "kaspi_title": return config.MANUAL_PAY.get("kaspi", ("Kaspi",))[0]
    if key == "kaspi_text":  return config.MANUAL_PAY["kaspi"][1] if "kaspi" in config.MANUAL_PAY else "—"
    if key == "crypto_token": return (config.CRYPTO_TOKEN[:10] + "…") if config.CRYPTO_TOKEN else "—"
    if key == "private_channel_id": return config.PRIVATE_CHANNEL_ID or "—"
    if key == "reviews_url": return config.REVIEWS_URL or "—"
    if key == "video_url":   return config.VIDEO_URL or "—"
    if key == "helper_url":  return config.HELPER_URL or "—"
    if key == "agreement_url": return config.AGREEMENT_URL or "—"
    if key == "privacy_url": return config.PRIVACY_URL or "—"
    return "—"


def _edit_rows(keys):
    return [[(f"{CFG[k][0]}:  {_cur(k)}", f"ed:{k}")] for k in keys]


def _tdefault(k):
    if k == "sbp_on":
        return "sbp" in settings.BASE["manual_pay"]
    if k == "kaspi_on":
        return "kaspi" in settings.BASE["manual_pay"]
    return settings.BASE.get(k, True)


def _ton(k):
    return settings._bool(k, _tdefault(k))


def shop_menu_kb():
    return ik([("💰 Цены и товары", "ss:price")],
              [("🔓 Приватка", "ss:priv")],
              [("💳 Способы оплаты", "ss:pay")],
              [("📉 Скидка и промокоды", "ss:disc")],
              [("📈 Курсы и партнёрка", "ss:rates")],
              [("🔗 Ссылки", "ss:links")],
              [("‹ Назад", "adm:menu")])


@router.callback_query(F.data == "adm:shop")
async def shop_settings(c: CallbackQuery, state: FSMContext):
    await state.clear()
    await show(c, "<b>💲 Продажи и оплата</b>\n\n"
                  f"Скидка на всё: <b>{settings.discount()}%</b>\n"
                  f"Stars: {'вкл' if config.STARS_ON else 'выкл'} · "
                  f"Баланс: {'вкл' if config.BALANCE_ON else 'выкл'} · "
                  f"СБП: {'вкл' if 'sbp' in config.MANUAL_PAY else 'выкл'} · "
                  f"Kaspi: {'вкл' if 'kaspi' in config.MANUAL_PAY else 'выкл'} · "
                  f"Crypto: {'вкл' if config.CRYPTO_TOKEN else 'выкл'}\n\n"
                  "Выбери раздел:", shop_menu_kb())
    await c.answer()


async def _show_price(c):
    await show(c, "<b>💰 Цены и товары</b>\nНажми на строку, чтобы изменить.",
               ik(*_edit_rows(["name_ultra", "ultra_rub", "ultra_stars",
                               "name_pro", "pro_rub", "pro_stars", "topup"]),
                  [("‹ Назад", "adm:shop")]))


async def _show_priv(c):
    await show(c, "<b>🔓 Приватка</b>\nЦены доступа к закрытому каналу.",
               ik(*_edit_rows(["priv_1m_rub", "priv_3m_rub", "priv_life_rub", "private_channel_id"]),
                  [("‹ Назад", "adm:shop")]))


async def _show_pay(c):
    rows = [[(("🟢 " if _ton(k) else "⚪ ") + name, f"st:{k}")]
            for k, name in (("stars_on", "Telegram Stars"), ("balance_on", "Оплата с баланса"),
                            ("sbp_on", "СБП"), ("kaspi_on", "Kaspi"))]
    rows += _edit_rows(["sbp_title", "sbp_text", "kaspi_title", "kaspi_text", "crypto_token", "pay_dm"])
    await show(c, "<b>💳 Способы оплаты</b>\nВключи/выключи способы и настрой реквизиты.",
               ik(*rows, [("‹ Назад", "adm:shop")]))


async def _show_disc(c):
    promos = db.execute("SELECT code, amount, uses FROM promo ORDER BY code").fetchall()
    plist = "\n".join(f"🎟 <code>{html.escape(code)}</code> — {amount:.0f} ₽ · {uses} шт"
                      for code, amount, uses in promos) or "пока нет"
    rows = [[(f"Скидка: {settings.discount()}%  ✏️", "ed:discount")]]
    rows += [[(f"🗑 {code}", f"pd:{code}")] for code, _a, _u in promos]
    rows.append([("➕ Добавить промокод", "pa")])
    await show(c, f"<b>📉 Скидка и промокоды</b>\n\n<b>Промокоды:</b>\n{plist}\n\n"
                  "Скидка применяется ко всем товарам. Промокод даёт сумму на баланс.",
               ik(*rows, [("‹ Назад", "adm:shop")]))


async def _show_rates(c):
    await show(c, "<b>📈 Курсы и партнёрка</b>",
               ik(*_edit_rows(["stars_rate", "kzt_rate", "rub_usdt", "ref_percent"]),
                  [("‹ Назад", "adm:shop")]))


async def _show_links(c):
    await show(c, "<b>🔗 Ссылки</b>\nПусто = кнопка скрыта.",
               ik(*_edit_rows(["reviews_url", "video_url", "helper_url", "agreement_url", "privacy_url"]),
                  [("‹ Назад", "adm:shop")]))


@router.callback_query(F.data == "ss:price")
async def ss_price(c: CallbackQuery):
    await _show_price(c); await c.answer()


@router.callback_query(F.data == "ss:priv")
async def ss_priv(c: CallbackQuery):
    await _show_priv(c); await c.answer()


@router.callback_query(F.data == "ss:pay")
async def ss_pay(c: CallbackQuery):
    await _show_pay(c); await c.answer()


@router.callback_query(F.data == "ss:disc")
async def ss_disc(c: CallbackQuery):
    await _show_disc(c); await c.answer()


@router.callback_query(F.data == "ss:rates")
async def ss_rates(c: CallbackQuery):
    await _show_rates(c); await c.answer()


@router.callback_query(F.data == "ss:links")
async def ss_links(c: CallbackQuery):
    await _show_links(c); await c.answer()


@router.callback_query(F.data.startswith("st:"))
async def st_toggle(c: CallbackQuery):
    k = c.data[3:]
    settings.put(k, "0" if _ton(k) else "1")
    settings.load_into_config()
    await _show_pay(c)
    await c.answer("Изменено")


# ───────────── редактирование значения настройки ─────────────
def _is_num(t):
    try:
        float(t.replace(",", "."))
        return True
    except ValueError:
        return False


@router.callback_query(F.data.startswith("ed:"))
async def cfg_edit(c: CallbackQuery, state: FSMContext):
    k = c.data[3:]
    if k not in CFG:
        await c.answer(); return
    label, _kind = CFG[k]
    await state.set_state(S.cfg)
    await state.update_data(key=k)
    hint = ("\n\nМожно отрицательное (например для канала) или 0, чтобы выключить."
            if k == "private_channel_id" else "")
    await show(c, f"<b>{label}</b>\n\nСейчас: <code>{html.escape(str(_cur(k)))}</code>\n\n"
                  f"Пришли новое значение одним сообщением.{hint}",
               ik([("Отмена", f"ss:{_page_of(k)}")]))
    await c.answer()


@router.message(S.cfg)
async def cfg_save(m: Message, state: FSMContext):
    k = (await state.get_data()).get("key")
    txt = (m.text or "").strip()
    if k == "__promo":
        p = txt.split()
        if len(p) != 3 or not _is_num(p[1]) or not p[2].isdigit():
            await m.answer("Формат: <code>КОД СУММА_₽ АКТИВАЦИЙ</code>, например <code>SALE500 500 10</code>."); return
        db.execute("INSERT OR REPLACE INTO promo(code, amount, uses) VALUES(?,?,?)",
                   (p[0].upper(), float(p[1].replace(",", ".")), int(p[2])))
        db.commit()
        await state.clear()
        await m.answer(f"✅ Промокод <code>{p[0].upper()}</code> добавлен.", reply_markup=ik([("‹ Назад", "ss:disc")]))
        return
    if k not in CFG:
        await state.clear(); return
    label, kind = CFG[k]
    if k == "topup":
        parts = [p for p in txt.replace(" ", "").split(",") if p.isdigit() and int(p) > 0]
        if not parts:
            await m.answer("Нужны числа через запятую, например <code>100,300,500,1000</code>."); return
        settings.put("topup", ",".join(parts))
    elif kind == "int":
        if not _is_num(txt):
            await m.answer("Нужно целое число."); return
        settings.put(k, int(round(float(txt.replace(",", ".")))))
    elif kind == "float":
        if not _is_num(txt):
            await m.answer("Нужно число, например <code>0.7</code>."); return
        settings.put(k, float(txt.replace(",", ".")))
    else:
        settings.put(k, txt)
    settings.load_into_config()
    await state.clear()
    await m.answer(f"✅ <b>{label}</b> сохранено. Сейчас: <code>{html.escape(str(_cur(k)))}</code>",
                   reply_markup=ik([("‹ Назад", f"ss:{_page_of(k)}")]))


@router.callback_query(F.data == "pa")
async def promo_add(c: CallbackQuery, state: FSMContext):
    await state.set_state(S.cfg)
    await state.update_data(key="__promo")
    await show(c, "<b>Новый промокод</b>\nПришли строкой:\n<code>КОД СУММА_₽ АКТИВАЦИЙ</code>\n"
                  "Например: <code>SALE500 500 10</code>", ik([("Отмена", "ss:disc")]))
    await c.answer()


@router.callback_query(F.data.startswith("pd:"))
async def promo_del(c: CallbackQuery):
    code = c.data[3:]
    db.execute("DELETE FROM promo WHERE code=?", (code,))
    db.execute("DELETE FROM promo_used WHERE code=?", (code,))
    db.commit()
    await _show_disc(c)
    await c.answer(f"Удалён {code}", show_alert=True)
