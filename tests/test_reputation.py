"""Offline unit tests for automation/reputation.py and tiered exit gates."""

from __future__ import annotations

import importlib.util
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def _load(name: str, rel_path: str):
    spec = importlib.util.spec_from_file_location(name, ROOT / rel_path)
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


rep = _load("reputation", "automation/reputation.py")
refresh = _load("refresh_example", "automation/refresh.example.py")


class TestReputationGate(unittest.TestCase):
    def test_event_driven_cache_invalidates_on_ip_change(self) -> None:
        self.assertEqual(rep.should_query_risk("1.1.1.1", "1.1.1.1", 1000, ttl_sec=3600, now_ts=2000), (False, "cache_hit"))
        self.assertEqual(rep.should_query_risk("2.2.2.2", "1.1.1.1", 1000, ttl_sec=3600, now_ts=2000), (True, "ip_changed"))
        self.assertEqual(rep.should_query_risk("1.1.1.1", "1.1.1.1", 1000, ttl_sec=3600, now_ts=4600), (True, "cache_expired"))
        self.assertEqual(rep.should_query_risk("1.1.1.1", "1.1.1.1", None, ttl_sec=3600, now_ts=2000), (True, "no_valid_cache"))

    def test_safe_score_preserves_zero(self) -> None:
        self.assertEqual(rep.safe_score(0), 0)
        self.assertEqual(rep.safe_score(None), "UNKNOWN")

    def test_aggregate_three_states(self) -> None:
        ip = "24.161.41.191"
        # All failed -> UNKNOWN (must never masquerade as CLEAN or 99)
        unk = rep.aggregate_risk(ip, [rep.RiskSignal(source="proxycheck", ok=False, reason="timeout")])
        self.assertEqual(unk.verdict, "UNKNOWN")
        self.assertEqual(unk.max_score, "UNKNOWN")

        # Score 0 from an authoritative source and no proxy flags -> CLEAN
        clean = rep.aggregate_risk(
            ip,
            [rep.RiskSignal(source="abuseipdb", ok=True, score=0, is_proxy=False, is_vpn=False, authoritative=True)],
        )
        self.assertEqual(clean.verdict, "CLEAN")
        self.assertEqual(clean.max_score, 0)

        # Keyless non-authoritative sources returning clean must stay UNKNOWN
        weak_only = rep.aggregate_risk(
            ip,
            [
                rep.RiskSignal(source="proxycheck", ok=True, score=0, is_proxy=False, authoritative=False),
                rep.RiskSignal(source="ipapi.is", ok=True, is_proxy=False, authoritative=False),
            ],
        )
        self.assertEqual(weak_only.verdict, "UNKNOWN")
        self.assertIn("non_authoritative_sources_only", weak_only.reasons)

        # Real residential IP tainted by proxy/abuse -> TAINTED (even from weak source)
        tainted = rep.aggregate_risk(
            ip,
            [
                rep.RiskSignal(source="ipapi.is", ok=True, is_datacenter=False, is_proxy=True),
                rep.RiskSignal(source="abuseipdb", ok=True, score=3, is_abuser=False),
            ],
        )
        self.assertEqual(tainted.verdict, "TAINTED")
        self.assertTrue(any("ipapi.is:is_proxy=true" in r for r in tainted.reasons))

    def test_provider_parsers(self) -> None:
        ip = "24.161.41.191"
        pc = rep.parse_proxycheck(
            ip,
            {"status": "ok", ip: {"proxy": "yes", "type": "Residential", "risk": 66}},
        )
        self.assertTrue(pc.ok)
        self.assertTrue(pc.is_proxy)
        self.assertEqual(pc.score, 66)

        ipapi = rep.parse_ipapi_is({"ip": ip, "is_datacenter": False, "is_proxy": True, "is_vpn": False, "is_tor": False, "is_abuser": True})
        self.assertTrue(ipapi.ok)
        self.assertTrue(ipapi.is_proxy)
        self.assertTrue(ipapi.is_abuser)
        self.assertFalse(ipapi.is_datacenter)

        ab = rep.parse_abuseipdb({"data": {"abuseConfidenceScore": 25, "totalReports": 2, "isTor": False}}, abuse_threshold=25)
        self.assertTrue(ab.ok)
        self.assertTrue(ab.is_abuser)
        self.assertEqual(ab.score, 25)

    def test_circuit_breaker_opens_and_recovers(self) -> None:
        st = rep.CircuitBreakerState()
        st = rep.update_circuit_breaker(st, switched=True, now_ts=100, max_switches=3, window_sec=1800)
        st = rep.update_circuit_breaker(st, switched=True, now_ts=200, max_switches=3, window_sec=1800)
        self.assertFalse(st.degraded)
        st = rep.update_circuit_breaker(st, switched=True, now_ts=300, max_switches=3, window_sec=1800)
        self.assertTrue(st.degraded)
        # Window slides past old switches
        st = rep.update_circuit_breaker(st, switched=False, now_ts=2200, max_switches=3, window_sec=1800)
        self.assertFalse(st.degraded)

    def test_evaluate_exit_gate_by_tier(self) -> None:
        self.assertEqual(refresh.evaluate_exit_gate("RESIDENTIAL_VERIFIED", "TAINTED", False, "tier0"), ("FAIL_CLOSED", "l2_tainted"))
        self.assertEqual(refresh.evaluate_exit_gate("RESIDENTIAL_VERIFIED", "TAINTED", False, "tier1"), ("SWITCH", "l2_tainted"))
        self.assertEqual(refresh.evaluate_exit_gate("RESIDENTIAL_VERIFIED", "TAINTED", True, "tier1"), ("KEEP", "tainted_but_circuit_open"))
        self.assertEqual(refresh.evaluate_exit_gate("RESIDENTIAL_VERIFIED", "TAINTED", True, "tier0"), ("FAIL_CLOSED", "tainted_but_circuit_open"))
        self.assertEqual(refresh.evaluate_exit_gate("RESIDENTIAL_VERIFIED", "UNKNOWN", False, "tier1"), ("KEEP", "l2_unknown_keep_live_exit"))
        self.assertEqual(refresh.evaluate_exit_gate("RESIDENTIAL_VERIFIED", "TAINTED", False, "tier2"), ("KEEP", "tier2_best_effort"))


if __name__ == "__main__":
    unittest.main()
