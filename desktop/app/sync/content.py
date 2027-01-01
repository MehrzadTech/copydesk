"""Server content that changes without a new app: the Job Portal (jobs, results, admit cards,
admissions, scholarships, notices) and their forms. Kept in the shop DB so it opens offline."""
from __future__ import annotations

import re
import tempfile
from datetime import datetime
from pathlib import Path

from .. import config
from . import recruitment

K_JOBS = "jobs_cache"     # {"at": iso, "version": str, "jobs": [...]}
KINDS = {"job": "Job", "result": "Result", "admit_card": "Admit card", "admission": "Admission",
         "scholarship": "Scholarship", "notice": "Notice", "form": "Form"}


def cached(db) -> dict:
    return db.get(K_JOBS) or {"at": None, "version": "", "jobs": [], "provinces": []}


def refresh(db, client) -> dict:
    return store_feed(db, client.call("GET", "/v1/jobs"))


def store_feed(db, d):
    out = {"at": datetime.now().isoformat(timespec="seconds"), "version": d.get("version", ""),
           "jobs": d.get("jobs", []), "provinces": d.get("provinces", [])}
    old = cached(db)
    db.set(K_JOBS, out)
    out["new_count"] = len({j["id"] for j in out["jobs"]} - {j["id"] for j in old.get("jobs", [])}) if old.get("at") else 0
    return out


def live(jobs: list[dict]) -> list[dict]:
    """Hide posts whose last date passed since the list was fetched."""
    today = datetime.now().date().isoformat()
    return [j for j in jobs if not j.get("last_date") or j["last_date"] >= today]


def jobs_dir() -> Path:
    p = config.data_dir() / "jobs"
    p.mkdir(parents=True, exist_ok=True)
    return p


def local_file(f: dict) -> Path:
    safe = re.sub(r"[^A-Za-z0-9._ -]", "_", f.get("name") or "form")
    uid = re.sub(r"[^A-Za-z0-9_-]", "-", str(f["id"]))[:64]
    name = Path(safe)
    return jobs_dir() / f"{uid}_{name.stem[:80]}{name.suffix}"


def ready(f):
    path = local_file(f)
    return path.is_file() and path.stat().st_size > 0 and (not f.get("size") or path.stat().st_size == f["size"])


def download(client, f: dict) -> Path:
    """Store only fully downloaded files. Never edit the cached original."""
    import urllib.request
    dest = local_file(f)
    if ready(f):
        return dest
    if f.get("official_pdf"):
        if dest.suffix.lower() != ".pdf":
            raise ValueError("Expected an official PDF.")
        data = recruitment.read(f["url"], recruitment.MAX_PDF)
        if not data.startswith(b"%PDF-") or b"%%EOF" not in data[-4096:]:
            raise ValueError("This site did not return a complete PDF. Use Official page.")
    else:
        req = urllib.request.Request(client.base + f["url"], headers={"User-Agent": f"CopyDesk-Desktop/{config.APP_VERSION}"})
        with urllib.request.urlopen(req, timeout=60) as r:
            data = r.read()
    if not data or (f.get("size") and len(data) != f["size"]):
        raise ValueError("Incomplete file. Please try again.")
    with tempfile.NamedTemporaryFile(dir=dest.parent, delete=False) as temp:
        tmp = Path(temp.name)
        temp.write(data)
    try:
        tmp.replace(dest)
    finally:
        tmp.unlink(missing_ok=True)
    return dest


def share_text(j: dict) -> str:
    lines = [f"{KINDS.get(j.get('kind'), 'Post')}: {j.get('title', '')}"]
    if j.get("department"):
        lines.append(j["department"])
    loc = ", ".join(x for x in (j.get("district"), j.get("province")) if x)
    if loc:
        lines.append(loc)
    if j.get("posts"):
        lines.append(f"Posts: {j['posts']}")
    if j.get("qualification"):
        lines.append(f"Who can apply: {j['qualification']}")
    if j.get("last_date"):
        lines.append(f"Last date: {j['last_date']}")
    if j.get("source") in recruitment.SOURCES:
        lines.append(j.get("how_to_apply", ""))
        lines.append("Official page: " + j["official_url"])
        if j.get("files"):
            lines.append("PDF: " + j["files"][0]["url"])
        return "\n".join(lines)
    lines.append(f"Details and form: https://copydesk.mehrzad.pk/jobs/#{j.get('id', '')}")
    return "\n".join(lines)
