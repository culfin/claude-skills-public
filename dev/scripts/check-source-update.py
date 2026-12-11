#!/usr/bin/env python3
"""Deterministic pre-check of a new version of a source /dev references (contract: sources.md).

Compares an old and a new tree of one source and reports what a reviewer must look at:
read paths that vanished, changed invocation switches in front matter, new or changed hooks
(JSON entries, YAML/front-matter declarations), settings writes, pipe-to-shell and install steps in
any text file, network calls in scripts, new or retargeted symlinks, a changed licence, and read
files that more than doubled. Read-only: no network, no writes. A source under $DEV_STACK_DIR is
scanned only where /dev reads it: the folders of its stack/INDEX.md read paths and its other
read paths; every other source is scanned as a whole tree. A row whose `builds` column (6th, optional)
names what /dev builds from the source reports a hook or install finding outside the read and build
paths and every file they name as not-used-by-dev (used_parts) — never a settings or pipe-to-shell
finding, and nothing at all once a built Rust file is new or changed (built_code_changed).

Usage: check-source-update.py --source <id> --old <dir> --new <dir> [--contract sources.md]
Prints {"source", "deterministic": "ok|findings", "findings": [{"kind", "detail"}]} as JSON.

       check-source-update.py --validate-entry <queue file> [--contract sources.md]
Validates one update-queue entry (format: the separate dev-updates skill) and prints {"file", "valid", "errors", "argv"};
"argv" is the only command /dev updates may run for it (null = do not offer Apply).

       check-source-update.py --list-sources [--contract sources.md]
Prints one line per source: id<TAB>kind<TAB>location. No rows is an error, never an empty list.
A location may start with $DEV_DESIGN_DIR (default ~/.claude/dev-design) or $DEV_STACK_DIR
(default ~/.claude/dev-stack); it is printed as written, the caller expands it.

       check-source-update.py --scope --source <id> [--old <dir>] [--new <dir>] [--contract sources.md]
Prints the scanned repo-relative paths of a scoped source, one per line, so a caller can limit its
own diff to them: the read folders, single read files, and root licence names — always the fixed
list LICENSE_NAMES, plus the real licence file names of the trees given with --old/--new. Prints
nothing for a source that is scanned as a whole tree. A caller may treat a candidate that is
unchanged inside these paths as unchanged — but must NOT skip the check when the candidate has
a symlink inside them (the check reports every such link, changed or not).

       check-source-update.py --hold-kinds
Prints the finding kinds that always hold an update for the user's decision, one per line.
Every other kind (frontmatter-switch-changed, new-network-access, size-jump, outside-claude-code =
a hook or install step only in another harness's docs or manifests, not-used-by-dev = a hold-kind
pattern only in files /dev neither reads nor builds) is input for the review.

Exit 0 whenever the check ran (findings or not, valid or not), 2 on a usage error.
"""
import argparse
import bisect
import fnmatch
import hashlib
import importlib.util
import json
import os
import re
import shutil
import sys
import unicodedata
from pathlib import Path
try:
    import tomllib
except ImportError:   # Python < 3.11: no Cargo.toml is understood, nothing counts as unused
    pass

DEV = Path(__file__).resolve().parents[1]
SWITCHES = ('disable-model-invocation', 'user-invocable', 'allowed-tools')
SCRIPT_EXT = {'.sh', '.bash', '.zsh', '.py', '.js', '.mjs', '.cjs', '.ts', '.ps1', '.rb'}
# Read as text by a shell, a parser or an agent — scanned even when they contain a NUL byte.
TEXT_EXT = {'', '.json', '.md', '.mdx', '.txt', '.yaml', '.yml', '.toml', '.cfg', '.ini', '.mk'}
# Only .git is skipped (candidates come from git archive and have none). No other directory is
# exempt: a hook under dist/ or node_modules/ is still a hook.
SKIP_DIRS = {'.git'}
MAX_BYTES = 1_000_000  # larger scannable files are not read; if changed -> scan-incomplete
HOOK_EVENTS = r'(PreToolUse|PostToolUse|SessionStart|SessionEnd|UserPromptSubmit|Stop|SubagentStop|PreCompact|Notification)'
# kind -> (regex, where): "scripts" = scripts + JSON; "all" = every non-binary text file, whatever
# its extension (Markdown, YAML, Makefile, ...). Regexes are applied line by line.
# new-hook in a JSON file that parses is decided by _hook_entries; the regex is the fallback and
# also catches unquoted YAML / front-matter declarations (`hooks:` or `PreToolUse:` at line start).
PATTERNS = {
    'new-hook': (re.compile(r'"hooks"\s*:|"' + HOOK_EVENTS + r'"\s*:|\bhooks\s+on\b'
                            r'|^\s*(-\s*)?hooks\s*:|^\s*(-\s*)?' + HOOK_EVENTS + r'\s*:'), 'all'),
    'new-settings-json': (re.compile(r'settings(\.local)?\.json'), 'all'),
    'new-pipe-to-shell': (re.compile(r'\b(curl|wget|iwr|Invoke-WebRequest)\b[^\n|]*\|\s*(sudo\s+)?(ba|z|da)?sh\b'), 'all'),
    'new-install-step': (re.compile(r'\bnpx\s+[^\n`]*\binstall\b|\bnpm\s+(i|install)\s+(-g|--global)\b|\bplugin\s+install\b'), 'all'),
    'new-network-access': (re.compile(r'\b(curl|wget|Invoke-WebRequest)\b|\bfetch\(\s*[\'"`]https?://|\brequests\.(get|post|put)\(|\burllib\.request\b'), 'scripts'),
}
APPLIER = 'dev-updates-apply'
QUEUE_KINDS = {'git', 'plugin', 'agents-skill'}
# Findings that hold an update whatever the review agent says (--hold-kinds).
HOLD_KINDS = ('missing-read-path', 'new-hook', 'new-settings-json', 'new-pipe-to-shell',
              'new-install-step', 'license-changed', 'scan-incomplete', 'symlink')
SAFE_TOKEN = re.compile(r'^[A-Za-z0-9][A-Za-z0-9._+-]*$')  # source and new: no leading '-', no '/', no space
VERDICTS = {'fits', 'unclear', 'conflict'}
ENTRY_FIELDS = {'source': str, 'kind': str, 'old': str, 'new': str, 'verdict': str, 'reasons': list,
                'deterministic_findings': list, 'diff_summary': str, 'created': str, 'apply': list}
