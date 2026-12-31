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

## 3. Why `ip-api` Alone Is Not Enough (Field Incident)

A real Charter/Spectrum residential exit (`AS12271`, `hosting=false`, `proxy=false`, clean on Firehol / IPsum / Spamhaus / X4BNet) still scored **Scamalytics Fraud Score = 92** because the same home-broadband host had been listed on a commercial residential-proxy pool (IPRoyal, seen 7 consecutive days), flagged by **OpenResProxy**, and reported on **AbuseIPDB** for automated bot traffic within the same week.

**Design takeaway**: Static ASN / offline blocklists cannot catch *freshly tainted real residential IPs*. Keep **orthogonal signals** separated:

1. **L1 offline (0 quota)** — `nanoip-org/residential-asn-dataset`, `openasn/openasn`, plus optional `stamparm/ipsum`, `firehol/blocklist-ipsets`, `X4BNet/lists_vpn`, `brianhama/bad-asn-list`.
2. **L2 event-driven JSON APIs (`automation/reputation.py`)** — Query **only when the egress IP changes or cache TTL expires** (default `10800s`), cutting quota burn by >90%. Recommended providers: `proxycheck.io`, `api.ipapi.is`, and `AbuseIPDB APIv2`. Never scrape HTML pages inside cron loops.
3. **L3 manual deep audit (on demand)** — [`xykt/IPQuality`](https://github.com/xykt/IPQuality) (and [`zouchenzhen/proxy-audit`](https://github.com/zouchenzhen/proxy-audit) for batch node screening).
4. **L4 real business SLI** — HTTP 403/429 and Cloudflare Turnstile challenge rates are the ground truth; external risk scores are predictors.

## 4. Three-State Semantics, Tier Isolation & Circuit Breaker

- **Three verdicts**: `CLEAN` | `TAINTED` | `UNKNOWN`. Never convert `UNKNOWN` (timeout, 429, missing API key) into `99` and never treat score `0` as falsy.
- **Tier isolation (blast radius)**:
  - `tier0` (signup, payment, primary accounts): use a dedicated low-reuse exit; **fail-closed** on `TAINTED` or circuit open.
  - `tier1` (daily AI / X / Google): keep sticky when healthy; switch on `TAINTED` unless the circuit breaker is open.
  - `tier2` (disposable browsing): keep any reachable exit.
- **Circuit breaker**: Track switches inside a sliding window (default `3` switches per `1800s`). When a shared pool is broadly tainted, stop thrashing, mark it `DEGRADED`, and alert rather than burning quota or breaking sessions.

## 5. Four Measurement Rules That Prevent Self-Inflicted Outages

1. **Never use `score or 99`**: A purity score of `0` is the *best* score, and Python's `or` treats `0` as falsy and turns it into `99`! Always use `score if score is not None else "UNKNOWN"`.
2. **Probe the measurement path first**: If your local probe path is broken, every candidate silently looks "dead". Fail loudly and abort the refresh cycle — never wipe a healthy active exit on a measurement outage.
3. **Give home-broadband links realistic timeouts**: Use `~6s` for health checks (`3s` causes false kills over high-RTT volunteer links). For throughput checks, use a larger sample (`≥25 MB`) or treat `5 MB` as connectivity-only.
4. **Hysteresis (anti-downgrade)**: Do **not** swap a healthy `preferred` exit for a slightly faster lower-tier candidate. Require `N` consecutive failures (default `3`) before triggering failover.
