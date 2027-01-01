"""What goes on a wedding or visiting card: fields, the usual words in Urdu and English, and recent cards.

A card is a plain dict so it can be kept and opened again. Recent cards hold customers' names and phones, so they
stay on this PC and go after the same hours as every other customer file (Settings > Privacy)."""
from __future__ import annotations

import math
import re
from dataclasses import dataclass
from datetime import date, datetime, timedelta

from ...i18n import tr

K_RECENT = "recent_cards"
MOST_RECENT = 30
A4 = (210.0, 297.0)

# key: name, card size (mm), how it sits on A4 (mm across, mm down, columns, rows, turned a quarter)
SIZES = {
    "w57": ("5 × 7 inch · 2 on an A4", (127.0, 178.0), (178.0, 127.0, 1, 2, True)),
    "w_large": ("Large, 140 × 198 mm · 2 on an A4", (140.0, 198.0), (198.0, 140.0, 1, 2, True)),
    "w_long": ("Long, 95 × 198 mm · 3 on an A4", (95.0, 198.0), (198.0, 95.0, 1, 3, True)),
    "v_std": ("3.5 × 2 inch · 10 on an A4", (89.0, 51.0), (89.0, 51.0, 2, 5, False)),
    "v_bank": ("Bank card size, 85.6 × 54 mm · 10 on an A4", (85.6, 54.0), (85.6, 54.0, 2, 5, False)),
}
KIND_NAMES = {"wedding": "Wedding card", "visiting": "Visiting card"}

EVENTS = {"en": ["Mehndi", "Barat", "Nikah", "Rukhsati", "Walima", "Engagement"],
          "ur": ["مہندی", "بارات", "نکاح", "رخصتی", "ولیمہ", "منگنی"]}
TIMES = {"en": ["7:00 PM", "8:00 PM", "9:00 PM", "1:00 PM", "After Zuhr prayer", "After Asr prayer", "After Maghrib prayer",
                "After Isha prayer"],
         "ur": ["شام 7 بجے", "رات 8 بجے", "رات 9 بجے", "دوپہر 1 بجے", "بعد نمازِ ظہر", "بعد نمازِ عصر", "بعد نمازِ مغرب", "بعد نمازِ عشاء"]}
_DAYS_UR = ["پیر", "منگل", "بدھ", "جمعرات", "جمعہ", "ہفتہ", "اتوار"]
_MONTHS_UR = ["جنوری", "فروری", "مارچ", "اپریل", "مئی", "جون", "جولائی", "اگست", "ستمبر", "اکتوبر", "نومبر", "دسمبر"]
_DAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]
_MONTHS = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December"]
BISMILLAH = "بِسْمِ اللَّهِ الرَّحْمَٰنِ الرَّحِيمِ"


@dataclass
class Line:
    """One paragraph of a card. role picks the font, colour is 'text' or 'accent', gap is the space above (mm)."""
    text: str
    role: str = "body"          # name, head, body, small, title, contact, arabic
    size: float = 4.0           # letter size in mm
    colour: str = "text"
    gap: float = 1.0
    one: bool = False           # shrink to stay on one line, as long as it can still be read
    ltr: bool = False           # phone numbers and email addresses in an Urdu card


def new(kind: str, language: str = "ur") -> dict:
    d = {"kind": kind, "language": language, "design": "frame" if kind == "wedding" else "band",
         "palette": "maroon" if kind == "wedding" else "navy", "size": "w57" if kind == "wedding" else "v_std"}
    if kind == "wedding":
        d |= {"side": "son", "name": "", "partner": "", "partner_father": "", "hosts": "", "phone": "", "opening": "",
              "closing": "", "bismillah": True, "guest": False,
              "events": [{"on": i == 1, "name": EVENTS[language][n], "date": "", "time": TIMES[language][1], "venue": ""}
                         for i, n in enumerate((0, 1, 4))]}
    else:
        d |= {"business": "", "tagline": "", "name": "", "title": "", "phone": "", "email": "", "address": "", "back": "",
              "logo": ""}
    return d


def date_text(iso: str, language: str) -> str:
    try:
        d = date.fromisoformat(iso)
    except ValueError:
        return ""
    if language == "ur":
        return f"{_DAYS_UR[d.weekday()]}، {d.day} {_MONTHS_UR[d.month - 1]} {d.year}"
    return f"{_DAYS[d.weekday()]}, {d.day} {_MONTHS[d.month - 1]} {d.year}"


