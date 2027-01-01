"""Word and Excel template library.

Three sources, shown together by folder:
- built in: the starter set that comes with the installer (assets/templates);
- online: templates and public government forms that Mehrzad Technologies adds on the website,
  downloaded when the PC is online and kept for offline use;
- mine: the shop's own copies, edited in Word or Excel and kept on the shop's drive. Updates from the
  website never touch them.

Blanks in a template are written {{Field name}}. CopyDesk shows one box per blank; blanks left empty
print as a line to write on. The certificate header (shop or institution name, a second line such as
the city, and optional left and right pictures) can go on top of any Word template.
"""
from __future__ import annotations

import json
import re
import shutil
import uuid
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

from .. import config
from ..storage import shopfiles

BLANK = re.compile(r"\{\{([^{}]{1,80})\}\}")
K_CLOUD = "templates_cloud_index"
K_STAMP_TOP = "stamp_top_mm"
DEFAULT_STAMP_TOP = 100
EMPTY_LINE = "________________"


@dataclass
class Template:
    id: str
    folder: str
    title: str
    kind: str
    path: Path
    source: str               # builtin | online | mine
    description: str = ""
    layout: str = "a4"
    tags: str = ""
    version: int = 1
    source_name: str = ""     # for government forms: the office that publishes it
    source_url: str = ""
    checked_on: str = ""
    extra: dict = field(default_factory=dict)


def builtin_dir() -> Path:
    return config.assets_dir() / "templates"


def cloud_dir() -> Path:
    p = config.data_dir() / "templates_online"
    p.mkdir(parents=True, exist_ok=True)
    return p


def _from(d: dict, base: Path, source: str) -> Template | None:
    p = base / d.get("file", "")
    if not p.exists():
        return None
    return Template(d["id"], d.get("folder", "Other"), d.get("title", p.stem), d.get("kind", p.suffix[1:]), p, source,
                    d.get("description", ""), d.get("layout", "a4"), d.get("tags", ""), int(d.get("version", 1)),
                    d.get("source_name", ""), d.get("source_url", ""), d.get("checked_on", ""))


def _index(path: Path) -> list[dict]:
    try:
        return json.loads(path.read_text(encoding="utf-8")).get("templates", [])
    except (OSError, ValueError):
        return []


def catalog(db) -> list[Template]:
    out: dict[str, Template] = {}
    for d in _index(builtin_dir() / "index.json"):
        t = _from(d, builtin_dir(), "builtin")
        if t:
            out[t.id] = t
    for d in (db.get(K_CLOUD) or {}).get("templates", []):
        t = _from(d, cloud_dir(), "online")
        if not t:
            continue
        key = t.id[4:] if t.id.startswith("tpl_") else t.id   # the website copy of a built-in template replaces it
        if key not in out or t.version >= out[key].version:
            out[key] = t
    mine = shopfiles.my_templates_dir(db)
    for d in _index(mine / "index.json"):
        t = _from(d, mine, "mine")
        if t:
            out["mine:" + t.id] = t
    return sorted(out.values(), key=lambda t: (t.source != "mine", t.folder, t.title))


def folders(items: list[Template]) -> list[str]:
    seen = []
    for t in items:
        f = "My templates" if t.source == "mine" else t.folder
        if f not in seen:
            seen.append(f)
    return seen


# ---------------------------------------------------------------- blanks

def _docx_texts(doc):
    for p in doc.paragraphs:
        yield p
    for t in doc.tables:
        for row in t.rows:
            for c in row.cells:
                yield from c.paragraphs
                for t2 in c.tables:
                    for r2 in t2.rows:
                        for c2 in r2.cells:
                            yield from c2.paragraphs
    for s in doc.sections:
        for part in (s.header, s.footer):
            yield from part.paragraphs


