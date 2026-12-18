#!/usr/bin/env python3
"""Derive the verification expectation (strictdoc-expectation.json)
from a run's INPUTS ONLY.

Origin (fix package 21): in a dogfooding sensing trial
(trial-findings T-F7), the StrictDoc stages ran for real and the
exports succeeded, but independent verification stayed DEFER
because the intent had no expectation file: strictdoc-verify
requires --expectation and the stage text called it "the intent's
baselined expectation", yet the package shipped no schema for
runners, no way to produce the file, and no first-run procedure --
only the test fixtures showed its shape.

This tool is the production half of the baseline. The baseline
itself stays INTENT-OWNED and FROZEN (its independence from the
generator is the point of the verification leg): this tool derives
a candidate expectation deterministically from the run's inputs --
the element data (strictdoc-elements.json, the post-apply working
set), the APPROVED proposals, the per-stage traceability segments,
and the stage-units declaration where Construction data is present
-- and the intent baselines (freezes) it on first generation. It
NEVER reads generated output: no .sdoc file, no ReqIF export and
no state file is opened here, so a derived-then-frozen expectation
remains an independent check on generation, not a restatement of
it. Changed inputs produce a changed derivation; re-baselining an
established intent is a deliberate act, never a side effect.

Schema (every field the shipped verifiers read; extracted from
strictdoc_verify_sdoc.py, strictdoc_verify_reqif.py and
strictdoc_verify_units.py):

Top level (verify_sdoc / verify_reqif):
- nodes_by_type: {REQUIREMENT|DESIGN_ELEMENT|VERIFICATION|TEXT:
  count} over the expanded node set (elements + refinement parts +
  id-less TEXT notes);
- relations_total: Parent relations the expanded set carries
  (each element's `parents` entries, plus per refinement child its
  one Refines relation and the parents a recorded link
  distribution placed on it, minus the coarse relations a
  distribution moved off a parent);
- traceable_nodes: nodes carrying a UID (all but TEXT);
- complete_chains_requirement_design_verification: the chains
  that complete through the element data's own Parent relations
  (a VERIFICATION node whose parent is a DESIGN_ELEMENT whose
  parent is a REQUIREMENT), as [requirement, design,
  verification] triples -- the same relations verify_sdoc checks
  in the generated tree;
- gaps: [{id, segment, meaning}] -- segment coverage entries with
  status GAP (verify_sdoc acts on the domain-design / verification
  segments; other segments are recorded as state);
- dangling_references: element IDs the segments reference that do
  not exist in the element data (informational; no verifier reads
  it, kept for shape parity with the hand-authored fixtures);
- refined_parent / refined_children: the legacy single-refinement
  fields -- the first split established in the element data that
  the current proposals do not restate, else the first proposal
  split, else the first element with no children;
- refinements: [{parent, children}] for every split decision in
  the approved proposals, in proposal order.

Construction section (verify_units; present iff the element data
carries Construction data -- a `units` list or unit-scoped
elements -- in which case --stage-units is mandatory, mirroring
strictdoc_verify_all.py):
- documents: per generated file {nodes_by_type (non-zero types),
  total, relations};
- mid_total: MID-bearing objects in the tree = nodes + documents
  + sections (a document's sections are its nodes' distinct
  sections, in node order);
- mid_split: pairs of unit-qualified identity keys that share one
  bare local ID across two Units ([U1:BR1.1, U2:BR1.1]);
- cross_unit_relations / cross_unit_pairs: Parent relations whose
  resolved source and target live in different Units;
- absent_stage_units: the declaration's expected pairs with no
  found pair, in declaration order;
- unit_chains / unit_chain_entries: the aggregator's per-Unit
  chains (stage, source, target, implemented);
- spec_objects / spec_relations: the ReqIF inventory the tree
  exports (SpecObjects = nodes + sections; SpecRelations =
  relations_total) -- read by the package tests, not by a
  verifier.

Chains, unit chains, GAP and DANGLING states come from running
strictdoc_aggregate.py over the same inputs (it consumes element
data and segments only -- never generated output), so the
derivation cannot drift from the aggregation the verifier folds
in. Output is byte-deterministic: fixed key order (sorted),
2-space indent, no timestamps.

Exit code: 0 on success; 1 on a refused input (missing/unparseable
file, Construction data without --stage-units).
Standard library only.
"""

