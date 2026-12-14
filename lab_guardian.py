#!/usr/bin/env python3
"""Stop the eJPT mock lab 48 hours after the current run starts.

The guardian only observes lab state and calls the existing
/opt/ejpt-lab/ejpt-lab.sh stop entry point. It never mutates lab sources,
seeds, or the graded control path.
"""

from __future__ import annotations

import json
import os
import subprocess
import time
from pathlib import Path

LAB_SCRIPT = "/opt/ejpt-lab/ejpt-lab.sh"
STATE_DIR = Path("/var/lib/ejpt-lab/guardian")
STARTED_AT_PATH = STATE_DIR / "started_at"
LOG_PATH = STATE_DIR / "guardian.log"
POLL_SECONDS = int(os.environ.get("EJPT_GUARDIAN_POLL_SECONDS", "30"))
WINDOW_SECONDS = int(os.environ.get("EJPT_GUARDIAN_WINDOW_SECONDS", str(48 * 3600)))
DMZ_CONTAINER = "ejpt-dmz-web"
WIN_DOMAIN = "ejpt-win"


def log(message: str) -> None:
    line = f"{time.strftime('%Y-%m-%dT%H:%M:%S%z')} {message}\n"
    STATE_DIR.mkdir(parents=True, exist_ok=True)
    with LOG_PATH.open("a", encoding="utf-8") as handle:
        handle.write(line)
    os.chmod(LOG_PATH, 0o640)
    print(line, flush=True)


def container_running() -> bool:
    try:
        out = subprocess.check_output(
            ["docker", "ps", "--format", "{{.Names}}"],
            text=True,
            stderr=subprocess.DEVNULL,
            timeout=20,
        )
    except (OSError, subprocess.SubprocessError):
        return False
    return DMZ_CONTAINER in out.split()


def guest_running() -> bool:
    try:
        out = subprocess.check_output(
            ["virsh", "domstate", WIN_DOMAIN],
            text=True,
            stderr=subprocess.DEVNULL,
            timeout=20,
        )
    except (OSError, subprocess.SubprocessError):
        return False
    return "running" in out


def lab_running() -> bool:
    return container_running() or guest_running()


def read_started_at() -> float | None:
    try:
        return float(STARTED_AT_PATH.read_text().strip())
    except (OSError, ValueError):
        return None


def write_started_at(timestamp: float) -> None:
    STATE_DIR.mkdir(parents=True, exist_ok=True)
    STARTED_AT_PATH.write_text(f"{timestamp:.3f}\n")
    os.chmod(STARTED_AT_PATH, 0o640)


def clear_started_at() -> None:
    try:
        STARTED_AT_PATH.unlink()
    except FileNotFoundError:
        pass


def stop_lab(reason: str) -> None:
    log(f"stopping lab: {reason}")
    try:
        result = subprocess.run(
            [LAB_SCRIPT, "stop"],
            capture_output=True,
            text=True,
            timeout=600,
            check=False,
        )
    except (OSError, subprocess.SubprocessError) as exc:
        log(f"stop failed: {exc}")
        return
    tail = (result.stdout or result.stderr or "").strip().splitlines()[-3:]
    log(f"stop rc={result.returncode} {' | '.join(tail)}")
    clear_started_at()


def main() -> None:
    log(
        f"guardian started pid={os.getpid()} window_hours={WINDOW_SECONDS / 3600:.0f} "
        f"poll_seconds={POLL_SECONDS}"
    )
    while True:
        try:
            if not lab_running():
                if read_started_at() is not None:
                    log("lab not running; clearing exam window")
                    clear_started_at()
            else:
                started_at = read_started_at()
                if started_at is None:
                    started_at = time.time()
                    write_started_at(started_at)
                    log(
                        f"lab detected running; {WINDOW_SECONDS / 3600:.0f}h window started at "
                        + time.strftime("%Y-%m-%dT%H:%M:%S%z", time.localtime(started_at))
                    )
                else:
                    elapsed = time.time() - started_at
                    if elapsed >= WINDOW_SECONDS:
                        stop_lab(
                            f"{WINDOW_SECONDS / 3600:.0f}h window elapsed "
                            f"({elapsed / 3600:.1f}h); "
                            "further answers will not be accepted for this run"
                        )
                    elif elapsed >= WINDOW_SECONDS - 3600:
                        log(
                            f"warning: {(WINDOW_SECONDS - elapsed) / 60:.0f} minutes "
                            "until automatic lab shutdown"
                        )
        except Exception as exc:  # keep the guardian alive across transient errors
            log(f"error: {exc}")
        time.sleep(POLL_SECONDS)


if __name__ == "__main__":
    main()
