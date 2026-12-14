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

# A bind mount whose source directory was removed stays mounted but points at a
# deleted inode: it lists as empty and every write fails with ENOENT. The
# kernel records that in mountinfo as a root ending in "//deleted". Detect it
# and rebuild the bind; otherwise leave a healthy mount alone so in-flight
# downloads and running guests are not disturbed.
bind_root="$(awk -v mp="$LIBVIRT_DIR" '$5 == mp { print $4; exit }' /proc/self/mountinfo)"
bind_stale=0
if [ -n "$bind_root" ]; then
    case "$bind_root" in
        *//deleted*|*deleted*) bind_stale=1 ;;
    esac
fi

if [ "$bind_stale" -eq 1 ]; then
    log "stale bind mount detected (${bind_root}); rebuilding"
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
