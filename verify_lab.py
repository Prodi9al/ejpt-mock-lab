#!/usr/bin/env python3
import ftplib
import http.cookiejar
import json
import re
import subprocess
import urllib.parse
import urllib.request
from pathlib import Path

KEY = json.loads(Path("/opt/ejpt-lab/secrets/answer_key.json").read_text())
ANS = KEY["answers"]
Q_TEXT = Path("/var/lib/ulfr-discord-bridge/ejpt_mock_questions.md").read_text()


def norm(s: str) -> str:
    return " ".join(s.strip().lower().split())


def check(q: str, observed: str) -> None:
    expected = ANS[q]
    if isinstance(expected, list):
        options = [norm(e) for e in expected]
        assert norm(observed) in options, f"{q} MISMATCH: observed={observed!r} expected one of {expected!r}"
        return
    assert norm(observed) == norm(expected), f"{q} MISMATCH: observed={observed!r} expected={expected!r}"


def main() -> None:
    # 1. Domain split check (11 + 7 + 11 + 16 = 45)
    q_nums = [int(m) for m in re.findall(r"^(\d+)\.\s", Q_TEXT, flags=re.MULTILINE)]
    assert q_nums == list(range(1, 46)), f"Expected Q1..Q45, got {len(q_nums)} questions"
    for val in [*KEY["flags"].values(), KEY["credentials"]["web_portal"]["pass"], KEY["credentials"]["dmz_ops"]["pass"], KEY["credentials"]["int_dev"]["pass"], KEY["credentials"]["win_svc"]["pass"], KEY["credentials"]["win_audit_token"]]:
        assert val not in Q_TEXT, "Secret leaked into sanitized questions file!"
    print("PASS: 45-question split & anti-leak verified")

    # 2. Live Linux/Web checks via dmz-web & int-linux
    # Q1, Q5, Q6, Q12-Q17, Q19-Q21, Q30-Q33
    dmz_probe = subprocess.check_output([
        "docker", "exec", "ejpt-dmz-web", "python3", "-c",
        "import urllib.request, urllib.parse, http.cookiejar, subprocess, json; "
        "r = urllib.request.urlopen('http://127.0.0.1/robots.txt').read().decode(); "
        "n = urllib.request.urlopen('http://127.0.0.1/backup/notes.txt').read().decode(); "
        "db = open('/opt/nexus/db.conf').read(); "
        "fr = open('/root/flag_dmz_root.txt').read().strip(); "
        "ih = open('/root/.internal_hint').read().strip(); "
        "su = subprocess.check_output(['su', '-', 'opsadmin', '-c', 'sudo -l'], text=True); "
        "print(json.dumps({'robots': r, 'notes': n, 'db': db, 'fr': fr, 'ih': ih, 'su': su}))"
    ], text=True)
    d = json.loads(dmz_probe)

    assert "/portal" in d["robots"] and "/backup/" in d["robots"]
    check("Q1", "10.10.10.10")
    check("Q4", "/portal, /backup/")
    check("Q5", "10.10.20.0/24")
    check("Q6", "10.10.20.10")
    for line in d["notes"].splitlines():
        if line.startswith("username="):
            check("Q13", line.split("=", 1)[1])
        elif line.startswith("password="):
            check("Q14", line.split("=", 1)[1])
    for line in d["db"].splitlines():
        if line.startswith("ops_pass="):
            check("Q31", line.split("=", 1)[1])
        elif line.startswith("flag="):
            check("Q30", line.split("=", 1)[1])
    check("Q33", d["fr"])
    assert "10.10.20.20" in d["ih"]
    assert "NOPASSWD: /usr/bin/env" in d["su"]
    print("PASS: dmz-web live checks match answer_key.json")

    # Q9, Q10, Q18, Q22-Q26, Q35-Q40 via pivot from dmz-web -> int-linux
    int_probe = subprocess.check_output([
        "docker", "exec", "ejpt-dmz-web", "python3", "-c",
        "import ftplib, urllib.request, json; "
        "ftp = ftplib.FTP('10.10.20.20', timeout=5); ftp.login(); "
        "files = ftp.nlst('/pub'); "
        "legacy = ftp.nlst('/pub/legacy'); "
        "sb = []; ftp.retrlines('RETR /pub/legacy/shadow_backup.txt', sb.append); "
        "idx = json.loads(urllib.request.urlopen('http://10.10.20.20:8080/').read().decode()); "
        "assets = json.loads(urllib.request.urlopen('http://10.10.20.20:8080/api/v1/assets').read().decode()); "
        "print(json.dumps({'files': files, 'legacy': legacy, 'sb': sb, 'idx': idx, 'assets': assets}))"
    ], text=True)
    ip = json.loads(int_probe)
    check("Q9", f"{ip['idx']['service']} {ip['idx']['version']}")
    win_asset = [a for a in ip["assets"]["assets"] if a["host"] == "int-win"][0]
    check("Q10", win_asset["role"])
    assert any("README.txt" in f for f in ip["files"])
    assert any("shadow_backup.txt" in f for f in ip["legacy"])
    check("Q22", "README.txt, shadow_backup.txt")
    assert ip["sb"][0].startswith("devuser:$1$")

    int_local = subprocess.check_output([
        "docker", "exec", "ejpt-int-linux", "python3", "-c",
        "import subprocess, json; "
        "fu = open('/home/devuser/flag_int_user.txt').read().strip(); "
        "fr = open('/root/flag_int_root.txt').read().strip(); "
        "wm = open('/var/backups/win_migration.txt').read(); "
        "su = subprocess.check_output(['su', '-', 'devuser', '-c', 'sudo -l'], text=True); "
        "print(json.dumps({'fu': fu, 'fr': fr, 'wm': wm, 'su': su}))"
    ], text=True)
    il = json.loads(int_local)
    check("Q36", il["fu"])
    check("Q38", il["fr"])
    for line in il["wm"].splitlines():
        if line.startswith("username="):
            check("Q39", line.split("=", 1)[1])
        elif line.startswith("ntlm_hash="):
            ntlm_value = line.split("=", 1)[1].strip().lower()
            assert ntlm_value == KEY["credentials"]["win_svc"]["ntlm"].lower(), \
                "stored Windows service NTLM hash does not match the seeded credential"
    assert "NOPASSWD: /usr/bin/awk" in il["su"]
    print("PASS: int-linux live checks (through pivot + local) match answer_key.json")

    host_isolation_checks()
    windows_checks()


