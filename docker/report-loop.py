#!/usr/bin/env python3
"""The weekly report, on a loop — the container's answer to the
systemd timer.

On a Pi or a spare computer, the report is made by a systemd
timer every Sunday at 7 p.m. A container has no systemd, so this
small loop does the same job inside the container: sleep until
the next Sunday 19:00 local time, run report.py (the same
report.py, writing the same weekly-report.txt into the data
volume), repeat.

Sleeps are chunked so a container stop is never held up for
long, and a failed report is retried the next day rather than
crashing the loop — the report matters, but it is not worth
taking the guardian down for.
"""

import datetime
import subprocess
import sys
import time

REPORT_WEEKDAY = 6      # Sunday (Monday is 0)
REPORT_HOUR = 19
CHUNK_SECONDS = 300


def seconds_until_next_run(now=None):
    now = now or datetime.datetime.now()
    days = (REPORT_WEEKDAY - now.weekday()) % 7
    target = (now + datetime.timedelta(days=days)).replace(
        hour=REPORT_HOUR, minute=0, second=0, microsecond=0)
    if target <= now:
        target += datetime.timedelta(days=7)
    return (target - now).total_seconds(), target


def main():
    while True:
        wait, target = seconds_until_next_run()
        print(f"report loop: next weekly report at {target}",
              flush=True)
        while wait > 0:
            time.sleep(min(CHUNK_SECONDS, wait))
            wait -= CHUNK_SECONDS
        try:
            subprocess.run([sys.executable, "report.py"],
                           check=False)
        except Exception as exc:  # never take the loop down
            print(f"report loop: report run failed ({exc}); "
                  f"will try again next week", flush=True)
        time.sleep(60)  # step past the target minute


if __name__ == "__main__":
    main()
