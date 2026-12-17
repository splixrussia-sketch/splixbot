"""Изменяемые из /admin настройки магазина и оплаты.

Хранятся в таблице settings (ключи с префиксом ov_) и переопределяют config.py.
load_into_config() обновляет config «на месте», поэтому все модули, которые
держат ссылку на config.PRODUCTS / PRIVATE / MANUAL_PAY, сразу видят изменения.
"""
import config
from database import db

# Значения из config.py на момент импорта — база для сброса настроек.
BASE = {
    "products": {k: tuple(v) for k, v in config.PRODUCTS.items()},
    "private": {k: tuple(v) for k, v in config.PRIVATE.items()},
    "topup": list(config.TOPUP),
    "stars_rate": config.STARS_RATE,
    "kzt_rate": config.KZT_RATE,
    "rub_usdt": config.RUB_PER_USDT,
    "ref_percent": config.REF_PERCENT,
    "crypto_token": config.CRYPTO_TOKEN,
    "pay_dm": config.PAY_DM,
    "manual_pay": {k: tuple(v) for k, v in config.MANUAL_PAY.items()},
    "private_channel_id": config.PRIVATE_CHANNEL_ID,
    "reviews_url": config.REVIEWS_URL,
    "video_url": config.VIDEO_URL,
    "helper_url": config.HELPER_URL,
    "agreement_url": config.AGREEMENT_URL,
    "privacy_url": config.PRIVACY_URL,
    "stars_on": getattr(config, "STARS_ON", True),
    "balance_on": getattr(config, "BALANCE_ON", True),
}

_PREFIX = "ov_"


def _raw(k):
    r = db.execute("SELECT v FROM settings WHERE k=?", (_PREFIX + k,)).fetchone()
    return r[0] if r else None


def get(k, default=None):
    v = _raw(k)
    return default if v is None else v


def put(k, v):
    db.execute("INSERT INTO settings(k,v) VALUES(?,?) ON CONFLICT(k) DO UPDATE SET v=excluded.v",
               (_PREFIX + k, str(v)))
    db.commit()


def clear(k):
    db.execute("DELETE FROM settings WHERE k=?", (_PREFIX + k,))
    db.commit()


def _int(k, default):
    try:
        return int(round(float(_raw(k))))
    except (TypeError, ValueError):
        return default


def _float(k, default):
    try:
        return float(_raw(k))
    except (TypeError, ValueError):
        return default


def _str(k, default):
    v = _raw(k)
    return default if v is None else v


def _bool(k, default=False):
    v = _raw(k)
    return default if v is None else v == "1"


def topup():
    v = _raw("topup")
    if v is None:
        return list(BASE["topup"])
    out = [int(p) for p in v.replace(" ", "").split(",") if p.isdigit() and int(p) > 0]
    return out or list(BASE["topup"])


def discount():
    return max(0, min(95, _int("discount", 0)))


def cut(rub):
    """Применить глобальную скидку к цене в рублях."""
    d = discount()
    if not d or rub <= 0:
        return rub
    return max(1, round(rub * (100 - d) / 100))


def load_into_config():
    """Перенести настройки из БД в config (в т.ч. «на месте» для ссылочных dict)."""
    for pid in config.PRODUCTS:
        bname, brub, bstars = BASE["products"].get(pid, (pid, 0, 0))
        config.PRODUCTS[pid] = (_str(f"name_{pid}", bname),
                                _int(f"{pid}_rub", brub), _int(f"{pid}_stars", bstars))

    for pid in list(config.PRIVATE):
        bname, brub, bdays = BASE["private"].get(pid, (pid, 0, None))
        config.PRIVATE[pid] = (_str(f"privname_{pid}", bname), _int(f"priv_{pid}_rub", brub), bdays)

    config.TOPUP = topup()

    config.STARS_RATE = _float("stars_rate", BASE["stars_rate"])
    config.KZT_RATE = _float("kzt_rate", BASE["kzt_rate"])
    config.RUB_PER_USDT = _float("rub_usdt", BASE["rub_usdt"])
    config.REF_PERCENT = _int("ref_percent", BASE["ref_percent"])

    config.STARS_ON = _bool("stars_on", BASE["stars_on"])
    config.BALANCE_ON = _bool("balance_on", BASE["balance_on"])
    config.CRYPTO_TOKEN = _str("crypto_token", BASE["crypto_token"])
    config.PAY_DM = _str("pay_dm", BASE["pay_dm"])

    config.MANUAL_PAY.clear()
    if _bool("sbp_on", "sbp" in BASE["manual_pay"]):
        t, x = BASE["manual_pay"].get("sbp", ("СБП · QR", "Переведи на карту и нажми «Я оплатил»."))
        config.MANUAL_PAY["sbp"] = (_str("sbp_title", t), _str("sbp_text", x))
    if _bool("kaspi_on", "kaspi" in BASE["manual_pay"]):
        t, x = BASE["manual_pay"].get("kaspi", ("Kaspi", "Переведи на Kaspi и нажми «Я оплатил»."))
        config.MANUAL_PAY["kaspi"] = (_str("kaspi_title", t), _str("kaspi_text", x))

    config.PRIVATE_CHANNEL_ID = _int("private_channel_id", BASE["private_channel_id"])
    config.REVIEWS_URL = _str("reviews_url", BASE["reviews_url"])
    config.VIDEO_URL = _str("video_url", BASE["video_url"])
    config.HELPER_URL = _str("helper_url", BASE["helper_url"])
    config.AGREEMENT_URL = _str("agreement_url", BASE["agreement_url"])
    config.PRIVACY_URL = _str("privacy_url", BASE["privacy_url"])
