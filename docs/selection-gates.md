# Exit Selection Gates & Measurement Discipline

## 1. Three-Layer Verification Pyramid

1. **L1 — Offline Zero-Quota ASN Pre-Check**: Use open local datasets so you never burn API quota guessing hosting vs residential:
   - [`nanoip-org/residential-asn-dataset`](https://github.com/nanoip-org/residential-asn-dataset) (CC BY 4.0) — 1,390 residential carrier ASNs across 33 countries (~137 KB JSON).
   - [`openasn/openasn`](https://github.com/openasn/openasn) (MIT) — Open IP classification database (`residential`, `mobile`, `hosting`, `VPN`, `Tor`).
2. **L2 — Lightweight Patrol Cross-Check (10-minute loop)**: Probe `ip-api` (`hosting` + `as` / `ASN`) plus known hosting ISP keywords and classify into **5 explicit tiers** (`RESIDENTIAL_VERIFIED`, `NON_HOSTING_UNKNOWN`, `SUSPECT_ISP`, `HOSTING`, `DOWN`). Never reduce unknown local ISPs to false failures.
3. **L3 — Manual Deep Audit (on demand only)**: Run [`xykt/IPQuality`](https://github.com/xykt/IPQuality) when onboarding a new exit or investigating a suspect IP. **Do not** run heavy audit scripts inside frequent cron/systemd loops.

## 2. Multi-Source Screening & Risk Tiers

A candidate exit passes only when **all available gates** agree:

1. **Post-connect Geo Match** (mandatory for Route B): Verify actual exit country *through the tunnel*. Never trust API country labels.
2. **Non-Hosting + ASN Check**: `ip-api` must report `hosting=false`, and residential ASN matches promote the exit to `RESIDENTIAL_VERIFIED`.
3. **Purity / Risk Cross-Check**: Cross-check IPPure / Scamalytics / IP2Location where available.

| Tier | Suggested Threshold | Intended Use |
|---|---|---|
| `preferred` | Risk score `≤ 10`, residential ISP | Signup, verification, sensitive logins |
| `standard` | Risk score `≤ 20`, non-hosting | AI / X / Google daily account use |
| `fallback` | Risk score `≤ 35`, non-hosting | Temporary backup (never replace `preferred` solely for speed) |

## 2. Four Measurement Rules That Prevent Self-Inflicted Outages

1. **Never use `score or 99`**: A purity score of `0` is the *best* score, and Python's `or` treats `0` as falsy and turns it into `99`! Always use `score if score is not None else "UNKNOWN"`.
2. **Probe the measurement path first**: If your local probe path is broken, every candidate silently looks "dead". Fail loudly and abort the refresh cycle — never wipe a healthy active exit on a measurement outage.
3. **Give home-broadband links realistic timeouts**: Use `~6s` for health checks (`3s` causes false kills over high-RTT volunteer links). For throughput checks, use a larger sample (`≥25 MB`) or treat `5 MB` as connectivity-only.
4. **Hysteresis (anti-downgrade)**: Do **not** swap a healthy `preferred` exit for a slightly faster lower-tier candidate. Require `N` consecutive failures (default `3`) before triggering failover.
