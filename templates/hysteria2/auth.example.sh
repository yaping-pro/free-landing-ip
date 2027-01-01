#!/bin/sh
# Install to /etc/hysteria/auth.sh (chown root:hysteria && chmod 0750).
# Backward-compatible: legacy single-password clients map to `direct`;
# prefixed credentials (`home-us:<PW>`, `home-jp:<PW>`, `home-kr:<PW>`) route
# to loopback-only residential landing sidecars via Hysteria v2.14.0+ ACLs.
#
# Hysteria invokes: /etc/hysteria/auth.sh <addr> <auth> <tx>

PW="REPLACE_WITH_SHARED_PASSWORD"

case "$2" in
  "$PW") echo "direct"; exit 0 ;;
  "home-us:$PW") echo "home-us"; exit 0 ;;
  "home-jp:$PW") echo "home-jp"; exit 0 ;;
  "home-kr:$PW") echo "home-kr"; exit 0 ;;
  *) exit 1 ;;
esac
