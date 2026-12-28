# PyInstaller spec for CopyDesk.  Build from the desktop folder:
#     pyinstaller installer\copydesk.spec --noconfirm
# Output: dist\CopyDesk\CopyDesk.exe  (one folder, so Qt stays as separate LGPL DLLs)
import os
from PyInstaller.utils.hooks import collect_data_files

ROOT = os.path.abspath(os.path.join(SPECPATH, ".."))
datas = [
    (os.path.join(ROOT, "assets"), "assets"),
    (os.path.join(ROOT, "..", "shared"), "shared"),
    (os.path.join(ROOT, "app", "licence", "issuer_keys.json"), os.path.join("app", "licence")),
    (os.path.join(ROOT, "app", "i18n", "*.json"), os.path.join("app", "i18n")),
]
datas += collect_data_files("cv2", includes=["data/*.xml"])   # face-guide models

a = Analysis(
    [os.path.join(ROOT, "main.py")],
    pathex=[ROOT],
    datas=datas,
    hiddenimports=["win32com.client", "pythoncom", "PySide6.QtPdf", "PySide6.QtPrintSupport"],
    excludes=["tkinter", "matplotlib", "PySide6.QtWebEngineCore", "PySide6.QtWebEngineWidgets", "skimage"],
)
pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, [], exclude_binaries=True, name="CopyDesk", console=False,
          icon=os.path.join(ROOT, "assets", "icons", "copydesk.ico"))
coll = COLLECT(exe, a.binaries, a.datas, name="CopyDesk")
