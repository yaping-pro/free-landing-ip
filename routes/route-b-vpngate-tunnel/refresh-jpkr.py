#!/usr/bin/env python3
"""Auto-refresh JP/KR VPN Gate pools for flip-jpkr-mihomo on gcp-1.

Strictly isolated to Route B (JP/KR only). Never touches Route A (URnetwork)
or GCP direct egress. Uses mihomo `url-test` with IP-literal health check URL
so dead nodes fail over automatically and lowest-latency healthy nodes win.
"""

from __future__ import annotations

import base64
import csv
import hashlib
import io
import json
import os
import re
import socket
import subprocess
import sys
import tempfile
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

import yaml

API_URLS = (
    "https://www.vpngate.net/api/iphone/",
)
APPLY_SCRIPT = Path("/usr/local/lib/free-landing-ip/apply-jpkr.py")
CURRENT_CFG = Path("/etc/free-landing-ip/jpkr-gateway.yaml")
STATE_PATH = Path("/var/lib/free-landing-ip/jpkr-refresh-status.json")
ASN_DB_PATH = Path("/usr/local/lib/free-landing-ip/residential-asns.json")

BIND_ADDR = os.getenv("FLIP_JPKR_BIND_ADDR", "127.0.0.1")
TARGET_COUNTRIES = ("JP", "KR")
MAX_PER_COUNTRY = 8
MIN_KEEP_PER_COUNTRY = 2
HEALTH_URL = "http://cp.cloudflare.com/generate_204"
HEALTH_STATUS = 204

EXCLUDED_HOST_SUBSTRINGS = ("public-vpn-",)
EXCLUDED_OPERATOR_SUBSTRINGS = ("softether", "tsukuba", "university of tsukuba")
EXCLUDED_IP_PREFIXES = ("219.100.37.",)


def _extract_block(ovpn: str, tag: str) -> str:
    m = re.search(rf"<{tag}>(.*?)</{tag}>", ovpn, flags=re.S | re.I)
    return m.group(1).strip() + "\n" if m else ""


def _is_excluded_row(row: dict[str, str], ip: str, hostname: str) -> bool:
    h_low = hostname.lower()
    op_low = (row.get("Operator") or "").lower()
    if any(sub in h_low for sub in EXCLUDED_HOST_SUBSTRINGS):
        return True
    if any(sub in op_low for sub in EXCLUDED_OPERATOR_SUBSTRINGS):
        return True
    if any(ip.startswith(pfx) for pfx in EXCLUDED_IP_PREFIXES):
        return True
    return False


def _probe_port_healthy(port: int, expected_cc: str, timeout: int = 8) -> tuple[bool, str]:
    proxy = f"socks5h://{BIND_ADDR}:{port}"
    proc = subprocess.run(
        [
            "curl", "-fsS", "--max-time", str(timeout), "-x", proxy,
            "http://ip-api.com/json/?fields=status,countryCode,isp,hosting,query",
        ],
        capture_output=True,
        text=True,
    )
    if proc.returncode != 0:
        return False, "unreachable"
    try:
        d = json.loads(proc.stdout)
    except json.JSONDecodeError:
        return False, "invalid_json"
    if d.get("status") != "success":
        return False, "ip_api_failed"
    cc = str(d.get("countryCode") or "").upper()
    isp_low = str(d.get("isp") or "").lower()
    ip = str(d.get("query") or "")
    if cc != expected_cc:
        return False, f"wrong_cc:{cc}"
    if bool(d.get("hosting")):
        return False, "hosting"
    if any(sub in isp_low for sub in EXCLUDED_OPERATOR_SUBSTRINGS) or any(ip.startswith(p) for p in EXCLUDED_IP_PREFIXES):
        return False, f"excluded_isp:{isp_low}"
    return True, f"{cc}:{isp_low[:24]}"


