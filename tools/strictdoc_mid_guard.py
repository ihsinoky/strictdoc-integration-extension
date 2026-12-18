#!/usr/bin/env python3
"""Shared MID guard for every tool that loads a state file.

One helper, used by the generator, the apply tool, the return
import, the DOORS export, the ReqIF post-processor, the refinement
and unit verifiers, the approval recorder and the combined
verifier -- replacing the per-tool copies of the scheme check,
which had drifted (two verifiers scanned only the `mids` values
and accepted a scheme-v1 MID sitting in a `correspondence` key;
Codex review of MID scheme v2, section 4).

What the guard checks, over EVERY MID-bearing location of the
state (enumerated below):

1. Scheme: no MID belongs to scheme v1 (bare 32-char hex; scheme
   v2 is "M" + the same md5 digest, so every MID is a valid ReqIF
   IDENTIFIER -- docs/design/mid-scheme-change.md). Schemes are
   never mixed and established MIDs are never silently re-minted.
2. Derivation: every recorded MID equals derive_mid(scope, key)
   recomputed from the (scope, key) the state itself records for
   it. A recorded MID is only ever minted by derive_mid at the
   single minting site (the generator's MidBook); a v2-shaped
   value that does not recompute -- "M" + 32 zeroes, say -- is
   fabricated or corrupt, and the state is refused. An entry whose
   (scope, key) cannot be recovered from the state cannot be
   recomputed either; it is refused explicitly as unverifiable,
   never silently exempted.

MID-bearing locations of the state file, enumerated (audit of
MidBook.save and of every section any tool writes):

- `mids` values -- the MID map; its keys are "scope|key", which is
  what makes every entry recomputable;
- `correspondence` keys -- the ALM correspondence table is keyed
  by MID; each record carries its own `scope` and `key` (written
  by the return import, the only writer), so every key is
  recomputable and must also agree with the `mids` entry for the
  same (scope, key) when one is recorded.

Not MIDs, and therefore not guarded here: `splits` and the
`applied` journal (UIDs and content hashes), `child_content`
(sha256 content hashes), `established_parts` (child content),
`unapproved_bootstrap` (parent UIDs of splits minted under an
explicit --bootstrap run; fix package 7, F3),
`correspondence` record fields `alm_id` / `alm_attributes` (IDs
the ALM minted, not ours to derive), and `conversation.id` (a
UUID minted by the ReqIF post-processor for the ProSTEP exchange
conversation -- an identifier, but not a MID and not derived by
derive_mid).

This module is deliberately small and dependency-free so the
independent verifiers can import the guard without importing the
generator: the guard is shared infrastructure (the state format),
not generation logic. derive_mid lives here for the same reason;
strictdoc_generate.py re-exports it.

Standard library only.
"""

import hashlib
import re

# MID scheme v2 (2026-11-22): "M" + the v1 md5 hex digest. The v1
# digest is 32 lowercase hex chars and can start with a digit; a
# ReqIF IDENTIFIER is an XML ID (NCName) and cannot. The "M" prefix
# keeps every minted MID letter-leading at a fixed length of 33.
MID_PREFIX = "M"
OLD_MID_RE = re.compile(r"^[0-9a-f]{32}$")
NEW_MID_RE = re.compile(r"^M[0-9a-f]{32}$")

_SCHEME_TAIL = (
    "MIDs are now minted as 'M' + hex so every MID is a valid ReqIF "
    "IDENTIFIER (an XML ID cannot start with a digit); see "
    "docs/design/mid-scheme-change.md. Refusing to load: schemes are "
    "never mixed and established MIDs are never silently re-minted. "
    "Restore the state file from version control to recover the "
    "recorded MIDs; never delete the state file -- it also carries "
    "the ALM correspondence, the applied journal and the established "
    "splits that merge-preserving regeneration exists to keep. A "
    "genuinely new intent with no prior record starts from no state "
    "file at all (bootstrap)."
)

_DERIVATION_TAIL = (
    "A recorded MID is only ever minted by derive_mid(scope, key) at "
    "the generator's single minting site; a mismatch means the state "
    "file was edited or fabricated outside the tools. Refusing to "
    "load: restore the state file from version control; never delete "
    "it -- deletion discards the ALM correspondence, the applied "
    "journal and the established splits, and re-enters bootstrap "
    "(docs/design/mid-scheme-change.md)."
)


