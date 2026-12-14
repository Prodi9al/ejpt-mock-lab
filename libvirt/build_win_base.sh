#!/usr/bin/env bash
set -euo pipefail

ISO_DIR="/var/lib/libvirt/ejpt/isos"
IMG_DIR="/var/lib/libvirt/ejpt/images"
WIN_ISO="${ISO_DIR}/win2022-eval.iso"
VIRTIO_ISO="${ISO_DIR}/virtio-win.iso"
BASE_IMG="${IMG_DIR}/win2022-base.qcow2"
UNATTEND_ISO="${ISO_DIR}/autounattend.iso"
WIN_BASE_ENV="/opt/ejpt-lab/secrets/win-base.env"
CHECKSUM_FILE="/opt/ejpt-lab/libvirt/iso_checksums.sha256"
STAMP_FILE="${IMG_DIR}/win2022-base.stamp"
READY_FILE="${IMG_DIR}/win2022-base.READY"
BUILD_LOG="/var/log/ejpt-win-base-build.log"
DOMAIN="ejpt-win-base"
EXPECTED_WIN_BYTES="5044094976"
MIN_VIRTIO_BYTES="800000000"
BUILD_TIMEOUT="2400"
NBD="/dev/nbd0"

if [ ! -b "$NBD" ]; then modprobe nbd max_part=16 || { log "error: cannot load nbd module"; exit 1; }; fi

log() { printf '[%s] %s\n' "$(date -u +%FT%TZ)" "$*"; }
exec > >(tee -a "$BUILD_LOG") 2>&1

log "=== build_win_base start ==="

# --- Preconditions: download finished, sizes match published metadata ---
state="$(systemctl show ejpt-win-iso.service -p ActiveState --value 2>/dev/null || true)"
case "$state" in
  active|activating|reloading|deactivating)
    log "error: ejpt-win-iso.service is still ${state}; refusing to build"
    exit 1
    ;;
esac
for pid in $(pgrep -x curl 2>/dev/null || true); do
  if tr '\0' ' ' < "/proc/${pid}/cmdline" 2>/dev/null | grep -q -- "$WIN_ISO"; then
    log "error: curl writer pid ${pid} for win2022-eval.iso is still running"
    exit 1
  fi
done
for f in "$WIN_ISO" "$VIRTIO_ISO"; do
  if [ ! -f "$f" ]; then
    log "error: missing $f"
    exit 1
  fi
done
win_size="$(stat -c %s "$WIN_ISO")"
if [ "$win_size" -ne "$EXPECTED_WIN_BYTES" ]; then
  log "error: win2022-eval.iso size ${win_size} != expected ${EXPECTED_WIN_BYTES}; delete and re-download"
  exit 1
fi
virtio_size="$(stat -c %s "$VIRTIO_ISO")"
if [ "$virtio_size" -lt "$MIN_VIRTIO_BYTES" ]; then
  log "error: virtio-win.iso size ${virtio_size} is too small"
  exit 1
fi

# --- Record hashes and sizes for later rebuild comparison ---
{
  sha256sum "$VIRTIO_ISO" "$WIN_ISO"
  stat -c 'size %s %n' "$VIRTIO_ISO" "$WIN_ISO"
} | tee "$CHECKSUM_FILE"
chmod 0644 "$CHECKSUM_FILE"

# --- Mount ISO read-only, verify the WIM, select Desktop Experience ---
MNT="$(mktemp -d /tmp/win2022.mnt.XXXXXX)"
WORK=""
cleanup() {
  if mountpoint -q "$MNT" 2>/dev/null; then umount "$MNT" || true; fi
  rmdir "$MNT" 2>/dev/null || true
  [ -n "$WORK" ] && rm -rf "$WORK" || true
  rm -f "$UNATTEND_ISO"
}
trap cleanup EXIT

mount -o loop,ro "$WIN_ISO" "$MNT"
if [ ! -f "$MNT/sources/install.wim" ]; then
  log "error: sources/install.wim not present in ISO"
  exit 1
fi

log "--- wimverify ---"
if ! wimverify "$MNT/sources/install.wim"; then
  log "error: wimverify failed; the ISO is corrupt. Delete and re-download once."
  exit 1
