# Benchmarks (Anonymized Live Results)

> All published metrics are strictly anonymized (`--redact`). No VPS IPs, domains, tokens, or account identifiers are stored here.

## Test Environment (Redacted)
- VPS Class: `2 vCPU / 1 GB RAM (969 MB) + 2 GB Swap` (co-located with existing proxy & relay services; ~404–418 MB RAM available before test)
- Proxy Core: `sing-box 1.14.3`
- Active Profile Tested: `lite` (Route A — URnetwork free hosted HTTPS CONNECT proxy on non-443 port `7119`)
- Test Date: `2026-12-23`

## Results Table

| Metric | Daily (VPS Direct) | Route A (URnetwork) | Route B (VPN Gate) | Route C (ProxyIP) |
|---|---|---|---|---|
| `generate_204` Latency | `0.085s` (`HTTP 204`) | `2.11s` (`HTTP 204`) | Not deployed yet | Not deployed yet |
| Sample Exit Check | `US`, `hosting=True` (`34.4.x.x`) | `US`, `hosting=False` (see drift note) | Not deployed yet | Not deployed yet |
| Fail-Closed Leak Test | N/A | **PASS** (`block` outbound, curl exit `97`, zero leak) | Pending | Pending |
| Sidecar RSS (standalone) | N/A | `59.4 MB` (≈ `0 MB` extra when merged into existing `sing-box`) | N/A (Docker omitted on 1 GB VPS) | Pending |

## Key Real-World Findings (2026-12-23)

1. **Hosted HTTPS proxy port is not fixed to `443`**: Live URnetwork free HTTPS proxy used port `7119` (`*.bringyour.com`, subdomain-token auth, no username/password). Always read the exact port from your proxy URL.
2. **Exit drift & single-source blind spot observed within 2 minutes**:
   - Sample 1 (Mac probe): `US / Ashburn / ISP: RCN / hosting=False` (`78.105.x.x`)
   - Sample 2 (VPS probe): `US / Ashburn / ISP: 3xK Tech GmbH / hosting=False` (`195.63.x.x`)
   - Takeaway: `ip-api` alone can mark non-residential ASNs as `hosting=False`. Multi-source reputation gates and sticky provider pinning are essential for account stability.
3. **Why `lite` fits 1 GB VPS nodes best**: Reusing the existing `sing-box` process saves `~59.4 MB` RSS compared to a standalone sidecar, and avoids Docker overhead entirely on memory-constrained hosts.
4. **Live Route B API pool check (2026-12-23, anonymized)**:
   - Single-moment snapshot from official VPN Gate API: `US=0`, `JP=5+`, `GB=1`.
   - **`GB` label lied in live verification**: the sole `GB`-tagged candidate (`31.77.x.x`) actually resolved to **`CC=FI`, `hosting=True` (`Nekobyte International Limited`)**.
   - Meanwhile, top `JP` candidates resolved to real Japanese consumer broadband ISPs (`Sony Network Communications`, `KDDI`, all `hosting=False`).
   - Takeaway: Never rely on a single target country on Route B, and **never** skip post-connect geo + `hosting=false` verification.

5. **Control-Plane / Data-Plane Split & 4-Step Gate Live Upgrade (2026-12-25, anonymized)**:
   - Default unpinned URnetwork pool (13 patrol samples over ~2 hours): `HOSTING=46%`, `SUSPECT_ISP=15%`, `DOWN=15%`, `NON_HOSTING_UNKNOWN=8%`, `RESIDENTIAL_VERIFIED=15%`.
   - **False-clean catch**: An offline-ASN-whitelisted exit (`AS6079`, `hosting=False`, `78.105.x.x`) passed basic checks yet scored **`IPPure fraudScore=85`, `isBroadcast=true`, `ip-api proxy=true`** (UK IP broadcast to US).
   - **After upgrading to the URNode-inspired 4-step gate** (`IPPure` first → `isBroadcast=false` + `fraudScore<=25` → `ip-api proxy=false & hosting=false` → `10s` stability recheck) and prioritizing consumer cities (`New York` > `Ashburn`):
     - Hit on **probe #1**: `US / New York City`, `AS12271` (`Charter Communications LLC`), **`fraudScore=5`**, `isResidential=true`, `isBroadcast=false`, `hosting=false`, `proxy=false`, `stable_10s=true`, `98.15.x.x`.
     - Live `generate_204` latency improved from `1.33s–1.52s` down to **`0.62s`**.
   - **Measurement-glitch outage lesson**: A single transient `ippure_unreachable` timeout tore down a healthy live exit and left the proxy empty (`504 Gateway Timeout`). Fixed with **2x `generate_204` check before rejecting**, **2-strike hysteresis**, and **auto-restore of the previous `pinned_provider_id` on `NO_CLEAN_WINNER`**.