LICENSE_RE = re.compile(r'^(UN)?(LICEN[CS]E|COPYING)([-._]\w+)*$', re.I)  # also LICENSE-MIT, UNLICENSE
# new-hook / new-install-step in another harness's docs or manifests: reported as outside-claude-code
# (not a hold kind) only if nothing Claude Code runs in the new tree refers to the file. Fail-closed:
# any doubt (unparsable or unknown reference structure, unsafe path, symlink) keeps the hold kind.
OUTSIDE_KIND, DEMOTABLE = 'outside-claude-code', ('new-hook', 'new-install-step')
# A row that declares `builds`: a pattern finding outside what /dev reads or builds (used_parts) is
# reported as not-used-by-dev (not a hold kind). Fail-closed like outside-claude-code.
UNUSED_KIND = 'not-used-by-dev'
UNUSED_DEMOTABLE = ('new-hook', 'new-install-step')   # never settings or pipe-to-shell: built code can compose a path at runtime
LITERAL_RE = re.compile(r'"((?:[^"\\\n]|\\.)*)"')
TOML_LITERAL_RE = re.compile(r'"((?:[^"\\\n]|\\.)*)"|\'([^\'\n]*)\'')
QUOTED_RE = re.compile(r'"([^"\n]*)"|\'([^\'\n]*)\'|`([^`\n]*)`|\]\(\s*<?([^)\s>]+)')   # a script or a read file
PATH_TOKEN_RE = re.compile(r'[\w.~$@+-]*(?:/[\w.~$@+-]+)+/?')   # a bare path with a folder in it
GUARD_RE = re.compile(r'(?:(?:starts_with|ends_with|contains|strip_prefix|strip_suffix|startsWith|endsWith|includes)\s*\(\s*|[!=]=\s*)$')   # a test, not a path
INCLUDE_RE = re.compile(r'(?:\binclude(?:_str|_bytes)?\s*!\s*[(\[{]\s*(?:concat\s*!\s*[(\[{]\s*)?|#\s*!?\s*\[\s*path\s*=\s*)$')
GLOB_PATH_RE = re.compile(r'[\w./*?\[\]{},!-]+')   # a wildcard literal shaped like a path glob, not a regex or format string
CODE_INCLUDE_RE = re.compile(r'(?:\binclude\s*!\s*[(\[{]\s*(?:concat\s*!\s*[(\[{]\s*)?|#\s*!?\s*\[\s*path\s*=\s*)$')   # Rust code
INCLUDE_MACRO_RE = re.compile(r'\binclude(?:_str|_bytes)?\s*!\s*[(\[{]')
MOD_RE = re.compile(r'\bmod\s+(?:r#)?([A-Za-z_]\w*)\s*;')
STRINGIFY_RE = re.compile(r'\bstringify\s*!\s*[(\[{]\s*([^()\[\]{}"\\]*?)\s*[)\]}]')
PIECE_RE = re.compile(r'"(?P<lit>(?:[^"\\]|\\.)*)"|(?P<env>env\s*!\s*[(\[{]\s*"CARGO_MANIFEST_DIR"\s*[)\]}])|(?P<other>[^\s,]+)')
IDENT_RE = re.compile(r'[A-Za-z_][A-Za-z0-9_]*')
CHAR_RE = re.compile(r"'(?:\\(?:x[0-9a-fA-F]{2}|u\{[0-9a-fA-F_]{1,8}\}|.)|[^'\\\n])'")
RUST_ESCAPES = {'n': '\n', 't': '\t', 'r': '\r', '0': '\0'}
# What a Cargo config or toolchain file may hold for its tree to be bounded; anything else (linker,
# runner, rustflags, rustc wrappers, credential providers, a toolchain path, ...) can run code.
CARGO_CONFIG_KEYS = {'alias': None, 'env': None, 'term': None, 'cargo-new': None, 'future-incompat-report': None,
                     'build': {'jobs', 'target', 'target-dir', 'incremental', 'dep-info-basedir', 'pipelining'}}
TOOLCHAIN_KEYS = {'channel', 'components', 'targets', 'profile'}
# [env] keys a Cargo config may set: they steer no compiler, linker or build script. Anything else (CC, *_DIR,
# RUSTFLAGS, ...) can change what runs at build time. IMPECCABLE_MAX_CONCURRENT_BROWSERS: the detector's test browser limit.
ENV_ALLOWED = {'RUST_BACKTRACE', 'RUST_LIB_BACKTRACE', 'RUST_LOG', 'NO_COLOR', 'IMPECCABLE_MAX_CONCURRENT_BROWSERS'}
HARNESS_DIRS = {'.codex-plugin', '.cursor-plugin', '.opencode', '.kimi-plugin', '.muse-plugin',
                '.hermes-plugin', '.devin-plugin', '.antigravity-plugin'}
NOTES_RE = re.compile(r'^(RELEASE[-_]?NOTES|CHANGELOG)([-._][\w.-]*)?$', re.I)   # root level only
# What Claude Code loads from a plugin tree: every text file there may name a file it runs.
CC_DIRS, CC_FILES = ('skills', 'hooks', 'commands', 'agents', 'output-styles', '.claude-plugin'), \
    ('.mcp.json', '.lsp.json', 'settings.json')
META_KEYS = {'name', 'version', 'description', 'author', 'owner', 'homepage', 'repository', 'license',
             'keywords', 'category', 'tags', 'strict', 'metadata', '$schema'}


class UsageError(Exception):
    pass


def _rows(contract):
    for line in Path(contract).read_text().splitlines():
        if line.startswith('|') and not line.startswith('|---'):
            cells = [c.strip() for c in line.strip().strip('|').split('|')]
            if len(cells) >= 4 and cells[0] != 'id':
                yield cells


def source_ids(contract):
    return [cells[0] for cells in _rows(contract)]


# Reference in the `reads` column -> the variable its rows are rooted in. The index lives in /dev;
# every row of it under `$VAR/<id>/` is a read path of source <id>.
INDEXES = {'design/INDEX.md': '$DEV_DESIGN_DIR', 'stack/INDEX.md': '$DEV_STACK_DIR'}


HOME_DEFAULTS = {'$DEV_DESIGN_DIR': '~/.claude/dev-design', '$DEV_STACK_DIR': '~/.claude/dev-stack'}
# Root file names --scope always prints for a scoped source (LICENSE_RE matches more; pass
# --old/--new to get the real names of those trees as well).
LICENSE_NAMES = ('LICENSE', 'LICENSE.md', 'LICENSE.txt', 'LICENCE', 'LICENCE.md', 'LICENCE.txt',
                 'COPYING', 'COPYING.md', 'COPYING.txt')


def _safe_rel(rel, where):
    """A read path stays inside the source: no '..', no leading '/', no empty or '.' segment."""
    if not rel or rel.startswith('/') or any(seg in ('', '.', '..') for seg in rel.split('/')):
        raise UsageError(f'unsafe read path {rel!r} in {where}')
    return rel


def _index_paths(source, contract, reference='design/INDEX.md'):
    """Read paths of `source` listed in an index. Every mention of the source's root in the raw
    text must be a backticked `$VAR/<id>/<path>` token — another spelling (no backticks, ${VAR},
    "$VAR"/…, the home default with ~ or $HOME) would be dropped silently and is a usage error instead."""
    index = Path(contract).parent / reference
    var = INDEXES[reference]
    prefix = f'{var}/{source}/'
    text = index.read_text()
    paths = []
    for token in re.findall(r'`([^`]+)`', text):
        if token.startswith(prefix):
            paths.append(_safe_rel(token[len(prefix):].split('#')[0], reference))
    home = r'(?:~|\$HOME|\$\{HOME\})' + re.escape(HOME_DEFAULTS[var][1:])
    spellings = (re.escape(var), r'\$\{' + var[1:] + r'\}', home)
    raw = re.findall(r'(?:' + '|'.join(spellings) + r')"?/' + re.escape(source) + r'/[^\s`|)]*', text)
    if len(raw) != len(paths) or any(not r.startswith(prefix) for r in raw):
        raise UsageError(f'{reference}: {len(raw)} mention(s) of {prefix}… but {len(paths)} backticked '
                         f'`{prefix}<path>` token(s) — write every path exactly that way')
    return paths


