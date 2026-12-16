#!/usr/bin/env python3
"""Checks the Quality Gate checklist in the phase file for stale or missing evidence. Read-only.

Every checked item must name its evidence and the state of the code it was checked on:

    - [x] Typecheck + lint + tests — 0 errors, 412 passed @3f9c2a1b7d04

`@<state>` is the git tree id of the working tree (tracked + untracked, .gitignore respected,
without the bookkeeping the gate itself writes: ROADMAP.md, .dev/phase-*.md, the marker
.dev/.gitkeep, docs/gates/** and the quality register docs/quality/**; anything else under .dev/ is code), printed
by `check-evidence.py id`.
STATE.md next to the marker (migrated) is code except its `Milestone End pending:` lines, so a phase
that changes its content goes through the gate like any file; without the marker (old format, the
checklist lives there) all of STATE.md is bookkeeping. "Migrated" here means the marker in this working
tree, the tree the id describes. So the migration itself changes the id once: ticked items of a
phase in progress go stale and are rerun (state-old-format.md, `migrate:`).
It stays the same when that exact content is committed. A clean merge of the base can also preserve
evidence if Git reproduces the current code from the tagged state and the merged base.

    check-evidence.py id                              # current state id
    check-evidence.py check [FILE]                    # before completing the phase
    check-evidence.py check [FILE] --before-commit    # before the gate commit (Gate commit may be open)
    check-evidence.py check [FILE] --repair           # the '(CI repair)' checklist instead of the phase's
    check-evidence.py mark ITEM EVIDENCE [FILE]       # tick ITEM: '- [x] ITEM — EVIDENCE @<id>'

FILE is the phase file `.dev/phase-<N>.md` (the normal case) or, during the transition, STATE.md.
Without FILE the first existing of these is read, relative to the folder of ROADMAP.md (the working
directory): (a) `.dev/phase-<N>.md` of the phase marked [!] or [~] with `@claim:<branch>@<date>` on the
current branch, (b) STATE.md. <N> is the phase id verbatim from ROADMAP (3, 6a, 4.1). In both forms the
checklist is the section `## Quality Gate — Phase <N>: <Name>`.

Without --repair only the phase's own '## Quality Gate' section is read, never a CI-repair one, so a
repair of an earlier phase cannot stand in for the running phase's evidence. Items of a checklist
from before v3 (/simplify, Change review, Bug hunt, CI status check) are reported, open or not:
gate.md rebuilds such a checklist on resume.

A check whose optional source or tool is missing is closed visibly instead (gate.md):

    - [x] Polish review — skipped: vibepolish not installed

Such an item is closed, needs no `@<state>`, and is printed as `skipped: <item> — <reason>` — it
is never reported as passed. Only the checks in SKIPPABLE may be skipped this way.

Test items (COUNTED) must say how many tests ran: at least one `<N> passed` with N > 0, one per
suite when there are several (`unit 412 passed, e2e 18 passed`), or `no tests configured`. "All
green" proves nothing when zero tests ran — a runner that finds no tests often exits 0.

A full run left to CI (gate.md, "Local or CI") names its job: `17 passed; full: CI test`, `full: CI build`; a test
item whose diff reaches no test may say `no related tests; full: CI <job>` instead of a count. Every `full: CI` of an
item must name a job (id or `name:`, `<caller> / <job>` of a local reusable workflow) of a .github/workflows file
that runs on a pull request or a push without a branch filter, and whose `if:` (or a job it needs) does not rule
out such a run — else CI checks nothing before the merge and the full run belongs on the machine (machine.py
heavy run). Empty or a placeholder (`pending`, `tbd`, `?`, … — never the name of a real job), no workflow at all,
or another spelling than `full: CI <job>` is refused; the message lists the jobs that do run on a pull request.
Rule from 2026-12-09 for `--as-of`: before it, gates named a SHA there (`full: CI 1a2b3c4`) and only a placeholder
in the form the merge helper collects is refused (it would wait for that name in vain). Whether CI ends green is
the merge's check (merge-when-green.py).

After a bundled fix the gate reviews only the fix diff ("Fix review"). So when a checked Fix review
carries the current @state, the review items in REVIEW_ITEMS (diff, spec, security, ...) may keep
an older @state; tests, build, E2E, similar-bugs scan, the Fix review itself and their Codex
items must stay current.
Without that, a full re-run of every analysis would be forced after every fix. When the Fix review
is listed but not current, those review items are reported in one `covered:` line: rerun the Fix
review on the new fix diff, not the analyses.

A quality register next to ROADMAP.md (docs/quality/register.jsonl, quality-register.py) must pass its
`check`; its problems are reported as `register: …`.

A slim gate (gate-slim.md, `defaults.gate: slim`) marks its section with `<!-- gate: slim … -->`. Its
untriggered specialists are absent, as any untriggered item. Each Fix review evidence starts with
`round <k>:`, without a limit (owner, 2026-12-13: fixing goes on until nothing is open; an older
`approved round <k>: …` is ignored). It also names every critical with its state, `criticals: <C1 fixed, C2 open: <reason> | none>`; a missing
`criticals:`, an `open` without its reason, or `none` while other items report a critical is refused and reported
the same way. A slim gate summary without a `Criticals:` line is reported, and so is a `Path:` line (required for a
large or security phase) that shows a task built inline for a reason other than docs-only, generated, revert or no-agent.

`Base run` (base-run.py, gate.md Step D): a phase whose diff against its phase file's `Phase base:` changes more
than *.md and the gate's bookkeeping needs the item; its evidence is base-run.py's first line, without `error:`.
Every test named there as green-on-base is reported — it cannot fail for this change — unless the evidence marks it
`guard <file::name>: <why>` (it pins behaviour the change must keep).

`mark` ticks one item of that section in place (no hand edit of the line): ITEM is the start of its
name (case-insensitive, must match one item), EVIDENCE the decisive output; it appends the current
id, except for `skipped: <reason>`. A ticked item is overwritten (rerun on a newer state).

Exit 0 = consistent. Exit 1 = problems, one per line. What it cannot know: whether the evidence
text is true, or whether the checklist lists every required check — that stays the gate's job.
"""
import argparse
import importlib.util
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path

