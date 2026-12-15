#!/usr/bin/env python3
"""Path, git-state and process work for codex-build.sh, NUL-safe end to end.

  env-targets --top T --home H [--deny D]...   read-grant targets of the worktree's .env* links
  snapshot    --top T --gitdir G --out F       ignored paths and .env* metadata (never content)
  analyze     --top T --gitdir G --commit C --before F --stamp F --report F --rm-list F --env-rm F
  remove      --top T --list F                 delete NUL-separated paths strictly inside T
  refdiff     BEFORE AFTER OWN_BRANCH          classify changed refs: own, shared, other
  sweep       --top T --scratch S --before F --pgid N --sid N
  scope       --report F --allow GLOB...           --task: changed files inside --allow, none sensitive
  toolchain   --home H --path P [--block D]...     read grants and real bin dirs of node, pnpm, python3 ...
  sandbox-path --path P [--front D]... [--readable D]...   PATH without entries the profile denies
  link-deps   --top T --gitdir G --main M --made F the main checkout's node_modules, linked read-only

Git always runs against the recorded git dir and work tree, without system or global config,
hooks or fsmonitor: nothing Codex wrote runs. Every check fails closed: a failing git listing or
an unreadable directory ends the command with exit 4 and `unreadable: <path>` or `git <cmd>
failed`, never a silently shorter list.
"""
import argparse
import contextlib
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

# After a codex-task.sh run, `scope` rejects the run when a changed path looks sensitive: a case-insensitive
# search anywhere in the relative path, fail closed. `auth` also matches inside `author` (an author role can
# own sign-in code; spelling cannot tell them apart); `seed` matches database, key, wallet and random seeds.
_SENSITIVE = (r"auth|login|passw|secret|credential|crypt|permission|rbac|\bacl\b|session|oauth|jwt|"
              r"migrat|{seed}payment|billing|stripe|schema\.prisma|\.sql$|(^|/)\.env")
SENSITIVE = re.compile(f"({_SENSITIVE.format(seed='seed|')})", re.I)
# The one exception: /dev's own xcrun cache seed, by exact path and only in /dev's own repository (own_repo),
# where a /dev run must be able to change it. Everything else on those paths is still checked.
SEED_TOOL_FILES = frozenset({"dev/scripts/xcrun-seed.sh", "dev/tests/test_xcrun_seed.py"})
_SENSITIVE_BUT_SEED = re.compile(f"({_SENSITIVE.format(seed='')})", re.I)


def sensitive(path, own_repo=False):
    """A path keeps the full report line (U+2028 and the like stay in it); its splitlines() pieces, also without
    a leading `- ` list marker, are checked too, so a separator cannot hide a `.sql` or `.env` match."""
    if own_repo and path in SEED_TOOL_FILES:
        return bool(_SENSITIVE_BUT_SEED.search(path))
    pieces = path.splitlines()
    return any(SENSITIVE.search(x) for x in [path, *pieces, *(x.removeprefix("- ") for x in pieces[1:])])


def _git_dir(cwd):
    """Absolute git common directory for cwd, or None. Raw bytes, only the final newline removed."""
    env = dict(os.environ, GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL="/dev/null")
    for k in ("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE", "GIT_OBJECT_DIRECTORY", "GIT_COMMON_DIR"):
        env.pop(k, None)
    try:
        r = subprocess.run(["git", "-C", cwd, "-c", "core.hooksPath=/dev/null", "-c", "core.fsmonitor=",
                            "rev-parse", "--path-format=absolute", "--git-common-dir"],
                           env=env, stdin=subprocess.DEVNULL, capture_output=True, timeout=30)
    except (OSError, subprocess.SubprocessError):
        return None
    out = r.stdout[:-1] if r.stdout.endswith(b"\n") else r.stdout
    if r.returncode != 0 or not out:
        return None
    try:
        return os.stat(os.fsdecode(out))
    except OSError:
        return None


