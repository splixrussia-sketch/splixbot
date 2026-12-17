"""Мини-приложение «Бесплатный проект»: отдаёт webapp/index.html, проверяет FTP, принимает форму и собирает проект."""
import asyncio, base64, hashlib, hmac, html, io, json, re, time, zipfile
from ftplib import FTP
from pathlib import Path
from urllib.parse import parse_qsl

from aiohttp import web
import config
from database import db
from loader import bot

ROOT = Path(__file__).parent / "webapp"
TEMPLATE = Path(__file__).parent / "template"
COLORS = ["#3ee37a", "#2cc4d6", "#4a7cff", "#b57cff", "#ff5a68", "#f5b50a", "#ffffff"]

db.executescript("""
CREATE TABLE IF NOT EXISTS free_proj(id INTEGER PRIMARY KEY AUTOINCREMENT, user INTEGER, name TEXT, server TEXT,
  owner TEXT, mode TEXT, data TEXT, status TEXT DEFAULT 'queued', progress INTEGER DEFAULT 0, stage INTEGER DEFAULT 0,
  warn TEXT, error TEXT, created REAL);
""")
SECRETS = {}          # id проекта -> пароли; живут только в памяти и удаляются после сборки


# ───────────── проверки ─────────────
def _host_ok(h):
    if re.fullmatch(r"\d+(\.\d+){3}", h):
        return all(int(x) <= 255 for x in h.split("."))
    return bool(re.fullmatch(r"[A-Za-z0-9-]+(\.[A-Za-z0-9-]+)+", h))


def _split(v):
    m = re.fullmatch(r"(.+):(\d{1,5})", v)
    return (m.group(1), int(m.group(2))) if m else (v, None)


def _hostport(v, default=None, local=False):
    host, port = _split(v)
    if local and host in ("localhost", "127.0.0.1") and port is None:
        return host, default
    if not _host_ok(host) or (port is not None and not 1 <= port <= 65535):
        raise ValueError("Неверный адрес хоста")
    return host, port or default


def user_from_init(init_data):
    try:
        pairs = dict(parse_qsl(init_data, strict_parsing=True))
        got = pairs.pop("hash")
        dcs = "\n".join(f"{k}={v}" for k, v in sorted(pairs.items()))
        secret = hmac.new(b"WebAppData", config.TOKEN.encode(), hashlib.sha256).digest()
        if not hmac.compare_digest(hmac.new(secret, dcs.encode(), hashlib.sha256).hexdigest(), got):
            return None
        if time.time() - int(pairs["auth_date"]) > 86400:
            return None
        return int(json.loads(pairs["user"])["id"])
    except Exception:
        return None


def clean(d: dict):
    """Проверяет форму; возвращает (данные без паролей, пароли). Бросает ValueError с текстом ошибки."""
    def s(k, mx=200, req=True):
        v = d.get(k)
        v = v.strip() if isinstance(v, str) else ""
        if req and not v:
            raise ValueError(f"Не заполнено поле: {k}")
        if len(v) > mx:
            raise ValueError(f"Слишком длинное поле: {k}")
        return v

    def n(k, lo, hi):
        try:
            v = int(d.get(k))
        except Exception:
            raise ValueError(f"Неверное число: {k}")
        if not lo <= v <= hi:
            raise ValueError(f"Неверное значение: {k}")
        return v

    out = {}
    out["server"] = s("server", 60)
    host, port = _split(out["server"])
    if port is None or not 1 <= port <= 65535 or not _host_ok(host):
        raise ValueError("Неверный адрес сервера")
    out["name"] = s("name", 22)
    out["color"] = d.get("color") if d.get("color") in COLORS else COLORS[0]
    out["donate"], out["money"] = n("donate", 0, 100000), n("money", 0, 500)
    out["vip"], out["vip_level"], out["level"] = bool(d.get("vip")), n("vipLevel", 1, 5), n("level", 1, 100)
    out["owner"] = s("owner", 24)
    if not re.fullmatch(r"[A-Za-z][A-Za-z0-9]*_[A-Za-z][A-Za-z0-9]*", out["owner"]):
        raise ValueError("Ник в формате Имя_Фамилия")
    links = d.get("links") or {}
    out["links"] = {}
    for k in ("tg", "vk", "site"):
        l = links.get(k) or {}
        v = str(l.get("v", "")).strip()[:100]
        out["links"][k] = v if l.get("on") and v else ""
    out["mode"] = d.get("mode") if d.get("mode") in ("bot", "archive") else "archive"
    icon = d.get("icon")
    out["icon"] = None
    if isinstance(icon, str) and icon.startswith("data:image/png;base64,") and len(icon) < 400_000:
        out["icon"] = icon.split(",", 1)[1]
    sec = {}
    if out["mode"] == "bot":
        out["ftp_host"] = s("ftp_host", 100); _hostport(out["ftp_host"], 21)
        out["ftp_login"] = s("ftp_login", 64)
        out["db_host"] = s("db_host", 100); _hostport(out["db_host"], 3306, local=True)
        out["db_login"], out["db_name"] = s("db_login", 64), s("db_name", 64)
        sec = {"ftp_pass": s("ftp_pass", 128), "db_pass": s("db_pass", 128)}
        out["pma"] = s("pma", 200, req=False)
    return out, sec


