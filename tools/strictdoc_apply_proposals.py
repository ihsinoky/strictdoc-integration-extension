#!/usr/bin/env python3
"""Deterministic apply step for refinement-agent proposals.

Ported from spike/tools/apply_proposals.py (stage-2 WP1). Packaging
differences: paths come from the command line; a read-only --dry-run
mode runs the full validation without writing anything and can emit
a machine-readable verdict (--json-out) for the strictdoc-proposals
sensor; and validation additionally checks proposed parts against
the content hashes recorded for established children in the state
file, so a proposal cannot rewrite an established child's approved
meaning under its established UID.

This tool is the mechanical half of the proposal section 5(e) B+C
hybrid: it makes no semantic decisions. In the packaged flow it is
run by the SDoc generation stage, and only on proposals the human
approved at the refinement stage's gate, and its validation is the
deterministic half of that gate.

Approval binding (Codex WP2 review, High): stage order alone did
not bind application to the gate -- this command could be invoked
directly with any proposal file, in a project with no intent or
approval at all, and generation then minted the children. In apply
mode (not --dry-run) the tool therefore REQUIRES the approval
record written by strictdoc_record_approval.py at the gate:
--approval, --intent and --scope are mandatory, the proposals
file's sha256 is recomputed and must equal the record's, the
record's intent/scope must equal the ones passed here, and the
record must not be consumed yet. Any failure aborts before
anything is written. On a successful apply the record is stamped
consumed (single-use: one record authorises one apply run) and the
application is journalled into the state file's `applied` section
-- which is what lets the generator refuse element data carrying a
split no approved application produced. --dry-run stays
approval-free (it is the pre-gate validation); if --approval is
passed in dry-run mode the record is verified and reported, never
consumed. The record is a plain JSON file and can be forged by
anyone with write access to it: the binding ties the pipeline to
the gate, it is not a signature scheme.

Fresh-slice carry (Codex WP2 review, Medium): a newly assembled
working set (fresh per-stage slices) may lack the parts of splits
established in earlier runs. For an `already_refined` parent whose
element carries no parts, the parts recorded in the state file's
`established_parts` section are carried into the working set (the
state is authoritative for established structure; the slices
supply current content for the parents). If the state records the
split but not the parts' content (a legacy state), validation
fails explicitly instead of letting generation discover the loss
later. The generator carries the same way as a safety net. The
carry also re-applies the state's recorded link distributions
(fix package 10): the element-side records are restored where the
fresh slices lack them, and every coarse relation a recorded
distribution covers is removed — the distribution replaces it, so
a fresh-slice rerun reproduces the continuous run byte-for-byte.
The reapplication also ensures the distributed relations on every
holder present in the set (fix package 11): parts copied in
beforehand by the stage workflow acquire them exactly as carried
parts do, and data contradicting the record is refused, never
overwritten.

Validation (any failure aborts before anything is written):
- exactly one decision per element in the fixture, no unknown parents;
- a `split` part has exactly the keys {uid, title, statement} -- in
  particular no MID-like field: the agent never assigns MIDs
  (granularity criteria GC-I4);
- child UIDs follow the derivation <parent>.1, <parent>.2, ... in
  order (GC-I1) and collide with nothing;
- consistency with the generator state file: a parent whose split is
  established there may only be re-proposed identically (same child
  UIDs, and -- where the state records content hashes -- the same
  title/statement per child), and `already_refined` may only be
  claimed for established splits;
- re-applying identical parts is a no-op (idempotent), re-applying
  different parts for an already-split parent is an error.

Link distribution (stage-2 WP6; criteria GC-L3/GC-L4/GC-L5): a
split decision for an element that touches relations -- the
relations it holds (its `parents` entries) and the relations other
elements or established children hold that point at it -- must
carry `link_distributions` covering every such relation exactly
once across the whole proposal set (a relation between two
elements split in the same set is claimed by one of the two
decisions). Each entry names the relation as it currently stands
(holder, target, role) and either lists the finest-level endpoint
pairs realising it (subsets, explicit pairings when the other
endpoint is also split, or all children) or retains it at the
parent with `retain_parent` and a stated reason. A missing,
duplicated, or malformed distribution makes the proposal invalid:
links live at the finest level, and neither moving nor retaining
one is ever silent. Applying a distribution rewrites the element
data (the original entry is removed; the endpoint pairs are added
at the finest level) and records the entries verbatim on the
claiming parent's element and in the state file's
`link_distributions` section, which is what lets the generator
refuse later tampering with the record.

Usage: strictdoc_apply_proposals.py [--dry-run] [--json-out PATH]
       --elements ELEMENTS.json --state STATE.json
       [--approval RECORD.json --intent INTENT --scope SCOPE]
       [proposals.json]
Exit code 0 = valid (and applied, unless --dry-run), 1 = failure.
Standard library only.
"""

