#!/usr/bin/env python3
# dev/hooks/agent-model-check.py
"""PreToolUse hook on the Agent tool (older name: Task): denies a subagent dispatch without `model`,
a dispatch on opus/fable for a role whose tier in `models.md` is at most standard, and in a /dev session a Claude
Implementer or Fix agent (attempts 1 and 2) that does not say why the build chain does not build.

Without `model` a subagent inherits the session's model, usually the most expensive one; `models.md`
says to name a model in every dispatch. The rule was missed often enough (correction rounds, ad-hoc
triage, research subagents) that it is enforced here instead of only written down.

- Denies when `tool_input.model` is missing or empty; the reason tells the agent to retry with a model.
- Ceiling (v4.54.0): seven days of logs had ~2/3 of Claude tokens on opus, half of it in subagents that
  named opus for roles `models.md` gives cheap or standard (Implementer, Fix agent attempt 1, Fix review,
  Similar-bugs scan, triage and classification chunks). The role is read from `description`; such a role
  on opus/fable is denied, the reason says to retry with sonnet (or haiku).
- v4.55.0: naming security, spec or milestone no longer lifts the cap of a standard role (7.6 M opus tokens
  went to "Fix review (security finding)" and the like). Exempt are only the Security review itself, /dev debug
  (the description starts with it or says `dev debug`), a Spec checker with a Domain model, milestone/pre-release
  full scans (soft roles such as the performance review), and a Fix agent whose description says `attempt 2` or
  higher (the tier follows the attempts on the same finding; a Fix agent without an attempt number counts as
  attempt 1). Fix review and Similar-bugs scan stay capped whatever else is named, "Security review of the fix"
  included.
- v4.57.0: a fable (critical tier) dispatch must name its reason in `description`, as `models.md` says: a
  `critical: <reason>` marker, a Fix agent at attempt 3 or higher, a Spec checker with a Domain model, `/dev debug`,
  or a Security review in a pre-release scan. Aligned with models.md in v4.57.1: Milestone End and other
  pre-release full scans are capable (opus), only the Security review of a pre-release full scan is critical;
  a Milestone End Security review is capable too. A fable dispatch without `description` is denied too. Otherwise
  it is denied with the accepted wording and `model: opus` as the way out. Opus is unaffected. A `subagent_type` of `Explore` is capped at sonnet like the Explore
  description (read-only search; the type is in `tool_input`, whatever the description says).
- v4.58.0: a description that starts with the Shell runner role (`Shell runner (full suite)`, also `Suite`, `Test`,
  `CI`, `Merge`, `Lint`, `Build` or `E2E runner`, after an optional `4.4`/`Phase 4:`/`Step D:` prefix; `runner.md`) is cheap tier and capped like a standard role, with `model: haiku` as the way
  out, and no exemption word lifts the cap (a re-run "after the fix" is no Fix agent attempt 2). `Log triage` at the start is
  standard whatever else is named. A capable role that only mentions a CI runner later in its description is unaffected.
- v4.75.0, build chain first: leads sent non-sensitive builds straight to Claude while the Codex quota was almost
  unused; nothing at the build step asked for the chain. In the main session of a /dev session (as lead-edit-check.py
  reads it: no `agent_id`, /dev loaded in the transcript), with an active claimed phase or phase work named in the description, an Implementer or a Fix agent at attempt 1 on any Claude
  model needs its reason in `description`: `sensitive: <subject>` (any; or `capable:` with a subject of
  SENSITIVE_SUBJECT), `chain: claude <why>` (the chain handed back or failed), `finish: <gap>` (the rest of a started build) or `ui` (lean.md). The hook trusts the reason; it does not look for the chain run.
- v4.75.0: an Implementer with such a sensitive subject may run on opus (`lean.md`: capable tier); before, the hook
  denied it and sensitive phases were built on sonnet. Fable stays denied, and so does opus for a Fix agent at attempt 1.
- v4.78.0 (owner 2026-12-14): fix agents were 23 % of four days' Claude use, a fable third attempt the largest part.
  Attempt 2 at a finding goes to the build chain first too (`--attempt 2`), and the attempt number alone no longer lifts
  fable: attempt 3 is opus; fable needs `sensitive: <subject>` at attempt 3 or higher, or `critical: <reason>` (the root-cause pass).
- v4.85.0 (owner 2026-12-14, "Fable sucht, Codex repariert"): the root-cause pass stays critical and only searches; the
  one fix at the cause (a Fix agent naming `cause:`, root cause or Ursache, whatever its attempt number: attempts restart)
  goes to the build chain first (`--attempt cause`), then Claude at capable; fable only when sensitive. On 13.12.2026
  three of four such fixes ran on fable inside the pass ("Fix agent (attempt 4: ...), root-cause pass").
- v4.87.0 (owner 2026-12-14, "Fable nur für Heikles + Limit"): fable was 35-66 % of a week's use while accounts ran
  out; the largest runs were a root-cause pass on tap areas (fable/xhigh, 3.5 h), fix agents on UI and "critical"
  rounds of a phase marked sensitive for its sign-in files. Fable now needs a sensitive subject named in
  `description` (SENSITIVE_FABLE: health, payroll or personnel data, sign-in/auth, payments, secrets/crypto) besides its
  role reason; UI, layout and test-guard work never counts (NEVER_SENSITIVE, in every role), nor does a
  `critical` severity alone. `effort: max` is denied, `xhigh` too unless a Security review on fable/opus names such a subject.
  In a /dev phase a Claude fix dispatch that names `kind: <mechanism>` is counted per session: the third one of a kind
  without a root-cause pass naming that kind in between is denied (the root-cause pass comes first, `gate.md`).
- v4.86.0 (owner 2026-12-14, "Mehr an Codex/Kimi"): after v4.78.0 the Claude fixes left came through two marks: `(ui)`
  on every fix round of a lean UI phase, and `sensitive:` named for the phase ("sign-in files in phase") on toast and
  breakpoint fixes. `(ui)` now lifts the chain for the Implementer only; a Fix agent's `sensitive:` counts only with a
  subject of SENSITIVE_SUBJECT that does not name the phase ("phase" without a number; up to the next `,` or `;`), for
  the fix at the cause `critical:` likewise. An Implementer keeps any subject (lean.md).
- v4.100.0 (owner 2026-12-16, "Prüflast senken"): a day of real runs patched on to `Fix agent (attempt 8)`, the round
  number taken as the attempt, without the root-cause pass gate.md asks for after 3 attempts. In a /dev session a Fix
  agent naming attempt 4 or higher is denied unless it is the fix at the cause: the reason says a new finding is attempt 1
  and sends the fourth try at one finding to the root-cause pass. A `fork` in a /dev session is denied too: it can
  name no model, inherits the session's (fable there) and its whole context; three review sweeps ran so.
- v4.107.0 (owner 2026-12-17, "Fable-Sicherheitsprüfung"): one health-data project ran ~20 fable Security reviews in two
  days, one per fix round. A Security review naming a fix round (`round <k>`, `fix round`, `Fixrunde`) on fable is denied
  (`DEV-SECURITY-ROUND`): fix rounds rerun it on opus; fable stays for Step A and `Security review — final`. A
  `Post-gate handoff` (push, PR, CI wait) is standard tier like the Diff review.
- `effort` is not required: the hook input has no tool schema or host version, and hosts without the
  parameter (Claude Code before 2.1.292, Codex) could never satisfy it. The deny reason names the tier's effort.
- `subagent_type: "fork"` passes outside a /dev session: a fork always runs on the parent's model and ignores `model`.
- Any other tool, unreadable input or a missing `tool_input` passes (fail-open).
"""
import hashlib
import importlib.util
import json
import os
import re
import sys
import tempfile

