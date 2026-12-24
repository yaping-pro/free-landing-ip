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


def safe_score(value: int | float | None) -> int | float | str:
    """Preserve legitimate 0 scores instead of treating 0 as falsy."""
    return value if value is not None else "UNKNOWN"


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