fi

log "--- wiminfo ---"
wiminfo "$MNT/sources/install.wim" | grep -E '^(Index|Name|Description|Edition|Architecture):' || true

IMAGE_NAME="$(python3 - "$MNT/sources/install.wim" <<'PY'
import re, subprocess, sys
text = subprocess.check_output(["wiminfo", sys.argv[1]], text=True, errors="replace")
blocks = re.split(r"\n(?=Index:)", text)
cands = []
for block in blocks:
    idx = re.search(r"^Index:\s*(\d+)", block, re.M)
    name = re.search(r"^Name:\s*(.+?)\s*$", block, re.M)
    if idx and name:
        cands.append((idx.group(1), name.group(1)))
sys.stderr.write("candidates: " + "; ".join(f"{i}={n}" for i, n in cands) + "\n")
desktop = [n for _, n in cands if "desktop" in n.lower()]
if len(desktop) == 1:
    print(desktop[0]); sys.exit(0)
std = [n for _, n in cands if "standard" in n.lower() and "core" not in n.lower()]
if len(std) == 1:
    sys.stderr.write(f"note: selecting sole non-Core Standard image as Desktop Experience: {std[0]}\n")
    print(std[0]); sys.exit(0)
sys.stderr.write(f"error: cannot select a unique Standard image; candidates={cands!r}\n")
sys.exit(1)
PY
)" || {
  log "error: could not select a unique Standard Desktop Experience image"
  exit 1
}
log "selected image: ${IMAGE_NAME}"
umount "$MNT"

# --- Dedicated throwaway base-image Administrator password ---
if [ ! -f "$WIN_BASE_ENV" ]; then
  ADMIN_PASS="Adm!$(openssl rand -hex 16)"
  printf 'WIN_ADMIN_PASS=%s\n' "$ADMIN_PASS" > "$WIN_BASE_ENV"
  chmod 0600 "$WIN_BASE_ENV"
  chown root:root "$WIN_BASE_ENV"
fi
# shellcheck source=/dev/null
source "$WIN_BASE_ENV"
if [ -z "${WIN_ADMIN_PASS:-}" ]; then
  log "error: WIN_ADMIN_PASS missing from $WIN_BASE_ENV"
  exit 1
fi

# --- Build unattend ISO (password only in autounattend.xml; ISO deleted at exit) ---
WORK="$(mktemp -d /tmp/unattend.XXXXXX)"

cat > "${WORK}/ejpt-firstlogon.ps1" <<'PS1'
$ErrorActionPreference = 'Continue'
$logPath = 'C:\Windows\Temp\ejpt-firstlogon.log'
New-Item -ItemType Directory -Path 'C:\Windows\Temp' -Force | Out-Null
function Log($m) { try { "$(Get-Date -Format o) $m" | Out-File -LiteralPath $logPath -Append -Encoding ascii } catch {} }
Log 'firstlogon start'

try {
  $ad = Get-NetAdapter -Physical | Where-Object { $_.Status -eq 'Up' } | Select-Object -First 1
  if ($ad) {
    New-NetIPAddress -InterfaceIndex $ad.ifIndex -IPAddress 10.10.20.30 -PrefixLength 24 -ErrorAction SilentlyContinue | Out-Null
    Set-NetConnectionProfile -InterfaceIndex $ad.ifIndex -NetworkCategory Private -ErrorAction SilentlyContinue
    Log ('nic ' + $ad.Name + ' idx ' + $ad.ifIndex)
  } else {
    Log 'error: no up physical adapter'
  }
} catch { Log ('net: ' + $_.Exception.Message) }

try {
  Enable-PSRemoting -Force -SkipNetworkProfileCheck
  Set-Item WSMan:\localhost\Service\Auth\Basic -Value $true
  Set-Item WSMan:\localhost\Service\AllowUnencrypted -Value $true
  Set-ItemProperty -Path 'HKLM:\System\CurrentControlSet\Control\Terminal Server' -Name fDenyTSConnections -Value 0
  Enable-NetFirewallRule -DisplayGroup 'File and Printer Sharing' -ErrorAction SilentlyContinue
  Enable-NetFirewallRule -DisplayGroup 'Remote Desktop' -ErrorAction SilentlyContinue
  Enable-NetFirewallRule -Name 'FPS-ICMP4-ERQ-In','WINRM-HTTP-In-TCP','RemoteDesktop-UserMode-In-TCP' -ErrorAction SilentlyContinue
  Log 'remote access configured'
} catch { Log ('remote: ' + $_.Exception.Message) }

