"""School papers: MCQs, short and long questions in Urdu, English or Sindhi, with an answer key.

This file holds the paper itself, reading questions pasted from Word or WhatsApp, and the saved papers.
Pages are laid out in school_paper_qt.py.
"""
from __future__ import annotations

import json
import re
from dataclasses import asdict, dataclass, field

from ..storage.db import now_iso

KINDS = ("mcq", "short", "long")
MAX_OPTIONS = 4
RTL = {"ur", "sd"}

# What is printed on the paper, in the paper's own language (not the language of the screen).
# Headings: all questions, any n of them, any one of them.
WORDS = {
    "en": {"class": "Class", "subject": "Subject", "time": "Time", "date": "Date", "total": "Total marks",
           "name": "Name", "roll": "Roll No.", "key": "Answer key", "section": "Section {x}", "page": "Page {i} of {n}",
           "letters": "ABC", "options": ("a", "b", "c", "d"), "note": "Note",
           "mcq": ("Choose the correct answer.", "Choose the correct answer. Attempt any {n}.", "Choose the correct answer. Attempt any one."),
           "short": ("Write short answers.", "Write short answers to any {n} questions.", "Write a short answer to any one question."),
           "long": ("Answer in detail.", "Answer any {n} questions in detail.", "Answer any one question in detail.")},
    "ur": {"class": "جماعت", "subject": "مضمون", "time": "وقت", "date": "تاریخ", "total": "کل نمبر",
           "name": "نام", "roll": "رول نمبر", "key": "جوابی کلید", "section": "حصہ {x}", "page": "صفحہ {i} از {n}",
           "letters": ("الف", "ب", "ج"), "options": ("الف", "ب", "ج", "د"), "note": "نوٹ",
           "mcq": ("درست جواب کا انتخاب کریں۔", "کوئی سے {n} سوالات کے درست جواب کا انتخاب کریں۔", "کسی ایک سوال کے درست جواب کا انتخاب کریں۔"),
           "short": ("مختصر جواب لکھیں۔", "کوئی سے {n} سوالات کے مختصر جواب لکھیں۔", "کسی ایک سوال کا مختصر جواب لکھیں۔"),
           "long": ("تفصیلی جواب لکھیں۔", "کوئی سے {n} سوالات کے تفصیلی جواب لکھیں۔", "کسی ایک سوال کا تفصیلی جواب لکھیں۔")},
    "sd": {"class": "ڪلاس", "subject": "مضمون", "time": "وقت", "date": "تاريخ", "total": "ڪل مارڪون",
           "name": "نالو", "roll": "رول نمبر", "key": "جوابي ڪنجي", "section": "حصو {x}", "page": "صفحو {i} / {n}",
           "letters": ("الف", "ب", "ج"), "options": ("الف", "ب", "ج", "د"), "note": "نوٽ",
           "mcq": ("صحيح جواب چونڊيو.", "ڪنهن به {n} سوالن جا صحيح جواب چونڊيو.", "ڪنهن به هڪ سوال جو صحيح جواب چونڊيو."),
           "short": ("مختصر جواب لکو.", "ڪنهن به {n} سوالن جا مختصر جواب لکو.", "ڪنهن به هڪ سوال جو مختصر جواب لکو."),
           "long": ("تفصيلي جواب لکو.", "ڪنهن به {n} سوالن جا تفصيلي جواب لکو.", "ڪنهن به هڪ سوال جو تفصيلي جواب لکو.")},
}


@dataclass
class Question:
    text: str = ""
    options: list[str] = field(default_factory=list)   # MCQs only
    right: int = -1                                    # which option is right, -1 = not marked
    answer: str = ""                                   # short and long questions, for the key

    @property
    def empty(self) -> bool:
        return not (self.text.strip() or self.answer.strip() or any(o.strip() for o in self.options))


@dataclass
class Section:
    kind: str
    marks: float = 1
    attempt: int = 0        # how many to answer, 0 = all
    lines: int = 0          # ruled lines under each question to write on
    questions: list[Question] = field(default_factory=list)

    @property
    def asked(self) -> list[Question]:
        return [q for q in self.questions if not q.empty]

    @property
    def to_answer(self) -> int:
        n = len(self.asked)
        return self.attempt if 0 < self.attempt < n else n

    @property
    def total(self) -> float:
        return self.to_answer * self.marks


