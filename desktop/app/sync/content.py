"""Server content that changes without a new app: the Job Portal (jobs, results, admit cards,
admissions, scholarships, notices) and their forms. Kept in the shop DB so it opens offline."""
from __future__ import annotations

import re
from datetime import datetime
from pathlib import Path

from .. import config

K_JOBS = "jobs_cache"     # {"at": iso, "version": str, "jobs": [...]}
KINDS = {"job": "Job", "result": "Result", "admit_card": "Admit card", "admission": "Admission",
         "scholarship": "Scholarship", "notice": "Notice"}


def cached(db) -> dict:
    return db.get(K_JOBS) or {"at": None, "version": "", "jobs": [], "provinces": []}


def refresh(db, client) -> dict:
    d = client.call("GET", "/v1/jobs")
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
    safe = re.sub(r"[^A-Za-z0-9._ -]", "_", f.get("name") or "form")[:80]
    return jobs_dir() / f"{f['id']}_{safe}"


def download(client, f: dict) -> Path:
    """The form file, from this PC's copy when it has one."""
    import urllib.request  # noqa: PLC0415
    dest = local_file(f)
    if dest.exists() and dest.stat().st_size == f.get("size"):
        return dest
    req = urllib.request.Request(client.base + f["url"], headers={"User-Agent": f"CopyDesk-Desktop/{config.APP_VERSION}"})
    with urllib.request.urlopen(req, timeout=60) as r:
        data = r.read()
    tmp = dest.with_suffix(dest.suffix + ".part")
    tmp.write_bytes(data)
    tmp.replace(dest)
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
    lines.append(f"Details and form: https://copydesk.mehrzad.pk/jobs/#{j.get('id', '')}")
    return "\n".join(lines)
