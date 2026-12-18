#!/usr/bin/env python3
"""Deterministic SDoc generator for the strictdoc plugin.

Ported from spike/tools/generate.py (stage-1 spike, WP1). Differences
from the spike version are packaging and integrity only; the mapping
and the identifier derivation are unchanged:

- all paths come from the command line (--elements, --grammar, --out,
  --state) instead of the spike tree layout;
- the state file additionally records a content hash per established
  refinement child, and generation now validates EVERY established
  split before writing anything (see validate_established). The spike
  generator only compared child UID lists when the data happened to
  present a non-empty split for that parent, so deleting an entire
  established split, or rewriting a child's statement while keeping
  its UID, passed silently (Codex cross-model review of WP1,
  docs/reviews/refinement-review-codex.md). Both are refused here.

Identifier policy (proposal section 8, item 6, as decided):
- SDoc UID = the AI-DLC-style local ID from the element data (FR-001).
- SDoc MID = "M" + md5("aidlc-strictdoc-spike/v1|<scope>|<key>") hex
  digest (scheme v2, PO decision 2026-11-22; docs/design/
  mid-scheme-change.md). Scheme v1 was the bare 32-char hex digest;
  its WP2 freeze is deliberately superseded: a bare hex digest can
  start with a digit, and a ReqIF IDENTIFIER is an XML ID (NCName),
  which cannot — schema-validating ALM tools rejected such exports
  (10 pattern errors on the standard fixture, 4 on the MIDs and 6 on
  references to them). The derivation INPUT is unchanged, so v2 is a
  pure rendering change: "M" + the v1 digest, fixed length 33,
  always letter-leading, with exactly v1's collision behaviour.
  MIDs are additionally recorded in the state file; on re-runs the
  recorded MID wins, so an established MID never changes. A state
  file still holding v1 MIDs is REFUSED at load (see
  refuse_old_scheme_mids): schemes are never mixed and established
  MIDs are never silently re-minted.
- Established refinements are protected by the state file: it records
  each compound parent's split (ordered child UIDs) and each child's
  content hash. Generation refuses to run when the element data
  contradicts an established split -- removal of the whole split,
  removal or reordering of a child, or a content change under an
  established child UID -- instead of silently re-splitting or
  re-writing (which would churn the identifiers an ALM tool sees
  through ReqIF). Changing an established split is a deliberate,
  human-approved act performed on the state file, never a side
  effect of regeneration.
- Legacy state files (stage-1/WP1) carry no content hashes. On the
  first run against such a state, hashes for the established
  children are recorded without refusing (migration), and the run
  prints a notice. From that run on, the content guard is active.

Approval journal (Codex WP2 review, High): the state file may
carry an `applied` section, written only by
strictdoc_apply_proposals.py when it applies proposals under a
verified approval record. A split present in the element data that
is neither established in the state nor journalled there is
refused: child identifiers are minted only from applications the
gate approved, never from element data edited by hand. The one
exception is bootstrap — when no state file exists at all there is
no prior record to protect, and splits are recorded as established
with a printed notice (the stage-1/spike mode of operation).

Bootstrap restriction (fix package 7; final whole-set cross-review
F3): the exemption above was reachable at ANY time by deleting the
state file — and the MID guard's recovery advice recommended
exactly that, discarding the correspondence table, the applied
journal and the established parts with it. The exemption is now
restricted: when no state file exists and the element data carries
parts, generation REFUSES unless --bootstrap is passed explicitly.
With --bootstrap, the minted splits are recorded in the state's
`unapproved_bootstrap` section (parent keys), and
strictdoc_verify_all.py folds them into the generation check as
UNAPPROVED_BOOTSTRAP unfulfilled entries, so the generation sensor
names every one of them at the gate — bootstrap minting is a
declared, visible act, never a silent one. Element data without
parts needs no flag: nothing can be minted from it. Recovery from
a guard refusal is restoring the state from version control,
never deletion (see strictdoc_mid_guard.py).

Journalled content guard (Codex review of the fix packages, High;
docs/design/review-fixes-3.md): a journalled split is guarded by
content, not only by its child UID list, from the moment the apply
tool journals it. The apply tool records the applied parts in
`established_parts`; until the split's first generation establishes
it, validate_established compares the element data's parts against
that record exactly as it does for established splits, and
generation refuses on any difference — an edit between apply and
first generation must not be established as if it were the
approved content.

Established parts (Codex WP2 review, Medium): the state file also
records, per established split, the full content of its children
(`established_parts`: parent UID -> [{uid, title, statement}]),
recorded when a split is established or first seen complete. A
newly assembled working set built from fresh per-stage slices may
not carry those parts; generation then carries the recorded parts
into its in-memory working set (the state is authoritative for
established structure), so a fresh-slice rerun produces exactly
the continuous-run output. If the state records a split but not
its parts' content (a legacy state) and the element data lacks
them too, generation refuses with the established-split violation
below — the content cannot be reconstructed from hashes.

WP3 (merge-preserving regeneration, proposal section 10 items 3, 6
and 12): the state file may also carry a `correspondence` section
(MID -> {scope, key, uid, local_id, alm_id, alm_attributes}) written
by strictdoc_return_import.py, and a `conversation` section written
by strictdoc_reqif_postprocess.py. Generation preserves both
sections verbatim and never writes them. For every traceable node
with a correspondence record, the recorded ALM fields are emitted
into the SDoc as dedicated grammar fields (ALM_ID, ALM_STATUS, and
ALM_ATTRIBUTES carrying any further ALM-returned attributes as
canonical JSON), so a regeneration after an AI-DLC-side content
change updates content while the ALM-owned fields stay byte-for-byte
what the return import recorded. Field ownership is exclusive:
content fields belong to the element data (AI-DLC side); ALM fields
belong to the state (ALM side). If element data nevertheless carries
the reserved keys `alm_id` / `alm_status` / `alm_attributes` with
values that differ from the record, generation flags each one
explicitly and does NOT apply it (see alm_conflicts). With
--alm-check, the flags are also written as a check JSON (the same
flags, machine-readable) which strictdoc_verify_all.py folds into
the generation check, so the generation sensor reports them at
the gate instead of their living only on this tool's stdout
(fix package 7; final whole-set cross-review F2).

WP5 (Construction per-Unit generation): Construction elements are
numbered per Unit by core (BR{group}.{seq} in functional-design,
NFR{n}.{m} in nfr-requirements), so their bare local IDs collide
across Units, and StrictDoc rejects duplicate UIDs across the
documents of one tree (verified against 0.31.0). Such an element
carries an explicit identity `key` of "<Unit UID>:<local ID>"; the
key is the SDoc UID and the MID derivation key, while `uid` keeps
core's spelling. Parent references resolve through build_resolver:
an entry may name a `unit` for a cross-unit reference; otherwise a
reference resolves globally first, then in the referencing
element's own unit. Elements without a `key` behave exactly as
before, so established Inception MIDs never move.

WP6 (link distribution, criteria GC-L3/GC-L4/GC-L5): refinement
children emit, besides their one Refines relation to the parent,
the relations a recorded link distribution placed on them (the
part's `parents` entries in the element data, written by the apply
step from the approved proposal). The state file may carry a
`link_distributions` section (written by the apply tool, preserved
verbatim here); validate_established refuses element data whose
recorded distributions differ from the state's, and names every
established split that predates distribution — its relations stay
at parent level as a LINK DISTRIBUTION MIGRATION notice, never an
invented distribution. A fresh slice that lacks the element-side
records entirely is completed by the carry instead (fix package
10): the records are restored from the state and the coarse
relations they cover are removed, so the fresh set reproduces the
continuous run byte-for-byte; only a record that differs is
tampering. The reapplication also ensures the distributed
relations on every holder present in the set (fix package 11):
parts copied in beforehand by the stage workflow acquire them
exactly as carried parts do, and a present relation contradicting
the record is a violation, never an overwrite.

Standard library only.
"""