Stop-Service wuauserv -Force -ErrorAction SilentlyContinue
Set-Service wuauserv -StartupType Disabled -ErrorAction SilentlyContinue
Add-MpPreference -ExclusionPath 'C:\Backup','C:\ProgramData\eJPT' -ErrorAction SilentlyContinue
powercfg.exe /h off
Log 'updates/defender/power configured'

$src = Get-PSDrive -PSProvider FileSystem | ForEach-Object { Join-Path $_.Root 'sources\sxs' } | Where-Object { Test-Path $_ } | Select-Object -First 1
try {
  if ($src) { $r = Install-WindowsFeature -Name Web-Server -Source $src -ErrorAction Stop }
  else { $r = Install-WindowsFeature -Name Web-Server -ErrorAction Stop }
  Log ('iis success=' + $r.Success + ' restart=' + $r.RestartNeeded)
  Enable-NetFirewallRule -Name 'IIS-WebServerRole-HTTP-In-TCP' -ErrorAction SilentlyContinue
} catch { Log ('iis: ' + $_.Exception.Message) }

$v = Get-PSDrive -PSProvider FileSystem | ForEach-Object { Join-Path $_.Root 'virtio-win-gt-x64.msi' } | Where-Object { Test-Path $_ } | Select-Object -First 1
if ($v) {
  $vr = Split-Path $v -Parent
  $p = Start-Process -FilePath 'msiexec.exe' -ArgumentList @('/i', $v, '/qn', '/norestart') -Wait -PassThru
  Log ('virtio-win-gt-x64 rc=' + $p.ExitCode)
  $ga = Join-Path $vr 'guest-agent\qemu-ga-x86_64.msi'
  if (Test-Path $ga) {
    $p2 = Start-Process -FilePath 'msiexec.exe' -ArgumentList @('/i', $ga, '/qn', '/norestart') -Wait -PassThru
    Log ('qemu-ga rc=' + $p2.ExitCode)
    Set-Service qemu-ga -StartupType Automatic -ErrorAction SilentlyContinue
    Start-Service qemu-ga -ErrorAction SilentlyContinue
  } else {
    Log 'qemu-ga msi not found'
  }
} else {
  Log 'virtio iso not found'
}

# Remove plaintext autologon material before leaving the build
$wl = 'HKLM:\SOFTWARE\Microsoft\Windows NT\CurrentVersion\Winlogon'
Remove-ItemProperty -Path $wl -Name DefaultPassword -ErrorAction SilentlyContinue
Set-ItemProperty -Path $wl -Name AutoAdminLogon -Value '0'
Log 'autologon secret removed'

$targets = @()
$targets += Get-ChildItem -Path 'C:\Windows\Panther' -Recurse -Force -File -ErrorAction SilentlyContinue | Where-Object { $_.Name -like 'unattend*.xml' -or $_.Name -eq 'setupact.log' -or $_.Name -eq 'setuperr.log' }
$targets += Get-ChildItem -Path 'C:\Windows\System32\Sysprep' -Recurse -Force -File -ErrorAction SilentlyContinue | Where-Object { $_.Name -like 'unattend*.xml' -or $_.Name -like 'setup*.log' }
$targets += Get-ChildItem -Path 'C:\Windows\Setup\Scripts' -Recurse -Force -File -ErrorAction SilentlyContinue
foreach ($t in $targets) {
  try { Remove-Item -LiteralPath $t.FullName -Force -ErrorAction Stop; Log ('removed ' + $t.FullName) }
  catch { Log ('scrub-fail ' + $t.FullName) }
}
if (Test-Path 'C:\Windows\Panther\UnattendGC') {
  Remove-Item -LiteralPath 'C:\Windows\Panther\UnattendGC' -Recurse -Force -ErrorAction SilentlyContinue
  Log 'removed UnattendGC'
}
Get-ChildItem 'C:\Windows\Panther' -Recurse -Force -File -ErrorAction SilentlyContinue |
  Where-Object { $_.Name -like 'unattend*' } |
  ForEach-Object { Remove-Item -LiteralPath $_.FullName -Force -ErrorAction SilentlyContinue; Log ('removed late ' + $_.FullName) }

