"""Telegram-бот: отвечает через модель OpenRouter, с базой знаний как инструкцией.
Владелец пополняет базу в /admin: текст (заголовок, ключевые слова, ответ) или файл .pwn.
Если ключ OpenRouter не задан или модель не ответила, бот ищет ответ по базе."""
import os, time, re, sqlite3, traceback
from pathlib import Path
import requests

# Читаем ключи из файла .env рядом с bot.py (строки вида КЛЮЧ=значение)
_ENV = Path(__file__).resolve().parent / ".env"
if _ENV.exists():
    for _line in _ENV.read_text(encoding="utf-8").splitlines():
        _line = _line.strip()
        if _line and not _line.startswith("#") and "=" in _line:
            _k, _v = _line.split("=", 1)
            os.environ.setdefault(_k.strip(), _v.strip().strip('"').strip("'"))

TG = os.environ["TELEGRAM_TOKEN"]
OWNER_ID = int(os.environ.get("OWNER_ID", "8018644395"))
OR_KEY = os.environ.get("OPENROUTER_API_KEY", "")
OR_MODEL = os.environ.get("OPENROUTER_MODEL", "meta-llama/llama-3.3-70b-instruct:free")
BASE = Path(__file__).resolve().parent
API = f"https://api.telegram.org/bot{TG}"
FILES = BASE / "files"
FILES.mkdir(exist_ok=True)
SYSTEM_MD = BASE / "system_prompt.md"

DB = sqlite3.connect(BASE / "bot.db", check_same_thread=False)
DB.row_factory = sqlite3.Row
DB.executescript("""
CREATE TABLE IF NOT EXISTS users(id INTEGER PRIMARY KEY, name TEXT, first_seen INTEGER,
  sub_until INTEGER DEFAULT 0, banned INTEGER DEFAULT 0, asked INTEGER DEFAULT 0);
CREATE TABLE IF NOT EXISTS kb(id INTEGER PRIMARY KEY AUTOINCREMENT, title TEXT, keys TEXT,
  body TEXT, file_name TEXT, created INTEGER);
CREATE TABLE IF NOT EXISTS queries(id INTEGER PRIMARY KEY AUTOINCREMENT, uid INTEGER, ts INTEGER,
  text TEXT, found INTEGER);
CREATE TABLE IF NOT EXISTS settings(key TEXT PRIMARY KEY, value TEXT);
CREATE TABLE IF NOT EXISTS state(uid INTEGER PRIMARY KEY, action TEXT, data TEXT);
""")
DB.commit()


# ---------- базовые штуки ----------
def get_set(key, default=None):
    r = DB.execute("SELECT value FROM settings WHERE key=?", (key,)).fetchone()
    return r["value"] if r else default


def set_set(key, value):
    DB.execute("INSERT INTO settings(key,value) VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
               (key, str(value)))
    DB.commit()


def user(uid, name=""):
    r = DB.execute("SELECT * FROM users WHERE id=?", (uid,)).fetchone()
    if r is None:
        DB.execute("INSERT INTO users(id,name,first_seen) VALUES(?,?,?)", (uid, name, int(time.time())))
        DB.commit()
        r = DB.execute("SELECT * FROM users WHERE id=?", (uid,)).fetchone()
    elif name and r["name"] != name:
        DB.execute("UPDATE users SET name=? WHERE id=?", (name, uid))
        DB.commit()
    return r


def fmt(ts):
    return "нет" if not ts else time.strftime("%d.%m.%Y %H:%M", time.gmtime(int(ts) + 10800))


def has_access(uid):
    if uid == OWNER_ID:
        return True
    u = user(uid)
    if u["banned"]:
        return False
    if get_set("public", "0") == "1":
        return True
    return (u["sub_until"] or 0) > time.time()


# ---------- поиск по базе ----------
WORD = re.compile(r"[a-zа-я0-9_]+")
STOP = {"как", "что", "где", "для", "или", "это", "мне", "дай", "покажи", "если", "можно", "надо", "есть",
        "the", "and", "with", "про", "при", "над", "под", "без", "нет", "там", "тут", "все", "вот"}


def stems(s):
    out = set()
    for w in WORD.findall(s.lower().replace("ё", "е")):
        if len(w) < 2 or w in STOP:
            continue
        out.add(w[:5] if len(w) > 5 else w)     # грубая отсечка окончаний: команды/команду/командой
    return out