import argparse
import copy
import hashlib
import json
import re
import shutil
import sys
from pathlib import Path

# The MID scheme, the derivation and the shared state guard live in
# strictdoc_mid_guard.py (fix package 4: one guard for every
# state-loading tool, checking every MID-bearing location and
# verifying each recorded MID against its derivation). derive_mid
# is re-exported here; this module's minting site is unchanged.
from strictdoc_mid_guard import (  # noqa: E402,F401
    MID_PREFIX,
    NEW_MID_RE as _NEW_MID_RE,
    OLD_MID_RE as _OLD_MID_RE,
    derive_mid,
    guard_message,
    refuse_bad_state,
)


def old_scheme_mids(state: dict) -> list[str]:
    """Kept for compatibility: the scheme-v1 MIDs recorded in
    `state` (bare 32-char hex, in the mids values or as
    correspondence keys). The load-time refusal itself is the
    shared guard's (refuse_old_scheme_mids below)."""
    found = [v for v in state.get("mids", {}).values()
             if isinstance(v, str) and _OLD_MID_RE.match(v)]
    found += [k for k in state.get("correspondence", {})
              if _OLD_MID_RE.match(k)]
    return found


def refuse_old_scheme_mids(state: dict, source: str) -> None:
    """Refuse a state file the shared guard rejects: scheme-v1
    MIDs (never mixed, never silently re-minted) or recorded MIDs
    that do not match their deterministic derivation. Delegates to
    strictdoc_mid_guard.refuse_bad_state."""
    refuse_bad_state(state, source)


def derived_part_parents(distributions: dict, part_uid: str) -> list[dict]:
    """The `parents` entries a recorded link distribution placed on
    one refinement child: the endpoints naming it as holder, plus
    any relation it holds that was retained at its level. Derived
    deterministically from the distribution record (claiming
    parents in sorted order), so a fresh-slice carry restores
    exactly the relations the continuous run has."""
    out: list[dict] = []
    for claiming in sorted(distributions):
        for entry in distributions[claiming]:
            rel = entry["relation"]
            role = rel.get("role")

            def mk(target: str) -> dict:
                item = {"uid": target}
                if role is not None:
                    item["role"] = role
                return item

            if entry.get("retain_parent"):
                if rel["holder"] == part_uid:
                    out.append(mk(rel["target"]))
            else:
                for ep in entry.get("endpoints") or []:
                    if ep["holder"] == part_uid:
                        out.append(mk(ep["target"]))
    return out