TIERS = ("cheap = haiku/low, standard = sonnet/medium, capable = opus/high, critical = fable/high")
REASON = ("Modell nach models.md angeben: haiku|sonnet|opus|fable (dev skill: models.md; model/effort: "
          + TIERS + "). Without `model` the subagent inherits the session model. Retry the same call with "
          "`model` set, and `effort` where the tool has it.")
CEILING_REASON = ("Rolle laut models.md höchstens standard: Implementer, Fix agent attempt 1, Fix review, "
                  "Similar-bugs scan, Task/Diff review, Explore, research, Spec checker without Domain model, "
                  "triage run on " + TIERS.split(", ")[1] + " (haiku/low where models.md says cheap), never "
                  "opus/fable, even when the description also says security, spec, milestone or full. Retry the "
                  "same call with `model: sonnet` (an Implementer of sensitive work may use opus: `(sensitive: <subject>)`). A different role (capable/critical in models.md) → describe it "
                  "by that role in `description`, with its reason: `Security review (critical: sign-in)`.")
FABLE_REASON = ("Fable = critical tier (models.md; " + TIERS + "), only for a sensitive subject: health, payroll or "
                "personnel data, sign-in/auth, payments, secrets/crypto, named in `description` with the role's reason: "
                "`Security review (critical: health data)`, `Fix agent (attempt 3, sensitive: payments: F3)`, "
                "`Root-cause pass (critical: sign-in)`, a Spec checker with a Domain model or `/dev debug` on such a subject. "
                "UI, layout and test-guard work is never sensitive, nor is a `critical` severity. "
                "Otherwise retry with `model: opus` (capable, effort high).")