def fields(t: Template) -> list[str]:
    names: list[str] = []
    if t.kind == "docx":
        from docx import Document  # noqa: PLC0415
        for p in _docx_texts(Document(str(t.path))):
            school = t.folder == "CVs" and "{{Last class passed}}" in p.text
            for m in BLANK.finditer(p.text):
                n = m.group(1).strip() + (" 1" if school else "")
                if not n.startswith("CD_") and n not in names:
                    names.append(n)
    elif t.kind == "xlsx":
        from openpyxl import load_workbook  # noqa: PLC0415
        wb = load_workbook(str(t.path))
        for ws in wb.worksheets:
            for row in ws.iter_rows():
                for c in row:
                    if isinstance(c.value, str):
                        for m in BLANK.finditer(c.value):
                            n = m.group(1).strip()
                            if n not in names:
                                names.append(n)
    return names


# Numbered fields that belong to the same CV entry must move together.
_CV_SECTIONS = {
    "Qualification": ("Degree / certificate", "Board / university", "Degree", "Institute",
                      "Year", "Marks / grade", "Marks / CGPA", "Marks", "Last class passed", "School"),
    "Experience": ("Post", "Job title", "Designation", "Work", "Organisation", "Company", "Place",
                   "Hospital", "School or college", "From", "To", "Years", "Duties", "Classes", "Subjects",
                   "Department", "Project", "Achievement", "Internship or project"),
    "Skill": ("Skill", "Clinical skill", "Software or tool"),
}


def cv_groups(names):
    return {title: fields for title, keys in _CV_SECTIONS.items()
            if (fields := [key for key in keys if key + " 1" in names])}


def _expand_cv(doc, values):
    """Repeat the original Word row, bullet block or sidebar runs before substitution."""
    from copy import deepcopy
    from docx.oxml.ns import qn

    # The simple CV originally used unnumbered school fields.
    for p in doc.paragraphs:
        if "{{Last class passed}}" in p.text:
            for run in p.runs:
                run.text = BLANK.sub(lambda m: "{{" + m[1] + " 1}}", run.text)

    def repeat(nodes, keys):
        numbers = [int(num) for name in values for base, _, num in [name.rpartition(" ")]
                   if base in keys and num.isdecimal()]
        if not numbers:
            return
        first = [node for node in nodes if any("{{" + k + " 1}}" in (node.text or "") for k in keys)]
        if not first:
            return
        anchor = nodes[0]
        for i in range(1, max(numbers) + 1):
            for original in first:
                clone = deepcopy(original)
                for text in clone.iter(qn("w:t")):
                    if text.text:
                        text.text = BLANK.sub(lambda m: "{{" + m[1][:-1] + str(i) + "}}"
                                              if m[1].endswith(" 1") else m[0], text.text)
                anchor.addprevious(clone)
        for node in nodes:
            node.getparent().remove(node)

    for table in doc.tables:
        rows = table.rows
        if len(rows) < 2:
            continue
        keys = [c.text for c in rows[0].cells]
        if keys[0] not in ("Degree", "Degree / certificate", "Post"):
            continue
        if not all(c.text == "{{" + k + " 1}}" for c, k in zip(rows[1].cells, keys)):
            continue
        # Shipped grids contain empty writing lines after the first entry.
        if any(c.text.strip() for row in rows[2:] for c in row.cells):
            continue
        count = max((int(n) for name in values for k, _, n in [name.rpartition(" ")]
                     if k in keys and n.isdecimal()), default=0)
        if count:
            for row in rows[2:]:
                table._tbl.remove(row._tr)
            for i in range(2, count + 1):
                clone = deepcopy(rows[1]._tr)
                for text in clone.iter(qn("w:t")):
                    if text.text:
                        text.text = text.text.replace(" 1}}", f" {i}}}}}")
                table._tbl.append(clone)

    # Single-column CVs use paragraphs. Sidebar CVs use several runs in one paragraph.
    blocks = [doc.paragraphs]
    for table in doc.tables:
        if len(table.rows) == 1:
            for cell in table.rows[0].cells:
                blocks.extend(p.runs for p in cell.paragraphs)
    for block in blocks:
        for keys in _CV_SECTIONS.values():
            matches = [item for item in block if any(m[1].rpartition(" ")[0] in keys
                       and m[1].rpartition(" ")[2].isdigit() for m in BLANK.finditer(item.text))]
            if matches:
                repeat([item._element for item in matches], keys)


