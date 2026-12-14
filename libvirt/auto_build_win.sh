#!/usr/bin/env bash
set -uo pipefail

LOG="/var/log/ejpt-win-autobuild.log"
STATUS="/var/lib/libvirt/ejpt/images/autobuild.status"
ISO="/var/lib/libvirt/ejpt/isos/win2022-eval.iso"
EXPECTED=5044094976

exec >>"$LOG" 2>&1
say() { printf '[%s] %s\n' "$(date -u +%FT%TZ)" "$*"; }

say "autobuild armed; waiting for win2022-eval.iso"

complete=0
for _ in $(seq 1 1200); do
  state="$(systemctl show ejpt-win-iso.service -p ActiveState --value 2>/dev/null || true)"
  if [ "$state" != "active" ] && [ "$state" != "activating" ] && [ "$state" != "deactivating" ]; then
    first="$(stat -c %s "$ISO" 2>/dev/null || echo 0)"
    sleep 20
    second="$(stat -c %s "$ISO" 2>/dev/null || echo 0)"
    state2="$(systemctl show ejpt-win-iso.service -p ActiveState --value 2>/dev/null || true)"
    if [ "$state2" != "active" ] && [ "$state2" != "activating" ] && [ "$state2" != "deactivating" ] && [ "$first" = "$second" ]; then
      if [ "$second" -eq "$EXPECTED" ]; then
        complete=1
        break
      fi
      say "download ended at ${second} bytes (expected ${EXPECTED}); aborting"
      echo "download-incomplete size=$second" > "$STATUS"
      exit 1
    fi
  fi
  sleep 20
done

if [ "$complete" -ne 1 ]; then
  say "timed out waiting for the ISO; aborting"
  echo "timeout" > "$STATUS"
  exit 1
fi

say "ISO complete; starting base build"
exec 8>"/run/ejpt-lab/lab.lock"
flock -x 8
if ! /opt/ejpt-lab/libvirt/build_win_base.sh; then
  say "base build failed; see /var/log/ejpt-win-base-build.log"
  echo "base-failed" > "$STATUS"
  exit 1
fi
echo "base-ok" > "$STATUS"

say "base built; creating overlay and provisioning"
if ! /opt/ejpt-lab/libvirt/build_win_overlay.sh --recreate; then
  say "overlay build/provisioning failed; see /var/log/ejpt-win-overlay.log"
  echo "overlay-failed" > "$STATUS"
  exit 1
fi
echo "overlay-ok" > "$STATUS"

if python3 /opt/ejpt-lab/verify_lab.py; then
  say "verification passed"
  echo "verified" > "$STATUS"
else
  say "verification failed; inspect the verifier output in this log"
  echo "verify-failed" > "$STATUS"
  exit 1
fi

say "autobuild complete"
