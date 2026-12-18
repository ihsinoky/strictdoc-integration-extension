#!/usr/bin/env python3
"""Proposal-driven verifier for the stage-2 WP1 refinement exercise.

Ported from spike/tools/verify_refinement.py: the checks are
unchanged; paths come from --generated / --state / positionals
instead of the spike tree layout. Packaging additions: a check
counter, an optional --json-out verdict (consumed by the
strictdoc-refinement sensor), and the GC-L4 follow-up list --
children proposed by this run that nothing traces to yet, which
must be reported as open follow-ups, never silently (proposal
section 5(c) decision: no silent unfulfilled states).

Unlike verify_sdoc.py (which checks against the hand-authored
expectation.json), this verifier derives its expectations from the
refinement agent's proposals file itself and cross-checks three
independent artefacts against each other:

  proposals JSON  <->  generated .sdoc (parsed directly)
                  <->  generator state file (.mid-state.json)

Checks:
- every split decision's children exist in the SDoc, with TITLE and
  STATEMENT exactly as proposed, and exactly the proposed relations
  each: the one Parent/Refines relation to the proposed parent
  (criteria GC-L1) plus the relations the proposal's link
  distributions placed on that child (GC-L3, stage-2 WP6) — no
  more, no less;
- link distributions (WP6): the state file's recorded distributions
  for each claiming parent equal the proposal's entries; a split
  parent no longer carries a relation its distribution moved to
  children; a parent-retained relation (the GC-L3 exception) is
  still carried by its holder and is FLAGGED in the output and the
  verdict JSON, never passed over silently — the flag derives from
  the state record (fix package 10), so it appears on every
  verification of the tree, not only on runs whose proposals
  restate the retention;
- established splits that predate link distribution (no recorded
  distributions in the state) and still carry relations at parent
  level are reported as MIGRATION findings — named, with the
  relations listed; not failures, and never silently "fixed" by
  inventing distributions;
- the state file's recorded split for each split parent equals the
  proposed child UID list, and the MID in the state file equals the
  MID written in the SDoc for every child;
- all MIDs in the generated SDoc are unique;
- the proposals assign no MID anywhere (the agent never assigns MIDs,
  GC-I4) -- any key containing "mid" in a decision fails the run;
- `already_refined` decisions match the state file exactly;
- `no_split` decisions produced no children in the SDoc (checked for
  every no_split parent: no node refines it, no <parent>.<n> UID);
- totals move by the proposal-derived amounts: the number of child
  nodes found in the SDoc equals the number of proposed parts, and
  the number of Refines relations to newly split parents equals the
  same number.

Usage: verify_refinement.py [proposals.json]
Exit code 0 = all checks pass, 1 = at least one failed.
Standard library only.
"""

import json
import re
import sys
from pathlib import Path

import argparse

from strictdoc_mid_guard import NEW_MID_RE, guard_message

_ap = argparse.ArgumentParser(description="Verify refinement proposals against generated SDoc and state.")
_ap.add_argument("--generated", required=True, help="directory containing the generated .sdoc files")
_ap.add_argument("--state", required=True, help="MID/split state file (JSON)")
_ap.add_argument("--json-out", help="write a machine-readable verdict JSON here")
_ap.add_argument("proposals", nargs="?", help="proposals JSON written by the refinement agent")
_args = _ap.parse_args()
GEN = Path(_args.generated)
STATE = Path(_args.state)
NODE_TAGS = ("REQUIREMENT", "DESIGN_ELEMENT", "VERIFICATION", "TEXT")

failures: list[str] = []
checks_total = 0


def check(label: str, ok: bool, detail: str = "") -> None:
    global checks_total
    checks_total += 1
    print(f"{'PASS' if ok else 'FAIL'}: {label}" + (f" ({detail})" if detail else ""))
    if not ok:
        failures.append(label)


