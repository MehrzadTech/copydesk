"""Document checklists for job adverts, and the official links hub.

A list starts from the body that takes the applications (FPSC, NTS...; table `checklist` in catalog.db).
What the shop changes for one advert, and adverts the shop adds itself, are kept in shop.db
(`job_checklist`). Ticks belong to a token, so every customer starts with an empty list.
"""
from __future__ import annotations

import html
import json
import re
from dataclasses import dataclass, field

from .. import i18n
from ..storage.db import now_iso
from ..storage.hub_seed import APPLY, INTERVIEW, TEST
from ..storage.hub_seed import item as hub_item  # noqa: F401  (a new row in the editor)
from ..sync import content as CT

WHEN = [APPLY, TEST, INTERVIEW]
FEES = {"psid": "Online with a PSID", "challan": "Bank challan", "wallet": "Easypaisa or JazzCash", "free": "No fee",
        "ask": "See the advert"}
CHARGES = {"free": "Free service", "fee": "Official fee only", "": "Free to open"}
TOOL_NAMES = {"id_copy": "ID copy", "passport": "Passport photo", "portal": "Portal presets", "scan_pdf": "Scan to PDF",
              "templates": "Word & Excel templates"}
OTHER, STUDY = "Any other job", "Board / university"
AD_KINDS = ("job", "admission", "scholarship")
FREE_WARNING = ("Opening this website is free. Pay an official fee only in the way the website says. "
                "Never pay an agent for a promise, and never share your PIN or OTP.")
FREE_SERVICE = "This service is free. Never pay anyone for it, and never share your PIN or OTP."
SHOP_WORK = "The shop charges only for its own work, such as typing, photos and printing."


@dataclass
class Checklist:
    key: str                       # "ad:<id>" from the Govt jobs list, "own:<n>" added by the shop
    title: str
    body: str = OTHER              # name of the list it started from
    department: str = ""
    last_date: str = ""
    fee_type: str = "ask"
    fee_note: str = ""
    portal: str = ""               # portal presets with the photo and file sizes
    items: list[dict] = field(default_factory=list)
    source_url: str = ""           # where the body publishes its rules
    verified_on: str = ""
    ad_url: str = ""
    edited: bool = False           # the shop changed the items


def adverts(db) -> list[dict]:
    """Open jobs, admissions and scholarships kept on this PC: from CopyDesk, and read from the commissions' own pages."""
    jobs = list(CT.cached(db)["jobs"])
    for snapshot in (db.get("recruitment_sources_v1") or {}).values():
        jobs += snapshot.get("jobs", [])
    return [j for j in CT.live(jobs) if j.get("kind") in AD_KINDS]


def bodies(catalog) -> list[str]:
    return [r["exam_or_portal"] for r in catalog.q("SELECT exam_or_portal FROM checklist ORDER BY id")]


def _base(catalog, name: str) -> dict:
    r = catalog.one("SELECT * FROM checklist WHERE exam_or_portal=?", (name,)) \
        or catalog.one("SELECT * FROM checklist WHERE exam_or_portal=?", (OTHER,))
    if r is None:
        return {"name": OTHER, "match": [], "portal": "", "fee": "ask", "items": [], "source_url": "", "verified_on": ""}
    return {**json.loads(r["items_json"]), "name": r["exam_or_portal"], "source_url": r["source_url"], "verified_on": r["verified_on"]}


def find_body(catalog, ad: dict) -> str:
    """The body whose name stands in the advert: who takes the test first, then title and department."""
    rows = [(r["exam_or_portal"], json.loads(r["items_json"])["match"]) for r in catalog.q("SELECT * FROM checklist ORDER BY id")]
    for text in (ad.get("test_body"), ad.get("title"), ad.get("department")):
        for name, words in rows:
            if any(re.search(rf"\b{re.escape(w)}\b", text or "", re.I) for w in words):
                return name
    return STUDY if ad.get("kind") in ("admission", "scholarship") else OTHER


def start(catalog, key: str, title: str, body: str, **more) -> Checklist:
    b = _base(catalog, body)
    return Checklist(key, title, b["name"], fee_type=b["fee"], portal=b["portal"], items=b["items"],
                     source_url=b["source_url"], verified_on=b["verified_on"], **more)


def usual(catalog) -> list[Checklist]:
    """The usual list of each body, for a customer who asks before there is an advert."""
    return [start(catalog, f"body:{b}", i18n.tr(b), b) for b in bodies(catalog)]


def for_ad(db, catalog, ad: dict) -> Checklist:
    c = start(catalog, f"ad:{ad['id']}", ad.get("title", ""), find_body(catalog, ad), department=ad.get("department") or "",
               last_date=ad.get("last_date") or "", fee_note=ad.get("fee") or "", ad_url=ad.get("official_url") or "")
    r = db.one("SELECT * FROM job_checklist WHERE key=?", (c.key,))
    return _saved(catalog, r, c) if r else c


