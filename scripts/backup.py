#!/usr/bin/env python3
"""Kopia zapasowa udziału Samby z maszyny nas na maszynę backup (rsync przez SSH)."""

import re
import subprocess
import sys
from datetime import datetime

SOURCE = "/srv/samba/projekty/" 
REMOTE_USER = "backupuser"
REMOTE_HOST = "192.168.106.21"
REMOTE_BASE = "/srv/backups/projekty"
SSH_KEY = "/home/marcin/.ssh/id_backup"
KEEP = 7                           # ile ostatnich kopii zostawić

TIMESTAMP_RE = re.compile(r"^\d{4}-\d{2}-\d{2}_\d{2}-\d{2}-\d{2}$")


def log(message):
    print(f"{datetime.now():%Y-%m-%d %H:%M:%S} {message}", flush=True)


def ssh(command):
    """Uruchamia polecenie na maszynie backup i zwraca wynik."""
    return subprocess.run(
        ["ssh", "-i", SSH_KEY, f"{REMOTE_USER}@{REMOTE_HOST}", command],
        capture_output=True, text=True,
    )

def check(result, what):
    if result.returncode != 0:
        log(f"ERROR {what}: {result.stderr.strip()}")
        sys.exit(1)




def make_backup():
    """Tworzy katalog z datą na maszynie backup i kopiuje do niego dane."""
    name = datetime.now().strftime("%Y-%m-%d_%H-%M-%S")
    dest = f"{REMOTE_BASE}/{name}"
    result = ssh(f"mkdir -p {dest}")
    check(result, "mkdir")
    result = subprocess.run(["rsync", "-a", "-e", f"ssh -i {SSH_KEY}", SOURCE, f"{REMOTE_USER}@{REMOTE_HOST}:{dest}/"], capture_output = True, text = True)
    check(result, "rsync")
    return name


def rotate():
    """Zostawia tylko KEEP ostatnich kopii, starsze usuwa."""
    result =  ssh(f"ls -1 {REMOTE_BASE}")
    check(result, "ls")

    names = result.stdout.splitlines()
    backups = sorted(n for n in names if TIMESTAMP_RE.match(n))
    to_delete = backups[:-KEEP]
    for name in to_delete:
        result = ssh(f"rm -rf {REMOTE_BASE}/{name}")
        check(result, "rm")
        log(f"Removed old backup: {name}")




def main():
    log("Backup start")
    name = make_backup()
    log(f"Backup created: {name}")
    rotate()
    log("Rotation done")


if __name__ == "__main__":
    main()