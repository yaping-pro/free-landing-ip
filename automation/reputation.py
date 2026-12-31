#!/usr/bin/env python3
"""Event-driven, pluggable multi-source IP reputation gate (stdlib only).

Design principles (SRE / VPN hygiene):
1. Orthogonal signals: pair static L1 ASN checks with dynamic L2 abuse /
   residential-proxy JSON APIs (never rely on HTML scraping inside cron).
2. Event-driven caching: query L2 APIs only when the egress IP changes or the
   cache TTL expires, cutting quota burn by >90% on sticky exits.
3. Three-state semantics: CLEAN | TAINTED | UNKNOWN.
   - Risk score 0 is the cleanest score and must never be treated as falsy.
   - UNKNOWN (timeout, 429, missing API key) must never wipe a live exit.
4. Circuit breaker: stop flapping inside a tainted shared pool after
   `max_switches` switches within `window_sec`.
"""

from __future__ import annotations

import argparse
import dataclasses
import json
import os
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any, Literal

RiskVerdict = Literal["CLEAN", "TAINTED", "UNKNOWN"]

DEFAULT_TTL_SEC = 10800  # 3 hours
DEFAULT_TAINT_SCORE = 60
DEFAULT_ABUSE_THRESHOLD = 25
DEFAULT_CB_MAX_SWITCHES = 3
DEFAULT_CB_WINDOW_SEC = 1800  # 30 minutes


def safe_score(value: int | float | None) -> int | float | str:
    """Preserve legitimate 0 scores instead of treating 0 as falsy."""
    return value if value is not None else "UNKNOWN"


def should_query_risk(
    current_ip: str,
    cached_ip: str | None,
    cached_at: int | None,
    ttl_sec: int = DEFAULT_TTL_SEC,
    now_ts: int | None = None,
) -> tuple[bool, str]:
    """Event-driven gate: query L2 APIs only on IP change or TTL expiry."""
    if not current_ip:
        return False, "empty_ip"
    if cached_ip != current_ip:
        return True, "ip_changed"
    if cached_at is None or ttl_sec <= 0:
        return True, "no_valid_cache"
    ts = int(time.time()) if now_ts is None else now_ts
    if (ts - cached_at) >= ttl_sec:
        return True, "cache_expired"
    return False, "cache_hit"


@dataclasses.dataclass
class RiskSignal:
    source: str
    ok: bool
    score: int | float | None = None
    is_proxy: bool | None = None
    is_vpn: bool | None = None
    is_tor: bool | None = None
    is_abuser: bool | None = None
    is_datacenter: bool | None = None
    authoritative: bool = False
    reason: str = ""
    raw_flags: list[str] = dataclasses.field(default_factory=list)


@dataclasses.dataclass
class AggregatedRisk:
    ip: str
    verdict: RiskVerdict
    max_score: int | float | str
    reasons: list[str]
    signals: list[dict[str, Any]]
    checked_at: int


@dataclasses.dataclass
class CircuitBreakerState:
    switch_timestamps: list[int] = dataclasses.field(default_factory=list)
    degraded: bool = False
    reason: str = ""


def update_circuit_breaker(
    state: CircuitBreakerState,
    switched: bool,
    now_ts: int | None = None,
    max_switches: int = DEFAULT_CB_MAX_SWITCHES,
    window_sec: int = DEFAULT_CB_WINDOW_SEC,
) -> CircuitBreakerState:
    """Record switches inside a sliding window and open breaker on thrashing."""
    ts = int(time.time()) if now_ts is None else now_ts
    cutoff = ts - max(1, window_sec)
    recent = [t for t in state.switch_timestamps if t >= cutoff]
    if switched:
        recent.append(ts)

    degraded = len(recent) >= max(1, max_switches)
    reason = f"circuit_open_{len(recent)}_switches_in_{window_sec}s" if degraded else "ok"
    return CircuitBreakerState(switch_timestamps=recent, degraded=degraded, reason=reason)


def parse_abuseipdb(payload: dict[str, Any], abuse_threshold: int = DEFAULT_ABUSE_THRESHOLD) -> RiskSignal:
    data = payload.get("data")
    if not isinstance(data, dict):
        return RiskSignal(source="abuseipdb", ok=False, reason="invalid_payload")
    score = data.get("abuseConfidenceScore")
    reports = int(data.get("totalReports") or 0)
    flags: list[str] = []
    is_abuser = False
    if isinstance(score, (int, float)) and score >= abuse_threshold:
        is_abuser = True
        flags.append(f"abuse_score={score}")
    if reports > 0:
        flags.append(f"reports={reports}")
    return RiskSignal(
        source="abuseipdb",
        ok=True,
        score=score if isinstance(score, (int, float)) else None,
        is_abuser=is_abuser,
        is_tor=bool(data.get("isTor")) if "isTor" in data else None,
        authoritative=True,
        reason=",".join(flags) if flags else "clean",
        raw_flags=flags,
    )


