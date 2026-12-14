#!/usr/bin/env bash
set -euo pipefail

# Idempotent storage provisioning for the eJPT mock lab.
# Ensures the LVM volume group is active, the LV is mounted at /opt/ejpt-lab/data,
# and the bind mount /var/lib/libvirt/ejpt ← /opt/ejpt-lab/data/libvirt exists.
# This script must be run as root.

LV_NAME="ejpt-lab-lv"
VG_NAME="ubuntu-vg"
MOUNT_POINT="/opt/ejpt-lab/data"
LIBVIRT_DIR="/var/lib/libvirt/ejpt"
# The bind source matches the fstab entry: /opt/ejpt-lab/data/libvirt → /var/lib/libvirt/ejpt
LIBVIRT_BIND_SRC="${MOUNT_POINT}/libvirt"

log() { printf '[%s] %s\n' "$(date -u +%FT%TZ)" "$*"; }

# --- 1. Verify LVM volume group exists and activate it ---
if ! vgs | grep -q "$VG_NAME"; then
    log "error: volume group $VG_NAME not found"
    exit 1
fi
if ! lvs --noheadings -o lv_name "${VG_NAME}" 2>/dev/null | awk '{print $1}' | grep -qx "$LV_NAME"; then
    log "error: logical volume $LV_NAME not found in $VG_NAME"
    exit 1
fi
vgchange -ay "$VG_NAME" 2>/dev/null || true

# --- 2. Mount the LV at /opt/ejpt-lab/data if not already ---
if ! mountpoint -q "$MOUNT_POINT" 2>/dev/null; then
    mkdir -p "$MOUNT_POINT"
    mount "/dev/${VG_NAME}/${LV_NAME}" "$MOUNT_POINT" 2>/dev/null || \
        log "warning: mount attempt returned non-zero (may already be mounted)"
fi

# --- 3. Ensure the libvirt subdirectory structure exists ---
mkdir -p "${LIBVIRT_BIND_SRC}/isos"
mkdir -p "${LIBVIRT_BIND_SRC}/images"
chown root:kvm "${LIBVIRT_BIND_SRC}/isos" "${LIBVIRT_BIND_SRC}/images"
chmod 0755 "${LIBVIRT_BIND_SRC}/isos" "${LIBVIRT_BIND_SRC}/images"

# --- 4. Ensure the bind mount target directory and mount exist ---
mkdir -p "$LIBVIRT_DIR"

# Detect a stale bind mount by checking whether the original bind source
# directory still exists on the host filesystem.  If it has been removed
# (e.g. by `rm -rf /opt/ejpt-lab/data`), the bind mount still points at
# a deleted inode and all writes will fail with ENOENT.
if [ ! -d "$LIBVIRT_BIND_SRC" ]; then
    log "bind source directory missing (${LIBVIRT_BIND_SRC}); rebuilding bind mount"
    umount "$LIBVIRT_DIR" 2>/dev/null || true
    mkdir -p "$LIBVIRT_BIND_SRC"
    mount --bind "${LIBVIRT_BIND_SRC}" "$LIBVIRT_DIR"
elif ! mountpoint -q "$LIBVIRT_DIR" 2>/dev/null; then
    log "bind mount missing; creating"
    mount --bind "${LIBVIRT_BIND_SRC}" "$LIBVIRT_DIR"
else
    log "bind mount healthy; leaving it in place"
fi

chown root:kvm "$LIBVIRT_DIR"
chmod 0755 "$LIBVIRT_DIR"

# --- 5. Confirm ---
echo "Storage ready:"
echo "  LV mounted at:  $MOUNT_POINT"
echo "  Bind mount:     $LIBVIRT_BIND_SRC → $LIBVIRT_DIR"
ls -laL "$LIBVIRT_DIR"
ls -laL "${LIBVIRT_BIND_SRC}"