def _parse_ovpn_to_mihomo(row: dict[str, str], idx: int) -> dict[str, Any] | None:
    cc = (row.get("CountryShort") or "").strip().upper()
    if cc not in TARGET_COUNTRIES:
        return None
    ip = (row.get("IP") or "").strip()
    hostname = (row.get("#HostName") or f"vpn{idx}").strip()
    b64 = (row.get("OpenVPN_ConfigData_Base64") or "").strip()
    if not ip or not b64 or _is_excluded_row(row, ip, hostname):
        return None

    try:
        ovpn = base64.b64decode(b64).decode("utf-8", errors="ignore")
    except Exception:
        return None

    m_rem = re.search(r"^\s*remote\s+(\S+)\s+(\d+)", ovpn, flags=re.M)
    if not m_rem:
        return None
    port = int(m_rem.group(2))

    # Keep TCP only for reliable tunneling inside mihomo openvpn outbound
    if re.search(r"^\s*proto\s+udp\b", ovpn, flags=re.M | re.I):
        return None

    m_cipher = re.search(r"^\s*cipher\s+(\S+)", ovpn, flags=re.M | re.I)
    cipher = m_cipher.group(1).upper() if m_cipher else "AES-128-CBC"
    m_auth = re.search(r"^\s*auth\s+(\S+)", ovpn, flags=re.M | re.I)
    auth = m_auth.group(1).upper() if m_auth else "SHA1"

    ca = _extract_block(ovpn, "ca")
    cert = _extract_block(ovpn, "cert")
    key = _extract_block(ovpn, "key")
    if not (ca and cert and key):
        return None

    short_hash = hashlib.sha1(f"{cc}:{ip}:{port}:{hostname}".encode("utf-8")).hexdigest()[:4]
    safe_host = re.sub(r"[^a-zA-Z0-9_-]+", "", hostname)[:16] or "node"
    name = f"{cc}-{idx:02d}-{safe_host}-{short_hash}"

    node: dict[str, Any] = {
        "name": name,
        "type": "openvpn",
        "server": ip,
        "port": port,
        "proto": "tcp",
        "udp": False,
        "username": "vpn",
        "password": "vpn",
        "cipher": cipher,
        "data-ciphers": [cipher],
        "data-ciphers-fallback": cipher,
        "auth": auth,
        "comp-lzo": "no",
        "ca": ca,
        "cert": cert,
        "key": key,
    }
    return node


def fetch_vpngate_candidates() -> dict[str, list[dict[str, Any]]]:
    raw_text = ""
    for url in API_URLS:
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "free-landing-ip/1.0"})
            with urllib.request.urlopen(req, timeout=20) as resp:
                raw_text = resp.read().decode("utf-8", errors="ignore")
            if raw_text and "*vpn_servers" in raw_text:
                break
        except Exception:
            continue
    if not raw_text:
        return {}

    lines = raw_text.splitlines()
    header_idx = next((i for i, l in enumerate(lines) if l.startswith("#HostName,")), -1)
    if header_idx < 0:
        return {}

    csv_lines = [l for l in lines[header_idx:] if l and not l.startswith("*")]
    reader = csv.DictReader(io.StringIO("\n".join(csv_lines)))

    buckets: dict[str, list[tuple[tuple[int, int, int], dict[str, Any]]]] = {cc: [] for cc in TARGET_COUNTRIES}
    seen_server: set[tuple[str, int]] = set()
    idx = 0
    for row in reader:
        cc = (row.get("CountryShort") or "").strip().upper()
        if cc not in buckets:
            continue
        idx += 1
        node = _parse_ovpn_to_mihomo(row, idx)
        if not node:
            continue
        srv_key = (node["server"], node["port"])
        if srv_key in seen_server:
            continue
        seen_server.add(srv_key)

        try:
            score = int(row.get("Score") or 0)
        except ValueError:
            score = 0
        try:
            ping = int(row.get("Ping") or 9999)
        except ValueError:
            ping = 9999
        try:
            speed = int(row.get("Speed") or 0)
        except ValueError:
            speed = 0
        # Prefer lower ping, higher speed, higher score
        rank = (0 if ping <= 80 else 1, -speed, -score)
        buckets[cc].append((rank, node))

    def _tcp_alive(item: tuple[tuple[int, int, int], dict[str, Any]]) -> tuple[float, tuple[tuple[int, int, int], dict[str, Any]]] | None:
        _, node = item
        import time as _t
        t0 = _t.monotonic()
        try:
            with socket.create_connection((node["server"], int(node["port"])), timeout=1.8):
                return (_t.monotonic() - t0, item)
        except OSError:
            return None

    result: dict[str, list[dict[str, Any]]] = {}
    for cc in TARGET_COUNTRIES:
        buckets[cc].sort(key=lambda x: x[0])
        pool = buckets[cc][:30]
        alive: list[tuple[float, dict[str, Any]]] = []
        with ThreadPoolExecutor(max_workers=12) as ex:
            for r in ex.map(_tcp_alive, pool):
                if r is not None:
                    rtt, (_, node) = r
                    alive.append((rtt, node))
        alive.sort(key=lambda x: x[0])
        result[cc] = [n for _, n in alive[:MAX_PER_COUNTRY]]
    return result


