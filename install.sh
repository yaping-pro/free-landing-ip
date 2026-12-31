#!/usr/bin/env bash
set -euo pipefail

# Non-invasive XDG config initializer for free-landing-ip.
# Creates local env/state directories and guides next steps — it does NOT install
# proxy cores or modify existing VPS entry ports, TLS certs, or subscriptions.

PROFILE="lite"
DRY_RUN=0
UNINSTALL=0

CONFIG_DIR="${XDG_CONFIG_HOME:-$HOME/.config}/free-landing-ip"
STATE_DIR="${XDG_STATE_HOME:-$HOME/.local/state}/free-landing-ip"
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

usage() {
  cat <<'EOF'
Usage: bash install.sh [options]

Options:
  --profile <lite|standard|full>  Select route profile (default: lite)
  --dry-run                       Print planned actions without writing anything
  --uninstall                     Remove local XDG config/state created by this installer
  -h, --help                      Show this help message
EOF
}

while [[ $# -gt 0 ]]; do
  case "$1" in
    --profile)
      PROFILE="${2:-}"
      shift 2
      ;;
    --dry-run)
      DRY_RUN=1
      shift
      ;;
    --uninstall)
      UNINSTALL=1
      shift
      ;;
    -h|--help)
      usage
      exit 0
      ;;
    *)
      echo "Unknown option: $1" >&2
      usage
      exit 1
      ;;
  esac
done

case "$PROFILE" in
  lite|standard|full) ;;
  *)
    echo "Invalid --profile: $PROFILE (expected lite, standard, or full)" >&2
    exit 1
    ;;
esac

if [[ "$UNINSTALL" -eq 1 ]]; then
  if [[ "$DRY_RUN" -eq 1 ]]; then
    echo "[dry-run] Would remove: $CONFIG_DIR and $STATE_DIR"
    exit 0
  fi
  rm -rf "$CONFIG_DIR" "$STATE_DIR"
  echo "Removed $CONFIG_DIR and $STATE_DIR. Existing VPS proxy configs were untouched."
  exit 0
fi

if [[ "$DRY_RUN" -eq 1 ]]; then
  echo "[dry-run] Profile: $PROFILE"
  echo "[dry-run] Would create: $CONFIG_DIR (chmod 700)"
  echo "[dry-run] Would create: $STATE_DIR (chmod 700)"
  echo "[dry-run] Would copy .env.example -> $CONFIG_DIR/env (chmod 600) if missing"
  echo "[dry-run] Would NOT modify any existing VPS proxy service, port, or subscription."
  exit 0
fi

mkdir -p "$CONFIG_DIR" "$STATE_DIR"
chmod 700 "$CONFIG_DIR" "$STATE_DIR"

if [[ ! -f "$CONFIG_DIR/env" ]]; then
  cp "$SCRIPT_DIR/.env.example" "$CONFIG_DIR/env"
  sed -i.bak "s/^FLIP_PROFILE=.*/FLIP_PROFILE=${PROFILE}/" "$CONFIG_DIR/env" && rm -f "$CONFIG_DIR/env.bak"
  chmod 600 "$CONFIG_DIR/env"
  echo "Created $CONFIG_DIR/env (chmod 600) with FLIP_PROFILE=${PROFILE}"
else
  echo "Preserved existing $CONFIG_DIR/env"
fi

echo "Next steps (blueprints & templates are not auto-deployed):"
echo "  1. Edit $CONFIG_DIR/env with your own credentials (if enabling Route A)."
echo "  2. Apply the matching route & template from routes/ and templates/."
echo "  3. Run: python3 automation/verify-fail-closed.py"
echo "  4. Run: python3 automation/doctor.py --redact"