def _sections() -> list[Section]:
    return [Section("mcq", 1), Section("short", 2), Section("long", 5)]


@dataclass
class Paper:
    lang: str = "en"
    school: str = ""
    exam: str = ""
    klass: str = ""
    subject: str = ""
    time: str = ""
    date: str = ""
    note: str = ""
    name_line: bool = True
    per_sheet: int = 2
    size: str = "auto"       # auto, small, normal, big
    typed: bool = False      # the typing is already on a bill
    sections: list[Section] = field(default_factory=_sections)

    @property
    def rtl(self) -> bool:
        return self.lang in RTL

    @property
    def used(self) -> list[Section]:
        return [s for s in self.sections if s.asked]

    @property
    def total(self) -> float:
        return sum(s.total for s in self.sections)

    @property
    def empty(self) -> bool:
        return not self.used and not any((self.school, self.exam, self.klass, self.subject, self.note))

    @property
    def title(self) -> str:
        return " · ".join(x.strip() for x in (self.klass, self.subject, self.exam, self.school) if x.strip()) or "School paper"

    @property
    def unmarked(self) -> int:
        """MCQs whose right answer isn't marked."""
        return sum(1 for s in self.sections if s.kind == "mcq" for q in s.asked if not right_option(q))

    def section(self, kind: str) -> Section:
        return next(s for s in self.sections if s.kind == kind)


def right_option(q: Question) -> str:
    return q.options[q.right].strip() if 0 <= q.right < len(q.options) else ""


