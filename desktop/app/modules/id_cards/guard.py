"""What a bulk card may never be: an official identity document, or something that passes for one.

The card designs are CopyDesk's own and there is no way to load a background, so a CNIC layout can't be
brought in. What is left is the wording and the numbers, checked here, and the finished colours, checked
with the same rules as PVC copy. render_pdf calls this itself: no screen can go around it, and there is no
setting to switch it off.
"""
from __future__ import annotations

import re
import unicodedata
from functools import lru_cache


class Blocked(Exception):
    def __init__(self, reasons: list[str]):
        super().__init__(" ".join(reasons))
        self.reasons = reasons


# Never on a card, wherever it stands.
ANYWHERE = ["ISLAMIC REPUBLIC OF PAKISTAN", "NATIONAL IDENTITY CARD", "NATIONAL ID CARD", "COMPUTERIZED NATIONAL",
            "COMPUTERISED NATIONAL", "GOVERNMENT OF PAKISTAN", "GOVT OF PAKISTAN", "IDENTITY CARD FOR OVERSEAS",
            "اسلامی جمہوریہ پاکستان", "قومی شناختی کارڈ", "حکومت پاکستان", "اسلامي جمهوريه پاڪستان", "قومي سڃاڻپ ڪارڊ"]
# Never as the name of who gives the card. People's addresses may say "near NADRA office".
ISSUER = ["NADRA", "CNIC", "SNIC", "NICOP", "GOVERNMENT OF", "GOVT OF", "MINISTRY OF", "DRIVING LICENCE", "DRIVING LICENSE",
          "PASSPORT", "ARMS LICENCE", "ARMS LICENSE", "نادرا", "ڈرائیونگ لائسنس", "پاسپورٹ", "حکومت سندھ", "حکومت پنجاب",
          "حکومت بلوچستان", "حکومت خیبر پختونخوا", "حڪومت سنڌ"]
# Forces: never, except the schools that carry their name (Army Public School).
FORCES = ["POLICE", "ARMY", "NAVY", "AIR FORCE", "RANGERS", "LEVIES", "FIA", "ISI", "ANF", "پولیس", "پاک فوج", "رینجرز", "پوليس"]
SCHOOLS = ["SCHOOL", "COLLEGE", "ACADEMY", "UNIVERSITY", "اسکول", "سکول", "کالج", "اکیڈمی", "یونیورسٹی", "اسڪول", "ڪاليج"]

CNIC_NO = re.compile(r"(?<!\d)\d{5}[\s\-–—._/]?\d{7}[\s\-–—._/]?\d(?!\d)")
LETTERS = str.maketrans({"ي": "ی", "ى": "ی", "ك": "ک", "ڪ": "ک", "ه": "ہ", "ة": "ہ"})


def _digits(text: str) -> str:
    return "".join(str(unicodedata.digit(c)) if c.isdigit() and not c.isascii() and unicodedata.digit(c, None) is not None else c
                   for c in text)


@lru_cache(maxsize=20000)
def plain(text: str) -> str:
    """Capital letters and single spaces, so N.A.D.R.A, nadra and Nadra are the same word."""
    t = unicodedata.normalize("NFKD", str(text or ""))
    t = "".join(c for c in t if unicodedata.category(c) not in ("Mn", "Cf"))
    t = _digits(t).translate(LETTERS).upper()
    t = re.sub(r"[^\w]+|_", " ", t)
    words = []
    for w in t.split():
        if re.search(r"[A-Z]", w) and re.search(r"[015]", w) and not re.fullmatch(r"[A-Z]{0,3}\d+[A-Z]?", w):
            w = w.translate(str.maketrans("015", "OIS"))   # NATI0NAL
        words.append(w)
    # single letters standing in a row are one word: N A D R A
    out, run = [], ""
    for w in words + [""]:
        if len(w) == 1 and w.isalpha():
            run += w
            continue
        if run:
            out.append(run)
            run = ""
        if w:
            out.append(w)
    return " ".join(out)


def _hits(text: str, terms: list[str]) -> list[str]:
    t = f" {plain(text)} "
    squeezed = t.replace(" ", "")
    found = []
    for term in terms:
        p = plain(term)
        if f" {p} " in t or (" " in p and len(p) > 14 and p.replace(" ", "") in squeezed):
            found.append(term)
    return found


def has_cnic_number(text: str) -> bool:
    return bool(CNIC_NO.search(_digits(str(text or ""))))


def check_words(issuer: list[str], other: list[str], keywords: list[str] | None = None) -> list[str]:
    """Reasons to refuse; empty when the card is fine.
    issuer: the name and line at the top. other: everything else that prints. keywords: the shop's catalog list."""
    top = " ".join(issuer)
    extra = [k for k in keywords or [] if plain(k) not in {plain(x) for x in FORCES}]
    bad = _hits(top, [*ANYWHERE, *ISSUER, *extra])
    forces = _hits(top, FORCES)
    if forces and not (_hits(top, SCHOOLS) and not _hits(top, ["TRAINING"])):
        bad += forces
    for text in other:
        bad += _hits(text, ANYWHERE)
    reasons = []
    if bad:
        reasons.append("The card has words of an official document: {words}.\x1f" + ", ".join(dict.fromkeys(bad)))
    if any(has_cnic_number(t) for t in [*issuer, *other]):
        reasons.append("The card has a CNIC or B-Form number. Use a roll, registration or employee number instead.")
    return reasons


def say(reason: str) -> str:
    """The reason in the screen language."""
    from ...i18n import tr  # noqa: PLC0415
    text, _, words = reason.partition("\x1f")
    return tr(text).replace("{words}", words)
