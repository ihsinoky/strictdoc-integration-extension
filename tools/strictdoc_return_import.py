#!/usr/bin/env python3
"""ReqIF return import for the strictdoc plugin (WP3).

Implements the return half of proposal section 10 item 12 (strong
form) on the SDoc<->ALM axis of item 3: an ALM tool that received our
ReqIF export sends a ReqIF file back; this tool records what the ALM
assigned and decided -- its unique IDs and its status/attribute
values -- into the extension state, keyed by MID (item 6: the ALM is
the numbering authority; the extension holds the correspondence
table).

Contract of a return file (the extension's side of the exchange):

- Objects are matched by SPEC-OBJECT IDENTIFIER, which on this axis
  is the MID (exports are made with --reqif-enable-mid). An object
  whose IDENTIFIER is not a MID on record is UNKNOWN: it is reported
  by name and never merged -- nothing is invented to accommodate it.
- ATTRIBUTE MATCH MODE (--match-mode attribute, WP4): for an ALM
  that mints its own SpecObject IDENTIFIERs -- classic DOORS 9 is
  the case on record: objects arrive in its ReqIF export under
  DOORS-assigned identifiers, but the MID survives as the value of
  an ordinary attribute (the "StrictDoc MID" column of the outbound
  CSV, carried DOORS-side as an object attribute and exported back
  under that attribute name). In this mode an object is matched by
  the value of the attribute named by --mid-attribute when its
  IDENTIFIER is not on record. The mode is selected explicitly,
  never guessed from the file. Matching stays strict:
  * an object matched via the attribute is reported as
    ATTRIBUTE-MATCHED, distinctly from IDENTIFIER-matched objects;
  * if an object's IDENTIFIER matches one record and its MID
    attribute value matches a DIFFERENT record, that is a CONFLICT;
  * if two objects in one return carry the same MID attribute
    value, that is a CONFLICT (one record cannot be two objects);
  * an object matched by neither is UNKNOWN, exactly as in
    IDENTIFIER mode.
  Conflicts reject the return as a whole, under the same atomicity
  rule as unknown objects.
- The ALM's unique ID for an object is the value of the attribute
  whose definition LONG-NAME is "ALM ID" (--alm-id-attribute).
- Every other attribute whose definition LONG-NAME starts with
  "ALM " (--alm-prefix) is an ALM-returned attribute and is recorded
  verbatim under its LONG-NAME (e.g. "ALM STATUS", "ALM REVIEWER").
- Merging is per-key and ALM-owned only: a returned value overwrites
  the recorded value for the same attribute; attributes absent from
  this return keep their recorded values (partial returns are
  legitimate). Content, MIDs and established splits in the state are
  never touched by this tool.
- The import is ATOMIC (validate-then-write). The whole return file
  is parsed and classified first, and every correspondence update is
  computed in memory. A return is FULLY CLASSIFIABLE when every
  SpecObject it carries is matched to exactly one record (by
  IDENTIFIER, or in attribute mode by the MID attribute) and no two
  matching keys disagree. Only a fully classifiable return is
  written, in a single write of the state file. If any SpecObject
  is unknown, or any conflict is found, the return is rejected as
  a whole: the pending updates are discarded, the state file is
  left byte-identical, and the exit code is 1. (A rejected return
  must never leave the state half-updated -- Codex WP3 review,
  High.) Recorded MIDs MISSING from the return do NOT make it
  unclassifiable: partial returns are legitimate, the missing
  ones are reported, and the rest still applies.

Reporting is explicit (no silence): the report counts the objects
seen, lists every UNKNOWN object, every ATTRIBUTE-MATCHED object
(attribute mode), every CONFLICT, and every recorded MID that is
MISSING from the return file. Exit code is 1 when any unknown
object or conflict was present (operator attention required),
else 0. With --check-out, the same findings are also written as
a check JSON which strictdoc_verify_all.py folds into the
generation check, so they surface through the generation sensor
at the gate instead of living only on this tool's stdout
(fix package 7; final whole-set cross-review F2 -- this closes
the "not yet wired into the sensor set" limit recorded in
docs/design/merge-and-reqif-postprocessing.md section 3).

The generator renders the recorded fields into the SDoc (ALM_ID /
ALM_STATUS / ALM_ATTRIBUTES); see strictdoc_generate.py.

Standard library only.
"""