def reapply_recorded_distributions(fixture: dict, distributions: dict) -> tuple[list[str], list[tuple], list[tuple], list[str]]:
    """Re-apply the state's recorded link distributions to a fresh
    element set (fix package 10): restore the element-side
    distribution records the fresh slices do not carry, and remove
    every coarse relation a recorded distribution covers — the
    distribution replaces it, so the fresh set must not also emit
    the coarse entry. A record that is present but DIFFERS from the
    state's is left untouched: validate_established refuses it as
    tampering — only absence is a fresh slice. Retained relations
    are not touched: staying at the parent is their recorded form.

    Fix package 11: the reapplication is complete regardless of how
    the parts arrived. The finest-level relations a distribution
    places are a function of the distribution record alone
    (derived_part_parents), so they are ENSURED on every holder
    present in the set — a part carried by this tool, a part copied
    in beforehand by the documented stage workflow, or an element
    holding an endpoint directly. A relation already present (same
    target, same role) is left as is (idempotent, never
    duplicated); a present relation to the same target under a
    different role contradicts the recorded distribution and is
    reported as a violation — a tamper refusal, never a silent
    overwrite. Fix package 12: the contradiction check examines
    every relation the holder carries toward the target, so the
    refusal does not depend on the order of the relation list —
    an extra role toward a distributed target contradicts the
    record wherever it appears in the list. Returns
    (restored_records, replaced_relations,
    ensured_relations, violations)."""
    restored: list[str] = []
    replaced: list[tuple] = []
    ensured: list[tuple] = []
    violations: list[str] = []
    elements = {element_key(el): el for el in fixture["elements"]}

    def locate(uid: str):
        el = elements.get(uid)
        if el is not None:
            return el
        for candidate in fixture["elements"]:
            for part in candidate.get("parts") or []:
                if part.get("uid") == uid:
                    return part
        return None

    for claiming in sorted(distributions):
        entries = distributions[claiming]
        el = elements.get(claiming)
        if el is not None and el.get("link_distributions") is None:
            el["link_distributions"] = copy.deepcopy(entries)
            restored.append(claiming)
        for entry in entries:
            if entry.get("retain_parent"):
                continue
            rel = entry["relation"]
            holder = locate(rel["holder"])
            if holder is None:
                continue
            parents = holder.get("parents") or []
            for i, p in enumerate(parents):
                if p.get("uid") == rel["target"] and p.get("role") == rel.get("role"):
                    del parents[i]
                    replaced.append((rel["holder"], rel["target"], rel.get("role")))
                    break

    # Every relation the record derives for a holder present in
    # the set, collected in derived order before anything is
    # ensured: the endpoints naming a refinement child as holder
    # (plus relations retained at its own level), however the part
    # arrived in this working set, and the endpoints landing on an
    # element that was not split (only the other side was) — its
    # coarse entry was removed above, so the endpoint entry is
    # owed on the element itself.
    wanted_entries: list[tuple[str, dict]] = []
    for el in fixture["elements"]:
        for part in el.get("parts") or []:
            for wanted in derived_part_parents(distributions,
                                               part["uid"]):
                wanted_entries.append((part["uid"], wanted))
    for claiming in sorted(distributions):
        for entry in distributions[claiming]:
            if entry.get("retain_parent"):
                continue
            role = entry["relation"].get("role")
            for ep in entry.get("endpoints") or []:
                if ep["holder"] in elements:
                    wanted = {"uid": ep["target"]}
                    if role is not None:
                        wanted["role"] = role
                    wanted_entries.append((ep["holder"], wanted))

    # The roles the record places on each (holder, target) pair.
    recorded_roles: dict[tuple[str, str], list] = {}
    for holder_uid, wanted in wanted_entries:
        roles = recorded_roles.setdefault((holder_uid, wanted["uid"]), [])
        if wanted.get("role") not in roles:
            roles.append(wanted.get("role"))

    # Contradiction check (fix package 12): examine ALL relations
    # a holder carries toward a distributed target, not just the
    # first match — the role set toward the target must be exactly
    # what the record places there, whichever order the entries
    # appear in. An extra role toward the same target contradicts
    # the recorded distribution: a tamper refusal, never a silent
    # overwrite, and nothing is ensured alongside a contradiction.
    contradicted: set[tuple[str, str]] = set()
    for (holder_uid, target_uid), roles in recorded_roles.items():
        holder = locate(holder_uid)
        if holder is None:
            continue
        placed = (f"role {roles[0]!r}" if len(roles) == 1
                  else f"roles {roles!r}")
        for p in holder.get("parents") or []:
            if p.get("uid") == target_uid and p.get("role") not in roles:
                violations.append(
                    f"{holder_uid}: the element data carries a relation "
                    f"to {target_uid} with role {p.get('role')!r}, "
                    f"but the recorded link distribution places "
                    f"{placed} on that relation; the data "
                    "contradicts the state record — refusing, not "
                    "overwriting")
                contradicted.add((holder_uid, target_uid))

    def ensure(holder_uid: str, wanted: dict) -> None:
        holder = locate(holder_uid)
        if holder is None:
            return
        if (holder_uid, wanted["uid"]) in contradicted:
            return  # refused above; never append alongside it
        parents = holder.setdefault("parents", [])
        for p in parents:
            if p.get("uid") == wanted["uid"] and \
                    p.get("role") == wanted.get("role"):
                return  # already present, exactly as recorded
        parents.append(dict(wanted))
        ensured.append((holder_uid, wanted["uid"], wanted.get("role")))

    for holder_uid, wanted in wanted_entries:
        ensure(holder_uid, wanted)
    return restored, replaced, ensured, violations


def content_hash(part: dict) -> str:
    """Hash of an established child's approved meaning: its title and
    statement, the two fields the refinement agent proposes."""
    payload = f"{part.get('title', '')}\x00{part.get('statement', '')}"
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def element_key(el: dict) -> str:
    """The element's identity in the state file and the generated
    tree. Global elements (the Inception set) are identified by
    their UID. Unit-scoped Construction elements carry an explicit
    `key` of the form "<Unit UID>:<local ID>" (e.g. "U1:BR1.1"):
    core numbers business rules and detailed NFRs per Unit, so the
    bare local ID is unique only inside its Unit, and StrictDoc
    rejects duplicate UIDs across the documents of one tree. The
    key IS the SDoc UID for such an element; the bare local ID
    stays in the element data (and in the correspondence record's
    `local_id`) exactly as core spells it. MIDs derive from the
    key, so the two Units' BR1.1 have different MIDs."""
    return el.get("key") or el["uid"]


def part_key(parent: dict, part: dict) -> str:
    """Identity of a refinement child: a keyed (unit-scoped)
    parent's children live in the same unit scope."""
    parent_key = element_key(parent)
    if ":" in parent_key:
        return f"{parent_key.split(':', 1)[0]}:{part['uid']}"
    return part["uid"]


