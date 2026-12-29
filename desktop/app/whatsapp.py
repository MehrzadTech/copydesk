"""WhatsApp without a paid service: wa.me chat links (WhatsApp Desktop or WhatsApp Web opens the chat
with the text typed in). A link can't attach a file, so for photos and PDFs the file is put on the
clipboard and the operator presses Ctrl+V in the chat, then Send."""
from __future__ import annotations

import re
from pathlib import Path
from urllib.parse import quote


def norm_number(v: str) -> str:
    d = re.sub(r"\D", "", v or "")
    if d.startswith("00"):
        d = d[2:]
    if d.startswith("03") and len(d) == 11:
        d = "92" + d[1:]
    elif d.startswith("3") and len(d) == 10:
        d = "92" + d
    return d if 10 <= len(d) <= 15 else ""


def chat_url(number: str, text: str = "") -> str:
    n = norm_number(number)
    base = f"https://wa.me/{n}" if n else "https://wa.me/"
    return base + (("?text=" + quote(text)) if text else "")


def open_chat(number: str, text: str = "") -> bool:
    from PySide6.QtCore import QUrl  # noqa: PLC0415
    from PySide6.QtGui import QDesktopServices  # noqa: PLC0415
    return QDesktopServices.openUrl(QUrl(chat_url(number, text)))


def copy_file(path: Path) -> None:
    """Puts the file on the clipboard so Ctrl+V in WhatsApp attaches it (pictures also as an image)."""
    from PySide6.QtCore import QMimeData, QUrl  # noqa: PLC0415
    from PySide6.QtGui import QGuiApplication, QImage  # noqa: PLC0415
    md = QMimeData()
    md.setUrls([QUrl.fromLocalFile(str(path))])
    if Path(path).suffix.lower() in (".jpg", ".jpeg", ".png"):
        img = QImage(str(path))
        if not img.isNull():
            md.setImageData(img)
    QGuiApplication.clipboard().setMimeData(md)


def receipt_text(shop: str, token_no: int, lines: list[tuple[str, float, float]], total: float, paid: float) -> str:
    rows = "\n".join(f"• {label} × {qty:g} = Rs {amt:,.0f}" for label, qty, amt in lines)
    due = max(0.0, total - paid)
    return (f"السلام علیکم! {shop}\nرسید، ٹوکن نمبر {token_no}\n{rows}\n"
            f"کل رقم: Rs {total:,.0f}\nادا شدہ: Rs {paid:,.0f}" + (f"\nباقی: Rs {due:,.0f}" if due else "") +
            "\nشکریہ! (Receipt from CopyDesk)")


def udhaar_text(shop: str, name: str, balance: float) -> str:
    return (f"السلام علیکم {name}،\n{shop} پر آپ کے کھاتے میں Rs {balance:,.0f} باقی ہیں۔ "
            "جب سہولت ہو، مہربانی کر کے ادا کر دیں۔ شکریہ!\n"
            f"(Dear {name}, Rs {balance:,.0f} is due at {shop}. Thank you.)")


def day_report_text(shop: str, day: str, s, pages: int, low: list, check=None) -> str:
    lines = [f"{shop}: day report {day}", f"Tokens: {s.jobs} (delivered {s.delivered})", f"Billed: Rs {s.billed:,.0f}",
             f"Cash in: Rs {s.cash_in:,.0f}", f"Digital: Rs {s.digital_in:,.0f}", f"Cash out: Rs {s.cash_out:,.0f}",
             f"New udhaar: Rs {s.new_udhaar:,.0f}", f"Udhaar received: Rs {s.udhaar_received:,.0f}", f"Pages billed: {pages}"]
    if check:
        lines.append(f"Missed billing: printed {check.printed}, billed {check.billed}, without a bill {check.missed}")
    if s.closed:
        lines.append(f"Cash counted: Rs {s.counted:,.0f}")
    if low:
        lines.append("Low stock: " + ", ".join(f"{x.name} ({x.left_text()})" for x in low))
    return "\n".join(lines)