import argparse
import json
import re
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
NODE_TAGS = ("REQUIREMENT", "DESIGN_ELEMENT", "VERIFICATION", "TEXT")
PROSE_TARGET_STAGES = {"nfr-design", "infrastructure-design", "code-generation"}


def element_key(el: dict) -> str:
    return el.get("key") or el["uid"]


def part_key(parent: dict, part: dict) -> str:
    parent_key = element_key(parent)
    if ":" in parent_key:
        return f"{parent_key.split(':', 1)[0]}:{part['uid']}"
    return part["uid"]


def derived_part_parents(entries: list, part_uid: str) -> list[dict]:
    """The `parents` entries a link distribution places on one
    refinement child -- the same derivation the generator and the
    apply tool use (endpoints naming the child as holder, plus
    relations retained at the child's own level)."""
    out: list[dict] = []

    def mk(entry: dict, target: str) -> dict:
        item = {"uid": target}
        role = entry["relation"].get("role")
        if role is not None:
            item["role"] = role
        return item

    for entry in entries:
        rel = entry["relation"]
        if entry.get("retain_parent"):
            if rel["holder"] == part_uid:
                out.append(mk(entry, rel["target"]))
        else:
            for ep in entry.get("endpoints") or []:
                if ep["holder"] == part_uid:
                    out.append(mk(entry, ep["target"]))
    return out


def expand(data: dict, proposals: dict | None) -> tuple[list[dict], dict]:
    """The expanded node set the generator would emit, computed
    from the inputs: each element, plus one node per refinement
    part. Parts come from the element data when present (the
    post-apply working set); a split the approved proposals carry
    but the element data does not yet show contributes its parts
    (with the parents its link distributions place on them), and
    the coarse relations those distributions move off the parent
    are removed from the parent's count -- the same effective set
    the apply step produces. Returns (nodes, splits) where splits
    maps parent key -> ordered child UIDs for every split in the
    effective set. Each node: {key, uid, type, doc, section, unit,
    parents (raw entries)}."""
    decisions = {}
    if proposals:
        for d in proposals.get("decisions", []):
            if d.get("action") == "split":
                decisions[d["parent"]] = d
    nodes: list[dict] = []
    splits: dict[str, list[str]] = {}
    for el in data["elements"]:
        key = element_key(el)
        parents = [dict(p) for p in el.get("parents") or []]
        parts = el.get("parts") or []
        decision = decisions.get(el["uid"]) or decisions.get(key)
        if not parts and decision:
            entries = decision.get("link_distributions") or []
            parts = [
                {**p, "parents": derived_part_parents(entries, p["uid"])}
                for p in decision.get("parts") or []
            ]
            # Coarse relations a distribution moved to the children
            # no longer sit on the parent (retained ones stay).
            for entry in entries:
                if entry.get("retain_parent"):
                    continue
                rel = entry["relation"]
                if rel["holder"] in (el["uid"], key):
                    for i, p in enumerate(parents):
                        if p.get("uid") == rel["target"] and \
                                p.get("role") == rel.get("role"):
                            del parents[i]
                            break
        nodes.append({
            "key": key, "uid": el["uid"], "type": el["type"],
            "doc": el["doc"], "section": el["section"],
            "unit": el.get("unit"), "parents": parents,
        })
        if parts:
            splits[key] = [part_key(el, p) for p in parts]
            for part in parts:
                child_parents = [{"uid": el["uid"], "role": "Refines"}]
                if part_key(el, part) != part["uid"]:
                    child_parents = [{
                        "uid": el["uid"], "unit": el.get("unit"),
                        "role": "Refines",
                    }]
                child_parents += [dict(p) for p in part.get("parents") or []]
                nodes.append({
                    "key": part_key(el, part), "uid": part["uid"],
                    "type": el["type"], "doc": el["doc"],
                    "section": el["section"], "unit": el.get("unit"),
                    "parents": child_parents,
                })
    for note in data.get("id_less_artifacts", []):
        nodes.append({
            "key": None, "uid": None, "type": "TEXT",
            "doc": note["doc"], "section": note["section"],
            "unit": None, "parents": [],
        })
    return nodes, splits


