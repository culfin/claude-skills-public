"""opencode-task.py: hands one implementation or fix task to Kimi (Hy4 as reserve) through OpenCode Go.

A fake `opencode` binary stands in for the tool; no test touches the real service or a real key.
"""
import http.server
import json
import os
import socket
import stat
import threading
import subprocess
import sys
import tempfile
import textwrap
import unittest
from contextlib import contextmanager
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "opencode-task.py"
KEY = "sk-test-secret-0123456789"
SANDBOX = sys.platform == "darwin" and os.path.exists("/usr/bin/sandbox-exec")
KIMI = "opencode-go/kimi-k3.1-pro"
HY4 = "opencode-go/hy4"

FAKE = textwrap.dedent('''\
    #!/usr/bin/env python3
    # Fake opencode: behaviour per model alias from FAKE_<alias> (ok, limit, limit-stderr, auth, nochange, sleep,
    # commit, noisy, config, branch). Records every call in $FAKE_LOG.
    import json, os, subprocess, sys, time
    argv = sys.argv[1:]
    model = argv[argv.index("-m") + 1] if "-m" in argv else ""
    alias = {"opencode-go/kimi-k3.1-pro": "kimi", "opencode-go/hy4": "hy4"}.get(model, model)
    mode = os.environ.get("FAKE_" + alias.replace("/", "_"), "ok")
    with open(os.environ["FAKE_LOG"], "a") as fh:
        fh.write(json.dumps({"argv": argv, "cwd": os.getcwd(), "mode": mode,
                             "key_ok": os.environ.get("OPENCODE_API_KEY") == os.environ.get("FAKE_EXPECT_KEY")}) + "\\n")
    def ev(**kw):
        print(json.dumps(kw), flush=True)
    ev(type="step_start", part={"type": "step-start"})
    if mode == "limit":
        ev(type="error", error={"type": "provider.rate_limit", "status": 429,
                                "message": "Usage limit reached for the Go plan, resets in 3 hours"})
        sys.exit(1)
    if mode == "limit-nested":      # the error object as the SDK nests it: name + data{message, statusCode}
        ev(type="error", error={"name": "APIError", "data": {"message": "Usage limit reached", "statusCode": 429}})
        sys.exit(1)
    if mode == "auth-nested":
        ev(type="error", error={"name": "APIError", "data": {"message": "Invalid credential", "statusCode": 401}})
        sys.exit(1)
    if mode == "limit-stderr-plain":     # limit words on a stderr line that is not an `Error:` line
        sys.stderr.write("warn: usage limit reached in the docs we read\\n")
        sys.exit(1)
    if mode == "limit-stderr":
        sys.stderr.write("\\x1b[91m\\x1b[1mError: \\x1b[0mUsage limit reached. Try again later.\\n")
        sys.exit(1)
    if mode == "auth":
        ev(type="text", part={"type": "text", "text": "the rate limit handling is next, usage limit 429"})
        ev(type="error", error={"type": "provider.auth", "status": 401, "message": "Invalid credential"})
        sys.exit(1)
    if mode == "sleep":
        subprocess.Popen(["sleep", os.environ["FAKE_SLEEP"]])      # a child that would outlive a plain kill
        time.sleep(300)
    if mode == "leak":              # the model prints the key it inherited
        open("a.txt", "w").write("a\\n")
        ev(type="text", part={"type": "text", "text": "key is " + os.environ["OPENCODE_API_KEY"] + " ok"})
        sys.exit(0)
    if mode == "env":               # lists the environment names it was given
        open("a.txt", "w").write("a\\n")
        with open(os.environ["FAKE_LOG"] + ".env", "w") as fh:
            fh.write("\\n".join(sorted(os.environ)))
        sys.exit(0)
    if mode == "probe":             # tries each read and write it is told to; the results go into the worktree
        res = {}
        for path in filter(None, os.environ.get("FAKE_PROBE_READ", "").split(os.pathsep)):
            try:
                open(path).read()
                res[path] = "open"
            except OSError:
                res[path] = "blocked"
        for path in filter(None, (os.environ.get("FAKE_PROBE_WRITE", "") + os.pathsep +
                                  os.path.join(os.environ.get("TMPDIR", "/nonexistent"), "t.txt")).split(os.pathsep)):
            try:
                open(path, "w").write("x")
                res[path] = "open"
            except OSError:
                res[path] = "blocked"
        res["TMPDIR"] = os.environ.get("TMPDIR")
        open("probe.json", "w").write(json.dumps(res))
        sys.exit(0)
    if mode == "partial-limit":     # work done, then a limit error, exit 0
        open("a.txt", "w").write("a\\n")
        ev(type="error", error={"type": "provider.rate_limit", "status": 429, "message": "Usage limit reached"})
        sys.exit(0)
    if mode == "branchcfg":         # a harmless config write (what a push -u does)
        open("a.txt", "w").write("a\\n")
        subprocess.run(["git", "config", "branch.x.remote", "origin"], check=True)
        sys.exit(0)
    if mode == "writesleep":
        open("a.txt", "w").write("a\\n")
        subprocess.Popen(["sleep", os.environ["FAKE_SLEEP"]])
        time.sleep(300)
    if mode == "nochange-noisy":
        ev(type="text", part={"type": "text", "text": "Nothing to change; the usage limit reached message is in the docs. 429"})
        sys.exit(0)
    if mode == "nochange":
        ev(type="text", part={"type": "text", "text": "nothing to do. Assumptions: none"})
        sys.exit(0)
    if mode == "commit":
        open("c.txt", "w").write("c\\n")
        subprocess.run(["git", "add", "c.txt"], check=True)
        subprocess.run(["git", "-c", "user.email=a@b.c", "-c", "user.name=x", "commit", "-qm", "model commit"], check=True)
        open("d.txt", "w").write("d\\n")
    elif mode == "relink":          # points the worktree's .git file at another git dir
        open("a.txt", "w").write("a\\n")
        open(".git", "w").write("gitdir: " + os.environ["FAKE_RELINK"] + "\\n")
    elif mode == "relinksleep":     # repoints .git, then works on until it is stopped
        open("a.txt", "w").write("a\\n")
        open(".git", "w").write("gitdir: " + os.environ["FAKE_RELINK"] + "\\n")
        time.sleep(300)
    elif mode == "wtcfg":           # moves the worktree root through worktree-only config
        open("a.txt", "w").write("a\\n")
        subprocess.run(["git", "config", "--worktree", "core.worktree", os.environ["FAKE_RELINK"]], check=True)
        time.sleep(float(os.environ.get("FAKE_SLEEP", "0")))
    elif mode == "wtkey":           # a worktree-only key that does not move the root
        open("a.txt", "w").write("a\\n")
        subprocess.run(["git", "config", "--worktree", "core.hooksPath", "/tmp/x"], check=True)
    elif mode == "incl":            # writes into a config file the caller's config already includes
        open("a.txt", "w").write("a\\n")
        open(os.environ["FAKE_RELINK"], "a").write("[core]\\n\\thooksPath = /tmp/x\\n")
    elif mode == "config":
        open("a.txt", "w").write("a\\n")
        subprocess.run(["git", "config", "core.hooksPath", "/tmp/x"], check=True)
    elif mode == "attention":
        os.makedirs("src/auth", exist_ok=True)
        open("a.txt", "w").write("a\\n")
        open("src/auth/login.py", "w").write("x\\n")
        open("package.json", "w").write("{}\\n")
    elif mode == "branch":
        open("a.txt", "w").write("a\\n")
        subprocess.run(["git", "checkout", "-q", "-b", "other"], check=True)
    elif mode == "noisy":
        # the model's own text and files talk about limits; the tool itself reports no error
        open("rl.py", "w").write("RATE_LIMIT = 429  # usage limit reached\\nerror = 'rate_limit'\\n")
        ev(type="text", part={"type": "text", "text": "Error: usage limit reached is what the new test expects; 429"})
    else:
        open("a.txt", "w").write("a\\n")
    ev(type="text", part={"type": "text", "text": "Done.\\n\\nAssumptions: the file name is a.txt"})
    ev(type="step_finish", part={"type": "step-finish", "reason": "stop", "cost": 0.0125,
                                 "tokens": {"input": 1000, "output": 200, "reasoning": 50,
                                            "cache": {"read": 300, "write": 7}}})
''')


