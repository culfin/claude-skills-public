#!/usr/bin/env python3
"""Checks the final answer of a Codex review and writes it as an analyzer report. Writes only --out.

    codex-result.py check --schema <file> --result <file> --role <role> --out <file> [--checkout <dir>]
                          [--log <codex log>]
    codex-result.py model-schema --schema <file>
    codex-result.py localize-prompt --prompt <file> --analyzers <dir> --to <dir> [--top <repo>
                          --checkout <clone> --files <dir> --input ORIG COPY… --home <dir>
                          --root <dir>… --deny <dir>…]

`check`: exit 0 = the answer is a usable review; --out then holds the findings table, a
`reviewer: codex` line and the `Result:` line of analyzers/CONTRACT.md. Exit 3 = unusable; one line
`fallback: <reason>` on stdout and --out is not written; the reason is concrete (the blocked reason,
the sentence that tripped the check, the start of a non-JSON answer, Codex's last error line from
--log). Exit 2 = usage error.
Every finding must name a file inside the reviewed checkout (relative, or absolute under
--checkout, which is then made relative). A finding outside it makes the whole answer unusable
(exit 3), not just that row: Codex then read beyond the review scope — the sign of a prompt
injection in the reviewed text — and its other findings cannot be trusted either; dropping the row
silently would also hide the attempt from the gate.
`localize-prompt`: prints the prompt with every path to an analyzer file of --analyzers rewritten
to a copy in --to (all analyzer files come along), so Codex needs no read access to the skill
directory. With --top/--checkout/--files every other path the prompt names becomes readable too —
the most frequent sandbox failure was Codex refused a requirement, diff or brief the prompt named
in the working repository or /tmp: an --input original → its copy; a file of --top → the clone's
file (missing there and untracked: copied into the clone, never over a tracked one, relative
names too); a file
or small directory under a --root (temp dirs, the skill) → a copy in --files; elsewhere in $HOME
nothing. `file:12` counts as `file`. Never copied: files git ignores (local secrets live there),
credential names (`.env*`, `.npmrc`, keys, `*secret*` …) and folders (`.ssh`, `.config` … at any
depth), --deny, $HOME or a root itself, a target behind a symlinked parent, files over 2 MB, trees
over 200 files or 5 MB; those are listed at the end as "not available here".
`model-schema`: prints the schema for Codex's --output-schema without `minimum`/`minLength`, so the
model can still answer `files_read: 0` honestly instead of being forced into a made-up number; the
bounds are checked here.

Why a script: Codex has answered with exit 0 while saying "tool attempts timed out" and having read
nothing. Read as text, that looks like "no findings" and would pass a gate item that was never
checked. Here an answer counts only if it matches the schema, read at least one file, names no
blocking reason and carries evidence (file, line, quote, failing input) for every finding. The
`Result:` line is computed from the findings, not copied from the model.
"""
import argparse
import json
import os
import re
import shutil
import subprocess
import sys

TITLES = {"diff": "Diff review", "security": "Security review", "fix": "Fix review",
          "similar": "Similar bugs"}
# Phrases in the model's own summary that mean it did not get to look at the code. Kept narrow:
# "timeout handling" or "could not run the tests" are normal parts of a review.
UNVERIFIED = re.compile(
    # Heads name Codex's own tooling only: "commands/calls/attempts failed" also describes reviewed code.
    r"\b(?:tools?|shell|sandbox|file reads?|my reads?)(?: \w+){0,2} (?:timed out|failed)"
    r"|\btimed out (?:while |when )?(?:reading|running|opening|executing|calling)"
    r"|could(?: not|n't) (?:read|open|access)|unable to (?:read|open|access)|not able to (?:read|open|access)"
    r"|nothing (?:was )?(?:read|checked)|no files? (?:were |was )?read"
    # The sandbox blocking a test run or network is normal; only blocked reads mean nothing was checked.
    r"|sandbox (?:denied|blocked)(?: \w+){0,2} (?:reads?|reading|files?|access|opening)", re.I)


