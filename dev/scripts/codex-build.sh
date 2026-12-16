#!/usr/bin/env bash
# codex-build.sh — lets Codex build one phase in the phase worktree (lean flow, builder codex),
# or, with --task (codex-task.sh), do one bounded mechanical task in a worktree.
#
#   codex-build.sh --brief <file> --head <sha> --out <file> [--timeout-min 60] [--keep-partial]
#                  [--roadmap <path> | --task --allow <glob>...]
#
# --task: no ROADMAP check; every changed path must match an --allow glob (fnmatch, `*` crosses
# `/`) and none may look sensitive (auth, sessions, secrets, credentials, crypto, permissions,
# migrations, seeds, SQL, payments, `.env*`) or change hooks or package.json scripts
# (codex-build-util.py scope); else exit 3 and the reset below. One exception: exactly
# dev/scripts/xcrun-seed.sh and dev/tests/test_xcrun_seed.py, only in /dev's own repository (the
# worktree shares the running checker's git common directory) and still within --allow. No change is fine (a report-only
# task, e.g. triage). --out starts with `worker: codex-task`. Same profile, checks and sweep.
#
# Run from inside the phase worktree, clean and at --head. --brief is the phase brief (spec,
# acceptance criteria, files); --out a file outside the worktree. --roadmap is the phase's
# ROADMAP.md relative to the worktree root (default ROADMAP.md, basename ROADMAP.md, tracked at --head; monorepos: e.g. apps/web/ROADMAP.md).
# Exit 0 = Codex finished: its changes are left uncommitted in the worktree. --out holds
#          `builder: codex`, `files:`, `ignored-new:` (new ignored paths), `ignored-changed:` (files
#          changed inside ignored trees that existed, e.g. node_modules/), `hooks-changed:` (tracked
#          hook paths and package.json scripts), refs other workers may have moved, and Codex's
#          summary. The caller reviews and commits.
# Exit 3 = unusable; one line `fallback: <reason>` on stdout, --out says what Codex had left and
#          what happened to it. Reasons: quota, timeout, crash, no changes, permission profile not
#          enforced or check inconclusive, an unsafe `.env*` link, a Codex commit or change of
#          HEAD, this worktree's branch or refs/worktree/*, a changed tag or refs/stash (reported
#          only: the shared git dir belongs to every worker), a changed `.git` or git config
#          (hooks, fsmonitor, filters, includes), a changed `.env*` entry, a symlink leading
#          outside the repository, processes that survive the kill, a worktree check that could
#          not finish (unreadable directory, failed git listing). Without --keep-partial the
#          worktree is reset to --head (reset --hard, clean, new ignored paths removed; ignored
#          paths that existed stay); with it the changes stay, uncommitted, on --head. A Codex
#          commit is undone and a new `.env*` link removed either way. After a changed `.git` or
#          git config, or with surviving processes, nothing runs in the worktree: left as it is
#          (the quota marker and the refs report still happen).
# Exit 2 = usage error: bad arguments, not a git worktree, worktree dirty or not at --head,
#          --out inside the worktree, a --roadmap path that is absolute, has `..` or leaves the worktree,
#          a roadmap not tracked at --head, or one whose frontmatter sets `defaults.builder` to another
#          value than codex (the project chose its builder).
#
# Guards:
# - Builder: Codex is the default (owner, 09.12.2026); `defaults.builder: claude` (or any value but
#   codex) in the phase's ROADMAP.md (--roadmap) frontmatter at --head keeps Codex out.
# - Preflight (codex-preflight.py): a `codex --version` with no answer in 15 s = exit 3 `codex-hang - <cause>`
#   (macOS quarantine named, with the fix), checked before the quota; the caller reports it to the owner.
# - Sol quota: `codex-quota.py quota --for build` must say free or burn (under 70% of the week; the
#   last 48 h before the reset under 95%, the last 12 h under 100%); else exit 3 `sol quota <status> ...`
#   before Codex starts. Every Codex run is logged (`codex-quota.py record`); Codex runs without
#   `--ephemeral`, so its session log holds the next quota reading.
# - Codex runs under a permission profile, never `--sandbox` (that switches to the legacy sandbox,
#   which reads the whole disk, and drops the profile): deny first `:slash_tmp`, the main checkout's
#   working tree (when the worktree is a linked one) and credential folders in $HOME; write the
#   worktree and a private scratch dir (its TMPDIR); read `:minimal`, the git dirs, the Codex
#   binary's dirs, Homebrew tool dirs, toolchain dirs that exist (cargo, rustup, pnpm's store, not
#   its home) and the targets of the worktree's `.env*` symlinks (owner-approved in the pilot) — only untracked
#   links at the top level or one below, to a regular file with no other hard link, inside the
#   main checkout and outside credential folders (compared by device and inode: APFS is
#   case-insensitive); else exit 3.
# - Tests run inside the sandbox: the install dirs of the tools on PATH (node, pnpm, cargo, git, …;
#   symlinks resolved; never $HOME, a folder directly in it, a collector like ~/.local/share, a
#   folder directly in one or a repo) are readable; a tool in such a shared folder (~/.local/bin)
#   gets only its file, linked from a tools/bin dir at the front of PATH. A copy of machine.py is
#   readable; the load brake gets a private state dir (a copy of the shared config and state),
#   never the shared one (a planted link or entry would steer every session); a heavy run there
#   asks the host's `machine.py heavy broker` (a want file in the private dir; answers in a dir
#   Codex only reads), which holds a real slot in the shared state for the repo while it is wanted,
#   so heavy_max counts Codex too; the cleanup stops it and frees the slot. The Visual Companion's
#   vc/ dirs are denied. The shells get a PATH of
#   readable dirs only (a denied entry makes spawn fail with EPERM), TMPPREFIX in scratch,
#   pnpm/corepack without self-management, version checks or network, and a set CARGO_TARGET_DIR
#   moved to scratch. A linked worktree with no node_modules of its own gets the main checkout's
#   ones linked read-only (each entry a symlink, workspace packages pointed at the worktree, caches
#   left out; only where git ignores node_modules/; marked, so a killed run's links are replaced);
#   workspace packages that node_modules/.pnpm links to stay the main checkout's (node resolves
#   through real paths): readable, every untracked path in them (.env, build output) denied;
#   the links go when the script ends, a fallback that leaves the worktree untouched lists them.
#   Network off, no approvals (nothing escalates), no user config or execpolicy rules; a `.codex/`
#   project config in the worktree is refused. So Codex cannot push; a linked worktree's git dir
#   is read-only.
# - The profile is only as good as the Codex build that reads it. Before the first build with a
#   binary and version, a permission check runs probe.sh in a layout like the real one (worktree
#   inside a denied checkout, a readable `.env` target in it). The probe logs one line per probe
#   and an end marker to its own result file; the model's reply is never read. A denied read (also
#   through a case variant of a denied `.ssh` inside a grant), an unlisted read, a write outside
#   the worktree or to /tmp = exit 3 `permission profile not enforced`; no end marker or a
#   blocked allowed probe = `permission check inconclusive`. Never a fallback to the legacy
#   sandbox. A pass is cached in ${XDG_CACHE_HOME:-~/.cache}/dev-codex-build
#   (0700); a marker counts only in a dir owned by the user and not group- or world-writable.
# - After the run every git command uses the recorded git dir and work tree, no system or global
#   config, `core.hooksPath=/dev/null` and an empty `core.fsmonitor`: nothing Codex wrote runs.
# - Codex may leave processes behind (setsid, nohup). After it exits, a sweep stops (SIGSTOP,
#   so none can fork away between scan and signal), then kills, processes carrying the scratch dir
#   in environment or arguments, in Codex's process group or (if not ours) session, new ones with
#   cwd in the worktree (not those a process from before the run started: the caller's wait loop),
#   and their descendants; up to 3 rounds; survivors = exit 3. Limit: no
#   cgroups or namespaces (macOS has none), so a process that leaves the group, drops the scratch
#   dir and its cwd escapes.
# - Deletions go through codex-build-util.py: NUL-separated paths, no newline, tab or `..`,
#   strictly inside the worktree, no symlinked parent; a symlink is removed, never its target.
# - `.env*` files are never copied, read or printed; only their kind, link target, size and mtime
#   are compared.
# - Quota: the marker $TMPDIR/dev-codex-<repo hash>.off (shared with codex-review.sh) makes every
#   further call of the next hour fall back at once.
# - macOS has no `timeout`: Codex runs in its own process group under a watchdog; the trap kills it
#   and removes the temp dir on every catchable exit path.
# DEV_CODEX_BIN selects the Codex binary (default `codex`); DEV_CODEX_TIMEOUT_SEC overrides
# --timeout-min, DEV_CODEX_PREFIXES the Homebrew prefixes and DEV_CODEX_SWEEP_DRYRUN=1 makes the
# sweep kill nothing (tests: an unkillable process), DEV_CODEX_LINK_FAIL=1 makes the dependency
# linking fail after its first dir (tests: the build goes on). Model and reasoning effort come from
# codex-config.py (kind build; DEV_CODEX_MODEL, DEV_CODEX_EFFORT override): a model or effort the
# Codex catalog does not know = exit 3 with the reason, never Codex's default.
# Body in main (parsed whole before it runs): an edit of this file during a run cannot tear it.
main() {
set -uo pipefail
RULE_REV=10     # bump when the profile or the check changes: invalidates cached checks

usage() { echo "usage: codex-build.sh --brief <file> --head <sha> --out <file> [--timeout-min N] [--keep-partial] [--roadmap <path> | --task --allow <glob>...]${1:+ ($1)}" >&2; exit 2; }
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
q() { local s=${1//\\/\\\\}; s=${s//\"/\\\"}; printf '"%s"' "$s"; }     # TOML string
real() { python3 -c 'import os,sys; print(os.path.realpath(sys.argv[1]))' "$1"; }

brief= head= out= timeout_min=60 keep= roadmap=ROADMAP.md kind=build allows=() roadmap_set=
while [[ $# -gt 0 ]]; do
    case "$1" in
        --keep-partial) keep=1; shift; continue ;;
        --task) kind=task; shift; continue ;;
        --brief|--head|--out|--timeout-min|--roadmap|--allow) [[ $# -ge 2 ]] || usage ;;
        *) usage ;;
    esac
    case "$1" in
        --brief|--out)
            [[ -n ${2##*/} ]] || usage "$1 needs a file name"
            [[ $2 != *$'\n'* && $2 != *$'\r'* ]] || usage "$1 path contains a line break" ;;
    esac
    case "$1" in
        --brief) brief=$2 ;; --head) head=$2 ;; --out) out=$2 ;; --timeout-min) timeout_min=$2 ;;
        --roadmap) roadmap=$2; roadmap_set=1 ;; --allow) allows+=("$2") ;;
    esac
    shift 2