def search_top(q, k=1):
    qs = stems(q)
    if not qs:
        return []
    scored = []
    for r in DB.execute("SELECT * FROM kb"):
        s = (3 * len(qs & stems(r["title"])) + 2 * len(qs & stems(r["keys"] or ""))
             + len(qs & stems(r["body"] or "")))
        if s > 0:
            scored.append((s, r))
    scored.sort(key=lambda x: -x[0])
    return [r for _, r in scored[:k]]


def search(q):
    top = search_top(q, 1)
    return top[0] if top else None


def kb_add(title, keys, body, file_name=None):
    DB.execute("INSERT INTO kb(title,keys,body,file_name,created) VALUES(?,?,?,?,?)",
               (title.strip(), keys.strip(), body.strip(), file_name, int(time.time())))
    DB.commit()


def kb_import_system():
    """Если база пустая, один раз загружаем знания из system_prompt.md по заголовкам."""
    if DB.execute("SELECT COUNT(*) FROM kb").fetchone()[0] or not SYSTEM_MD.exists():
        return
    title, buf = None, []
    for line in SYSTEM_MD.read_text(encoding="utf-8").splitlines() + ["# __end__"]:
        if line.startswith("# ") or line.startswith("## "):
            if title and buf:
                kb_add(title, "", "\n".join(buf))
            title = line.lstrip("#").strip()
            buf = []
        else:
            buf.append(line)


# ---------- Telegram ----------
def tg(method, **kw):
    r = requests.post(f"{API}/{method}", json=kw, timeout=70)
    r.raise_for_status()
    return r.json()["result"]


def btn(text, data):
    return {"text": text, "callback_data": data}


def send(chat, text, kb=None):
    parts = [text[i:i + 3900] for i in range(0, len(text), 3900)] or ["·"]
    for n, part in enumerate(parts):
        kw = {"chat_id": chat, "text": part}
        if kb and n == len(parts) - 1:
            kw["reply_markup"] = {"inline_keyboard": kb}
        tg("sendMessage", **kw)


def edit(chat, mid, text, kb):
    try:
        tg("editMessageText", chat_id=chat, message_id=mid, text=text[:4000], reply_markup={"inline_keyboard": kb})
    except Exception:
        send(chat, text, kb)


def send_file_path(chat, path, caption=""):
    with open(path, "rb") as f:
        requests.post(f"{API}/sendDocument", data={"chat_id": chat, "caption": caption[:900]},
                      files={"document": (Path(path).name, f)}, timeout=120).raise_for_status()


def download(file_id, dest):
    info = tg("getFile", file_id=file_id)
    data = requests.get(f"https://api.telegram.org/file/bot{TG}/{info['file_path']}", timeout=120).content
    dest.write_bytes(data)


# ---------- меню владельца ----------
def admin_menu():
    return [[btn("📊 Статистика", "st"), btn("👥 Пользователи", "us:0")],
            [btn("📚 База знаний", "kb"), btn("🔎 Найти по ID", "uf")],
            [btn("📢 Рассылка", "bc"), btn("🌐 Доступ всем: " + ("вкл" if get_set("public", "0") == "1" else "выкл"), "pub")]]


def stats_text():
    now = int(time.time())
    users = DB.execute("SELECT COUNT(*) FROM users").fetchone()[0]
    subs = DB.execute("SELECT COUNT(*) FROM users WHERE sub_until>?", (now,)).fetchone()[0]
    q_all = DB.execute("SELECT COUNT(*) FROM queries").fetchone()[0]
    q_24 = DB.execute("SELECT COUNT(*) FROM queries WHERE ts>?", (now - 86400,)).fetchone()[0]
    miss = DB.execute("SELECT text, COUNT(*) c FROM queries WHERE found=0 AND ts>? GROUP BY text ORDER BY c DESC LIMIT 8",
                      (now - 7 * 86400,)).fetchall()
    kb_n = DB.execute("SELECT COUNT(*) FROM kb").fetchone()[0]
    lines = ["📊 Статистика",
             f"Пользователей: {users}, с доступом по подписке: {subs}",
             f"Записей в базе знаний: {kb_n}",
             f"Вопросов всего: {q_all}, за 24 часа: {q_24}"]
    if miss:
        lines.append("\nБез ответа за 7 дней (добавь в базу):")
        lines += [f"• {m['text'][:80]} ({m['c']})" for m in miss]
    return "\n".join(lines)