def derive_mid(scope: str, key: str) -> str:
    digest = hashlib.md5(
        f"aidlc-strictdoc-spike/v1|{scope}|{key}".encode()).hexdigest()
    return MID_PREFIX + digest


def _scheme_problems(state: dict) -> list[str]:
    """Locations holding scheme-v1 MIDs (bare 32-char hex)."""
    found = []
    for state_key, value in state.get("mids", {}).items():
        if isinstance(value, str) and OLD_MID_RE.match(value):
            found.append(f"mids[{state_key}] = {value}")
    for key in state.get("correspondence", {}):
        if OLD_MID_RE.match(key):
            found.append(f"correspondence key {key}")
    return found


def _derivation_problems(state: dict) -> list[str]:
    """Recorded MIDs that do not recompute from their recorded
    (scope, key), and entries whose (scope, key) cannot be
    recovered (unverifiable -- refused, not exempted)."""
    problems = []
    mids = state.get("mids", {})
    for state_key, value in mids.items():
        scope, sep, key = state_key.partition("|")
        if not sep or not scope or not key:
            problems.append(
                f"mids[{state_key}]: state key is not of the form "
                "'scope|key', so the recorded MID cannot be verified "
                "against its derivation (unverifiable)")
            continue
        if not isinstance(value, str):
            problems.append(
                f"mids[{state_key}]: recorded MID {value!r} is not a "
                "string (unverifiable)")
            continue
        expected = derive_mid(scope, key)
        if value != expected:
            problems.append(
                f"mids[{state_key}] = {value}, but "
                f"derive_mid({scope!r}, {key!r}) = {expected}")
    for mid, record in state.get("correspondence", {}).items():
        if not isinstance(record, dict) \
                or not record.get("scope") or not record.get("key"):
            problems.append(
                f"correspondence[{mid}]: record carries no scope/key, "
                "so the key MID cannot be verified against its "
                "derivation (unverifiable)")
            continue
        scope, key = record["scope"], record["key"]
        expected = derive_mid(scope, key)
        if mid != expected:
            problems.append(
                f"correspondence key {mid}, but the record's "
                f"derive_mid({scope!r}, {key!r}) = {expected}")
            continue
        recorded = mids.get(f"{scope}|{key}")
        if recorded is not None and recorded != mid:
            problems.append(
                f"correspondence key {mid} disagrees with "
                f"mids[{scope}|{key}] = {recorded} for the same "
                "(scope, key)")
    return problems


def state_problems(state: dict) -> list[str]:
    """All guard problems of a parsed state file, as refusal-ready
    message strings (empty list = the state may be loaded). Scheme
    problems are reported on their own: a v1 MID also fails
    derivation, and the scheme message is the actionable one."""
    scheme = _scheme_problems(state)
    if scheme:
        return [
            f"MID SCHEME CHANGE: this state file holds "
            f"{len(scheme)} MID(s) in the pre-2026-11-22 scheme "
            f"(bare 32-char hex): {'; '.join(scheme)}. {_SCHEME_TAIL}"
        ]
    derivation = _derivation_problems(state)
    if derivation:
        return [
            "MID DERIVATION MISMATCH: this state file records MID(s) "
            "that do not match their deterministic derivation: "
            + "; ".join(derivation) + ". " + _DERIVATION_TAIL
        ]
    return []


def guard_message(state: dict, source: str | None = None) -> str | None:
    """The refusal message for `state`, or None if it may load.
    With `source`, the message names the file; without, it speaks
    of "this state file" (tools add their own FAIL/REFUSED prefix)."""
    problems = state_problems(state)
    if not problems:
        return None
    message = problems[0]
    if source is not None:
        message = message.replace(
            "this state file", source, 1)
    return message


def refuse_bad_state(state: dict, source: str) -> None:
    """Raise SystemExit with the refusal message if `state` may
    not be loaded (for tools whose refusal idiom is SystemExit)."""
    message = guard_message(state, source)
    if message:
        raise SystemExit(message)
