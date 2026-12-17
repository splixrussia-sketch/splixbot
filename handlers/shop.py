"""Магазин: товары, приватка, оплата (баланс, Telegram Stars, Crypto Bot, ручная СБП/Kaspi), пополнение."""
import asyncio, time
from urllib.parse import quote
import aiohttp
from aiogram import Router, F
from aiogram.filters import Command
from aiogram.types import Message, CallbackQuery, LabeledPrice, PreCheckoutQuery
import config
import settings
from config import PRODUCTS, PRIVATE
from database import db, ensure_user, is_free
from keyboards import ik
from loader import bot
from texts import T
from media import send_photo

EMO = {"ultra": "💎", "pro": "📦"}

router = Router()


def item(key):
    """key -> (название, цена ₽, цена Stars, тип)."""
    if key in PRODUCTS:
        n, r, s = PRODUCTS[key]
        if is_free():
            return n, 0, 0, "prod"
        return n, settings.cut(r), s, "prod"
    if key.startswith("priv:") and key[5:] in PRIVATE:
        n, r, _ = PRIVATE[key[5:]]
        if is_free():
            return f"Приватка · {n}", 0, 0, "priv"
        r = settings.cut(r)
        return f"Приватка · {n}", r, max(1, round(r * config.STARS_RATE)), "priv"
    if key.startswith("top:") and key[4:].isdigit():
        r = int(key[4:])
        return f"Пополнение {r} ₽", r, max(1, round(r * config.STARS_RATE)), "top"
    raise KeyError(key)


def bal(uid):
    ensure_user(uid)
    return db.execute("SELECT balance FROM users WHERE id=?", (uid,)).fetchone()[0]


# ───────── витрина ─────────
def price(rub) -> str:
    return "Бесплатно" if is_free() else f"{rub} ₽"


@router.message(F.text == "Магазин")
@router.message(Command("shop"))
async def shop(m: Message):
    rows = []
    for k in PRODUCTS:
        n, rub, _s, _kind = item(k)
        rows.append([(f"{EMO.get(k, '📦')} {n} · {price(rub)}", f"buy:{k}")])
    rows += [[("❓ В чём разница", "diff")], [("🔓 Приватка", "shop:priv"), ("👛 Баланс", "balance")],
             [("🏠 Главное меню", "menu")]]
    if is_free():
        text = "🎉 <b>Акция: всё бесплатно!</b>\n\n" + T("shop")
    elif settings.discount():
        text = f"🔥 <b>Скидка {settings.discount()}%</b>\n\n" + T("shop")
    else:
        text = T("shop")
    await m.answer(text, reply_markup=ik(*rows))


@router.callback_query(F.data.startswith("open_shop"))
async def open_shop(c: CallbackQuery):
    await shop(c.message); await c.answer()


@router.callback_query(F.data == "shop:priv")
async def priv(c: CallbackQuery):
    rows = []
    for k in PRIVATE:
        name, rub, _s, _kind = item(f"priv:{k}")
        rows.append([(f"{name} · {price(rub)}", f"buy:priv:{k}")])
    await c.message.answer(T("private"), reply_markup=ik(*rows, [("Назад в магазин", "open_shop")])); await c.answer()


@router.callback_query(F.data == "diff")
async def diff(c: CallbackQuery):
    await c.message.answer(T("diff")); await c.answer()


async def show_balance(msg: Message, uid):
    rows = [[(f"Пополнить на {a} ₽", f"buy:top:{a}")] for a in config.TOPUP]
    await msg.answer(T("balance", bal=f"{bal(uid):.0f}"), reply_markup=ik(*rows) if rows else None)


@router.callback_query(F.data == "balance")
async def balance(c: CallbackQuery):
    await show_balance(c.message, c.from_user.id); await c.answer()


@router.message(Command("balance"))
async def balance_cmd(m: Message):
    await show_balance(m, m.from_user.id)


