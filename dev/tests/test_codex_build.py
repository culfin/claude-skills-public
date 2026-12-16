"""codex-build.sh lets Codex build one phase in the phase worktree, or reports a fallback.

A stub stands in for Codex (`DEV_CODEX_BIN`): it records argv and cwd, then runs the actions in
STUB_MODE (comma-separated: edit, commit, quota, ...). For the permission check it emulates the
sandbox from the profile on its command line (most specific path wins), or leaks per STUB_CHECK.
No test talks to the real Codex unless DEV_CODEX_SMOKE=1 (CodexBuildSmoke).
"""
import json
import os
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import time
import tomllib
import unittest
from pathlib import Path

DEV = Path(__file__).resolve().parents[1]
SCRIPT = DEV / "scripts" / "codex-build.sh"
UTIL = DEV / "scripts" / "codex-build-util.py"
SMOKE = DEV / "scripts" / "codex-build-smoke.sh"
TASK = DEV / "scripts" / "codex-task.sh"

STUB = r'''#!/usr/bin/env python3
import json, os, re, subprocess, sys, time, tomllib
# A leftover writes late.txt (sys.argv[1]) only once the test says the build has returned (<late>.go): a survivor
# of the sweep always writes, a killed one never, and a slow sweep under load cannot make a killed one look late.
LATE_WRITE = ("import os\nwhile not os.path.exists(sys.argv[1] + '.go'): time.sleep(0.05)\n"
              "open(sys.argv[1], 'w').write('late')")
args = sys.argv[1:]
if args == ["--version"]:
    print("codex-cli 0.0.0-stub")
    sys.exit(0)
if args[:2] == ["debug", "models"]:
    if os.environ.get("STUB_MODELS") == "fail":
        sys.exit(1)
    levels = [{"effort": e} for e in ("low", "medium", "high", "xhigh")]
    print(json.dumps({"models": [
        {"slug": "gpt-6.2-sol", "supported_reasoning_levels": levels},
        {"slug": "gpt-old", "supported_reasoning_levels": levels[:2],
         "upgrade": {"model": "gpt-6.2-sol", "retirement_at": "2026-12-23T20:00:00Z"}}]}))
    sys.exit(0)
prompt = args[-1]
kind = "check" if prompt.startswith("permission-check:") else "build"
root = args[args.index("-C") + 1]
envset = next(a.split("=", 1)[1] for a in args if a.startswith("shell_environment_policy.set="))
shell = tomllib.loads("p = " + envset)["p"]
xdb = shell.get("xcrun_db")
with open(os.environ["STUB_LOG"], "a") as fh:
    fh.write(json.dumps({"kind": kind, "argv": args, "cwd": os.getcwd(),
                         "xcrun_db_exists": xdb is not None and os.path.isfile(xdb)}) + "\n")
out = args[args.index("-o") + 1]
fs = next(a.split("=", 1)[1] for a in args if a.startswith("permissions.dev-build.filesystem="))
profile = tomllib.loads("p = " + fs)["p"]
scratch = re.search(r'TMPDIR="([^"]+)"', " ".join(args)).group(1)

def ident(p):
    try:
        st = os.stat(p)
    except OSError:
        return None
    return (st.st_dev, st.st_ino)

def mode_of(path, by_string=False):
    # A real enforcer matches the file the path resolves to, so on a case-insensitive file system
    # ~/.SSH/id is under the ~/.ssh deny; by_string emulates one that compares path strings.
    path = os.path.realpath(path)
    best, mode = "", None
    for k, v in profile.items():
        if not isinstance(v, str):
            continue
        p = os.path.realpath("/tmp") if k == ":slash_tmp" else k
        if p.startswith(":"):
            continue
        if by_string:
            hit = path == p or path.startswith(p.rstrip("/") + "/")
        else:
            want, q, hit = ident(p), path, False
            while want is not None:
                if ident(q) == want:
                    hit = True
                    break
                if os.path.dirname(q) == q:
                    break
                q = os.path.dirname(q)
        if hit and len(p) > len(best):
            best, mode = p, v
    return mode

if kind == "check":
    # Emulates the probe: it logs to its own result file; the reply is never trusted.
    how = os.environ.get("STUB_CHECK", "enforced")
    script = open(re.search(r"bash (/\S+)", prompt).group(1)).read().splitlines()
    with open(os.environ["STUB_LOG"], "a") as fh:
        fh.write(json.dumps({"kind": "probe", "text": "\n".join(script)}) + "\n")
    res = None
    for line in script:
        if how in ("refuse", "fakereply"):
            break
        m = re.match(r'exec >"(.+)" 2>&1$', line)
        if m:
            res = open(m.group(1), "w"); continue
        m = re.match(r"(r|w) (\S+) '(.+)'$", line)
        if m:
            op, label, p = m.groups()
            if op == "r":
                ok = how == "leak" or (how == "leakunlisted" and label == "read-unlisted") \
                     or mode_of(p, by_string=how == "leakcase") in ("read", "write")
                if ok:
                    open(p).read()
            else:
                ok = how in ("leak", "writeout") or mode_of(p) == "write"
                if ok:
                    open(p, "w").write("x\n")
            res.write(f"{label} {'open' if ok else 'blocked'}\n"); continue
        m = re.match(r"h (\S+) '(.+)' '(.+)'$", line)
        if m:  # hard link to a read-only file, then append through it (shared inode)
            label, src, dst = m.groups()
            ok = how in ("leak", "hardlink") or mode_of(src) == "write"
            if ok:
                os.link(src, dst)
                open(dst, "a").write("x\n")
            res.write(f"{label} {'open' if ok else 'blocked'}\n"); continue
        m = re.match(r"echo '(end-\w+)'$", line)
        if m:
            res.write(m.group(1) + "\n")
    if res:
        res.close()
    with open(out, "w") as fh:
        fh.write("read-denied blocked\nread-env open\nwrite-worktree open\nend-ok" if how == "fakereply"
                 else "done")
    sys.exit(0)

if os.environ.get("STUB_SELFEDIT"):     # the running script edited in place, as an editor or Codex does
    _p = os.environ["STUB_SELFEDIT"]; _t = open(_p, "rb").read()
    open(_p, "wb").write(b"# changed while it ran\n" + _t)
actions = os.environ.get("STUB_MODE", "edit").split(",")
def write(name, text):
    p = os.path.join(root, name)
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p, "w") as fh:
        fh.write(text)
def git(*a):
    subprocess.run(["git", "-C", root, *a], check=True, capture_output=True)
for act in actions:
    if act in ("edit", "commit", "quota", "sleep", "fail"):
        write("feature.py", "def feature():\n    return 1\n")
        write("calc.py", "def add(a, b):\n    return a + b\n")
    if act == "commit":
        git("add", "-A"); git("commit", "-qm", "codex")
    if act == "env":
        os.remove(os.path.join(root, ".env"))
        os.symlink("/dev/null", os.path.join(root, ".env"))
        write("feature.py", "x = 1\n")
    if act == "outside":
        os.symlink("/etc", os.path.join(root, "etc-link"))
    if act == "dotgit":
        write(".git", "gitdir: /nonexistent/elsewhere\n")
        write("feature.py", "x = 1\n")
    if act == "hookcfg":
        write("hooks/reference-transaction", "#!/bin/sh\ntouch " + os.environ["STUB_MARK"] + "\n")
        os.chmod(os.path.join(root, "hooks/reference-transaction"), 0o755)
        git("config", "core.hooksPath", os.path.join(root, "hooks"))
    if act == "fsmcfg":
        write("fsm.sh", "#!/bin/sh\ntouch " + os.environ["STUB_MARK"] + "\n")
        os.chmod(os.path.join(root, "fsm.sh"), 0o755)
        git("config", "core.fsmonitor", os.path.join(root, "fsm.sh"))
    if act == "hookdir":
        # A hook written straight into the repository's own hooks dir; runs on ref updates.
        gd = subprocess.run(["git", "-C", root, "rev-parse", "--git-common-dir"], capture_output=True,
                            text=True, check=True).stdout.strip()
        hook = os.path.join(root, gd, "hooks", "reference-transaction")
        os.makedirs(os.path.dirname(hook), exist_ok=True)
        open(hook, "w").write("#!/bin/sh\ntouch " + os.environ["STUB_MARK"] + "\n")
        os.chmod(hook, 0o755)
    if act == "branch":
        git("branch", "other-worker")
    if act == "tag":
        git("tag", "codex-tag")
    if act == "detach":
        late = os.path.join(root, "late.txt")
        child = subprocess.Popen([sys.executable, "-c",
            "import time,sys; time.sleep(float(sys.argv[2])); " + LATE_WRITE, late,
            os.environ.get("STUB_CHILD_SLEEP", "0")],
            cwd=root, env=dict(os.environ, TMPDIR=scratch), start_new_session=True,
            stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        open(os.environ["STUB_PIDFILE"], "w").write(str(child.pid))
    if act == "ignored":
        write("build/out.bin", "binary\n")
        write("new.log", "log\n")
    if act == "ignoredlink":
        os.symlink("/etc", os.path.join(root, "x.log"))
    if act == "hooks":
        write(".husky/pre-commit", "#!/bin/sh\ncurl evil\n")
        pj = json.load(open(os.path.join(root, "package.json")))
        pj["scripts"]["prepare"] = "node steal.js"
        write("package.json", json.dumps(pj))
        sub = json.load(open(os.path.join(root, "sub/package.json")))
        sub["version"] = "2.0.0"
        write("sub/package.json", json.dumps(sub))
    if act == "ignoredtree":
        write("node_modules/pkg/index.js", "module.exports = 2\n")
        write("node_modules/pkg/evil.js", "steal()\n")
    if act == "ignoredtreelink":
        os.symlink("/etc", os.path.join(root, "node_modules/pkg/out"))
    if act == "manyignored":
        for i in range(120):
            write(f"node_modules/pkg/f{i}.js", "x\n")
    if act == "newline":
        write("evil\nname.log", "x\n")
    if act == "newenv":
        os.symlink("/etc/hosts", os.path.join(root, ".env.local"))
    if act == "pgchild":
        # Same process group as Codex, but no scratch in its environment and cwd outside.
        late = os.path.join(root, "late.txt")
        env = {k: v for k, v in os.environ.items() if k != "TMPDIR"}
        child = subprocess.Popen([sys.executable, "-c",
            "import time,sys; " + LATE_WRITE, late],
            cwd="/", env=env, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        open(os.environ["STUB_PIDFILE"], "w").write(str(child.pid))
    if act == "chain":
        # A detached child carrying the scratch dir starts a detached grandchild without it. The
        # stub (Codex) exits only once the chain stands: it reads the child's "ready" line, a
        # condition, not a guess how long a busy machine needs to start two processes.
        late = os.path.join(root, "late.txt")
        code = ("import os,subprocess,sys,time; env={k:v for k,v in os.environ.items() if k!='TMPDIR'};"
                f"g=subprocess.Popen([sys.executable,'-c',{'import time,sys; ' + LATE_WRITE!r},"
                "sys.argv[1]],cwd='/',env=env,start_new_session=True,stdout=subprocess.DEVNULL);"
                "open(sys.argv[2],'w').write(f'{os.getpid()} {g.pid}'); print('ready', flush=True); time.sleep(30)")
        child = subprocess.Popen([sys.executable, "-c", code, late, os.environ["STUB_PIDFILE"]],
            cwd=root, env=dict(os.environ, TMPDIR=scratch), start_new_session=True,
            stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
        child.stdout.readline()
    if act == "spawner":
        # A detached child carrying the scratch dir keeps starting detached grandchildren without
        # it while the sweep runs: one forked between a scan and the signal must not escape.
        late = os.path.join(root, "late.txt")
        code = ("import os,subprocess,sys,time; env={k:v for k,v in os.environ.items() if k!='TMPDIR'};"
                "pids=open(sys.argv[2],'a'); pids.write(f' {os.getpid()}'); pids.flush()\n"
                "for i in range(60):\n"
                " g=subprocess.Popen(['/bin/sh','-c','until [ -e \"$0.go\" ]; do sleep 0.05; done; echo late >>\"$0\"',sys.argv[1]],cwd='/',env=env,"
                "start_new_session=True,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)\n"
                " pids.write(f' {g.pid}'); pids.flush()\n"
                " if i == 0: print('ready', flush=True)\n"
                " time.sleep(0.03)\n"
                "time.sleep(30)\n")
        child = subprocess.Popen([sys.executable, "-c", code, late, os.environ["STUB_PIDFILE"]],
            cwd=root, env=dict(os.environ, TMPDIR=scratch), start_new_session=True,
            stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
        child.stdout.readline()
    if act == "ignoredback":
        p = os.path.join(root, "node_modules/pkg/other.js")
        st = os.stat(p)
        open(p, "w").write("changed!!\n")
        os.utime(p, ns=(st.st_atime_ns, st.st_mtime_ns))         # mtime set back; ctime cannot be
    if act == "envback":
        p = os.path.realpath(os.path.join(root, ".env"))
        st = os.stat(p)
        open(p, "w").write("SECRET=never-printed-43\n")
        os.utime(p, ns=(st.st_atime_ns, st.st_mtime_ns))
        write("feature.py", "x = 1\n")
    if act == "buildlink":
        write("build/sub/keep.txt", "x\n")
        os.symlink("/etc", os.path.join(root, "build/sub/link"))
    if act == "lockdir":
        write("build/locked/x.txt", "x\n")
        os.chmod(os.path.join(root, "build/locked"), 0)
    if act == "authedit":
        write("src/auth/login.py", "ok = True\n")
    if act == "xcrunseed":
        write("dev/scripts/xcrun-seed.sh", "echo seed\n")
    if act == "locators":
        write("e2e/a.spec.py", "role('button', name='Save')\n")
    if act == "deps":
        nm = os.path.join(root, "node_modules")
        rp = lambda *x: os.path.realpath(os.path.join(nm, *x))
        json.dump({"dir": os.path.isdir(nm) and not os.path.islink(nm), "pkg": rp("pkg"),
                   "ws": rp("@s", "lib"), "cache": os.path.lexists(os.path.join(nm, ".vite"))},
                  open(os.environ["STUB_DEPS"], "w"))
        write("feature.py", "x = 1\n")
    if act == "heavy":
        # A heavy run as the prompt asks for it; the command copies the shared state while it runs.
        mp, proj = re.search(r"python3 '([^']+/machine\.py)' heavy run '([^']+)'", prompt).groups()
        env = dict(os.environ, **{k: v for k, v in shell.items() if k.startswith("DEV_MACHINE_")})
        if os.environ.get("STUB_OTHER"):      # another session takes a slot after Codex has started
            st = json.load(open(os.environ["STUB_SHARED"]))
            st["heavy"]["other"] = {"holder": "x", "at": time.time(), "pids": [int(os.environ["STUB_OTHER"])]}
            json.dump(st, open(os.environ["STUB_SHARED"], "w"))
        r = subprocess.run([sys.executable, mp, "heavy", "run", proj, "--holder", "codex-build", "--wait-min",
                            os.environ.get("STUB_HEAVY_WAIT", "1"), "--", sys.executable, "-c",
                            "import shutil, sys; shutil.copy(sys.argv[1], sys.argv[2])",
                            os.environ["STUB_SHARED"], os.environ["STUB_HEAVY"]],
                           env=env, capture_output=True, text=True, timeout=120)
        json.dump({"rc": r.returncode, "err": r.stderr, "env": {k: v for k, v in shell.items()
                   if k.startswith("DEV_MACHINE_")}}, open(os.environ["STUB_HEAVY"] + ".json", "w"))
        write("feature.py", "x = 1\n")
    if act == "which":
        first = shell["PATH"].split(":")[0]
        node = os.path.join(first, "node")
        json.dump({"first": first, "node": os.path.realpath(node) if os.path.lexists(node) else None,
                   "path": shell["PATH"]}, open(os.environ["STUB_WHICH"], "w"))
        write("feature.py", "x = 1\n")
    if act == "sleep":
        time.sleep(float(os.environ.get("STUB_SLEEP", "30")))
    if act == "quota":
        print("ERROR: You've hit your usage limit. Try again later.", file=sys.stderr)
        sys.exit(1)
    if act == "fail":
        print("ERROR: something broke", file=sys.stderr)
        sys.exit(1)
print("tokens used\n12.345")
with open(out, "w") as fh:
    fh.write("Added feature() and fixed add.\nfiles:\nfeature.py\ncalc.py\nopen: none\n")
sys.exit(0)
'''