def sheets(per_sheet: int, papers: int) -> int:
    """How many times each page is printed for this many students."""
    return -(-max(1, papers) // max(1, per_sheet))


def to_json(p: Paper) -> str:
    return json.dumps(asdict(p), ensure_ascii=False)


def from_json(text: str) -> Paper:
    d = json.loads(text)
    got = {s["kind"]: s for s in d.pop("sections", [])}
    p = Paper(**{k: v for k, v in d.items() if k in Paper.__dataclass_fields__})
    for s in p.sections:
        if s.kind in got:
            g = got[s.kind]
            s.marks, s.attempt, s.lines = g.get("marks", s.marks), g.get("attempt", 0), g.get("lines", 0)
            s.questions = [Question(**{k: v for k, v in q.items() if k in Question.__dataclass_fields__})
                           for q in g.get("questions", [])]
    return p


# ---------------------------------------------------------------- questions pasted from Word or WhatsApp

_DIGITS = str.maketrans("۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩", "01234567890123456789")
_NUMBER = re.compile(r"^\s*(?:(?:Q(?:uestion)?|سوال)\s*(?:No|نمبر)?\s*[.:]?\s*\d{1,3}\s*[.):\-۔]*\s+"
                     r"|\(?\d{1,3}(?:\)|[.:۔](?!\d)|-(?=\s))\s*"
                     r"|\(?(?:x{0,3}(?:ix|iv|v?i{1,3}|v)|x{1,3})(?:\)|\.(?=\s))\s*)", re.I)
_OPTION = re.compile(r"(?:^|(?<=\s))\(?([a-dA-D]|الف|ب|ج|د)(?:\)|[.:](?=\s|\S)|-(?=\s))\s*")
_ANSWER = re.compile(r"^\s*(?:correct\s+answer|right\s+answer|answer|ans|درست\s+جواب|صحیح\s+جواب|صحيح\s+جواب|جواب)\s*[.:\-]+\s*", re.I)
_TICK = re.compile(r"^\s*[*✓✔✅]+\s*|\s*(?:[*✓✔✅]+|\((?:correct|right|درست|صحیح)\))\s*$", re.I)
_LABEL = {"a": 0, "b": 1, "c": 2, "d": 3, "الف": 0, "ب": 1, "ج": 2, "د": 3}


def _options_in(line: str, have: int) -> tuple[str, list[str]]:
    """The words before the first option, and the options of this line, taken only in their order."""
    found, want = [], have
    for m in _OPTION.finditer(line):
        if _LABEL[m.group(1).lower()] == want and want < MAX_OPTIONS:
            found.append(m)
            want += 1
    if not found or (line[:found[0].start()].strip(" *✓✔✅") and len(found) < 2):
        return line, []
    ends = [m.start() for m in found[1:]] + [len(line)]
    first = line[:found[0].start()]
    marked = first.strip()[:1] in tuple("*✓✔✅")   # "*b) Lahore": the star stands before the letter
    out = [line[m.end():e].strip() for m, e in zip(found, ends)]
    if marked and len(out) == 1:
        return "", ["*" + out[0]]
    return first.strip(), out


def parse(text: str, kind: str) -> list[Question]:
    """Questions from plain text. Numbers, a) b) c) d), a star on the right option and "Answer:" lines are understood."""
    lines = [x.strip() for x in text.replace("\r", "").replace("\u200f", "").replace("\u200e", "").split("\n")]
    lines = [x.translate(_DIGITS) if _NUMBER.match(x.translate(_DIGITS)) else x for x in lines if x]
    numbered = any(_NUMBER.match(x) for x in lines)
    out: list[Question] = []
    for line in lines:
        m = _ANSWER.match(line)
        if m and out:
            _set_answer(out[-1], line[m.end():].strip(), kind)
            continue
        n = _NUMBER.match(line)
        if n and line[n.end():].strip():
            out.append(Question())
            line = line[n.end():].strip()
        elif not out:
            out.append(Question())
        opts: list[str] = []
        if kind == "mcq":
            line, opts = _options_in(line, len(out[-1].options))
            if line and out[-1].options:            # words after the options: the next question
                out.append(Question())
                line, opts = _options_in(line, 0)
        elif not numbered and not out[-1].empty:    # no numbers at all: one question on each line
            out.append(Question())
        q = out[-1]
        if line:
            q.text = f"{q.text}\n{line}".strip()
        for o in opts:
            clean = _TICK.sub("", o).strip()
            if clean != o.strip():
                q.right = len(q.options)
            q.options.append(clean)
    return [q for q in out if not q.empty]


def _set_answer(q: Question, text: str, kind: str) -> None:
    if kind != "mcq":
        q.answer = f"{q.answer}\n{text}".strip()
        return
    label = text.strip(" ().:-۔").lower()
    first = re.match(r"^\(?([a-d]|الف|ب|ج|د)(?:[).:\-\s]|$)", text.strip().lower())
    names = [o.strip().lower() for o in q.options]
    if label in names:
        q.right = names.index(label)
    elif first and _LABEL[first.group(1)] < len(q.options):
        q.right = _LABEL[first.group(1)]


# ---------------------------------------------------------------- saved papers

def save(db, p: Paper, paper_id: int | None = None) -> int:
    row = (p.school.strip(), p.klass.strip(), p.subject.strip(), p.exam.strip(), to_json(p), now_iso())
    if paper_id and db.one("SELECT 1 FROM school_paper WHERE id=?", (paper_id,)):
        db.exec("UPDATE school_paper SET school=?, class=?, subject=?, exam=?, data=?, updated_at=? WHERE id=?", (*row, paper_id))
        return paper_id
    return db.exec("INSERT INTO school_paper(school,class,subject,exam,data,updated_at) VALUES(?,?,?,?,?,?)", row)


def load(db, paper_id: int) -> Paper:
    return from_json(db.val("SELECT data FROM school_paper WHERE id=?", (paper_id,)))


def saved(db, words: str = "") -> list:
    rows = db.q("SELECT id, school, class, subject, exam, updated_at FROM school_paper ORDER BY updated_at DESC, id DESC")
    want = words.lower().split()
    return [r for r in rows if all(w in " ".join(str(x) for x in tuple(r)[1:]).lower() for w in want)]


def delete(db, paper_id: int) -> None:
    db.exec("DELETE FROM school_paper WHERE id=?", (paper_id,))


def schools(db) -> list[str]:
    return [r[0] for r in db.q("SELECT DISTINCT school FROM school_paper WHERE school<>'' ORDER BY school")]