ID_LEN = 12
# Files the gate itself writes while checking; they are bookkeeping, not the code under review.
BOOKKEEPING = ("ROADMAP.md",)
# STATE.md: whole file before the migration, else only these status lines (state.md).
STATE_FILE = "STATE.md"
STATUS_LINE = re.compile(r"^\s*Milestone End pending:")
# Phase files, the migration marker and gate records, likewise wherever the app lives.
BOOKKEEPING_GLOBS = (".dev/phase-*.md", ".dev/.gitkeep", "docs/gates/**", "docs/quality/**")
# Same syntax as scripts/state-check.py.
# Bullet `-` or `*`; the title may be bold or italic (`**Phase 3: Login**`, `*…*`, `__…__`, `_…_`);
# ids are only [0-9A-Za-z.].
PHASE = re.compile(r"^\s*[-*] \[(.)\]\s+(?:\*\*|__|\*|_)?(Phase\s+(\d[0-9A-Za-z.]*))(.*)$")
CLAIM = re.compile(r"@claim:(\S+)@(\d{4}-\d{2}-\d{2})\b")
# Happens after the local checks.
LATER_STEPS = ("gate commit",)
# Items v3 has no step for; their checklist is rebuilt (gate.md, "Gate Checklist").
PRE_V3 = ("/simplify", "change review", "bug hunt", "ci status check")
ITEM = re.compile(r"^\s*- \[( |x|X)\] (.*)$")
STATE_TAG = re.compile(r"@([0-9a-f]{7,64})\s*$")
SKIP = re.compile(r"^skipped:\s*(.*)$", re.I)
# Checks that depend on an optional source or tool; nothing else may be closed as skipped.
# Items whose evidence must name a test count > 0 (or "no tests configured").
COUNTED = ("typecheck + lint + tests", "e2e tests")
COUNT = re.compile(r"\b(\d+)\s+(?:tests?\s+)?passed\b", re.I)
NO_TESTS = re.compile(r"\bno tests configured\b", re.I)
# The full run is the PR's CI (gate.md, "Local or CI"): `full: CI <job>`; a test item whose diff reaches no test
# may say `no related tests` instead of a count, but only beside such a CI job.
CI_FULL = re.compile(r"\bfull: CI\s+([^;,@]+?)\s*(?=[;,@]|$)")
NO_RELATED = re.compile(r"\bno related tests\b", re.I)
# Design detector and Motion review left the gate in v4.18.0; checklists written before still list them.
LEGACY = ("design detector", "motion review")
SKIPPABLE = LEGACY + ("taste pre-flight", "ux review", "polish review",
             "tech-stack review", "second opinion")
# Analyses that may keep an older @state when a current "Fix review" covers the fix diff. Of the
# Codex items only the Step A ones: `codex fix`/`codex similar` rerun like Fix review/Similar-bugs.
# The slim gate's one reviewer (gate-slim.md), covered like the Step A analyses.
SLIM_REVIEW = ("code review",)
REVIEW_ITEMS = LEGACY + SLIM_REVIEW + ("diff review", "spec checker", "security review", "tech-stack review",
                "performance review", "accessibility review", "taste pre-flight", "ux review", "design check", "polish review",
                "second opinion: codex diff")
# Slim gate: marker comment in the checklist section.
SLIM = re.compile(r"<!--\s*gate:\s*slim\b", re.I)
ROUND = re.compile(r"^round\s+(\d+)\b", re.I)
CRITICALS = re.compile(r"\bcriticals:\s*(.*)$", re.I)
# "open" with no ": <reason>" after it (a reason needs at least one word).
OPEN_BARE = re.compile(r"\bopen\b(?!\s*:\s*\w)", re.I)


def state_id(root):
    return state_tree(root)[:ID_LEN]


def state_tree(root, revision=None):
    """Normalize the working tree or a Git tree on a throwaway index."""
    root = Path(root)
    with tempfile.TemporaryDirectory() as tmp:
        env = dict(os.environ, GIT_INDEX_FILE=os.path.join(tmp, "index"))
        run = lambda *a: run_raw(root, env, *a).strip()
        run("read-tree", revision or "HEAD")
        markers = None
        if revision is None:
            run("add", "-A")
        else:
            markers = set()
            for entry in filter(None, run("ls-files", "-s", "-z", "--", ":(glob)**/.dev/.gitkeep").split("\0")):
                mode_sha, path = entry.split("\t", 1)
                if mode_sha.startswith(("100644 ", "100755 ")):
                    markers.add(path)
                elif mode_sha.startswith("120000 "):
                    raise ValueError(f"cannot verify a historical symlink marker at {path}")
        rm = ("rm", "--cached", "-q", *(["-f"] if revision else []))
        # Bookkeeping counts wherever it lives: monorepos keep STATE.md/ROADMAP.md, .dev/ and
        # docs/gates/ next to the app (e.g. apps/web/), not at the root.
        for line in filter(None, run("ls-files", "-s", "-z", "--", f":(glob)**/{STATE_FILE}").split("\0")):
            mode_sha, path = line.split("\t", 1)
            mode, sha = mode_sha.split()[:2]
            marker = Path(path).parent / ".dev" / ".gitkeep"
            migrated = (root / marker).is_file() if markers is None else marker.as_posix() in markers
            kept = "" if not migrated else "".join(
                l for l in run_raw(root, env, "cat-file", "blob", sha).splitlines(keepends=True)
                if not STATUS_LINE.match(l))
            if kept.strip():
                blob = run_raw(root, env, "hash-object", "-w", "--stdin", stdin=kept).strip()
                run("update-index", "--cacheinfo", f"{mode},{blob},{path}")
            else:
                run(*rm, "--", f":(literal){path}")
        run(*rm, "--ignore-unmatch", "--",
            *(f":(glob)**/{name}" for name in BOOKKEEPING),
            *(f":(glob)**/{g}" for g in BOOKKEEPING_GLOBS))
        return run("write-tree")


def run_raw(root, env, *args, stdin=None):
    """git output unstripped (blob contents keep their whitespace)."""
    return subprocess.run(["git", "-C", str(root), *args], env=env, check=True, input=stdin,
                          capture_output=True, text=True).stdout


# Both scripts also run as single files. Keep this replay identical in check-evidence and merge-when-green.
def merge_projection(git, before, incoming, prior=None):
    base = [f"--merge-base={prior}"] if prior else []
    merge = git("merge-tree", "--write-tree", "--name-only", "-z", *base, before, incoming)
    if merge.returncode not in (0, 1) or not merge.stdout:
        return None
    tree, *fields = merge.stdout.split("\0")
    if merge.returncode == 0:
        return tree.strip(), set()
    if "" not in fields or not fields[0]:
        return None
    return tree.strip(), set(fields[:fields.index("")])


