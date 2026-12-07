#!/usr/bin/env python3
"""What the Codex second opinion finds, per role, from the gate records in git history (read only).

  codex-value.py --repo DIR [--repo DIR ...] [--since YYYY-MM-DD] [--json] [--min-runs 50] [--max-rate 0.02]

Reads `git log --all -p` of `.dev/phase-*.md` and `docs/gates/phase-*.md` (any depth: monorepos);
never writes. Per phase it keeps the newest checked `Second opinion: codex <role>` item and the
newest gate summary `Criticals:` line, then counts per role (diff, fix, similar, security):

- items, runs (rounds named in the item: `round 2`, `r3`, `Runde 1+2`, `fix8`; at least one when
  Codex ran), builder (no item: Codex built the phase), failed (skipped, exit 3, fallback, quota,
  timeout, substitute), clean (no findings / 0 critical);
- raw (criticals Codex reported), notes (notes Codex reported), noted (items whose Codex-only
  criticals were judged notes, FP or refuted), fixed (items that report a Codex critical fixed);
- real: Codex entries of the gate summary's `Criticals:` line — by the gate rule a critical only
  Codex raised stays critical only if it breaks a criterion or hard rule, crashes or loses data, so
  each is a real defect only Codex found. Attributed to fix when the entry names a fix, round or
  attempt ≥ 2, to similar/security when it names them, else to diff.

The text is free-form (any language), so the counts are heuristics: check a sample by hand before
acting on them. Decision (role fix): with at least --min-runs runs and real/runs below --max-rate
(1 in 50), `reduce` (Codex fix review only from round 2 or for critical fixes); otherwise `keep`,
or `too little data`. Exit 0; 2 for a directory that is not a git repository.
"""
import argparse
import json
import re
import subprocess
import sys
from datetime import datetime, timezone

ROLES = ("diff", "fix", "similar", "security")
ITEM = re.compile(r"^\+\s*-\s*\[x\]\s*Second opinion:\s*codex\s+(diff|fix|similar|security)\b\s*[—–:-]*\s*(.*)$", re.I)
CRIT = re.compile(r"^\+\s*-\s*Criticals:\s*(.*)$")
PHASE = re.compile(r"^(.*?)(?:\.dev|docs/gates)/phase-([^/]+)\.md$")
FAILED = re.compile(r"skipped|exit 3|fallback|\bquota\b|usage limit|timeout|timed out|substitut|not run\b|could not run", re.I)
BUILDER = re.compile(r"builder:? codex|codex built|built (?:the phase )?by codex|claude reviews? codex", re.I)
CLEAN = re.compile(r"no findings|\b0 critical|keine (?:befunde|kritischen)|0 findings", re.I)
NOTED = re.compile(r"(?:→|->|=>|as|als|judged|rated|counted|per codex rule)\s*(?:a\s+)?(?:notes?|notiz|hinweis|minor)"
                   r"|\bFP\b|refuted|widerlegt|not a criterion|kein kriterien|moved to minor|→ register"
                   r"|\bruled\b|by (?:the )?(?:gate |codex )?rule|nach codex-regel|not a finding|alle hinweise", re.I)
# In a Criticals entry: a note, a ruling or a finding shared with a Claude analyzer is no Codex-only defect.
SHARED = re.compile(r"^codex\s*(?:\+|&|and|und|/)\s*\w|\bnotes?\b|\bnotiz|\bminor\b|\bruled\b|\bruling\b", re.I)
FIXED = re.compile(r"\bfixed\b|behoben|übernommen|resolved|korrigiert|\bfix(?:ed)? in\b", re.I)
NUMNOTE = re.compile(r"(\d+)\s*(?:notes?|hinweise?|notizen?)\b", re.I)
NUMCRIT = re.compile(r"(\d+)\s*(?:critical|kritisch)", re.I)
ROUND = re.compile(r"\b(?:rounds?|runden?|r|fix|attempts?)\s?(\d{1,2})(?:\s?(?:[-–+]|and|und|,)\s?(?:r|round\s)?(\d{1,2}))?\b", re.I)


def log(repo, since):
    cmd = ["git", "-C", repo, "log", "--all", "-p", "--no-color", "--no-renames", "--no-ext-diff",
           "--format=%x01%H %ct"]
    if since:
        cmd.append(f"--since={since}")
    cmd += ["--", ":(glob)**/.dev/phase-*.md", ":(glob)**/docs/gates/phase-*.md"]
    p = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
    for raw in p.stdout:
        yield raw.decode("utf-8", "replace").rstrip("\n")
    p.wait()


def collect(repo, since=None):
    """Newest item per (phase, role) and newest Criticals line per phase."""
    items, crits = {}, {}
    ct, path = 0, None
    for line in log(repo, since):
        if line.startswith("\x01"):
            ct = int(line[1:].split()[1])
            continue
        if line.startswith("+++ "):
            path = line[6:] if line.startswith("+++ b/") else None
            continue
        if not path or not line.startswith("+"):
            continue
        m = PHASE.match(path)
        if not m:
            continue
        key = (m.group(1), m.group(2))
        im = ITEM.match(line)
        if im:
            k = (key, im.group(1).lower())
            if k not in items or ct > items[k][0]:
                items[k] = (ct, im.group(2))
            continue
        cm = CRIT.match(line)
        if cm and "docs/gates/" in path and (key not in crits or ct > crits[key][0]):
            crits[key] = (ct, cm.group(1))
    return {k: v[1] for k, v in items.items()}, {k: v[1] for k, v in crits.items()}


