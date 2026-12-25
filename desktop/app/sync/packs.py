"""Signed update packs (.mzpack): a zip with manifest.json, manifest.sig and payload files.

manifest.json = {"pack_version", "issuer_key_id", "created_on", "files": {name: sha256}}
manifest.sig  = Ed25519 signature of the exact manifest.json bytes, base64.
Payload "catalog.db" replaces the shop's catalog. Any bad signature or hash rejects the pack.
"""
from __future__ import annotations

import base64
import hashlib
import json
import shutil
import tempfile
import zipfile
from pathlib import Path

from cryptography.exceptions import InvalidSignature

from ..licence.licence import load_issuer_keys


class PackError(Exception):
    pass


def verify_pack(pack_path: Path, keys=None) -> dict:
    keys = keys if keys is not None else load_issuer_keys()
    with zipfile.ZipFile(pack_path) as z:
        names = set(z.namelist())
        if not {"manifest.json", "manifest.sig"} <= names:
            raise PackError("Not a CopyDesk pack: manifest missing")
        mbytes = z.read("manifest.json")
        sig = base64.b64decode(z.read("manifest.sig"))
        manifest = json.loads(mbytes)
        key = keys.get(manifest.get("issuer_key_id", ""))
        if key is None:
            raise PackError("Pack signed by an unknown key")
        try:
            key.verify(sig, mbytes)
        except InvalidSignature as e:
            raise PackError("Pack signature is not valid") from e
        for name, digest in manifest.get("files", {}).items():
            if name not in names or "/" in name or "\\" in name or name.startswith("."):
                raise PackError(f"Pack file missing or unsafe: {name}")
            if hashlib.sha256(z.read(name)).hexdigest() != digest:
                raise PackError(f"Pack file changed after signing: {name}")
    return manifest


def apply_pack(pack_path: Path, catalog_path: Path, keys=None) -> dict:
    manifest = verify_pack(pack_path, keys)
    if "catalog.db" not in manifest.get("files", {}):
        raise PackError("This pack has no catalogue")
    with zipfile.ZipFile(pack_path) as z, tempfile.TemporaryDirectory() as td:
        tmp = Path(td) / "catalog.db"
        tmp.write_bytes(z.read("catalog.db"))
        if catalog_path.exists():
            shutil.copy2(catalog_path, catalog_path.with_suffix(".db.bak"))
        for ext in ("-wal", "-shm"):
            Path(str(catalog_path) + ext).unlink(missing_ok=True)
        shutil.copyfile(tmp, catalog_path)
    return manifest
