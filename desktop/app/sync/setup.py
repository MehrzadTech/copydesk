"""One shop setup for all of a shop's PCs: rate list, document presets, certificate header, shop name.

Each item has a revision number on the server. This PC remembers, per item, the revision it last saw and
a fingerprint of its own copy at that moment.
- If this PC changed an item and nobody else did, its copy goes up and becomes the shop's copy.
- If another PC changed it first (even while this one was offline), the newer copy from the server wins
  here too, and the screen says so, so nothing is silently half-merged.
- A new PC joining the shop takes the shop's setup on its first sync.
Staff PINs, customers and the ledger are not part of the shared setup.
"""
from __future__ import annotations

import base64
import hashlib
import json
from pathlib import Path

from ..modules import doc_presets as DP

K_STATE = "setup_sync_state"   # {"rev": n, "items": {key: {"rev": n, "hash": "..."}}}
KEYS = ("rate_list", "paper_types", "doc_presets", "cert_header", "shop_profile")
LOGO_MAX = 300_000


def _hash(v) -> str:
    return hashlib.sha256(json.dumps(v, sort_keys=True, ensure_ascii=False).encode("utf-8")).hexdigest()


# ---------------------------------------------------------------- read and write this PC's copy

def export_item(db, key: str):
    if key == "rate_list":
        return [{"code": r["service_code"], "en": r["label_en"], "ur": r["label_ur"], "unit": r["unit"],
                 "price": float(r["unit_price"]), "bulk_price": r["bulk_price"], "bulk_from": r["bulk_from_qty"],
                 "active": int(r["active"])} for r in db.q("SELECT * FROM price_item ORDER BY service_code")]
    if key == "paper_types":
        from ..modules import rates as R  # noqa: PLC0415
        return R.papers(db)
    if key == "doc_presets":
        return DP.presets(db)
    if key == "cert_header":
        h = DP.header(db)
        out = {k: v for k, v in h.items() if k not in ("left_logo", "right_logo")}
        for side in ("left", "right"):
            p = h.get(side + "_logo") or ""
            if p and Path(p).exists() and Path(p).stat().st_size <= LOGO_MAX:
                out[side + "_logo"] = {"name": Path(p).name, "data": base64.b64encode(Path(p).read_bytes()).decode("ascii")}
            else:
                out[side + "_logo"] = None
        return out
    if key == "shop_profile":
        s = db.shop()
        return {"name": s["name"], "city": s["city"], "area_type": s["area_type"], "language": s["language"]} if s else None
    raise KeyError(key)


def import_item(db, key: str, value) -> None:
    if value is None:
        return
    if key == "rate_list":
        codes = []
        for r in value:
            code = str(r.get("code", ""))[:40]
            if not code:
                continue
            codes.append(code)
            db.exec("INSERT INTO price_item(service_code,label_en,label_ur,unit,unit_price,bulk_price,bulk_from_qty,active) VALUES(?,?,?,?,?,?,?,?) "
                    "ON CONFLICT(service_code) DO UPDATE SET label_en=excluded.label_en, label_ur=excluded.label_ur, unit=excluded.unit, "
                    "unit_price=excluded.unit_price, bulk_price=excluded.bulk_price, bulk_from_qty=excluded.bulk_from_qty, active=excluded.active",
                    (code, str(r.get("en", code))[:80], str(r.get("ur", ""))[:80], r.get("unit") if r.get("unit") in ("page", "job", "set", "card", "file") else "page",
                     float(r.get("price") or 0), r.get("bulk_price"), r.get("bulk_from"), 1 if r.get("active", 1) else 0))
        if codes:
            marks = ",".join("?" * len(codes))
            db.exec(f"UPDATE price_item SET active=0 WHERE service_code NOT IN ({marks})", codes)
        return
    if key == "paper_types":
        from ..modules import rates as R  # noqa: PLC0415
        if isinstance(value, list):
            R.save_papers(db, [v for v in value if isinstance(v, dict)])
        return
    if key == "doc_presets":
        db.set(DP.K_PRESETS, value)
        return
    if key == "cert_header":
        h = {k: v for k, v in value.items() if k not in ("left_logo", "right_logo")}
        bd = DP.branding_dir()
        for side in ("left", "right"):
            logo = value.get(side + "_logo")
            for old in bd.glob(f"{side}_logo.*"):
                old.unlink(missing_ok=True)
            if isinstance(logo, dict) and logo.get("data"):
                suffix = Path(str(logo.get("name") or "logo.png")).suffix.lower()
                if suffix not in (".png", ".jpg", ".jpeg", ".bmp", ".gif", ".webp"):
                    suffix = ".png"
                dest = bd / f"{side}_logo{suffix}"
                dest.write_bytes(base64.b64decode(logo["data"]))
                h[side + "_logo"] = str(dest)
            else:
                h[side + "_logo"] = ""
        db.set(DP.K_HEADER, h)
        return
    if key == "shop_profile":
        s = db.shop()
        if s:
            db.save_shop(str(value.get("name") or s["name"])[:80], str(value.get("city") or s["city"])[:40],
                         value.get("area_type") if value.get("area_type") in ("urban", "town", "village") else s["area_type"],
                         value.get("language") if value.get("language") in ("en", "ur", "sd") else s["language"])
        return
    raise KeyError(key)


