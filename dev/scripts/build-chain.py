#!/usr/bin/env python3
"""build-chain.py — routes one non-sensitive Implementer or Fix agent task: Codex (Sol), then Kimi, then Claude.

  build-chain.py run --brief <file> --head <sha> --out <file> [--roadmap <path>] [--owner-waits]
                     [--claude-limit] [--keep-partial] [--attempt 1|2|cause] [--timeout-min 60]

Owner's rule (09.12.2026), for the Implementer and the Fix agent (attempts 1 and 2) of a non-sensitive task:
  1. Codex (codex-build.sh, model Sol) builds, unless the project sets `defaults.builder` to another value than codex
     in the ROADMAP frontmatter at --head (e.g. `builder: claude`: the project's choice wins) or the Sol quota
     says no (codex-build.sh asks `codex-quota.py quota --for build`: free under 70% of the week, burn in the last
     48 h before the reset under 95%, in the last 12 h under 100%; tight, exhausted, unknown: no). Codex fails about one run in six: then step 2.
  2. Kimi (`opencode-task.py run --models kimi`) builds when `opencode-task.py quota` says free, unless the owner
     waits for the task (--owner-waits: Kimi is slower), and only where Codex was allowed (a project with
     `builder: claude` gets no Kimi), and only on a clean worktree (Codex's partial changes kept with
     --keep-partial, or `partial: not touched` in --out, skip Kimi). At a Claude usage limit (--claude-limit)
     Kimi builds whatever the owner, the builder setting or its quota say (Claude cannot), with Hy4 after
     Kimi's Go limit (`--models kimi,hy4`); otherwise `--models kimi`.
  3. Otherwise exit 3: Claude does the task at its usual tier (`models.md`).
--attempt 2 (owner, 14.12.2026), a fix round with a second attempt at the same finding: Codex at high effort
(DEV_CODEX_EFFORT, when set, wins), then Claude; Kimi only with --claude-limit. A third attempt is Claude's alone.
--attempt cause (owner, 14.12.2026, v4.85.0), the one fix at the cause after a root-cause pass (its brief: the cause,
every place, the guard test): Codex at high effort, then Kimi, then Claude.
Never through this chain: sensitive task types (`gate.md`), reviews, gate verdicts, the Security review, Spec
checks, debug, decisions and the Shell runner; they stay on Claude. The caller decides that before calling.

Run from inside the task's clean worktree at --head; --out is a file outside it. stdout: one line per step
(`codex: ok|fallback: <reason>|skipped (<why>)`, `kimi: ...`), last `route: codex`, `route: kimi` or
`route: claude (<reasons>)`. Exit 0 = Codex or Kimi left the changes uncommitted in the worktree and --out holds
the worker's report (`builder: codex` or `worker: opencode-task`): review it like any implementation. Exit 3 =
Claude builds on the same worktree (the workers reset it; one that changed git state leaves it: inspect it
first); --out holds the reasons. Exit 2 = the call is wrong (dirty worktree, --out inside it, not at --head ...):
nothing was built, last line `call error: ...`. Correct it and run the chain again; Claude does not take over.

A worker that hangs is stopped after --timeout-min plus 5 minutes (SIGTERM to its process group, time for its
cleanup, then SIGKILL) and counts as failed. A Kimi run without the sandbox prints `kimi: sandbox: OFF - ...`.
Before Codex, codex-preflight.py: a Codex that hangs at start prints `codex: fallback: codex-hang - <cause; fix>`
(logged, codex-build.sh not started). Both lines go to the owner as a one-line warning (`runtime.md`).
DEV_CHAIN_CODEX, DEV_CHAIN_OPENCODE name other worker scripts and DEV_CHAIN_TIMEOUT_SEC, DEV_CHAIN_GRACE_SEC the
kill timing (tests).
"""
import argparse
import importlib.util
import os
import re
import signal
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))


def worker(name, default):
    path = os.environ.get(name) or os.path.join(HERE, default)
    return ["bash", path] if path.endswith(".sh") else [sys.executable, path] if path.endswith(".py") else [path]


