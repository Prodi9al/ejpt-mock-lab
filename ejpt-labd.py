import fcntl
import grp
import json
import os
import re
import socket
import subprocess
import sys
import time
from pathlib import Path

SOCK_PATH = Path("/run/ejpt-lab/control.sock")
LOCK_PATH = Path("/run/ejpt-lab/control.lock")
SCRIPT_PATH = "/opt/ejpt-lab/ejpt-lab.sh"
KEY_PATH = Path("/opt/ejpt-lab/secrets/answer_key.json")
SUBMISSIONS_PATH = Path("/opt/ejpt-lab/secrets/submissions.jsonl")
JOIN_KEY_PATH = Path("/opt/ejpt-lab/secrets/tailscale_authkey")
ALLOWED = {"status", "start", "stop", "revert", "reset"}
CONTROL_GROUP = "ejptlab"

DOMAINS = [
    ("Assessment Methodologies (25%)", range(1, 12)),
    ("Web App Pentesting (15%)", range(12, 19)),
    ("Host & Network Auditing (25%)", range(19, 30)),
    ("Host & Network Pentesting (35%)", range(30, 46)),
]
CASE_SENSITIVE_QS = {"Q14", "Q28", "Q30", "Q31", "Q33", "Q35", "Q36", "Q38", "Q40", "Q42", "Q45"}
SET_QS = {"Q2", "Q4", "Q7", "Q8", "Q11", "Q22"}


def parse_submissions(text: str) -> dict[str, str]:
    parsed: dict[str, str] = {}
    for line in text.splitlines():
        m = re.match(r"^\s*(?:Q)?(\d{1,2})\s*[:.)\-]\s*(.+?)\s*$", line, flags=re.IGNORECASE)
        if m:
            num = int(m.group(1))
            if 1 <= num <= 45:
                parsed[f"Q{num}"] = m.group(2).strip().strip("`")
    return parsed


def norm(s: str) -> str:
    return " ".join(s.strip().lower().split())


def token_set(s: str) -> set[str]:
    return {x.strip().lower() for x in re.split(r"[\s,]+", s) if x.strip()}


def is_correct(q: str, given: str, expected) -> bool:
    if not given:
        return False
    if isinstance(expected, list):
        g_norm = norm(given)
        if any(g_norm == norm(alt) for alt in expected):
            return True
        if q in SET_QS:
            g_set = token_set(given)
            return any(g_set == token_set(alt) for alt in expected)
        return False
    if q in CASE_SENSITIVE_QS:
        return given.strip() == expected.strip()
    if q in SET_QS:
        return token_set(given) == token_set(expected)
    return norm(given) == norm(expected)


def grade_submission(user_id: int, text: str) -> dict:
    key = json.loads(KEY_PATH.read_text())
    expected_map: dict[str, str] = key["answers"]
    given_map = parse_submissions(text)

    correct = 0
    missed: list[str] = []
    domain_scores: list[str] = []

    for d_name, q_range in DOMAINS:
        d_ok = 0
        for i in q_range:
            q = f"Q{i}"
            if is_correct(q, given_map.get(q, ""), expected_map[q]):
                d_ok += 1
                correct += 1
            else:
                missed.append(q)
        domain_scores.append(f"- {d_name}: {d_ok}/{len(q_range)}")

    pct = round((correct / 45) * 100)
    passed = correct >= 32
    record = {
        "ts": int(time.time()),
        "user_id": user_id,
        "seed": key["seed"][:8],
        "score": correct,
        "total": 45,
        "passed": passed,
    }
    SUBMISSIONS_PATH.parent.mkdir(parents=True, exist_ok=True)
    with SUBMISSIONS_PATH.open("a", encoding="utf-8") as f:
        f.write(json.dumps(record) + "\n")
    os.chmod(SUBMISSIONS_PATH, 0o600)

    status_label = "PASS" if passed else "FAIL"
    if not given_map:
        return {"ok": False, "output": "No valid answers found. Use lines like '1: answer' or 'Q1: answer'."}
    summary = (
        f"Score: {correct}/45 ({pct}%) — {status_label} (pass >= 32/45)\n"
        + "\n".join(domain_scores)
        + "\n(Per-question breakdown withheld to prevent brute-forcing.)"
    )
    return {"ok": True, "output": summary}