@router.message(Command("prices"))
async def prices(m: Message):
    lines = []
    for k in PRODUCTS:
        n, r, _s, _kind = item(k)
        lines.append(f"• {n} — {price(r)}")
    for k in PRIVATE:
        n, r, _s, _kind = item(f"priv:{k}")
        lines.append(f"• {n} — {price(r)}")
    await m.answer("<b>Цены и тарифы</b>\n\n" + "\n".join(lines), reply_markup=ik([("Открыть магазин", "open_shop")]))


# ───────── страница товара и способы оплаты ─────────
def pay_kb(uid, key):
    name, rub, stars, kind = item(key)
    rows = []
    if kind != "top" and config.BALANCE_ON:
        rows.append([(f"С баланса · {rub} ₽ · на счёте {bal(uid):.0f} ₽", f"pay:bal:{key}")])
    back = "shop:priv" if key.startswith("priv:") else "open_shop"
    if config.PAY_DM:                      # оплата не боту, а лично владельцу в лс
        text = quote(f"Хочу оплатить: {name} · {rub} ₽ (мой ID {uid})")
        rows.append([(f"Оплатить в лс @{config.PAY_DM}", f"url:https://t.me/{config.PAY_DM}?text={text}")])
        rows.append([("Я оплатил", f"dm:{key}")])
        rows.append([("Назад к товару" if kind == "prod" else "Назад", f"buy:{key}" if kind == "prod" else back)])
        return ik(*rows)
    row = []
    if "sbp" in config.MANUAL_PAY:
        row.append((config.MANUAL_PAY["sbp"][0], f"pay:sbp:{key}"))
    if config.CRYPTO_TOKEN:
        row.append(("Crypto Bot", f"pay:crypto:{key}"))
    if row:
        rows.append(row)
    row = []
    if config.STARS_ON:
        row.append((f"Telegram Stars · {stars} ⭐", f"pay:stars:{key}"))
    if "kaspi" in config.MANUAL_PAY:
        row.append((f"{config.MANUAL_PAY['kaspi'][0]} · {rub * config.KZT_RATE:.0f} ₸", f"pay:kaspi:{key}"))
    if row:
        rows.append(row)
    rows.append([("Назад к товару" if kind == "prod" else "Назад", f"buy:{key}" if kind == "prod" else back)])
    return ik(*rows)


@router.callback_query(F.data.startswith("buy:"))
async def buy(c: CallbackQuery):
    key = c.data[4:]
    name, rub, _s, kind = item(key)
    if kind == "prod":
        text = T(f"prod_{key}", rub=rub, price=price(rub), stars=_s, rating=config.RATING, reviews=config.REVIEWS,
                 servers=config.SERVERS, online=config.ONLINE)
        row = [("📋 Весь функционал", f"feat:{key}")]
        if config.REVIEWS_URL:
            row.append(("🎉 Отзывы", "url:" + config.REVIEWS_URL))
        if is_free():
            top = [[("🎁 Получить бесплатно", f"free:{key}")]]
        elif config.STARS_ON:
            top = [[(f"💲 Оплатить {rub} ₽", f"pay:stars:{key}")], [("💳 Другой способ оплаты", f"more:{key}")]]
        else:
            top = [[("💲 Оплатить", f"more:{key}")]]
        kb = ik(*top, row, [("🏠 Назад в магазин", "open_shop")])
        await send_photo(c.message, f"{key}.jpg", text, kb)
    else:
        if is_free() and kind != "top":
            await c.message.answer(f"<b>{name}</b>\n\nСейчас бесплатно 🎉",
                                   reply_markup=ik([("🎁 Получить бесплатно", f"free:{key}")], [("Назад", "shop:priv")]))
        else:
            text = f"<b>{name}</b>\n\nК оплате: <b>{rub} ₽</b>\nВыбери способ оплаты:"
            await c.message.answer(text, reply_markup=pay_kb(c.from_user.id, key))
    await c.answer()


@router.callback_query(F.data.startswith("free:"))
async def get_free(c: CallbackQuery):
    key = c.data[5:]
    try:
        _, _, _, kind = item(key)
    except KeyError:
        await c.answer(); return
    if not is_free() or kind == "top":
        await c.answer("Акция закончилась — цены вернулись", show_alert=True); return
    await grant(c.from_user.id, key); await c.answer("Готово ✅")


