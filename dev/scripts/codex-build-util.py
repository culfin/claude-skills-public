#!/usr/bin/env python3
"""Path, git-state and process work for codex-build.sh, NUL-safe end to end.

  env-targets --top T --home H [--deny D]...   read-grant targets of the worktree's .env* links
  snapshot    --top T --gitdir G --out F       ignored paths and .env* metadata (never content)
  analyze     --top T --gitdir G --commit C --before F --stamp F --report F --rm-list F --env-rm F
  remove      --top T --list F                 delete NUL-separated paths strictly inside T
  refdiff     BEFORE AFTER OWN_BRANCH          classify changed refs: own, shared, other
  sweep       --top T --scratch S --before F --pgid N --sid N
  scope       --report F --allow GLOB...           --task: changed files inside --allow, none sensitive

Git always runs against the recorded git dir and work tree, without system or global config,
hooks or fsmonitor: nothing Codex wrote runs. Every check fails closed: a failing git listing or
an unreadable directory ends the command with exit 4 and `unreadable: <path>` or `git <cmd>
failed`, never a silently shorter list.
"""
import argparse
import fnmatch
import json
import re
import os
import shutil
import signal
import subprocess
import sys
import time

HOOK_FILES = {"lefthook.yml", "lefthook.yaml", ".lefthook.yml", ".lefthook.yaml",
              ".pre-commit-config.yaml"}
HOOK_DIRS = {".husky", ".githooks"}
CAP = 50
# Paths codex-task.sh never changes (matched case-insensitively on the whole relative path).
SENSITIVE = re.compile(
    r"(auth|login|passw|secret|credential|crypt|permission|rbac|\bacl\b|session|oauth|jwt|"
    r"migrat|seed|payment|billing|stripe|schema\.prisma|\.sql$|(^|/)\.env)", re.I)


def git(a, *args):
    env = dict(os.environ, GIT_DIR=a.gitdir, GIT_WORK_TREE=a.top, GIT_CONFIG_NOSYSTEM="1",
               GIT_CONFIG_GLOBAL="/dev/null")
    p = subprocess.run(["git", "-c", "core.hooksPath=/dev/null", "-c", "core.fsmonitor=", *args],
                       cwd=a.top, env=env, capture_output=True)
    return p.stdout if p.returncode == 0 else None


class CheckFailed(Exception):
    pass


def git_list(a, *args):
    """A git listing the checks rely on: a failure is never an empty list."""
    out = git(a, *args)
    if out is None:
        raise CheckFailed(f"git {args[0]} failed")
    return nul(out)


def walk(top):
    """os.walk that fails instead of silently skipping an unreadable directory."""
    def fail(e):
        raise CheckFailed(f"unreadable: {e.filename}")
    return os.walk(top, onerror=fail)


def nul(data):
    return [x.decode("utf-8", "surrogateescape") for x in (data or b"").split(b"\0") if x]


def show(p):
    """One display line per path: control characters escaped, never a raw newline."""
    return json.dumps(p)[1:-1] if any(c in p for c in "\n\t\r\\\"") else p


def inside(path, top):
    return path.startswith(top.rstrip("/") + "/")


def ident(path):
    try:
        st = os.stat(path)
    except OSError:
        return None
    return (st.st_dev, st.st_ino)


def under(path, anc):
    """True when path or one of its ancestors is the same directory as anc, by (st_dev, st_ino):
    string compares miss case variants on case-insensitive file systems (~/.SSH is ~/.ssh)."""
    want = ident(anc)
    if want is None:
        return False
    p = path
    while True:
        if ident(p) == want:
            return True
        parent = os.path.dirname(p)
        if parent == p:
            return False
        p = parent


def is_env(name):
    return name == ".env" or name.startswith(".env.")


def walk_envs(top):
    for d, dirs, files in walk(top):
        dirs[:] = sorted(x for x in dirs if x not in (".git", "node_modules"))
        for f in sorted(files + [x for x in dirs if os.path.islink(os.path.join(d, x))]):
            if is_env(f):
                yield os.path.relpath(os.path.join(d, f), top)


def env_sig(top, rel):
    p = os.path.join(top, rel)
    st = os.lstat(p)        # ctime too: userspace can set mtime back, not ctime
    sig = f"{st.st_ino} {st.st_size} {st.st_mtime_ns} {st.st_ctime_ns}"
    return ("link " + os.readlink(p) + " " if os.path.islink(p) else "file ") + sig