def _saved(catalog, r, live: Checklist | None = None) -> Checklist:
    c = start(catalog, r["key"], r["title"], r["body"], department=r["department"], last_date=r["last_date"], ad_url=r["ad_url"])
    if live:   # the advert's own facts follow the server, for example a longer last date
        c.title, c.department, c.last_date, c.ad_url = live.title, live.department, live.last_date, live.ad_url
    c.fee_type, c.fee_note, c.items, c.edited = r["fee_type"], r["fee_note"], json.loads(r["items_json"]), True
    return c


def own(db, catalog) -> list[Checklist]:
    return [_saved(catalog, r) for r in db.q("SELECT * FROM job_checklist WHERE key LIKE 'own:%' ORDER BY updated_at DESC, key DESC")]


def new_own(db, catalog, title: str = "", body: str = OTHER) -> Checklist:
    n = db.val("SELECT MAX(CAST(substr(key, 5) AS INTEGER)) FROM job_checklist WHERE key LIKE 'own:%'", (), 0)
    return start(catalog, f"own:{n + 1}", title, body)


def save(db, c: Checklist) -> None:
    items = [{**i, "name": i["name"].strip()} for i in c.items if i["name"].strip()]
    if not c.title.strip():
        raise ValueError("Type the name of the post.")
    if not items:
        raise ValueError("The list needs at least one document.")
    if len({i["name"] for i in items}) < len(items):
        raise ValueError("The same document is in the list twice.")
    db.exec("INSERT INTO job_checklist(key,title,body,department,last_date,fee_type,fee_note,ad_url,items_json,updated_at) "
            "VALUES(?,?,?,?,?,?,?,?,?,?) ON CONFLICT(key) DO UPDATE SET title=excluded.title, body=excluded.body, "
            "department=excluded.department, last_date=excluded.last_date, fee_type=excluded.fee_type, fee_note=excluded.fee_note, "
            "ad_url=excluded.ad_url, items_json=excluded.items_json, updated_at=excluded.updated_at",
            (c.key, c.title.strip(), c.body, c.department.strip(), c.last_date, c.fee_type, c.fee_note.strip(), c.ad_url,
             json.dumps(items, ensure_ascii=False), now_iso()))
    c.items, c.edited = items, True


def remove(db, key: str) -> None:
    """Deletes the shop's own list, or takes an advert back to the built-in one."""
    db.exec("DELETE FROM job_checklist WHERE key=?", (key,))
    if key.startswith("own:"):
        db.exec("DELETE FROM job_checklist_tick WHERE key=?", (key,))


# ---- ticks, per token
def ticks(db, job_id: int, key: str) -> set[str]:
    return {r["item"] for r in db.q("SELECT item FROM job_checklist_tick WHERE job_id=? AND key=?", (job_id, key))}


def tick(db, job_id: int, key: str, item: str, on: bool) -> None:
    if on:
        db.exec("INSERT OR IGNORE INTO job_checklist_tick(job_id,key,item) VALUES(?,?,?)", (job_id, key, item))
    else:
        db.exec("DELETE FROM job_checklist_tick WHERE job_id=? AND key=? AND item=?", (job_id, key, item))


# ---- sizes from the portal presets
def sizes(catalog, portal: str) -> list[dict]:
    return [dict(r) for r in catalog.q("SELECT * FROM portal_preset WHERE portal=? ORDER BY id", (portal,))] if portal else []


def size_text(p: dict) -> str:
    px = f"{p['width_px']} × {p['height_px']} px, " if p["width_px"] else ""
    return f"{px}{p['min_kb']}–{p['max_kb']} KB, {p['format'].upper()}"


# ---- what the customer gets
def _name(i: dict, tr) -> str:
    return tr(i["name"]) + (f" × {i['copies']}" if i["copies"] > 1 else "") + (f" ({tr('attested')})" if i["attested"] else "")


def share_text(c: Checklist, lang: str, done: set[str] = frozenset(), shop: str = "") -> str:
    tr = lambda s: i18n.tr(s, lang)  # noqa: E731
    out = [f"*{c.title}*"]
    if c.last_date:
        out.append(f"{tr('Last date')}: {c.last_date}")
    out.append(f"{tr('Fee')}: {tr(FEES[c.fee_type])}" + (f" ({c.fee_note})" if c.fee_note else ""))
    for w in WHEN:
        rows = [i for i in c.items if i["when"] == w]
        if rows:
            out += ["", f"{tr(w)}:"] + [("✅ " if i["name"] in done else "▫️ ") + _name(i, tr) for i in rows]
    if c.ad_url:
        out += ["", c.ad_url]
    return "\n".join(out + ["", tr("Check this list with the official advert before you apply."), shop]).strip()