def join_info(user_id: int) -> dict:
    key = ""
    try:
        if JOIN_KEY_PATH.exists():
            key = JOIN_KEY_PATH.read_text(encoding="utf-8").strip()
    except OSError:
        key = ""

    lines = [
        "NexusOps eJPT lab - Tailscale access",
        "",
        "1) Install Tailscale",
        "   Linux:   curl -fsSL https://tailscale.com/install.sh | sh",
        "   Windows/macOS: https://tailscale.com/download",
        "",
        "2) Join the tailnet and accept subnet routes",
    ]
    if key:
        lines += [
            f"   Linux/macOS:  sudo tailscale up --auth-key={key} --accept-routes",
            f"   Windows (Admin PowerShell):  tailscale up --auth-key={key} --accept-routes",
            "",
            "   The auth key is sensitive: do not post it elsewhere or reuse it outside this lab.",
        ]
    else:
        lines += [
            "   No reusable auth key is configured yet.",
            "   Ask a lab admin to create one in the Tailscale admin console (reusable,",
            "   pre-approved, short expiry) and store it root-only at",
            "   /opt/ejpt-lab/secrets/tailscale_authkey",
        ]
    lines += [
        "",
        "3) Verify access",
        "    curl http://10.10.10.10/robots.txt",
        "",
        "   DMZ entry: http://10.10.10.10",
        "   10.10.20.0/24 is NOT advertised; reach it through the dmz-web pivot.",
        "   Reverse-shell listeners on your device must bind TCP 40000-40999.",
        "   Run /ejpt-questions for the assessment sheet and /ejpt-grade to submit.",
    ]
    return {"ok": True, "output": "\n".join(lines)}


def main() -> None:
    SOCK_PATH.parent.mkdir(parents=True, exist_ok=True)

    # Hold an exclusive lock for the lifetime of the daemon. Without it, a
    # stray invocation of this file (e.g. `python3 ejpt-labd.py join_info 1`)
    # would run main() again, unlink the live socket path and bind a new one,
    # orphaning the running daemon and making the path refuse connections.
    lock_fd = os.open(LOCK_PATH, os.O_RDWR | os.O_CREAT, 0o660)
    try:
        fcntl.flock(lock_fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        print("another control daemon already holds the lock; exiting", flush=True)
        os.close(lock_fd)
        return
    os.fchown(lock_fd, 0, grp.getgrnam(CONTROL_GROUP).gr_gid)

    if SOCK_PATH.exists():
        SOCK_PATH.unlink()

    srv = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    srv.bind(str(SOCK_PATH))
    os.chown(SOCK_PATH, 0, grp.getgrnam(CONTROL_GROUP).gr_gid)
    os.chmod(SOCK_PATH, 0o660)
    srv.listen(8)

    while True:
        conn, _ = srv.accept()
        with conn:
            chunks = []
            while True:
                data = conn.recv(8192)
                if not data:
                    break
                chunks.append(data)
                if len(data) < 8192:
                    break
            raw = b"".join(chunks).decode("utf-8", errors="replace").strip()
            if raw.startswith("{"):
                try:
                    req = json.loads(raw)
                except json.JSONDecodeError:
                    resp = {"ok": False, "output": "Invalid JSON request."}
                else:
                    if req.get("cmd") == "grade":
                        uid = int(req.get("user_id", 0))
                        print(f"EXEC action=grade user_id={uid}", flush=True)
                        try:
                            resp = grade_submission(uid, str(req.get("answers", "")))
                        except Exception:
                            print("ERROR grading submission", flush=True)
                            resp = {"ok": False, "output": "Grading failed."}
                        print(f"DONE action=grade user_id={uid}", flush=True)
                    elif req.get("cmd") == "join":
                        uid = int(req.get("user_id", 0))
                        print(f"EXEC action=join user_id={uid}", flush=True)
                        try:
                            resp = join_info(uid)
                        except Exception:
                            print("ERROR building join info", flush=True)
                            resp = {"ok": False, "output": "Join helper unavailable."}
                        print(f"DONE action=join user_id={uid}", flush=True)
                    else:
                        resp = {"ok": False, "output": "Unsupported command."}
            elif raw in ALLOWED:
                print(f"EXEC action={raw}", flush=True)
                try:
                    res = subprocess.run([SCRIPT_PATH, raw], capture_output=True, text=True, timeout=300, check=False)
                    out = (res.stdout or res.stderr or "").strip()
                    print(f"DONE action={raw} rc={res.returncode}", flush=True)
                    resp = {"ok": res.returncode == 0, "output": out[:1800]}
                except subprocess.TimeoutExpired:
                    print(f"TIMEOUT action={raw}", flush=True)
                    resp = {"ok": False, "output": "Lab action timed out; check server state."}
            else:
                print("REJECTED invalid action", flush=True)
                resp = {"ok": False, "output": "Invalid action."}
            conn.sendall(json.dumps(resp).encode("utf-8"))


if __name__ == "__main__":
    # Only start the server when run directly. Ad-hoc invocations such as
    # `python3 ejpt-labd.py join_info 1` should print one answer and exit
    # without touching the control socket.
    if len(sys.argv) > 1 and sys.argv[1] == "join_info":
        print(join_info(int(sys.argv[2]) if len(sys.argv) > 2 else 0)["output"])
    else:
        main()
