#!/usr/bin/env python3
"""Fetch and sanitize candidate volunteer nodes from official VPN Gate APIs (stdlib only).

Features:
- Union across official VPN Gate endpoints (single-endpoint failures do not abort).
- OpenVPN directive sanitization (strips dangerous directives while keeping inline cert blocks).
- Strict identity validation (prevents YAML/quote/newline injection from untrusted HostName/IP).
- Optional 72-hour snapshot merging via `--state <path>` (corrupt state degrades gracefully).
- Auditable funnel counts in JSON output.

IMPORTANT:
- Never trust the API's CountryShort label alone (live tests observed `GB`
  entries actually resolving to `FI` with `hosting=true`).
- Always verify the real exit country and `hosting=false` AFTER connecting.
"""

from __future__ import annotations

import argparse
import base64
import csv
import io
import ipaddress
import json
import os
import re
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

DEFAULT_APIS = (
    "https://www.vpngate.net/api/iphone/",
    "https://www.vpngate.net/api/iphone/?lang=ja",
)
DEFAULT_STATE_TTL_HOURS = 72
_SAFE_HOSTNAME_RE = re.compile(r"^[A-Za-z0-9._-]{1,128}$")

# Adapted from erick-hj010/vpngate-auto-sub (MIT).
# Inline blocks (<ca>, <cert>, <key>, <tls-auth>, ...) are preserved verbatim;
# file-based key/script/route/management directives are stripped.
_DANGEROUS_DIRECTIVES = frozenset("""
    script-security up down route-up route-pre-down ipchange learn-address
    plugin management client-connect client-disconnect auth-user-pass-verify
    tls-verify log log-append status writepid daemon user group chroot cd
    config ifconfig-up ifconfig-down route route-gateway redirect-gateway
    dhcp-option register-dns block-outside-dns service setenv setenv-safe
    auth-user-pass askpass ca cert key pkcs12 secret tls-auth tls-crypt
    crl-verify extra-certs dh
""".split())


def is_valid_ip(value: str) -> bool:
    try:
        ipaddress.ip_address(value)
        return True
    except ValueError:
        return False


def is_safe_hostname(value: str) -> bool:
    return bool(value and _SAFE_HOSTNAME_RE.fullmatch(value))


def sanitize_ovpn_config(cfg_text: str) -> tuple[str, list[str]]:
    """Strip dangerous OpenVPN directives while preserving inline cert/key blocks."""
    out: list[str] = []
    stripped: list[str] = []
    in_block = False
    for line in cfg_text.splitlines():
        s = line.strip()
        if in_block:
            out.append(line)
            if s.startswith("</"):
                in_block = False
            continue
        if s.startswith("<") and not s.startswith("</"):
            in_block = True
            out.append(line)
            continue
        if not s or s.startswith(("#", ";")):
            out.append(line)
            continue
        directive = s.split(None, 1)[0].lstrip("-").lower()
        if directive in _DANGEROUS_DIRECTIVES or directive.startswith("management-"):
            stripped.append(directive)
            continue
        out.append(line)
    return "\n".join(out) + "\n", stripped


def decode_and_sanitize_ovpn(ovpn_b64: str) -> tuple[str | None, list[str]]:
    """Decode base64 OpenVPN config and sanitize dangerous directives."""
    if not ovpn_b64:
        return None, []
    try:
        raw_bytes = base64.b64decode(ovpn_b64, validate=True)
        cfg_text = raw_bytes.decode("utf-8", errors="ignore")
    except Exception:
        return None, []
    if not cfg_text.strip():
        return None, []
    return sanitize_ovpn_config(cfg_text)


