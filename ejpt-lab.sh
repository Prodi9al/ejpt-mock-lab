#!/usr/bin/env bash
set -euo pipefail

ACTION="${1:-status}"
COMPOSE_FILE="/opt/ejpt-lab/compose/docker-compose.yml"
LOCK_FILE="/run/ejpt-lab/lab.lock"
WIN_DIR="/var/lib/libvirt/ejpt/images"
WIN_BASE_READY="${WIN_DIR}/win2022-base.READY"
WIN_OVERLAY="${WIN_DIR}/win2022-overlay.qcow2"
WIN_DOMAIN="ejpt-win"
WIN_BUILDER="/opt/ejpt-lab/libvirt/build_win_overlay.sh"

mkdir -p "$(dirname "$LOCK_FILE")"
exec 9>"$LOCK_FILE"
flock -x 9

win_running() { [ "$(virsh domstate "$WIN_DOMAIN" 2>/dev/null || true)" = "running" ]; }

win_up() {
  if [ ! -f "$WIN_BASE_READY" ]; then
    echo "Windows base image not built yet; int-win left offline."
    return 0
  fi
  if [ -f "$WIN_OVERLAY" ]; then
    "$WIN_BUILDER" --start
  else
    "$WIN_BUILDER" --recreate
  fi
}

win_down() {
  if virsh dominfo "$WIN_DOMAIN" >/dev/null 2>&1 && win_running; then
    virsh destroy "$WIN_DOMAIN" >/dev/null 2>&1 || true
  fi
}

case "$ACTION" in
  start)
    virsh net-start ejpt-internal 2>/dev/null || true
    docker compose -f "$COMPOSE_FILE" up -d --build
    win_up
    echo "eJPT lab started. DMZ entry: http://10.10.10.10 (Tailscale subnet 10.10.10.0/24)"
    ;;
  stop)
    win_down
    docker compose -f "$COMPOSE_FILE" down
    echo "eJPT lab stopped."
    ;;
  revert)
    started=$SECONDS
    virsh net-start ejpt-internal 2>/dev/null || true
    win_down
    docker compose -f "$COMPOSE_FILE" down -v
    docker compose -f "$COMPOSE_FILE" up -d --build
    if [ -f "$WIN_BASE_READY" ]; then "$WIN_BUILDER" --recreate; fi
    echo "eJPT lab reverted (same seed preserved) in $((SECONDS - started))s. DMZ entry: http://10.10.10.10"
    ;;
  reset)
    started=$SECONDS
    /opt/ejpt-lab/secrets/generate_seed.py >/dev/null
    virsh net-start ejpt-internal 2>/dev/null || true
    win_down
    docker compose -f "$COMPOSE_FILE" down -v
    docker compose -f "$COMPOSE_FILE" up -d --build
    if [ -f "$WIN_BASE_READY" ]; then "$WIN_BUILDER" --recreate; fi
    echo "eJPT lab reset with fresh seed in $((SECONDS - started))s. DMZ entry: http://10.10.10.10"
    ;;
  status)
    docker compose -f "$COMPOSE_FILE" ps --format "table {{.Name}}\t{{.Status}}"
    win_state="$(virsh domstate "$WIN_DOMAIN" 2>/dev/null || true)"
    [ -n "$win_state" ] || win_state="not defined"
    printf 'int-win: %s' "$win_state"
    if [ -f "${WIN_DIR}/win2022-overlay.stamp" ]; then
      printf ' (overlay provisioned %s)\n' "$(sed -n 's/^provisioned_utc=//p' "${WIN_DIR}/win2022-overlay.stamp")"
    else
      printf ' (no overlay)\n'
    fi
    ;;
  *)
    echo "Unsupported action: $ACTION" >&2
    exit 2
    ;;
esac
