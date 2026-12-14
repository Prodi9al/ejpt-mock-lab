---
tags:
  - ejpt
  - homelab
  - student-guide
updated: 2026-12-14
---

# eJPT Mock Lab — Student Handout

## Scenario

You are performing a 48-hour internal-style penetration test against **NexusOps**. Your authorised starting point is the DMZ subnet `10.10.10.0/24`. An internal subnet exists behind the DMZ and is reachable only after pivoting through a compromised DMZ host. Treat the environment as a real assessment: enumerate, document, and submit your findings.

## Scope and rules

- **In scope:** `10.10.10.0/24` and any internal subnet you discover via a pivot.
- **Out of scope:** the lab host itself, other tailnet devices, and any network not discovered from the target.
- **Time limit:** 48 hours. **Pass mark:** 70% (32/45).
- **Do not share answers or flags** with other participants. Each reset can rotate every seeded value.
- Use only the lab targets. Do not attack the Tailscale control plane or the server.

## Getting access

1. Join the lab tailnet with `/ejpt-join` in `#ejpt` (Tailscale-only access; it prints the current onboarding command).
2. Install Tailscale if needed and run the command with `--accept-routes`.
3. Start at **http://10.10.10.10**. The internal subnet is not advertised to the tailnet; you must pivot.

Only the DMZ is directly reachable. `10.10.20.0/24` should be treated as undiscovered until you find it from the DMZ host.

**Shells:** catches/`nc` listeners on TCP ports **1024–65535** on your tailnet device are reachable from a compromised DMZ host. Internal hosts have no outbound route; pivot their traffic through a listener on the DMZ host (`10.10.20.10`). Bind shells also work.

## Assessment

- The question sheet is delivered by `/ejpt-questions` (45 questions, four domains: Assessment Methodologies, Web Application Penetration Testing, Host and Networking Auditing, Host and Network Penetration Testing).
- Answer format: copy the sheet and put `1: <answer>` or `Q1: <answer>` on each line. Keep flag/password answers exact.
- Submit the `.md`/`.txt` file with `/ejpt-grade`. Uploads are capped at 64 KB and grading is limited to one attempt per 15 minutes.
- Grading returns the overall score and a per-domain breakdown only. Per-question feedback is intentionally withheld to prevent brute-forcing.

## Lab controls

| Command | Purpose |
|---|---|
| `/ejpt status` | Show container and target state |
| `/ejpt start` | Start the lab |
| `/ejpt stop` | Stop the lab |
| `/ejpt revert` | Rebuild targets with the **same** seed (mid-exam repair) |
| `/ejpt reset` | Rotate the seed and rebuild everything (invalidates old answers) |

`revert` is the safe option mid-exam. `reset` is for a fresh run.

## Suggested workflow

1. Enumerate the DMZ host: services, web paths, and any leaked notes.
2. Gain a foothold, escalate, and collect local configuration and flags.
3. Pivot into the internal subnet and enumerate each host.
4. Record evidence for every answer as you go; the question sheet mixes discovery, credentials, flags, and technique names.
5. Submit before the 48-hour window closes.

## If something breaks

- Run `/ejpt status` first.
- Use `/ejpt revert` for a broken target without changing your answers.
- Ask a lead if a host is unreachable after a revert; do not reset unless you intend to lose the current seed.