EFFORT_REASON = ("Effort at most `high` (owner 2026-12-14; models.md): `max` never, `xhigh` only for a Security review "
                 "on a sensitive subject (health, payroll or personnel data, sign-in/auth, payments, secrets/crypto). "
                 "Retry the same call with `effort: high`; a fable call names its `effort` (else it takes the session's).")
KIND_REASON = ("DEV-SAME-KIND: this is the third fix dispatch for `kind: {kind}` in this session without a root-cause pass "
               "for it (gate.md \"New approach, not another patch\"). Do not patch it again: dispatch "
               "`Root-cause pass (kind: {kind})` first (models.md tier, 45 minutes, it only searches); after it the "
               "one fix at the cause (`cause:` in its description).")
EXPLORE_REASON = ("`subagent_type: Explore` is standard tier at most (read-only search, models.md; "
                  + TIERS.split(", ")[1] + "), whatever `description` says: retry the same call with `model: sonnet` "
                  "(haiku for a pure lookup). A role that needs opus/fable is not an Explore agent: dispatch it as "
                  "`general-purpose` and name its role and reason in `description`.")
RUNNER_REASON = ("Shell runner (runner.md) is cheap tier (models.md; " + TIERS.split(", ")[0] + "), never opus/fable: it only "
                 "runs the commands it is given and returns a verdict, whatever else `description` says. Retry the same "
                 "call with `model: haiku` (sonnet only for log triage).")
FIX_REASON = (" Fix agent: the tier follows the attempts on the same finding, not the round: attempt 1 standard "
              "(sonnet); attempts 2 and 3 capable (opus), a sensitive attempt 3 critical (fable), named in `description`: "
              "`Fix agent (attempt 3: F3)`; a round takes its highest attempt.")
CHAIN_REASON = ("DEV-BUILD-CHAIN: Codex builds first (runtime.md \"Build chain\"). This Implementer / Fix agent (attempts 1, 2, cause) names no "
                "reason why Claude builds. Not sensitive → do not dispatch it; commit what is open, then in the clean "
                "task worktree, in the background: `python3 \"$DEV_DIR/scripts/build-chain.py\" run --brief <file> "
                "--head <sha> --out <file> --attempt <1|2|cause>` (`--out` outside the worktree; 2 = a second attempt at a finding; cause = the one "
                "fix at the cause after a root-cause pass, which only searches). A Claude agent only with its reason in `description`: "
                "`(chain: claude, <its reasons>)` after the chain printed `route: claude` or failed; `(finish: <gap>)` for the rest of a "
                "started build; `(sensitive: <subject>)`, with the colon, for auth, security, migration, data, SQL, server, deploy "
                "files or secrets (a Fix agent: what its finding touches, not the phase's type); `(attempt 3: <finding>)` for a third "
                "attempt at the same finding; `(ui)` only for the Implementer with `flow: lean`, never a Fix agent. Model: sonnet, opus for attempt 2 (models.md); a sensitive Implementer may run on "
                "opus. Write only a reason that is true.")

ATTEMPT_REASON = ("DEV-ATTEMPT-4: an attempt counts the tries at one finding, not the rounds: a new finding is attempt 1 "
                  "(standard tier, sonnet). A finding still open after 3 attempts gets no fourth patch (gate.md \"New approach, "
                  "not another patch\"): dispatch `Root-cause pass (kind: <mechanism>)` first (models.md tier, 45 minutes, it only "
                  "searches), then the one fix at the cause (`cause:` in its description); attempts restart after it.")
FORK_REASON = ("DEV-FORK: no `fork` in a /dev session: a fork names no model, inherits the session's (often fable) and its "
               "whole context (models.md: name a model in every dispatch). Dispatch the same work as `general-purpose` "
               "with its role, model and reason in `description` and a prompt that carries only what it needs (files, diff, findings).")

