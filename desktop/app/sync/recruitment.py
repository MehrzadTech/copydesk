"""Public listings only. Never send shop credentials or customer details to a commission."""
from __future__ import annotations

import hashlib
import re
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime
from html import unescape
from pathlib import PurePosixPath
from urllib.parse import unquote, urljoin, urlsplit

from .. import config

SOURCES = {
    "SPSC": "https://spsc.gov.pk/advertisement.php",
    "SPSC forms": "https://spsc.gov.pk/FormsNotifications.php",
    "PPSC": "https://www.ppsc.gop.pk/Jobs.aspx",
}
CACHE = "recruitment_sources_v1"
MAX_PDF = 25 * 1024 * 1024


def _allowed(url):
    u = urlsplit(url)
    return u.scheme == "https" and u.netloc.lower() in {"spsc.gov.pk", "www.ppsc.gop.pk"}


class _Redirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if not _allowed(newurl) or urlsplit(newurl).hostname != urlsplit(req.full_url).hostname:
            raise ValueError("Unexpected redirect from recruitment website")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def read(url, limit=2_000_000):
    if not _allowed(url):
        raise ValueError("Not an official recruitment URL")
    req = urllib.request.Request(url, headers={"User-Agent": f"CopyDesk-Desktop/{config.APP_VERSION}"})
    with urllib.request.build_opener(_Redirect()).open(req, timeout=15) as response:
        data = response.read(limit + 1)
    if len(data) > limit:
        raise ValueError("Download too large. Use Official page.")
    return data


def _text(markup):
    return " ".join(unescape(re.sub(r"<[^>]+>", " ", markup)).split())


def _file(source, href, label):
    base = SOURCES[source]
    url = urljoin(base, unescape(href).strip().replace(" ", "%20"))
    u = urlsplit(url)
    if not _allowed(url) or u.hostname != urlsplit(base).hostname or not u.path.lower().endswith(".pdf"):
        return None
    key = hashlib.sha256(url.encode()).hexdigest()[:20]
    return {"id": "official" + key, "name": unquote(PurePosixPath(u.path).name),
            "url": url, "label": label, "official_pdf": True}


def _spsc(page, source):
    forms = source == "SPSC forms"
    blocks = re.split(r"""<div\s+class=["']event-block\b""", page, flags=re.I)[1:]
    for block in blocks:
        match = re.search(r"""<h3[^>]*>\s*<a\b[^>]*?href=["']([^"']+)["'][^>]*>(.*?)</a>""", block, re.I | re.S)
        if not match:
            continue
        href, title = match[1], _text(match[2])
        category = re.search(r"""class=["']cat-info["'][^>]*>(.*?)</div>""", block, re.I | re.S)
        category = _text(category[1]) if category else ""
        if forms and not re.search(r"\bforms?\b|proforma|profarma", category + " " + title + " " + href, re.I):
            continue
        file = _file(source, href, "Form" if forms else "Advert")
        if not file:
            continue
        end = None
        if forms:
            title = f"{category} · {title}" if category else title
        else:
            if not re.search(r"advertisement", title, re.I):
                continue
            m = re.search(r"(\d{1,2})[./-](\d{1,2})[./-](\d{4}|\d{2})\b", title)
            if not m:
                continue
            try:
                end = date(2000 + int(m[3]) if len(m[3]) == 2 else int(m[3]), int(m[2]), int(m[1])).isoformat()
            except ValueError:
                continue
        yield dict(id=file["id"], kind="form" if forms else "job", title=title,
                   province="Sindh", source=source, department="Sindh Public Service Commission",
                   official_url=SOURCES[source], last_date=end, files=[file],
                   how_to_apply="Reference form only. Check the exam and version before use." if forms
                   else "Read the advert and apply through SPSC. This listing covers the whole advert.")


def _ppsc(page):
    ads = {}
    for href, label in re.findall(r"""<a\b[^>]*?href=["']([^"']+)["'][^>]*>(.*?)</a>""", page, re.I | re.S):
        if "adds/" in href.lower():
            file = _file("PPSC", href, "Advert")
            if file:
                ads[_text(label)] = file
    table = re.search(r"""<table\b[^>]*id=["'][^"']*tbl_Jobs["'][^>]*>(.*?)</table>""", page, re.I | re.S)
    if not table:
        if re.search(r"no (?:current |active )?(?:jobs|posts|vacancies|advertisement)", _text(page), re.I):
            return
        raise ValueError("PPSC table not found")
    rows = re.findall(r"<tr\b[^>]*>(.*?)</tr>", table[1], re.I | re.S)
    found = 0
    for row in rows:
        cells = [_text(td) for td in re.findall(r"<td\b[^>]*>(.*?)</td>", row, re.I | re.S)]
        if len(cells) != 8 or not cells[0].isdigit():
            continue
        _, ad, case, title, fee, dept, _, closing = cells
        end = datetime.strptime(closing.replace("/", "-"), "%d-%m-%Y").date().isoformat()
        found += 1
        yield dict(id=f"ppsc-{ad}-{case}", kind="job", title=title, department=dept,
                   source="PPSC", province="Punjab", last_date=end, fee=fee, test_body="PPSC",
                   official_url=SOURCES["PPSC"], files=[ads[ad]] if ad in ads else [],
                   how_to_apply=f"Advertisement {ad} · Case {case}. Select this post on the official PPSC page.")
    if not found and re.search(r"<td\b[^>]*>\s*\d+\s*</td>", table[1], re.I):
        raise ValueError("Unknown PPSC table format")


def parse(source, page):
    page = re.sub(r"<!--.*?-->", "", page, flags=re.S)
    jobs = list(_ppsc(page) if source == "PPSC" else _spsc(page, source))
    if not jobs and source != "PPSC":
        raise ValueError("Listing unavailable")
    return list({j["id"]: j for j in jobs}.values())


def fetch(previous, reader=read):
    """Independent snapshots so a failure at one site never erases another."""
    result = dict(previous)
    failed = []
    now = datetime.now().isoformat(timespec="seconds")
    with ThreadPoolExecutor(max_workers=3) as pool:
        tasks = {name: pool.submit(reader, url) for name, url in SOURCES.items()}
        for name, task in tasks.items():
            try:
                jobs = parse(name, task.result().decode("utf-8", "replace"))
            except Exception:
                failed.append(name)
                continue
            prior = previous.get(name, {})
            old = {j["id"] for j in prior.get("jobs", [])}
            for j in jobs:
                j["is_new"] = bool(prior) and j["id"] not in old
            result[name] = {"at": now, "jobs": jobs}
    return result, failed

