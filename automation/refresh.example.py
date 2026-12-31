#!/usr/bin/env python3
"""Adapter-based refresh & hysteresis skeleton for free-landing-ip.

Design principles:
- Probe measurement path BEFORE scoring candidates (fail loudly, never wipe live exits).
- Never use `score or 99` (score 0 is the cleanest score!).
- Route A (URnetwork): sticky rebind with consecutive-failure hysteresis.
- Route B (VPN Gate): post-connect geo/hosting gate + min_keep=1 guard.
- Route C (ProxyIP): isolated high-churn pool for CF fallback only.
- Atomic config write + validation gate + rollback (stubbed until VPS soak test).
"""

from __future__ import annotations

import dataclasses
import hashlib
import json
import os
import sys
import time
from pathlib import Path
from typing import Literal, Protocol

ExitVerdict = Literal[
    "RESIDENTIAL_VERIFIED",
    "NON_HOSTING_UNKNOWN",
    "SUSPECT_ISP",
    "HOSTING",
    "DOWN",
]

ApplyAction = Literal["NO_CHANGE_SKIP", "HOT_RELOAD", "RESTART"]

CONTROL_PLANE_KEYS = (
    "port",
    "socks-port",
    "redir-port",
    "tproxy-port",
    "mixed-port",
    "bind-address",
    "external-controller",
    "secret",
    "listeners",
)


def safe_score(value: int | float | None) -> int | float | str:
    """Preserve legitimate 0 scores instead of treating 0 as falsy."""
    return value if value is not None else "UNKNOWN"


def is_risk_cache_fresh(cached_at: int | None, ttl_sec: int = 10800, now_ts: int | None = None) -> bool:
    """Return True if a cached IP risk score is still within TTL."""
    if cached_at is None or ttl_sec <= 0:
        return False
    ts = int(time.time()) if now_ts is None else now_ts
    return (ts - cached_at) < ttl_sec


def should_switch_node(
    current_healthy: bool,
    consecutive_failures: int,
    fail_threshold: int,
    current_score: int | float | None,
    candidate_score: int | float | None,
    switch_gap: int | float = 20,
) -> tuple[bool, str]:
    """Hysteresis gate preventing flapping between similar residential exits.

    Lower risk score is better (`0` is the cleanest score and must never be falsy).
    """
    if not current_healthy:
        if consecutive_failures >= max(1, fail_threshold):
            return True, "consecutive_failures_reached"
        return False, "waiting_for_failure_threshold"

    if current_score is None or candidate_score is None:
        return False, "keep_healthy_unknown_score"

    improvement = current_score - candidate_score
    if improvement >= switch_gap:
        return True, f"risk_score_improved_by_{improvement}"
    return False, "below_switch_gap"


def _control_plane_digest(config_text: str) -> str:
    """Extract top-level control-plane lines (ports, bind, controller, secret, listeners)."""
    lines = config_text.splitlines()
    captured: list[str] = []
    in_control_block = False
    for raw in lines:
        if raw and not raw.startswith((" ", "\t", "#")) and ":" in raw:
            key = raw.split(":", 1)[0].strip()
            in_control_block = key in CONTROL_PLANE_KEYS
            if in_control_block:
                captured.append(raw.rstrip())
            continue
        if in_control_block:
            captured.append(raw.rstrip())
    return hashlib.sha256("\n".join(captured).encode("utf-8")).hexdigest()


def plan_apply_action(prev_config: str, next_config: str) -> ApplyAction:
    """Decide whether to skip, hot-reload data plane, or restart the container."""
    prev_hash = hashlib.sha256(prev_config.encode("utf-8")).hexdigest()
    next_hash = hashlib.sha256(next_config.encode("utf-8")).hexdigest()
    if prev_hash == next_hash:
        return "NO_CHANGE_SKIP"
    if _control_plane_digest(prev_config) == _control_plane_digest(next_config):
        return "HOT_RELOAD"
    return "RESTART"


def classify_exit(
    hosting: bool,
    asn: int | None,
    residential_asns: set[int],
    suspect_isp: bool = False,
) -> ExitVerdict:
    """5-tier exit classification avoiding false kills on small residential ISPs."""
    if hosting:
        return "HOSTING"
    if suspect_isp:
        return "SUSPECT_ISP"
    if asn is not None and asn in residential_asns:
        return "RESIDENTIAL_VERIFIED"
    return "NON_HOSTING_UNKNOWN"