def builder(head, roadmap):
    """The project's `defaults.builder` at --head, or None when it sets none."""
    r = subprocess.run(["git", "show", f"{head}:{roadmap}"], capture_output=True, text=True,
                       stdin=subprocess.DEVNULL)
    m = re.match(r"---\n(.*?)\n---\s*\n", r.stdout, re.S) if r.returncode == 0 else None
    inside = False
    for line in (m.group(1) if m else "").splitlines():
        if re.match(r"\S", line):
            inside = line.split("#")[0].strip() == "defaults:"
        elif inside:
            b = re.fullmatch(r"\s+builder:\s*([^#\s]*)\s*(#.*)?", line)
            if b:
                return b.group(1)                       # empty counts as a choice, as in codex-build.sh
    return None


def preflight():
    """codex-preflight.py (bounded `codex --version`, cached): (True, version) or (False, `fallback: ...`)."""
    try:
        spec = importlib.util.spec_from_file_location("codex_preflight", os.path.join(HERE, "codex-preflight.py"))
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        return mod.check()
    except Exception as exc:                                   # Kimi must still run
        return False, f"fallback: codex preflight failed ({type(exc).__name__})"


def record_failure(reason):
    """Logs a fallback that codex-build.sh never saw (codex-failures.py, kind build); never fails."""
    r = subprocess.run(["git", "rev-parse", "--path-format=absolute", "--git-common-dir"], capture_output=True,
                       text=True, stdin=subprocess.DEVNULL)
    if r.returncode == 0 and r.stdout.strip():
        subprocess.run([sys.executable, os.path.join(HERE, "codex-failures.py"), "record", "--repo",
                        os.path.realpath(r.stdout.strip()), "--kind", "build", "--reason", reason],
                       capture_output=True, stdin=subprocess.DEVNULL)


def call(cmd, limit):
    """Runs one worker in its own process group.

    Returns (exit code or None after a timeout, last stdout line, its `sandbox: OFF` stderr line or "").
    A hung worker gets SIGTERM and DEV_CHAIN_KILL_WAIT_SEC (default 15) to run its cleanup trap (which stops the
    model's own process group), then SIGKILL; pipes a leftover child still holds are not waited for.
    """
    p = subprocess.Popen(cmd, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
                         start_new_session=True)
    try:
        so, se = p.communicate(timeout=limit)
    except subprocess.TimeoutExpired:
        try:
            os.killpg(p.pid, signal.SIGTERM)
            p.wait(timeout=int(os.environ.get("DEV_CHAIN_KILL_WAIT_SEC") or 15))
        except subprocess.TimeoutExpired:
            pass
        except (ProcessLookupError, PermissionError):
            pass
        try:
            os.killpg(p.pid, signal.SIGKILL)
        except (ProcessLookupError, PermissionError):
            pass
        try:
            p.communicate(timeout=5)
        except subprocess.TimeoutExpired:
            pass
        return None, "timeout", ""
    lines = [l for l in (so or "").splitlines() if l.strip()] or [l for l in (se or "").splitlines() if l.strip()]
    off = next((l.strip() for l in (se or "").splitlines() if l.strip().startswith("sandbox: OFF")), "")
    return p.returncode, (lines[-1].strip() if lines else ""), off


def call_error(last):
    """A worker refused the call itself (its exit 2): the caller corrects it; Claude building instead would hide it."""
    print(f"call error: {last or 'usage'} - nothing was built: commit or move what the worktree holds, put --brief and "
          "--out outside it, then run the chain again; this is no reason for Claude to build", flush=True)
    return 2


