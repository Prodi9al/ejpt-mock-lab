---
tags:
  - ejpt
  - homelab
  - solve-path
  - instructor
updated: 2026-12-14
---

# eJPT Mock Lab — Solve Path & Operator Guide

This is the instructor/operator walkthrough. It describes where each answer comes from and how the chain is intended to work. It contains **no seeded values** — read those from the targets or `/opt/ejpt-lab/secrets/answer_key.json` (root-only) when validating.

## Topology

| Host | Address(es) | Services | Role |
|---|---|---|---|
| `dmz-web` | `10.10.10.10` (DMZ), `10.10.20.10` (internal) | 22, 80 | Web entry point and pivot |
| `int-linux` | `10.10.20.20` | 21, 22, 8080 | Internal Linux target; two independent paths |
| `int-win` | `10.10.20.30` | 80, 135, 139, 445, 3389, 5985 | Internal Windows target |

- **DMZ:** `10.10.10.0/24` — reachable from the tailnet after route approval + `--accept-routes`.
- **Internal:** `10.10.20.0/24` — **not** advertised. Reach it through a userspace pivot on `dmz-web` (SSH `-D`, chisel, ligolo-ng, Metasploit autoroute, etc.).
- `int-win` has **no default gateway**; `int-linux` has no default route. Only same-subnet traffic is possible.
- `dmz-web` has internet egress by design. The internal hosts do not.

## Access and controls

1. `/ejpt-join` in `#ejpt` returns install + join instructions. Store a reusable auth key root-only at `/opt/ejpt-lab/secrets/tailscale_authkey` to have the command include it.
2. Approve `10.10.10.0/24` once for `leluserver` in the Tailscale admin console (already done).
3. Client: `sudo tailscale set --accept-routes` (or `tailscale up --accept-routes`).
4. Entry point: `http://10.10.10.10`.

Lab actions: `/ejpt start|stop|revert|reset` (Discord, role-gated), or `/opt/ejpt-lab/ejpt-lab.sh` as root.
`revert` rebuilds the overlay/containers with the **same seed** (~27 s); `reset` rotates the seed first.

## Pre-flight validation

```sh
sudo /opt/ejpt-lab/ejpt-lab.sh status
sudo python3 /opt/ejpt-lab/verify_lab.py
```

`verify_lab.py` checks the 45-question split/anti-leak, both Linux hosts, isolation rules, the Windows account/flags/privesc surface, pivot port set, and the DMZ-only route advertisement.

## Path 1 — dmz-web (10.10.10.10)

1. **Enumerate:** `22/tcp` and `80/tcp` open.
2. **Discovery:** `http://10.10.10.10/robots.txt` disallows `/portal` and `/backup/`. `/backup/notes.txt` contains temporary portal credentials (Q12–Q14). `/backup/` itself has no directory listing.
3. **Portal:** sign in at `/portal` with the leaked credentials. The authenticated `/portal/diag` page takes a `host` parameter (Q15–Q16).
4. **Command injection:** the `host` value is interpolated into `ping -c 1 <host>` with `shell=True`. `127.0.0.1; id` runs as `www-data` (Q17).
5. **Config disclosure:** `www-data` can read `/opt/nexus/db.conf` (`0640 root:www-data`). It contains the `opsadmin` password and `flag_dmz_web` (Q19, Q30, Q31). `www-data` cannot read `/root/flag_dmz_root.txt` or `/root/.internal_hint`.
6. **Lateral/privilege:** log in as `opsadmin` (SSH or `su`) with the leaked password. `sudo -n -l` shows `NOPASSWD: /usr/bin/env` (Q20).
7. **Root:** `sudo env /bin/bash -p` (GTFOBins `env`) gives a root shell that reads `flag_dmz_root` (Q32–Q33) and `/root/.internal_hint`, which names the internal host (Q21).
8. **Pivot:** use the compromised DMZ host as a userspace proxy into `10.10.20.0/24`. Examples: `ssh -D 1080 opsadmin@10.10.10.10`, chisel reverse SOCKS, ligolo-ng, or MSF `autoroute`. Traffic must be proxied by the host; the firewall blocks routed/forwarded traffic into the internal subnet.

## Path 2 — int-linux (10.10.20.20)

### Path A — anonymous FTP → crack → SSH → root

1. Anonymous FTP is enabled; local FTP logins are disabled. `/pub/README.txt` describes the host and points at a subdirectory; `/pub/legacy/shadow_backup.txt` contains a `devuser` MD5-crypt (`$1$`) hash (Q22–Q24).
2. Crack the hash against a common-password list (`john`/`hashcat` with rockyou). The plaintext is `devuser`'s password (Q35).
3. SSH as `devuser`. Read `/home/devuser/flag_int_user.txt` (Q36) and `/var/backups/win_migration.txt` (Q25, Q39–Q40) — the latter holds the Windows migration account name and the account's **NTLM hash**.
4. Crack the NTLM hash (`hashcat -m 1000 ntlm.txt rockyou.txt`, or `john --format=NT`) to recover the Windows service password (Q40). The plaintext is a common password with a digit suffix, so a small wordlist with rules also works.
5. `sudo -n -l` shows `NOPASSWD: /usr/bin/awk` (Q26). Abuse it as a GTFOBins primitive:
   `sudo awk 'BEGIN {system("/bin/bash")}'` → `flag_int_root` (Q37–Q38).

### Path B — Asset API traversal (no credentials)

`http://10.10.20.20:8080/` is the Internal HR & Asset API `1.2.4` (Q9). `/api/v1/assets` lists all three hosts and roles (Q10, Q18).

