#!/usr/bin/env python3
"""Provision the isolated Windows eJPT target through QEMU guest agent.

Seed values travel in guest-agent file-write requests from this root process;
they are not placed in virsh/PowerShell command-line arguments or logs.
"""

from __future__ import annotations

import base64
import json
import subprocess
import sys
import time
from pathlib import Path


DOMAIN = "ejpt-win"
WIN_ENV = Path("/opt/ejpt-lab/secrets/int-win.env")
CHUNK_BYTES = 48 * 1024
SEED_PATH = r"C:\ProgramData\ejpt-seed.json"
SCRIPT_PATH = r"C:\ProgramData\ejpt-provision.ps1"
POWERSHELL = r"C:\Windows\System32\WindowsPowerShell\v1.0\powershell.exe"

PS_SCRIPT = r'''
$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'
$seedPath = 'C:\ProgramData\ejpt-seed.json'
try {
    $seed = Get-Content -LiteralPath $seedPath -Raw | ConvertFrom-Json
    $svc = [string]$seed.WIN_SVC_USER
    if ($svc -notmatch '^[A-Za-z0-9_.-]{1,20}$') { throw 'Invalid generated account name' }

    # Overlays get a fresh MAC, so Windows may create a new adapter/profile.
    # Re-apply the lab address on whichever physical NIC is up.
    $ad = Get-NetAdapter -Physical | Where-Object { $_.Status -eq 'Up' } | Select-Object -First 1
    if ($ad) {
        Get-NetIPAddress -InterfaceIndex $ad.ifIndex -AddressFamily IPv4 -ErrorAction SilentlyContinue |
            Remove-NetIPAddress -Confirm:$false -ErrorAction SilentlyContinue
        Get-NetRoute -InterfaceIndex $ad.ifIndex -AddressFamily IPv4 -ErrorAction SilentlyContinue |
            Where-Object { $_.DestinationPrefix -eq '0.0.0.0/0' } |
            Remove-NetRoute -Confirm:$false -ErrorAction SilentlyContinue
        New-NetIPAddress -InterfaceIndex $ad.ifIndex -IPAddress 10.10.20.30 -PrefixLength 24 -ErrorAction SilentlyContinue | Out-Null
        Set-NetConnectionProfile -InterfaceIndex $ad.ifIndex -NetworkCategory Private -ErrorAction SilentlyContinue
    }
    Enable-NetFirewallRule -DisplayGroup 'File and Printer Sharing' -ErrorAction SilentlyContinue
    Enable-NetFirewallRule -DisplayGroup 'Remote Desktop' -ErrorAction SilentlyContinue
    Enable-NetFirewallRule -Name 'WINRM-HTTP-In-TCP','IIS-WebServerRole-HTTP-In-TCP','FPS-ICMP4-ERQ-In' -ErrorAction SilentlyContinue

    $securePass = ConvertTo-SecureString ([string]$seed.WIN_SVC_PASS) -AsPlainText -Force
    $account = Get-LocalUser -Name $svc -ErrorAction SilentlyContinue
    if ($null -eq $account) {
        New-LocalUser -Name $svc -Password $securePass -PasswordNeverExpires | Out-Null
    } else {
        Set-LocalUser -Name $svc -Password $securePass -PasswordNeverExpires $true
    }
    Add-LocalGroupMember -Group 'Remote Management Users' -Member $svc -ErrorAction SilentlyContinue

    $root = 'C:\ProgramData\eJPT'
    New-Item -ItemType Directory -Path $root -Force | Out-Null
    icacls.exe $root /inheritance:r /grant:r 'SYSTEM:(OI)(CI)(F)' 'Administrators:(OI)(CI)(F)' | Out-Null

    $backup = 'C:\Backup'
    New-Item -ItemType Directory -Path $backup -Force | Out-Null
    $audit = Join-Path $backup 'audit_token.txt'
    [IO.File]::WriteAllText($audit, [string]$seed.WIN_AUDIT_TOKEN)
    icacls.exe $backup /inheritance:r /grant:r "${svc}:(OI)(CI)(RX)" 'SYSTEM:(OI)(CI)(F)' 'Administrators:(OI)(CI)(F)' | Out-Null
    icacls.exe $audit /inheritance:r /grant:r "${svc}:(R)" 'SYSTEM:(F)' 'Administrators:(F)' | Out-Null
    $notes = "NexusOps backup node`r`nNightly archives are scheduled by the platform team.`r`nMaintenance automation runs on a SYSTEM schedule every minute.`r`nJob definitions live under C:\ProgramData\eJPT\maintenance.`r`n"
    $notesPath = Join-Path $backup 'backup_notes.txt'
    [IO.File]::WriteAllText($notesPath, $notes)
    icacls.exe $notesPath /inheritance:r /grant:r "${svc}:(R)" 'SYSTEM:(F)' 'Administrators:(F)' | Out-Null

    $maint = 'C:\ProgramData\eJPT\maintenance'
    New-Item -ItemType Directory -Path $maint -Force | Out-Null
    $job = Join-Path $maint 'backup-job.ps1'
    [IO.File]::WriteAllText($job, "Add-Content -LiteralPath 'C:\ProgramData\eJPT\maintenance\last-run.txt' -Value (Get-Date -Format o)")
    icacls.exe $maint /inheritance:r /grant:r 'SYSTEM:(OI)(CI)(F)' 'Administrators:(OI)(CI)(F)' "${svc}:(OI)(CI)(M)" | Out-Null
    icacls.exe $job /inheritance:r /grant:r "${svc}:(M)" 'SYSTEM:(F)' 'Administrators:(F)' | Out-Null
    $action = New-ScheduledTaskAction -Execute 'powershell.exe' -Argument ('-NoProfile -ExecutionPolicy Bypass -File "' + $job + '"')
    $trigger = New-ScheduledTaskTrigger -Once -At (Get-Date).AddMinutes(1) -RepetitionInterval (New-TimeSpan -Minutes 1) -RepetitionDuration ([TimeSpan]::FromDays(3650))
    $principal = New-ScheduledTaskPrincipal -UserId 'SYSTEM' -LogonType ServiceAccount -RunLevel Highest
    Register-ScheduledTask -TaskName 'NexusOpsBackup' -Action $action -Trigger $trigger -Principal $principal -Force | Out-Null
    Start-ScheduledTask -TaskName 'NexusOpsBackup' -ErrorAction SilentlyContinue

    $desktop = "C:\Users\$svc\Desktop"
    New-Item -ItemType Directory -Path $desktop -Force | Out-Null
    icacls.exe "C:\Users\$svc" /inheritance:r /grant:r "${svc}:(OI)(CI)(F)" 'SYSTEM:(OI)(CI)(F)' 'Administrators:(OI)(CI)(F)' | Out-Null
    $userFlag = Join-Path $desktop 'flag_win_user.txt'
    [IO.File]::WriteAllText($userFlag, [string]$seed.FLAG_WIN_USER)
    icacls.exe $userFlag /inheritance:r /grant:r "${svc}:(R)" 'SYSTEM:(F)' 'Administrators:(F)' | Out-Null

    $adminDesktop = 'C:\Users\Administrator\Desktop'
    New-Item -ItemType Directory -Path $adminDesktop -Force | Out-Null
    $systemFlag = Join-Path $adminDesktop 'flag_win_system.txt'
    [IO.File]::WriteAllText($systemFlag, [string]$seed.FLAG_WIN_SYSTEM)
    icacls.exe $systemFlag /inheritance:r /grant:r 'SYSTEM:(F)' 'Administrators:(F)' | Out-Null

    Remove-Item -LiteralPath $seedPath -Force
    Write-Output 'PROVISION_OK'
    exit 0
} catch {
    Remove-Item -LiteralPath $seedPath -Force -ErrorAction SilentlyContinue
    [Console]::Error.WriteLine('Windows provisioning failed; see local guest diagnostics.')
    exit 1
}
'''