def replay_base(git, since, sha, merged_base):
    """Replay only the incoming base changes, including integrations on merged topic branches."""
    present = git("merge-base", "--is-ancestor", merged_base, since)
    if present.returncode == 0:
        return since, set()
    if present.returncode != 1:
        return None
    merges = git("rev-list", "--reverse", "--topo-order", "--merges", "--parents",
                 sha, f"^{since}", f"^{merged_base}")
    if merges.returncode:
        return None
    expected, prior, conflicts = since, None, set()
    for line in merges.stdout.splitlines():
        _, before, *incoming = line.split()
        for parent in incoming:
            on_base = git("merge-base", "--is-ancestor", parent, merged_base)
            if on_base.returncode == 1:
                continue
            if on_base.returncode:
                return None
            # A later base update can hide an earlier conflict in the final tree.
            actual = merge_projection(git, before, parent)
            if actual is None:
                return None
            conflicts.update(actual[1])
            if prior:
                older = git("merge-base", "--is-ancestor", parent, prior)
                if older.returncode == 0:
                    continue
                if older.returncode != 1 or git("merge-base", "--is-ancestor", prior, parent).returncode:
                    return None
            step = actual if before == expected else merge_projection(git, expected, parent, prior)
            if step is None:
                return None
            expected, extra = step
            conflicts.update(extra)
            prior = parent
    return (expected, conflicts) if prior == merged_base else None


def projected_tags(root, current, tags):
    """Map tags on recent pre-merge states to paths changed beyond the clean base merge."""
    git = lambda *a: subprocess.run(["git", "-C", str(root), *a], capture_output=True, text=True)
    bref = os.environ.get("DEV_EVIDENCE_BASE_REF", "refs/remotes/origin/main")
    base = git("merge-base", "--all", "HEAD", bref)
    if base.returncode or len(base.stdout.split()) != 1:
        return {}
    merged_base = base.stdout.strip()
    merges = git("rev-list", "--first-parent", "--merges", "--parents", f"{merged_base}..HEAD")
    if merges.returncode:
        return {}
    results = {}
    committed = None
    for line in merges.stdout.splitlines():
        parents = line.split()[1:]
        if len(parents) != 2:
            continue
        before, incoming = parents
        if (git("merge-base", "--is-ancestor", incoming, merged_base).returncode
                or git("merge-base", "--is-ancestor", incoming, before).returncode != 1):
            continue
        try:
            old = state_tree(root, before)
            matches = {tag for tag in tags - results.keys() if old.startswith(tag)}
            if not matches:
                continue
            projection = replay_base(git, before, "HEAD", merged_base)
            if projection is None:
                continue
            tree, conflicts = projection
            projected = state_tree(root, tree)
            diff = git("diff", "--name-only", "--no-renames", "--ignore-submodules=none", "-z", projected, current)
            if diff.returncode:
                continue
            paths = set(filter(None, diff.stdout.split("\0")))
            # A conflict in a register or roadmap is outside the state id too.
            book = re.compile(r"(?:.+/)?(?:ROADMAP\.md|\.dev/phase-[^/]+\.md|\.dev/\.gitkeep|docs/(?:gates|quality)/.+)")
            paths.update(f for f in conflicts if not book.fullmatch(f))
            if not paths:
                # Local edits can also undo an edited merge. Require the committed tree to match.
                committed = committed or state_tree(root, "HEAD")
                if committed != current:
                    local = git("diff", "--name-only", "--no-renames", "--ignore-submodules=none", "-z", committed, current)
                    if local.returncode or not local.stdout:
                        continue
                    paths.update(filter(None, local.stdout.split("\0")))
            results.update((tag, sorted(paths)) for tag in matches)
            if tags == results.keys():
                break
        except (subprocess.CalledProcessError, ValueError):
            continue
    return results


def default_file(base="."):
    """Phase file of the phase claimed on the current branch, else STATE.md (both next to ROADMAP.md)."""
    base = Path(base)
    roadmap = base / "ROADMAP.md"
    if roadmap.is_file():
        branch = subprocess.run(["git", "-C", str(base), "branch", "--show-current"],
                                capture_output=True, text=True).stdout.strip()
        for line in roadmap.read_text(encoding="utf-8").splitlines():
            m = PHASE.match(line)
            c = m and CLAIM.search(m.group(4))
            if m and m.group(1) in "!~" and c and branch and c.group(1) == branch:
                f = base / ".dev" / f"phase-{m.group(3)}.md"
                if f.is_file():
                    return f
    return base / "STATE.md"


def gate_items(text, repair=False):
    """Items of the last '## Quality Gate' section (a '(CI repair)' one only with repair), or None."""
    lines, inside, found = [], False, False
    for line in text.splitlines():
        if line.startswith("## "):
            inside = line.startswith("## Quality Gate") and ("(CI repair)" in line) == repair
            if inside:
                found, lines = True, []
            continue
        if inside:
            m = ITEM.match(line)
            if m:
                lines.append((m.group(1).lower() == "x", m.group(2).strip()))
    return lines if found else None


def is_slim(text, repair=False):
    """True if the last matching '## Quality Gate' section carries the slim marker."""
    inside, slim = False, False
    for line in text.splitlines():
        if line.startswith("## "):
            inside = line.startswith("## Quality Gate") and ("(CI repair)" in line) == repair
            if inside:
                slim = False
            continue
        if inside and SLIM.search(line):
            slim = True
    return slim


# Rules added after a gate was written must not fail it later (a merge helper checks old gate commits with today's
# checker). `check --as-of <YYYY-MM-DD>` (the evidence commit's date) skips every rule released after that date.
RULE_SINCE = {"round criticals": "2026-11-28", "slim summary criticals line": "2026-11-28", "path line": "2026-11-30",
              "path line all tiers": "2026-12-10", "base run": "2026-12-09", "ci job": "2026-12-09"}
AS_OF = None


def rule_applies(rule):
    return AS_OF is None or AS_OF >= RULE_SINCE[rule]


