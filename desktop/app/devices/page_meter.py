"""Counts the pages this PC sends to its printers, from any program (Word, Chrome, CopyDesk...).

It reads the Windows print queue, so nobody types a counter. Only the printer, time and number of pages
are kept: a document's name is looked at for CopyDesk's own tag and then dropped, because it can hold a
customer's name. Copies made at a photocopier's own glass never pass through Windows; those are covered
by the counters typed in Page count check.

Printers shared from another PC are skipped here: the PC they are plugged into counts them.
"""
from __future__ import annotations

import re
import sys
import threading
import time
from dataclasses import dataclass
from datetime import datetime, timezone

STATUS_DELETING, STATUS_PRINTING, STATUS_DELETED = 0x4, 0x10, 0x100
# paused, error, being deleted, offline, no paper, deleted, blocked, needs someone at the printer
STUCK = 0x1 | 0x2 | STATUS_DELETING | 0x20 | 0x40 | STATUS_DELETED | 0x200 | 0x400
# what Windows is asked to report about a job
DEVMODE, STATUS, DOCUMENT, SUBMITTED, TOTAL, PRINTED = 0x09, 0x0A, 0x0D, 0x10, 0x14, 0x15
QUICK = 5.0     # seconds: a job gone sooner than this was printed, not cancelled
_TAG = re.compile(r"^CopyDesk \[(\d+)\]$")
_VIRTUAL = ("pdf", "xps", "onenote", "fax")
_VIRTUAL_PORTS = ("portprompt:", "file:", "nul:", "shrfax:", "xpsport:")


def tag(count: int) -> str:
    """Document name for CopyDesk's own prints: how many pages of it need a bill."""
    return f"CopyDesk [{max(0, int(count))}]"


def is_paper(name: str, driver: str = "", port: str = "") -> bool:
    text = f"{name} {driver}".lower()
    return not any(v in text for v in _VIRTUAL) and port.strip().lower() not in _VIRTUAL_PORTS


@dataclass(frozen=True)
class QueueJob:
    printer: str
    job_no: int
    submitted: str      # UTC, "2026-12-29T04:24:44.120"
    document: str
    left: int           # pages of one copy still to print: Windows counts this down...
    printed: int        # ...as this goes up, and then on through the other copies
    copies: int
    status: int

    @property
    def key(self) -> tuple:
        return self.printer, self.job_no, self.submitted


class _Seen:
    """What has been learnt about one job while it was in the queue."""

    def __init__(self, job: QueueJob, now: float):
        self.first, self.one, self.printed, self.started = now, 0, 0, False
        self.look(job)

    def look(self, job: QueueJob) -> None:
        self.job = job
        if job.left or not self.one:
            self.one = max(self.one, job.left + job.printed)   # one copy
        self.printed = max(self.printed, job.printed)
        self.started = self.started or bool(job.status & STATUS_PRINTING)

    @property
    def size(self) -> int:
        return max(self.one * max(1, self.job.copies), self.printed)

    def _done(self, now: float) -> int:
        """Pages that came out, once the job has left the queue. Windows doesn't say whether it
        finished or was cancelled, so this goes by how it was last seen."""
        stuck = self.job.status & STUCK
        if self.printed:
            return self.printed if stuck and self.job.left else self.size
        if now - self.first >= QUICK and (stuck or not self.started):
            return 0
        return max(1, self.size)    # some drivers never report pages

    def to_bill(self, now: float, gone: bool = False) -> int:
        m = _TAG.match(self.job.document or "")
        n = self._done(now) if gone else self.size
        if m:   # CopyDesk's own print: it said how many pages need a bill
            return int(m[1]) if not gone or n >= self.size else min(n, int(m[1]))
        return n