def build_resolver(nodes: list[dict]):
    """Parent-reference resolution identical to the generator's:
    explicit unit first, then the bare global identity, then the
    referencing node's own unit scope, then a unique unit-scoped
    match; anything else stays verbatim."""
    identities = {n["key"] for n in nodes if n["key"] is not None}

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


def run_aggregator(elements_path: Path, segments: Path, tmp: Path) -> dict:
    out = tmp / "aggregation.json"
    result = subprocess.run(
        [sys.executable, str(HERE / "strictdoc_aggregate.py"),
         "--elements", str(elements_path), "--segments", str(segments),
         "--out", str(out)],
        capture_output=True, text=True)
    if result.returncode != 0 or not out.exists():
        raise SystemExit(
            "FAIL: strictdoc_aggregate.py failed on the derivation "
            f"inputs: {result.stdout}{result.stderr}")
    return json.loads(out.read_text(encoding="utf-8"))


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--elements", required=True,
                        help="element data JSON (the post-apply working set)")
    parser.add_argument("--proposals", required=False, default=None,
                        help="approved proposals JSON; its split decisions "
                             "contribute parts the element data does not "
                             "carry yet, and the refinements list")
    parser.add_argument("--segments", required=True,
                        help="directory of traceability segment JSON files")
    parser.add_argument("--stage-units", required=False, default=None,
                        help="stage-units declaration JSON; mandatory when "
                             "the element data carries Construction data")
    parser.add_argument("--out", required=True, help="expectation JSON output path")
    args = parser.parse_args()

    def refuse(detail: str) -> int:
        print(f"FAIL: expectation inputs refused: {detail}")
        return 1

    elements_path = Path(args.elements)
    if not elements_path.exists():
        return refuse(f"elements file {args.elements} does not exist")
    if not Path(args.segments).is_dir():
        return refuse(f"segments directory {args.segments} does not exist")
    try:
        data = json.loads(elements_path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, UnicodeDecodeError) as exc:
        return refuse(f"elements file is not valid JSON: {exc}")
    proposals = None
    if args.proposals:
        if not Path(args.proposals).exists():
            return refuse(f"proposals file {args.proposals} does not exist")
        try:
            proposals = json.loads(
                Path(args.proposals).read_text(encoding="utf-8"))
        except (json.JSONDecodeError, UnicodeDecodeError) as exc:
            return refuse(f"proposals file is not valid JSON: {exc}")
    construction_present = bool(
        data.get("units")
        or any(isinstance(el, dict) and el.get("key")
               for el in data.get("elements", [])))
    stage_units = None
    if construction_present and not args.stage_units:
        return refuse(
            "the element data carries Construction data but no "
            "--stage-units declaration was given; the absent "
            "(stage, unit) pairs are part of the baseline and "
            "cannot be derived without it")
    if args.stage_units:
        if not Path(args.stage_units).exists():
            return refuse(f"stage-units file {args.stage_units} does not exist")
        try:
            stage_units = json.loads(
                Path(args.stage_units).read_text(encoding="utf-8"))
        except (json.JSONDecodeError, UnicodeDecodeError) as exc:
            return refuse(f"stage-units file is not valid JSON: {exc}")

    nodes, splits = expand(data, proposals)
    resolve = build_resolver(nodes)

    counts = {tag: 0 for tag in NODE_TAGS}
    for node in nodes:
        counts[node["type"]] += 1
    relations_total = sum(len(n["parents"]) for n in nodes)
    traceable = sum(1 for n in nodes if n["uid"] is not None)

    with tempfile.TemporaryDirectory(prefix="strictdoc-expectation-") as tmp:
        aggregation = run_aggregator(elements_path, Path(args.segments),
                                     Path(tmp))
    # Complete chains through the element data's Parent relations
    # (the relations verify_sdoc checks): VERIFICATION -> parent
    # DESIGN_ELEMENT -> parent REQUIREMENT.
    by_key = {n["key"]: n for n in nodes if n["key"] is not None}
    chain_set = set()
    for node in nodes:
        if node["type"] != "VERIFICATION" or node["key"] is None:
            continue
        for parent in node["parents"]:
            de = by_key.get(resolve(node, parent))
            if de is None or de["type"] != "DESIGN_ELEMENT":
                continue
            for grand in de["parents"]:
                req = by_key.get(resolve(de, grand))
                if req is not None and req["type"] == "REQUIREMENT":
                    chain_set.add((req["key"], de["key"], node["key"]))
    chains = [list(c) for c in sorted(chain_set)]
    gaps = []
    dangling = set()
    for finding in aggregation["findings"]:
        if finding["kind"] == "GAP":
            detail = finding["detail"]
            marker = " has no downstream target in this segment"
            gid = detail[:-len(marker)] if detail.endswith(marker) else detail
            gaps.append({"id": gid, "segment": finding["segment"],
                         "meaning": detail})
        elif finding["kind"] == "DANGLING":
            detail = finding["detail"]
            for pattern in (r"references non-existent element (\S+)$",
                            r"coverage target (\S+) for ",
                            r"non-existent element (\S+)$"):
                m = re.search(pattern, detail)
                if m:
                    dangling.add(m.group(1))
                    break

    # Refinements: the proposals' split decisions, in file order.
    refinements = []
    proposal_parents = set()
    if proposals:
        for d in proposals.get("decisions", []):
            if d.get("action") == "split":
                proposal_parents.add(d["parent"])
                refinements.append({
                    "parent": d["parent"],
                    "children": [p["uid"] for p in d.get("parts") or []],
                })
    # Legacy single-refinement fields: the first split established
    # in the element data that the proposals do not restate; else
    # the first proposal split; else the first element, unsplit.
    refined_parent = None
    refined_children: list[str] = []
    for el in data["elements"]:
        key = element_key(el)
        if el.get("parts") and el["uid"] not in proposal_parents \
                and key not in proposal_parents:
            refined_parent = el["uid"]
            refined_children = [p["uid"] for p in el["parts"]]
            break
    if refined_parent is None and refinements:
        refined_parent = refinements[0]["parent"]
        refined_children = refinements[0]["children"]
    if refined_parent is None and data["elements"]:
        refined_parent = data["elements"][0]["uid"]

    expectation: dict = {
        "comment": (
            "Derived by strictdoc-expectation from the run's inputs "
            "only (element data, approved proposals, traceability "
            "segments, stage-units declaration where present); no "
            "generated SDoc/ReqIF output or state file was read. "
            "Baseline (freeze) this file into the intent on first "
            "generation; afterwards it changes only deliberately."),
        "nodes_by_type": counts,
        "relations_total": relations_total,
        "traceable_nodes": traceable,
        "complete_chains_requirement_design_verification": chains,
        "gaps": gaps,
        "dangling_references": sorted(dangling),
        "refined_parent": refined_parent,
        "refined_children": refined_children,
        "refinements": refinements,
    }

    if construction_present:
        expectation["construction"] = derive_construction(
            data, nodes, resolve, aggregation, stage_units,
            relations_total)

    out_path = Path(args.out)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(
        json.dumps(expectation, indent=2, sort_keys=True) + "\n",
        encoding="utf-8")
    print(f"wrote {args.out}: {sum(counts.values())} nodes "
          f"({traceable} traceable), {relations_total} relations, "
          f"{len(chains)} complete chain(s), {len(gaps)} gap(s)"
          + (", construction section included"
             if construction_present else ""))
    return 0


