#!/usr/bin/env python3
"""The superpowers Visual Companion for one branch, on an address the owner can reach.

  python3 visual-companion.py start --branch <b> --root <superpowers root> [--host <name>] [--repo <name>]
  python3 visual-companion.py stop  --branch <b> --root <superpowers root> [--repo <name>]

--repo defaults to the name of the current git repository (the main checkout's folder, also from a worktree).
Session files live under the machine home ($DEV_MACHINE_HOME, default ~/.claude/dev-machine)/vc/<repo>-<branch,
flattened>-<hash>, the same for every session of the machine whatever its TMPDIR.
start: a server of this branch that answers on 127.0.0.1 with its key -> its startup JSON again (no second
server); else a link port from machine.py (`port take <repo>-vc --holder <branch> --link`, left alone by `port
check`, freed by the lead's `port free <port> --holder <branch> --stop`) and the plugin's start-server.sh with
--project-dir <that dir> (a restart after a crash keeps port and key: the same URL) --host 0.0.0.0 (all
interfaces; the key in the URL guards it) --url-host <--host, else owner-host.py>. No address -> exit 3, never
localhost; no free port -> exit 5. The script execs start-server.sh, so the server's owner process stays the caller's.
The JSON names port, url (with ?key=), screen_dir (pages go here) and state_dir (events).
stop: stop-server.sh for every session, then `port free <port> --holder <branch> --stop` for each session's
port, the remembered .last-port (a server that ended itself deleted its server-info) and the branch's
registered link port; only when all of that
worked are the files deleted (exit 0), else they are kept (exit 7).
"""
import argparse
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import urllib.parse
import urllib.request

HERE = Path(__file__).resolve().parent
_spec = importlib.util.spec_from_file_location('owner_host', HERE / 'owner-host.py')
_owner = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_owner)


def find_host():
    return _owner.owner_host()


def machine_home():
    return Path(os.environ.get('DEV_MACHINE_HOME') or Path.home() / '.claude' / 'dev-machine')


def base_dir(repo, branch):
    flat = re.sub(r'[^A-Za-z0-9._-]+', '-', f'{repo}-{branch}').strip('-.') or 'branch'
    digest = hashlib.sha1(f'{repo}\0{branch}'.encode()).hexdigest()[:8]
    return machine_home() / 'vc' / f'{flat}-{digest}'


def default_repo():
    try:
        common = subprocess.run(['git', 'rev-parse', '--path-format=absolute', '--git-common-dir'],
                                capture_output=True, text=True, timeout=15).stdout.strip()
    except (OSError, subprocess.TimeoutExpired):
        common = ''
    return Path(common).parent.name if common else 'repo'


def machine(*args):
    try:
        r = subprocess.run([sys.executable, str(HERE / 'machine.py'), *args], capture_output=True, text=True,
                           timeout=120)
    except subprocess.TimeoutExpired:
        return 124, '', f'machine.py {" ".join(args)}: no answer in 120 s'
    return r.returncode, r.stdout.strip(), r.stderr.strip()


def _sessions(base):
    root = base / '.superpowers' / 'brainstorm'
    if not root.is_dir():
        return []
    return sorted((d for d in root.iterdir() if (d / 'state').is_dir()),
                  key=lambda d: d.stat().st_mtime, reverse=True)


def _info(session):
    try:
        return json.loads((session / 'state' / 'server-info').read_text().strip().splitlines()[-1])
    except (OSError, ValueError, IndexError):
        return None


def answers(info):
    """The server behind this startup JSON answers on loopback with its own key (a live pid alone proves nothing)."""
    key = urllib.parse.parse_qs(urllib.parse.urlparse(info.get('url', '')).query).get('key', [''])[0]
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{int(info['port'])}/?key={key}", timeout=3) as r:
            return r.status == 200
    except (OSError, ValueError, KeyError):
        return False


def live_session(base):
    for d in _sessions(base):
        info = _info(d)
        if info and not (d / 'state' / 'server-stopped').exists() and answers(info):
            return info
    return None


def stop(base, repo, branch, scripts):
    failed, ports = [], {}
    for d in _sessions(base):
        info = _info(d)  # before stop-server.sh, which deletes a session under /tmp
        try:
            r = subprocess.run(['bash', str(scripts / 'stop-server.sh'), str(d)], capture_output=True, text=True,
                               timeout=60)
            if r.returncode or '"failed"' in r.stdout:
                failed.append(f'{d.name}: {r.stdout.strip() or r.stderr.strip()}')
        except (OSError, subprocess.TimeoutExpired) as e:
            failed.append(f'{d.name}: {e}')
        if info and info.get('port'):
            ports[str(info['port'])] = True
    try:  # a server that shut itself down (owner gone, idle) deleted its server-info; the port is still taken
        last = (base / '.superpowers' / 'brainstorm' / '.last-port').read_text().strip()
    except OSError:
        last = ''
    if last.isdigit():
        ports.setdefault(last, False)
    # The branch's registered link port (the same one again; start-server.sh may have failed or fallen back
    # to a random port before writing either file).
    code, port, _ = machine('port', 'take', f'{repo}-vc', '--holder', branch, '--link')
    if not code and port.isdigit():
        ports[port] = True
    for port, own in ports.items():
        code, _, err = machine('port', 'free', port, '--holder', branch, '--stop')
        if code and (own or code != 4):  # 4 on a remembered port only: it is somebody else's by now
            failed.append(f'port {port}: {err}')
    if failed:
        print('not stopped, files kept: ' + '; '.join(failed), file=sys.stderr)
        return 7
    shutil.rmtree(base, ignore_errors=True)
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument('action', choices=('start', 'stop'))
    ap.add_argument('--branch', required=True)
    ap.add_argument('--root', required=True, help='active superpowers root')
    ap.add_argument('--host', help="host name from the project's AGENTS.md")
    ap.add_argument('--repo', help='repository name (default: the current one)')
    a = ap.parse_args(argv)
    repo = a.repo or default_repo()
    base = base_dir(repo, a.branch)
    scripts = Path(a.root) / 'skills' / 'brainstorming' / 'scripts'
    if a.action == 'stop':
        return stop(base, repo, a.branch, scripts)
    info = live_session(base)
    if info:
        print(json.dumps(info))
        return 0
    host = _owner._ok(a.host) if a.host else find_host()
    if not host:
        print('no owner-reachable address found (no host name in AGENTS.md, no Tailscale, LAN or host name)',
              file=sys.stderr)
        return 3
    code, port, err = machine('port', 'take', f'{repo}-vc', '--holder', a.branch, '--link')
    if code:
        print(f'no port: {err}', file=sys.stderr)
        return 5
    base.mkdir(parents=True, exist_ok=True)
    sys.stdout.flush()
    os.execvpe('bash', ['bash', str(scripts / 'start-server.sh'), '--project-dir', str(base),
                        '--host', '0.0.0.0', '--url-host', host], {**os.environ, 'BRAINSTORM_PORT': port})
    return 0  # only reached when execvpe is mocked


if __name__ == '__main__':
    raise SystemExit(main())
