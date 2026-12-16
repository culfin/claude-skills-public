#!/usr/bin/env python3
"""Runs the phase's new tests against the phase base's code: a test that passes there cannot fail.

    base-run.py --base <phase base> [--root <dir>] [--timeout 300] [--install] [--config <file> …]
                [--prepare <cmd> …] [--prepare-timeout 1800]

A temporary worktree at <base> keeps the production code of the base; the test files the phase added,
changed or renamed (tracked diff against <base> plus untracked files, from the working tree) are copied
into it, and only those run. Changed helpers and fixtures under test paths come along; everything else
stays at the base. The worktree is removed afterwards (also on Ctrl-C, SIGTERM, SIGHUP); the project's
tree is never touched.

Test files: `test_*.py`/`*_test.py`, `*.test.*`/`*.spec.*`, any JS/TS file under `__tests__/`, and a
`tests/*.rs` with a test attribute (`#[test]`, `#[tokio::test(…)]`, `#[rstest]` …). Other files under test
directories are helpers: copied, never run; so are vitest configs (`vitest*.config.*`, `vitest.workspace.*`)
the phase added or changed — a note names them.
Adapters, chosen per test file:
    vitest / jest   nearest package.json naming the runner. node_modules: a real directory in the
                    worktree whose entries link to the project's (its caches stay in the worktree);
                    --install runs the lock file's package manager offline in the worktree instead —
                    needed when a test imports a workspace package by name, which a link resolves to the
                    working tree's code. vitest: files the default config does not run are run again with
                    each further config in the package directory (`vitest<x>.config.*`, `vitest.config.<x>.*`;
                    with --config only those); a file no config or more than one runs is an error
    node --test     a JS/TS test file that imports `node:test` (`from 'node:test'`, `require('node:test')`): node's
                    own runner, never vitest or jest, even where package.json names one. One `node --test
                    --test-reporter=tap <file>` per file in its package directory ($BASE_RUN_NODE overrides node);
                    nested tests are `suite > test`, a file that does not load is `(file)`. Without node: not run
    pytest          <root>/.venv's python if present, else this python ($BASE_RUN_PYTHON overrides);
                    PYTHONPATH puts the base's src/ and root first. An editable install of the working tree
                    elsewhere (a .pth naming it) is reported as a note: the base may not be what runs
    cargo test      `--test <name>` in the crate of tests/; CARGO_TARGET_DIR <target>/base-run (its own
                    lock and cache, the project's build stays untouched). A new test function the run does not
                    report is an error (a note if the file has #[cfg(…)]: it may be off on this machine); a
                    tests/*.rs without a known test attribute is named in a note
    ci-only         Playwright, Cypress and other E2E specs: never run locally, listed for the CI
    not run         inline Rust tests in src/ (not separable from the code), other stacks

--prepare <cmd> (repeatable, in order): a shell command run in the base tree at --root after node_modules and
before any test — a build the tests need that a checkout lacks, e.g. a native (napi/Rust) module:
`--prepare "pnpm run build:native"`. CARGO_TARGET_DIR points into the run's temp dir (removed afterwards, never
the working tree's target/; a warm cache elsewhere: set it inside the command). A failure or a timeout
(--prepare-timeout, default 1800 s) is the `error:`, and no test runs. The command must write only inside the
base tree: a build into node_modules (linked to the working tree's; a note says so — use --install) or into the
project's venv changes the working tree; pytest imports the venv's installed extension, so a Python extension
must be built in place under the base tree (src/ or root). Without --prepare, a package.json of the tests (or of
--root) with a native build script (a `build…native`/`build…napi` name, or a `build…` script running napi/neon
build, node-gyp, cargo build) or a "napi" field is named in a note; base-run never runs it by itself (any command,
heavy, may write outside the tree). Every base run is
heavy (with --prepare or --install all the more): start it as `machine.py heavy run <repo> --holder <branch> --
python3 base-run.py …`; base-run takes no slot itself, so it never waits on or frees the caller's.

Only new tests count: the changed (or renamed) test files first run as the base has them; a test whose
name that run already reports is an existing test and is not judged (a note counts them).
Results per new test:
    red (assertion)  ran and failed on an assertion: the RED the phase needs
    red (missing)    did not load or the API it calls does not exist on the base (import, compile,
                     attribute or "is not a function" error; also a missing third-party package): red,
                     weaker evidence — it shows the code is new, not that the assertion is tight
    red (error)      failed with another error
    green-on-base    passed on the base: it cannot fail for this change

First line, the gate's `Base run` evidence:
    base-run: <N> new, <R> red (<a> assertion, <m> missing, <e> error), <G> green-on-base [<file::name>, …]
with `; error: <first runner error>` appended when a runner failed (timeout, missing, a requested file that
did not run) — such a run proves nothing and is never red. Then one line per new test, `ci-only: …`,
`not run: …`, `note: …`, `error: …`.
Exit 0 = no test green on the base and no runner error, 1 = otherwise, 2 = usage or git error.
"""
import argparse
import contextlib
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
TEST_NAME = re.compile(r"^test_.+\.py$|.+_test\.py$|.+\.(test|spec)\.[cm]?[jt]sx?$|"
                       r".+_(test|spec)\.(?:go|rb|rs|java|kt|swift|cs|php|ex|exs)$")