def round_problem(name, evidence, earlier=0):
    """Slim gate: a Fix review names its round and every critical the gate found so far
    (EARLIER = criticals the other items report); None if fine."""
    if not name.lower().startswith("fix review") or SKIP.match(evidence):
        return None
    if not ROUND.match(evidence):
        return f"slim gate: {name} must name its round (write '— round <k>: <result>')"
    if not rule_applies("round criticals"):
        return None
    c = CRITICALS.search(evidence)
    if not c or not c.group(1).strip():
        return (f"slim gate: {name} must name every critical with its state "
                "(write '; criticals: <C1 fixed, C2 open: <reason> | none>')")
    if earlier and re.match(r"none\b", c.group(1).strip(), re.I):
        return (f"slim gate: {name}: 'criticals: none', but the gate found {earlier} critical so far — name each "
                "(write '; criticals: <C1 fixed, C2 open: <reason>>')")
    if OPEN_BARE.search(c.group(1)):
        return f"slim gate: {name}: every open critical needs its reason (write 'C2 open: <reason>')"
    return None


CRIT_COUNT = re.compile(r"\b([1-9]\d*)\s+critical\b", re.I)


def earlier_criticals(bodies):
    """Criticals the non-Fix-review items of a checklist report (`3 critical`), summed."""
    n = 0
    for body in bodies:
        name, evidence = _split(body)
        if not name.lower().startswith("fix review"):
            n += sum(int(x) for x in CRIT_COUNT.findall(evidence))
    return n


def _split(body):
    """(name, evidence without the @state tag) of one checklist item."""
    name = body.split(" — ")[0].split(" @")[0].strip()
    evidence = body.split(" — ", 1)[1] if " — " in body else ""
    return name, STATE_TAG.sub("", evidence).strip()


def skipped(state_file, repair=False):
    """(name, reason) of every ticked item closed as 'skipped: <reason>' — closed, not passed."""
    out = []
    for done, body in gate_items(Path(state_file).read_text(encoding="utf-8"), repair) or []:
        name, evidence = _split(body)
        m = SKIP.match(evidence)
        if done and m and m.group(1).strip() and name.lower().startswith(SKIPPABLE):
            out.append((name, m.group(1).strip()))
    return out


INLINE_OK = re.compile(r"(docs-only|generated|revert)\b|no-agent\b.*\bno subagent tool\b", re.I)


def path_problems(text, name):
    """A phase (gate.md, Gate summary `Path:`) builds a planned task inline only for an allowed reason; a large or
    security phase must carry the line."""
    if not rule_applies("path line"):
        return []
    sensitive = re.search(r"^- Tier: large\b", text, re.M) or re.search(r"^- Gate: slim\b[^\n]*\btriggers:[^\n]*\bsecurity\b", text, re.M)
    m = re.search(r"^- Path: (.*)$", text, re.M)
    if not sensitive and (not m or not rule_applies("path line all tiers")):
        return []
    if not m:
        return [f"gate summary {name}: a large or security phase needs a 'Path:' line "
                "('<n> dispatched, <n> built inline (<reasons>) | no plan', gate.md)"]
    inline = re.search(r"(\d+)\s+built inline(?:\s*\(([^)]*)\))?", m.group(1))
    if not inline or int(inline.group(1)) == 0:
        return []
    reasons = [re.sub(r"^(task\s*\d+\s*:\s*)", "", r.strip(), flags=re.I) for r in (inline.group(2) or "").split(";") if r.strip()]
    bad = [r for r in reasons if not INLINE_OK.match(r)]
    if len(reasons) < int(inline.group(1)) or bad:
        return [f"gate summary {name}: built inline ({'; '.join(bad) or 'reason missing'}) — "
                "allowed only docs-only, generated, revert, or no-agent: no subagent tool; revert that task and dispatch it "
                "with its task review (execution-waves.md)"]
    return []


def summary_problems(state_file):
    """The gate summary (docs/gates/phase-<N>.md beside .dev/) counts every critical once (gate.md, Gate summary):
    `Found: <N> critical` equals the entries of `Criticals:`, and each `untested` criterion is a Spec checker one."""
    state_file = Path(state_file)
    m = re.fullmatch(r"phase-(.+)\.md", state_file.name)
    gate = state_file.parent.parent / "docs" / "gates" / state_file.name if m and state_file.parent.name == ".dev" else None
    if gate is None or not gate.is_file():
        return []
    path_issues = path_problems(gate.read_text(encoding="utf-8"), gate.name)
    lines = {k: v for k, v in re.findall(r"^- (Found|Criticals|Criteria): (.*)$", gate.read_text(encoding="utf-8"), re.M)}
    if "Criticals" not in lines:  # a summary from before v4.18.0; the slim gate always has one (v4.21.1)
        slim = rule_applies("slim summary criticals line") and re.search(r"^- Gate: slim\b", gate.read_text(encoding="utf-8"), re.M)
        return path_issues + ([f"gate summary {gate.name}: slim gate summary has no 'Criticals:' line — name each critical "
                "'<finder — file:line — fixed (round <k>) | open: <reason>>' or write 'none'"] if slim else [])
    crit = lines["Criticals"].strip()
    entries = [] if re.match(r"none\b", crit, re.I) else [e for e in re.split(r";\s+(?=[^;]*—)", crit) if e.strip()]
    found = re.match(r"\s*(\d+)\s+critical", lines.get("Found", ""))
    problems = list(path_issues)
    if found and int(found.group(1)) != len(entries):
        problems.append(f"gate summary {gate.name}: Found says {found.group(1)} critical, Criticals lists {len(entries)}")
    untested = len(re.findall(r"\buntested\b", lines.get("Criteria", "")))
    spec = sum(1 for e in entries if e.strip().lower().startswith(("spec checker", "code review")))  # slim: code review
    if untested > spec:
        problems.append(f"gate summary {gate.name}: {untested} criteria untested but {spec} Spec checker criticals — "
                        "an untested criterion is a critical (d), never a note")
    return problems


BASE_RUN = re.compile(r"^base-run: (\d+) new, (\d+) red \([^)]*\), (\d+) green-on-base(?: \[(.*?)\](?=$|;))?")


