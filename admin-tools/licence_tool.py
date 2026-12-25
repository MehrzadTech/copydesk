#!/usr/bin/env python3
"""CopyDesk licence tool — for Mehrzad Technologies only. Never ship this folder to shops.

Commands
  init-keys   Make a new Ed25519 signing key. The private key stays in admin-tools/keys/
              (keep it offline and backed up). The public key is added to the desktop app's
              trusted list: desktop/app/licence/issuer_keys.json.
  issue       Sign a licence for one shop PC (from the machine code the shop sends).
  verify      Check a licence file or code.
  sign-pack   Build a signed .mzpack update from a catalog.db.

Examples
  python licence_tool.py init-keys --key-id mt-2027
  python licence_tool.py issue --key-id mt-2027 --machine ABCD-EFGH-IJKL-MNOP \
      --shop-id JCB-0001 --shop-name "Talani Photostate" --plan counter --months 12
  python licence_tool.py issue ... --plan trial --days 14
  python licence_tool.py sign-pack --key-id mt-2027 --catalog catalog.db --version 2027.01
"""
from __future__ import annotations

import argparse
import base64
import calendar
import hashlib
import json
import sys
import zipfile
from datetime import date, timedelta
from pathlib import Path

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

HERE = Path(__file__).resolve().parent
KEYS_DIR = HERE / "keys"
APP_KEYS = HERE.parent / "desktop" / "app" / "licence" / "issuer_keys.json"
REGISTER = HERE / "licence-register.csv"

sys.path.insert(0, str(HERE.parent / "desktop"))
from app.licence.licence import PLANS, canonical, load_issuer_keys, to_code, read_file, verify_signature  # noqa: E402


def add_months(d: date, months: int) -> date:
    m = d.month - 1 + months
    y = d.year + m // 12
    m = m % 12 + 1
    return date(y, m, min(d.day, calendar.monthrange(y, m)[1]))


def private_key_path(key_id: str) -> Path:
    return KEYS_DIR / f"{key_id}.private.pem"


def load_private(key_id: str) -> Ed25519PrivateKey:
    p = private_key_path(key_id)
    if not p.exists():
        sys.exit(f"No private key {p}. Run init-keys first.")
    return serialization.load_pem_private_key(p.read_bytes(), password=None)  # type: ignore[return-value]


def cmd_init_keys(a) -> None:
    KEYS_DIR.mkdir(exist_ok=True)
    p = private_key_path(a.key_id)
    if p.exists() and not a.force:
        sys.exit(f"{p} already exists. Use --force to replace (old licences will stop verifying "
                 f"unless you keep the old public key in issuer_keys.json).")
    key = Ed25519PrivateKey.generate()
    p.write_bytes(key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                                    serialization.NoEncryption()))
    pub = key.public_key().public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw)
    data = json.loads(APP_KEYS.read_text()) if APP_KEYS.exists() else {"keys": {}}
    data.setdefault("keys", {})[a.key_id] = base64.b64encode(pub).decode()
    APP_KEYS.write_text(json.dumps(data, indent=2) + "\n")
    print(f"Private key: {p}  (keep it offline; never put it in the app or the installer)")
    print(f"Public key added to {APP_KEYS} as '{a.key_id}'. Rebuild the app so it trusts this key.")


def cmd_issue(a) -> None:
    key = load_private(a.key_id)
    issued = date.fromisoformat(a.issued) if a.issued else date.today()
    if a.until:
        until = date.fromisoformat(a.until)
    elif a.days:
        until = issued + timedelta(days=a.days)
    else:
        until = add_months(issued, a.months)
    if a.plan not in PLANS:
        sys.exit(f"Plan must be one of: {', '.join(PLANS)}")
    body = {
        "shop_id": a.shop_id, "shop_name": a.shop_name,
        "machine_fingerprint": a.machine.strip().upper(), "plan": a.plan,
        "modules": PLANS[a.plan], "issued_on": issued.isoformat(), "valid_until": until.isoformat(),
        "grace_days": a.grace, "issuer_key_id": a.key_id,
    }
    lic = {"body": body, "signature": base64.b64encode(key.sign(canonical(body))).decode()}
    out = Path(a.out or f"licence-{a.shop_id}-{until:%Y%m%d}.mzl")
    out.write_text(json.dumps(lic, ensure_ascii=False, indent=1), encoding="utf-8")
    new = not REGISTER.exists()
    with REGISTER.open("a", encoding="utf-8") as f:
        if new:
            f.write("issued_on,shop_id,shop_name,machine,plan,valid_until,key_id\n")
        f.write(f"{issued},{a.shop_id},\"{a.shop_name}\",{body['machine_fingerprint']},{a.plan},{until},{a.key_id}\n")
    print(f"Licence file: {out}")
    print("Licence code (can be sent on WhatsApp and pasted into Activate):")
    print(to_code(lic))


def cmd_verify(a) -> None:
    lic = read_file(Path(a.file))
    ok, why = verify_signature(lic, load_issuer_keys(APP_KEYS))
    print("OK" if ok else f"NOT VALID: {why}")
    print(json.dumps(lic.get("body"), indent=1, ensure_ascii=False))


def cmd_sign_pack(a) -> None:
    key = load_private(a.key_id)
    cat = Path(a.catalog).read_bytes()
    manifest = {"pack_version": a.version, "issuer_key_id": a.key_id, "created_on": date.today().isoformat(),
                "files": {"catalog.db": hashlib.sha256(cat).hexdigest()}}
    mbytes = json.dumps(manifest, indent=1).encode()
    out = Path(a.out or f"copydesk-pack-{a.version}.mzpack")
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("manifest.json", mbytes)
        z.writestr("manifest.sig", base64.b64encode(key.sign(mbytes)))
        z.writestr("catalog.db", cat)
    print(f"Pack: {out}")


def main(argv=None) -> None:
    p = argparse.ArgumentParser(description="CopyDesk licence tool (Mehrzad Technologies)")
    sub = p.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("init-keys"); s.add_argument("--key-id", required=True); s.add_argument("--force", action="store_true")
    s.set_defaults(fn=cmd_init_keys)
    s = sub.add_parser("issue")
    s.add_argument("--key-id", required=True); s.add_argument("--machine", required=True)
    s.add_argument("--shop-id", required=True); s.add_argument("--shop-name", required=True)
    s.add_argument("--plan", default="counter", choices=list(PLANS))
    s.add_argument("--months", type=int, default=12); s.add_argument("--days", type=int)
    s.add_argument("--until"); s.add_argument("--issued"); s.add_argument("--grace", type=int, default=15)
    s.add_argument("--out"); s.set_defaults(fn=cmd_issue)
    s = sub.add_parser("verify"); s.add_argument("file"); s.set_defaults(fn=cmd_verify)
    s = sub.add_parser("sign-pack"); s.add_argument("--key-id", required=True); s.add_argument("--catalog", required=True)
    s.add_argument("--version", required=True); s.add_argument("--out"); s.set_defaults(fn=cmd_sign_pack)
    a = p.parse_args(argv)
    a.fn(a)


if __name__ == "__main__":
    main()
