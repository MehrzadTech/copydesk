#!/usr/bin/env python3
"""CopyDesk cloud admin — for Mehrzad Technologies only. Talks to the live API (backend/).

Set the admin token once per terminal (the ADMIN_TOKEN secret you saved on the copydesk-api Worker):
  Windows PowerShell:  $env:COPYDESK_ADMIN_TOKEN = "..."
  macOS/Linux:         export COPYDESK_ADMIN_TOKEN=...

Commands
  shops                                  list shops and their licences
  add-shop --name N --city C --owner-email E [--plan counter] [--id JAC-0001] [--area urban]
  issue --shop JAC-0001 [--plan counter] [--months 12 | --days 14 | --until 2027-12-31]
                                         new licence; prints the 25-character activation key ONCE
  renew LICENCE_ID [--months 12] [--plan pro]   the PC picks it up at its next check-in
  revoke LICENCE_ID                      stop a licence (new jobs lock at the next check-in)
  transfer LICENCE_ID                    PC change: old PC locks, prints a new activation key
  orders [--status pending|approved|rejected]   package payments sent from the website (My account)
  approve ORDER_ID [--note "..."]         payment checked: turns the package on (extends the licence)
  reject ORDER_ID [--note "..."]          payment not found; the note shows to the owner on the website
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import urllib.error
import urllib.request

API = os.environ.get("COPYDESK_API", "https://copydesk-api.mehrzad.pk")


def call(method: str, path: str, body: dict | None = None) -> dict:
    token = os.environ.get("COPYDESK_ADMIN_TOKEN", "")
    if not token:
        sys.exit("Set COPYDESK_ADMIN_TOKEN first (see the top of this file).")
    req = urllib.request.Request(API + path, method=method, data=None if body is None else json.dumps(body).encode())
    req.add_header("Authorization", "Bearer " + token)
    req.add_header("Content-Type", "application/json")
    req.add_header("User-Agent", "CopyDesk-Admin/1")
    try:
        with urllib.request.urlopen(req, timeout=20) as r:
            return json.loads(r.read() or b"{}")
    except urllib.error.HTTPError as e:
        try:
            msg = json.loads(e.read()).get("error", {}).get("message", "")
        except ValueError:
            msg = ""
        sys.exit(f"Error {e.code}: {msg or e.reason}")


def main(argv=None) -> None:
    p = argparse.ArgumentParser(description="CopyDesk cloud admin (Mehrzad Technologies)")
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("shops")
    s = sub.add_parser("add-shop")
    s.add_argument("--name", required=True); s.add_argument("--city", default=""); s.add_argument("--owner-email", default="")
    s.add_argument("--plan", default="counter"); s.add_argument("--id"); s.add_argument("--area", default="urban")
    s = sub.add_parser("issue")
    s.add_argument("--shop", required=True); s.add_argument("--plan"); s.add_argument("--months", type=int)
    s.add_argument("--days", type=int); s.add_argument("--until"); s.add_argument("--grace", type=int, default=15)
    s = sub.add_parser("renew")
    s.add_argument("licence_id"); s.add_argument("--plan"); s.add_argument("--months", type=int); s.add_argument("--days", type=int)
    s.add_argument("--until")
    for name in ("revoke", "transfer"):
        sub.add_parser(name).add_argument("licence_id")
    s = sub.add_parser("orders")
    s.add_argument("--status", default="pending", choices=["pending", "approved", "rejected"])
    for name in ("approve", "reject"):
        s = sub.add_parser(name)
        s.add_argument("order_id"); s.add_argument("--note", default="")
    a = p.parse_args(argv)

    if a.cmd == "shops":
        for r in call("GET", "/v1/admin/shops")["shops"]:
            print(f"{r['id']:<10} {r['name'][:28]:<28} {r['city'][:12]:<12} {r['plan']:<8} "
                  f"{(r['licence_id'] or '-'):<22} {(r['valid_until'] or '-'):<10} {(r['status'] or '-'):<8} "
                  f"{'activated' if r['activated'] else 'not activated'}  owner {'linked' if r['owner_linked'] else r['owner_email'] or '-'}")
    elif a.cmd == "add-shop":
        out = call("POST", "/v1/admin/shops", {"id": a.id, "name": a.name, "city": a.city, "owner_email": a.owner_email,
                                                "plan": a.plan, "area_type": a.area})
        print("Shop saved:", out["shop"]["id"], out["shop"]["name"])
    elif a.cmd == "issue":
        body = {"shop_id": a.shop, "plan": a.plan, "grace_days": a.grace}
        body.update({k: v for k, v in (("months", a.months), ("days", a.days), ("valid_until", a.until)) if v})
        out = call("POST", "/v1/admin/licences", body)
        print(f"Licence {out['licence_id']} for {out['shop_id']}: {out['plan']} until {out['valid_until']}")
        print(f"Activation key (send it to the shop once; it can't be shown again): {out['activation_key']}")
    elif a.cmd == "renew":
        body = {k: v for k, v in (("plan", a.plan), ("months", a.months), ("days", a.days), ("valid_until", a.until)) if v}
        out = call("POST", f"/v1/admin/licences/{a.licence_id}/renew", body)
        print(f"Renewed: {out['plan']} until {out['valid_until']}. {out['note']}")
    elif a.cmd == "revoke":
        call("POST", f"/v1/admin/licences/{a.licence_id}/revoke", {})
        print("Revoked. The PC locks new jobs at its next check-in.")
    elif a.cmd == "transfer":
        out = call("POST", f"/v1/admin/licences/{a.licence_id}/transfer", {})
        print(f"New activation key for the new PC: {out['activation_key']}  (transfer #{out['transfers']})")
    elif a.cmd == "orders":
        rows = call("GET", f"/v1/admin/orders?status={a.status}")["orders"]
        if not rows:
            print(f"No {a.status} orders.")
        for r in rows:
            print(f"{r['id']:<22} {r['created_at'][:16]:<16} {r['shop_id']:<10} {r['shop_name'][:22]:<22} "
                  f"{r['package']} {r['period']:<7} Rs {r['amount']:>6}  {r['method']:<9} ref {r['reference']}  {r['email']}")
    elif a.cmd in ("approve", "reject"):
        out = call("POST", f"/v1/admin/orders/{a.order_id}/{a.cmd}", {"note": a.note})
        if a.cmd == "approve":
            print(f"Approved: {out['plan']} until {out['valid_until']} (licence {out['licence_id']}). {out['note']}")
        else:
            print("Rejected. The owner sees it on the website.")


if __name__ == "__main__":
    main()