def load_env(path: Path) -> dict[str, str]:
    values: dict[str, str] = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        if "=" in line and not line.startswith("#"):
            key, value = line.split("=", 1)
            values[key.strip()] = value.strip()
    required = {"WIN_SVC_USER", "WIN_SVC_PASS", "WIN_AUDIT_TOKEN", "FLAG_WIN_USER", "FLAG_WIN_SYSTEM"}
    if not required.issubset(values):
        raise RuntimeError("Windows seed is missing required fields")
    return {key: values[key] for key in required}


def qga(execute: str, arguments: dict | None = None):
    request = {"execute": execute}
    if arguments is not None:
        request["arguments"] = arguments
    out = subprocess.check_output(
        ["virsh", "qemu-agent-command", DOMAIN, json.dumps(request)],
        text=True,
        stderr=subprocess.DEVNULL,
        timeout=30,
    )
    response = json.loads(out)
    if "error" in response:
        raise RuntimeError("Guest agent command failed")
    return response.get("return", {})


def main() -> None:
    seed = load_env(WIN_ENV)
    for _ in range(60):
        try:
            qga("guest-ping")
            break
        except Exception:
            time.sleep(2)
    else:
        raise RuntimeError("QEMU guest agent did not respond in time")

    def write_guest_file(path: str, data: bytes) -> None:
        handle = qga("guest-file-open", {"path": path, "mode": "w"})
        try:
            for offset in range(0, len(data), CHUNK_BYTES):
                chunk = data[offset:offset + CHUNK_BYTES]
                result = qga("guest-file-write", {
                    "handle": handle,
                    "buf-b64": base64.b64encode(chunk).decode("ascii"),
                    "count": len(chunk),
                })
                if result.get("count") != len(chunk):
                    raise RuntimeError("Incomplete guest file transfer")
        finally:
            qga("guest-file-close", {"handle": handle})

    write_guest_file(SCRIPT_PATH, PS_SCRIPT.encode("utf-8"))
    write_guest_file(SEED_PATH, json.dumps(seed, separators=(",", ":")).encode("utf-8"))

    pid = qga("guest-exec", {
        "path": POWERSHELL,
        "arg": ["-NoLogo", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-File", SCRIPT_PATH],
        "capture-output": True,
    })["pid"]
    for _ in range(90):
        result = qga("guest-exec-status", {"pid": pid})
        if result.get("exited"):
            if result.get("exitcode") != 0:
                raise RuntimeError("Windows provisioning failed; no secret output was logged")
            break
        time.sleep(2)
    else:
        raise RuntimeError("Windows provisioning timed out")

    user = seed["WIN_SVC_USER"]
    user_flag = rf"C:\Users\{user}\Desktop\flag_win_user.txt"
    check = (
        "$ErrorActionPreference='Stop'; "
        f"if (!(Get-LocalUser -Name '{user}' -ErrorAction SilentlyContinue)) {{ exit 2 }}; "
        f"if (!(Test-Path '{user_flag}')) {{ exit 3 }}; "
        "if (!(Test-Path 'C:\\Users\\Administrator\\Desktop\\flag_win_system.txt')) { exit 4 }; "
        "if (Test-Path 'C:\\ProgramData\\ejpt-seed.json') { exit 5 }; "
        "if ($null -eq (Get-ScheduledTask -TaskName 'NexusOpsBackup' -ErrorAction SilentlyContinue)) { exit 6 }; "
        "if (-not (Get-NetIPAddress -IPAddress '10.10.20.30' -ErrorAction SilentlyContinue)) { exit 8 }; "
        f"if (((icacls.exe 'C:\\ProgramData\\eJPT\\maintenance\\backup-job.ps1') -join '|') -notmatch '{user}:.*\\(M\\)') {{ exit 7 }}; "
        "exit 0"
    )
    check_b64 = base64.b64encode(check.encode("utf-16le")).decode("ascii")
    verify_pid = qga("guest-exec", {
        "path": POWERSHELL,
        "arg": ["-NoLogo", "-NoProfile", "-NonInteractive", "-EncodedCommand", check_b64],
        "capture-output": True,
    })["pid"]
    for _ in range(30):
        verified = qga("guest-exec-status", {"pid": verify_pid})
        if verified.get("exited"):
            if verified.get("exitcode") != 0:
                raise RuntimeError("Windows post-provision verification failed")
            break
        time.sleep(1)
    else:
        raise RuntimeError("Windows post-provision verification timed out")

    print("Windows guest provisioned and checked; seed removed; no seed values logged.")


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        print(str(exc), file=sys.stderr)
        sys.exit(1)
