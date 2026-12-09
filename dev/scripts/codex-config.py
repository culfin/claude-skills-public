#!/usr/bin/env python3
"""Codex model and reasoning effort for /dev's Codex scripts — one place, checked against Codex.

  codex-config.py --kind <review|build|task> [--bin codex]

Prints `<model> <effort>` and exits 0, or prints one line `fallback: <reason>` and exits 3 (the
caller falls back like on any other unusable Codex result). Exit 2 = bad arguments. First
codex-preflight.py: a Codex that does not answer `--version` is `fallback: codex-hang - ...`.

Defaults (below): MODEL for every kind, EFFORT per kind. DEV_CODEX_MODEL and DEV_CODEX_EFFORT
override them. Both are checked against the catalog of the Codex binary in use
(`codex debug models`): a model it does not list, or an effort that model does not support, is
exit 3 with the reason, never a silent fall back to Codex's own default. A model the catalog marks
for retirement is used, with a note on stderr.

MODEL was looked up, not guessed: `codex debug models` of codex-cli 0.172.0 on 2026-12-07 lists
gpt-6.2-sol first (priority 1, "Fast, go-to model for coding and everyday work"), the model Codex
used without user config; its efforts: low, medium, high, xhigh, max, ultra. Reviews run at high
effort (the second opinion is worth only what it finds), builds and mechanical tasks at medium.
Recheck the catalog when Codex updates and change MODEL here, with the tests.
"""
import argparse
import importlib.util
import json
import os
import re
import subprocess
import sys

MODEL = "gpt-6.2-sol"
EFFORT = {"review": "high", "build": "medium", "task": "medium"}
NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9._:-]{0,79}")


def fallback(reason):
    print(f"fallback: {reason}")
    return 3


def preflight(binary):
    """codex-preflight.py's bounded `codex --version` (cached): a hang must not cost `debug models`' 120 s."""
    path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "codex-preflight.py")
    spec = importlib.util.spec_from_file_location("codex_preflight", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod.check(binary)


def catalog(binary):
    try:
        r = subprocess.run([binary, "debug", "models"], capture_output=True, text=True,
                           stdin=subprocess.DEVNULL, timeout=120)
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise RuntimeError(f"model check failed ({type(exc).__name__})")
    if r.returncode:
        raise RuntimeError(f"model check failed (codex debug models exit {r.returncode})")
    try:
        data = json.loads(r.stdout)
        models = data["models"] if isinstance(data, dict) else data
        return {m["slug"]: m for m in models if isinstance(m, dict) and m.get("slug")}
    except (ValueError, KeyError, TypeError):
        raise RuntimeError("model check failed (unreadable model catalog)")


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--kind", required=True, choices=sorted(EFFORT))
    ap.add_argument("--bin", default=os.environ.get("DEV_CODEX_BIN", "codex"))
    a = ap.parse_args(argv)
    model = os.environ.get("DEV_CODEX_MODEL") or MODEL
    effort = os.environ.get("DEV_CODEX_EFFORT") or EFFORT[a.kind]
    if not NAME.fullmatch(model):
        return fallback(f"invalid codex model name {model!r}")
    if not NAME.fullmatch(effort):
        return fallback(f"invalid codex reasoning effort {effort!r}")
    ok, line = preflight(a.bin)
    if not ok:
        print(line)
        return 3
    try:
        models = catalog(a.bin)
    except RuntimeError as exc:
        return fallback(str(exc))
    if model not in models:
        return fallback(f"unknown codex model {model} (not in codex debug models)")
    levels = [lv.get("effort") if isinstance(lv, dict) else lv
              for lv in models[model].get("supported_reasoning_levels") or []]
    if levels and effort not in levels:
        return fallback(f"effort {effort} not supported by {model} ({', '.join(map(str, levels))})")
    upgrade = models[model].get("upgrade")
    if isinstance(upgrade, dict) and upgrade.get("model"):
        print(f"note: {model} is being retired ({upgrade.get('retirement_at', 'date unknown')}); "
              f"Codex suggests {upgrade['model']}", file=sys.stderr)
    print(f"{model} {effort}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