class Tracker:
    """Turns looks at the print queue into rows of print_log. A job is one row however often it is seen."""

    def __init__(self, db, clock=time.monotonic):
        self.db, self.clock = db, clock
        self.live: dict[tuple, _Seen] = {}
        self.saved: dict[tuple, int] = {}

    def look(self, jobs: list[QueueJob]) -> None:
        now = self.clock()
        there = set()
        for j in jobs:
            there.add(j.key)
            if j.key in self.live:
                self.live[j.key].look(j)
            else:
                self.live[j.key] = _Seen(j, now)
            self._save(j, self.live[j.key].to_bill(now))
        for k in [k for k in self.live if k not in there]:
            seen = self.live[k]
            self._save(seen.job, seen.to_bill(now, gone=True))
            del self.live[k]
            self.saved.pop(k, None)

    def _save(self, j: QueueJob, pages: int) -> None:
        if self.saved.get(j.key) == pages:
            return
        at = datetime.fromisoformat(j.submitted).replace(tzinfo=timezone.utc).astimezone()
        self.db.exec("INSERT INTO print_log(day, at, printer, job_no, submitted, pages) VALUES(?,?,?,?,?,?) "
                     "ON CONFLICT(printer, job_no, submitted) DO UPDATE SET pages=excluded.pages",
                     (at.date().isoformat(), at.strftime("%Y-%m-%d %H:%M:%S"), j.printer, j.job_no, j.submitted, pages))
        self.saved[j.key] = pages


class PageMeter:
    """Background thread, Windows only. Nothing it does can stop the counter."""

    def __init__(self, db):
        self.db = db
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    def start(self) -> bool:
        if not sys.platform.startswith("win") or self._thread:
            return False
        self._thread = threading.Thread(target=self._run, name="copydesk-pages", daemon=True)
        self._thread.start()
        return True

    def stop(self) -> None:
        self._stop.set()
        if self._thread:
            self._thread.join(3)

    def _run(self) -> None:
        from ..modules import print_check as PC  # noqa: PLC0415
        try:
            spool = Spooler()
        except Exception:  # noqa: BLE001
            return
        # Listening has its own thread: a slow disk or a busy database must not make it late, because
        # Windows keeps only the newest numbers, and once a job is over its page count has gone back to 0.
        ear = threading.Thread(target=self._listen, args=(spool,), name="copydesk-pages-listen", daemon=True)
        ear.start()
        tracker = Tracker(self.db)
        fails = 0
        while not self._stop.is_set():
            try:
                tracker.look(spool.jobs())
                PC.mark_running(self.db)
                fails = 0
            except Exception:  # noqa: BLE001  (spooler restarting, database busy)
                fails += 1
            if fails:
                self._stop.wait(min(60, 2 * fails))
            else:
                spool.news.wait(1)
                spool.news.clear()
        ear.join(2)
        if not ear.is_alive():      # its handles are not closed while it may still be using them
            spool.close()

    def _listen(self, spool: Spooler) -> None:
        while not self._stop.is_set():
            try:
                spool.wait(500)
            except Exception:  # noqa: BLE001
                self._stop.wait(1)