def errors(value, schema, path="$"):
    """Minimal JSON Schema check for the keywords the review schema uses."""
    kind = schema.get("type")
    ok = {"object": isinstance(value, dict), "array": isinstance(value, list),
          "string": isinstance(value, str), "boolean": isinstance(value, bool),
          "integer": isinstance(value, int) and not isinstance(value, bool)}.get(kind, True)
    if not ok:
        return [f"{path} is not {kind}"]
    found = []
    if "enum" in schema and value not in schema["enum"]:
        found.append(f"{path} not in {schema['enum']}")
    if "minimum" in schema and value < schema["minimum"]:
        found.append(f"{path} < {schema['minimum']}")
    if "minLength" in schema and len(value.strip()) < schema["minLength"]:
        found.append(f"{path} is empty")
    if kind == "object":
        props = schema.get("properties", {})
        found += [f"{path}.{k} missing" for k in schema.get("required", []) if k not in value]
        if schema.get("additionalProperties") is False:
            found += [f"{path}.{k} not allowed" for k in value if k not in props]
        for k, sub in props.items():
            if k in value:
                found += errors(value[k], sub, f"{path}.{k}")
    if kind == "array":
        for i, item in enumerate(value):
            found += errors(item, schema["items"], f"{path}[{i}]")
    return found


def strip_bounds(node):
    if isinstance(node, dict):
        return {k: strip_bounds(v) for k, v in node.items() if k not in ("minimum", "minLength")}
    if isinstance(node, list):
        return [strip_bounds(v) for v in node]
    return node


ANALYZER_PATH = re.compile(r"[^\s`'\"(<\[]*/analyzers/([A-Za-z0-9_.-]+\.md)")
# Paths the prompt names: absolute (or ~/) and relative ones with a directory or a file suffix.
ABS_PATH = re.compile(r"(?<![\w.$~/:-])~?/[^\s`'\"()<>\[\]{},;|*?]+")
REL_PATH = re.compile(r"(?<![\w.$~/:-])(?:[\w.-]+/)+[\w.-]*|(?<![\w.$~/:-])[\w-][\w.-]*\.[A-Za-z]\w{0,5}(?![\w/])")
FILE_MAX, TREE_FILES, TREE_BYTES = 2_000_000, 200, 5_000_000
SKIP_DIRS = {".git", "node_modules"}
CRED_DIRS = (".ssh", ".aws", ".config", ".codex", ".gnupg", ".docker", ".kube", "Library/Keychains")
CRED_NAMES = {d.split("/")[-1] for d in CRED_DIRS}
LINE_SUFFIX = re.compile(r"(?::\d+){1,2}$")          # file.py:12 or file.py:12:5


# Names that hold credentials: never copied, wherever they sit (the profile denies only folders).
SECRET_NAME = re.compile(r"^(?:\.env(?:\..*)?|\.envrc|\.dev\.vars|\.npmrc|\.netrc|\.pypirc|\.pgpass"
                         r"|\.git-credentials|\.htpasswd|id_(?:rsa|dsa|ecdsa|ed25519)(?:\.pub)?"
                         r"|.*\.(?:pem|key|p12|pfx|keystore|jks)|.*(?:credential|secret|password).*"
                         r"|.*tokens?\.(?:txt|json|ya?ml|toml))$", re.I)


def is_env(name):
    return bool(SECRET_NAME.match(name))


def under(path, root):
    return path == root or path.startswith(root.rstrip(os.sep) + os.sep)


def tree(src, allowed=None):
    """Regular files of a directory (relative paths) for a copy, or None when it is too large.
    Skips credential names and folders, symlinks, .git, node_modules and files not in `allowed`."""
    files, total = [], 0
    for d, dirs, names in os.walk(src):
        dirs[:] = [x for x in dirs if x not in SKIP_DIRS and x not in CRED_NAMES
                   and not os.path.islink(os.path.join(d, x))]
        for n in names:
            p = os.path.join(d, n)
            rel = os.path.relpath(p, src)
            if is_env(n) or os.path.islink(p) or not os.path.isfile(p) or (allowed is not None and rel not in allowed):
                continue
            files.append(rel)
            total += os.path.getsize(p)
            if len(files) > TREE_FILES or total > TREE_BYTES:
                return None
    return files