def cmd_env_targets(a):
    """Read grants only for the worktree's .env* links that follow the convention: untracked, at
    most one level down, to a regular file inside the main checkout, and not in a denied folder."""
    home = os.path.realpath(a.home)
    tracked = set(git_list(a, "ls-files", "-z"))
    out = []
    for rel in walk_envs(a.top):
        p = os.path.join(a.top, rel)
        if not os.path.islink(p):
            continue
        target = os.path.realpath(p)
        if rel.count("/") > 1:
            reason = "deeper than one level"
        elif rel in tracked:
            reason = "tracked by git"
        elif any(c in target for c in "\n\t"):
            reason = "odd target name"
        elif target == "/" or ident(target) == ident(home) or under(home, target):
            reason = "target is / or $HOME or above it"
        elif any(under(target, d) for d in a.deny):
            reason = "target in a denied folder"
        elif not os.path.isfile(target):
            reason = "target is not a regular file"
        elif os.stat(target).st_nlink > 1:
            reason = "target has another hard link"     # its other name may lie anywhere
        elif not under(target, a.main):
            reason = "target not in the main checkout"
        else:
            out.append(target)
            continue
        print(f"{show(rel)} ({reason})")
        return 3
    sys.stdout.write("".join(t + "\n" for t in out))
    return 0


def ignored(a):
    res = {}
    for p in git_list(a, "ls-files", "-z", "--others", "--ignored", "--exclude-standard", "--directory"):
        full = os.path.join(a.top, p.rstrip("/"))
        res[p] = ("link " + os.readlink(full)) if os.path.islink(full) else (
            "dir" if os.path.isdir(full) else "file")
    return res


def snapshot(a):
    return {"ignored": ignored(a), "envs": {r: env_sig(a.top, r) for r in walk_envs(a.top)}}


def cmd_snapshot(a):
    with open(a.out, "w") as fh:
        json.dump(snapshot(a), fh)
    return 0


def scripts_of(text):
    try:
        data = json.loads(text)
    except (TypeError, ValueError):
        return "unparsable"
    return data.get("scripts") if isinstance(data, dict) else "unparsable"


def cmd_analyze(a):
    before = json.load(open(a.before))
    after = snapshot(a)
    changed = sorted(set(git_list(a, "diff", "--no-ext-diff", "--name-only", "-z", a.commit))
                     | set(git_list(a, "ls-files", "-z", "--others", "--exclude-standard")))
    bi, ai = before["ignored"], after["ignored"]
    new_ignored = sorted(p for p in ai if p not in bi)
    touched = sorted(p for p in ai if bi.get(p) != ai[p])
    # Changes inside ignored trees that existed (node_modules/, .venv/, target/): the listing
    # above only names their top; mtime against the stamp finds the files.
    sst = os.stat(a.stamp)
    prefixes = tuple(p if p.endswith("/") else p + "/" for p in new_ignored)
    seen = set(changed) | set(new_ignored)
    newer = []
    for d, dirs, files in walk(a.top):
        if d == a.top:
            dirs[:] = [x for x in dirs if x != ".git"]
            files = [x for x in files if x != ".git"]
        for f in files + [x for x in dirs if os.path.islink(os.path.join(d, x))]:
            full = os.path.join(d, f)
            rel = os.path.relpath(full, a.top)
            if rel in seen or rel.startswith(prefixes):
                continue
            try:
                st = os.lstat(full)
                if st.st_mtime_ns > sst.st_mtime_ns or st.st_ctime_ns > sst.st_ctime_ns:
                    newer.append(rel)
            except OSError:
                continue
    newer.sort()
    hooks = []
    for p in changed:
        parts = p.split("/")
        if HOOK_DIRS & set(parts[:-1]) or parts[-1] in HOOK_FILES:
            hooks.append(p)
        elif parts[-1] == "package.json":
            old = git(a, "show", f"{a.commit}:{p}")
            try:
                new = open(os.path.join(a.top, p), encoding="utf-8").read()
            except OSError:
                new = None
            if scripts_of(old.decode("utf-8", "replace") if old is not None else "{}") != scripts_of(new):
                hooks.append(p)
    deep = []                 # everything inside new ignored dirs, links included, not followed
    for p in new_ignored:
        root = os.path.join(a.top, p.rstrip("/"))
        if os.path.isdir(root) and not os.path.islink(root):
            for d, dirs, files in walk(root):
                deep += [os.path.relpath(os.path.join(d, x), a.top) for x in files + dirs]
    outside = []
    for p in changed + touched + newer + deep:
        full = os.path.join(a.top, p.rstrip("/"))
        if os.path.islink(full):
            r = os.path.realpath(full)
            if r != a.top and not inside(r, a.top):
                outside.append(p)
    benv, aenv = before["envs"], after["envs"]
    new_env_links = [r for r in aenv if r not in benv and os.path.islink(os.path.join(a.top, r))]

    def section(name, items, cap=None):
        lines = [f"{name}:"] + [f"- {show(p)}" for p in (items[:cap] if cap else items)]
        if cap and len(items) > cap:
            lines.append(f"… and {len(items) - cap} more")
        return "\n".join(lines) + "\n"
    with open(a.report, "w") as fh:
        fh.write(section("files", changed) + section("ignored-new", new_ignored)
                 + section("ignored-changed", newer, CAP) + section("hooks-changed", hooks))
    with open(a.rm_list, "wb") as fh:
        fh.write(b"".join(p.encode("utf-8", "surrogateescape") + b"\0" for p in new_ignored))
    with open(a.env_rm, "wb") as fh:
        fh.write(b"".join(p.encode("utf-8", "surrogateescape") + b"\0" for p in new_env_links))
    print(f"files={len(changed)} envs_changed={int(benv != aenv)} outside={int(bool(outside))}")
    return 0