def rounds(text):
    nums = set()
    for a, b in ROUND.findall(text):
        a = int(a)
        if b:
            nums.update(range(min(a, int(b)), max(a, int(b)) + 1))
        else:
            nums.add(a)
    return {n for n in nums if 0 < n < 30}


def classify(text):
    """One item's evidence → counts."""
    c = dict(items=1, runs=0, builder=0, failed=0, clean=0, raw=0, notes=0, noted=0, fixed=0)
    if BUILDER.search(text) and not NUMCRIT.search(text):
        c["builder"] = 1
        return c
    failed = bool(FAILED.search(text))
    ran = bool(NUMCRIT.search(text) or CLEAN.search(text) or re.search(r"\bnotes?\b|\bResult\b", text, re.I))
    c["failed"] = int(failed)
    if re.search(r"substitut", text, re.I) and not re.search(r"\bcodex\b[^;]*\b(?:exit 0|result)", text, re.I):
        ran = False          # the result is the Claude substitute's, not Codex's
    if ran or not failed:
        c["runs"] = max(1, len(rounds(text)))
    c["raw"] = sum(int(n) for n in NUMCRIT.findall(text))
    c["notes"] = sum(int(n) for n in NUMNOTE.findall(text)) if c["runs"] else 0
    c["clean"] = int(c["runs"] > 0 and c["raw"] == 0)
    c["noted"] = int(c["raw"] > 0 and bool(NOTED.search(text)))
    c["fixed"] = int(c["raw"] > 0 and bool(FIXED.search(text)))
    return c


def codex_criticals(line):
    """Codex entries of a `Criticals:` line → list of (role, text)."""
    out = []
    for entry in re.split(r";\s*", line):
        e = entry.strip()
        if not re.match(r"(?:second opinion:?\s*)?codex\b", e, re.I):
            continue
        if NOTED.search(e) or SHARED.search(e) or re.match(r"(?:codex\b[^—–-]*[—–-]\s*)?none\b", e, re.I):
            continue
        head = e.split("—")[0] if "—" in e else e[:40]
        if re.search(r"similar", head, re.I):
            role = "similar"
        elif re.search(r"security", head, re.I):
            role = "security"
        elif re.search(r"\bfix\b", head, re.I) or any(n >= 2 for n in rounds(e)):
            role = "fix"
        else:
            role = "diff"
        out.append((role, e))
    return out


def tally(repos, since=None):
    total = {r: dict(items=0, runs=0, builder=0, failed=0, clean=0, raw=0, notes=0, noted=0, fixed=0, real=0)
             for r in ROLES}
    per_repo, examples = {}, {r: [] for r in ROLES}
    for repo in repos:
        items, crits = collect(repo, since)
        mine = {r: dict.fromkeys(total[r], 0) for r in ROLES}
        for (key, role), text in items.items():
            for k, v in classify(text).items():
                mine[role][k] += v
        for key, line in crits.items():
            for role, text in codex_criticals(line):
                mine[role]["real"] += 1
                examples[role].append(text[:160])
        for r in ROLES:
            for k, v in mine[r].items():
                total[r][k] += v
        per_repo[repo] = mine
    return total, per_repo, examples


def decide(fix, min_runs, max_rate):
    if fix["runs"] < min_runs:
        return "too little data", f"{fix['runs']} fix runs < {min_runs}"
    rate = fix["real"] / fix["runs"]
    if rate < max_rate:
        return "reduce", f"{fix['real']} real Codex-only defects in {fix['runs']} fix runs ({rate:.3f} < {max_rate})"
    return "keep", f"{fix['real']} real Codex-only defects in {fix['runs']} fix runs ({rate:.3f} >= {max_rate})"


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--repo", action="append", required=True)
    ap.add_argument("--since")
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--min-runs", type=int, default=50)
    ap.add_argument("--max-rate", type=float, default=0.02)
    a = ap.parse_args(argv)
    for r in a.repo:
        if subprocess.run(["git", "-C", r, "rev-parse", "--git-dir"], capture_output=True).returncode:
            print(f"not a git repository: {r}", file=sys.stderr)
            return 2
    total, per_repo, examples = tally(a.repo, a.since)
    verdict, why = decide(total["fix"], a.min_runs, a.max_rate)
    if a.json:
        print(json.dumps({"total": total, "per_repo": per_repo, "decision": verdict, "why": why,
                          "examples": examples, "at": datetime.now(timezone.utc).isoformat()}, indent=1))
        return 0
    cols = ("items", "runs", "builder", "failed", "clean", "raw", "notes", "noted", "fixed", "real")
    print("role     " + " ".join(f"{c:>7}" for c in cols))
    for r in ROLES:
        print(f"{r:<8} " + " ".join(f"{total[r][c]:>7}" for c in cols))
    print(f"decision (fix): {verdict} — {why}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
