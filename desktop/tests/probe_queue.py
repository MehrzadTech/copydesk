import ctypes, sys, threading, time
sys.path.insert(0, ".")
from PySide6.QtGui import QPainter
from PySide6.QtPrintSupport import QPrinter, QPrinterInfo
from PySide6.QtWidgets import QApplication
app = QApplication([])
from app.devices.page_meter import Spooler
P = "CopyDesk test"
hist, stop = {}, False
def watch():
    s = Spooler(); t0 = time.time()
    while not stop:
        seen = {j.job_no: (hex(j.status), j.total, j.printed, j.copies) for j in s.jobs()}
        for k in set(hist) | set(seen):
            v = seen.get(k, "gone"); h = hist.setdefault(k, [])
            if not h or h[-1][1] != v: h.append((round(time.time() - t0, 3), v))
        s.wait(200)
th = threading.Thread(target=watch); th.start(); time.sleep(1)
def go(n, name):
    pr = QPrinter(QPrinterInfo.printerInfo(P)); pr.setDocName(name); p = QPainter(pr)
    for i in range(n):
        if i: pr.newPage()
        p.drawText(200, 200, "x")
    p.end()
sp = ctypes.WinDLL("winspool.drv"); from ctypes import wintypes as wt
class D(ctypes.Structure): _fields_ = [("a", ctypes.c_wchar_p), ("b", ctypes.c_void_p), ("c", wt.DWORD)]
h = wt.HANDLE(); d = D(None, None, 0xF000C)
print("open", sp.OpenPrinterW(P, ctypes.byref(h), ctypes.byref(d)))
for _ in range(6): go(1, "one")
go(5, "five"); time.sleep(4)
def show(t):
    print("==", t)
    for k, v in sorted(hist.items()): print(k, v)
    hist.clear()
show("normal")
print("pause", sp.SetPrinterW(h, 0, None, 1)); go(4, "cancel me"); go(1, "cancel one"); time.sleep(2)
for k in list(hist): print("del", k, sp.SetJobW(h, k, 0, None, 5))
time.sleep(2); show("cancelled while paused")
go(3, "held"); time.sleep(1); print("resume", sp.SetPrinterW(h, 0, None, 2)); time.sleep(3); show("held then printed")
go(400, "long"); k = max(hist or {0: 0})
time.sleep(.3); print("del", k, sp.SetJobW(h, k, 0, None, 5)); time.sleep(3); show("cancelled while printing")
stop = True; th.join()