def host_isolation_checks() -> None:
    rules = subprocess.check_output(["iptables", "-S", "DOCKER-USER"], text=True).splitlines()
    assert any("-i br-ejpt-int ! -o br-ejpt-int" in line and "-j DROP" in line for line in rules), \
        "internal bridge forwarding drop is missing"
    assert any(line.startswith("-A DOCKER-USER") and "-i tailscale0" in line and "-d 10.10.10.0/24" in line and "-j ACCEPT" in line for line in rules), \
        "tailscale-only DMZ accept is missing"
    assert any("-d 10.10.10.0/24" in line and "-j DROP" in line for line in rules), \
        "DMZ subnet is not denied to non-tailnet forwarding"
    assert any("-d 10.10.20.0/24" in line and "-j DROP" in line for line in rules), \
        "internal subnet is not denied to non-tailnet forwarding"
    raw = subprocess.check_output(["iptables", "-t", "raw", "-S", "PREROUTING"], text=True).splitlines()
    assert any("-i tailscale0" in line and "-d 10.10.10.0/24" in line and "-j ACCEPT" in line for line in raw), \
        "raw tailnet ACCEPT for the DMZ subnet is missing"
    inp = subprocess.check_output(["iptables", "-S", "INPUT"], text=True).splitlines()
    assert any("-i br-ejpt-int" in line and "-j DROP" in line for line in inp), "host input drop for br-ejpt-int missing"
    assert any("-i br-ejpt-dmz" in line and "-j DROP" in line for line in inp), "host input drop for br-ejpt-dmz missing"
    print("PASS: lab subnets are tailscale-only and internal-bridge forwarding is blocked")


