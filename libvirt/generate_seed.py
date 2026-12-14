#!/usr/bin/env python3
import argparse
import grp
import hashlib
import hmac
import json
import os
import secrets
import subprocess
from pathlib import Path

try:
    import crypt
except ModuleNotFoundError:
    crypt = None


def md5_crypt(password: str) -> str:
    if crypt is not None:
        return crypt.crypt(password, crypt.mksalt(crypt.METHOD_MD5))
    salt = secrets.token_hex(4).replace("", "")[:8]
    salt = "".join(c for c in salt if c.isalnum())[:8]
    out = subprocess.check_output(["openssl", "passwd", "-1", "-salt", salt, password], text=True)
    return out.strip()


def verify_md5_crypt(password: str, hashed: str) -> bool:
    if crypt is not None:
        return crypt.crypt(password, hashed) == hashed
    return md5_crypt(password) == hashed

SECRETS_DIR = Path("/opt/ejpt-lab/secrets")
DMZ_ENV_PATH = SECRETS_DIR / "dmz-web.env"
INT_ENV_PATH = SECRETS_DIR / "int-linux.env"
WIN_ENV_PATH = SECRETS_DIR / "int-win.env"
KEY_JSON_PATH = SECRETS_DIR / "answer_key.json"
KEY_MD_PATH = SECRETS_DIR / "answer_key.md"
QUESTIONS_ROOT_PATH = Path("/opt/ejpt-lab/ejpt_mock_questions.md")
QUESTIONS_BOT_PATH = Path("/var/lib/ulfr-discord-bridge/ejpt_mock_questions.md")

WORDLIST_PASSWORDS = [
    "password", "123456", "letmein", "monkey", "dragon",
    "qwerty", "football", "baseball", "master", "sunshine",
    "princess", "trustno1", "iloveyou", "shadow", "michael",
    "superman", "starwars", "chocolate", "welcome", "qwerty123",
]

WIN_SVC_PASSWORDS = [
    "monkey123", "dragon123", "shadow123", "master123", "football123",
    "baseball123", "qwerty123", "password123", "michael123", "batman123",
    "charlie123", "jordan123", "thomas123", "summer123", "sunshine123",
    "monkey1", "dragon1", "shadow1", "master1", "sunshine1",
    "trustno1", "letmein1", "welcome1", "iloveyou1", "starwars1",
    "superman1", "princess1", "michael1", "batman1", "whatever1",
    "ginger1", "cookie1", "soccer1", "silver1", "eagle1",
    "rocket1", "tiger1", "cheese1", "purple1", "yellow1",
    "guitar1", "diamond1", "orange1", "flower1", "hammer1",
    "banana1", "killer1", "hockey1", "ranger1", "buster1",
]


def _md4(data: bytes) -> bytes:
    mask = 0xFFFFFFFF
    h = [0x67452301, 0xEFCDAB89, 0x98BADCFE, 0x10325476]

    def left_rotate(x: int, n: int) -> int:
        return ((x << n) | (x >> (32 - n))) & mask

    def f(x: int, y: int, z: int) -> int:
        return ((x & y) | (~x & z)) & mask

    def g(x: int, y: int, z: int) -> int:
        return ((x & y) | (x & z) | (y & z)) & mask

    def h_fn(x: int, y: int, z: int) -> int:
        return (x ^ y ^ z) & mask

    msg = bytearray(data)
    bit_len = (len(data) * 8) & 0xFFFFFFFFFFFFFFFF
    msg.append(0x80)
    while len(msg) % 64 != 56:
        msg.append(0x00)
    msg += bit_len.to_bytes(8, "little")

    rounds = (
        (f, 0, None),
        (g, 0x5A827999, (0, 4, 8, 12, 1, 5, 9, 13, 2, 6, 10, 14, 3, 7, 11, 15)),
        (h_fn, 0x6ED9EBA1, (0, 8, 4, 12, 2, 10, 6, 14, 1, 9, 5, 13, 3, 11, 7, 15)),
    )
    shifts = (
        (3, 7, 11, 19),
        (3, 5, 9, 13),
        (3, 9, 11, 15),
    )
    order = ("ABCD", "DABC", "CDAB", "BCDA")

    for offset in range(0, len(msg), 64):
        x = [int.from_bytes(msg[offset + i * 4:offset + i * 4 + 4], "little") for i in range(16)]
        a, b, c, d = h
        aa, bb, cc, dd = h
        for r, (fn, const, indices) in enumerate(rounds):
            for j in range(16):
                k = j if indices is None else indices[j]
                names = order[j % 4]
                regs = {"A": a, "B": b, "C": c, "D": d}
                target = names[0]
                value = (regs[target] + fn(regs[names[1]], regs[names[2]], regs[names[3]])
                         + x[k] + const) & mask
                value = left_rotate(value, shifts[r][j % 4])
                regs[target] = value
                a, b, c, d = regs["A"], regs["B"], regs["C"], regs["D"]
        h = [(h[0] + a) & mask, (h[1] + b) & mask, (h[2] + c) & mask, (h[3] + d) & mask]

    return b"".join(v.to_bytes(4, "little") for v in h)