def copy_into(src, dest, allowed=None):
    """Copies a file or a small tree to a new place; the number of files, None when too large."""
    if os.path.isfile(src):
        if os.path.getsize(src) > FILE_MAX:
            return None
        os.makedirs(os.path.dirname(dest), exist_ok=True)
        shutil.copyfile(src, dest)
        return 1
    files = tree(src, allowed)
    if files is None:
        return None
    os.makedirs(dest, exist_ok=True)
    for rel in files:
        os.makedirs(os.path.dirname(os.path.join(dest, rel)), exist_ok=True)
        shutil.copyfile(os.path.join(src, rel), os.path.join(dest, rel))
    return len(files)


def untracked(top):
    """Untracked, not ignored files of the working tree (relative). Ignored files never go to Codex:
    that is where local secrets live (.envrc, .dev.vars, tool configs)."""
    r = subprocess.run(["git", "-C", top, "ls-files", "--others", "--exclude-standard", "-z"],
                       capture_output=True)
    return set(r.stdout.decode("utf-8", "surrogateescape").split("\0")) - {""} if r.returncode == 0 else set()


def localize_prompt(text, src, dest, top=None, checkout=None, files=None, inputs=(), home=None,
                    deny=(), roots=()):
    """Makes every file the prompt names readable inside Codex's sandbox (see the module doc)."""
    os.makedirs(dest, exist_ok=True)
    if os.path.isdir(src):
        for name in sorted(os.listdir(src)):
            if name.endswith(".md") and os.path.isfile(os.path.join(src, name)):
                shutil.copyfile(os.path.join(src, name), os.path.join(dest, name))
    text = ANALYZER_PATH.sub(lambda m: os.path.join(dest, m.group(1))
                             if os.path.isfile(os.path.join(src, m.group(1))) else m.group(0), text)
    if not (top and checkout and files):
        return text
    top, checkout = os.path.realpath(top), os.path.realpath(checkout)
    home = os.path.realpath(home or os.path.expanduser("~"))
    work = os.path.dirname(checkout)
    inputs = {os.path.realpath(o): c for o, c in inputs}
    secret = [os.path.join(home, d) for d in CRED_DIRS] + [os.path.realpath(d) for d in deny]
    roots = [os.path.realpath(r) for r in roots]
    added, missing, done, n = [], [], {}, 0
    free = None

    def unsafe(real):
        return (is_env(os.path.basename(real)) or any(under(real, s) for s in secret)
                or any(part in CRED_NAMES for part in real.split(os.sep))
                or real in (home, "/") or any(real == r for r in roots))

    def place(token):
        nonlocal n, free
        if token in done:
            return done[token]
        stem = token.rstrip(".,;!?)")
        stem = LINE_SUFFIX.sub("", stem).rstrip(".,:;!?")
        raw, tail = stem, token[len(stem):]
        trail = "/" if raw.endswith("/") else ""
        path = os.path.expanduser(raw) if raw.startswith("~/") else raw
        if not os.path.isabs(path):
            path = os.path.join(top, path)
        if not os.path.exists(path):
            return None
        real = os.path.realpath(path)
        if under(real, work) or under(real, checkout):
            return None
        if real in inputs:
            return inputs[real] + tail
        rel = os.path.relpath(real, top) if under(real, top) else None
        there = os.path.normpath(os.path.join(checkout, rel)) if rel else None
        if rel and os.path.exists(there):    # in the reviewed commit: its version, nothing copied
            return None if not os.path.isabs(raw) else there + trail + tail
        if unsafe(real):
            missing.append(f"{raw} (may not go to Codex)")
            return None
        if rel:
            if rel.split(os.sep)[0] in SKIP_DIRS:
                return None
            # Only into the clone itself: a symlinked parent in the reviewed commit must not lead out.
            if not under(os.path.realpath(os.path.dirname(there)), checkout):
                missing.append(f"{raw} (path leaves the checkout)")
                return None
            if free is None:
                free = untracked(top)
            inner = {f[len(rel) + 1:] for f in free if f.startswith(rel + "/")}
            if (os.path.isfile(real) and rel not in free) or (os.path.isdir(real) and not inner):
                missing.append(f"{raw} (ignored by git)")
                return None
            copied = copy_into(real, there, None if os.path.isfile(real) else inner)
            if copied is None:
                missing.append(f"{raw} (too large)")
                return None
            if copied:
                added.append(rel)
            return None if not os.path.isabs(raw) else there + trail + tail
        if not os.path.isabs(raw) and not raw.startswith("~/"):
            return None
        if not any(under(real, r) for r in roots):
            return None          # $HOME at large stays closed; system paths are readable or not needed
        n += 1
        there = os.path.join(files, str(n), os.path.basename(real.rstrip(os.sep)))
        if copy_into(real, there) is None:
            missing.append(f"{raw} (too large)")
            return None
        return there + trail + tail

    def swap(m):
        new = place(m.group(0))
        done[m.group(0)] = new
        return new if new is not None else m.group(0)
    text = ABS_PATH.sub(swap, text)
    for m in REL_PATH.finditer(text):
        if m.group(0) not in done:
            done[m.group(0)] = place(m.group(0))
    notes = ""
    if added:
        notes += ("\nNot committed at the reviewed commit, copied into the checkout from the working tree "
                  "(the prompt names them): " + ", ".join(sorted(set(added))) + "\n")
    if missing:
        notes += "\nNamed in the prompt but not available here: " + ", ".join(sorted(set(missing))) + "\n"
    return text + notes