# ───────────── FTP ─────────────
def ftp_login(host, login, password):
    h, p = _hostport(host, 21)
    ftp = FTP()
    ftp.connect(h, p, timeout=10)
    ftp.login(login, password)
    return ftp


def ftp_upload(host, login, password, files: dict):
    ftp = ftp_login(host, login, password)
    try:
        for path, data in files.items():
            parts = path.split("/")
            for d in parts[:-1]:
                try:
                    ftp.cwd(d)
                except Exception:
                    ftp.mkd(d); ftp.cwd(d)
            ftp.storbinary("STOR " + parts[-1], io.BytesIO(data))
            ftp.cwd("/")
    finally:
        try:
            ftp.quit()
        except Exception:
            pass


# ───────────── сборка ─────────────
def template_files():
    files = {}
    if TEMPLATE.exists():
        for p in sorted(TEMPLATE.rglob("*")):
            if p.is_file() and p.name != "README.txt":
                files[p.relative_to(TEMPLATE).as_posix()] = p.read_bytes()
    return files


def make_config(d):
    """belyash_config.txt — файл для APK (без паролей)."""
    L = d["links"]
    lines = [f"name={d['name']}", f"color={d['color']}", f"server={d['server']}", f"owner={d['owner']}", "owner_level=13",
             f"donate={d['donate']}", f"money={d['money'] * 1_000_000}", f"vip={d['vip_level'] if d['vip'] else 0}",
             f"level={d['level']}", f"tg={L['tg']}", f"vk={L['vk']}", f"site={L['site']}"]
    return ("\n".join(lines) + "\n").encode()


def make_settings(d, sec):
    s = {k: v for k, v in d.items() if k != "icon"}
    if sec:
        s["db"] = {"host": d["db_host"], "login": d["db_login"], "password": sec["db_pass"], "name": d["db_name"]}
    return json.dumps(s, ensure_ascii=False, indent=2).encode()


def make_zip(files, settings, icon_b64):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for path, data in files.items():
            z.writestr(path, data)
        z.writestr("belyash_settings.json", settings)
        if icon_b64:
            z.writestr("icon.png", base64.b64decode(icon_b64))
    return buf.getvalue()


def final_text(d, warn):
    name = html.escape(d["name"].lower())
    first = ("Архив мода и база — в файле выше. Залей их по FTP и импортируй database.sql."
             if d["mode"] == "archive" or warn else "Мод залит по FTP. Архив с базой — в файле выше, импортируй database.sql.")
    todo = ["Перезапусти сервер в панели хостинга.", "Открой базовый APK в MT Manager → папка assets.",
            "Закинь туда belyash_config.txt с заменой.", "Подпиши APK, установи и заходи."]
    txt = (f"<b>{name}</b> готов\n\n{first}\nСервер: <code>{html.escape(d['server'])}</code>\n"
           f"Владелец: <code>{html.escape(d['owner'])}</code> — 13 уровень админа при входе.\n\nОсталось:\n"
           + "\n".join(f"{i}. {t}" for i, t in enumerate(todo, 1)) + "\n\nВсё от А до Я показано в видео.")
    if warn:
        txt = f"⚠️ {html.escape(warn)}\n\n" + txt
    return txt


