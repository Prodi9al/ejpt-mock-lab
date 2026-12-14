#!/usr/bin/env bash
# Watch for the Windows eval ISO to finish downloading, then build the base
# image, build the overlay, and run the full verifier. Logs to
# /var/log/ejpt-windows-chain.log.

set -uo pipefail

ISO_DIR="/var/lib/libvirt/ejpt/isos"
WIN_ISO="${ISO_DIR}/win2022-eval.iso"
EXPECTED=5044094976

IMG_DIR="/var/lib/libvirt/ejpt/images"
READY="${IMG_DIR}/win2022-base.READY"
OVERLAY_STAMP="${IMG_DIR}/win2022-overlay.stamp"

log() { printf '[%s] %s\n' "$(date -u +%FT%TZ)" "$*"; }

log "waiting for ${WIN_ISO} to be complete"
while true; do
    if [ -f "$WIN_ISO" ]; then
        size="$(stat -c %s "$WIN_ISO")"
        if [ "$size" -eq "$EXPECTED" ]; then
            log "ISO complete (${size} bytes); starting base build"
            break
        fi
        log "ISO present but size ${size} != ${EXPECTED}; waiting"
    fi
    # Abort only if neither the downloader nor the builder is alive.
    if ! pgrep -f "download_win_iso.sh" >/dev/null 2>&1 \
       && ! pgrep -f "download_isos.py" >/dev/null 2>&1 \
       && ! pgrep -f "download_iso_parallel.py" >/dev/null 2>&1 \
       && ! pgrep -f "curl.*win2022-eval.iso" >/dev/null 2>&1 \
       && ! pgrep -f "build_win_base" >/dev/null 2>&1; then
        log "error: no ISO, no active download, and no build running; aborting"
        exit 1
    fi
    sleep 20
done

sleep 5

log "running build_win_base.sh"
/opt/ejpt-lab/libvirt/build_win_base.sh
rc=$?
log "build_win_base.sh exited with ${rc}"
[ "$rc" -ne 0 ] && exit "$rc"

log "base image ready; building overlay"
if ! /opt/ejpt-lab/libvirt/build_win_overlay.sh --recreate; then
    log "error: overlay build failed"
    exit 1
fi

if [ ! -f "$OVERLAY_STAMP" ]; then
    log "error: overlay stamp missing after build"
    exit 1
fi

log "running verify_lab.py"
python3 /opt/ejpt-lab/verify_lab.py
log "verify_lab.py exited with $?"
log "=== windows chain complete ==="