import argparse
import copy
import json
import re
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

from strictdoc_mid_guard import guard_message


def old_scheme_mid_message(state: dict) -> str | None:
    """Refusal message if `state` may not be loaded, else None:
    scheme-v1 MIDs in any MID-bearing location, or recorded MIDs
    that do not match their deterministic derivation. Delegates to
    the shared guard (strictdoc_mid_guard.py) so every
    state-loading tool enforces exactly the same check."""
    return guard_message(state)



def local(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def parse_return(path: Path) -> tuple[list[dict], set[str]]:
    """Return (spec_objects, present_identifiers).

    spec_objects: [{identifier, type, values: {long_name: value}}]
    present_identifiers: SPEC-OBJECT plus SPECIFICATION identifiers
    (a recorded MID that appears in neither is reported missing).
    """
    root = ET.parse(path).getroot()
    def_names: dict[str, str] = {}    # attribute-def id -> LONG-NAME
    enum_names: dict[str, str] = {}   # enum-value id -> LONG-NAME
    type_names: dict[str, str] = {}   # spec-object-type id -> LONG-NAME
    for el in root.iter():
        name = local(el.tag)
        if name.startswith("ATTRIBUTE-DEFINITION-") and not name.endswith("-REF"):
            def_names[el.get("IDENTIFIER")] = el.get("LONG-NAME")
        elif name == "ENUM-VALUE":
            enum_names[el.get("IDENTIFIER")] = el.get("LONG-NAME")
        elif name == "SPEC-OBJECT-TYPE":
            type_names[el.get("IDENTIFIER")] = el.get("LONG-NAME")

    def value_of(value_el) -> str | None:
        kind = local(value_el.tag)
        if kind == "ATTRIBUTE-VALUE-ENUMERATION":
            names = []
            for ref in value_el.iter():
                if local(ref.tag) == "ENUM-VALUE-REF" and ref.text:
                    names.append(enum_names.get(ref.text.strip(), ref.text.strip()))
            return ", ".join(names) if names else None
        if kind == "ATTRIBUTE-VALUE-XHTML":
            return "".join(value_el.itertext())
        return value_el.get("THE-VALUE")

    objects: list[dict] = []
    present: set[str] = set()
    for el in root.iter():
        name = local(el.tag)
        if name == "SPECIFICATION":
            present.add(el.get("IDENTIFIER"))
        elif name == "SPEC-OBJECT":
            identifier = el.get("IDENTIFIER")
            present.add(identifier)
            values: dict[str, str] = {}
            type_name = None
            for child in el.iter():
                cname = local(child.tag)
                if cname == "SPEC-OBJECT-TYPE-REF" and child.text:
                    type_name = type_names.get(child.text.strip())
                elif cname.startswith("ATTRIBUTE-VALUE-"):
                    ref = None
                    for sub in child.iter():
                        if local(sub.tag).startswith("ATTRIBUTE-DEFINITION-") \
                                and local(sub.tag).endswith("-REF") and sub.text:
                            ref = sub.text.strip()
                            break
                    long_name = def_names.get(ref)
                    value = value_of(child)
                    if long_name is not None and value is not None:
                        values[long_name] = value
            objects.append(
                {"identifier": identifier, "type": type_name, "values": values}
            )
    return objects, present


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--state", required=True, help="extension state file (JSON)")
    parser.add_argument("--alm-id-attribute", default="ALM ID",
                        help="attribute LONG-NAME carrying the ALM-assigned ID")
    parser.add_argument("--alm-prefix", default="ALM ",
                        help="LONG-NAME prefix marking ALM-returned attributes")
    parser.add_argument("--match-mode", choices=("identifier", "attribute"),
                        default="identifier",
                        help="how SpecObjects are matched to records: by "
                             "SPEC-OBJECT IDENTIFIER (default), or -- for "
                             "ALMs that mint their own IDENTIFIERs, e.g. "
                             "DOORS 9 -- by the preserved MID attribute "
                             "when the IDENTIFIER is not on record")
    parser.add_argument("--mid-attribute", default="StrictDoc MID",
                        help="attribute LONG-NAME whose value carries our "
                             "MID (attribute match mode only)")
    parser.add_argument("--check-out", required=False, default=None,
                        help="write the import findings (unknown / conflict "
                             "/ missing / attribute-matched) as a check JSON "
                             "at this path, for strictdoc_verify_all.py to "
                             "fold into the generation check")
    parser.add_argument("return_file", help="ReqIF file returned by the ALM")
    args = parser.parse_args()

    state_path = Path(args.state)
    state = json.loads(state_path.read_text(encoding="utf-8"))
    scheme_msg = old_scheme_mid_message(state)
    if scheme_msg:
        print(f"RETURN IMPORT REFUSED: {scheme_msg}")
        return 1
    mids: dict[str, str] = state.get("mids", {})
    mid_to_key = {mid: key for key, mid in mids.items()}
    correspondence: dict[str, dict] = state.get("correspondence", {})

    objects, present = parse_return(Path(args.return_file))

    # Validate-then-write: classify the ENTIRE return and compute
    # every pending correspondence update against an in-memory copy.
    # Nothing below this loop touches the state file.
    # Classification: resolve every object to the MID of its record
    # (or to UNKNOWN / CONFLICT) before anything is applied.
    attribute_mode = args.match_mode == "attribute"
    matched: list[tuple[dict, str, str]] = []  # (object, mid, how)
    unknown: list[dict] = []
    conflicts: list[str] = []
    claimed_by: dict[str, str] = {}  # mid -> identifier of claiming object
    for obj in objects:
        identifier = obj["identifier"]
        id_mid = identifier if identifier in mid_to_key else None
        attr_mid = None
        if attribute_mode:
            candidate = obj["values"].get(args.mid_attribute)
            if candidate in mid_to_key:
                attr_mid = candidate
        if id_mid is not None and attr_mid is not None and id_mid != attr_mid:
            conflicts.append(
                f"{identifier}: IDENTIFIER matches record "
                f"{mid_to_key[id_mid]} but attribute "
                f"{args.mid_attribute!r} matches record "
                f"{mid_to_key[attr_mid]}; the two keys disagree")
            continue
        mid = id_mid if id_mid is not None else attr_mid
        if mid is None:
            unknown.append(obj)
            continue
        if mid in claimed_by:
            conflicts.append(
                f"{identifier}: record {mid_to_key[mid]} is also claimed "
                f"by object {claimed_by[mid]} in this return; one record "
                "cannot be two objects")
            continue
        claimed_by[mid] = identifier
        matched.append((obj, mid, "identifier" if id_mid is not None
                        else "attribute"))
    attribute_matched = [m for m in matched if m[2] == "attribute"]
    for _, mid, _ in matched:
        present.add(mid)

    new_correspondence = copy.deepcopy(correspondence)
    updated = 0
    created = 0
    seen_no_data = 0
    for obj, mid, _how in matched:
        state_key = mid_to_key[mid]
        values = obj["values"]
        alm_id = values.get(args.alm_id_attribute)
        alm_attrs = {
            ln: v for ln, v in values.items()
            if ln.startswith(args.alm_prefix) and ln != args.alm_id_attribute
        }
        if alm_id is None and not alm_attrs:
            seen_no_data += 1
            continue
        scope, _, key = state_key.partition("|")
        entry = new_correspondence.get(mid)
        is_new = entry is None
        before = None if is_new else json.dumps(entry, sort_keys=True)
        if is_new:
            entry = {
                "scope": scope,
                "key": key,
                "uid": key if scope == "node" else None,
                "local_id": key if scope == "node" else None,
                "alm_id": None,
                "alm_attributes": {},
            }
            new_correspondence[mid] = entry
        if alm_id is not None:
            entry["alm_id"] = alm_id
        entry.setdefault("alm_attributes", {}).update(alm_attrs)
        if is_new:
            created += 1
        elif json.dumps(entry, sort_keys=True) != before:
            updated += 1

    missing = sorted(
        (key, mid) for mid, key in mid_to_key.items() if mid not in present
    )

    rejected = bool(unknown) or bool(conflicts)
    changed = not rejected and (updated > 0 or created > 0)
    if changed:
        state["correspondence"] = new_correspondence
        state_path.write_text(
            json.dumps(state, indent=2, sort_keys=True) + "\n", encoding="utf-8"
        )

    print(f"return import: {args.return_file}")
    print(f"  recorded MIDs in state: {len(mids)}")
    print(f"  SpecObjects in return file: {len(objects)} "
          f"(known {len(matched)}, unknown {len(unknown)}, "
          f"conflicts {len(conflicts)})")
    if attribute_mode:
        print(f"  match mode: attribute (MID attribute: "
              f"{args.mid_attribute!r}); matched by IDENTIFIER: "
              f"{len(matched) - len(attribute_matched)}, matched by "
              f"MID attribute: {len(attribute_matched)}")
        if attribute_matched:
            print("  ATTRIBUTE-MATCHED SpecObjects (IDENTIFIER not on "
                  "record; matched via the MID attribute):")
            for obj, mid, _ in attribute_matched:
                print(f"    - {obj['identifier']} -> {mid_to_key[mid]} "
                      f"({mid})")
        if conflicts:
            print("  CONFLICTS (return REJECTED):")
            for conflict in conflicts:
                print(f"    - {conflict}")
    if rejected:
        print(f"  correspondence records updated: 0 (return REJECTED: "
              f"{updated + created} pending update(s) discarded); "
              f"known objects without ALM data: {seen_no_data}")
        print("  state file unchanged (a rejected return writes nothing)")
    else:
        print(f"  correspondence records updated: {updated} (new: {created}); "
              f"known objects without ALM data: {seen_no_data}")
        print(f"  state file {'updated' if changed else 'unchanged'}")
    if unknown:
        print("  UNKNOWN SpecObjects (reported, NOT merged):")
        for obj in unknown:
            hint = obj["values"].get("ReqIF.ForeignID", "-")
            line = (f"    - {obj['identifier']} type={obj['type']} "
                    f"ReqIF.ForeignID={hint}")
            if attribute_mode:
                attr_value = obj["values"].get(args.mid_attribute, "-")
                line += f" {args.mid_attribute}={attr_value}"
            print(line)
    else:
        print("  UNKNOWN SpecObjects: none")
    if missing:
        print("  MISSING recorded MIDs (on record, absent from return file):")
        for key, mid in missing:
            print(f"    - {key} ({mid})")
    else:
        print("  MISSING recorded MIDs: none")
    if args.check_out:
        # The check file is written on EVERY run past the state
        # guard, accepted or rejected: it is the artefact the
        # verification step folds into the generation check, and a
        # rejected return is exactly the case that must surface.
        check = {
            "tool": "strictdoc-alm-check",
            "source": "return-import",
            "match_mode": args.match_mode,
            "rejected": rejected,
            "unknown": [
                {"identifier": obj["identifier"], "type": obj["type"]}
                for obj in unknown
            ],
            "conflicts": conflicts,
            "missing": [
                {"key": key, "mid": mid} for key, mid in missing
            ],
            "attribute_matched": [
                {"identifier": obj["identifier"], "key": mid_to_key[mid]}
                for obj, mid, _ in attribute_matched
            ],
            "counts": {
                "spec_objects": len(objects),
                "known": len(matched),
                "updated": updated,
                "created": created,
            },
        }
        Path(args.check_out).write_text(
            json.dumps(check, indent=2) + "\n", encoding="utf-8")
        print(f"  wrote {args.check_out}: {len(unknown)} unknown, "
              f"{len(conflicts)} conflict(s), {len(missing)} missing")
    return 1 if rejected else 0


if __name__ == "__main__":
    sys.exit(main())
