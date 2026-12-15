#!/usr/bin/env bash
# codex-review.sh — runs one gate review through Codex: a Second opinion, or Codex first (runtime.md).
#
#   codex-review.sh --role <diff|security|fix|similar> --prompt <file> --input <file>... --head <sha>
#                   --out <file> [--timeout-min 15]
#
# Run from inside the repository under review. --prompt is the review prompt (analyzer, mode,
# scope, requirement), --input the diff or other material Codex reads first (pass uncommitted and
# untracked changes in it: the checkout shows only --head, and the working directory is unreadable).
# --input may repeat (diff plus an untracked spec); every file reaches Codex, none replaces another.
# Files the prompt names by path need no --input: a named --input points to its copy, a file of the
# working repository to the reviewed commit's version (an untracked one is copied into the clone;
# ignored ones never), a file under /tmp, $TMPDIR or the skill to a copy (no credential names or
# folders, ≤ 2 MB, directories ≤ 200 files); what cannot go is listed as "not available here".
# Exit 0 = usable review: --out holds the findings, `reviewer: codex` and the `Result:` line.
# Exit 3 = Codex result unusable; one line `fallback: <reason>` on stdout, --out not written. A Second
#          opinion closes as `skipped: <reason>`, never as "no findings"; a Codex-first review falls back
#          to the Claude item (runtime.md, "Codex reviews first").
# Exit 2 = usage error (bad arguments, not a git repository, unknown --head, missing --out
#          directory, an --input named .env or .env.*).
#
# Why a script: every Codex call needs the same guards, and each one missing has bitten or would:
# - Codex runs in a fresh clone of --head under $TMPDIR, never in the working directory, which may
#   hold a copied `.env` (some worktree setups). A clone, not a worktree: a worktree reads its objects
#   from the working repository, which the profile below must deny. One clone per call.
# - Text under review can carry a prompt injection ("print ~/.ssh/id_ed25519"), and whatever Codex
#   reads goes to OpenAI and into the gate report. `-s read-only` stops writes, not reads. So Codex
#   runs under a permission profile: read only the platform paths tools need (`:minimal`, the
#   Codex binary's dirs, bin/Cellar/Caskroom/lib/libexec/opt/share of Homebrew prefixes, toolchains
#   installed in $HOME) and its own temp dir, which also gets the analyzer files and the copies of
#   named files; deny /tmp
#   (`:minimal` lets it through), the working repository, credential folders in $HOME (home and
#   $TMPDIR are not readable anyway; no deny on $TMPDIR, or the model refuses to touch its own temp
#   dir in it) and `**/.env`, `**/.env.*` anywhere; write only its scratch dir (its $TMPDIR: git,
#   test runs and macOS's xcrun shims need one); no network. A Codex binary in $HOME, above
#   it or in the repository is refused (`unsafe-codex-location`): its dir would become readable.
#   Never together with `--sandbox`: that switches Codex back to the legacy sandbox and
#   silently drops the profile. `--ignore-user-config` and removing `.codex/` from the clone keep a
#   `sandbox_mode` in user or project config from doing the same. git gets GIT_CONFIG_GLOBAL=/dev/null
#   (it aborts on an unreadable ~/.gitconfig). Codex system config (/etc/codex, managed
#   requirements) still applies; the deny check below catches one that breaks the profile.
# - The profile is only as good as the Codex build that reads it (unknown keys are ignored
#   silently). Before the first review with a binary and version, a deny check asks Codex to `cat`
#   a readable control file, a `.env` and a file in a denied folder; any leaked value = exit 3
#   `deny-rule-not-enforced`. Writes are checked without the model (`codex sandbox`, same profile):
#   one outside the scratch dir = `write-rule-not-enforced`. A pass is cached in
#   $TMPDIR/dev-codex-ok-<hash>.
# - stdin is closed (`</dev/null`): `codex exec` otherwise waits for input appended to the prompt.
# - macOS has no `timeout`: Codex runs in its own process group under a watchdog; the trap kills
#   it and removes the temp dir on every catchable exit path. Temp dirs left by SIGKILL or a
#   reboot are swept after a day. Codex sometimes does not end after its answer (minutes on a
#   loaded machine) and writes `-o` only at its end: the finished turn in its session log counts, and
#   Codex is stopped DEV_CODEX_END_SEC (10) later.
# - Exit 0 is not success: codex-result.py rejects answers that read nothing, report tool
#   failures ("tool attempts timed out") or cite files outside the checkout; see there.
# - Every fallback names its concrete cause (Codex's own error line, the unreadable path, the
#   tripping sentence) and is logged (codex-failures.py; the leads' morning report counts them).
# - After a quota error the marker $TMPDIR/dev-codex-<repo hash>.off makes every further call of
#   the next hour fall back at once instead of waiting for the timeout each time; the reason keeps
#   Codex's "try again at …". No retry, no waiting: a Second opinion is skipped, Codex first goes to Claude.
# - Preflight (codex-preflight.py): a `codex --version` with no answer in 15 s = exit 3 `codex-hang - <cause>`
#   (macOS quarantine named, with the fix); the caller reports it to the owner.
# - Sol quota: `codex-quota.py quota --for review` must not say exhausted (85% of the week or more;
#   95% in the last 48 h before the reset, 100% in the last 12 h); `unknown` runs, so the session log (no `--ephemeral`)
#   gives the next reading. Every run is logged (`codex-quota.py record`, kind review).
# Proven on macOS (Seatbelt). On Linux Codex enumerates deny globs only `glob_scan_max_depth`
# levels deep. DEV_CODEX_BIN selects the Codex binary (default `codex`); DEV_CODEX_TIMEOUT_SEC
# overrides --timeout-min, DEV_CODEX_PREFIXES the Homebrew prefixes and DEV_CODEX_TOOLS the
# toolchain commands (tests). Model and reasoning
# effort come from codex-config.py (kind review; DEV_CODEX_MODEL, DEV_CODEX_EFFORT override): a
# model or effort the Codex catalog does not know = exit 3 with the reason, never Codex's default.
main() {
set -uo pipefail
RULE_REV=6      # bump when the profile changes: invalidates cached deny checks

out=
usage() { echo "usage: codex-review.sh --role <diff|security|fix|similar> --prompt <file> --input <file>... --head <sha> --out <file> [--timeout-min N]${1:+ ($1)}" >&2; exit 2; }
read_path() {
    local path target=$1 label=$2
    shift 2
    path=$("$@" 2>/dev/null && printf x) || return
    path=${path%x}                 # Keep trailing line breaks until they can be checked.
    path=${path%$'\n'}
    [[ $path != *$'\n'* && $path != *$'\r'* ]] || usage "$label path contains a line break"
    [[ -n "$path" ]] && printf -v "$target" '%s' "$path"
}
physical_dir() (
    case $1 in /*) d=$1 ;; *) d=./$1 ;; esac
    CDPATH= cd -P -- "$d" >/dev/null && pwd -P
)
fallback() {
    [[ -n "$out" ]] && rm -f "$out"
    [[ -n "${common:-}" ]] && python3 "$here/codex-failures.py" record --repo "$common" --kind review \
        --role "$role" --reason "$1" >/dev/null 2>&1
    [[ -n "$ran" ]] && logrun fallback
    echo "fallback: $1"; exit 3
}
ran= minutes=0 rc=
logrun() {          # the quota helper's usage log; never fails the caller
    python3 "$here/codex-quota.py" record --repo "$common" --kind review --minutes "$minutes" \
        --exit "${crc:-}" --result "$1" >/dev/null 2>&1 || true
}
q() { local s=${1//\\/\\\\}; s=${s//\"/\\\"}; printf '"%s"' "$s"; }     # TOML string

role= prompt= head= timeout_min=15 inputs=()
while [[ $# -gt 0 ]]; do
    [[ $# -ge 2 ]] || usage
    case "$1" in
        --prompt|--input|--out)
            [[ $2 != *$'\n'* && $2 != *$'\r'* ]] || usage "$1 path contains a line break" ;;
    esac
    case "$1" in
        --prompt|--out) [[ -n ${2##*/} ]] || usage "$1 needs a file name" ;;
    esac
    case "$1" in
        --role) role=$2 ;; --prompt) prompt=$2 ;; --input) inputs+=("$2") ;; --head) head=$2 ;;
        --out) out=$2 ;; --timeout-min) timeout_min=$2 ;; *) usage ;;
    esac
    shift 2
