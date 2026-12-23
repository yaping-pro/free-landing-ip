#!/usr/bin/env python3
"""Fetch candidate volunteer nodes from the official VPN Gate API (stdlib only).

IMPORTANT:
- Never trust the API's CountryShort label alone.
- Always verify the real exit country and hosting=false AFTER connecting through the tunnel.
"""

from __future__ import annotations

import argparse
import csv
import io
import json
import sys
import urllib.request

DEFAULT_API = "https://www.vpngate.net/api/iphone/"


def parse_vpngate_csv(raw_text: str, country: str | None, limit: int) -> list[dict]:
    lines = [
        line for line in raw_text.splitlines()
        if line and not line.startswith("*")
    ]
    if not lines:
        return []
    if lines[0].startswith("#"):
        lines[0] = lines[0][1:]

    reader = csv.DictReader(io.StringIO("\n".join(lines)))
    results: list[dict] = []
    target = country.upper() if country else None

    for row in reader:
        cc = (row.get("CountryShort") or "").strip().upper()
        if target and cc != target:
            continue
        ovpn_b64 = (row.get("OpenVPN_ConfigData_Base64") or "").strip()
        if not ovpn_b64:
            continue
        try:
            ping = int(row.get("Ping") or 9999)
        except ValueError:
            ping = 9999
        results.append({
            "hostname": (row.get("HostName") or "").strip(),
            "ip": (row.get("IP") or "").strip(),
            "country_label": cc,
            "ping_ms": ping,
            "speed_bps": int(row.get("Speed") or 0) if (row.get("Speed") or "").isdigit() else 0,
            "sessions": int(row.get("NumVpnSessions") or 0) if (row.get("NumVpnSessions") or "").isdigit() else 0,
            "has_openvpn_config": True,
        })

    # Prefer lowest handshake ping first, then higher reported speed
    results.sort(key=lambda x: (x["ping_ms"], -x["speed_bps"]))
    return results[: max(1, limit)]


def main() -> int:
    parser = argparse.ArgumentParser(description="List VPN Gate candidate nodes (post-connect geo gate required!)")
    parser.add_argument("--api-url", default=DEFAULT_API)
    parser.add_argument("--country", default="", help="ISO 3166-1 alpha-2 filter (e.g. US, JP, KR)")
    parser.add_argument("--limit", type=int, default=8)
    parser.add_argument("--dry-run", action="store_true", help="Print plan without making network requests")
    args = parser.parse_args()

    if args.dry_run:
        print(json.dumps({
            "dry_run": True,
            "api_url": args.api_url,
            "country": args.country.upper() or "ANY",
            "limit": args.limit,
            "reminder": "Verify actual exit country & hosting=false AFTER connecting through the tunnel.",
        }, indent=2))
        return 0

    req = urllib.request.Request(args.api_url, headers={"User-Agent": "free-landing-ip/0.1"})
    with urllib.request.urlopen(req, timeout=15) as resp:
        text = resp.read().decode("utf-8", errors="ignore")

    candidates = parse_vpngate_csv(text, args.country or None, args.limit)
    print(json.dumps({
        "count": len(candidates),
        "candidates": candidates,
        "reminder": "Pool country labels can lie; run post-connect geo/hosting verification before admitting.",
    }, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
