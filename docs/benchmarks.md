# Benchmarks (Anonymized Template)

> **Status**: Pending real-world 24–48h soak test. All published metrics will be strictly anonymized (`--redact`) with zero VPS IPs, domains, or account identifiers.

## Test Environment (Redacted)
- VPS Class: `1 vCPU / 1 GB RAM + 2 GB Swap` (co-located with existing services)
- Active Profile Tested: `TBD`
- Test Window: `TBD`

## Results Table

| Metric | Daily (VPS Direct) | Route A (URnetwork) | Route B (VPN Gate) | Route C (ProxyIP) |
|---|---|---|---|---|
| Median Latency (`204`) | `TBD` | `TBD` | `TBD` | `TBD` |
| 24h Availability | `TBD` | `TBD` | `TBD` | `TBD` |
| Auto-Failover Recovery | N/A | `TBD` | `TBD` | `TBD` |
| Peak RSS Memory | `TBD` | `TBD` | `TBD` | `TBD` |
| Fail-Closed Leak Test | N/A | `TBD` | `TBD` | `TBD` |

## Reproduce With `doctor.py`

```bash
python3 automation/doctor.py --redact
```
