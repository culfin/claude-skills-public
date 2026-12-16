#!/usr/bin/env python3
# dev/hooks/push-guard.py
"""Git pre-push hook: a branch never lands on the remote's main branch by accident.

Origin 2026-12-16: four commits reached a protected main without a PR. Each came from a branch made from
origin/main, which then tracked origin/main, in a checkout with `push.default=upstream`: there a bare
`git push`, `git push origin HEAD` and even `git push -u origin <branch>` push to main. An admin account
passes the branch protection, so GitHub let them through.

Registered as a config-based hook (git 2.54+, SETUP.md), so it runs beside a repo's own pre-push hook
(husky and the like). Git gives the remote name and URL as arguments and one line per ref on stdin:
`<local ref> <local sha> <remote ref> <remote sha>`.

Refused: a push to `refs/heads/<main>` (or its deletion) from any other local ref. `<main>` is the remote's
default branch (`refs/remotes/<remote>/HEAD`) plus `main` and `master`.
Passes: the local branch of the same name (`git push origin main` on main: a repo that takes direct pushes),
tags, every other branch, and a deliberate push named in the command: `git -c dev.allowPushTo=<main> push …`
(comma-separated names, or `*`). Anything this hook cannot read passes: git itself decides then.
"""
import subprocess
import sys

ZERO = "0" * 40


def git(*args):
    r = subprocess.run(["git", *args], capture_output=True, text=True)
    return r.stdout.strip() if r.returncode == 0 else ""


def guarded(remote):
    names = {"main", "master"}
    head = git("symbolic-ref", "-q", f"refs/remotes/{remote}/HEAD")
    if head.startswith(f"refs/remotes/{remote}/"):
        names.add(head[len(f"refs/remotes/{remote}/"):])
    return names


def main():
    remote = sys.argv[1] if len(sys.argv) > 1 else "origin"
    names = guarded(remote)
    allowed = {n.strip() for n in git("config", "--get", "dev.allowPushTo").replace(",", " ").split()}
    current = git("symbolic-ref", "-q", "HEAD")
    refused = []
    for line in sys.stdin:
        parts = line.split()
        if len(parts) != 4:
            continue
        local_ref, local_sha, remote_ref, _ = parts
        if not remote_ref.startswith("refs/heads/"):
            continue
        target = remote_ref[len("refs/heads/"):]
        if target not in names or target in allowed or "*" in allowed:
            continue
        if local_ref == "HEAD" and current:
            local_ref = current
        if local_sha != ZERO and local_ref == remote_ref:
            continue
        refused.append((local_ref, target))
    if not refused:
        return 0
    branch = current[len("refs/heads/"):] if current.startswith("refs/heads/") else "<branch>"
    for local_ref, target in refused:
        what = "deleting it" if local_ref == "(delete)" else f"from {local_ref}"
        print(f"push-guard: refused a push to {remote}/{target} (its main branch) {what}.", file=sys.stderr)
    target = refused[0][1]
    print(f"  A branch reaches {target} through a PR: `git branch --unset-upstream`, then\n"
          f"  `git push -u origin HEAD:refs/heads/{branch}` and open the PR.\n"
          f"  Deliberate (the repo takes direct pushes, e.g. deps `direct`): "
          f"`git -c dev.allowPushTo={target} push …`.", file=sys.stderr)
    return 1


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as e:  # noqa: BLE001 — an unreadable state must not block every push
        print(f"push-guard: skipped ({e})", file=sys.stderr)
        sys.exit(0)
