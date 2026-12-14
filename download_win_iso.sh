#!/usr/bin/env bash
# Resumable single-stream download of the Windows Server 2022 eval ISO.
#
# Writes sequentially into one .part file and renames it only after the size
# matches the published metadata, so there is no assembly step and no chance
# of chunks being concatenated out of order.
#
# curl aborts a stalled transfer via --speed-limit/--speed-time and retries
# with -C - (resume), so a slow or throttled connection cannot wedge the job.

set -uo pipefail

ISO_DIR="/var/lib/libvirt/ejpt/isos"
ISO="win2022-eval.iso"
URL='https://go.microsoft.com/fwlink/p/?LinkID=2195280&clcid=0x409&culture=en-us&country=US'
EXPECTED=5044094976
EXPECTED_SHA256="3e4fa6d8507b554856fc9ca6079cc402df11a8b79344871669f0251535255325"

DST="${ISO_DIR}/${ISO}"
TMP="${ISO_DIR}/${ISO}.part"
LOG="/var/log/ejpt-iso-download.log"

log() { printf '[%s] %s\n' "$(date -u +%FT%TZ)" "$*"; }

mkdir -p "$ISO_DIR"
exec >>"$LOG" 2>&1

if [ -f "$DST" ] && [ "$(stat -c %s "$DST")" -eq "$EXPECTED" ]; then
    log "final image already present at expected size"
    exit 0
fi

# Normalize: any leftover .prefix is just a partial .part.
if [ -f "${ISO_DIR}/${ISO}.prefix" ] && [ ! -f "$TMP" ]; then
    mv -f "${ISO_DIR}/${ISO}.prefix" "$TMP"
    log "renamed existing prefix to ${TMP} ($(stat -c %s "$TMP") bytes)"
fi

for attempt in $(seq 1 200); do
    have=0
    [ -f "$TMP" ] && have="$(stat -c %s "$TMP")"

    if [ "$have" -ge "$EXPECTED" ]; then
        break
    fi

    log "attempt ${attempt}: resuming at byte ${have} of ${EXPECTED}"

    # --speed-limit/--speed-time makes curl give up on a stalled transfer so
    # the retry logic can re-issue the request with -C - instead of hanging.
    curl -fL \
         --retry 3 \
         --retry-delay 5 \
         --speed-limit 50000 \
         --speed-time 90 \
         -C - \
         -o "$TMP" \
         "$URL"

    rc=$?
    now=0
    [ -f "$TMP" ] && now="$(stat -c %s "$TMP")"
    log "curl rc=${rc}, file now ${now} bytes"

    if [ "$rc" -eq 0 ] && [ "$now" -eq "$EXPECTED" ]; then
        break
    fi

    if [ "$rc" -ne 0 ] && [ "$now" -le "$have" ]; then
        log "no progress this attempt; backing off 15s"
        sleep 15
    fi
done

final_size=0
[ -f "$TMP" ] && final_size="$(stat -c %s "$TMP")"

if [ "$final_size" -ne "$EXPECTED" ]; then
    log "error: size ${final_size} != expected ${EXPECTED}; leaving ${TMP} for a later resume"
    exit 1
fi

log "size matches; verifying sha256"
got="$(sha256sum "$TMP" | awk '{print $1}')"
if [ "$got" != "$EXPECTED_SHA256" ]; then
    log "error: sha256 mismatch got=${got} expected=${EXPECTED_SHA256}"
    # Quarantine rather than delete: the bytes may still be salvageable and
    # re-downloading 5 GB is expensive. A fresh run starts a clean .part.
    bad="${ISO_DIR}/${ISO}.bad-${got:0:12}"
    mv -f "$TMP" "$bad"
    log "moved suspect file to ${bad}; the next run starts from byte 0"
    exit 1
fi

mv -f "$TMP" "$DST"
chown root:kvm "$DST"
chmod 0440 "$DST"
printf '%s  %s\n' "$got" "$ISO" > "${ISO_DIR}/${ISO}.sha256"
chmod 0644 "${ISO_DIR}/${ISO}.sha256"
log "download complete and verified: ${DST} (${final_size} bytes)"
