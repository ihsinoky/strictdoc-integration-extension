#!/usr/bin/env python3
"""Cross-stage aggregator for the per-stage traceability.json segments.

Complement role (proposal section 8, item 1-B): the per-stage segment
files remain the record of segment-level coverage -- this tool does not
rewrite, replace or re-judge them. It only reads the segments and
aggregates them across stages into end-to-end chains, surfacing the
states the segments declare (GAP) and structural inconsistencies the
segments cannot see on their own (references to elements that do not
exist anywhere). Findings are printed explicitly and written to
output/aggregation.json; nothing is silently dropped.

Ported from spike/tools/aggregate.py (stage-1 spike): paths come from
--elements / --segments / --out instead of the spike tree layout.

WP5 (Construction per-Unit segments): Construction stages repeat per
Unit and each writes its own segment carrying a `unit` field (the
Unit's record-directory name, as core spells it). Segments are keyed
by (stage, unit) -- keying by stage alone would let one Unit's
segment overwrite another's and silently halve the aggregation. ID
resolution is unit-aware: an ID in a Unit's segment resolves first
in that Unit's scope (unit-scoped elements carry identity keys of
the form "<Unit UID>:<local ID>"), then globally, then as a unique
unit-scoped match elsewhere. A coverage row's target may be a
comma-joined list of IDs (the form core's nfr-requirements stage
emits); each target is resolved and counted separately.

Three Construction stages have prose targets by design in core --
nfr-design (design solutions), infrastructure-design (concrete
resources) and code-generation (implementation/test files). Their
targets are not element IDs: they are recorded as coverage evidence,
never resolved, never link-counted and never flagged DANGLING. Their
coverage SOURCE ids are element IDs and are resolved (and GAP /
DANGLING still apply to them).

WP6 (link distribution, criteria GC-L5): the aggregator also builds
the FINEST-LEVEL link graph from the element data (every element's
and every refinement child's `parents` entries, plus the
decomposition relations) and checks the projection in both
directions against the parent-level links recorded in the segments
and in the elements' recorded link distributions:

- UNREALIZED: a recorded parent-level link that no finest-level
  pair realises (a parent-retained relation realises itself);
- ORPHAN-LINK: a finest-level link involving a refinement child
  whose rollup is no recorded parent-level link.

Both are findings, named, never silent. The output carries the
finest graph (`finest_links`) and the parent-level rollup computed
from it (`parent_links_derived`, labelled derived): traversal and
impact analysis run on the finest graph; parent-level views are
rollups, not records.

Standard library only.
"""

import json
import sys
from pathlib import Path

import argparse

_ap = argparse.ArgumentParser(description="Aggregate per-stage traceability segments.")
_ap.add_argument("--elements", required=True, help="element data JSON")
_ap.add_argument("--segments", required=True, help="directory of traceability segment JSON files")
_ap.add_argument("--out", required=True, help="aggregation JSON output path")
_args = _ap.parse_args()
ELEMENTS = Path(_args.elements)
SEGMENTS = Path(_args.segments)
OUT = Path(_args.out)

# Stages whose coverage targets are prose (design solutions,
# resources, files), not element IDs -- see the module docstring.
PROSE_TARGET_STAGES = {"nfr-design", "infrastructure-design", "code-generation"}


class Resolver:
    """Unit-aware element-ID resolution over the element data."""

    def __init__(self, data: dict) -> None:
        self.identities: set[str] = set()
        self.local: dict[tuple[str, str], str] = {}
        for el in data["elements"]:
            key = el.get("key") or el["uid"]
            self.identities.add(key)
            self.identities.add(el["uid"])
            if el.get("key") and el.get("unit"):
                self.local[(el["unit"], el["uid"])] = key
            for part in el.get("parts", []):
                self.identities.add(part["uid"])
        # Segment `unit` fields spell the Unit's record-directory
        # name (core's form); the element data maps it to the Unit
        # element's UID.
        self.unit_by_dir = {
            u["dir"]: u["uid"] for u in data.get("units", [])
        }

    def unit_uid(self, seg: dict) -> str | None:
        raw = seg.get("unit")
        if raw is None:
            return None
        return self.unit_by_dir.get(raw, raw)

    def resolve(self, raw: str, unit_uid: str | None) -> str | None:
        if unit_uid and (unit_uid, raw) in self.local:
            return self.local[(unit_uid, raw)]
        if raw in self.identities:
            return raw
        suffix = [k for k in self.identities if k.endswith(f":{raw}")]
        if len(suffix) == 1:
            return suffix[0]
        return None