def _superpowers_paths(contract):
    script = Path(contract).parent / 'scripts/check-superpowers.py'
    spec = importlib.util.spec_from_file_location('check_superpowers', script)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod.required_paths()


def read_paths(source, contract):
    """Paths relative to the source root that /dev reads; references are resolved, not copied."""
    for cells in _rows(contract):
        if cells[0] != source:
            continue
        paths = []
        for token in re.findall(r'`([^`]+)`', cells[3]):
            if token in INDEXES:
                paths += _index_paths(source, contract, token)
            elif token == 'scripts/check-superpowers.py':
                paths += _superpowers_paths(contract)
            else:
                paths.append(_safe_rel(token, contract))
        return list(dict.fromkeys(paths))
    raise UsageError(f'unknown source {source!r} in {contract}')


def scan_scope(source, contract):
    """None = scan the whole tree. For a source located under $DEV_STACK_DIR: (folders, files) —
    the folder of every read path taken from stack/INDEX.md (the skill folder, recursively) plus
    the other read paths as single files. Nothing else in such a checkout is read or executed."""
    for cells in _rows(contract):
        if cells[0] != source:
            continue
        if not cells[2].strip('`').startswith(INDEXES['stack/INDEX.md'] + '/'):
            return None
        folders, files = set(), set()
        for token in re.findall(r'`([^`]+)`', cells[3]):
            if token == 'stack/INDEX.md':
                folders.update(Path(p).parent.as_posix() for p in _index_paths(source, contract, token))
            elif token not in INDEXES and token != 'scripts/check-superpowers.py':
                files.add(_safe_rel(token, contract))
        return folders, files
    raise UsageError(f'unknown source {source!r} in {contract}')


def _in_scope(rel, scope, link=False):
    if scope is None:
        return True
    folders, files = scope
    if rel in files or any(f == '.' or rel == f or rel.startswith(f + '/') for f in folders):
        return True
    if '/' not in rel and LICENSE_RE.match(rel):
        return True
    # a symlinked ancestor of a scoped folder or file redirects everything read below it
    return link and any(t.startswith(rel + '/') for t in folders | files)


def scope_paths(source, contract, trees=()):
    """What --scope prints: read folders, single read files, then root licence names (the fixed
    LICENSE_NAMES plus whatever LICENSE_RE matches at the root of the given trees). [] = whole tree."""
    scope = scan_scope(source, contract)
    if scope is None:
        return []
    names = list(LICENSE_NAMES)
    for tree in trees:
        names += sorted(p.name for p in Path(tree).iterdir() if LICENSE_RE.match(p.name) and not p.is_dir())
    return list(dict.fromkeys(sorted(scope[0]) + sorted(scope[1]) + names))


def _exists_exact(root, rel):
    """rel exists under root with exactly this spelling (a case-insensitive file system would
    otherwise accept SKILL.md for skill.md)."""
    here = Path(root)
    for seg in rel.split('/'):
        try:
            if seg not in os.listdir(here):
                return False
        except OSError:
            return False
        here = here / seg
    return True


def _walk(root):
    """(regular files, symlinks) under root as {rel: path}; symlinks are never followed."""
    files, links = {}, {}
    for base, dirs, names in os.walk(root, followlinks=False):
        dirs[:] = sorted(d for d in dirs if d not in SKIP_DIRS)
        for name in sorted(dirs + names):
            p = Path(base) / name
            rel = p.relative_to(root).as_posix()
            if p.is_symlink():
                links[rel] = p
            elif p.is_file():
                files[rel] = p
        dirs[:] = [d for d in dirs if not (Path(base) / d).is_symlink()]
    return files, links


def _is_binary(path):
    try:
        with open(path, 'rb') as fh:
            return b'\0' in fh.read(8192)
    except OSError:
        return False


def _is_script(rel, path):
    if Path(rel).suffix in SCRIPT_EXT:
        return True
    try:
        with open(path, 'rb') as fh:
            return fh.read(2) == b'#!'
    except OSError:
        return False


def _text(path):
    try:
        return path.read_text(errors='replace')
    except OSError:
        return ''


def _front_matter(text):
    if not text.startswith('---'):
        return {}
    lines = text.splitlines()[1:]
    data, key = {}, None
    for line in lines:
        if line.strip() == '---':
            break
        match = re.match(r'^([A-Za-z0-9_-]+):\s*(.*)$', line)
        if match:
            key = match.group(1)
            data[key] = match.group(2).strip()
        elif key and line.strip():
            data[key] = (data[key] + ' ' + line.strip()).strip()
    return data


def _hook_entries(data):
    """Every hook entry in a parsed JSON document as (event, matcher, hook) strings, at any depth."""
    entries = set()
    def walk(node):
        if isinstance(node, dict):
            for key, value in node.items():
                if key == 'hooks' and isinstance(value, dict):
                    for event, groups in value.items():
                        for group in groups if isinstance(groups, list) else [groups]:
                            inner = group.get('hooks') if isinstance(group, dict) else None
                            matcher = group.get('matcher') if isinstance(group, dict) else None
                            for hook in inner if isinstance(inner, list) else [group]:
                                entries.add((str(event), json.dumps(matcher),
                                             json.dumps(hook, sort_keys=True)))
                elif key == 'hooks' and value:
                    entries.add(('<reference>', '', json.dumps(value, sort_keys=True)))
                else:
                    walk(value)
        elif isinstance(node, list):
            for item in node:
                walk(item)
    walk(data)
    return entries


def _scan(root, scope=None):
    """Matching lines per (kind, file), hook entries per JSON file, text files too large to scan,
    and symlinks with their targets. Every file is scanned, whatever its extension; only binary
    files that are neither scripts nor text by extension are left out. With a scope (scan_scope)
    only files and links inside it are looked at."""
    counts, hooks, oversize = {}, {}, {}
    files, links = _walk(root)
    targets = {rel: os.readlink(path) for rel, path in links.items() if _in_scope(rel, scope, link=True)}
    for rel, path in files.items():
        if not _in_scope(rel, scope):
            continue
        script, is_json = _is_script(rel, path), rel.endswith('.json')
        # A NUL byte must not hide a script or a text file: sh still runs it, an agent still reads it.
        if _is_binary(path) and not (script or Path(rel).suffix.lower() in TEXT_EXT):
            continue
        if path.stat().st_size > MAX_BYTES:
            oversize[rel] = path
            continue
        text = _text(path)
        parsed = False
        if is_json:
            try:
                hooks[rel] = _hook_entries(json.loads(text))
                parsed = True
            except ValueError:
                pass
        for kind, (regex, where) in PATTERNS.items():
            if kind == 'new-hook' and parsed:
                continue
            if where == 'scripts' and not (script or is_json):
                continue
            lines = {' '.join(line.split()) for line in text.splitlines() if regex.search(line)}
            if lines:
                counts[(kind, rel)] = lines
    return counts, hooks, oversize, targets