def cell(text):
    return " ".join(str(text).split()).replace("|", "\\|")


def inside(path, checkout):
    """The finding's path relative to the checkout, or None if it points outside."""
    if os.path.isabs(path):
        if not checkout:
            return None
        real_root = os.path.realpath(checkout)
        for root in {os.path.normpath(checkout), real_root}:
            if path == root or path.startswith(root + os.sep):
                path = os.path.relpath(path, root)
                break
        else:
            return None
    path = os.path.normpath(path)
    return None if path == ".." or path.startswith(".." + os.sep) else path


def report(answer, role):
    findings = answer["findings"]
    crit = sum(f["severity"] == "critical" for f in findings)
    result = f"{crit} critical, {len(findings) - crit} notes" if findings else "no findings"
    mode = "fix" if role == "fix" else "phase"
    lines = [f"### {TITLES[role]} (Codex) — {mode}", "", "reviewer: codex", "",
             f"Checked: {cell(answer['checked'])} (files read: {answer['files_read']})", ""]
    if findings:
        lines += ["| # | Severity | Where | Finding | Evidence | Fix |", "|---|---|---|---|---|---|"]
        for i, f in enumerate(sorted(findings, key=lambda f: f["severity"] != "critical"), 1):
            evidence = f"`{cell(f['quote'])}` — {cell(f['failing_input'])}"
            lines.append(f"| {i} | {f['severity']} | {cell(f['file'])}:{f['line']} | {cell(f['finding'])} "
                         f"| {evidence} | {cell(f['fix'])} |")
        lines.append("")
    lines.append(f"Result: {result}")
    return "\n".join(lines) + "\n"


def last_error(log):
    """Codex's own last error line (`ERROR: …`), else its last line; '' without a log."""
    try:
        lines = [l.strip() for l in open(log, encoding="utf-8", errors="replace").read().splitlines() if l.strip()]
    except (OSError, TypeError):
        return ""
    errs = [l for l in lines if re.match(r"(?i)^error[: ]", l)]
    return cell((errs or lines[-1:] or [""])[-1])[:160]


