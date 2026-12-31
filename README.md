# free-landing-ip

English | [简体中文](./README.zh-CN.md)

**Stop getting flagged by datacenter IPs — attach free US / JP / KR residential exits to your existing VPS or subscription without rewriting your client setup.**

* **What this repo actually is**: Non-invasive **architecture blueprints, routing templates, fail-closed CI gates, and anonymized benchmarks** — not a one-click hosted proxy or node list.
* **Three hard promises**: Keep your current subscription URL · Fail-closed (`REJECT` instead of leaking your datacenter IP) · Sized for `512 MB–1 GB` VPS nodes (zero Docker required).

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="./docs/assets/architecture-dark.svg">
  <img alt="free-landing-ip zero-Docker architecture diagram" src="./docs/assets/architecture-light.svg" width="100%">
</picture>

---

## 1. Are You Hitting These 4 Pains?

| Real Pain | How `free-landing-ip` Solves It | Go Directly To |
|---|---|---|
| **AI / X / Google flags or rate-limits your datacenter IP** | Routes sensitive domains through verified residential exits (`isRes=true`, `isBroadcast=false`, low `IPPure` score) while daily traffic stays fast on VPS direct. | [Pick Your Setup](#3-pick-your-setup-in-3-minutes) |
| **Free nodes die silently and leak your dirty VPS IP** | 3-layer fail-closed gate: `REJECT` fallback (no `DIRECT` allowed), remote DNS isolation, and `UDP:443` (QUIC) blocking. | [`automation/verify-fail-closed.py`](./automation/verify-fail-closed.py) |
| **1 GB VPS runs out of memory with Docker / heavy scripts** | Screening runs off-box (control plane); the VPS only runs lightweight loopback anchors — `0 MB` extra core for `lite`, or one static `mihomo` binary (`33.5–50.9 MiB`). | [`docs/architecture-and-risks.md`](./docs/architecture-and-risks.md) |
| **Already have a VPS or cheap airport subscription** | Keep existing subscriptions untouched. Chain clean exits via loopback UUIDs or a profile-scoped Mihomo JS extend script (`dialer-proxy`) with disjoint JP/KR pools. | [`byo-airport-extend.example.js`](./templates/mihomo/byo-airport-extend.example.js) |

> **No VPS yet?** A free-tier instance (such as a **Google Cloud Always Free `e2-micro`** class node) is enough to run the `lite` profile. Account setup and egress quotas are self-managed.

---

## 2. 30-Second Zero-Env Tryout

Run offline safety assertions and a read-only Route B preview with **no credentials and no changes to your VPS**:

```bash
git clone https://github.com/yaping-pro/free-landing-ip.git
cd free-landing-ip
python3 automation/verify-fail-closed.py && python3 routes/route-b-vpngate-tunnel/fetch-vpngate.py --dry-run --countries US,JP,KR
```

Expected output:

```text
PASS: all templates satisfy fail-closed, DNS isolation, health-check IP literal, and QUIC block gates.
{
  "dry_run": true,
  "countries": ["US", "JP", "KR"],
  "limit_per_country": 8,
  "reminder": "Verify actual exit country & hosting=false AFTER connecting through the tunnel."
}
```

**From demo to live traffic (3 steps):**
1. Run `bash install.sh --profile lite` to initialize `~/.config/free-landing-ip/env` (`install.sh` creates config/state folders only — it does **not** auto-deploy proxy cores).
2. Apply your chosen route from [`routes/`](./routes/) and matching routing template from [`templates/`](./templates/).
3. Verify live egress and memory with `python3 automation/doctor.py --redact`.

---

## 3. Pick Your Setup in 3 Minutes

| Profile / Option | What You Get | Extra VPS Footprint | Key Limit / Caveat | Guide |
|---|---|---|---|---|
| **`lite`** *(default)* | **Route A** (URnetwork US residential) | **`0 MB` extra core** (reuses existing `sing-box` / `mihomo`) | `30 GiB/day` (UTC `00:00` reset); 1 active exit/account; non-`443` HTTPS port; operator-terminated TLS | [`routes/route-a-urnetwork/`](./routes/route-a-urnetwork/) |
| **`standard`** | Route A + **Route B** (VPN Gate JP/KR Top-5 sticky pool) | **1 static `mihomo` binary** (`33.5–50.9 MiB` RSS, zero Docker, `OOMScoreAdjust=300`) | Volunteer IPs churn; always verify exit country post-connect; behind `fake-ip`, DNS must use `#upstream` DoH | [`routes/route-b-vpngate-tunnel/`](./routes/route-b-vpngate-tunnel/) |
| **`full`** | Routes A + B + **Route C** (Xray + ProxyIP CF pool) | +1 Xray sidecar (`5.29 MiB` RAM idle) | **Cloudflare-only TLS SNI relay** (non-CF returns `CODE:000`); never use as sole exit for sensitive logins | [`routes/route-c-xray-proxyip/`](./routes/route-c-xray-proxyip/) |
| **Optional add-on: BYO-Airport** | Chain a cheap fast subscription into clean exits via `dialer-proxy` | `0` extra processes (reuses `mihomo` with 4 loopback ports) | JP/KR pools are strictly disjoint (`#1,#3,#5` vs `#2,#4`); single free URnetwork account shares 1 US exit | [`byo-airport-extend.example.js`](./templates/mihomo/byo-airport-extend.example.js) |

---

## 4. Verified Live Benchmarks (Anonymized)

Unified end-to-end public VLESS measurements on a `1 GB` VPS with **zero Docker** (`2026-12-30`, single static `mihomo v1.19.36`):

| Traffic / Exit | Route | ASN / ISP | `IPPure` Score | `isRes` / `isBroadcast` | End-to-End Latency / Footprint |
|---|---|---|---|---|---|
| Daily traffic *(baseline)* | VPS Direct | Datacenter | Datacenter (`hosting=true`) | `false` / `false` | **`0.085s`** (`204`, speed first) |
| **🇺🇸 US** | Route A (URnetwork) | `AS12271` Charter | **`3`** | **`true` / `false`** | `3.43s–4.42s` (`0.62s` direct `204`), **`0 MB`** extra core |
| **🇯🇵 JP** | Route B (VPN Gate) | `AS4713` NTT DOCOMO | **`9`** | **`true` / `false`** | **`1.90s–2.54s`** *(down from `16.2s–18.6s` over home NAT relay)* |
| **🇰🇷 KR** | Route B (VPN Gate) | `AS4766` KT | **`2`** | **`true` / `false`** | **`3.45s–4.56s`** *(recovered from `TLS EOF`)* |
| **CF-Only Pool** *(2026-12-27)* | Route C (Xray ProxyIP) | US Anycast | N/A (SNI relay) | N/A | `11/12` CF hit in `0.73s–1.37s`; non-CF `CODE:000`; **`5.29 MiB`** RAM |

> **Disjoint dual-entry pool check (`2026-12-30`)**: Extending the single `mihomo` binary to 4 loopback ports (`18084–18087`) used **`33.5 MiB` RAM** total and passed strict non-overlapping IP checks (`JP-PRI` `score=7` vs `JP-ALT` `score=3`; `KR-PRI` `score=2` vs `KR-ALT` `score=2`). Full history in [`docs/benchmarks.md`](./docs/benchmarks.md).

---

## 5. Why It Beats Raw Free Nodes (3 Core Mechanisms)

1. **Zero-leak by default (Fail-Closed 3-layer gate)** — If every clean exit goes down, traffic hits `REJECT` instead of silently falling back to your datacenter IP; DNS stays remote and `UDP:443` (QUIC) is blocked. Enforced automatically by [`automation/verify-fail-closed.py`](./automation/verify-fail-closed.py).
2. **4-step residential verification (No "fake clean" IPs)** — Checks `IPPure` (`isResidential`, `!isBroadcast`, `score <= 25`) first, cross-checks `ip-api` (`!hosting`, `!proxy`), matches offline ASN datasets, and re-verifies after `10s` with glitch-guard hysteresis so one API timeout never kills a healthy exit. See [`docs/selection-gates.md`](./docs/selection-gates.md).
3. **Zero-downtime updates (SHA256 idempotency)** — Screening runs off-box and pushes changes atomically; if the rendered pool hasn't changed, the service logs `NO_CHANGE_SKIP_RESTART` and drops zero active connections.

---

## 6. Ecosystem Fit & Honest Non-Goals

### When to pick this repo vs. alternatives

| Project | Best For | Key Difference |
|---|---|---|
| [`Jonnyhlkw/free-home-line`](https://github.com/Jonnyhlkw/free-home-line) | Zero-budget users with no VPS | Free PaaS relays + URnetwork multi-account screening |
| [`erick-hj010/vpngate-auto-sub`](https://github.com/erick-hj010/vpngate-auto-sub) | JP/KR VPN Gate harvesting | Upstream coarse screener & OpenVPN directive auditor |
| [`0xkaka/home-egress-skill`](https://github.com/0xkaka/home-egress-skill) | Standalone CLI exit checks | Portable zero-dep `check-ip` & drift ledger |
| **`free-landing-ip` (this repo)** | **Users who already have a VPS or subscription** | **Non-invasive blueprints, 3 pluggable routes, zero-Docker `1 GB` VPS data plane, CI fail-closed gates** |

### Explicit Non-Goals & Safety Boundaries

* Free volunteer and public exits **will disconnect and drift**. This repo optimizes for **sticky stability, fast failover, and zero leaks** — not permanent static IPs.
* Do **not** use operator-mediated or shared public exits for banking, high-stakes payments, or sensitive private communications.
* This repository **does not** distribute proxy nodes, accounts, or subscriptions.

---

## 7. Repository Map & Acknowledgements

| Path | Purpose |
|---|---|
| [`routes/`](./routes/) | Route A (URnetwork), Route B (VPN Gate + sanitizer), Route C (Xray ProxyIP) |
| [`templates/`](./templates/) | `sing-box` routing, `mihomo` rules/providers, and BYO-Airport JS extend script |
| [`automation/`](./automation/) | `verify-fail-closed.py`, `doctor.py --redact`, `refresh.example.py`, `systemd/` units |
| [`docs/`](./docs/) | [`benchmarks.md`](./docs/benchmarks.md), [`architecture-and-risks.md`](./docs/architecture-and-risks.md), [`selection-gates.md`](./docs/selection-gates.md) |
| [`tests/`](./tests/) | Unit tests for Route B sanitization, union snapshots, and fail-closed gates |

* **License**: [MIT License](./LICENSE)
* **Upstream methodology credits (MIT)**: [`Jonnyhlkw/free-home-line`](https://github.com/Jonnyhlkw/free-home-line), [`erick-hj010/vpngate-auto-sub`](https://github.com/erick-hj010/vpngate-auto-sub), [`free-dam-man/homeline-residential-exit-skill`](https://github.com/free-dam-man/homeline-residential-exit-skill), [`0xkaka/home-egress-skill`](https://github.com/0xkaka/home-egress-skill), and [`@404jsh`](https://x.com/404jsh).

> Keywords: `sing-box` · `mihomo` · `clash` · `xray` · `residential-proxy` · `urnetwork` · `vpngate` · `vps` · `fail-closed` · `self-hosted`