JS = re.compile(r"\.[cm]?[jt]sx?$")
E2E = re.compile(r"@playwright/test|from ['\"]cypress|\bcy\.|playwright", re.I)
MISSING = re.compile(r"^(?:E\s+)?(?:[\w.]+\.)?(?:ModuleNotFoundError|ImportError|AttributeError|NameError)\b|"
                     r"Cannot find module|Failed to (?:load|resolve)|does not provide an export named|is not a function|"
                     r"is not defined|is not a constructor|has no exported member|cannot import name|error\[E\d+\]|"
                     r"could not compile|unresolved import|cannot find (?:function|value|struct|type|trait|macro)|"
                     r"no (?:method|function|field) named|unexpected keyword argument|takes \d+ positional", re.I | re.M)
ASSERTION = re.compile(r"AssertionError|^assert\b|assert(ion)?\b.*failed|\bexpect(ed)?\b|toBe|toEqual|left == right|"
                       r"panicked at|DID NOT RAISE", re.I | re.M)
VITEST_FILE = re.compile(r"^vitest[\w.-]*\.(?:config|workspace)(?:\.[\w-]+)*\.(?:[cm]?[jt]s|json)$")
VITEST_EXTRA = re.compile(r"^vitest[\w.-]*\.config(?:\.[\w-]+)*\.[cm]?[jt]s$")
VITEST_DEFAULT = re.compile(r"^vitest\.config\.[cm]?[jt]s$")
RUST_ATTR = r"#\[\s*(?:\w+::)*(?:test|rstest|test_case|wasm_bindgen_test)\s*(?:\]|\()"  # #[test], #[tokio::test(…)] …
RUST_TEST = re.compile(RUST_ATTR + r"|#\[cfg\(test\)\]")
RUST_CFG = re.compile(r"#!?\[\s*cfg(?:_attr)?\s*\((?!\s*test\s*\))")
RUST_FN = re.compile(r"(?=" + RUST_ATTR + r")(?:#\[(?:[^\[\]]|\[[^\[\]]*\])*\]\s*)+"
                     r"(?:pub(?:\([^)]*\))?\s+)?(?:(?:async|const|unsafe)\s+)*fn\s+(\w+)")
SKIPPED = {"skipped", "pending", "todo", "disabled"}
NODE_TEST = re.compile(r"""(?:\bfrom\s*|\brequire\s*\(\s*|\bimport\s*\(\s*|\bimport\s+)['"]node:test['"]""")
TAP_RESULT = re.compile(r"^( *)(ok|not ok) \d+ - (.*?)(?: # (SKIP|TODO)\b.*)?$")
ERROR_LINE = re.compile(r"^(?:[A-Z]\w*)?(?:Error|Exception)\b")
NODE_CACHES = (".vite", ".vitest", ".cache")


class Fail(Exception):
    pass


def git(root, *args, check=True):
    r = subprocess.run(["git", "-C", str(root), "-c", "core.quotepath=off", *args], capture_output=True, text=True)
    if check and r.returncode:
        raise Fail(f"git {' '.join(args[:2])}: {r.stderr.strip() or 'failed'}")
    return r.stdout


def under_test_dir(path):
    return bool(TEST_DIRS & set(path.split("/")[:-1]))


def read(root, path):
    try:
        return (Path(root) / path).read_text(encoding="utf-8", errors="replace")
    except OSError:
        return ""


RUST_NOISE = re.compile(r"""r(#+)".*?"\1|"(?:\\.|[^"\\])*"|'(?:\\.|[^'\\])'|/\*.*?\*/|//[^\n]*""", re.S)


def rust_code(text):
    """Rust source without comments and with empty strings (a glob "src/*" opens no comment)."""
    return RUST_NOISE.sub(lambda m: "" if m.group().startswith("/") else '""', text)


def cargo_target(root, path):
    """A .rs file directly in a crate's tests/: an integration test target of its own."""
    parts = path.split("/")
    return (path.endswith(".rs") and len(parts) >= 2 and parts[-2] == "tests"
            and (Path(root) / path).parent.parent.joinpath("Cargo.toml").is_file())


def is_test_file(root, path):
    """A file a runner runs as tests (not a helper or fixture under a test directory)."""
    name, parts = path.rsplit("/", 1)[-1], path.split("/")
    if TEST_NAME.match(name):
        return True
    if JS.search(name) and "__tests__" in parts[:-1]:
        return js_runner(root, path) == "jest"  # jest runs every file there, vitest only *.test.*/*.spec.*
    if path.endswith(".rs"):
        return bool(RUST_TEST.search(rust_code(read(root, path))))
    return False