def _json_strings(node, skip=()):
    if isinstance(node, str):
        yield node
    elif isinstance(node, list):
        for item in node:
            yield from _json_strings(item)
    elif isinstance(node, dict):
        for key, value in node.items():
            if key not in skip:
                yield from _json_strings(value)


def _valid_hooks_file(data):
    """hooks/hooks.json in the one shape Claude Code documents; anything else is not understood."""
    hooks = data.get('hooks') if isinstance(data, dict) else None
    return isinstance(hooks, dict) and all(
        isinstance(groups, list) and all(isinstance(g, dict) and isinstance(g.get('hooks'), list)
                                         and all(isinstance(h, dict) for h in g['hooks']) for g in groups)
        for groups in hooks.values())


def _path_refs(strings):
    """Repo-relative, case-folded paths named in config strings; None if one points outside the tree."""
    refs = set()
    for string in strings:
        string = re.sub(r'\$\{?CLAUDE_PLUGIN_ROOT\}?', '.', string)
        for token in re.split(r'[\s"\'`;&|()<>=,]+', string):
            if not token or '://' in token or token[0] in '/~$':
                continue
            norm = os.path.normpath(token.replace('\\', '/')).casefold()
            if norm == '..' or norm.startswith('../'):
                return None
            refs.add(norm)
    return refs


def claude_code_refs(root):
    """(paths, texts) that Claude Code runs or reads in the tree at root, or None when they cannot be
    read reliably: paths = case-folded repo-relative paths named by hooks/hooks.json,
    .claude-plugin/plugin.json and marketplace.json (component keys) and by symlink targets; texts =
    (is_script, case-folded text) of every file Claude Code loads (CC_DIRS, CC_FILES)."""
    root = Path(root)
    strings, sources = [], []
    for rel in ('hooks/hooks.json', '.claude-plugin/plugin.json', '.claude-plugin/marketplace.json'):
        path = root / rel
        if not (path.exists() or path.is_symlink()):
            continue
        if path.is_symlink() or not path.is_file():
            return None
        try:
            data = json.loads(path.read_text())
        except (OSError, ValueError):
            return None
        if not isinstance(data, dict):
            return None
        if rel == 'hooks/hooks.json':
            if not _valid_hooks_file(data):
                return None
            strings += _json_strings(data)
        elif rel.endswith('plugin.json'):
            strings += _json_strings(data, META_KEYS)
        else:
            plugins = data.get('plugins', [])
            if not isinstance(plugins, list) or not all(isinstance(p, dict) for p in plugins):
                return None
            for plugin in plugins:
                strings += _json_strings(plugin, META_KEYS | {'source'})
                src = plugin.get('source')
                if isinstance(src, str) and os.path.normpath(src.replace('\\', '/')) != '.':
                    strings.append(src)
    paths = _path_refs(strings)
    if paths is None:
        return None
    files, links = _walk(root)
    real_root = os.path.realpath(root)
    for rel, link in links.items():
        target = os.path.realpath(link)
        if target == real_root or target.startswith(real_root + os.sep):
            paths.add(Path(os.path.relpath(target, real_root)).as_posix().casefold())
    texts = [(_is_script(rel, path), _text(path).casefold()) for rel, path in files.items()
             if rel in CC_FILES or rel.split('/')[0] in CC_DIRS]
    return paths, texts


def outside_claude_code(rel, root, refs):
    """True only for a regular file under docs/, a harness manifest dir or a root-level release
    notes/changelog file, inside the tree, reached without a symlink, and named by nothing in refs
    (claude_code_refs: not its path or an ancestor, not its file name in any text, not one of its
    folders as a whole name in a script)."""
    if refs is None or not isinstance(rel, str) or '\\' in rel or rel.startswith('/'):
        return False
    segs = rel.split('/')
    if any(seg in ('', '.', '..') for seg in segs):
        return False
    if not ((segs[0] == 'docs' or segs[0] in HARNESS_DIRS) and len(segs) > 1
            or len(segs) == 1 and NOTES_RE.match(rel)):
        return False
    root = Path(root)
    if any((root.joinpath(*segs[:i])).is_symlink() for i in range(1, len(segs) + 1)):
        return False
    real_root, real = os.path.realpath(root), os.path.realpath(root / rel)
    if not real.startswith(real_root + os.sep) or not os.path.isfile(real):
        return False
    paths, texts = refs
    folded = rel.casefold()
    if any(p == '.' or folded == p or folded.startswith(p + '/') for p in paths):
        return False
    name = segs[-1].casefold()
    if any(name in text for _, text in texts):
        return False
    # a script that names one of its folders (cd docs, docs/*) may run it, whatever the file name
    folders = ['/'.join(segs[:i]).casefold() for i in range(1, len(segs))]
    if not folders:
        return True
    folder_re = re.compile(r'(?<![\w.-])(' + '|'.join(map(re.escape, folders)) + r')/?(?![\w./-])')
    return not any(script and folder_re.search(text) for script, text in texts)


def build_paths(source, contract):
    """The paths the `builds` column (6th) declares, or None: not declared, the whole tree counts as used."""
    for cells in _rows(contract):
        if cells[0] == source:
            tokens = re.findall(r'`([^`]+)`', cells[5]) if len(cells) > 5 else []
            return [_safe_rel(t[:-1] if t.endswith('/') else t, contract) for t in tokens] or None
    raise UsageError(f'unknown source {source!r} in {contract}')


def _fold(path):
    """The form paths are compared in: NFC (a name typed in code vs. one stored decomposed) and case-folded."""
    return unicodedata.normalize('NFC', path).casefold()


def _resolve(base, literal):
    """(repo-relative path or glob pattern a string literal names from base, is_glob); None = outside the tree."""
    lit = literal.replace('\\', '/').strip()
    path = os.path.normpath(os.path.join(base, lit.lstrip('/')))
    return (None if path == '..' or path.startswith('../') else path), bool(re.search(r'[*?\[]', lit))


def _toml_values(data, key=None):
    """(key, value) for every string value of a parsed TOML document; keys (`[profile.dev.package."*"]`) name no path."""
    if isinstance(data, dict):
        for k, value in data.items():
            yield from _toml_values(value, k)
    elif isinstance(data, list):
        for value in data:
            yield from _toml_values(value, key)
    elif isinstance(data, str):
        yield key, data


def _rust_unescape(body):
    """A Rust string literal's value: escapes decoded, a backslash-newline continuation dropped with
    the next line's leading whitespace."""
    out, i = [], 0
    while i < len(body):
        c = body[i]
        if c != '\\' or i + 1 == len(body):
            out.append(c)
            i += 1
            continue
        nxt = body[i + 1]
        if nxt in '\r\n':
            i += 2
            while i < len(body) and body[i] in ' \t\r\n':
                i += 1
        elif nxt == 'x' and re.fullmatch(r'[0-9a-fA-F]{2}', body[i + 2:i + 4]):
            out.append(chr(int(body[i + 2:i + 4], 16)))
            i += 4
        elif nxt == 'u' and (m := re.match(r'u\{([0-9a-fA-F_]{1,8})\}', body[i + 1:])):
            try:
                out.append(chr(int(m.group(1).replace('_', ''), 16)))
            except ValueError:
                pass
            i += 1 + m.end()
        else:
            out.append(RUST_ESCAPES.get(nxt, nxt))
            i += 2
    return ''.join(out)