def build_gateway_yaml(jp_nodes: list[dict[str, Any]], kr_nodes: list[dict[str, Any]]) -> str:
    jp_names = [n["name"] for n in jp_nodes]
    kr_names = [n["name"] for n in kr_nodes]
    # Give alt groups rotated order so primary/alt don't pile on the exact same node when multiple are fast
    jp_alt = jp_names[1:] + jp_names[:1] if len(jp_names) > 1 else jp_names
    kr_alt = kr_names[1:] + kr_names[:1] if len(kr_names) > 1 else kr_names

    cfg: dict[str, Any] = {
        "mode": "rule",
        "log-level": "warning",
        "ipv6": False,
        "dns": {
            "enable": True,
            "ipv6": False,
            "enhanced-mode": "normal",
            "nameserver": ["1.1.1.1", "8.8.8.8"],
        },
        "listeners": [
            {"name": "in-jp", "type": "mixed", "port": 18084, "listen": BIND_ADDR},
            {"name": "in-kr", "type": "mixed", "port": 18085, "listen": BIND_ADDR},
            {"name": "in-jp-alt", "type": "mixed", "port": 18086, "listen": BIND_ADDR},
            {"name": "in-kr-alt", "type": "mixed", "port": 18087, "listen": BIND_ADDR},
        ],
        "proxies": jp_nodes + kr_nodes,
        "proxy-groups": [
            {
                "name": "JP-POOL",
                "type": "url-test",
                "url": HEALTH_URL,
                "expected-status": HEALTH_STATUS,
                "interval": 180,
                "tolerance": 200,
                "timeout": 10000,
                "lazy": True,
                "proxies": jp_names,
            },
            {
                "name": "KR-POOL",
                "type": "url-test",
                "url": HEALTH_URL,
                "expected-status": HEALTH_STATUS,
                "interval": 180,
                "tolerance": 200,
                "timeout": 10000,
                "lazy": True,
                "proxies": kr_names,
            },
            {
                "name": "JP-POOL-ALT",
                "type": "url-test",
                "url": HEALTH_URL,
                "expected-status": HEALTH_STATUS,
                "interval": 180,
                "tolerance": 200,
                "timeout": 10000,
                "lazy": True,
                "proxies": jp_alt,
            },
            {
                "name": "KR-POOL-ALT",
                "type": "url-test",
                "url": HEALTH_URL,
                "expected-status": HEALTH_STATUS,
                "interval": 180,
                "tolerance": 200,
                "timeout": 10000,
                "lazy": True,
                "proxies": kr_alt,
            },
            {
                "name": "JP-SAFE",
                "type": "fallback",
                "url": HEALTH_URL,
                "expected-status": HEALTH_STATUS,
                "interval": 180,
                "timeout": 10000,
                "lazy": True,
                "proxies": ["JP-POOL", "REJECT"],
            },
            {
                "name": "KR-SAFE",
                "type": "fallback",
                "url": HEALTH_URL,
                "expected-status": HEALTH_STATUS,
                "interval": 180,
                "timeout": 10000,
                "lazy": True,
                "proxies": ["KR-POOL", "REJECT"],
            },
            {
                "name": "JP-ALT-SAFE",
                "type": "fallback",
                "url": HEALTH_URL,
                "expected-status": HEALTH_STATUS,
                "interval": 180,
                "timeout": 10000,
                "lazy": True,
                "proxies": ["JP-POOL-ALT", "REJECT"],
            },
            {
                "name": "KR-ALT-SAFE",
                "type": "fallback",
                "url": HEALTH_URL,
                "expected-status": HEALTH_STATUS,
                "interval": 180,
                "timeout": 10000,
                "lazy": True,
                "proxies": ["KR-POOL-ALT", "REJECT"],
            },
        ],
        "rules": [
            "IN-NAME,in-jp,JP-SAFE",
            "IN-NAME,in-kr,KR-SAFE",
            "IN-NAME,in-jp-alt,JP-ALT-SAFE",
            "IN-NAME,in-kr-alt,KR-ALT-SAFE",
            "MATCH,REJECT",
        ],
    }
    return yaml.safe_dump(cfg, sort_keys=False, allow_unicode=True)