def build_resolver(nodes: list[dict]):
    """Resolve a node's parent references to SDoc UIDs.

    A parent entry names a bare local ID, optionally with a `unit`
    field for a cross-unit reference. Resolution order: the
    explicitly unit-qualified identity; the bare ID as a global
    identity; the referencing node's own unit scope; a unique
    unit-scoped match. Anything else is returned verbatim — the
    independent verifier flags it as a dangling target, the
    generator does not guess."""
    identities = {
        element_key(n) for n in nodes if n.get("uid") is not None
    }

    def resolve(node: dict, parent: dict) -> str:
        uid = parent["uid"]
        unit = parent.get("unit")
        if unit and f"{unit}:{uid}" in identities:
            return f"{unit}:{uid}"
        if uid in identities:
            return uid
        own_unit = node.get("unit")
        if own_unit and f"{own_unit}:{uid}" in identities:
            return f"{own_unit}:{uid}"
        suffix = [k for k in identities if k.endswith(f":{uid}")]
        if len(suffix) == 1:
            return suffix[0]
        return uid

    return resolve


# ReqIF attribute LONG-NAME (as recorded by the return import) whose
# value is emitted in the dedicated ALM_STATUS grammar field; every
# other recorded ALM attribute rides in ALM_ATTRIBUTES.
ALM_STATUS_ATTRIBUTE = "ALM STATUS"

# Element-data keys reserved for ALM-owned fields. Element data that
# carries them is the AI-DLC side attempting to write ALM-owned
# fields; differing values are flagged, never applied.
RESERVED_ALM_KEYS = ("alm_id", "alm_status", "alm_attributes")


class MidBook:
    def __init__(self, state_path: Path) -> None:
        self.state_path = state_path
        self.existed = state_path.exists()
        self.mids: dict[str, str] = {}
        self.splits: dict[str, list[str]] = {}
        self.child_content: dict[str, str] = {}
        # Full content of established children, per split parent;
        # recorded by the generator (and by the apply tool for the
        # splits it applies) so a fresh-slice working set can be
        # completed from the state. See carry_established_parts.
        self.established_parts: dict[str, list[dict]] = {}
        # Applications journalled by the apply tool under verified
        # approval records. Loaded so save() preserves it verbatim;
        # the generator reads it (unapproved_splits) but never
        # modifies it.
        self.applied: list[dict] = []
        # Splits minted under an explicit --bootstrap run (fix
        # package 7, F3): parent keys recorded so verification can
        # name them as unapproved-bootstrap. Written only by a
        # bootstrap generation; preserved verbatim afterwards.
        self.unapproved_bootstrap: list[str] = []
        # WP3 sections, owned by other tools (return import /
        # post-processor). Loaded so save() preserves them verbatim;
        # the generator never modifies them.
        self.correspondence: dict[str, dict] = {}
        self.conversation: dict = {}
        # WP6 section, owned by the apply tool: the approved link
        # distributions per split parent (criteria GC-L3), recorded
        # at apply time. Loaded so save() preserves it verbatim and
        # validate_established can refuse element data whose
        # recorded distributions differ from it.
        self.link_distributions: dict[str, list] = {}
        if self.existed:
            data = json.loads(state_path.read_text(encoding="utf-8"))
            refuse_old_scheme_mids(data, f"state file {state_path}")
            self.mids = data.get("mids", {})
            self.splits = data.get("splits", {})
            self.child_content = data.get("child_content", {})
            self.established_parts = data.get("established_parts", {})
            self.applied = data.get("applied", [])
            self.unapproved_bootstrap = data.get("unapproved_bootstrap", [])
            self.correspondence = data.get("correspondence", {})
            self.conversation = data.get("conversation", {})
            self.link_distributions = data.get("link_distributions", {})

    def mid(self, scope: str, key: str) -> str:
        state_key = f"{scope}|{key}"
        if state_key not in self.mids:
            self.mids[state_key] = derive_mid(scope, key)
        return self.mids[state_key]

    def check_split(self, parent: str, children: list[str]) -> None:
        recorded = self.splits.get(parent)
        if recorded is not None and recorded != children:
            raise SystemExit(
                f"REFINEMENT STABILITY VIOLATION: established split of {parent} "
                f"is {recorded}, data now says {children}. Refusing to "
                "re-split silently; update the state file deliberately."
            )
        self.splits[parent] = children

    def alm_record(self, mid: str) -> dict | None:
        return self.correspondence.get(mid)

    def save(self) -> None:
        payload: dict = {
            "mids": self.mids,
            "splits": self.splits,
            "child_content": self.child_content,
        }
        # Preserve the sections owned by other tools exactly as
        # loaded; they are only written when present, so older state
        # files keep their exact shape until a tool first adds them.
        if self.established_parts:
            payload["established_parts"] = self.established_parts
        if self.applied:
            payload["applied"] = self.applied
        if self.unapproved_bootstrap:
            payload["unapproved_bootstrap"] = self.unapproved_bootstrap
        if self.link_distributions:
            payload["link_distributions"] = self.link_distributions
        if self.correspondence:
            payload["correspondence"] = self.correspondence
        if self.conversation:
            payload["conversation"] = self.conversation
        self.state_path.write_text(
            json.dumps(payload, indent=2, sort_keys=True) + "\n",
            encoding="utf-8",
        )


def journal_map(book: MidBook) -> dict[str, list[str]]:
    """Every split an approved application journalled into the state:
    parent UID -> ordered child UIDs, as recorded by the apply tool."""
    journalled: dict[str, list[str]] = {}
    for entry in book.applied:
        for parent, children in (entry.get("splits") or {}).items():
            journalled[parent] = children
    return journalled


def pending_journalled(book: MidBook) -> dict[str, list[str]]:
    """Journalled splits generation has not established yet (not in
    book.splits). Until their first generation they are guarded by
    the journal: the parts the apply tool recorded at apply time
    (established_parts) are the approved content, and the element
    data must match them exactly -- an edit between apply and the
    first generation must refuse, not be established as if approved
    (Codex review of the fix packages, High; docs/design/
    review-fixes-3.md)."""
    return {p: c for p, c in journal_map(book).items()
            if p not in book.splits}