@router.callback_query(F.data.startswith("more:"))
async def more_pay(c: CallbackQuery):
    key = c.data[5:]
    name, rub, _, _ = item(key)
    await c.message.answer(f"<b>{name}</b>\n\nК оплате: <b>{rub} ₽</b>\nВыбери способ оплаты:",
                           reply_markup=pay_kb(c.from_user.id, key)); await c.answer()


@router.callback_query(F.data.startswith("feat:"))
async def features(c: CallbackQuery):
    key = c.data[5:]
    if key not in PRODUCTS:
        await c.answer(); return
    _, rub, _, _ = item(key)
    btn = ("🎁 Получить бесплатно", f"free:{key}") if is_free() else (f"💲 Купить за {rub} ₽", f"fpay:{key}")
    await c.message.answer(T(f"feat_{key}"), reply_markup=ik([btn]))
    await c.answer()


@router.callback_query(F.data.startswith("fpay:"))
async def feat_pay(c: CallbackQuery):
    key = c.data[5:]
    if key not in PRODUCTS:
        await c.answer(); return
    name, rub, stars, _ = item(key)
    if is_free():
        await grant(c.from_user.id, key)
    elif config.STARS_ON:
        await c.message.answer_invoice(title=name, description=f"Покупка: {name}", payload=key, currency="XTR",
                                       prices=[LabeledPrice(label=name, amount=stars)])
    else:
        await c.message.answer(f"<b>{name}</b>\n\nК оплате: <b>{rub} ₽</b>\nВыбери способ оплаты:",
                               reply_markup=pay_kb(c.from_user.id, key))
    await c.answer()


@router.callback_query(F.data.startswith("pay:"))
async def pay(c: CallbackQuery):
    _, method, key = c.data.split(":", 2)
    uid = c.from_user.id
    name, rub, stars, kind = item(key)
    if is_free() and kind != "top":
        await grant(uid, key); await c.answer("Готово ✅"); return
    if method == "bal":
        if bal(uid) < rub:
            await c.answer(f"Не хватает {rub - bal(uid):.0f} ₽ — пополни баланс", show_alert=True); return
        db.execute("UPDATE users SET balance=balance-? WHERE id=? AND balance>=?", (rub, uid, rub)); db.commit()
        await grant(uid, key)
    elif method == "stars":
        await c.message.answer_invoice(title=name, description=f"Покупка: {name}", payload=key, currency="XTR",
                                       prices=[LabeledPrice(label=name, amount=stars)])
    elif method == "crypto":
        await crypto_invoice(c, key)
    elif method in config.MANUAL_PAY:
        amount = f"{rub * config.KZT_RATE:.0f} ₸" if method == "kaspi" else f"{rub} ₽"
        oid = db.execute("INSERT INTO orders(user, item, method, created) VALUES(?,?,?,?)",
                         (uid, key, method, time.time())).lastrowid
        db.commit()
        await c.message.answer(f"<b>{config.MANUAL_PAY[method][0]}</b> · {name}\nСумма: <b>{amount}</b>\n\n"
                               f"{config.MANUAL_PAY[method][1]}\n\nПосле перевода нажми «Я оплатил».",
                               reply_markup=ik([("Я оплатил", f"man:{oid}")], [("Назад", "cancel")]))
    await c.answer()


@router.callback_query(F.data.startswith("dm:"))
async def dm_paid(c: CallbackQuery):
    key, uid = c.data[3:], c.from_user.id
    try:
        name, rub, _, _ = item(key)
    except KeyError:
        await c.answer("Товар не найден", show_alert=True); return
    if db.execute("SELECT 1 FROM orders WHERE user=? AND item=? AND method='dm' AND status='check'", (uid, key)).fetchone():
        await c.answer("Заявка уже отправлена — жди подтверждения", show_alert=True); return
    oid = db.execute("INSERT INTO orders(user, item, method, status, created) VALUES(?,?,?,?,?)",
                     (uid, key, "dm", "check", time.time())).lastrowid
    db.commit()
    u = c.from_user
    await bot.send_message(config.OWNER_ID, f"💳 Заявка #{oid}: <b>{name}</b> · {rub} ₽\n"
                           f"От: {u.full_name} (<code>{u.id}</code>{' @' + u.username if u.username else ''})",
                           reply_markup=ik([("Подтвердить", f"ok:{oid}"), ("Отклонить", f"no:{oid}")]))
    await c.message.answer(f"✅ Заявка отправлена. Как только @{config.PAY_DM} подтвердит оплату — пришлю доступ.")
    await c.answer()