import argparse
import copy
import hashlib
import json
import re
import sys
from datetime import datetime, timezone
from pathlib import Path

from strictdoc_mid_guard import guard_message


def old_scheme_mid_message(state: dict) -> str | None:
    """Refusal message if `state` may not be loaded, else None:
    scheme-v1 MIDs in any MID-bearing location, or recorded MIDs
    that do not match their deterministic derivation. Delegates to
    the shared guard (strictdoc_mid_guard.py) so every
    state-loading tool enforces exactly the same check."""
    return guard_message(state)


ACTIONS = ("split", "no_split", "flag", "already_refined")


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


def reapply_recorded_distributions(fixture_elements: list,
                                     distributions: dict) -> tuple[list[str], list[tuple], list[tuple], list[str]]:
    """Re-apply the state's recorded link distributions to a fresh
    element set (fix package 10): restore the element-side
    distribution records the fresh slices do not carry, and remove
    every coarse relation a recorded distribution covers — the
    distribution replaces it, so the fresh set must not also emit
    the coarse entry. A record that is present but DIFFERS from the
    state's is left untouched: the already_refined restatement
    check and the generator refuse it — only absence is a fresh
    slice. Retained relations are not touched: staying at the
    parent is their recorded form.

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
    elements = {el["uid"]: el for el in fixture_elements}

    def locate(uid: str):
        el = elements.get(uid)
        if el is not None:
            return el
        for candidate in fixture_elements:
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
    for el in fixture_elements:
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


def dump(data: dict) -> str:
    return json.dumps(data, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def content_hash(part: dict) -> str:
    payload = f"{part.get('title', '')}\x00{part.get('statement', '')}"
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("proposals", help="proposals JSON written by the refinement agent")
    parser.add_argument("--elements", required=True, help="element data JSON")
    parser.add_argument("--state", required=True, help="MID/split state file (JSON)")
    parser.add_argument("--dry-run", action="store_true",
                        help="validate only; write nothing (used before the approval gate)")
    parser.add_argument("--json-out", help="write a machine-readable verdict JSON here")
    parser.add_argument("--approval",
                        help="approval record JSON (strictdoc_record_approval.py); "
                             "required in apply mode, verified if given in dry-run mode")
    parser.add_argument("--intent",
                        help="intent identifier the approval record must belong to "
                             "(required in apply mode)")
    parser.add_argument("--scope",
                        help="scope the approval record must belong to "
                             "(required in apply mode)")
    args = parser.parse_args()

    proposals_path = Path(args.proposals)
    elements_path = Path(args.elements)
    state_path = Path(args.state)

    proposals = json.loads(proposals_path.read_text(encoding="utf-8"))
    fixture = json.loads(elements_path.read_text(encoding="utf-8"))
    elements = {el["uid"]: el for el in fixture["elements"]}
    state_full: dict = {}
    state_splits: dict[str, list[str]] = {}
    state_content: dict[str, str] = {}
    state_parts: dict[str, list[dict]] = {}
    state_distributions: dict[str, list] = {}
    if state_path.exists():
        state_full = json.loads(state_path.read_text(encoding="utf-8"))
        scheme_msg = old_scheme_mid_message(state_full)
        if scheme_msg:
            print(f"FAIL: {scheme_msg}")
            return 1
        state_splits = state_full.get("splits", {})
        state_content = state_full.get("child_content", {})
        state_parts = state_full.get("established_parts", {})
        state_distributions = state_full.get("link_distributions", {})

    # --- approval binding --------------------------------------------
    # In apply mode a matching, unconsumed approval record is
    # mandatory and is checked before anything is written. In
    # dry-run mode a record, if supplied, is verified and reported
    # but a mismatch is not fatal (the gate may not have happened
    # yet) and the record is never consumed.
    approval_info: dict | None = None
    approval_error: str | None = None
    if not args.dry_run or args.approval:
        if not args.approval:
            approval_error = ("apply mode requires --approval <record>: application "
                              "is bound to the refinement gate's approval record "
                              "(written by strictdoc_record_approval.py)")
        elif not args.intent or not args.scope:
            approval_error = ("--intent and --scope are required with --approval: "
                              "the record is checked against them")
        else:
            approval_path = Path(args.approval)
            if not approval_path.exists():
                approval_error = f"approval record {approval_path} does not exist"
            else:
                record = None
                try:
                    record = json.loads(approval_path.read_text(encoding="utf-8"))
                except json.JSONDecodeError as exc:
                    approval_error = f"approval record is not valid JSON: {exc}"
                if record is not None:
                    digest = hashlib.sha256(proposals_path.read_bytes()).hexdigest()
                    if record.get("format") != "strictdoc-approval/1":
                        approval_error = "approval record has an unknown format"
                    elif (record.get("intent") != args.intent
                          or record.get("scope") != args.scope):
                        approval_error = (
                            f"approval record belongs to intent={record.get('intent')!r} "
                            f"scope={record.get('scope')!r}, not intent={args.intent!r} "
                            f"scope={args.scope!r}")
                    elif record.get("proposals_sha256") != digest:
                        approval_error = (
                            "proposal file has changed since approval: record hash "
                            f"{record.get('proposals_sha256')}, current file hash "
                            f"{digest}. Only the approved bytes may be applied; "
                            "changed proposals go back through the refinement gate")
                    elif "consumed" in record:
                        approval_error = (
                            "approval record was already consumed at "
                            f"{record['consumed'].get('at')}; one record authorises "
                            "one apply run — a further application needs a fresh "
                            "approval at the gate")
                    else:
                        approval_info = {"record": record, "path": approval_path,
                                         "proposals_sha256": digest}
    if approval_error and not args.dry_run:
        print(f"FAIL: {approval_error}")
        print("approval binding refused the application; nothing written")
        if args.json_out:
            Path(args.json_out).write_text(json.dumps({
                "tool": "strictdoc-apply-proposals", "mode": "apply",
                "valid": False, "errors": [approval_error],
                "approval": {"checked": True, "ok": False},
            }, indent=2) + "\n", encoding="utf-8")
        return 1
    if approval_error and args.dry_run:
        print(f"note: approval record did not verify ({approval_error}); "
              "dry run continues — validation does not consume approvals")
        approval_info = None

    errors: list[str] = []

    def err(msg: str) -> None:
        errors.append(msg)

    decisions = proposals.get("decisions")
    if not isinstance(decisions, list):
        print("FAIL: proposals have no decisions list")
        return 1
    seen: set[str] = set()
    carry: dict[str, list[dict]] = {}
    for dec in decisions:
        parent = dec.get("parent")
        action = dec.get("action")
        if parent in seen:
            err(f"duplicate decision for {parent}")
        seen.add(parent)
        if parent not in elements:
            err(f"decision for unknown element {parent}")
            continue
        if action not in ACTIONS:
            err(f"{parent}: unknown action {action!r}")
            continue
        established = state_splits.get(parent)
        if action == "already_refined":
            if established is None:
                err(f"{parent}: claimed already_refined but no split is established in the state file")
            if dec.get("link_distributions") is not None and \
                    dec["link_distributions"] != state_distributions.get(parent):
                # An already_refined decision may RESTATE the
                # recorded distributions (a fresh-slice rerun's
                # proposals are built from the previous run's), but
                # only verbatim: anything else is an attempt to
                # rewrite an established split's distribution record.
                err(f"{parent}: already_refined decision restates link "
                    "distributions that differ from the record in the "
                    "state file; established distributions are not "
                    "rewritten by re-proposal")
            elif not elements[parent].get("parts"):
                # Fresh-slice working set: the slices did not carry
                # the established parts. The state's recorded parts
                # are authoritative; plan to carry them into the
                # working set (in apply mode) so downstream steps see
                # the complete element data.
                recorded = state_parts.get(parent)
                if recorded is None:
                    err(f"{parent}: element data carries no parts and the state "
                        "records the split but not the parts' content (legacy "
                        "state); the established parts cannot be carried — "
                        "supply them in the element data, or migrate the state "
                        "by generating once from complete element data")
                elif [p.get("uid") for p in recorded] != established:
                    err(f"{parent}: parts recorded in the state "
                        f"{[p.get('uid') for p in recorded]} do not match the "
                        f"established split {established}")
                else:
                    # The recorded parts are a content record
                    # (uid/title/statement). Relations a recorded
                    # link distribution placed on a child are a
                    # function of the distribution record, so the
                    # carry restores them from it (WP6) — a fresh
                    # slice must reproduce the continuous run
                    # exactly, finest links included.
                    carry[parent] = [
                        {**p, **({"parents": derived}
                                  if (derived := derived_part_parents(
                                      state_distributions, p["uid"])) else {})}
                        for p in recorded
                    ]
            continue
        if action in ("no_split", "flag"):
            if established is not None:
                err(f"{parent}: action {action} contradicts the established split {established}")
            if elements[parent].get("parts"):
                err(f"{parent}: action {action} but the fixture already carries parts")
            continue
        # action == "split"
        parts = dec.get("parts")
        if not parts:
            err(f"{parent}: split decision without parts")
            continue
        child_uids: list[str] = []
        for idx, part in enumerate(parts, start=1):
            keys = set(part.keys())
            if keys != {"uid", "title", "statement"}:
                err(f"{parent}: part keys must be exactly uid/title/statement, got {sorted(keys)}")
            if any("mid" in k.lower() for k in keys):
                err(f"{parent}: part carries a MID-like field; the agent never assigns MIDs (GC-I4)")
            want_uid = f"{parent}.{idx}"
            if part.get("uid") != want_uid:
                err(f"{parent}: part #{idx} uid is {part.get('uid')!r}, derivation requires {want_uid!r} (GC-I1)")
            if not str(part.get("title", "")).strip() or not str(part.get("statement", "")).strip():
                err(f"{parent}: part {part.get('uid')} has an empty title or statement")
            recorded_hash = state_content.get(part.get("uid"))
            if recorded_hash is not None and recorded_hash != content_hash(part):
                err(f"{parent}: part {part.get('uid')} rewrites the content of an established child (state content hash mismatch)")
            child_uids.append(part.get("uid"))
        for uid in child_uids:
            if uid in elements:
                err(f"{parent}: child uid {uid} collides with an existing element")
        if established is not None and established != child_uids:
            err(f"{parent}: proposal {child_uids} contradicts the established split {established} (GC-I2)")
    # --- link distributions (WP6, GC-L3/GC-L4/GC-L5) ------------------
    # Validated set-wide, after every decision has been seen: a
    # relation between two elements split in this set is claimed by
    # exactly one of the two decisions. Relations are scanned as
    # they currently stand in the element data, with established
    # parts the slices did not carry read from the state record.
    split_children: dict[str, list[str]] = {}
    for dec in decisions:
        if dec.get("action") == "split" and dec.get("parts"):
            split_children[dec["parent"]] = [p.get("uid") for p in dec["parts"]]

    def effective_parts(uid: str) -> list[dict]:
        el = elements.get(uid)
        if el is None:
            return []
        if el.get("parts"):
            return el["parts"]
        return state_parts.get(uid) or []

    def children_of(uid: str):
        """Child UIDs if `uid` is a split parent (proposed in this
        set, established in the state, or carrying parts in the
        data); None if it is not split at all."""
        if uid in split_children:
            return split_children[uid]
        if uid in state_splits:
            return state_splits[uid]
        el = elements.get(uid)
        if el is not None and el.get("parts"):
            return [p["uid"] for p in el["parts"]]
        return None

    current_relations: set[tuple] = set()
    for el in fixture["elements"]:
        for p in el.get("parents") or []:
            current_relations.add((el["uid"], p.get("uid"), p.get("role")))
        for part in effective_parts(el["uid"]):
            for p in part.get("parents") or []:
                current_relations.add((part["uid"], p.get("uid"), p.get("role")))

    def side_options(uid: str) -> list:
        """The finest-level identities a relation endpoint on `uid`'s
        side may take: its children when it is split (the bare parent
        is retention, never a distributed endpoint), else itself."""
        children = children_of(uid)
        return list(children) if children is not None else [uid]

    claimed: dict[tuple, str] = {}
    dist_entries: list[tuple[str, dict]] = []
    for dec in decisions:
        parent = dec.get("parent")
        entries = dec.get("link_distributions")
        if dec.get("action") != "split":
            if entries and dec.get("action") != "already_refined":
                err(f"{parent}: link_distributions on a non-split decision")
            # already_refined restatements were checked verbatim
            # against the state record in the main loop; they claim
            # nothing new.
            continue
        if entries is None:
            entries = []
        if not isinstance(entries, list):
            err(f"{parent}: link_distributions is not a list")
            continue
        for entry in entries:
            if not isinstance(entry, dict):
                err(f"{parent}: link distribution entry is not an object: {entry!r}")
                continue
            if any("mid" in str(k).lower() for k in entry) or (
                    isinstance(entry.get("relation"), dict)
                    and any("mid" in str(k).lower() for k in entry["relation"])):
                err(f"{parent}: link distribution entry carries a MID-like field (GC-I4)")
                continue
            rel_obj = entry.get("relation")
            if not isinstance(rel_obj, dict) or not isinstance(
                    rel_obj.get("holder"), str) or not isinstance(
                    rel_obj.get("target"), str):
                err(f"{parent}: link distribution entry lacks a relation "
                    f"{{holder, target, role}}: {entry!r}")
                continue
            rel = (rel_obj["holder"], rel_obj["target"], rel_obj.get("role"))
            if rel not in current_relations:
                err(f"{parent}: distribution for relation {rel} that does not "
                    "exist in the element data as it currently stands")
                continue
            if parent != rel[0] and parent != rel[1]:
                err(f"{parent}: distribution claims relation {rel}, which "
                    "does not touch this decision's parent")
                continue
            if rel in claimed:
                err(f"relation {rel} is distributed by both {claimed[rel]} "
                    f"and {parent}; a relation is claimed exactly once")
                continue
            claimed[rel] = parent
            dist_entries.append((parent, entry))
            if entry.get("retain_parent"):
                if entry.get("endpoints"):
                    err(f"{parent}: relation {rel} has both retain_parent "
                        "and endpoints")
                reason = entry.get("reason")
                if not isinstance(reason, str) or not reason.strip():
                    err(f"{parent}: relation {rel} retained at the parent "
                        "without a stated reason (GC-L3 exception requires "
                        "a non-empty string reason)")
                continue
            endpoints = entry.get("endpoints")
            if not isinstance(endpoints, list) or not endpoints:
                err(f"{parent}: relation {rel} has no endpoints and is not "
                    "retained at the parent; distributing a relation to no "
                    "child is not a distribution (GC-L3)")
                continue
            seen_eps: set[tuple] = set()
            for ep in endpoints:
                if not isinstance(ep, dict) or set(ep) != {"holder", "target"}:
                    err(f"{parent}: endpoint of relation {rel} must have "
                        f"exactly holder/target: {ep!r}")
                    continue
                pair = (ep["holder"], ep["target"])
                if pair in seen_eps:
                    err(f"{parent}: duplicate endpoint {pair} for relation {rel}")
                seen_eps.add(pair)
                if ep["holder"] not in side_options(rel[0]):
                    err(f"{parent}: endpoint holder {ep['holder']} for relation "
                        f"{rel} is not the holder or one of its children "
                        f"({side_options(rel[0])})")
                if ep["target"] not in side_options(rel[1]):
                    err(f"{parent}: endpoint target {ep['target']} for relation "
                        f"{rel} is not the target or one of its children "
                        f"({side_options(rel[1])})")
    for parent in split_children:
        for rel in sorted(r for r in current_relations
                          if r[0] == parent or r[1] == parent):
            if rel not in claimed:
                err(f"{parent}: relation {rel} touches a split parent but no "
                    "decision distributes it; a split proposal for a "
                    "relation-carrying element must distribute every relation "
                    "it touches, or retain it at the parent with a reason "
                    "(GC-L3)")

    missing = sorted(set(elements) - seen)
    if missing:
        err(f"elements without a decision: {missing}")

    # Probe the recorded-distribution reapplication on a copy, so a
    # contradiction between the element data and the recorded
    # distributions is a validation error in dry-run and apply alike
    # (fix package 11): the reapplication must be complete however
    # the working set was assembled, and it never overwrites data
    # that contradicts the record.
    probe_restored, probe_replaced, probe_ensured, probe_violations = \
        reapply_recorded_distributions(copy.deepcopy(fixture["elements"]),
                                       state_distributions)
    for msg in probe_violations:
        err(msg)

    verdict = {
        "tool": "strictdoc-apply-proposals",
        "mode": "dry-run" if args.dry_run else "apply",
        "valid": not errors,
        "errors": errors,
        "decisions": {
            action: sum(1 for d in decisions if d.get("action") == action)
            for action in ACTIONS
        },
        "proposed_splits": [
            {"parent": d["parent"], "children": [p["uid"] for p in d["parts"]]}
            for d in decisions
            if d.get("action") == "split" and d.get("parts")
        ],
        "flagged": [d["parent"] for d in decisions if d.get("action") == "flag"],
        "distributed_relations": len(dist_entries),
        "parent_retained": [
            {"holder": e["relation"]["holder"], "target": e["relation"]["target"],
             "role": e["relation"].get("role"), "claimed_by": p,
             "reason": e.get("reason")}
            for p, e in dist_entries if e.get("retain_parent")
        ],
        "established_splits": sorted(state_splits),
        "carried_parts": sorted(carry),
        "approval": (
            {"checked": True, "ok": True, "intent": args.intent,
             "scope": args.scope,
             "approver": approval_info["record"].get("approver"),
             "proposals_sha256": approval_info["proposals_sha256"]}
            if approval_info else {"checked": bool(args.approval), "ok": False}
        ),
    }

    if errors:
        for msg in errors:
            print(f"FAIL: {msg}")
        print(f"\n{len(errors)} validation error(s); nothing written")
        if args.json_out:
            Path(args.json_out).write_text(json.dumps(verdict, indent=2) + "\n", encoding="utf-8")
        return 1

    if args.dry_run:
        print(f"valid: {verdict['decisions']} decisions, "
              f"{len(verdict['proposed_splits'])} proposed split(s), "
              f"{len(verdict['flagged'])} flagged; dry run, nothing written")
        if carry:
            print(f"note: established parts for {sorted(carry)} would be "
                  "carried from the state record (fresh-slice working set)")
        if probe_restored or probe_replaced or probe_ensured:
            print(f"note: recorded link distributions for "
                  f"{probe_restored} would be restored from the state "
                  f"record and {len(probe_replaced)} coarse relation(s) "
                  "they cover would be replaced by them, and "
                  f"{len(probe_ensured)} distributed relation(s) would "
                  "be restored on the holders the working set carries "
                  "(fresh-slice working set)")
        if args.json_out:
            Path(args.json_out).write_text(json.dumps(verdict, indent=2) + "\n", encoding="utf-8")
        return 0

    # Carry established parts into a fresh-slice working set first,
    # so the element data written below is complete.
    carried = 0
    for parent, parts in carry.items():
        elements[parent]["parts"] = [dict(p) for p in parts]
        carried += 1
        print(f"carried established parts for {parent} from the state record "
              f"({len(parts)} part(s)); the fresh working set did not carry them")

    # Fresh-slice carry, distributions (fix packages 10 and 11):
    # the parts carry above restores a carried child's relations
    # from the distribution record, but the record itself and the
    # fresh slices' coarse relations are also part of what the
    # state records. Re-apply them deterministically: restore the
    # element-side records where absent, remove every coarse
    # relation a recorded distribution covers (it is replaced by
    # the distribution, never emitted alongside it), and ensure the
    # distributed relations on every holder present in the set —
    # parts copied in beforehand by the stage workflow included.
    restored_records, replaced_relations, ensured_relations, \
        reapply_violations = reapply_recorded_distributions(
            fixture["elements"], state_distributions)
    if reapply_violations:
        for msg in reapply_violations:
            print(f"FAIL: {msg}")
        print("nothing written")
        return 1
    for parent in restored_records:
        print(f"restored the link distributions recorded for {parent} "
              "from the state record; the fresh working set did not "
              "carry them")
    for holder_uid, target_uid, _role in replaced_relations:
        print(f"replaced the coarse relation {holder_uid} -> "
              f"{target_uid} in the fresh working set with its "
              "recorded link distribution")
    for holder_uid, target_uid, _role in ensured_relations:
        print(f"restored the distributed relation {holder_uid} -> "
              f"{target_uid} in the fresh working set from the state "
              "record; the working set carried its holder without it")

    applied = 0
    parts_total = 0
    applied_splits: dict[str, list[str]] = {}
    newly_applied: set[str] = set()
    skipped_identical: set[str] = set()
    for dec in decisions:
        if dec["action"] != "split":
            continue
        el = elements[dec["parent"]]
        existing = el.get("parts")
        if existing is not None:
            # Identity is content identity (uid/title/statement):
            # an applied part may additionally carry `parents`
            # entries placed by a link distribution, which are not
            # part of the split's content.
            content = lambda ps: [
                {"uid": p["uid"], "title": p["title"],
                 "statement": p["statement"]} for p in ps]
            if content(existing) == content(dec["parts"]):
                print(f"skip {dec['parent']}: identical split already applied")
                skipped_identical.add(dec["parent"])
                continue
            print(f"FAIL: {dec['parent']}: fixture already carries different parts; refusing to overwrite")
            return 1
        el["parts"] = dec["parts"]
        applied += 1
        parts_total += len(dec["parts"])
        applied_splits[dec["parent"]] = [p["uid"] for p in dec["parts"]]
        newly_applied.add(dec["parent"])
        print(f"applied split of {dec['parent']}: {[p['uid'] for p in dec['parts']]}")

    # Link distributions (WP6): applied after every split of the set
    # is in place, because an entry's endpoints may name children of
    # another decision's split. The original relation entry is
    # removed and the endpoint pairs are added at the finest level;
    # retained relations stay where they are. The entries are
    # recorded verbatim on the claiming parent's element (and, in
    # the journal below, in the state), so the record of what was
    # approved travels with the data.
    dist_record: dict[str, list[dict]] = {}
    for dec in decisions:
        if dec.get("action") == "split" and dec.get("link_distributions"):
            dist_record[dec["parent"]] = dec["link_distributions"]

    def locate(uid: str):
        """The dict holding `uid`'s parents entries: the element
        itself, or one of its parts."""
        el = elements.get(uid)
        if el is not None:
            return el
        for candidate in elements.values():
            for part in candidate.get("parts") or []:
                if part.get("uid") == uid:
                    return part
        return None

    def remove_relation(rel: tuple) -> bool:
        holder = locate(rel[0])
        if holder is None:
            return False
        parents = holder.get("parents") or []
        for i, entry in enumerate(parents):
            if entry.get("uid") == rel[1] and entry.get("role") == rel[2]:
                del parents[i]
                return True
        return False

    def add_relation(holder_uid: str, target_uid: str, role) -> None:
        holder = locate(holder_uid)
        parents = holder.setdefault("parents", [])
        for entry in parents:
            if entry.get("uid") == target_uid and entry.get("role") == role:
                return  # already recorded at this endpoint
        entry = {"uid": target_uid}
        if role is not None:
            entry["role"] = role
        parents.append(entry)

    distributed = 0
    for claiming_parent, entry in dist_entries:
        if claiming_parent in skipped_identical:
            continue  # effects were applied by the original application
        if entry.get("retain_parent"):
            print(f"retained at parent: {entry['relation']} "
                  f"(reason: {entry.get('reason')})")
            continue
        rel = (entry["relation"]["holder"], entry["relation"]["target"],
               entry["relation"].get("role"))
        if not remove_relation(rel):
            print(f"FAIL: distribution of {claiming_parent}: relation {rel} "
                  "not found in the element data at apply time")
            return 1
        for ep in entry["endpoints"]:
            add_relation(ep["holder"], ep["target"], rel[2])
        distributed += 1
        print(f"distributed {rel}: "
              f"{[(ep['holder'], ep['target']) for ep in entry['endpoints']]}")
    for parent, entries in dist_record.items():
        if parent in skipped_identical:
            recorded = elements[parent].get("link_distributions")
            if recorded != entries:
                print(f"FAIL: {parent}: the split is already applied but the "
                      "element data records different link distributions "
                      f"({recorded!r}) than the proposal ({entries!r}); "
                      "distributions of an established split are not "
                      "rewritten by re-proposal -- until a deliberate, "
                      "separately approved state amendment records them, "
                      "verification names the split as a migration finding")
                return 1
            continue
        elements[parent]["link_distributions"] = entries

    if applied or carried or restored_records or replaced_relations \
            or ensured_relations:
        elements_path.write_text(dump(fixture), encoding="utf-8")
        print(f"wrote {elements_path} ({applied} split(s), {parts_total} part(s), "
              f"{carried} carried split(s), {len(restored_records)} restored "
              f"distribution record(s), {len(replaced_relations)} coarse "
              f"relation(s) replaced by their recorded distributions, "
              f"{len(ensured_relations)} distributed relation(s) restored "
              "on present holders)")
    else:
        print("nothing to apply; fixture unchanged")

    if applied:
        # Journal the application into the state file (all other
        # sections preserved verbatim): the generator refuses element
        # data carrying a split that is neither established nor
        # journalled here, and the applied parts join the durable
        # established-parts record the fresh-slice carry reads.
        entry = {
            "proposals_sha256": approval_info["proposals_sha256"],
            "approval": {
                "intent": args.intent,
                "scope": args.scope,
                "approver": approval_info["record"].get("approver"),
                "approved_at": approval_info["record"].get("approved_at"),
                "record_file": approval_info["path"].name,
            },
            "splits": applied_splits,
            "applied_at": datetime.now(timezone.utc).isoformat(),
        }
        state_full.setdefault("applied", []).append(entry)
        recorded_parts = state_full.setdefault("established_parts", {})
        for dec in decisions:
            if dec["action"] == "split" and dec["parent"] in applied_splits:
                # The established-parts record is a CONTENT record
                # (uid/title/statement — the same projection the
                # generator's snapshots and content hashes use).
                # Distribution effects (a part's `parents` entries)
                # are recorded separately in link_distributions and
                # must not leak into the content snapshot.
                recorded_parts[dec["parent"]] = [
                    {"uid": p["uid"], "title": p["title"],
                     "statement": p["statement"]}
                    for p in dec["parts"]]
        # The approved link distributions join the state record
        # (WP6): the generator refuses element data whose recorded
        # distributions differ from the state's, so the approved
        # distribution cannot be edited after the fact.
        new_dist = {p: e for p, e in dist_record.items()
                    if p in applied_splits}
        if new_dist:
            recorded_dist = state_full.setdefault("link_distributions", {})
            recorded_dist.update(new_dist)
        state_path.write_text(
            json.dumps(state_full, indent=2, sort_keys=True) + "\n",
            encoding="utf-8")
        print(f"journalled application in {state_path} "
              f"(proposals {entry['proposals_sha256'][:12]}…)")

    # Consume the approval record: one record authorises one apply
    # run, including a run that turned out to be a no-op — the
    # authorisation was exercised either way.
    record = dict(approval_info["record"])
    record["consumed"] = {
        "at": datetime.now(timezone.utc).isoformat(),
        "applied_splits": applied,
        "carried_splits": carried,
        "proposals_sha256": approval_info["proposals_sha256"],
    }
    approval_info["path"].write_text(
        json.dumps(record, indent=2) + "\n", encoding="utf-8")
    print(f"approval record consumed: {approval_info['path']}")

    if args.json_out:
        verdict["applied_splits"] = applied
        verdict["applied_parts"] = parts_total
        verdict["carried_splits"] = carried
        verdict["distributed_relations_applied"] = distributed
        verdict["restored_distribution_records"] = restored_records
        verdict["replaced_coarse_relations"] = [
            {"holder": h, "target": t, "role": r}
            for h, t, r in replaced_relations]
        verdict["ensured_distributed_relations"] = [
            {"holder": h, "target": t, "role": r}
            for h, t, r in ensured_relations]
        Path(args.json_out).write_text(json.dumps(verdict, indent=2) + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