def cmd_remove(a):
    """Delete each path only when it lies strictly inside top and no parent is a symlink;
    a symlink is removed itself, never its target. Prints every refused path."""
    top = os.path.realpath(a.top)
    data = open(a.list, "rb").read()
    for raw in data.split(b"\0"):
        if not raw:
            continue
        p = raw.decode("utf-8", "surrogateescape")
        rel = p.rstrip("/")
        parts = rel.split("/")
        if (not rel or any(c in p for c in "\n\t") or os.path.isabs(rel)
                or any(x in ("..", ".", "") for x in parts)):
            print(f"{show(p)} (unsafe name)")
            continue
        full = os.path.join(top, rel)
        parent = os.path.dirname(full)
        if os.path.realpath(parent) != parent or not under(parent, top):
            print(f"{show(p)} (reached through a symlink)")
            continue
        if not inside(full, top) or ident(full) == ident(top):
            print(f"{show(p)} (outside the worktree)")
            continue
        try:
            if os.path.islink(full) or not os.path.isdir(full):
                os.unlink(full)
            else:
                shutil.rmtree(full)
        except FileNotFoundError:
            pass
        except OSError as e:
            print(f"{show(p)} ({e.strerror})")
    return 0


def cmd_refdiff(a):
    def load(f):
        d = {}
        for line in open(f).read().splitlines():
            k, _, v = line.partition(" ")
            d[k] = v or "-"
        return d
    b, c = load(a.before), load(a.after)
    for r in sorted(set(b) | set(c)):
        old, new = b.get(r, "-"), c.get(r, "-")
        if old == new:
            continue
        if r in ("HEAD", "HEAD-symbolic", a.own_branch) or r.startswith("refs/worktree/"):
            kind = "own"
        elif r == "refs/stash" or r.startswith("refs/tags/"):
            kind = "shared"          # shared git dir: reported, never reset
        else:
            kind = "other"
        print(kind, r, old, new)
    return 0


def table():
    rows = {}
    if sys.platform == "darwin":
        ps = subprocess.run(["ps", "-axww", "-E", "-o", "pid=,ppid=,command="], capture_output=True,
                            text=True, errors="replace").stdout
        for line in ps.splitlines():
            parts = line.split(None, 2)
            if len(parts) >= 2:
                rows[parts[0]] = {"ppid": parts[1], "text": parts[2] if len(parts) > 2 else "", "cwd": ""}
        ls = subprocess.run(["lsof", "-nP", "-w", "-a", "-d", "cwd", "-Fpn", "-u", str(os.getuid())],
                            capture_output=True, text=True, errors="replace").stdout
        cur = None
        for line in ls.splitlines():
            if line.startswith("p"):
                cur = line[1:]
            elif line.startswith("n") and cur in rows:
                rows[cur]["cwd"] = line[1:]
    else:
        for p in os.listdir("/proc"):
            if not p.isdigit():
                continue
            try:
                ppid = open(f"/proc/{p}/stat").read().rsplit(")", 1)[1].split()[1]
                text = open(f"/proc/{p}/cmdline", "rb").read() + b" " + open(f"/proc/{p}/environ", "rb").read()
                rows[p] = {"ppid": ppid, "text": text.replace(b"\0", b" ").decode(errors="replace"),
                           "cwd": os.readlink(f"/proc/{p}/cwd")}
            except OSError:
                continue
    for p, r in rows.items():
        try:
            r["pgid"], r["sid"] = str(os.getpgid(int(p))), str(os.getsid(int(p)))
        except OSError:
            r["pgid"] = r["sid"] = ""
    return rows


