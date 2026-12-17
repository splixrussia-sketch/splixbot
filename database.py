import sqlite3, time
from config import LIMITS

db = sqlite3.connect("bot.db")
db.executescript("""
CREATE TABLE IF NOT EXISTS users(id INTEGER PRIMARY KEY, ref_by INTEGER,
  balance REAL DEFAULT 0, purchased INTEGER DEFAULT 0);
CREATE TABLE IF NOT EXISTS projects(id INTEGER PRIMARY KEY AUTOINCREMENT,
  user INTEGER, product TEXT, status TEXT DEFAULT 'new', created REAL);
CREATE TABLE IF NOT EXISTS jobs(id INTEGER PRIMARY KEY AUTOINCREMENT,
  user INTEGER, kind TEXT, status TEXT DEFAULT 'queued', created REAL);
CREATE TABLE IF NOT EXISTS earnings(id INTEGER PRIMARY KEY AUTOINCREMENT,
  user INTEGER, amount REAL, created REAL);
""")

def left(user: int, kind: str) -> int:
    used = db.execute(
        "SELECT COUNT(*) FROM jobs WHERE user=? AND kind=? AND created>?",
        (user, kind, time.time() - 86400)).fetchone()[0]
    return max(0, LIMITS[kind] - used)

def add_job(user: int, kind: str):
    db.execute("INSERT INTO jobs(user, kind, created) VALUES(?,?,?)",
               (user, kind, time.time()))
    db.commit()

db.executescript("""
CREATE TABLE IF NOT EXISTS text_over(tkey TEXT PRIMARY KEY, html TEXT);
CREATE TABLE IF NOT EXISTS wizard_data(user INTEGER PRIMARY KEY, server TEXT, ftp_login TEXT,
  ftp_pass TEXT, db_login TEXT, db_pass TEXT, created REAL);
""")


def ensure_user(uid: int):
    db.execute("INSERT OR IGNORE INTO users(id) VALUES(?)", (uid,))
    db.commit()

for _col in ("ftp_host", "db_host"):      # новые поля мини-приложения
    try:
        db.execute(f"ALTER TABLE wizard_data ADD COLUMN {_col} TEXT")
    except sqlite3.OperationalError:
        pass
db.commit()

db.executescript("""
CREATE TABLE IF NOT EXISTS orders(id INTEGER PRIMARY KEY AUTOINCREMENT, user INTEGER, item TEXT, method TEXT,
  ext TEXT, status TEXT DEFAULT 'wait', created REAL);
CREATE TABLE IF NOT EXISTS subs(user INTEGER, plan TEXT, expires REAL, created REAL);
CREATE TABLE IF NOT EXISTS support_map(mid INTEGER PRIMARY KEY, user INTEGER);
CREATE TABLE IF NOT EXISTS promo(code TEXT PRIMARY KEY, amount REAL, uses INTEGER);
CREATE TABLE IF NOT EXISTS promo_used(code TEXT, user INTEGER, PRIMARY KEY(code, user));
""")
db.commit()

db.executescript("""
CREATE TABLE IF NOT EXISTS ai_consent(user INTEGER PRIMARY KEY, ok INTEGER DEFAULT 0);
""")
db.commit()

db.execute("CREATE TABLE IF NOT EXISTS settings(k TEXT PRIMARY KEY, v TEXT)")
db.commit()


def is_free() -> bool:
    """Режим «всё бесплатно» (переключается в /admin)."""
    r = db.execute("SELECT v FROM settings WHERE k='free_mode'").fetchone()
    return bool(r and r[0] == "1")


def set_free(on: bool):
    db.execute("INSERT INTO settings(k, v) VALUES('free_mode', ?) ON CONFLICT(k) DO UPDATE SET v=excluded.v",
               ("1" if on else "0",))
    db.commit()