SECURITY_ROUND_REASON = ("DEV-SECURITY-ROUND: a Security review in a fix round runs on the capable tier, sensitive too "
                         "(models.md, gate.md Step B): retry the same call with `model: opus`, `effort: high`, described as "
                         "`Security review (round <k>, capable: <subject>)`. Fable runs it only at Step A and once as "
                         "`Security review — final` on the whole phase diff after the last round.")
FIX_ROUND_NAMED = re.compile(r"\b(?:fix[-\s]*)?r(?:ou|u)nde?\s*\d+|\bfix[-\s]*r(?:ou|u)nde?\b|\bfixrunde", re.I)

# Real exempt roles: /dev debug, the Security review itself, a Spec checker with a Domain model. Each is read from
# the role's own position, not from a word anywhere in the description.
DEBUG_ROLE = re.compile(r"^\W*debug|\bdev\s+debug", re.I)
SECURITY_ROLE = re.compile(
    r"^\W*(?:(?:\d+(?:\.\d+)*|phase\s*\w+|step\s*\w+|gate|mandatory|pre-?release|milestone(?:\s+end)?|full)\W+)*"
    r"secur\w*\s+(?:review|audit|scan|analy\w*)", re.I)
SECURITY_ANYWHERE = re.compile(r"secur\w*\s+(?:review|audit|scan|analy\w*)", re.I)
SPEC_CHECK = re.compile(r"\bspec[-\s]?check", re.I)
DOMAIN_MODEL = re.compile(r"domain[-\s]?model", re.I)
# Milestone End and pre-release full scans lift only the soft standard roles (performance, stack, a11y reviews …).
MILESTONE = re.compile(r"milestone|\bM\d+\b|\bfull\b|pre-?release", re.I)
# The Shell runner role (runner.md), read from the start of the description: cheap whatever else is named.
_ROLE_PREFIX = r"^\W*(?:(?:\d+(?:\.\d+)*|phase\s*\w+|step\s*\w+|gate)\W+)*"   # "4.4 ", "Phase 4: ", "Gate Step D: "
RUNNER_ROLE = re.compile(_ROLE_PREFIX + r"(?:shell|suite|test|ci|merge|lint|build|e2e)[-\s_]+runners?\b", re.I)
TRIAGE_ROLE = re.compile(_ROLE_PREFIX + r"log[-\s_]*triage\b", re.I)  # standard tier, no exemption word lifts it either
# Standard whatever else the description says: no exemption word reaches them (v4.55.0).
ALWAYS_CAPPED = re.compile(
    r"\bfix(?:es)?[-\s]?review(?:er)?\b|\breview\s+fix\b"    # Fix review, every round
    r"|\breview\s+of\s+(?:the\s+)?fix(?:es)?\b|\bfix\s+diff\b"  # "Security review of the fix": a Fix review
    r"|\bsimilar[-\s]bugs?\b",                         # Similar-bugs scan, every round
    re.I)
FIX_AGENT = re.compile(r"\bfix(?:es|ing)?\b|\bgate[-\s]*fix|\bfix(?:\s+|-?)r(?:ou|u)nde?\b", re.I)
ATTEMPT = re.compile(r"\b(?:attempt|versuch)\W{0,3}0*(\d+)", re.I)
# "2nd attempt", "2. Versuch"; not the round number before "attempt 1" ("Fix round 7 attempt 1")
NTH_ATTEMPT = re.compile(r"\b0*(\d+)(?:st|nd|rd|th|\.)?\s*(?:attempt|versuch)(?!\W{0,3}\d)", re.I)
WORD_ATTEMPT = re.compile(r"\b(?:(second|zweite[rn]?)|third|dritte[rn]?)\s+(?:attempt|versuch)", re.I)
HARD_STANDARD = re.compile(
    r"^[\s\d.:#()/-]*implement"                       # Implementer: "Implement Phase 12", "4.4 Implement …"
    r"|\b(?:task|diff)\s+review\b|\breview\s+of\s+(?:the\s+)?diff\b"
    r"|\bexplor(?:e|ation|ing)\b|\bresearch\b|\bspec[-\s]?check(?:er|s|ing)?\b"
    r"|\btriage\b|\bpost[-\s]?gate\b",
    re.I)
SOFT_STANDARD = re.compile(
    r"\b(?:performance|tech[-\s]?stack|accessibility|a11y|ux|polish|design)\s+review\b"
    r"|\b(?:classify|classification|sort(?:ing)?|dedupe)\b",
    re.I)