def parse_sdoc(path: Path) -> list[dict]:
    nodes = []
    current = None
    in_relations = False
    pending_rel = None
    for line in path.read_text(encoding="utf-8").splitlines():
        m = re.fullmatch(r"\[([A-Z_]+)\]", line)
        if m and m.group(1) in NODE_TAGS:
            current = {"tag": m.group(1), "uid": None, "mid": None,
                       "title": None, "statement": None, "relations": []}
            nodes.append(current)
            in_relations = False
            continue
        if line.startswith("[["):
            current = None
            in_relations = False
            continue
        if line == "":
            in_relations = False
            continue
        if current is None:
            continue
        if line.startswith("MID: "):
            current["mid"] = line[5:]
        elif line.startswith("UID: "):
            current["uid"] = line[5:]
        elif line.startswith("TITLE: "):
            current["title"] = line[7:]
        elif line.startswith("STATEMENT: "):
            current["statement"] = line[11:]
        elif line == "RELATIONS:":
            in_relations = True
        elif in_relations and line.startswith("- TYPE: "):
            pending_rel = {"type": line[8:], "value": None, "role": None}
            current["relations"].append(pending_rel)
        elif in_relations and line.startswith("  VALUE: "):
            pending_rel["value"] = line[9:]
        elif in_relations and line.startswith("  ROLE: "):
            pending_rel["role"] = line[8:]
    return nodes


def mid_fields() -> tuple[list[str], list[str]]:
    """Every MID field value in the generated SDoc, and the subset
    that is malformed. Extraction captures the whole field, EMPTY
    included: a malformed MID must surface as an explicit failure
    (checked by the caller), never be silently dropped from the
    counts -- a shape-filtered extraction would let the uniqueness
    check below pass over a field it never saw (Codex review of
    MID scheme v2, verifier format regression; empty-field case:
    fix package 5 -- a pattern requiring a non-empty value made
    an empty document MID vanish, so the counts silently dropped
    from 48 to 47 and every check passed)."""
    values: list[str] = []
    malformed: list[str] = []
    for path in sorted(GEN.glob("*.sdoc")):
        for value in re.findall(r"^MID: ?(.*)$", path.read_text(encoding="utf-8"), re.M):
            values.append(value)
            if not NEW_MID_RE.match(value):
                malformed.append(value)
    return values, malformed


def keys_with_mid(obj, trail: str = ""):
    hits = []
    if isinstance(obj, dict):
        for k, v in obj.items():
            if "mid" in str(k).lower():
                hits.append(f"{trail}/{k}")
            hits.extend(keys_with_mid(v, f"{trail}/{k}"))
    elif isinstance(obj, list):
        for i, v in enumerate(obj):
            hits.extend(keys_with_mid(v, f"{trail}[{i}]"))
    return hits


