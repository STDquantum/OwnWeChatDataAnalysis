"""Identify the local desktop backend before taking responsibility for its exit."""
import sys
from pathlib import Path

import psutil


ROOT = Path(__file__).resolve().parents[2]


def listener(port):
    owners = {
        conn.pid for conn in psutil.net_connections("tcp")
        if conn.status == psutil.CONN_LISTEN and conn.laddr == ("127.0.0.1", port)
    }
    if len(owners) != 1 or None in owners:
        return None
    proc = psutil.Process(owners.pop())
    if proc.name().lower() != "python.exe" or Path(proc.cwd()).resolve() != ROOT:
        return None
    if proc.cmdline()[1:] != ["main.py"]:
        return None
    return proc


def manage(port, expected=None):
    proc = listener(port)
    if proc is None:
        return False
    identity = f"{proc.pid}:{proc.create_time()}"
    if expected is None:
        print(identity)
    elif identity == expected:
        proc.terminate()
        proc.wait(timeout=2)
    else:
        return False
    return True


if __name__ == "__main__":
    try:
        sys.exit(0 if manage(int(sys.argv[1]), *sys.argv[2:]) else 1)
    except (psutil.Error, OSError):
        sys.exit(1)