def base_run_problems(root, state_file, items, repair=False):
    """`Base run` (gate.md Step D): required when the phase changes more than *.md; a test green on the phase base
    blocks unless the evidence marks it `guard <file::name>: <why>`."""
    if repair or not rule_applies("base run"):
        return []
    entry = next(((done, _split(b)[1]) for done, b in items if _split(b)[0].lower().startswith("base run")), None)
    if entry is None:
        return ["missing: Base run — the phase changes code: run base-run.py --base <phase base> and tick 'Base run' "
                "with its first line (gate.md Step D)"] if changes_code(root, state_file) else []
    done, evidence = entry
    if not done or SKIP.match(evidence):
        return []
    m = BASE_RUN.match(evidence)
    if not m:
        return ["Base run: the evidence must be base-run.py's first line ('base-run: <N> new, <R> red (…), "
                "<G> green-on-base […]')"]
    if re.search(r"(^|;\s*)error:", evidence):
        return ["Base run: base-run.py reported an error — rerun it (--timeout, or --install for workspace packages); "
                "an error is never red"]
    names = [n.strip() for n in re.split(r", (?=[^,]*::)", m.group(4) or "") if n.strip()]
    if len(names) != int(m.group(3)):
        return [f"Base run: {m.group(3)} green-on-base but {len(names)} named — copy base-run.py's first line whole"]
    return [f"Base run: {n} passes on the phase base — it cannot fail for this change: strengthen it in a fix round "
            f"(gate.md Step B), or if it pins behaviour the change must keep, add '; guard {n}: <why>'"
            for n in names if not re.search(r"\bguard " + re.escape(n) + r":\s*\S", evidence)]


def changes_code(root, state_file):
    """True if the phase (its file's `Phase base:`) changes anything but *.md and the gate's bookkeeping."""
    try:
        text = Path(state_file).read_text(encoding="utf-8")
    except OSError:
        return False
    base = re.search(r"^Phase base:\s*([0-9a-f]{7,40})\b", text, re.M)
    if not base:
        return False
    head = re.search(r"^Phase head:\s*([0-9a-f]{7,40})\b", text, re.M)
    here = Path(state_file).resolve().parent.parent if Path(state_file).parent.name == ".dev" else Path(root)
    git = lambda *a: subprocess.run(["git", "-C", str(here), "-c", "core.quotepath=off", *a], capture_output=True, text=True)
    r = git("diff", "--name-only", "--relative", base.group(1), *([head.group(1)] if head else []), "--")
    if r.returncode:
        return False
    paths = r.stdout.splitlines() + ([] if head else git("ls-files", "--others", "--exclude-standard").stdout.splitlines())
    book = lambda p: (p.endswith(".md") or Path(p).name == ".gitkeep" or "/docs/gates/" in f"/{p}"
                      or "/docs/quality/" in f"/{p}")
    return any(not book(p) for p in paths if p)


def check(root, state_file, before_commit=False, repair=False):
    text = Path(state_file).read_text(encoding="utf-8")
    items = gate_items(text, repair)
    slim = is_slim(text, repair)
    if items is None:
        kind = "CI-repair checklist ('## Quality Gate … (CI repair)'" if repair else "gate checklist ('## Quality Gate …'"
        return [f"{state_file}: no {kind} section)"]
    tree = state_tree(root)
    current = tree[:ID_LEN]
    same_tag = lambda tag: current.startswith(tag[:ID_LEN])
    stale_tags = {t.group(1) for done, body in items
                  if done and (t := STATE_TAG.search(body)) and not same_tag(t.group(1))
                  and not SKIP.match(_split(body)[1])}
    projections = projected_tags(root, tree, stale_tags) if stale_tags else {}
    valid_tag = lambda tag: same_tag(tag) or projections.get(tag) == []
    problems = []
    fix_current = False
    fix_listed = any(_split(b)[0].lower().startswith("fix review") for _, b in items)
    earlier = earlier_criticals(b for _, b in items)
    covered = []
    for done, body in items:
        name, evidence = _split(body)
        t = STATE_TAG.search(body)
        if (done and name.lower().startswith("fix review") and evidence and t
                and valid_tag(t.group(1))):
            fix_current = True
    for done, body in items:
        name, evidence = _split(body)
        if name.lower().startswith(PRE_V3):
            problems.append(f"pre-v3 item: {name} — write the checklist anew per gate.md, \"Gate Checklist\", "
                            "and rerun its checked items")
            continue
        if not done:
            if before_commit and name.lower().startswith(LATER_STEPS):
                continue
            problems.append(f"open: {name}")
            continue
        tag = STATE_TAG.search(body)
        skip = SKIP.match(evidence)
        if skip:
            if not name.lower().startswith(SKIPPABLE):
                problems.append(f"not skippable: {name} (only checks with an optional source may be 'skipped:')")
            elif not skip.group(1).strip():
                problems.append(f"no reason: {name} (write '— skipped: <reason>')")
            continue
        if slim and evidence and round_problem(name, evidence, earlier):
            problems.append(round_problem(name, evidence, earlier))
        if not evidence:
            problems.append(f"no evidence: {name} (write '— <decisive output>' after the item)")
        elif name.lower().startswith(COUNTED) and not NO_TESTS.search(evidence):
            counts = [int(n) for n in COUNT.findall(evidence)]
            related_none = (rule_applies("ci job") and NO_RELATED.search(evidence) and CI_FULL.search(evidence)
                            and not counts)
            if not related_none and (not counts or min(counts) == 0):
                problems.append(f"no test count: {name} (write '<N> passed' per suite, N > 0, "
                                "or 'no tests configured')")
        if evidence:  # dated inside: before the "ci job" rule only a placeholder the merge would wait for in vain
            problems += ci_problems(root, name, evidence, text)
        if not tag:
            problems.append(f"no @state: {name} (append '@{current}' when checked on this state)")
        elif not valid_tag(tag.group(1)):
            if name.lower().startswith(REVIEW_ITEMS):
                if fix_current:
                    continue
                if fix_listed:
                    covered.append(name)
                    continue
            paths = projections.get(tag.group(1))
            advice = "rerun it"
            if paths:
                advice = (f"changes beyond the base merge: {', '.join(paths)}. Rerun only the affected gate items. "
                          "For a finished phase, run /dev check on those changes (see dev-check.md).")
            problems.append(f"stale: {name} was checked on @{tag.group(1)}, the code is now @{current} — {advice}")
    if covered:
        problems.append(f"covered: {', '.join(covered)} — stale, but a current Fix review keeps them valid: "
                        f"rerun only the Fix review on the fix diff to @{current}, not these analyses")
    return (problems + base_run_problems(root, state_file, items, repair) + summary_problems(state_file)
            + register_problems(state_file))


