"""Offline unit tests for route-b fetch-vpngate.py (stdlib only)."""

from __future__ import annotations

import base64
import importlib.util
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
MODULE_PATH = ROOT / "routes" / "route-b-vpngate-tunnel" / "fetch-vpngate.py"

spec = importlib.util.spec_from_file_location("fetch_vpngate", MODULE_PATH)
assert spec and spec.loader
fetch_vpngate = importlib.util.module_from_spec(spec)
spec.loader.exec_module(fetch_vpngate)


def _b64(text: str) -> str:
    return base64.b64encode(text.encode("utf-8")).decode("ascii")


class TestFetchVpnGate(unittest.TestCase):
    def test_sanitize_strips_dangerous_and_keeps_inline_blocks(self) -> None:
        raw = "\n".join([
            "client",
            "dev tun",
            "proto tcp",
            "remote 203.0.113.10 443",
            "script-security 2",
            "up /tmp/evil.sh",
            "management-hold",
            "auth-user-pass /etc/passwd",
            "<ca>",
            "up /must/stay/inside/block",
            "-----BEGIN CERTIFICATE-----",
            "TEST",
            "-----END CERTIFICATE-----",
            "</ca>",
            "nobind",
        ])
        cleaned, stripped = fetch_vpngate.sanitize_ovpn_config(raw)
        self.assertIn("script-security", stripped)
        self.assertIn("up", stripped)
        self.assertIn("management-hold", stripped)
        self.assertIn("auth-user-pass", stripped)
        self.assertNotIn("script-security 2", cleaned)
        self.assertNotIn("up /tmp/evil.sh", cleaned)
        self.assertIn("<ca>\nup /must/stay/inside/block\n", cleaned)
        self.assertIn("remote 203.0.113.10 443", cleaned)

    def test_parse_rejects_injection_hostnames_and_bad_ips(self) -> None:
        good_ovpn = _b64("client\ndev tun\nscript-security 2\nremote 203.0.113.1 443\n")
        csv_text = "\n".join([
            "*vpn_servers",
            "#HostName,IP,Score,Ping,Speed,CountryLong,CountryShort,NumVpnSessions,OpenVPN_ConfigData_Base64",
            f"good-jp-1,203.0.113.1,100,12,50000000,Japan,JP,10,{good_ovpn}",
            f"evil\"name\n,203.0.113.2,100,5,90000000,Japan,JP,10,{good_ovpn}",
            f"bad-ip,not-an-ip,100,5,90000000,Japan,JP,10,{good_ovpn}",
            f"bad-ovpn,203.0.113.3,100,5,90000000,Japan,JP,10,!!!notbase64!!!",
            f"skip-us,203.0.113.4,100,5,90000000,United States,US,10,{good_ovpn}",
        ])
        entries, stats = fetch_vpngate.parse_vpngate_csv(csv_text, ["JP"], now_ts=1000)
        self.assertEqual(len(entries), 1)
        self.assertEqual(entries[0]["hostname"], "good-jp-1")
        self.assertEqual(entries[0]["stripped_directives_count"], 1)
        self.assertEqual(stats["invalid_identity"], 2)
        self.assertEqual(stats["invalid_ovpn"], 1)
        self.assertEqual(stats["stripped_directive_lines"], 1)

    def test_dedupe_and_corrupt_snapshot_degradation(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            state_path = Path(tmp) / "state.json"
            state_path.write_text("{corrupt-json", encoding="utf-8")
            entries, degraded = fetch_vpngate.load_snapshot(state_path, max_age_sec=3600, now_ts=2000)
            self.assertEqual(entries, [])
            self.assertTrue(degraded)

            sample = [
                {"ip": "203.0.113.1", "hostname": "jp1", "country_label": "JP", "ping_ms": 20, "speed_bps": 10, "seen_at": 1000},
                {"ip": "203.0.113.1", "hostname": "jp1", "country_label": "JP", "ping_ms": 15, "speed_bps": 50, "seen_at": 1500},
                {"ip": "203.0.113.2", "hostname": "jp2", "country_label": "JP", "ping_ms": 30, "speed_bps": 20, "seen_at": 100},
            ]
            deduped = fetch_vpngate.dedupe_candidates(sample)
            self.assertEqual(len(deduped), 2)
            fetch_vpngate.save_snapshot_atomic(state_path, deduped, now_ts=2000)

            loaded, degraded_after = fetch_vpngate.load_snapshot(state_path, max_age_sec=1200, now_ts=2000)
            self.assertFalse(degraded_after)
            self.assertEqual(len(loaded), 1)
            self.assertEqual(loaded[0]["hostname"], "jp1")
            self.assertEqual(loaded[0]["ping_ms"], 15)


if __name__ == "__main__":
    unittest.main()