def users_kb(page):
    rows = DB.execute("SELECT id,name,sub_until,banned FROM users ORDER BY first_seen DESC LIMIT 10 OFFSET ?",
                      (page * 10,)).fetchall()
    kb = [[btn(("🚫 " if r["banned"] else "⭐ " if (r["sub_until"] or 0) > time.time() else "• ")
                + (r["name"] or str(r["id"])), f"u:{r['id']}")] for r in rows]
    nav = []
    if page > 0:
        nav.append(btn("◀️", f"us:{page - 1}"))
    if len(rows) == 10:
        nav.append(btn("▶️", f"us:{page + 1}"))
    if nav:
        kb.append(nav)
    kb.append([btn("🏠 Меню", "adm")])
    return kb


def user_card(uid):
    u = user(uid)
    text = (f"👤 {u['name'] or '-'} | id {uid}\n"
            f"Доступ по подписке до: {fmt(u['sub_until'])}\n"
            f"Вопросов: {u['asked']}\n"
            f"Бан: {'да' if u['banned'] else 'нет'}")
    kb = [[btn("👑 Доступ на N дней", f"sub:{uid}"), btn("🚫 Бан / разбан", f"ban:{uid}")],
          [btn("🔙 К списку", "us:0"), btn("🏠 Меню", "adm")]]
    return text, kb


def kb_menu():
    n = DB.execute("SELECT COUNT(*) FROM kb").fetchone()[0]
    kb = [[btn("➕ Текст", "kbt"), btn("📎 Файл", "kbf")],
          [btn("📋 Список записей", "kbl:0")],
          [btn("🏠 Меню", "adm")]]
    return f"📚 База знаний: {n} записей.\n\nДобавить текст: первой строкой заголовок, второй — ключевые слова через запятую, дальше ответ.", kb


def kb_list(page):
    rows = DB.execute("SELECT id,title FROM kb ORDER BY id DESC LIMIT 10 OFFSET ?", (page * 10,)).fetchall()
    kb = [[btn(f"{r['title'][:40]}", f"kv:{r['id']}")] for r in rows]
    nav = []
    if page > 0:
        nav.append(btn("◀️", f"kbl:{page - 1}"))
    if len(rows) == 10:
        nav.append(btn("▶️", f"kbl:{page + 1}"))
    if nav:
        kb.append(nav)
    kb.append([btn("🔙 База знаний", "kb")])
    return kb


# ---------- состояния ввода ----------
def set_state(uid, action, data=""):
    DB.execute("INSERT INTO state(uid,action,data) VALUES(?,?,?) ON CONFLICT(uid) DO UPDATE SET action=excluded.action, data=excluded.data",
               (uid, action, data))
    DB.commit()


def admin_input(uid, chat, text):
    row = DB.execute("SELECT action,data FROM state WHERE uid=?", (uid,)).fetchone()
    DB.execute("DELETE FROM state WHERE uid=?", (uid,))
    DB.commit()
    action, data = row["action"], row["data"]
    if action == "kbt":
        lines = text.split("\n", 2)
        if len(lines) < 3:
            return send(chat, "Нужно три части: заголовок, ключевые слова, ответ. Каждое с новой строки. Попробуй ещё раз через «Текст».", admin_menu())
        kb_add(lines[0], lines[1], lines[2])
        return send(chat, f"Добавлено: «{lines[0]}».", admin_menu())
    if action == "bc":
        ids = [r["id"] for r in DB.execute("SELECT id FROM users WHERE banned=0").fetchall()]
        ok = fail = 0
        for i in ids:
            try:
                send(i, text)
                ok += 1
            except Exception:
                fail += 1
            time.sleep(0.05)
        return send(chat, f"Рассылка: доставлено {ok}, ошибок {fail}.", admin_menu())
    if action == "uf":
        try:
            t = int(text)
        except ValueError:
            return send(chat, "Нужен числовой ID.", admin_menu())
        t_text, kb = user_card(t)
        return send(chat, t_text, kb)
    try:
        n = int(text)
    except ValueError:
        return send(chat, "Нужно число.", admin_menu())
    t = int(data)
    if action == "sub":
        u = user(t)
        base = max(time.time(), u["sub_until"] or 0)
        new = int(base + n * 86400)
        DB.execute("UPDATE users SET sub_until=? WHERE id=?", (new, t))
        DB.commit()
        notify(t, f"Тебе открыт доступ к боту до {fmt(new)}.")
        t_text, kb = user_card(t)
        return send(chat, f"Доступ выдан до {fmt(new)}.\n\n" + t_text, kb)


