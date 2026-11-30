#!/usr/bin/env python3
"""Decision coverage (befragung.md, SKILL.md 4b): every interview decision D-NN in the spec that is neither
`[delegated]` nor `[later]` is cited by its id in the plan.

  check-decisions.py <spec file> <plan file or dir> [<more plan files or dirs>]

Exit 0: covered (prints the count). Exit 1: lists each missing id with its text. Exit 2: no decisions found.
"""
import re
import sys
from pathlib import Path

DECISION = re.compile(r"^\s*(?:[-*]|\d+\.)\s*\**(D-\d+)\b\**[:.)\s]*(.*)$")


def decisions(spec_text):
    found = {}
    for line in spec_text.splitlines():
        m = DECISION.match(line)
        if m and m.group(1) not in found:
            found[m.group(1)] = m.group(2).strip()
    return found


def trackable(found):
    return {k: v for k, v in found.items() if not re.search(r"\[(delegated|later)\]", v, re.I)}


def plan_text(paths):
    out = []
    for p in map(Path, paths):
        files = sorted(p.rglob("*.md")) if p.is_dir() else [p]
        out += [f.read_text(encoding="utf-8", errors="replace") for f in files if f.is_file()]
    return "\n".join(out)


def missing(spec_text, plan):
    return {k: v for k, v in trackable(decisions(spec_text)).items() if not re.search(rf"\b{re.escape(k)}\b", plan)}


def main(argv):
    if len(argv) < 3:
        print(__doc__.strip())
        return 2
    spec = Path(argv[1]).read_text(encoding="utf-8", errors="replace")
    found = decisions(spec)
    if not found:
        print(f"check-decisions: no D-NN decisions in {argv[1]}")
        return 2
    miss = missing(spec, plan_text(argv[2:]))
    if miss:
        for k, v in miss.items():
            print(f"missing in plan: {k} — {v[:120]}")
        return 1
    print(f"check-decisions: {len(trackable(found))} decisions cited ({len(found) - len(trackable(found))} delegated/later)")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