def validate_established(fixture: dict, book: MidBook) -> tuple[list[str], int, list[str]]:
    """Check the element data against every established split, and
    against every journalled-but-not-yet-established split.

    Returns (violations, migrated, migration) where `migrated` counts
    established children whose content hash was recorded for the
    first time (legacy state migration), and `migration` lists the
    established split parents that predate link distribution (WP6):
    neither the state nor the element data records distributions
    for them, so their relations remain at parent level — a named
    migration finding, never an invented distribution. Any
    violation means generation must refuse: outputs built on a
    silently altered split would publish different nodes under
    established identifiers.
    """
    violations: list[str] = []
    migrated = 0
    migration: list[str] = []
    elements = {element_key(el): el for el in fixture["elements"]}
    pending = pending_journalled(book)
    for parent, children in sorted({**book.splits, **pending}.items()):
        el = elements.get(parent)
        if el is not None:
            state_dist = book.link_distributions.get(parent)
            data_dist = el.get("link_distributions")
            if state_dist is not None and data_dist != state_dist:
                violations.append(
                    f"link distributions recorded in the element data for "
                    f"{parent} differ from the distributions recorded in "
                    "the state at apply time; the approved distribution "
                    "cannot be edited after the fact — amend the state "
                    "deliberately (human-approved) instead"
                )
            elif state_dist is None and data_dist is not None:
                violations.append(
                    f"element data records link distributions for {parent} "
                    "that no approved application recorded in the state; "
                    "distributions are minted only by the apply step "
                    "under an approval record"
                )
            elif state_dist is None and parent in book.splits:
                migration.append(parent)
        kind = "journalled" if parent in pending else "established"
        el = elements.get(parent)
        if el is None:
            violations.append(
                f"{kind} split parent {parent} no longer exists in the "
                f"element data (recorded children: {children})"
            )
            continue
        parts = el.get("parts")
        if not parts:
            violations.append(
                f"{kind} split of {parent} was removed from the element "
                f"data (recorded children: {children}); removal would silently "
                "delete established nodes while their MIDs stay on record"
            )
            continue
        if [p["uid"] for p in parts] != children:
            # check_split reports this too; skip per-child checks here.
            continue
        if parent in pending:
            saved = book.established_parts.get(parent)
            snapshot = [
                {"uid": p["uid"], "title": p["title"], "statement": p["statement"]}
                for p in parts
            ]
            if saved is None:
                violations.append(
                    f"journalled split of {parent} has no parts recorded "
                    "at apply time; there is no approved content to "
                    "validate the element data against"
                )
            elif saved != snapshot:
                violations.append(
                    f"journalled split of {parent}: child content in the "
                    "element data differs from the parts recorded at "
                    "apply time under the approval record; the approved "
                    "content cannot be edited between apply and the "
                    "first generation"
                )
            continue
        by_uid = {p["uid"]: p for p in parts}
        for child in children:
            recorded = book.child_content.get(child)
            current = content_hash(by_uid[child])
            if recorded is None:
                book.child_content[child] = current
                migrated += 1
            elif recorded != current:
                violations.append(
                    f"established child {child} of {parent} changed content "
                    "(title/statement) while keeping its UID; an established "
                    "child's approved meaning cannot be rewritten in place"
                )
    return violations, migrated, migration


def parent_level_relations(fixture: dict, parent: str, children: list[str]) -> list[str]:
    """The relations an undistributed split parent still carries at
    parent level, as "holder -> target" strings: the parent's own
    `parents` entries, and entries in other elements (or their
    parts) that point at the parent. The children's decomposition
    relations (Refines to the parent) are not parent-level links.
    Used to name migration findings precisely."""
    found: list[str] = []
    elements = {element_key(el): el for el in fixture["elements"]}
    el = elements.get(parent)
    if el is not None:
        for p in el.get("parents") or []:
            found.append(f"{parent} -> {p['uid']}")
    child_set = set(children)
    for other in fixture["elements"]:
        holders = [(element_key(other), other.get("parents") or [])]
        for part in other.get("parts") or []:
            holders.append((part["uid"], part.get("parents") or []))
        for holder_uid, parents in holders:
            if holder_uid in child_set:
                continue  # decomposition relations of the children
            for p in parents:
                if p["uid"] == parent:
                    found.append(f"{holder_uid} -> {parent}")
    return found