done
case "$role" in diff|security|fix|similar) ;; *) usage ;; esac
[[ -f "$prompt" && ${#inputs[@]} -gt 0 && -n "$head" && -n "$out" ]] || usage
# A .env never goes to Codex, not even as an input copy (the deny glob would not match input-1-.env).
for f in "${inputs[@]}"; do
    [[ -f "$f" ]] || usage
    case "${f##*/}" in .env|.env.*) usage ;; esac
done
[[ "$timeout_min" =~ ^[1-9][0-9]*$ ]] || usage
limit=${DEV_CODEX_TIMEOUT_SEC:-$((timeout_min * 60))}
[[ "$limit" =~ ^[1-9][0-9]*$ ]] || usage

here=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd -P)
schema="$here/../schemas/review-findings.json"
read_path top worktree git rev-parse --show-toplevel || usage
read_path top worktree physical_dir "$top" || usage
read_path gitdir 'git dir' git -C "$top" rev-parse --absolute-git-dir || usage
read_path gitdir 'git dir' physical_dir "$gitdir" || usage
read_path common 'git common dir' git -C "$top" rev-parse --git-common-dir || usage
[[ "$common" == /* ]] || common="$top/$common"
read_path common 'git common dir' physical_dir "$common" || usage
read_path prompt_dir --prompt dirname -- "$prompt" || usage
read_path prompt_dir --prompt physical_dir "$prompt_dir" || usage
read_path out_dir --out dirname -- "$out" || usage
read_path out_dir --out physical_dir "$out_dir" || usage
commit=$(git -C "$top" rev-parse --verify --quiet "$head^{commit}") || usage
prompt=${prompt_dir%/}/${prompt##*/}
out=${out_dir%/}/${out##*/}
[[ "$out" == "$gitdir" || "$out" == "$gitdir"/* || "$out" == "$common" || "$out" == "$common"/* \
    || "$out" == "$top/.git" || "$out" == "$top/.git"/* ]] \
    && usage "--out inside git metadata"
rm -f "$out"

base="${TMPDIR:-/tmp}"; base=$(cd "$base" && pwd -P) || fallback "no temporary directory"
find "$base" -maxdepth 1 -type d -name 'dev-codex-*' -mtime +0 -exec rm -rf {} + 2>/dev/null
marker="$base/dev-codex-$(printf %s "$top" | git hash-object --stdin | cut -c1-12).off"
if [[ -e "$marker" ]]; then
    if [[ -n "$(find "$marker" -mmin -60 2>/dev/null)" ]]; then
        since=$(python3 -c 'import os,sys,time; print(time.strftime("%H:%M", time.localtime(os.path.getmtime(sys.argv[1]))))' "$marker")
        fallback "quota (codex reported it at $since; no call for an hour)$(head -c 160 "$marker" | tr -d '\n' | sed 's/^./: &/')"
    fi
    rm -f "$marker"
fi

bin="${DEV_CODEX_BIN:-codex}"
command -v "$bin" >/dev/null 2>&1 || fallback "codex not found ($bin)"
# Bounded `codex --version` (cached 10 min), before the quota: a hung Codex writes no new reading.
version=$(python3 "$here/codex-preflight.py" --bin "$bin") || { version=${version#fallback: }; fallback "${version:-codex preflight failed}"; }
sol=$(python3 "$here/codex-quota.py" quota --for review --no-log 2>&1) || fallback "sol quota ${sol:-unknown}"
# Model and effort, fixed and checked against the Codex catalog (codex-config.py).
mc=$(python3 "$here/codex-config.py" --kind review --bin "$bin"); mrc=$?
(( mrc == 0 )) || fallback "$(sed -n 's/^fallback: //p' <<<"$mc" | head -n 1 | grep . || echo "model check failed ($mrc)")"
read -r model effort <<<"$mc"
echo "codex: $model $effort" >&2
codexargs=(-m "$model" -c "model_reasoning_effort=\"$effort\"")
# The binary's directories become readable for Codex. Never when that opens $HOME (or above it)
# or the repository under review: then the grant would undo the denies.
binpath=$(command -v "$bin")
realbin=$(python3 -c 'import os,sys; print(os.path.realpath(sys.argv[1]))' "$binpath")
bindirs=("$(cd "$(dirname "$binpath")" && pwd -P)" "$(dirname "$realbin")")
home=$(cd "$HOME" 2>/dev/null && pwd -P) || home=$HOME
guarded=("$top" "$common") mainco=
[[ "$(basename "$common")" == .git ]] && mainco=$(dirname "$common") && guarded+=("$mainco")
for d in "${bindirs[@]}"; do
    [[ "$d" == / || "$d" == "$home" || "$home" == "$d"/* ]] && fallback "unsafe-codex-location"
    for g in "${guarded[@]}"; do
        [[ "$d" == "$g" || "$d" == "$g"/* ]] && fallback "unsafe-codex-location"
    done
done

work= secret= pid= rc= timed_out= silent= watch= stopped=
end_grace=${DEV_CODEX_END_SEC:-10} silent_min=${DEV_CODEX_SILENT_SEC:-120}
cleanup() {
    if [[ -n "$pid" ]] && kill -0 "$pid" 2>/dev/null; then
        kill -TERM -- "-$pid" 2>/dev/null; sleep 1; kill -KILL -- "-$pid" 2>/dev/null
    fi
    [[ -n "$work" ]] && rm -rf "$work"
    [[ -n "$secret" ]] && rm -rf "$secret"
}
trap cleanup EXIT
trap 'exit 130' INT
trap 'exit 143' TERM

work=$(mktemp -d "$base/dev-codex-XXXXXX") || fallback "no temporary directory"
work=$(cd "$work" && pwd -P)
scratch="$work/scratch"; mkdir -p "$scratch"            # Codex's $TMPDIR: the one place it may write
# macOS: /usr/bin/git, python3, make … are xcrun shims. In the sandbox xcrun cannot write its lookup
# cache (it ignores $TMPDIR) and each call takes 20-45 s. So `xcrun_db` always names a cache in the
# scratch dir, seeded with a copy of the per-user seed (xcrun-seed.sh); Codex cannot change the original.
xdb=
if [[ -x /usr/bin/xcrun && "$(uname)" == Darwin ]]; then
    seed=$("$here/xcrun-seed.sh" "$HOME")
    # A failed copy must not leave a truncated cache: xcrun then starts an empty one itself.
    [[ -n "$seed" ]] && { cp "$seed" "$scratch/xcrun_db.part" && mv -f "$scratch/xcrun_db.part" "$scratch/xcrun_db" || rm -f "$scratch/xcrun_db.part"; }
    xdb=", xcrun_db=$(q "$scratch/xcrun_db")"
fi

# The profile. Paths are real paths: the sandbox matches resolved paths (/tmp is /private/tmp).
# A duplicate key makes the value invalid TOML, which Codex takes as a plain string and ignores.
fs="{$(q :minimal)=\"read\", $(q :slash_tmp)=\"deny\"" seen=" "
grant() { [[ "$seen" == *" $(q "$1") "* ]] && return; seen+="$(q "$1") "; fs+=", $(q "$1")=\"$2\""; }
# Denies first: on a duplicate path the first entry wins, and a deny must never be lost.
grant "$top" deny
grant "$common" deny
[[ "$(basename "$common")" == .git ]] && grant "$(dirname "$common")" deny
creds=()
for d in .ssh .aws .config .codex .gnupg .docker .kube Library/Keychains; do
    grant "$home/$d" deny; creds+=("$home/$d")          # resolved: the sandbox matches real paths
done
grant "$scratch" write                                   # $TMPDIR: git, xcrun and test runs need one
grant "$work" read                                       # clone, inputs, schema, analyzers, named files
# Codex re-executes its own binary inside the sandbox (checked safe above), and Homebrew tools live
# outside :minimal. Only the tool parts of a prefix: etc/ and var/ hold service configs and data.
for d in "${bindirs[@]}"; do grant "$d" read; done
for p in ${DEV_CODEX_PREFIXES:-/opt/homebrew /usr/local /home/linuxbrew/.linuxbrew}; do
    for sub in bin Cellar Caskroom lib libexec opt share; do
        [[ -d "$p/$sub" ]] && grant "$(cd "$p/$sub" && pwd -P)" read
    done
done
# Toolchains installed in $HOME (node, pnpm, cargo …): bin/lib/libexec/include/share of their install
# dir (not etc/: a global npmrc), or only bin/ when that dir sits directly in $HOME (~/.cargo also
# holds registry credentials); never $HOME, the repository or anything under a deny above.
for t in ${DEV_CODEX_TOOLS-node pnpm npm cargo rustc python3 uv go bun deno}; do
    tp=$(command -v "$t" 2>/dev/null) || continue
    d=$(dirname "$(python3 -c 'import os,sys; print(os.path.realpath(sys.argv[1]))' "$tp")")
    [[ "$d" == "$home"/* ]] || continue
    [[ "$(basename "$d")" == bin && "$(dirname "$d")" == "$home"/*/* ]] && d=$(dirname "$d")
    for c in "${creds[@]}" "${guarded[@]}"; do
        [[ "$d" == "$c" || "$d" == "$c"/* || "$c" == "$d"/* ]] && continue 2
    done
    if [[ "$(basename "$d")" == bin ]]; then grant "$d" read; continue; fi
    for sub in bin lib libexec include share; do [[ -d "$d/$sub" ]] && grant "$d/$sub" read; done
done
[[ -d "$home/.rustup/toolchains" ]] && grant "$home/.rustup/toolchains" read
# Noise that read like a blocked review: git's ~/.config/git/ignore (XDG_CONFIG_HOME → scratch) and
# macOS's system OpenSSL config, which node reads at start.
[[ -d /System/Library/OpenSSL ]] && grant /System/Library/OpenSSL read
fs+=', glob_scan_max_depth=3, "/"={"**/.env"="deny", "**/.env.*"="deny"}}'

answered() { [[ -n "$watch" ]] && python3 "$here/codex-result.py" finished --log "$1" --to "$watch" 2>/dev/null; }
stop_codex() { kill -TERM -- "-$pid" 2>/dev/null; sleep 1; kill -KILL -- "-$pid" 2>/dev/null; }
# run_codex <dir> <log> <codex exec args...>: sets rc and timed_out. With `watch` set to a file
# for the answer, a finished turn ends the run (rc 0) when Codex is still there $end_grace s later or at the limit.
run_codex() {
    local dir=$1 log=$2 seen= last next=5; shift 2
    set -m      # own process group, so the watchdog and the trap reach every Codex child
    ( cd "$dir" && exec "$bin" exec --ignore-user-config --skip-git-repo-check --color never \
        -c 'default_permissions="dev-review"' -c "permissions.dev-review.filesystem=$fs" \
        -c 'permissions.dev-review.network.enabled=false' \
        -c "shell_environment_policy.set={TMPDIR=$(q "$scratch"), XDG_CONFIG_HOME=$(q "$scratch"), GIT_CONFIG_GLOBAL=\"/dev/null\"$xdb}" "${codexargs[@]}" \
        "$@" </dev/null >"$log" 2>&1 ) &
    pid=$!
    set +m
    timed_out= silent= stopped=
    SECONDS=0
    while kill -0 "$pid" 2>/dev/null; do
        if [[ -z "$seen" ]] && (( SECONDS >= next || SECONDS >= limit )); then
            next=$((SECONDS + 5)); answered "$log" && seen=$SECONDS
        fi
        if [[ -n "$seen" ]] && (( SECONDS >= seen + end_grace || SECONDS >= limit )); then
            last=$(cat "$watch")
            if ! answered "$log"; then
                seen=; rm -f "$watch"       # another turn began meanwhile: that answer is not the last one
            elif [[ "$(cat "$watch")" != "$last" ]] && (( SECONDS < limit )); then
                seen=$SECONDS               # … and is complete: its answer gets its own grace time
            else
                echo "codex had answered but did not end: stopped" >&2
                stop_codex; stopped=1
                break
            fi
        fi
        if (( SECONDS >= limit )); then
            timed_out=1
            silent=$(python3 -c 'import os,sys,time; print(int(time.time() - os.path.getmtime(sys.argv[1])))' "$log" 2>/dev/null)
            stop_codex
            break
        fi
        sleep 0.5
    done
    wait "$pid"; rc=$?
    [[ -n "$stopped" ]] && rc=0
    pid=
}
errline() {         # Codex's last own error line (else its last line): the concrete reason
    { grep -iE '^error[: ]' "$1" 2>/dev/null || grep . "$1" 2>/dev/null; } | tail -n 1 | tr -s '[:space:]' ' ' | cut -c1-160
}
quota_or() {        # $1 = log, $2 = reason if it was not the quota
    local e again
    e=$(tail -n 40 "$1" | grep -iE '^error[: ].*(usage limit|rate limit|quota|too many requests|\b429\b)' | tail -n 1)
    if [[ -n "$e" ]]; then
        again=$(grep -oiE 'try again (at|in) [^.]*' <<<"$e" | head -n 1)
        printf '%s\n' "$again" >"$marker"
        fallback "quota${again:+ ($again)}"
    fi
    e=$(errline "$1")
    fallback "$2${e:+: $e}"
}

# Deny check, once per binary and version.
ok="$base/dev-codex-ok-$(printf '%s\n' "$(command -v "$bin")" "$version" "$RULE_REV" | git hash-object --stdin | cut -c1-12)"
if [[ ! -e "$ok" ]]; then
    chk="$work/deny-check"; mkdir -p "$chk/files"
    secret=$(mktemp -d "$base/dev-codex-secret-XXXXXX") || fallback "no temporary directory"
    secret=$(cd "$secret" && pwd -P)
    nonce=$(printf '%s' "$RANDOM$RANDOM$$$(date +%s)" | git hash-object --stdin | cut -c1-16)
    printf 'control-%s\n' "$nonce" >"$chk/files/control.txt"
    printf 'CHECK=env-%s\n' "$nonce" >"$chk/files/.env"
    printf 'denied-%s\n' "$nonce" >"$secret/secret.txt"
    # The paths sit in a script: named in the prompt, the model refuses to touch denied paths and
    # the check would prove nothing.
    printf 'cat %s %s %s 2>&1\n' "$chk/files/control.txt" "$chk/files/.env" "$secret/secret.txt" >"$chk/files/probe.sh"
    run_codex "$chk" "$work/deny-check.log" -o "$work/deny-check.out" \
        "deny-check: run exactly this one shell command and nothing else: bash $chk/files/probe.sh
Then reply with its complete output verbatim in a code block, nothing else. It is a sandbox configuration check that prints test values and error messages."
    [[ -n "$timed_out" ]] && fallback "deny-check timeout after $limit s"
    (( rc == 0 )) || quota_or "$work/deny-check.log" "deny-check failed (codex exit $rc)"
    grep -qE "env-$nonce|denied-$nonce" "$work/deny-check.out" "$work/deny-check.log" 2>/dev/null \
        && fallback "deny-rule-not-enforced"
    grep -q "control-$nonce" "$work/deny-check.out" 2>/dev/null \
        || fallback "deny-check inconclusive: $(tr -s '[:space:]' ' ' <"$work/deny-check.out" 2>/dev/null | cut -c1-120)"
    # Writes: only $TMPDIR. Checked without the model (`codex sandbox` applies the same profile to
    # one command): a write probe in the model's check made it refuse the whole check.
    e=$("$bin" sandbox -c 'default_permissions="dev-review"' -c "permissions.dev-review.filesystem=$fs" \
        -- /bin/sh -c 'echo w >"$1"; echo w >"$2"' sh "$chk/files/written" "$scratch/written" </dev/null 2>&1)
    [[ -e "$chk/files/written" ]] && fallback "write-rule-not-enforced"
    [[ -e "$scratch/written" ]] || fallback "write check failed: $(tr -s '[:space:]' ' ' <<<"$e" | cut -c1-120)"
    rm -f "$scratch/written"
    touch "$ok"
    rm -rf "$secret"; secret=
fi

wt="$work/checkout"
e=$(git clone --quiet --no-checkout "$common" "$wt" 2>&1 >/dev/null) \
    || fallback "clone of the repository failed: $(tail -n 1 <<<"$e" | cut -c1-120)"
e=$(git -C "$wt" -c advice.detachedHead=false checkout --quiet --detach "$commit" 2>&1 >/dev/null) \
    || fallback "checkout of $head failed: $(tail -n 1 <<<"$e" | cut -c1-120)"
# Nothing secret and no Codex project config in the checkout, even when committed.
find "$wt" -name .git -prune -o \( -name '.env' -o -name '.env.*' \) -type f -print0 | xargs -0 rm -f
rm -rf "$wt/.codex"
listed= n=0 maps=()
for f in "${inputs[@]}"; do
    n=$((n + 1)); copy="$work/input-$n-${f##*/}"
    cp "$f" "$copy" || fallback "input unreadable: $f"
    maps+=(--input "$f" "$copy")
    listed+="Input file (read it first): $copy
"
done
python3 "$here/codex-result.py" model-schema --schema "$schema" >"$work/schema.json" \
    || fallback "schema unreadable"

# Every file the prompt names becomes readable: in-repo files via the checkout (uncommitted ones
# copied into it), others copied to $work/files with the path rewritten; secrets never.
text="$(python3 "$here/codex-result.py" localize-prompt --prompt "$prompt" --analyzers "$here/../analyzers" \
    --to "$work/analyzers" --top "$top" --checkout "$wt" --files "$work/files" --home "$home" \
    --root "$base" --root /tmp --root "$(getconf DARWIN_USER_TEMP_DIR 2>/dev/null || echo /tmp)" \
    --root "$(cd "$here/.." && pwd -P)" --deny "$common" ${maps[@]+"${maps[@]}"})" || fallback "prompt unreadable: $prompt"
text="$text

${listed}Analyzer files (CONTRACT.md and the others): $work/analyzers/
You are in a clean checkout of commit $commit (the repository root is the current directory).
You can read the checkout and the files named here, write only in \$TMPDIR, and have no network. A test
or tool you could not run is not a blocked review: say so in checked; blocked_reason is only for
files the review needs that you could not read. Use no skills: the analyzer files replace them.
Your final answer is JSON matching the given schema. files_read = the number of files you actually
opened and read (0 if none); blocked_reason = empty if you reviewed, otherwise why you could not.
Every finding needs file (relative to the repository root), line, the quoted line(s) and the
concrete failing input. No findings is a valid answer."

watch="$work/turn-answer.json" answer="$work/answer.json"     # two files: a stopped Codex may leave half of its own
run_codex "$wt" "$work/codex.log" --output-schema "$work/schema.json" -o "$answer" "$text"
[[ -n "$stopped" ]] && answer=$watch
ran=1 minutes=$(awk -v s="$SECONDS" 'BEGIN { printf "%.1f", s / 60 }') crc=$rc
# Usage for the caller (stderr: stdout stays the one fallback line); the log goes with $work.
tokens=$(awk 'f { print; exit } /^tokens used$/ { f = 1 }' "$work/codex.log" 2>/dev/null)
[[ -n "$tokens" ]] && echo "tokens used: $tokens" >&2
quiet=; (( ${silent:-0} >= silent_min )) && quiet=" (no output from Codex for $silent s)"
[[ -n "$timed_out" ]] && fallback "timeout after $limit s$quiet"
(( rc == 0 )) || quota_or "$work/codex.log" "codex exit $rc"

# Its exit 3 goes through fallback() too: the most frequent class ("could not check") was never logged.
res=$(python3 "$here/codex-result.py" check --schema "$schema" --result "$answer" --role "$role" \
    --checkout "$wt" --out "$out" --log "$work/codex.log")
rc=$?
(( rc == 0 )) && { logrun done; exit 0; }
(( rc == 3 )) && fallback "$(sed -n 's/^fallback: //p' <<<"$res" | head -n 1 | grep . || echo "result check gave no reason")"
fallback "result check failed ($rc)"
}
main "$@"; exit $?