# Who builds (v4.75.0): the Implementer, and the Fix agent by its own name (not "verify the fix", "fix check").
_BUILD_PREFIX = r"^\W*(?:(?:\d+(?:\.\d+)*|(?:phase|step|task|wave)\s*\w+(?:\.\w+)*|gate)\W+)*"
IMPLEMENTER = re.compile(
    _BUILD_PREFIX + r"implement(?:er|s|ing|ier\w*|ation(?!\s+(?:review|plan)))?\b"
    r"|^\W*(?:phase|task)\s[^:(]*\bumsetzen\b", re.I)
FIX_ROUND = re.compile(r"\bfix(?:es|ing)?[-\s]*(?:agent|r(?:ou|u)nde?|dispatch|attempt)\b", re.I)
FIX_BUILD = re.compile(
    _BUILD_PREFIX + r"(?:gate[-\s]*)?(?:fix(?:es|ing)?(?![-\w])(?!\s+(?:check|verif|opinion|diff|scan|finder|plan))"
    r"|fix[-\s]*(?:agent|r(?:ou|u)nde?|dispatch|attempt)\b)", re.I)
# A review, a check or research that only names the fix or the build, and a merge conflict (the chain needs a clean tree).
NO_BUILD = re.compile(
    r"(?<!after )(?<!from )\breview\s*(?:$|[(:,]|of\b|(?:phase|round|runde|task)\b|\d)|\bspec[-\s]?check|\bresearch\b"
    r"|(?<![\w-])pr(?:ü|ue)f(?:en|ung)\b(?!\.)|\bconflicts?\b|\bkonflikte?\b", re.I)
FIX_AGENT_NAME = re.compile(r"\bfix[-\s]*agent\b|\bimplementer\b", re.I)
REVIEW_FINDINGS = re.compile(r"\bfix(?:es)?\s+review\s+(?:finding|comment|point)", re.I)
# Work of a phase by its wording, for a lead whose folder does not show the claimed phase (worktree, OpenBot).
PHASE_WORK = re.compile(r"\b(?:phase|task|wave|gate|attempt|versuch|implementer|fix[-\s]*(?:agent|r(?:ou|u)nde?|dispatch))\b"
                        r"|\b\d+\.\d+|\bfixrunde", re.I)
SENSITIVE_SUBJECT = (
    r"(?:auth|sign-?in|log-?in|session|permission|secur|csp\b|jwt|migrat|\bdata|\bdaten|personal|health|sql|\bdb\b"
    r"|\bserver|\bproxy|deploy|docker|compose|infra|\bci\b|workflow|secret|token|credential|\bkeys?\b|crypt|payment"
    r"|passw|billing|\brls\b|nginx|patient|gesundheit|verschl|zahlung|privacy|datenschutz|pseudonym"
    r"|xss|csrf|ssrf|inject|cookie|cors\b|passkey|webauthn|\bmfa\b|\b2fa\b|totp|privileg|\bidor\b)")
