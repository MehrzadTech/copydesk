"""Document print presets (Word, Excel, PDF, pictures) and the shop's certificate header.

A preset holds a page size, orientation, margins, fit, colour, copies, double-sided and whether the
certificate header goes on top. The header (optional text, optional left logo, optional right logo)
is set once by the shopkeeper and kept in the shop database; logos are copied into the CopyDesk
data folder so they stay when the original file is moved.
"""
from __future__ import annotations

import shutil
import uuid
from copy import deepcopy
from pathlib import Path

from .. import config

K_PRESETS = "doc_presets"
K_HEADER = "cert_header"

# name -> (width mm, height mm). Folio (F4) and Pakistani "Legal" (8.5 x 13 in) are common at counters.
PAGE_SIZES: dict[str, tuple[float, float]] = {
    "A4": (210, 297),
    "A5": (148, 210),
    "A3": (297, 420),
    "Letter": (215.9, 279.4),
    "Legal": (215.9, 355.6),
    "Folio / F4 (8.5 x 13 in)": (215.9, 330.2),
    "B5": (176, 250),
}
ORIENTATIONS = ("portrait", "landscape")
FITS = {"fit": "Fit to page (keep shape)", "actual": "Actual size (100 %)"}
DUPLEX = {"none": "Single-sided", "auto_long": "Double-sided (long edge)", "auto_short": "Double-sided (short edge)"}
HEADER_PAGES = {"none": "No header", "first": "Header on first page", "all": "Header on every page"}
HEADER_MODES = {"shrink": "Make room: shrink the page under the header",
                "overlay": "Print over the top margin (page keeps its size)"}

DEFAULT_PRESETS = [
    {"name": "A4 document, black & white", "page": "A4", "orientation": "portrait", "margin_mm": 0, "fit": "actual",
     "colour": False, "copies": 1, "duplex": "none", "header": "none", "header_mode": "shrink"},
    {"name": "A4 document, colour", "page": "A4", "orientation": "portrait", "margin_mm": 0, "fit": "actual",
     "colour": True, "copies": 1, "duplex": "none", "header": "none", "header_mode": "shrink"},
    {"name": "Legal (stamp paper, court forms)", "page": "Legal", "orientation": "portrait", "margin_mm": 0, "fit": "fit",
     "colour": False, "copies": 1, "duplex": "none", "header": "none", "header_mode": "shrink"},
    {"name": "Excel sheet, A4 landscape", "page": "A4", "orientation": "landscape", "margin_mm": 5, "fit": "fit",
     "colour": False, "copies": 1, "duplex": "none", "header": "none", "header_mode": "shrink"},
    {"name": "Certificate, A4 with header", "page": "A4", "orientation": "portrait", "margin_mm": 8, "fit": "fit",
     "colour": True, "copies": 1, "duplex": "none", "header": "first", "header_mode": "shrink"},
    {"name": "Certificate, A4 landscape with header", "page": "A4", "orientation": "landscape", "margin_mm": 8,
     "fit": "fit", "colour": True, "copies": 1, "duplex": "none", "header": "first", "header_mode": "shrink"},
    {"name": "A5 half page", "page": "A5", "orientation": "portrait", "margin_mm": 0, "fit": "fit",
     "colour": False, "copies": 1, "duplex": "none", "header": "none", "header_mode": "shrink"},
]

DEFAULT_HEADER = {"title": "", "subtitle": "", "left_logo": "", "right_logo": "", "height_mm": 28,
                  "title_pt": 20, "subtitle_pt": 11, "line": True}


class PresetError(ValueError):
    pass


