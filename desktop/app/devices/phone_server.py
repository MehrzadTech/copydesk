"""Phone link over the shop's Wi-Fi or hotspot (no internet needed).

The PC runs a small aiohttp server on the LAN (port 8765) from the moment CopyDesk starts.

Connecting a phone, once:
* the CopyDesk Android app scans the QR (http://<pc-ip>:8765/p/<pairing key>) or finds the PC on
  the Wi-Fi (UDP broadcast on port 8766) and types the 6-digit code shown on the PC;
* it calls POST /pair and gets its own long token. Only a hash of the token is kept on the PC
  (capture_device table), so the phone stays connected after restarts and IP changes until the
  shop removes it in "Connect phone".
* A phone with only a browser opens the QR address and uses the upload page (session key).

Every request needs the pairing key or a phone token. The 6-digit code expires after 10 minutes and
locks after 10 wrong tries; wrong tries from one address are limited to 5 a minute.
"""
from __future__ import annotations

import asyncio
import hashlib
import json
import secrets
import socket
import threading
import time
import uuid
from pathlib import Path
from typing import Callable

from aiohttp import web

from .. import config

MAX_UPLOAD = 50 * 1024 * 1024
ALLOWED = {".jpg", ".jpeg", ".png", ".webp"}
# Files the CopyDesk app sends from the phone's file manager or WhatsApp ("Send files to PC").
DOCUMENTS = {".pdf", ".jpg", ".jpeg", ".png", ".webp", ".bmp", ".docx", ".doc", ".xlsx", ".xls", ".pptx", ".txt"}


def safe_name(name: str) -> str:
    """Keeps the customer's file name readable but safe for Windows."""
    base = Path(name.replace("\\", "/")).name
    bad = '<>:"/\\|?*'
    clean = "".join("_" if (c in bad or ord(c) < 32) else c for c in base).strip(" .")
    stem, ext = Path(clean).stem[:80] or "file", Path(clean).suffix.lower()[:6]
    return stem + ext
DISCOVERY_PORT = 8766
DISCOVERY_ASK = b"COPYDESK_DISCOVER"
CODE_TTL = 600
MAX_BAD_CODES = 10
MAX_PHONES = 8


def local_ips() -> list[str]:
    ips: list[str] = []
    try:  # Finds the LAN address; a UDP connect sends no packets.
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:  # closed even when there is no network
            s.connect(("10.255.255.255", 1))
            ips.append(s.getsockname()[0])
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


def _now_iso() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%S")