def notify(uid, text):
    try:
        send(uid, text)
    except Exception:
        pass


def kb_add_file(msg, chat):
    doc = msg["document"]
    cap = (msg.get("caption") or "").strip()
    parts = [p.strip() for p in cap.split("|")]
    title = parts[0] if parts and parts[0] else doc.get("file_name", "файл")
    keys = parts[1] if len(parts) > 1 else ""
    body = parts[2] if len(parts) > 2 else ""
    name = re.sub(r"[^A-Za-z0-9_.\-]", "_", doc.get("file_name", "file.pwn"))
    dest = FILES / f"{int(time.time())}_{name}"
    download(doc["file_id"], dest)
    kb_add(title, keys, body, dest.name)
    DB.execute("DELETE FROM state WHERE uid=?", (OWNER_ID,))
    DB.commit()
    send(chat, f"Файл добавлен: «{title}».", admin_menu())


# ---------- ответы пользователям ----------
_SYS_CACHE = {"text": None}


def system_text():
    if _SYS_CACHE["text"] is None and SYSTEM_MD.exists():
        _SYS_CACHE["text"] = SYSTEM_MD.read_text(encoding="utf-8")
    return _SYS_CACHE["text"] or ""


def ask_llm(question, hits):
    """Отправляет вопрос в OpenRouter. Возвращает текст ответа или None при ошибке."""
    if not OR_KEY:
        return None
    ctx = "\n\n".join(f"### {r['title']}\n{r['body'] or ''}" for r in hits)
    system = system_text() + ("\n\n# Найденные записи базы\n" + ctx if ctx else "")
    try:
        r = requests.post(
            "https://openrouter.ai/api/v1/chat/completions",
            headers={"Authorization": f"Bearer {OR_KEY}", "Content-Type": "application/json"},
            json={"model": OR_MODEL,
                  "messages": [{"role": "system", "content": system},
                               {"role": "user", "content": question}]},
            timeout=90)
        if r.status_code != 200:
            print("OpenRouter ошибка", r.status_code, r.text[:300], flush=True)
            return None
        return r.json()["choices"][0]["message"]["content"].strip()
    except Exception as e:
        print("OpenRouter исключение:", e, flush=True)
        return None


def answer(uid, chat, text):
    hits = search_top(text, 3)
    r = hits[0] if hits else None
    DB.execute("INSERT INTO queries(uid,ts,text,found) VALUES(?,?,?,?)", (uid, int(time.time()), text[:200], 1 if r else 0))
    DB.execute("UPDATE users SET asked=asked+1 WHERE id=?", (uid,))
    DB.commit()
    reply = ask_llm(text, hits)
    if reply:
        return send(chat, reply)
    if not r:
        return send(chat, "Не нашёл ответа в базе. Опиши задачу по-другому или напиши владельцу, он добавит.")
    body = r["body"] or ""
    send(chat, f"📌 {r['title']}\n\n{body}" if body else f"📌 {r['title']}")
    if r["file_name"]:
        send_file_path(chat, FILES / r["file_name"], caption=r["title"])


HELP = ("Пиши вопрос обычным текстом, например: «как сделать команду», «шаблон админ-команды», «ошибка load failed».\n"
        "/list — список тем в базе.")


def handle_message(msg):
    chat = msg["chat"]["id"]
    uid = msg["from"]["id"]
    user(uid, msg["from"].get("username") or msg["from"].get("first_name", ""))
    text = (msg.get("text") or msg.get("caption") or "").strip()

    if uid == OWNER_ID:
        if text == "/admin":
            return send(chat, "🛠 Админ-панель", admin_menu())
        if text == "/cancel":
            DB.execute("DELETE FROM state WHERE uid=?", (uid,))
            DB.commit()
            return send(chat, "Отменено.", admin_menu())
        st = DB.execute("SELECT action FROM state WHERE uid=?", (uid,)).fetchone()
        if st and st["action"] == "kbf" and msg.get("document"):
            return kb_add_file(msg, chat)
        if st and text:
            return admin_input(uid, chat, text)

    if text in ("/start", "/help"):
        return send(chat, HELP)
    if text == "/list":
        titles = [r["title"] for r in DB.execute("SELECT title FROM kb ORDER BY title LIMIT 80").fetchall()]
        return send(chat, "Темы в базе:\n" + ("\n".join("• " + t for t in titles) if titles else "пока пусто"))
    if not has_access(uid):
        return send(chat, "Доступ закрыт. Напиши владельцу, он откроет.")
    if text:
        return answer(uid, chat, text)
    send(chat, "Пришли текст вопроса.")


