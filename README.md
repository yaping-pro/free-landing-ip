# free-landing-ip

English | [简体中文](./README.zh-CN.md)

**Bring your own VPS. Route only what needs a clean exit through free, tiered landing IPs — with fail-closed leak protection, zero-touch refreshes, and honest limits.**

> Status: **v1.1.0 (Public Release)** — Route A is live-verified on a 1 GB VPS; Route B's official API fetcher and spoofed-label findings are verified; adds 3-layer offline ASN verification pyramid (`residential-asn-dataset` / `openasn` / `IPQuality`) and 5-tier exit verdicts. See [`docs/benchmarks.md`](./docs/benchmarks.md).

---

## Recommended Routing Logic

Keep your existing VPS entry, TLS certificates, and client subscription untouched. Only attach local loopback exits (`127.0.0.1:<port>`) and split traffic by risk tier:

```text
Your Device ──▶ Your VPS (existing entry: Hy2 / VLESS / Reality)
                  ├── Daily Traffic                   ──▶ VPS Direct (speed first)
                  ├── AI / X / Google / Signup & Auth ──▶ Route A (URnetwork, 1 account suffices)
                  │                                       or Route B (Volunteer VPN tunnel, full-web)
                  │                                       └─ Fail-closed: REJECT when all exits fail
                  └── Cloudflare Shield Fallback Pool ──▶ Route C (Xray + ProxyIP pool)
                                                          └─ Never use as sole exit for sensitive logins
```

- **Daily traffic** → Your VPS direct egress (**speed first**).
- **AI / X / Google / Signup & verification** → **Route A** (URnetwork, 1 free account is enough) or **Route B** (volunteer VPN tunnel), both full-web and low-maintenance.
- **Extra redundancy for Cloudflare-shielded sites** → Add a small **Route C** pool (`Xray + ProxyIP`), **never as the sole exit for sensitive logins**.

---

## Three Pluggable Exit Routes

| Route | Mechanism | Best For | Key Limits | Status | Last Verified |
|---|---|---|---|---|---|
| **[Route A](./routes/route-a-urnetwork/)** | URnetwork free hosted HTTPS CONNECT proxy | Signup, AI, X, Google, low-RAM VPS (`lite`) | **30 GiB/day** (UTC 00:00 reset, no rollover); **1 active exit per account**; operator-terminated TLS; non-`443` port (e.g. `7119`) | `Live Verified` | `2026-12-23` |
| **[Route B](./routes/route-b-vpngate-tunnel/)** | VPN Gate volunteer OpenVPN tunnel + post-connect geo gate | Full-web routing without extra accounts (`standard`, VPS with Docker / ≥1 GB RAM) | Public pool congestion; small pools (UK/HK) often sparse; **must verify country & non-hosting after connect** | `Ready · Pending Live Test` | `2026-12-23` |
| **[Route C](./routes/route-c-xray-proxyip/)** | Public ProxyIP pool + Xray `freedom redirect` | Large fallback pool for Cloudflare-class sites (`full`, Xray sidecar) | **TLS SNI relay only** (incompatible with Mihomo directly; requires Xray); untrusted public nodes | `Ready · Experimental` | `2026-12-23` |

---

## Why This Repo Is Different

1. **Single-Core First (Low-RAM Safe)**: Designed to run alongside existing services on 512 MB–1 GB VPS nodes. Route A adds **zero extra proxy core**. Route C's Xray sidecar starts **only when enabled**.
2. **Non-Invasive Integration**: Never rewrites your production subscription or steals ports. Exposes clean `127.0.0.1` exit anchors + drop-in `sing-box` / `mihomo` fragments.
3. **True Fail-Closed (Not Just TCP)**: Sensitive groups end with `REJECT` (never `DIRECT` or datacenter fallback), route DNS remotely, and block `UDP:443` (QUIC) to avoid silent leaks.
4. **Adapter-Based Auto-Refresh**: Route A (sticky rebind), Route B (`min_keep=1` pool guard), and Route C (dedup + risk gate) use distinct lifecycles instead of a brittle one-size-fits-all script.
5. **30-Second Read-Only `doctor.py`**: Verify egress IPs, ASN, hosting flags, memory footprint, and fail-closed status — with `--redact` for safe issue sharing.

---

## Quick Start

```bash
git clone https://github.com/<your-username>/free-landing-ip.git
cd free-landing-ip

# 1. Dry-run installer (reads environment, makes zero changes)
bash install.sh --dry-run

# 2. Install local config & systemd templates (choose: lite | standard | full)
bash install.sh --profile lite

# 3. Validate routing templates enforce fail-closed rules
python3 automation/verify-fail-closed.py

# 4. Run read-only health report (add --redact before sharing publicly)
python3 automation/doctor.py --redact
```

See:
- [`docs/architecture-and-risks.md`](./docs/architecture-and-risks.md) — Architecture, RAM profiles, privacy boundaries, non-goals
- [`docs/selection-gates.md`](./docs/selection-gates.md) — Multi-source exit screening & measurement discipline
- [`docs/benchmarks.md`](./docs/benchmarks.md) — Anonymized benchmark table (template until soak test completes)
- [`templates/`](./templates/) — Ready-to-adapt `sing-box` & `mihomo` drop-in fragments

---

## Honest Limits & Non-Goals

- Free volunteer and public exits **will drop and drift**. This project optimizes for **fast detection, clean recovery, and fail-closed safety** — not permanent static IPs.
- Do **not** use shared/public exits for high-stakes banking/payments, identity-sensitive traffic, or accounts requiring a permanently fixed residential IP.
- This repository **does not** provide proxy nodes, accounts, subscriptions, or free-PaaS relay tutorials.

---

## Acknowledgements & License

- [MIT License](./LICENSE)
- Methodology credits (both upstream repositories are MIT-licensed):
  - [`Jonnyhlkw/free-home-line`](https://github.com/Jonnyhlkw/free-home-line) — URnetwork residential exit screening, tiered purity gates, and fail-closed subscription discipline.
  - [`erick-hj010/vpngate-auto-sub`](https://github.com/erick-hj010/vpngate-auto-sub) — Automated JP/KR VPN Gate harvesting, dangerous OpenVPN directive filtering, and quality tiering (Route B benchmark).
  - [`free-dam-man/homeline-residential-exit-skill`](https://github.com/free-dam-man/homeline-residential-exit-skill) — VPN Gate hot-standby pool, post-connect geo gate, and non-invasive VPS integration.
  - [`@404jsh`](https://x.com/404jsh) — Public synthesis of heterogeneous exit pooling and Xray `freedom redirect` + ProxyIP routing.