6. **Route B Docker Gateway + Sticky `IPPure` Ranking Live Results (2026-12-27, anonymized)**:
   - Offloaded `metacubex/mihomo:latest` (`v1.19.36`, `mem_limit: 256m`) onto a secondary Linux node (**actual usage: `24.23 MiB` RAM / `1.50%` CPU**).
   - Upstream coarse screening (`vpngate-auto-sub`): `82` candidates (`JP=45`, `KR=37`) → `46` proxy-flagged removed → **`31` clean nodes (`JP=15`, `KR=16`)** in `1.57s`.
   - After adding an ephemeral-container **`IPPure` ranking pass** + switching `JP-POOL` / `KR-POOL` from `url-test` to sticky **`fallback` (`interval: 120`)** + SHA256 content-hash idempotency:
     - **JP #1 sticky exit**: `AS4713` (`Open Computer Network`), **`fraudScore=0`**, `isResidential=true`, `isBroadcast=false`, `153.137.x.x` (`1.01s` overlay-direct / `3.36s` via public VPS entry).
     - **KR #1 sticky exit**: `AS4766` (`Korea Telecom`), **`fraudScore=1`**, `isResidential=true`, `isBroadcast=false`, `14.48.x.x`.
   - **Idempotency verification**: Re-running with unchanged config returned `NO_CHANGE_SKIP_RESTART` with identical container `StartedAt` timestamp (zero dropped connections).

7. **Route C (`Xray 26.12.22` `freedom redirect` + ProxyIP) Live Test (2026-12-27, anonymized)**:
   - Tested `12` candidates from a US Anycast pool: **`11 / 12` hit `loc=US, colo=LAX` in `0.73s – 1.37s`**.
   - **Strict CF-only proof**: `www.cloudflare.com/cdn-cgi/trace` succeeded (`0.97s`), while non-CF `www.gstatic.com/generate_204` returned **`CODE:000`**.
   - **Sidecar footprint**: `teddysun/xray:latest` (`mem_limit: 64m`) used only **`5.29 MiB` RAM / `0.00%` CPU** idle (bound strictly to loopback + private overlay `:18083`).

8. **SRE Lesson — Control Plane vs Data Plane (2026-12-30, anonymized)**:
   - **What broke**: Running Route B's data plane on a secondary home node behind an overlay relay (`DERP`, `286–457ms`, no direct hole-punch) turned public requests into **4x trans-Pacific hops + 2x relay hops**, degrading `JP` to **`16.2s–18.6s`** and causing `KR` **`TLS unexpected eof`**.
   - **The fix**: Moved Route B's data plane back to the `1 GB` VPS as a **static single `mihomo v1.19.36` binary** (zero Docker, `MemoryHigh=64M`, `MemoryMax=128M`, **`OOMScoreAdjust=300`** protecting core proxy/relay services), trimmed to a **Top-5-per-country** sticky pool pushed from the control plane via SHA256-idempotent atomic updates.
   - **Before → After (public VLESS end-to-end)**:
     - **JP**: `16.2s–18.6s` → **`1.90s–2.54s`** (~9x faster), `AS4713 NTT DOCOMO`, **`score=9`**, `res=true`, `bc=false`
     - **KR**: `TLS EOF` → **`3.45s–4.56s`** (recovered), `AS4766 KT`, **`score=2`**, `res=true`, `bc=false`
     - **US**: `2.75s–6.06s` → **`3.43s–4.42s`**, `AS12271 Charter`, **`score=3`**, `res=true`, `bc=false`
   - **Memory cost**: `mihomo` RSS **`50.9 MiB`** (`~295 MB` RAM remaining on the `969 MB` VPS).

9. **Dual-Entry + Disjoint-Exit Resilience (`BYO-Airport` + VPS, `2026-12-30`, anonymized)**:
   - **Goal**: Chain a high-bandwidth third-party subscription (`dialer-proxy`) to clean residential exits while keeping both subscriptions strictly isolated and preventing a single offline volunteer from dropping both JP/KR paths.
   - **Zero extra process**: Extended the existing single static `mihomo` binary on the `1 GB` VPS from 2 to **4 loopback listeners** (`18084/18085` Primary `#1,#3,#5`; `18086/18087` Secondary ALT `#2,#4`) with a hard `set(primary_ips) & set(alt_ips) == empty` assertion and starvation guard (never borrows `#1` into ALT).
   - **Memory cost**: **`33.5 MiB`** across all 4 listeners (`30.4 MiB` headroom under `MemoryHigh=64M`, `307 MB` host RAM available).
   - **Verified disjoint live exits (`IPPure`)**:
     - `JP-PRI (18084)`: `121.81.x.x`, `AS17511` (`OPTAGE Inc.`), **`score=7`**, `res=true`, `bc=false` (`0.63s`)
     - `JP-ALT (18086)`: `153.226.x.x`, `AS4713` (`Open Computer Network`), **`score=3`**, `res=true`, `bc=false` (`1.44s`) → **`ASSERT_JP_DISJOINT=True`**
     - `KR-PRI (18085)`: `121.132.x.x`, `AS4766` (`Korea Telecom`), **`score=2`**, `res=true`, `bc=false` (`1.73s`)
     - `KR-ALT (18087)`: `221.155.x.x`, `AS4766` (`KT`), **`score=2`**, `res=true`, `bc=false` (`1.58s`) → **`ASSERT_KR_DISJOINT=True`**
   - **Client safety**: Profile-scoped JS Extend Script (`templates/mihomo/byo-airport-extend.example.js`), verified loop-free (`front_group` untouched) and fail-closed (`REJECT` only, no direct airport fallback).

## Reproduce With `doctor.py`

```bash
python3 automation/doctor.py --redact
```