_NOT = r"(?<!not )(?<!not-)(?<!non )(?<!non-)(?<!nicht )(?<!un)"
# `sensitive:` counts with any subject (the hook trusts it); `capable:` only with a sensitive one.
SENSITIVE_MARK = re.compile(_NOT + r"\b(?:(?:sensitive|sensibel)\s*:\s*[^\s)]|capable\s*:\s*[^)]*?" + SENSITIVE_SUBJECT + ")", re.I)
CHAIN_MARK = re.compile(r"\bchain(?:\s+route)?\s*:\s*claude\b|\bfinish\s*:\s*[^\s)]", re.I)
UI_MARK = re.compile(r"\(ui\s*[,)]", re.I)   # lean.md: the UI Implementer only; its fixes go to the chain (v4.86.0)
# A fix is sensitive by what its finding touches (v4.86.0): a sensitive subject, not the phase's type.
# A subject ends at the next field; "the auth phase", "phase is auth" name the phase, "in phase 4" only where.
FIX_SENSITIVE = re.compile(_NOT + r"\b(?:sensitive|sensibel|capable)\s*:\s*([^),;]*)", re.I)
CRITICAL_SUBJECT = re.compile(_NOT + r"\b(?:critical|kritisch)\s*:\s*([^),;]*)", re.I)
PHASE_SCOPE = re.compile(r"\bphase(?!\s*\d)", re.I)
EXPENSIVE = re.compile(r"opus|fable", re.I)
FABLE = re.compile(r"fable", re.I)
# Reasons that lift a fable (critical) dispatch, v4.57.0; each as models.md / commands.md / gate.md word them.
CRITICAL_MARK = re.compile(r"(?<![\w-])(?<!not )(?<!non )(?:critical|kritisch)\s*:\s*[^\s)]", re.I)
PRE_RELEASE = re.compile(r"pre-?release", re.I)
# The one fix at the cause after a root-cause pass (gate.md, v4.85.0): a build role that names the cause.
CAUSE = re.compile(r"\bcause\s*[:,)]|\broot[-\s]?cause\b|\bat\s+the\s+cause\b|\bursache\b", re.I)
# Fable's subjects (owner 2026-12-14): narrower than SENSITIVE_SUBJECT, which keeps work off the build chain.
SENSITIVE_FABLE = re.compile(
    r"health|gesundheit|medic|medizin|patient|diagnos|prescription|rezept|payroll|\blohn|gehalt|salar|\bwages?\b"
    r"|personnel|personal\s*daten|employee\s+data|mitarbeiterdaten|working[-\s]?time|arbeitszeit"
    r"|\bauth(?!or)|sign-?in|log-?in|anmeld|password|passwort|passkey|\b2fa\b|\bmfa\b|oauth|permission|berechtigung|superadmin"
    r"|payment|zahlung|billing|stripe|secret|geheim|crypt|krypt|credential|api[-\s]?keys?|private\s+keys?"
    r"|\b(?:access|session|refresh|bearer|api|csrf|id|auth)[-\s]?tokens?\b|\bjwt|\bsession\s+(?:cookie|fixation|hijack)"
    r"|\bcookie\s+rotation", re.I)
# Never sensitive, whatever subject the description also names ("sign-in form layout" is layout work).
NEVER_SENSITIVE = re.compile(
    r"\bui\b|layout|\bcss\b|\btap|\btouch|overlap|überlapp|ueberlapp|focus|fokus|row\s+height|line\s+height|zeilenh"
    r"|\bmen[uü]s?\b|breakpoint|spacing|abst[aä]nd|\bfont|scroll|\bclip|screenshot|visual|locator|padding|margin"
    r"|\bcolou?rs?\b|\balign|\bicons?\b"
    r"|(?<!auth )(?<!auth-)(?<!route )(?<!route-)\bguards?\b(?![-\s]bypass)|w(?:ä|ae)chter", re.I)
KIND = re.compile(r"\bkind\s*:\s*([\w.äöüß/-]+(?:\s+[\w.äöüß/-]+)*?)\s*(?:[;,)—–]|\s-\s|\s+F\d|$)", re.I)
# The pass itself, by its role at the start, not a fix that names a pass ("Fix agent …, after root-cause pass").
ROOT_CAUSE_PASS = re.compile(_ROLE_PREFIX + r"(?:root[-\s]?cause\s+(?:pass|search|analys)|ursachen[-\s]?(?:suche|lauf|durchgang|pass))",
                             re.I)
# A dispatch that continues the same agent (SendMessage, a resumed task), marked at the end: "…), continued".
CONTINUED = re.compile(r"[,;(]\s*(?:continued|resumed|fortgesetzt|fortsetzung)\s*\)?\s*$", re.I)


def cause_fix(desc):
    if any(p.search(desc) for p in (RUNNER_ROLE, TRIAGE_ROLE, SECURITY_ROLE)):
        return False   # a review or runner that only mentions the fixer
    return bool(CAUSE.search(desc) and (FIX_BUILD.search(desc) or FIX_AGENT_NAME.search(desc)))


def fix_sensitive(desc, pattern=FIX_SENSITIVE):
    return any(re.search(SENSITIVE_SUBJECT, s, re.I) and not PHASE_SCOPE.search(s) for s in pattern.findall(desc))


def cause_sensitive(desc):
    return fix_sensitive(desc) or fix_sensitive(desc, CRITICAL_SUBJECT)


def max_attempt(desc):
    """The highest attempt named."""
    return max([int(n) for p in (ATTEMPT, NTH_ATTEMPT) for n in p.findall(desc)]
               + [2 if second else 3 for second in WORD_ATTEMPT.findall(desc)], default=0)


def sensitive_implementer(desc):
    return bool(IMPLEMENTER.search(desc) and not FIX_ROUND.search(desc) and SENSITIVE_MARK.search(desc))