def main() -> int:
    data = json.loads(ELEMENTS.read_text(encoding="utf-8"))
    resolver = Resolver(data)
    segments = []
    for path in sorted(SEGMENTS.glob("*.json")):
        segments.append(json.loads(path.read_text(encoding="utf-8")))

    findings: list[dict] = []
    links: dict[str, dict[str, str]] = {}  # segment key -> {source: target}
    link_pairs: dict[str, list[tuple[str, str]]] = {}  # every resolved link
    coverage_ok: dict[str, set[str]] = {}  # segment key -> sources with status OK
    segment_keys: list[str] = []
    for seg in segments:
        stage = seg["stage"]
        unit_uid = resolver.unit_uid(seg)
        segkey = f"{stage}@{unit_uid}" if unit_uid else stage
        segment_keys.append(segkey)
        links[segkey] = {}
        link_pairs[segkey] = []
        coverage_ok[segkey] = set()
        for upstream in seg.get("upstream_ids", []):
            if resolver.resolve(upstream, unit_uid) is None:
                findings.append(
                    {"kind": "DANGLING", "segment": segkey,
                     "detail": f"upstream_ids references non-existent element {upstream}"}
                )
        for entry in seg.get("coverage", []):
            source_raw = entry["id"]
            source = resolver.resolve(source_raw, unit_uid)
            if source is None:
                findings.append(
                    {"kind": "DANGLING", "segment": segkey,
                     "detail": f"coverage references non-existent element {source_raw}"}
                )
                continue
            if entry["status"] == "GAP":
                findings.append(
                    {"kind": "GAP", "segment": segkey,
                     "detail": f"{source_raw} has no downstream target in this segment"}
                )
            elif entry["status"] == "OK":
                coverage_ok[segkey].add(source)
            target_raw = entry.get("target")
            if not target_raw or entry["status"] != "OK":
                continue
            if stage in PROSE_TARGET_STAGES:
                continue  # prose/file target: coverage evidence only
            for target_part in str(target_raw).split(","):
                target_part = target_part.strip()
                if not target_part:
                    continue
                target = resolver.resolve(target_part, unit_uid)
                if target is None:
                    findings.append(
                        {"kind": "DANGLING", "segment": segkey,
                         "detail": f"coverage target {target_part} for {source_raw} does not exist"}
                    )
                else:
                    links[segkey][source] = target
                    link_pairs[segkey].append((source, target))

    # --- WP6: finest-level graph and projection (GC-L5) ----------
    # The finest graph comes from the element data: element `parents`
    # entries, refinement children's own `parents` entries (placed
    # by recorded link distributions), and the decomposition
    # relations (child -> parent, role Refines).
    children: dict[str, str] = {}
    for el in data["elements"]:
        for part in el.get("parts", []):
            children[part["uid"]] = el["uid"]
    finest: list[tuple[str, str, object]] = []
    for el in data["elements"]:
        holder_key = el.get("key") or el["uid"]
        for p in el.get("parents") or []:
            target = resolver.resolve(p["uid"], el.get("unit"))
            finest.append((holder_key, target or p["uid"], p.get("role")))
        for part in el.get("parts", []):
            finest.append((part["uid"], holder_key, "Refines"))
            for p in part.get("parents") or []:
                target = resolver.resolve(p["uid"], el.get("unit"))
                finest.append((part["uid"], target or p["uid"], p.get("role")))
    finest_set = set(finest)

    def rho(uid: str) -> str:
        return children.get(uid, uid)

    # Recorded parent-level links: the segments' resolved links
    # (segment source->target is element target<-holder, i.e. the
    # holder is the segment's target) and the relations named by
    # the elements' recorded link distributions.
    recorded: set[tuple[str, str]] = set()
    recorded_seg: set[tuple[str, str]] = set()
    for segkey, pairs in link_pairs.items():
        for source, target in pairs:
            recorded_seg.add((rho(target), rho(source)))
    recorded |= recorded_seg
    dist_records: list[tuple[dict, object]] = []  # (entry, claiming parent uid)
    for el in data["elements"]:
        for entry in el.get("link_distributions") or []:
            dist_records.append((entry, el["uid"]))
            rel = entry["relation"]
            recorded.add((rho(rel["holder"]), rho(rel["target"])))

    rollup = {(rho(h), rho(t)) for h, t, _ in finest_set}
    for holder, target in sorted(recorded - rollup):
        source = "segments" if (holder, target) in recorded_seg else "link distribution record"
        findings.append(
            {"kind": "UNREALIZED", "segment": "link-projection",
             "detail": f"recorded parent-level link {holder} -> {target} "
                       f"(from {source}) is realised by no finest-level pair"}
        )
    for entry, claiming in dist_records:
        rel = entry["relation"]
        role = rel.get("role")
        if entry.get("retain_parent"):
            if (rel["holder"], rel["target"], role) not in finest_set:
                findings.append(
                    {"kind": "UNREALIZED", "segment": "link-projection",
                     "detail": f"relation {rel['holder']} -> {rel['target']} "
                               f"recorded as parent-retained by {claiming} is "
                               "absent from the finest-level graph"}
                )
            continue
        for ep in entry.get("endpoints") or []:
            if (ep["holder"], ep["target"], role) not in finest_set:
                findings.append(
                    {"kind": "UNREALIZED", "segment": "link-projection",
                     "detail": f"distributed endpoint {ep['holder']} -> "
                               f"{ep['target']} of relation {rel['holder']} -> "
                               f"{rel['target']} (recorded by {claiming}) is "
                               "absent from the finest-level graph"}
                )
    for holder, target, role in sorted(finest_set):
        if holder in children and children[holder] == target and role == "Refines":
            continue  # decomposition relation, not a trace link
        if holder not in children and target not in children:
            continue  # parent-level link between unsplit elements: its own record
        if (rho(holder), rho(target)) not in recorded:
            findings.append(
                {"kind": "ORPHAN-LINK", "segment": "link-projection",
                 "detail": f"finest-level link {holder} -> {target} projects "
                           f"to {rho(holder)} -> {rho(target)}, which no "
                           "segment or link distribution records"}
            )

    chains = []
    for req, de in sorted(links.get("domain-design", {}).items()):
        vt = links.get("verification", {}).get(de)
        chains.append({"requirement": req, "design": de, "verification": vt})

    # Per-Unit Construction chains: an element link a per-Unit stage
    # recorded, plus whether the Unit's code-generation segment
    # covers the link's target as implemented (status OK). `implemented`
    # is None when the Unit has no code-generation segment at all.
    unit_chains = []
    for segkey in segment_keys:
        if "@" not in segkey:
            continue
        stage, unit_uid = segkey.split("@", 1)
        if stage in PROSE_TARGET_STAGES:
            continue
        codegen = coverage_ok.get(f"code-generation@{unit_uid}")
        for source, target in sorted(link_pairs[segkey]):
            unit_chains.append({
                "unit": unit_uid,
                "stage": stage,
                "source": source,
                "target": target,
                "implemented": None if codegen is None else target in codegen,
            })

    result = {
        "segments_read": segment_keys,
        "chains": chains,
        "complete_chains": [c for c in chains if c["verification"]],
        "unit_chains": unit_chains,
        "finest_links": [
            {"holder": h, "target": t, "role": r}
            for h, t, r in sorted(finest_set, key=lambda x: (x[0], x[1], str(x[2])))
        ],
        "parent_links_derived": {
            "derived": True,
            "note": "rollup of finest_links (GC-L5): parent A links parent B "
                    "iff some finest-level node of A links some finest-level "
                    "node of B; computed, not recorded",
            "links": [
                {"holder": h, "target": t}
                for h, t in sorted(rollup)
            ],
        },
        "findings": findings,
    }
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")

    print(f"segments read: {result['segments_read']}")
    print(f"cross-stage chains: {len(chains)} ({len(result['complete_chains'])} complete to verification)")
    for chain in result["complete_chains"]:
        print(f"  chain: {chain['requirement']} -> {chain['design']} -> {chain['verification']}")
    print(f"per-unit chains: {len(unit_chains)}")
    for chain in unit_chains:
        print(f"  unit chain: [{chain['unit']}] {chain['source']} -> {chain['target']} "
              f"({chain['stage']}, implemented={chain['implemented']})")
    print(f"findings: {len(findings)}")
    for finding in findings:
        print(f"  [{finding['kind']}] ({finding['segment']}) {finding['detail']}")
    print(f"wrote {OUT}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
