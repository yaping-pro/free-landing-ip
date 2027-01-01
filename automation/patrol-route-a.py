#!/usr/bin/env python3
"""Hardened Route A (URnetwork) exit patrol & sidecar updater.

Improvements over legacy patrol.py:
- Decoupled sidecar mode: updates a dedicated loopback/Tailscale mihomo sidecar
  (`flip-route-a-mihomo.service`) instead of restarting the primary entry sing-box.
- Event-driven L2 reputation checks via `reputation.py` (3-state: CLEAN/TAINTED/UNKNOWN).
- Sliding-window CircuitBreaker (stops flapping when the shared pool is tainted).
- Self-healing rollback on failed repin: restores the previous `pinned_provider_id`
  when candidate probing hits budget or URnetwork's 5-proxies/min rate limit.
- Residential-first US city list avoiding Ashburn datacenter concentration.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any

import yaml

sys.path.insert(0, str(Path(__file__).resolve().parent))
import reputation as rep

API_BASE = "https://api.bringyour.com"
ENV_PATH = Path(os.getenv("FLIP_ENV_PATH", "/home/steven/.config/free-landing-ip/env"))
ASN_DB_PATH = Path(os.getenv("FLIP_ASN_DB_PATH", "/usr/local/lib/free-landing-ip/residential-asns.json"))
STATE_PATH = Path(os.getenv("FLIP_STATE_PATH", "/var/lib/free-landing-ip/patrol-status.json"))
TRIED_PATH = Path(os.getenv("FLIP_TRIED_PATH", "/var/lib/free-landing-ip/tried-providers.json"))
RISK_CACHE_PATH = Path(os.getenv("FLIP_RISK_CACHE_PATH", "/var/lib/free-landing-ip/risk-cache.json"))
CB_PATH = Path(os.getenv("FLIP_CB_PATH", "/var/lib/free-landing-ip/route-a-cb.json"))

SIDECAR_CFG = Path(os.getenv("FLIP_ROUTE_A_CFG", "/etc/free-landing-ip/route-a-gateway.yaml"))
SIDECAR_SERVICE = os.getenv("FLIP_ROUTE_A_SERVICE", "flip-route-a-mihomo.service")
BIND_ADDR = os.getenv("FLIP_ROUTE_A_BIND_ADDR", "100.78.156.67")
LISTEN_PORT = int(os.getenv("FLIP_ROUTE_A_LISTEN_PORT", "18081"))
MIHOMO_BIN = os.getenv("FLIP_MIHOMO_BIN", "/usr/local/bin/mihomo")

MAX_HISTORY = 20
MAX_PROBES_PER_RUN = 3  # URnetwork free plan allows 5 new proxies / min
REPIN_THRESHOLD = 2

US_CITIES = (
    "Austin", "Minneapolis", "San Diego", "Denver",
    "Portland", "Pittsburgh", "Salt Lake City", "Sacramento",
    "Detroit", "Columbus", "Phoenix", "Tampa",
    "Raleigh", "Charlotte", "Nashville", "Indianapolis",
)

DIRTY_ISP_KEYWORDS = (
    "3xk tech", "digitalocean", "ovh", "hetzner", "linode",
    "vultr", "amazon", "aws", "google", "oracle", "m247",
    "choopa", "contabo", "leaseweb", "datacamp", "routerhosting",
    "hostpapa", "bytefilter", "serverius", "tzulo", "psychz",
    "akamai", "snaju", "thordata", "dataimpulse",
)


def load_env() -> dict[str, str]:
    env: dict[str, str] = {}
    if not ENV_PATH.exists():
        return env
    for line in ENV_PATH.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            k, v = line.split("=", 1)
            env[k] = v
    return env


def save_env(env: dict[str, str]) -> None:
    ENV_PATH.parent.mkdir(parents=True, exist_ok=True)
    lines = [
        "# Managed locally - chmod 600 - NEVER commit",
        *[f"{k}={v}" for k, v in env.items()],
        "",
    ]
    tmp = ENV_PATH.with_suffix(".tmp")
    tmp.write_text("\n".join(lines), encoding="utf-8")
    try:
        shutil.chown(tmp, user="steven", group="steven")
    except LookupError:
        pass
    os.chmod(tmp, 0o600)
    os.replace(tmp, ENV_PATH)


def load_json(path: Path, default: Any) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return default


def atomic_write_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    os.chmod(tmp, 0o600)
    os.replace(tmp, path)


def load_residential_asns(path: Path = ASN_DB_PATH) -> tuple[set[int], str]:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        asns = {
            int(a["asn"])
            for c in data.get("countries", [])
            for a in c.get("asns", [])
            if "asn" in a
        }
        return asns, str(data.get("snapshotDate", "UNKNOWN"))
    except Exception:
        return set(), "MISSING"


def parse_asn(as_field: str) -> int | None:
    m = re.match(r"^\s*AS(\d+)\b", as_field or "", flags=re.IGNORECASE)
    return int(m.group(1)) if m else None


def redact_ip(ip: str) -> str:
    parts = (ip or "").split(".")
    return f"{parts[0]}.{parts[1]}.x.x" if len(parts) == 4 else "REDACTED"


def classify_exit(hosting: bool, isp: str, asn: int | None, residential_asns: set[int]) -> str:
    if hosting:
        return "HOSTING"
    isp_low = (isp or "").lower()
    if any(kw in isp_low for kw in DIRTY_ISP_KEYWORDS):
        return "SUSPECT_ISP"
    if asn is not None and asn in residential_asns:
        return "RESIDENTIAL_VERIFIED"
    return "NON_HOSTING_UNKNOWN"


def probe_proxy(proxy_url: str, residential_asns: set[int], timeout: int = 12) -> dict[str, Any]:
    p = subprocess.run(
        [
            "curl", "-fsS", "--max-time", str(timeout), "-x", proxy_url,
            "http://ip-api.com/json/?fields=status,countryCode,city,isp,as,hosting,query",
        ],
        capture_output=True, text=True,
    )
    if p.returncode != 0:
        return {"ok": False, "status": "DOWN", "error": (p.stderr or f"exit_{p.returncode}").strip()[:120]}
    try:
        d = json.loads(p.stdout)
    except json.JSONDecodeError:
        return {"ok": False, "status": "DOWN", "error": "invalid_json"}
    if d.get("status") != "success":
        return {"ok": False, "status": "DOWN", "error": "ip_api_failed"}

    hosting = bool(d.get("hosting"))
    isp = str(d.get("isp") or "UNKNOWN").strip()
    asn_num = parse_asn(str(d.get("as") or ""))
    asn_label = f"AS{asn_num}" if asn_num is not None else "UNKNOWN"
    verdict = classify_exit(hosting, isp, asn_num, residential_asns)
    ip = str(d.get("query") or "")
    return {
        "ok": True,
        "status": verdict,
        "country": str(d.get("countryCode") or "UNKNOWN"),
        "city": str(d.get("city") or "UNKNOWN"),
        "asn": asn_label,
        "isp": isp,
        "hosting": hosting,
        "ip": ip,
        "ip_redacted": redact_ip(ip),
    }


def ur_api(path: str, token: str, body: dict | None = None, method: str = "POST") -> dict[str, Any]:
    data = json.dumps(body).encode("utf-8") if body is not None else None
    req = urllib.request.Request(
        API_BASE + path,
        data=data,
        method=method,
        headers={
            "Authorization": "Bearer " + token,
            "Content-Type": "application/json",
            "Accept": "application/json",
        },
    )
    with urllib.request.urlopen(req, timeout=20) as resp:
        return json.loads(resp.read().decode("utf-8"))


def list_proxies(token: str) -> list[dict[str, Any]]:
    r = ur_api("/network/proxies", token, None, method="GET")
    return r.get("proxies") or r.get("clients") or []


def remove_all_proxies(token: str) -> None:
    for p in list_proxies(token):
        cid = p.get("client_id")
        if cid:
            try:
                ur_api("/network/remove-client", token, {"client_id": cid})
            except Exception:
                pass


def create_pinned_proxy(token: str, provider_client_id: str) -> tuple[dict[str, Any], str]:
    body = {
        "proxy_config": {
            "initial_device_state": {
                "location": {
                    "connect_location_id": {"client_id": provider_client_id}
                }
            }
        }
    }
    r = ur_api("/network/auth-client", token, body)
    if r.get("error"):
        err = r["error"]
        msg = str(err.get("message") or err) if isinstance(err, dict) else str(err)
        return {}, msg
    pcr = r.get("proxy_config_result") or {}
    if isinstance(pcr, dict):
        if pcr.get("proxy_client"):
            return pcr["proxy_client"], ""
        if pcr.get("https_proxy_url") or pcr.get("proxy_host"):
            return pcr, ""
    return r.get("proxy_client") or {}, ""


def extract_https_proxy(pc: dict[str, Any]) -> tuple[str, str, int]:
    url = str(pc.get("https_proxy_url") or "")
    if url:
        u = urllib.parse.urlparse(url)
        if u.hostname:
            return url, u.hostname, int(u.port or pc.get("https_proxy_port") or 7119)
    host = str(pc.get("proxy_host") or "")
    tok = str(pc.get("auth_token") or "").lower()
    port = int(pc.get("https_proxy_port") or 7119)
    if host and tok:
        full_host = f"{tok}.{host}"
        return f"https://{full_host}:{port}", full_host, port
    return "", "", 0


def enumerate_us_candidates(token: str, exclude_ids: set[str]) -> list[str]:
    found: list[str] = []
    seen = set(exclude_ids)
    for city in US_CITIES:
        try:
            lr = ur_api("/network/find-provider-locations", token, {"query": city})
            locs = [
                l for l in (lr.get("locations") or [])
                if l.get("location_type") == "city" and str(l.get("name") or "").lower() == city.lower()
            ]
            if not locs:
                continue
            pr = ur_api(
                "/network/find-providers2",
                token,
                {"specs": [{"location_id": locs[0]["location_id"]}], "count": 10, "rank_mode": "quality"},
            )
            for p in pr.get("providers") or []:
                cid = p.get("client_id")
                if cid and cid not in seen:
                    seen.add(cid)
                    found.append(cid)
        except Exception:
            continue
        if len(found) >= 24:
            break
    return found


def build_sidecar_yaml(host: str, port: int) -> bytes:
    cfg = {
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
            {
                "name": "in-route-a",
                "type": "mixed",
                "port": LISTEN_PORT,
                "listen": BIND_ADDR,
            }
        ],
        "proxies": [
            {
                "name": "urnetwork-us",
                "type": "http",
                "server": host,
                "port": int(port),
                "tls": True,
                "sni": host,
            }
        ],
        "rules": [
            "IN-NAME,in-route-a,urnetwork-us",
            "MATCH,REJECT",
        ],
    }
    return yaml.safe_dump(cfg, sort_keys=False, allow_unicode=True).encode("utf-8")


def apply_sidecar_route_a(host: str, port: int) -> bool:
    new_bytes = build_sidecar_yaml(host, port)
    old_bytes = SIDECAR_CFG.read_bytes() if SIDECAR_CFG.exists() else b""
    if hashlib.sha256(new_bytes).hexdigest() == hashlib.sha256(old_bytes).hexdigest():
        return True

    SIDECAR_CFG.parent.mkdir(parents=True, exist_ok=True)
    tmp = SIDECAR_CFG.with_suffix(".yaml.tmp")
    tmp.write_bytes(new_bytes)
    os.chmod(tmp, 0o600)
    chk = subprocess.run([MIHOMO_BIN, "-t", "-f", str(tmp)], capture_output=True, text=True, timeout=15)
    if chk.returncode != 0:
        tmp.unlink(missing_ok=True)
        return False
    os.replace(tmp, SIDECAR_CFG)
    rl = subprocess.run(["systemctl", "restart", SIDECAR_SERVICE], capture_output=True, text=True)
    return rl.returncode == 0


def evaluate_l2_risk(ip: str, env: dict[str, str]) -> dict[str, Any]:
    if not ip:
        return {"verdict": "UNKNOWN", "max_score": "UNKNOWN", "cache_reason": "empty_ip", "reasons": ["empty_ip"]}
    for k in ("ABUSEIPDB_API_KEY", "PROXYCHECK_API_KEY", "IPAPI_IS_KEY"):
        if env.get(k):
            os.environ[k] = env[k]
    ttl = int(env.get("FLIP_RISK_CACHE_TTL_SECONDS") or rep.DEFAULT_TTL_SEC)
    taint_score = int(env.get("FLIP_TAINT_SCORE_THRESHOLD") or rep.DEFAULT_TAINT_SCORE)
    cache = load_json(RISK_CACHE_PATH, {})
    if not isinstance(cache, dict):
        cache = {}
    need_q, cache_reason = rep.should_query_risk(ip, cache.get("ip"), cache.get("checked_at"), ttl_sec=ttl)
    if need_q:
        res = rep.check_ip_reputation(ip, timeout=6, taint_score_threshold=taint_score)
        payload = {
            "ip": res.ip,
            "verdict": res.verdict,
            "max_score": res.max_score,
            "reasons": res.reasons,
            "checked_at": res.checked_at,
        }
        atomic_write_json(RISK_CACHE_PATH, payload)
        return {
            "verdict": payload["verdict"],
            "max_score": payload["max_score"],
            "cache_reason": cache_reason,
            "reasons": payload["reasons"],
        }
    return {
        "verdict": cache.get("verdict", "UNKNOWN"),
        "max_score": cache.get("max_score", "UNKNOWN"),
        "cache_reason": cache_reason,
        "reasons": cache.get("reasons", []),
    }


def _restore_provider(env: dict[str, str], token: str, prev_cid: str) -> bool:
    if not prev_cid:
        return False
    try:
        remove_all_proxies(token)
        pc, err = create_pinned_proxy(token, prev_cid)
        if err:
            return False
        url, host, port = extract_https_proxy(pc)
        if not url:
            return False
        env["URNETWORK_PROXY_URL"] = url
        env["URNETWORK_PROXY_HOST"] = host
        env["URNETWORK_PROXY_PORT"] = str(port)
        env["URNETWORK_PINNED_PROVIDER_ID"] = prev_cid
        save_env(env)
        return apply_sidecar_route_a(host, port)
    except Exception:
        return False


def repin_to_clean_us(
    env: dict[str, str],
    token: str,
    residential_asns: set[int],
    prev_cid: str,
) -> tuple[dict[str, Any] | None, str]:
    tried_list = load_json(TRIED_PATH, [])
    if not isinstance(tried_list, list):
        tried_list = []
    if prev_cid and prev_cid not in tried_list:
        tried_list.append(prev_cid)
    exclude = set(tried_list[-150:])
    cands = enumerate_us_candidates(token, exclude)
    if not cands:
        exclude = {prev_cid} if prev_cid else set()
        tried_list = [prev_cid] if prev_cid else []
        cands = enumerate_us_candidates(token, exclude)

    rate_limited = False
    for cid in cands[:MAX_PROBES_PER_RUN]:
        tried_list.append(cid)
        try:
            remove_all_proxies(token)
            pc, err = create_pinned_proxy(token, cid)
            if err:
                if "limit" in err.lower():
                    rate_limited = True
                    break
                continue
            url, host, port = extract_https_proxy(pc)
            if not url:
                continue
        except Exception:
            continue

        time.sleep(1.5)
        res = probe_proxy(url, residential_asns, timeout=14)
        if res.get("ok") and res.get("country") == "US" and res.get("status") == "RESIDENTIAL_VERIFIED":
            l2 = evaluate_l2_risk(res.get("ip", ""), env)
            if l2.get("verdict") == "TAINTED":
                continue
            env["URNETWORK_PROXY_URL"] = url
            env["URNETWORK_PROXY_HOST"] = host
            env["URNETWORK_PROXY_PORT"] = str(port)
            env["URNETWORK_PINNED_PROVIDER_ID"] = cid
            save_env(env)
            ok = apply_sidecar_route_a(host, port)
            atomic_write_json(TRIED_PATH, tried_list[-200:])
            res["pinned_provider_id"] = cid
            res["sidecar_updated"] = ok
            res["l2_risk"] = l2
            return res, "PINNED_RESIDENTIAL"

    atomic_write_json(TRIED_PATH, tried_list[-200:])
    restored = _restore_provider(env, token, prev_cid)
    suffix = "RATE_LIMITED" if rate_limited else "NO_CLEAN_RESIDENTIAL"
    return None, f"{suffix}_{'RESTORED_PREV' if restored else 'RESTORE_FAILED'}"


def main() -> int:
    force_repin = "--repin" in sys.argv
    sync_only = "--sync-only" in sys.argv
    env = load_env()
    residential_asns, asn_snapshot = load_residential_asns()
    prev = load_json(STATE_PATH, {"consecutive_failures": 0, "history": []})
    history = prev.get("history", []) if isinstance(prev.get("history"), list) else []
    ts = int(time.time())

    host = env.get("URNETWORK_PROXY_HOST", "")
    port = int(env.get("URNETWORK_PROXY_PORT") or 0)
    if host and port:
        apply_sidecar_route_a(host, port)
    if sync_only:
        print(json.dumps({"ts": ts, "action": "SYNC_ONLY_OK", "bind": f"{BIND_ADDR}:{LISTEN_PORT}"}))
        return 0

    proxy_url = env.get("URNETWORK_PROXY_URL", "")
    token = env.get("URNETWORK_API_KEY", "")
    probe = probe_proxy(proxy_url, residential_asns) if proxy_url else {"ok": False, "status": "NO_CONFIG"}
    verdict = probe.get("status", "DOWN")

    l2_risk = evaluate_l2_risk(probe.get("ip", ""), env) if probe.get("ok") else {
        "verdict": "UNKNOWN", "max_score": "UNKNOWN", "cache_reason": "probe_down", "reasons": ["probe_down"]
    }
    l2_tainted = l2_risk.get("verdict") == "TAINTED"

    # Load and evaluate circuit breaker (sliding window: default max 2 switches / 1800s)
    cb_raw = load_json(CB_PATH, {})
    cb_state = rep.CircuitBreakerState(
        switch_timestamps=list(cb_raw.get("switch_timestamps", [])) if isinstance(cb_raw, dict) else [],
        degraded=bool(cb_raw.get("degraded", False)) if isinstance(cb_raw, dict) else False,
        reason=str(cb_raw.get("reason", "")) if isinstance(cb_raw, dict) else "",
    )
    max_sw = int(env.get("FLIP_CB_MAX_SWITCHES") or 2)
    win_sec = int(env.get("FLIP_CB_WINDOW_SECONDS") or rep.DEFAULT_CB_WINDOW_SEC)
    cb_state = rep.update_circuit_breaker(cb_state, switched=False, now_ts=ts, max_switches=max_sw, window_sec=win_sec)

    healthy_l1 = verdict == "RESIDENTIAL_VERIFIED"
    # Never thrash on NON_HOSTING_UNKNOWN while reachable unless explicitly TAINTED or DOWN
    needs_switch = (verdict in ("DOWN", "HOSTING", "SUSPECT_ISP")) or l2_tainted
    consec = 0 if (not needs_switch and healthy_l1) else (prev.get("consecutive_failures", 0) + 1 if needs_switch else 0)

    repin_action = "SKIPPED"
    should_repin = bool(token) and (force_repin or (needs_switch and consec >= REPIN_THRESHOLD))
    if should_repin and cb_state.degraded and not force_repin:
        repin_action = f"CIRCUIT_OPEN:{cb_state.reason}"
    elif should_repin:
        prev_cid = env.get("URNETWORK_PINNED_PROVIDER_ID", "")
        new_res, repin_action = repin_to_clean_us(env, token, residential_asns, prev_cid)
        cb_state = rep.update_circuit_breaker(
            cb_state,
            switched=bool(new_res),
            now_ts=ts,
            max_switches=max_sw,
            window_sec=win_sec,
        )
        if new_res:
            probe = new_res
            verdict = new_res.get("status", verdict)
            l2_risk = new_res.get("l2_risk", l2_risk)
            consec = 0

    atomic_write_json(
        CB_PATH,
        {
            "switch_timestamps": cb_state.switch_timestamps,
            "degraded": cb_state.degraded,
            "reason": cb_state.reason,
        },
    )

    status = {
        "ts": ts,
        "status": verdict,
        "country": probe.get("country", "UNKNOWN"),
        "city": probe.get("city", "UNKNOWN"),
        "asn": probe.get("asn", "UNKNOWN"),
        "isp": probe.get("isp", ""),
        "hosting": probe.get("hosting"),
        "ip_redacted": probe.get("ip_redacted", ""),
        "l2_risk": l2_risk,
        "circuit_breaker": {"degraded": cb_state.degraded, "reason": cb_state.reason},
        "pinned_provider_id": env.get("URNETWORK_PINNED_PROVIDER_ID", ""),
        "repin_action": repin_action,
        "asn_db_count": len(residential_asns),
        "asn_db_snapshot": asn_snapshot,
        "consecutive_failures": consec,
        "prev_ip_redacted": prev.get("ip_redacted"),
        "drifted": bool(prev.get("ip_redacted") and probe.get("ip_redacted") and prev.get("ip_redacted") != probe.get("ip_redacted")),
        "history": (history + [{
            "ts": ts,
            "status": verdict,
            "asn": probe.get("asn", "UNKNOWN"),
            "isp": probe.get("isp", ""),
            "ip_redacted": probe.get("ip_redacted", ""),
            "repin_action": repin_action,
        }])[-MAX_HISTORY:],
    }
    atomic_write_json(STATE_PATH, status)
    print(json.dumps({k: v for k, v in status.items() if k != "history"}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