def chain_skipped(desc):
    """True for an Implementer or Fix agent (attempts 1 and 2) whose description names no reason to skip the build chain."""
    if any(p.search(desc) for p in (RUNNER_ROLE, TRIAGE_ROLE, DEBUG_ROLE, SECURITY_ROLE)):
        return False
    if ALWAYS_CAPPED.search(desc) and not REVIEW_FINDINGS.search(desc):
        return False
    if NO_BUILD.search(desc) and not FIX_AGENT_NAME.search(desc):
        return False
    if not (IMPLEMENTER.search(desc) or FIX_BUILD.search(desc)):
        return False
    if cause_fix(desc):
        return not (cause_sensitive(desc) or CHAIN_MARK.search(desc))
    if IMPLEMENTER.search(desc) and not FIX_ROUND.search(desc):
        return max_attempt(desc) < 3 and not (SENSITIVE_MARK.search(desc) or CHAIN_MARK.search(desc) or UI_MARK.search(desc))
    return max_attempt(desc) < 3 and not (fix_sensitive(desc) or CHAIN_MARK.search(desc))


def dev_phase_dispatch(data, desc):
    """A dispatch of the lead in a /dev phase, read as lead-edit-check.py reads it: /dev loaded in the transcript, and
    this checkout has a claimed active phase or the description itself names phase work. An error here means no."""
    if data.get("agent_id"):
        return False
    try:
        path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "lead-edit-check.py")
        spec = importlib.util.spec_from_file_location("lead_edit_check", path)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        if not mod.dev_loaded(data):
            return False
        if PHASE_WORK.search(desc):
            return True
        root = mod.find_root(data["cwd"]) if isinstance(data.get("cwd"), str) else None
        return bool(root and mod.active_phase(root))
    except Exception:
        return False


def attempt_reason(desc):
    """DEV-ATTEMPT-4 for a Fix agent at attempt 4 or higher that is not the fix at the cause, else None."""
    if any(p.search(desc) for p in (RUNNER_ROLE, TRIAGE_ROLE, DEBUG_ROLE, SECURITY_ROLE, ROOT_CAUSE_PASS)):
        return None
    if ALWAYS_CAPPED.search(desc) or cause_fix(desc) or not (FIX_BUILD.search(desc) or FIX_AGENT_NAME.search(desc)):
        return None
    return ATTEMPT_REASON if max_attempt(desc) >= 4 else None


def dev_session(data):
    """The main session of a /dev run (lead-edit-check.py's reading); an error means no."""
    if data.get("agent_id"):
        return False
    try:
        path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "lead-edit-check.py")
        spec = importlib.util.spec_from_file_location("lead_edit_check", path)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        return bool(mod.dev_loaded(data))
    except Exception:
        return False


def capped_reason(desc, model=""):
    """The deny reason when `desc` names a role of at most standard tier, else None."""
    if RUNNER_ROLE.search(desc):
        return RUNNER_REASON
    if TRIAGE_ROLE.search(desc):
        return CEILING_REASON
    if ALWAYS_CAPPED.search(desc):
        return CEILING_REASON
    if DEBUG_ROLE.search(desc) or SECURITY_ROLE.search(desc):
        return None
    if sensitive_implementer(desc) and not FABLE.search(model):
        return None
    if cause_fix(desc):
        return None
    if FIX_AGENT.search(desc):
        return None if max_attempt(desc) >= 2 else CEILING_REASON + FIX_REASON
    if SECURITY_ANYWHERE.search(desc) or (SPEC_CHECK.search(desc) and DOMAIN_MODEL.search(desc)):
        return None
    if HARD_STANDARD.search(desc):
        return CEILING_REASON
    if SOFT_STANDARD.search(desc) and not MILESTONE.search(desc):
        return CEILING_REASON
    return None


def fable_subject(desc):
    """A subject fable may work on (owner 2026-12-14); UI, layout and test guards never, in any role."""
    return bool(SENSITIVE_FABLE.search(desc)) and not NEVER_SENSITIVE.search(desc)


def effort_reason(inp, desc):
    effort = inp.get("effort")
    effort = effort.strip().lower() if isinstance(effort, str) else ""
    if effort == "max":
        return EFFORT_REASON
    if effort == "xhigh" and not (SECURITY_ROLE.search(desc) and fable_subject(desc)):
        return EFFORT_REASON
    return None


def _kinds_file(data):
    session = str(data.get("session_id") or data.get("transcript_path") or "")
    if not session:
        return None
    key = hashlib.sha256(session.encode()).hexdigest()[:32]
    root = os.environ.get("DEV_FIX_KINDS_STATE") or os.path.join(tempfile.gettempdir(), "dev-fix-kinds")
    return os.path.join(root, key + ".json")