async def build(pid, uid, d, sec):
    from aiogram.types import BufferedInputFile
    from keyboards import ik

    def upd(**kw):
        db.execute("UPDATE free_proj SET " + ",".join(f"{k}=?" for k in kw) + " WHERE id=?", (*kw.values(), pid))
        db.commit()

    try:
        upd(status="running", stage=0, progress=5); await asyncio.sleep(0.7)
        files = await asyncio.to_thread(template_files)
        upd(stage=1, progress=33); await asyncio.sleep(0.7)
        cfg, settings = make_config(d), make_settings(d, sec)
        upd(stage=2, progress=66)
        data = await asyncio.to_thread(make_zip, files, settings, d["icon"])
        warn = None
        if d["mode"] == "bot":
            try:
                up = dict(files); up["belyash_settings.json"] = settings
                await asyncio.to_thread(ftp_upload, d["ftp_host"], d["ftp_login"], sec["ftp_pass"], up)
            except Exception as e:
                warn = f"Не удалось залить по FTP ({str(e)[:80]}). Залей архив сам."
        btns = []
        if config.VIDEO_URL:
            btns.append([("Видео: запуск от А до Я", "url:" + config.VIDEO_URL)])
        if config.HELPER_URL:
            btns.append([("Спросить помощника", "url:" + config.HELPER_URL)])
        await bot.send_document(uid, BufferedInputFile(data, "belyash_mod.zip"))
        await bot.send_document(uid, BufferedInputFile(cfg, "belyash_config.txt"), caption=final_text(d, warn),
                                reply_markup=ik(*btns) if btns else None)
        upd(status="done", stage=3, progress=100, warn=warn)
    except Exception as e:
        upd(status="error", error=f"Ошибка сборки: {str(e)[:120]}")
    finally:
        SECRETS.pop(pid, None)
        d.clear()


# ───────────── HTTP ─────────────
def jerr(msg, status=400):
    return web.json_response({"ok": False, "error": msg}, status=status)


async def index(_):
    return web.FileResponse(ROOT / "index.html", headers={"Cache-Control": "no-store"})


async def api_check_ftp(req):
    try:
        b = await req.json()
    except Exception:
        return jerr("Плохой запрос")
    if not user_from_init(b.get("initData", "")):
        return jerr("Открой мастер из Telegram", 403)
    try:
        host, login, pw = str(b.get("host", "")).strip(), str(b.get("login", "")), str(b.get("password", ""))
        ftp = await asyncio.to_thread(ftp_login, host, login, pw)
        try:
            ftp.quit()
        except Exception:
            pass
    except ValueError as e:
        return jerr(str(e))
    except Exception as e:
        return jerr(f"FTP: {str(e)[:100] or 'не удалось подключиться'}")
    return web.json_response({"ok": True})


async def api_submit(req):
    try:
        b = await req.json()
    except Exception:
        return jerr("Плохой запрос")
    uid = user_from_init(b.get("initData", ""))
    if not uid:
        return jerr("Открой мастер из Telegram", 403)
    if db.execute("SELECT 1 FROM free_proj WHERE user=? AND status IN ('queued','running')", (uid,)).fetchone():
        return jerr("Предыдущая сборка ещё идёт")
    try:
        d, sec = clean(b.get("data") or {})
    except ValueError as e:
        return jerr(str(e))
    cur = db.execute("INSERT INTO free_proj(user, name, server, owner, mode, data, created) VALUES(?,?,?,?,?,?,?)",
                     (uid, d["name"], d["server"], d["owner"], d["mode"],
                      json.dumps({k: v for k, v in d.items() if k != "icon"}, ensure_ascii=False), time.time()))
    db.commit()
    pid = cur.lastrowid
    SECRETS[pid] = sec
    asyncio.create_task(build(pid, uid, d, sec))
    return web.json_response({"ok": True, "id": pid})


async def api_status(req):
    try:
        b = await req.json()
    except Exception:
        return jerr("Плохой запрос")
    uid = user_from_init(b.get("initData", ""))
    if not uid:
        return jerr("Открой мастер из Telegram", 403)
    r = db.execute("SELECT status, progress, stage, warn, error FROM free_proj WHERE id=? AND user=?", (b.get("id"), uid)).fetchone()
    if not r:
        return jerr("Не найдено", 404)
    return web.json_response({"ok": True, "status": r[0], "progress": r[1], "stage": r[2], "warn": r[3], "error": r[4]})


async def start_web():
    app = web.Application(client_max_size=2 * 1024 * 1024)
    app.router.add_get("/", index)
    app.router.add_post("/api/check-ftp", api_check_ftp)
    app.router.add_post("/api/submit", api_submit)
    app.router.add_post("/api/status", api_status)
    runner = web.AppRunner(app)
    await runner.setup()
    await web.TCPSite(runner, "0.0.0.0", config.WEBAPP_PORT).start()
