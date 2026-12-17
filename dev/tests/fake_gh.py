#!/usr/bin/env python3
"""Test double for `gh api` (REST `api` plus `pr list` for the morning report; any other command exits 2),
driven by a JSON file ($FAKE_GH_STATE) and logging calls to $FAKE_GH_LOG.

State keys: owner_type (type served by users/<owner>, absent or null = unreadable),
repo_busy_seq (like busy_seq, overrides it for repository runner queries),
runner_total (overrides the runner list's total_count; null omits it),
variable (str|null), pressure_seq (one value per query, last repeats, null = missing),
pressure_age (seconds since pressure was updated), busy_seq (list of ints, consumed one per runner query, last
repeats; null = unreadable), other ("free"|"busy"|"offline"), checks_seq (per check-runs query (also NONE, STALE, PENDPAGE2, MISMATCH = total_count 5),
last repeats: SUCCESS | PENDING | FAILURE (a success plus a failure) | OKMIX (success, neutral,
skipped) | BIGPAGE (120 successes on page 1-2, a failure on page 2) | ACTION_REQUIRED | TIMED_OUT |
CANCELLED), status (combined status object, default none), head_seq / base_seq (PR head SHA / base
ref per pulls query, last repeats; base_seq defaults to ["main"]), mergeable_state, merge_409
(number of merges answered 409 "Head branch was modified"; -1 = always), merge_status (other HTTP
status for the merge), pr_list / pr_list_fail (`pr list`), rl ({"match": substring of the call, "times": n|-1, "kind": plain|retry-after|
reset|secondary|429|retry-after0|405, "skip": n}: matching calls are rate limited n times, after the first
skip matching calls),
suites (check-suite statuses, default ["completed"]), err403 (substring of a call answered 403
"Resource not accessible by integration"), merge_msg (message for merge_status),
base_workflows (same, served for ref=<base sha> instead of workflows when present), workflows (name -> YAML text, or null = unreadable (HTTP 500); absent = no .github/workflows, 404; served by
contents/.github/workflows[/name] as the REST contents JSON, base64 content), workflow_dir (raw directory
entries served instead of the workflows listing).
runs_seq (workflow runs of the merge commit per query, last repeats), run_list (`run list`).
checks_seq entries may also be a list of check-run objects, served as given. branch (served by
repos/O/R/branches/<b>, classic protection; absent = 404, null = 500), rules (list served by
repos/O/R/rules/branches/<b>, active rulesets; absent = 404, null = 500). merge_requires (check names GitHub
enforces: a merge is answered 405 'Required status check "<name>" is expected.' while the check runs served last
hold no successful run of that name); merge_refuse_seq (messages: each merge first takes the next one and is
answered 405 with it, then merges as usual).
repo (repository settings served by repos/O/R, default all three merge methods allowed; null = HTTP 500): a
merge with a method it forbids is answered 405 (repo_hidden: served without the fields, still enforced) "<Method> are not allowed on this repository."; merge_noop
(the merge answers 200 {"merged": false} and merges nothing); mergeable_seq (mergeable_state per pulls query,
last repeats; default mergeable_state); update_status (HTTP status for pulls/7/update-branch, default 202;
logs "UPDATED <expected_head_sha>"). pulls/7 reports "merged": true once a merge succeeded.
Successful merges log a line "MERGED <sha>".
Several PRs (a merge window): prs ({"<n>": {"head", "base", "mergeable_state", "merged", "merge_sha" (answered by the
merge, default the head), "merge_commit_sha", "commits" (messages served by pulls/<n>/commits), "merge_status",
"moved_head" served as head once "MERGED … #<moved_after>" is logged}})
serves pulls/<n> for every n it holds (pulls/7 too, then); a merge logs "MERGED <sha> #<n>" and, when sent,
"MSG #<n> <commit_message as JSON>". POST pulls opens a PR (number 901, 902, ...; refs/pull/<n>/head is written into
$FAKE_GH_ORIGIN from its head branch; logs "OPENED #<n> <head>"); PATCH pulls/<n> logs "CLOSED #<n>".
checks_by_sha ({sha: checks_seq entry}) overrides checks_seq for that commit; checks_bad_file (a path): a commit
whose tree in $FAKE_GH_ORIGIN holds it is FAILURE, any other SUCCESS. wf_runs (list) is served by
actions/workflows/<id>/runs.
"""
import json
import os
import re
import sys
import time