def sentence(text, hit):
    """The sentence of `text` around the match: the concrete reason, not the summary's first words."""
    start = max(text.rfind(". ", 0, hit.start()), text.rfind("; ", 0, hit.start()))
    start = 0 if start < 0 else start + 2
    end = min([i for i in (text.find(". ", hit.end()), text.find("; ", hit.end())) if i >= 0] or [len(text)])
    return cell(text[start:end])[:200]


def check(args):
    schema = json.load(open(args.schema))
    why = last_error(getattr(args, "log", None))
    tail = f" (codex: {why})" if why else ""
    try:
        text = open(args.result, encoding="utf-8").read()
    except OSError:
        return "no answer file" + tail
    if not text.strip():
        return "empty answer" + tail
    try:
        answer = json.loads(text)
    except ValueError:
        hit = UNVERIFIED.search(text)
        return (f"answer is not JSON: {cell(text)[:80]}" + (f' (says it could not check: "{hit.group(0)}")' if hit else "")
                + tail)
    if isinstance(answer, dict):
        if str(answer.get("blocked_reason", "")).strip():
            return "codex could not check: " + cell(answer["blocked_reason"])[:200]
        hit = UNVERIFIED.search(answer["checked"]) if isinstance(answer.get("checked"), str) else None
        if hit:
            return f'codex could not check ("{hit.group(0)}"): ' + sentence(answer["checked"], hit)
        if answer.get("files_read") == 0:
            return "codex read no files"
    problems = errors(answer, schema)
    if problems:
        return "answer does not match schema: " + "; ".join(problems[:3])
    for f in answer["findings"]:
        rel = inside(f["file"], args.checkout)
        if rel is None:
            return "finding outside checkout: " + cell(f["file"])[:120]
        f["file"] = rel
    text = report(answer, args.role)
    with open(args.out, "w", encoding="utf-8") as fh:
        fh.write(text)
    return None


def main():
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = p.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("check")
    c.add_argument("--schema", required=True)
    c.add_argument("--result", required=True)
    c.add_argument("--role", required=True, choices=sorted(TITLES))
    c.add_argument("--out", required=True)
    c.add_argument("--checkout", help="the reviewed checkout; absolute finding paths must lie inside it")
    m = sub.add_parser("model-schema")
    m.add_argument("--schema", required=True)
    c.add_argument("--log", help="Codex's log: its last error line explains a missing or broken answer")
    lp = sub.add_parser("localize-prompt")
    lp.add_argument("--prompt", required=True)
    lp.add_argument("--analyzers", required=True)
    lp.add_argument("--to", required=True)
    lp.add_argument("--top", help="the working checkout the prompt's paths point into")
    lp.add_argument("--checkout", help="Codex's clean checkout")
    lp.add_argument("--files", help="where other named files are copied")
    lp.add_argument("--input", action="append", nargs=2, default=[], metavar=("ORIGINAL", "COPY"),
                    help="an --input file and its copy")
    lp.add_argument("--home")
    lp.add_argument("--deny", action="append", default=[], help="never copied from here")
    lp.add_argument("--root", action="append", default=[], help="copied from here besides $HOME")
    args = p.parse_args()
    if args.cmd == "localize-prompt":
        sys.stdout.write(localize_prompt(
            open(args.prompt, encoding="utf-8").read(), args.analyzers, args.to, top=args.top,
            checkout=args.checkout, files=args.files, inputs=args.input,
            home=args.home, deny=args.deny, roots=args.root))
        return 0
    if args.cmd == "model-schema":
        json.dump(strip_bounds(json.load(open(args.schema))), sys.stdout, indent=2)
        print()
        return 0
    reason = check(args)
    if reason:
        print(f"fallback: {reason}")
        return 3
    return 0


if __name__ == "__main__":
    sys.exit(main())
