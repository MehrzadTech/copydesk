"""Phone capture over the shop's Wi-Fi or hotspot (no internet needed).

The PC runs a small aiohttp server on the LAN. Pairing shows a QR code with
http://<pc-ip>:<port>/p/<one-time key>. The phone opens the page, takes the photo with its own
camera app and uploads it. Only requests carrying the current key are accepted, and the key
changes every time the pairing window opens.
"""
from __future__ import annotations

import asyncio
import hashlib
import secrets
import socket
import threading
import time
from pathlib import Path
from typing import Callable

from aiohttp import web

from .. import config

MAX_UPLOAD = 25 * 1024 * 1024
ALLOWED = {".jpg", ".jpeg", ".png", ".webp"}


def local_ips() -> list[str]:
    ips: list[str] = []
    try:  # Finds the LAN address; a UDP connect sends no packets.
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("10.255.255.255", 1))
        ips.append(s.getsockname()[0])
        s.close()
    except OSError:
        pass
    try:
        for info in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET):
            ip = info[4][0]
            if ip not in ips and not ip.startswith("127."):
                ips.append(ip)
    except OSError:
        pass
    return ips or ["127.0.0.1"]


def key_hash(key: str) -> str:
    return hashlib.sha256(key.encode()).hexdigest()


class PhoneServer:
    """Thread-hosted aiohttp server. on_file(path, side, device) is called in the server thread."""

    def __init__(self, incoming: Path, on_file: Callable[[Path, str, str], None],
                 port: int = config.PHONE_SERVER_PORT):
        self.incoming = incoming
        self.on_file = on_file
        self.port = port
        self.key = secrets.token_urlsafe(12)
        self.prompt = "front"
        self._loop: asyncio.AbstractEventLoop | None = None
        self._runner: web.AppRunner | None = None
        self._thread: threading.Thread | None = None
        self.started = threading.Event()
        self.error: str | None = None
        self.last_seen: float = 0.0

    # ---- public
    def url(self, ip: str | None = None) -> str:
        return f"http://{ip or local_ips()[0]}:{self.port}/p/{self.key}"

    def new_key(self) -> str:
        self.key = secrets.token_urlsafe(12)
        return self.key

    def start(self) -> None:
        if self._thread and self._thread.is_alive():
            return
        self._thread = threading.Thread(target=self._run, name="phone-server", daemon=True)
        self._thread.start()
        self.started.wait(5)

    def stop(self) -> None:
        if self._loop and self._runner:
            fut = asyncio.run_coroutine_threadsafe(self._runner.cleanup(), self._loop)
            try:
                fut.result(5)
            except Exception:  # noqa: BLE001
                pass
            self._loop.call_soon_threadsafe(self._loop.stop)
        if self._thread:
            self._thread.join(5)
        self._thread = None

    # ---- server
    def _run(self) -> None:
        self._loop = asyncio.new_event_loop()
        asyncio.set_event_loop(self._loop)
        app = web.Application(client_max_size=MAX_UPLOAD)
        app.router.add_get("/p/{key}", self._page)
        app.router.add_get("/s/{key}", self._state)
        app.router.add_post("/u/{key}", self._upload)
        self._runner = web.AppRunner(app, access_log=None)
        try:
            self._loop.run_until_complete(self._runner.setup())
            site = web.TCPSite(self._runner, "0.0.0.0", self.port)
            self._loop.run_until_complete(site.start())
        except OSError as e:
            self.error = f"Port {self.port} is busy or blocked: {e}"
            self.started.set()
            return
        self.started.set()
        try:
            self._loop.run_forever()
        finally:
            self._loop.close()

    def _check(self, request: web.Request) -> None:
        if not secrets.compare_digest(request.match_info["key"], self.key):
            raise web.HTTPForbidden(text="This pairing code has expired. Scan the new QR code on the PC.")
        self.last_seen = time.time()

    async def _page(self, request: web.Request) -> web.Response:
        self._check(request)
        html = (config.assets_dir() / "web" / "capture.html").read_text(encoding="utf-8")
        return web.Response(text=html.replace("{{KEY}}", self.key), content_type="text/html")

    async def _state(self, request: web.Request) -> web.Response:
        self._check(request)
        return web.json_response({"prompt": self.prompt})

    async def _upload(self, request: web.Request) -> web.Response:
        self._check(request)
        reader = await request.multipart()
        side, device, saved = "front", "phone", []
        while True:
            part = await reader.next()
            if part is None:
                break
            if part.name == "side":
                side = (await part.text())[:10]
            elif part.name == "device":
                device = (await part.text())[:40]
            elif part.name == "file" and part.filename:
                ext = Path(part.filename).suffix.lower() or ".jpg"
                if ext not in ALLOWED:
                    return web.json_response({"ok": False, "error": "Set the phone camera to JPG and try again."},
                                             status=415)
                self.incoming.mkdir(parents=True, exist_ok=True)
                dest = self.incoming / f"phone-{int(time.time() * 1000)}-{side}{ext}"
                size = 0
                with open(dest, "wb") as f:
                    while True:
                        chunk = await part.read_chunk(65536)
                        if not chunk:
                            break
                        size += len(chunk)
                        if size > MAX_UPLOAD:
                            f.close()
                            dest.unlink(missing_ok=True)
                            raise web.HTTPRequestEntityTooLarge(max_size=MAX_UPLOAD, actual_size=size)
                        f.write(chunk)
                saved.append(dest)
        for p in saved:
            self.on_file(p, side, device)
        return web.json_response({"ok": bool(saved), "count": len(saved)})
