#!/usr/bin/env python3
"""Independent verifier for per-Unit Construction generation (WP5).

Parses the generated .sdoc files directly (regex over the text
format; does not import the generator and does not trust its log)
and checks, against the expectation file's `construction` section:

- node counts by type for every document (per-Unit documents
  included) and for the whole tree;
- relation counts in total and per Unit document;
- cross-unit relations: a relation whose source and target live in
  different Units -- each expected one present exactly once, and
  the total cross-unit count as expected (this is the check that
  proves unit-qualified identity resolution works: a relation from
  one Unit's document to an element keyed in another Unit);
- MID uniqueness across the WHOLE generated tree (documents,
  sections and nodes share one MID space), plus the state file's
  per-Unit MID split: the two Units' same-spelled local IDs hold
  different MIDs, both recorded;
- the generation check file's scope differences: exactly the
  expected absent (stage, unit) pairs, each also named in the
  check's unfulfilled list (the no-silence path to the sensor);
- the aggregation file's per-Unit chains: the expected unit chains
  present with the expected implementation state, and no DANGLING
  findings.

Missing-baseline DEFER (fix package 22): an expectation file
WITHOUT a `construction` section is not an error here -- it is
the first Construction run's designed state (the section is
baselined at that stage's first run, as an amendment of the
frozen Inception expectation). This verifier then runs no
per-Unit checks, prints a named DEFER result and exits 0, so the
stage can present the derived candidate at its gate; a raw
KeyError previously killed the run before the gate. A
construction section that IS present but mismatched remains an
ordinary integrity failure, exactly as before.

Exit code 0 = all checks pass (or the named DEFER above),
1 = at least one check failed.
Standard library only.
"""

import argparse
import json
import re
import sys
from pathlib import Path

from strictdoc_mid_guard import NEW_MID_RE, guard_message

_ap = argparse.ArgumentParser(description="Verify per-Unit Construction generation.")
_ap.add_argument("--generated", required=True, help="directory containing the generated .sdoc files")
_ap.add_argument("--elements", required=True, help="element data JSON")
_ap.add_argument("--state", required=True, help="MID/split state file (JSON)")
_ap.add_argument("--expectation", required=True, help="expectation JSON (with a construction section)")
_ap.add_argument("--generation-check", required=False, default=None,
                 help="strictdoc-generation-check.json written by strictdoc-verify")
_ap.add_argument("--aggregation", required=False, default=None,
                 help="aggregation JSON written by strictdoc_aggregate.py")
_args = _ap.parse_args()
GEN = Path(_args.generated)
ELEMENTS = json.loads(Path(_args.elements).read_text(encoding="utf-8"))
STATE = json.loads(Path(_args.state).read_text(encoding="utf-8"))
_message = guard_message(STATE)
if _message:
    print(f"FAIL: {_message}")
    sys.exit(1)
_expectation_data = json.loads(
    Path(_args.expectation).read_text(encoding="utf-8"))
if not isinstance(_expectation_data, dict):
    print("FAIL: expectation file is not a JSON object")
    sys.exit(1)
if "construction" not in _expectation_data:
    # Named DEFER, never a KeyError (fix package 22): the
    # construction section has not been baselined yet.
    print("DEFER: per-Unit verification -- no baselined "
          "construction section in the expectation "
          "(missing-baseline; first Construction run). The "
          "construction section is baselined as an amendment of "
          "the frozen expectation at this stage's first run; "
          "per-Unit verification runs in full once the amended "
          "expectation (the baselined documents' per-document "
          "inventories unchanged + the construction section) "
          "is presented, approved and frozen.")
    print("\n0 failing check(s) (per-Unit leg deferred: no "
          "baselined construction section)")
    sys.exit(0)
EXPECT = _expectation_data["construction"]

NODE_TAGS = ("REQUIREMENT", "DESIGN_ELEMENT", "VERIFICATION", "TEXT")

failures: list[str] = []


def check(label: str, ok: bool, detail: str = "") -> None:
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
            current = {"tag": m.group(1), "uid": None, "mid": None, "relations": []}
            nodes.append(current)
            in_relations = False
            continue
        if line.startswith("[[") or line.startswith("[DOCUMENT]") or line == "":
            if line.startswith("[["):
                current = None
            if line == "":
                in_relations = False
            continue
        if current is None:
            continue
        if line.startswith("UID: "):
            current["uid"] = line[5:]
        elif line.startswith("MID: "):
            current["mid"] = line[5:]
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