def main() -> int:
    if not _args.proposals:
        print("FAIL: a proposals file is required")
        return 1
    proposals_path = Path(_args.proposals)
    proposals = json.loads(proposals_path.read_text(encoding="utf-8"))
    state = json.loads(STATE.read_text(encoding="utf-8"))
    message = guard_message(state)
    if message:
        print(f"FAIL: {message}")
        return 1
    state_mids = state.get("mids", {})
    state_splits = state.get("splits", {})

    nodes: list[dict] = []
    for path in sorted(GEN.glob("*.sdoc")):
        nodes.extend(parse_sdoc(path))
    by_uid = {n["uid"]: n for n in nodes if n["uid"]}

    mid_hits = keys_with_mid(proposals)
    check("proposals assign no MID anywhere", mid_hits == [], f"{mid_hits}")

    mids, malformed_mids = mid_fields()
    check("every MID field in generated SDoc matches the scheme-v2 "
          "shape (M + 32 lowercase hex)",
          malformed_mids == [],
          f"malformed: {[v if v else '<empty>' for v in malformed_mids]}")
    check("all MIDs in generated SDoc are unique",
          len(mids) == len(set(mids)), f"{len(mids)} MIDs, {len(set(mids))} unique")

    # Link distributions (WP6, GC-L3): the relations each node is
    # expected to carry beyond its base relations, assembled from
    # every decision's entries (claims are set-wide: a relation
    # between two same-set splits is claimed by one of them).
    state_distributions = state.get("link_distributions", {})
    expected_extra: dict[str, set] = {}
    retained_entries: list[tuple[str, dict]] = []
    retained_seen: set[tuple] = set()

    def note_retained(claiming_parent: str, entry: dict) -> None:
        rel = entry["relation"]
        key = (rel["holder"], rel["target"], rel.get("role"),
               claiming_parent)
        if key not in retained_seen:
            retained_seen.add(key)
            retained_entries.append((claiming_parent, entry))

    # Retention flagging is a function of the STATE record first
    # (fix package 10): a retention an approved application recorded
    # is flagged on every verification of the tree, whichever
    # proposals this run is checked against. Reading the flag from
    # the current proposals alone let it disappear on a later run
    # whose already_refined decisions omitted the restatement, even
    # though the state and the generated SDoc still described the
    # retention (Codex review of WP6, claim 4).
    for claiming_parent in sorted(state_distributions):
        for entry in state_distributions[claiming_parent]:
            if entry.get("retain_parent"):
                note_retained(claiming_parent, entry)
    for dec in proposals["decisions"]:
        for entry in dec.get("link_distributions") or []:
            rel = entry["relation"]
            role = rel.get("role")
            if entry.get("retain_parent"):
                note_retained(dec["parent"], entry)
                expected_extra.setdefault(rel["holder"], set()).add(
                    (rel["target"], role))
            else:
                for ep in entry.get("endpoints") or []:
                    expected_extra.setdefault(ep["holder"], set()).add(
                        (ep["target"], role))
    for claiming_parent, entry in retained_entries:
        rel = entry["relation"]
        print(f"PARENT-RETAINED (GC-L3 exception, flagged): "
              f"{rel['holder']} -> {rel['target']} stays at parent level "
              f"(claimed by {claiming_parent}; reason: {entry.get('reason')})")
    migration_findings: list[dict] = []

    proposed_parts = 0
    found_children = 0
    new_refines = 0
    for dec in proposals["decisions"]:
        parent, action = dec["parent"], dec["action"]
        if action == "split":
            parts = dec["parts"]
            proposed_parts += len(parts)
            check(f"state file split for {parent} equals proposal",
                  state_splits.get(parent) == [p["uid"] for p in parts],
                  f"state={state_splits.get(parent)}")
            if dec.get("link_distributions"):
                check(f"state file link distributions for {parent} equal proposal",
                      state_distributions.get(parent) == dec["link_distributions"],
                      f"state={state_distributions.get(parent)}")
            pnode = by_uid.get(parent)
            if pnode is not None:
                prels = {(r["value"], r["role"]) for r in pnode["relations"]}
                for other in proposals["decisions"]:
                    for entry in other.get("link_distributions") or []:
                        rel = entry["relation"]
                        if rel["holder"] != parent:
                            continue
                        if entry.get("retain_parent"):
                            check(f"parent {parent} still carries the retained "
                                  f"relation -> {rel['target']}",
                                  (rel["target"], rel.get("role")) in prels,
                                  f"relations={sorted(prels)}")
                        else:
                            check(f"parent {parent} no longer carries the "
                                  f"distributed relation -> {rel['target']}",
                                  (rel["target"], rel.get("role")) not in prels,
                                  f"relations={sorted(prels)}")
            for part in parts:
                node = by_uid.get(part["uid"])
                check(f"child {part['uid']} exists in SDoc", node is not None)
                if node is None:
                    continue
                found_children += 1
                check(f"child {part['uid']} TITLE matches proposal",
                      node["title"] == part["title"], f"sdoc={node['title']!r}")
                check(f"child {part['uid']} STATEMENT matches proposal",
                      node["statement"] == part["statement"],
                      f"sdoc={node['statement']!r}")
                rels = {(r["type"], r["value"], r["role"])
                        for r in node["relations"]}
                expected_rels = {("Parent", parent, "Refines")} | {
                    ("Parent", t, r)
                    for (t, r) in expected_extra.get(part["uid"], set())}
                ok = rels == expected_rels
                check(f"child {part['uid']} relations are exactly the proposed "
                      f"ones (Refines -> {parent} plus distributed)",
                      ok, f"relations={sorted(rels)}, expected={sorted(expected_rels)}")
                if ("Parent", parent, "Refines") in rels:
                    new_refines += 1
                check(f"child {part['uid']} MID in SDoc equals state file MID",
                      node["mid"] is not None
                      and node["mid"] == state_mids.get(f"node|{part['uid']}"),
                      f"sdoc={node['mid']}, state={state_mids.get('node|' + part['uid'])}")
        elif action == "already_refined":
            recorded = state_splits.get(parent)
            check(f"{parent} already_refined matches state file",
                  recorded is not None
                  and all(c in by_uid for c in recorded),
                  f"state={recorded}")
            for child in recorded or []:
                roles = {r["value"]: r["role"] for r in by_uid[child]["relations"]}
                check(f"established child {child} still refines {parent}",
                      roles.get(parent) == "Refines", f"roles={roles}")
            if parent not in state_distributions:
                # Migration (WP6): this split predates link
                # distribution. If relations still sit at parent
                # level, name them — the finding is the deliverable;
                # no distribution is invented here.
                pnode = by_uid.get(parent)
                own = []
                if pnode is not None:
                    own = [f"{parent} -> {r['value']}"
                           for r in pnode["relations"]]
                child_set = set(recorded or [])
                inbound = [
                    f"{n['uid']} -> {parent}"
                    for n in nodes
                    if n["uid"] is not None and n["uid"] not in child_set
                    and any(r["value"] == parent for r in n["relations"])
                ]
                if own or inbound:
                    migration_findings.append(
                        {"parent": parent, "relations": own + inbound})
                    print(f"MIGRATION (link distribution): established split "
                          f"of {parent} predates WP6; relations remain at "
                          f"parent level: {own + inbound}")
        elif action in ("no_split", "flag"):
            children = [u for u in by_uid if u.startswith(parent + ".")]
            # Decomposition children are identified by UID derivation
            # (GC-I1), not by the Refines role alone: the fixture also
            # uses Refines for ordinary trace relations (FR-* refine
            # US-001), which are not refinement children.
            refiners = [n["uid"] for n in nodes
                        if n["uid"] is not None and n["uid"].startswith(parent + ".")
                        and any(r["value"] == parent and r["role"] == "Refines"
                                for r in n["relations"])]
            check(f"{parent} ({action}) gained no children",
                  children == [] and refiners == [],
                  f"children={children}, refiners={refiners}")

    check("child nodes found equals proposed parts",
          found_children == proposed_parts,
          f"found {found_children}, proposed {proposed_parts}")
    check("Refines relations to split parents equal proposed parts",
          new_refines == proposed_parts,
          f"found {new_refines}, proposed {proposed_parts}")

    # GC-L4 follow-ups: children proposed by this run's splits that no
    # node traces to yet. They are open trace work created by the
    # refinement, reported explicitly -- not a verification failure.
    relation_targets = {r["value"] for n in nodes for r in n["relations"]}
    followups = []
    for dec in proposals["decisions"]:
        if dec["action"] == "split":
            for part in dec["parts"]:
                if part["uid"] in by_uid and part["uid"] not in relation_targets:
                    followups.append(part["uid"])
    if followups:
        print(f"follow-ups (GC-L4 trace leaves, not failures): {followups}")

    if _args.json_out:
        Path(_args.json_out).write_text(
            json.dumps(
                {
                    "tool": "strictdoc-verify-refinement",
                    "checks_total": checks_total,
                    "checks_fail": len(failures),
                    "failures": failures,
                    "proposed_children": proposed_parts,
                    "followups": followups,
                    "parent_retained": [
                        {"holder": e["relation"]["holder"],
                         "target": e["relation"]["target"],
                         "role": e["relation"].get("role"),
                         "claimed_by": p, "reason": e.get("reason")}
                        for p, e in retained_entries
                    ],
                    "migration_findings": migration_findings,
                },
                indent=2,
            )
            + "\n",
            encoding="utf-8",
        )

    print(f"\n{len(failures)} failing check(s)")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