# ───────── Stars ─────────
@router.pre_checkout_query()
async def precheck(q: PreCheckoutQuery):
    await q.answer(ok=True)


@router.message(F.successful_payment)
async def paid(m: Message):
    await grant(m.from_user.id, m.successful_payment.invoice_payload)


# ───────── Crypto Bot ─────────
CRYPTO = "https://pay.crypt.bot/api/"


async def crypto_call(method, **params):
    async with aiohttp.ClientSession(headers={"Crypto-Pay-API-Token": config.CRYPTO_TOKEN}) as s:
        async with s.get(CRYPTO + method, params=params, timeout=aiohttp.ClientTimeout(total=15)) as r:
            return (await r.json())["result"]


async def crypto_invoice(c: CallbackQuery, key):
    name, rub, _, _ = item(key)
    try:
        inv = await crypto_call("createInvoice", asset="USDT", amount=f"{rub / config.RUB_PER_USDT:.2f}",
                                description=name, expires_in=3600)
    except Exception:
        await c.message.answer("⚠️ Crypto Bot сейчас недоступен, выбери другой способ."); return
    oid = db.execute("INSERT INTO orders(user, item, method, ext, created) VALUES(?,?,?,?,?)",
                     (c.from_user.id, key, "crypto", str(inv["invoice_id"]), time.time())).lastrowid
    db.commit()
    await c.message.answer(f"<b>Crypto Bot</b> · {name}\nСумма: <b>{inv['amount']} USDT</b>",
                           reply_markup=ik([("Перейти к оплате", "url:" + inv["bot_invoice_url"])],
                                           [("Проверить оплату", f"chk:{oid}")]))


@router.callback_query(F.data.startswith("chk:"))
async def check(c: CallbackQuery):
    oid = int(c.data[4:])
    o = db.execute("SELECT user, item, ext, status FROM orders WHERE id=? AND method='crypto'", (oid,)).fetchone()
    if not o or o[0] != c.from_user.id:
        await c.answer("Заказ не найден", show_alert=True); return
    if o[3] == "paid":
        await c.answer("Уже оплачено ✅", show_alert=True); return
    try:
        inv = (await crypto_call("getInvoices", invoice_ids=o[2]))["items"][0]
    except Exception:
        await c.answer("Не удалось проверить, попробуй позже", show_alert=True); return
    if inv["status"] != "paid":
        await c.answer("Оплата пока не пришла", show_alert=True); return
    db.execute("UPDATE orders SET status='paid' WHERE id=?", (oid,)); db.commit()
    await grant(o[0], o[1]); await c.answer()


# ───────── ручная оплата (СБП / Kaspi): подтверждает владелец ─────────
@router.callback_query(F.data.startswith("man:"))
async def manual(c: CallbackQuery):
    oid = int(c.data[4:])
    o = db.execute("SELECT user, item, method, status FROM orders WHERE id=?", (oid,)).fetchone()
    if not o or o[0] != c.from_user.id or o[3] != "wait":
        await c.answer("Заявка уже отправлена", show_alert=True); return
    db.execute("UPDATE orders SET status='check' WHERE id=?", (oid,)); db.commit()
    name, rub, _, _ = item(o[1])
    u = c.from_user
    await bot.send_message(config.OWNER_ID, f"💳 Заявка #{oid}: <b>{name}</b> · {rub} ₽ ({o[2]})\n"
                           f"От: {u.full_name} (<code>{u.id}</code>{' @' + u.username if u.username else ''})",
                           reply_markup=ik([("Подтвердить", f"ok:{oid}"), ("Отклонить", f"no:{oid}")]))
    await c.message.answer("✅ Заявка отправлена владельцу. Как только подтвердит — пришлю доступ."); await c.answer()