args = sys.argv[1:]
state_path = os.environ["FAKE_GH_STATE"]
st = json.load(open(state_path))
with open(os.environ["FAKE_GH_LOG"], "a") as f:
    f.write(" ".join(args) + "\n")


def save():
    json.dump(st, open(state_path, "w"))


BASE_SHA = "b" * 40


def pop(key):
    seq = st[key]
    v = seq[0]
    if len(seq) > 1:
        st[key] = seq[1:]
        save()
    return v


def emit(status, body=None, headers=None, message=None):
    reason = {200: "OK", 500: "Server Error", 403: "Forbidden", 404: "Not Found", 409: "Conflict", 429: "Too Many Requests"}.get(status, "X")
    text = json.dumps(body if body is not None else {"message": message})
    if "-i" in args:
        print(f"HTTP/2.0 {status} {reason}")
        for k, v in {"x-ratelimit-remaining": "4000", **(headers or {})}.items():
            print(f"{k}: {v}")
        print()
    if status < 400:
        print(text)
        sys.exit(0)
    print(text)
    print(f"gh: {message} (HTTP {status})", file=sys.stderr)
    sys.exit(1)


if args[:2] == ["repo", "view"]:  # morning report: default branch
    print(json.dumps({"defaultBranchRef": {"name": st.get("default_branch", "main")}}))
    sys.exit(0)
if args[:2] == ["run", "list"]:  # morning report: runs on the default branch
    if st.get("run_list_fail"):
        print("boom", file=sys.stderr)
        sys.exit(1)
    print(json.dumps(st.get("run_list", [])))
    sys.exit(0)
if args[:2] == ["pr", "list"]:  # used by the morning report, not by merge-when-green
    if st.get("pr_list_fail"):
        print("boom", file=sys.stderr)
        sys.exit(1)
    want = args[args.index("--state") + 1].upper() if "--state" in args else "ALL"
    print(json.dumps([p for p in st.get("pr_list", []) if want == "ALL" or p["state"] == want]))
    sys.exit(0)
if args[0] != "api":
    sys.exit(2)
path, i, fields = None, 1, {}
while i < len(args):
    if args[i] in ("-X", "-H"):
        i += 2
    elif args[i] in ("-f", "-F"):
        k, _, v = args[i + 1].partition("=")
        fields[k] = v
        i += 2
    elif args[i].startswith("-"):
        i += 1
    else:
        path = args[i]
        i += 1
call = " ".join(args)
rl = st.get("rl")
if rl and rl["match"] in call and rl.get("skip", 0) > 0:  # let the first `skip` matching calls through
    rl["skip"] -= 1
    save()
elif rl and rl["match"] in call and rl["times"] != 0:
    if rl["times"] > 0:
        rl["times"] -= 1
        save()
    kind = rl.get("kind", "plain")
    if kind == "retry-after0":
        emit(403, headers={"retry-after": "0"}, message="You have exceeded a secondary rate limit")
    if kind == "405":  # not a rate limit although it mentions one
        emit(405, message="rate limit of merges for this branch protection")
    if kind == "retry-after":
        emit(403, headers={"retry-after": "1"}, message="You have exceeded a secondary rate limit")
    if kind == "reset":
        emit(403, headers={"x-ratelimit-remaining": "0", "x-ratelimit-reset": str(int(time.time()) + 1)},
             message="API rate limit exceeded for user ID 1.")
    if kind == "secondary":
        emit(403, message="You have exceeded a secondary rate limit. Please wait a few minutes")
    if kind == "429":
        emit(429, message="Too many requests")
    emit(403, message="API rate limit exceeded for user ID 1.")

if st.get("err403") and st["err403"] in call:
    emit(403, message="Resource not accessible by integration")
path, _, query = path.partition("?")
q = dict(p.split("=") for p in query.split("&") if p)
page, per = int(q.get("page", 1)), int(q.get("per_page", 30))

if re.fullmatch(r"users/[^/]+", path):
    if st.get("owner_type") is None:
        emit(404, message="Not Found")
    emit(200, {"type": st["owner_type"]})
elif re.fullmatch(r"repos/[^/]+/[^/]+", path):
    if "repo" in st and st["repo"] is None:
        emit(500, message="boom")
    if st.get("repo_hidden"):  # a token that may merge but not see the settings: the fields are missing
        emit(200, {"name": "origin"})
    emit(200, st.get("repo", {"allow_squash_merge": True, "allow_merge_commit": True, "allow_rebase_merge": True}))