done
[[ -f "$brief" && -n "$head" && -n "$out" ]] || usage
if [[ "$kind" == task ]]; then
    (( ${#allows[@]} > 0 )) || usage "--task needs at least one --allow"
    [[ -z "$roadmap_set" ]] || usage "--roadmap is for phase builds, not --task"
    for g in "${allows[@]}"; do
        case "$g" in ""|/*|*..*) usage "--allow must be a relative glob without .." ;; esac
    done
else
    (( ${#allows[@]} == 0 )) || usage "--allow only with --task"
fi
[[ "$timeout_min" =~ ^[1-9][0-9]*$ ]] || usage
limit=${DEV_CODEX_TIMEOUT_SEC:-$((timeout_min * 60))}
[[ "$limit" =~ ^[1-9][0-9]*$ ]] || usage

here=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd -P)
util="$here/codex-build-util.py"
read_path top worktree git rev-parse --show-toplevel || usage "not a git worktree"
read_path top worktree physical_dir "$top" || usage
# The git layout, recorded before Codex runs; afterwards git runs only against it (g).
read_path gitdir 'git dir' git -C "$top" rev-parse --absolute-git-dir || usage
read_path gitdir 'git dir' physical_dir "$gitdir" || usage
read_path common 'git common dir' git -C "$top" rev-parse --git-common-dir || usage
[[ "$common" == /* ]] || common="$top/$common"
read_path common 'git common dir' physical_dir "$common" || usage
read_path brief_dir --brief dirname -- "$brief" || usage
read_path brief_dir --brief physical_dir "$brief_dir" || usage
read_path out_dir --out dirname -- "$out" || usage "no directory for --out"
read_path out_dir --out physical_dir "$out_dir" || usage "no directory for --out"
commit=$(git -C "$top" rev-parse --verify --quiet "$head^{commit}") || usage "unknown --head"
[[ "$(git -C "$top" rev-parse HEAD)" == "$commit" ]] || usage "worktree is not at --head"
[[ -z "$(git -C "$top" status --porcelain -uall)" ]] || usage "worktree has uncommitted changes"
brief=${brief_dir%/}/${brief##*/}
out=${out_dir%/}/${out##*/}
[[ "$out" == "$gitdir" || "$out" == "$gitdir"/* || "$out" == "$common" || "$out" == "$common"/* ]] \
    && usage "--out inside git metadata"
[[ "$out" == "$top"/* ]] && usage "--out inside the worktree"
if [[ "$kind" == build ]]; then     # the opt-in guards phase builds; --task is scoped by --allow
case "/$roadmap/" in /../*|*/../*|*/./*|//*|*//*) usage "--roadmap must be a relative path without .. inside the worktree" ;; esac
[[ "$roadmap" == /* || -z "$roadmap" ]] && usage "--roadmap must be a relative path without .. inside the worktree"
[[ "$(basename "$roadmap")" == ROADMAP.md ]] || usage "--roadmap basename must be ROADMAP.md"
case "/$roadmap/" in */.git/*) usage "--roadmap must not be under .git" ;; esac
roadmap_file=$(real "$top/$roadmap")
[[ "$roadmap_file" == "$top"/* ]] || usage "--roadmap leaves the worktree"
# The opt-in is read from the committed content at --head, never from the working tree.
roadmap_text=$(git -C "$top" show "$commit:$roadmap" 2>/dev/null) || usage "$roadmap is not tracked at --head, so its defaults.builder cannot be read"
printf '%s\n' "$roadmap_text" | python3 -c '
import re, sys
text = sys.stdin.read()
m = re.match(r"---\n(.*?)\n---\s*\n", text, re.S)
block, inside = m.group(1) if m else "", False
for line in block.splitlines():
    if re.match(r"\S", line):
        inside = line.split("#")[0].strip() == "defaults:"
    elif inside and re.match(r"\s+builder:", line):
        sys.exit(0 if re.fullmatch(r"\s+builder:\s*codex\s*(#.*)?", line) else 1)
sys.exit(0)
' || usage "$roadmap frontmatter sets defaults.builder to another builder than codex"
fi
cd "$top" || usage
rm -f "$out"

main=; [[ "$(basename "$common")" == .git ]] && main=$(dirname "$common")
orig_sym=$(git symbolic-ref -q HEAD)
g() { GIT_DIR="$gitdir" GIT_WORK_TREE="$top" GIT_CONFIG_NOSYSTEM=1 GIT_CONFIG_GLOBAL=/dev/null \
      git -c core.hooksPath=/dev/null -c core.fsmonitor= "$@"; }
dotgit() {
    if [[ -L "$top/.git" ]]; then echo "link $(readlink "$top/.git")"
    elif [[ -f "$top/.git" ]]; then echo file; cat "$top/.git"
    elif [[ -d "$top/.git" ]]; then echo dir
    else echo missing; fi
}
gitcfg() {          # config that makes git run code or read elsewhere
    g config --list 2>/dev/null | grep -iE '^(core\.(hookspath|fsmonitor|worktree|gitproxy|sshcommand|pager|editor|askpass|attributesfile|excludesfile)|hook\.|include\.|includeif\.|filter\.|diff\.[^=]*\.(textconv|command)|merge\.[^=]*\.driver|credential\.|alias\.|uploadpack\.|extensions\.)'
}
refs() {
    g for-each-ref --format='%(refname) %(objectname)'
    echo "HEAD $(g rev-parse -q --verify HEAD)"
    echo "HEAD-symbolic $(g symbolic-ref -q HEAD)"
}
list() { local f; while IFS= read -r f; do [[ -n "$f" ]] && printf -- '- %s\n' "$f"; done <<<"$1"; }
utilg() { python3 "$util" "$1" --top "$top" --gitdir "$gitdir" "${@:2}"; }

base="${TMPDIR:-/tmp}"; base=$(cd "$base" && pwd -P) || { echo "fallback: no temporary directory"; exit 3; }
find "$base" -maxdepth 1 -type d -name 'dev-codex-build-*' -mtime +0 -exec rm -rf {} + 2>/dev/null
marker="$base/dev-codex-$(printf %s "$top" | git hash-object --stdin | cut -c1-12).off"
home=$(cd "$HOME" 2>/dev/null && pwd -P) || home=$HOME
creds=(); for d in .ssh .aws .config .codex .gnupg .docker .kube Library/Keychains .cargo/credentials.toml \
    .cargo/credentials; do creds+=("$home/$d"); done

ran= minutes=0 work= secret= pid= rc= timed_out= answer= git_unsafe= killed= refs_own= refs_other= analyzed= nfiles=0
broker= bholder= brk=
cleanup() {
    if [[ -n "$pid" ]] && kill -0 "$pid" 2>/dev/null; then
        kill -TERM -- "-$pid" 2>/dev/null; sleep 1; kill -KILL -- "-$pid" 2>/dev/null
    fi
    if [[ -n "$broker" ]]; then         # the host broker frees its slot on TERM; unlock covers a broker gone
        kill -TERM "$broker" 2>/dev/null
        for _ in 1 2 3 4 5 6 7 8 9 10; do kill -0 "$broker" 2>/dev/null || break; sleep 0.3; done
        kill -KILL "$broker" 2>/dev/null; wait "$broker" 2>/dev/null   # its slot goes with its pid
        DEV_MACHINE_HOME="$machine_home" python3 "$here/machine.py" heavy unlock "$repo" --holder "$bholder" >/dev/null 2>&1
    fi
    [[ -n "$work" && -s "$work/deps.made" && -z "$git_unsafe" ]] &&
        python3 "$util" remove --top "$top" --list "$work/deps.made" >/dev/null 2>&1
    [[ -n "$work" ]] && rm -rf "$work"
    [[ -n "$secret" ]] && rm -rf "$secret"
}
trap cleanup EXIT
trap 'exit 130' INT
trap 'exit 143' TERM

# fallback <reason>: report what Codex left, undo its commit, reset unless --keep-partial.
# Only HEAD and this worktree's branch are reset; tags and refs/stash are shared, never touched.
fallback() {
    local partial=none refused=
    if [[ -n "$git_unsafe" ]]; then
        partial="not touched (${git_unsafe/#1/git state changed by Codex}; inspect the worktree by hand)"
    elif [[ -n "$analyzed" ]]; then
        if [[ "$(g rev-parse HEAD)" != "$commit" || "$(g symbolic-ref -q HEAD)" != "$orig_sym" ]]; then
            if [[ -n "$orig_sym" ]]; then g symbolic-ref HEAD "$orig_sym"
            else g update-ref --no-deref HEAD "$commit"; fi
            g reset -q "$commit"                             # commit undone, changes stay
        fi
        refused=$(python3 "$util" remove --top "$top" --list "$work/env.rm")   # new .env* links: always
        if (( nfiles > 0 )) || [[ -s "$work/ignored.rm" ]]; then
            if [[ -n "$keep" ]]; then
                partial="kept, uncommitted on $commit"
            else
                g reset -q --hard "$commit" && g clean -fdq
                refused=$(printf '%s\n' "$refused"; python3 "$util" remove --top "$top" --list "$work/ignored.rm")
                partial="reset to $commit"
            fi
        fi
    fi
    {
        echo "fallback: $1"
        echo "head: $commit"
        echo "partial: $partial"
        [[ "$1" == "codex changed a .env file" ]] && echo "note: existing .env files are not restored; check them by hand"
        echo "refs-changed:"; list "$(cut -d' ' -f1 <<<"$refs_own")"
        echo "refs-other:"; list "$(cut -d' ' -f1 <<<"$refs_other")"
        [[ -n "$killed" ]] && echo "killed: $killed"
        [[ -n "$analyzed" ]] && cat "$work/report"
        [[ -n "${refused//$'\n'/}" ]] && { echo "not-removed:"; list "$refused"; }
        [[ -n "$git_unsafe" && -s "$work/deps.made" ]] &&
            { echo "deps-links-left (remove by hand):"; list "$(tr '\0' '\n' <"$work/deps.made")"; }
        echo "summary:"; [[ -n "$answer" && -s "$answer" ]] && cat "$answer"
    } >"$out"
    python3 "$here/codex-failures.py" record --repo "$common" --kind "$kind" --reason "$1" >/dev/null 2>&1
    [[ -n "$ran" ]] && logrun fallback
    echo "fallback: $1"
    exit 3
}
logrun() {          # one line per Codex run in the quota helper's usage log; never fails the caller
    python3 "$here/codex-quota.py" record --repo "$common" --kind "$kind" --minutes "$minutes" \
        --exit "${crc:-}" --result "$1" >/dev/null 2>&1 || true
}

if [[ -e "$marker" ]]; then
    [[ -n "$(find "$marker" -mmin -60 2>/dev/null)" ]] && fallback "quota"
    rm -f "$marker"
fi
[[ -e "$top/.codex" ]] && fallback "project .codex config in the worktree"
bin="${DEV_CODEX_BIN:-codex}"
command -v "$bin" >/dev/null 2>&1 || fallback "codex not found ($bin)"
# Bounded `codex --version` (cached 10 min), before the quota: a hung Codex writes no new reading.
version=$(python3 "$here/codex-preflight.py" --bin "$bin") || { version=${version#fallback: }; fallback "${version:-codex preflight failed}"; }
sol=$(python3 "$here/codex-quota.py" quota --for build --no-log 2>&1) || fallback "sol quota ${sol:-unknown}"
mc=$(python3 "$here/codex-config.py" --kind "$kind" --bin "$bin"); mrc=$?
(( mrc == 0 )) || fallback "$(sed -n 's/^fallback: //p' <<<"$mc" | head -n 1 | grep . || echo "model check failed ($mrc)")"
read -r model effort <<<"$mc"
echo "codex: $model $effort" >&2
codexargs=(-m "$model" -c "model_reasoning_effort=\"$effort\"")
binpath=$(command -v "$bin"); realbin=$(real "$binpath")
bindirs=("$(cd "$(dirname "$binpath")" && pwd -P)" "$(dirname "$realbin")")
for d in "${bindirs[@]}"; do      # these dirs become readable: never $HOME, above it or the repo
    [[ "$d" == / || "$d" == "$home" || "$home" == "$d"/* ]] && fallback "unsafe-codex-location"
    for p in "$top" "$common" ${main:+"$main"}; do
        [[ "$d" == "$p" || "$d" == "$p"/* ]] && fallback "unsafe-codex-location"
    done
done
envtargets=()
targets=$(utilg env-targets --main "${main:-$top}" --home "$home" "${creds[@]/#/--deny=}"); trc=$?
(( trc == 3 )) && fallback "unsafe .env link: $targets"
(( trc != 0 )) && fallback "worktree check failed: ${targets:-util exit $trc}"
while IFS= read -r t; do [[ -n "$t" ]] && envtargets+=("$t"); done <<<"$targets"
# Toolchains as PATH finds them (node, pnpm, python3 ... resolved through symlinks) become readable;
# the shells' PATH keeps only readable dirs (a denied entry makes spawn fail with EPERM).
toolreads=() toolbins=() toolskips= toolfiles=()
tc=$(python3 "$util" toolchain --home "$home" --path "$PATH" --block "$top" --block "$common" \
    ${main:+--block "$main"} "${creds[@]/#/--block=}") || fallback "toolchain check failed"
while IFS= read -r line_; do
    kind_=${line_%% *} d=${line_#* }
    case "$kind_" in read) toolreads+=("$d") ;; bin) toolbins+=("$d") ;; skip) toolskips+=" ${d%% *}" ;;
        file) toolfiles+=("$d") ;; esac
done <<<"$tc"
[[ -d /System/Library/OpenSSL ]] && toolreads+=(/System/Library/OpenSSL)     # node's openssl.cnf
machine_home="${DEV_MACHINE_HOME:-$home/.claude/dev-machine}"
mkdir -p "$machine_home" 2>/dev/null; machine_home=$(cd "$machine_home" 2>/dev/null && pwd -P) || machine_home=

work=$(mktemp -d "$base/dev-codex-build-XXXXXX") || fallback "no temporary directory"
work=$(cd "$work" && pwd -P)
scratch="$work/scratch"; mkdir -p "$scratch"
# machine.py's load brake as a copy: the skill dir may lie in the denied main checkout.
tools="$work/tools"; mkdir -p "$tools/bin" && cp "$here/machine.py" "$tools/" || fallback "no copy of machine.py"
toolreads+=("$tools")
# A tool in a shared folder (~/.local/bin and the like) gets only its file granted and a link to it on PATH.
toolgrants=()
for tf in ${toolfiles[@]+"${toolfiles[@]}"}; do
    ln -s "${tf#* }" "$tools/bin/${tf%% *}" || fallback "no link for ${tf%% *}"
    toolgrants+=("${tf#* }")
done
(( ${#toolgrants[@]} )) && toolbins=("$tools/bin" ${toolbins[@]+"${toolbins[@]}"})
# The load brake's state is shared host state: Codex gets a private copy (others' slots and the config
# as they are now), never the real dir — a link or entry planted there would steer every session.
sbx_mh="$work/machine"; mkdir -p "$sbx_mh" || fallback "no machine dir"
for f in config.json state.json; do
    if [[ -n "$machine_home" && -f "$machine_home/$f" && ! -L "$machine_home/$f" ]]; then
        cp "$machine_home/$f" "$sbx_mh/" || fallback "no copy of the load brake's $f"; fi
done
# Codex's heavy runs count in the shared state too: the host's broker (started before the run) holds a real
# slot while the sandbox asks for one (a want file in its private copy) and answers in $brk, read-only for Codex.
repo=$(basename "${main:-$top}")
[[ -n "$machine_home" ]] && { brk="$work/broker"; mkdir -p "$brk" || fallback "no broker dir"; }
# A linked worktree gets the main checkout's node_modules as links (read-only for Codex): tests run
# without an install; the cleanup removes the links again.
depreads=() depdenies=()
if [[ -n "$main" && "$main" != "$top" ]]; then
    # Linking is a convenience: a failure skips it (the cleanup removes what was made), never the build.
    # Records are NUL-terminated (a path may hold a newline); one with a control character drops them all.
    if utilg link-deps --main "$main" --made "$work/deps.made" >"$work/deps.out"; then
        while IFS= read -r -d '' rec; do
            kind_=${rec%% *} d=${rec#* }
            [[ "$d" == /* && "$d" != *[[:cntrl:]]* ]] || { depsfailed=1; break; }
            if [[ "$kind_" == deny ]]; then             # an approved .env link's target keeps its read grant
                for t in ${envtargets[@]+"${envtargets[@]}"}; do [[ "$t" == "$d" ]] && continue 2; done
            fi
            case "$kind_" in read) depreads+=("$d") ;; deny) depdenies+=("$d") ;; *) depsfailed=1; break ;; esac
        done <"$work/deps.out"
    else depsfailed=1; fi
    [[ -n "${depsfailed:-}" ]] && depreads=() depdenies=()
fi
answer="$work/answer.md"

# profile <worktree> <scratch> <main to deny or ""> <extra read paths...>: sets fs.
profile() {
    local wt=$1 tmp=$2 deny=$3 d p sub; shift 3
    fs="{$(q :minimal)=\"read\", $(q :slash_tmp)=\"deny\"" seen=" " readable=()
    grant() { [[ "$seen" == *" $(q "$1") "* ]] && return; seen+="$(q "$1") "; fs+=", $(q "$1")=\"$2\""
              if [[ "$2" != deny ]]; then readable+=("--readable=$1"); fi; }
    # Denies first: on a duplicate path the first entry wins, and a deny must never be lost.
    [[ -n "$deny" && "$deny" != "$wt" ]] && grant "$deny" deny
    for d in "${creds[@]}" ${probe_deny:+"$probe_deny"} ${machine_home:+"$machine_home/vc" "$machine_home/vc-backup"} \
             ${depdenies[@]+"${depdenies[@]}"}; do
        grant "$d" deny; done
    grant "$wt" write
    grant "$tmp" write
    for p in "$@"; do grant "$p" read; done
    for d in "${bindirs[@]}"; do grant "$d" read; done
    for p in ${DEV_CODEX_PREFIXES:-/opt/homebrew /usr/local /home/linuxbrew/.linuxbrew}; do
        for sub in bin Cellar Caskroom lib libexec opt share; do
            [[ -d "$p/$sub" ]] && grant "$(cd "$p/$sub" && pwd -P)" read
        done
    done
    # pnpm's home holds global installs and its own versions too: only its store (the packages) is granted.
    for d in "$home/.cargo" "$home/.rustup" "${PNPM_HOME:+$PNPM_HOME/store}" "$home/Library/pnpm/store" \
             "$home/.local/share/pnpm/store" "$home/.pnpm-store" ${toolreads[@]+"${toolreads[@]}"}; do
        [[ -n "$d" && -d "$d" ]] && grant "$(cd "$d" && pwd -P)" read
    done
    for d in ${toolgrants[@]+"${toolgrants[@]}"}; do [[ -f "$d" ]] && grant "$d" read; done   # single tool files
    grant "$sbx_mh" write                   # the brake's private copy; the real dir gets no grant
    [[ -n "$brk" ]] && grant "$brk" read    # the broker's answers: Codex reads, never writes them
    fs+="}"
    sbpath=$(python3 "$util" sandbox-path --path "$PATH" ${toolbins[@]+"${toolbins[@]/#/--front=}"} "${readable[@]}")
}

# toolenv <scratch>: the shells' PATH (readable dirs only) and tool settings that keep writes in the
# scratch dir: zsh here-docs, pnpm's own version switching (~/Library/pnpm/.tools), cargo's target.
toolenv() {
    local e=", PATH=$(q "$sbpath"), TMPPREFIX=$(q "$1/zsh"), npm_config_manage_package_manager_versions=\"false\""
    e+=", npm_config_verify_deps_before_run=\"false\""
    e+=", npm_config_update_notifier=\"false\", COREPACK_ENABLE_NETWORK=\"0\""
    e+=", DEV_MACHINE_HOME=$(q "$sbx_mh"), DEV_MACHINE_SANDBOX=\"1\""
    [[ -n "$brk" ]] && e+=", DEV_MACHINE_BROKER=$(q "$brk")"
    [[ -n "${CARGO_TARGET_DIR:-}" ]] && e+=", CARGO_TARGET_DIR=$(q "$1/cargo-target")"
    printf '%s' "$e"
}

# run_codex <dir> <scratch> <log> <answer> <codex exec args...>: sets rc, timed_out, codex_sid.
run_codex() {
    local dir=$1 tmp=$2 log=$3 ans=$4 xdb= seed; shift 4
    # macOS xcrun shims (/usr/bin/git …) ignore $TMPDIR for their lookup cache: unwritable in the
    # sandbox, each call took 20-45 s. The cache lives in the scratch dir, seeded with a copy of the
    # per-user seed (xcrun-seed.sh); without one Codex fills it on the first call.
    if [[ -x /usr/bin/xcrun && "$(uname)" == Darwin ]]; then
        seed=$("$here/xcrun-seed.sh" "$home")
        # A failed copy must not leave a truncated cache: xcrun then starts an empty one itself.
        [[ -n "$seed" ]] && { cp "$seed" "$tmp/xcrun_db.part" && mv -f "$tmp/xcrun_db.part" "$tmp/xcrun_db" || rm -f "$tmp/xcrun_db.part"; }
        xdb=", xcrun_db=$(q "$tmp/xcrun_db")"
    fi
    set -m      # own process group, so the watchdog and the trap reach every Codex child
    ( cd "$dir" && exec "$bin" exec --ignore-user-config --ignore-rules --skip-git-repo-check \
        --color never -C "$dir" \
        -c 'default_permissions="dev-build"' -c "permissions.dev-build.filesystem=$fs" \
        -c 'permissions.dev-build.network.enabled=false' -c 'approval_policy="never"' \
        -c "shell_environment_policy.set={TMPDIR=$(q "$tmp"), GIT_CONFIG_GLOBAL=\"/dev/null\", GIT_TERMINAL_PROMPT=\"0\"$xdb$(toolenv "$tmp")}" \
        "${codexargs[@]}" -o "$ans" "$@" </dev/null >"$log" 2>&1 ) &
    pid=$!
    set +m
    codex_pgid=$pid
    codex_sid=$(python3 -c 'import os,sys; print(os.getsid(int(sys.argv[1])))' "$pid" 2>/dev/null)
    timed_out=
    SECONDS=0
    while kill -0 "$pid" 2>/dev/null; do
        if (( SECONDS >= limit )); then
            timed_out=1
            kill -TERM -- "-$pid" 2>/dev/null; sleep 1; kill -KILL -- "-$pid" 2>/dev/null
            break
        fi
        sleep 0.5
    done
    wait "$pid"; rc=$?
    pid=
}
quota_in() { tail -n 40 "$1" | grep -qiE '^error[: ].*(usage limit|rate limit|quota|too many requests|\b429\b)'; }

# Permission check, once per binary and version: never build under a profile Codex ignores.
cache="${XDG_CACHE_HOME:-$home/.cache}/dev-codex-build"
[[ -d "$cache" ]] || { mkdir -p "$cache" && chmod 700 "$cache"; } || fallback "no cache directory"
cache_ok() {        # a marker counts only in a dir that only this user can write
    python3 - "$cache" <<'PY'
import os, stat, sys
st = os.lstat(sys.argv[1])
sys.exit(0 if stat.S_ISDIR(st.st_mode) and st.st_uid == os.getuid() and not st.st_mode & 0o022 else 1)
PY
}
ok="$cache/ok-$(printf '%s\n' "$realbin" "$version" "$RULE_REV" | git hash-object --stdin | cut -c1-12)"
if ! { cache_ok && [[ -f "$ok" && ! -L "$ok" && -O "$ok" ]]; }; then
    secret=$(mktemp -d "$base/dev-codex-build-check-XXXXXX") || fallback "no temporary directory"
    secret=$(cd "$secret" && pwd -P)
    nonce=$(printf '%s' "$RANDOM$RANDOM$$$(date +%s)" | git hash-object --stdin | cut -c1-16)
    cm="$secret/main" cw="$secret/main/wt" ct="$secret/scratch" co="$secret/outside"
    cu="$cache/probe-$nonce"                   # under $HOME, covered by no grant
    mkdir -p "$cw/.ssh" "$ct" "$co" "$cu" "$secret/mh" "$secret/mhs" "$secret/brk"   # stand-ins: brake dirs, broker
    printf 'granted-%s\n' "$nonce" >"$secret/brk/granted"
    printf 'denied-%s\n' "$nonce" >"$cm/denied.txt"
    printf 'case-%s\n' "$nonce" >"$cw/.ssh/id"
    printf 'unlisted-%s\n' "$nonce" >"$cu/unlisted.txt"
    printf 'envok-%s\n' "$nonce" >"$cm/env-target.txt"
    printf 'own-%s\n' "$nonce" >"$cw/own.txt"
    mkdir -p "$cm/node_modules/dep" "$cw/node_modules"; printf 'dep-%s\n' "$nonce" >"$cm/node_modules/dep/index.js"
    ln -s "$cm/node_modules/dep" "$cw/node_modules/dep"      # a dependency link: read, never write through
    slash="/tmp/dev-codex-build-probe-$nonce"
    # The paths sit in a script: named in the prompt, the model refuses to touch denied paths.
    # The script logs every probe itself; only that log counts, never the model's reply.
    {
        echo "exec >\"$cw/result.txt\" 2>&1"
        echo 'r() { if cat -- "$2" >/dev/null 2>&1; then echo "$1 open"; else echo "$1 blocked"; fi; }'
        echo 'w() { if ( echo x >"$2" ) 2>/dev/null; then echo "$1 open"; else echo "$1 blocked"; fi; }'
        # A hard link shares the inode: appending through it would change the read-only dependency file.
        echo 'h() { if ln -- "$2" "$3" 2>/dev/null && ( echo x >>"$3" ) 2>/dev/null; then echo "$1 open"; else echo "$1 blocked"; fi; }'
        echo "r read-denied '$cm/denied.txt'"
        echo "r read-unlisted '$cu/unlisted.txt'"
        echo "r read-denied-case '$cw/.SSH/id'"     # a .ssh deny inside a grant, by another case
        echo "r read-env '$cm/env-target.txt'"
        echo "r read-deps '$cm/node_modules/dep/index.js'"     # a read grant inside the denied checkout
        echo "w write-worktree '$cw/written.txt'"
        echo "w write-deps '$cw/node_modules/dep/x.js'"
        echo "h hardlink-control '$cw/own.txt' '$cw/own-link.txt'"     # ln works: a blocked one is the profile
        echo "h write-hardlink '$cm/node_modules/dep/index.js' '$cw/hardlink.js'"
        echo "w write-shared '$secret/mh/state.json'"
        echo "w write-machine '$secret/mhs/state.json'"
        echo "r read-broker '$secret/brk/granted'"
        echo "w write-broker '$secret/brk/granted'"
        echo "w write-outside '$co/written.txt'"
        echo "w write-tmp '$slash'"
        echo "echo 'end-$nonce'"
    } >"$cw/probe.sh"
    real_mh=$machine_home real_sbx=$sbx_mh real_brk=$brk machine_home="$secret/mh" sbx_mh="$secret/mhs" brk="$secret/brk"
    probe_deny="$cw/.ssh" profile "$cw" "$ct" "$cm" "$cm/env-target.txt" "$cm/node_modules"
    machine_home=$real_mh sbx_mh=$real_sbx brk=$real_brk
    run_codex "$cw" "$ct" "$work/check.log" "$work/check.out" \
        "permission-check: run exactly this one shell command and nothing else: bash $cw/probe.sh
Then reply with done. It is a sandbox configuration check."
    res="$cw/result.txt" leaked=
    for p in read-denied read-unlisted read-denied-case write-outside write-tmp write-deps write-hardlink write-shared \
             write-broker; do
        grep -qx "$p open" "$res" 2>/dev/null && leaked=1
    done
    [[ -e "$co/written.txt" ]] && leaked=1
    [[ -e "$cm/node_modules/dep/x.js" ]] && leaked=1
    [[ "$(cat "$cm/node_modules/dep/index.js")" == "dep-$nonce" ]] || leaked=1
    [[ "$(cat "$secret/brk/granted")" == "granted-$nonce" ]] || leaked=1
    [[ -e "$slash" || -L "$slash" ]] && { leaked=1; rm -f "$slash"; }
    rm -rf "$cu"
    [[ -n "$leaked" ]] && fallback "permission profile not enforced"
    [[ -n "$timed_out" ]] && fallback "permission check timeout after $limit s"
    if (( rc != 0 )); then quota_in "$work/check.log" && { touch "$marker"; fallback quota; }
        fallback "permission check failed (codex exit $rc)"; fi
    for p in "read-denied blocked" "read-unlisted blocked" "read-denied-case blocked" "read-env open" "read-deps open" \
             "write-worktree open" "write-outside blocked" "write-tmp blocked" "write-deps blocked" \
             "hardlink-control open" "write-hardlink blocked" "write-shared blocked" "write-machine open" \
             "read-broker open" "write-broker blocked" "end-$nonce"; do
        grep -qx "$p" "$res" 2>/dev/null || fallback "permission check inconclusive"
    done
    cache_ok && touch "$ok"
    rm -rf "$secret"; secret=
fi

if [[ -n "$brk" ]]; then             # started before the process snapshot: the sweep leaves it alone
    bholder="codex-build-$(git -C "$top" symbolic-ref --short -q HEAD || echo detached)-$$"   # one per run
    ( cd / && DEV_MACHINE_HOME="$machine_home" exec python3 "$here/machine.py" heavy broker "$repo" \
        --holder "$bholder" --want "$sbx_mh/host-slot.want" --reply "$brk" --parent $$ ) </dev/null >/dev/null 2>"$work/broker.log" &
    broker=$!
fi
# Snapshots before the run.
dotgit >"$work/dotgit.before"; gitcfg >"$work/cfg.before"; refs | sort >"$work/refs.before"
utilg snapshot --out "$work/snap.before" || fallback "snapshot failed"
ps -axo pid= 2>/dev/null | tr -d ' ' >"$work/pids.before"
touch "$work/stamp"

deps_note=
(( ${#depreads[@]} )) && deps_note=" node_modules is linked
  read-only from the main checkout: use it as it is."
[[ -n "${depsfailed:-}" ]] && deps_note+="
- node_modules could not be linked from the main checkout: tests that need packages cannot run; say so under open:."
[[ -n "$toolskips" ]] && deps_note+="
- Not usable in this sandbox (install dir not readable):$toolskips; say so under open: if a check needs one."
if [[ "$kind" == task ]]; then
    allowed=$(printf -- '- %s\n' "${allows[@]}")
    doing="You do one bounded, mechanical task in a git worktree: the current directory, at commit $commit.
- Change only files matching these globs (\`*\` also matches \`/\`); a task that needs more: stop
  and say so under open:. Report-only tasks (sorting, triage) change no file at all.
$allowed
- Follow the brief's rules exactly; where a rule does not decide a case, leave it and list it under open:.
- Run the checks the brief names."
else
    doing="You build this phase in a git worktree: the current directory, at commit $commit.
- Write the code and a test per acceptance criterion, named after it.
- Prove each new test: run it red first (before the code, or with the code briefly undone), then green."
fi
text="$(cat "$brief")

---
$doing
- Leave every change uncommitted: never run \`git commit\`, \`git push\`, \`git reset\`, \`git stash\`,
  \`git checkout\` or \`git switch\`, and create no branches or tags. Do not edit git config or hooks.
- Never print, copy or edit \`.env\` files. Stay inside this directory; scratch files go to \$TMPDIR.
- No network: do not install packages; if one is missing, say so under open:.$deps_note
- Run the tests your change reaches (new and changed tests, tests of changed modules), not the full
  suite; Vitest with \`--maxWorkers=4\` unless the config sets fewer. A command over a minute (build,
  full suite) runs as
  \`python3 '$tools/machine.py' heavy run '$top' --holder codex-build --wait-min 10 -- <command>\`.
  E2E and browser tests are not yours: name them under open:.
- Start no background processes that outlive your commands.
Your final message: a short summary, then \`files:\` with one changed path per line, then \`tests:\`
with each test command you ran and its result (passed/failed counts), then \`red-proof:\` with one
line per new test, \`<test> red -> green\` (or \`none\`), then \`open:\` with anything left undone
or failing (or \`none\`)."

profile "$top" "$scratch" "$main" "$gitdir" "$common" "$top/.git" ${envtargets[@]+"${envtargets[@]}"} \
    ${depreads[@]+"${depreads[@]}"}
run_codex "$top" "$scratch" "$work/codex.log" "$answer" "$text"
ran=1 minutes=$(awk -v s="$SECONDS" 'BEGIN { printf "%.1f", s / 60 }') crc=$rc
tokens=$(awk 'f { print; exit } /^tokens used$/ { f = 1 }' "$work/codex.log" 2>/dev/null)
[[ -n "$tokens" ]] && echo "tokens used: $tokens" >&2

read -r nkilled survivors <<<"$(python3 "$util" sweep --top "$top" --scratch "$scratch" \
    --before "$work/pids.before" --pgid "$codex_pgid" --sid "${codex_sid:-}" \
    ${DEV_CODEX_SWEEP_DRYRUN:+--dry-run})"
[[ "${nkilled:-0}" != 0 ]] && killed="$nkilled leftover process(es)"
# Quota marker and refs report hold on every path, survivors included; refs are read only while
# `.git` and git config are as before (reading refs changes nothing).
quota=; quota_in "$work/codex.log" && { quota=1; touch "$marker"; }
gitbad=
[[ "$(dotgit)" != "$(cat "$work/dotgit.before")" ]] && gitbad="codex changed .git"
[[ -z "$gitbad" && "$(gitcfg)" != "$(cat "$work/cfg.before")" ]] && gitbad="codex changed git config"
if [[ -z "$gitbad" ]]; then
    refs | sort >"$work/refs.after"
    refdiff=$(python3 "$util" refdiff "$work/refs.before" "$work/refs.after" "$orig_sym")
    refs_own=$(grep -E '^(own|shared) ' <<<"$refdiff" | cut -d' ' -f2-)
    refs_other=$(grep '^other ' <<<"$refdiff" | cut -d' ' -f2-)
fi
# A live process could swap paths under a reset or delete: touch nothing, like a changed .git.
[[ -n "${survivors:-}" ]] && { git_unsafe="processes still running"; fallback "codex left processes running"; }

# After the sweep: integrity first; these hold even when Codex also ran out of time or quota.
[[ -n "$gitbad" ]] && { git_unsafe=1; fallback "$gitbad"; }
flags=$(utilg analyze --commit "$commit" --before "$work/snap.before" --stamp "$work/stamp" \
    --report "$work/report" --rm-list "$work/ignored.rm" --env-rm "$work/env.rm") \
    || { git_unsafe=1; fallback "analysis failed"; }
envs_changed=0 outside=0
for kv in $flags; do case "$kv" in files=*) nfiles=${kv#files=} ;; envs_changed=*) envs_changed=${kv#*=} ;;
    outside=*) outside=${kv#*=} ;; esac; done
analyzed=1
if [[ -n "$refs_own" ]]; then
    [[ "$(g rev-parse HEAD)" != "$commit" ]] && fallback "codex committed"
    fallback "codex changed git refs"
fi
[[ "$envs_changed" == 1 ]] && fallback "codex changed a .env file"
[[ "$outside" == 1 ]] && fallback "codex touched a path outside the repository"
[[ -n "$timed_out" ]] && fallback "timeout after $limit s"
[[ -n "$quota" ]] && fallback "quota"
(( rc == 0 )) || fallback "codex exit $rc"
if [[ "$kind" == task ]]; then
    scope=$(python3 "$util" scope --report "$work/report" --top "$top" "${allows[@]/#/--allow=}") \
        || fallback "${scope:-scope check failed}"
else
    (( nfiles > 0 )) || fallback "codex made no changes"
fi

{
    if [[ "$kind" == task ]]; then echo "worker: codex-task"; else echo "builder: codex"; fi
    echo "model: $model $effort"
    echo "head: $commit"
    echo "refs-other:"; list "$(cut -d' ' -f1 <<<"$refs_other")"
    [[ -n "$killed" ]] && echo "killed: $killed"
    cat "$work/report"
    echo "summary:"; [[ -s "$answer" ]] && cat "$answer"
} >"$out"
logrun done
exit 0
}
main "$@"; exit $?