def carry_established_parts(fixture: dict, book: MidBook) -> tuple[list[str], int, list[str], list[str], list[tuple], list[tuple]]:
    """Complete a fresh-slice working set from the state record.

    For every established split -- and every journalled split an
    approved application recorded but generation has not yet
    established -- whose parent element carries no parts in the
    element data, inject the parts recorded in the state (in memory
    only — the generator never writes element data). For every
    established split whose parts ARE present, record their content
    in the state if it is not recorded yet (legacy migration,
    counted). Finally, re-apply the state's recorded link
    distributions to the set (fix packages 10 and 11): the
    element-side records are restored where absent, the coarse
    relations the distributions cover are removed, and the
    distributed relations are ensured on their holders — present
    parts included, however they arrived — so a fresh slice
    reproduces the continuous run exactly, records and finest
    links included.
    Returns (carried, recorded, violations, restored_records,
    replaced_relations, ensured_relations): a recorded-parts entry
    that contradicts the element data or the recorded split is a
    violation, never a silent preference for either side.
    """
    carried: list[str] = []
    recorded = 0
    violations: list[str] = []
    elements = {element_key(el): el for el in fixture["elements"]}
    pending = pending_journalled(book)
    for parent, children in sorted({**book.splits, **pending}.items()):
        el = elements.get(parent)
        if el is None:
            continue  # validate_established reports the missing parent
        parts = el.get("parts")
        saved = book.established_parts.get(parent)
        if parts:
            snapshot = [
                {"uid": p["uid"], "title": p["title"], "statement": p["statement"]}
                for p in parts
            ]
            if saved is None:
                # Recording first-seen content is the legacy migration
                # for ESTABLISHED splits only. A journalled split's
                # content was recorded by the apply tool; if it is
                # absent, validate_established refuses -- never
                # record unverified content here.
                if parent not in pending and [p["uid"] for p in parts] == children:
                    book.established_parts[parent] = snapshot
                    recorded += 1
            elif saved != snapshot:
                violations.append(
                    f"parts recorded in the state for {parent} "
                    "differ from the parts in the element data; the state "
                    "record and the element data disagree about a "
                    "recorded split's content"
                )
            continue
        if saved is not None:
            if [p["uid"] for p in saved] != children:
                violations.append(
                    f"parts recorded in the state for {parent} "
                    f"({[p['uid'] for p in saved]}) do not match the "
                    f"established split {children}"
                )
                continue
            # The recorded parts are a content record
            # (uid/title/statement). Relations a recorded link
            # distribution placed on a child are a function of the
            # distribution record, so the carry restores them from
            # it (WP6) — a fresh slice must reproduce the continuous
            # run exactly, finest links included.
            el["parts"] = [
                {**p, **({"parents": derived}
                          if (derived := derived_part_parents(
                              book.link_distributions, p["uid"])) else {})}
                for p in saved
            ]
            carried.append(parent)
        # No recorded content and no parts: validate_established
        # reports the removal (legacy state — hashes cannot
        # reconstruct content).
    restored, replaced, ensured, dist_violations = \
        reapply_recorded_distributions(fixture, book.link_distributions)
    violations.extend(dist_violations)
    return carried, recorded, violations, restored, replaced, ensured


def unapproved_splits(fixture: dict, book: MidBook,
                      bootstrap: bool = False) -> tuple[list[str], list[str]]:
    """Splits present in the element data that no approved
    application produced, as (problems, bootstrap_parents).

    With a state file: established splits are fine; a split
    journalled in the state's `applied` section (written by the
    apply tool under a verified approval record) is fine; anything
    else would mint child identifiers without the gate and is a
    problem.

    Without a state file (bootstrap): there is no prior record to
    protect, but the exemption is no longer unconditional (fix
    package 7, F3). Element data carrying parts mints splits only
    under an explicit --bootstrap flag; the minted parents are
    returned as `bootstrap_parents` so main() records them in the
    state's `unapproved_bootstrap` section, where verification
    names them. Without the flag, every part-carrying element is
    a problem: deleting a state file must not silently re-enter
    bootstrap minting."""
    if not book.existed:
        parents = [element_key(el) for el in fixture["elements"]
                   if el.get("parts")]
        if bootstrap:
            return [], parents
        return [
            f"split of {parent} is present in the element data but no "
            "state file exists and --bootstrap was not given; refusing "
            "to mint child identifiers under the bootstrap exemption "
            "without the explicit flag (a deleted state file must not "
            "silently re-enter bootstrap: restore the state from "
            "version control, or pass --bootstrap for a genuinely new "
            "intent -- bootstrap splits are recorded in the state as "
            "unapproved-bootstrap and named at verification)"
            for parent in parents
        ], []
    journalled = journal_map(book)
    problems: list[str] = []
    for el in fixture["elements"]:
        parts = el.get("parts")
        if not parts:
            continue
        parent = element_key(el)
        if parent in book.splits:
            continue  # established; validate_established guards it
        child_uids = [p["uid"] for p in parts]
        if journalled.get(parent) == child_uids:
            continue
        problems.append(
            f"split of {parent} ({child_uids}) is present in the element "
            "data but is neither established in the state nor journalled "
            "as applied under an approval record; refusing to mint child "
            "identifiers without the approval-bound apply step "
            "(strictdoc-apply-proposals with --approval)"
        )
    return problems, []


def alm_emission(record: dict | None) -> tuple[str | None, str | None, dict]:
    """The ALM-owned field values a correspondence record contributes
    to an SDoc node: (ALM_ID, ALM_STATUS, remaining attributes carried
    by ALM_ATTRIBUTES). This is the single rendering of a record, used
    both when emitting and when checking element data for conflicts,
    so the two can never drift apart."""
    if not record:
        return None, None, {}
    attrs = record.get("alm_attributes") or {}
    rest = {k: v for k, v in attrs.items() if k != ALM_STATUS_ATTRIBUTE}
    return record.get("alm_id"), attrs.get(ALM_STATUS_ATTRIBUTE), rest


def alm_conflicts(fixture: dict, book: MidBook) -> list[str]:
    """Flag element-data attempts to write ALM-owned fields.

    Element data is the AI-DLC side's input. If it carries any of the
    reserved keys (alm_id / alm_status / alm_attributes) with a value
    that differs from what the correspondence record holds, that is
    the AI-DLC side trying to change an ALM-owned field: the attempt
    is reported here and generation proceeds with the recorded values
    (the reserved keys are never read as content). Values that match
    the record exactly are not conflicts.
    """
    flags: list[str] = []

    def check(item: dict, key: str) -> None:
        uid = item.get("uid")
        if not uid or not any(k in item for k in RESERVED_ALM_KEYS):
            return
        record = book.alm_record(book.mid("node", key))
        exp_id, exp_status, exp_rest = alm_emission(record)
        expected = {"alm_id": exp_id, "alm_status": exp_status,
                    "alm_attributes": exp_rest}
        for key in RESERVED_ALM_KEYS:
            if key not in item:
                continue
            given = item[key]
            if key == "alm_attributes" and given is None:
                given = {}
            if given != expected[key]:
                flags.append(
                    f"{uid} {key}: element data says "
                    f"{json.dumps(given, ensure_ascii=False, sort_keys=True)}, "
                    f"recorded ALM value is "
                    f"{json.dumps(expected[key], ensure_ascii=False, sort_keys=True)}"
                )

    for el in fixture["elements"]:
        check(el, element_key(el))
        for part in el.get("parts") or []:
            check(part, part_key(el, part))
    return flags