class PhoneServer:
    """Thread-hosted aiohttp server. on_file(path, side, device) is called in the server thread.

    db (ShopDB) keeps the pairing key, the PC id and the paired phones; without it (tests) they
    live in memory. info() gives {"name": PC name, "shop": shop name} for /hello and discovery.
    """

    def __init__(self, incoming: Path, on_file: Callable[[Path, str, str], None],
                 port: int = config.PHONE_SERVER_PORT, db=None, info: Callable[[], dict] | None = None,
                 discovery_port: int | None = DISCOVERY_PORT, on_paired: Callable[[str], None] | None = None,
                 docs_dir: Path | None = None, on_document: Callable[[Path, str], None] | None = None,
                 on_activate: Callable[[str], dict] | None = None, licence_info: Callable[[], dict] | None = None,
                 on_batch: Callable[..., None] | None = None):
        self.incoming = incoming
        self.on_batch = on_batch            # ID batch photos: (path, side, device, batch, customer, copies, name)
        self.on_file = on_file
        self.docs_dir = docs_dir or (incoming.parent / "_from_phone")
        self.on_document = on_document
        self.on_paired = on_paired
        self.on_activate = on_activate      # owner's phone sends an activation key to this PC
        self.licence_info = licence_info    # this PC's licence, for the phone
        self.port = port
        self.db = db
        self.info = info or (lambda: {"name": socket.gethostname(), "shop": ""})
        self.discovery_port = discovery_port
        self._mem_devices: list[dict] = []
        self.key = self._setting("phone_pair_key") or secrets.token_urlsafe(12)
        self._save_setting("phone_pair_key", self.key)
        self.pc_id = self._setting("pc_id") or uuid.uuid4().hex[:12]
        self._save_setting("pc_id", self.pc_id)
        self.code = ""
        self.code_expires = 0.0
        self.bad_codes = 0
        self._fails: dict[str, list[float]] = {}
        self.new_code()
        self.prompt = "front"
        self._loop: asyncio.AbstractEventLoop | None = None
        self._runner: web.AppRunner | None = None
        self._thread: threading.Thread | None = None
        self._udp: socket.socket | None = None
        self._udp_thread: threading.Thread | None = None
        self._stopping = threading.Event()
        self.started = threading.Event()
        self.error: str | None = None
        self.discovery_error: str | None = None
        self.last_seen: float = 0.0
        self.last_device: str = ""

    # ---- settings and paired phones
    def _setting(self, k: str) -> str | None:
        return self.db.get(k) if self.db is not None else None

    def _save_setting(self, k: str, v: str) -> None:
        if self.db is not None:
            self.db.set(k, v)

    def devices(self) -> list[dict]:
        if self.db is None:
            return [dict(d) for d in self._mem_devices]
        return [dict(r) for r in self.db.q("SELECT id, name, transport, paired_at, last_seen, key_hash FROM capture_device "
                                           "ORDER BY paired_at")]

    def remove_device(self, device_id: int) -> None:
        if self.db is None:
            self._mem_devices = [d for d in self._mem_devices if d["id"] != device_id]
        else:
            self.db.exec("DELETE FROM capture_device WHERE id = ?", (device_id,))

    def _add_device(self, name: str, token_hash: str) -> None:
        name = (name or "Phone").strip()[:40] or "Phone"
        if self.db is None:
            self._mem_devices = [d for d in self._mem_devices if d["name"] != name]
            nid = max([d["id"] for d in self._mem_devices] or [0]) + 1
            self._mem_devices.append({"id": nid, "name": name, "transport": "wifi", "paired_at": _now_iso(),
                                      "last_seen": _now_iso(), "key_hash": token_hash})
            self._mem_devices = self._mem_devices[-MAX_PHONES:]
            return
        with self.db.tx():
            self.db.conn.execute("DELETE FROM capture_device WHERE name = ?", (name,))  # re-pairing the same phone
            self.db.conn.execute("INSERT INTO capture_device(name, transport, paired_at, last_seen, key_hash) "
                                 "VALUES (?, 'wifi', ?, ?, ?)", (name, _now_iso(), _now_iso(), token_hash))
            n = self.db.conn.execute("SELECT COUNT(*) FROM capture_device").fetchone()[0]
            if n > MAX_PHONES:
                self.db.conn.execute("DELETE FROM capture_device WHERE id IN (SELECT id FROM capture_device "
                                     "ORDER BY COALESCE(last_seen, paired_at) LIMIT ?)", (n - MAX_PHONES,))

    def _device_for_token(self, token: str) -> dict | None:
        h = key_hash(token)
        for d in self.devices():
            if secrets.compare_digest(d["key_hash"], h):
                return d
        return None

    def _touch(self, dev: dict) -> None:
        if self.db is None:
            for d in self._mem_devices:
                if d["id"] == dev["id"]:
                    d["last_seen"] = _now_iso()
        else:
            self.db.exec("UPDATE capture_device SET last_seen = ? WHERE id = ?", (_now_iso(), dev["id"]))

    # ---- public
    def url(self, ip: str | None = None) -> str:
        return f"http://{ip or local_ips()[0]}:{self.port}/p/{self.key}"

    def new_key(self) -> str:
        """New QR (old QR codes stop working). Phones that are already connected stay connected."""
        self.key = secrets.token_urlsafe(12)
        self._save_setting("phone_pair_key", self.key)
        self.new_code()
        return self.key

    def new_code(self) -> str:
        self.code = f"{secrets.randbelow(1_000_000):06d}"
        self.code_expires = time.time() + CODE_TTL
        self.bad_codes = 0
        return self.code

    def code_left(self) -> int:
        return max(0, int(self.code_expires - time.time()))

    def hello(self) -> dict:
        i = self.info() or {}
        return {"app": "copydesk", "pc_id": self.pc_id, "name": str(i.get("name") or socket.gethostname())[:60],
                "shop": str(i.get("shop") or "")[:80], "port": self.port, "version": config.APP_VERSION}

    def connected_recently(self, seconds: int = 120) -> bool:
        return time.time() - self.last_seen < seconds

    def start(self) -> None:
        if self._thread and self._thread.is_alive():
            return
        self._stopping.clear()
        self.started.clear()
        self._thread = threading.Thread(target=self._run, name="phone-server", daemon=True)
        self._thread.start()
        self.started.wait(5)
        if self.discovery_port and not (self._udp_thread and self._udp_thread.is_alive()):
            self._udp_thread = threading.Thread(target=self._discovery, name="phone-discovery", daemon=True)
            self._udp_thread.start()

    def stop(self) -> None:
        self._stopping.set()
        if self._udp:
            try:
                self._udp.close()
            except OSError:
                pass
        if self._loop and self._runner and not self._loop.is_closed() and self._loop.is_running():
            fut = asyncio.run_coroutine_threadsafe(self._runner.cleanup(), self._loop)
            try:
                fut.result(5)
            except Exception:  # noqa: BLE001
                pass
            self._loop.call_soon_threadsafe(self._loop.stop)
        if self._thread:
            self._thread.join(5)
        if self._udp_thread:
            self._udp_thread.join(3)
        self._thread = None
        self._udp_thread = None
        self._loop = None
        self._runner = None
        self._udp = None

    # ---- discovery (UDP broadcast on the shop Wi-Fi)
    def _discovery(self) -> None:
        try:
            s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            s.bind(("", self.discovery_port))
            s.settimeout(1.0)
        except OSError as e:
            self.discovery_error = f"Wi-Fi search port {self.discovery_port} is busy or blocked: {e}"
            return
        self._udp = s
        while not self._stopping.is_set():
            try:
                data, addr = s.recvfrom(512)
            except socket.timeout:
                continue
            except OSError:
                break
            if data.strip().startswith(DISCOVERY_ASK):
                try:
                    s.sendto(json.dumps(self.hello()).encode(), addr)
                except OSError:
                    pass
        try:
            s.close()
        except OSError:
            pass

    # ---- server
    def _run(self) -> None:
        self._loop = asyncio.new_event_loop()
        asyncio.set_event_loop(self._loop)
        app = web.Application(client_max_size=MAX_UPLOAD)
        app.router.add_get("/hello", self._hello)
        app.router.add_post("/pair", self._pair)
        app.router.add_get("/p/{key}", self._page)
        app.router.add_get("/s/{key}", self._state)
        app.router.add_post("/u/{key}", self._upload)
        app.router.add_get("/l/{key}", self._licence)
        app.router.add_post("/a/{key}", self._activate)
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

    def _check(self, request: web.Request) -> str:
        """Pairing key (browser page) or a paired phone's token. Returns the device name."""
        k = request.match_info["key"]
        if secrets.compare_digest(k, self.key):
            name = "phone"
        else:
            dev = self._device_for_token(k)
            if dev is None:
                raise web.HTTPForbidden(text="This phone is not connected any more. Connect it again from the PC.")
            self._touch(dev)
            name = dev["name"]
        self.last_seen = time.time()
        self.last_device = name
        return name

    def _too_many(self, ip: str) -> bool:
        now = time.time()
        recent = [t for t in self._fails.get(ip, []) if now - t < 60]
        self._fails[ip] = recent
        return len(recent) >= 5

    def _failed(self, ip: str) -> None:
        self._fails.setdefault(ip, []).append(time.time())

    async def _hello(self, request: web.Request) -> web.Response:
        return web.json_response(self.hello())

    async def _pair(self, request: web.Request) -> web.Response:
        ip = request.remote or "?"
        if self._too_many(ip):
            return web.json_response({"ok": False, "error": "Too many wrong tries. Wait a minute."}, status=429)
        try:
            b = await request.json()
            if not isinstance(b, dict):
                raise ValueError
        except ValueError:
            return web.json_response({"ok": False, "error": "Send JSON."}, status=400)
        key, code = str(b.get("key") or ""), str(b.get("code") or "").strip()
        ok = bool(key) and secrets.compare_digest(key, self.key)
        if not ok and code:
            if self.bad_codes >= MAX_BAD_CODES or time.time() > self.code_expires:
                return web.json_response({"ok": False, "error": "This code has expired. Show a new code on the PC."},
                                         status=403)
            ok = secrets.compare_digest(code, self.code)
            if not ok:
                self.bad_codes += 1
        if not ok:
            self._failed(ip)
            return web.json_response({"ok": False, "error": "Wrong code. Check the 6 digits on the PC screen."},
                                     status=403)
        token = secrets.token_urlsafe(24)
        name = str(b.get("device_name") or "Phone")
        self._add_device(name, key_hash(token))
        if code and not key:
            self.new_code()  # a code works once
        self.last_seen = time.time()
        self.last_device = name
        if self.on_paired:
            self.on_paired(name)
        return web.json_response({"ok": True, "token": token, **self.hello()})

    async def _page(self, request: web.Request) -> web.Response:
        self._check(request)
        html = (config.assets_dir() / "web" / "capture.html").read_text(encoding="utf-8")
        return web.Response(text=html.replace("{{KEY}}", request.match_info["key"]), content_type="text/html")

    async def _state(self, request: web.Request) -> web.Response:
        name = self._check(request)
        h = self.hello()
        return web.json_response({"prompt": self.prompt, "pc_name": h["name"], "shop": h["shop"], "pc_id": self.pc_id,
                                  "device": name})

    async def _licence(self, request: web.Request) -> web.Response:
        self._check(request)
        return web.json_response(self.licence_info() if self.licence_info else {"state": "unknown"})

    async def _activate(self, request: web.Request) -> web.Response:
        """A paired phone (the owner's) sends an activation key; this PC activates online with it."""
        k = request.match_info["key"]
        if secrets.compare_digest(k, self.key):
            raise web.HTTPForbidden(text="Connect the CopyDesk app to this PC first.")
        name = self._check(request)
        if not self.on_activate:
            return web.json_response({"ok": False, "message": "This PC can't take a key from the phone."}, status=501)
        try:
            b = await request.json()
            key = str(b.get("activation_key") or "")
        except (ValueError, AttributeError):
            return web.json_response({"ok": False, "message": "Send the key as JSON."}, status=400)
        if len(key.replace("-", "").replace(" ", "")) != 25:
            return web.json_response({"ok": False, "message": "The activation key has 25 letters and numbers."}, status=400)
        loop = asyncio.get_running_loop()
        try:
            res = await asyncio.wait_for(loop.run_in_executor(None, self.on_activate, key), timeout=45)
        except asyncio.TimeoutError:
            return web.json_response({"ok": False, "message": "The PC is still activating. Check the PC screen."}, status=504)
        if self.db is not None:
            try:
                self.db.audit("settings_change", None, f"activation key sent from {name}")
            except Exception:  # noqa: BLE001
                pass
        return web.json_response(res, status=200 if res.get("ok") else 400)

    async def _upload(self, request: web.Request) -> web.Response:
        name = self._check(request)
        reader = await request.multipart()
        side, device, saved, batch = "front", name, [], ""
        while True:
            part = await reader.next()
            if part is None:
                break
            if part.name == "side":
                side = (await part.text())[:10]
            elif part.name == "device":
                device = (await part.text())[:40] or name
            elif part.name == "batch":
                batch = (await part.text())[:60]
            elif part.name == "file" and part.filename:
                ext = Path(part.filename).suffix.lower() or ".jpg"
                is_doc = side == "file"
                if ext not in (DOCUMENTS if is_doc else ALLOWED):
                    return web.json_response({"ok": False, "error": "The PC takes PDF, pictures, Word, Excel, PowerPoint "
                                              "and text files." if is_doc else "Set the phone camera to JPG and try again."},
                                             status=415)
                if is_doc:
                    self.docs_dir.mkdir(parents=True, exist_ok=True)
                    dest = self.docs_dir / safe_name(part.filename)
                    n = 1
                    while dest.exists():
                        n += 1
                        dest = self.docs_dir / f"{Path(safe_name(part.filename)).stem} ({n}){ext}"
                else:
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
            if side == "file":
                if self.on_document:
                    self.on_document(p, device)
            elif batch and self.on_batch and side in ("front", "back"):
                # ID batch from the phone: "<batch id>:<customer no>:<copies>[:<name>]"
                bits = batch.split(":")
                try:
                    self.on_batch(p, side, device, bits[0][:20], int(bits[1]), max(1, min(50, int(bits[2]))),
                                  bits[3][:40] if len(bits) > 3 else "")
                except (IndexError, ValueError):
                    self.on_file(p, side, device)
            else:
                self.on_file(p, side, device)
        return web.json_response({"ok": bool(saved), "count": len(saved)})