def changed_tests(root, base):
    """({test path: "A" | "M"}, {new path: old path} for renames, [changed helper paths]), relative to root."""
    tests, renamed, helpers = {}, {}, []
    with tempfile.TemporaryDirectory() as tmp:  # a throwaway index: untracked files and unstaged renames count
        env = dict(os.environ, GIT_INDEX_FILE=os.path.join(tmp, "index"))
        top = git(root, "rev-parse", "--show-toplevel").strip()
        for args in (("read-tree", "HEAD"), ("add", "-A")):
            r = subprocess.run(["git", "-C", top, *args], env=env, capture_output=True, text=True)
            if r.returncode:
                raise Fail(f"git {args[0]}: {r.stderr.strip()}")
        r = subprocess.run(["git", "-C", str(root), "-c", "core.quotepath=off", "diff", "--cached", "--name-status",
                            "-M", "--relative", base, "--"], env=env, capture_output=True, text=True)
        if r.returncode:
            raise Fail(f"git diff: {r.stderr.strip()}")
    entries = [(l.split("\t")[0][:1], l.split("\t")[1:]) for l in r.stdout.splitlines() if "\t" in l]
    for status, paths in entries:
        if status not in "AMR":
            continue
        path = paths[-1]
        if is_test_file(root, path):
            tests[path] = "A" if status == "A" else "M"
            if status == "R":
                renamed[path] = paths[0]
        elif under_test_dir(path) or TEST_NAME.match(path.rsplit("/", 1)[-1]) or VITEST_FILE.match(path.rsplit("/", 1)[-1]):
            helpers.append(path)
    return tests, renamed, helpers


def kind_of(root, path):
    """vitest | jest | node | pytest | cargo | ci-only | not run: <why>."""
    text = read(root, path)
    if JS.search(path):
        if NODE_TEST.search(text):  # node's own runner: vitest and jest cannot run these files
            return "node" if node_binary() else "not run: node not found (node --test)"
        if E2E.search(text) or "/e2e/" in f"/{path}":
            return "ci-only"
        return js_runner(root, path) or "not run: no vitest or jest in package.json"
    if path.endswith(".py"):
        return "pytest"
    if path.endswith(".rs"):
        if cargo_target(root, path):
            return "cargo"
        return "not run: inline Rust tests are not separable from the code"
    return "not run: no adapter for this stack"


def node_binary():
    """node for `node --test`: $BASE_RUN_NODE, else node on PATH; None if it cannot run."""
    node = os.environ.get("BASE_RUN_NODE") or shutil.which("node")
    return node if node and os.path.isfile(node) and os.access(node, os.X_OK) else None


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
    """(exit code or None on timeout, combined output); the whole process group is killed on timeout. Output goes
    to a file, not a pipe: a daemon the command leaves behind (a build server in its own session) keeps a pipe open
    and would hold the run until it exits."""
    with tempfile.TemporaryFile() as log:
        try:
            p = subprocess.Popen(cmd, cwd=cwd, env=env, stdout=log, stderr=subprocess.STDOUT, start_new_session=True)
        except OSError as e:
            raise Fail(f"{cmd[0]} cannot run: {e.strerror or e}")
        try:
            code = p.wait(timeout=timeout)
        except subprocess.TimeoutExpired:
            os.killpg(p.pid, signal.SIGKILL)
            p.wait()
            code = None
        except BaseException:  # Ctrl-C or SIGTERM: the runner has its own session and would outlive us
            with contextlib.suppress(ProcessLookupError):
                os.killpg(p.pid, signal.SIGKILL)
            raise
        log.seek(0)
        return code, log.read().decode("utf-8", errors="replace")


def reason(message):
    line = next((l.strip() for l in (message or "").splitlines() if l.strip()), "")
    return line[:120]


def classify(message):
    """From the failure's own message lines only (not the test source a traceback quotes)."""
    lines = (message or "").splitlines()
    head = "\n".join([*lines[:1], *(l for l in lines if l.startswith(("E ", "Error", "TypeError", "ReferenceError")))])
    if MISSING.search(head):
        return "missing"
    if ASSERTION.search(head):
        return "assertion"
    return "error"


def verdict(message):
    """`<kind>\t<first line>` of a failure."""
    return f"{classify(message)}\t{reason(message)}"


def scratch(suffix):
    fd, name = tempfile.mkstemp(suffix=suffix)
    os.close(fd)
    return Path(name)


def tail(out, code):
    return " ".join(out.strip().splitlines()[-2:])[:200] if out and out.strip() else f"exit {code}"


def vitest_configs(pkg):
    """The package directory's further vitest configs (vitest<x>.config.*, vitest.config.<x>.*), by name."""
    return sorted(p for p in pkg.iterdir() if p.is_file() and VITEST_EXTRA.match(p.name)
                  and not VITEST_DEFAULT.match(p.name)) if pkg.is_dir() else []