foreach ($d in @('C:\$WINDOWS.~BT','C:\$WINDOWS.~WS','C:\$WINDOWS.~LS')) {
  if (Test-Path $d) { Remove-Item -LiteralPath $d -Recurse -Force -ErrorAction SilentlyContinue; Log ('removed ' + $d) }
}
Log 'setup complete'
Set-Content -LiteralPath 'C:\Windows\Temp\ejpt-setup.done' -Value (Get-Date -Format o)
# Safety net: power off if the host never collects the image.
shutdown.exe /s /t 1800 /f
PS1

cat > "${WORK}/autounattend.xml" <<'XML'
<?xml version="1.0" encoding="utf-8"?>
<unattend xmlns="urn:schemas-microsoft-com:unattend">
  <settings pass="windowsPE">
    <component name="Microsoft-Windows-International-Core-WinPE" processorArchitecture="amd64" publicKeyToken="31bf3856ad364e35" language="neutral" versionScope="nonSxS" xmlns:wcm="http://schemas.microsoft.com/WMIConfig/2002/State" xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance">
      <SetupUILanguage><UILanguage>en-US</UILanguage></SetupUILanguage>
      <InputLocale>en-US</InputLocale>
      <SystemLocale>en-US</SystemLocale>
      <UILanguage>en-US</UILanguage>
      <UserLocale>en-US</UserLocale>
    </component>
    <component name="Microsoft-Windows-Setup" processorArchitecture="amd64" publicKeyToken="31bf3856ad364e35" language="neutral" versionScope="nonSxS" xmlns:wcm="http://schemas.microsoft.com/WMIConfig/2002/State" xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance">
      <DiskConfiguration>
        <Disk wcm:action="add">
          <DiskID>0</DiskID>
          <WillWipeDisk>true</WillWipeDisk>
          <CreatePartitions>
            <CreatePartition wcm:action="add"><Order>1</Order><Type>Primary</Type><Size>500</Size></CreatePartition>
            <CreatePartition wcm:action="add"><Order>2</Order><Type>Primary</Type><Extend>true</Extend></CreatePartition>
          </CreatePartitions>
          <ModifyPartitions>
            <ModifyPartition wcm:action="add"><Order>1</Order><PartitionID>1</PartitionID><Label>System</Label><Format>NTFS</Format><Active>true</Active></ModifyPartition>
            <ModifyPartition wcm:action="add"><Order>2</Order><PartitionID>2</PartitionID><Label>Windows</Label><Format>NTFS</Format><Letter>C</Letter></ModifyPartition>
          </ModifyPartitions>
        </Disk>
      </DiskConfiguration>
      <ImageInstall>
        <OSImage>
          <InstallFrom>
            <MetaData wcm:action="add">
              <Key>/IMAGE/NAME</Key>
              <Value>__IMAGE_NAME__</Value>
            </MetaData>
          </InstallFrom>
          <InstallTo><DiskID>0</DiskID><PartitionID>2</PartitionID></InstallTo>
        </OSImage>
      </ImageInstall>
      <UserData>
        <AcceptEula>true</AcceptEula>
        <FullName>eJPT Lab</FullName>
        <Organization>KASOA</Organization>
      </UserData>
    </component>
  </settings>
  <settings pass="specialize">
    <component name="Microsoft-Windows-Shell-Setup" processorArchitecture="amd64" publicKeyToken="31bf3856ad364e35" language="neutral" versionScope="nonSxS" xmlns:wcm="http://schemas.microsoft.com/WMIConfig/2002/State" xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance">
      <ComputerName>INT-WIN</ComputerName>
      <TimeZone>UTC</TimeZone>
    </component>
  </settings>
  <settings pass="oobeSystem">
    <component name="Microsoft-Windows-Shell-Setup" processorArchitecture="amd64" publicKeyToken="31bf3856ad364e35" language="neutral" versionScope="nonSxS" xmlns:wcm="http://schemas.microsoft.com/WMIConfig/2002/State" xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance">
      <OOBE>
        <HideEULAPage>true</HideEULAPage>
        <HideLocalAccountScreen>true</HideLocalAccountScreen>
        <HideOnlineAccountScreens>true</HideOnlineAccountScreens>
        <HideWirelessSetupInOOBE>true</HideWirelessSetupInOOBE>
        <NetworkLocation>Work</NetworkLocation>
        <ProtectYourPC>3</ProtectYourPC>
      </OOBE>
      <UserAccounts>
        <AdministratorPassword>
          <Value>__ADMIN_PASS__</Value>
          <PlainText>true</PlainText>
        </AdministratorPassword>
      </UserAccounts>
      <AutoLogon>
        <Password><Value>__ADMIN_PASS__</Value><PlainText>true</PlainText></Password>
        <Enabled>true</Enabled>
        <LogonCount>1</LogonCount>
        <Username>Administrator</Username>
      </AutoLogon>
      <FirstLogonCommands>
        <SynchronousCommand wcm:action="add">
          <Order>1</Order>
          <CommandLine>powershell.exe -NoProfile -ExecutionPolicy Bypass -Command "$s=Get-PSDrive -PSProvider FileSystem | ForEach-Object { Join-Path $_.Root 'ejpt-firstlogon.ps1' } | Where-Object { Test-Path $_ } | Select-Object -First 1; if ($s) { . $s } else { exit 9 }"</CommandLine>
          <Description>Run eJPT first-logon setup from install media</Description>
        </SynchronousCommand>
      </FirstLogonCommands>
    </component>
  </settings>