def expand_elements(fixture: dict, book: MidBook) -> list[dict]:
    """Apply refinement: a compound element yields itself plus one node
    per recorded atomic part (children refine the parent)."""
    nodes: list[dict] = []
    for el in fixture["elements"]:
        nodes.append(el)
        parts = el.get("parts")
        if parts:
            book.check_split(element_key(el), [p["uid"] for p in parts])
            for part in parts:
                book.child_content.setdefault(part["uid"], content_hash(part))
                # The child's relations: exactly one decomposition
                # relation (Refines to the parent, GC-L1), plus the
                # relations a recorded link distribution placed on
                # this child (GC-L3, WP6) -- the part's own `parents`
                # entries, written by the apply step from the
                # approved proposal.
                child_parents = [{"uid": el["uid"], "role": "Refines"}]
                key = part_key(el, part)
                if key != part["uid"]:
                    child_parents = [
                        {"uid": el["uid"], "unit": el.get("unit"),
                         "role": "Refines"}
                    ]
                child_parents += [dict(p) for p in part.get("parents") or []]
                child = {
                    "uid": part["uid"],
                    "type": el["type"],
                    "category": el.get("category"),
                    "unit": el.get("unit"),
                    "title": part["title"],
                    "statement": part["statement"],
                    "artifact": el.get("artifact"),
                    "doc": el["doc"],
                    "section": el["section"],
                    "parents": child_parents,
                }
                if key != part["uid"]:
                    child["key"] = key
                nodes.append(child)
    # TEXT (id-less artifact) nodes: the MID key is
    # doc|section|artifact for the FIRST note of that triple; the
    # n-th note sharing the triple (n >= 2) gets "|n" appended
    # (fix package 7, F4). The bare key excluded the text, so two
    # notes from one artifact in one section minted the SAME MID:
    # the generator exited 0 and only StrictDoc failed later, on
    # MID uniqueness. The ordinal is assigned in fixture order,
    # which is the emission order, so the same input yields the
    # same keys -- and the same MIDs -- on every regeneration,
    # while every previously valid single-note key (and its
    # established MID) is unchanged. (A duplicate set never
    # produced a valid tree before, so no established MID can
    # sit under a suffixed key.)
    occurrences: dict[str, int] = {}
    for note in fixture.get("id_less_artifacts", []):
        base = f"{note['doc']}|{note['section']}|{note['file']}"
        occurrences[base] = occurrences.get(base, 0) + 1
        n = occurrences[base]
        nodes.append(
            {
                "uid": None,
                "type": "TEXT",
                "statement": note["text"],
                "doc": note["doc"],
                "section": note["section"],
                "artifact": note["file"],
                "text_key": base if n == 1 else f"{base}|{n}",
            }
        )
    return nodes


def emit_node(node: dict, book: MidBook, resolve=None) -> str:
    tag = node["type"]
    lines = [f"[{tag}]"]
    if tag == "TEXT":
        # text_key is assigned by expand_elements (occurrence-aware;
        # see there). The fallback keeps the legacy key for a node
        # built outside expand_elements.
        key = node.get("text_key") or (
            f"{node['doc']}|{node['section']}|{node['artifact']}")
        mid = book.mid("text", key)
        lines.append(f"MID: {mid}")
        lines.append(f"STATEMENT: {node['statement']}")
        return "\n".join(lines)
    mid = book.mid("node", element_key(node))
    lines.append(f"MID: {mid}")
    lines.append(f"UID: {element_key(node)}")
    lines.append(f"TITLE: {node['title']}")
    lines.append(f"STATEMENT: {node['statement']}")
    if tag == "REQUIREMENT" and node.get("category"):
        lines.append(f"CATEGORY: {node['category']}")
    if tag == "DESIGN_ELEMENT" and node.get("unit"):
        lines.append(f"UNIT: {node['unit']}")
    if node.get("artifact"):
        lines.append(f"ARTIFACT: {node['artifact']}")
    alm_id, alm_status, alm_rest = alm_emission(book.alm_record(mid))
    if alm_id is not None:
        lines.append(f"ALM_ID: {alm_id}")
    if alm_status is not None:
        lines.append(f"ALM_STATUS: {alm_status}")
    if alm_rest:
        lines.append(
            "ALM_ATTRIBUTES: "
            + json.dumps(alm_rest, sort_keys=True, ensure_ascii=False)
        )
    parents = node.get("parents") or []
    if parents:
        lines.append("RELATIONS:")
        for parent in parents:
            lines.append("- TYPE: Parent")
            target = resolve(node, parent) if resolve else parent["uid"]
            lines.append(f"  VALUE: {target}")
            if parent.get("role"):
                lines.append(f"  ROLE: {parent['role']}")
    return "\n".join(lines)


