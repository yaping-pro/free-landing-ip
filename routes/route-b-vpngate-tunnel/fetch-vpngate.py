#!/usr/bin/env python3
"""Fetch candidate volunteer nodes from the official VPN Gate API (stdlib only).

Supports single-request multi-country grouping (`--countries US,JP,GB`) so users
do not hammer the upstream API with repeated requests.

IMPORTANT:
- Never trust the API's CountryShort label alone (live tests observed `GB`
  entries actually resolving to `FI` with `hosting=true`).
- Always verify the real exit country and `hosting=false` AFTER connecting.
"""

from __future__ import annotations

import argparse
import csv
import io
import json
import sys
import urllib.request

DEFAULT_API = "https://www.vpngate.net/api/iphone/"


def parse_vpngate_csv(raw_text: str, countries: list[str] | None, limit: int) -> dict[str, list[dict]]:
    lines = [
        line for line in raw_text.splitlines()
        if line and not line.startswith("*")
    ]
    if not lines:
        return {}
    if lines[0].startswith("#"):
        lines[0] = lines[0][1:]

    reader = csv.DictReader(io.StringIO("\n".join(lines)))
    targets = [c.strip().upper() for c in (countries or []) if c.strip()]
    buckets: dict[str, list[dict]] = {c: [] for c in targets} if targets else {"ANY": []}

    for row in reader:
        cc = (row.get("CountryShort") or "").strip().upper()
        if targets and cc not in buckets:
            continue
        ovpn_b64 = (row.get("OpenVPN_ConfigData_Base64") or "").strip()
        if not ovpn_b64:
            continue
        try:
            ping = int(row.get("Ping") or 9999)
        except ValueError:
            ping = 9999
        entry = {
            "hostname": (row.get("HostName") or "").strip(),
            "ip": (row.get("IP") or "").strip(),
            "country_label": cc,
            "ping_ms": ping,
            "speed_bps": int(row.get("Speed") or 0) if (row.get("Speed") or "").isdigit() else 0,
            "sessions": int(row.get("NumVpnSessions") or 0) if (row.get("NumVpnSessions") or "").isdigit() else 0,
            "has_openvpn_config": True,
        }
        key = cc if targets else "ANY"
        buckets[key].append(entry)

    # Prefer lowest reported ping first, then higher reported speed
    cap = max(1, limit)
    for key in buckets:
        buckets[key].sort(key=lambda x: (x["ping_ms"], -x["speed_bps"]))
        buckets[key] = buckets[key][:cap]
    return buckets


def main() -> int:
    parser = argparse.ArgumentParser(description="List VPN Gate candidate nodes (post-connect geo gate required!)")
    parser.add_argument("--api-url", default=DEFAULT_API)
    parser.add_argument("--country", default="", help="Single ISO 3166-1 alpha-2 filter (e.g. JP)")
    parser.add_argument("--countries", default="", help="Comma-separated list in one HTTP fetch (e.g. US,JP,GB)")
    parser.add_argument("--limit", type=int, default=8)
    parser.add_argument("--dry-run", action="store_true", help="Print plan without making network requests")
    args = parser.parse_args()

    countries: list[str] = []
    if args.countries.strip():
        countries = [c.strip().upper() for c in args.countries.split(",") if c.strip()]
    elif args.country.strip():
        countries = [args.country.strip().upper()]

    if args.dry_run:
        print(json.dumps({
            "dry_run": True,
            "api_url": args.api_url,
            "countries": countries or ["ANY"],
            "limit_per_country": args.limit,
            "reminder": "Verify actual exit country & hosting=false AFTER connecting through the tunnel.",
        }, indent=2))
        return 0

    req = urllib.request.Request(args.api_url, headers={"User-Agent": "free-landing-ip/0.1"})
    with urllib.request.urlopen(req, timeout=15) as resp:
        text = resp.read().decode("utf-8", errors="ignore")

    grouped = parse_vpngate_csv(text, countries or None, args.limit)
    print(json.dumps({
        "groups": {k: {"count": len(v), "candidates": v} for k, v in grouped.items()},
        "reminder": "Pool country labels can lie (e.g. GB -> FI hosting=true); verify post-connect.",
    }, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