</unattend>
XML

python3 - "${WORK}/autounattend.xml" "$IMAGE_NAME" "$WIN_ADMIN_PASS" <<'PY'
import pathlib, sys
path = pathlib.Path(sys.argv[1])
text = path.read_text(encoding="utf-8")
if "__IMAGE_NAME__" not in text or "__ADMIN_PASS__" not in text:
    raise SystemExit("placeholder missing from autounattend.xml")
text = text.replace("__IMAGE_NAME__", sys.argv[2]).replace("__ADMIN_PASS__", sys.argv[3])
path.write_text(text, encoding="utf-8")
PY
chmod 0600 "${WORK}/autounattend.xml"
chmod 0600 "${WORK}/ejpt-firstlogon.ps1"

genisoimage -quiet -o "$UNATTEND_ISO" -J -r "$WORK"
chown root:kvm "$UNATTEND_ISO"
chmod 0440 "$UNATTEND_ISO"

# --- Build the base domain (CD-ROMs are removed by undefine afterwards) ---
if virsh dominfo "$DOMAIN" >/dev/null 2>&1; then
  virsh destroy "$DOMAIN" >/dev/null 2>&1 || true
  virsh undefine "$DOMAIN" --nvram >/dev/null 2>&1 || virsh undefine "$DOMAIN" >/dev/null 2>&1 || true
fi

rm -f "$BASE_IMG" "${READY_FILE}" "${STAMP_FILE}"
qemu-img create -f qcow2 "$BASE_IMG" 40G
chown root:kvm "$BASE_IMG"
chmod 0660 "$BASE_IMG"

start_epoch="$(date +%s)"
# Windows media may show "Press any key to boot from CD"; nudge the empty guest.
( for _ in 1 2 3; do sleep 3; virsh send-key "$DOMAIN" KEY_SPACE >/dev/null 2>&1 || true; done ) &

if ! timeout --signal=TERM --kill-after=30s 300 virt-install \
  --name "$DOMAIN" \
  --ram 4096 \
  --vcpus 2 \
  --cpu host-passthrough \
  --osinfo detect=on,require=off \
  --clock offset=localtime \
  --boot hd,cdrom \
  --disk path="$BASE_IMG",bus=sata,format=qcow2 \
  --cdrom "$WIN_ISO" \
  --disk path="$VIRTIO_ISO",device=cdrom \
  --disk path="$UNATTEND_ISO",device=cdrom \
  --network network=ejpt-internal,model=e1000e \
  --graphics vnc,listen=127.0.0.1 \
  --video vga \
  --channel unix,target_type=virtio,name=org.qemu.guest_agent.0 \
  --noautoconsole; then
  log "error: virt-install failed to start; domain left for inspection"
  virsh destroy "$DOMAIN" >/dev/null 2>&1 || true
  exit 1