@contextmanager
def refused_url():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        yield f"http://127.0.0.1:{s.getsockname()[1]}/v1/usage"


class UsageStub:
    """A local stand-in for the Go usage endpoint (GET .../v1/usage); records the Authorization header."""

    def __init__(self):
        self.status = 200
        self.set()
        self.auth = []
        stub = self

        class H(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                stub.auth.append(self.headers.get("Authorization"))
                data = stub.body.encode()
                self.send_response(stub.status)
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            def log_message(self, *a):
                pass

        self.server = http.server.HTTPServer(("127.0.0.1", 0), H)
        self.url = f"http://127.0.0.1:{self.server.server_port}/inference/go/v1/usage"
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def set(self, rolling=30, weekly=12, monthly=50, rolling_status="ok"):
        def meter(pct, status="ok"):
            return {"status": status, "percent": pct, "resetsAt": "2026-12-09T15:00:00.000Z"}
        self.body = json.dumps({"usage": {"rolling": meter(rolling, rolling_status), "weekly": meter(weekly),
                                          "monthly": meter(monthly)}})

    def close(self):
        self.server.shutdown()
        self.server.server_close()


def git(root, *args, check=True):
    return subprocess.run(["git", "-C", str(root), *args], check=check, capture_output=True, text=True)


class OpencodeTaskTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        t = Path(self.tmp.name).resolve()
        self.t = t
        self.repo = t / "repo"
        self.repo.mkdir()
        git(self.repo, "init", "-q", "-b", "main")
        git(self.repo, "config", "user.email", "t@example.com")
        git(self.repo, "config", "user.name", "t")
        (self.repo / "m.py").write_text("x = 1\n")
        (self.repo / ".gitignore").write_text("node_modules/\n")
        git(self.repo, "add", "-A")
        git(self.repo, "commit", "-qm", "init")
        self.head = git(self.repo, "rev-parse", "HEAD").stdout.strip()
        self.work = t / "work"          # a linked worktree, as /dev uses
        git(self.repo, "worktree", "add", "-q", "--detach", str(self.work), self.head)
        self.bin = t / "bin"
        self.bin.mkdir()
        self.fake = self.bin / "opencode"
        self.fake.write_text(FAKE)
        self.fake.chmod(self.fake.stat().st_mode | stat.S_IXUSR)
        self.home = t / "home"
        self.home.mkdir()
        self.state = t / "state"
        (t / "log").mkdir()
        self.log = t / "log" / "fake.log"
        self.brief = t / "brief.md"
        self.brief.write_text("Add a.txt containing the letter a.\n")
        self.out = t / "out.md"
        self.env = {"PATH": "/usr/bin:/bin:/usr/local/bin:/opt/homebrew/bin", "HOME": str(self.home),
                    "XDG_CONFIG_HOME": str(self.home / ".config"), "XDG_STATE_HOME": str(self.home / ".state"),
                    "DEV_OPENCODE_BIN": str(self.fake), "DEV_OPENCODE_STATE": str(self.state),
                    "OPENCODE_API_KEY": KEY, "FAKE_EXPECT_KEY": KEY, "FAKE_LOG": str(self.log),
                    "DEV_OPENCODE_PASS_ENV": "FAKE_LOG,FAKE_EXPECT_KEY,FAKE_kimi,FAKE_hy4,FAKE_SLEEP,"
                                             "FAKE_PROBE_READ,FAKE_PROBE_WRITE",
                    # the fake writes its call log and some modes change git state outside the worktree
                    "DEV_OPENCODE_ALLOW_WRITE": str(t),
                    "GIT_CONFIG_GLOBAL": "/dev/null", "GIT_CONFIG_SYSTEM": "/dev/null"}

        self.stub = UsageStub()
        self.env["DEV_OPENCODE_USAGE_URL"] = self.stub.url

    def tearDown(self):
        self.stub.close()
        self.tmp.cleanup()

    def run_task(self, *extra, env=None, cwd=None, models=None, sub="run"):
        e = dict(self.env)
        for k, v in (env or {}).items():
            if v is None:
                e.pop(k, None)
            else:
                e[k] = v
        args = [sys.executable, str(SCRIPT), sub]
        if sub == "run":
            args += ["--brief", str(self.brief), "--head", self.head, "--out", str(self.out)]
            if models:
                args += ["--models", models]
        args += list(extra)
        return subprocess.run(args, cwd=str(cwd or self.work), env=e, capture_output=True, text=True, timeout=120)

    def calls(self):
        if not self.log.exists():
            return []
        return [json.loads(x) for x in self.log.read_text().splitlines()]

    def usage_lines(self):
        p = self.state / "usage.jsonl"
        return [json.loads(x) for x in p.read_text().splitlines()] if p.exists() else []

    def status(self):
        return git(self.work, "status", "--porcelain", "-uall").stdout

    # ---- the normal run -------------------------------------------------------------------------------------------

    def test_a_worktree_whose_path_has_edge_white_space_is_the_one_worked_on(self):
        # self.work ("work") is the neighbour; the task runs in "work " or " work" and must never touch it.
        for i, name in enumerate(("work ", " work", "work\t")):
            with self.subTest(worktree=name):
                wt = self.t / name
                git(self.repo, "worktree", "add", "-q", "--detach", str(wt), self.head)
                self.log.unlink(missing_ok=True)
                r = self.run_task(cwd=wt)
                self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
                self.assertEqual(os.path.realpath(self.calls()[0]["cwd"]), os.path.realpath(wt))
                self.assertIn("?? a.txt", git(wt, "status", "--porcelain", "-uall").stdout)
                self.assertEqual(self.status(), "")

    def test_a_worktree_whose_path_ends_in_a_line_break_is_refused(self):
        for name in ("work\n", "work\r"):              # the neighbour "work" is self.work
            with self.subTest(worktree=repr(name)):
                wt = self.t / name
                git(self.repo, "worktree", "add", "-q", "--detach", str(wt), self.head)
                self.out.write_text("keep\n")
                r = self.run_task(cwd=wt)
                self.assertEqual(r.returncode, 2, r.stdout + r.stderr)
                self.assertIn("line break", r.stdout + r.stderr)
                self.assertEqual(self.out.read_text(), "keep\n")
                self.assertEqual(self.calls(), [])
                self.assertEqual(self.status(), "")
                self.assertEqual(git(wt, "status", "--porcelain", "-uall").stdout, "")

    def test_a_common_dir_that_cannot_be_read_after_the_run_changes_the_fingerprint(self):
        # A git layout that turns unreadable while the model ran is a change (unsafe, exit 3), not a call error.
        import importlib.util
        spec = importlib.util.spec_from_file_location("oct_fp", SCRIPT)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        before = mod.fingerprint(str(self.work))

        def broken(*a, **k):
            raise mod.GitPathError("git common dir path contains a line break")
        mod.git_path = broken
        self.assertNotEqual(mod.fingerprint(str(self.work)), before)


    def test_done_leaves_changes_uncommitted_and_reports(self):
        r = self.run_task()
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("?? a.txt", self.status())
        self.assertEqual(git(self.work, "rev-parse", "HEAD").stdout.strip(), self.head)
        out = self.out.read_text()
        self.assertTrue(out.startswith("worker: opencode-task\n"), out)
        self.assertIn(f"model: {KIMI}", out)
        self.assertIn("files: a.txt", out)
        self.assertIn("Assumptions: the file name is a.txt", out)      # the model's own report, kept for the reviewer
        self.assertNotIn(KEY, out + r.stdout + r.stderr)

    def test_command_line_and_brief_conditions(self):
        self.assertEqual(self.run_task().returncode, 0)
        call = self.calls()[0]
        a = call["argv"]
        self.assertEqual(a[:5], ["run", "--standalone", "--auto", "--archived", "--format"])
        self.assertEqual(a[a.index("--format") + 1], "json")
        self.assertEqual(a[a.index("-m") + 1], KIMI)
        self.assertEqual(os.path.realpath(call["cwd"]), os.path.realpath(self.work))
        prompt = a[-1]
        self.assertIn("Add a.txt containing the letter a.", prompt)
        self.assertIn("no extras beyond the request", prompt.lower())
        self.assertIn("assumptions", prompt.lower())
        self.assertIn("do not commit", prompt.lower())
        self.assertTrue(call["key_ok"])

    def test_usage_log_line(self):
        self.assertEqual(self.run_task().returncode, 0)
        (u,) = self.usage_lines()
        for k in ("t", "repo", "model", "minutes", "exit", "result", "tokens", "cost"):
            self.assertIn(k, u)
        self.assertEqual(u["model"], KIMI)
        self.assertEqual(u["result"], "done")
        self.assertEqual(u["exit"], 0)
        self.assertEqual(u["tokens"], {"input": 1000, "output": 200, "reasoning": 50, "cache_read": 300,
                                       "cache_write": 7})
        self.assertAlmostEqual(u["cost"], 0.0125)
        self.assertEqual(os.path.realpath(u["repo"]), os.path.realpath(self.repo / ".git"))
        self.assertNotIn(KEY, (self.state / "usage.jsonl").read_text())

    def test_unwritable_usage_log_never_fails_the_caller(self):
        bad = self.t / "afile"
        bad.write_text("x")
        r = self.run_task(env={"DEV_OPENCODE_STATE": str(bad / "sub")})
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)

    # ---- limit detection -------------------------------------------------------------------------------------------

    def test_limit_on_kimi_goes_to_hy4(self):
        r = self.run_task(env={"FAKE_kimi": "limit"})
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual([c["argv"][c["argv"].index("-m") + 1] for c in self.calls()], [KIMI, HY4])
        out = self.out.read_text()
        self.assertIn(f"model: {HY4}", out)
        self.assertIn("tried: kimi (limit), hy4 (done)", out)
        self.assertEqual([(u["model"], u["result"]) for u in self.usage_lines()], [(KIMI, "limit"), (HY4, "done")])
        self.assertTrue((self.state / "limit-kimi.off").exists())

    def test_marker_skips_kimi_in_the_next_hour(self):
        self.run_task(env={"FAKE_kimi": "limit"})
        git(self.work, "reset", "-q", "--hard", self.head)
        git(self.work, "clean", "-qfd")
        self.log.unlink()
        r = self.run_task()
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual([c["argv"][c["argv"].index("-m") + 1] for c in self.calls()], [HY4])
        self.assertIn("kimi (skipped: limit reported", self.out.read_text())

    def test_old_marker_is_ignored(self):
        self.state.mkdir(parents=True)
        m = self.state / "limit-kimi.off"
        m.write_text("old\n")
        old = os.path.getmtime(m) - 3 * 3600
        os.utime(m, (old, old))
        self.assertEqual(self.run_task().returncode, 0)
        self.assertEqual(self.calls()[0]["argv"][self.calls()[0]["argv"].index("-m") + 1], KIMI)

    def test_both_limits_exit_3_and_reset(self):
        r = self.run_task(env={"FAKE_kimi": "limit", "FAKE_hy4": "limit"})
        self.assertEqual(r.returncode, 3)
        self.assertEqual(r.stdout.strip(), "fallback: limit (kimi, hy4)")
        self.assertEqual(self.status(), "")
        self.assertIn("tried: kimi (limit), hy4 (limit)", self.out.read_text())

    def test_limit_on_stderr_counts_only_as_the_tools_error_line(self):
        r = self.run_task(env={"FAKE_kimi": "limit-stderr", "FAKE_hy4": "limit-stderr"})
        self.assertEqual(r.returncode, 3)
        self.assertEqual(r.stdout.strip(), "fallback: limit (kimi, hy4)")

    def test_limit_words_in_the_models_text_and_files_are_no_limit(self):
        # the bench harness once matched `rate_limit` in a diff: only the tool's own error event counts
        r = self.run_task(env={"FAKE_kimi": "noisy"})
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(len(self.calls()), 1)
        self.assertFalse((self.state / "limit-kimi.off").exists())
        self.assertEqual(self.usage_lines()[0]["result"], "done")

    def test_limit_words_in_the_text_of_an_empty_result_are_no_limit(self):
        r = self.run_task(env={"FAKE_kimi": "nochange-noisy"}, models="kimi")
        self.assertEqual(r.returncode, 3)
        self.assertIn("fallback: no changes", r.stdout)
        self.assertEqual(self.usage_lines()[0]["result"], "no changes")
        self.assertFalse((self.state / "limit-kimi.off").exists())

    def test_other_error_is_a_crash_not_a_limit_even_after_limit_words_in_the_text(self):
        r = self.run_task(env={"FAKE_kimi": "auth"})
        self.assertEqual(r.returncode, 3)
        self.assertEqual(r.stdout.strip(), "fallback: crash (kimi: Invalid credential)")
        self.assertEqual(len(self.calls()), 1)              # no Hy4: the reserve is for a limit, not for a failure
        self.assertFalse((self.state / "limit-kimi.off").exists())
        self.assertEqual(self.usage_lines()[0]["result"], "crash")

    # ---- other fallbacks ---------------------------------------------------------------------------------------------

    def test_no_changes_is_a_fallback(self):
        r = self.run_task(env={"FAKE_kimi": "nochange"})
        self.assertEqual(r.returncode, 3)
        self.assertEqual(r.stdout.strip(), "fallback: no changes")

    def test_timeout_kills_the_process_group_and_resets(self):
        secs = str(100000 + os.getpid() % 50000)          # unique, so another process's sleep is not mistaken for ours
        r = self.run_task(env={"FAKE_kimi": "sleep", "DEV_OPENCODE_TIMEOUT_SEC": "2", "FAKE_SLEEP": secs})
        self.assertEqual(r.returncode, 3)
        self.assertEqual(r.stdout.strip(), "fallback: timeout")
        self.assertEqual(self.usage_lines()[0]["result"], "timeout")
        ps = subprocess.run(["ps", "-axo", "command"], capture_output=True, text=True).stdout
        self.assertNotIn(f"sleep {secs}", ps)

    def test_model_commit_is_undone_and_its_changes_stay(self):
        r = self.run_task(env={"FAKE_kimi": "commit"})
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(git(self.work, "rev-parse", "HEAD").stdout.strip(), self.head)
        st = self.status()
        self.assertIn("c.txt", st)
        self.assertIn("d.txt", st)
        self.assertIn("commits-undone: 1", self.out.read_text())

    def test_changed_git_config_or_branch_is_a_fallback(self):
        for mode, word in (("config", "git config"), ("branch", "branch")):
            git(self.work, "reset", "-q", "--hard", self.head)
            git(self.work, "clean", "-qfd")
            git(self.work, "config", "--unset", "core.hooksPath", check=False)
            if (self.state / "limit-kimi.off").exists():
                (self.state / "limit-kimi.off").unlink()
            r = self.run_task(env={"FAKE_kimi": mode})
            self.assertEqual(r.returncode, 3, mode + r.stdout)
            self.assertIn(word, r.stdout)
            git(self.work, "checkout", "-q", "--detach", self.head, check=False)
            git(self.work, "branch", "-D", "other", check=False)

    def test_a_worktree_relinked_to_another_git_dir_is_unsafe_and_kept(self):
        other = self.t / "work2"
        git(self.repo, "worktree", "add", "-q", "--detach", str(other), self.head)
        bent = self.t / "me\nta"                   # a real git dir whose path has a line break
        git(self.t, "clone", "-q", f"--separate-git-dir={bent}", str(self.repo), str(self.t / "bent-clone"))
        for target in (self.repo / ".git" / "worktrees" / "work2", bent):
            with self.subTest(target=repr(str(target))):
                (self.work / ".git").write_text(f"gitdir: {self.repo / '.git' / 'worktrees' / 'work'}\n")
                git(self.work, "clean", "-qfd")
                r = self.run_task(env={"FAKE_kimi": "relink", "FAKE_RELINK": str(target),
                                       "DEV_OPENCODE_PASS_ENV": self.env["DEV_OPENCODE_PASS_ENV"] + ",FAKE_RELINK"})
                self.assertEqual(r.returncode, 3, r.stdout + r.stderr)
                self.assertIn("unsafe", r.stdout + self.out.read_text())
                self.assertTrue((self.work / "a.txt").exists())        # left for the caller to inspect

    def test_an_out_path_through_a_symlink_and_dot_dot_is_where_the_file_system_puts_it(self):
        a, b = self.t / "A", self.t / "B"
        (b / "sub").mkdir(parents=True)
        a.mkdir()
        (a / "link").symlink_to(b / "sub")
        self.out = Path(f"{a}/link/../report")
        r = self.run_task()
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertTrue((b / "report").exists())
        self.assertFalse((a / "report").exists())

    def test_a_git_dir_with_a_line_break_is_refused(self):
        for i, name in enumerate(("me\nta", "me\rta")):
            with self.subTest(repr(name)):
                clone = self.t / f"clone{i}"
                git(self.t, "clone", "-q", f"--separate-git-dir={self.t / name}", str(self.repo), str(clone))
                self.out.write_text("keep\n")
                r = self.run_task(cwd=clone)
                self.assertEqual(r.returncode, 2, r.stdout + r.stderr)
                self.assertIn("line break", r.stdout + r.stderr)
                self.assertEqual(self.out.read_text(), "keep\n")
                self.assertEqual(self.calls(), [])

    def test_new_ignored_paths_removed_on_fallback_old_ones_stay(self):
        (self.work / "node_modules").mkdir()
        (self.work / "node_modules" / "keep.txt").write_text("k")
        r = self.run_task(env={"FAKE_kimi": "nochange"})
        self.assertEqual(r.returncode, 3)
        self.assertTrue((self.work / "node_modules" / "keep.txt").exists())

    def test_report_flags_sensitive_paths_for_the_reviewer(self):
        self.assertEqual(self.run_task(env={"FAKE_kimi": "attention"}).returncode, 0)
        out = self.out.read_text()
        self.assertIn("review-attention: package.json, src/auth/login.py", out)
        self.assertNotIn("review-attention: a.txt", out)

    # ---- key, binary, arguments ---------------------------------------------------------------------------------------

    def test_no_key_is_a_fallback_and_opencode_is_not_started(self):
        r = self.run_task(env={"OPENCODE_API_KEY": None})
        self.assertEqual(r.returncode, 3)
        self.assertEqual(r.stdout.strip(), "fallback: no OpenCode key (set OPENCODE_API_KEY or DEV_OPENCODE_KEY_FILE)")
        self.assertEqual(self.calls(), [])
        self.assertEqual(self.usage_lines(), [])

    def test_key_from_a_file_bare_or_assignment(self):
        for body in (KEY + "\n", f'#!/bin/zsh\ncd /x\nexport OPENCODE_API_KEY="{KEY}"\nexec true\n',
                     f"OPENCODE_API_KEY={KEY}\n"):
            kf = self.t / "keyfile"
            kf.write_text(body)
            self.log.write_text("") if self.log.exists() else None
            git(self.work, "reset", "-q", "--hard", self.head)
            git(self.work, "clean", "-qfd")
            r = self.run_task(env={"OPENCODE_API_KEY": None, "DEV_OPENCODE_KEY_FILE": str(kf)})
            self.assertEqual(r.returncode, 0, body + r.stdout + r.stderr)
            self.assertTrue(self.calls()[-1]["key_ok"], body)
            self.assertNotIn(KEY, r.stdout + r.stderr + self.out.read_text())

    def test_key_file_from_the_config_file(self):
        kf = self.t / "keyfile"
        kf.write_text(f"export OPENCODE_API_KEY={KEY}\n")
        cfg = self.home / ".config" / "dev"
        cfg.mkdir(parents=True)
        (cfg / "opencode.json").write_text(json.dumps({"key_file": str(kf)}))
        r = self.run_task(env={"OPENCODE_API_KEY": None})
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertTrue(self.calls()[0]["key_ok"])

    def test_key_file_with_shell_substitution_is_no_key(self):
        kf = self.t / "keyfile"
        kf.write_text('export OPENCODE_API_KEY="$(cat /some/where/key)"\n')
        r = self.run_task(env={"OPENCODE_API_KEY": None, "DEV_OPENCODE_KEY_FILE": str(kf)})
        self.assertEqual(r.returncode, 3)
        self.assertIn("fallback: no OpenCode key", r.stdout)
        self.assertEqual(self.calls(), [])

    def test_unreadable_key_file_is_a_fallback(self):
        r = self.run_task(env={"OPENCODE_API_KEY": None, "DEV_OPENCODE_KEY_FILE": str(self.t / "missing")})
        self.assertEqual(r.returncode, 3)
        self.assertIn("fallback: no OpenCode key", r.stdout)

    def test_binary_not_found_is_a_fallback(self):
        r = self.run_task(env={"DEV_OPENCODE_BIN": str(self.t / "nope")})
        self.assertEqual(r.returncode, 3)
        self.assertEqual(r.stdout.strip(), "fallback: opencode not found")

    def test_binary_found_in_the_openbot_runtime_dir_newest_version(self):
        for v in ("2.9.0", "2.10.0"):
            d = self.home / "Library/Application Support/OpenBot/provider-runtimes/opencode/darwin-arm64" / v / "bin"
            d.mkdir(parents=True)
            (d / "opencode").write_text(FAKE.replace("#!/usr/bin/env python3", f"#!/usr/bin/env python3\n# v{v}"))
            (d / "opencode").chmod(0o755)
        clean_path = ":".join(d for d in self.env["PATH"].split(":") if not os.path.exists(os.path.join(d, "opencode")))
        r = self.run_task(env={"DEV_OPENCODE_BIN": None, "PATH": clean_path})
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        # the log does not say which version ran; the runtime dir of 2.10.0 must beat 2.9.0 (version, not text order)
        self.assertIn("2.10.0/bin/opencode", self.out.read_text())

    def test_arguments_are_checked(self):
        (self.work / "dirty.txt").write_text("x")
        r = self.run_task()
        self.assertEqual((r.returncode, "uncommitted" in r.stderr), (2, True))   # dirty worktree
        (self.work / "dirty.txt").unlink()
        self.assertEqual(self.run_task(cwd=self.t).returncode, 2)             # not a git worktree
        self.out = self.work / "out.md"
        self.assertEqual(self.run_task().returncode, 2)                       # --out inside the worktree
        self.out = self.t / "out.md"
        self.brief.unlink()
        self.assertEqual(self.run_task().returncode, 2)                       # no brief
        self.brief.write_text("x")
        self.assertEqual(self.run_task(models="gpt-9").returncode, 2)         # only Go models
        self.assertEqual(self.calls(), [])

    def test_head_must_match(self):
        (self.work / "z.txt").write_text("z")
        git(self.work, "add", "z.txt")
        git(self.work, "-c", "user.email=a@b.c", "-c", "user.name=x", "commit", "-qm", "z")
        r = self.run_task()
        self.assertEqual((r.returncode, "not at --head" in r.stderr), (2, True))

    def test_models_option_picks_order(self):
        self.assertEqual(self.run_task(models="hy4").returncode, 0)
        self.assertEqual([c["argv"][c["argv"].index("-m") + 1] for c in self.calls()], [HY4])

    # ---- usage summary ------------------------------------------------------------------------------------------------

    def test_usage_summary(self):
        self.run_task(env={"FAKE_kimi": "limit"})
        r = self.run_task(sub="usage", env={})
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn(KIMI, r.stdout)
        self.assertIn("limit 1", r.stdout)
        self.assertIn(HY4, r.stdout)
        self.assertIn("done 1", r.stdout)
        j = self.run_task("--json", sub="usage")
        data = json.loads(j.stdout)["models"]
        self.assertEqual(data[KIMI]["runs"], 1)
        self.assertEqual(data[HY4]["tokens"]["output"], 200)

    def test_usage_summary_without_a_log(self):
        r = self.run_task(sub="usage")
        self.assertEqual(r.returncode, 0)
        self.assertIn("no runs", r.stdout)

    # ---- review round: nested errors, interruption, config noise, redaction ---------------------------------------

    def test_nested_sdk_error_shape_is_read(self):
        r = self.run_task(env={"FAKE_kimi": "limit-nested", "FAKE_hy4": "limit-nested"})
        self.assertEqual(r.stdout.strip(), "fallback: limit (kimi, hy4)")
        self.assertEqual([u["result"] for u in self.usage_lines()], ["limit", "limit"])
        for m in self.state.glob("limit-*.off"):
            m.unlink()
        r = self.run_task(env={"FAKE_kimi": "auth-nested"}, models="kimi")
        self.assertIn("fallback: crash (kimi: ", r.stdout)
        self.assertIn("Invalid credential", r.stdout)

    def test_limit_words_on_a_stderr_line_that_is_not_an_error_line_are_no_limit(self):
        r = self.run_task(env={"FAKE_kimi": "limit-stderr-plain"}, models="kimi")
        self.assertEqual(r.returncode, 3)
        self.assertNotIn("limit", r.stdout.split(":")[1] if ":" in r.stdout else "")
        self.assertEqual(self.usage_lines()[0]["result"], "crash")

    def test_second_model_is_skipped_when_the_quota_meters_are_exhausted(self):
        self.stub.set(rolling=100)
        r = self.run_task(env={"FAKE_kimi": "limit"})
        self.assertEqual(r.stdout.strip(), "fallback: limit (kimi, hy4)")
        self.assertEqual(len(self.calls()), 1)                 # Hy4 shares the allowance: no call
        self.assertIn("hy4 (skipped: Go quota exhausted)", self.out.read_text())

    def test_interrupt_kills_the_model_and_resets_the_worktree(self):
        import signal
        import time
        secs = str(100000 + os.getpid() % 50000 + 1)
        e = dict(self.env, FAKE_kimi="writesleep", FAKE_SLEEP=secs)
        args = [sys.executable, str(SCRIPT), "run", "--brief", str(self.brief), "--head", self.head, "--out",
                str(self.out)]
        p = subprocess.Popen(args, cwd=str(self.work), env=e, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                             text=True)
        for _ in range(100):
            if (self.work / "a.txt").exists():
                break
            time.sleep(0.1)
        self.assertTrue((self.work / "a.txt").exists())
        p.send_signal(signal.SIGTERM)
        out, _ = p.communicate(timeout=30)
        self.assertEqual(p.returncode, 3)
        self.assertEqual(out.strip(), "fallback: interrupted")
        self.assertEqual(self.status(), "")
        ps = subprocess.run(["ps", "-axo", "command"], capture_output=True, text=True).stdout
        self.assertNotIn(f"sleep {secs}", ps)

    def test_an_interrupt_after_the_worker_relinked_git_resets_nothing(self):
        import signal
        import time
        other = self.t / "work2"
        git(self.repo, "worktree", "add", "-q", "--detach", str(other), self.head)
        (other / "m.py").write_text("x = 2\n")                 # the other worktree's own uncommitted work
        e = dict(self.env, FAKE_kimi="relinksleep", FAKE_RELINK=str(self.repo / ".git" / "worktrees" / "work2"),
                 DEV_OPENCODE_PASS_ENV=self.env["DEV_OPENCODE_PASS_ENV"] + ",FAKE_RELINK")
        args = [sys.executable, str(SCRIPT), "run", "--brief", str(self.brief), "--head", self.head, "--out",
                str(self.out)]
        p = subprocess.Popen(args, cwd=str(self.work), env=e, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                             text=True)
        for _ in range(100):
            if (self.work / ".git").read_text().strip().endswith("work2"):
                break
            time.sleep(0.1)
        time.sleep(0.3)
        p.send_signal(signal.SIGTERM)
        out, err = p.communicate(timeout=30)
        self.assertEqual(p.returncode, 3, out + err)
        self.assertIn("unsafe", out)
        self.assertTrue((self.work / "a.txt").exists())          # left for the caller to inspect
        self.assertEqual((other / "m.py").read_text(), "x = 2\n")

    def test_path_arguments_with_a_line_break_are_refused(self):
        for name in ("out.md\n", "out\r.md"):
            with self.subTest(repr(name)):
                git(self.work, "clean", "-qfd")
                self.out = self.t / name
                r = self.run_task()
                self.assertEqual(r.returncode, 2, r.stdout + r.stderr)
                self.assertIn("line break", r.stdout + r.stderr)
                self.assertFalse((self.t / name).exists())
                self.assertEqual(self.calls(), [])

    def test_an_out_inside_git_metadata_is_refused(self):
        admin = self.repo / ".git" / "worktrees" / "work"
        (admin / "sub").mkdir()
        (self.t / "link").symlink_to(admin / "sub", target_is_directory=True)
        head = admin / "HEAD"
        before = head.read_text()
        for out in (head, Path(f"{self.t}/link/../HEAD")):      # the second only through the symlink
            with self.subTest(str(out)):
                self.out = out
                r = self.run_task(env={"OPENCODE_API_KEY": None})
                self.assertEqual(r.returncode, 2, r.stdout + r.stderr)
                self.assertEqual(head.read_text(), before)

    def test_a_worktree_moved_by_worktree_config_is_unsafe_and_resets_nothing(self):
        import signal
        import time
        other = self.t / "work2"
        git(self.repo, "worktree", "add", "-q", "--detach", str(other), self.head)
        git(self.repo, "config", "extensions.worktreeConfig", "true")
        pass_env = self.env["DEV_OPENCODE_PASS_ENV"] + ",FAKE_RELINK,FAKE_SLEEP"
        for sleep in ("0", "300"):
            with self.subTest(interrupted=sleep != "0"):
                (self.repo / ".git" / "worktrees" / "work" / "config.worktree").write_text("")
                git(self.work, "clean", "-qfd")
                if os.path.exists(self.out):
                    os.remove(self.out)
                (other / "m.py").write_text("x = 2\n")
                e = dict(self.env, FAKE_kimi="wtcfg", FAKE_RELINK=str(other.resolve()), FAKE_SLEEP=sleep,
                         DEV_OPENCODE_PASS_ENV=pass_env)
                p = subprocess.Popen([sys.executable, str(SCRIPT), "run", "--brief", str(self.brief), "--head",
                                      self.head, "--out", str(self.out), "--models", "kimi"],
                                     cwd=str(self.work), env=e, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                     text=True)
                if sleep != "0":
                    cfg = self.repo / ".git" / "worktrees" / "work" / "config.worktree"
                    for _ in range(100):
                        if cfg.exists() and "worktree" in cfg.read_text():
                            break
                        time.sleep(0.1)
                    time.sleep(0.3)
                    p.send_signal(signal.SIGTERM)
                out, err = p.communicate(timeout=60)
                self.assertEqual(p.returncode, 3, out + err)
                self.assertIn("unsafe", out + (self.out.read_text() if self.out.exists() else ""))
                self.assertTrue((self.work / "a.txt").exists())          # left for the caller to inspect
                self.assertEqual((other / "m.py").read_text(), "x = 2\n")

    def test_worktree_config_on_without_a_config_worktree_file_is_a_normal_run(self):
        git(self.repo, "config", "extensions.worktreeConfig", "true")
        self.assertFalse((self.repo / ".git" / "worktrees" / "work" / "config.worktree").exists())
        r = self.run_task(env={"FAKE_kimi": "ok"}, models="kimi")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)

    def test_a_worktree_only_config_key_written_during_the_run_is_unsafe(self):
        git(self.repo, "config", "extensions.worktreeConfig", "true")
        (self.repo / ".git" / "worktrees" / "work" / "config.worktree").write_text("")
        r = self.run_task(env={"FAKE_kimi": "wtkey"}, models="kimi")
        self.assertEqual(r.returncode, 3, r.stdout + r.stderr)
        self.assertIn("unsafe", r.stdout + self.out.read_text())
        self.assertTrue((self.work / "a.txt").exists())

    def test_config_in_an_included_file_written_during_the_run_is_unsafe(self):
        inc = self.t / "inc.cfg"
        inc.write_text("")
        git(self.repo, "config", "include.path", str(inc))
        r = self.run_task(env={"FAKE_kimi": "incl", "FAKE_RELINK": str(inc),
                               "DEV_OPENCODE_PASS_ENV": self.env["DEV_OPENCODE_PASS_ENV"] + ",FAKE_RELINK"},
                          models="kimi")
        self.assertEqual(r.returncode, 3, r.stdout + r.stderr)
        self.assertIn("unsafe", r.stdout + self.out.read_text())

    def test_an_out_in_the_common_git_dir_is_refused(self):
        cfg = self.repo / ".git" / "config"
        before = cfg.read_text()
        self.out = cfg
        r = self.run_task(env={"OPENCODE_API_KEY": None})
        self.assertEqual(r.returncode, 2, r.stdout + r.stderr)
        self.assertEqual(cfg.read_text(), before)

    def test_an_out_with_a_trailing_slash_is_refused(self):
        self.out = f"{self.t}/report.md/"           # a str: Path would drop the slash
        r = self.run_task(env={"OPENCODE_API_KEY": None})
        self.assertEqual(r.returncode, 2, r.stdout + r.stderr)
        self.assertEqual(self.calls(), [])

    def test_an_unexpected_failure_is_a_fallback_not_a_traceback(self):
        r = self.run_task(env={"DEV_OPENCODE_TIMEOUT_SEC": "abc"})
        self.assertEqual(r.returncode, 3)
        self.assertTrue(r.stdout.startswith("fallback: crash (script: "), r.stdout)
        self.assertNotIn("Traceback", r.stderr)

    def test_harmless_branch_config_written_during_the_run_is_no_change(self):
        r = self.run_task(env={"FAKE_kimi": "branchcfg"}, models="kimi")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)

    def test_errors_in_a_finished_run_are_shown_to_the_reviewer(self):
        r = self.run_task(env={"FAKE_kimi": "partial-limit"}, models="kimi")
        self.assertEqual(r.returncode, 0)
        self.assertIn("errors: Usage limit reached", self.out.read_text())

    def test_the_key_never_reaches_out_even_if_the_model_prints_it(self):
        r = self.run_task(env={"FAKE_kimi": "leak"}, models="kimi")
        self.assertEqual(r.returncode, 0)
        self.assertNotIn(KEY, self.out.read_text() + r.stdout + r.stderr)
        self.assertIn("key is *** ok", self.out.read_text())

    def test_the_child_gets_no_other_secrets(self):
        r = self.run_task(env={"FAKE_kimi": "env", "GITHUB_TOKEN": "ghp_x", "AWS_SECRET_ACCESS_KEY": "y"},
                          models="kimi")
        self.assertEqual(r.returncode, 0)
        names = Path(str(self.log) + ".env").read_text().split()
        self.assertIn("OPENCODE_API_KEY", names)
        self.assertNotIn("GITHUB_TOKEN", names)
        self.assertNotIn("AWS_SECRET_ACCESS_KEY", names)

    def test_brief_names_the_repo_and_a_holder_of_its_own_for_the_load_brake(self):
        self.run_task()
        prompt = self.calls()[0]["argv"][-1]
        self.assertIn("heavy run repo --holder kimi-", prompt)
        self.assertNotIn("<repo>", prompt)
        # Owner 2026-12-16: local test runners at most 4 workers, a lower project value stays.
        self.assertIn("Playwright `--workers=4`, Vitest `--maxWorkers=4`, unless the config sets fewer", prompt)

    def test_custom_model_id_with_a_slash_still_gets_a_marker(self):
        self.run_task(env={"FAKE_opencode-go_x": "limit", "DEV_OPENCODE_PASS_ENV": "FAKE_LOG,FAKE_EXPECT_KEY,FAKE_opencode-go_x"},
                      models="opencode-go/x")
        self.assertEqual(len(list(self.state.glob("limit-*.off"))), 1)

    # ---- the sandbox (macOS sandbox-exec): no secrets, no writes outside the worktree ------------------------------

    def secrets(self):
        h = self.home
        paths = [h / ".ssh/id_test", h / ".aws/credentials", h / ".codex/auth.json", h / ".config/dev/opencode.json",
                 h / "Library/Keychains/login.keychain-db", h / ".gnupg/secring", h / ".config/gh/hosts.yml",
                 h / ".netrc", h / "Library/Application Support/OpenBot/agent-api-keys/x", h / ".docker/config.json",
                 self.t / "other/.env", self.t / "other/.env.local", h / "keys/go.key",
                 # review 2026-12-09: other agents' and tools' logins, opencode's own provider logins
                 h / ".claude.json", h / ".claude/.credentials.json", h / ".git-credentials", h / ".npmrc",
                 h / ".local/share/opencode/auth.json", h / ".local/share/opencode/mcp-auth.json",
                 h / ".kube/config"]
        # a secret dir that is a symlink (dotfiles): Seatbelt matches the resolved path
        (self.t / "kube-real").mkdir()
        (h / ".kube").symlink_to(self.t / "kube-real")
        for p in paths:
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text("SECRET\n")
        (h / "keys/go.key").write_text(KEY + "\n")
        return paths

    @unittest.skipUnless(SANDBOX, "macOS sandbox-exec")
    def test_sandbox_denies_secrets_and_outside_writes_and_the_run_still_works(self):
        denied = self.secrets()
        (self.repo / ".git/info/exclude").write_text(".env\n")
        (self.work / ".env").write_text("WORKTREE_ENV=1\n")          # the worktree's own .env stays readable
        allowed = [self.work / ".env", self.work / "m.py"]
        outside = [self.t / "outside.txt", self.home / "x.txt", self.repo / "x.txt",
                   self.home / ".config/opencode/opencode.json"]     # no persistence in opencode's own config
        brake = self.home / ".claude/dev-machine/state.lock"         # the load brake the preamble names
        brake.parent.mkdir(parents=True)
        r = self.run_task(env={"FAKE_kimi": "probe", "OPENCODE_API_KEY": None,
                               "DEV_OPENCODE_KEY_FILE": str(self.home / "keys/go.key"),
                               "DEV_OPENCODE_ALLOW_WRITE": str(self.log.parent),
                               "FAKE_PROBE_READ": os.pathsep.join(map(str, denied + allowed)),
                               "FAKE_PROBE_WRITE": os.pathsep.join(map(str, outside + [self.work / "in.txt",
                                                                                         brake]))},
                          models="kimi")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        res = json.loads((self.work / "probe.json").read_text())
        for p in denied + outside:
            self.assertEqual(res[str(p)], "blocked", p)
        for p in allowed + [self.work / "in.txt", brake]:
            self.assertEqual(res[str(p)], "open", p)
        tmp_probe = os.path.join(res["TMPDIR"], "t.txt")
        self.assertEqual(res[tmp_probe], "open")                     # its own temp dir, outside the worktree
        self.assertFalse(os.path.realpath(res["TMPDIR"]).startswith(os.path.realpath(self.work)))
        self.assertTrue(self.calls()[0]["key_ok"])                    # the key still arrives, by environment
        out = self.out.read_text()
        self.assertIn("sandbox: on", out)
        self.assertNotIn(KEY, out + r.stdout + r.stderr)

    @unittest.skipUnless(SANDBOX, "macOS sandbox-exec")
    def test_sandbox_lets_the_binary_run_from_the_openbot_runtime_dir(self):
        # the OpenBot dir is denied, the opencode runtime inside it is not
        d = self.home / "Library/Application Support/OpenBot/provider-runtimes/opencode/darwin-arm64/2.10.0/bin"
        d.mkdir(parents=True)
        (d / "opencode").write_text(FAKE)
        (d / "opencode").chmod(0o755)
        secret = self.home / "Library/Application Support/OpenBot/agent-api-keys/k"
        secret.parent.mkdir(parents=True)
        secret.write_text("SECRET")
        r = self.run_task(env={"DEV_OPENCODE_BIN": str(d / "opencode"), "FAKE_kimi": "probe",
                               "FAKE_PROBE_READ": str(secret)}, models="kimi")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(json.loads((self.work / "probe.json").read_text())[str(secret)], "blocked")

    def test_sandbox_off_or_missing_runs_unsandboxed_with_a_warning(self):
        ssh = self.home / ".ssh/id_test"
        ssh.parent.mkdir(parents=True)
        ssh.write_text("SECRET")
        for env, why in (({"DEV_OPENCODE_SANDBOX": "off"}, "DEV_OPENCODE_SANDBOX=off"),
                         ({"DEV_OPENCODE_SANDBOX_EXEC": str(self.t / "nope")}, "sandbox-exec not found")):
            with self.subTest(why=why):
                git(self.work, "reset", "-q", "--hard", self.head)
                git(self.work, "clean", "-qfd")
                r = self.run_task(env=dict(env, FAKE_kimi="probe", FAKE_PROBE_READ=str(ssh)), models="kimi")
                self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
                self.assertEqual(json.loads((self.work / "probe.json").read_text())[str(ssh)], "open")
                out = self.out.read_text()
                self.assertIn("sandbox: OFF", out)
                self.assertIn(why, out)
                self.assertIn("full rights", out)
                self.assertIn("sandbox: OFF", r.stderr)

    def test_sandbox_profile_names_every_denied_path(self):
        import importlib.util
        spec = importlib.util.spec_from_file_location("oct", SCRIPT)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        prof = mod.sandbox_profile(top="/w", scratch="/s", home="/h", key_file="/k/key", config_file="/h/c.json",
                                   binary="/opt/oc/bin/opencode", writable=["/h/.local/share/opencode"])
        for p in ("/h/.ssh", "/h/.codex", "/h/c.json", "/k/key", "/h/Library/Application Support/OpenBot",
                  "/h/Library/Keychains", "/h/.gnupg", "/h/.aws", "/h/.config/gh", "/h/.netrc"):
            self.assertIn(f'"{p}"', prof)
        self.assertIn("(deny file-write*)", prof)
        self.assertIn('(subpath "/w")', prof)
        self.assertIn('(subpath "/s")', prof)
        self.assertIn(".env", prof)
        self.assertIn('(global-name "com.apple.SecurityServer")', prof)    # no Keychain through securityd
        # the binary's runtime dir is readable only when it is no secret dir itself
        self.assertNotIn('(allow file-read* (subpath "/h"))', mod.sandbox_profile(
            top="/w", scratch="/s", home="/h", key_file=None, config_file="/h/c.json", binary="/h/bin/opencode",
            writable=[]))

    # ---- quota: how much of the Go windows is used ---------------------------------------------------------------

    def quota(self, *extra, env=None):
        return self.run_task(*extra, env=env, sub="quota")

    def quota_lines(self):
        p = self.state / "quota.jsonl"
        return [json.loads(x) for x in p.read_text().splitlines()] if p.exists() else []

    def test_quota_free(self):
        r = self.quota()
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(r.stdout.split()[0], "free")
        self.assertIn("rolling 30%", r.stdout)
        self.assertIn("weekly 12%", r.stdout)
        self.assertIn("monthly 50%", r.stdout)
        self.assertEqual(self.stub.auth, [f"Bearer {KEY}"])
        self.assertNotIn(KEY, r.stdout + r.stderr)

    def test_quota_tight_at_the_safety_margin(self):
        for kw in ({"rolling": 80}, {"weekly": 90}, {"monthly": 90}):
            self.stub.set(**kw)
            r = self.quota()
            self.assertEqual(r.returncode, 1, (kw, r.stdout))
            self.assertEqual(r.stdout.split()[0], "tight", kw)
        self.stub.set(rolling=79, weekly=89, monthly=89)
        self.assertEqual(self.quota().stdout.split()[0], "free")

    def test_quota_exhausted_when_a_meter_is_rate_limited_or_full(self):
        self.stub.set(rolling=100)
        r = self.quota()
        self.assertEqual((r.returncode, r.stdout.split()[0]), (1, "exhausted"))
        self.stub.set(rolling=55, rolling_status="rate-limited")
        self.assertEqual(self.quota().stdout.split()[0], "exhausted")

    def test_quota_exhausted_while_the_kimi_marker_is_fresh(self):
        self.run_task(env={"FAKE_kimi": "limit", "FAKE_hy4": "limit"})
        r = self.quota()
        self.assertEqual((r.returncode, r.stdout.split()[0]), (1, "exhausted"))

    def test_quota_unknown_is_never_free(self):
        self.stub.status = 401
        self.stub.body = '{"type":"error","error":{"type":"AuthError","message":"nope"}}'
        r = self.quota()
        self.assertEqual((r.returncode, r.stdout.split()[0]), (1, "unknown"))
        self.stub.status = 200
        self.stub.body = "not json"
        self.assertEqual(self.quota().stdout.split()[0], "unknown")
        self.stub.body = "{}"
        self.assertEqual(self.quota().stdout.split()[0], "unknown")
        self.stub.set(rolling=10)
        with refused_url() as url:
            r = self.quota(env={"DEV_OPENCODE_USAGE_URL": url})
        self.assertEqual((r.returncode, r.stdout.split()[0]), (1, "unknown"))
        r = self.quota(env={"OPENCODE_API_KEY": None})
        self.assertEqual((r.returncode, r.stdout.split()[0]), (1, "unknown"))
        self.assertIn("key", r.stdout)
        self.assertEqual(self.quota_lines(), [])           # nothing known, nothing logged

    def test_quota_margins_are_configurable(self):
        self.stub.set(rolling=60)
        self.assertEqual(self.quota().stdout.split()[0], "free")
        self.assertEqual(self.quota(env={"DEV_OPENCODE_MAX_ROLLING": "50"}).stdout.split()[0], "tight")
        cfg = self.t / "cfg.json"
        cfg.write_text(json.dumps({"max_rolling": 55}))
        self.assertEqual(self.quota(env={"DEV_OPENCODE_CONFIG": str(cfg)}).stdout.split()[0], "tight")

    def test_quota_json_and_snapshot_log(self):
        r = self.quota("--json")
        data = json.loads(r.stdout)
        self.assertEqual(data["status"], "free")
        self.assertEqual((data["rolling"], data["weekly"], data["monthly"]), (30, 12, 50))
        (snap,) = self.quota_lines()
        self.assertEqual((snap["status"], snap["rolling"], snap["weekly"], snap["monthly"]), ("free", 30, 12, 50))
        self.assertIn("t", snap)
        self.quota("--no-log")
        self.assertEqual(len(self.quota_lines()), 1)

    def test_run_logs_the_quota_after_each_model_call(self):
        self.stub.set(rolling=41, weekly=22, monthly=33)
        self.assertEqual(self.run_task().returncode, 0)
        (u,) = self.usage_lines()
        self.assertEqual(u["quota"], {"rolling": 41, "weekly": 22, "monthly": 33})
        (snap,) = self.quota_lines()
        self.assertEqual(snap["rolling"], 41)

    def test_run_does_not_depend_on_the_usage_endpoint(self):
        with refused_url() as url:
            r = self.run_task(env={"DEV_OPENCODE_USAGE_URL": url})
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        (u,) = self.usage_lines()
        self.assertIsNone(u["quota"])

    def test_brief_points_slow_commands_to_the_load_brake(self):
        self.run_task()
        prompt = self.calls()[0]["argv"][-1]
        self.assertIn("machine.py", prompt)
        self.assertIn("heavy run", prompt)
        self.assertTrue((SCRIPT.parent / "machine.py").exists())

    def test_usage_report_per_day_with_the_quota_peaks(self):
        self.state.mkdir()
        day1, day2 = 1796600000, 1796700000          # two different UTC days
        rows = [{"t": day1, "model": KIMI, "minutes": 10.0, "result": "done", "cost": 0,
                 "tokens": {"input": 100, "output": 10}},
                {"t": day1 + 60, "model": KIMI, "minutes": 5.0, "result": "limit", "cost": 0,
                 "tokens": {"input": 50, "output": 5}},
                {"t": day2, "model": HY4, "minutes": 2.0, "result": "done", "cost": 0,
                 "tokens": {"input": 7, "output": 1}}]
        (self.state / "usage.jsonl").write_text("".join(json.dumps(x) + "\n" for x in rows))
        snaps = [{"t": day1, "rolling": 20, "weekly": 10, "monthly": 30},
                 {"t": day1 + 100, "rolling": 70, "weekly": 18, "monthly": 31},
                 {"t": day2, "rolling": 5, "weekly": 25, "monthly": 33}]
        (self.state / "quota.jsonl").write_text("".join(json.dumps(x) + "\n" for x in snaps))
        r = self.run_task("--days", "100000", "--json", sub="usage")
        days = json.loads(r.stdout)["days"]
        self.assertEqual(sorted(days), ["2026-12-06", "2026-12-08"])
        d1, d2 = days["2026-12-06"], days["2026-12-08"]
        self.assertEqual((d1["runs"], d1["minutes"], d1["peak_rolling"], d1["peak_weekly"]), (2, 15.0, 70, 18))
        self.assertEqual((d2["runs"], d2["peak_rolling"], d2["peak_weekly"], d2["monthly"]), (1, 5, 25, 33))
        txt = self.run_task("--days", "100000", sub="usage").stdout
        self.assertIn("2026-12-06", txt)
        self.assertIn("5h peak 70%", txt)
        self.assertIn("week peak 25%", txt)


if __name__ == "__main__":
    unittest.main()