def _sub(text: str, values: dict, blank: str) -> str:
    return BLANK.sub(lambda m: (values.get(m.group(1).strip()) or "").strip() or blank, text)


def _fill_paragraph(p, values: dict, blank: str) -> None:
    if "{{" not in p.text:
        return
    for r in p.runs:
        if "{{" in r.text and "}}" in r.text:
            r.text = _sub(r.text, values, blank)
    if BLANK.search(p.text):  # a blank split over several runs: rebuild the paragraph in its first run
        full = _sub(p.text, values, blank)
        for i, r in enumerate(p.runs):
            r.text = full if i == 0 else ""


@dataclass
class FillOptions:
    header_title: str = ""
    header_line: str = ""
    left_photo: str = ""
    right_photo: str = ""
    stamp_top_mm: float = DEFAULT_STAMP_TOP
    leave_blank_lines: bool = True


def _header_table(doc, opts: FillOptions):
    from docx.enum.text import WD_ALIGN_PARAGRAPH  # noqa: PLC0415
    from docx.shared import Mm, Pt  # noqa: PLC0415
    sec = doc.sections[0]
    width = sec.page_width - sec.left_margin - sec.right_margin
    t = doc.add_table(rows=1, cols=3)
    t.autofit = False
    side = Mm(30)
    cells = t.rows[0].cells
    for c, w in zip(cells, (side, width - 2 * side, side)):
        c.width = w
    for c, pic in ((cells[0], opts.left_photo), (cells[2], opts.right_photo)):
        if pic and Path(pic).exists():
            c.paragraphs[0].add_run().add_picture(str(pic), height=Mm(26))
            c.paragraphs[0].alignment = WD_ALIGN_PARAGRAPH.CENTER
    mid = cells[1].paragraphs[0]
    mid.alignment = WD_ALIGN_PARAGRAPH.CENTER
    if opts.header_title:
        r = mid.add_run(opts.header_title)
        r.bold, r.font.size = True, Pt(17)
    if opts.header_line:
        r = mid.add_run("\n" + opts.header_line)
        r.font.size = Pt(10.5)
    body = doc.element.body
    body.remove(t._tbl)
    first = body[0]
    # keep the stamp paper space first, then the header
    if doc.paragraphs and "CD_STAMP_SPACE" in doc.paragraphs[0].text:
        first.addnext(t._tbl)
    else:
        body.insert(0, t._tbl)


def fill(t: Template, values: dict, out: Path, opts: FillOptions | None = None) -> Path:
    opts = opts or FillOptions()
    blank = EMPTY_LINE if opts.leave_blank_lines else ""
    out.parent.mkdir(parents=True, exist_ok=True)
    if t.kind == "docx":
        from docx import Document  # noqa: PLC0415
        from docx.shared import Mm, Pt  # noqa: PLC0415
        doc = Document(str(t.path))
        if t.folder == "CVs":
            _expand_cv(doc, values)
        if opts.header_title or opts.header_line or opts.left_photo or opts.right_photo:
            _header_table(doc, opts)
        for p in _docx_texts(doc):
            if "CD_STAMP_SPACE" in p.text:
                for r in p.runs:
                    r.text = ""
                top = doc.sections[0].top_margin.mm if doc.sections[0].top_margin else 25
                p.paragraph_format.space_before = Mm(max(0.0, float(opts.stamp_top_mm) - top))
                p.paragraph_format.line_spacing = Pt(1)
                continue
            _fill_paragraph(p, values, blank)
        doc.save(str(out))
    elif t.kind == "xlsx":
        from openpyxl import load_workbook  # noqa: PLC0415
        wb = load_workbook(str(t.path))
        for ws in wb.worksheets:
            for row in ws.iter_rows():
                for c in row:
                    if isinstance(c.value, str) and "{{" in c.value:
                        v = _sub(c.value, values, "" if c.value.startswith("=") else blank)
                        c.value = v
            if opts.header_title:
                ws.oddHeader.center.text = opts.header_title + (("\n" + opts.header_line) if opts.header_line else "")
            if opts.left_photo and Path(opts.left_photo).exists():
                try:
                    from openpyxl.drawing.image import Image as XLImage  # noqa: PLC0415
                    img = XLImage(opts.left_photo)
                    img.height, img.width = 60, int(60 * img.width / max(1, img.height))
                    ws.add_image(img, "H1")
                except Exception:  # noqa: BLE001
                    pass
        wb.save(str(out))
    else:
        shutil.copyfile(t.path, out)
    return out


