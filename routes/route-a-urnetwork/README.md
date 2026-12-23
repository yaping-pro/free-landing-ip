# Route A — URnetwork Hosted HTTPS Proxy

- **Status**: `Active` | **Last Verified**: `2026-12-23`
- **Recommended Profile**: `lite` (lowest RAM, zero extra proxy core)
- **Role**: Primary clean exit for **AI / X / Google / Signup & Verification**

## Why Use It
- Free tier permanently provides **30 GiB/day** (resets daily at `00:00 UTC`, unused quota does not roll over, traffic pauses until reset, no credit card required).
- Supports standard **HTTPS CONNECT hosted proxy** on the free tier (SOCKS5 and WireGuard profiles require UR Pro).
- Zero extra tunnel process needed — plug directly into `sing-box` or `mihomo` outbound routing.

## Key Limits & Gotchas
1. **1 active exit per account** on the free tier. Do not expect multi-country simultaneous exits from a single account.
2. **Subdomain-token auth & non-443 port**: Empty-password `http+tls` auth often fails; use `<lowercase-token>.<edge-host>` with `tls: true` and omit `username`/`password`. **Always copy the exact port from your proxy URL** (observed live: `7119` on `*.bringyour.com`, **not** `443`).
3. **Not end-to-end sealed**: Unlike URnetwork's native app, hosted HTTPS proxies terminate TLS at the operator layer (explicitly stated in URnetwork's UI). Rely on strict zero-log claims, and never send ultra-sensitive traffic through any shared exit.
4. **Hysteresis over speed chasing**: Because volunteer peers go offline/drift, keep a healthy passing exit sticky rather than swapping frequently for marginal speed gains.

## Setup Outline
1. Register your own free account at `https://ur.io/zh/app` (or `https://ur.io`).
2. Obtain your API credential / hosted HTTPS proxy profile and store it **only** in `~/.config/free-landing-ip/env` (`chmod 600`).
3. See [`profile.example.json`](./profile.example.json) for the redacted field contract.
4. Attach the outbound to your sensitive group with `fail-closed` (`REJECT` fallback) and `UDP:443` blocked.

## Upstream Reference
- Screening & tier discipline: [`Jonnyhlkw/free-home-line`](https://github.com/Jonnyhlkw/free-home-line) (MIT)