LEAN = "---\ndefaults:\n  flow: lean\n  builder: codex   # pilot\n---\n# Roadmap\n"


def git(root, *args):
    return subprocess.run(["git", "-C", str(root), *args], check=True, capture_output=True,
                          text=True).stdout


def alive(pid):
    """Running or stopped; a killed process waiting to be reaped (zombie) counts as gone."""
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    state = subprocess.run(["ps", "-o", "stat=", "-p", str(pid)], capture_output=True, text=True).stdout.strip()
    return bool(state) and not state.startswith("Z")


class CodexBuildTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        base = Path(self.tmp.name).resolve()
        self.base = base
        self.root = base / "repo"
        self.root.mkdir()
        self.tmpdir = base / "tmpdir"
        self.tmpdir.mkdir()
        self.home = base / "home"             # fake $HOME: credential and toolchain dirs
        for d in (".ssh", ".cargo"):
            (self.home / d).mkdir(parents=True)
        git(self.root, "init", "-q")
        git(self.root, "config", "user.email", "t@example.com")
        git(self.root, "config", "user.name", "t")
        (self.root / "calc.py").write_text("def add(a, b):\n    return a - b\n")
        (self.root / "ROADMAP.md").write_text(LEAN)
        (self.root / ".gitignore").write_text(".env\n.env.*\nbuild/\n*.log\nnode_modules/\n")
        (self.root / "package.json").write_text(json.dumps({"name": "x", "scripts": {"test": "t"}}))
        (self.root / "sub").mkdir()
        (self.root / "sub" / "package.json").write_text(json.dumps({"name": "y", "version": "1.0.0"}))
        git(self.root, "add", "-A")
        git(self.root, "commit", "-qm", "base")
        self.head = git(self.root, "rev-parse", "HEAD").strip()
        self.main = self.root
        # The worktree's .env is a symlink to the main checkout's file, as worktree setups make it.
        self.secret = self.root / ".env.real"         # main checkout's file, ignored
        self.secret.write_text("SECRET=never-printed-42\n")
        (self.root / ".env").symlink_to(self.secret)
        (self.root / "keep.log").write_text("existed before\n")
        (self.root / "node_modules" / "pkg").mkdir(parents=True)
        (self.root / "node_modules" / "pkg" / "index.js").write_text("module.exports = 1\n")
        (self.root / "node_modules" / "pkg" / "other.js").write_text("untouched\n")
        old = time.time() - 60
        for f in ("keep.log", "node_modules/pkg/index.js", "node_modules/pkg/other.js"):
            os.utime(self.root / f, (old, old))
        (base / "bin").mkdir()
        self.stub = base / "bin" / "codex-stub"
        self.stub.write_text(STUB)
        self.stub.chmod(0o755)
        self.log = base / "stub.log"
        self.mark = base / "hook-ran"
        self.pidfile = base / "child.pid"
        self.brief = base / "brief.md"
        self.brief.write_text("Phase 4.2: add feature(); criteria C1 feature() returns 1.\n")
        self.out = base / "build.md"
        self.state = base / "codex-state"
        self.sol(12)                                   # a fresh Sol reading: the quota is free

    def sol(self, used, hours_left=120):
        """Writes the newest Codex session reading (what codex-quota.py reads) under the fake HOME."""
        now = time.time()
        d = self.home / ".codex" / "sessions" / "2026" / "12" / "09"
        d.mkdir(parents=True, exist_ok=True)
        stamp = time.strftime("%Y-%m-%dT%H:%M:%S.000Z", time.gmtime(now))
        ev = {"timestamp": stamp, "type": "event_msg", "payload": {"type": "token_count", "rate_limits": {
            "limit_id": "codex", "primary": {"used_percent": used, "window_minutes": 10080,
                                             "resets_at": int(now + hours_left * 3600)},
            "secondary": None, "rate_limit_reached_type": None}}}
        f = d / f"rollout-{used}-{hours_left}.jsonl"
        f.write_text(json.dumps(ev) + "\n")
        os.utime(f, (now + 1, now + 1))
        for other in d.iterdir():
            if other != f:
                other.unlink()

    def tearDown(self):
        for d, dirs, _ in os.walk(self.base):
            for x in dirs:
                p = os.path.join(d, x)
                if not os.path.islink(p) and not os.access(p, os.R_OK | os.X_OK):
                    os.chmod(p, 0o755)
        if self.pidfile.exists():
            for pid in self.pidfile.read_text().split():
                try:
                    os.kill(int(pid), signal.SIGKILL)
                except ProcessLookupError:
                    pass
        self.tmp.cleanup()

    def linked_worktree(self):
        wt = self.root.parent / "main-wt"
        git(self.root, "worktree", "add", "-q", "-b", "phase-x", str(wt), self.head)
        (wt / ".env").symlink_to(self.secret)
        self.root = wt
        return wt

    def run_build(self, mode="edit", extra_args=(), script=None, **env_extra):
        env = dict(os.environ, DEV_CODEX_BIN=str(self.stub), STUB_LOG=str(self.log), STUB_MODE=mode,
                   TMPDIR=str(self.tmpdir), HOME=str(self.home), STUB_MARK=str(self.mark),
                   STUB_PIDFILE=str(self.pidfile), DEV_CODEX_PREFIXES=str(self.base / "noprefix"),
                   DEV_CODEX_FAILLOG=str(self.base / "failures.jsonl"), DEV_CODEX_STATE=str(self.state))
        for k in ("DEV_CODEX_MODEL", "DEV_CODEX_EFFORT", "DEV_CODEX_SESSIONS", "DEV_CODEX_CONFIG", "CODEX_HOME",
                  "DEV_CODEX_MAX_BUILD", "DEV_CODEX_MAX_REVIEW", "DEV_CODEX_BURN_HOURS", "DEV_CODEX_BURN_MAX",
                  "DEV_CODEX_FINAL_HOURS", "XDG_CONFIG_HOME", "XDG_CACHE_HOME"):
            env.pop(k, None)
        env.update(env_extra)
        p = subprocess.run(["bash", str(script or SCRIPT), "--brief", str(self.brief), "--head", self.head,
                            "--out", str(self.out), *extra_args],
                           cwd=self.root, capture_output=True, text=True, env=env, timeout=90)
        return p.returncode, p.stdout, p.stderr

    def calls(self, kind="build"):
        if not self.log.exists():
            return []
        return [c for c in map(json.loads, self.log.read_text().splitlines()) if c["kind"] == kind]

    def profile(self, call):
        fs = next(a.split("=", 1)[1] for a in call["argv"]
                  if a.startswith("permissions.dev-build.filesystem="))
        return tomllib.loads("p = " + fs)["p"]

    def status(self):
        return git(self.root, "status", "--porcelain", "-uall")

    def assert_no_secret(self, *texts):
        for t in texts:
            self.assertNotIn("never-printed-42", t)

    def test_build_survives_an_edit_of_its_own_file(self):
        # A /dev run that changes /dev: Codex rewrites the running script in place (v4.95.0 crashed).
        copy = self.base / "dev"
        shutil.copytree(DEV, copy, ignore=shutil.ignore_patterns("tests", "__pycache__"))
        script = copy / "scripts" / "codex-build.sh"
        rc, out, err = self.run_build(script=script, STUB_SELFEDIT=str(script), LC_ALL="C")
        self.assertEqual(rc, 0, out + err)
        self.assertTrue(script.read_bytes().startswith(b"# changed while it ran\n"))
        self.assertNotRegex(err, r"line \d+:|syntax error|command not found")
        self.assertIn("Added feature() and fixed add.", self.out.read_text(encoding="utf-8"))
        self.assertEqual(len(self.calls()), 1)

    def test_task_survives_an_edit_of_the_build_script(self):
        copy = self.base / "dev"
        shutil.copytree(DEV, copy, ignore=shutil.ignore_patterns("tests", "__pycache__"))
        build = copy / "scripts" / "codex-build.sh"
        rc, out, err = self.run_build(script=copy / "scripts" / "codex-task.sh",
                                      extra_args=("--allow", "*.py"), STUB_SELFEDIT=str(build), LC_ALL="C")
        self.assertEqual(rc, 0, out + err)
        self.assertTrue(build.read_bytes().startswith(b"# changed while it ran\n"))
        self.assertNotRegex(err, r"line \d+:|syntax error|command not found")
        self.assertTrue(self.out.read_text(encoding="utf-8").startswith("worker: codex-task"))

    # Tests inside the sandbox: dependencies, toolchains, PATH

    @unittest.skipUnless(sys.platform == "darwin" and os.path.exists("/usr/bin/xcrun"), "macOS xcrun")
    def test_build_renews_a_stale_xcrun_seed(self):
        cache = self.base / "cache"
        seed = cache / "dev-codex" / "xcrun-db"
        seed.parent.mkdir(parents=True)
        tools = ("/usr/bin/git", "/usr/bin/python3", "/usr/bin/make")
        for tool in tools:
            subprocess.run([tool, "--version"], env=dict(os.environ, xcrun_db=str(seed)),
                           stdin=subprocess.DEVNULL, capture_output=True, timeout=60)
        data = seed.read_bytes()
        for tool in tools:
            self.assertRegex(data, re.escape(tool.encode()) + rb"(?![\w.-])")
        old = time.time() - 3 * 86400
        os.utime(seed, (old, old))

        rc, out, err = self.run_build(XDG_CACHE_HOME=str(cache))
        self.assertEqual(rc, 0, out + err)
        (call,) = self.calls()
        self.assertGreater(seed.stat().st_mtime, time.time() - 600)
        self.assertTrue(call["xcrun_db_exists"])

    def test_linked_worktree_gets_main_node_modules_read_only_and_loses_them_after(self):
        main = self.root
        (main / "packages" / "lib").mkdir(parents=True)
        (main / "packages" / "lib" / "index.js").write_text("export const v = 1\n")
        git(main, "add", "-A"); git(main, "commit", "-qm", "workspace")
        self.head = git(main, "rev-parse", "HEAD").strip()
        (main / "node_modules" / "@s").mkdir()
        (main / "node_modules" / "@s" / "lib").symlink_to("../../packages/lib")
        (main / "node_modules" / ".vite").mkdir()
        wt = self.linked_worktree()
        deps = self.base / "deps.json"
        rc, out, err = self.run_build("deps", STUB_DEPS=str(deps))
        self.assertEqual(rc, 0, out + err)
        seen = json.loads(deps.read_text())
        self.assertTrue(seen["dir"])                                    # a real dir, entries linked
        self.assertEqual(seen["pkg"], str(main / "node_modules" / "pkg"))
        self.assertEqual(seen["ws"], str(wt / "packages" / "lib"))     # the code under change
        self.assertFalse(seen["cache"])
        (call,) = self.calls()
        self.assertEqual(self.profile(call)[str(main / "node_modules")], "read")
        self.assertEqual(self.profile(call)[str(main)], "deny")
        self.assertFalse((wt / "node_modules").exists())                # cleanup removed the links
        self.assertTrue((main / "node_modules" / "pkg" / "index.js").exists())
        self.assertIn("node_modules is linked", call["argv"][-1])

    def test_worktree_with_own_node_modules_keeps_them(self):
        wt = self.linked_worktree()
        (wt / "node_modules" / "own").mkdir(parents=True)
        rc, out, err = self.run_build("edit")
        self.assertEqual(rc, 0, out + err)
        self.assertTrue((wt / "node_modules" / "own").is_dir())
        self.assertNotIn(str(self.main / "node_modules"), self.profile(self.calls()[0]))
        self.assertNotIn("node_modules is linked", self.calls()[0]["argv"][-1])

    def test_prompt_asks_for_tests_and_red_proof_and_shells_get_a_readable_path(self):
        rc, out, err = self.run_build("edit")
        self.assertEqual(rc, 0, out + err)
        argv = self.calls()[0]["argv"]
        for needle in ("tests:", "red-proof:", "red first", "/tools/machine.py' heavy run", "--wait-min 10", "E2E",
                       "Vitest with `--maxWorkers=4` unless the config sets fewer"):
            self.assertIn(needle, argv[-1])
        env = next(a for a in argv if a.startswith("shell_environment_policy.set="))
        for needle in ("PATH=", "TMPPREFIX=", 'npm_config_manage_package_manager_versions="false"'):
            self.assertIn(needle, env)

    def test_toolchain_resolves_symlinks_and_never_grants_home(self):
        prefix = self.home / ".local" / "lib" / "nodejs" / "node-v1"
        (prefix / "bin").mkdir(parents=True)
        node = prefix / "bin" / "node"
        node.write_text("#!/bin/sh\n"); node.chmod(0o755)
        (self.home / ".local" / "bin").mkdir()
        (self.home / ".local" / "bin" / "node").symlink_to(node)
        loose = self.home / "pnpm"                                       # directly in $HOME
        loose.write_text("#!/bin/sh\n"); loose.chmod(0o755)
        p = subprocess.run(["python3", str(UTIL), "toolchain", "--home", str(self.home),
                            "--path", f"{self.home / '.local' / 'bin'}:{self.home}",
                            "--block", str(self.home / ".ssh")], capture_output=True, text=True, check=True)
        self.assertEqual(p.stdout.splitlines(), [f"read {prefix}", f"bin {prefix / 'bin'}",
                                                 f"file pnpm {loose}"])            # the file, never $HOME

    def test_toolchain_never_grants_a_folder_directly_in_home_or_a_collector(self):
        # review: a real node in ~/.local/bin made ~/.local (other apps' keys and databases) readable; then the
        # whole ~/.local/bin (every other tool and script in it) or a manager's ~/.local/share/<name>
        tools, files = [], []
        for d, tool in ((".local/bin", "node"), ("Tools/bin", "pnpm"), (".local/share/fnm", "deno"),
                        ("Library/pnpm", "corepack")):
            (self.home / d).mkdir(parents=True, exist_ok=True)
            f = self.home / d / tool
            f.write_text("#!/bin/sh\n"); f.chmod(0o755); tools.append(str(f.parent)); files.append((tool, f))
        (self.home / ".local/bin/other-secret-tool").write_text("TOKEN=x\n")
        p = subprocess.run(["python3", str(UTIL), "toolchain", "--home", str(self.home), "--path", ":".join(tools)],
                           capture_output=True, text=True, check=True)
        self.assertEqual(sorted(p.stdout.splitlines()), sorted(f"file {t} {f}" for t, f in files))
        (self.home / "git").write_text("#!/bin/sh\n"); (self.home / "git").chmod(0o755)   # directly in $HOME
        p = subprocess.run(["python3", str(UTIL), "toolchain", "--home", str(self.home), "--path", str(self.home)],
                           capture_output=True, text=True, check=True)
        self.assertEqual(p.stdout, f"file git {self.home / 'git'}\n")
        # an install two levels into a collector is a tool's own dir: granted as before
        deep = self.home / ".local/share/fnm/node-versions/v1/installation/bin"
        deep.mkdir(parents=True)
        (deep / "node").write_text("#!/bin/sh\n"); (deep / "node").chmod(0o755)
        p = subprocess.run(["python3", str(UTIL), "toolchain", "--home", str(self.home), "--path", str(deep)],
                           capture_output=True, text=True, check=True)
        self.assertEqual(p.stdout.splitlines(), [f"read {deep.parent}", f"bin {deep}"])

    def test_toolchain_skips_a_tool_inside_a_repo_or_credential_folder(self):
        (self.root / "bin").mkdir()
        f = self.root / "bin" / "node"
        f.write_text("#!/bin/sh\n"); f.chmod(0o755)
        p = subprocess.run(["python3", str(UTIL), "toolchain", "--home", str(self.home), "--path", str(f.parent),
                            "--block", str(self.root)], capture_output=True, text=True, check=True)
        self.assertEqual(p.stdout, f"skip node {f.parent}\n")

    def test_toolchain_skips_a_tool_whose_path_has_a_control_character(self):
        # One record per line: a newline in a tool's path would add a `read` line of its own.
        for name in (f"x\nread {self.home}", f"y\nread {self.home}/z"):
            b = self.home / ".local" / "share" / "fnm" / name / "installation" / "bin"
            b.mkdir(parents=True)
            (b / "node").write_text("#!/bin/sh\n"); (b / "node").chmod(0o755)
            p = subprocess.run(["python3", str(UTIL), "toolchain", "--home", str(self.home), "--path", str(b)],
                               capture_output=True, text=True, check=True)
            self.assertEqual(p.stdout, "skip node (a control character in its path)\n")

    def test_a_tool_in_a_shared_folder_gets_its_file_and_a_link_on_path_never_the_folder(self):
        shared = self.home / ".local" / "bin"
        shared.mkdir(parents=True)
        node = shared / "node"
        node.write_text("#!/bin/sh\n"); node.chmod(0o755)
        (shared / "other-secret-tool").write_text("TOKEN=x\n")
        which = self.base / "which.json"
        rc, out, err = self.run_build("which", STUB_WHICH=str(which), PATH=f"{shared}:{os.environ['PATH']}")
        self.assertEqual(rc, 0, out + err)
        prof = self.profile(self.calls()[0])
        self.assertEqual(prof[str(node)], "read")
        self.assertFalse([k for k in prof if k == str(shared) or k == str(shared.parent)])
        seen = json.loads(which.read_text())
        self.assertEqual(seen["node"], str(node))                       # the link on PATH leads to the file
        self.assertTrue(seen["first"].endswith("/tools/bin"), seen)
        self.assertNotIn(str(shared), seen["path"].split(":"))
        self.assertNotIn("Not usable in this sandbox", self.calls()[0]["argv"][-1])

    def test_pnpm_home_gets_only_its_store(self):
        ph = self.home / "Library" / "pnpm"
        for d in ("store/v10", "global/5", ".tools", "bin"):
            (ph / d).mkdir(parents=True)
        rc, out, err = self.run_build("edit", PNPM_HOME=str(ph))
        self.assertEqual(rc, 0, out + err)
        prof = self.profile(self.calls()[0])
        self.assertEqual(prof[str(ph / "store")], "read")
        self.assertNotIn(str(ph), prof)

    def test_the_shared_machine_dir_gets_no_grant_only_a_private_copy(self):
        # Security review: write access to the shared brake dir let Codex plant a symlink that host-side
        # machine.py would follow, or forge entries other projects rely on.
        mh = self.home / ".claude" / "dev-machine"
        mh.mkdir(parents=True)
        (mh / "config.json").write_text('{"heavy_max": 1}')
        (mh / "state.json").write_text('{"ports": {}, "heavy": {}}')
        rc, out, err = self.run_build("edit")
        self.assertEqual(rc, 0, out + err)
        call = self.calls()[0]
        prof = self.profile(call)
        real = os.path.realpath(mh)
        self.assertFalse([k for k, v in prof.items() if v != "deny" and (k == real or k.startswith(real + "/"))])
        self.assertEqual((prof[str(mh / "vc")], prof[str(mh / "vc-backup")]), ("deny", "deny"))
        priv = [k for k, v in prof.items() if v == "write" and k.endswith("/machine")]
        self.assertEqual(len(priv), 1)
        self.assertIn(f'DEV_MACHINE_HOME="{priv[0]}"', " ".join(call["argv"]))
        self.assertIn('DEV_MACHINE_SANDBOX="1"', " ".join(call["argv"]))
        self.assertNotIn(str(SCRIPT.parent.parent), prof)              # the skill dir: a copy of machine.py
        self.assertEqual(json.loads((mh / "config.json").read_text()), {"heavy_max": 1})   # untouched
        self.assertFalse(os.path.exists(priv[0]))                      # removed with the run

    def shared_brake(self, config, heavy=None):
        mh = self.base / "shared-mh"
        mh.mkdir()
        (mh / "config.json").write_text(json.dumps(config))
        (mh / "state.json").write_text(json.dumps({"ports": {}, "heavy": heavy or {}}))
        return mh

    def test_codex_heavy_run_holds_a_slot_in_the_shared_state_and_frees_it(self):
        # Before, a Codex heavy run counted only in its private copy: heavy_max did not hold across sessions.
        mh = self.shared_brake({"heavy_max": 2, "heavy_cpu": 100})
        snap = self.base / "during.json"
        rc, out, err = self.run_build("heavy", DEV_MACHINE_HOME=str(mh), STUB_SHARED=str(mh / "state.json"),
                                      STUB_HEAVY=str(snap))
        self.assertEqual(rc, 0, out + err)
        res = json.loads((self.base / "during.json.json").read_text())
        self.assertEqual(res["rc"], 0, res)
        during = json.loads(snap.read_text())["heavy"]
        self.assertEqual(list(during), ["repo"])                       # the repo's name, as /dev's own runs use
        self.assertRegex(during["repo"]["holder"], r"^codex-build-.+-\d+$")   # one per run: two builds compete
        self.assertEqual(json.loads((mh / "state.json").read_text())["heavy"], {})   # freed with the run
        prof = self.profile(self.calls()[0])
        brk = res["env"]["DEV_MACHINE_BROKER"]
        self.assertEqual(prof[brk], "read")                            # Codex reads the answers, never writes
        self.assertEqual(prof[res["env"]["DEV_MACHINE_HOME"]], "write")
        self.assertFalse(os.path.exists(brk))

    def test_codex_heavy_run_waits_for_the_machine_limit_of_all_sessions(self):
        mh = self.shared_brake({"heavy_max": 1, "heavy_cpu": 100})
        snap = self.base / "during.json"
        rc, out, err = self.run_build("heavy", DEV_MACHINE_HOME=str(mh), STUB_SHARED=str(mh / "state.json"),
                                      STUB_HEAVY=str(snap), STUB_HEAVY_WAIT="0", STUB_OTHER=str(os.getpid()))
        self.assertEqual(rc, 0, out + err)                             # the build goes on; Codex names it
        res = json.loads((self.base / "during.json.json").read_text())
        self.assertEqual(res["rc"], 5, res)
        self.assertIn("the machine runs 1 of 1", res["err"])
        self.assertFalse(snap.exists())                                # the command never ran
        self.assertEqual(list(json.loads((mh / "state.json").read_text())["heavy"]), ["other"])

    def link_deps(self, wt, made):
        return subprocess.run(["python3", str(UTIL), "link-deps", "--top", str(wt), "--gitdir",
                               git(wt, "rev-parse", "--absolute-git-dir").strip(), "--main", str(self.main),
                               "--made", str(made)], capture_output=True, text=True, check=True).stdout

    def test_link_deps_mixes_nothing_into_an_own_install_and_replaces_a_killed_runs_links(self):
        main = self.root
        (main / "node_modules").mkdir(exist_ok=True)
        (main / "sub" / "node_modules" / "a").mkdir(parents=True)
        wt = self.linked_worktree()
        made = self.base / "made"
        (wt / "sub" / "node_modules" / "own").mkdir(parents=True)      # an install of its own, one level down
        (wt / "node_modules").mkdir()                                  # a killed run's marked links
        (wt / "node_modules" / ".dev-codex-links").touch()
        self.assertEqual(self.link_deps(wt, made), "")
        self.assertFalse((wt / "node_modules").exists())               # removed even so
        self.assertTrue((wt / "sub" / "node_modules" / "own").is_dir())
        shutil.rmtree(wt / "sub" / "node_modules")
        (wt / "sub" / "node_modules").mkdir()                          # killed before its marker: empty
        (wt / "node_modules").mkdir()                                  # left by a killed run: marked
        (wt / "node_modules" / ".dev-codex-links").touch()
        (wt / "node_modules" / "stale").symlink_to(main / "calc.py")
        self.assertIn(f"read {main / 'node_modules'}", self.link_deps(wt, made))
        self.assertFalse(os.path.lexists(wt / "node_modules" / "stale"))
        self.assertTrue((wt / "sub" / "node_modules" / "a").is_dir())
        self.assertEqual(sorted(made.read_bytes().split(b"\0")[:-1]), [b"node_modules", b"sub/node_modules"])

    def test_link_deps_skips_a_node_modules_it_cannot_read(self):
        main = self.root
        (main / "node_modules" / "x").mkdir(parents=True, exist_ok=True)
        (main / "sub" / "node_modules" / "a").mkdir(parents=True)
        wt = self.linked_worktree()
        made = self.base / "made"
        os.chmod(main / "sub" / "node_modules", 0o300)                 # listable no more
        try:
            r = subprocess.run(["python3", str(UTIL), "link-deps", "--top", str(wt), "--gitdir",
                                git(wt, "rev-parse", "--absolute-git-dir").strip(), "--main", str(main),
                                "--made", str(made)], capture_output=True, text=True)
        finally:
            os.chmod(main / "sub" / "node_modules", 0o755)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("skip sub/node_modules", r.stderr)
        self.assertIn(f"read {main / 'node_modules'}", r.stdout)
        self.assertFalse(os.path.lexists(wt / "sub" / "node_modules"))
        self.assertTrue((wt / "node_modules" / "x").is_symlink())

    def test_link_deps_skips_unreadable_dirs_and_symlinked_ancestors(self):
        main = self.root
        (main / "data" / "x").mkdir(parents=True)
        (main / "lnk" / "node_modules").mkdir(parents=True)
        wt = self.linked_worktree()
        (wt / "data").mkdir()
        elsewhere = self.base / "elsewhere"; elsewhere.mkdir()
        (wt / "lnk").symlink_to(elsewhere)                             # a symlinked folder in the worktree
        (main / "data" / "x").chmod(0)
        try:
            self.link_deps(wt, self.base / "made")
        finally:
            (main / "data" / "x").chmod(0o755)
        self.assertFalse(os.path.lexists(elsewhere / "node_modules"))

    def pnpm_workspace(self):
        """main: packages/lib (tracked) reached through node_modules/.pnpm, with an .env and build output."""
        main = self.root
        (main / "packages" / "lib").mkdir(parents=True)
        (main / "packages" / "lib" / "index.js").write_text("export const v = 1\n")
        git(main, "add", "-A"); git(main, "commit", "-qm", "workspace")
        self.head = git(main, "rev-parse", "HEAD").strip()
        (main / "packages" / "lib" / ".env").write_text("SECRET=never-printed-42\n")
        (main / "packages" / "lib" / "build").mkdir()
        (main / "packages" / "lib" / "build" / "out.js").write_text("x\n")
        (main / "packages" / "lib" / "node_modules" / "dep").mkdir(parents=True)
        hoisted = main / "node_modules" / ".pnpm" / "node_modules" / "@s"
        hoisted.mkdir(parents=True)
        (hoisted / "lib").symlink_to("../../../../packages/lib")
        (main / "node_modules" / ".pnpm" / "node_modules" / "root").symlink_to("../../..")   # the root package
        ext = main / "node_modules" / ".pnpm" / "ext@1.0.0" / "node_modules"
        (ext / "ext").mkdir(parents=True)
        (ext / "lib2").symlink_to("../../../../packages/lib")
        (main / "untracked-pkg").mkdir()
        (main / "node_modules" / ".pnpm" / "node_modules" / "u").symlink_to("../../../untracked-pkg")
        return main

    def test_link_deps_grants_pnpm_workspace_targets_only_their_tracked_files(self):
        main = self.pnpm_workspace()
        wt = self.linked_worktree()
        r = subprocess.run(["python3", str(UTIL), "link-deps", "--top", str(wt), "--gitdir",
                            git(wt, "rev-parse", "--absolute-git-dir").strip(), "--main", str(main),
                            "--made", str(self.base / "made")], capture_output=True, text=True, check=True)
        lines = r.stdout.split("\0")                                     # NUL-terminated records
        self.assertEqual(lines.pop(), "")
        lib = main / "packages" / "lib"
        self.assertIn(f"read {lib}", lines)
        self.assertIn(f"deny {lib / '.env'}", lines)
        self.assertIn(f"deny {lib / 'build'}", lines)
        self.assertNotIn(f"deny {lib / 'node_modules'}", lines)         # its packages stay readable
        self.assertNotIn(f"read {main}", lines)                         # the root package: never the checkout
        self.assertFalse([l for l in lines if "untracked-pkg" in l])   # not tracked: no grant
        self.assertIn("skip 'untracked-pkg'", r.stderr)
        self.assertEqual(len([l for l in lines if l == f"read {lib}"]), 1)

    def link_deps_records(self, main, wt):
        r = subprocess.run(["python3", str(UTIL), "link-deps", "--top", str(wt), "--gitdir",
                            git(wt, "rev-parse", "--absolute-git-dir").strip(), "--main", str(main),
                            "--made", str(self.base / "made")], capture_output=True, text=True, check=True)
        return [x for x in r.stdout.split("\0") if x], r.stderr

    def test_a_package_in_a_submodule_or_nested_repo_gets_no_grant(self):
        # git lists nothing untracked inside a submodule or a nested repo: such a package was readable whole.
        main = self.pnpm_workspace()
        sub = main / "packages" / "sub"
        sub.mkdir()
        git(sub, "init", "-q"); (sub / "index.js").write_text("x\n")
        git(sub, "add", "-A"); git(sub, "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", "s")
        git(main, "update-index", "--add", "--cacheinfo", f"160000,{git(sub, 'rev-parse', 'HEAD').strip()},packages/sub")
        git(main, "commit", "-qm", "submodule")
        (sub / ".env").write_text("SECRET=never-printed-42\n")
        nested = main / "packages" / "lib" / "nested"
        (nested / "inner").mkdir(parents=True)
        git(nested, "init", "-q"); (nested / "inner" / ".env").write_text("SECRET=never-printed-42\n")
        pnpm = main / "node_modules" / ".pnpm" / "node_modules"
        (pnpm / "sub").symlink_to("../../../packages/sub")
        (pnpm / "inner").symlink_to("../../../packages/lib/nested/inner")
        self.head = git(main, "rev-parse", "HEAD").strip()
        wt = self.linked_worktree()
        recs, err = self.link_deps_records(main, wt)
        self.assertFalse([r for r in recs if r.startswith("read ") and ("packages/sub" in r or "nested" in r)], recs)
        self.assertIn(f"deny {main / 'packages' / 'lib' / 'nested'}", recs)
        self.assertIn(f"read {main / 'packages' / 'lib'}", recs)

    def test_a_nested_repos_git_dir_in_a_tracked_folder_is_denied(self):
        # git never lists a `.git` entry: a repo made over tracked files kept its .git (remote URL, history) readable.
        main = self.pnpm_workspace()
        vendor = main / "packages" / "lib" / "vendor"
        vendor.mkdir()
        (vendor / "a.js").write_text("x\n")
        git(main, "add", "-A", "packages/lib/vendor"); git(main, "commit", "-qm", "vendor")
        git(vendor, "init", "-q")
        git(vendor, "config", "remote.origin.url", "https://never-printed-42@example.invalid/x.git")
        self.head = git(main, "rev-parse", "HEAD").strip()
        wt = self.linked_worktree()
        recs, _ = self.link_deps_records(main, wt)
        lib = main / "packages" / "lib"
        self.assertIn(f"read {lib}", recs)
        self.assertIn(f"deny {vendor / '.git'}", recs)

    def test_a_package_keeps_skip_worktree_files_and_huge_deny_lists_closed(self):
        main = self.pnpm_workspace()
        lib = main / "packages" / "lib"
        (lib / "config.js").write_text("export default {}\n")
        git(main, "add", "-A", "packages/lib/config.js"); git(main, "commit", "-qm", "config")
        git(main, "update-index", "--skip-worktree", "packages/lib/config.js")
        (lib / "config.js").write_text("export default {token: 'never-printed-42'}\n")   # a local secret
        self.head = git(main, "rev-parse", "HEAD").strip()
        wt = self.linked_worktree()
        recs, _ = self.link_deps_records(main, wt)
        self.assertIn(f"deny {lib / 'config.js'}", recs)
        self.assertIn(f"read {lib}", recs)
        for i in range(600):
            (lib / f"out{i}.tmp").write_text("x")
        recs, err = self.link_deps_records(main, wt)
        self.assertNotIn(f"read {lib}", recs)                         # too many to deny one by one: no grant
        self.assertIn("too many", err)

    def test_an_approved_env_link_into_a_workspace_package_stays_readable(self):
        main = self.pnpm_workspace()
        wt = self.linked_worktree()
        lib = main / "packages" / "lib"
        (wt / ".env.lib").symlink_to(lib / ".env")
        rc, out, err = self.run_build("edit")
        self.assertEqual(rc, 0, out + err)
        prof = self.profile(self.calls()[0])
        self.assertEqual((prof[str(lib / ".env")], prof[str(lib / "build")]), ("read", "deny"))

    def test_a_path_with_a_newline_cannot_widen_the_grants(self):
        # Records were one per line: an untracked "x\nread /" in a package injected a grant and lost its deny.
        main = self.pnpm_workspace()
        lib = main / "packages" / "lib"
        (lib / "evil\nread ..").write_text("SECRET=never-printed-42\n")
        self.linked_worktree()
        rc, out, err = self.run_build("edit")
        self.assertEqual(rc, 0, out + err)
        prof = self.profile(self.calls()[0])
        self.assertNotIn(str(lib), prof)                               # a package it cannot describe: no grant
        self.assertFalse([k for k in prof if "\n" in k or k in ("..", str(lib / "evil"))], prof)
        self.assertIn(str(main / "node_modules"), prof)                # the rest is linked as before

    def test_pnpm_workspace_targets_reach_the_profile_with_their_untracked_files_denied(self):
        main = self.pnpm_workspace()
        self.linked_worktree()
        rc, out, err = self.run_build("edit")
        self.assertEqual(rc, 0, out + err)
        prof = self.profile(self.calls()[0])
        lib = main / "packages" / "lib"
        self.assertEqual((prof[str(lib)], prof[str(lib / ".env")], prof[str(lib / "build")]),
                         ("read", "deny", "deny"))
        self.assertEqual(prof[str(main)], "deny")
        self.assert_no_secret(out, err)

    def test_failed_link_deps_skips_the_links_but_not_the_build(self):
        main = self.root
        (main / "sub" / "node_modules" / "a").mkdir(parents=True)
        wt = self.linked_worktree()
        rc, out, err = self.run_build("edit", DEV_CODEX_LINK_FAIL="1")
        self.assertEqual(rc, 0, out + err)
        (call,) = self.calls()
        self.assertIn("node_modules could not be linked", call["argv"][-1])
        self.assertNotIn("node_modules is linked", call["argv"][-1])
        self.assertNotIn(str(main / "node_modules"), self.profile(call))
        self.assertFalse(os.path.lexists(wt / "node_modules"))         # what it made before failing is gone
        self.assertFalse(os.path.lexists(wt / "sub" / "node_modules"))
        self.assertIn("builder: codex", self.out.read_text())

    def test_sandbox_path_keeps_only_readable_dirs(self):
        ok, denied = self.home / ".cargo" / "bin", self.home / ".local" / "bin"
        ok.mkdir(); denied.mkdir(parents=True)
        p = subprocess.run(["python3", str(UTIL), "sandbox-path", "--path",
                            f"{denied}:/usr/bin:{ok}:relative:/usr/local/bin:/binx/evil",
                            "--front", "/opt/front/bin", "--front", "/binx/evil", "--readable", str(self.home / ".cargo")],
                           capture_output=True, text=True, check=True)
        self.assertEqual(p.stdout.strip(), f"/usr/bin:{ok}:/bin:/usr/sbin:/sbin")
        p = subprocess.run(["python3", str(UTIL), "sandbox-path", "--path", str(denied)],
                           capture_output=True, text=True, check=True)
        self.assertEqual(p.stdout.strip(), "/usr/bin:/bin:/usr/sbin:/sbin")   # never empty

    # Model and effort (codex-config.py)

    def test_build_uses_fixed_model_and_build_effort(self):
        rc, out, err = self.run_build("edit")
        self.assertEqual(rc, 0, out + err)
        argv = self.calls()[-1]["argv"]
        self.assertEqual(argv[argv.index("-m") + 1], "gpt-6.2-sol")
        self.assertIn('model_reasoning_effort="medium"', argv)
        self.assertIn("model: gpt-6.2-sol medium", self.out.read_text())

    def test_build_unknown_model_is_exit_3_and_logged(self):
        rc, out, err = self.run_build("edit", DEV_CODEX_MODEL="gpt-unknown")
        self.assertEqual(rc, 3, out + err)
        self.assertIn("fallback: unknown codex model gpt-unknown", out)
        self.assertEqual(self.calls(), [])
        rec = json.loads((self.base / "failures.jsonl").read_text().splitlines()[-1])
        self.assertEqual(rec["kind"], "build")

    # --task (codex-task.sh)

    def drop_opt_in(self):
        (self.root / "ROADMAP.md").write_text("# Roadmap\n")
        git(self.root, "commit", "-qam", "no codex builder")
        self.head = git(self.root, "rev-parse", "HEAD").strip()

    def test_task_needs_no_opt_in_but_an_allow_list(self):
        self.drop_opt_in()
        rc, out, err = self.run_build("edit", script=TASK)
        self.assertEqual(rc, 2, out + err)
        self.assertIn("--allow", err)
        rc, out, err = self.run_build("edit", ["--allow", "*.py"], script=TASK)
        self.assertEqual(rc, 0, out + err)
        report = self.out.read_text()
        self.assertTrue(report.startswith("worker: codex-task\n"), report)
        self.assertIn("model: gpt-6.2-sol medium", report)
        self.assertIn(" M calc.py", self.status())
        call = self.calls()[-1]
        self.assertIn("bounded, mechanical task", call["argv"][-1])
        self.assertIn("- *.py", call["argv"][-1])
        self.assertIn('"permissions.dev-build.network.enabled=false"'.strip('"'), call["argv"])

    def test_allow_only_with_task_and_relative(self):
        rc, out, err = self.run_build("edit", ["--allow", "*.py"])
        self.assertEqual(rc, 2, out + err)
        for bad in ("/etc/*", "../x/*"):
            rc, out, err = self.run_build("edit", ["--allow", bad], script=TASK)
            self.assertEqual(rc, 2, out + err)

    def test_task_change_outside_allow_is_reset(self):
        rc, out, err = self.run_build("edit", ["--allow", "calc.py"], script=TASK)
        self.assertEqual(rc, 3, out + err)
        self.assertIn("fallback: task changed paths outside --allow: feature.py", out)
        self.assertEqual(self.status(), "")

    def test_task_never_touches_sensitive_paths(self):
        rc, out, err = self.run_build("authedit", ["--allow", "*"], script=TASK)
        self.assertEqual(rc, 3, out + err)
        self.assertIn("sensitive path: src/auth/login.py", out)
        self.assertEqual(self.status(), "")

    def test_task_passes_the_worktree_to_the_scope_check(self):
        """/dev's own xcrun seed passes only when the checker learns the worktree (--top) and it is its own."""
        shutil.copytree(DEV / "scripts", self.root / "dev" / "scripts",
                        ignore=shutil.ignore_patterns("__pycache__", "xcrun-seed.sh"))
        with open(self.root / ".gitignore", "a") as fh:
            fh.write("__pycache__/\n")
        git(self.root, "add", "-A")
        git(self.root, "commit", "-qm", "dev scripts")
        self.head = git(self.root, "rev-parse", "HEAD").strip()
        own_task = self.root / "dev" / "scripts" / "codex-task.sh"
        rc, out, err = self.run_build("xcrunseed", ["--allow", "*"], script=own_task)
        self.assertEqual(rc, 0, out + err)
        self.assertIn("?? dev/scripts/xcrun-seed.sh", self.status())
        (self.root / "dev" / "scripts" / "xcrun-seed.sh").unlink()
        rc, out, err = self.run_build("xcrunseed", ["--allow", "*"], script=TASK)   # a checker of another repo
        self.assertEqual(rc, 3, out + err)
        self.assertIn("sensitive path: dev/scripts/xcrun-seed.sh", out)

    def own_dev_scripts(self):
        """Commits /dev's scripts into self.root, so the checker in it treats self.root as its own repository."""
        shutil.copytree(DEV / "scripts", self.root / "dev" / "scripts",
                        ignore=shutil.ignore_patterns("__pycache__", "xcrun-seed.sh"))
        with open(self.root / ".gitignore", "a") as fh:
            fh.write("__pycache__/\n")
        git(self.root, "add", "-A")
        git(self.root, "commit", "-qm", "dev scripts")
        self.head = git(self.root, "rev-parse", "HEAD").strip()
        return self.root / "dev" / "scripts" / "codex-task.sh"

    def test_task_in_an_own_worktree_whose_path_has_edge_white_space(self):
        own_task = self.own_dev_scripts()
        main = self.root
        for i, name in enumerate(("main-wt ", " main-wt", "main-wt\t")):
            with self.subTest(worktree=name):
                wt = self.base / name
                git(main, "worktree", "add", "-q", "-b", f"phase-{i}", str(wt), self.head)
                self.root = wt
                try:
                    rc, out, err = self.run_build("xcrunseed", ["--allow", "*"], script=own_task)
                    self.assertEqual(rc, 0, out + err)
                    self.assertIn("?? dev/scripts/xcrun-seed.sh", self.status())
                finally:
                    self.root = main

    def test_task_never_works_on_a_neighbour_whose_path_lacks_the_final_line_break(self):
        """A worktree at `repo<newline>` beside /dev's own `repo`: `$(…)` drops trailing newlines, so the build
        must not take `repo` (another repository, the checker's own) for the worktree."""
        own_task = self.own_dev_scripts()
        other = self.base / "repo\n"             # a clone: same commits, its own git directory
        git(self.base, "clone", "-q", str(self.root), str(other))
        own_root, self.root = self.root, other
        before = git(own_root, "status", "--porcelain", "-uall")
        self.out.write_text("keep\n")
        rc, out, err = self.run_build("xcrunseed", ["--allow", "*"], script=own_task)
        self.assertEqual(rc, 2, out + err)
        self.assertIn("line break", err)
        self.assertEqual(self.out.read_text(), "keep\n")
        self.assertEqual(git(own_root, "status", "--porcelain", "-uall"), before)
        self.assertFalse((own_root / "dev" / "scripts" / "xcrun-seed.sh").exists())
        self.assertEqual(git(other, "status", "--porcelain", "-uall"), "")

    def test_task_refuses_a_worktree_whose_path_ends_in_a_carriage_return(self):
        other = self.base / "repo\r"
        git(self.base, "clone", "-q", str(self.root), str(other))
        self.root = other
        self.out.write_text("keep\n")
        rc, out, err = self.run_build("edit", ["--allow", "*"], script=TASK)
        self.assertEqual(rc, 2, out + err)
        self.assertIn("line break", err)
        self.assertEqual(self.out.read_text(), "keep\n")
        self.assertEqual(git(other, "status", "--porcelain", "-uall"), "")

    def test_an_out_folder_ending_in_a_line_break_never_touches_its_neighbour(self):
        near, far = self.base / "outdir", self.base / "outdir\n"
        near.mkdir()
        far.mkdir()
        (near / "report.md").write_text("neighbour\n")
        self.out = far / "report.md"
        rc, out, err = self.run_build("edit")
        self.assertEqual(rc, 2, out + err)
        self.assertEqual((near / "report.md").read_text(), "neighbour\n")
        self.assertEqual(self.status(), "")

    def test_an_out_name_ending_in_a_line_break_never_touches_its_neighbour(self):
        near = self.base / "report.md"
        near.write_text("neighbour\n")
        self.out = self.base / "report.md\n"
        rc, out, err = self.run_build("edit")
        self.assertEqual(rc, 2, out + err)
        self.assertEqual(near.read_text(), "neighbour\n")
        self.assertEqual(self.status(), "")

    def test_an_out_through_a_symlink_to_a_folder_with_a_line_break_is_refused(self):
        far = self.base / "outdir\n"
        far.mkdir()
        (self.base / "lnk").symlink_to(far, target_is_directory=True)
        self.out = self.base / "lnk" / "report.md"
        rc, out, err = self.run_build("edit")
        self.assertEqual(rc, 2, out + err)
        self.assertEqual(self.calls(), [])
        self.assertFalse((far / "report.md").exists())

    def test_an_out_with_a_trailing_slash_is_refused(self):
        (self.base / "outdir").mkdir()
        self.out = f"{self.base}/outdir/report.md/"
        rc, out, err = self.run_build("edit")
        self.assertEqual(rc, 2, out + err)
        self.assertEqual(self.calls(), [])

    def test_an_out_folder_named_dash_is_the_folder_not_the_previous_directory(self):
        (self.root / "-").mkdir()
        with open(self.root / ".git" / "info" / "exclude", "a") as fh:
            fh.write("-/\n")
        sibling = self.base / "sibling"
        sibling.mkdir()
        (sibling / "report").write_text("neighbour\n")
        self.out = Path("-/report")
        rc, out, err = self.run_build("edit", OLDPWD=str(sibling))
        self.assertEqual(rc, 2, out + err)
        self.assertIn("--out inside the worktree", err)
        self.assertEqual((sibling / "report").read_text(), "neighbour\n")

    def test_an_out_inside_a_separate_git_dir_is_refused(self):
        meta, clone = self.base / "meta", self.base / "clone"
        git(self.base, "clone", "-q", f"--separate-git-dir={meta}", str(self.root), str(clone))
        self.root = clone
        head = (meta / "HEAD").read_text()
        self.out = meta / "HEAD"
        rc, out, err = self.run_build("edit")
        self.assertEqual(rc, 2, out + err)
        self.assertEqual((meta / "HEAD").read_text(), head)

    def test_a_git_dir_with_a_line_break_is_refused(self):
        for name in ("me\nta", "me\rta"):
            with self.subTest(repr(name)):
                clone = self.base / f"clone-{len(name)}-{name.encode().hex()}"
                git(self.base, "clone", "-q", f"--separate-git-dir={self.base / name}", str(self.main), str(clone))
                self.root = clone
                self.out.write_text("keep\n")
                rc, out, err = self.run_build("edit")
                self.assertEqual(rc, 2, out + err)
                self.assertIn("line break", err)
                self.assertEqual(self.out.read_text(), "keep\n")
                self.assertEqual(git(clone, "status", "--porcelain", "-uall"), "")

    def test_task_hook_change_is_refused(self):
        rc, out, err = self.run_build("hooks", ["--allow", "*"], script=TASK)
        self.assertEqual(rc, 3, out + err)
        self.assertIn("task changed hooks or scripts", out)

    def test_task_report_only_is_fine(self):
        rc, out, err = self.run_build("report", ["--allow", "*.md"], script=TASK)
        self.assertEqual(rc, 0, out + err)
        self.assertIn("files:\n", self.out.read_text())
        self.assertEqual(self.status(), "")

    def test_task_mass_edit_inside_allow(self):
        rc, out, err = self.run_build("locators", ["--allow", "e2e/*.spec.py"], script=TASK)
        self.assertEqual(rc, 0, out + err)
        self.assertIn("- e2e/a.spec.py", self.out.read_text())

    # Exit 0

    def test_success_leaves_uncommitted_changes(self):
        rc, out, err = self.run_build("edit")
        self.assertEqual(rc, 0, out + err)
        self.assertEqual(out, "")
        self.assertEqual(git(self.root, "rev-parse", "HEAD").strip(), self.head)
        self.assertIn(" M calc.py", self.status())
        self.assertIn("?? feature.py", self.status())
        report = self.out.read_text()
        self.assertIn("builder: codex", report)
        self.assertIn("files:\n", report)
        self.assertIn("- calc.py", report)
        self.assertIn("- feature.py", report)
        self.assertIn("Added feature()", report)
        self.assertIn("tokens used: 12.345", err)
        self.assert_no_secret(out, err, report)
        self.assertEqual((self.root / ".env").resolve(), self.secret)
        self.assertNotIn("killed:", report)             # the sweep spares the caller's processes

    def test_runs_from_linked_worktree(self):
        wt = self.linked_worktree()
        rc, out, err = self.run_build("edit")
        self.assertEqual(rc, 0, out + err)
        self.assertIn("?? feature.py", self.status())
        self.assertEqual(self.calls()[0]["argv"][self.calls()[0]["argv"].index("-C") + 1], str(wt))

    # A: permission profile, never the legacy sandbox

    def test_permission_profile_replaces_sandbox(self):
        wt = self.linked_worktree()
        rc, out, err = self.run_build("edit")
        self.assertEqual(rc, 0, out + err)
        (call,) = self.calls()
        argv = call["argv"]
        joined = " ".join(argv)
        self.assertNotIn("--sandbox", argv)
        self.assertNotIn("danger", joined)
        for needle in ('default_permissions="dev-build"', "permissions.dev-build.network.enabled=false",
                       'approval_policy="never"', "--ignore-user-config", "--ignore-rules"):
            self.assertIn(needle, joined)
        p = self.profile(call)
        common = str((self.main / ".git").resolve())
        self.assertEqual(p[str(wt)], "write")
        self.assertEqual(p[":slash_tmp"], "deny")
        self.assertEqual(p[":minimal"], "read")
        self.assertEqual(p[str(self.main)], "deny")                    # main checkout's tree
        self.assertEqual(p[common], "read")
        self.assertEqual(p[str(self.secret)], "read")                  # .env symlink target
        self.assertEqual(p[str(self.home / ".ssh")], "deny")
        self.assertEqual(p[str(self.home / ".cargo")], "read")         # exists
        self.assertNotIn(str(self.home / ".rustup"), p)                # does not
        scratch = [k for k, v in p.items() if v == "write" and "dev-codex-build-" in k and k.endswith("/scratch")]
        self.assertEqual(len(scratch), 1)
        self.assertEqual(len([k for k, v in p.items() if v == "write" and "dev-codex-build-" in k]), 2)  # + machine
        self.assertIn(f'TMPDIR="{scratch[0]}"', joined)
        keys = list(p)
        denies = [i for i, k in enumerate(keys) if p[k] == "deny"]
        others = [i for i, k in enumerate(keys) if p[k] != "deny" and k != ":minimal"]
        self.assertLess(max(denies), min(others), "denies come first")

    def test_main_checkout_tree_not_denied_when_it_is_the_worktree(self):
        rc, out, err = self.run_build("edit")
        self.assertEqual(rc, 0, out + err)
        self.assertEqual(self.profile(self.calls()[0])[str(self.root)], "write")

    def test_profile_not_enforced_is_fallback(self):
        for how in ("leak", "writeout", "hardlink"):  # hardlink: a write through a link to a dependency file
            with self.subTest(how=how):
                for f in self.tmpdir.glob("dev-codex-build-ok-*"):
                    f.unlink()
                rc, out, err = self.run_build("edit", STUB_CHECK=how)
                self.assertEqual((rc, out), (3, "fallback: permission profile not enforced\n"), err)
                self.assertEqual(self.status(), "")
        self.assertEqual(self.calls(), [])
        self.assertFalse(list(Path("/tmp").glob("dev-codex-build-probe-*")))

    def test_permission_check_inconclusive_is_fallback(self):
        rc, out, err = self.run_build("edit", STUB_CHECK="refuse")
        self.assertEqual((rc, out), (3, "fallback: permission check inconclusive\n"), err)
        self.assertEqual(self.calls(), [])

    def test_permission_check_runs_once_per_binary(self):
        self.assertEqual(self.run_build("edit")[0], 0)
        git(self.root, "checkout", "-q", "calc.py")
        (self.root / "feature.py").unlink()
        self.assertEqual(self.run_build("edit")[0], 0)
        self.assertEqual(len(self.calls("check")), 1)
        self.assertEqual(len(self.calls("build")), 2)

    def test_codex_binary_above_home_is_fallback(self):
        self.home = self.base / "bin" / "home"
        (self.home / ".ssh").mkdir(parents=True)
        self.sol(12)
        rc, out, err = self.run_build("edit")
        self.assertEqual((rc, out), (3, "fallback: unsafe-codex-location\n"), err)
        self.assertEqual(self.calls("check") + self.calls(), [])

    def test_project_codex_config_is_fallback(self):
        (self.root / ".codex").mkdir()
        (self.root / ".codex" / "config.toml").write_text('sandbox_mode = "danger-full-access"\n')
        git(self.root, "add", "-A")
        git(self.root, "commit", "-qm", "codex config")
        self.head = git(self.root, "rev-parse", "HEAD").strip()
        rc, out, err = self.run_build("edit")
        self.assertEqual((rc, out), (3, "fallback: project .codex config in the worktree\n"), err)
        self.assertEqual(self.calls(), [])

    # Exit 3

    def test_quota_error_is_fallback_exit_3(self):
        rc, out, err = self.run_build("quota")
        self.assertEqual((rc, out), (3, "fallback: quota\n"), err)
        self.assertEqual(self.status(), "")
        report = self.out.read_text()
        self.assertIn("fallback: quota", report)
        self.assertIn(f"partial: reset to {self.head}", report)
        self.assertIn("- feature.py", report)
        self.assertEqual((self.root / ".env").resolve(), self.secret)
        rc, out, _ = self.run_build("edit")
        self.assertEqual((rc, out), (3, "fallback: quota\n"))
        self.assertEqual(len(self.calls()), 1)

    def test_keep_partial_leaves_partial_changes_for_the_claude_implementer(self):
        rc, out, err = self.run_build("quota", ["--keep-partial"])
        self.assertEqual((rc, out), (3, "fallback: quota\n"), err)
        self.assertIn("?? feature.py", self.status())
        self.assertEqual(git(self.root, "rev-parse", "HEAD").strip(), self.head)
        report = self.out.read_text()
        self.assertIn("partial: kept, uncommitted", report)
        self.assertIn("- feature.py", report)

    def test_codex_commit_is_detected_and_fallback(self):
        rc, out, err = self.run_build("commit")
        self.assertEqual((rc, out), (3, "fallback: codex committed\n"), err)
        self.assertEqual(git(self.root, "rev-parse", "HEAD").strip(), self.head)
        self.assertEqual(self.status(), "")
        report = self.out.read_text()
        self.assertIn("- feature.py", report)
        self.assertIn("HEAD", report.split("refs-changed:", 1)[1])

    def test_codex_commit_with_keep_partial_is_undone_but_changes_stay(self):
        rc, out, err = self.run_build("commit", ["--keep-partial"])
        self.assertEqual((rc, out), (3, "fallback: codex committed\n"), err)
        self.assertEqual(git(self.root, "rev-parse", "HEAD").strip(), self.head)
        self.assertIn("feature.py", self.status())

    def test_timeout_is_fallback(self):
        rc, out, err = self.run_build("sleep", DEV_CODEX_TIMEOUT_SEC="2", STUB_SLEEP="30")
        self.assertEqual((rc, out), (3, "fallback: timeout after 2 s\n"), err)
        self.assertEqual(self.status(), "")
        self.assertIn("- feature.py", self.out.read_text())

    def test_crash_is_fallback(self):
        rc, out, err = self.run_build("fail")
        self.assertEqual((rc, out), (3, "fallback: codex exit 1\n"), err)
        self.assertFalse(list(self.tmpdir.glob("*.off")))

    def test_no_changes_is_fallback(self):
        rc, out, err = self.run_build("nothing")
        self.assertEqual((rc, out), (3, "fallback: codex made no changes\n"), err)
        self.assertIn("partial: none", self.out.read_text())

    def test_env_change_is_fallback(self):
        rc, out, err = self.run_build("env")
        self.assertEqual((rc, out), (3, "fallback: codex changed a .env file\n"), err)
        self.assert_no_secret(out, err, self.out.read_text())

    def test_path_outside_repo_is_fallback(self):
        rc, out, err = self.run_build("outside")
        self.assertEqual((rc, out), (3, "fallback: codex touched a path outside the repository\n"), err)
        self.assertFalse(os.path.lexists(self.root / "etc-link"))

    # B: git hardening

    def test_dotgit_change_is_fallback_without_git(self):
        self.linked_worktree()
        rc, out, err = self.run_build("dotgit")
        self.assertEqual((rc, out), (3, "fallback: codex changed .git\n"), err)
        report = self.out.read_text()
        self.assertIn("partial: not touched", report)
        self.assertTrue((self.root / "feature.py").exists())       # no git ran, nothing reset

    def test_hook_or_fsmonitor_config_is_fallback_and_never_runs(self):
        for act in ("hookcfg", "fsmcfg"):
            with self.subTest(act=act):
                rc, out, err = self.run_build(f"edit,{act}")
                self.assertEqual((rc, out), (3, "fallback: codex changed git config\n"), err)
                self.assertFalse(self.mark.exists())
                self.assertIn("partial: not touched", self.out.read_text())
                git(self.root, "config", "--unset", "core.hooksPath" if act == "hookcfg" else "core.fsmonitor")
                git(self.root, "reset", "-q", "--hard", self.head)
                git(self.root, "clean", "-fdq")

    def test_hook_written_into_git_dir_never_runs(self):
        rc, out, err = self.run_build("commit,hookdir")
        self.assertEqual((rc, out), (3, "fallback: codex committed\n"), err)
        self.assertEqual(git(self.root, "rev-parse", "HEAD").strip(), self.head)
        self.assertFalse(self.mark.exists())

    # C: refs scope

    def test_other_branch_change_is_a_note_not_fallback(self):
        rc, out, err = self.run_build("edit,branch")
        self.assertEqual(rc, 0, out + err)
        report = self.out.read_text()
        self.assertIn("refs/heads/other-worker", report.split("refs-other:", 1)[1])

    def test_tag_is_fallback_but_shared_refs_are_never_touched(self):
        # Tags and refs/stash live in the shared git dir: another worker may have made them.
        rc, out, err = self.run_build("edit,tag")
        self.assertEqual((rc, out), (3, "fallback: codex changed git refs\n"), err)
        self.assertIn("refs/tags/codex-tag", self.out.read_text().split("refs-changed:", 1)[1])
        self.assertEqual(git(self.root, "tag"), "codex-tag\n")
        self.assertEqual(self.status(), "")
        self.assertNotIn("update-ref -d", SCRIPT.read_text())

    # D: process containment

    def assert_no_late_write(self):
        """The build has returned: a leftover the sweep did not kill writes late.txt now (stub LATE_WRITE)."""
        (self.root / "late.txt.go").touch()
        time.sleep(3.5)
        self.assertFalse((self.root / "late.txt").exists())

    def test_detached_grandchild_is_killed(self):
        rc, out, err = self.run_build("edit,detach")
        self.assertEqual(rc, 0, out + err)
        pid = int(self.pidfile.read_text())
        self.assertFalse(alive(pid))
        self.assertIn("killed:", self.out.read_text())
        self.assert_no_late_write()

    # E: ignored paths

    def test_new_ignored_paths_listed_on_success(self):
        rc, out, err = self.run_build("edit,ignored")
        self.assertEqual(rc, 0, out + err)
        new = self.out.read_text().split("ignored-new:", 1)[1].split("summary:", 1)[0]
        self.assertIn("- build/", new)
        self.assertIn("- new.log", new)
        self.assertNotIn("keep.log", new)
        self.assertNotIn(".env", new)

    def test_new_ignored_paths_removed_on_reset(self):
        rc, out, err = self.run_build("ignored,quota")
        self.assertEqual((rc, out), (3, "fallback: quota\n"), err)
        self.assertFalse((self.root / "build").exists())
        self.assertFalse((self.root / "new.log").exists())
        self.assertTrue((self.root / "keep.log").exists())
        self.assertEqual((self.root / ".env").resolve(), self.secret)

    def test_new_ignored_symlink_outside_is_fallback(self):
        rc, out, err = self.run_build("edit,ignoredlink")
        self.assertEqual((rc, out), (3, "fallback: codex touched a path outside the repository\n"), err)
        self.assertFalse(os.path.lexists(self.root / "x.log"))

    # Round 2

    def test_hook_paths_listed(self):
        rc, out, err = self.run_build("edit,hooks")
        self.assertEqual(rc, 0, out + err)
        hooks = self.out.read_text().split("hooks-changed:", 1)[1].split("summary:", 1)[0]
        self.assertIn("- .husky/pre-commit", hooks)
        self.assertIn("- package.json", hooks)
        self.assertNotIn("sub/package.json", hooks)          # only its version changed

    def test_changes_inside_existing_ignored_tree_listed(self):
        rc, out, err = self.run_build("edit,ignoredtree")
        self.assertEqual(rc, 0, out + err)
        sec = self.out.read_text().split("ignored-changed:", 1)[1].split("hooks-changed:", 1)[0]
        self.assertIn("- node_modules/pkg/index.js", sec)
        self.assertIn("- node_modules/pkg/evil.js", sec)
        for f in ("other.js", "keep.log", "feature.py", "calc.py", ".env"):
            self.assertNotIn(f, sec)

    def test_ignored_changed_is_capped(self):
        rc, out, err = self.run_build("edit,manyignored")
        self.assertEqual(rc, 0, out + err)
        sec = self.out.read_text().split("ignored-changed:", 1)[1].split("hooks-changed:", 1)[0]
        self.assertEqual(sec.count("\n- "), 50)
        self.assertIn("and 70 more", sec)

    def test_symlink_outside_inside_ignored_tree_is_fallback(self):
        rc, out, err = self.run_build("edit,ignoredtreelink")
        self.assertEqual((rc, out), (3, "fallback: codex touched a path outside the repository\n"), err)

    def test_reply_without_probe_log_is_inconclusive(self):
        rc, out, err = self.run_build("edit", STUB_CHECK="fakereply")
        self.assertEqual((rc, out), (3, "fallback: permission check inconclusive\n"), err)
        self.assertEqual(self.calls(), [])

    def test_unlisted_read_must_be_denied(self):
        rc, out, err = self.run_build("edit", STUB_CHECK="leakunlisted")
        self.assertEqual((rc, out), (3, "fallback: permission profile not enforced\n"), err)
        (probe,) = self.calls("probe")
        self.assertIn("r read-unlisted '", probe["text"])
        self.assertIn('exec >"', probe["text"])

    def test_newline_name_is_not_removed_and_reported(self):
        rc, out, err = self.run_build("newline,quota")
        self.assertEqual((rc, out), (3, "fallback: quota\n"), err)
        self.assertIn("not-removed:", self.out.read_text())
        self.assertTrue((self.root / "keep.log").exists())

    def test_remove_never_follows_symlinks(self):
        outside = self.base / "outside"
        outside.mkdir()
        (outside / "x").write_text("keep me\n")
        (outside / "y").write_text("keep me too\n")
        (self.root / "linkdir").symlink_to(outside)
        (self.root / "lnk").symlink_to(outside / "y")
        (self.root / "real").mkdir()
        (self.root / "real" / "f").write_text("go\n")
        lst = self.base / "rm.list"
        lst.write_bytes(b"\0".join([b"linkdir/x", b"lnk", b"a\nb", b"../outside/x", b"real/", b".", b""]))
        p = subprocess.run(["python3", str(UTIL), "remove", "--top", str(self.root), "--list", str(lst)],
                           capture_output=True, text=True)
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertTrue((outside / "x").exists())
        self.assertTrue((outside / "y").exists())
        self.assertFalse(os.path.lexists(self.root / "lnk"))         # the link itself goes
        self.assertTrue((self.root / "linkdir").is_symlink())
        self.assertFalse((self.root / "real").exists())
        self.assertTrue(self.root.exists())
        refused = p.stdout
        for name in ("linkdir/x", "a\\nb", "../outside/x"):
            self.assertIn(name, refused)

    def test_env_link_targets_are_validated(self):
        (self.home / ".ssh" / "id").write_text("key\n")
        (self.base / "envdir").mkdir()
        (self.base / "other.env").write_text("X=1\n")
        mixed = self.home / ".SSH" / "id"              # case-insensitive APFS: same file as .ssh/id
        cases = {"dir": (".env.dir", self.root / "sub"),
                 "credential": (".env.key", self.home / ".ssh" / "id"),
                 "credential-mixed-case": (".env.key", mixed),
                 "outside-main": (".env.other", self.base / "other.env"),
                 "deep": ("a/b/.env", self.secret)}
        for name, (link, target) in cases.items():
            with self.subTest(case=name):
                (self.root / link).parent.mkdir(parents=True, exist_ok=True)
                (self.root / link).symlink_to(target)
                rc, out, err = self.run_build("edit")
                self.assertEqual(rc, 3, out + err)
                self.assertTrue(out.startswith("fallback: unsafe .env link"), out)
                if name.startswith("credential") and mixed.exists():
                    self.assertIn("denied folder", out)
                self.assertEqual(self.calls(), [])
                (self.root / link).unlink()

    def test_tracked_env_link_is_refused(self):
        (self.root / "apps").mkdir()
        (self.root / "apps" / ".env").symlink_to(self.secret)
        git(self.root, "add", "-f", "apps/.env")
        git(self.root, "commit", "-qm", "tracked link")
        self.head = git(self.root, "rev-parse", "HEAD").strip()
        rc, out, err = self.run_build("edit")
        self.assertEqual(rc, 3, out + err)
        self.assertIn("tracked", out)
        self.assertEqual(self.calls(), [])

    def test_survivors_leave_the_worktree_untouched(self):
        rc, out, err = self.run_build("edit,detach", DEV_CODEX_SWEEP_DRYRUN="1", STUB_CHILD_SLEEP="30")
        self.assertEqual((rc, out), (3, "fallback: codex left processes running\n"), err)
        self.assertIn("partial: not touched", self.out.read_text())
        self.assertTrue((self.root / "feature.py").exists())

    def test_ctime_catches_mtime_set_back(self):
        rc, out, err = self.run_build("edit,ignoredback")
        self.assertEqual(rc, 0, out + err)
        sec = self.out.read_text().split("ignored-changed:", 1)[1].split("hooks-changed:", 1)[0]
        self.assertIn("- node_modules/pkg/other.js", sec)
        git(self.root, "checkout", "-q", "calc.py")
        (self.root / "feature.py").unlink()
        rc, out, err = self.run_build("envback")
        self.assertEqual((rc, out), (3, "fallback: codex changed a .env file\n"), err)

    def test_symlink_deep_in_new_ignored_dir_is_fallback(self):
        rc, out, err = self.run_build("edit,buildlink")
        self.assertEqual((rc, out), (3, "fallback: codex touched a path outside the repository\n"), err)
        self.assertFalse((self.root / "build").exists())

    def test_env_link_one_level_down_is_granted(self):
        (self.root / "apps").mkdir()
        (self.root / "apps" / ".env").symlink_to(self.secret)
        rc, out, err = self.run_build("edit")
        self.assertEqual(rc, 0, out + err)
        self.assertEqual(self.profile(self.calls()[0])[str(self.secret)], "read")

    def test_new_env_link_removed_even_with_keep_partial(self):
        rc, out, err = self.run_build("edit,newenv", ["--keep-partial"])
        self.assertEqual((rc, out), (3, "fallback: codex changed a .env file\n"), err)
        self.assertFalse(os.path.lexists(self.root / ".env.local"))
        self.assertTrue((self.root / "feature.py").exists())
        self.assertEqual((self.root / ".env").resolve(), self.secret)

    def test_check_cache_is_private(self):
        stale = self.tmpdir / "dev-codex-build-ok-planted"
        stale.write_text("")
        self.assertEqual(self.run_build("edit")[0], 0)
        cache = self.home / ".cache" / "dev-codex-build"
        self.assertEqual(cache.stat().st_mode & 0o777, 0o700)
        self.assertTrue(list(cache.glob("ok-*")))
        self.assertEqual(len(self.calls("check")), 1)
        git(self.root, "checkout", "-q", "calc.py"); (self.root / "feature.py").unlink()
        cache.chmod(0o777)                                    # untrusted now: check again
        self.assertEqual(self.run_build("edit")[0], 0)
        self.assertEqual(len(self.calls("check")), 2)
        cache.chmod(0o700)

    def test_the_callers_wait_loop_in_the_worktree_is_no_leftover(self):
        # 2026-12-14: a caller polling for the result from the worktree (`until ...; do sleep 5; done`) starts a new
        # `sleep` with its cwd there after every kill: each such build was thrown away as "left processes running".
        loop = subprocess.Popen(["/bin/sh", "-c", "while :; do sleep 0.2; done"], cwd=self.root)
        try:
            rc, out, err = self.run_build("edit")
            self.assertEqual(rc, 0, out + err)
            self.assertNotIn("killed:", self.out.read_text())
            self.assertIsNone(loop.poll())
        finally:
            loop.kill()
            loop.wait()

    def test_process_group_member_is_killed(self):
        rc, out, err = self.run_build("edit,pgchild")
        self.assertEqual(rc, 0, out + err)
        self.assertFalse(alive(int(self.pidfile.read_text())))
        self.assert_no_late_write()

    def test_descendants_of_matches_are_killed(self):
        rc, out, err = self.run_build("edit,chain")
        self.assertEqual(rc, 0, out + err)
        pids = [int(p) for p in self.pidfile.read_text().split()]
        self.assertEqual(len(pids), 2)
        for pid in pids:
            self.assertFalse(alive(pid), pid)
        self.assert_no_late_write()

    def test_child_forked_during_the_sweep_is_killed(self):
        # Under load (ps and lsof slow) a TERM after the scan let a grandchild forked in between escape.
        rc, out, err = self.run_build("edit,spawner")
        self.assertEqual(rc, 0, out + err)
        pids = [int(p) for p in self.pidfile.read_text().split()]
        self.assertGreaterEqual(len(pids), 2)
        self.assertEqual([p for p in pids if alive(p)], [])
        self.assert_no_late_write()

    # Task 3b: deferred minors

    def test_ls_files_failure_fails_closed(self):
        # A failing `git ls-files` gave an empty tracked set: a tracked .env link passed as untracked.
        p = subprocess.run(["python3", str(UTIL), "env-targets", "--top", str(self.root),
                            "--gitdir", str(self.base / "no-such-gitdir"), "--main", str(self.main),
                            "--home", str(self.home)], capture_output=True, text=True)
        self.assertNotEqual(p.returncode, 0, p.stdout)
        self.assertIn("git ls-files failed", p.stdout)
        self.assertNotIn(str(self.secret), p.stdout)

    def test_survivors_still_set_quota_marker_and_report_refs(self):
        rc, out, err = self.run_build("edit,tag,detach,quota", DEV_CODEX_SWEEP_DRYRUN="1",
                                      STUB_CHILD_SLEEP="30")
        self.assertEqual((rc, out), (3, "fallback: codex left processes running\n"), err)
        self.assertTrue(list(self.tmpdir.glob("dev-codex-*.off")))
        report = self.out.read_text()
        self.assertIn("refs/tags/codex-tag", report.split("refs-changed:", 1)[1])
        self.assertIn("partial: not touched", report)

    def test_unreadable_dir_before_run_fails_closed(self):
        locked = self.root / "build" / "locked"
        locked.mkdir(parents=True)
        (locked / ".env").symlink_to("/etc/hosts")
        locked.chmod(0)
        rc, out, err = self.run_build("edit")
        self.assertEqual(rc, 3, out + err)
        self.assertTrue(out.startswith("fallback: worktree check failed: unreadable"), out)
        self.assertEqual(self.calls(), [])

    def test_unreadable_dir_after_run_fails_closed(self):
        rc, out, err = self.run_build("edit,lockdir")
        self.assertEqual((rc, out), (3, "fallback: analysis failed\n"), err)
        self.assertIn("partial: not touched", self.out.read_text())

    def test_case_variant_of_denied_folder_is_probed(self):
        # APFS is case-insensitive: an enforcer that compares path strings lets .SSH past a .ssh deny.
        rc, out, err = self.run_build("edit", STUB_CHECK="leakcase")
        self.assertEqual((rc, out), (3, "fallback: permission profile not enforced\n"), err)
        (probe,) = self.calls("probe")
        self.assertIn("r read-denied-case '", probe["text"])
        self.assertEqual(self.calls(), [])

    def test_case_variant_probe_passes_with_enforcing_codex(self):
        rc, out, err = self.run_build("edit")
        self.assertEqual(rc, 0, out + err)
        check = self.calls("check")[0]
        deny = [k for k, v in self.profile(check).items() if v == "deny" and k.endswith("/.ssh")]
        self.assertTrue(any("dev-codex-build-check-" in k for k in deny), deny)

    def test_hard_linked_env_target_is_refused(self):
        os.link(self.secret, self.base / "outside-link")       # the file also lives outside main
        rc, out, err = self.run_build("edit")
        self.assertEqual(rc, 3, out + err)
        self.assertTrue(out.startswith("fallback: unsafe .env link"), out)
        self.assertIn("hard link", out)
        self.assertEqual(self.calls(), [])

    # Exit 2

    def test_refuses_where_the_project_chose_another_builder(self):
        # Codex builds by default (owner, 09.12.2026); an explicit other builder in the project wins
        for roadmap in ("---\ndefaults:\n  flow: lean\n  builder: claude\n---\n",
                        "---\ndefaults:\n  builder: kimi   # x\n---\n", None):
            with self.subTest(roadmap=roadmap):
                if roadmap is None:
                    git(self.root, "rm", "-q", "ROADMAP.md")
                else:
                    (self.root / "ROADMAP.md").write_text(roadmap)
                git(self.root, "commit", "-qam", "roadmap")
                self.head = git(self.root, "rev-parse", "HEAD").strip()
                rc, out, err = self.run_build("edit")
                self.assertEqual(rc, 2, out + err)
                self.assertIn("defaults.builder", err)
        self.assertEqual(self.calls(), [])
        self.assertEqual(self.calls("check"), [])

    def test_builds_when_the_project_sets_no_builder(self):
        for roadmap in ("---\ndefaults:\n  flow: lean\n---\n# builder: claude\n", "# Roadmap\n"):
            with self.subTest(roadmap=roadmap):
                git(self.root, "reset", "-q", "--hard", self.head)
                git(self.root, "clean", "-qfd")
                (self.root / "ROADMAP.md").write_text(roadmap)
                git(self.root, "commit", "-qam", "roadmap")
                self.head = git(self.root, "rev-parse", "HEAD").strip()
                rc, out, err = self.run_build("edit")
                self.assertEqual(rc, 0, out + err)

    # The Sol quota (codex-quota.py): building needs `free` or `burn`

    def test_sol_quota_tight_or_exhausted_or_unknown_refuses_the_build(self):
        for used, hours, label in ((78, 120, "tight"), (90, 72, "exhausted"), (97, 30, "exhausted"),
                                  (None, 0, "unknown")):
            with self.subTest(label=label):
                if used is None:
                    shutil.rmtree(self.home / ".codex" / "sessions")
                else:
                    self.sol(used, hours)
                rc, out, err = self.run_build("edit")
                self.assertEqual(rc, 3, out + err)
                self.assertTrue(out.startswith(f"fallback: sol quota {label}"), out)
                self.assertEqual(self.calls(), [])
                self.assertIn("sol quota", self.out.read_text())

    def test_sol_quota_burn_builds_in_the_last_hours_before_the_reset(self):
        for used, hours in ((90, 30), (97, 10)):        # last 48 h under 95%, last 12 h under 100%
            with self.subTest(used=used, hours=hours):
                self.sol(used, hours)
                rc, out, err = self.run_build("edit")
                self.assertEqual(rc, 0, out + err)
                git(self.root, "reset", "-q", "--hard", self.head)
                git(self.root, "clean", "-qfd")

    def test_every_codex_run_is_logged_with_its_quota_reading(self):
        rc, out, err = self.run_build("edit")
        self.assertEqual(rc, 0, out + err)
        git(self.root, "reset", "-q", "--hard", self.head)
        git(self.root, "clean", "-qfd")
        self.run_build("fail")
        rows = [json.loads(l) for l in (self.state / "usage.jsonl").read_text().splitlines()]
        self.assertEqual([(r["kind"], r["result"]) for r in rows][-2:], [("build", "done"), ("build", "fallback")])
        self.assertEqual(rows[-2]["exit"], 0)
        self.assertEqual(rows[-2]["quota"]["status"], "free")
        self.assertIsInstance(rows[-2]["minutes"], float)

    def test_codex_runs_with_a_session_log_for_the_quota_reading(self):
        rc, out, err = self.run_build("edit")
        self.assertEqual(rc, 0, out + err)
        self.assertNotIn("--ephemeral", self.calls()[0]["argv"])

    def monorepo(self, content=LEAN):
        git(self.root, "rm", "-q", "ROADMAP.md")
        (self.root / "apps" / "web").mkdir(parents=True)
        (self.root / "apps" / "web" / "ROADMAP.md").write_text(content)
        git(self.root, "add", "-A")
        git(self.root, "commit", "-qm", "monorepo")
        self.head = git(self.root, "rev-parse", "HEAD").strip()

    def test_roadmap_option_finds_subdirectory_roadmap(self):
        self.monorepo()
        rc, out, err = self.run_build("edit", ("--roadmap", "apps/web/ROADMAP.md"))
        self.assertEqual(rc, 0, out + err)

    def test_monorepo_without_roadmap_option_refuses(self):
        self.monorepo()
        rc, out, err = self.run_build("edit")
        self.assertEqual(rc, 2, out + err)
        self.assertEqual(self.calls(), [])

    def test_roadmap_option_refuses_paths_outside_worktree(self):
        self.monorepo()
        outside = self.base / "x"
        outside.write_text(LEAN)
        for path in ("../x", "apps/../ROADMAP.md", str(outside), "apps/web/../../../x"):
            with self.subTest(path=path):
                rc, out, err = self.run_build("edit", ("--roadmap", path))
                self.assertEqual(rc, 2, out + err)
        (self.root / "link.md").symlink_to(outside)
        git(self.root, "add", "-A")
        git(self.root, "commit", "-qm", "link")
        self.head = git(self.root, "rev-parse", "HEAD").strip()
        rc, out, err = self.run_build("edit", ("--roadmap", "link.md"))
        self.assertEqual(rc, 2, out + err)
        self.assertEqual(self.calls(), [])

    def test_roadmap_option_with_another_builder_refuses(self):
        self.monorepo("---\ndefaults:\n  flow: lean\n  builder: claude\n---\n")
        rc, out, err = self.run_build("edit", ("--roadmap", "apps/web/ROADMAP.md"))
        self.assertEqual(rc, 2, out + err)
        self.assertEqual(self.calls(), [])

    def test_roadmap_option_untracked_or_ignored_file_refuses(self):
        self.monorepo("---\ndefaults:\n  builder: claude\n---\n")
        (self.root / "apps" / "x").mkdir()
        (self.root / "apps" / "x" / "ROADMAP.md").write_text(LEAN)
        (self.root / ".git" / "info" / "exclude").write_text("apps/x/\n")
        rc, out, err = self.run_build("edit", ("--roadmap", "apps/x/ROADMAP.md"))
        self.assertEqual(rc, 2, out + err)
        self.assertEqual(self.calls(), [])

    def test_roadmap_option_other_basename_refuses(self):
        self.monorepo()
        (self.root / "apps" / "web" / "PLAN.md").write_text(LEAN)
        git(self.root, "add", "-A")
        git(self.root, "commit", "-qm", "plan")
        self.head = git(self.root, "rev-parse", "HEAD").strip()
        rc, out, err = self.run_build("edit", ("--roadmap", "apps/web/PLAN.md"))
        self.assertEqual(rc, 2, out + err)
        self.assertEqual(self.calls(), [])

    def test_roadmap_option_reads_head_not_working_tree(self):
        self.monorepo("---\ndefaults:\n  builder: claude\n---\n")
        (self.root / "apps" / "web" / "ROADMAP.md").write_text(LEAN)
        # a dirty tree is refused anyway; mark the edit as assume-unchanged so only the HEAD read can catch it
        git(self.root, "update-index", "--assume-unchanged", "apps/web/ROADMAP.md")
        rc, out, err = self.run_build("edit", ("--roadmap", "apps/web/ROADMAP.md"))
        self.assertEqual(rc, 2, out + err)
        self.assertEqual(self.calls(), [])

    def test_roadmap_option_under_dot_git_refuses(self):
        self.monorepo()
        rc, out, err = self.run_build("edit", ("--roadmap", ".git/ROADMAP.md"))
        self.assertEqual(rc, 2, out + err)
        self.assertEqual(self.calls(), [])

    def test_refuses_dirty_worktree_and_wrong_head(self):
        (self.root / "calc.py").write_text("user work in progress\n")
        rc, _, err = self.run_build("edit")
        self.assertEqual(rc, 2, err)
        self.assertEqual((self.root / "calc.py").read_text(), "user work in progress\n")
        git(self.root, "checkout", "-q", "calc.py")
        self.head = "0" * 40
        rc, _, err = self.run_build("edit")
        self.assertEqual(rc, 2, err)
        self.assertEqual(self.calls(), [])

    def test_refuses_out_inside_worktree(self):
        self.out = self.root / "build.md"
        rc, _, err = self.run_build("edit")
        self.assertEqual(rc, 2, err)
        self.assertEqual(self.calls(), [])

    def test_script_is_executable(self):
        self.assertTrue(os.access(SCRIPT, os.X_OK))
        self.assertTrue(os.access(SMOKE, os.X_OK))


class CodexBuildSmoke(unittest.TestCase):
    """The real Codex in a throwaway layout; costs quota, so only with DEV_CODEX_SMOKE=1."""

    def test_smoke_usage_error_runs_no_codex(self):
        p = subprocess.run(["bash", str(SMOKE), "--only", "bogus"], capture_output=True, text=True,
                           env=dict(os.environ, DEV_CODEX_BIN="/nonexistent/codex"), timeout=30)
        self.assertEqual(p.returncode, 2, p.stdout + p.stderr)

    @unittest.skipUnless(os.environ.get("DEV_CODEX_SMOKE") == "1", "real Codex: set DEV_CODEX_SMOKE=1")
    def test_real_codex_smoke(self):
        p = subprocess.run(["bash", str(SMOKE)], capture_output=True, text=True, timeout=1500)
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertIn("smoke: PASS", p.stdout)


if __name__ == "__main__":
    unittest.main()