fi

log "install started; waiting for guest first-logon marker"
deadline=$(( start_epoch + BUILD_TIMEOUT ))
agent_up=0
setup_done=0
off_since=0
restarts=0
while [ "$(date +%s)" -lt "$deadline" ]; do
  now="$(date +%s)"
  if virsh qemu-agent-command "$DOMAIN" '{"execute":"guest-ping"}' >/dev/null 2>&1; then
    agent_up=1
    off_since=0
    if out="$(virsh qemu-agent-command "$DOMAIN" '{"execute":"guest-file-open","arguments":{"path":"C:\\Windows\\Temp\\ejpt-setup.done","mode":"r"}}' 2>/dev/null)"; then
      h="$(printf '%s' "$out" | sed -n 's/.*"return":\([0-9][0-9]*\).*/\1/p')"
      if [ -n "$h" ]; then
        virsh qemu-agent-command "$DOMAIN" "{\"execute\":\"guest-file-close\",\"arguments\":{\"handle\":${h}}}" >/dev/null 2>&1 || true
        setup_done=1
        break
      fi
    fi
  else
    if [ "$(virsh domstate "$DOMAIN" 2>/dev/null || true)" = "shut off" ]; then
      [ "$off_since" -eq 0 ] && off_since="$now"
      if [ $(( now - off_since )) -ge 15 ] && [ "$restarts" -lt 5 ]; then
        log "guest stopped during setup; restarting to continue from disk ($((restarts + 1))/5)"
        virsh start "$DOMAIN" >/dev/null 2>&1 || true
        restarts=$(( restarts + 1 ))
        off_since=0
      elif [ $(( now - off_since )) -ge 120 ]; then
        log "error: guest stopped during setup and could not be resumed"
        exit 1
      fi
    else
      off_since=0
    fi
  fi
  sleep 5
done

if [ "$setup_done" -ne 1 ]; then
  log "error: first-logon did not complete within ${BUILD_TIMEOUT}s (agent_up=${agent_up})"
  virsh destroy "$DOMAIN" >/dev/null 2>&1 || true
  exit 1
fi
log "first-logon marker present; requesting clean shutdown"
virsh set-lifecycle-action "$DOMAIN" poweroff destroy --live >/dev/null 2>&1 || true

virsh shutdown "$DOMAIN" >/dev/null 2>&1 || true
deadline=$(( $(date +%s) + 180 ))
while [ "$(virsh domstate "$DOMAIN" 2>/dev/null || true)" != "shut off" ]; do
  if [ "$(date +%s)" -ge "$deadline" ]; then
    log "error: guest did not shut down within 180s"
    exit 1
  fi
  sleep 3
done
elapsed=$(( $(date +%s) - start_epoch ))
log "install finished in ${elapsed}s"

# Domain is no longer needed; this also drops all three CD-ROM entries.
virsh undefine "$DOMAIN" --nvram >/dev/null 2>&1 || virsh undefine "$DOMAIN" >/dev/null 2>&1 || true
rm -f "$UNATTEND_ISO"

# --- Remove setup state Windows locks during first logon, then verify RO ---
if [ ! -b "$NBD" ]; then modprobe nbd max_part=16 || { log "error: nbd module"; exit 1; }; fi
qemu-nbd --disconnect "$NBD" >/dev/null 2>&1 || true
qemu-nbd --connect="$NBD" "$BASE_IMG"
udevadm settle 2>/dev/null || sleep 2
part=""; best=0
for p in "${NBD}"p*; do
  [ -b "$p" ] || continue
  [ "$(blkid -o value -s TYPE "$p" 2>/dev/null || true)" = "ntfs" ] || continue
  sz="$(blockdev --getsize64 "$p" 2>/dev/null || echo 0)"
  if [ "$sz" -gt "$best" ]; then best="$sz"; part="$p"; fi
