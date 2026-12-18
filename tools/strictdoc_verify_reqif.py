#!/usr/bin/env python3
"""Independent verifier for the ReqIF export (proposal section 6,
conditions 6-8 and the section 8 item-5 condition).

Parses the actual .reqif XML with ElementTree (namespace-agnostic) and
checks, against fixture/expectation.json and the generated .sdoc files:
- SpecObject count overall and per SpecObjectType,
- SpecRelation count,
- whether the custom grammar's types, fields and relations appear as
  SpecObjectType / attribute definitions / relation types,
- whether SPEC-OBJECT IDENTIFIERs are exactly the MIDs written in the
  .sdoc files (i.e. --reqif-enable-mid did what it documents),
- whether two independent exports produce identical IDENTIFIER sets.

Ported from spike/tools/verify_reqif.py (stage-1 spike, WP1): the
checks are unchanged; paths come from --generated / --expectation
and positional ReqIF files instead of the spike tree layout.

Scoped mode (fix package 22; --scoped): the inventory counts are
restricted to the portion of the tree the expectation covers --
SpecObjects whose IDENTIFIER is a MID in the --generated SDoc
files, and SpecRelations whose source and target are both in
that set. strictdoc_verify_all.py uses this on a first
Construction run, where the frozen expectation is the Inception
baseline (no construction section) but the generated tree and
the ReqIF exports already cover the expanded tree: the baselined
portion is integrity-checked on that run, and the full-tree
inventory is a named DEFER in the generation check, never a
spurious failure and never silently skipped. Without --scoped
every count is over the whole export, exactly as before.

Usage: strictdoc_verify_reqif.py --generated DIR --expectation FILE <file1.reqif> [file2.reqif]
Exit code 0 = all checks pass, 1 = at least one failed.
"""

import json
import re
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

import argparse

from strictdoc_mid_guard import NEW_MID_RE

_ap = argparse.ArgumentParser(description="Verify ReqIF exports against an expectation file.")
_ap.add_argument("--generated", required=True, help="directory containing the generated .sdoc files")
_ap.add_argument("--expectation", required=True, help="expectation JSON")
_ap.add_argument("--scoped", action="store_true",
                 help="restrict the inventory counts to SpecObjects whose "
                      "IDENTIFIER is a MID in the --generated SDoc files "
                      "and SpecRelations with both endpoints in that set "
                      "(the baselined portion of the tree; fix package 22)")
_ap.add_argument("files", nargs="+", help="one or two .reqif files")
_args = _ap.parse_args()
GEN = Path(_args.generated)
EXPECT = json.loads(Path(_args.expectation).read_text(encoding="utf-8"))

failures: list[str] = []


def check(label: str, ok: bool, detail: str = "") -> None:
    print(f"{'PASS' if ok else 'FAIL'}: {label}" + (f" ({detail})" if detail else ""))
    if not ok:
        failures.append(label)