# ---------------------------------------------------------------- the sync

def sync(db, client, device_key: str) -> dict:
    """Returns {"sent": [...], "taken": [...], "replaced": [...]} (replaced = this PC's change lost to a newer one)."""
    state = db.get(K_STATE) or {"rev": 0, "items": {}}
    items = state.setdefault("items", {})
    got = client.call("GET", f"/v1/desktop/setup?since={int(state.get('rev', 0))}", token=device_key)
    taken, replaced, sent = [], [], []
    server = {x["key"]: x for x in got.get("items", [])}
    # 1. Changes from the shop (newer than what this PC saw) come in first.
    for key, x in server.items():
        if key not in KEYS:
            continue
        mine = items.get(key, {})
        local_changed = mine.get("hash") and mine.get("hash") != _hash(export_item(db, key))
        if local_changed:
            replaced.append(key)
        import_item(db, key, x["value"])
        items[key] = {"rev": x["rev"], "hash": _hash(export_item(db, key))}
        taken.append(key)
    # 2. This PC's own changes go up, based on the revision it has. Only the Main PC (or a 1-PC shop)
    #    changes the shop's setup; on other PCs a local change is put back to the shop's copy.
    from ..modules import rates as R  # noqa: PLC0415
    if not R.is_main_pc(db):
        stray = [k for k in KEYS if k not in server and items.get(k, {}).get("hash")
                 and items[k]["hash"] != _hash(export_item(db, k))]
        if stray:
            full = client.call("GET", "/v1/desktop/setup?since=0", token=device_key)
            for x in full.get("items", []):
                if x["key"] in stray:
                    import_item(db, x["key"], x["value"])
                    items[x["key"]] = {"rev": x["rev"], "hash": _hash(export_item(db, x["key"]))}
                    replaced.append(x["key"])
        state["rev"] = got.get("rev", state.get("rev", 0))
        db.set(K_STATE, state)
        return {"sent": sent, "taken": taken, "replaced": replaced}
    changes = []
    for key in KEYS:
        if key in server:
            continue
        mine = items.get(key)
        v = export_item(db, key)
        if v is None:
            continue
        h = _hash(v)
        if mine is None or mine.get("hash") != h:
            changes.append({"key": key, "value": v, "base_rev": (mine or {}).get("rev", 0)})
    top = got.get("rev", state.get("rev", 0))
    if changes:
        r = client.call("POST", "/v1/desktop/setup", {"changes": changes, "since": top}, token=device_key)
        for res in r.get("results", []):
            if res.get("applied"):
                items[res["key"]] = {"rev": res["rev"], "hash": _hash(export_item(db, res["key"]))}
                sent.append(res["key"])
        for x in r.get("items", []):
            if x["key"] in KEYS and x["key"] not in sent:
                # Another PC got there first: its copy wins here as well.
                if x["key"] in [c["key"] for c in changes]:
                    replaced.append(x["key"])
                import_item(db, x["key"], x["value"])
                items[x["key"]] = {"rev": x["rev"], "hash": _hash(export_item(db, x["key"]))}
                taken.append(x["key"])
        top = max(top, r.get("rev", top))
    state["rev"] = top
    db.set(K_STATE, state)
    return {"sent": sent, "taken": sorted(set(taken)), "replaced": sorted(set(replaced))}


LABELS = {"rate_list": "rate list", "paper_types": "paper types", "doc_presets": "document presets", "cert_header": "certificate header", "shop_profile": "shop name"}


def describe(res: dict) -> str:
    parts = []
    if res.get("sent"):
        parts.append("Shared with the shop's other PCs: " + ", ".join(LABELS[k] for k in res["sent"]) + ".")
    if res.get("replaced"):
        parts.append("Another PC changed the " + ", ".join(LABELS[k] for k in res["replaced"]) +
                     " first, so its newer copy is used here too.")
    elif res.get("taken"):
        parts.append("Updated from the shop: " + ", ".join(LABELS[k] for k in res["taken"]) + ".")
    return " ".join(parts)
