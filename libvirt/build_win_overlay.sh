#!/usr/bin/env bash
set -euo pipefail

MODE="${1:---recreate}"
IMG_DIR="/var/lib/libvirt/ejpt/images"
BASE_IMG="${IMG_DIR}/win2022-base.qcow2"
READY_FILE="${IMG_DIR}/win2022-base.READY"
OVERLAY_IMG="${IMG_DIR}/win2022-overlay.qcow2"
OVERLAY_STAMP="${IMG_DIR}/win2022-overlay.stamp"
DOMAIN="ejpt-win"
LOG="/var/log/ejpt-win-overlay.log"

log() { printf '[%s] %s\n' "$(date -u +%FT%TZ)" "$*"; }
exec > >(tee -a "$LOG") 2>&1

if [ ! -f "$READY_FILE" ] || [ ! -f "$BASE_IMG" ]; then
  log "windows base not ready (missing $READY_FILE); skipping int-win"
  exit 0
fi

defined() { virsh dominfo "$DOMAIN" >/dev/null 2>&1; }
running() { [ "$(virsh domstate "$DOMAIN" 2>/dev/null || true)" = "running" ]; }

define_domain() {
  virsh define /dev/stdin <<XML
<domain type='kvm'>
  <name>${DOMAIN}</name>
  <memory unit='MiB'>4096</memory>
  <currentMemory unit='MiB'>4096</currentMemory>
  <vcpu placement='static'>2</vcpu>
  <os>
    <type arch='x86_64'>hvm</type>
    <boot dev='hd'/>
  </os>
  <features>
    <acpi/>
    <apic/>
  </features>
  <cpu mode='host-passthrough' check='none'/>
  <clock offset='localtime'/>
  <on_poweroff>destroy</on_poweroff>
  <on_reboot>restart</on_reboot>
  <on_crash>destroy</on_crash>
  <devices>
    <disk type='file' device='disk'>
      <driver name='qemu' type='qcow2'/>
      <source file='${OVERLAY_IMG}'/>
      <target dev='sda' bus='sata'/>
    </disk>
    <interface type='network'>
      <source network='ejpt-internal'/>
      <model type='e1000e'/>
    </interface>
    <channel type='unix'>
      <target type='virtio' name='org.qemu.guest_agent.0'/>
    </channel>
    <graphics type='vnc' listen='127.0.0.1' port='-1' autoport='yes'/>
    <video>
      <model type='vga'/>
    </video>
  </devices>
</domain>
XML
}

case "$MODE" in
  --start)
    if [ ! -f "$OVERLAY_IMG" ]; then
      log "error: overlay missing; use --recreate"
      exit 1
    fi
    defined || define_domain >/dev/null
    running || virsh start "$DOMAIN" >/dev/null
    log "int-win started from existing overlay"
    exit 0
    ;;
  --recreate) ;;
  *)
    log "error: unknown mode ${MODE}"
    exit 2
    ;;
esac

log "=== rebuild ${DOMAIN} overlay ==="

if defined; then
  virsh destroy "$DOMAIN" >/dev/null 2>&1 || true
  virsh undefine "$DOMAIN" --nvram >/dev/null 2>&1 || virsh undefine "$DOMAIN" >/dev/null 2>&1 || true
fi

rm -f "$OVERLAY_IMG" "$OVERLAY_STAMP"
qemu-img create -f qcow2 -F qcow2 -b "$BASE_IMG" "$OVERLAY_IMG" 40G
chown root:kvm "$OVERLAY_IMG"
chmod 0660 "$OVERLAY_IMG"

define_domain >/dev/null
virsh start "$DOMAIN" >/dev/null
log "domain started; waiting for guest agent"

deadline=$(( $(date +%s) + 180 ))
until virsh qemu-agent-command "$DOMAIN" '{"execute":"guest-ping"}' >/dev/null 2>&1; do
  if [ "$(date +%s)" -ge "$deadline" ]; then
    log "error: guest agent did not answer within 180s"
    exit 1
  fi
  sleep 3
done
log "guest agent online; provisioning seeded content"

if ! python3 /opt/ejpt-lab/libvirt/provision_win.py; then
  log "error: provisioning failed; domain left running for inspection"
  exit 1
fi

cat > "$OVERLAY_STAMP" <<EOF
provisioned_utc=$(date -u +%FT%TZ)
overlay=$OVERLAY_IMG
base=$BASE_IMG
EOF
chmod 0644 "$OVERLAY_STAMP"
log "=== ${DOMAIN} overlay ready ==="