def parse_vpngate_csv(
    raw_text: str,
    countries: list[str] | None,
    now_ts: int | None = None,
) -> tuple[list[dict], dict[str, int]]:
    """Parse one VPN Gate CSV payload into validated candidate dicts + funnel stats."""
    ts = int(time.time()) if now_ts is None else now_ts
    stats = {
        "parsed_rows": 0,
        "invalid_identity": 0,
        "invalid_ovpn": 0,
        "stripped_directive_lines": 0,
    }
    lines = [
        line for line in raw_text.splitlines()
        if line and not line.startswith("*")
    ]
    if not lines:
        return [], stats
    if lines[0].startswith("#"):
        lines[0] = lines[0][1:]

    reader = csv.DictReader(io.StringIO("\n".join(lines)))
    targets = {c.strip().upper() for c in (countries or []) if c.strip()}
    entries: list[dict] = []

    for row in reader:
        stats["parsed_rows"] += 1
        cc = (row.get("CountryShort") or "").strip().upper()
        if targets and cc not in targets:
            continue

        hostname = (row.get("HostName") or "").strip()
        ip = (row.get("IP") or "").strip()
        if not is_safe_hostname(hostname) or not is_valid_ip(ip):
            stats["invalid_identity"] += 1
            continue

        ovpn_b64 = (row.get("OpenVPN_ConfigData_Base64") or "").strip()
        sanitized_cfg, stripped = decode_and_sanitize_ovpn(ovpn_b64)
        if sanitized_cfg is None:
            stats["invalid_ovpn"] += 1
            continue
        stats["stripped_directive_lines"] += len(stripped)

        try:
            ping = int(row.get("Ping") or 9999)
        except ValueError:
            ping = 9999
        speed_raw = (row.get("Speed") or "").strip()
        sessions_raw = (row.get("NumVpnSessions") or "").strip()

        entries.append({
            "hostname": hostname,
            "ip": ip,
            "country_label": cc or "ANY",
            "ping_ms": ping,
            "speed_bps": int(speed_raw) if speed_raw.isdigit() else 0,
            "sessions": int(sessions_raw) if sessions_raw.isdigit() else 0,
            "has_openvpn_config": True,
            "stripped_directives_count": len(stripped),
            "seen_at": ts,
        })

    return entries, stats


def dedupe_candidates(entries: list[dict]) -> list[dict]:
    """Deduplicate by (ip, hostname), keeping the freshest / fastest record."""
    best: dict[tuple[str, str], dict] = {}
    for entry in entries:
        key = (entry["ip"], entry["hostname"])
        prev = best.get(key)
        if prev is None:
            best[key] = entry
            continue
        rank_new = (entry.get("seen_at", 0), -entry.get("ping_ms", 9999), entry.get("speed_bps", 0))
        rank_old = (prev.get("seen_at", 0), -prev.get("ping_ms", 9999), prev.get("speed_bps", 0))
        if rank_new > rank_old:
            best[key] = entry
    return list(best.values())


def load_snapshot(path: Path, max_age_sec: int, now_ts: int | None = None) -> tuple[list[dict], bool]:
    """Load non-expired snapshot entries; return (entries, degraded_from_corrupt)."""
    if not path.exists():
        return [], False
    ts = int(time.time()) if now_ts is None else now_ts
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(data, dict) or not isinstance(data.get("entries"), list):
            return [], True
        cutoff = ts - max(0, max_age_sec)
        kept = [
            item for item in data["entries"]
            if isinstance(item, dict)
            and is_valid_ip(str(item.get("ip", "")))
            and is_safe_hostname(str(item.get("hostname", "")))
            and int(item.get("seen_at", 0)) >= cutoff
        ]
        return kept, False
    except Exception:
        return [], True


def save_snapshot_atomic(path: Path, entries: list[dict], now_ts: int | None = None) -> None:
    ts = int(time.time()) if now_ts is None else now_ts
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    payload = {
        "schema_version": 1,
        "updated_at": ts,
        "entries": entries,
    }
    tmp.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    os.replace(tmp, path)


def group_and_limit(entries: list[dict], countries: list[str] | None, limit: int) -> dict[str, list[dict]]:
    targets = [c.strip().upper() for c in (countries or []) if c.strip()]
    buckets: dict[str, list[dict]] = {c: [] for c in targets} if targets else {"ANY": []}
    for entry in entries:
        cc = str(entry.get("country_label", "ANY")).upper()
        if targets:
            if cc in buckets:
                buckets[cc].append(entry)
        else:
            buckets["ANY"].append(entry)

    cap = max(1, limit)
    for key in buckets:
        buckets[key].sort(key=lambda x: (x.get("ping_ms", 9999), -x.get("speed_bps", 0)))
        buckets[key] = buckets[key][:cap]
    return buckets


