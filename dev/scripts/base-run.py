#!/usr/bin/env python3
"""Runs the phase's new tests against the phase base's code: a test that passes there cannot fail.

    base-run.py --base <phase base> [--root <dir>] [--timeout 300] [--install]

A temporary worktree at <base> keeps the production code of the base; the test files the phase added
or changed (tracked diff against <base> plus untracked files, from the working tree) are copied into
it, and only those run. Fixtures and helpers under test paths come along; everything else stays at
the base. The worktree is removed afterwards; the project's tree is never touched.

Adapters, chosen per test file:
    vitest / jest   nearest package.json naming the runner; node_modules is linked from the project
                    (--install runs the lock file's package manager offline in the worktree instead:
                    needed when a test imports a workspace package by name, which a link resolves to
                    the working tree)
    pytest          test_*.py / *_test.py; <root>/.venv's python if present, else this python
                    ($BASE_RUN_PYTHON overrides); PYTHONPATH puts the base's src/ and root first
    cargo test      tests/*.rs integration tests (CARGO_TARGET_DIR: the project's, kept apart per path)
    ci-only         Playwright, Cypress and other E2E specs: never run locally, listed for the CI
    not run         inline Rust tests in src/ (not separable from the code), other stacks

Only new tests count: in a changed file, a test whose name the base version of the file already has is
an existing test and is not judged. Results per new test:
    red (assertion)  ran and failed on an assertion: the RED the phase needs
    red (missing)    did not load or the API it calls does not exist on the base (import, compile,
                     attribute or "is not a function" error): red, weaker evidence — it shows the
                     code is new, not that the assertion is tight
    red (error)      failed with another error
    green-on-base    passed on the base: it cannot fail for this change

First line, the gate's `Base run` evidence:
    base-run: <N> new, <R> red (<a> assertion, <m> missing, <e> error), <G> green-on-base [<file::name>, …]
then one line per new test, `ci-only: …`, `not run: …`, `note: …`.
Exit 0 = no test green on the base, 1 = at least one (or a runner failed in a way that hides the
result: timeout, runner missing — reported as `error:`, never as red), 2 = usage or git error.
"""
import argparse
import json
import os
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET
from pathlib import Path

TEST_DIRS = {"test", "tests", "__tests__", "spec", "e2e"}
TEST_FILE = re.compile(r"^test_.+\.py$|.+_test\.py$|.+\.(test|spec)\.[cm]?[jt]sx?$|.+_(test|spec)\.\w+$")
JS = re.compile(r"\.[cm]?[jt]sx?$")
E2E = re.compile(r"@playwright/test|from ['\"]cypress|\bcy\.|playwright", re.I)
MISSING = re.compile(r"Cannot find module|Failed to (load|resolve)|does not provide an export named|is not a function|"
                     r"is not defined|is not a constructor|has no exported member|ModuleNotFoundError|ImportError|"
                     r"AttributeError|NameError|cannot import name|error\[E\d+\]|could not compile|unresolved import|"
                     r"cannot find (function|value|struct|type|trait|macro)|no (method|function|field) named", re.I)
ASSERTION = re.compile(r"AssertionError|assert(ion)?\b|expect(ed)?\b|toBe|toEqual|left == right|panicked at", re.I)
RUST_TEST = re.compile(r"#\[(?:cfg\()?test\)?\]")
SKIPPED = {"skipped", "pending", "todo", "disabled"}


class Fail(Exception):
    pass


def git(root, *args, check=True):
    r = subprocess.run(["git", "-C", str(root), "-c", "core.quotepath=off", *args], capture_output=True, text=True)
    if check and r.returncode:
        raise Fail(f"git {' '.join(args[:2])}: {r.stderr.strip() or 'failed'}")
    return r.stdout


def is_test_path(path):
    parts = path.split("/")
    return bool(TEST_DIRS & set(parts[:-1])) or bool(TEST_FILE.match(parts[-1]))


def changed_tests(root, base):
    """Test paths (relative to root) the working tree adds or changes against base, with A or M."""
    out = {}
    for line in git(root, "diff", "--name-status", "--no-renames", "--relative", base, "--").splitlines():
        status, _, path = line.partition("\t")
        if status[:1] in "AM" and (is_test_path(path) or inline_rust(root, path)):
            out[path] = status[:1]
    for path in git(root, "ls-files", "--others", "--exclude-standard").splitlines():
        if is_test_path(path) or inline_rust(root, path):
            out[path] = "A"
    return out


def inline_rust(root, path):
    if not path.endswith(".rs"):
        return False
    try:
        return bool(RUST_TEST.search((Path(root) / path).read_text(encoding="utf-8", errors="replace")))
    except OSError:
        return False


