"""Host-side monitoring tool for the ai_trading_bot container.

Usage:
    python monitor.py                      single status snapshot (local Docker)
    python monitor.py --host jratombo@mgpdocker01   same, over SSH to a remote host
    python monitor.py --watch 60           continuous monitoring (status + stats)
    python monitor.py --tail               tail container logs
    python monitor.py --logs N             show last N log lines
"""
import argparse
import subprocess
import sys
import time

REMOTE = None


def remote_flag():
    return ["ssh", REMOTE] if REMOTE else []


def run(cmd):
    return subprocess.run(remote_flag() + cmd, capture_output=True, text=True).stdout.strip()


def health_status():
    out = run(["docker", "inspect", "--format",
               "{{.State.Health.Status}}|{{.State.Status}}|{{.RestartCount}}",
               "ai_trading_bot"])
    if not out:
        return "container not found"
    status, state, restarts = out.split("|")
    icon = {"healthy": "[OK]", "unhealthy": "[!!]", "starting": "[..]",
            "none": "[--]", "exited": "[X]", "restarting": "[R]"}.get(status, "[?]")
    return f"{icon} health={status} state={state} restarts={restarts}"


def snapshot():
    print("=" * 70)
    print("AI TRADING BOT MONITOR", time.strftime("%Y-%m-%d %H:%M:%S"))
    print("=" * 70)
    print(f"Container  : {health_status()}")
    stats = run(["docker", "stats", "--no-stream", "--format",
                 "CPU={{.CPUPerc}} MEM={{.MemUsage}} NET={{.NetIO}}", "ai_trading_bot"])
    print(f"Resources  : {stats or 'n/a'}")
    reports = run(["docker", "exec", "ai_trading_bot", "python", "-c",
                   "import os;d='/app/Logging';f=[x for x in os.listdir(d) if x.endswith('.log')];"
                   "print(sorted(f)[-1] if f else 'no logs')"])
    print(f"Last log   : {reports or 'n/a'}")
    summary = run(["docker", "exec", "ai_trading_bot", "python", "-c",
                   "import os,sys;sys.path.insert(0,'/app');"
                   "from Report_Processor import ReportProcessor;"
                   "print(ReportProcessor('/app/REPORTING').get_daily_summary())"])
    if summary and summary != "n/a":
        print(f"Trade stats: {summary}")
    else:
        print("Trade stats: n/a (no reports yet)")


def tail(n, follow=False):
    cmd = ["docker", "logs", "--tail", str(n)]
    if follow:
        cmd.append("--follow")
    cmd.append("ai_trading_bot")
    subprocess.run(remote_flag() + cmd)


def watch(interval):
    try:
        while True:
            snapshot()
            time.sleep(interval)
    except KeyboardInterrupt:
        print("\nStopped.")


def main():
    parser = argparse.ArgumentParser(description="Monitor the AI trading bot container")
    parser.add_argument("--host", metavar="USER@HOST",
                        help="remote Docker host (e.g. jratombo@mgpdocker01)")
    parser.add_argument("--tail", action="store_true", help="tail container logs")
    parser.add_argument("--watch", type=int, metavar="N", help="continuous monitoring every N seconds")
    parser.add_argument("--logs", type=int, default=20, metavar="N", help="show last N log lines")
    args = parser.parse_args()

    global REMOTE
    REMOTE = args.host

    if args.tail:
        tail(args.logs, follow=True)
    elif args.watch:
        watch(args.watch)
    else:
        snapshot()


if __name__ == "__main__":
    main()