def fetch_endpoints(urls: tuple[str, ...] | list[str], timeout: int = 15) -> tuple[list[str], list[dict]]:
    payloads: list[str] = []
    endpoint_status: list[dict] = []
    for url in urls:
        req = urllib.request.Request(url, headers={"User-Agent": "free-landing-ip/0.2"})
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                text = resp.read().decode("utf-8", errors="ignore")
            payloads.append(text)
            endpoint_status.append({"url": url, "ok": True, "bytes": len(text)})
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            endpoint_status.append({"url": url, "ok": False, "error": str(exc)})
    return payloads, endpoint_status


def main() -> int:
    parser = argparse.ArgumentParser(description="List sanitized VPN Gate candidate nodes (post-connect geo gate required!)")
    parser.add_argument(
        "--api-url",
        default="",
        help="Override with a single API URL (default: union of official global + JP endpoints)",
    )
    parser.add_argument("--country", default="", help="Single ISO 3166-1 alpha-2 filter (e.g. JP)")
    parser.add_argument("--countries", default="", help="Comma-separated list in one fetch pass (e.g. US,JP,GB)")
    parser.add_argument("--limit", type=int, default=8)
    parser.add_argument("--state", default="", help="Optional snapshot JSON path for 72h candidate union")
    parser.add_argument("--state-ttl-hours", type=int, default=DEFAULT_STATE_TTL_HOURS)
    parser.add_argument("--dry-run", action="store_true", help="Print plan without making network requests")
    args = parser.parse_args()

    urls = (args.api_url.strip(),) if args.api_url.strip() else DEFAULT_APIS
    countries: list[str] = []
    if args.countries.strip():
        countries = [c.strip().upper() for c in args.countries.split(",") if c.strip()]
    elif args.country.strip():
        countries = [args.country.strip().upper()]

    if args.dry_run:
        print(json.dumps({
            "dry_run": True,
            "api_urls": list(urls),
            "countries": countries or ["ANY"],
            "limit_per_country": args.limit,
            "state_path": args.state or None,
            "state_ttl_hours": args.state_ttl_hours,
            "reminder": "Verify actual exit country & hosting=false AFTER connecting through the tunnel.",
        }, indent=2))
        return 0

    now_ts = int(time.time())
    payloads, endpoint_status = fetch_endpoints(urls)
    if not payloads:
        print(json.dumps({
            "error": "all_endpoints_failed",
            "endpoints": endpoint_status,
        }, indent=2), file=sys.stderr)
        return 1

    fresh_entries: list[dict] = []
    funnel = {
        "endpoints_ok": sum(1 for e in endpoint_status if e["ok"]),
        "endpoints_total": len(endpoint_status),
        "parsed_rows": 0,
        "invalid_identity": 0,
        "invalid_ovpn": 0,
        "stripped_directive_lines": 0,
        "snapshot_degraded": False,
        "snapshot_loaded": 0,
        "deduped_candidates": 0,
        "kept_total": 0,
    }

    for text in payloads:
        parsed, stats = parse_vpngate_csv(text, countries or None, now_ts=now_ts)
        fresh_entries.extend(parsed)
        for key in ("parsed_rows", "invalid_identity", "invalid_ovpn", "stripped_directive_lines"):
            funnel[key] += stats[key]

    merged = list(fresh_entries)
    state_path = Path(args.state).expanduser() if args.state.strip() else None
    if state_path is not None:
        max_age_sec = max(0, args.state_ttl_hours) * 3600
        prev_entries, degraded = load_snapshot(state_path, max_age_sec=max_age_sec, now_ts=now_ts)
        funnel["snapshot_degraded"] = degraded
        funnel["snapshot_loaded"] = len(prev_entries)
        merged.extend(prev_entries)

    deduped = dedupe_candidates(merged)
    funnel["deduped_candidates"] = len(deduped)

    if state_path is not None:
        save_snapshot_atomic(state_path, deduped, now_ts=now_ts)

    grouped = group_and_limit(deduped, countries or None, args.limit)
    funnel["kept_total"] = sum(len(v) for v in grouped.values())

    print(json.dumps({
        "groups": {k: {"count": len(v), "candidates": v} for k, v in grouped.items()},
        "endpoints": endpoint_status,
        "funnel": funnel,
        "reminder": "Pool country labels can lie (e.g. GB -> FI hosting=true); verify post-connect.",
    }, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
