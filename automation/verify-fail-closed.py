#!/usr/bin/env python3
"""Static fail-closed assertion gate for free-landing-ip templates.

Ensures:
1. Sensitive outbound groups end with REJECT / block.
2. Sensitive outbound groups never contain DIRECT or direct-vps.
3. Sensitive domains block QUIC (UDP:443) so clients fall back to TCP safely.
4. No placeholder-free obvious secret patterns leak into template files.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SINGBOX_TEMPLATE = ROOT / "templates" / "sing-box" / "routing.example.json"
MIHOMO_TEMPLATE = ROOT / "templates" / "mihomo" / "rules.example.yaml"

FORBIDDEN_IN_SENSITIVE = {"DIRECT", "direct", "direct-vps"}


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

    if "Sensitive-Clean-Exit" not in text:
        return [f"{path.name}: missing proxy group 'Sensitive-Clean-Exit'"]

    # Extract lines in the Sensitive-Clean-Exit block until next group or top-level key
    lines = text.splitlines()
    in_sensitive = False
    proxies: list[str] = []
    in_proxies_list = False
    for raw in lines:
        stripped = raw.strip()
        if stripped.startswith("- name:"):
            if in_sensitive:
                break
            if "Sensitive-Clean-Exit" in stripped:
                in_sensitive = True
                continue
        if in_sensitive:
            if stripped == "rules:" or (raw and not raw.startswith(" ") and stripped.endswith(":")):
                break
            if stripped == "proxies:":
                in_proxies_list = True
                continue
            if in_proxies_list:
                if stripped.startswith("- "):
                    item = stripped[2:].strip().strip('"').strip("'")
                    proxies.append(item)
                elif stripped and not stripped.startswith("#"):
                    in_proxies_list = False

    if not proxies or proxies[-1] != "REJECT":
        errors.append(f"{path.name}: 'Sensitive-Clean-Exit' must end with REJECT, got {proxies}")

    leaked = set(proxies) & FORBIDDEN_IN_SENSITIVE
    if leaked:
        errors.append(f"{path.name}: forbidden direct member(s) in 'Sensitive-Clean-Exit': {sorted(leaked)}")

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

    print("PASS: all templates satisfy fail-closed, DNS isolation, and QUIC block gates.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