elif re.fullmatch(r"repos/[^/]+/[^/]+/pulls", path) and "POST" in args:
    import subprocess
    n = 901 + st.get("opened", 0)
    st["opened"] = st.get("opened", 0) + 1
    origin = os.environ["FAKE_GH_ORIGIN"]
    head = subprocess.run(["git", "-C", origin, "rev-parse", f"refs/heads/{fields['head']}"], capture_output=True,
                          text=True).stdout.strip()
    subprocess.run(["git", "-C", origin, "update-ref", f"refs/pull/{n}/head", head], check=True)
    st.setdefault("prs", {})[str(n)] = {"head": head, "base": fields.get("base", "main")}
    save()
    with open(os.environ["FAKE_GH_LOG"], "a") as f:
        f.write(f"OPENED #{n} {fields['head']}\n")
    emit(201, {"number": n, "head": {"sha": head}})
elif re.fullmatch(r"repos/[^/]+/[^/]+/pulls/\d+", path) and "PATCH" in args:
    with open(os.environ["FAKE_GH_LOG"], "a") as f:
        f.write(f"CLOSED #{path.rsplit('/', 1)[1]} {fields.get('state')}\n")
    emit(200, {"state": fields.get("state")})
elif re.fullmatch(r"repos/[^/]+/[^/]+/pulls/\d+/commits", path):
    p = st["prs"][path.split("/")[-2]]
    emit(200, [{"commit": {"message": m}} for m in p.get("commits", ["phase"])][(page - 1) * per:page * per])
elif re.fullmatch(r"repos/[^/]+/[^/]+/pulls/\d+", path) and path.rsplit("/", 1)[1] in st.get("prs", {}):
    p = st["prs"][path.rsplit("/", 1)[1]]
    if "moved_head" in p and f"#{p['moved_after']}\n" in open(os.environ["FAKE_GH_LOG"]).read():
        p["head"] = p["moved_head"]  # a push to the PR while the window merged an earlier one
    emit(200, {"head": {"sha": p["head"]}, "base": {"ref": p.get("base", "main"), "sha": p.get("base_sha", BASE_SHA)},
               "mergeable_state": p.get("mergeable_state", "clean"), "merged": bool(p.get("merged")),
               "merge_commit_sha": p.get("merge_commit_sha"), "title": p.get("title", f"PR {path.rsplit('/', 1)[1]}")})
elif re.fullmatch(r"repos/[^/]+/[^/]+/pulls/\d+/merge", path) and path.split("/")[-2] in st.get("prs", {}):
    n = path.split("/")[-2]
    p = st["prs"][n]
    method = fields.get("merge_method", "merge")
    flag = {"squash": "allow_squash_merge", "merge": "allow_merge_commit", "rebase": "allow_rebase_merge"}[method]
    if (st.get("repo") or {}).get(flag, True) is False:
        emit(405, message={"squash": "Squash merges", "merge": "Merge commits", "rebase": "Rebase merges"}[method]
             + " are not allowed on this repository.")
    if p.get("merge_status"):
        emit(p["merge_status"], message=p.get("merge_msg", "Pull Request is not mergeable"))
    p["merged"] = True
    save()
    with open(os.environ["FAKE_GH_LOG"], "a") as f:
        f.write(f"MERGED {fields.get('sha')} #{n}\n")
        if "commit_message" in fields:
            f.write(f"MSG #{n} {json.dumps(fields['commit_message'])}\n")
    emit(200, {"merged": True, "sha": p.get("merge_sha", fields.get("sha"))})
elif re.fullmatch(r"repos/[^/]+/[^/]+/pulls/7", path):
    emit(200, {"head": {"sha": pop("head_seq")}, "base": {"ref": pop("base_seq") if "base_seq" in st else st.get("base", "main"), "sha": pop("base_sha_seq") if "base_sha_seq" in st else BASE_SHA},
               "mergeable_state": pop("mergeable_seq") if "mergeable_seq" in st else st.get("mergeable_state", "clean"),
               "merged": bool(st.get("merged"))})
elif re.fullmatch(r"repos/[^/]+/[^/]+/pulls/7/update-branch", path):
    status = st.get("update_status", 202)
    if status >= 400:
        emit(status, message=st.get("update_msg", "expected head sha didn't match current head ref."))
    with open(os.environ["FAKE_GH_LOG"], "a") as f:
        f.write(f"UPDATED {fields.get('expected_head_sha')}\n")
    emit(202, {"message": "Updating pull request branch."})
