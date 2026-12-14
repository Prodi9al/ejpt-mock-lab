# eJPT Mock Exam — 45-Question Assessment

**Scenario:** You are conducting a 48-hour internal-style penetration test against a segmented corporate environment (**NexusOps**). Your starting point is the `10.10.10.0/24` DMZ network; an internal network sits behind the DMZ gateway and is only reachable by pivoting.

**Rules & Submission:**
- **Scope:** `10.10.10.0/24` (DMZ) + discovered internal subnet(s) via pivot.
- **Entry:** Connect via Tailscale (`--accept-routes`) and begin enumeration at `10.10.10.10`.
- **Time Limit:** 48 hours · **Passing:** 70% (32/45)
- **How to Submit:** Copy this file, fill in your answers as `1: <answer>` or `Q1: <answer>` on each line, and run `/ejpt-grade` in `#ejpt` with your file attached.
- **Mid-exam issues:** Use `/ejpt revert` to restore targets without changing your seeded flags/passwords.

---

## Domain 1: Assessment Methodologies (25% — Q1–Q11)
1. What is the IP address of the live host in the `10.10.10.0/24` DMZ subnet?
2. Which TCP ports are open on the DMZ host?
3. What web server software is serving HTTP on port 80 of `dmz-web`?
4. What two paths are disallowed in `dmz-web`'s `robots.txt`?
5. What internal subnet is discovered on `dmz-web`'s second network interface?
6. What is `dmz-web`'s IP address on the internal subnet?
7. After pivoting into the internal subnet, which two internal host IPs are active?
8. Which TCP ports are open on `10.10.20.20` (`int-linux`)?
9. What is the service name and version JSON returned by `http://10.10.20.20:8080/`?
10. Which internal host role is listed for `10.10.20.30` in `/api/v1/assets`?
11. Which TCP ports are open on `10.10.20.30` (`int-win`)?

## Domain 2: Web Application Penetration Testing (15% — Q12–Q18)
12. What filename inside `/backup/` on `dmz-web` exposes temporary portal credentials?
13. What username is found in the leaked backup note on `dmz-web`?
14. What is the password for that portal account?
15. What authenticated endpoint on `dmz-web` provides a network diagnostic ping form?
16. Which HTTP parameter on the diagnostic endpoint is vulnerable to OS command injection?
17. What OS user does the `dmz-web` Gunicorn/Flask application run as?
18. What API endpoint on `int-linux:8080` lists all three lab hosts and their IPs?

## Domain 3: Host and Networking Auditing (25% — Q19–Q29)
19. What local configuration file on `dmz-web` stores `opsadmin`'s credentials and the web flag?
20. What `sudo` rule is configured for `opsadmin` on `dmz-web`?
21. What internal target IP and service are referenced in `/root/.internal_hint` on `dmz-web`?
22. What two files are hosted in anonymous FTP (`/pub`) on `int-linux`?
23. What Linux username's password hash appears in `/pub/shadow_backup.txt`?
24. What hash algorithm prefix (`$id$`) is used for that `shadow_backup.txt` entry?
25. What local file on `int-linux` stores the Windows migration credentials?
26. What `sudo` rule is configured for `devuser` on `int-linux`?
27. On `int-win`, what user account is compromised using the migration credentials?
28. On `int-win`, what is the audit token stored in `C:\Backup\audit_token.txt`?
29. On `int-win`, which local group grants `svc_backup` administrative or remote access?

## Domain 4: Host and Network Penetration Testing (35% — Q30–Q45)
30. Submit `flag_dmz_web` from `/opt/nexus/db.conf` on `dmz-web`.
31. What is `opsadmin`'s password on `dmz-web`?
32. Which GTFOBins binary is abused to escalate from `opsadmin` to `root` on `dmz-web`?
33. Submit `flag_dmz_root` from `/root/flag_dmz_root.txt` on `dmz-web`.
34. Which pivoting technique/tool did you use on `dmz-web` to reach `10.10.20.0/24`?
35. What is the cracked plaintext password for `devuser` on `int-linux`?
36. Submit `flag_int_user` from `/home/devuser/flag_int_user.txt` on `int-linux`.
37. Which GTFOBins binary is abused to escalate from `devuser` to `root` on `int-linux`?
38. Submit `flag_int_root` from `/root/flag_int_root.txt` on `int-linux`.
39. What is the Windows migration username found on `int-linux`?
40. What is the Windows migration password found on `int-linux`?
41. Which remote management / file-sharing service gives initial foothold on `int-win`?
42. Submit `flag_win_user` from `int-win`.
43. Which vulnerability or misconfiguration escalates privileges to `SYSTEM` / `Administrator` on `int-win`?
44. What Metasploit post-exploitation command or tool extracts local NTLM hashes from `int-win`?
45. Submit `flag_win_system` from `int-win`.