def base_text(root, base, path):
    r = subprocess.run(["git", "-C", str(root), "show", f"{base}:./{path}"], capture_output=True, text=True)
    return r.stdout if r.returncode == 0 else ""


def kind_of(root, path):
    """vitest | jest | pytest | cargo | ci-only | not run: <why>."""
    text = (Path(root) / path).read_text(encoding="utf-8", errors="replace")
    if JS.search(path):
        if E2E.search(text) or "/e2e/" in f"/{path}":
            return "ci-only"
        runner = js_runner(root, path)
        return runner or "not run: no vitest or jest in package.json"
    if path.endswith(".py"):
        return "pytest"
    if path.endswith(".rs"):
        parts = path.split("/")
        if len(parts) >= 2 and parts[-2] == "tests":
            return "cargo"
        return "not run: inline Rust tests are not separable from the code"
    return "not run: no adapter for this stack"


def package_dir(root, path):
    d = (Path(root) / path).parent
    while True:
        if (d / "package.json").is_file():
            return d
        if d == Path(root) or d.parent == d:
            return None
        d = d.parent


def js_runner(root, path):
    """vitest or jest, from the nearest package.json up to root that names one; None if none does."""
    d, top = (Path(root) / path).parent, Path(root)
    while True:
        try:
            pkg = json.loads((d / "package.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            pkg = None
        if pkg is not None:
            deps = {**pkg.get("dependencies", {}), **pkg.get("devDependencies", {})}
            script = json.dumps(pkg.get("scripts", {}))
            for name in ("vitest", "jest"):
                if name in deps or re.search(rf"\b{name}\b", script):
                    return name
        if d == top or d.parent == d:
            return None
        d = d.parent


def run(cmd, cwd, env, timeout):
    """(exit code or None on timeout, combined output); the whole process group is killed on timeout."""
    p = subprocess.Popen(cmd, cwd=cwd, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                         start_new_session=True)
    try:
        out, _ = p.communicate(timeout=timeout)
        return p.returncode, out
    except subprocess.TimeoutExpired:
        os.killpg(p.pid, signal.SIGKILL)
        out, _ = p.communicate()
        return None, out


def classify(message):
    if MISSING.search(message or ""):
        return "missing"
    if ASSERTION.search(message or ""):
        return "assertion"
    return "error"


def js_results(tree, pkg, files, runner, env, timeout):
    """[(file, name, status, kind)] from vitest/jest JSON."""
    report = Path(tempfile.mkstemp(suffix=".json")[1])
    rel = [str((tree / f).relative_to(pkg)) for f in files]
    binary = pkg / "node_modules" / ".bin" / runner
    if not binary.exists():
        binary = tree / "node_modules" / ".bin" / runner
    if not binary.exists():
        raise Fail(f"{runner} not installed (no node_modules/.bin/{runner}); run with --install or install first")
    if runner == "vitest":
        cmd = [str(binary), "run", *rel, "--reporter=json", f"--outputFile={report}", "--passWithNoTests"]
    else:
        cmd = [str(binary), *rel, "--json", f"--outputFile={report}", "--passWithNoTests", "--ci"]
    code, out = run(cmd, pkg, env, timeout)
    if code is None:
        raise Fail(f"{runner} timed out after {timeout}s on {', '.join(files)}")
    try:
        data = json.loads(report.read_text(encoding="utf-8") or "{}")
    except (OSError, ValueError):
        data = {}
    finally:
        report.unlink(missing_ok=True)
    rows, seen = [], set()
    for tr in data.get("testResults", []):
        f = str(Path(tr.get("name", "")).resolve().relative_to(tree.resolve())) if tr.get("name") else "?"
        seen.add(f)
        cases = tr.get("assertionResults", [])
        if not cases:
            msg = tr.get("message") or tr.get("failureMessage") or ""
            rows.append((f, "(file)", "failed" if tr.get("status") == "failed" or msg else "passed",
                         classify(msg) if msg else ""))
        for c in cases:
            name = " > ".join([*c.get("ancestorTitles", []), c.get("title", "")]).strip(" >")
            st = c.get("status", "")
            rows.append((f, name, st, classify("\n".join(c.get("failureMessages", []))) if st == "failed" else ""))
    for f in files:
        if f not in seen:
            rows.append((f, "(file)", "failed" if code else "passed", classify(out) if code else ""))
    return rows


def pytest_results(tree, root, files, env, timeout):
    report = Path(tempfile.mkstemp(suffix=".xml")[1])
    py = os.environ.get("BASE_RUN_PYTHON") or (str(Path(root) / ".venv" / "bin" / "python")
                                                if (Path(root) / ".venv" / "bin" / "python").exists() else sys.executable)
    env = dict(env, PYTHONPATH=os.pathsep.join(filter(None, [str(tree / "src"), str(tree), env.get("PYTHONPATH")])),
               PYTHONDONTWRITEBYTECODE="1")
    cmd = [py, "-m", "pytest", "-q", "-p", "no:cacheprovider", "--rootdir", str(tree), "--continue-on-collection-errors", "-o", "junit_family=xunit1", f"--junitxml={report}", *files]
    code, out = run(cmd, tree, env, timeout)
    if code is None:
        raise Fail(f"pytest timed out after {timeout}s on {', '.join(files)}")
    if code in (3, 4) or "No module named pytest" in out:
        raise Fail(f"pytest could not run ({py}): {out.strip().splitlines()[-1] if out.strip() else code}")
    rows = []
    try:
        root_el = ET.parse(report).getroot()
    except (OSError, ET.ParseError):
        root_el = None
    finally:
        report.unlink(missing_ok=True)
    for case in (root_el.iter("testcase") if root_el is not None else []):
        cls, name = case.get("classname", ""), case.get("name", "")
        f = case.get("file") if case.get("file") in files else None
        f = f or next((x for x in files if cls and cls.replace(".", "/").startswith(x[:-3])), None)
        f = f or next((x for x in files if name and x[:-3].replace("/", ".") in name), None) or (files[0] if len(files) == 1 else "?")
        bad = case.find("failure") if case.find("failure") is not None else case.find("error")
        if case.find("skipped") is not None:
            rows.append((f, name, "skipped", ""))
        elif bad is not None:
            msg = f"{bad.get('message', '')}\n{bad.text or ''}"
            collect = not cls or "collect" in (bad.get("message") or "").lower()
            rows.append((f, "(file)" if collect else name, "failed", classify(msg)))
        else:
            rows.append((f, name, "passed", ""))
    if not rows:
        for f in files:
            rows.append((f, "(file)", "failed" if code else "passed", classify(out) if code else ""))
    return rows


CARGO_LINE = re.compile(r"^test (\S+) \.\.\. (ok|FAILED|ignored)", re.M)


def cargo_results(tree, root, files, env, timeout):
    rows = []
    target = env.get("CARGO_TARGET_DIR") or str(Path(git(root, "rev-parse", "--show-toplevel").strip()) / "target")
    env = dict(env, CARGO_TARGET_DIR=target)
    for f in files:
        crate = (tree / f).parent.parent
        cmd = ["cargo", "test", "--test", Path(f).stem, "--no-fail-fast"]
        code, out = run(cmd, crate, env, timeout)
        if code is None:
            raise Fail(f"cargo test timed out after {timeout}s on {f}")
        results = CARGO_LINE.findall(out)
        if not results:
            rows.append((f, "(file)", "failed" if code else "passed", classify(out) if code else ""))
            continue
        for name, st in results:
            block = re.search(rf"---- {re.escape(name)} stdout ----\n(.*?)(?:\n\n|\Z)", out, re.S)
            msg = block.group(1) if block else ""
            rows.append((f, name, {"ok": "passed", "FAILED": "failed"}.get(st, "skipped"),
                         ("assertion" if re.search(r"assert|panicked", msg) and not MISSING.search(msg) else classify(msg))
                         if st == "FAILED" else ""))
    return rows


def existing(base_src, name):
    """True if the base version of the file already has a test of that name."""
    if not base_src or name == "(file)":
        return False
    leaf = name.split(" > ")[-1].split("::")[-1].split("[")[0]
    return bool(leaf) and leaf in base_src


def link_node_modules(root, tree):
    for nm in Path(root).glob("**/node_modules"):
        rel = nm.relative_to(root)
        if "node_modules" in rel.parts[:-1] or any(p.startswith(".") for p in rel.parts):
            continue
        dest = tree / rel
        if dest.parent.is_dir() and not dest.exists():
            dest.symlink_to(nm.resolve(), target_is_directory=True)


def workspaces(root):
    pkg = Path(root) / "package.json"
    return (Path(root) / "pnpm-workspace.yaml").is_file() or (
        pkg.is_file() and '"workspaces"' in pkg.read_text(encoding="utf-8", errors="replace"))


def install(tree, timeout):
    for lock, cmd in (("pnpm-lock.yaml", ["pnpm", "install", "--offline", "--frozen-lockfile"]),
                      ("yarn.lock", ["yarn", "install", "--offline", "--frozen-lockfile"]),
                      ("bun.lock", ["bun", "install", "--frozen-lockfile"]),
                      ("package-lock.json", ["npm", "ci", "--offline", "--no-audit", "--no-fund"])):
        if (tree / lock).is_file():
            code, out = run(cmd, tree, dict(os.environ), timeout)
            if code != 0:
                raise Fail(f"{' '.join(cmd)} failed: {(out or '').strip().splitlines()[-1:] or code}")
            return


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--base", required=True, help="the phase file's Phase base: (or the commit before a fix)")
    ap.add_argument("--root", default=".")
    ap.add_argument("--timeout", type=int, default=300, help="seconds per runner call")
    ap.add_argument("--install", action="store_true", help="install node packages offline in the worktree")
    try:
        a = ap.parse_args(argv)
    except SystemExit:
        return 2
    root = Path(a.root).resolve()
    try:
        git(root, "rev-parse", "--verify", "--quiet", f"{a.base}^{{commit}}")
        tests = changed_tests(root, a.base)
    except Fail as e:
        print(f"base-run: {e}", file=sys.stderr)
        return 2
    kinds = {f: kind_of(root, f) for f in tests}
    runnable = {f: k for f, k in kinds.items() if k in ("vitest", "jest", "pytest", "cargo")}
    notes, errors, rows = [], [], []
    if runnable:
        top = Path(git(root, "rev-parse", "--show-toplevel").strip())
        prefix = root.relative_to(top) if root != top else Path(".")
        tmp = Path(tempfile.mkdtemp(prefix="base-run-")).resolve()
        wt = tmp / "wt"
        try:
            git(top, "worktree", "add", "--detach", "-q", str(wt), a.base)
            tree = wt / prefix
            for f in runnable:  # tests, fixtures and helpers of the phase, from the working tree
                dest = tree / f
                dest.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(root / f, dest)
            for f in git(root, "diff", "--name-only", "--relative", a.base, "--").splitlines() + \
                    git(root, "ls-files", "--others", "--exclude-standard").splitlines():
                if f not in tests and is_test_path(f) and (root / f).is_file():
                    (tree / f).parent.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(root / f, tree / f)
            env = dict(os.environ, CI="1")
            if any(k in ("vitest", "jest") for k in runnable.values()):
                if a.install:
                    install(tree, a.timeout)
                else:
                    link_node_modules(root, tree)
                    if workspaces(root):
                        notes.append("note: node_modules linked from the working tree — a test that imports a "
                                     "workspace package by name runs the working tree's code there; rerun with --install")
            groups = {}
            for f, k in runnable.items():
                key = (k, package_dir(tree, f) if k in ("vitest", "jest") else None)
                groups.setdefault(key, []).append(f)
            for (k, pkg), files in sorted(groups.items(), key=lambda x: (x[0][0], str(x[0][1]))):
                try:
                    if k in ("vitest", "jest"):
                        rows += js_results(tree, pkg or tree, files, k, env, a.timeout)
                    elif k == "pytest":
                        rows += pytest_results(tree, root, files, env, a.timeout)
                    else:
                        rows += cargo_results(tree, root, files, env, a.timeout)
                except Fail as e:
                    errors.append(f"error: {e}")
        except Fail as e:
            print(f"base-run: {e}", file=sys.stderr)
            return 2
        finally:
            subprocess.run(["git", "-C", str(top), "worktree", "remove", "--force", str(wt)], capture_output=True)
            subprocess.run(["git", "-C", str(top), "worktree", "prune"], capture_output=True)
            shutil.rmtree(tmp, ignore_errors=True)
    new = []
    for f, name, st, why in rows:
        if st in SKIPPED:
            notes.append(f"note: skipped on base: {f}::{name}")
            continue
        if tests.get(f) == "M" and existing(base_text(root, a.base, f), name):
            continue
        new.append((f, name, st, why))
    red = [r for r in new if r[2] == "failed"]
    green = [r for r in new if r[2] == "passed"]
    count = {k: sum(1 for r in red if r[3] == k) for k in ("assertion", "missing", "error")}
    names = ", ".join(f"{f}::{n}" for f, n, _, _ in green)
    print(f"base-run: {len(new)} new, {len(red)} red ({count['assertion']} assertion, {count['missing']} missing, "
          f"{count['error']} error), {len(green)} green-on-base" + (f" [{names}]" if names else ""))
    for f, name, st, why in new:
        print(f"{'red (' + why + ')' if st == 'failed' else 'green-on-base'}: {f}::{name}")
    ci = sorted(f for f, k in kinds.items() if k == "ci-only")
    if ci:
        print(f"ci-only: {', '.join(ci)}")
    for f, k in sorted(kinds.items()):
        if k.startswith("not run"):
            print(f"{k}: {f}")
    for line in notes + errors:
        print(line)
    return 1 if green or errors else 0


if __name__ == "__main__":
    sys.exit(main())
