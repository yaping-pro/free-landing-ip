#!/usr/bin/env bash
set -euo pipefail

# Loopback-only launcher for Route C (Xray freedom redirect + ProxyIP pool).
# WARNING: CF-class fallback ONLY. NEVER use as the sole exit for sensitive logins.

CONFIG_PATH="${1:-${XDG_CONFIG_HOME:-$HOME/.config}/free-landing-ip/xray-proxyip.json}"
DRY_RUN=0

if [[ "${1:-}" == "--dry-run" || "${2:-}" == "--dry-run" ]]; then
  DRY_RUN=1
  if [[ "${1:-}" == "--dry-run" ]]; then
    CONFIG_PATH="${XDG_CONFIG_HOME:-$HOME/.config}/free-landing-ip/xray-proxyip.json"
  fi
fi

if [[ "$DRY_RUN" -eq 1 ]]; then
  echo "[dry-run] Route C Xray sidecar"
  echo "[dry-run] Config path: $CONFIG_PATH"
  echo "[dry-run] Bind target: 127.0.0.1:18083 (loopback only)"
  echo "[dry-run] Reminder: CF-class fallback ONLY; never use as sole exit for sensitive logins."
  exit 0
fi

if ! command -v xray >/dev/null 2>&1; then
  echo "xray binary not found. Install Xray-core first before enabling Route C." >&2
  exit 1
fi

if [[ ! -f "$CONFIG_PATH" ]]; then
  echo "Config not found: $CONFIG_PATH" >&2
  echo "Copy routes/route-c-xray-proxyip/xray-proxyip.example.json and fill a verified ProxyIP host." >&2
  exit 1
fi

xray run -test -config "$CONFIG_PATH"
exec xray run -config "$CONFIG_PATH"