def _rust_strings(text):
    """(value, start, end) of every string literal in Rust source, in order: escapes decoded, raw
    strings read as written; comments, char literals and lifetimes skipped."""
    out, i, n = [], 0, len(text)
    while i < n:
        c = text[i]
        if text.startswith('//', i):
            j = text.find('\n', i)
            i = n if j < 0 else j
        elif text.startswith('/*', i):
            depth, i = 1, i + 2
            while i < n and depth:
                if text.startswith('/*', i):
                    depth, i = depth + 1, i + 2
                elif text.startswith('*/', i):
                    depth, i = depth - 1, i + 2
                else:
                    i += 1
        elif c == "'":
            m = CHAR_RE.match(text, i)
            i = m.end() if m else i + 1
        elif c == '"' or (m := IDENT_RE.match(text, i)) and m.group() in ('b', 'c') and text.startswith('"', m.end()):
            j = i if c == '"' else m.end()
            k = j + 1
            while k < n and text[k] != '"':
                k += 2 if text[k] == '\\' else 1
            out.append((_rust_unescape(text[j + 1:k]), i, min(k + 1, n)))
            i = k + 1
        elif m and m.group() in ('r', 'br', 'cr') and (raw := re.match(r'(#*)"', text[m.end():m.end() + 300])):
            close = '"' + raw.group(1)
            j = m.end() + raw.end()
            k = text.find(close, j)
            k = n if k < 0 else k
            out.append((text[j:k], i, min(k + len(close), n)))
            i = k + len(close)
        elif m:
            i = m.end()
        else:
            i += 1
    return out


def _macro_arg(text, i):
    """The text inside the bracket that opens at text[i], strings skipped."""
    depth, j = 0, i
    while j < len(text):
        c = text[j]
        if c == '"':
            j += 1
            while j < len(text) and text[j] != '"':
                j += 2 if text[j] == '\\' else 1
        elif c in '([{':
            depth += 1
        elif c in ')]}':
            depth -= 1
            if depth == 0:
                return text[i + 1:j]
        j += 1
    return text[i + 1:]


def _include_prefix(arg, folder, crate):
    """The folder an include!/include_str!/include_bytes! built from macro arguments ($name) reads
    from: its leading literal pieces up to the last `/`, from the file's folder or (after
    env!("CARGO_MANIFEST_DIR")) the crate's. None: no such folder, or one outside the tree."""
    body = re.sub(r'^\s*concat\s*!\s*[(\[{]', '', arg)
    prefix, base = '', folder
    for piece in PIECE_RE.finditer(body):
        if piece.group('lit') is not None:
            prefix += _rust_unescape(piece.group('lit'))
        elif piece.group('env') and not prefix:
            base = crate
        else:
            break
    prefix = prefix.replace('\\', '/')
    if '/' not in prefix:
        return None
    return _resolve(base, prefix.rsplit('/', 1)[0] or '.')[0]


def _cargo_config_bounded(data, toolchain):
    """A parsed .cargo/config(.toml) or rust-toolchain(.toml) holds only keys that run nothing."""
    if toolchain:
        table = data.get('toolchain', {})
        return set(data) <= {'toolchain'} and isinstance(table, dict) and set(table) <= TOOLCHAIN_KEYS
    for key, value in data.items():
        if key not in CARGO_CONFIG_KEYS:
            return False
        allowed = CARGO_CONFIG_KEYS[key]
        if allowed is not None and (not isinstance(value, dict) or not set(value) <= allowed):
            return False
        if key == 'env' and (not isinstance(value, dict) or
                             any(k not in ENV_ALLOWED or not isinstance(v, str) for k, v in value.items())):
            return False
    return True