def kind_reason(data, desc):
    """Counts fix dispatches per `kind:` in this session; the deny reason for the third one, else None. Records it."""
    found = KIND.search(desc)
    path = _kinds_file(data)
    if not found or not path:
        return None
    kind = re.sub(r"[^a-z0-9äöüß]+", "-", found.group(1).strip().lower()).strip("-")
    if not kind:
        return None
    try:
        with open(path) as fh:
            counts = json.load(fh)
        counts = counts if isinstance(counts, dict) else {}
    except (OSError, ValueError):
        counts = {}
    if ROOT_CAUSE_PASS.search(desc):
        counts[kind] = 0
    elif cause_fix(desc) or CONTINUED.search(desc) or not (FIX_BUILD.search(desc) or FIX_AGENT_NAME.search(desc)):
        return None
    elif counts.get(kind, 0) >= 2:
        return KIND_REASON.format(kind=kind)
    else:
        counts[kind] = counts.get(kind, 0) + 1
    try:
        os.makedirs(os.path.dirname(path), mode=0o700, exist_ok=True)
        tmp = "%s.%d" % (path, os.getpid())
        with open(tmp, "w") as fh:
            json.dump(counts, fh)
        os.replace(tmp, path)   # a reader never sees half a file
    except OSError:
        pass
    return None


def fable_reason_missing(desc):
    """True when a fable dispatch names none of the reasons models.md gives for the critical tier."""
    if not fable_subject(desc):
        return True
    if cause_fix(desc):
        return not cause_sensitive(desc)
    if CRITICAL_MARK.search(desc) or DEBUG_ROLE.search(desc):
        return False
    if SPEC_CHECK.search(desc) and DOMAIN_MODEL.search(desc):
        return False
    if FIX_AGENT.search(desc) and not SECURITY_ROLE.search(desc):
        return max_attempt(desc) < 3 or not SENSITIVE_MARK.search(desc)
    # models.md: critical only for a Security review in a pre-release full scan; Milestone End scans are capable
    # (a bare "full" does not count: commands.md calls the Milestone End Security review "full mode" too)
    return not (SECURITY_ANYWHERE.search(desc) and PRE_RELEASE.search(desc))


def explore_type(inp):
    t = inp.get("subagent_type")
    return isinstance(t, str) and t.strip().lower().rsplit(":", 1)[-1] == "explore"


def deny(reason):
    print(json.dumps({"hookSpecificOutput": {
        "hookEventName": "PreToolUse",
        "permissionDecision": "deny",
        "permissionDecisionReason": reason,
    }}))


def main():
    try:
        data = json.load(sys.stdin)
        if data.get("tool_name") not in ("Agent", "Task"):
            return
        inp = data.get("tool_input")
        if not isinstance(inp, dict):
            return
        if inp.get("subagent_type") == "fork":
            if dev_session(data):
                deny(FORK_REASON)
            return
        desc = inp.get("description")
        desc = desc[:500] if isinstance(desc, str) else ""
        if attempt_reason(desc) and dev_phase_dispatch(data, desc):
            deny(attempt_reason(desc))
            return
        chain = CHAIN_REASON if chain_skipped(desc) and dev_phase_dispatch(data, desc) else ""
        model = inp.get("model")
        if not (isinstance(model, str) and model.strip()):
            deny(f"{REASON} {chain}".strip())
            return
        if chain:
            deny(chain)
            return
        reason = effort_reason(inp, desc)
        if not reason and FABLE.search(model) and SECURITY_ANYWHERE.search(desc) and FIX_ROUND_NAMED.search(desc):
            reason = SECURITY_ROUND_REASON
        if not reason and EXPENSIVE.search(model):
            if explore_type(inp):
                reason = EXPLORE_REASON
            else:
                reason = capped_reason(desc, model) or (
                    FABLE_REASON if FABLE.search(model) and fable_reason_missing(desc) else None)
        if not reason and FABLE.search(model) and not str(inp.get("effort") or "").strip():
            reason = EFFORT_REASON  # unnamed, it inherits the session's effort, which may be xhigh or max
        if not reason and (ROOT_CAUSE_PASS.search(desc) or dev_phase_dispatch(data, desc)):  # a pass always resets
            reason = kind_reason(data, desc)
        if reason:
            deny(reason)
    except Exception:
        return


if __name__ == "__main__":
    main()