def emit_document(doc: dict, nodes: list[dict], book: MidBook, resolve=None) -> str:
    short = doc["uid"].removeprefix("DOC-")
    blocks = [
        "\n".join(
            [
                "[DOCUMENT]",
                f"MID: {book.mid('doc', doc['uid'])}",
                f"TITLE: {doc['title']}",
                f"UID: {doc['uid']}",
                "OPTIONS:",
                "  ENABLE_MID: True",
                "",
                "[GRAMMAR]",
                "IMPORT_FROM_FILE: aidlc_grammar.sgra",
            ]
        )
    ]
    sections: list[str] = []
    for node in nodes:
        if node["section"] not in sections:
            sections.append(node["section"])
    for idx, section in enumerate(sections, start=1):
        sec_uid = f"SEC-{short}-{idx}"
        head = "\n".join(
            [
                "[[SECTION]]",
                f"MID: {book.mid('section', sec_uid)}",
                f"UID: {sec_uid}",
                f"TITLE: {section}",
            ]
        )
        body = [n for n in nodes if n["section"] == section]
        inner = "\n\n".join(emit_node(n, book, resolve) for n in body)
        blocks.append(f"{head}\n\n{inner}\n\n[[/SECTION]]")
    return "\n\n".join(blocks) + "\n"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--elements", required=True, help="element data JSON")
    parser.add_argument("--grammar", required=True, help="shared .sgra grammar file")
    parser.add_argument("--out", required=True, help="output directory for .sdoc files")
    parser.add_argument("--state", required=True, help="MID/split state file (JSON)")
    parser.add_argument("--bootstrap", action="store_true",
                        help="explicitly license bootstrap minting: with NO "
                             "state file, element data carrying parts mints "
                             "splits only under this flag, and the minted "
                             "splits are recorded in the state as "
                             "unapproved-bootstrap (named at verification). "
                             "Without it, part-carrying data with no state "
                             "file is refused")
    parser.add_argument("--alm-check", required=False, default=None,
                        help="write the ALM field-conflict flags as a check "
                             "JSON at this path (same flags as printed), for "
                             "strictdoc_verify_all.py to fold into the "
                             "generation check the sensor reads")
    args = parser.parse_args()

    elements_path = Path(args.elements)
    grammar_path = Path(args.grammar)
    out_dir = Path(args.out)
    state_path = Path(args.state)

    fixture = json.loads(elements_path.read_text(encoding="utf-8"))
    book = MidBook(state_path)

    carried, parts_recorded, carry_violations, restored_records, \
        replaced_relations, ensured_relations = \
        carry_established_parts(fixture, book)
    for parent in carried:
        print(f"notice: carried established parts for {parent} from the "
              "state record (the element data carried none — fresh-slice "
              "working set)")
    for parent in restored_records:
        print(f"notice: restored the link distributions recorded for "
              f"{parent} from the state record (the element data "
              "carried none — fresh-slice working set)")
    for holder_uid, target_uid, _role in replaced_relations:
        print(f"notice: replaced the coarse relation {holder_uid} -> "
              f"{target_uid} in the element data with its recorded "
              "link distribution (fresh-slice working set)")
    for holder_uid, target_uid, _role in ensured_relations:
        print(f"notice: restored the distributed relation "
              f"{holder_uid} -> {target_uid} from the state record; "
              "the working set carried its holder without it "
              "(fresh-slice working set)")
    if parts_recorded:
        print(f"notice: recorded established parts for {parts_recorded} "
              "split(s) in the state (content record migration); the "
              "fresh-slice carry is available for them from this run on")

    violations, migrated, migration = validate_established(fixture, book)
    for parent in migration:
        coarse = parent_level_relations(fixture, parent,
                                         book.splits.get(parent, []))
        if coarse:
            print(f"LINK DISTRIBUTION MIGRATION: established split of "
                  f"{parent} predates link distribution (WP6); no "
                  f"distributions are recorded for it, so its relations "
                  f"remain at parent level: {coarse}. Named, not "
                  "invented: distributions for an established split "
                  "require a deliberate, separately approved state "
                  "amendment.")
    split_problems, bootstrap_parents = unapproved_splits(
        fixture, book, bootstrap=args.bootstrap)
    violations = carry_violations + violations + split_problems

    # ALM field conflicts are computed (and, with --alm-check,
    # written as a check file) even when split-integrity violations
    # refuse the run below: the flags are a property of the input,
    # and the check file is how they reach the gate (F2).
    flags = alm_conflicts(fixture, book)
    for flag in flags:
        print(f"ALM FIELD CONFLICT (flagged, not applied): {flag}")
    if flags:
        print(
            f"{len(flags)} ALM field conflict(s) flagged and NOT applied; "
            "ALM-owned fields change only via strictdoc_return_import.py"
        )
    if args.alm_check:
        Path(args.alm_check).write_text(
            json.dumps({
                "tool": "strictdoc-alm-check",
                "source": "generation",
                "conflicts": flags,
                "conflict_count": len(flags),
            }, indent=2) + "\n",
            encoding="utf-8",
        )
        print(f"wrote {args.alm_check}: {len(flags)} ALM field conflict(s)")

    if violations:
        for violation in violations:
            print(f"REFINEMENT STABILITY VIOLATION: {violation}")
        print(
            f"\n{len(violations)} split-integrity violation(s); "
            "nothing written. Correct the element data, or amend the "
            "state file deliberately (human-approved) and re-run."
        )
        return 1
    if migrated:
        print(
            f"notice: recorded content hashes for {migrated} established "
            "child(ren) (legacy state migration); the content guard is "
            "active from this run on"
        )

    out_dir.mkdir(parents=True, exist_ok=True)
    nodes = expand_elements(fixture, book)
    if bootstrap_parents:
        # The splits expand_elements just established were minted
        # under the explicit --bootstrap flag, with no approval
        # record. Record them in the state before saving so
        # verification names every one (F3: no silent minting).
        book.unapproved_bootstrap = sorted(
            set(book.unapproved_bootstrap) | set(bootstrap_parents))
        for parent in bootstrap_parents:
            print(f"notice: bootstrap generation minted the split of "
                  f"{parent} with no approval record (--bootstrap); "
                  "recorded in the state as unapproved-bootstrap and "
                  "named at verification")
    resolve = build_resolver(nodes)
    docs = {d["uid"]: d for d in fixture["documents"]}
    files = {d["uid"]: d["file"] for d in fixture["documents"]}
    for doc_uid, doc in docs.items():
        doc_nodes = [n for n in nodes if n["doc"] == doc_uid]
        text = emit_document(doc, doc_nodes, book, resolve)
        (out_dir / files[doc_uid]).write_text(text, encoding="utf-8")
        print(f"wrote {out_dir / files[doc_uid]} ({len(doc_nodes)} nodes)")
    shutil.copyfile(grammar_path, out_dir / grammar_path.name)
    book.save()
    print(f"total nodes: {len(nodes)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