def used_parts(root, reads, builds):
    """Folded (_fold) repo-relative paths of the tree at root that /dev reads or builds.

    Start: the read and build paths, every Rust file outside a crate's tests/, examples/ and benches/,
    every toolchain file and Cargo config (rustup and cargo find them on their own), and root licence
    files. Then, until nothing new turns up, every path a used file names:
    - Rust: every string literal (escapes decoded, raw strings, concat! pieces joined), resolved from
      the file's folder and its crate's folder; include!/include_str!/#[path] also from every folder
      above (inline modules, macros) — one that leaves the tree from the file's folder: None. The
      file an include!() or #[path] names is read as Rust code, whatever its extension. stringify!(x)
      counts as the literal "x"; `mod x;` names x.rs and x/mod.rs beside the file or below its stem.
    - include!() built from macro arguments ($name): its literal folder prefix becomes a base for
      every literal of the crate's Rust files (of every crate, if the file has #[macro_export]);
      without a literal prefix: None.
    - "", "." or ".." alone (outside TOML) names nothing.
    - TOML: every string value, not the keys; one that leaves the tree: None.
    - Rust and TOML: every path inside a longer or a format string ("{}/x/y.sh", "sh x/y.sh") too, also
      from every folder above; in TOML one that leaves the tree: None.
    - Scripts: quoted strings and bare paths with a folder in them, from the file's folder.
    - Read files: quoted, backticked and linked names and bare paths, from the file's folder and every
      folder above it (not the file's own folders).
    A document or data file they name counts as used; its own names are not followed. A folder they
    name counts as used, but its files are followed only once named themselves — unless a Cargo
    file names it (a workspace member, a path dependency): cargo builds it.
    - A literal made of `..` only is a handle (unless a test such as starts_with("..") or == ".."
      holds it): the file's other literals are resolved from it too.
    - A name with a folder in it that does not exist, cut short to two or more characters
      (concat!("x/in", "st.sh")), counts as every path beside it that starts with it.
    - A wildcard literal shaped like a path glob (in code with a folder, letter or digit in it; not a
      regex or format string) names every path it matches, `*` also across `/`.
    - Files in a crate's tests/, examples/ or benches/ (not compiled by `cargo build`) count as used,
      but their literals are followed only once a built file or a manifest names them.
    {'.'} = everything: a Cargo file names the root. None = cannot be bounded — code that runs at
    build time or a build that reaches outside the tree: a build script, a proc-macro crate, a
    Cargo.toml, Cargo config or toolchain file that does not parse or sets more than aliases,
    environment keys on ENV_ALLOWED (plain strings) and plain build options, a binary Rust or TOML file, a symlink in or above the used
    paths."""
    root = Path(root)
    files, links = _walk(root)
    known = set()
    for rel in list(files) + list(links):
        segs = _fold(rel).split('/')
        known.update('/'.join(segs[:i]) for i in range(1, len(segs) + 1))
    manifests = {_fold(Path(r).parent.as_posix()) for r in files if Path(r).name.casefold() == 'cargo.toml'}
    read_paths = {_fold(p).rstrip('/') for p in reads}
    ordered = sorted(known)

    def unbuilt(rel):
        """A crate's tests/, examples/ or benches/ folder holding rel: `cargo build` does not compile it."""
        f = _fold(rel)
        for m in manifests:
            rest = f if m == '.' else f[len(m) + 1:] if f.startswith(m + '/') else None
            if rest and rest.split('/')[0] in ('tests', 'examples', 'benches') and '/' in rest:
                return (rest.split('/')[0] if m == '.' else m + '/' + rest.split('/')[0])
        return None

    used = _Used({_fold(p) for p in list(reads) + list(builds)} | \
        {_fold(r) for r in files if '/' not in r and LICENSE_RE.match(r)} | \
        {_fold(r) for r in files if r.casefold().endswith('.rs') and not unbuilt(r)} | \
        {_fold(r) for r in files if Path(r).name.casefold() in ('rust-toolchain', 'rust-toolchain.toml') or
         Path(r).parent.name.casefold() == '.cargo' and Path(r).name.casefold() in ('config', 'config.toml')})
    follow = set(used)          # what is scanned: not the files of a folder only code or a document names
    rust_files = set()          # named by include!() or #[path]: Rust code whatever the extension
    macro_bases = {}            # crate ('*': every crate, #[macro_export]) -> folders an include! built from macro arguments reads from
    file_names = {_fold(r) for r in files}

    def covered(rel):
        f = _fold(rel)
        return '.' in used or any(f == u or f.startswith(u + '/') for u in used)

    def named(path, literal):
        """The path, or — for a name cut short with a folder in it (concat!("x/in", "st.sh")) — every
        path that starts with it."""
        f = _fold(path)
        if f in known:
            return [f]
        if '/' not in literal.replace('\\', '/').strip('/') or len(f.rsplit('/', 1)[-1].strip('.')) < 2:
            return []
        i = bisect.bisect_left(ordered, f)
        hits = []
        while i < len(ordered) and ordered[i].startswith(f):
            if ordered[i].count('/') == f.count('/'):
                hits.append(ordered[i])
            i += 1
        return hits

    def scan(rel):
        """Followed: named itself, under a start path or a folder a Cargo file names — and inside an
        unbuilt folder named by what is built, not only covered by a build path."""
        f, folder = _fold(rel), unbuilt(rel)
        return any((f == u or f.startswith(u + '/')) and (folder is None or u == folder or u.startswith(folder + '/'))
                   for u in follow)

    def add(p, cargo, glob=False):
        """Count p as used; follow it too if it is a file or a Cargo file names it. A glob does not
        reach into an unbuilt folder."""
        if not covered(p) or not glob and unbuilt(p) or (cargo or p in file_names) and not any(p == u or p.startswith(u + '/') for u in follow):
            used.add(p)
            if cargo or p in file_names:
                follow.add(p)

    def ancestors(folder):
        parts = folder.split('/') if folder not in ('', '.') else []
        return ['/'.join(parts[:i]) or '.' for i in range(len(parts), -1, -1)]

    scanned = set()
    while '.' not in used:
        for rel in links:
            if covered(rel) or any(u.startswith(_fold(rel) + '/') for u in used):
                return None
        todo = [rel for rel in files if rel not in scanned and scan(rel)]
        if not todo:
            used.rust_files = rust_files
            return used
        for rel in todo:
            scanned.add(rel)
            path, name, folder = files[rel], Path(rel).name.casefold(), Path(rel).parent.as_posix()
            ffolder = _fold(folder)
            if name == 'build.rs' and ffolder in manifests:
                return None
            in_cargo_dir = ffolder.split('/')[-1] == '.cargo'
            cargo_config = in_cargo_dir and name in ('config', 'config.toml')
            toolchain = name in ('rust-toolchain', 'rust-toolchain.toml')
            config = name == 'cargo.toml' or toolchain or in_cargo_dir
            rust, toml = name.endswith('.rs') or _fold(rel) in rust_files, name.endswith('.toml') or config
            if (rust or toml) and _is_binary(path):
                return None
            if _is_binary(path) and not (_is_script(rel, path) or Path(rel).suffix.lower() in TEXT_EXT):
                continue
            script = not (rust or toml) and _is_script(rel, path)
            doc = not (rust or toml or script) and any(_fold(rel) == r or _fold(rel).startswith(r + '/') for r in read_paths)
            if not (rust or toml or script or doc):
                continue
            text = _text(path)
            crate = next((p for p in (ffolder.rsplit('/', i)[0] for i in range(ffolder.count('/') + 1)) if p in manifests), '.')
            bases = {folder, crate}
            extra = []          # (literal, bases) beyond the shared bases
            handles = []
            if toml:
                data = None
                try:
                    data = tomllib.loads(text)
                except (NameError, ValueError):
                    if toolchain and re.fullmatch(r'\s*[\w.+-]+\s*', text):
                        data = {}
                    elif config:
                        return None
                if data is not None:
                    if name == 'cargo.toml':
                        package, lib = data.get('package', {}), data.get('lib', {})
                        if not isinstance(package, dict) or not isinstance(lib, dict) or package.get('build', False) is not False \
                                or lib.get('proc-macro') or lib.get('proc_macro') or \
                                'proc-macro' in [str(t).replace('_', '-') for t in (lib.get('crate-type') or [])]:
                            return None
                    if (cargo_config or toolchain) and not _cargo_config_bounded(data, toolchain):
                        return None
                    pairs = list(_toml_values(data))
                else:
                    pairs = [(None, a or b) for a, b in TOML_LITERAL_RE.findall(text)]
                if in_cargo_dir:
                    bases.add(ffolder.rsplit('/', 1)[0] if '/' in ffolder else '.')
                for key, value in pairs:
                    v = value.replace('\\', '/').strip()
                    if (key == 'path' and (v.startswith(('/', '~')) or re.match(r'[A-Za-z]:/', v))) or \
                            ('/' in v or v == '..') and any(_resolve(b, v)[0] is None for b in bases):
                        return None
                    for token in PATH_TOKEN_RE.findall(v):      # "sh ../../x.sh", "--manifest-path=../x"
                        if any(_resolve(b, token)[0] is None for b in bases):
                            return None
                literals = [v for _, v in pairs]
                handles = literals
            elif rust:
                text = STRINGIFY_RE.sub(lambda mt: '"' + mt.group(1) + '"', text)
                for mt in INCLUDE_MACRO_RE.finditer(text):
                    arg = _macro_arg(text, mt.end() - 1)
                    if '$' in arg:
                        prefix = _include_prefix(arg, folder, crate)
                        if prefix is None:
                            return None
                        scope = '*' if re.search(r'#\s*\[\s*macro_export', text) else crate   # who may call the macro
                        if _fold(prefix) not in macro_bases.setdefault(scope, set()):
                            macro_bases[scope].add(_fold(prefix))
                            add(_fold(prefix), False)
                            scanned -= {r for r in scanned if r.casefold().endswith('.rs') or _fold(r) in rust_files}
                bases |= macro_bases.get('*', set()) | macro_bases.get(crate, set())
                strings = _rust_strings(text)
                literals = [v for v, _, _ in strings]
                runs, run = [], []
                for k, (v, start, _) in enumerate(strings):      # concat!("a/", "b.sh"): the joined name too
                    if run and re.fullmatch(r'\s*,\s*', text[strings[k - 1][2]:start]):
                        run.append(k)
                    else:
                        runs.append(run)
                        run = [k]
                    if not GUARD_RE.search(text[max(0, start - 60):start]):
                        handles.append(v)
                runs.append(run)
                for run in filter(None, runs):
                    joined = ''.join(strings[k][0] for k in run)
                    if len(run) > 1:
                        literals.append(joined)
                    start = strings[run[0]][1]
                    before = text[max(0, start - 60):start]
                    if not INCLUDE_RE.search(before):
                        continue
                    for v in {strings[run[0]][0], joined}:
                        if _resolve(folder, v)[0] is None:
                            return None
                        stripped = re.sub(r'^(?:\.\.?/)+', '', v.replace('\\', '/'))
                        extra += [(v, ancestors(folder)), (stripped, ancestors(folder))]
                        if CODE_INCLUDE_RE.search(before):
                            for b in ancestors(folder):
                                for t in (_resolve(b, v)[0], _resolve(b, stripped)[0]):
                                    if t and _fold(t) in file_names and _fold(t) not in rust_files:
                                        rust_files.add(_fold(t))
                                        scanned -= {r for r in scanned if _fold(r) == _fold(t)}
                stem = Path(rel).stem
                for mt in MOD_RE.finditer(text):         # mod x; -> x.rs, x/mod.rs beside it or below the file's stem
                    for d in {folder} | ({f'{folder}/{stem}'} if stem not in ('mod', 'lib', 'main') else set()):
                        for cand in (f'{d}/{mt.group(1)}.rs', f'{d}/{mt.group(1)}/mod.rs'):
                            cand = _fold(os.path.normpath(cand))
                            if cand in file_names:
                                add(cand, False)
            else:
                literals = [re.split(r'[#?]', mt.group(4), maxsplit=1)[0] if mt.group(4) is not None else
                            next(g for g in mt.groups() if g is not None) for mt in QUOTED_RE.finditer(text)]
                literals += PATH_TOKEN_RE.findall(text)
                handles = LITERAL_RE.findall(text) if script else []
                if doc:
                    own = set(ancestors(ffolder)) | {_fold(rel)}
                    extra = [(lit, ancestors(folder)) for lit in literals]
            if rust or toml:    # a path inside a longer or a format string ("{}/x/y.sh"): also from every folder above
                tokens = [t for lit in literals for t in PATH_TOKEN_RE.findall(lit.replace('\\', '/')) if t != lit]
                literals = literals + tokens
                extra += [(t, ancestors(folder)) for t in tokens]
            for lit in handles:
                if '..' in lit.replace('\\', '/').split('/') and set(lit.replace('\\', '/').split('/')) <= {'', '.', '..'}:
                    bases.update(p for p in (_resolve(b, lit)[0] for b in list(bases)) if p)
            pairs = [(lit, bases) for lit in literals] + extra
            for lit, lit_bases in pairs:
                if not toml and set(lit.replace('\\', '/').strip().split('/')) <= {'', '.', '..'}:
                    continue            # "", "." or ".." alone is a handle at most, not a name
                for base in lit_bases:
                    target, wild = _resolve(base, lit)
                    if not target:
                        continue
                    if doc and _fold(target) in own:
                        continue
                    if wild:
                        if not (GLOB_PATH_RE.fullmatch(lit) and (config or re.search(r'[A-Za-z0-9/]', lit))):
                            continue
                        pattern = _fold(target)
                        fixed = re.split(r'[*?\[]', pattern)[0]
                        i = bisect.bisect_left(ordered, fixed)
                        while i < len(ordered) and ordered[i].startswith(fixed):
                            if fnmatch.fnmatchcase(ordered[i], pattern):
                                add(ordered[i], toml, glob=True)
                            i += 1
                    elif target == '.':
                        if config:
                            used.add('.')
                    else:
                        for p in named(target, lit):
                            add(p, toml)
    used.rust_files = rust_files
    return used