def js_results(tree, pkg, files, runner, env, timeout, hand=None, track=None):
    """[(file, name, status, verdict)] from vitest/jest JSON, for FILES only. Files the default config does not
    run are run with each further config: HAND (the --config files inside PKG) if given, else for vitest the
    package's further configs (vitest_configs). A file more than one of them runs is an error, as is a file none
    runs. TRACK collects the HAND configs inside PKG ("used") and the packages ("pkgs")."""
    binary = next((b for b in (pkg / "node_modules" / ".bin" / runner, tree / "node_modules" / ".bin" / runner)
                   if b.exists()), None)
    if binary is None:
        raise Fail(f"{runner} not installed (no node_modules/.bin/{runner}); run with --install or install first")
    inside = [c for c in hand or [] if c.resolve().is_relative_to(pkg.resolve())]
    if track is not None:
        track["used"].update(inside)
        track["pkgs"].add(str(pkg.relative_to(tree)) if pkg != tree else ".")
    further = [c for c in inside if c.is_file()] if hand else vitest_configs(pkg) if runner == "vitest" else []
    default = next((p.name for p in sorted(pkg.glob(f"{runner}.config.*"))
                    if runner != "vitest" or VITEST_DEFAULT.match(p.name)), "default config")
    tried, ran, last = [default], False, ""

    def once(config, subset):
        """{file: rows} for the SUBSET files the runner reported with CONFIG (None: the default)."""
        nonlocal ran, last
        rel = [str((tree / f).relative_to(pkg)) for f in subset]
        report = scratch(".json")
        try:
            if runner == "vitest":
                cmd = [str(binary), "run", *rel, "--reporter=json", f"--outputFile={report}", "--passWithNoTests"]
            else:
                cmd = [str(binary), "--runTestsByPath", *rel, "--json", f"--outputFile={report}", "--passWithNoTests",
                       "--ci"]
            if config:
                cmd.append(f"--config={config}")
            code, out = run(cmd, pkg, env, timeout)
            if code is None:
                raise Fail(f"{runner} timed out after {timeout}s on {', '.join(subset)}"
                           + (f" (config {config.name})" if config else ""))
            try:
                data = json.loads(report.read_text(encoding="utf-8") or "{}")
            except (OSError, ValueError):
                data = {}
        finally:
            report.unlink(missing_ok=True)
        if not data.get("testResults"):
            last = tail(out, code)
            return {}
        ran, got = True, {}
        for tr in data["testResults"]:
            try:
                f = str(Path(tr.get("name", "")).resolve().relative_to(tree.resolve()))
            except ValueError:
                continue
            if f not in subset:  # a runner filter also matched another file
                continue
            rows = got.setdefault(f, [])
            cases = tr.get("assertionResults", [])
            if not cases:
                msg = tr.get("message") or tr.get("failureMessage") or ""
                if msg or tr.get("status") == "failed":
                    rows.append((f, "(file)", "failed", verdict(msg)))
            for c in cases:
                title = " > ".join([*c.get("ancestorTitles", []), c.get("title", "")]).strip(" >")
                st = c.get("status", "")
                rows.append((f, title, st, verdict("\n".join(c.get("failureMessages", []))) if st == "failed" else ""))
        return got

    got = once(None, files)
    rows = [r for f in files for r in got.get(f, [])]
    rest = [f for f in files if f not in got]
    claims = {}  # file -> [(config name, rows)], every further config runs the whole rest
    for config in further if rest else []:
        tried.append(config.name)
        for f, r in once(config, rest).items():
            claims.setdefault(f, []).append((config.name, r))
    if not ran:
        raise Fail(f"{runner} ran no test file (runner or config broken, not red)"
                   + (f"; configs tried: {', '.join(tried)}" if len(tried) > 1 else "") + f": {last}")
    twice = [f for f in rest if len(claims.get(f, [])) > 1]
    if twice:
        names = [n for n in tried if any(n == c for f in twice for c, _ in claims[f])]
        raise Fail(f"{runner}: more than one config runs {', '.join(twice)} ({', '.join(names)}); name the right "
                   "one with --config — not red, not green")
    rows += [r for f in rest if f in claims for r in claims[f][0][1]]
    missed = [f for f in rest if f not in claims]
    if missed:
        raise Fail(f"{runner} did not run {', '.join(missed)} (configs tried: {', '.join(tried)}; config include or "
                   "project filter? a config by another name: --config <file>) — not red, not green")
    return rows


def tap_fields(lines, i, indent):
    """({key: value}, next index) of the YAML block a TAP result at INDENT may have at line I (block scalars joined)."""
    pad = " " * (indent + 2)
    if i >= len(lines) or lines[i] != pad + "---":
        return {}, i
    fields, key, block, i = {}, None, False, i + 1
    while i < len(lines) and lines[i] != pad + "...":
        line, i = lines[i], i + 1
        body = line[len(pad):] if line.startswith(pad) else line.strip()
        m = re.match(r"^(\w+): ?(.*)$", body)
        if m:
            key, value = m.groups()
            block = value in ("|", "|-", ">", ">-")
            fields[key] = "" if block else value.strip("'\"")
        elif key and block:
            fields[key] += ("\n" if fields[key] else "") + body.strip()
    return fields, i + 1


