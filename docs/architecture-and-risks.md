# Architecture, RAM Profiles & Honest Risk Boundaries

## 1. Single-Core First, Loopback Anchors Only

`free-landing-ip` does **not** take over your VPS public ports, TLS certificates, or existing client subscription. Every enabled route exposes a strictly local loopback anchor:

- `127.0.0.1:18081` → Route A (URnetwork HTTPS CONNECT)
- `127.0.0.1:18082` → Route B (VPN Gate volunteer tunnel)
- `127.0.0.1:18083` → Route C (Xray `freedom redirect` ProxyIP pool)

Your existing VPS core (Hy2 / VLESS / Reality / `sing-box` / `mihomo`) stays the sole public entry and routes traffic by risk tier.

## 2. RAM Profiles (Built for 512 MB–1 GB VPS Nodes)

| Profile | Enabled Routes | Extra Process Footprint | Recommended VPS |
|---|---|---|---|
| `lite` (default) | Route A only | **Zero extra proxy core** (optional lightweight Python timer) | `512 MB – 1 GB` VPS already running DERP / Hy2 |
| `standard` | Route A + Route B | +1 capped container/tunnel (`≤256 MB` cap) | `≥1 GB` RAM with swap |
| `full` | Route A + B + C | +1 Xray sidecar (`≤64 MB` RSS typical) | `≥1–2 GB` RAM |

## 3. True Fail-Closed Contract (3 Layers)

TCP-only `fallback -> REJECT` is **not** enough to prevent datacenter IP leaks:

1. **TCP Outbound Gate**: Sensitive groups (`AI / X / Google / Signup`) end with `REJECT` (`block`). `DIRECT` and datacenter nodes are strictly forbidden inside those groups (enforced by `automation/verify-fail-closed.py`).
2. **DNS Isolation**: Sensitive-group domains resolve through the remote/proxy DNS path, never leaking plain queries from your VPS default resolver.
3. **UDP / QUIC & WebRTC**: HTTPS proxies (Route A) and SNI relays (Route C) do not pass raw UDP. Block `UDP:443` (QUIC) for sensitive domains so browsers cleanly fall back to TCP, and disable/block WebRTC STUN on clients.

## 4. Provider Lifecycle Adapters

Rather than stuffing incompatible backends into one script, each route implements a clean lifecycle boundary outputting `status.json`:

- **Route A (`urnetwork`)**: Account-scoped, 1 active exit. Goal = **stability + hysteresis** (keep healthy exits sticky, rebind only after confirmed failure).
- **Route B (`vpngate`)**: Public pool, no account. Goal = **post-connect geo/hosting verification + `min_keep=1`**.
- **Route C (`proxyip`)**: High-churn public SNI pool. Goal = **dedup + ASN/risk filtering + isolation** inside `CF-Fallback`.

## 5. Dual-VPS Decoupling & 1 GB RAM Survival Patterns (Field-Verified)

When you have two `1 GB` free-tier VPS nodes (e.g. a primary entry node and a secondary standby node), **do not** run churning free-pool patrols on the same core that carries your daily traffic:

1. **Active-Active Role Separation (Zero Restart Blast Radius)**:
   - **Primary Entry VPS**: Runs only your static core (`sing-box` + optional DERP/sub) with **zero** periodic pool refreshes and **zero** cross-host dependencies. Daily connections never drop when a free residential node rotates.
   - **Secondary Landing VPS**: Runs isolated `127.0.0.1` loopback sidecars (`flip-route-a-mihomo` on `:18081` for URnetwork US; `flip-jpkr-mihomo` on `:18084–18087` for VPN Gate JP/KR) plus `patrol-route-a.py` (with circuit breaker + previous-provider rollback) and `refresh-jpkr.py` (healthy-skip + SoftEther/Tsukuba exclusion).
   - **Single-Port Multi-User Ingress**: Reuse your secondary VPS's existing Hysteria `v2.14.0+` port with `auth.type: command` and expression-based `acl.rules` (see [`templates/hysteria2/server-multiuser-acl.example.yaml`](../templates/hysteria2/server-multiuser-acl.example.yaml) and [`auth.example.sh`](../templates/hysteria2/auth.example.sh)). Legacy single-password clients stay connected on `direct`, while `home-us/jp/kr` route cleanly to `127.0.0.1:1808x` with `UDP:443` blocked and **zero extra public or overlay ports exposed**.
2. **Replace `warp-svc` (~300 MB RSS) with Native `sing-box` WireGuard**:
   - On a `969 MB` VPS, the official `warp-svc` daemon alone can consume `~300 MB` RSS (`>30%` of RAM) and push swap past `500 MB`.
   - Replacing `warp-svc` with a native `sing-box` `endpoints` WireGuard tunnel (`162.159.192.x:2408`, `mtu: 1280`, 3-byte `reserved`) keeps AI/WARP egress local with **zero extra daemon** and doubled our measured available RAM (`320 MB -> 634 MB`, swap `578 MB -> 181 MB`).

## 6. Honest Risks, Optional Endgame & Explicit Non-Goals

- Volunteer and public exits **disconnect and drift**. Never promise permanent static IPs.
- **Keep data plane off home NAT / overlay relays**: Screening/ranking (control plane) can run on a separate home node, but live exit traffic should terminate on the public VPS directly. Use a single static `mihomo` binary (`MemoryMax=128M`, **`OOMScoreAdjust=300`**, Top 5 per country) instead of Docker on `1 GB` VPS nodes so core services stay protected under OOM pressure.
- Operator-mediated proxies (Route A) and anonymous relays (Route B/C) are **not** suitable for banking, critical payment accounts, or highly sensitive private communications.
- Route C is **never** allowed as the sole exit for sensitive logins.
- **Avoid public anonymous proxy lists for accounts**: Lists like `monosans/proxy-list` are useful for anonymous scraping research only — **never** wire them into AI / X / Google / login exit groups due to MITM and dirty-IP risk.
- **Optional self-hosted endgame**: If you have a trusted friend or relative overseas who consents to sharing their home broadband, [`wookoinc/residential-egress`](https://github.com/wookoinc/residential-egress) (MIT) provides a fully controlled, zero-drift residential egress.
- Multi-account farming on free tiers carries ban risk; stay within normal personal usage (1 URnetwork account is sufficient for Route A).