class _Used(set):
    """used_parts(): the folded used paths; .rust_files = files an include!() or #[path] reads as Rust code."""
    rust_files = frozenset()


def built_code_changed(old, new, used):
    """A Rust file in the used parts (or a file included as Rust code) that is new or differs from the old
    version: such code can compose a path at runtime that no literal shows, so nothing is demoted."""
    files, _ = _walk(Path(new))
    for rel, path in files.items():
        f = _fold(rel)
        if (rel.casefold().endswith('.rs') or f in used.rust_files) and any(f == u or f.startswith(u + '/') for u in used):
            before = Path(old) / rel
            if before.is_symlink() or not _same_bytes(before, path):
                return True
    return False


def unused_by_dev(rel, root, used):
    """True only for a regular file inside the tree, reached without a symlink, outside used (used_parts)."""
    if used is None or '.' in used or not isinstance(rel, str) or '\\' in rel or rel.startswith('/'):
        return False
    segs = rel.split('/')
    if any(seg in ('', '.', '..') for seg in segs):
        return False
    root = Path(root)
    if any(root.joinpath(*segs[:i]).is_symlink() for i in range(1, len(segs) + 1)):
        return False
    real_root, real = os.path.realpath(root), os.path.realpath(root / rel)
    if not real.startswith(real_root + os.sep) or not os.path.isfile(real):
        return False
    folded = _fold(rel)
    return not any(folded == u or folded.startswith(u + '/') for u in used)


def _same_bytes(a, b):
    def digest(p):
        h = hashlib.sha256()
        with open(p, 'rb') as fh:
            for chunk in iter(lambda: fh.read(1 << 20), b''):
                h.update(chunk)
        return h.digest()
    return a.is_file() and a.stat().st_size == b.stat().st_size and digest(a) == digest(b)


def _licenses(root):
    return {p.name: ' '.join(_text(p).split()) for p in root.iterdir() if p.is_file() and LICENSE_RE.match(p.name)}


