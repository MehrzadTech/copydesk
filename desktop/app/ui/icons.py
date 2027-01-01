"""One set of simple line icons, so the app looks the same on every Windows version (emoji do not).

Shapes from Lucide (https://lucide.dev), ISC licence, partly MIT (Feather): see LICENSES.txt."""
from __future__ import annotations

from PySide6.QtCore import QByteArray, QRectF, Qt
from PySide6.QtGui import QIcon, QPainter, QPixmap
from PySide6.QtSvg import QSvgRenderer

SHAPES = {
    "counter": (   # store
        '<path d="M15 21v-5a1 1 0 0 0-1-1h-4a1 1 0 0 0-1 1v5" />'
        '<path d="M17.774 10.31a1.12 1.12 0 0 0-1.549 0 2.5 2.5 0 0 1-3.451 0 1.12 1.12 0 0 0-1.548 0 2.5 2.5 0 0 1-3.452 0 1.12 1.12 0 0 0-1.549 0 2.5 2.5 0 0 1-3.77-3.248l2.889-4.184A2 2 0 0 1 7 2h10a2 2 0 0 1 1.653.873l2.895 4.192a2.5 2.5 0 0 1-3.774 3.244" />'
        '<path d="M4 10.95V19a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2v-8.05" />'
    ),
    "id_copy": (   # id-card
        '<path d="M13 19a4 4 0 0 0-8 0" />'
        '<path d="M16 10h2" />'
        '<path d="M16 14h2" />'
        '<circle cx="9" cy="12" r="3" />'
        '<rect x="2" y="5" width="20" height="14" rx="2" />'
    ),
    "id_batch": (   # layers
        '<path d="M12.83 2.18a2 2 0 0 0-1.66 0L2.6 6.08a1 1 0 0 0 0 1.83l8.58 3.91a2 2 0 0 0 1.66 0l8.58-3.9a1 1 0 0 0 0-1.83z" />'
        '<path d="M2 12a1 1 0 0 0 .58.91l8.6 3.91a2 2 0 0 0 1.65 0l8.58-3.9A1 1 0 0 0 22 12" />'
        '<path d="M2 17a1 1 0 0 0 .58.91l8.6 3.91a2 2 0 0 0 1.65 0l8.58-3.9A1 1 0 0 0 22 17" />'
    ),
    "passport": (   # scan-face
        '<path d="M3 7V5a2 2 0 0 1 2-2h2" />'
        '<path d="M17 3h2a2 2 0 0 1 2 2v2" />'
        '<path d="M21 17v2a2 2 0 0 1-2 2h-2" />'
        '<path d="M7 21H5a2 2 0 0 1-2-2v-2" />'
        '<path d="M8 14s1.5 2 4 2 4-2 4-2" />'
        '<path d="M9 9h.01" />'
        '<path d="M15 9h.01" />'
    ),
    "portal": (   # image-upscale
        '<path d="M16 3h5v5" />'
        '<path d="M17 21h2a2 2 0 0 0 2-2" />'
        '<path d="M21 12v3" />'
        '<path d="m21 3-5 5" />'
        '<path d="M3 7V5a2 2 0 0 1 2-2" />'
        '<path d="m5 21 4.144-4.144a1.21 1.21 0 0 1 1.712 0L13 19" />'
        '<path d="M9 3h3" />'
        '<rect x="3" y="11" width="10" height="10" rx="1" />'
    ),
    "checklists": (   # list-checks
        '<path d="M13 5h8" />'
        '<path d="M13 12h8" />'
        '<path d="M13 19h8" />'
        '<path d="m3 17 2 2 4-4" />'
        '<path d="m3 7 2 2 4-4" />'
    ),
    "links": (   # link
        '<path d="M10 13a5 5 0 0 0 7.54.54l3-3a5 5 0 0 0-7.07-7.07l-1.72 1.71" />'
        '<path d="M14 11a5 5 0 0 0-7.54-.54l-3 3a5 5 0 0 0 7.07 7.07l1.71-1.71" />'
    ),
    "pdf_tools": (
        '<path d="M7 2h9l5 5v12H7zM16 2v5h5M3 6v16h14M10 11h8M10 15h5" />'
    ),
    "scan_pdf": (   # scan-text
        '<path d="M3 7V5a2 2 0 0 1 2-2h2" />'
        '<path d="M17 3h2a2 2 0 0 1 2 2v2" />'
        '<path d="M21 17v2a2 2 0 0 1-2 2h-2" />'
        '<path d="M7 21H5a2 2 0 0 1-2-2v-2" />'
        '<path d="M7 8h8" />'
        '<path d="M7 12h10" />'
        '<path d="M7 16h6" />'
    ),
    "pvc": (   # credit-card
        '<rect width="20" height="14" x="2" y="5" rx="2" />'
        '<line x1="2" x2="22" y1="10" y2="10" />'
        '<path d="M6 14h2" />'
    ),
    "bulk_cards": (   # id-card-lanyard
        '<path d="M13.5 8h-3" />'
        '<path d="m15 2-1 2h3a2 2 0 0 1 2 2v14a2 2 0 0 1-2 2H7a2 2 0 0 1-2-2V6a2 2 0 0 1 2-2h3" />'
        '<path d="M16.899 22A5 5 0 0 0 7.1 22" />'
        '<path d="m9 2 3 6" />'
        '<circle cx="12" cy="15" r="3" />'
    ),
    "print_inbox": (   # printer
        '<path d="M6 18H4a2 2 0 0 1-2-2v-5a2 2 0 0 1 2-2h16a2 2 0 0 1 2 2v5a2 2 0 0 1-2 2h-2" />'
        '<path d="M6 9V3a1 1 0 0 1 1-1h10a1 1 0 0 1 1 1v6" />'
        '<rect x="6" y="14" width="12" height="8" rx="1" />'
    ),
    "forms": (   # file-text
        '<path d="M6 22a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2h8a2.4 2.4 0 0 1 1.704.706l3.588 3.588A2.4 2.4 0 0 1 20 8v12a2 2 0 0 1-2 2z" />'
        '<path d="M14 2v5a1 1 0 0 0 1 1h5" />'
        '<path d="M10 9H8" />'
        '<path d="M16 13H8" />'
        '<path d="M16 17H8" />'
    ),
    "templates": (   # file-spreadsheet
        '<path d="M6 22a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2h8a2.4 2.4 0 0 1 1.704.706l3.588 3.588A2.4 2.4 0 0 1 20 8v12a2 2 0 0 1-2 2z" />'
        '<path d="M14 2v5a1 1 0 0 0 1 1h5" />'
        '<path d="M8 13h2" />'
        '<path d="M14 13h2" />'
        '<path d="M8 17h2" />'
        '<path d="M14 17h2" />'
    ),
    "urdu": (   # keyboard
        '<path d="M10 8h.01" />'
        '<path d="M12 12h.01" />'
        '<path d="M14 8h.01" />'
        '<path d="M16 12h.01" />'
        '<path d="M18 8h.01" />'
        '<path d="M6 8h.01" />'
        '<path d="M7 16h10" />'
        '<path d="M8 12h.01" />'
        '<rect width="20" height="16" x="2" y="4" rx="2" />'
    ),
    "customers": (   # clipboard-list
        '<rect width="8" height="4" x="8" y="2" rx="1" ry="1" />'
        '<path d="M16 4h2a2 2 0 0 1 2 2v14a2 2 0 0 1-2 2H6a2 2 0 0 1-2-2V6a2 2 0 0 1 2-2h2" />'
        '<path d="M12 11h4" />'
        '<path d="M12 16h4" />'
        '<path d="M8 11h.01" />'
        '<path d="M8 16h.01" />'
    ),
    "jobs": (   # landmark
        '<path d="M10 18v-7" />'
        '<path d="M11.119 2.205a2 2 0 0 1 1.762 0l7.84 3.846A.5.5 0 0 1 20.5 7h-17a.5.5 0 0 1-.22-.949z" />'
        '<path d="M14 18v-7" />'
        '<path d="M18 18v-7" />'
        '<path d="M3 22h18" />'
        '<path d="M6 18v-7" />'
    ),
    "shop_today": (   # monitor
        '<rect width="20" height="14" x="2" y="3" rx="2" />'
        '<line x1="8" x2="16" y1="21" y2="21" />'
        '<line x1="12" x2="12" y1="17" y2="21" />'
    ),
    "customers_book": (   # users-round
        '<path d="M18 21a8 8 0 0 0-16 0" />'
        '<circle cx="10" cy="8" r="5" />'
        '<path d="M22 20c0-3.37-2-6.5-4-8a5 5 0 0 0-.45-8.3" />'
    ),
    "ledger": (   # book-open
        '<path d="M12 5v16" />'
        '<path d="M20.001 19A2 2 0 0 0 22 17V5a2 2 0 0 0-1.999-2L16 3.002A5 5 0 0 0 12 5a5 5 0 0 0-4-2H4a2 2 0 0 0-2 2v12a2 2 0 0 0 1.999 2H8a5 5 0 0 1 4 2 5 5 0 0 1 4-2z" />'
    ),
    "cash": (   # banknote
        '<rect width="20" height="12" x="2" y="6" rx="2" />'
        '<circle cx="12" cy="12" r="2" />'
        '<path d="M6 12h.01M18 12h.01" />'
    ),
    "stock": (   # package
        '<path d="M11 21.73a2 2 0 0 0 2 0l7-4A2 2 0 0 0 21 16V8a2 2 0 0 0-1-1.73l-7-4a2 2 0 0 0-2 0l-7 4A2 2 0 0 0 3 8v8a2 2 0 0 0 1 1.73z" />'
        '<path d="M12 22V12" />'
        '<polyline points="3.29 7 12 12 20.71 7" />'
        '<path d="m7.5 4.27 9 5.15" />'
    ),
    "expenses": (   # receipt-text
        '<path d="M13 16H8" />'
        '<path d="M14 8H8" />'
        '<path d="M16 12H8" />'
        '<path d="M4 3a1 1 0 0 1 1-1 1.3 1.3 0 0 1 .7.2l.933.6a1.3 1.3 0 0 0 1.4 0l.934-.6a1.3 1.3 0 0 1 1.4 0l.933.6a1.3 1.3 0 0 0 1.4 0l.933-.6a1.3 1.3 0 0 1 1.4 0l.934.6a1.3 1.3 0 0 0 1.4 0l.933-.6A1.3 1.3 0 0 1 19 2a1 1 0 0 1 1 1v18a1 1 0 0 1-1 1 1.3 1.3 0 0 1-.7-.2l-.933-.6a1.3 1.3 0 0 0-1.4 0l-.934.6a1.3 1.3 0 0 1-1.4 0l-.933-.6a1.3 1.3 0 0 0-1.4 0l-.933.6a1.3 1.3 0 0 1-1.4 0l-.934-.6a1.3 1.3 0 0 0-1.4 0l-.933.6a1.3 1.3 0 0 1-.7.2 1 1 0 0 1-1-1z" />'
    ),
    "settings": (   # settings
        '<path d="M9.671 4.136a2.34 2.34 0 0 1 4.659 0 2.34 2.34 0 0 0 3.319 1.915 2.34 2.34 0 0 1 2.33 4.033 2.34 2.34 0 0 0 0 3.831 2.34 2.34 0 0 1-2.33 4.033 2.34 2.34 0 0 0-3.319 1.915 2.34 2.34 0 0 1-4.659 0 2.34 2.34 0 0 0-3.32-1.915 2.34 2.34 0 0 1-2.33-4.033 2.34 2.34 0 0 0 0-3.831A2.34 2.34 0 0 1 6.35 6.051a2.34 2.34 0 0 0 3.319-1.915" />'
        '<circle cx="12" cy="12" r="3" />'
    ),
    "home": (   # house
        '<path d="M15 21v-8a1 1 0 0 0-1-1h-4a1 1 0 0 0-1 1v8" />'
        '<path d="M3 10a2 2 0 0 1 .709-1.528l7-6a2 2 0 0 1 2.582 0l7 6A2 2 0 0 1 21 10v9a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z" />'
    ),
    "back": (   # arrow-left
        '<path d="m12 19-7-7 7-7" />'
        '<path d="M19 12H5" />'
    ),
    "forward": (   # arrow-right
        '<path d="M5 12h14" />'
        '<path d="m12 5 7 7-7 7" />'
    ),
    "new": (   # plus
        '<path d="M5 12h14" />'
        '<path d="M12 5v14" />'
    ),
    "open": (   # folder-open
        '<path d="m6 14 1.5-2.9A2 2 0 0 1 9.24 10H20a2 2 0 0 1 1.94 2.5l-1.54 6a2 2 0 0 1-1.95 1.5H4a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h3.9a2 2 0 0 1 1.69.9l.81 1.2a2 2 0 0 0 1.67.9H18a2 2 0 0 1 2 2v2" />'
    ),
    "school_paper": (   # graduation-cap
        '<path d="M21.42 10.922a1 1 0 0 0-.019-1.838L12.83 5.18a2 2 0 0 0-1.66 0L2.6 9.08a1 1 0 0 0 0 1.832l8.57 3.908a2 2 0 0 0 1.66 0z" />'
        '<path d="M22 10v6" />'
        '<path d="M6 12.5V16a6 3 0 0 0 12 0v-3.5" />'
    ),
    "cards": (   # mail
        '<path d="m22 7-8.991 5.727a2 2 0 0 1-2.009 0L2 7" />'
        '<rect x="2" y="4" width="20" height="16" rx="2" />'
    ),
    "savings": (   # clock
        '<circle cx="12" cy="12" r="10" />'
        '<path d="M12 6v6l4 2" />'
    ),
    "phone": (   # smartphone
        '<rect x="6" y="2" width="12" height="20" rx="2" ry="2" />'
        '<path d="M12 18h.01" />'
    ),
    "lock": (   # lock
        '<rect width="18" height="11" x="3" y="11" rx="2" ry="2" />'
        '<path d="M7 11V7a5 5 0 0 1 10 0v4" />'
    ),
    "feedback": (   # message-square
        '<path d="M22 17a2 2 0 0 1-2 2H6.828a2 2 0 0 0-1.414.586l-2.202 2.202A.71.71 0 0 1 2 21.286V5a2 2 0 0 1 2-2h16a2 2 0 0 1 2 2z" />'
    ),
    "warning": (   # triangle-alert
        '<path d="m21.73 18-8-14a2 2 0 0 0-3.48 0l-8 14A2 2 0 0 0 4 21h16a2 2 0 0 0 1.73-3" />'
        '<path d="M12 9v4" />'
        '<path d="M12 17h.01" />'
    ),
    "update": (   # circle-arrow-up
        '<circle cx="12" cy="12" r="10" />'
        '<path d="m16 12-4-4-4 4" />'
        '<path d="M12 16V8" />'
    ),
    "user": (   # user-round
        '<circle cx="12" cy="8" r="5" />'
        '<path d="M20 21a8 8 0 0 0-16 0" />'
    ),
    "ticket": (   # ticket
        '<path d="M2 9a3 3 0 0 1 0 6v2a2 2 0 0 0 2 2h16a2 2 0 0 0 2-2v-2a3 3 0 0 1 0-6V7a2 2 0 0 0-2-2H4a2 2 0 0 0-2 2Z" />'
        '<path d="M13 5v2" />'
        '<path d="M13 17v2" />'
        '<path d="M13 11v2" />'
    ),
}


def pixmap(name: str, size: int, colour: str, ratio: float = 2.0) -> QPixmap:
    svg = (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="{colour}" '
           f'stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round">{SHAPES[name]}</svg>')
    px = round(size * ratio)
    pm = QPixmap(px, px)
    pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    QSvgRenderer(QByteArray(svg.encode())).render(p, QRectF(0, 0, px, px))
    p.end()
    pm.setDevicePixelRatio(ratio)
    return pm


def icon(name: str, colour: str, size: int = 20) -> QIcon:
    return QIcon(pixmap(name, size, colour))