def clean(p: dict) -> dict:
    name = str(p.get("name", "")).strip()[:60]
    if not name:
        raise PresetError("Give the preset a name.")
    page = p.get("page", "A4")
    if page not in PAGE_SIZES:
        raise PresetError("Choose a page size from the list.")
    out = {
        "id": str(p.get("id") or uuid.uuid4().hex[:10]),
        "name": name,
        "page": page,
        "orientation": p.get("orientation") if p.get("orientation") in ORIENTATIONS else "portrait",
        "margin_mm": max(0, min(40, int(p.get("margin_mm", 0) or 0))),
        "fit": p.get("fit") if p.get("fit") in FITS else "fit",
        "colour": bool(p.get("colour", False)),
        "copies": max(1, min(99, int(p.get("copies", 1) or 1))),
        "duplex": p.get("duplex") if p.get("duplex") in DUPLEX else "none",
        "header": p.get("header") if p.get("header") in HEADER_PAGES else "none",
        "header_mode": p.get("header_mode") if p.get("header_mode") in HEADER_MODES else "shrink",
    }
    return out


def presets(db) -> list[dict]:
    raw = db.get(K_PRESETS)
    if not raw:
        raw = [clean({**p, "id": f"default{i}"}) for i, p in enumerate(DEFAULT_PRESETS)]
        db.set(K_PRESETS, raw)
    return [clean(p) for p in raw]


def get(db, preset_id: str) -> dict | None:
    return next((p for p in presets(db) if p["id"] == preset_id), None)


def save(db, preset: dict) -> dict:
    p = clean(preset)
    items = presets(db)
    if any(x["name"].lower() == p["name"].lower() and x["id"] != p["id"] for x in items):
        raise PresetError("Another preset already has this name.")
    for i, x in enumerate(items):
        if x["id"] == p["id"]:
            items[i] = p
            break
    else:
        items.append(p)
    db.set(K_PRESETS, items)
    return p


def delete(db, preset_id: str) -> None:
    items = [x for x in presets(db) if x["id"] != preset_id]
    if not items:
        raise PresetError("Keep at least one preset.")
    db.set(K_PRESETS, items)


def page_mm(p: dict) -> tuple[float, float]:
    w, h = PAGE_SIZES[p["page"]]
    return (h, w) if p["orientation"] == "landscape" else (w, h)


# ---------------------------------------------------------------- certificate header

def header(db) -> dict:
    h = deepcopy(DEFAULT_HEADER)
    h.update(db.get(K_HEADER) or {})
    for k in ("left_logo", "right_logo"):
        if h[k] and not Path(h[k]).exists():
            h[k] = ""
    return h


def has_header(h: dict) -> bool:
    return bool(h.get("title") or h.get("subtitle") or h.get("left_logo") or h.get("right_logo"))


def branding_dir() -> Path:
    p = config.data_dir() / "branding"
    p.mkdir(parents=True, exist_ok=True)
    return p


def save_header(db, h: dict) -> dict:
    out = deepcopy(DEFAULT_HEADER)
    out["title"] = str(h.get("title", "")).strip()[:120]
    out["subtitle"] = str(h.get("subtitle", "")).strip()[:200]
    out["height_mm"] = max(12, min(60, int(h.get("height_mm", 28) or 28)))
    out["title_pt"] = max(8, min(40, int(h.get("title_pt", 20) or 20)))
    out["subtitle_pt"] = max(6, min(24, int(h.get("subtitle_pt", 11) or 11)))
    out["line"] = bool(h.get("line", True))
    for side in ("left", "right"):
        src = str(h.get(side + "_logo") or "")
        if not src:
            out[side + "_logo"] = ""
            continue
        sp = Path(src)
        bd = branding_dir()
        if sp.parent == bd:
            out[side + "_logo"] = str(sp)
            continue
        if not sp.exists():
            raise PresetError(f"The {side} logo file was not found.")
        dest = bd / f"{side}_logo{sp.suffix.lower()}"
        for old in bd.glob(f"{side}_logo.*"):
            old.unlink(missing_ok=True)
        shutil.copyfile(sp, dest)
        out[side + "_logo"] = str(dest)
    db.set(K_HEADER, out)
    return out