def default_words(card: dict) -> tuple[str, str]:
    """(opening, closing) that are used when the shop typed none of its own."""
    son = card["side"] == "son"
    if card["language"] == "ur":
        child = "بیٹے" if son else "بیٹی"
        own = "ہمارے پیارے" if son else "ہماری پیاری"
        return f"اللہ تعالیٰ کے فضل و کرم سے {own} {child}", "آپ کی تشریف آوری ہمارے لیے باعثِ مسرت ہوگی"
    if card["hosts"].strip():
        return f"request the pleasure of your company at the wedding of their {'son' if son else 'daughter'}", ""
    return "You are warmly invited to the wedding of", ""


def wedding_lines(card: dict) -> list:
    """Lines from top to bottom. The events are one list inside the list: they may stand side by side."""
    ur = card["language"] == "ur"
    son = card["side"] == "son"
    opening, closing = default_words(card)
    opening = card["opening"].strip() or opening
    closing = card["closing"].strip() or closing
    name, partner, father = (card[k].strip() for k in ("name", "partner", "partner_father"))
    hosts, phone = card["hosts"].strip(), card["phone"].strip()
    out: list = []
    if card.get("bismillah"):
        out.append(Line(BISMILLAH, "arabic", 5.2, "accent", 0, one=True))
    if ur:
        if card.get("guest"):
            out.append(Line("محترم جناب ۔۔۔۔۔۔۔۔۔۔۔۔۔۔۔۔۔۔۔۔۔۔۔۔۔۔", "body", 3.7, gap=2, one=True))
        if name:
            out.append(Line(opening, "body", 3.9, gap=2))
            out.append(Line(name, "name", 7.6, "accent", 2, one=True))
            out.append(Line("کی شادی خانہ آبادی", "body", 3.9, gap=0.5))
        else:   # many families leave the daughter's name out
            out.append(Line(f"{opening} کی شادی خانہ آبادی", "body", 3.9, gap=2))
        of = ("دختر نیک اختر" if son else "ابنِ") + " " + father if father else ""
        if partner:
            out.append(Line(partner, "name", 7.6, "accent", 1.5, one=True))
            if of:
                out.append(Line(of, "body", 3.9, gap=0.3))
        elif of:
            out.append(Line(of, "name", 5.8, "accent", 0.5, one=True))
        if partner or of:
            out.append(Line("کے ساتھ ہونا قرار پائی ہے", "body", 3.9, gap=0.5))
        else:
            out.append(Line("ہونا قرار پائی ہے", "body", 3.9, gap=0.5))
    else:
        if card.get("guest"):
            out.append(Line("Dear ______________________________", "body", 4.2, gap=2, one=True))
        if hosts:
            out.append(Line(hosts, "head", 5.4, gap=3))
        out.append(Line(opening, "body", 4.2, gap=1.5))
        if name:
            out.append(Line(name, "name", 11, "accent", 1.5, one=True))
        if partner or father:
            out.append(Line("with", "body", 4.2, gap=0.5))
        of = f"{'daughter' if son else 'son'} of {father}" if father else ""
        if partner:
            out.append(Line(partner, "name", 11, "accent", 0.5, one=True))
            if of:
                out.append(Line(of, "body", 4.2, gap=0.5))
        elif of:
            out.append(Line(f"the {of}", "head", 5.4, "accent", 0.5))
    events = []
    many = sum(e["on"] for e in card["events"]) > 2      # three events: date and time share a line
    for e in card["events"]:
        if e["on"]:
            when = [date_text(e["date"], card["language"]), e["time"].strip()]
            if many:
                when = [("، " if ur else " · ").join(x for x in when if x)]
            e_lines = [Line(e["name"].strip(), "head", 5 if ur else 5.6, "accent", 0, one=True),
                       *(Line(x, "body", 3.6 if ur else 4, gap=0.4) for x in when),
                       Line(e["venue"].strip(), "body", 3.5 if ur else 4, gap=0.2)]
            events.append([x for x in e_lines if x.text])
    events = [e for e in events if e]
    if events:
        out.append(events)
    if closing:
        out.append(Line(closing, "body", 3.6 if ur else 4, gap=2))
    if ur and hosts:
        out.append(Line("الداعی", "small", 3.2, "accent", 1.5))
        out.append(Line(hosts, "head", 4.6, gap=0.2))
    if phone:
        out.append(Line(phone if ur else f"RSVP: {phone}", "small", 3.2 if ur else 3.6, gap=1 if ur else 2.5, ltr=ur))
    return out


