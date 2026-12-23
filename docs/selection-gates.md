# Exit Selection Gates & Measurement Discipline

## 1. Multi-Source Screening (Never Trust One Score)

A candidate exit passes only when **all available gates** agree:

1. **Post-connect Geo Match** (mandatory for Route B): Verify actual exit country *through the tunnel*. Never trust API country labels.
2. **Non-Hosting Check**: `ip-api` (or equivalent) must report `hosting=false`. Reject obvious cloud/datacenter ASNs immediately to save API quota.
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
