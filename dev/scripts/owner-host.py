#!/usr/bin/env python3
"""Print a host name the owner can reach this machine by, for a project whose AGENTS.md names none.

  python3 owner-host.py     prints the name (exit 0), or nothing and exit 1

Order: Tailscale (`tailscale status --json` -> Self.DNSName without the trailing dot; the CLI on PATH,
else the macOS app's), then the LAN name (`scutil --get LocalHostName` + `.local`), then `hostname`.
Never localhost: with nothing else found it exits 1 and the question says no reachable address was found.
"""
import json
import shutil
import socket
import subprocess
import sys

TAILSCALE_APP = '/Applications/Tailscale.app/Contents/MacOS/Tailscale'
LOOPBACK = {'', 'localhost', 'localhost.localdomain', '127.0.0.1', '::1'}


def _run(cmd):
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=10)
    except (OSError, subprocess.SubprocessError):
        return None
    return r.stdout if r.returncode == 0 else None


def _tailscale_clis():
    return [shutil.which('tailscale'), TAILSCALE_APP]


def _ok(name):
    name = (name or '').strip().rstrip('.')
    return None if name.lower() in LOOPBACK else name


def owner_host(run=_run, hostname=socket.gethostname, clis=None):
    for cli in (_tailscale_clis() if clis is None else clis):
        if not cli:
            continue
        out = run([cli, 'status', '--json'])
        try:
            name = _ok(json.loads(out or '')['Self']['DNSName'])
        except (ValueError, KeyError, TypeError):
            name = None
        if name:
            return name
    lan = _ok(run(['scutil', '--get', 'LocalHostName']))
    if lan:
        return lan + '.local'
    try:
        return _ok(hostname())
    except OSError:
        return None


def main(find=owner_host):
    host = find()
    if not host:
        print('no owner-reachable address found (no Tailscale name, LAN name or host name)', file=sys.stderr)
        return 1
    print(host)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