class Spooler:
    """The few winspool calls needed, through ctypes. wait() runs on one thread and jobs() on another:
    only wait() touches the watched printers, and `heard` is shared under the lock."""

    def __init__(self):
        import ctypes as ct  # noqa: PLC0415
        from ctypes import wintypes as wt  # noqa: PLC0415
        self.ct, self.wt = ct, wt

        class SYSTEMTIME(ct.Structure):
            _fields_ = [(n, wt.WORD) for n in ("y", "mo", "dow", "d", "h", "mi", "s", "ms")]

        class PRINTER_INFO_2(ct.Structure):
            _fields_ = [(n, wt.LPWSTR) for n in ("server", "name", "share", "port", "driver", "comment", "location")] + \
                       [("devmode", ct.c_void_p)] + [(n, wt.LPWSTR) for n in ("sep", "processor", "datatype", "params")] + \
                       [("security", ct.c_void_p)] + \
                       [(n, wt.DWORD) for n in ("attributes", "priority", "defpriority", "start", "until", "status", "jobs", "ppm")]

        class JOB_INFO_2(ct.Structure):
            _fields_ = [("id", wt.DWORD)] + \
                       [(n, wt.LPWSTR) for n in ("printer", "machine", "user", "document", "notify", "datatype",
                                                  "processor", "params", "driver")] + \
                       [("devmode", ct.c_void_p), ("status_text", wt.LPWSTR), ("security", ct.c_void_p)] + \
                       [(n, wt.DWORD) for n in ("status", "priority", "position", "start", "until", "total", "size")] + \
                       [("submitted", SYSTEMTIME), ("time", wt.DWORD), ("printed", wt.DWORD)]

        class TYPE(ct.Structure):
            _fields_ = [("type", wt.WORD), ("r0", wt.WORD), ("r1", wt.DWORD), ("r2", wt.DWORD), ("count", wt.DWORD),
                        ("fields", ct.POINTER(wt.WORD))]

        class OPTIONS(ct.Structure):
            _fields_ = [("version", wt.DWORD), ("flags", wt.DWORD), ("count", wt.DWORD), ("types", ct.POINTER(TYPE))]

        class BUF(ct.Structure):
            _fields_ = [("size", wt.DWORD), ("at", ct.c_void_p)]

        class VALUE(ct.Union):
            _fields_ = [("num", wt.DWORD * 2), ("buf", BUF)]

        class DATA(ct.Structure):
            _fields_ = [("type", wt.WORD), ("field", wt.WORD), ("r", wt.DWORD), ("id", wt.DWORD), ("value", VALUE)]

        class INFO(ct.Structure):
            _fields_ = [("version", wt.DWORD), ("flags", wt.DWORD), ("count", wt.DWORD), ("data", DATA * 1)]

        self.PI, self.JI, self.ST, self.DATA, self.INFO = PRINTER_INFO_2, JOB_INFO_2, SYSTEMTIME, DATA, INFO
        sp = self.sp = ct.WinDLL("winspool.drv", use_last_error=True)
        k = self.k = ct.WinDLL("kernel32", use_last_error=True)
        pd = ct.POINTER(wt.DWORD)
        sp.EnumPrintersW.argtypes = [wt.DWORD, wt.LPWSTR, wt.DWORD, ct.c_void_p, wt.DWORD, pd, pd]
        sp.OpenPrinterW.argtypes = [wt.LPWSTR, ct.POINTER(wt.HANDLE), ct.c_void_p]
        sp.ClosePrinter.argtypes = [wt.HANDLE]
        sp.EnumJobsW.argtypes = [wt.HANDLE, wt.DWORD, wt.DWORD, wt.DWORD, ct.c_void_p, wt.DWORD, pd, pd]
        sp.FindFirstPrinterChangeNotification.argtypes = [wt.HANDLE, wt.DWORD, wt.DWORD, ct.c_void_p]
        sp.FindFirstPrinterChangeNotification.restype = wt.HANDLE
        sp.FindNextPrinterChangeNotification.argtypes = [wt.HANDLE, pd, ct.c_void_p, ct.POINTER(ct.c_void_p)]
        sp.FindClosePrinterChangeNotification.argtypes = [wt.HANDLE]
        sp.FreePrinterNotifyInfo.argtypes = [ct.c_void_p]
        k.WaitForMultipleObjects.argtypes = [wt.DWORD, ct.POINTER(wt.HANDLE), wt.BOOL, wt.DWORD]
        k.WaitForMultipleObjects.restype = wt.DWORD
        # Windows keeps a list of what changed on each printer. A one-page job can be over in a few hundredths
        # of a second, before the queue is looked at; it is still in that list.
        self._fields = (wt.WORD * 6)(DEVMODE, STATUS, DOCUMENT, SUBMITTED, TOTAL, PRINTED)
        self._type = TYPE(1, 0, 0, 0, 6, self._fields)
        self.options = OPTIONS(2, 0, 1, ct.pointer(self._type))
        self.watched: dict[str, tuple] = {}         # printer: (printer handle, change handle)
        self.heard: dict[tuple, dict] = {}          # (printer, job number): what the change list said
        self.listed: dict[tuple, None] = {}         # jobs already handed on, oldest first
        self.lock = threading.Lock()
        self.news = threading.Event()               # set when something was heard
        self.names = [n for n, _ in self.printers()]
        self._watch(self.names)

    def _watch(self, names: list[str]) -> None:
        ct = self.ct
        for name in [n for n in self.watched if n not in names]:
            self._unwatch(name)
        for name in names:
            if name in self.watched or len(self.watched) >= 60:
                continue
            h = self.wt.HANDLE()
            if not self.sp.OpenPrinterW(name, ct.byref(h), None):
                continue
            change = self.sp.FindFirstPrinterChangeNotification(h, 0, 0, ct.byref(self.options))
            if not change or change == ct.c_void_p(-1).value:
                self.sp.ClosePrinter(h)
                continue
            self.watched[name] = (h, change)

    def _unwatch(self, name: str) -> None:
        h, change = self.watched.pop(name)
        self.sp.FindClosePrinterChangeNotification(change)
        self.sp.ClosePrinter(h)

    def _enum(self, call):
        """The usual two calls: ask the size, then fill. Returns (buffer, count)."""
        ct, wt = self.ct, self.wt
        need, n = wt.DWORD(0), wt.DWORD(0)
        call(None, 0, need, n)
        for _ in range(5):   # the queue can grow in between
            if not need.value:
                return None, 0
            buf = ct.create_string_buffer(need.value)
            if call(buf, need.value, need, n):
                return buf, n.value
            if ct.get_last_error() != 122:
                break
        raise OSError("print queue not readable")

    def printers(self) -> list[tuple[str, int]]:
        """(name, jobs waiting) of this PC's own paper printers."""
        ct = self.ct
        buf, n = self._enum(lambda b, size, need, cnt: self.sp.EnumPrintersW(2, None, 2, b, size, ct.byref(need), ct.byref(cnt)))
        out = []
        for i in range(n):
            p = self.PI.from_buffer(buf, i * ct.sizeof(self.PI))
            shared_from_other_pc = p.attributes & 0x10 and not p.attributes & 0x40
            if not shared_from_other_pc and is_paper(p.name or "", p.driver or "", p.port or ""):
                out.append((p.name, p.jobs))
        return out

    def jobs(self) -> list[QueueJob]:
        ct, out = self.ct, []
        found = self.printers()
        self.names = [n for n, _ in found]          # wait() watches these
        with self.lock:
            before = list(self.heard)       # one heard of later may be missing below only because it is newer
        for name, waiting in found:
            if not waiting:
                continue
            h = self.wt.HANDLE()
            if not self.sp.OpenPrinterW(name, ct.byref(h), None):
                continue
            try:
                buf, n = self._enum(lambda b, size, need, cnt: self.sp.EnumJobsW(h, 0, 1000, 2, b, size, ct.byref(need), ct.byref(cnt)))
                for i in range(n):
                    j = self.JI.from_buffer(buf, i * ct.sizeof(self.JI))
                    out.append(QueueJob(name, j.id, self._when(j.submitted),
                                        j.document or "", j.total, j.printed, self._copies(j.devmode), j.status))
            finally:
                self.sp.ClosePrinter(h)
        now = {(j.printer, j.job_no) for j in out}
        # over before it was looked at: known only from the change list, and handed on once
        with self.lock:
            out += self._over([k for k in before if k not in now], time.monotonic())
        for j in out:
            self.listed[j.key] = None
        while len(self.listed) > 2000:
            del self.listed[next(iter(self.listed))]
        return out

    def _over(self, keys: list[tuple], now: float) -> list[QueueJob]:
        out = []
        for key in keys:
            v = self.heard[key]
            if SUBMITTED not in v:
                # the rest is still coming, or it is a last word about a job that was already counted
                if now - v["heard"] > 2:
                    del self.heard[key]
                continue
            new = (*key, v[SUBMITTED]) not in self.listed
            copies = max(1, v.get(DEVMODE, 1))
            # Heard late, the pages left are already 0, but the pages printed (of all copies) are still there.
            one = v.get(TOTAL, 0) or -(-v.get(PRINTED, 0) // copies)
            if new and not one and now - v["heard"] < 1:
                continue        # its page count may still be coming
            del self.heard[key]
            if new:
                self.listed[(*key, v[SUBMITTED])] = None
                out.append(QueueJob(*key, v[SUBMITTED], v.get(DOCUMENT, ""), one, 0, copies, 0))
        return out

    @staticmethod
    def _when(t) -> str:
        return f"{t.y:04}-{t.mo:02}-{t.d:02}T{t.h:02}:{t.mi:02}:{t.s:02}.{t.ms:03}"

    def _copies(self, devmode) -> int:
        if not devmode:
            return 1
        fields = self.ct.c_uint32.from_address(devmode + 72).value
        n = self.ct.c_int16.from_address(devmode + 86).value
        return n if fields & 0x100 and n > 0 else 1

    def wait(self, ms: int) -> None:
        """Sleeps until a job changes on any printer, or for ms."""
        ct = self.ct
        self._watch(self.names)
        if not self.watched:
            self.k.Sleep(300)
            return
        names = list(self.watched)
        handles = (self.wt.HANDLE * len(names))(*[self.watched[n][1] for n in names])
        got = self.k.WaitForMultipleObjects(len(names), handles, False, ms)
        if got == 0x102:
            return
        if got == 0xFFFFFFFF:       # a handle went bad: open them all again
            for name in names:
                self._unwatch(name)
            self.k.Sleep(300)
            return
        for name, change in zip(names, handles):
            if self.k.WaitForMultipleObjects(1, (self.wt.HANDLE * 1)(change), False, 0) != 0:
                continue
            info = ct.c_void_p()
            if not self.sp.FindNextPrinterChangeNotification(change, ct.byref(self.wt.DWORD()), None, ct.byref(info)):
                self._unwatch(name)     # printer removed or spooler restarted: opened again at the next look
            elif info.value:
                try:
                    self._hear(name, info.value)
                    lost = self.INFO.from_address(info.value).flags & 1
                finally:
                    self.sp.FreePrinterNotifyInfo(info)
                if lost:    # too much at once: Windows says no more until it is asked to start again
                    self._refresh(name, change)
        self.news.set()

    def _refresh(self, name: str, change) -> None:
        ct = self.ct
        info = ct.c_void_p()
        self.options.flags = 1
        try:
            ok = self.sp.FindNextPrinterChangeNotification(change, ct.byref(self.wt.DWORD()), ct.byref(self.options), ct.byref(info))
        finally:
            self.options.flags = 0
        if not ok:
            self._unwatch(name)
        elif info.value:
            try:
                self._hear(name, info.value)
            finally:
                self.sp.FreePrinterNotifyInfo(info)

    def _hear(self, name: str, at: int) -> None:
        ct = self.ct
        n = self.INFO.from_address(at).count
        first = at + self.INFO.data.offset
        with self.lock:
            for i in range(n):
                self._note(name, self.DATA.from_address(first + i * ct.sizeof(self.DATA)))

    def _note(self, name: str, d) -> None:
        ct = self.ct
        v = self.heard.setdefault((name, d.id), {"heard": time.monotonic()})
        if d.field in (TOTAL, PRINTED):
            v[d.field] = max(v.get(d.field, 0), d.value.num[0])
        elif d.field in (DOCUMENT, SUBMITTED, DEVMODE) and d.value.buf.at and d.value.buf.size:
            buf = d.value.buf
            if d.field == DOCUMENT:
                v[DOCUMENT] = ct.wstring_at(buf.at)
            elif d.field == SUBMITTED:
                v[SUBMITTED] = self._when(self.ST.from_address(buf.at))
            else:
                v[DEVMODE] = self._copies(buf.at)

    def close(self) -> None:
        for name in list(self.watched):
            self._unwatch(name)