def evaluate_exit_gate(
    l1_verdict: ExitVerdict,
    l2_risk_verdict: Literal["CLEAN", "TAINTED", "UNKNOWN"],
    circuit_open: bool = False,
    tier: Literal["tier0", "tier1", "tier2"] = "tier1",
) -> tuple[Literal["KEEP", "SWITCH", "FAIL_CLOSED"], str]:
    """Combine L1 ASN classification, L2 3-state risk verdict, and circuit state.

    - Tier 0 (high-value accounts): fail-closed on TAINTED or circuit_open.
    - Tier 1 (daily AI/X/Google): switch on TAINTED unless circuit breaker is open;
      never drop a live exit solely on L2 UNKNOWN.
    - Tier 2 (disposable browsing): keep any reachable non-DOWN exit.
    """
    if l1_verdict == "DOWN":
        return ("FAIL_CLOSED" if tier == "tier0" else "SWITCH"), "l1_down"
    if tier == "tier2":
        return "KEEP", "tier2_best_effort"
    if l1_verdict == "HOSTING":
        if circuit_open:
            return ("FAIL_CLOSED" if tier == "tier0" else "KEEP"), "hosting_but_circuit_open"
        return ("FAIL_CLOSED" if tier == "tier0" else "SWITCH"), "l1_hosting"
    if l2_risk_verdict == "TAINTED":
        if circuit_open:
            return ("FAIL_CLOSED" if tier == "tier0" else "KEEP"), "tainted_but_circuit_open"
        return ("FAIL_CLOSED" if tier == "tier0" else "SWITCH"), "l2_tainted"
    if l2_risk_verdict == "UNKNOWN":
        return "KEEP", "l2_unknown_keep_live_exit"
    return "KEEP", "clean"


@dataclasses.dataclass
class ExitStatus:
    adapter: str
    healthy: bool
    verdict: ExitVerdict = "DOWN"
    asn: str = "UNKNOWN"
    consecutive_failures: int = 0
    country: str = "UNKNOWN"
    hosting: bool | None = None
    risk_score: int | float | str = "UNKNOWN"
    reason: str = ""
    updated_at: int = dataclasses.field(default_factory=lambda: int(time.time()))


class ProviderAdapter(Protocol):
    name: str

    def probe_current(self) -> ExitStatus: ...

    def should_refresh(self, status: ExitStatus, fail_threshold: int) -> bool: ...


class UrnetworkAdapter:
    name = "route-a-urnetwork"

    def probe_current(self) -> ExitStatus:
        return ExitStatus(adapter=self.name, healthy=False, reason="skeleton_not_bound")

    def should_refresh(self, status: ExitStatus, fail_threshold: int) -> bool:
        return (not status.healthy) and status.consecutive_failures >= fail_threshold


class VpnGateAdapter:
    name = "route-b-vpngate"

    def __init__(self, min_keep: int = 1) -> None:
        self.min_keep = max(1, min_keep)

    def probe_current(self) -> ExitStatus:
        return ExitStatus(adapter=self.name, healthy=False, reason="skeleton_not_bound")

    def should_refresh(self, status: ExitStatus, fail_threshold: int) -> bool:
        return (not status.healthy) and status.consecutive_failures >= fail_threshold


class ProxyIpAdapter:
    name = "route-c-proxyip"

    def probe_current(self) -> ExitStatus:
        return ExitStatus(adapter=self.name, healthy=False, reason="skeleton_not_bound")

    def should_refresh(self, status: ExitStatus, fail_threshold: int) -> bool:
        return (not status.healthy) and status.consecutive_failures >= fail_threshold


def atomic_write_json(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    os.replace(tmp, path)


def main() -> int:
    fail_threshold = int(os.getenv("FLIP_FAIL_THRESHOLD", "3"))
    state_dir = Path(os.getenv("FLIP_STATE_DIR", Path.home() / ".local" / "state" / "free-landing-ip"))
    adapters: list[ProviderAdapter] = [
        UrnetworkAdapter(),
        VpnGateAdapter(min_keep=int(os.getenv("VPNGATE_MIN_KEEP", "1"))),
        ProxyIpAdapter(),
    ]

    snapshot = {
        "schema_version": 1,
        "fail_threshold": fail_threshold,
        "adapters": [
            dataclasses.asdict(a.probe_current())
            for a in adapters
        ],
    }

    if "--dry-run" in sys.argv:
        print(json.dumps(snapshot, indent=2, ensure_ascii=False))
        return 0

    atomic_write_json(state_dir / "status.json", snapshot)
    print(f"Wrote skeleton status to {state_dir / 'status.json'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
