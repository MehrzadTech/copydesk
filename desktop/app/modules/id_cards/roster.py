"""The list of people: reads the school's Excel or CSV file, finds which column is which, and matches photos."""
from __future__ import annotations

import csv
import io
import re
import unicodedata
from dataclasses import dataclass, field
from datetime import date, datetime
from pathlib import Path

from . import guard

PICTURES = {".jpg", ".jpeg", ".png", ".bmp", ".tif", ".tiff", ".webp"}
MAX_PEOPLE = 3000


class ListError(Exception):
    pass


@dataclass(frozen=True)
class Field:
    key: str
    name: str                  # on the screen and in the blank list
    words: tuple[str, ...]     # column headings that mean this, best first


FIELDS = [
    Field("name", "Name", ("name", "student name", "full name", "employee name", "staff name", "member name", "teacher name",
                           "name of student", "student", "نام", "طالب علم کا نام", "نالو")),
    Field("father", "Father's name", ("father name", "fathers name", "father", "s o", "d o", "guardian name", "guardian", "parent name",
                                      "father husband name", "ولدیت", "والد کا نام", "پيءُ جو نالو")),
    Field("number", "Roll / ID number", ("roll no", "roll number", "gr no", "gr number", "reg no", "registration no", "registration number",
                                         "admission no", "employee no", "employee id", "emp id", "emp no", "staff id", "member no",
                                         "membership no", "student id", "card no", "id no", "id number", "id", "roll", "رول نمبر",
                                         "رجسٹریشن نمبر")),
    Field("role", "Class / post", ("class", "designation", "post", "grade", "position", "job title", "class name", "program", "جماعت",
                                   "کلاس", "عہدہ", "ڪلاس", "عهدو")),
    Field("section", "Section / department", ("section", "department", "dept", "branch", "sec", "wing", "سیکشن", "شعبہ", "شعبو")),
    Field("phone", "Phone", ("phone", "mobile", "contact", "phone no", "mobile no", "contact no", "cell no", "phone number",
                             "mobile number", "contact number", "emergency contact", "emergency no", "whatsapp", "فون", "موبائل", "رابطہ نمبر")),
    Field("blood", "Blood group", ("blood group", "blood", "blood type", "bg", "بلڈ گروپ", "خون کا گروپ")),
    Field("dob", "Date of birth", ("date of birth", "dob", "birth date", "d o b", "تاریخ پیدائش", "ڄم جي تاريخ")),
    Field("address", "Address", ("address", "home address", "residential address", "پتہ", "پتو")),
    Field("photo", "Photo file name", ("photo", "picture", "photo name", "photo file name", "photo file", "image", "pic", "photo no",
                                       "picture no", "image name", "تصویر", "تصوير")),
]
BY_KEY = {f.key: f for f in FIELDS}
CNIC_HEADINGS = ("cnic", "nic", "cnic no", "nic no", "cnic number", "b form", "b form no", "bform", "b form number", "father cnic",
                 "father cnic no", "fathers cnic", "شناختی کارڈ نمبر", "شناختی کارڈ", "ب فارم", "identity card no")


@dataclass
class Person:
    values: dict[str, str]
    photo: Path | None = None
    picked: bool = True

    def get(self, key: str) -> str:
        return self.values.get(key, "")


@dataclass
class Sheet:
    """The file as read: headings and rows of text, and which column is which field."""
    headings: list[str]
    rows: list[list[str]]
    columns: dict[str, int] = field(default_factory=dict)   # field key -> column
    cnic_columns: list[int] = field(default_factory=list)


def norm(text: str) -> str:
    t = unicodedata.normalize("NFKC", str(text or "")).lower().replace("'", "").replace("’", "")
    return " ".join(re.sub(r"[^\w]+|_", " ", t).split())


def _text(v) -> str:
    if v is None:
        return ""
    if isinstance(v, bool):
        return "Yes" if v else "No"
    if isinstance(v, (datetime, date)):
        return v.strftime("%d-%m-%Y")
    if isinstance(v, float) and v.is_integer():
        v = int(v)
    return " ".join(str(v).split())


