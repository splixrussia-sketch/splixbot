import asyncio
import atexit
import os

import config
import settings
from loader import bot, dp
from handlers import wizard, admin, start, shop, projects, grant, tools, support, partner, misc
import worker
from webapp import start_web
from tunnel import start_tunnel

import logging
logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")

_LOCK = os.path.join(os.path.dirname(os.path.abspath(__file__)), ".bot.lock")


def _release_lock():
    try:
        if os.path.exists(_LOCK):
            os.remove(_LOCK)
    except OSError:
        pass


def _single_instance():
    """Не даём запустить второй экземпляр: иначе Telegram отдаёт 409 и /start «игнорится»."""
    try:
        with open(_LOCK) as f:
            old = int(f.read().strip())
    except (FileNotFoundError, ValueError):
        old = None
    if old is not None:
        alive = True
        try:
            os.kill(old, 0)
        except ProcessLookupError:
            alive = False
        except PermissionError:
            pass
        if alive:
            print(f"⚠️ Бот уже запущен (PID {old}). Второй экземпляр ломает Telegram — не запускай его.")
            raise SystemExit(1)
    with open(_LOCK, "w") as f:
        f.write(str(os.getpid()))
    atexit.register(_release_lock)


async def main():
    _single_instance()
    settings.load_into_config()
    for mod in (wizard, admin, start, misc, shop, projects, grant, tools, support, partner):
        dp.include_router(mod.router)
    asyncio.create_task(worker.run())
    asyncio.create_task(shop.subs_loop())
    await misc.set_commands(bot)
    await start_web()
    if config.AUTO_TUNNEL and not config.WEBAPP_URL:
        try:
            config.WEBAPP_URL = await start_tunnel(config.WEBAPP_PORT)
            print("Мини-приложение:", config.WEBAPP_URL)
            await bot.send_message(config.OWNER_ID, f"Мини-приложение запущено: {config.WEBAPP_URL}")
        except Exception as e:
            print("⚠️ Туннель не поднялся:", repr(e))
            print("   Мини-приложение будет недоступно. На Android cloudflared не запускается "
                  "(ET_EXEC). Впиши свой WEBAPP_URL в config.py или поставь AUTO_TUNNEL = False.")
    await dp.start_polling(bot)

if __name__ == "__main__":
    asyncio.run(main())