def cmd_sweep(a):
    """Processes Codex left: scratch dir in args or env, Codex's process group or (if its own)
    session, new since the run with cwd in the worktree, and their descendants. Ancestors of this
    sweep, the sweep's own ps/lsof and processes that existed before are spared (except by a
    scratch match). STOP until a scan finds nothing new, then KILL; up to 3 rounds."""
    before = set(open(a.before).read().split())
    me, my_sid = str(os.getpid()), str(os.getsid(0))

    def targets(rows):
        spare, p = set(), me
        while p in rows and p not in spare and p != "0":
            spare.add(p)
            p = rows[p]["ppid"]
        hits = set()
        for p, r in rows.items():
            if p in spare or r["ppid"] == me:
                continue
            cwd = r["cwd"]
            if (a.scratch in r["text"] or (a.pgid and r["pgid"] == a.pgid)
                    or (a.sid and a.sid != my_sid and r["sid"] == a.sid)
                    or (p not in before and (cwd == a.top or inside(cwd, a.top)))):
                hits.add(p)
        grew = True
        while grew:                   # descendants of a hit
            grew = False
            for p, r in rows.items():
                if p not in hits and p not in spare and r["ppid"] in hits:
                    hits.add(p)
                    grew = True
        return hits

    def send(pids, sig):
        for p in pids if not a.dry_run else ():
            try:
                os.kill(int(p), sig)
            except OSError:
                pass

    # Freeze first, kill after: a hit that forks between the scan and the signal would leave an
    # orphan the next scan cannot link to it (new session, no scratch, cwd elsewhere). A stopped
    # process cannot fork, and a child forked before the stop still has the stopped parent as ppid,
    # so scans repeat until they find nothing new; then everything frozen gets SIGKILL.
    for sig in (signal.SIGTERM, signal.SIGINT, signal.SIGHUP):    # so the finally below runs
        signal.signal(sig, lambda signum, frame: sys.exit(128 + signum))
    killed = set()
    for _ in range(3):
        frozen = set()
        try:
            for _ in range(20):
                hits = targets(table()) - {"1"} - frozen
                if not hits:
                    break
                send(hits, signal.SIGSTOP)
                frozen |= hits
        finally:                      # never leave a process stopped, also on an error or a signal
            send(frozen, signal.SIGKILL)
            send(frozen, signal.SIGCONT)
        if not frozen:
            break
        killed |= frozen
        time.sleep(0.3)
    left = sorted(targets(table()) - {"1"})
    print(len(killed), " ".join(left))
    return 0


def report_section(text, name):
    """The `- path` lines of one section of an analyze report (paths as show() wrote them)."""
    items, inside_section = [], False
    for line in text.splitlines():
        if re.fullmatch(r"[a-z-]+:", line):
            inside_section = line == f"{name}:"
        elif inside_section and line.startswith("- "):
            items.append(line[2:])
    return items


def cmd_scope(a):
    """--task: every changed file matches an --allow glob, none is sensitive, no hook changed.
    Exit 0 silent, else exit 3 and one reason line."""
    text = open(a.report, encoding="utf-8", errors="surrogateescape").read()
    hooks = report_section(text, "hooks-changed")
    if hooks:
        print(f"task changed hooks or scripts: {', '.join(hooks[:5])}")
        return 3
    files = report_section(text, "files")
    bad = [p for p in files if SENSITIVE.search(p)]
    if bad:
        print(f"task touched a sensitive path: {', '.join(bad[:5])}")
        return 3
    outside = [p for p in files if not any(fnmatch.fnmatchcase(p, g) for g in a.allow)]
    if outside:
        print(f"task changed paths outside --allow: {', '.join(outside[:5])}")
        return 3
    return 0


def main():
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("env-targets"); s.add_argument("--top", required=True)
    s.add_argument("--gitdir", required=True); s.add_argument("--main", required=True)
    s.add_argument("--home", required=True); s.add_argument("--deny", action="append", default=[])
    for name in ("snapshot", "analyze"):
        s = sub.add_parser(name)
        s.add_argument("--top", required=True); s.add_argument("--gitdir", required=True)
        if name == "snapshot":
            s.add_argument("--out", required=True)
        else:
            for k in ("--commit", "--before", "--stamp", "--report", "--rm-list", "--env-rm"):
                s.add_argument(k, required=True)
    s = sub.add_parser("remove"); s.add_argument("--top", required=True); s.add_argument("--list", required=True)
    s = sub.add_parser("refdiff"); s.add_argument("before"); s.add_argument("after"); s.add_argument("own_branch")
    s = sub.add_parser("sweep")
    for k in ("--top", "--scratch", "--before"):
        s.add_argument(k, required=True)
    s.add_argument("--pgid", default=""); s.add_argument("--sid", default="")
    s.add_argument("--dry-run", action="store_true")
    s = sub.add_parser("scope"); s.add_argument("--report", required=True)
    s.add_argument("--allow", action="append", required=True)
    a = ap.parse_args()
    try:
        return {"env-targets": cmd_env_targets, "snapshot": cmd_snapshot, "analyze": cmd_analyze,
                "remove": cmd_remove, "refdiff": cmd_refdiff, "sweep": cmd_sweep,
                "scope": cmd_scope}[a.cmd](a)
    except CheckFailed as e:
        print(show(str(e)))
        return 4


if __name__ == "__main__":
    sys.exit(main())