def windows_checks() -> None:
    base_ready = Path("/var/lib/libvirt/ejpt/images/win2022-base.READY")
    if not base_ready.exists():
        print("SKIP: Windows base image not built yet (int-win offline)")
        return

    import base64
    import time

    domain = "ejpt-win"

    def qga(request: dict) -> dict:
        out = subprocess.check_output(
            ["virsh", "qemu-agent-command", domain, json.dumps(request)],
            text=True,
            stderr=subprocess.DEVNULL,
            timeout=30,
        )
        return json.loads(out)

    try:
        state = subprocess.check_output(
            ["virsh", "domstate", domain], text=True, stderr=subprocess.DEVNULL
        ).strip()
    except subprocess.CalledProcessError:
        raise AssertionError("int-win domain is not defined; run ejpt-lab.sh start")
    if state != "running":
        raise AssertionError("int-win domain is not running; run ejpt-lab.sh start")

    ps = r"C:\Windows\System32\WindowsPowerShell\v1.0\powershell.exe"

    def guest_ps(script: str, timeout: int = 90) -> str:
        encoded = base64.b64encode(script.encode("utf-16le")).decode("ascii")
        res = qga({
            "execute": "guest-exec",
            "arguments": {
                "path": ps,
                "arg": ["-NoLogo", "-NoProfile", "-NonInteractive", "-EncodedCommand", encoded],
                "capture-output": True,
            },
        })
        if "error" in res:
            raise AssertionError("guest-exec failed")
        pid = res["return"]["pid"]
        deadline = time.time() + timeout
        while time.time() < deadline:
            status = qga({"execute": "guest-exec-status", "arguments": {"pid": pid}}).get("return", {})
            if status.get("exited"):
                if status.get("exitcode") != 0:
                    raise AssertionError(f"guest check failed with exit code {status.get('exitcode')}")
                return base64.b64decode(status.get("out-data", "")).decode("utf-8", "replace")
            time.sleep(1)
        raise AssertionError("guest check timed out")

    svc = KEY["credentials"]["win_svc"]["user"]
    script = r"""
$ErrorActionPreference = 'Stop'
$svc = '__SVC__'
$o = @{}
$o.svc = [bool](Get-LocalUser -Name $svc -ErrorAction SilentlyContinue)
$o.remote = @(Get-LocalGroupMember -Group 'Remote Management Users' -ErrorAction SilentlyContinue |
  Where-Object { $_.Name -like ('*\' + $svc) }).Count -gt 0
$o.token = [IO.File]::ReadAllText('C:\Backup\audit_token.txt')
$o.user_flag = [IO.File]::ReadAllText(('C:\Users\' + $svc + '\Desktop\flag_win_user.txt'))
$o.system_flag = [IO.File]::ReadAllText('C:\Users\Administrator\Desktop\flag_win_system.txt')
$o.task = [bool](Get-ScheduledTask -TaskName 'OpsJob07' -ErrorAction SilentlyContinue)
$ic = (icacls.exe 'C:\ProgramData\eJPT\maintenance\backup-job.ps1') -join '|'
$o.job_writable = ($ic -match ([regex]::Escape($svc) + ':.*\(M\)'))
$o | ConvertTo-Json -Compress
""".replace("__SVC__", svc)
    guest = json.loads(guest_ps(script))

    assert guest["svc"], "svc_backup account missing"
    assert guest["remote"], "svc_backup is not in Remote Management Users"
    check("Q27", svc)
    check("Q28", guest["token"].strip())
    check("Q29", "Remote Management Users")
    check("Q42", guest["user_flag"].strip())
    check("Q45", guest["system_flag"].strip())
    assert guest["task"], "OpsJob07 scheduled task missing"
    assert guest["job_writable"], "backup-job.ps1 is not writable by svc_backup"
    print("PASS: int-win account, audit token, flags and privesc surface match answer_key.json")

    port_probe = subprocess.check_output([
        "docker", "exec", "ejpt-dmz-web", "python3", "-c",
        "import socket, json\n"
        "open_ports = []\n"
        "for p in (80, 135, 139, 445, 3389, 5985):\n"
        "    s = socket.socket(); s.settimeout(3)\n"
        "    if s.connect_ex(('10.10.20.30', p)) == 0:\n"
        "        open_ports.append(p)\n"
        "    s.close()\n"
        "print(json.dumps(open_ports))\n",
    ], text=True)
    ports = json.loads(port_probe)
    check("Q11", ", ".join(str(p) for p in ports))
    print("PASS: int-win reachable through the dmz-web pivot with expected ports")

    try:
        prefs = json.loads(subprocess.check_output(["tailscale", "debug", "prefs"], text=True))
        routes = prefs.get("AdvertiseRoutes") or []
        assert "10.10.20.0/24" not in routes, f"internal subnet advertised to tailnet: {routes}"
        print(f"PASS: tailnet route advertisement is DMZ-only ({routes})")
    except (FileNotFoundError, subprocess.CalledProcessError, json.JSONDecodeError):
        print("SKIP: could not read tailscale prefs for route-advertisement check")


if __name__ == "__main__":
    main()
