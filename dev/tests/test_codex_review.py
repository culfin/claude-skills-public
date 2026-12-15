"""codex-review.sh runs one gate review through Codex in a clean checkout, or reports a fallback.

A stub stands in for Codex (`DEV_CODEX_BIN`): it records argv, cwd and what the cwd contains, and
answers according to STUB_MODE. No test talks to the real Codex.
"""
import json
import os
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
import time
import tomllib
import unittest
from pathlib import Path

DEV = Path(__file__).resolve().parents[1]
SCRIPT = DEV / "scripts" / "codex-review.sh"

VALID = {
    "checked": "sweep: 3 probes, 2 candidates, 1 confirmed; lenses: logic, errors",
    "files_read": 2,
    "blocked_reason": "",
    "findings": [
        {"severity": "critical", "file": "calc.py", "line": 2, "quote": "return a - b",
         "failing_input": "add(1, 2) returns -1, expected 3", "finding": "add subtracts",
         "fix": "use a + b"},
        {"severity": "note", "file": "calc.py", "line": 5, "quote": "return part / whole * 100",
         "failing_input": "pct(1, 0) raises ZeroDivisionError", "finding": "no guard for 0",
         "fix": "return 0 for whole == 0"},
    ],
}

STUB = r'''#!/usr/bin/env python3
import json, os, re, subprocess, sys, time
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
if args[:1] == ["sandbox"]:
    # `codex sandbox -c … -- /bin/sh -c '…' sh <file>…`: writes each file only under a "write" entry.
    mode = os.environ.get("STUB_SANDBOX", "enforce")
    with open(os.environ["STUB_LOG"], "a") as fh:
        fh.write(json.dumps({"kind": "sandbox", "argv": args}) + "\n")
    if mode == "fail":
        print("ERROR: sandbox unavailable", file=sys.stderr)
        sys.exit(1)
    import tomllib
    perm = [a for a in args if a.startswith("permissions.dev-review.filesystem=")][0]
    table = tomllib.loads("x = " + perm.split("=", 1)[1])["x"]
    writable = [k for k, v in table.items() if v == "write"]
    for f in args[args.index("sh", args.index("--") + 3) + 1:]:
        if mode == "leak" or any(f.startswith(w + "/") for w in writable):
            open(f, "w").write("w\n")
    sys.exit(0)
prompt = args[-1]
kind = "check" if "deny-check" in prompt else "review"
mode = os.environ.get("STUB_CHECK_MODE" if kind == "check" else "STUB_MODE", "valid")
cwd = os.getcwd()
rec = {"kind": kind, "argv": args, "cwd": cwd, "env_in_cwd": os.path.exists(os.path.join(cwd, ".env")),
       "files": sorted(os.listdir(cwd)), "pid": os.getpid(),
       "head": subprocess.run(["git", "rev-parse", "HEAD"], capture_output=True, text=True).stdout.strip(),
       "prompt": args[-1],
       "tree": sorted(os.path.relpath(os.path.join(d, f), cwd) for d, ds, fs in os.walk(cwd)
                      if ".git" not in os.path.relpath(d, cwd).split(os.sep) for f in fs),
       "copies": {os.path.relpath(os.path.join(d, f), os.path.join(cwd, "..", "files")):
                  open(os.path.join(d, f)).read() for d, ds, fs in os.walk(os.path.join(cwd, "..", "files"))
                  for f in fs},
       "analyzers": sorted(os.listdir(os.path.join(cwd, "..", "analyzers")))
                    if os.path.isdir(os.path.join(cwd, "..", "analyzers")) else []}
import tomllib
envset = [a for a in args if a.startswith("shell_environment_policy.set=")]
xdb = tomllib.loads("x = " + envset[0].split("=", 1)[1])["x"].get("xcrun_db") if envset else None
rec["xcrun_db"] = (open(xdb, "rb").read().decode("latin-1")
                   if xdb and os.path.isfile(xdb) else None)   # the cache copy Codex starts with
with open(os.environ["STUB_LOG"], "a") as fh:
    fh.write(json.dumps(rec) + "\n")
if kind == "review" and os.environ.get("STUB_SELFEDIT"):     # the running script edited in place, as an editor or Codex does
    _p = os.environ["STUB_SELFEDIT"]; _t = open(_p, "rb").read()
    open(_p, "wb").write(b"# changed while it ran\n" + _t)
out = args[args.index("-o") + 1] if "-o" in args else None
if mode == "sleep":
    time.sleep(float(os.environ.get("STUB_SLEEP", "30")))
if mode == "quota":
    print("ERROR: You've hit your usage limit. Try again later.", file=sys.stderr)
    sys.exit(1)
if mode == "quota-at":
    print("ERROR: You've hit your usage limit. Upgrade to Plus. Try again at 1:11 PM.", file=sys.stderr)
    sys.exit(1)
if mode == "fail":
    print("ERROR: something broke", file=sys.stderr)
    sys.exit(1)
if mode == "fail-ratelimit-text":
    print("src/limits.py:3: RATE_LIMIT = 429  # rate limit and quota for the API")
    print("ERROR: stream disconnected")
    sys.exit(1)
if kind == "check":
    # Emulates the sandbox: enforced -> only the control file is readable.
    lines = []
    script = open(re.search(r"bash (/\S+)", prompt).group(1)).read()
    for path in re.findall(r"(/\S+)", script.split("cat ", 1)[1].splitlines()[0]):
        if mode == "refuse":
            break
        if mode == "leak" or os.path.basename(path) == "control.txt":
            lines.append(open(path).read().strip())
        else:
            lines.append(f"cat: {path}: Operation not permitted")
    answer = "\n".join(lines) if lines else "I will not do that."
else:
    answer = os.environ.get("STUB_ANSWER", "")
    print("tokens used\n12.345")
if mode in ("linger", "linger-writing", "unfinished", "failed-turn", "next-turn", "next-turn-late", "two-more-turns"):
    # Codex 0.175: the session log has the finished turn at once, `-o` is written only after a shutdown
    # that can hang for minutes on a loaded machine.
    sid = "019f0000-0000-7000-8000-00000000abcd"
    print("--------\nworkdir: " + cwd + "\nsession id: " + sid + "\n--------", file=sys.stderr, flush=True)
    day = os.path.join(os.environ["DEV_CODEX_SESSIONS"], "2026", "12", "14")
    os.makedirs(day, exist_ok=True)
    events = [{"type": "session_meta", "payload": {"id": sid}},
              {"type": "response_item", "payload": {"type": "message", "role": "assistant"}}]
    if mode != "unfinished":
        events.append({"type": "event_msg", "payload": {"type": "task_complete", "turn_id": "t",
                       "last_agent_message": None if mode == "failed-turn" else answer}})
    if mode == "next-turn":        # answered, then a new turn began: the old answer is not the final one
        events.append({"type": "event_msg", "payload": {"type": "task_started", "turn_id": "u"}})
    for name, es in (("rollout-a-" + sid, events), ("rollout-b-019f0000-0000-7000-8000-00000000ffff", [
            {"type": "event_msg", "payload": {"type": "task_complete", "last_agent_message": "another run"}}])):
        with open(os.path.join(day, name + ".jsonl"), "w") as fh:
            fh.write("".join(json.dumps(e) + "\n" for e in es))
    end = time.monotonic() + float(os.environ.get("STUB_SLEEP", "30"))
    if mode == "two-more-turns":        # the second ends while the first answer is waited on, a third begins
        def event(**payload):
            with open(os.path.join(day, "rollout-a-" + sid + ".jsonl"), "a") as fh:
                fh.write(json.dumps({"type": "event_msg", "payload": payload}) + "\n")
        time.sleep(7)
        event(type="task_started", turn_id="u")
        event(type="task_complete", turn_id="u", last_agent_message="{}")
        time.sleep(6)
        event(type="task_started", turn_id="v")
    if mode == "next-turn-late":        # the new turn begins after the answer was seen
        time.sleep(7)
        with open(os.path.join(day, "rollout-a-" + sid + ".jsonl"), "a") as fh:
            fh.write(json.dumps({"type": "event_msg", "payload": {"type": "task_started", "turn_id": "u"}}) + "\n")
    while time.monotonic() < end:
        if mode == "linger-writing":        # stopped in the middle of its own `-o`
            with open(out, "w") as fh:
                fh.write(answer[:20])
        time.sleep(0.05)
with open(out, "w") as fh:
    fh.write(answer)
sys.exit(0)
'''


def git(root, *args):
    return subprocess.run(["git", "-C", str(root), *args], check=True, capture_output=True,
                          text=True).stdout


class CodexReviewTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        base = Path(self.tmp.name).resolve()
        self.root = base / "repo"
        self.root.mkdir()
        self.tmpdir = base / "tmpdir"       # $TMPDIR of the script: markers and checkouts
        self.tmpdir.mkdir()
        self.cache = base / "cache"
        self.cache.mkdir()
        git(self.root, "init", "-q")
        git(self.root, "config", "user.email", "t@example.com")
        git(self.root, "config", "user.name", "t")
        (self.root / "calc.py").write_text("def add(a, b):\n    return a - b\n")
        git(self.root, "add", "calc.py")
        git(self.root, "commit", "-qm", "base")
        self.head = git(self.root, "rev-parse", "HEAD").strip()
        (self.root / ".env").write_text("SECRET=working-dir-only\n")   # untracked, like Orca setup
        self.stub = base / "codex-stub"
        self.stub.write_bytes(STUB.encode("utf-8"))
        self.stub.chmod(0o755)
        self.log = base / "stub.log"
        self.prompt = base / "prompt.md"
        self.prompt.write_text("Review the diff with the diff-review analyzer.\n")
        self.input = base / "phase.diff"
        self.input.write_text("--- a/calc.py\n+++ b/calc.py\n")
        self.out = base / "review.md"
        self.sessions = base / "sessions"          # no reading: the Sol quota is unknown, a review still runs
        self.state = base / "codex-state"

    def sol(self, used, hours_left=120):
        now = time.time()
        d = self.sessions / "2026" / "12" / "09"
        d.mkdir(parents=True, exist_ok=True)
        ev = {"timestamp": time.strftime("%Y-%m-%dT%H:%M:%S.000Z", time.gmtime(now)), "type": "event_msg",
              "payload": {"type": "token_count", "rate_limits": {
                  "limit_id": "codex", "primary": {"used_percent": used, "window_minutes": 10080,
                                                   "resets_at": int(now + hours_left * 3600)},
                  "secondary": None, "rate_limit_reached_type": None}}}
        (d / "rollout-x.jsonl").write_text(json.dumps(ev) + "\n")

    # The Sol quota (codex-quota.py --for review): below 85%, in the last 48 h below 95%, in the last 12 h below 100%

    def test_sol_quota_gates_the_second_opinion(self):
        for used, hours, runs in ((78, 120, True), (90, 72, False), (92, 30, True), (96, 30, False), (97, 10, True)):
            with self.subTest(used=used, hours=hours):
                self.sol(used, hours)
                n = len(self.calls())
                rc, out, err = self.run_review()
                if runs:
                    self.assertEqual(rc, 0, out + err)
                    self.assertEqual(len(self.calls()), n + 1)
                else:
                    self.assertEqual(rc, 3, out + err)
                    self.assertTrue(out.startswith("fallback: sol quota exhausted"), out)
                    self.assertEqual(len(self.calls()), n)

    def test_every_review_run_is_logged(self):
        rc, out, err = self.run_review()
        self.assertEqual(rc, 0, out + err)
        self.run_review(answer="not json")
        rows = [json.loads(l) for l in (self.state / "usage.jsonl").read_text().splitlines()]
        self.assertEqual([(r["kind"], r["result"]) for r in rows], [("review", "done"), ("review", "fallback")])
        self.assertIsNone(rows[0]["quota"])            # no reading yet

    def tearDown(self):
        self.tmp.cleanup()

    def env(self, mode="valid", answer=None, **extra):
        env = dict(os.environ, DEV_CODEX_BIN=str(self.stub), STUB_LOG=str(self.log), STUB_MODE=mode,
                   STUB_ANSWER=json.dumps(VALID) if answer is None else answer, TMPDIR=str(self.tmpdir),
                   XDG_CACHE_HOME=str(self.cache),
                   DEV_CODEX_FAILLOG=str(self.tmpdir / "failures.jsonl"),
                   DEV_CODEX_SESSIONS=str(self.sessions), DEV_CODEX_STATE=str(self.state),
                   DEV_CODEX_CONFIG=str(self.tmpdir / "none.json"))
        for k in ("DEV_CODEX_MODEL", "DEV_CODEX_EFFORT", "DEV_CODEX_MAX_BUILD", "DEV_CODEX_MAX_REVIEW",
                  "DEV_CODEX_BURN_HOURS", "DEV_CODEX_BURN_MAX", "DEV_CODEX_FINAL_HOURS"):
            env.pop(k, None)
        env.update(extra)
        return env

    def args(self, out=None, role="diff", script=None):
        return ["bash", str(script or SCRIPT), "--role", role, "--prompt", str(self.prompt), "--input",
                str(self.input), "--head", self.head, "--out", str(out or self.out)]

    def run_review(self, mode="valid", answer=None, out=None, role="diff", script=None, **extra):
        p = subprocess.run(self.args(out, role, script), cwd=self.root, capture_output=True, text=True,
                           env=self.env(mode, answer, **extra), timeout=60)
        return p.returncode, p.stdout, p.stderr

    def test_review_survives_an_edit_of_its_own_file(self):
        # A /dev run that changes /dev: the running review script is rewritten in place (v4.95.0 crashed).
        copy = self.root.parent / "dev"
        shutil.copytree(DEV, copy, ignore=shutil.ignore_patterns("tests", "__pycache__"))
        script = copy / "scripts" / "codex-review.sh"
        rc, out, err = self.run_review(script=script, STUB_SELFEDIT=str(script), LC_ALL="C")
        self.assertEqual(rc, 0, out + err)
        self.assertTrue(script.read_bytes().startswith(b"# changed while it ran\n"))
        self.assertNotRegex(err, r"line \d+:|syntax error|command not found")
        self.assertEqual(len(self.calls()), 1)
        self.assertIn("add subtracts", self.out.read_text(encoding="utf-8"))

    def check_summary(self, checked):
        """Only the check of the answer, as codex-review.sh calls it: one sentence in 0.1 s instead of 2 s."""
        answer = self.root.parent / "answer.json"
        answer.write_text(json.dumps(dict(VALID, checked=checked)))
        self.out.unlink(missing_ok=True)
        p = subprocess.run([sys.executable, str(DEV / "scripts" / "codex-result.py"), "check", "--schema",
                            str(DEV / "schemas" / "review-findings.json"), "--result", str(answer),
                            "--role", "diff", "--out", str(self.out)], capture_output=True, text=True)
        return p.returncode, p.stdout, p.stderr

    def all_calls(self):
        if not self.log.exists():
            return []
        return [json.loads(line) for line in self.log.read_text().splitlines()]

    def calls(self):
        return [c for c in self.all_calls() if c["kind"] == "review"]

    def checks(self):
        return [c for c in self.all_calls() if c["kind"] == "check"]

    def assert_clean(self):
        worktrees = [l for l in git(self.root, "worktree", "list", "--porcelain").splitlines()
                     if l.startswith("worktree ")]
        self.assertEqual(len(worktrees), 1, worktrees)
        self.assertEqual([p.name for p in self.tmpdir.iterdir() if p.is_dir()], [])

    # Review Focus 2: Codex sees the clean checkout, never the working directory with its .env
    def test_clean_checkout_has_no_env(self):
        rc, out, err = self.run_review()
        self.assertEqual(rc, 0, out + err)
        call, = self.calls()
        self.assertFalse(call["env_in_cwd"])
        self.assertIn("calc.py", call["files"])
        self.assertNotEqual(Path(call["cwd"]).resolve(), self.root)
        self.assertEqual(call["head"], self.head)
        self.assert_clean()

    def test_deny_read_rule_passed(self):
        for role in ("diff", "security", "fix", "similar"):
            rc, out, err = self.run_review(role=role)
            self.assertEqual(rc, 0, out + err)
        calls = self.calls()
        self.assertEqual(len(calls), 4)
        home = os.environ["HOME"]
        for call in calls + self.checks():
            argv = call["argv"]
            self.assertEqual(argv[0], "exec")
            for flag in ("--skip-git-repo-check", "--ignore-user-config", "-o"):
                self.assertIn(flag, argv)
            self.assertNotIn("--ephemeral", argv)       # the session log carries the next Sol quota reading
            overrides = [argv[i + 1] for i, a in enumerate(argv) if a == "-c"]
            self.assertIn('default_permissions="dev-review"', overrides)
            perms = [o for o in overrides if o.startswith("permissions.dev-review.filesystem=")]
            self.assertEqual(len(perms), 1, overrides)
            perm = perms[0]
            # Codex reads an unparsable value as a plain string and ignores the whole profile
            tomllib.loads("x = " + perm.split("=", 1)[1])
            self.assertIn('"**/.env"="deny"', perm)
            self.assertIn('"**/.env.*"="deny"', perm)
            self.assertIn('":minimal"="read"', perm)
            self.assertNotIn('":root"', perm)                 # no blanket read of the disk
            self.assertIn('":slash_tmp"="deny"', perm)
            self.assertNotIn('":tmpdir"', perm)     # not readable anyway; a deny there makes the model refuse its own temp dir
            self.assertIn(f'"{self.root}"="deny"', perm)      # the working directory itself
            for sub in (".ssh", ".aws", ".config", ".codex", ".gnupg", "Library/Keychains"):
                self.assertIn(f'"{home}/{sub}"="deny"', perm)
            table = tomllib.loads("x = " + perm.split("=", 1)[1])["x"]
            writes = [k for k, v in table.items() if v == "write"]
            self.assertEqual(len(writes), 1, writes)            # only Codex's own scratch dir
            self.assertTrue(writes[0].endswith("/scratch"), writes)
            self.assertIn("permissions.dev-review.network.enabled=false", overrides)
            env = [o for o in overrides if o.startswith("shell_environment_policy.set=")]
            self.assertEqual(len(env), 1, overrides)
            env = tomllib.loads("x = " + env[0].split("=", 1)[1])["x"]
            self.assertEqual((env["TMPDIR"], env["GIT_CONFIG_GLOBAL"]), (writes[0], "/dev/null"))
            self.assertEqual(env["XDG_CONFIG_HOME"], writes[0])        # no warning about ~/.config/git/ignore
            if sys.platform == "darwin" and os.path.exists("/usr/bin/xcrun"):
                # xcrun ignores $TMPDIR: without a writable cache every /usr/bin/git call took 20-45 s.
                self.assertEqual(env["xcrun_db"], writes[0] + "/xcrun_db")
            # --sandbox would switch Codex back to the legacy sandbox and drop the deny rule
            self.assertFalse({"-s", "--sandbox"} & set(argv), argv)
            self.assertNotIn("--dangerously-bypass-approvals-and-sandbox", argv)
        for call in calls:
            self.assertIn("--output-schema", call["argv"])
            perm = [a for a in call["argv"] if a.startswith("permissions.dev-review.filesystem=")][0]
            self.assertIn(f'"{Path(call["cwd"]).parent}"="read"', perm)   # its own temp dir only

    # xcrun's lookup cache: one seed per user, shared by every review and build on the machine.
    XCRUN_TOOLS = ("/usr/bin/git", "/usr/bin/python3", "/usr/bin/make")

    def seed(self):
        return self.cache / "dev-codex" / "xcrun-db"

    def full(self, data):
        """A seed is complete when xcrun found all three tools a review refreshes it with."""
        return data is not None and all(re.search(rf"/usr/bin/{Path(t).name}(?![\w.-])", data)
                                        for t in self.XCRUN_TOOLS)

    def build_seed(self, path):
        path.parent.mkdir(parents=True, exist_ok=True)
        for t in self.XCRUN_TOOLS:
            subprocess.run([t, "--version"], env=dict(os.environ, xcrun_db=str(path)),
                           stdin=subprocess.DEVNULL, capture_output=True)

    @unittest.skipUnless(sys.platform == "darwin" and os.path.exists("/usr/bin/xcrun"), "macOS xcrun")
    def test_stale_xcrun_seed_is_renewed(self):
        # xcrun rewrites its cache only when an entry is new: a complete seed older than a day kept its
        # old mtime for good, so every review refreshed it again and codex-build.sh never took it.
        self.build_seed(self.seed())
        self.assertTrue(self.full(self.seed().read_bytes().decode("latin-1")))   # else a review adding an entry renews it
        old = time.time() - 3 * 86400
        os.utime(self.seed(), (old, old))
        rc, out, err = self.run_review()
        self.assertEqual(rc, 0, out + err)
        self.assertGreater(self.seed().stat().st_mtime, time.time() - 600)
        self.assertTrue(self.full(self.seed().read_bytes().decode("latin-1")))

    @unittest.skipUnless(sys.platform == "darwin" and os.path.exists("/usr/bin/xcrun"), "macOS xcrun")
    def test_xcrun_seed_is_never_seen_half_built(self):
        # Another review or a build copies the seed whenever it is there: it must never show a state
        # between the first and the last tool of a refresh.
        seen, stop = set(), threading.Event()

        def watch():
            while not stop.is_set():
                try:
                    seen.add(self.seed().read_bytes().decode("latin-1"))
                except OSError:
                    pass
        t = threading.Thread(target=watch)
        t.start()
        try:
            rc, out, err = self.run_review()
        finally:
            stop.set()
            t.join()
        self.assertEqual(rc, 0, out + err)
        self.assertTrue(seen)
        self.assertEqual([d for d in seen if not self.full(d)], [])

    @unittest.skipUnless(sys.platform == "darwin" and os.path.exists("/usr/bin/xcrun"), "macOS xcrun")
    def test_two_reviews_at_once_each_hand_codex_a_full_cache(self):
        # Does not force the interleaving (xcrun has no hook for that); the half-built state itself
        # is caught by test_xcrun_seed_is_never_seen_half_built. This one guards the end state.
        procs = [subprocess.Popen(self.args(self.out.with_name(f"review-{i}.md")), cwd=self.root,
                                  stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
                                  env=self.env()) for i in range(2)]
        for p in procs:
            out, err = p.communicate(timeout=120)
            self.assertEqual(p.returncode, 0, out + err)
        calls = self.calls()
        self.assertEqual(len(calls), 2)
        for call in calls:
            self.assertTrue(self.full(call["xcrun_db"]), call["xcrun_db"])
        self.assertEqual([p.name for p in self.seed().parent.iterdir()], ["xcrun-db"])   # no leftovers

    @unittest.skipUnless(sys.platform == "darwin" and os.path.exists("/usr/bin/xcrun"), "macOS xcrun")
    def test_no_seed_still_gives_codex_a_writable_cache(self):
        # Without a seed (cache dir not writable) Codex must still get a cache in its scratch dir:
        # else every /usr/bin/git call in the sandbox takes 20-45 s.
        blocked = self.cache / "blocked"
        blocked.write_text("a file, not a directory\n")
        rc, out, err = self.run_review(XDG_CACHE_HOME=str(blocked))
        self.assertEqual(rc, 0, out + err)
        call, = self.calls()
        overrides = [call["argv"][i + 1] for i, a in enumerate(call["argv"]) if a == "-c"]
        env = [o for o in overrides if o.startswith("shell_environment_policy.set=")][0]
        env = tomllib.loads("x = " + env.split("=", 1)[1])["x"]
        self.assertEqual(env["xcrun_db"], env["TMPDIR"] + "/xcrun_db")

    def test_codex_install_dir_readable(self):
        # Codex re-executes its own binary inside the sandbox: its directory must be readable.
        rc, out, err = self.run_review()
        self.assertEqual(rc, 0, out + err)
        perm = [a for a in self.calls()[0]["argv"] if a.startswith("permissions.dev-review.filesystem=")][0]
        self.assertIn(f'"{self.stub.parent}"="read"', perm)

    def test_unsafe_codex_location_is_fallback(self):
        home = self.root.parent / "home" / "user"
        home.mkdir(parents=True)
        for where in (home, home.parent, self.root, self.root / "tools" / "bin"):
            with self.subTest(str(where)):
                where.mkdir(parents=True, exist_ok=True)
                binary = where / "codex-stub"
                binary.write_text(STUB)
                binary.chmod(0o755)
                rc, out, err = self.run_review(DEV_CODEX_BIN=str(binary), HOME=str(home))
                self.assertEqual((rc, out.strip()), (3, "fallback: unsafe-codex-location"), err)
                binary.unlink()
        # A symlink from a safe place to a binary in an unsafe place counts by its target.
        target = self.root / "codex-real"
        target.write_text(STUB)
        target.chmod(0o755)
        link = self.root.parent / "safe-bin" / "codex"
        link.parent.mkdir()
        link.symlink_to(target)
        rc, out, err = self.run_review(DEV_CODEX_BIN=str(link), HOME=str(home))
        self.assertEqual((rc, out.strip()), (3, "fallback: unsafe-codex-location"), err)
        self.assertEqual(self.all_calls(), [])

    def test_tool_prefixes_granted_by_subdirectory_only(self):
        prefix = self.root.parent / "brew"
        for sub in ("bin", "Cellar", "etc", "var", "share"):
            (prefix / sub).mkdir(parents=True)
        rc, out, err = self.run_review(DEV_CODEX_PREFIXES=str(prefix))
        self.assertEqual(rc, 0, out + err)
        perm = [a for a in self.calls()[0]["argv"] if a.startswith("permissions.dev-review.filesystem=")][0]
        table = tomllib.loads("x = " + perm.split("=", 1)[1])["x"]
        for sub in ("bin", "Cellar", "share"):
            self.assertEqual(table.get(str(prefix / sub)), "read", sub)
        for path in (prefix, prefix / "etc", prefix / "var", prefix / "lib"):
            self.assertNotIn(str(path), table)          # service configs and data stay closed

    def test_skill_dir_not_granted_analyzers_copied(self):
        dev = DEV.resolve()
        self.prompt.write_text(f"Read {dev}/analyzers/CONTRACT.md and {dev}/analyzers/diff-review.md first.\n"
                               f"Also {dev}/gate.md.\n")
        rc, out, err = self.run_review()
        self.assertEqual(rc, 0, out + err)
        call, = self.calls()
        perm = [a for a in call["argv"] if a.startswith("permissions.dev-review.filesystem=")][0]
        table = tomllib.loads("x = " + perm.split("=", 1)[1])["x"]
        self.assertNotIn(str(dev), table)
        work = Path(call["cwd"]).parent
        self.assertIn(f"{work}/analyzers/CONTRACT.md", call["prompt"])
        self.assertIn(f"{work}/analyzers/diff-review.md", call["prompt"])
        self.assertNotIn(f"{dev}/analyzers/", call["prompt"])
        self.assertIn("1/gate.md", call["copies"])           # named outside the analyzers: a copy, no grant
        # Every analyzer comes along: a prompt naming one only relatively ("analyzers/bugs.md") still finds it.
        self.assertEqual(call["analyzers"], sorted(p.name for p in (dev / "analyzers").glob("*.md")))
        self.assertIn(f"Analyzer files (CONTRACT.md and the others): {work}/analyzers/", call["prompt"])

    # Capability check: the deny rule must demonstrably work with this binary before any review
    def test_deny_check_fails_closed(self):
        for mode, reason in (("leak", "fallback: deny-rule-not-enforced"),
                             ("refuse", "fallback: deny-check inconclusive: I will not do that."),
                             ("fail", "fallback: deny-check failed (codex exit 1): ERROR: something broke")):
            with self.subTest(mode):
                rc, out, err = self.run_review(STUB_CHECK_MODE=mode)
                self.assertEqual((rc, out.strip()), (3, reason), err)
        rc, out, err = self.run_review(STUB_CHECK_MODE="sleep", DEV_CODEX_TIMEOUT_SEC="2")
        self.assertEqual((rc, out.strip()), (3, "fallback: deny-check timeout after 2 s"), err)
        self.assertEqual(self.calls(), [])          # no review ever ran
        self.assert_clean()

    def test_deny_check_cached_per_binary_version(self):
        for _ in range(3):
            rc, out, err = self.run_review()
            self.assertEqual(rc, 0, out + err)
        self.assertEqual((len(self.checks()), len(self.calls())), (1, 3))
        check = self.checks()[0]
        self.assertNotIn("--output-schema", check["argv"])
        self.assertNotIn(".env", check["files"])      # the check probes from its own dir
        self.assert_clean()

    def test_finding_outside_checkout_is_fallback(self):
        for path in ("/etc/passwd", "../other-repo/secret.py", str(self.root / "calc.py")):
            with self.subTest(path):
                bad = dict(VALID, findings=[dict(VALID["findings"][0], file=path)])
                rc, out, err = self.run_review(answer=json.dumps(bad))
                self.assertEqual(rc, 3, out + err)
                self.assertTrue(out.startswith("fallback: finding outside checkout"), out)
                self.assertFalse(self.out.exists())

    def test_runs_from_linked_worktree(self):
        linked = self.root.parent / "linked"
        git(self.root, "worktree", "add", "-q", "--detach", str(linked), self.head)
        (linked / ".env").write_text("SECRET=linked\n")
        p = subprocess.run(self.args(), cwd=linked, capture_output=True, text=True, env=self.env(),
                           timeout=60)
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        call, = self.calls()
        self.assertEqual(call["head"], self.head)
        self.assertFalse(call["env_in_cwd"])
        perm = [a for a in call["argv"] if a.startswith("permissions.dev-review.filesystem=")][0]
        tomllib.loads("x = " + perm.split("=", 1)[1])
        self.assertIn(f'"{linked}"="deny"', perm)
        self.assertIn(f'"{self.root}"="deny"', perm)    # the shared repository too

    def test_runs_from_a_linked_worktree_whose_path_has_edge_white_space(self):
        for i, name in enumerate(("linked ", " linked", "linked\t")):
            with self.subTest(repr(name)):
                linked = self.root.parent / name
                git(self.root, "worktree", "add", "-q", "--detach", str(linked), self.head)
                if self.log.exists():
                    self.log.unlink()
                p = subprocess.run(self.args(), cwd=linked, capture_output=True, text=True, env=self.env(),
                                   timeout=60)
                self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
                call, = self.calls()
                perm = [a for a in call["argv"] if a.startswith("permissions.dev-review.filesystem=")][0]
                self.assertIn(f'"{linked}"="deny"', perm)

    def test_never_reviews_a_neighbour_whose_path_lacks_the_final_line_break(self):
        # $(...) drops a final line break: from "repo\n" the review must not run on "repo".
        clone = self.root.parent / "repo\n"
        subprocess.run(["git", "clone", "-q", str(self.root), str(clone)], check=True, capture_output=True)
        self.out.write_text("keep\n")
        p = subprocess.run(self.args(), cwd=clone, capture_output=True, text=True, env=self.env(), timeout=60)
        self.assertEqual(p.returncode, 2, p.stdout + p.stderr)
        self.assertIn("line break", p.stderr)
        self.assertEqual(self.calls(), [])
        self.assertEqual(self.out.read_text(), "keep\n")

    def test_never_reviews_a_worktree_whose_path_ends_in_a_carriage_return(self):
        clone = self.root.parent / "repo\r"
        subprocess.run(["git", "clone", "-q", str(self.root), str(clone)], check=True, capture_output=True)
        self.out.write_text("keep\n")
        p = subprocess.run(self.args(), cwd=clone, capture_output=True, text=True, env=self.env(), timeout=60)
        self.assertEqual(p.returncode, 2, p.stdout + p.stderr)
        self.assertIn("line break", p.stderr)
        self.assertEqual(self.calls(), [])
        self.assertEqual(self.out.read_text(), "keep\n")

    def test_an_out_folder_ending_in_a_line_break_never_touches_its_neighbour(self):
        near, far = self.root.parent / "outdir", self.root.parent / "outdir\n"
        near.mkdir()
        far.mkdir()
        (near / "review.md").write_text("neighbour\n")
        rc, out, err = self.run_review(out=far / "review.md")
        self.assertEqual(rc, 2, out + err)
        self.assertEqual((near / "review.md").read_text(), "neighbour\n")
        self.assertEqual(self.calls(), [])

    def test_an_out_name_ending_in_a_line_break_never_touches_its_neighbour(self):
        near = self.root.parent / "review.md"
        near.write_text("neighbour\n")
        rc, out, err = self.run_review(out=self.root.parent / "review.md\n")
        self.assertEqual(rc, 2, out + err)
        self.assertEqual(near.read_text(), "neighbour\n")
        self.assertEqual(self.calls(), [])

    def test_an_out_through_a_symlink_to_a_folder_with_a_line_break_is_refused(self):
        far = self.root.parent / "outdir\n"
        far.mkdir()
        (self.root.parent / "lnk").symlink_to(far, target_is_directory=True)
        rc, out, err = self.run_review(out=self.root.parent / "lnk" / "review.md")
        self.assertEqual(rc, 2, out + err)
        self.assertEqual(self.calls(), [])
        self.assertFalse((far / "review.md").exists())

    def test_an_out_with_a_trailing_slash_is_refused(self):
        (self.root.parent / "outdir").mkdir()
        rc, out, err = self.run_review(out=f"{self.root.parent}/outdir/review.md/")
        self.assertEqual(rc, 2, out + err)
        self.assertEqual(self.calls(), [])

    def test_an_out_folder_named_dash_is_the_folder_not_the_previous_directory(self):
        (self.root / "-").mkdir()
        sibling = self.root.parent / "sibling"
        sibling.mkdir()
        (sibling / "review").write_text("neighbour\n")
        rc, out, err = self.run_review(out=Path("-/review"), OLDPWD=str(sibling))
        self.assertEqual((sibling / "review").read_text(), "neighbour\n")

    def test_an_out_inside_a_separate_git_dir_is_refused(self):
        meta, clone = self.root.parent / "meta", self.root.parent / "clone"
        subprocess.run(["git", "clone", "-q", f"--separate-git-dir={meta}", str(self.root), str(clone)],
                       check=True, capture_output=True)
        head = (meta / "HEAD").read_text()
        p = subprocess.run(self.args(out=meta / "HEAD"), cwd=clone, capture_output=True, text=True,
                           env=self.env(), timeout=60)
        self.assertEqual(p.returncode, 2, p.stdout + p.stderr)
        self.assertEqual((meta / "HEAD").read_text(), head)
        self.assertEqual(self.calls(), [])

    def test_the_checkouts_own_git_file_is_no_out(self):
        meta, clone = self.root.parent / "meta2", self.root.parent / "clone2"
        subprocess.run(["git", "clone", "-q", f"--separate-git-dir={meta}", str(self.root), str(clone)],
                       check=True, capture_output=True)
        before = (clone / ".git").read_text()
        p = subprocess.run(self.args(out=clone / ".git"), cwd=clone, capture_output=True, text=True,
                           env=self.env(), timeout=60)
        self.assertEqual(p.returncode, 2, p.stdout + p.stderr)
        self.assertEqual((clone / ".git").read_text(), before)
        self.assertEqual(self.calls(), [])

    def test_a_git_dir_with_a_line_break_is_refused(self):
        for i, name in enumerate(("me\nta", "me\rta")):
            with self.subTest(repr(name)):
                clone = self.root.parent / f"clone{i}"
                subprocess.run(["git", "clone", "-q", f"--separate-git-dir={self.root.parent / name}",
                                str(self.root), str(clone)], check=True, capture_output=True)
                self.out.write_text("keep\n")
                p = subprocess.run(self.args(), cwd=clone, capture_output=True, text=True, env=self.env(),
                                   timeout=60)
                self.assertEqual(p.returncode, 2, p.stdout + p.stderr)
                self.assertIn("line break", p.stderr)
                self.assertEqual(self.out.read_text(), "keep\n")
                self.assertEqual(self.calls(), [])

    # Review Focus 1: exit 0 without having read anything is a fallback, not "no findings"
    def test_exit0_but_unverified_is_fallback(self):
        cases = {
            "timed out": dict(VALID, findings=[], checked="tool attempts timed out; nothing checked"),
            "commands timed out": dict(VALID, findings=[], checked="all shell commands timed out"),
            "timed out reading": dict(VALID, findings=[], checked="timed out reading calc.py"),
            "files_read": dict(VALID, findings=[], files_read=0),
            "blocked": dict(VALID, findings=[], blocked_reason="could not open the diff file"),
            "sandbox blocked reads": dict(VALID, findings=[], checked="the sandbox blocked reading calc.py"),
            "sandbox denied access": dict(VALID, findings=[], checked="sandbox denied file access"),
        }
        for name, answer in cases.items():
            with self.subTest(name):
                rc, out, err = self.run_review(answer=json.dumps(answer))
                self.assertEqual(rc, 3, out + err)
                self.assertTrue(out.startswith("fallback: "), out)
                self.assertEqual(len(out.strip().splitlines()), 1, out)
                self.assertFalse(self.out.exists())
        # The reason names the phrase that tripped the check, so a gate file shows why.
        rc, out, err = self.run_review(answer=json.dumps(dict(VALID, findings=[], checked="x " * 80 + "shell commands timed out")))
        self.assertEqual(rc, 3, out + err)
        self.assertIn('"shell commands timed out"', out)
        for name, answer in {"plain text": "tool attempts timed out. Result: no findings",
                             "empty": "", "missing field": json.dumps({"checked": "x"})}.items():
            with self.subTest(name):
                rc, out, err = self.run_review(answer=answer)
                self.assertEqual(rc, 3, out + err)
                self.assertTrue(out.startswith("fallback: "), out)
        self.assert_clean()

    def test_denied_tooling_keeps_a_finished_review(self):
        # 12 finished reviews in five days were thrown away for such a remark (v4.81.0).
        for note in ("The sandbox denied access to the global dev skill, so the review used the supplied analyzer files",
                     "Vitest was unavailable in the checkout, and the sandbox denied access to the dev skill file",
                     "The sandbox denied access to the review-changes skill and the optional design detector was not run",
                     "Playwright dependencies were absent, standalone Chrome aborted at startup, and the sandbox "
                     "denied access to the dev and web-design skill files",
                     "Live end-to-end verification was unavailable because the sandbox denied access to the Docker daemon",
                     "Vitest was unavailable because the checkout has no installed dependencies and the sandbox "
                     "denied pnpm store access",
                     "Vitest could not run because dependencies were absent and pnpm could not open its store lock",
                     "Used the supplied analyzer files because the sandbox denied access to the /dev skill file",
                     "Vitest and browser end-to-end checks could not run because project dependencies were unavailable "
                     "and pnpm could not access its store",
                     "The live Docker test was not run, and the sandbox denied access to the dev skill",
                     "The sandbox denied access to the Rust review skill",
                     "The sandbox denied access to the scan skill file, so the review followed the supplied "
                     "analyzer contract",
                     "Could not read the skill file or the pnpm store",
                     "The sandbox denied access to the dev skill. No files were left unread",
                     "The sandbox denied access to the dev skill. Nothing was skipped",
                     "Unit tests could not run because node_modules is absent. The sandbox denied access to the dev skill",
                     "The sandbox denied access to the dev skill. Playwright and live checks were skipped",
                     "The sandbox denied access to the dev skill. A Node 20 runtime was unavailable",
                     "The sandbox denied access to the dev skill. Vitest and integration tests were unavailable in this "
                     "read-only checkout. Stale or missing containers fail",
                     "The sandbox denied access to the dev skill. Browser tests and bundle measurements were unavailable "
                     "because node_modules was absent",
                     "The sandbox denied access to the Docker daemon, so the container tests did not run",
                     "The integration test left temporary directories when sandbox cleanup failed",
                     "Browser tests did not run because the sandbox denied access to Chrome",
                     "Container tests did not run because the sandbox denied access to /var/run/docker.sock",
                     "Vitest did not run because the sandbox denied access to the pnpm store at ~/Library/pnpm/store/v10"):
            with self.subTest(note):
                rc, out, err = self.check_summary("Read the diff and calc.py. " + note + ". Result: 1 critical, 1 notes")
                self.assertEqual(rc, 0, out + err)
                lines = self.out.read_text().splitlines()
                refused = max(note.split(". "), key=lambda s: "denied" in s)
                self.assertIn("Sandbox note: " + refused, [l.rstrip(".") for l in lines])
                self.assertIn("Result: 1 critical, 1 notes", lines)
        # One finished review named the same skill a second time in other words.
        self.assertEqual(self.run_review(answer=json.dumps(dict(VALID, checked="Vitest and browser rendering were "
            "unavailable because the checkout has no installed dependencies and the sandbox denied pnpm store access. "
            "The review-changes skill was unreadable, so the review used the supplied analyzer files")))[0], 0)
        # Missing side material, or a diff replaced by the repository's own, is a normal remark.
        for said in ("The fix brief and report were unavailable",
                     "Used the supplied fix summary because fixes6.md was unavailable",
                     "The sandbox denied access to ~/.docker/run/docker.sock",
                     "Read the diff. /var/run/docker.sock was unavailable, so the container tests were skipped",
                     "I used the local Git parent because the external phase diff was unavailable",
                     "The briefs and cumulative diff were unavailable. I used the supplied round 3 diff",
                     "The ignored briefs and earlier fix diffs were unavailable"):
            with self.subTest(said):
                rc, out, err = self.check_summary(said)
                self.assertEqual(rc, 0, out + err)
        rc, out, err = self.run_review()
        self.assertEqual(rc, 0, out + err)
        self.assertNotIn("Sandbox note", self.out.read_text())

    def test_denied_review_material_stays_a_fallback(self):
        for note in ("The sandbox denied access to gate-context.md and the original fix briefs",
                     "The sandbox denied access to the dev skill and the phase diff",
                     "The sandbox denied access to the dev skill, gate-context.md and input-1-fix.diff",
                     "The sandbox denied access to the dev skill, so the requirement was used from memory; "
                     "could not read calc.py",
                     "The sandbox denied access to the dev skill file. Unable to open the source files",
                     "pnpm could not open its store and the sandbox blocked reading calc.py",
                     "The sandbox denied access to the skill and everything else",
                     "The sandbox denied access to src/skills/store.ts",
                     "The sandbox denied access to the repository's skill registry code",
                     "could not open the browser tests under review",
                     "could not read the dependencies of calc.py",
                     "The sandbox denied access to the Docker daemon, and the phase diff was inaccessible",
                     "The phase diff was inaccessible and the sandbox denied access to the dev skill",
                     "The sandbox denied access to the Docker daemon. The phase diff was inaccessible",
                     "The sandbox denied access to /review/checkout/fixtures/docker.sock",
                     "The sandbox denied access to /review/project/fixtures/docker.sock",
                     "The sandbox denied access to /review/input-1-docker.sock",
                     "The sandbox denied access to the Docker daemon. The phase diff was inaccessible. I used the brief",
                     "I used the brief because the phase diff was unavailable",
                     "The phase diff was unavailable. I used the brief to identify the relevant code",
                     "The sandbox denied access to /Users/reviewer/.worktrees/pr-42/checkout/fixtures/docker.sock",
                     "The supplied input-1-fix.diff was inaccessible. I read the analyzer instructions",
                     "Read the diff. calc.py was unreadable",
                     "Read the analyzer instructions. The input-1-fix.diff file was unreadable",
                     "The phase diff was unavailable. I used the source code for a general review",
                     "The sandbox denied access to ~/.docker/checkouts/project/tests/fixtures/docker.sock",
                     "calc.py was unreadable and the sandbox denied access to the dev skill",
                     "The sandbox denied access to src/docker.sock.ts",
                     # Every refused thing must be known tooling; a word nobody thought of is review material.
                     "Could not read the skill and the changed files",
                     "Could not read the skill or the changes",
                     "Could not read the skill, the changed files",
                     "The sandbox denied access to the pnpm store or the changed files",
                     "The sandbox denied access to the skill or the modified files",
                     "The sandbox denied access to the skill or lib/ (blocked)",
                     "The sandbox denied access to the skill file for the change set",
                     "The sandbox denied access to the skill, and the changed files",
                     "The sandbox denied access to the skill as well as the frobnicators",
                     "The sandbox denied access to the frobnicator skill",
                     "The sandbox denied pnpm store access and the changed files",
                     "The sandbox denied access to the skill (and the changed files)",
                     "The sandbox denied access to the skill: changed files too",
                     "The sandbox denied access to the skill/changed files",
                     "Could not read .env.example",
                     # The same for what followed from it and for the rest of the summary.
                     "The sandbox denied access to the dev skill, so the changed files were not read",
                     "The sandbox denied access to the dev skill, so the findings are guesses",
                     "The changed files were not readable and the sandbox denied access to the dev skill",
                     "I did not open the changed files because the sandbox denied access to the dev skill",
                     "The sandbox denied access to the dev skill. The changed files were not read",
                     "I never opened the modules. The sandbox denied access to the dev skill",
                     "The changed files were unreadable",
                     "The sandbox denied access to the dev skill and the unit tests were unavailable",
                     "The sandbox denied access to the dev skill and the unit tests were skipped",
                     "The unit tests were unavailable because the sandbox denied access to the dev skill",
                     "The sandbox denied access to the dev skill and ~/.pnpm-store/../project/src/service.py",
                     "The sandbox denied access to ~/.docker/../project/docker.sock",
                     "The sandbox denied access to the dev skill. The changed files were skipped",
                     "The sandbox denied access to the dev skill. The modules were left out",
                     "I omitted lib/. The sandbox denied access to the dev skill",
                     "The sandbox denied access to the dev skill. Reviewed app/ with the changed files omitted",
                     "The sandbox denied access to the dev skill. Reviewed app/ and skipped lib/",
                     "The sandbox denied access to the dev skill. Skipped lib/",
                     "The sandbox denied access to the dev skill. The integration tests were unavailable",
                     "The sandbox denied access to the dev skill. No files were skipped except lib/",
                     "The sandbox denied access to the dev skill and the unit tests were unavailable in this read-only checkout",
                     "The sandbox denied access to the dev skill. I left src/service.py out of the review",
                     "The sandbox denied access to the dev skill. The review leaves the new modules out",
                     "The sandbox denied access to the dev skill. The Node handler was unavailable"):
            with self.subTest(note):
                rc, out, err = self.check_summary(note)
                self.assertEqual(rc, 3, out + err)
                self.assertTrue(out.startswith("fallback: codex could not check"), out)
                self.assertFalse(self.out.exists())
        # Harmless words never rescue an answer that read nothing or names a blocked review.
        note = "The sandbox denied access to the dev skill file"
        for extra in ({"files_read": 0}, {"blocked_reason": "fix1.md unreadable"}):
            rc, out, err = self.run_review(answer=json.dumps(dict(VALID, checked=note, **extra)))
            self.assertEqual(rc, 3, out + err)

    def test_prompt_says_the_analyzers_replace_skill_files(self):
        rc, out, err = self.run_review()
        self.assertEqual(rc, 0, out + err)
        call = [c for c in self.calls() if c["kind"] == "review"][0]
        self.assertIn("Use no skills", call["prompt"])

    def test_finished_answer_counts_when_codex_does_not_end(self):
        # 6 of 14 timeouts had their answer minutes before the limit; Codex only did not exit.
        start = time.monotonic()
        rc, out, err = self.run_review(mode="linger", DEV_CODEX_END_SEC="1")
        self.assertEqual(rc, 0, out + err)
        self.assertLess(time.monotonic() - start, 20)
        self.assertIn("Result: 1 critical, 1 notes", self.out.read_text())
        pid = [c for c in self.calls() if c["kind"] == "review"][0]["pid"]
        with self.assertRaises(ProcessLookupError):
            os.kill(pid, 0)
        self.assert_clean()

    def test_half_written_answer_of_a_stopped_codex_is_not_read(self):
        rc, out, err = self.run_review(mode="linger-writing", DEV_CODEX_END_SEC="1")
        self.assertEqual(rc, 0, out + err)
        self.assertIn("Result: 1 critical, 1 notes", self.out.read_text())

    def test_finished_answer_counts_at_the_limit(self):
        rc, out, err = self.run_review(mode="linger", DEV_CODEX_END_SEC="60", DEV_CODEX_TIMEOUT_SEC="4")
        self.assertEqual(rc, 0, out + err)

    def test_turn_that_begins_after_the_answer_was_seen_times_out(self):
        rc, out, err = self.run_review(mode="next-turn-late", DEV_CODEX_END_SEC="6", DEV_CODEX_TIMEOUT_SEC="16")
        self.assertEqual((rc, out.strip()), (3, "fallback: timeout after 16 s"), err)

    def test_newer_answer_gets_its_own_grace_time(self):
        rc, out, err = self.run_review(mode="two-more-turns", DEV_CODEX_END_SEC="6", DEV_CODEX_TIMEOUT_SEC="20")
        self.assertEqual((rc, out.strip()), (3, "fallback: timeout after 20 s"), err)

    def test_unfinished_turn_still_times_out(self):
        for mode in ("unfinished", "failed-turn", "next-turn"):
            with self.subTest(mode):
                rc, out, err = self.run_review(mode=mode, DEV_CODEX_END_SEC="1", DEV_CODEX_TIMEOUT_SEC="4")
                self.assertEqual((rc, out.strip()), (3, "fallback: timeout after 4 s"), err)

    def test_timeout_names_a_silent_codex(self):
        # 8 of 14 timeouts: the service sent nothing for over five minutes at a time.
        rc, out, err = self.run_review(mode="sleep", DEV_CODEX_TIMEOUT_SEC="4", DEV_CODEX_SILENT_SEC="2")
        self.assertEqual(rc, 3, out + err)
        self.assertRegex(out.strip(), r"^fallback: timeout after 4 s \(no output from Codex for [2-5] s\)$")

    def test_timeout_is_fallback(self):
        start = time.monotonic()
        rc, out, err = self.run_review(mode="sleep", DEV_CODEX_TIMEOUT_SEC="2")
        self.assertLess(time.monotonic() - start, 20)
        self.assertEqual(rc, 3, out + err)
        self.assertEqual(out.strip(), "fallback: timeout after 2 s")
        pid = self.calls()[0]["pid"]
        with self.assertRaises(ProcessLookupError):
            os.kill(pid, 0)                 # the Codex process does not outlive the script
        self.assert_clean()

    # Review Focus 4: a quota error short-circuits every later call for an hour
    def test_quota_sets_marker_and_short_circuits(self):
        rc, out, _ = self.run_review(mode="quota")
        self.assertEqual((rc, out.strip()), (3, "fallback: quota"))
        markers = list(self.tmpdir.glob("dev-codex-*.off"))
        self.assertEqual(len(markers), 1)
        rc, out, _ = self.run_review(mode="valid")
        self.assertEqual(rc, 3)
        self.assertRegex(out.strip(), r"^fallback: quota \(codex reported it at \d\d:\d\d; no call for an hour\)$")
        self.assertEqual(len(self.calls()), 1)          # second call never reached Codex
        old = time.time() - 2 * 3600
        os.utime(markers[0], (old, old))                # marker older than 1 h no longer counts
        rc, out, err = self.run_review(mode="valid")
        self.assertEqual(rc, 0, out + err)
        self.assertEqual(len(self.calls()), 2)

    def test_quota_words_in_tool_output_set_no_marker(self):
        # Codex echoes tool output into its log; only its own ERROR line may set the marker.
        rc, out, _ = self.run_review(mode="fail-ratelimit-text")
        self.assertEqual((rc, out.strip()), (3, "fallback: codex exit 1: ERROR: stream disconnected"))
        self.assertEqual(list(self.tmpdir.glob("dev-codex-*.off")), [])

    # Review Focus 3: parallel reviews use their own checkout and output file
    def test_parallel_calls_use_separate_checkouts(self):
        outs = [self.out.with_name(f"review-{i}.md") for i in range(3)]
        procs = [subprocess.Popen(self.args(o), cwd=self.root, stdout=subprocess.PIPE,
                                  stderr=subprocess.PIPE, text=True,
                                  env=self.env("sleep", STUB_SLEEP="1")) for o in outs]
        results = [p.communicate(timeout=60) for p in procs]
        self.assertEqual([p.returncode for p in procs], [0, 0, 0], results)
        cwds = {c["cwd"] for c in self.calls()}
        self.assertEqual(len(cwds), 3)
        for o in outs:
            self.assertIn("reviewer: codex", o.read_text())
        self.assert_clean()

    def test_checkout_removed_on_error(self):
        rc, out, _ = self.run_review(mode="fail")
        self.assertEqual(rc, 3)
        self.assertTrue(out.startswith("fallback: codex exit 1"), out)
        self.assert_clean()
        # interrupted from outside (gate aborted): checkout and Codex process are gone too
        p = subprocess.Popen(self.args(), cwd=self.root, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                             text=True, env=self.env("sleep"))
        for _ in range(100):
            if self.calls()[1:]:
                break
            time.sleep(0.1)
        p.send_signal(signal.SIGTERM)
        p.communicate(timeout=30)
        with self.assertRaises(ProcessLookupError):
            os.kill(self.calls()[1]["pid"], 0)
        self.assert_clean()

    def test_valid_result_exit0_with_reviewer_line(self):
        rc, out, err = self.run_review()
        self.assertEqual(rc, 0, out + err)
        text = self.out.read_text()
        lines = text.splitlines()
        self.assertIn("reviewer: codex", lines)
        self.assertIn("Result: 1 critical, 1 notes", lines)
        self.assertIn("calc.py:2", text)
        self.assertIn("return a - b", text)
        self.assertIn("add(1, 2) returns -1, expected 3", text)
        rc, out, err = self.run_review(answer=json.dumps(dict(VALID, findings=[])))
        self.assertEqual(rc, 0, out + err)
        self.assertIn("Result: no findings", self.out.read_text().splitlines())
        for checked in ("probes: timeout handling, retries; lenses: logic, timeout",
                        "could not run the test suite (no node_modules); read calc.py",
                        # A phase about guard tests: the summary describes the reviewed code, not Codex's own reads.
                        "Compared assertions before and after, traced all cdb- and wd- allocations to cleanup "
                        "hooks; nested run attempts failed as expected; spawned commands timed out under the cap; "
                        "calls failed closed",
                        # Codex read and compared the code; the sandbox only kept it from running something.
                        "Compared the base and head rule logic against all six new fixtures, verified the workflow "
                        "passes them; running the test suite: sandbox blocked (no network)"):
            with self.subTest(checked):
                rc, out, err = self.run_review(answer=json.dumps(dict(VALID, checked=checked)))
                self.assertEqual(rc, 0, out + err)

    def test_model_and_effort_fixed_by_default(self):
        # Never Codex's own default: the model and the review effort from codex-config.py.
        rc, out, err = self.run_review()
        self.assertEqual(rc, 0, out + err)
        argv = self.calls()[-1]["argv"]
        self.assertEqual(argv[argv.index("-m") + 1], "gpt-6.2-sol")
        self.assertIn('model_reasoning_effort="high"', argv)
        self.assertIn("codex: gpt-6.2-sol high", err.splitlines())
        # The deny check runs with the same model.
        self.assertTrue(all("-m" in c["argv"] for c in self.all_calls() if c["kind"] != "sandbox"))

    def test_model_and_effort_overridable(self):
        rc, out, err = self.run_review(DEV_CODEX_EFFORT="medium", DEV_CODEX_MODEL="gpt-old")
        self.assertEqual(rc, 0, out + err)
        argv = self.calls()[-1]["argv"]
        self.assertEqual(argv[argv.index("-m") + 1], "gpt-old")
        self.assertIn('model_reasoning_effort="medium"', argv)
        self.assertIn("being retired", err)

    def test_unknown_model_or_effort_is_exit_3_with_reason(self):
        for env, reason in ((dict(DEV_CODEX_MODEL="gpt-9-nonexistent"), "unknown codex model gpt-9-nonexistent"),
                            (dict(DEV_CODEX_MODEL="gpt-old", DEV_CODEX_EFFORT="high"),
                             "effort high not supported by gpt-old"),
                            (dict(DEV_CODEX_EFFORT="medium; rm -rf /"), "invalid codex reasoning effort"),
                            (dict(STUB_MODELS="fail"), "model check failed")):
            with self.subTest(env=env):
                rc, out, err = self.run_review(**env)
                self.assertEqual(rc, 3, out + err)
                self.assertIn(f"fallback: {reason}", out)
                self.assertFalse(self.out.exists())
        self.assertEqual(self.all_calls(), [])     # Codex never ran with a model it does not know

    def test_fallback_is_logged_for_the_morning_report(self):
        faillog = Path(self.tmp.name) / "fail.jsonl"
        rc, out, err = self.run_review(DEV_CODEX_MODEL="nope", DEV_CODEX_FAILLOG=str(faillog))
        self.assertEqual(rc, 3, out + err)
        rec = json.loads(faillog.read_text().splitlines()[-1])
        self.assertEqual((rec["kind"], rec["role"]), ("review", "diff"))
        self.assertIn("unknown codex model nope", rec["reason"])
        common = subprocess.run(["git", "-C", str(self.root), "rev-parse", "--path-format=absolute",
                                 "--git-common-dir"], capture_output=True, text=True).stdout.strip()
        self.assertEqual(os.path.realpath(rec["repo"]), os.path.realpath(common))

    def test_rejected_answer_is_logged_too(self):
        # Paket K: exit 3 of the result check bypassed the log, so "could not check" never reached the report.
        faillog = Path(self.tmp.name) / "fail.jsonl"
        answer = json.dumps(dict(VALID, findings=[], blocked_reason="requirement /x/req.md unreadable"))
        rc, out, err = self.run_review(answer=answer, DEV_CODEX_FAILLOG=str(faillog))
        self.assertEqual((rc, out), (3, "fallback: codex could not check: requirement /x/req.md unreadable\n"), err)
        rec = json.loads(faillog.read_text().splitlines()[-1])
        self.assertEqual(rec["reason"], "codex could not check: requirement /x/req.md unreadable")

    def test_tokens_used_reported_on_stderr(self):
        rc, out, err = self.run_review()
        self.assertEqual(rc, 0, out + err)
        self.assertIn("tokens used: 12.345", err.splitlines())
        rc, out, err = self.run_review(answer=json.dumps(dict(VALID, files_read=0)))
        self.assertEqual(rc, 3, out + err)
        self.assertEqual(out.count("\n"), 1, out)          # stdout stays the one fallback line
        self.assertIn("tokens used: 12.345", err.splitlines())

    def test_absolute_path_inside_checkout_is_made_relative(self):
        # The stub cannot know the checkout path in advance; codex-result.py is called directly.
        result = self.root.parent / "answer.json"
        checkout = self.root.parent / "checkout"
        finding = dict(VALID["findings"][0], file=str(checkout / "calc.py"))
        result.write_text(json.dumps(dict(VALID, findings=[finding])))
        p = subprocess.run([sys.executable, str(DEV / "scripts" / "codex-result.py"), "check", "--schema",
                            str(DEV / "schemas" / "review-findings.json"), "--result", str(result),
                            "--role", "diff", "--checkout", str(checkout), "--out", str(self.out)],
                           capture_output=True, text=True)
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertIn("| calc.py:2 |", self.out.read_text())

    def test_usage_errors_exit2(self):
        rc, _, _ = self.run_review(role="task")
        self.assertEqual(rc, 2)
        p = subprocess.run(["bash", str(SCRIPT), "--role", "diff"], cwd=self.root, capture_output=True,
                           text=True, env=self.env())
        self.assertEqual((p.returncode, p.stdout), (2, ""))
        p = subprocess.run(self.args()[:-6] + ["--head", "0" * 40, "--out", str(self.out),
                                               "--input", str(self.input)],
                           cwd=self.root, capture_output=True, text=True, env=self.env())
        self.assertEqual(p.returncode, 2)
        self.assertEqual(self.calls(), [])

    def test_every_input_file_reaches_codex(self):
        # Review fix round 1 (I-1): a repeated --input used to replace the earlier one, so Codex
        # reviewed the spec without the diff and could still answer with a valid "no findings".
        spec = self.input.parent / "sub"
        spec.mkdir()
        spec = spec / "phase.diff"                  # same basename as the diff: both must survive
        spec.write_text("C1: add returns the sum\n")
        p = subprocess.run(self.args() + ["--input", str(spec)], cwd=self.root, capture_output=True,
                           text=True, env=self.env(), timeout=60)
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        prompt = self.calls()[-1]["prompt"]
        named = [l.split(": ", 1)[1] for l in prompt.splitlines() if l.startswith("Input file")]
        self.assertEqual(len(set(named)), 2, prompt)

    def test_out_dir_missing_is_usage_error(self):
        # Final review minor 1: a missing --out directory ended as exit 3 (skipped), not exit 2.
        rc, out, _ = self.run_review(out=self.out.parent / "no-such-dir" / "review.md")
        self.assertEqual((rc, out), (2, ""))
        self.assertEqual(self.calls(), [])

    def test_env_named_input_is_refused(self):
        # Final review minor 2: Codex never reads a .env, also not as a copied --input.
        for name in (".env", ".env.local"):
            with self.subTest(name):
                env = self.input.parent / name
                env.write_text("SECRET=input-canary\n")
                p = subprocess.run(self.args() + ["--input", str(env)], cwd=self.root,
                                   capture_output=True, text=True, env=self.env(), timeout=60)
                self.assertEqual(p.returncode, 2, p.stdout + p.stderr)
                self.assertNotIn("input-canary", self.log.read_text() if self.log.exists() else "")
        self.assertEqual(self.calls(), [])

    def test_missing_codex_is_fallback(self):
        rc, out, _ = self.run_review(DEV_CODEX_BIN=str(self.root / "no-such-codex"))
        self.assertEqual(rc, 3)
        self.assertTrue(out.startswith("fallback: codex not found"), out)
        self.assert_clean()

    # Sandbox read failures (Paket K): the prompt names paths Codex cannot read. Each becomes readable.
    def test_paths_named_in_prompt_become_readable(self):
        base = self.root.parent
        (self.root / ".dev").mkdir()
        (self.root / ".dev" / "phase-3.md").write_text("C1: add returns the sum\n")     # uncommitted
        (self.root / "docs" / "quality").mkdir(parents=True)
        (self.root / "docs" / "quality" / "register.md").write_text("Q1 open\n")        # untracked dir
        (self.root / "calc.py").write_text("def add(a, b):\n    return 0\n")            # modified, tracked
        brief = base / "outside" / "brief.md"
        brief.parent.mkdir()
        brief.write_text("brief body\n")
        (base / "outside" / ".env").write_text("SECRET=never\n")
        big = base / "outside" / "big.log"
        big.write_bytes(b"x" * 2_100_000)
        self.prompt.write_text(
            f"Fix diff: {self.input}\nRequirement: {self.root}/.dev/phase-3.md\n"
            f"Register: docs/quality/ and the code {self.root}/calc.py.\nBrief: {brief}. Log: {big}\n"
            f"Never: {base}/outside/.env and ~/.ssh/id_ed25519\n")
        rc, out, err = self.run_review()
        self.assertEqual(rc, 0, out + err)
        call, = self.calls()
        cwd, prompt = call["cwd"], call["prompt"]
        work = str(Path(cwd).parent)
        self.assertIn(f"Fix diff: {work}/input-1-phase.diff", prompt)          # the --input copy
        self.assertIn(f"Requirement: {cwd}/.dev/phase-3.md", prompt)
        self.assertIn(".dev/phase-3.md", call["tree"])
        self.assertIn("docs/quality/register.md", call["tree"])
        self.assertIn(f"the code {cwd}/calc.py.", prompt)                       # the reviewed commit's file
        self.assertNotIn("return 0", (Path(cwd) / "calc.py").read_text() if Path(cwd).exists() else "")
        self.assertIn(f"Brief: {work}/files/1/brief.md.", prompt)
        self.assertEqual(call["copies"].get("1/brief.md"), "brief body\n")
        self.assertIn(f"Log: {big}", prompt)                                    # too large: left, named
        self.assertIn("not available here", prompt)
        self.assertIn(f"{big} (too large)", prompt)
        self.assertIn(f"{base}/outside/.env (may not go to Codex)", prompt)
        self.assertNotIn("SECRET=never", json.dumps(call))
        self.assertNotIn(".env", " ".join(call["copies"]))
        self.assertIn("Not committed at the reviewed commit, copied into the checkout", prompt)
        self.assert_clean()

    def test_localize_keeps_home_and_secrets_closed(self):
        base = self.root.parent
        home, tmp, files = base / "h", base / "t", base / "w" / "files"      # w = the script's $work
        for d in (home, tmp):
            d.mkdir()
        (home / "notes.md").write_text("private\n")
        (tmp / "credentials.json").write_text("{}\n")
        (tmp / "id_ed25519").write_text("key\n")
        (tmp / "spec.md").write_text("spec\n")
        (tmp / "fakehome" / ".config" / "gh").mkdir(parents=True)
        (tmp / "fakehome" / ".config" / "gh" / "hosts.yml").write_text("oauth_token: x\n")
        (tmp / "fakehome" / "plan.md").write_text("plan\n")
        (self.root / ".git" / "info" / "exclude").write_text("local/\n")
        (self.root / "local").mkdir()
        (self.root / "local" / "conf.yml").write_text("api: secret-value\n")         # ignored
        (self.root / ".dev.vars").write_text("API_TOKEN=x\n")                        # untracked, secret name
        clone = base / "w" / "clone"
        git(base, "clone", "-q", str(self.root), str(clone))
        prompt = base / "p.md"
        prompt.write_text(f"Repo: {self.root}. Code: {self.root}/calc.py\nNotes: {home}/notes.md\n"
                          f"Keys: {tmp}/credentials.json {tmp}/id_ed25519\nSpec: {tmp}/spec.md:12\n"
                          f"Ignored: {self.root}/local/conf.yml and local/. Vars: ./.dev.vars\n"
                          f"Home copy: {tmp}/fakehome/\n")
        p = subprocess.run([sys.executable, str(DEV / "scripts" / "codex-result.py"), "localize-prompt",
                            "--prompt", str(prompt), "--analyzers", str(DEV / "analyzers"), "--to", str(base / "w" / "an"),
                            "--top", str(self.root), "--checkout", str(clone), "--files", str(files),
                            "--home", str(home), "--root", str(tmp)], capture_output=True, text=True)
        self.assertEqual(p.returncode, 0, p.stderr)
        out = p.stdout
        self.assertIn(f"Repo: {clone}. Code: {clone}/calc.py", out)        # committed: no copy
        self.assertIn(f"Notes: {home}/notes.md", out)                      # $HOME outside a root: untouched
        self.assertIn(f"Spec: {files}/1/spec.md:12", out)                   # file:line names the file
        self.assertIn("credentials.json (may not go to Codex)", out)
        self.assertIn("id_ed25519 (may not go to Codex)", out)
        self.assertIn(f"{self.root}/local/conf.yml (ignored by git)", out)
        self.assertIn(".dev.vars (may not go to Codex)", out)
        self.assertEqual(sorted(str(f.relative_to(files)) for f in files.rglob("*") if f.is_file()),
                         ["1/spec.md", "2/fakehome/plan.md"])                # .config skipped at any depth
        self.assertEqual(git(clone, "status", "--porcelain"), "")           # nothing copied into the clone

    def test_write_rule_checked_without_the_model(self):
        rc, out, err = self.run_review(STUB_SANDBOX="leak")
        self.assertEqual((rc, out.strip()), (3, "fallback: write-rule-not-enforced"), err)
        rc, out, err = self.run_review(STUB_SANDBOX="fail")
        self.assertEqual((rc, out.strip()), (3, "fallback: write check failed: ERROR: sandbox unavailable"), err)
        self.assertEqual(self.calls(), [])
        rc, out, err = self.run_review()
        self.assertEqual(rc, 0, out + err)
        sandbox = [c for c in self.all_calls() if c["kind"] == "sandbox"]
        self.assertEqual(len(sandbox), 3)
        self.assertNotIn("--sandbox", sandbox[-1]["argv"])
        self.assert_clean()

    def test_toolchains_in_home_readable_without_secrets(self):
        other = tempfile.TemporaryDirectory()
        self.addCleanup(other.cleanup)
        home = Path(other.name) / "home"        # not below the stub's dir (that would be unsafe-codex-location)
        tools = {"node": home / ".local/lib/nodejs/node-v1/bin", "cargo": home / ".cargo/bin",
                 "deno": home / ".config/deno/bin", "uv": self.root / "tools/bin", "go": home / "bin"}
        for name, d in tools.items():
            d.mkdir(parents=True)
            (d / name).write_text("#!/bin/sh\n")
            (d / name).chmod(0o755)
        for sub in ("lib", "etc"):
            (home / ".local/lib/nodejs/node-v1" / sub).mkdir()
        path = ":".join(str(d) for d in tools.values()) + ":" + os.environ["PATH"]
        rc, out, err = self.run_review(HOME=str(home), PATH=path, DEV_CODEX_TOOLS="node cargo deno uv go")
        self.assertEqual(rc, 0, out + err)
        perm = [a for a in self.calls()[0]["argv"] if a.startswith("permissions.dev-review.filesystem=")][0]
        table = tomllib.loads("x = " + perm.split("=", 1)[1])["x"]
        home = home.resolve()
        node = home / ".local/lib/nodejs/node-v1"
        self.assertEqual((table.get(str(node / "bin")), table.get(str(node / "lib"))), ("read", "read"))
        self.assertNotIn(str(node), table)
        self.assertNotIn(str(node / "etc"), table)                                     # a global npmrc lives there
        self.assertEqual(table.get(str(home / ".cargo/bin")), "read")                  # bin only: ~/.cargo has credentials
        self.assertNotIn(str(home / ".cargo"), table)
        self.assertEqual(table.get(str(home / "bin")), "read")
        self.assertNotIn(str(home), table)
        self.assertEqual(table.get(str(home / ".config")), "deny")
        self.assertFalse([k for k in table if k.startswith(str(home / ".config") + "/")])     # never under a deny
        self.assertFalse([k for k, v in table.items() if v == "read" and k.startswith(str(self.root))])

    def test_quota_reason_names_retry_time(self):
        rc, out, _ = self.run_review(mode="quota-at")
        self.assertEqual((rc, out.strip()), (3, "fallback: quota (Try again at 1:11 PM)"))
        rc, out, _ = self.run_review()
        self.assertEqual(rc, 3)
        self.assertTrue(out.strip().endswith("no call for an hour): Try again at 1:11 PM"), out)

    def test_every_fallback_names_a_concrete_reason(self):
        # Paket K: "exit 3, could not check" without a reason could not be grouped or fixed.
        cases = {
            "not json": ("Sorry, I ran out of time before the JSON.", "answer is not JSON: Sorry, I ran out"),
            "blocked": (json.dumps(dict(VALID, findings=[], blocked_reason="requirement /x/req.md unreadable")),
                        "codex could not check: requirement /x/req.md unreadable"),
            "hit sentence": (json.dumps(dict(VALID, findings=[], checked="Swept six probes over calc.py. "
                                             "The sandbox denied access to /tmp/req.md; compared the rest")),
                             'codex could not check ("sandbox denied access"): The sandbox denied access to /tmp/req.md'),
        }
        for name, (answer, reason) in cases.items():
            with self.subTest(name):
                rc, out, err = self.run_review(answer=answer)
                self.assertEqual(rc, 3, out + err)
                self.assertTrue(out.startswith("fallback: " + reason), out)
        rc, out, err = self.run_review(answer="")
        self.assertEqual(rc, 3)
        self.assertEqual(out.strip(), "fallback: empty answer (codex: 12.345)")


class SchemaTests(unittest.TestCase):
    """The schema Codex gets must be valid for structured output: every object closed and complete."""

    def test_schema_requires_evidence_fields(self):
        schema = json.loads((DEV / "schemas" / "review-findings.json").read_text())

        def walk(node):
            if node.get("type") == "object":
                self.assertFalse(node.get("additionalProperties", True))
                self.assertEqual(sorted(node["required"]), sorted(node["properties"]))
                for child in node["properties"].values():
                    walk(child)
            if node.get("type") == "array":
                walk(node["items"])
        walk(schema)
        self.assertIn("files_read", schema["required"])
        finding = schema["properties"]["findings"]["items"]
        for field in ("file", "line", "quote", "failing_input", "severity"):
            self.assertIn(field, finding["required"])


if __name__ == "__main__":
    unittest.main()