def cmd_run(a):
    if not os.path.isfile(a.brief):
        print("build-chain.py: no such --brief file", file=sys.stderr)
        return 2
    if a.attempt in ("2", "cause") and not os.environ.get("DEV_CODEX_EFFORT"):
        os.environ["DEV_CODEX_EFFORT"] = "high"           # the same effort would repeat the failed fix
    limit = int(os.environ.get("DEV_CHAIN_TIMEOUT_SEC") or a.timeout_min * 60)
    hard = limit + int(os.environ.get("DEV_CHAIN_GRACE_SEC") or 300)
    common = ["--brief", a.brief, "--head", a.head, "--out", a.out]
    reasons = []

    def step(line):
        print(line, flush=True)

    chosen = builder(a.head, a.roadmap)
    codex_ok, untouched = chosen in (None, "codex"), False
    if not codex_ok:
        reasons.append(f"defaults.builder: {chosen}")
        step(f"codex: skipped (the project sets defaults.builder: {chosen})")
    elif not (pre := preflight())[0]:
        # A hang (codex-hang) is checked once here, not again in codex-build.sh: the owner must see it.
        step(f"codex: {pre[1]}")
        reasons.append(pre[1][len("fallback: "):].split(" - ")[0])         # codex-hang, codex not found (...)
        record_failure(pre[1][len("fallback: "):])
    else:
        rc, last, _ = call(worker("DEV_CHAIN_CODEX", "codex-build.sh") + common +
                        ["--roadmap", a.roadmap, "--timeout-min", str(a.timeout_min)] +
                        (["--keep-partial"] if a.keep_partial else []), hard)
        if rc == 0:
            step("codex: ok")
            step("route: codex")
            return 0
        if rc == 2:
            return call_error(last)
        why = last if last.startswith("fallback: ") else f"fallback: {last or 'exit ' + str(rc)}"
        if rc is None:
            why = "fallback: timeout (killed)"
        step(f"codex: {why}")
        reasons.append("codex " + why[len("fallback: "):])
        try:
            untouched = "partial: not touched" in open(a.out, encoding="utf-8", errors="replace").read()
        except OSError:
            untouched = False

    kimi = worker("DEV_CHAIN_OPENCODE", "opencode-task.py")
    if a.owner_waits and not a.claude_limit:
        step("kimi: skipped (the owner waits for this task; Kimi is slower)")
    elif a.attempt == "2" and not a.claude_limit:
        step("kimi: skipped (second attempt at a finding: Codex, then Claude)")
    elif not codex_ok and not a.claude_limit:
        step("kimi: skipped (the project chose its builder)")
    elif codex_ok and untouched:
        step("kimi: skipped (Codex left the worktree untouched: processes or git state; inspect it first, --out)")
        reasons.append("worktree left untouched by Codex")
    elif subprocess.run(["git", "status", "--porcelain", "-uall"], capture_output=True, text=True,
                        stdin=subprocess.DEVNULL).stdout.strip():
        step("kimi: skipped (the worktree is not clean: Codex's kept or untouched changes; inspect --out)")
        reasons.append("worktree not clean")
    else:
        qrc, qline, _ = call(kimi + ["quota", "--no-log"], 120)
        if qrc != 0 and not a.claude_limit:
            step(f"kimi: skipped (quota {qline or 'unknown'})")
            reasons.append(f"kimi quota {qline or 'unknown'}")
        else:
            models = "kimi,hy4" if a.claude_limit else "kimi"
            rc, last, off = call(kimi + ["run"] + common + ["--models", models, "--timeout-min",
                                                             str(a.timeout_min)], hard)
            if off:
                step(f"kimi: {off}")
            if rc == 0:
                step("kimi: ok")
                step("route: kimi")
                return 0
            if rc == 2:
                return call_error(last)
            why = "fallback: timeout (killed)" if rc is None else (
                last if last.startswith("fallback: ") else f"fallback: {last or 'exit ' + str(rc)}")
            step(f"kimi: {why}")
            reasons.append("kimi " + why[len("fallback: "):])
    route = f"route: claude ({'; '.join(reasons) or 'no worker'})"
    try:
        with open(a.out, "a", encoding="utf-8") as fh:
            fh.write(route + "\n")
    except OSError:
        pass
    step(route)
    return 3


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("run")
    r.add_argument("--brief", required=True)
    r.add_argument("--head", required=True)
    r.add_argument("--out", required=True)
    r.add_argument("--roadmap", default="ROADMAP.md")
    r.add_argument("--owner-waits", action="store_true")
    r.add_argument("--claude-limit", action="store_true")
    r.add_argument("--keep-partial", action="store_true")
    r.add_argument("--attempt", choices=("1", "2", "cause"), default="1")
    r.add_argument("--timeout-min", type=int, default=60)
    a = ap.parse_args(argv)
    return cmd_run(a)


if __name__ == "__main__":
    sys.exit(main())
