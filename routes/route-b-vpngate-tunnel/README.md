# Route B — VPN Gate Volunteer Tunnel

- **Status**: `Active` | **Last Verified**: `2026-12-23`
- **Recommended Profile**: `standard` (Route A + Route B, `≥1 GB` RAM recommended)
- **Role**: Full-web clean exit for **AI / X / Google / Signup & Verification** (no extra account required)

## Why Use It
- Uses public volunteer nodes via the official VPN Gate API (`https://www.vpngate.net/api/iphone/`).
- **Full L3/L4 tunnel** — works for arbitrary sites and protocols without SNI quirks.
- Zero account registration needed.

## Key Limits & Gotchas
1. **Pool labels can lie**: Never trust the API's country tag alone. Always probe the exit IP **after** connecting through the tunnel and discard mismatches or `hosting=true`.
2. **Small-country scarcity**: Pools for UK/HK frequently have `0–1` healthy nodes. Always enforce `min_keep=1` so a transient check failure does not wipe your only live node.
3. **Congestion & drift**: Public nodes are shared by many users; expect variable bandwidth and occasional disconnects. Use `url-test` (~10s) inside the hot-standby pool and `fallback` (~8s, `expected-status: 204`) at the country level.
4. **Loopback only**: Bind the local SOCKS5 anchor strictly to `127.0.0.1` (`127.0.0.1:18082`). Never expose it to `0.0.0.0`.
5. **Memory guard on 1 GB VPS**: Cap container memory (`mem_limit: 256m`). If your VPS already runs DERP/Hy2 with tight RAM, prefer `lite` (Route A) first.

## Quick Enable (on VPS with Docker / ≥1 GB RAM)
```bash
# 1. Inspect candidate list from official VPN Gate API (read-only)
python3 routes/route-b-vpngate-tunnel/fetch-vpngate.py --country US --limit 5

# 2. Bring up loopback-only container after preparing your Mihomo config dir
docker compose -f routes/route-b-vpngate-tunnel/docker-compose.example.yml up -d

# 3. Verify real exit country & hosting=false AFTER connecting
python3 automation/doctor.py --redact
```

## Files
- [`fetch-vpngate.py`](./fetch-vpngate.py) — Stdlib-only official VPN Gate API candidate fetcher (`--dry-run` supported).
- [`docker-compose.example.yml`](./docker-compose.example.yml) — Minimal loopback-only container skeleton with memory cap.

## Upstream References
- **Recommended full-featured toolchain (JP/KR)**: [`erick-hj010/vpngate-auto-sub`](https://github.com/erick-hj010/vpngate-auto-sub) (MIT, v0.8.0+) — automated VPN Gate harvesting, dangerous OpenVPN directive filtering, `--quality clean|balanced|fast` tiers, and optional read-only web console (`console.py`). Requires Mihomo `>= 1.19.34` for direct OpenVPN subscription mode.
- Hot-standby pool & post-connect geo gate: [`free-dam-man/homeline-residential-exit-skill`](https://github.com/free-dam-man/homeline-residential-exit-skill) (MIT)
