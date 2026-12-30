# free-landing-ip

English | [简体中文](./README.zh-CN.md)

**Already have a VPS? Stop juggling 3 repos or leaking datacenter IPs — attach clean, free US / JP / KR residential exits without touching your existing subscription.**

> Status: **v1.2.0 (Public Release)** — Control/data plane split, `IPPure` 4-step gate, sticky `fallback`, SHA256 idempotent restarts, and CI fail-closed assertions. All benchmarks below are live-verified and redacted (`--redact`).

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="./docs/assets/architecture-dark.svg">
  <img alt="free-landing-ip v1.2.0 architecture" src="./docs/assets/architecture-light.svg" width="100%">
</picture>

---

## Verified Live Exit Results (Anonymized, `2026-12-27`)

| Exit | Route | ASN / ISP | **`IPPure` Score** | `isRes` / `isBroadcast` | Footprint / Latency |
|---|---|---|---|---|---|
| Daily traffic | VPS Direct | Datacenter | `51` | `false` / `false` | **`0.085s`** (`204`) |
| **🇺🇸 US** | Route A (URnetwork) | `AS12271` Charter Communications | **`5`** | **`true` / `false`** | `0.62s` (`204`), `0 MB` extra core |
| **🇯🇵 JP** | Route B (VPN Gate) | `AS4713` NTT OCN | **`0`** | **`true` / `false`** | `1.01s` overlay / `3.36s` VPS |
| **🇰🇷 KR** | Route B (VPN Gate) | `AS4766` Korea Telecom (KT) | **`1`** | **`true` / `false`** | `24.23 MiB` RAM (JP+KR container) |

*(Idempotency verified: re-running with unchanged config logs `NO_CHANGE_SKIP_RESTART` with zero dropped connections. See [`docs/benchmarks.md`](./docs/benchmarks.md).)*

---

## How `free-landing-ip` Fits the Ecosystem

