"""Поднимает бесплатный HTTPS-туннель Cloudflare к локальному мини-приложению.

Скачивает cloudflared рядом с ботом (один раз), запускает его и возвращает адрес вида
https://xxxx.trycloudflare.com. Домен и открытые порты на хостинге не нужны.
"""
import asyncio, os, platform, re, stat, urllib.request

BIN = os.path.join(os.path.dirname(os.path.abspath(__file__)), "cloudflared")


async def _drain(proc):
    while await proc.stderr.readline():
        pass


async def start_tunnel(port: int) -> str:
    if not os.path.exists(BIN):
        arch = "arm64" if platform.machine().lower() in ("aarch64", "arm64") else "amd64"
        url = f"https://github.com/cloudflare/cloudflared/releases/latest/download/cloudflared-linux-{arch}"
        await asyncio.to_thread(urllib.request.urlretrieve, url, BIN)
        os.chmod(BIN, os.stat(BIN).st_mode | stat.S_IEXEC)
    proc = await asyncio.create_subprocess_exec(
        BIN, "tunnel", "--url", f"http://127.0.0.1:{port}", "--no-autoupdate",
        stdout=asyncio.subprocess.DEVNULL, stderr=asyncio.subprocess.PIPE)

    async def find():
        while True:
            line = await proc.stderr.readline()
            if not line:
                raise RuntimeError("cloudflared завершился без адреса")
            m = re.search(rb"https://[a-z0-9-]+\.trycloudflare\.com", line)
            if m:
                return m.group().decode()

    url = await asyncio.wait_for(find(), 60)
    asyncio.create_task(_drain(proc))
    return url