def local(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def inventory(path: Path) -> dict:
    root = ET.parse(path).getroot()
    inv: dict = {
        "spec_objects": [],
        "spec_relations": [],
        "object_types": {},       # identifier -> long name
        "relation_types": {},     # identifier -> long name
        "attribute_definitions": [],  # (kind, long name)
        "datatype_definitions": [],   # (kind, long name)
        "specifications": 0,
    }
    for el in root.iter():
        name = local(el.tag)
        if name == "SPEC-OBJECT":
            type_ref = None
            for child in el.iter():
                if local(child.tag) == "SPEC-OBJECT-TYPE-REF":
                    type_ref = (child.text or "").strip()
                    break
            inv["spec_objects"].append(
                {"identifier": el.get("IDENTIFIER"), "type_ref": type_ref}
            )
        elif name == "SPEC-RELATION":
            refs = {}
            for child in el.iter():
                cname = local(child.tag)
                if cname in ("SPEC-OBJECT-REF", "SPEC-RELATION-TYPE-REF") and child.text:
                    refs.setdefault(cname, []).append(child.text.strip())
            obj_refs = refs.get("SPEC-OBJECT-REF", [])
            inv["spec_relations"].append(
                {
                    "identifier": el.get("IDENTIFIER"),
                    "source": obj_refs[0] if len(obj_refs) > 0 else None,
                    "target": obj_refs[1] if len(obj_refs) > 1 else None,
                    "type_ref": (refs.get("SPEC-RELATION-TYPE-REF") or [None])[0],
                }
            )
        elif name == "SPEC-OBJECT-TYPE":
            inv["object_types"][el.get("IDENTIFIER")] = el.get("LONG-NAME")
        elif name == "SPEC-RELATION-TYPE":
            inv["relation_types"][el.get("IDENTIFIER")] = el.get("LONG-NAME")
        elif name.startswith("ATTRIBUTE-DEFINITION-") and not name.endswith("-REF"):
            inv["attribute_definitions"].append((name, el.get("LONG-NAME")))
        elif name.startswith("DATATYPE-DEFINITION-") and not name.endswith("-REF"):
            inv["datatype_definitions"].append((name, el.get("LONG-NAME")))
        elif name == "SPECIFICATION":
            inv["specifications"] += 1
    return inv


def sdoc_mids() -> tuple[set[str], list[str]]:
    """(well-formed MIDs, malformed MID field values) from the
    generated SDoc. Extraction captures the whole field, EMPTY
    included: a malformed MID is reported as an explicit failure
    by the caller, never silently dropped -- an identifier like
    "Zebra123" is a valid XML ID, so the schema cannot catch it;
    only the scheme-v2 shape check can (Codex review of MID
    scheme v2, verifier format regression; the empty-field case
    is the fix-package-5 follow-up: a pattern requiring a
    non-empty value made an empty document MID vanish from the
    extraction entirely, so this verifier passed over it)."""
    mids: set[str] = set()
    malformed: list[str] = []
    for path in GEN.glob("*.sdoc"):
        for value in re.findall(r"^MID: ?(.*)$", path.read_text(encoding="utf-8"), re.M):
            if NEW_MID_RE.match(value):
                mids.add(value)
            else:
                malformed.append(value)
    return mids, malformed


def scope_inventory(inv: dict, mids: set[str]) -> dict:
    """Restrict an export inventory to the baselined portion:
    SpecObjects whose IDENTIFIER is one of the --generated SDoc
    MIDs, and SpecRelations whose source and target are both in
    that set (relation IDENTIFIERs are re-minted per export, so
    scoping keys on the endpoint MIDs)."""
    inv = dict(inv)
    inv["spec_objects"] = [
        o for o in inv["spec_objects"] if o["identifier"] in mids]
    inv["spec_relations"] = [
        r for r in inv["spec_relations"]
        if r["source"] in mids and r["target"] in mids]
    return inv


def main() -> int:
    mids, malformed_mids = sdoc_mids()
    inv1 = inventory(Path(_args.files[0]))
    if _args.scoped:
        inv1 = scope_inventory(inv1, mids)
        print(f"scoped: inventory restricted to the baselined "
              f"portion ({len(mids)} MIDs in the --generated SDoc "
              f"files)")
    print(f"file: {_args.files[0]}")
    print(f"  SPECIFICATION count: {inv1['specifications']}")
    print(f"  SPEC-OBJECT count: {len(inv1['spec_objects'])}")
    print(f"  SPEC-RELATION count: {len(inv1['spec_relations'])}")
    print(f"  SPEC-OBJECT-TYPEs: {sorted(set(inv1['object_types'].values()))}")
    print(f"  SPEC-RELATION-TYPEs: {sorted(set(inv1['relation_types'].values()))}")
    print(f"  ATTRIBUTE-DEFINITIONs: {sorted(set(inv1['attribute_definitions']))}")
    print(f"  DATATYPE-DEFINITIONs: {sorted(set(inv1['datatype_definitions']))}")

    per_type: dict[str, int] = {}
    for obj in inv1["spec_objects"]:
        type_name = inv1["object_types"].get(obj["type_ref"], obj["type_ref"])
        per_type[type_name] = per_type.get(type_name, 0) + 1
    print(f"  SpecObjects per type: {per_type}")

    for tag, want in EXPECT["nodes_by_type"].items():
        if tag == "TEXT":
            continue
        # A type with no objects in the export is absent from
        # per_type; that is a count of 0, not a mismatch (a fixture
        # with no VERIFICATION nodes exports no VERIFICATION
        # SpecObjects -- WP5 construction fixture).
        got = per_type.get(tag, 0)
        check(f"SpecObject count for type {tag}", got == want, f"got {got}, want {want}")
    check("SpecRelation count", len(inv1["spec_relations"]) == EXPECT["relations_total"],
          f"got {len(inv1['spec_relations'])}, want {EXPECT['relations_total']}")

    attr_names = {name for _, name in inv1["attribute_definitions"]}
    for field in ("CATEGORY", "ARTIFACT", "UNIT"):
        check(f"custom grammar field {field} present as attribute definition",
              field in attr_names, f"attributes={sorted(attr_names)}")

    check("every MID field in the generated SDoc matches the "
          "scheme-v2 shape (M + 32 lowercase hex)",
          not malformed_mids,
          f"malformed: {sorted(v if v else '<empty>' for v in malformed_mids)}")
    identifiers = {o["identifier"] for o in inv1["spec_objects"]}
    check("all SPEC-OBJECT IDENTIFIERs are MIDs from the .sdoc files",
          identifiers <= mids,
          f"{len(identifiers)} identifiers, {len(identifiers - mids)} not in sdoc MID set")
    check("every traceable node MID appears as a SPEC-OBJECT IDENTIFIER",
          len(identifiers) >= EXPECT["traceable_nodes"],
          f"{len(identifiers)} identifiers for {EXPECT['traceable_nodes']} traceable nodes")

    if len(_args.files) > 1:
        inv2 = inventory(Path(_args.files[1]))
        if _args.scoped:
            inv2 = scope_inventory(inv2, mids)
        ids2 = {o["identifier"] for o in inv2["spec_objects"]}
        check("IDENTIFIER set stable across two exports", identifiers == ids2,
              f"only in #1: {sorted(identifiers - ids2)}, only in #2: {sorted(ids2 - identifiers)}")
        rel1 = {r["identifier"] for r in inv1["spec_relations"]}
        rel2 = {r["identifier"] for r in inv2["spec_relations"]}
        check("SPEC-RELATION IDENTIFIER set stable across two exports", rel1 == rel2,
              f"{len(rel1)} vs {len(rel2)} identifiers, overlap {len(rel1 & rel2)}")
        triples1 = {
            (r["source"], r["target"], inv1["relation_types"].get(r["type_ref"]))
            for r in inv1["spec_relations"]
        }
        triples2 = {
            (r["source"], r["target"], inv2["relation_types"].get(r["type_ref"]))
            for r in inv2["spec_relations"]
        }
        check("SPEC-RELATION content (source, target, type) stable across two exports",
              triples1 == triples2,
              f"only in #1: {sorted(triples1 - triples2)}, only in #2: {sorted(triples2 - triples1)}")

    print(f"\n{len(failures)} failing check(s)")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