def parse_proxycheck(ip: str, payload: dict[str, Any]) -> RiskSignal:
    status = payload.get("status")
    entry = payload.get(ip)
    if status not in ("ok", "warning") or not isinstance(entry, dict):
        return RiskSignal(source="proxycheck", ok=False, reason=str(status or "invalid_payload"))

    proxy_flag = str(entry.get("proxy", "")).lower() == "yes"
    kind = str(entry.get("type", "")).lower()
    is_vpn = "vpn" in kind
    is_res_proxy = "residential" in kind
    is_dc = "hosting" in kind or "business" in kind and proxy_flag
    risk = entry.get("risk")
    score = risk if isinstance(risk, (int, float)) else None

    flags: list[str] = []
    if proxy_flag:
        flags.append(f"proxy={entry.get('proxy')}")
    if kind:
        flags.append(f"type={entry.get('type')}")
    if score is not None:
        flags.append(f"risk={score}")

    return RiskSignal(
        source="proxycheck",
        ok=True,
        score=score,
        is_proxy=proxy_flag or is_res_proxy,
        is_vpn=is_vpn,
        is_datacenter=is_dc if kind else None,
        reason=",".join(flags) if flags else "clean",
        raw_flags=flags,
    )


def parse_ipapi_is(payload: dict[str, Any]) -> RiskSignal:
    if not isinstance(payload, dict) or "ip" not in payload:
        return RiskSignal(source="ipapi.is", ok=False, reason="invalid_payload")
    is_proxy = bool(payload.get("is_proxy"))
    is_vpn = bool(payload.get("is_vpn"))
    is_tor = bool(payload.get("is_tor"))
    is_abuser = bool(payload.get("is_abuser"))
    is_dc = bool(payload.get("is_datacenter"))

    flags: list[str] = []
    for name, val in (
        ("proxy", is_proxy),
        ("vpn", is_vpn),
        ("tor", is_tor),
        ("abuser", is_abuser),
        ("datacenter", is_dc),
    ):
        if val:
            flags.append(name)

    return RiskSignal(
        source="ipapi.is",
        ok=True,
        is_proxy=is_proxy,
        is_vpn=is_vpn,
        is_tor=is_tor,
        is_abuser=is_abuser,
        is_datacenter=is_dc,
        reason=",".join(flags) if flags else "clean",
        raw_flags=flags,
    )


def aggregate_risk(
    ip: str,
    signals: list[RiskSignal],
    taint_score_threshold: int = DEFAULT_TAINT_SCORE,
    now_ts: int | None = None,
) -> AggregatedRisk:
    """Aggregate orthogonal risk signals into CLEAN | TAINTED | UNKNOWN."""
    ts = int(time.time()) if now_ts is None else now_ts
    usable = [s for s in signals if s.ok]
    if not usable:
        return AggregatedRisk(
            ip=ip,
            verdict="UNKNOWN",
            max_score="UNKNOWN",
            reasons=[f"{s.source}:{s.reason}" for s in signals] or ["no_providers_configured"],
            signals=[dataclasses.asdict(s) for s in signals],
            checked_at=ts,
        )

    reasons: list[str] = []
    numeric_scores: list[int | float] = []
    tainted = False

    for s in usable:
        if s.score is not None:
            numeric_scores.append(s.score)
            if s.score >= taint_score_threshold:
                tainted = True
                reasons.append(f"{s.source}:score={s.score}>={taint_score_threshold}")
        for attr in ("is_proxy", "is_vpn", "is_tor", "is_abuser", "is_datacenter"):
            if getattr(s, attr) is True:
                tainted = True
                reasons.append(f"{s.source}:{attr}=true")

    max_score: int | float | str = max(numeric_scores) if numeric_scores else "UNKNOWN"
    if tainted:
        verdict: RiskVerdict = "TAINTED"
    elif any(s.authoritative for s in usable):
        verdict = "CLEAN"
    else:
        # Field-tested: keyless proxycheck.io / ipapi.is miss freshly tainted
        # residential-proxy IPs (e.g. Scamalytics=92) and even GCP datacenters.
        # Non-authoritative sources may veto (TAINTED), never certify CLEAN alone.
        verdict = "UNKNOWN"
        reasons.append("non_authoritative_sources_only")
    if not reasons:
        reasons = [f"{s.source}:clean" for s in usable]

    return AggregatedRisk(
        ip=ip,
        verdict=verdict,
        max_score=max_score,
        reasons=reasons,
        signals=[dataclasses.asdict(s) for s in signals],
        checked_at=ts,
    )


def _fetch_json(url: str, headers: dict[str, str] | None = None, timeout: int = 6) -> dict[str, Any]:
    req = urllib.request.Request(url, headers={"User-Agent": "free-landing-ip/1.0", **(headers or {})})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