def check(source, old, new, contract):
    old, new = Path(old), Path(new)
    reads = read_paths(source, contract)
    findings = []

    for rel in reads:
        if not _exists_exact(new, rel):
            was = 'existed in the old version' if _exists_exact(old, rel) else 'also missing in the old version'
            findings.append({'kind': 'missing-read-path', 'detail': f'{rel} ({was})'})

    for rel in reads:
        o, n = old / rel, new / rel
        if not (o.is_file() and n.is_file()):
            continue
        if rel.endswith('.md'):
            fo, fn = _front_matter(_text(o)), _front_matter(_text(n))
            for key in SWITCHES:
                if fo.get(key) != fn.get(key):
                    findings.append({'kind': 'frontmatter-switch-changed',
                                     'detail': f'{rel}: {key}: {fo.get(key)!r} -> {fn.get(key)!r}'})
        so, sn = o.stat().st_size, n.stat().st_size
        if so and sn > 2 * so:
            findings.append({'kind': 'size-jump', 'detail': f'{rel}: {so} -> {sn} bytes ({sn / so:.1f}x)'})

    refs, used, builds = [], [], build_paths(source, contract)   # refs, used: computed on first use

    def add(kind, rel, detail):
        if builds is not None and kind in UNUSED_DEMOTABLE:
            if not used:
                parts = used_parts(new, reads, builds)
                used.append(None if parts is None or built_code_changed(old, new, parts) else parts)
            if unused_by_dev(rel, new, used[0]):
                findings.append({'kind': UNUSED_KIND, 'detail': f'{kind} {detail} (outside what /dev reads or '
                                 'builds of this source and every file they name)'})
                return
        if kind in DEMOTABLE:
            if not refs:
                refs.append(claude_code_refs(new))
            if outside_claude_code(rel, new, refs[0]):
                kind, detail = OUTSIDE_KIND, f'{kind} {detail} (another harness or release notes; nothing ' \
                    'Claude Code runs in the new version refers to it)'
        findings.append({'kind': kind, 'detail': detail})

    scope = scan_scope(source, contract)
    (before, hooks_old, _, links_old), (after, hooks_new, oversize, links_new) = _scan(old, scope), _scan(new, scope)
    for rel, target in sorted(links_new.items()):
        if scope is not None:   # a link inside the scope hides changes to its target: always a finding
            findings.append({'kind': 'symlink', 'detail': f'{rel} -> {target} (inside the scanned scope; '
                             'its target is not scanned, so every version needs a look)'})
        elif links_old.get(rel) != target:
            was = f'was -> {links_old[rel]}' if rel in links_old else 'new'
            findings.append({'kind': 'symlink', 'detail': f'{rel} -> {target} ({was}); not followed, not scanned'})
    for rel, path in sorted(oversize.items()):
        if not _same_bytes(old / rel, path):
            findings.append({'kind': 'scan-incomplete', 'detail':
                             f'{rel}: {path.stat().st_size} bytes, new or changed and over the {MAX_BYTES}-byte scan limit'})
    for rel, entries in sorted(hooks_new.items()):
        added = sorted(entries - hooks_old.get(rel, set()))
        if added:
            event, _, hook = added[0]
            add('new-hook', rel, f'{rel}: {len(added)} new or changed hook '
                f'entr{"y" if len(added) == 1 else "ies"}, e.g. {event}: {hook[:120]}')
    for (kind, rel), lines in sorted(after.items()):
        added = sorted(lines - before.get((kind, rel), set()))   # the lines, not their number:
        if added:                                                # a swapped command is a finding
            add(kind, rel, f'{rel}: {len(added)} new or changed matching line(s), e.g. {added[0][:120]}')

    lo, ln = _licenses(old), _licenses(new)
    for name in sorted(set(lo) | set(ln)):
        if lo.get(name) != ln.get(name):
            state = 'added' if name not in lo else 'removed' if name not in ln else 'changed'
            findings.append({'kind': 'license-changed', 'detail': f'{name} {state}'})

    return {'source': source, 'deterministic': 'findings' if findings else 'ok', 'findings': findings}


def list_sources(contract):
    """(id, kind, location) per contract row; raises UsageError when there is none."""
    rows = [(c[0], c[1], c[2].strip('`')) for c in _rows(contract)]
    if not rows or not all(all(r) for r in rows):
        raise UsageError(f'no usable source rows in {contract}')
    return rows


def _row_kind(source, contract):
    for cells in _rows(contract):
        if cells[0] == source:
            return cells[1]
    return None


def validate_entry(path, contract, env=None):
    """Check one queue entry (format: dev-updates skill); argv is the only command allowed for Apply."""
    env = os.environ if env is None else env
    path, errors = Path(path), []
    try:
        data = json.loads(path.read_text())
    except (OSError, ValueError) as exc:
        return {'file': path.name, 'valid': False, 'errors': [f'unreadable: {exc}'], 'argv': None}
    if not isinstance(data, dict):
        return {'file': path.name, 'valid': False, 'errors': ['not a JSON object'], 'argv': None}
    for key, typ in ENTRY_FIELDS.items():
        if not isinstance(data.get(key), typ):
            errors.append(f'field {key!r} missing or not a {typ.__name__}')
    for key in sorted(set(data) - set(ENTRY_FIELDS)):
        errors.append(f'unexpected field {key!r}')
    source, new, apply = data.get('source'), data.get('new'), data.get('apply')
    for key, value in (('source', source), ('new', new)):
        if isinstance(value, str) and not SAFE_TOKEN.fullmatch(value):
            errors.append(f'{key} {value!r} is outside the allowed charset [A-Za-z0-9][A-Za-z0-9._+-]*')
    if path.name != f'{source}-{new}.json':
        errors.append(f'file name {path.name!r} is not "<source>-<new>.json"')
    row_kind = _row_kind(source, contract)
    if row_kind is None:
        errors.append(f'source {source!r} is not in sources.md')
    elif data.get('kind') != row_kind or row_kind not in QUEUE_KINDS:
        errors.append(f'kind {data.get("kind")!r} does not match sources.md ({row_kind!r})')
    if data.get('verdict') not in VERDICTS:
        errors.append(f'verdict {data.get("verdict")!r} is not one of {sorted(VERDICTS)}')
    name = env.get('DEV_UPDATES_APPLIER') or APPLIER
    if apply != [name, '--apply', source, new]:
        errors.append(f'apply must be exactly ["{name}", "--apply", "<source>", "<new>"], got {apply!r}')
    argv = None
    if not errors:
        located = env.get('DEV_UPDATES_APPLIER_PATH') or shutil.which(name, path=env.get('PATH', ''))
        if located and os.path.isfile(located) and os.access(located, os.X_OK):
            argv = [located, '--apply', source, new]
    return {'file': path.name, 'valid': not errors, 'errors': errors, 'argv': argv}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument('--source')
    parser.add_argument('--old')
    parser.add_argument('--new')
    parser.add_argument('--validate-entry', metavar='FILE')
    parser.add_argument('--list-sources', action='store_true')
    parser.add_argument('--hold-kinds', action='store_true')
    parser.add_argument('--scope', action='store_true')
    parser.add_argument('--contract', default=str(DEV / 'sources.md'))
    args = parser.parse_args(argv)
    try:
        modes = [bool(args.validate_entry), args.list_sources, args.hold_kinds,
                 bool(args.source or args.old or args.new)]
        if sum(modes) > 1 or (args.scope and sum(modes[:3])):
            raise UsageError('use one of --source/--old/--new, --scope --source, --validate-entry, '
                             '--list-sources, --hold-kinds')
        if args.hold_kinds:
            print('\n'.join(HOLD_KINDS))
            return 0
        if not Path(args.contract).is_file():
            raise UsageError(f'contract not found: {args.contract}')
        if args.list_sources:
            print('\n'.join('\t'.join(row) for row in list_sources(args.contract)))
            return 0
        if args.scope:
            if not args.source:
                raise UsageError('--scope needs --source')
            trees = [t for t in (args.old, args.new) if t]
            for tree in trees:
                if not Path(tree).is_dir():
                    raise UsageError(f'not a directory: {tree}')
            lines = scope_paths(args.source, args.contract, trees)
            if lines:
                print('\n'.join(lines))
            return 0
        if args.validate_entry:
            result = validate_entry(args.validate_entry, args.contract)
        else:
            for label in ('source', 'old', 'new'):
                if not getattr(args, label):
                    raise UsageError(f'--{label} is required')
            for label in ('old', 'new'):
                if not Path(getattr(args, label)).is_dir():
                    raise UsageError(f'--{label} is not a directory: {getattr(args, label)}')
            result = check(args.source, args.old, args.new, args.contract)
    except (UsageError, OSError) as exc:
        print(f'error: {exc}', file=sys.stderr)
        return 2
    print(json.dumps(result, indent=2))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