`/api/v1/export?file=` joins the value onto `/opt/asset-api/exports` without normalisation. Three levels up escapes the export directory:

```text
/api/v1/export?file=../../../home/devuser/flag_int_user.txt
/api/v1/export?file=../../../var/backups/win_migration.txt
```

That returns `flag_int_user` and the Windows migration credentials with no login. `/root/flag_int_root.txt` is not readable (the API runs as `nobody`). The parameter also accepts absolute paths as `nobody`; it exposes no root-only file or seeded secret.

## Path 3 — int-win (10.10.20.30)

Entry is **credential reuse** from `win_migration.txt`; port 80 (IIS) is a decoy, not an exploit path.

1. **Foothold:** use the migration account over WinRM (`5985`) or SMB (`445`). Example: `evil-winrm -i 10.10.20.30 -u svc_backup -p '<cracked_password>'`. RDP (`3389`) is also enabled.
2. **Audit data:** `svc_backup` is a member of **Remote Management Users** (Q27, Q29). Read `C:\Backup\audit_token.txt` (Q28) and `C:\Users\<svc_user>\Desktop\flag_win_user.txt` (Q42). The account has no direct read on the Administrator desktop.
3. **Privilege escalation:** `C:\ProgramData\eJPT\maintenance\backup-job.ps1` is writable by `svc_backup` and is executed by a SYSTEM-level scheduled task (find it with `Get-ScheduledTask`) every minute. Replace the script with one that copies the system flag or adds the account to Administrators; wait for the next run:
   ```powershell
   Add-Content C:\ProgramData\eJPT\maintenance\backup-job.ps1 'net localgroup administrators <svc_user> /add'
   ```
   The misconfiguration is the writable SYSTEM scheduled-task script (Q43).
4. **SYSTEM:** after the task runs, read `C:\Users\Administrator\Desktop\flag_win_system.txt` (Q45).
5. **Hashes:** with SYSTEM/admin, `hashdump` or `secretsdump.py` extracts local NTLM hashes (Q44).

`int-win` answers live in Q11, Q27–Q29, Q41–Q45.

## Question-to-path map

| Questions | Where they come from |
|---|---|
| Q1–Q6 | DMZ discovery, ports, `robots.txt`, dual-homed interfaces |
| Q7–Q10 | Internal host discovery, `int-linux` ports, API banner, asset role |
| Q11 | `int-win` port set |
| Q12–Q18 | `/backup/notes.txt`, portal, injection, `www-data`, asset endpoint |
| Q19–Q21 | `db.conf`, `sudo find`, `.internal_hint` |
| Q22–Q26 | Anonymous FTP, hash format, migration file, `sudo awk` |
| Q27–Q29 | `svc_backup`, audit token, Remote Management Users |
| Q30–Q34 | DMZ flags, ops password, GTFOBins, pivot technique |
| Q35–Q38 | `devuser` password, Linux flags, `awk` |
| Q39–Q41 | Windows migration user/cracked password, WinRM/SMB |
| Q42–Q45 | Windows flags, privesc, hashdump |

## Isolation and known limits

- Tailnet-only entry: `DOCKER-USER` accepts inbound only on `tailscale0` to `10.10.10.0/24`; forwarded traffic to lab subnets from other interfaces is dropped; `br-ejpt-int` cannot forward off-subnet.
- **Reverse shells:** `dmz-web` may connect to any tailnet peer (`100.64.0.0/10`) on **TCP 40000–40999**, so every team member can catch a shell on their own device. Host services remain protected by the host INPUT drops. Bind shells and attacker-initiated connections always work; internal hosts have no route out, so pivot them back through a listener on `dmz-web` (`10.10.20.10`).
- To tighten this for a larger team, add an ipset allowlist or use a Tailscale ACL so only `tag:ejpt` devices can reach `10.10.10.0/24`; if ACLs are enabled, also allow the subnet router to reach team devices on `tcp:40000-40999`.
- Docker adds a `raw PREROUTING` drop for the static DMZ container IP when containers start; `apply-firewall.sh` puts a tailnet ACCEPT above it. Re-run the firewall service after changing network rules.
- `int-win` is re-provisioned on every overlay rebuild: the static IP/Private profile is re-applied because each overlay gets a new MAC.
- Grading is deterministic and score-only (15-minute cooldown, 64 KB cap). Submissions record the seed but do not currently reject answers written for an older seed.
- The Asset API's absolute-path read as `nobody` and `dmz-web`'s internet egress are accepted surfaces.

## Troubleshooting

```sh
sudo /opt/ejpt-lab/ejpt-lab.sh status
sudo tail -20 /var/log/ejpt-win-overlay.log
sudo python3 /opt/ejpt-lab/verify_lab.py
sudo iptables -t raw -S PREROUTING
sudo tailscale debug prefs | grep -A3 AdvertiseRoutes
```

- **Agent down after a new overlay:** `virsh qemu-agent-command ejpt-win '{"execute":"guest-ping"}'`; provisioning re-applies the NIC/IP.
- **Ports closed from the pivot:** confirm the guest IP (`Get-NetIPAddress`) and Private profile; re-run `provision_win.py`.
- **DMZ unreachable from a tailnet PC:** confirm the route is approved, the client has `--accept-routes`, and the raw ACCEPT is above Docker's drop.
- **Base rebuild:** `build_win_base.sh` verifies the ISO, installs the Desktop Experience image, waits for the guest marker, cleans `Panther`/`$WINDOWS.~BT`, scans for the base password, and locks the image `0440` only after the checks pass.