def visiting_lines(card: dict) -> dict[str, list[Line]]:
    """The three groups of a visiting card, and its back (empty when there is none)."""
    ur = card["language"] == "ur"
    g = {k: card[k].strip() for k in ("business", "tagline", "name", "title", "phone", "email", "address", "back")}
    rows = lambda *xs: [x for x in xs if x.text]  # noqa: E731
    nos = [p.strip() for p in re.split(r"[\n,،/]+", g["phone"]) if p.strip()]
    phones = [Line("  ·  ".join(nos[i:i + 2]), "contact", 2.9, gap=0.5, one=True, ltr=True) for i in range(0, len(nos), 2)]
    return {
        "business": rows(Line(g["business"], "title", 4.8 if ur else 5.2, "accent", 0),
                         Line(g["tagline"], "small", 2.5, gap=0.6)),
        "person": rows(Line(g["name"], "title", 4.1 if ur else 4.2, gap=0, one=True), Line(g["title"], "small", 2.5, gap=0.3)),
        "contact": phones + rows(Line(g["email"], "contact", 2.5, gap=0.6, one=True, ltr=True),
                                 Line(g["address"], "small", 2.4, gap=0.6)),
        "back": ([Line(g["business"], "title", 4.6, "accent", 0)] if g["business"] else [])
                + [Line(x.strip(), "small", 2.9, gap=1) for x in g["back"].splitlines() if x.strip()] if g["back"] else [],
    }


def missing(card: dict) -> str:
    """What must be typed before the card can be printed; empty when it is ready."""
    if card["kind"] == "visiting":
        if not (card["phone"].strip() or card["address"].strip() or card["email"].strip()):
            return tr("Type a phone number, email or address first.")
        return "" if card["business"].strip() or card["name"].strip() else tr("Type the business name or the person's name first.")
    if not (card["name"].strip() or card["partner"].strip()):
        return tr("Type the bride's or the groom's name first.")
    on = [e for e in card["events"] if e["on"]]
    if not on:
        return tr("Tick at least one event.")
    for e in on:
        if not date_text(e["date"], "en"):
            return tr("Set the date of each event.")
        if not e["venue"].strip():
            return tr("Type the place of {event} first.").format(event=e["name"])
    return ""


def per_sheet(card: dict) -> int:
    _, _, cols, rows, _ = SIZES[card["size"]][2]
    return cols * rows


def sheets(card: dict, count: int) -> int:
    return math.ceil(max(1, count) / per_sheet(card))


def title(card: dict) -> str:
    names = ([card["name"], card["partner"]] if card["kind"] == "wedding" else [card["business"] or card["name"]])
    return " + ".join(x.strip() for x in names if x.strip()) or tr(KIND_NAMES[card["kind"]])


def file_stem(card: dict) -> str:
    return (card["kind"] + "-" + re.sub(r"[^\w -]+", "", title(card), flags=re.UNICODE).strip().replace(" ", "-"))[:60]


# ---------------------------------------------------------------- recent cards

def recent(db, now: datetime | None = None) -> list[dict]:
    """Newest first: {id, at, card, jobs}. jobs are the tokens its designing is already on."""
    from ...storage.workspace import purge_hours  # noqa: PLC0415
    rows = db.get(K_RECENT) or []
    oldest = ((now or datetime.now()) - timedelta(hours=purge_hours(db))).isoformat(timespec="seconds")
    keep = [r for r in rows if r["at"] > oldest and r["card"]["size"] in SIZES]
    if len(keep) != len(rows):
        db.set(K_RECENT, keep)
    return keep


def remember(db, card_id: str, card: dict, job_id: int | None = None) -> None:
    rows = recent(db)
    old = next((r for r in rows if r["id"] == card_id), {"jobs": []})
    jobs = old["jobs"] + ([job_id] if job_id and job_id not in old["jobs"] else [])
    row = {"id": card_id, "at": datetime.now().isoformat(timespec="seconds"), "card": card, "jobs": jobs}
    db.set(K_RECENT, [row, *(r for r in rows if r["id"] != card_id)][:MOST_RECENT])


def forget(db, card_id: str) -> None:
    db.set(K_RECENT, [r for r in recent(db) if r["id"] != card_id])


def billed(db, card_id: str, job_id: int) -> bool:
    return any(r["id"] == card_id and job_id in r["jobs"] for r in recent(db))
