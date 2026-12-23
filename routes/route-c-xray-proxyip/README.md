# Route C — ProxyIP Pool + Xray `freedom redirect`

- **Status**: `Experimental` | **Last Verified**: `2026-12-23`
- **Recommended Profile**: `full` (only start Xray sidecar when Route C is enabled)
- **Role**: **Cloudflare-shielded fallback pool ONLY** — **NEVER** use as the sole exit for sensitive logins.

## Why Use It
- Public ProxyIP pools offer dozens of redundant endpoints per ISP/country.
- Effective as an extra fallback layer specifically for Cloudflare-class anti-bot challenges when A/B are busy or rate-limited.

## Critical Compatibility Note
- ProxyIP relays work via **raw TLS SNI forwarding**.
- In practice, **Mihomo cannot reliably shake hands with ProxyIP relays directly**. Use an **Xray** sidecar with a `freedom` outbound using `redirect` (see [`xray-proxyip.example.json`](./xray-proxyip.example.json)).

## Key Risks & Discipline
1. **Not full-web**: Non-TLS and non-CF targets frequently fail. Keep Route C isolated in its own dedicated group (`CF-Fallback`).
2. **Untrusted public nodes**: Operators of public ProxyIP endpoints are anonymous. Never send passwords, payment details, or session tokens exclusively over Route C.
3. **Strict admission**: Filter candidates by ASN (consumer ISP only), live TLS dial test, and risk score (`< 10%`) before admitting them into the pool.

## Quick Enable (Experimental, CF Fallback ONLY)
```bash
# 1. Copy example config and fill a verified ProxyIP host
cp routes/route-c-xray-proxyip/xray-proxyip.example.json ~/.config/free-landing-ip/xray-proxyip.json

# 2. Dry-run launcher check
bash routes/route-c-xray-proxyip/run-sidecar.sh --dry-run

# 3. Start loopback-only Xray sidecar on 127.0.0.1:18083
bash routes/route-c-xray-proxyip/run-sidecar.sh
```

## Files
- [`run-sidecar.sh`](./run-sidecar.sh) — Loopback-only Xray sidecar launcher (`--dry-run` supported).
- [`xray-proxyip.example.json`](./xray-proxyip.example.json) — Loopback-only Xray sidecar skeleton.

## Reference
- Public synthesis of heterogeneous pooling & Xray `freedom redirect`: [`@404jsh`](https://x.com/404jsh/status/2134607621374251486)
