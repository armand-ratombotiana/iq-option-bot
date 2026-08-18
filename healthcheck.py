import os
import sys
import time
from datetime import datetime, timedelta

LOG_DIR = os.getenv("LOG_DIR", "/app/Logging")


def bot_process_alive():
    for pid in os.listdir("/proc"):
        if not pid.isdigit():
            continue
        try:
            with open(f"/proc/{pid}/cmdline", "rb") as f:
                cmd = f.read().replace(b"\x00", b" ").decode("utf-8", "ignore")
            if "ATTACK_THE_MARKET" in cmd:
                return True
        except (OSError, IOError):
            continue
    return False


def logs_fresh(max_age_seconds=600):
    if not os.path.isdir(LOG_DIR):
        return False
    cutoff = time.time() - max_age_seconds
    for name in os.listdir(LOG_DIR):
        path = os.path.join(LOG_DIR, name)
        try:
            if os.path.isfile(path) and os.path.getmtime(path) > cutoff:
                return True
        except OSError:
            continue
    return False


FAIL_MARKERS = ("Failed to connect", "Timed out connecting", "Failed to determine",
                "Max retries exceeded", "unhealthy")


def recent_failure():
    if not os.path.isdir(LOG_DIR):
        return False
    newest = None
    for name in os.listdir(LOG_DIR):
        path = os.path.join(LOG_DIR, name)
        if not os.path.isfile(path) or not name.endswith(".log"):
            continue
        try:
            if newest is None or os.path.getmtime(path) > os.path.getmtime(newest):
                newest = path
        except OSError:
            continue
    if newest is None:
        return False
    try:
        with open(newest, "r", errors="ignore") as f:
            tail = f.readlines()[-50:]
    except OSError:
        return False
    return any(marker in line for line in tail for marker in FAIL_MARKERS)


def main():
    if not bot_process_alive():
        print("unhealthy: bot process not running")
        sys.exit(1)
    if not logs_fresh():
        print("unhealthy: no recent activity in logs")
        sys.exit(1)
    if recent_failure():
        print("unhealthy: recent connection failure detected")
        sys.exit(1)
    print("healthy")
    sys.exit(0)


if __name__ == "__main__":
    main()