def _read_xlsx(path: Path) -> list[list[str]]:
    from openpyxl import load_workbook  # noqa: PLC0415
    try:
        wb = load_workbook(str(path), read_only=True, data_only=True)
    except Exception as e:  # noqa: BLE001  (openpyxl raises many kinds for damaged or locked files)
        raise ListError("This Excel file can't be opened. If it has a password, remove it and save the file again.") from e
    try:
        best: list[list[str]] = []
        for ws in wb.worksheets:
            if ws.sheet_state != "visible":
                continue
            rows = []
            for r in ws.iter_rows(max_row=MAX_PEOPLE + 60, max_col=60, values_only=True):
                rows.append([_text(v) for v in r])
            if sum(any(r) for r in rows) > sum(any(r) for r in best):
                best = rows
        return best
    finally:
        wb.close()


def _read_csv(path: Path) -> list[list[str]]:
    data = path.read_bytes()
    text = None
    for enc in (("utf-16",) if data[:2] in (b"\xff\xfe", b"\xfe\xff") else ("utf-8-sig", "cp1256" if b"\x81" in data else "cp1252", "latin-1")):
        try:
            text = data.decode(enc)
            break
        except UnicodeDecodeError:
            continue
    try:
        dialect = csv.Sniffer().sniff((text or "")[:4000], ",;\t|")
    except csv.Error:
        dialect = csv.excel
    try:
        return [[_text(v) for v in r] for r in csv.reader(io.StringIO(text or ""), dialect)]
    except csv.Error as e:
        raise ListError("This file can't be read as a list.") from e


def field_of(heading: str) -> str | None:
    h = norm(heading)
    if not h or h in CNIC_HEADINGS:
        return None
    for f in FIELDS:
        if h in (norm(w) for w in (*f.words, f.name)):
            return f.key
    return None


def read(path: Path) -> Sheet:
    ext = path.suffix.lower()
    if ext == ".xls":
        raise ListError("This is an old Excel file (.xls). Open it in Excel and save it as .xlsx, then try again.")
    if ext not in (".xlsx", ".xlsm", ".csv", ".txt"):
        raise ListError("Choose an Excel (.xlsx) or CSV file.")
    try:
        rows = _read_xlsx(path) if ext in (".xlsx", ".xlsm") else _read_csv(path)
    except OSError as e:
        raise ListError("This file can't be opened. Close it in Excel and try again.") from e
    rows = [r for r in rows if any(r)]
    if not rows:
        raise ListError("This list is empty.")
    # the heading row is the one with the most headings we know; school names and titles often stand above it
    score = [len({field_of(c) for c in r} - {None}) for r in rows[:20]]
    at = score.index(max(score))
    if max(score) == 0:
        raise ListError("No headings found. The first row must have headings such as Name, Father's name, Roll no and Class.")
    width = max(len(r) for r in rows)
    pad = [r + [""] * (width - len(r)) for r in rows]
    sheet = Sheet(pad[at], pad[at + 1:])
    if len(sheet.rows) > MAX_PEOPLE:
        raise ListError("This list is too long. Split it into lists of up to 3000 people.")
    if not sheet.rows:
        raise ListError("This list has headings but no people.")
    for i, h in enumerate(sheet.headings):
        numbers = [r[i] for r in sheet.rows if r[i]]
        if norm(h) in CNIC_HEADINGS or (numbers and sum(guard.has_cnic_number(v) for v in numbers) * 2 > len(numbers)):
            sheet.cnic_columns.append(i)
    # best word first, so "Student name" doesn't lose to a later "Name" of the school, and each column is used once
    for f in FIELDS:
        for w in (*f.words, f.name):
            i = next((i for i, h in enumerate(sheet.headings) if norm(h) == norm(w)
                      and i not in sheet.columns.values() and i not in sheet.cnic_columns), None)
            if i is not None:
                sheet.columns[f.key] = i
                break
    return sheet


def _phone(v: str) -> str:
    """Excel drops the first 0 of a mobile number."""
    d = re.sub(r"[\s\-]", "", v)
    return "0" + d if re.fullmatch(r"3\d{9}", d) else v


def people(sheet: Sheet) -> list[Person]:
    out = []
    for r in sheet.rows:
        vals = {}
        for key, i in sheet.columns.items():
            v = r[i] if 0 <= i < len(r) and i not in sheet.cnic_columns else ""
            if v:
                vals[key] = _phone(v) if key == "phone" else v
        if vals.get("name") or vals.get("number"):
            out.append(Person(vals))
    return out


# ---------------------------------------------------------------- photos

def _key(text: str) -> str:
    """Letters and digits only; leading zeros of a plain number don't count (007 = 7)."""
    k = re.sub(r"[\W_]+", "", unicodedata.normalize("NFKC", str(text or "")).lower())
    return (k.lstrip("0") or "0") if k.isdigit() else k