def _block(lines, key):
    """Lines of the top-level YAML mapping `key:` (inline value, following indented lines), or None."""
    for n, line in enumerate(lines):
        m = re.match(rf"^[\"']?{key}[\"']?\s*:(.*)$", line)
        if m:
            body = []
            for rest in lines[n + 1:]:
                if rest.strip() and not rest.startswith((" ", "\t", "#")):
                    break
                body.append(rest)
            return m.group(1).split("#")[0].strip(), body
    return None


def _children(body):
    """(key, inline value, sub-lines) of the first indentation level of a block."""
    rows = [l for l in body if l.strip() and not l.strip().startswith("#")]
    if not rows:
        return []
    ind = len(rows[0]) - len(rows[0].lstrip())
    out = []
    for l in rows:
        d = len(l) - len(l.lstrip())
        m = re.match(r"^[\"']?([^:\"']+)[\"']?\s*:(.*)$", l.strip())
        if d == ind and m:
            out.append([m.group(1).strip(), m.group(2).split("#")[0].strip(), []])
        elif d > ind and out:
            out[-1][2].append(l)
    return out


PR_TYPES_OK = ("opened", "synchronize", "reopened")


def _pr_event_ok(value, sub):
    """`pull_request` whose `types:` (if any) include a new head (not only `closed`, a post-merge deploy)."""
    types = re.search(r"\btypes\s*:\s*(.*)", " ".join([value, *sub]))
    if not types:
        return True
    listed = re.findall(r"[a-z_]+", types.group(1) + " " + " ".join(l.strip().lstrip("-") for l in sub))
    return any(t in PR_TYPES_OK for t in listed)


def _branches(filters):
    """Entries of the `branches:` filter (inline list or its own `- ` rows), or None without one."""
    lines = filters.splitlines()
    for n, line in enumerate(lines):
        m = re.match(r"^\s*(?:\{\s*)?branches\s*:(.*)$", line) or re.search(r"[{,]\s*branches\s*:\s*(\[[^\]]*\])", line)
        if not m:
            continue
        inline = m.group(1).strip()
        if inline:
            return [x.strip().strip("\"'") for x in inline.strip("[]{}").split(",") if x.strip()]
        ind = len(line) - len(line.lstrip())
        out = []
        for rest in lines[n + 1:]:
            if rest.strip().startswith("- ") and len(rest) - len(rest.lstrip()) >= ind:
                out.append(rest.strip()[2:].strip().strip("\"'"))
            elif rest.strip():
                break
        return out
    return None


def _push_ok(filters):
    """A push trigger that runs on any branch: no `branches:`/`tags:` filter, `branches-ignore:`, or `'**'`/`'*'`."""
    if re.search(r"\bbranches-ignore\s*:", filters):
        return True
    branches = _branches(filters)
    if branches is not None:
        return any(b in ("**", "*") for b in branches)
    return not re.search(r"(?<![-\w])tags\s*:", filters)


def branch_events(text):
    """Which of `pull_request`/`push` run the workflow on a PR's branch (a pull request; a push to any branch), not only
    after the merge. Unknown forms: none."""
    lines = text.splitlines()
    on = _block(lines, "on") or _block(lines, "true")
    if on is None:
        return set()
    inline, body = on
    if inline.startswith("{"):  # flow mapping: only the plain forms
        out = {"pull_request"} if re.search(r"\bpull_request\b(?!_)", inline) and "types" not in inline else set()
        push = re.search(r"\bpush\b\s*:?\s*(\{[^{}]*\})?", inline)
        return out | ({"push"} if push and _push_ok((push.group(1) or "").replace(",", "\n")) else set())
    if inline:
        return set(re.findall(r"[a-z_]+", inline)) & {"pull_request", "push"}
    children = _children(body)
    if not children:  # list form: `- push` rows
        return {l.strip()[1:].strip() for l in body if l.strip().startswith("- ")} & {"pull_request", "push"}
    out = set()
    for key, value, sub in children:
        if key == "pull_request" and _pr_event_ok(value, sub):
            out.add("pull_request")
        if key == "push" and _push_ok(value + "\n" + "\n".join(sub)):
            out.add("push")
    return out


def checks_branches(text):
    """The workflow runs on a pull request or on a push to any branch (not only after the merge). Unknown forms: no."""
    return bool(branch_events(text))


# A job `if:` term that is false on every run a PR's branch starts (ref refs/pull/<n>/merge, or the branch's own ref).
_ON_MAIN_ONLY = re.compile(r"""github\.ref\s*==\s*['"]refs/(?:heads|tags)/|github\.ref_name\s*==\s*['"]|"""
                           r"""startsWith\(\s*github\.ref\s*,\s*['"]refs/tags/|github\.ref_type\s*==\s*['"]tag['"]""")
_EVENT_IS = re.compile(r"""github\.event_name\s*(==|!=)\s*['"]([a-z_]+)['"]""")
_STATUS_FN = re.compile(r"\b(always|failure|cancelled)\s*\(")
# `'literal' == github.x` -> `github.x == 'literal'`
_REVERSED = re.compile(r"""('[^']*'|"[^"]*")\s*(==|!=)\s*(github\.[\w.]+)""")


def _if_text(value, sub):
    """The condition of an `if:` (value, sub-lines from _children): YAML quotes undone, a block scalar or a plain
    scalar (plain or quoted) continued on the next lines joined, `${{ … }}` unwrapped."""
    block = re.fullmatch(r"[>|][-+]?\d*", value.strip())
    cond = " ".join(l.strip() for l in ([] if block else [value]) + list(sub) if l.strip())
    if len(cond) > 1 and cond[0] == cond[-1] == "'":
        cond = cond[1:-1].replace("''", "'")
    elif len(cond) > 1 and cond[0] == cond[-1] == '"':
        cond = cond[1:-1].replace('\\"', '"')
    return re.sub(r"^\$\{\{(.*)\}\}$", r"\1", cond.strip(), flags=re.S).strip()


