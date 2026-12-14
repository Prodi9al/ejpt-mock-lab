# eJPT Mock Lab — Tester Pack

Everything you need to run and assess the mock exam. No server details are included
here on purpose: access, question delivery, and grading all go through the Discord bot.

## Contents

| File | Purpose |
|---|---|
| `docs/STUDENT-HANDOUT.md` | Briefing for the candidate |
| `docs/QUESTION-SHEET.md` | The 45-question assessment sheet (also available via `/ejpt-questions`) |
| `docs/SOLVE-PATH.md` | Walkthrough of the intended attack chain, for validating a run |

## Workflow

1. In `#ejpt`, run `/ejpt-join` and follow the printed Tailscale command.
2. Start the lab with `/ejpt start` if it is not already running (`/ejpt status`).
3. Give the candidate the student handout. The question sheet comes from `/ejpt-questions`.
4. The candidate fills the sheet (`1: <answer>` or `Q1: <answer>` per line) and submits it with `/ejpt-grade`.
5. Use `/ejpt revert` to repair a broken target without changing the seeded values.

## Seeded values

Every flag, password, and token is derived from a per-run seed:

- `/ejpt start` and `/ejpt stop` keep the current seed — values do not change.
- `/ejpt revert` rebuilds the targets with the **same** seed — answers stay valid.
- `/ejpt reset` generates a **new** seed — every flag, password, and token changes and old answer sheets stop scoring.

Two credential-recovery steps are part of the assessment:

- The internal Linux account is published as an MD5-crypt (`$1$`) hash over anonymous FTP and is
  cracked with a common-password list (`john`/`hashcat` plus rockyou).
- The Windows migration account is published as an **NTLM** hash and is cracked with
  `hashcat -m 1000` (or `john --format=NT`) against the same kind of list.

Both plaintexts are common passwords, so both are short wordlist jobs.

## Lab commands

| Command | Purpose |
|---|---|
| `/ejpt status` | Show container and target state |
| `/ejpt start` | Start the lab |
| `/ejpt stop` | Stop the lab |
| `/ejpt revert` | Rebuild targets, same seed |
| `/ejpt reset` | Rotate the seed and rebuild everything |
| `/ejpt-join` | Tailscale onboarding instructions |
| `/ejpt-questions` | Download the question sheet |
| `/ejpt-grade` | Submit answers for scoring |

## Grading rules

- Pass mark: 32/45 (70%).
- Feedback is score-only plus a per-domain breakdown; per-question feedback is withheld.
- One submission per 15 minutes per user; 64 KB upload cap.
- Scoring is deterministic against the current seed.
- Multi-answer questions accept any of the listed alternative spellings, so formatting
  differences (order, separators, full path vs. bare command) do not cost a point.
