"""Offline unit tests for automation/verify-fail-closed.py and refresh.example.py."""

from __future__ import annotations

import importlib.util
import sys
import tempfile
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


vfc = _load("verify_fail_closed", "automation/verify-fail-closed.py")
refresh = _load("refresh_example", "automation/refresh.example.py")


class TestFailClosedAndRefreshPolicy(unittest.TestCase):
    def test_repo_templates_pass_all_gates(self) -> None:
        self.assertEqual(vfc.check_singbox(vfc.SINGBOX_TEMPLATE), [])
        self.assertEqual(vfc.check_mihomo_yaml(vfc.MIHOMO_TEMPLATE), [])

    def test_mihomo_rejects_domain_healthcheck_url(self) -> None:
        bad_yaml = (
            vfc.MIHOMO_TEMPLATE.read_text(encoding="utf-8")
            .replace("https://1.1.1.1/cdn-cgi/trace", "https://www.gstatic.com/generate_204")
        )
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "bad.yaml"
            p.write_text(bad_yaml, encoding="utf-8")
            errors = vfc.check_mihomo_yaml(p)
            self.assertTrue(any("IP literal" in e for e in errors), errors)

    def test_safe_score_preserves_zero(self) -> None:
        self.assertEqual(refresh.safe_score(0), 0)
        self.assertEqual(refresh.safe_score(None), "UNKNOWN")

    def test_risk_cache_ttl(self) -> None:
        self.assertTrue(refresh.is_risk_cache_fresh(1000, ttl_sec=3600, now_ts=4599))
        self.assertFalse(refresh.is_risk_cache_fresh(1000, ttl_sec=3600, now_ts=4600))
        self.assertFalse(refresh.is_risk_cache_fresh(None, ttl_sec=3600, now_ts=4600))

    def test_should_switch_node_hysteresis(self) -> None:
        # Healthy node with score 0 must never be replaced by worse node
        self.assertEqual(
            refresh.should_switch_node(True, 0, 3, 0, 5, switch_gap=1),
            (False, "below_switch_gap"),
        )
        # Healthy node with small gap stays sticky
        self.assertEqual(
            refresh.should_switch_node(True, 0, 3, 20, 10, switch_gap=20),
            (False, "below_switch_gap"),
        )
        # Healthy node switches when improvement >= switch_gap
        self.assertEqual(
            refresh.should_switch_node(True, 0, 3, 45, 5, switch_gap=20),
            (True, "risk_score_improved_by_40"),
        )
        # Unhealthy node waits until fail threshold
        self.assertEqual(
            refresh.should_switch_node(False, 2, 3, 20, 5, switch_gap=20),
            (False, "waiting_for_failure_threshold"),
        )
        self.assertEqual(
            refresh.should_switch_node(False, 3, 3, 20, 5, switch_gap=20),
            (True, "consecutive_failures_reached"),
        )

    def test_plan_apply_action(self) -> None:
        base = "mixed-port: 7890\nsecret: abc\nproxies:\n  - name: jp1\n"
        same = "mixed-port: 7890\nsecret: abc\nproxies:\n  - name: jp1\n"
        data_only = "mixed-port: 7890\nsecret: abc\nproxies:\n  - name: jp2\n"
        control_change = "mixed-port: 7891\nsecret: abc\nproxies:\n  - name: jp1\n"
        self.assertEqual(refresh.plan_apply_action(base, same), "NO_CHANGE_SKIP")
        self.assertEqual(refresh.plan_apply_action(base, data_only), "HOT_RELOAD")
        self.assertEqual(refresh.plan_apply_action(base, control_change), "RESTART")


if __name__ == "__main__":
    unittest.main()