elif re.fullmatch(r"repos/[^/]+/[^/]+/pulls/7/merge", path):
    method = fields.get("merge_method", "merge")
    allowed = st.get("repo") or {}
    flag = {"squash": "allow_squash_merge", "merge": "allow_merge_commit", "rebase": "allow_rebase_merge"}[method]
    if allowed.get(flag, True) is False:
        emit(405, message={"squash": "Squash merges", "merge": "Merge commits", "rebase": "Rebase merges"}[method]
             + " are not allowed on this repository.")
    if st.get("merge_409", 0) != 0:
        if st["merge_409"] > 0:
            st["merge_409"] -= 1
            save()
        emit(409, message="Head branch was modified. Review and try the merge again.")
    if st.get("merge_refuse_seq"):
        msg = st["merge_refuse_seq"].pop(0)
        save()
        emit(405, message=msg)
    missing = [n for n in st.get("merge_requires", []) if n not in st.get("last_ok", [])]
    if missing:
        emit(405, message=f'Required status check "{missing[0]}" is expected.')
    if st.get("merge_status"):
        emit(st["merge_status"], message=st.get("merge_msg", "Pull Request is not mergeable"))
    if st.get("merge_noop"):
        emit(200, {"merged": False, "message": "Pull Request is not mergeable"})
    st["merged"] = True
    save()
    with open(os.environ["FAKE_GH_LOG"], "a") as f:
        f.write(f"MERGED {fields.get('sha')}\n")
    emit(200, {"merged": True, "sha": fields.get("sha")})
elif re.fullmatch(r"repos/[^/]+/[^/]+/commits/[0-9a-f]+/check-runs", path):
    commit = path.split("/")[-2]
    if st.get("checks_bad_file"):
        import subprocess
        bad = subprocess.run(["git", "-C", os.environ["FAKE_GH_ORIGIN"], "cat-file", "-e",
                              f"{commit}:{st['checks_bad_file']}"], capture_output=True).returncode == 0
        s = "FAILURE" if bad else "SUCCESS"
    elif commit in st.get("checks_by_sha", {}):
        s = st["checks_by_sha"][commit]
    else:
        s = pop("checks_seq")
    ok = {"status": "completed", "conclusion": "success"}
    if isinstance(s, list):  # check runs as given (name, status, conclusion, app)
        st["last_ok"] = [r.get("name") for r in s if r.get("conclusion") == "success"]
        save()
        emit(200, {"total_count": len(s), "check_runs": s[(page - 1) * per:page * per]})
    runs = {
        "SUCCESS": [ok],
        "PENDING": [{"status": "in_progress", "conclusion": None}],
        "FAILURE": [ok, {"status": "completed", "conclusion": "failure"}],
        "OKMIX": [ok, {"status": "completed", "conclusion": "neutral"}, {"status": "completed", "conclusion": "skipped"}],
        "ACTION_REQUIRED": [ok, {"status": "completed", "conclusion": "action_required"}],
        "TIMED_OUT": [{"status": "completed", "conclusion": "timed_out"}],
        "CANCELLED": [{"status": "completed", "conclusion": "cancelled"}],
        "BIGPAGE": [ok] * 120 + [{"status": "completed", "conclusion": "failure"}],
        "PENDPAGE2": [ok] * 100 + [{"status": "in_progress", "conclusion": None}],
        "NONE": [],
        "STALE": [ok, {"status": "completed", "conclusion": "stale"}],
        "MISMATCH": [ok],
    }[s]
    emit(200, {"total_count": 5 if s == "MISMATCH" else len(runs), "check_runs": runs[(page - 1) * per:page * per]})
elif re.fullmatch(r"repos/[^/]+/[^/]+/commits/[0-9a-f]+/check-suites", path):
    # a string is a github-actions suite with that status; a dict is used as given
    su = [x if isinstance(x, dict) else {"status": x, "app": {"slug": "github-actions"}, "latest_check_runs_count": 1}
          for x in st.get("suites", ["completed"])]
    emit(200, {"total_count": len(su), "check_suites": su[(page - 1) * per:page * per]})