def tap_rows(f, out):
    """[(file, name, status, verdict)] for the leaf tests of node's TAP output; a suite's name prefixes its tests
    (`suite > test`). A top-level failure with an exit code is the file itself not loading: `(file)`, with the error
    line from the diagnostics before it."""
    lines, pending, diag, i = out.splitlines(), {}, [], 0
    while i < len(lines):
        m = TAP_RESULT.match(lines[i])
        if not m:
            text = lines[i].strip()
            if text.startswith("# ") and not text.startswith("# Subtest:"):
                diag.append(text[2:])
            i += 1
            continue
        indent = len(m.group(1))
        fields, i = tap_fields(lines, i + 1, indent)
        name = m.group(3).replace("\\#", "#").replace("\\\\", "\\")
        node = {"name": name, "ok": m.group(2) == "ok", "skip": bool(m.group(4)), "fields": fields, "diag": diag,
                "children": pending.pop(indent // 4 + 1, [])}
        diag = []
        pending.setdefault(indent // 4, []).append(node)
    rows = []

    def walk(node, path):
        if node["children"]:
            for child in node["children"]:
                walk(child, [*path, node["name"]])
            return
        fields = node["fields"]
        if node["skip"]:
            rows.append((f, " > ".join([*path, node["name"]]), "skipped", ""))
        elif node["ok"]:
            rows.append((f, " > ".join([*path, node["name"]]), "passed", ""))
        elif not path and "exitCode" in fields:
            line = next((l for l in node["diag"] if ERROR_LINE.match(l)), fields.get("error", ""))
            rows.append((f, "(file)", "failed", verdict(line)))
        else:
            error = fields.get("error", "")
            rows.append((f, " > ".join([*path, node["name"]]), "failed",
                         verdict(f"{fields['name']}: {error}" if fields.get("name") else error)))

    for node in pending.get(0, []):
        walk(node, [])
    return rows


def node_results(tree, pkg, files, env, timeout):
    """[(file, name, status, verdict)] from `node --test` (TAP), one run per file in the package directory."""
    node, rows = node_binary(), []
    for f in files:
        code, out = run([node, "--test", "--test-reporter=tap", str((tree / f).relative_to(pkg))], pkg, env, timeout)
        if code is None:
            raise Fail(f"node --test timed out after {timeout}s on {f}")
        got = tap_rows(f, out)
        if not got:
            raise Fail(f"node --test ran no test in {f} (not red, not green): {tail(out, code)}")
        rows += got
    return rows


def pytest_results(tree, root, files, env, timeout):
    venv = Path(root) / ".venv" / "bin" / "python"
    py = os.environ.get("BASE_RUN_PYTHON") or (str(venv) if venv.exists() else sys.executable)
    env = dict(env, PYTHONPATH=os.pathsep.join(filter(None, [str(tree / "src"), str(tree), env.get("PYTHONPATH")])),
               PYTHONDONTWRITEBYTECODE="1")
    report = scratch(".xml")
    try:
        cmd = [py, "-m", "pytest", "-q", "-p", "no:cacheprovider", "--rootdir", str(tree),
               "--continue-on-collection-errors", "-o", "junit_family=xunit1", f"--junitxml={report}", *files]
        code, out = run(cmd, tree, env, timeout)
        if code is None:
            raise Fail(f"pytest timed out after {timeout}s on {', '.join(files)}")
        if code in (3, 4) or "No module named pytest" in out:
            raise Fail(f"pytest could not run ({py}): {tail(out, code)}")
        try:
            root_el = ET.parse(report).getroot()  # pytest's own report, written just now
        except (OSError, ET.ParseError):
            root_el = None
    finally:
        report.unlink(missing_ok=True)
    rows, seen = [], set()
    for case in (root_el.iter("testcase") if root_el is not None else []):
        cls, name = case.get("classname", ""), case.get("name", "")
        f = case.get("file") if case.get("file") in files else None
        f = f or next((x for x in files if cls and cls.replace(".", "/").startswith(x[:-3])), None)
        f = f or next((x for x in files if name and x[:-3].replace("/", ".") in name), None)
        if f is None:
            continue
        seen.add(f)
        module = f[:-3].replace("/", ".")
        if cls.startswith(module + "."):
            name = f"{cls[len(module) + 1:]}::{name}"  # TestA::test_x and TestB::test_x stay apart
        bad = case.find("failure") if case.find("failure") is not None else case.find("error")
        if case.find("skipped") is not None:
            rows.append((f, name, "skipped", ""))
        elif bad is not None:
            text = bad.text or ""
            msg = "\n".join([bad.get("message", ""), *(l for l in text.splitlines() if l.startswith("E "))])
            collect = not cls or "collect" in (bad.get("message") or "").lower()
            rows.append((f, "(file)" if collect else name, "failed", verdict(msg)))
        else:
            rows.append((f, name, "passed", ""))
    missed = [f for f in files if f not in seen]
    if missed:
        raise Fail(f"pytest did not run {', '.join(missed)} (not red, not green): {tail(out, code)}")
    return rows


CARGO_LINE = re.compile(r"^test (\S+)(?: - should panic)? \.\.\. (ok|FAILED|ignored)", re.M)


def cargo_unreported(root, base, path, old, rows):
    """The test functions PATH adds to its base version OLD that no row reports (a parametrized test is reported as
    <function>::<case>). None are missing when the file did not compile."""
    if any(name == "(file)" for f, name, _, _ in rows if f == path):
        return []
    was = git(root, "show", f"{base}:./{old}", check=False)
    seen = {part for f, name, _, _ in rows if f == path for part in name.split("::")}
    new = set(RUST_FN.findall(rust_code(read(root, path)))) - set(RUST_FN.findall(rust_code(was)))
    return sorted(new - seen)


def cargo_results(tree, root, files, env, timeout):
    rows = []
    target = env.get("CARGO_TARGET_DIR") or str(Path(git(root, "rev-parse", "--show-toplevel").strip()) / "target")
    env = dict(env, CARGO_TARGET_DIR=str(Path(target) / "base-run"))
    for f in files:
        crate = (tree / f).parent.parent
        code, out = run(["cargo", "test", "--test", Path(f).stem, "--no-fail-fast"], crate, env, timeout)
        if code is None:
            raise Fail(f"cargo test timed out after {timeout}s on {f}")
        results = CARGO_LINE.findall(out)
        if not results:
            if code and re.search(r"could not compile|error\[E\d+\]", out):
                rows.append((f, "(file)", "failed", verdict(next((l for l in out.splitlines()
                                                                   if l.startswith("error")), out))))
                continue
            raise Fail(f"cargo test ran no test in {f} (not red, not green): {reason(out[-400:])}")
        for name, st in results:
            block = re.search(rf"---- {re.escape(name)} stdout ----\n(.*?)(?:\n\n|\Z)", out, re.S)
            msg = block.group(1) if block else ""
            kind = "assertion" if re.search(r"assert|panicked", msg) and not MISSING.search(msg) else classify(msg)
            rows.append((f, name, {"ok": "passed", "FAILED": "failed"}.get(st, "skipped"),
                         f"{kind}\t{reason(msg)}" if st == "FAILED" else ""))
    return rows


def link_node_modules(root, tree):
    """Each node_modules of the project (not nested in another) becomes a real directory in the worktree whose
    entries link to the project's; caches (.vite …) stay the worktree's own."""
    for d, dirs, _ in os.walk(root):
        rel = Path(d).relative_to(root)
        if "node_modules" in dirs:
            src, dest = Path(d) / "node_modules", tree / rel / "node_modules"
            if (tree / rel).is_dir() and not dest.exists():
                dest.mkdir()
                for entry in src.iterdir():
                    if entry.name not in NODE_CACHES:
                        (dest / entry.name).symlink_to(entry.resolve(), target_is_directory=entry.is_dir())
        dirs[:] = [x for x in dirs if x != "node_modules" and not x.startswith(".") and x != "target"]


def workspaces(root):
    pkg = Path(root) / "package.json"
    return (Path(root) / "pnpm-workspace.yaml").is_file() or (
        pkg.is_file() and '"workspaces"' in pkg.read_text(encoding="utf-8", errors="replace"))


def editable_note(root):
    """An editable install of the working tree in the project's venv: the base may not be what pytest imports."""
    for pth in (Path(root) / ".venv").glob("lib/python*/site-packages/*.pth"):
        if str(Path(root).resolve()) in pth.read_text(encoding="utf-8", errors="replace"):
            return (f"note: {pth.name} installs the working tree editable — PYTHONPATH puts the base's src/ and root "
                    "first; a package outside them may still import the working tree's code")
    return None


LOCKS = (("pnpm-lock.yaml", ["pnpm", "install", "--offline", "--frozen-lockfile"]),
         ("yarn.lock", ["yarn", "install", "--offline", "--frozen-lockfile"]),
         ("bun.lock", ["bun", "install", "--frozen-lockfile"]),
         ("package-lock.json", ["npm", "ci", "--offline", "--no-audit", "--no-fund"]))
NATIVE_SCRIPT = re.compile(r"\b(?:napi|neon) build\b|\bnode-gyp\b|\bcargo(?:-cp-artifact| build)\b")


def native_hints(root, pkgs):
    """Notes for each package (of the JS tests, and root) that builds a native module: base-run never runs that build
    by itself (arbitrary, heavy, may write outside the tree); --prepare does it in the base tree."""
    out = []
    for pkg in sorted({Path(root), *pkgs}):
        try:
            data = json.loads((pkg / "package.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        scripts = data.get("scripts") if isinstance(data.get("scripts"), dict) else {}
        # a build…native/napi name first; a script running a native build counts only when its name says build
        # (never `dev` or `test`, which go on to a server or the suite)
        found = [n for n in scripts if "build" in n and re.search(r"native|napi", n)]
        found += [n for n, c in scripts.items() if n not in found and "build" in n and isinstance(c, str)
                  and NATIVE_SCRIPT.search(c)]
        rel = "package.json" if pkg == Path(root) else f"{pkg.relative_to(root)}/package.json"
        cd = "" if pkg == Path(root) else f"cd {pkg.relative_to(root)} && "
        why = "the base tree has no native module until it is built there: --prepare"
        if found:
            d = pkg
            while not any((d / lock).is_file() for lock, _ in LOCKS) and d != Path(root) and d.parent != d:
                d = d.parent
            pm = next((cmd[0] for lock, cmd in LOCKS if (d / lock).is_file()), "npm")
            out.append(f"note: {rel} has a native build script ({', '.join(found)}) — {why} "
                       f'"{cd}{pm} run {found[0]}"')
        elif "napi" in data:
            out.append(f'note: {rel} has a "napi" field — {why} "<build command>"')
    return out


def prepare(cmds, tree, env, timeout):
    """Runs each --prepare command in the base tree, in order; the first failure as an error line, else None."""
    for cmd in cmds:
        code, out = run(["/bin/sh", "-c", cmd], tree, env, timeout)
        if code is None:
            return f"error: --prepare `{cmd}` timed out after {timeout}s — no test ran (not red, not green)"
        if code:
            return f"error: --prepare `{cmd}` failed: {tail(out, code)} — no test ran (not red, not green)"
    return None


def install(tree, timeout):
    for lock, cmd in LOCKS:
        if (tree / lock).is_file():
            code, out = run(cmd, tree, dict(os.environ), timeout)
            if code != 0:
                raise Fail(f"{' '.join(cmd)} failed: {tail(out, code)}")
            return


def on_signal(signum, _frame):
    raise KeyboardInterrupt(f"signal {signum}")


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--base", required=True, help="the phase file's Phase base: (or the commit before a fix)")
    ap.add_argument("--root", default=".")
    ap.add_argument("--timeout", type=int, default=300, help="seconds per runner call")
    ap.add_argument("--install", action="store_true", help="install node packages offline in the worktree")
    ap.add_argument("--config", action="append", default=[], metavar="FILE",
                    help="a further vitest/jest config (relative to --root, inside the tests' package), tried "
                         "instead of the found ones for files the default one did not run; taken from the working "
                         "tree; repeatable")
    ap.add_argument("--prepare", action="append", default=[], metavar="CMD",
                    help="a shell command run in the base tree (at --root) before the tests, e.g. the native module's "
                         "build; repeatable, in order; a failure is an error, no test runs")
    ap.add_argument("--prepare-timeout", type=int, default=1800, help="seconds per --prepare command")
    try:
        a = ap.parse_args(argv)
    except SystemExit:
        return 2
    for sig in (signal.SIGTERM, signal.SIGHUP):
        signal.signal(sig, on_signal)
    root = Path(a.root).resolve()
    notes, hand = [], []
    for c in a.config:  # relative to --root (an absolute path inside it is fine), from the working tree
        path = (root / c).resolve()
        if not path.is_relative_to(root):
            print(f"base-run: --config {c} lies outside --root {root}", file=sys.stderr)
            return 2
        if path.is_file():
            hand.append(str(path.relative_to(root)))
        else:
            notes.append(f"note: --config {c} does not exist in the working tree; ignored")
    try:
        git(root, "rev-parse", "--verify", "--quiet", f"{a.base}^{{commit}}")
        tests, renamed, helpers = changed_tests(root, a.base)
    except Fail as e:
        print(f"base-run: {e}", file=sys.stderr)
        return 2
    kinds = {f: kind_of(root, f) for f in tests}
    runnable = {f: k for f, k in kinds.items() if k in ("vitest", "jest", "node", "pytest", "cargo")}
    errors, rows, before, track = [], [], set(), {"used": set(), "pkgs": set()}
    js = [f for f, k in runnable.items() if k in ("vitest", "jest")]
    if js and not a.prepare:
        notes += native_hints(root, {package_dir(root, f) or root for f in js})
    if a.prepare and not runnable:
        notes.append("note: --prepare not run: no new test to run")
    odd = [h for h in helpers if cargo_target(root, h)]
    if odd:
        notes.append(f"note: no test attribute found, copied as a helper, not run: {', '.join(odd)}")
    if runnable:
        top = Path(git(root, "rev-parse", "--show-toplevel").strip()).resolve()
        prefix = root.relative_to(top) if root != top else Path(".")
        tmp = Path(tempfile.mkdtemp(prefix="base-run-")).resolve()
        wt = tmp / "wt"
        try:
            git(top, "worktree", "add", "--detach", "-q", str(wt), a.base)
            tree = wt / prefix
            env = dict(os.environ, CI="1")
            if any(k in ("vitest", "jest", "node") for k in runnable.values()):
                if a.install:
                    install(tree, a.timeout)
                else:
                    link_node_modules(root, tree)
                    if workspaces(root):
                        notes.append("note: node_modules linked from the working tree — a test that imports a "
                                     "workspace package by name runs the working tree's code there; rerun with --install")
            if "pytest" in runnable.values() and editable_note(root):
                notes.append(editable_note(root))

            def run_all(files, names=None):
                out, groups = [], {}
                for f in files:
                    k = runnable[(names or {}).get(f, f)]
                    groups.setdefault((k, package_dir(tree, f) if k in ("vitest", "jest", "node") else None),
                                      []).append(f)
                for (k, pkg), group in sorted(groups.items(), key=lambda x: (x[0][0], str(x[0][1]))):
                    try:
                        if k in ("vitest", "jest"):
                            out += js_results(tree, pkg or tree, group, k, env, a.timeout,
                                              [tree / c for c in hand], track)
                        elif k == "node":
                            out += node_results(tree, pkg or tree, group, env, a.timeout)
                        elif k == "pytest":
                            out += pytest_results(tree, root, group, env, a.timeout)
                        else:
                            out += cargo_results(tree, root, group, env, a.timeout)
                    except Fail as e:
                        errors.append(f"error: {e}")
                return out

            if a.prepare:  # build what the base's tests need (a native module) in the base tree, before any test
                if not a.install and js:
                    notes.append("note: --prepare with linked node_modules — a build that writes into node_modules "
                                 "writes into the working tree's; use --install")
                # cargo output in the run's own temp dir: never the working tree's target/, removed afterwards
                penv = dict(env, CARGO_TARGET_DIR=str(tmp / "cargo-target"))
                err = prepare(a.prepare, tree, penv, a.prepare_timeout)
                if err:
                    errors.append(err)
            if not errors:
                # Pass 1: changed and renamed test files as the base has them name the existing tests.
                old = {renamed.get(f, f): f for f in runnable if tests[f] == "M"}
                if old:
                    failed_before = len(errors)
                    before = {(old[f], n) for f, n, _, _ in run_all(list(old), names=old) if n != "(file)"}
                    if len(errors) > failed_before:
                        notes.append("note: the base run of the changed test files failed — their existing tests count "
                                     "as new: " + "; ".join(e[7:] for e in errors[failed_before:]))
                        del errors[failed_before:]
                copied = [h for h in helpers if VITEST_FILE.match(h.rsplit("/", 1)[-1])]
                if copied and "vitest" in runnable.values():
                    notes.append("note: vitest config from the working tree (added or changed by the phase): "
                                 + ", ".join(copied))
                for f in list(runnable) + helpers + hand:  # the phase's tests, helpers and fixtures, from the working tree
                    if (root / f).is_file():
                        (tree / f).parent.mkdir(parents=True, exist_ok=True)
                        # A fresh date, not copy2: the base pass built this file, and cargo takes a copy dated
                        # before that build for unchanged and runs the old binary.
                        shutil.copy(root / f, tree / f)
                rows = run_all(list(runnable))
                for f in [f for f, k in runnable.items() if k == "cargo" and not errors]:
                    lost = ", ".join(f"{f}::{n}" for n in cargo_unreported(root, a.base, f, renamed.get(f, f), rows))
                    if lost and RUST_CFG.search(rust_code(read(root, f))):
                        notes.append(f"note: not reported, the file has #[cfg(…)]: {lost}")
                    elif lost:
                        errors.append(f"error: cargo test did not report {lost} (not red, not green)")
                for c in hand:
                    if track["pkgs"] and tree / c not in track["used"]:
                        notes.append(f"note: --config {c} lies outside the package of the tests it was for "
                                     f"({', '.join(sorted(track['pkgs']))}); not used")
        except Fail as e:
            print(f"base-run: {e}", file=sys.stderr)
            return 2
        finally:
            subprocess.run(["git", "-C", str(top), "worktree", "remove", "--force", str(wt)], capture_output=True)
            shutil.rmtree(tmp, ignore_errors=True)
    new, kept = [], 0
    for f, name, st, why in rows:
        if st in SKIPPED:
            notes.append(f"note: skipped on base: {f}::{name}")
            continue
        if (f, name) in before:
            kept += 1
            continue
        new.append((f, name, st, why))
    red = [r for r in new if r[2] == "failed"]
    green = [r for r in new if r[2] == "passed"]
    count = {k: sum(1 for r in red if r[3].split("\t")[0] == k) for k in ("assertion", "missing", "error")}
    names = ", ".join(f"{f}::{n}" for f, n, _, _ in green)
    print(f"base-run: {len(new)} new, {len(red)} red ({count['assertion']} assertion, {count['missing']} missing, "
          f"{count['error']} error), {len(green)} green-on-base" + (f" [{names}]" if names else "")
          + (f"; {errors[0]}" if errors else ""))
    for f, name, st, why in new:
        kind, _, msg = why.partition("\t")
        print(f"red ({kind}): {f}::{name}" + (f" — {msg}" if msg else "") if st == "failed" else f"green-on-base: {f}::{name}")
    ci = sorted(f for f, k in kinds.items() if k == "ci-only")
    if ci:
        print(f"ci-only: {', '.join(ci)}")
    for f, k in sorted(kinds.items()):
        if k.startswith("not run"):
            print(f"{k}: {f}")
    if kept:
        notes.append(f"note: {kept} existing tests in changed files not judged (same name on the base)")
    for line in notes + errors:
        print(line)
    return 1 if green or errors else 0


if __name__ == "__main__":
    sys.exit(main())
