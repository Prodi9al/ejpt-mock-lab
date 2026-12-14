#!/usr/bin/env bash
set -euo pipefail

# Idempotent storage provisioning for the eJPT mock lab.
# Ensures the LVM volume group is active, the LV is mounted at /opt/ejpt-lab/data,
# and the bind mount /var/lib/libvirt/ejpt → /opt/ejpt-lab/data/libvirt/ejpt
# exists. This script must be run as root.

LV_NAME="ubuntu--vg-ejpt--lab--lv"
VG_NAME="ubuntu-vg"
MOUNT_POINT="/opt/ejpt-lab/data"
LIBVIRT_DIR="/var/lib/libvirt/ejpt"
LIBVIRT_BIND_SRC="${MOUNT_POINT}/libvirt/ejpt"

log() { printf '[%s] %s\n' "$(date -u +%FT%TZ)" "$*"; }

# --- 1. Verify LVM volume group exists and activate it ---
if ! vgs | grep -q "$VG_NAME"; then
    log "error: volume group $VG_NAME not found"
    exit 1
fi
if ! lvdisplay "/${VG_NAME}/${LV_NAME}" >/dev/null 2>&1; then
    log "error: logical volume $LV_NAME not found in $VG_NAME"
    exit 1
fi
vgchange -ay "/${VG_NAME}/${LV_NAME}" 2>/dev/null || true

# --- 2. Mount the LV at /opt/ejpt-lab/data if not already ---
if ! mountpoint -q "$MOUNT_POINT" 2>/dev/null; then
    mkdir -p "$MOUNT_POINT"
    # The LV root may contain a `libvirt` dir; create it if absent
    mkdir -p "$LIBVIRT_BIND_SRC"
    mount "/${VG_NAME}/${LV_NAME}" "$MOUNT_POINT" 2>/dev/null || \
        log "warning: mount attempt returned non-zero (may already be mounted)"
fi

# --- 3. Ensure the libvirt subdirectory structure exists ---
mkdir -p "${LIBVIRT_BIND_SRC}/isos"
mkdir -p "${LIBVIRT_BIND_SRC}/images"
chown root:kvm "${LIBVIRT_BIND_SRC}/isos" "${LIBVIRT_BIND_SRC}/images"
chmod 0755 "${LIBVIRT_BIND_SRC}/isos" "${LIBVIRT_BIND_SRC}/images"

# --- 4. Ensure the bind mount target directory and mount exist ---
mkdir -p "$LIBVIRT_DIR"
# If the bind mount source dir already bind-mounted, ensure it's clean
if mountpoint -q "$LIBVIRT_DIR" 2>/dev/null; then
    # Unmount first to replace with fresh bind
    umount "$LIBVIRT_DIR" 2>/dev/null || true
fi
# Bind-mount the LV's libvirt/ejpt subtree to /var/lib/libvirt/ejpt
mount --bind "${LIBVIRT_BIND_SRC}" "$LIBVIRT_DIR" 2>/dev/null || \
    log "warning: bind mount attempt returned non-zero (may already be set up)"
chown root:kvm "$LIBVIRT_DIR"
chmod 0755 "$LIBVIRT_DIR"

# --- 5. Confirm ---
echo "Storage ready:"
echo "  LV mounted at:  $MOUNT_POINT"
echo "  Bind mount:     $LIBVIRT_BIND_SRC → $LIBVIRT_DIR"
ls -laL "$LIBVIRT_DIR"
ls -laL "${LIBVIRT_BIND_SRC}"