def handle_callback(cb):
    uid = cb["from"]["id"]
    data = cb.get("data", "")
    m = cb.get("message")
    chat = m["chat"]["id"] if m else uid
    mid = m["message_id"] if m else None
    tg("answerCallbackQuery", callback_query_id=cb["id"])
    if uid != OWNER_ID:
        return

    def show(text, kb):
        if mid:
            edit(chat, mid, text, kb)
        else:
            send(chat, text, kb)

    if data == "adm":
        show("🛠 Админ-панель", admin_menu())
    elif data == "st":
        show(stats_text(), [[btn("🏠 Меню", "adm")]])
    elif data.startswith("us:"):
        show("👥 Пользователи (новые сверху):", users_kb(int(data[3:])))
    elif data.startswith("u:"):
        t, kb = user_card(int(data[2:]))
        show(t, kb)
    elif data.startswith("sub:"):
        set_state(uid, "sub", data[4:])
        send(chat, "Сколько дней доступа выдать? Напиши число, например 30. /cancel — отмена.")
    elif data.startswith("ban:"):
        t = int(data[4:])
        DB.execute("UPDATE users SET banned=? WHERE id=?", (0 if user(t)["banned"] else 1, t))
        DB.commit()
        t_text, kb = user_card(t)
        show(t_text, kb)
    elif data == "uf":
        set_state(uid, "uf")
        send(chat, "Напиши ID пользователя. /cancel — отмена.")
    elif data == "bc":
        set_state(uid, "bc")
        send(chat, "Напиши текст рассылки одним сообщением. /cancel — отмена.")
    elif data == "pub":
        set_set("public", "0" if get_set("public", "0") == "1" else "1")
        show(admin_menu_title(), admin_menu())
    elif data == "kb":
        t, kb = kb_menu()
        show(t, kb)
    elif data == "kbt":
        set_state(uid, "kbt")
        send(chat, "Пришли запись в три строки:\n1) заголовок\n2) ключевые слова через запятую\n3) сам ответ (можно длинный, с кодом)\n/cancel — отмена.")
    elif data == "kbf":
        set_state(uid, "kbf")
        send(chat, "Пришли файл .pwn или .txt. В подписи к файлу: заголовок | ключевые слова | короткое описание.\n/cancel — отмена.")
    elif data.startswith("kbl:"):
        show("📋 Записи базы:", kb_list(int(data[4:])))
    elif data.startswith("kv:"):
        r = DB.execute("SELECT * FROM kb WHERE id=?", (int(data[3:]),)).fetchone()
        if not r:
            return show("Запись не найдена.", kb_list(0))
        txt = f"📌 {r['title']}\nКлючи: {r['keys'] or '-'}\n\n{(r['body'] or '')[:600]}"
        if r["file_name"]:
            txt += f"\n\n📎 файл: {r['file_name']}"
        show(txt, [[btn("🗑 Удалить", f"kd:{r['id']}")], [btn("🔙 К списку", "kbl:0")]])
    elif data.startswith("kd:"):
        DB.execute("DELETE FROM kb WHERE id=?", (int(data[3:]),))
        DB.commit()
        show("🗑 Запись удалена.", kb_list(0))


def admin_menu_title():
    return "🛠 Админ-панель"


def main():
    kb_import_system()
    off = 0
    print("бот запущен", flush=True)
    while True:
        try:
            for u in tg("getUpdates", offset=off, timeout=50, allowed_updates=["message", "callback_query"]):
                off = u["update_id"] + 1
                try:
                    if "message" in u:
                        handle_message(u["message"])
                    elif "callback_query" in u:
                        handle_callback(u["callback_query"])
                except Exception:
                    traceback.print_exc()
        except Exception as e:
            print("ошибка цикла:", e, flush=True)
            time.sleep(5)


if __name__ == "__main__":
    main()