def ntlm_hash(password: str) -> str:
    return _md4(password.encode("utf-16le")).hex()


def derive(seed: str, label: str) -> str:
    return hmac.new(seed.encode(), label.encode(), hashlib.sha256).hexdigest()


def write_file(path: Path, content: str, mode: int = 0o600, gid: int | None = None) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content)
    if gid is not None:
        try:
            os.chown(path, 0, gid)
        except PermissionError:
            pass
    os.chmod(path, mode)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--seed", help="Optional deterministic hex seed")
    args = parser.parse_args()

    seed = args.seed or secrets.token_hex(16)

    web_pass = "Nexus!" + derive(seed, "web_pass")[:8]
    web_session = secrets.token_hex(24)
    dmz_ops_pass = "Ops@" + derive(seed, "dmz_ops")[:10]
    int_dev_idx = int(derive(seed, "int_dev_idx")[:8], 16) % len(WORDLIST_PASSWORDS)
    int_dev_pass = WORDLIST_PASSWORDS[int_dev_idx]
    int_dev_hash = md5_crypt(int_dev_pass)
    win_svc_pass = WIN_SVC_PASSWORDS[int(derive(seed, "win_svc_pw")[:8], 16) % len(WIN_SVC_PASSWORDS)]
    win_svc_ntlm = ntlm_hash(win_svc_pass)
    win_audit_token = "AUDIT-" + derive(seed, "win_audit")[:12].upper()

    flags = {
        "flag_dmz_web": f"EJPT{{{derive(seed, 'flag1')[:16]}}}",
        "flag_dmz_root": f"EJPT{{{derive(seed, 'flag2')[:16]}}}",
        "flag_int_user": f"EJPT{{{derive(seed, 'flag3')[:16]}}}",
        "flag_int_root": f"EJPT{{{derive(seed, 'flag4')[:16]}}}",
        "flag_win_user": f"EJPT{{{derive(seed, 'flag5')[:16]}}}",
        "flag_win_system": f"EJPT{{{derive(seed, 'flag6')[:16]}}}",
    }

    SECRETS_DIR.mkdir(parents=True, exist_ok=True)
    os.chmod(SECRETS_DIR, 0o700)

    write_file(DMZ_ENV_PATH, "\n".join([
        "WEB_PORTAL_USER=portal_admin",
        f"WEB_PORTAL_PASS={web_pass}",
        f"WEB_SESSION_SECRET={web_session}",
        "DMZ_OPS_USER=opsadmin",
        f"DMZ_OPS_PASS={dmz_ops_pass}",
        f"FLAG_DMZ_WEB={flags['flag_dmz_web']}",
        f"FLAG_DMZ_ROOT={flags['flag_dmz_root']}",
    ]) + "\n")

    write_file(INT_ENV_PATH, "\n".join([
        "INT_DEV_USER=devuser",
        f"INT_DEV_PASS={int_dev_pass}",
        f"INT_DEV_HASH={int_dev_hash}",
        "WIN_SVC_USER=svc_backup",
        f"WIN_SVC_NTLM={win_svc_ntlm}",
        f"FLAG_INT_USER={flags['flag_int_user']}",
        f"FLAG_INT_ROOT={flags['flag_int_root']}",
    ]) + "\n")

    write_file(WIN_ENV_PATH, "\n".join([
        "WIN_SVC_USER=svc_backup",
        f"WIN_SVC_PASS={win_svc_pass}",
        f"WIN_AUDIT_TOKEN={win_audit_token}",
        f"FLAG_WIN_USER={flags['flag_win_user']}",
        f"FLAG_WIN_SYSTEM={flags['flag_win_system']}",
    ]) + "\n")

    questions_md = """# eJPT Mock Exam — 45-Question Assessment

**Scenario:** You are conducting a 48-hour internal-style penetration test against a segmented corporate environment (**NexusOps**). Your starting point is the `10.10.10.0/24` DMZ network; an internal network sits behind the DMZ gateway and is only reachable by pivoting.

**Rules & Submission:**
- **Scope:** `10.10.10.0/24` (DMZ) + discovered internal subnet(s) via pivot.
- **Entry:** Connect via Tailscale (`--accept-routes`) and enumerate the DMZ subnet yourself.
- **Time Limit:** 48 hours · **Passing:** 70% (32/45)
- **How to Submit:** Copy this file, fill in your answers as `1: <answer>` or `Q1: <answer>` on each line, and run `/ejpt-grade` in `#ejpt` with your file attached.
- **Mid-exam issues:** Use `/ejpt revert` to restore targets without changing your seeded flags/passwords.

---

## Domain 1: Assessment Methodologies (25% — Q1–Q11)
1. Which single IP address in the `10.10.10.0/24` DMZ subnet is hosting the assessment target?
2. Which TCP ports are open on the DMZ host?
3. What web server software is serving HTTP on port 80?
4. Which two paths are disallowed for crawlers on the DMZ host?
5. What internal subnet is discovered on the DMZ host's second network interface?
6. What IP address does the DMZ host hold on that internal subnet?
7. Which two internal host IPs are active behind the DMZ host?
8. Which TCP ports are open on the internal Linux host?
9. What service name and version does the internal Linux host's web API report at its root?
10. Which role is recorded for the Windows server in the internal asset inventory?
11. Which TCP ports are open on the internal Windows host?

## Domain 2: Web Application Penetration Testing (15% — Q12–Q18)
12. What is the filename of the file on the DMZ host that exposes temporary portal credentials?
13. What username is found in that leaked file?
14. What is the password for that portal account?
15. Which authenticated endpoint on the DMZ host provides a network diagnostic ping form?
16. Which HTTP parameter on that endpoint allows operating-system command execution?
17. Which OS user does the DMZ web application run as?
18. Which endpoint of the internal Linux API lists every lab host with its address?

## Domain 3: Host and Networking Auditing (25% — Q19–Q29)
19. Which local configuration file on the DMZ host stores the operations account credentials and the web flag?
20. Which `sudo` rule is configured for the operations account on the DMZ host?
21. Which internal host IP is referenced in the root-owned hint file on the DMZ host?
22. Which two filenames are published through the internal Linux host's anonymous FTP service?
23. What Linux username's password hash is published through that FTP service?
24. Which hash algorithm prefix (`$id$`) does that published entry use?
25. Which local file on the internal Linux host holds the Windows migration account details?
26. Which `sudo` rule is configured for the developer account on the internal Linux host?
27. Which Windows account do the migration details grant access to?
28. What is the audit token stored on the Windows host?
29. Which local Windows group grants that account administrative or remote access?

## Domain 4: Host and Network Penetration Testing (35% — Q30–Q45)
30. Submit the web-application flag obtained on the DMZ host.
31. What is the operations account's password on the DMZ host?
32. Which sudo-allowed command on the DMZ host was abused to gain a root shell?
33. Submit the root flag obtained on the DMZ host.
34. Which pivoting technique or tool did you use to reach the internal subnet?
35. What is the cracked plaintext password for the developer account on the internal Linux host?
36. Submit the flag held in the developer account's home directory on the internal Linux host.
37. Which sudo-allowed command on the internal Linux host was abused to gain a root shell?
38. Submit the root flag obtained on the internal Linux host.
39. What is the Windows migration username recorded on the internal Linux host?
40. What is the Windows migration password for that account, after cracking the stored hash?
41. Which remote management or file-sharing service gives the initial foothold on the Windows host?
42. Submit the flag found on the compromised Windows account's desktop.
43. Which vulnerability or misconfiguration escalates privileges to `SYSTEM` / `Administrator` on the Windows host?
44. Which Metasploit post-exploitation command or tool extracts local NTLM hashes from the Windows host?
45. Submit the `SYSTEM`-level flag from the Windows host.
"""
    # Anti-leak check: ensure no seeded secret or flag appears in questions_md
    secret_values = [web_pass, web_session, dmz_ops_pass, int_dev_pass, int_dev_hash, win_svc_pass, win_svc_ntlm, win_audit_token, *flags.values()]
    for val in secret_values:
        if val in questions_md:
            raise RuntimeError("ABORT: Secret value leaked into question sheet!")

    write_file(QUESTIONS_ROOT_PATH, questions_md, mode=0o600)
    ulfr_gid = grp.getgrnam("ulfrbridge").gr_gid
    write_file(QUESTIONS_BOT_PATH, questions_md, mode=0o640, gid=ulfr_gid)

    qa = {
        "Q1": "10.10.10.10",
        "Q2": "22, 80",
        "Q3": "gunicorn",
        "Q4": ["/portal, /backup/", "/backup/, /portal", "/portal /backup/", "/backup/ /portal/"],
        "Q5": "10.10.20.0/24",
        "Q6": "10.10.20.10",
        "Q7": "10.10.20.20, 10.10.20.30",
        "Q8": "21, 22, 8080",
        "Q9": "Internal HR & Asset API 1.2.4",
        "Q10": "Windows File & Backup Server",
        "Q11": "80, 135, 139, 445, 3389, 5985",
        "Q12": "notes.txt",
        "Q13": "portal_admin",
        "Q14": web_pass,
        "Q15": "/portal/diag",
        "Q16": "host",
        "Q17": "www-data",
        "Q18": "/api/v1/assets",
        "Q19": "/opt/nexus/db.conf",
        "Q20": ["NOPASSWD: /usr/bin/env", "/usr/bin/env", "NOPASSWD: env", "env"],
        "Q21": "10.10.20.20",
        "Q22": ["README.txt, shadow_backup.txt", "shadow_backup.txt, README.txt", "README.txt shadow_backup.txt", "shadow_backup.txt README.txt"],
        "Q23": "devuser",
        "Q24": "$1$",
        "Q25": "/var/backups/win_migration.txt",
        "Q26": ["NOPASSWD: /usr/bin/awk", "/usr/bin/awk", "NOPASSWD: awk", "awk"],
        "Q27": "svc_backup",
        "Q28": win_audit_token,
        "Q29": "Remote Management Users",
        "Q30": flags["flag_dmz_web"],
        "Q31": dmz_ops_pass,
        "Q32": ["env", "/usr/bin/env", "sudo env"],
        "Q33": flags["flag_dmz_root"],
        "Q34": ["SOCKS", "autoroute", "ligolo-ng", "SSH -D", "chisel", "proxychains", "socks proxy"],
        "Q35": int_dev_pass,
        "Q36": flags["flag_int_user"],
        "Q37": ["awk", "/usr/bin/awk", "sudo awk"],
        "Q38": flags["flag_int_root"],
        "Q39": "svc_backup",
        "Q40": win_svc_pass,
        "Q41": ["WinRM / SMB", "WinRM", "SMB", "evil-winrm", "Windows Remote Management"],
        "Q42": flags["flag_win_user"],
        "Q43": ["Writable SYSTEM scheduled task script", "writable scheduled task script", "insecure scheduled task permissions", "scheduled task writable by svc_backup", "writable script run as SYSTEM", "writable SYSTEM task script", "writable task script executed as SYSTEM"],
        "Q44": ["hashdump", "secretsdump.py", "hashdump / secretsdump.py", "hashdump / secretsdump"],
        "Q45": flags["flag_win_system"],
    }

    answer_key = {
        "seed": seed,
        "credentials": {
            "web_portal": {"user": "portal_admin", "pass": web_pass},
            "dmz_ops": {"user": "opsadmin", "pass": dmz_ops_pass},
            "int_dev": {"user": "devuser", "pass": int_dev_pass, "md5_crypt": int_dev_hash},
            "win_svc": {"user": "svc_backup", "pass": win_svc_pass, "ntlm": win_svc_ntlm},
            "win_audit_token": win_audit_token,
        },
        "flags": flags,
        "answers": qa,
    }
    write_file(KEY_JSON_PATH, json.dumps(answer_key, indent=2) + "\n")
    md_lines = [f"# eJPT Mock Answer Key (seed `{seed[:8]}...`)\n"] + [
        f"- **{k}:** `{' / '.join(v) if isinstance(v, list) else v}`" for k, v in qa.items()
    ]
    write_file(KEY_MD_PATH, "\n".join(md_lines) + "\n")
    print("Generated 45 questions + answer key (anti-leak check PASSED)")


if __name__ == "__main__":
    main()