done
if [ -n "$part" ]; then
  RMNT="$(mktemp -d /tmp/win2022.rw.XXXXXX)"
  if ntfs-3g "$part" "$RMNT"; then
    rm -rf "$RMNT/Windows/Panther" "$RMNT/\$WINDOWS.~BT" "$RMNT/\$WINDOWS.~WS" "$RMNT/\$WINDOWS.~LS" "$RMNT/Windows.old"
    sync
    umount "$RMNT"
  fi
  rmdir "$RMNT" 2>/dev/null || true
fi
qemu-nbd --disconnect "$NBD" >/dev/null 2>&1 || true

# --- Verify the shut-down image contains no plaintext build password ---
qemu-nbd --disconnect "$NBD" >/dev/null 2>&1 || true
qemu-nbd --connect="$NBD" --read-only "$BASE_IMG"
udevadm settle 2>/dev/null || sleep 2
part=""
best_size=0
for p in "${NBD}"p*; do
  [ -b "$p" ] || continue
  [ "$(blkid -o value -s TYPE "$p" 2>/dev/null || true)" = "ntfs" ] || continue
  size="$(blockdev --getsize64 "$p" 2>/dev/null || echo 0)"
  if [ "$size" -gt "$best_size" ]; then best_size="$size"; part="$p"; fi
done
if [ -z "$part" ]; then
  qemu-nbd --disconnect "$NBD" >/dev/null 2>&1 || true
  log "error: no NTFS partition found in base image"
  exit 1
fi
GMNT="$(mktemp -d /tmp/win2022.fs.XXXXXX)"
if ! ntfs-3g -o ro,force "$part" "$GMNT"; then
  qemu-nbd --disconnect "$NBD" >/dev/null 2>&1 || true
  rmdir "$GMNT" 2>/dev/null || true
  log "error: cannot mount the Windows partition read-only for verification"
  exit 1
fi

secret_hits="$(grep -rlaF -- "$WIN_ADMIN_PASS" "$GMNT" 2>/dev/null | head -n 5 || true)"
if [ -n "$secret_hits" ]; then
  log "error: plaintext base password still present in:"
  printf '%s\n' "$secret_hits" | sed "s|^${GMNT}|C:|"
  umount "$GMNT"; rmdir "$GMNT" 2>/dev/null || true
  qemu-nbd --disconnect "$NBD" >/dev/null 2>&1 || true
  log "refusing to mark base ready"
  exit 1
fi

leftovers="$(find "$GMNT/Windows/Panther" "$GMNT/Windows/System32/Sysprep" -iname '*unattend*' 2>/dev/null | head -n 5 || true)"
if [ -n "$leftovers" ]; then
  log "error: unattend artifacts remain:"
  printf '%s\n' "$leftovers" | sed "s|^${GMNT}|C:|"
  umount "$GMNT"; rmdir "$GMNT" 2>/dev/null || true
  qemu-nbd --disconnect "$NBD" >/dev/null 2>&1 || true
  log "refusing to mark base ready"
  exit 1
fi
log "secret scan clean (no plaintext password, no unattend artifacts)"

umount "$GMNT"
rmdir "$GMNT" 2>/dev/null || true
qemu-nbd --disconnect "$NBD" >/dev/null 2>&1 || true

# --- Integrity, lock-down, stamp (READY is written last) ---
qemu-img check "$BASE_IMG" || { log "error: qemu-img check failed"; exit 1; }
chmod 0440 "$BASE_IMG"
chown root:kvm "$BASE_IMG"

base_sha="$(sha256sum "$BASE_IMG" | awk '{print $1}')"
cat > "$STAMP_FILE" <<EOF
built_utc=$(date -u +%FT%TZ)
base_image=$BASE_IMG
base_sha256=$base_sha
base_bytes=$(stat -c %s "$BASE_IMG")
windows_image=$IMAGE_NAME
eval_window_note=Windows Server 2022 Evaluation: 180 days from install date above
iso_checksums=$CHECKSUM_FILE
EOF
chmod 0644 "$STAMP_FILE"
printf '%s\n' "$base_sha" > "$READY_FILE"
chmod 0644 "$READY_FILE"

log "base ready: ${BASE_IMG} (sha256 ${base_sha})"
log "=== build_win_base complete ==="
