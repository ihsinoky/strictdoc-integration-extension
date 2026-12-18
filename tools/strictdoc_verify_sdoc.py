#!/usr/bin/env python3
"""Independent verifier for the generated .sdoc files.

Ported from spike/tools/verify_sdoc.py (stage-1 spike, WP1): the
checks are unchanged; paths come from --generated / --expectation
instead of the spike tree layout.

Parses generated/*.sdoc directly (regex over the text format; does not
import the generator and does not trust its log) and compares node
counts, relation counts, trace chains, the refinement result and the
structural GAP against fixture/expectation.json.

With --state, two MID checks are added (fix package 7; final
whole-set cross-review F5): every MID in the generated tree is
unique, and every UID-bearing node's MID equals the MID the state
records for it. Previously nothing cross-checked non-split node
MIDs in the SDoc against the state: editing a MID in the SDoc and
re-exporting ReqIF from the tampered tree passed verify_all
cleanly, because the ReqIF verifier only compares the ReqIF
against the (tampered) SDoc. The state is the independent record;
this verifier now compares against it.

Exit code 0 = all checks pass, 1 = at least one check failed.
"""

import json
import re
import sys
from pathlib import Path

import argparse

_ap = argparse.ArgumentParser(description="Verify generated .sdoc files against an expectation file.")
_ap.add_argument("--generated", required=True, help="directory containing the generated .sdoc files")
_ap.add_argument("--expectation", required=True, help="expectation JSON")
_ap.add_argument("--state", required=False, default=None,
                 help="MID/split state file (JSON); when given, the SDoc "
                      "MIDs are cross-checked against the state record "
                      "(uniqueness + per-node equality)")
_args = _ap.parse_args()
GEN = Path(_args.generated)
EXPECT = json.loads(Path(_args.expectation).read_text(encoding="utf-8"))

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
            current = {"tag": m.group(1), "uid": None, "mid": None,
                       "relations": []}
            nodes.append(current)
            in_relations = False
            continue
        if line.startswith("[[") or line.startswith("[DOCUMENT]") or line == "":
            if line.startswith("[["):
                current = None
            in_relations = in_relations and line != ""
            if line == "":
                in_relations = False
            continue
        if current is None:
            continue
        if line.startswith("MID: "):
            current["mid"] = line[5:]
        elif line.startswith("UID: "):
            current["uid"] = line[5:]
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
    all_nodes: list[dict] = []
    for path in sorted(GEN.glob("*.sdoc")):
        all_nodes.extend(parse_sdoc(path))

    counts = {tag: 0 for tag in NODE_TAGS}
    for node in all_nodes:
        counts[node["tag"]] += 1
    for tag, expected in EXPECT["nodes_by_type"].items():
        check(f"node count {tag}", counts[tag] == expected, f"got {counts[tag]}, want {expected}")

    total_relations = sum(len(n["relations"]) for n in all_nodes)
    check("relation count", total_relations == EXPECT["relations_total"],
          f"got {total_relations}, want {EXPECT['relations_total']}")

    if _args.state:
        # MID cross-checks against the state record (F5/F4): the
        # state is independent of the generated tree, so a MID
        # edited in the SDoc alone is caught here even when the
        # ReqIF was re-exported from the tampered tree.
        state = json.loads(Path(_args.state).read_text(encoding="utf-8"))
        recorded = state.get("mids", {})
        all_mids: list[str] = []
        for path in sorted(GEN.glob("*.sdoc")):
            all_mids += re.findall(
                r"^MID: ?(.*)$", path.read_text(encoding="utf-8"), re.M)
        dupes = sorted({m for m in all_mids if all_mids.count(m) > 1})
        check("SDoc MIDs are unique across the generated tree",
              dupes == [], f"duplicated: {dupes}")
        mismatches = []
        for node in all_nodes:
            uid = node["uid"]
            if uid is None:
                continue  # TEXT nodes carry no UID; uniqueness above covers them
            expected_mid = recorded.get(f"node|{uid}")
            if expected_mid is None:
                mismatches.append(f"{uid}: no MID on record in the state")
            elif node["mid"] != expected_mid:
                mismatches.append(
                    f"{uid}: SDoc MID {node['mid']} != state record "
                    f"{expected_mid}")
        check("SDoc node MIDs equal the state record",
              mismatches == [], "; ".join(mismatches[:5]))

    by_uid = {n["uid"]: n for n in all_nodes if n["uid"]}
    parents_of = {
        uid: {r["value"] for r in node["relations"] if r["type"] == "Parent"}
        for uid, node in by_uid.items()
    }
    children_of: dict[str, set[str]] = {}
    for uid, parents in parents_of.items():
        for p in parents:
            children_of.setdefault(p, set()).add(uid)

    dangling = sorted(
        {p for parents in parents_of.values() for p in parents if p not in by_uid}
    )
    check("no dangling relation targets in generated SDoc", dangling == [], f"{dangling}")

    for chain in EXPECT["complete_chains_requirement_design_verification"]:
        req, de, vt = chain
        ok = de in parents_of.get(vt, set()) and req in parents_of.get(de, set())
        check(f"chain {' -> '.join(chain)}", ok)

    parent = EXPECT["refined_parent"]
    for child in EXPECT["refined_children"]:
        roles = {
            r["value"]: r["role"]
            for r in by_uid.get(child, {"relations": []})["relations"]
        }
        check(f"refined child {child} refines {parent}",
              roles.get(parent) == "Refines", f"roles={roles}")

    for refinement in EXPECT.get("refinements", []):
        rparent = refinement["parent"]
        for child in refinement["children"]:
            roles = {
                r["value"]: r["role"]
                for r in by_uid.get(child, {"relations": []})["relations"]
            }
            check(f"refined child {child} refines {rparent}",
                  roles.get(rparent) == "Refines", f"roles={roles}")

    for gap in EXPECT["gaps"]:
        if gap["segment"] == "domain-design":
            check(f"GAP visible in SDoc: {gap['id']} has no design child",
                  children_of.get(gap["id"], set()) == set(),
                  f"children={sorted(children_of.get(gap['id'], set()))}")
        if gap["segment"] == "verification":
            check(f"GAP visible in SDoc: {gap['id']} has no verification child",
                  children_of.get(gap["id"], set()) == set(),
                  f"children={sorted(children_of.get(gap['id'], set()))}")

    print(f"\n{len(failures)} failing check(s)")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