elif re.fullmatch(r"repos/[^/]+/[^/]+/commits/[0-9a-f]+/status", path):
    emit(200, st.get("status", {"state": "pending", "total_count": 0, "statuses": []}))
elif re.fullmatch(r"repos/[^/]+/[^/]+/branches/.+", path):  # branch (classic protection): absent 404, null 500
    if "branch" not in st:
        emit(404, message="Branch not found")
    if st["branch"] is None:
        emit(500, message="boom")
    emit(200, st["branch"])
elif re.fullmatch(r"repos/[^/]+/[^/]+/rules/branches/.+", path):  # active ruleset rules: absent 404, null 500
    if "rules" not in st:
        emit(404, message="Not Found")
    if st["rules"] is None:
        emit(500, message="boom")
    emit(200, st["rules"][(page - 1) * per:page * per])
elif re.fullmatch(r"repos/[^/]+/[^/]+/contents/\.github/workflows", path):
    wfs = st["base_workflows"] if q.get("ref") == BASE_SHA and "base_workflows" in st else st.get("workflows")
    if wfs is None:
        emit(404, message="Not Found")
    if "workflow_dir" in st:  # raw directory entries (symlinks, dirs, odd names) instead of one file per workflow
        emit(200, [{**e, "path": f".github/workflows/{e['name']}"} for e in st["workflow_dir"]])
    emit(200, [{"type": "file", "name": n, "path": f".github/workflows/{n}"} for n in wfs])
elif re.fullmatch(r"repos/[^/]+/[^/]+/contents/\.github/workflows/[^/]+", path):
    name = path.rsplit("/", 1)[1]
    wfs = st["base_workflows"] if q.get("ref") == BASE_SHA and "base_workflows" in st else st.get("workflows", {})
    text = wfs.get(name)
    if text is None:
        emit(500, message="boom")
    import base64
    emit(200, {"type": "file", "name": name, "encoding": "base64", "content": base64.b64encode(text.encode()).decode()})
elif re.fullmatch(r"repos/[^/]+/[^/]+/actions/workflows/[^/]+/runs", path):
    runs = st.get("wf_runs", [])
    emit(200, {"total_count": len(runs), "workflow_runs": runs[(page - 1) * per:page * per]})
elif re.fullmatch(r"repos/[^/]+/[^/]+/actions/runs", path):  # --follow-deploy: runs_seq, one per query, last repeats
    if "runs_seq" not in st:
        emit(500, message="boom")
    runs = pop("runs_seq")
    emit(200, {"total_count": len(runs), "workflow_runs": runs[(page - 1) * per:page * per]})
elif path.endswith("variables/CI_QUEUE"):
    if "queue" not in st:
        emit(404, message="Not Found")
    import datetime
    at = datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(seconds=st.get("queue_age", 60))
    emit(200, {"name": "CI_QUEUE", "value": st["queue"], "updated_at": at.strftime("%Y-%m-%dT%H:%M:%SZ")})
elif path.endswith("variables/CI_PRESSURE"):
    value = pop("pressure_seq") if "pressure_seq" in st else None
    if value is None:
        emit(404, message="Not Found")
    import datetime
    at = datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(seconds=st.get("pressure_age", 60))
    emit(200, {"name": "CI_PRESSURE", "value": value, "updated_at": at.strftime("%Y-%m-%dT%H:%M:%SZ")})
elif path.endswith("variables/CI_POOL_SIZE"):
    if st["variable"] is None:
        emit(404, message="Not Found")
    emit(200, {"name": "CI_POOL_SIZE", "value": st["variable"]})
elif path.endswith("actions/runners"):
    key = "repo_busy_seq" if path.startswith("repos/") and "repo_busy_seq" in st else "busy_seq"
    busy = pop(key)
    if busy is None:
        emit(404, message="Not Found")
    h = st.get("other", "free")
    # busy -1: no pool runners in the list; -2: a runner object without a name
    runners = [{"name": f"pool-runner-{i}", "status": "online", "busy": i <= busy} for i in range(1, 17)] if busy >= 0 else []
    if busy == -2:
        runners.append({"status": "online", "busy": False})
    if h != "offline":
        runners.append({"name": "other-runner", "status": "online", "busy": h == "busy"})
    result = {"runners": runners[(page - 1) * per:page * per]}
    total = st.get("runner_total", len(runners))
    if total is not None:
        result["total_count"] = total
    emit(200, result)
else:
    emit(404, message="unexpected " + path)