def _never_on_pr(cond, events):
    """True if a job `if:` (_if_text) cannot hold on a run of EVENTS (a workflow's branch_events): one of its `&&`
    terms excludes them all. A condition with `||`, a negation `!` or a status function outside a string literal is
    never judged (it may run)."""
    bare = re.sub(r"'(?:[^']|'')*'|\"[^\"]*\"", "''", cond)  # string literals blanked: their `!` or `||` is text
    if not cond or "||" in bare or re.search(r"!(?!=)", bare) or _STATUS_FN.search(bare):
        return False
    for term in _REVERSED.sub(r"\3 \2 \1", cond).split("&&"):
        if _ON_MAIN_ONLY.search(term):
            return True
        m = _EVENT_IS.search(term)
        if m and ((m.group(1) == "==" and m.group(2) not in events)
                  or (m.group(1) == "!=" and events <= {m.group(2)})):
            return True
    return False


def _needs(value, sub):
    """Job ids of a `needs:` value: `x`, `[x, y]` or `- x` rows."""
    if value:
        return [x.strip().strip("\"'") for x in value.strip("[]").split(",") if x.strip()]
    return [l.strip()[2:].strip().strip("\"'") for l in sub if l.strip().startswith("- ")]


REUSE_DEPTH = 10  # GitHub's own limit on nested reusable workflows (a caller and 9 levels below)


def ci_jobs(text, root=None, events=frozenset({"pull_request", "push"}), depth=0, seen=frozenset()):
    """The check-run names of a workflow's jobs that can run on EVENTS: its `name:` (also without a matrix or `(…)`
    suffix), else its id. A job whose `if:` excludes them, or that needs such a job without a status function in its
    own `if:`, is left out. A job calling a reusable workflow `./.github/workflows/<f>` (ROOT given) also adds
    `<caller> / <callee job>`, the name its runs report, nested up to REUSE_DEPTH levels; a workflow already being
    expanded (SEEN) is not expanded again. EVENTS None: every job, no `if:` judged."""
    jobs = _block(text.splitlines(), "jobs")
    rows = {key: {k: (v, s) for k, v, s in _children(sub)} for key, _value, sub in _children(jobs[1] if jobs else [])}
    never = set()
    for _ in rows:  # until stable: a chain of needs
        for key, keys in rows.items():
            cond = _if_text(*keys.get("if", ("", [])))
            if events is not None and key not in never and (_never_on_pr(cond, set(events)) or (
                    not _STATUS_FN.search(cond) and set(_needs(*keys.get("needs", ("", [])))) & never)):
                never.add(key)
    out = set()
    for key, keys in rows.items():
        if key in never:
            continue
        name = keys.get("name", ("", []))[0].strip("\"'")
        if not name:
            callers = {key}
        elif re.search(r"\$\{\{", re.sub(r"\s*\(.*\)\s*$", "", name)):
            continue  # `Test ${{ matrix.os }}`: its runs are `Test ubuntu-latest`, no fixed name to wait for
        else:
            callers = {name}
            out.add(re.sub(r"\s*\(.*\)\s*$", "", name).strip())
        out |= callers
        uses = keys.get("uses", ("", []))[0].strip("\"'")
        callee = Path(root) / uses[2:] if root and uses.startswith("./.github/workflows/") else None
        if callee and depth < REUSE_DEPTH - 1 and callee.resolve() not in seen and callee.is_file():
            inner = ci_jobs(callee.read_text(encoding="utf-8", errors="replace"), root, events, depth + 1,
                            seen | {callee.resolve()})
            out |= {f"{c} / {j}" for c in callers for j in inner}
    return {j for j in out if j}


# `full: CI` in any spelling, with whatever follows up to `;`, `,`, `@` or the end, as the merge helper stops it; the
# merge helper reads only `full: CI <job>` exactly so. An unknown name that starts with a character no job name
# starts with, or with a word that only says the run is still to come, is a placeholder.
CI_FULL_ANY = re.compile(r"\bfull\s*:\s*CI\b:?[ \t]*([^;,@]*?)\s*(?=[;,@]|$)", re.I)
PLACEHOLDER = re.compile(r"(?:[^\w]|(?:pending|tbd|tba|tbc|todo|to do|wip|later|unknown|none|n/?a|xx+)(?=$|[\s(.:!?]))",
                         re.I)
LOCAL_RUN = ("a suite the PR's CI does not run (e.g. E2E only after the merge) runs locally under machine.py heavy run "
             "<repo> --holder <branch> --wait-min 60 -- <command>, and its evidence is that run's count, never "
             "'full: CI' (gate.md, \"Local or CI\")")


def ci_problems(root, name, evidence, text=""):
    """`full: CI <job>` (gate.md, "Local or CI"): each must name a job that runs on the PR in a workflow of the repo.
    Before the "ci job" rule (--as-of) only a placeholder in the form the merge helper collects is refused: it would
    wait for that name in vain."""
    problems = []
    for m in CI_FULL_ANY.finditer(evidence):
        problems += _ci_problem(root, name, m.group(0).strip(), m.group(1).strip(), text) or []
    return problems