def _order(p: Path):
    return [(0, int(x), "") if x.isdigit() else (1, 0, x) for x in re.split(r"(\d+)", p.stem.lower()) if x]


def photos_in(folder: Path) -> list[Path]:
    """Pictures of the folder and its class folders, in the order a person would count them."""
    found = [p for p in folder.rglob("*") if p.suffix.lower() in PICTURES and p.is_file() and not p.name.startswith(".")]
    return sorted(found, key=lambda p: ([_order(Path(x)) for x in p.relative_to(folder).parts[:-1]], _order(p)))


def match_photos(crowd: list[Person], files: list[Path]) -> int:
    """Gives each person their photo by the photo column, then roll/ID number, then name. A number or name
    that two people or two photos share is left for the operator: a wrong face is worse than none."""
    alone: dict = {}      # photo's name -> photos
    in_class: dict = {}   # (class folder, photo's name) -> photos, for schools that count from 1 in every class
    for p in files:
        alone.setdefault(_key(p.stem), []).append(p)
        in_class.setdefault((_key(p.parent.name), _key(p.stem)), []).append(p)
    used = {p.photo for p in crowd if p.photo}
    done = 0

    def give(value_of, left=alone) -> None:
        nonlocal done
        want: dict = {}
        for person in crowd:
            k = value_of(person)
            if k:
                want.setdefault(k, []).append(person)
        for k, who in want.items():
            have = left.get(k, [])
            if len(who) == 1 and len(have) == 1 and who[0].photo is None and have[0] not in used:
                who[0].photo = have[0]
                used.add(have[0])
                done += 1
    names = {p.name.lower(): p for p in files}
    for person in crowd:   # the exact file name, when the list gives one
        want = Path(person.get("photo").replace("\\", "/")).name.lower()
        same = [p for p in files if p.name.lower() == want] if want in names else []
        if person.photo is None and len(same) == 1 and same[0] not in used:
            person.photo = same[0]
            used.add(same[0])
            done += 1

    def stem(person):
        v = Path(person.get("photo").replace("\\", "/")).name
        return _key(Path(v).stem if Path(v).suffix.lower() in PICTURES else v) if v else ""
    give(stem)
    for key in ("number", "name"):
        for group in (("role", "section"), ("role",), ("section",)):
            give(lambda p, k=key, g=group: (_key("".join(p.get(x) for x in g)), _key(p.get(k)))
                 if p.get(k) and all(p.get(x) for x in g) else None, in_class)
    give(lambda p: _key(p.get("number")) if p.get("number") else "")
    give(lambda p: _key(p.get("name")) if p.get("name") else "")
    give(lambda p: _key(p.get("number") + p.get("name")) if p.get("number") and p.get("name") else "")
    return done


def photos_in_order(crowd: list[Person], files: list[Path]) -> int:
    """First photo to the first person without one, and so on (photos taken in the order of the list)."""
    used = {p.photo for p in crowd if p.photo}
    free = [p for p in files if p not in used]
    n = 0
    for person, pic in zip([p for p in crowd if p.photo is None], free):
        person.photo = pic
        n += 1
    return n


def blank_list(path: Path) -> Path:
    """An Excel file for the school to fill in."""
    from openpyxl import Workbook  # noqa: PLC0415
    from openpyxl.comments import Comment  # noqa: PLC0415
    from openpyxl.styles import Font, PatternFill  # noqa: PLC0415
    wb = Workbook()
    ws = wb.active
    ws.title = "Cards"
    ws.append([f.name for f in FIELDS])
    help_ = {"name": "One person in each row.", "number": "Name each photo with this number, for example 101.jpg.",
             "photo": "Only when the photo's file name isn't the roll number or the person's name."}
    for i, c in enumerate(ws[1]):
        c.font = Font(bold=True, color="FFFFFF")
        c.fill = PatternFill("solid", fgColor="2447A8")
        ws.column_dimensions[c.column_letter].width = 20
        if FIELDS[i].key in help_:
            c.comment = Comment(help_[FIELDS[i].key], "CopyDesk")
    for col in ws.iter_cols(min_col=1, max_col=len(FIELDS), min_row=2, max_row=500):
        for c in col:
            c.number_format = "@"   # text: keeps the 0 of phone numbers and stops 5-6 turning into a date
    ws.freeze_panes = "A2"
    wb.save(str(path))
    return path
