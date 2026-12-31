#!/usr/bin/env python3
"""Static fail-closed assertion gate for free-landing-ip templates.

Ensures:
1. Sensitive outbound groups end with REJECT / block.
2. Sensitive outbound groups never contain DIRECT or direct-vps.
3. CF-Fallback outbound groups also end with REJECT / block and exclude DIRECT.
4. Mihomo fallback health-check URL uses an IP literal (no DNS deadlock) and sets expected-status.
5. Sensitive domains block QUIC (UDP:443) so clients fall back to TCP safely.
"""

from __future__ import annotations

import ipaddress
import json
import sys
import urllib.parse
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SINGBOX_TEMPLATE = ROOT / "templates" / "sing-box" / "routing.example.json"
MIHOMO_TEMPLATE = ROOT / "templates" / "mihomo" / "rules.example.yaml"

FORBIDDEN_IN_SENSITIVE = {"DIRECT", "direct", "direct-vps"}


def _extract_mihomo_group(text: str, group_name: str) -> tuple[dict[str, str], list[str]] | None:
    """Dependency-free extractor for a named block inside Mihomo `proxy-groups:`."""
    lines = text.splitlines()
    in_group = False
    in_proxies_list = False
    fields: dict[str, str] = {}
    proxies: list[str] = []

    for raw in lines:
        stripped = raw.strip()
        if stripped.startswith("- name:"):
            if in_group:
                break
            val = stripped.split(":", 1)[1].strip().strip('"').strip("'")
            if val == group_name:
                in_group = True
                continue
        if not in_group:
            continue
        if stripped == "rules:" or (raw and not raw.startswith(" ") and stripped.endswith(":")):
            break
        if stripped == "proxies:":
            in_proxies_list = True
            continue
        if in_proxies_list:
            if stripped.startswith("- "):
                proxies.append(stripped[2:].strip().strip('"').strip("'"))
                continue
            if stripped and not stripped.startswith("#"):
                in_proxies_list = False
        if ":" in stripped and not stripped.startswith("#"):
            key, val = stripped.split(":", 1)
            fields[key.strip()] = val.strip().strip('"').strip("'")

    if not in_group:
        return None
    return fields, proxies


def _is_ip_literal_url(url: str) -> bool:
    parsed = urllib.parse.urlparse(url)
    if parsed.scheme not in ("http", "https") or not parsed.hostname:
        return False
    try:
        ipaddress.ip_address(parsed.hostname)
        return True
    except ValueError:
        return False


def check_singbox(path: Path) -> list[str]:
    errors: list[str] = []
    data = json.loads(path.read_text(encoding="utf-8"))
    outbounds = {o["tag"]: o for o in data.get("outbounds", [])}

    sensitive = outbounds.get("sensitive-exit")
    if not sensitive:
        return [f"{path.name}: missing outbound 'sensitive-exit'"]

    members = sensitive.get("outbounds", [])
    if not members or members[-1] != "block":
        errors.append(f"{path.name}: 'sensitive-exit' must end with 'block', got {members}")

    leaked = set(members) & FORBIDDEN_IN_SENSITIVE
    if leaked:
        errors.append(f"{path.name}: forbidden direct outbound(s) in 'sensitive-exit': {sorted(leaked)}")

    cf_group = outbounds.get("cf-fallback")
    if cf_group:
        cf_members = cf_group.get("outbounds", [])
        if not cf_members or cf_members[-1] != "block":
            errors.append(f"{path.name}: 'cf-fallback' must end with 'block', got {cf_members}")
        cf_leaked = set(cf_members) & FORBIDDEN_IN_SENSITIVE
        if cf_leaked:
            errors.append(f"{path.name}: forbidden direct outbound(s) in 'cf-fallback': {sorted(cf_leaked)}")

    dns_rules = data.get("dns", {}).get("rules", [])
    if not any(r.get("server") == "dns-sensitive" for r in dns_rules):
        errors.append(f"{path.name}: missing DNS rule routing sensitive domains to 'dns-sensitive'")

    route_rules = data.get("route", {}).get("rules", [])
    has_quic_block = any(
        r.get("protocol") == "quic" and r.get("outbound") == "block"
        for r in route_rules
    )
    if not has_quic_block:
        errors.append(f"{path.name}: missing QUIC (UDP:443) block rule for sensitive domains")

    return errors


def check_mihomo_yaml(path: Path) -> list[str]:
    """Dependency-free lightweight YAML structure check (standard library only)."""
    errors: list[str] = []
    text = path.read_text(encoding="utf-8")

    sensitive = _extract_mihomo_group(text, "Sensitive-Clean-Exit")
    if sensitive is None:
        return [f"{path.name}: missing proxy group 'Sensitive-Clean-Exit'"]

    fields, proxies = sensitive
    if not proxies or proxies[-1] != "REJECT":
        errors.append(f"{path.name}: 'Sensitive-Clean-Exit' must end with REJECT, got {proxies}")

    leaked = set(proxies) & FORBIDDEN_IN_SENSITIVE
    if leaked:
        errors.append(f"{path.name}: forbidden direct member(s) in 'Sensitive-Clean-Exit': {sorted(leaked)}")

    if fields.get("type") == "fallback":
        hc_url = fields.get("url", "")
        if not _is_ip_literal_url(hc_url):
            errors.append(
                f"{path.name}: 'Sensitive-Clean-Exit' health-check URL must use an IP literal to avoid DNS deadlock, got {hc_url!r}"
            )
        if not fields.get("expected-status"):
            errors.append(f"{path.name}: 'Sensitive-Clean-Exit' must set 'expected-status'")

    cf_group = _extract_mihomo_group(text, "CF-Fallback")
    if cf_group is not None:
        _, cf_proxies = cf_group
        if not cf_proxies or cf_proxies[-1] != "REJECT":
            errors.append(f"{path.name}: 'CF-Fallback' must end with REJECT, got {cf_proxies}")
        cf_leaked = set(cf_proxies) & FORBIDDEN_IN_SENSITIVE
        if cf_leaked:
            errors.append(f"{path.name}: forbidden direct member(s) in 'CF-Fallback': {sorted(cf_leaked)}")

    if "((NETWORK,UDP),(DST-PORT,443)" not in text or ",REJECT" not in text:
        errors.append(f"{path.name}: missing UDP:443 (QUIC) REJECT rule for sensitive domains")

    if "MATCH,Daily-Direct" not in text:
        errors.append(f"{path.name}: missing final 'MATCH,Daily-Direct' rule")

    return errors


def main() -> int:
    errors: list[str] = []
    errors.extend(check_singbox(SINGBOX_TEMPLATE))
    errors.extend(check_mihomo_yaml(MIHOMO_TEMPLATE))

    if errors:
        print("FAIL-CLOSED CHECK FAILED:")
        for err in errors:
            print(f"  - {err}")
        return 1

    print("PASS: all templates satisfy fail-closed, DNS isolation, health-check IP literal, and QUIC block gates.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