def _ci_problem(root, name, written, job, text):
    strict = rule_applies("ci job")
    exact = bool(re.fullmatch(r"full: CI\s+" + re.escape(job), written)) and bool(job)
    sha = bool(re.fullmatch(r"[0-9a-f]{7,40}", job))
    if not strict and (not exact or sha or not PLACEHOLDER.match(job)):
        return None  # an older gate: a SHA, a spelling the merge helper ignores, or a name it waits for
    if sha:
        return [f"{name}: 'full: CI {job}' names a SHA — name the CI job that runs it (gate.md, \"Local or CI\")"]
    ci = re.search(r"^## CI\s*$(.*?)(?=^## |\Z)", text, re.M | re.S)
    if strict and ci and re.search(r"no CI this run", ci.group(1), re.I):
        return [f"{name}: '{written}' but the phase's ## CI says 'no CI this run' — run it locally under machine.py "
                "heavy run <repo> --holder <branch> --wait-min 60 -- <command> (gate.md, \"Local or CI\")"]
    files = sorted(p for p in (Path(root) / ".github" / "workflows").glob("*")
                   if p.suffix.lower() in (".yml", ".yaml") and p.is_file())
    texts = [p.read_text(encoding="utf-8", errors="replace") for p in files]
    if not texts:
        return [f"{name}: '{written}' but the repo has no workflow under .github/workflows/, so no CI runs it — run the "
                "full run locally under machine.py heavy run <repo> --holder <branch> --wait-min 60 -- <command> and "
                "name its count (gate.md, \"Local or CI\")"]
    branch = [(t, branch_events(t)) for t in texts]
    branch = [(t, ev) for t, ev in branch if ev]
    every = {j.casefold() for t in texts for j in ci_jobs(t, root, None)}  # whatever they run on
    if not strict and job.casefold() in every:
        return None  # an older gate: a real job's name
    if not branch:
        return [f"{name}: '{written}' but no workflow runs on a pull request or a branch push, so CI checks "
                "nothing before the merge — run it locally under machine.py heavy run <repo> --holder <branch> "
                "--wait-min 60 -- <command> (gate.md, \"Local or CI\")"]
    jobs = set().union(*(ci_jobs(t, root, ev) for t, ev in branch))
    listed = ", ".join(sorted(jobs, key=str.casefold)) or "none"
    if job.casefold() in {j.casefold() for j in jobs}:
        if not exact:
            return [f"{name}: '{written}' — write it as 'full: CI {job}': the merge helper waits only for that form"]
        return None
    if not job or (PLACEHOLDER.match(job) and job.casefold() not in every):
        return [f"{name}: '{written}' is a placeholder, not a CI job — jobs that run on a pull request here: {listed}. "
                f"Name one only if it runs this suite; {LOCAL_RUN}"]
    return [f"{name}: 'full: CI {job}' is no job that runs on a pull request — jobs that do: {listed}. Name one as "
            f"its check run is named, and only if it runs this suite; {LOCAL_RUN}"]


def register_problems(state_file):
    """The quality register next to ROADMAP.md (quality-register.py), if the project has one, must be valid."""
    state_file = Path(state_file)
    base = state_file.parent.parent if state_file.parent.name == ".dev" else state_file.parent
    if not (base / "docs" / "quality" / "register.jsonl").is_file():
        return []
    spec = importlib.util.spec_from_file_location("quality_register", Path(__file__).with_name("quality-register.py"))
    qr = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(qr)
    entries, broken = qr.load(base)
    return [f"register: {p} (quality-register.py check)" for p in broken + qr.problems_of(entries)]


def mark(root, state_file, item, evidence, repair=False):
    """Tick the one gate item whose name starts with ITEM; returns the new line. Raises ValueError."""
    path = Path(state_file)
    lines = path.read_text(encoding="utf-8").split("\n")
    inside, hits = False, []
    for n, line in enumerate(lines):
        if line.startswith("## "):
            inside = line.startswith("## Quality Gate") and ("(CI repair)" in line) == repair
            continue
        m = inside and ITEM.match(line)
        if m and _split(m.group(2))[0].lower().startswith(item.strip().lower()):
            hits.append((n, _split(m.group(2))[0]))
    if len(hits) != 1:
        names = ", ".join(h[1] for h in hits) or "none"
        raise ValueError(f"'{item}' matches {len(hits)} gate items ({names}) in {path} — name exactly one")
    n, name = hits[0]
    evidence = evidence.strip()
    if not evidence:
        raise ValueError("no evidence: give the decisive output")
    if is_slim("\n".join(lines), repair):
        earlier = earlier_criticals(b for _, b in (gate_items("\n".join(lines), repair) or []))
        if round_problem(name, evidence, earlier):
            raise ValueError(round_problem(name, evidence, earlier))
    tag = "" if SKIP.match(evidence) else f" @{state_id(root)}"
    indent = lines[n][:len(lines[n]) - len(lines[n].lstrip())]
    lines[n] = f"{indent}- [x] {name} — {evidence}{tag}"
    path.write_text("\n".join(lines), encoding="utf-8")
    return lines[n].strip()


def main():
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0], formatter_class=argparse.RawDescriptionHelpFormatter,
                                epilog="examples:\n"
                                "  check-evidence.py id\n"
                                "  check-evidence.py mark 'Typecheck + lint + tests' '0 errors, 412 passed'\n"
                                "  check-evidence.py mark 'Polish review' 'skipped: vibepolish not installed'\n"
                                "  check-evidence.py mark 'Fix review' 'round 1: 0 new; criticals: C1 fixed'   # slim gate\n"
                                "  check-evidence.py mark 'Gate commit' \"$(git rev-parse --short HEAD)\"\n"
                                "  check-evidence.py check --before-commit")
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("id")
    mk = sub.add_parser("mark", help="tick one gate item with its evidence and the current id")
    mk.add_argument("item", help="start of the item's name, e.g. 'Diff review'")
    mk.add_argument("evidence", help="decisive output, or 'skipped: <reason>'")
    mk.add_argument("state", nargs="?", default=None, help="phase file; default as for check")
    mk.add_argument("--repair", action="store_true")
    c = sub.add_parser("check")
    c.add_argument("state", nargs="?", default=None,
                   help="phase file (.dev/phase-<N>.md) or, in transition, STATE.md; default: see above")
    c.add_argument("--before-commit", action="store_true")
    c.add_argument("--repair", action="store_true")
    c.add_argument("--as-of", metavar="YYYY-MM-DD", help="check with the rules in force on that date (the evidence "
                   "commit's date); rules released later are skipped")
    a = p.parse_args()
    global AS_OF
    if getattr(a, "as_of", None):
        if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", a.as_of):
            print("--as-of needs YYYY-MM-DD", file=sys.stderr)
            return 2
        AS_OF = a.as_of
    root = subprocess.run(["git", "rev-parse", "--show-toplevel"], capture_output=True, text=True).stdout.strip()
    if not root:
        print("not inside a git repository", file=sys.stderr)
        return 1
    if a.cmd == "id":
        print(state_id(root))
        return 0
    if a.state is None:
        a.state = str(default_file("."))
    if a.cmd == "mark":
        try:
            print(mark(root, a.state, a.item, a.evidence, a.repair))
        except (ValueError, OSError) as e:
            print(e, file=sys.stderr)
            return 1
        return 0
    problems = check(root, a.state, a.before_commit, a.repair)
    for line in problems:
        print(line)
    skips = skipped(a.state, a.repair) if Path(a.state).is_file() else []
    for name, reason in skips:
        print(f"skipped: {name} — {reason}")
    if not problems:
        note = f" ({len(skips)} skipped, not passed — list them in the gate summary)" if skips else ""
        print(f"gate evidence consistent @{state_id(root)}{note}")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