def slip_html(c: Checklist, lang: str, font: str, done: set[str] = frozenset(), shop: str = "", token: int = 0) -> str:
    tr = lambda s: html.escape(i18n.tr(s, lang))  # noqa: E731
    e = html.escape
    rtl = lang in i18n.RTL
    side = "right" if rtl else "left"

    def row(cells, tag="td"):   # Qt does not mirror tables, so the columns are turned round here
        cells = cells[::-1] if rtl else cells
        return "<tr>" + "".join(f"<{tag} align='{a}'>{t}</{tag}>" for t, a in cells) + "</tr>"

    rows = [row([("✓", "center"), (tr("Document"), side), (tr("Copies"), "center"), (tr("Attested"), "center"), (tr("When"), side)], "th")]
    for i in c.items:
        rows.append(row([("✓" if i["name"] in done else "☐", "center"), (tr(i["name"]), side), (str(i["copies"]), "center"),
                         (tr("Yes") if i["attested"] else "–", "center"), (tr(i["when"]), side)]))
    facts = [(tr("Department"), e(c.department)), (tr("Last date"), e(c.last_date)),
             (tr("Fee"), tr(FEES[c.fee_type]) + (f" ({e(c.fee_note)})" if c.fee_note else "")), (tr("Token"), str(token) if token else "")]
    facts = "".join(f"<p dir='{'rtl' if rtl else 'ltr'}' align='{side}' style='margin:2px 0'><b>{k}:</b> {v}</p>" for k, v in facts if v)
    d = "rtl" if rtl else "ltr"
    return (f"<html><body dir='{d}' style=\"font-family:'{font}'; font-size:12pt\"><p align='center' style='color:#555'>{e(shop)}</p>"
            f"<h2 align='center'>{e(c.title)}</h2>{facts}<br/>"
            f"<table width='100%' border='1' cellspacing='0' cellpadding='7' style='border-collapse:collapse'>{''.join(rows)}</table>"
            f"<p dir='{d}' align='{side}'>{tr('Bring the original documents too.')} "
            f"{tr('Check this list with the official advert before you apply.')}</p></body></html>")


# ---- official links
def links(catalog, text: str = "", category: str = "") -> list[dict]:
    rows = [dict(r) for r in catalog.q("SELECT * FROM official_link ORDER BY id")]
    q = text.strip().lower()
    return [r for r in rows if (not category or r["category"] == category)
            and (not q or q in f"{r['label']} {i18n.tr(r['label'])} {r['url']} {r['free_service_note']}".lower())]


def categories(catalog) -> list[str]:
    return list(dict.fromkeys(r["category"] for r in catalog.q("SELECT category FROM official_link ORDER BY id") if r["category"]))


def warning(link: dict) -> str:
    return FREE_SERVICE if link["charge"] == "free" else FREE_WARNING


def link_text(link: dict, lang: str) -> str:
    tr = lambda s: i18n.tr(s, lang)  # noqa: E731
    return "\n".join(x for x in (f"*{tr(link['label'])}*", link["url"], "", "⚠️ " + tr(warning(link)), tr(link["free_service_note"])) if x or x == "").strip()


def notice_html(link: dict, lang: str, font: str, qr: str, shop: str = "", scale: float = 1) -> str:
    """A page for the counter: the address, its QR and the warning, in the customer's language and English."""
    langs = [lang] if lang == "en" else [lang, "en"]
    out = [f"<html><body style=\"font-family:'{font}'\"><p align='center' style='font-size:13pt; color:#555'>{html.escape(shop)}</p>"]
    for n, la in enumerate(langs):
        d = "rtl" if la in i18n.RTL else "ltr"
        size = round((21 if n == 0 else 14) * scale)
        tr = lambda s, la=la: html.escape(i18n.tr(s, la))  # noqa: E731
        out.append(f"<p dir='{d}' align='center' style='font-size:{size + 4}pt; font-weight:bold'>{tr(link['label'])}</p>")
        if n == 0:
            out.append(f"<p align='center'><img src='{qr}' width='{round(280 * scale)}' height='{round(280 * scale)}'/></p>"
                       f"<p align='center' style='font-size:20pt; font-weight:bold'>{html.escape(link['url'])}</p>")
        for t in (warning(link), link["free_service_note"], SHOP_WORK):
            if t:
                out.append(f"<p dir='{d}' align='center' style='font-size:{size - 4}pt'>{tr(t)}</p>")
    return "".join(out) + "</body></html>"