# ---------------------------------------------------------------- the shop's own templates

def make_mine(db, t: Template, title: str) -> Template:
    """Copies a template into the shop's own folder; the copy is then edited in Word / Excel or here."""
    mine = shopfiles.my_templates_dir(db)
    idx = _index(mine / "index.json")
    tid = "my-" + uuid.uuid4().hex[:8]
    name = re.sub(r"[^\w\- ]+", "", title).strip()[:60] or tid
    dest = mine / f"{name} ({tid}).{t.kind}"
    shutil.copyfile(t.path, dest)
    idx.append({"id": tid, "folder": t.folder, "title": title.strip() or t.title, "kind": t.kind, "file": dest.name,
                "description": f"Shop's own copy of {t.title}", "layout": t.layout, "made": datetime.now().isoformat(timespec="seconds")})
    (mine / "index.json").write_text(json.dumps({"templates": idx}, ensure_ascii=False, indent=1), encoding="utf-8")
    return _from(idx[-1], mine, "mine")


def save_mine_from_file(db, src: Path, title: str, folder: str = "My templates") -> Template:
    mine = shopfiles.my_templates_dir(db)
    idx = _index(mine / "index.json")
    tid = "my-" + uuid.uuid4().hex[:8]
    kind = src.suffix.lower().lstrip(".")
    dest = mine / f"{re.sub(r'[^\\w\\- ]+', '', title).strip()[:60] or tid} ({tid}).{kind}"
    shutil.copyfile(src, dest)
    idx.append({"id": tid, "folder": folder, "title": title, "kind": kind, "file": dest.name, "description": "Shop's own template",
                "layout": "a4", "made": datetime.now().isoformat(timespec="seconds")})
    (mine / "index.json").write_text(json.dumps({"templates": idx}, ensure_ascii=False, indent=1), encoding="utf-8")
    return _from(idx[-1], mine, "mine")


def delete_mine(db, t: Template) -> None:
    mine = shopfiles.my_templates_dir(db)
    idx = [d for d in _index(mine / "index.json") if d.get("id") != t.id]
    (mine / "index.json").write_text(json.dumps({"templates": idx}, ensure_ascii=False, indent=1), encoding="utf-8")
    t.path.unlink(missing_ok=True)


# ---------------------------------------------------------------- online library

def refresh(db, client) -> dict:
    """Downloads new and changed online templates and forms; keeps the old copy if a download fails."""
    got = client.call("GET", "/v1/templates")
    keep = []
    new = 0
    base = cloud_dir()
    old = {d["id"]: d for d in (db.get(K_CLOUD) or {}).get("templates", [])}
    for d in got.get("templates", []):
        if d.get("kind") not in ("docx", "xlsx", "pdf"):
            continue
        folder = re.sub(r"[^\w\- ()]+", "_", d.get("folder", "Online"))[:60]
        d["file"] = f"{folder}/{d['id']}.{d['kind']}"
        dest = base / d["file"]
        o = old.get(d["id"])
        if not dest.exists() or not o or o.get("updated_at") != d.get("updated_at"):
            try:
                _download(config.cloud_url().rstrip("/") + d["url"], dest)
                new += 1
            except OSError:
                if not dest.exists():
                    continue
        keep.append(d)
    db.set(K_CLOUD, {"templates": keep, "at": datetime.now().isoformat(timespec="seconds")})
    return {"count": len(keep), "new": new}


def _download(url: str, dest: Path) -> None:
    import urllib.request  # noqa: PLC0415
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_suffix(dest.suffix + ".part")
    req = urllib.request.Request(url, headers={"User-Agent": f"CopyDesk-Desktop/{config.APP_VERSION}"})
    with urllib.request.urlopen(req, timeout=60) as r, open(tmp, "wb") as f:
        shutil.copyfileobj(r, f)
    tmp.replace(dest)
