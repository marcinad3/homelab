#!/usr/bin/env python3
"""Prosty healthcheck: miejsce na dysku, błędy w logach, stan usług."""

import shutil
import subprocess
import sys
from datetime import datetime


DISK_PATHS = ["/", "/srv"]
DISK_WARN_PERCENT = 80
SERVICES = ["smbd", "ssh"]



def check(result, what):
    if result.returncode != 0:
        print(f"ERROR {what}: {result.stderr.strip()}", flush=True)
        sys.exit(1)

def check_disk(path):
    """Zwraca tekst problemu, jeśli dysk jest zbyt zajęty, albo None."""

    result = shutil.disk_usage(path)
    usage = result.used / result.total * 100
    if usage > DISK_WARN_PERCENT:
        return f"{datetime.now():%Y-%m-%d %H:%M:%S} Dysk {path} zajęty w {usage:.0f}%"

def check_log_errors():
    """Zwraca tekst problemu, jeśli w ostatniej dobie były błędy w logu, albo None."""

    result = subprocess.run(["journalctl", "--since", "24 hours ago", "-p", "err", "--no-pager", "-q"], capture_output=True, text=True)
    check(result, "journalctl")
    count = len(result.stdout.splitlines())
    if count > 0:
        return f"{count} błędów w logu systemowym z ostatnich 24 h"


def check_service(name):
    """Zwraca tekst problemu, jeśli usługa nie jest aktywna, albo None."""

    result =  subprocess.run(["systemctl", "is-active", name], capture_output=True, text=True)
    if result.returncode != 0:
        return f"Usługa {name} nie jest aktywna ({result.stdout.strip()})"



def main():
    problems = []
    for path in DISK_PATHS:
        problems.append(check_disk(path))
    problems.append(check_log_errors())
    for name in SERVICES:
        problems.append(check_service(name))

    problems = [p for p in problems if p]   # odrzuca None
    if problems:
        for p in problems:
            print(f"PROBLEM: {p}")
        sys.exit(1)
    print("OK")


if __name__ == "__main__":
    main()