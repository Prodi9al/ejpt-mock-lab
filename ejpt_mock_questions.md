# eJPT Mock Exam — 45-Question Assessment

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