def write_status(payload: dict[str, Any]) -> None:
    STATE_PATH.parent.mkdir(parents=True, exist_ok=True)
    tmp = STATE_PATH.with_suffix(".tmp")
    tmp.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    os.chmod(tmp, 0o600)
    os.replace(tmp, STATE_PATH)


def main() -> int:
    import time

    force = "--force" in sys.argv
    if not force and CURRENT_CFG.exists():
        jp_ok, jp_note = _probe_port_healthy(18084, "JP")
        kr_ok, kr_note = _probe_port_healthy(18085, "KR")
        if jp_ok and kr_ok:
            msg = {
                "ts": int(time.time()),
                "action": "SKIPPED_HEALTHY",
                "jp": jp_note,
                "kr": kr_note,
            }
            write_status(msg)
            print(json.dumps(msg, ensure_ascii=False))
            return 0

    buckets = fetch_vpngate_candidates()
    jp_nodes = buckets.get("JP", [])
    kr_nodes = buckets.get("KR", [])
    if len(jp_nodes) < MIN_KEEP_PER_COUNTRY or len(kr_nodes) < MIN_KEEP_PER_COUNTRY:
        msg = {
            "ts": int(time.time()),
            "action": "SKIPPED_LOW_POOL",
            "jp_count": len(jp_nodes),
            "kr_count": len(kr_nodes),
        }
        write_status(msg)
        print(json.dumps(msg, ensure_ascii=False))
        return 0

    yaml_text = build_gateway_yaml(jp_nodes, kr_nodes)
    with tempfile.NamedTemporaryFile("w", suffix=".yaml", delete=False, encoding="utf-8") as tf:
        tf.write(yaml_text)
        tmp_path = tf.name

    proc = subprocess.run(
        [sys.executable, str(APPLY_SCRIPT), tmp_path],
        capture_output=True,
        text=True,
        timeout=60,
    )
    out = (proc.stdout + proc.stderr).strip()
    msg = {
        "ts": int(time.time()),
        "action": out or f"exit_{proc.returncode}",
        "ok": proc.returncode == 0,
        "jp_count": len(jp_nodes),
        "kr_count": len(kr_nodes),
    }
    write_status(msg)
    print(json.dumps(msg, ensure_ascii=False))
    return proc.returncode


if __name__ == "__main__":
    sys.exit(main())