def own_repo(top):
    """True when the worktree is /dev's own repository: it shares its git common directory (same inode)
    with the running checker. Worker files cannot change that; a repository that vendors a copy of the
    checker has its own git directory. No --top or no git answer: False (fail closed)."""
    if not top:
        return False
    mine, theirs = _git_dir(os.path.dirname(os.path.realpath(__file__))), _git_dir(top)
    return bool(mine and theirs and (mine.st_dev, mine.st_ino) == (theirs.st_dev, theirs.st_ino))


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
    scratch match), and so is a new one in the worktree that a process from before started (the
    caller's wait loop): what Codex leaves behind has no such parent. STOP until a scan finds
    nothing new, then KILL; up to 3 rounds."""
    before = set(open(a.before).read().split())
    me, my_sid = str(os.getpid()), str(os.getsid(0))

    def targets(rows):
        spare, p = set(), me
        while p in rows and p not in spare and p != "0":
            spare.add(p)
            p = rows[p]["ppid"]

        def callers(p):
            """Started, over any number of parents, by a process from before the run. Not launchd or init,
            which adopts orphans, nor elsewhere than on macOS an ancestor, which may adopt them too (subreaper)."""
            seen = set()
            while p in rows and p not in seen:
                seen.add(p)
                p = rows[p]["ppid"]
                if p in before:
                    return p not in ("0", "1") and (sys.platform == "darwin" or p not in spare)
            return False

        hits = set()
        for p, r in rows.items():
            if p in spare or r["ppid"] == me:
                continue
            cwd = r["cwd"]
            if (a.scratch in r["text"] or (a.pgid and r["pgid"] == a.pgid)
                    or (a.sid and a.sid != my_sid and r["sid"] == a.sid)
                    or (p not in before and (cwd == a.top or inside(cwd, a.top)) and not callers(p))):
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
    for line in text.split("\n"):           # not splitlines(): U+2028 and the like are part of a path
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
    own = own_repo(a.top)
    bad = [p for p in files if sensitive(p, own)]
    if bad:
        print(f"task touched a sensitive path: {', '.join(bad[:5])}")
        return 3
    outside = [p for p in files if not any(fnmatch.fnmatchcase(p, g) for g in a.allow)]
    if outside:
        print(f"task changed paths outside --allow: {', '.join(outside[:5])}")
        return 3
    return 0


TOOLS = ("node", "npm", "npx", "pnpm", "corepack", "yarn", "bun", "deno", "python3", "cargo", "rustc", "git")
SYSTEM = ("/usr/", "/bin/", "/sbin/", "/System/", "/Library/Apple/")
NODE_CACHES = (".vite", ".vitest", ".cache")
LINKS_MARK = ".dev-codex-links"
# Folders under $HOME that collect unrelated apps' data (keys, databases): never granted as a whole.
COLLECTORS = (".local", ".local/share", ".local/lib", ".local/state", "Library", "Library/Application Support",
              ".config", ".cache")


def system_dir(r):
    """Readable under :minimal already; /usr/local is not (a prefix of its own, DEV_CODEX_PREFIXES)."""
    return (r in ("/bin", "/sbin") or r.startswith(SYSTEM)) and not (r == "/usr/local" or inside(r, "/usr/local"))


def unsafe(d, home, blocked):
    """A dir that must never become readable: /, $HOME or above it, a folder directly in $HOME (~/X holds
    more than one tool) or a collector (~/.local/share), a repo, a credential folder."""
    if d == "/" or d == home or inside(home, d):
        return True
    if inside(d, home):
        rel = os.path.relpath(d, home)
        if rel.count(os.sep) < 1 or rel in COLLECTORS:
            return True
    return any(d == b or inside(d, b) or inside(b, d) or under(d, b) for b in blocked)


def collected(d, home):
    """A folder directly in a collector (~/.local/bin, ~/.local/share/fnm, ~/Library/pnpm): one manager's or
    many tools' home, with more in it than the tool."""
    return inside(d, home) and os.path.dirname(os.path.relpath(d, home)) in COLLECTORS


def cmd_toolchain(a):
    """`read <dir>` per toolchain prefix (node, pnpm, python3 ... as found on --path, resolved through
    symlinks: ~/.local/bin/node lands in its install dir), `bin <dir>` per real bin dir, `file <tool> <file>`
    per tool whose folder is shared (in $HOME directly, a collector or a folder directly in one: only the
    file is granted, the caller puts a link to it on PATH) and `skip <tool> <dir>` per tool that cannot be
    granted at all (in a repo or credential folder)."""
    home = os.path.realpath(a.home)
    blocked = [os.path.realpath(b) for b in a.block]
    seen, reads = set(), []
    for tool in TOOLS:
        found = shutil.which(tool, path=a.path)
        if not found:
            continue
        real = os.path.realpath(found)
        d = os.path.dirname(real)
        if ctrl(found) or ctrl(real):
            print(f"skip {tool} (a control character in its path)")
            continue
        if system_dir(d):
            continue                    # readable already (:minimal)
        prefix = os.path.dirname(d) if os.path.basename(d) == "bin" else d
        if unsafe(prefix, home, blocked) or collected(prefix, home):
            if any(real == b or inside(real, b) or under(real, b) for b in blocked) or not os.path.isfile(real):
                print(f"skip {tool} {d}")       # the prompt names it: no chasing a missing tool
            elif f"file {tool}" not in seen:
                seen.add(f"file {tool}")
                print(f"file {tool} {real}")
            continue
        lines = [] if any(prefix == r or inside(prefix, r) for r in reads) else [f"read {prefix}"]
        reads += [prefix] if lines else []
        if os.path.basename(real) == tool and os.path.basename(d) == "bin":   # its bin dir may stand in for a symlink dir
            lines.append(f"bin {d}")
        for line in lines:
            if line not in seen:
                seen.add(line)
                print(line)
    return 0


def cmd_sandbox_path(a):
    """The PATH Codex's shells get: --front first, then each entry of --path that lies under a
    readable grant or a system dir. A denied PATH entry makes execvp fail with EPERM before it
    reaches the next one (node's spawn, git from vitest), so it is dropped, never just appended.
    The system dirs always close it, so the shells never get an empty PATH."""
    ok = [os.path.realpath(r) for r in a.readable]
    out = []
    for e in a.front + a.path.split(os.pathsep) + ["/usr/bin", "/bin", "/usr/sbin", "/sbin"]:
        if not e or not os.path.isabs(e):
            continue
        r = os.path.realpath(e)
        if (system_dir(r) or any(r == g or inside(r, g) for g in ok)) and r not in out:
            out.append(r)
    print(os.pathsep.join(out))
    return 0


def link_entry(src, dest, main, top):
    """Scoped dirs (@scope/) are walked one level so their workspace links get remapped too."""
    if os.path.basename(src).startswith("@") and os.path.isdir(src) and not os.path.islink(src):
        os.mkdir(dest)
        for entry in sorted(os.listdir(src)):
            link_entry(os.path.join(src, entry), os.path.join(dest, entry), main, top)
        return
    target = os.path.realpath(src)
    if inside(target, main) and "node_modules" not in os.path.relpath(target, main).split(os.sep):
        twin = os.path.join(top, os.path.relpath(target, main))
        if os.path.exists(twin):
            target = twin
    os.symlink(target, dest, target_is_directory=os.path.isdir(target))


def pnpm_workspace_targets(src, main, top):
    """Workspace packages that node_modules/.pnpm links to (hoisted `.pnpm/node_modules/<pkg>` or a package's
    own `.pnpm/<pkg>@<v>/node_modules/<dep>`): dirs in the main checkout outside any node_modules. Node resolves
    a dependency through its real path, so these links reach the main checkout from the worktree too."""
    found = set()
    store = os.path.join(src, ".pnpm")

    def scan(nm):
        try:
            entries = os.listdir(nm)
        except OSError:
            return
        for e in entries:
            p = os.path.join(nm, e)
            if e.startswith("@") and os.path.isdir(p) and not os.path.islink(p):
                scan(p)
            elif os.path.islink(p):
                t = os.path.realpath(p)
                rel = os.path.relpath(t, main)
                if (inside(t, main) and not inside(t, top) and t != top and os.path.isdir(t)
                        and "node_modules" not in rel.split(os.sep) and rel.split(os.sep)[0] != ".git"):
                    found.add(t)
    if os.path.isdir(store) and not os.path.islink(store):
        scan(os.path.join(store, "node_modules"))
        with contextlib.suppress(OSError):
            for e in os.listdir(store):
                if e != "node_modules":
                    scan(os.path.join(store, e, "node_modules"))
    return sorted(found)


def ctrl(path):
    """A control character (newline and the like) in a path: such a path is never passed on, as one could
    forge a record of its own in the shell that reads them."""
    return any(ord(c) < 32 or ord(c) == 127 for c in path)


def record(kind, path):
    """One NUL-terminated `<kind> <path>` record for codex-build.sh (`read -d ''`)."""
    sys.stdout.buffer.write(os.fsencode(f"{kind} {path}") + b"\0")
    sys.stdout.flush()


MAX_DENIES = 500


def git_main(main, *args):
    """git in the main checkout, blind to the caller's GIT_* settings, hooks and global config; stdout or None."""
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    env.update(GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL="/dev/null", GIT_LITERAL_PATHSPECS="1")
    try:
        return subprocess.run(["git", "-C", main, "-c", "core.fsmonitor=", "-c", "core.hooksPath=/dev/null", *args],
                              env=env, capture_output=True, check=True, timeout=60).stdout
    except (OSError, subprocess.SubprocessError):
        return None


def untracked(main, pkg):
    """What to deny in a package dir of the main checkout: its untracked paths (ignored ones too: .env, build
    output; an untracked dir once) except node_modules, and tracked files git is told to ignore (skip-worktree,
    assume-unchanged: local edits); a nested repo in it is untracked, so denied whole, and the `.git` of one made
    over tracked files is denied (git lists neither). None if git or the walk cannot tell
    or the dir is not plain main-repo content (in a nested repo, in or holding a submodule: git lists nothing
    in there)."""
    rel = os.path.relpath(pkg, main)
    top = git_main(pkg, "rev-parse", "--show-toplevel")
    staged = git_main(main, "ls-files", "-z", "-s", "--", rel)
    out = git_main(main, "ls-files", "-z", "--others", "--directory", "--", rel)
    flagged = git_main(main, "ls-files", "-z", "-v", "--", rel)
    if None in (top, staged, out, flagged) or os.path.realpath(os.fsdecode(top.strip())) != main:
        return None
    if any(x.startswith(b"160000 ") for x in staged.split(b"\0")):
        return None                                  # a submodule in it
    paths = [os.fsdecode(x).rstrip("/") for x in out.split(b"\0") if x]
    paths += [os.fsdecode(x[2:]) for x in flagged.split(b"\0") if x[:2] in (b"S ",) or x[:1].islower()]
    deny = [os.path.join(main, x) for x in paths if os.path.basename(x) != "node_modules"]
    # git never lists a `.git` entry: a repo made over tracked files keeps one in a folder git walks into.
    skip, broken = set(deny), []
    for d, dirs, files in os.walk(pkg, onerror=broken.append):
        deny += [os.path.join(d, x) for x in dirs + files if x.lower() == ".git" and os.path.join(d, x) not in skip]
        dirs[:] = [x for x in dirs if x.lower() != ".git" and x != "node_modules" and os.path.join(d, x) not in skip]
    return None if broken else deny


def cmd_link_deps(a):
    """For a linked worktree without any node_modules of its own: each node_modules of the main checkout
    (not nested in another) whose worktree twin is missing and git-ignored becomes a real directory there
    whose entries link to the main checkout's (caches stay the worktree's own). A workspace package link
    (target in the main checkout outside any node_modules) points at the worktree's copy instead, so
    tests import the code under change. Prints `read <dir>` per linked main node_modules (all records
    NUL-terminated; a path with a control character is skipped); --made gets
    each created dir (NUL-separated) as soon as it exists, for the cleanup, which removes them again.
    Each created dir holds a marker file; one a killed run left behind (marked, or still empty) is
    removed first, also when another one is an install of its own. A dir that fails to fill is removed
    and skipped: linking is a convenience, never a reason to lose the build. A workspace package that
    node_modules/.pnpm links to (a dependency reaches it through its real path, the main checkout's) is
    printed as `read <dir>`, each untracked path in it (ignored ones too) as `deny <path>`, its own
    node_modules excepted; one git does not track is skipped."""
    main, top = os.path.realpath(a.main), os.path.realpath(a.top)
    plan, own = [], False
    # Unreadable folders are skipped; only folders the worktree has too are entered, so build output
    # and data dirs are not walked.
    for d, dirs, _ in os.walk(main, onerror=lambda e: None):
        rel = os.path.relpath(d, main)
        if d == main:
            dirs[:] = [x for x in dirs if x not in (".git", ".worktrees")]
        if "node_modules" in dirs and not os.path.islink(os.path.join(d, "node_modules")):
            dest = os.path.normpath(os.path.join(top, rel, "node_modules"))
            plan.append((os.path.join(d, "node_modules"), dest))
        dirs[:] = sorted(x for x in dirs if x != "node_modules" and not x.startswith(".") and x != "target"
                         and os.path.isdir(os.path.join(top, rel, x)))

    def leftover(dest):
        try:
            return (os.path.isdir(dest) and not os.path.islink(dest) and os.path.realpath(dest) == dest
                    and (os.path.isfile(os.path.join(dest, LINKS_MARK)) or not os.listdir(dest)))
        except OSError:
            return False

    for _, dest in plan:
        if leftover(dest) and under(os.path.dirname(dest), top) and inside(dest, top):
            shutil.rmtree(dest, ignore_errors=True)
        if os.path.lexists(dest):
            own = True                  # the worktree has an install of its own: mix nothing in
    if own:
        return 0
    linked = []
    with open(a.made, "wb") as made:
        for src, dest in plan:
            reldest = os.path.relpath(dest, top)
            parent = os.path.dirname(dest)
            if ctrl(os.path.realpath(src)) or ctrl(dest):
                print(f"skip {reldest!r}: a control character in its path", file=sys.stderr)
            elif (os.path.isdir(parent) and os.path.realpath(parent) == parent and under(parent, top)
                    and inside(dest, top)
                    and git(a, "check-ignore", "-q", "--no-index", reldest + "/") is not None):
                try:
                    os.mkdir(dest)
                    made.write(reldest.encode("utf-8", "surrogateescape") + b"\0"); made.flush()
                    if os.environ.get("DEV_CODEX_LINK_FAIL"):
                        raise SystemExit("link-deps: failing on purpose (DEV_CODEX_LINK_FAIL, tests)")
                    open(os.path.join(dest, LINKS_MARK), "w").close()
                    for entry in sorted(os.listdir(src)):
                        if entry not in NODE_CACHES:
                            link_entry(os.path.join(src, entry), os.path.join(dest, entry), main, top)
                except OSError as exc:
                    shutil.rmtree(dest, ignore_errors=True)
                    print(f"skip {reldest}: {exc.strerror or exc}", file=sys.stderr)
                    continue
                record("read", os.path.realpath(src))
                linked.append(src)
    # Workspace packages reached through .pnpm stay the main checkout's: readable, but only what git tracks
    # there (and their node_modules); every untracked path in them (.env, build output) is denied.
    pkgs = {pkg: untracked(main, pkg) for pkg in sorted({t for src in linked
                                                          for t in pnpm_workspace_targets(src, main, top)})}
    every = [p for d in pkgs.values() if d for p in d]
    for pkg, deny in pkgs.items():
        why = ("not plain tracked content" if deny is None or any(pkg == p or inside(pkg, p) for p in every)
               else "a control character in a path in it" if ctrl(pkg) or any(ctrl(p) for p in deny)
               else f"too many untracked paths to deny (over {MAX_DENIES})" if len(deny) > MAX_DENIES else None)
        if why:                                      # a deny it cannot pass on safely: no grant at all
            print(f"skip {os.path.relpath(pkg, main)!r}: {why}", file=sys.stderr)
            continue
        for p in deny:
            record("deny", p)
        record("read", pkg)
    return 0


def main():
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("toolchain"); s.add_argument("--home", required=True); s.add_argument("--path", required=True)
    s.add_argument("--block", action="append", default=[])
    s = sub.add_parser("sandbox-path"); s.add_argument("--path", required=True)
    s.add_argument("--front", action="append", default=[]); s.add_argument("--readable", action="append", default=[])
    s = sub.add_parser("link-deps"); s.add_argument("--top", required=True); s.add_argument("--gitdir", required=True)
    s.add_argument("--main", required=True); s.add_argument("--made", required=True)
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
    s = sub.add_parser("scope"); s.add_argument("--report", required=True); s.add_argument("--top", default="")
    s.add_argument("--allow", action="append", required=True)
    a = ap.parse_args()
    try:
        return {"env-targets": cmd_env_targets, "snapshot": cmd_snapshot, "analyze": cmd_analyze,
                "remove": cmd_remove, "refdiff": cmd_refdiff, "sweep": cmd_sweep,
                "scope": cmd_scope, "toolchain": cmd_toolchain, "sandbox-path": cmd_sandbox_path,
                "link-deps": cmd_link_deps}[a.cmd](a)
    except CheckFailed as e:
        print(show(str(e)))
        return 4


if __name__ == "__main__":
    sys.exit(main())
