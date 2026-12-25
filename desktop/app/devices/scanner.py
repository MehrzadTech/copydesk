"""Flatbed scanner through Windows Image Acquisition (WIA) via pywin32.

On PCs without pywin32 or a WIA scanner, `available()` is False and the UI offers file import,
webcam or phone capture instead. TWAIN (pytwain) is a planned fallback, not in this build.
"""
from __future__ import annotations

import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path

WIA_FORMAT_PNG = "{B96B3CAF-0728-11D3-9D7B-0000F81EF32E}"
WIA_FORMAT_JPEG = "{B96B3CAE-0728-11D3-9D7B-0000F81EF32E}"
PROP_INTENT = 6146       # 1 colour, 2 greyscale, 4 text (B&W)
PROP_H_RES = 6147
PROP_V_RES = 6148
SCANNER_TYPE = 1


@dataclass
class ScannerInfo:
    device_id: str
    name: str


class ScannerError(Exception):
    pass


def _win32():
    if not sys.platform.startswith("win"):
        return None
    try:
        import pythoncom  # noqa: PLC0415
        import win32com.client  # noqa: PLC0415
        return pythoncom, win32com.client
    except ImportError:
        return None


def available() -> bool:
    return _win32() is not None


def list_scanners() -> list[ScannerInfo]:
    mods = _win32()
    if not mods:
        return []
    pythoncom, client = mods
    pythoncom.CoInitialize()
    try:
        dm = client.Dispatch("WIA.DeviceManager")
        out = []
        for i in range(1, dm.DeviceInfos.Count + 1):
            info = dm.DeviceInfos.Item(i)
            if info.Type == SCANNER_TYPE:
                name = info.Properties("Name").Value
                out.append(ScannerInfo(info.DeviceID, str(name)))
        return out
    except Exception:  # noqa: BLE001  (WIA service stopped, no driver)
        return []
    finally:
        pythoncom.CoUninitialize()


def _set_prop(item, pid: int, value) -> None:
    for p in item.Properties:
        if p.PropertyID == pid:
            try:
                p.Value = value
            except Exception:  # noqa: BLE001  (device rejects the value; keep its default)
                pass
            return


def scan(device_id: str | None = None, dpi: int = 300, mode: str = "colour", out: Path | None = None) -> Path:
    """Scan one page. Runs WIA in the calling thread (call from a worker thread in the UI)."""
    mods = _win32()
    if not mods:
        raise ScannerError("Scanning needs Windows with pywin32 installed. Use Import file or the phone instead.")
    pythoncom, client = mods
    pythoncom.CoInitialize()
    try:
        dm = client.Dispatch("WIA.DeviceManager")
        info = None
        for i in range(1, dm.DeviceInfos.Count + 1):
            d = dm.DeviceInfos.Item(i)
            if d.Type == SCANNER_TYPE and (device_id is None or d.DeviceID == device_id):
                info = d
                break
        if info is None:
            raise ScannerError("No WIA scanner found. Check the scanner is on and its driver is installed.")
        dev = info.Connect()
        item = dev.Items(1)
        _set_prop(item, PROP_INTENT, {"colour": 1, "grey": 2, "bw": 4}.get(mode, 1))
        _set_prop(item, PROP_H_RES, dpi)
        _set_prop(item, PROP_V_RES, dpi)
        img = item.Transfer(WIA_FORMAT_PNG)
        out = out or Path(tempfile.mkstemp(suffix=".png")[1])
        if out.exists():
            out.unlink()
        img.SaveFile(str(out))
        return out
    except ScannerError:
        raise
    except Exception as e:  # noqa: BLE001
        raise ScannerError(f"The scanner did not finish: {e}") from e
    finally:
        pythoncom.CoUninitialize()


def scan_with_dialog(out: Path | None = None) -> Path | None:
    """Windows' own scan dialog (lets the operator pick a scanner and settings)."""
    mods = _win32()
    if not mods:
        raise ScannerError("Scanning needs Windows with pywin32 installed.")
    pythoncom, client = mods
    pythoncom.CoInitialize()
    try:
        dlg = client.Dispatch("WIA.CommonDialog")
        img = dlg.ShowAcquireImage(SCANNER_TYPE, 0, 0, WIA_FORMAT_PNG, False, True, False)
        if img is None:
            return None
        out = out or Path(tempfile.mkstemp(suffix=".png")[1])
        if out.exists():
            out.unlink()
        img.SaveFile(str(out))
        return out
    except Exception as e:  # noqa: BLE001
        raise ScannerError(f"The scanner did not finish: {e}") from e
    finally:
        pythoncom.CoUninitialize()