def main() -> int:
    # Map every element identity to the unit of its document, for
    # nodes whose UID carries no unit prefix.
    doc_unit_by_uid: dict[str, str] = {}
    for el in ELEMENTS["elements"]:
        doc = next(d for d in ELEMENTS["documents"] if d["uid"] == el["doc"])
        if doc.get("unit"):
            doc_unit_by_uid[el.get("key") or el["uid"]] = doc["unit"]

    per_doc: dict[str, list[dict]] = {}
    all_mids: list[str] = []
    malformed_mids: list[str] = []
    for path in sorted(GEN.glob("*.sdoc")):
        per_doc[path.name] = parse_sdoc(path)
        # Extraction captures the whole MID field, EMPTY included:
        # a malformed MID is counted and reported as an explicit
        # failure below, never silently dropped from the totals
        # (Codex review of MID scheme v2, verifier format
        # regression; empty-field case: fix package 5 -- a pattern
        # requiring a non-empty value dropped an empty document
        # MID from the count entirely).
        for value in re.findall(r"^MID: ?(.*)$", path.read_text(encoding="utf-8"), re.M):
            all_mids.append(value)
            if not NEW_MID_RE.match(value):
                malformed_mids.append(value)

    # Per-document node counts.
    for fname, exp in EXPECT["documents"].items():
        nodes = per_doc.get(fname)
        check(f"document {fname} generated", nodes is not None)
        if nodes is None:
            continue
        counts = {tag: 0 for tag in NODE_TAGS}
        for node in nodes:
            counts[node["tag"]] += 1
        for tag, want in exp["nodes_by_type"].items():
            check(f"{fname} node count {tag}", counts[tag] == want,
                  f"got {counts[tag]}, want {want}")
        total = sum(counts.values())
        check(f"{fname} total nodes", total == exp["total"],
              f"got {total}, want {exp['total']}")
        rels = sum(len(n["relations"]) for n in nodes)
        check(f"{fname} relation count", rels == exp["relations"],
              f"got {rels}, want {exp['relations']}")

    # MID uniqueness across the whole tree, and the expected total.
    check("every MID field in the generated tree matches the "
          "scheme-v2 shape (M + 32 lowercase hex)",
          malformed_mids == [],
          f"malformed: {[v if v else '<empty>' for v in malformed_mids]}")
    check("all MIDs in the generated tree are unique",
          len(all_mids) == len(set(all_mids)),
          f"{len(all_mids)} MIDs, {len(set(all_mids))} unique")
    check("MID total across the tree", len(all_mids) == EXPECT["mid_total"],
          f"got {len(all_mids)}, want {EXPECT['mid_total']}")

    # State-file MID split for same-spelled local IDs in two Units.
    state_mids = STATE.get("mids", {})
    for pair in EXPECT["mid_split"]:
        a = state_mids.get(f"node|{pair[0]}")
        b = state_mids.get(f"node|{pair[1]}")
        check(f"state records MIDs for both {pair[0]} and {pair[1]}",
              a is not None and b is not None, f"{a} / {b}")
        check(f"MIDs differ across Units for {pair[0]} vs {pair[1]}",
              a is not None and b is not None and a != b)

    # Cross-unit relations: source and target in different Units.
    by_uid: dict[str, dict] = {}
    for fname, nodes in per_doc.items():
        for node in nodes:
            if node["uid"]:
                by_uid[node["uid"]] = node

    def node_unit(uid: str) -> str | None:
        if ":" in uid:
            return uid.split(":", 1)[0]
        return doc_unit_by_uid.get(uid)

    cross: list[tuple[str, str]] = []
    for fname, nodes in per_doc.items():
        for node in nodes:
            if not node["uid"]:
                continue
            source_unit = node_unit(node["uid"])
            for rel in node["relations"]:
                if rel["type"] != "Parent":
                    continue
                target_unit = node_unit(rel["value"]) if rel["value"] in by_uid else None
                if source_unit and target_unit and source_unit != target_unit:
                    cross.append((node["uid"], rel["value"]))
    check("cross-unit relation count", len(cross) == EXPECT["cross_unit_relations"],
          f"got {len(cross)}, want {EXPECT['cross_unit_relations']}: {cross}")
    for pair in EXPECT["cross_unit_pairs"]:
        check(f"cross-unit relation {pair[0]} -> {pair[1]} present exactly once",
              cross.count((pair[0], pair[1])) == 1,
              f"count={cross.count((pair[0], pair[1]))}")

    # Scope differences in the generation check file.
    if _args.generation_check:
        gen_check = json.loads(Path(_args.generation_check).read_text(encoding="utf-8"))
        diffs = {(d["stage"], d["unit"]) for d in gen_check.get("scope_differences", [])}
        want = {(d["stage"], d["unit"]) for d in EXPECT["absent_stage_units"]}
        check("scope differences are exactly the expected absences",
              diffs == want, f"got {sorted(diffs)}, want {sorted(want)}")
        unfulfilled = gen_check.get("unfulfilled", [])
        for stage, unit in sorted(want):
            named = any(
                f["kind"] == "ABSENT" and f["segment"] == stage and unit in f["detail"]
                for f in unfulfilled
            )
            check(f"absence of {stage} for {unit} is named in unfulfilled (no silence)",
                  named)

    # Per-Unit aggregation chains.
    if _args.aggregation:
        agg = json.loads(Path(_args.aggregation).read_text(encoding="utf-8"))
        dangling = [f for f in agg["findings"] if f["kind"] == "DANGLING"]
        check("aggregation has no DANGLING findings", dangling == [], f"{dangling}")
        chains = {(c["unit"], c["stage"], c["source"], c["target"]): c["implemented"]
                  for c in agg.get("unit_chains", [])}
        check("aggregation unit chain count", len(chains) == EXPECT["unit_chains"],
              f"got {len(chains)}, want {EXPECT['unit_chains']}")
        for exp_chain in EXPECT["unit_chain_entries"]:
            key = (exp_chain["unit"], exp_chain["stage"],
                   exp_chain["source"], exp_chain["target"])
            check(f"unit chain {key} present with implemented={exp_chain['implemented']}",
                  chains.get(key) == exp_chain["implemented"],
                  f"got {chains.get(key)}")

    print(f"\n{len(failures)} failing check(s)")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