def query_abuseipdb(
    ip: str,
    api_key: str,
    timeout: int = 6,
    abuse_threshold: int = DEFAULT_ABUSE_THRESHOLD,
) -> RiskSignal:
    if not api_key:
        return RiskSignal(source="abuseipdb", ok=False, reason="missing_api_key")
    qs = urllib.parse.urlencode({"ipAddress": ip, "maxAgeInDays": "30"})
    url = f"https://api.abuseipdb.com/api/v2/check?{qs}"
    try:
        payload = _fetch_json(url, headers={"Key": api_key, "Accept": "application/json"}, timeout=timeout)
        return parse_abuseipdb(payload, abuse_threshold=abuse_threshold)
    except (urllib.error.URLError, TimeoutError, json.JSONDecodeError, ValueError) as exc:
        return RiskSignal(source="abuseipdb", ok=False, reason=f"error:{type(exc).__name__}")


def query_proxycheck(ip: str, api_key: str = "", timeout: int = 6) -> RiskSignal:
    params = {"vpn": "1", "asn": "1", "risk": "1"}
    if api_key:
        params["key"] = api_key
    url = f"https://proxycheck.io/v2/{urllib.parse.quote(ip)}?{urllib.parse.urlencode(params)}"
    try:
        payload = _fetch_json(url, timeout=timeout)
        return parse_proxycheck(ip, payload)
    except (urllib.error.URLError, TimeoutError, json.JSONDecodeError, ValueError) as exc:
        return RiskSignal(source="proxycheck", ok=False, reason=f"error:{type(exc).__name__}")


def query_ipapi_is(ip: str, api_key: str = "", timeout: int = 6) -> RiskSignal:
    params = {"q": ip}
    if api_key:
        params["key"] = api_key
    url = f"https://api.ipapi.is/?{urllib.parse.urlencode(params)}"
    try:
        payload = _fetch_json(url, timeout=timeout)
        return parse_ipapi_is(payload)
    except (urllib.error.URLError, TimeoutError, json.JSONDecodeError, ValueError) as exc:
        return RiskSignal(source="ipapi.is", ok=False, reason=f"error:{type(exc).__name__}")


def check_ip_reputation(
    ip: str,
    timeout: int = 6,
    taint_score_threshold: int = DEFAULT_TAINT_SCORE,
    abuse_threshold: int = DEFAULT_ABUSE_THRESHOLD,
) -> AggregatedRisk:
    """Query configured L2 JSON providers and aggregate into a 3-state verdict."""
    signals = [
        query_proxycheck(ip, api_key=os.getenv("PROXYCHECK_API_KEY", ""), timeout=timeout),
        query_ipapi_is(ip, api_key=os.getenv("IPAPI_IS_KEY", ""), timeout=timeout),
    ]
    abuse_key = os.getenv("ABUSEIPDB_API_KEY", "")
    if abuse_key:
        signals.append(
            query_abuseipdb(ip, api_key=abuse_key, timeout=timeout, abuse_threshold=abuse_threshold)
        )
    return aggregate_risk(ip, signals, taint_score_threshold=taint_score_threshold)


def _load_cache(path: Path | None) -> dict[str, Any]:
    if not path or not path.exists():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, json.JSONDecodeError):
        return {}


def _save_cache(path: Path | None, payload: dict[str, Any]) -> None:
    if not path:
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    os.replace(tmp, path)


def main() -> int:
    parser = argparse.ArgumentParser(description="Event-driven multi-source IP reputation check")
    parser.add_argument("ip", help="Egress IP address to evaluate")
    parser.add_argument("--cache-file", type=Path, default=None, help="Optional JSON cache path")
    parser.add_argument("--ttl", type=int, default=int(os.getenv("FLIP_RISK_CACHE_TTL_SECONDS", DEFAULT_TTL_SEC)))
    parser.add_argument(
        "--taint-score",
        type=int,
        default=int(os.getenv("FLIP_TAINT_SCORE_THRESHOLD", DEFAULT_TAINT_SCORE)),
    )
    parser.add_argument("--timeout", type=int, default=int(os.getenv("FLIP_TIMEOUT_SECONDS", 6)))
    parser.add_argument("--force", action="store_true", help="Bypass cache and query providers live")
    parser.add_argument("--json", action="store_true", help="Output structured JSON")
    args = parser.parse_args()

    cache = _load_cache(args.cache_file)
    need_query, reason = (
        (True, "forced")
        if args.force
        else should_query_risk(
            args.ip,
            cache.get("ip"),
            cache.get("checked_at"),
            ttl_sec=args.ttl,
        )
    )

    if need_query:
        result = dataclasses.asdict(
            check_ip_reputation(
                args.ip,
                timeout=args.timeout,
                taint_score_threshold=args.taint_score,
            )
        )
        result["cache_reason"] = reason
        _save_cache(args.cache_file, result)
    else:
        result = {**cache, "cache_reason": reason}

    if args.json:
        print(json.dumps(result, indent=2, ensure_ascii=False))
    else:
        print(
            f"ip={result['ip']} verdict={result['verdict']} max_score={result['max_score']} "
            f"cache={result['cache_reason']} reasons={','.join(result.get('reasons', []))}"
        )
    return 0 if result["verdict"] != "TAINTED" else 2


if __name__ == "__main__":
    sys.exit(main())