| Project | Best For | Key Difference |
|---|---|---|
| [`Jonnyhlkw/free-home-line`](https://github.com/Jonnyhlkw/free-home-line) | Zero-budget users with no VPS | Uses free PaaS relays + URnetwork multi-account screening |
| [`erick-hj010/vpngate-auto-sub`](https://github.com/erick-hj010/vpngate-auto-sub) | JP/KR VPN Gate harvesting | Best upstream coarse screener & OpenVPN directive auditor |
| [`0xkaka/home-egress-skill`](https://github.com/0xkaka/home-egress-skill) | Standalone CLI exit verification | Portable zero-dep `check-ip` & drift ledger |
| **`free-landing-ip` (this repo)** | **Bring-your-own-VPS users** | **One unchanged subscription, 3 pluggable routes, control/data plane split, `IPPure` ranking, sticky `fallback`, CI fail-closed gates** |

---

## Recommended Routing Logic

Keep your existing VPS entry, TLS certificates, and client subscription untouched. Only isolate exits per UUID / loopback anchor (`127.0.0.1:<port>`):

- **Daily traffic** → Your VPS direct egress (**speed first**, `0.085s` verified).
- **AI / X / Google / Signup & verification** → **Route A** (URnetwork, 1 free account = 30 GiB/day) or **Route B** (VPN Gate JP/KR sticky `fallback` pool). Fail-closed: `REJECT` when all exits fail.
- **Extra redundancy for Cloudflare-shielded sites** → Small **Route C** pool (`Xray + ProxyIP`, TLS SNI only), **never as the sole exit for sensitive logins**.

### New Use Case: BYO-Airport Chaining & Disjoint-Exit Resilience

Already paying for a fast, cheap subscription with noisy datacenter exits? Keep **both** subscriptions untouched and attach a Profile-scoped Mihomo JS Extend Script ([`templates/mihomo/byo-airport-extend.example.js`](./templates/mihomo/byo-airport-extend.example.js)) using `dialer-proxy`:

- **Disjoint JP/KR pools (no single-volunteer outage)**: Slice the control plane's Top 5 into **Primary (`#1, #3, #5`)** for your VPS subscription and **ALT (`#2, #4`)** for dedicated UUIDs chained through your other subscription — verified live on a single `33.5 MiB` `mihomo` process (`ASSERT_JP_DISJOINT=True`, `ASSERT_KR_DISJOINT=True`, `IPPure 2–7`).
- **Loop-free & fail-closed**: Never insert the clean-exit group back into the front-hop selector; keep `REJECT` inside the landing group so outages never silently leak noisy IPs.
- **Honest limit**: A single free URnetwork account still allows only `1` active US exit (dual-entry resilience, shared US IP unless you add a second account). Also verify your front-hop allows non-`443` ports (e.g. `7143`) and `4443`.

---

## No VPS Yet?

A small free-tier instance (such as a **Google Cloud Always Free `e2-micro`** class node) is enough to run the **`lite` profile** (Route A + static Route B sidecar without Docker). Account setup and billing verification are self-managed — search official docs or guides on X, and watch free-tier egress quotas carefully.

---

## 30-Second Zero-Env Demo

Clone and run the offline assertions + dry-run preview with **no credentials or VPS changes**:

```bash
git clone https://github.com/yaping-pro/free-landing-ip.git
cd free-landing-ip
python3 automation/verify-fail-closed.py && python3 routes/route-b-vpngate-tunnel/fetch-vpngate.py --dry-run --countries US,JP,KR
```

Full setup:

```bash
bash install.sh --dry-run              # preview only
bash install.sh --profile lite         # lite | standard | full
python3 automation/doctor.py --redact  # read-only egress & RAM report
```

---

## Three Pluggable Exit Routes

| Route | Mechanism | Best For | Key Limits | Status |
|---|---|---|---|---|
| **[Route A](./routes/route-a-urnetwork/)** | URnetwork free hosted HTTPS proxy | US residential, low-RAM VPS (`lite`) | **30 GiB/day** (UTC 00:00 reset); **1 active exit/account**; operator-terminated TLS; non-`443` port (`7119`) | `Live Verified` |
| **[Route B](./routes/route-b-vpngate-tunnel/)** | VPN Gate OpenVPN + Mihomo `v1.19.36` | JP/KR sticky `fallback` pools | Needs `dialer-proxy` & `#upstream` DoH behind `fake-ip`; **always verify post-connect** | `Live Verified` |
| **[Route C](./routes/route-c-xray-proxyip/)** | ProxyIP pool + Xray `freedom redirect` | CF-class fallback pool (`full`, **`5.29 MiB` RAM**) | **TLS SNI relay only** (CF `0.73–1.37s`, non-CF `CODE:000`); untrusted public nodes | `Live Verified (CF-Only)` |

---

## Honest Limits & Non-Goals

- Free volunteer and public exits **will drop and drift**. This project optimizes for **sticky stability, fast recovery, and fail-closed safety** — not permanent static IPs.
- Do **not** use shared/public exits for high-stakes banking, payments, or identity-sensitive traffic.
- This repository **does not** provide proxy nodes, accounts, or subscriptions.

## Acknowledgements & License

- [MIT License](./LICENSE)
- Upstream methodology credits (all MIT-licensed): [`Jonnyhlkw/free-home-line`](https://github.com/Jonnyhlkw/free-home-line), [`erick-hj010/vpngate-auto-sub`](https://github.com/erick-hj010/vpngate-auto-sub), [`free-dam-man/homeline-residential-exit-skill`](https://github.com/free-dam-man/homeline-residential-exit-skill), [`0xkaka/home-egress-skill`](https://github.com/0xkaka/home-egress-skill), and [`@404jsh`](https://x.com/404jsh).

> Keywords: `sing-box` · `mihomo` · `clash` · `xray` · `residential-proxy` · `urnetwork` · `vpngate` · `vps` · `fail-closed` · `self-hosted`