@router.callback_query(F.data.regexp(r"^(ok|no):\d+$"), F.from_user.id == config.OWNER_ID)
async def owner_decide(c: CallbackQuery):
    act, oid = c.data.split(":"); oid = int(oid)
    o = db.execute("SELECT user, item, status FROM orders WHERE id=?", (oid,)).fetchone()
    if not o or o[2] != "check":
        await c.answer("Уже обработано", show_alert=True); return
    db.execute("UPDATE orders SET status=? WHERE id=?", ("paid" if act == "ok" else "rejected", oid)); db.commit()
    await c.message.edit_text(c.message.html_text + ("\n\n✅ Подтверждено" if act == "ok" else "\n\n❌ Отклонено"))
    if act == "ok":
        await grant(o[0], o[1])
    else:
        await bot.send_message(o[0], "❌ Оплата не подтверждена. Если это ошибка — напиши /paysupport.")
    await c.answer()


# ───────── выдача покупки ─────────
def reward_ref(uid, rub):
    ref = db.execute("SELECT ref_by FROM users WHERE id=?", (uid,)).fetchone()[0]
    if ref and db.execute("SELECT purchased FROM users WHERE id=?", (ref,)).fetchone()[0]:   # антинакрутка
        bonus = rub * config.REF_PERCENT / 100
        db.execute("UPDATE users SET balance=balance+? WHERE id=?", (bonus, ref))
        db.execute("INSERT INTO earnings(user, amount, created) VALUES(?,?,?)", (ref, bonus, time.time()))


async def grant(uid, key):
    name, rub, _, kind = item(key)
    ensure_user(uid)
    if kind == "top":
        db.execute("UPDATE users SET balance=balance+? WHERE id=?", (rub, uid)); db.commit()
        await bot.send_message(uid, f"✅ Баланс пополнен на <b>{rub} ₽</b>. Сейчас на счёте: <b>{bal(uid):.0f} ₽</b>")
        return
    if rub > 0:
        db.execute("UPDATE users SET purchased=1 WHERE id=?", (uid,))
        reward_ref(uid, rub)
    if kind == "prod":
        db.execute("INSERT INTO projects(user, product, created) VALUES(?,?,?)", (uid, key, time.time())); db.commit()
        await bot.send_message(uid, T("paid", name=name))
        return
    days = PRIVATE[key[5:]][2]
    db.execute("INSERT INTO subs(user, plan, expires, created) VALUES(?,?,?,?)",
               (uid, key[5:], time.time() + days * 86400 if days else None, time.time())); db.commit()
    if not config.PRIVATE_CHANNEL_ID:
        await bot.send_message(uid, T("priv_nolink"))
        await bot.send_message(config.OWNER_ID, f"🔓 Куплена приватка ({name}) пользователем <code>{uid}</code>. "
                                                "PRIVATE_CHANNEL_ID не задан — отправь ссылку вручную.")
        return
    link = await bot.create_chat_invite_link(config.PRIVATE_CHANNEL_ID, member_limit=1, name=str(uid))
    await bot.send_message(uid, T("priv_done", link=link.invite_link))


async def subs_loop():
    """Раз в час закрывает доступ к каналу тем, у кого подписка закончилась."""
    while True:
        await asyncio.sleep(3600)
        if not config.PRIVATE_CHANNEL_ID:
            continue
        for uid, in db.execute("SELECT DISTINCT user FROM subs WHERE expires IS NOT NULL AND expires<?", (time.time(),)).fetchall():
            if db.execute("SELECT 1 FROM subs WHERE user=? AND (expires IS NULL OR expires>=?)", (uid, time.time())).fetchone():
                continue
            try:
                await bot.ban_chat_member(config.PRIVATE_CHANNEL_ID, uid)
                await bot.unban_chat_member(config.PRIVATE_CHANNEL_ID, uid, only_if_banned=True)
                await bot.send_message(uid, T("priv_end"))
            except Exception:
                pass
            db.execute("DELETE FROM subs WHERE user=? AND expires IS NOT NULL AND expires<?", (uid, time.time())); db.commit()
