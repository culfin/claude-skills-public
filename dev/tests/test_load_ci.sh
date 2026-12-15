#!/usr/bin/env bash
# test_load_ci.sh — load-ok.sh and ci-watch.sh with stubs; no network, no real gh.
main() {
set -uo pipefail
here="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
tmp=$(mktemp -d) || { echo "mktemp failed" >&2; exit 1; }; trap 'rm -rf "$tmp"' EXIT
fails=0
ok(){ echo "PASS: $*"; }; bad(){ echo "FAIL: $*"; fails=$((fails+1)); }

# load-ok
DEV_LOAD=3.2 DEV_CORES=10 bash "$here/scripts/load-ok.sh" >/dev/null && ok "low load ok" || bad "low load"
DEV_LOAD=12.5 DEV_CORES=10 bash "$here/scripts/load-ok.sh" >/dev/null && bad "high load passed" || ok "high load blocked"
DEV_LOAD=10 DEV_CORES=10 bash "$here/scripts/load-ok.sh" >/dev/null && bad "equal passed" || ok "load == cores blocked"
real=$(bash "$here/scripts/load-ok.sh")   # exit status depends on the machine; only the format is checked
grep -qE '^load [0-9.]+ cores [0-9]+$' <<< "$real" && ok "real measurement prints" || bad "real measurement format: $real"

# load-ok --wait: exits 0 as soon as the load is fine, 1 after the cap (no real sleeping)
DEV_LOAD=3 DEV_CORES=10 DEV_WAIT_STEP=0 DEV_WAIT_MAX=0 bash "$here/scripts/load-ok.sh" --wait >/dev/null && ok "wait: low load returns 0" || bad "wait low"
DEV_LOAD=30 DEV_CORES=10 DEV_WAIT_STEP=0 DEV_WAIT_MAX=0 bash "$here/scripts/load-ok.sh" --wait >/dev/null && bad "wait: high load passed" || ok "wait: capped, exit 1"
DEV_LOAD=30 DEV_CORES=10 DEV_WAIT_STEP=1 DEV_WAIT_MAX=2 bash "$here/scripts/load-ok.sh" --wait >/dev/null && bad "wait: high load passed (2 s)" || ok "wait: polls, then exit 1"
copy="$tmp/load-ok.sh"
cp "$here/scripts/load-ok.sh" "$copy"
mkdir -p "$tmp/load-bin"
cat > "$tmp/load-bin/sleep" <<'S'
#!/usr/bin/env bash
: > "$LOAD_COPY"
exit 0
S
chmod +x "$tmp/load-bin/sleep"
PATH="$tmp/load-bin:$PATH" LOAD_COPY="$copy" DEV_LOAD=30 DEV_CORES=10 DEV_WAIT_STEP=1 DEV_WAIT_MAX=2 \
  bash "$copy" --wait >/dev/null
[[ $? -eq 1 && -f "$copy" && ! -s "$copy" ]] && ok "wait: truncated script still exits 1" \
  || bad "wait: expected exit 1 and an empty script"

# ci-watch: gh stub answers from $STUB_DIR/answer (or fails if $STUB_DIR/fail exists)
mkdir -p "$tmp/bin" "$tmp/stub"
cat > "$tmp/bin/gh" <<'S'
#!/usr/bin/env bash
[[ -f "$STUB_DIR/fail" ]] && { echo "HTTP 403" >&2; exit 1; }
cat "$STUB_DIR/answer"
S
chmod +x "$tmp/bin/gh"
watch(){ PATH="$tmp/bin:$PATH" STUB_DIR="$tmp/stub" DEV_CI_INTERVAL=0 DEV_CI_SETTLE=0 DEV_CI_NONE_AFTER=0 DEV_CI_MAX=1 \
         bash "$here/scripts/ci-watch.sh" abc123 "$tmp/status"; cat "$tmp/status"; }

echo '[{"databaseId":1,"status":"completed","conclusion":"success","name":"ci"},{"databaseId":2,"status":"completed","conclusion":"success","name":"e2e"}]' > "$tmp/stub/answer"
[[ "$(watch)" == "green 1 2" ]] && ok "all success -> green" || bad "green: $(cat "$tmp/status")"
# A workflow whose only job is skipped on purpose (`if:` for Dependabot PRs) ends `skipped`: not red. The
# green line names only runs that tested the commit; neutral counts as passed (as GitHub does).
echo '[{"databaseId":1,"status":"completed","conclusion":"success","name":"ci"},{"databaseId":2,"status":"completed","conclusion":"skipped","name":"label"}]' > "$tmp/stub/answer"
[[ "$(watch)" == "green 1" ]] && ok "skipped beside success -> green" || bad "skipped: $(cat "$tmp/status")"
echo '[{"databaseId":1,"status":"completed","conclusion":"success","name":"ci"},{"databaseId":2,"status":"completed","conclusion":"neutral","name":"lint"}]' > "$tmp/stub/answer"
[[ "$(watch)" == "green 1 2" ]] && ok "neutral -> green" || bad "neutral: $(cat "$tmp/status")"
echo '[{"databaseId":1,"status":"completed","conclusion":"failure","name":"ci"},{"databaseId":2,"status":"completed","conclusion":"skipped","name":"label"}]' > "$tmp/stub/answer"
[[ "$(watch)" == "red ci=failure" ]] && ok "red names the failed run, not the skipped one" || bad "red+skipped: $(cat "$tmp/status")"
echo '[{"databaseId":3,"status":"completed","conclusion":"neutral","name":"lint"},{"databaseId":4,"status":"completed","conclusion":"skipped","name":"label"}]' > "$tmp/stub/answer"
[[ "$(watch)" == "green 3" ]] && ok "neutral beside skipped -> green" || bad "neutral only: $(cat "$tmp/status")"
# Every run skipped: nothing tested the commit. Never green (the old protection), not red either: none,
# and only after DEV_CI_NONE_AFTER like a commit without runs (a real run may still be registered).
echo '[{"databaseId":1,"status":"completed","conclusion":"skipped","name":"ci"},{"databaseId":2,"status":"completed","conclusion":"skipped","name":"label"}]' > "$tmp/stub/answer"
[[ "$(watch)" == "none" ]] && ok "all skipped -> none" || bad "all skipped: $(cat "$tmp/status")"
PATH="$tmp/bin:$PATH" STUB_DIR="$tmp/stub" DEV_CI_INTERVAL=0 DEV_CI_SETTLE=0 DEV_CI_NONE_AFTER=99 DEV_CI_MAX=1 \
  bash "$here/scripts/ci-watch.sh" abc123 "$tmp/status"
[[ "$(cat "$tmp/status")" == "timeout" ]] && ok "all skipped waits like no run" || bad "all skipped wait: $(cat "$tmp/status")"
echo '[]' > "$tmp/stub/answer"
[[ "$(watch)" == "none" ]] && ok "no run -> none" || bad "none: $(cat "$tmp/status")"
echo '[{"databaseId":1,"status":"in_progress","conclusion":"","name":"ci"}]' > "$tmp/stub/answer"
PATH="$tmp/bin:$PATH" STUB_DIR="$tmp/stub" DEV_CI_INTERVAL=0 DEV_CI_SETTLE=0 DEV_CI_NONE_AFTER=99 DEV_CI_MAX=1 \
  bash "$here/scripts/ci-watch.sh" abc123 "$tmp/status"
[[ "$(cat "$tmp/status")" == "timeout" ]] && ok "running too long -> timeout" || bad "timeout: $(cat "$tmp/status")"
touch "$tmp/stub/fail"
PATH="$tmp/bin:$PATH" STUB_DIR="$tmp/stub" DEV_CI_INTERVAL=0 DEV_CI_SETTLE=0 DEV_CI_NONE_AFTER=0 DEV_CI_MAX=1 \
  bash "$here/scripts/ci-watch.sh" abc123 "$tmp/status"
[[ "$(cat "$tmp/status")" == "timeout" ]] && ok "gh error is never none/green" || bad "gh error: $(cat "$tmp/status")"

# ci-watch follows a cancelled run to a descendant commit's run (real git repo for ancestry)
repo="$tmp/repo"; git init -q "$repo"
g(){ git -C "$repo" -c user.name=t -c user.email=t@t -c commit.gpgsign=false "$@"; }
g commit -q --allow-empty -m R; R=$(g rev-parse HEAD)
g commit -q --allow-empty -m A; A=$(g rev-parse HEAD)
g commit -q --allow-empty -m B; B=$(g rev-parse HEAD)
g checkout -q -b side "$R"; g commit -q --allow-empty -m C; C=$(g rev-parse HEAD)   # newer, not after A
mkdir -p "$tmp/bin2" "$tmp/stub2"
cat > "$tmp/bin2/gh" <<'S'
#!/usr/bin/env bash
if [[ " $* " == *" --branch "* ]]; then
    [[ -f "$STUB_DIR/fail-branch" ]] && { echo "HTTP 502" >&2; exit 1; }
    cat "$STUB_DIR/branch"; exit 0
fi
c=""; prev=""
for a in "$@"; do [[ "$prev" == "--commit" ]] && c="$a"; prev="$a"; done
cat "$STUB_DIR/commit-$c" 2>/dev/null || echo '[]'
S
chmod +x "$tmp/bin2/gh"
follow(){ ( cd "$repo" && PATH="$tmp/bin2:$PATH" STUB_DIR="$tmp/stub2" DEV_CI_BRANCH=main DEV_CI_INTERVAL=0 \
            DEV_CI_SETTLE=0 DEV_CI_NONE_AFTER=0 DEV_CI_MAX=1 bash "$here/scripts/ci-watch.sh" "$A" "$tmp/status2" ); cat "$tmp/status2"; }
run(){ printf '{"headSha":"%s","databaseId":%s,"status":"completed","conclusion":"%s","name":"ci"}' "$1" "$2" "$3"; }
echo "[$(run "$A" 123 cancelled)]" > "$tmp/stub2/commit-$A"
echo "[$(run "$B" 456 success)]" > "$tmp/stub2/commit-$B"
echo "[$(run "$C" 789 success)]" > "$tmp/stub2/commit-$C"

echo "[$(run "$B" 456 success),$(run "$A" 123 cancelled)]" > "$tmp/stub2/branch"
[[ "$(follow)" == "green 456 via ${B:0:7}" ]] && ok "cancelled_followed_to_descendant_green" \
  || bad "cancelled_followed_to_descendant_green: $(cat "$tmp/status2")"
echo "[$(run "$A" 123 cancelled)]" > "$tmp/stub2/branch"
[[ "$(follow)" == "red ci=cancelled" ]] && ok "cancelled_without_descendant_stays_red" \
  || bad "cancelled_without_descendant_stays_red: $(cat "$tmp/status2")"
echo "[$(run "$C" 789 success),$(run "$A" 123 cancelled)]" > "$tmp/stub2/branch"
[[ "$(follow)" == "red ci=cancelled" ]] && ok "non_descendant_newer_run_is_ignored" \
  || bad "non_descendant_newer_run_is_ignored: $(cat "$tmp/status2")"
# a skipped run beside the cancelled one does not stop following the descendant
echo "[$(run "$A" 123 cancelled),{\"databaseId\":124,\"status\":\"completed\",\"conclusion\":\"skipped\",\"name\":\"label\"}]" \
  > "$tmp/stub2/commit-$A"
echo "[$(run "$B" 456 success),$(run "$A" 123 cancelled)]" > "$tmp/stub2/branch"
[[ "$(follow)" == "green 456 via ${B:0:7}" ]] && ok "cancelled_and_skipped_followed_to_descendant" \
  || bad "cancelled_and_skipped_followed_to_descendant: $(cat "$tmp/status2")"
echo "[$(run "$C" 789 success),$(run "$A" 123 cancelled)]" > "$tmp/stub2/branch"
[[ "$(follow)" == "red ci=cancelled" ]] && ok "cancelled_and_skipped_without_descendant_names_only_cancelled" \
  || bad "cancelled_and_skipped_without_descendant_names_only_cancelled: $(cat "$tmp/status2")"
echo "[$(run "$A" 123 cancelled)]" > "$tmp/stub2/commit-$A"
# gate and completion commit pushed together: the gate SHA has no run, the head (descendant) has
rm -f "$tmp/stub2/commit-$A"
echo "[$(run "$B" 456 success)]" > "$tmp/stub2/branch"
[[ "$(follow)" == "green 456 via ${B:0:7}" ]] && ok "no_run_followed_to_descendant_head" \
  || bad "no_run_followed_to_descendant_head: $(cat "$tmp/status2")"
echo "[$(run "$C" 789 success)]" > "$tmp/stub2/branch"
[[ "$(follow)" == "none" ]] && ok "no_run_and_no_descendant_stays_none" \
  || bad "no_run_and_no_descendant_stays_none: $(cat "$tmp/status2")"
echo "[$(run "$A" 123 cancelled)]" > "$tmp/stub2/commit-$A"
# a short SHA is resolved to the full one: gh run list --commit matches only full SHAs
echo "[$(run "$B" 456 success)]" > "$tmp/stub2/commit-$B"
( cd "$repo" && PATH="$tmp/bin2:$PATH" STUB_DIR="$tmp/stub2" DEV_CI_BRANCH=main DEV_CI_INTERVAL=0 \
    DEV_CI_SETTLE=0 DEV_CI_NONE_AFTER=0 DEV_CI_MAX=1 bash "$here/scripts/ci-watch.sh" "${B:0:8}" "$tmp/status3" )
[[ "$(cat "$tmp/status3")" == "green 456" ]] && ok "short_sha_resolved_to_full" \
  || bad "short_sha_resolved_to_full: $(cat "$tmp/status3")"
touch "$tmp/stub2/fail-branch"
[[ "$(follow)" == "timeout" ]] && ok "gh_failure_while_looking_for_successor_is_timeout_not_red" \
  || bad "gh_failure_while_looking_for_successor_is_timeout_not_red: $(cat "$tmp/status2")"
rm -f "$tmp/stub2/fail-branch"

# ci-watch without jq: minimal PATH with only essential tools + gh stub
mkdir -p "$tmp/nojq/bin"
for tool in bash dirname mkdir mv git cat sleep printf; do
    ln -s /bin/$tool "$tmp/nojq/bin/$tool" 2>/dev/null || ln -s /usr/bin/$tool "$tmp/nojq/bin/$tool"
done
cp "$tmp/bin/gh" "$tmp/nojq/bin/gh"
PATH="$tmp/nojq/bin" STUB_DIR="$tmp/stub" DEV_CI_INTERVAL=0 DEV_CI_SETTLE=0 DEV_CI_NONE_AFTER=0 DEV_CI_MAX=1 \
  bash "$here/scripts/ci-watch.sh" abc123 "$tmp/status_nojq" >/dev/null 2>&1
rc=$?
[[ "$(cat "$tmp/status_nojq")" == "timeout" ]] && [[ $rc -eq 0 ]] && ok "missing jq -> timeout exit 0" || bad "missing jq: $(cat "$tmp/status_nojq") rc=$rc"

# ci-watch waits a settle period after the first all-green: a workflow_run chain (deploy -> e2e) starts
# its second run only after the first completed; green before it appeared was a false pass (v4.18.0).
mkdir -p "$tmp/seqbin" "$tmp/seq"
cat > "$tmp/seqbin/gh" <<'S'
#!/usr/bin/env bash
n=$(( $(cat "$STUB_DIR/count" 2>/dev/null || echo 0) + 1 )); echo "$n" > "$STUB_DIR/count"
f="$STUB_DIR/$n"; [[ -f "$f" ]] || f=$(ls "$STUB_DIR"/[0-9]* | sort -V | tail -1)
cat "$f"
S
chmod +x "$tmp/seqbin/gh"
echo '[{"databaseId":1,"status":"completed","conclusion":"success","name":"deploy"}]' > "$tmp/seq/1"
echo '[{"databaseId":1,"status":"completed","conclusion":"success","name":"deploy"},{"databaseId":2,"status":"in_progress","conclusion":"","name":"e2e"}]' > "$tmp/seq/2"
echo '[{"databaseId":1,"status":"completed","conclusion":"success","name":"deploy"},{"databaseId":2,"status":"completed","conclusion":"failure","name":"e2e"}]' > "$tmp/seq/3"
PATH="$tmp/seqbin:$PATH" STUB_DIR="$tmp/seq" DEV_CI_INTERVAL=0 DEV_CI_SETTLE=0 DEV_CI_NONE_AFTER=0 DEV_CI_MAX=5 \
  bash "$here/scripts/ci-watch.sh" abc123 "$tmp/status_seq"
[[ "$(cat "$tmp/status_seq")" == "red e2e=failure" ]] && ok "chained run after first green is awaited" || bad "chain: $(cat "$tmp/status_seq")"

echo "load/ci: $fails failed"
[[ $fails -eq 0 ]]
}
main "$@"; exit $?