def derive_construction(data: dict, nodes: list[dict], resolve,
                        aggregation: dict, stage_units: dict | None,
                        relations_total: int) -> dict:
    docs = {d["uid"]: d for d in data["documents"]}
    per_doc: dict[str, dict] = {}
    sections_total = 0
    for doc in data["documents"]:
        doc_nodes = [n for n in nodes if n["doc"] == doc["uid"]]
        counts: dict[str, int] = {}
        for node in doc_nodes:
            counts[node["type"]] = counts.get(node["type"], 0) + 1
        sections: list[str] = []
        for node in doc_nodes:
            if node["section"] not in sections:
                sections.append(node["section"])
        sections_total += len(sections)
        per_doc[doc["file"]] = {
            "nodes_by_type": counts,
            "total": len(doc_nodes),
            "relations": sum(len(n["parents"]) for n in doc_nodes),
        }
    mid_total = len(nodes) + len(data["documents"]) + sections_total

    # Same-spelled local IDs in two Units: their identity keys.
    by_local: dict[str, dict[str, str]] = {}
    for el in data["elements"]:
        key = el.get("key")
        if key and ":" in key:
            unit, local = key.split(":", 1)
            by_local.setdefault(local, {})[unit] = key
    mid_split = []
    for local in sorted(by_local):
        keys = [by_local[local][u] for u in sorted(by_local[local])]
        for i in range(len(keys)):
            for j in range(i + 1, len(keys)):
                mid_split.append([keys[i], keys[j]])

    # Cross-unit relations, resolved exactly as the per-Unit
    # verifier resolves them.
    doc_unit_by_uid: dict[str, str] = {}
    for el in data["elements"]:
        doc = docs.get(el["doc"])
        if doc is not None and doc.get("unit"):
            doc_unit_by_uid[element_key(el)] = doc["unit"]
    by_key = {n["key"]: n for n in nodes if n["key"] is not None}

    def node_unit(node: dict) -> str | None:
        if ":" in node["key"]:
            return node["key"].split(":", 1)[0]
        return doc_unit_by_uid.get(node["key"])

    cross: list[list[str]] = []
    for node in nodes:
        if node["uid"] is None:
            continue
        source_unit = node_unit(node)
        for parent in node["parents"]:
            target_key = resolve(node, parent)
            target = by_key.get(target_key)
            if target is None:
                continue
            target_unit = node_unit(target)
            if source_unit and target_unit and source_unit != target_unit:
                cross.append([node["key"], target_key])

    absent = []
    if stage_units:
        found = {(p["stage"], p["unit"])
                 for p in stage_units.get("found", [])}
        absent = [{"stage": p["stage"], "unit": p["unit"]}
                  for p in stage_units.get("expected", [])
                  if (p["stage"], p["unit"]) not in found]

    unit_chain_entries = [
        {"unit": c["unit"], "stage": c["stage"], "source": c["source"],
         "target": c["target"], "implemented": c["implemented"]}
        for c in aggregation.get("unit_chains", [])
    ]
    return {
        "documents": per_doc,
        "mid_total": mid_total,
        "mid_split": mid_split,
        "cross_unit_relations": len(cross),
        "cross_unit_pairs": cross,
        "absent_stage_units": absent,
        "unit_chains": len(unit_chain_entries),
        "unit_chain_entries": unit_chain_entries,
        "spec_objects": len(nodes) + sections_total,
        "spec_relations": relations_total,
    }


if __name__ == "__main__":
    sys.exit(main())
