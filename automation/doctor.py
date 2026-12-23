#!/usr/bin/env python3
"""Read-only health & leak diagnostic report for free-landing-ip.

Uses Python 3 standard library only (safe on 512 MB - 1 GB VPS nodes).
Pass --redact before pasting output into GitHub issues or benchmark docs.
"""

from __future__ import annotations

import argparse
import ipaddress
import json
import os
import re
import socket
import subprocess
import sys
from pathlib import Path
from typing import Any


DEFAULT_PORTS = {
    "route_a": 18081,
    "route_b": 18082,
    "route_c": 18083,
}


def redact_ip(ip_str: str) -> str:
    if not ip_str:
        return "UNKNOWN"
    try:
        addr = ipaddress.ip_address(ip_str)
        if addr.version == 4:
            parts = ip_str.split(".")
            return f"{parts[0]}.{parts[1]}.x.x"
        return f"{str(addr).split(':')[0]}:xxxx::"
    except ValueError:
        return re.sub(r"\d+", "x", ip_str)


def port_open(host: str, port: int, timeout: float = 1.0) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.settimeout(timeout)
        return sock.connect_ex((host, port)) == 0


def probe_egress_via_curl(proxy_url: str | None, timeout: int = 6) -> dict[str, Any]:
    cmd = ["curl", "-fsS", "--max-time", str(timeout)]
    if proxy_url:
        cmd.extend(["-x", proxy_url])
    cmd.append("http://ip-api.com/json/?fields=status,countryCode,isp,as,hosting,query")
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout + 2)
    except (FileNotFoundError, subprocess.TimeoutExpired):
        return {"ok": False, "error": "timeout_or_curl_missing"}

    if proc.returncode != 0:
        return {"ok": False, "error": proc.stderr.strip() or f"exit_{proc.returncode}"}

    try:
        payload = json.loads(proc.stdout)
    except json.JSONDecodeError:
        return {"ok": False, "error": "invalid_json"}

    if payload.get("status") != "success":
        return {"ok": False, "error": "ip_api_failed"}

    return {
        "ok": True,
        "ip": payload.get("query", ""),
        "country": payload.get("countryCode", "UNKNOWN"),
        "isp": payload.get("isp", "UNKNOWN"),
        "hosting": payload.get("hosting"),
    }


def read_mem_available_mb() -> str:
    meminfo = Path("/proc/meminfo")
    if not meminfo.exists():
        return "N/A (non-Linux)"
    total = avail = None
    for line in meminfo.read_text(encoding="utf-8").splitlines():
        if line.startswith("MemTotal:"):
            total = int(line.split()[1]) // 1024
        elif line.startswith("MemAvailable:"):
            avail = int(line.split()[1]) // 1024
    if total is not None and avail is not None:
        return f"{avail} MB avail / {total} MB total"
    return "UNKNOWN"


def main() -> int:
    parser = argparse.ArgumentParser(description="Read-only doctor for free-landing-ip")
    parser.add_argument("--bind-host", default=os.getenv("FLIP_BIND_HOST", "127.0.0.1"))
    parser.add_argument("--route-a-port", type=int, default=int(os.getenv("FLIP_ROUTE_A_PORT", DEFAULT_PORTS["route_a"])))
    parser.add_argument("--route-b-port", type=int, default=int(os.getenv("FLIP_ROUTE_B_PORT", DEFAULT_PORTS["route_b"])))
    parser.add_argument("--route-c-port", type=int, default=int(os.getenv("FLIP_ROUTE_C_PORT", DEFAULT_PORTS["route_c"])))
    parser.add_argument("--redact", action="store_true", help="Redact IP addresses for safe sharing")
    parser.add_argument("--json", action="store_true", help="Output structured JSON")
    args = parser.parse_args()

    checks: list[dict[str, Any]] = []
    direct = probe_egress_via_curl(None)
    checks.append({"name": "direct-vps", "port": None, "listening": True, **direct})

    for name, port in (
        ("route-a-urnetwork", args.route_a_port),
        ("route-b-vpngate", args.route_b_port),
        ("route-c-proxyip", args.route_c_port),
    ):
        listening = port_open(args.bind_host, port)
        if not listening:
            checks.append({"name": name, "port": port, "listening": False, "ok": False, "error": "not_listening"})
            continue
        res = probe_egress_via_curl(f"socks5h://{args.bind_host}:{port}")
        checks.append({"name": name, "port": port, "listening": True, **res})

    if args.redact:
        for item in checks:
            if item.get("ip"):
                item["ip"] = redact_ip(item["ip"])

    report = {
        "memory": read_mem_available_mb(),
        "checks": checks,
    }

    if args.json:
        print(json.dumps(report, indent=2, ensure_ascii=False))
        return 0

    print(f"free-landing-ip doctor (read-only) | Memory: {report['memory']}")
    print("-" * 78)
    print(f"{'Anchor':<20} {'Port':<7} {'Status':<10} {'Country':<8} {'Hosting':<8} {'IP / Note'}")
    print("-" * 78)
    for c in checks:
        port_txt = str(c["port"]) if c["port"] else "-"
        if c["ok"]:
            status = "OK"
            hosting = "UNKNOWN" if c["hosting"] is None else str(c["hosting"])
            note = c["ip"]
        else:
            status = "OFF" if not c["listening"] else "FAIL"
            hosting = "-"
            note = c.get("error", "")
        print(f"{c['name']:<20} {port_txt:<7} {status:<10} {c.get('country', '-'):<8} {hosting:<8} {note}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
