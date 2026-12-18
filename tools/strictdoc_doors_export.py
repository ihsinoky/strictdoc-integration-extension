#!/usr/bin/env python3
"""DOORS exchange, outbound leg (WP4): SDoc -> JSON -> CSV -> DOORS.

Implements the outbound half of the exchange shape the PO settled at
the stage-1 gate (proposal section 10, gate record): StrictDoc ->
DOORS goes SDoc -> JSON -> CSV -> DOORS, NOT ReqIF. DOORS 9's ReqIF
import always creates new modules with new absolute numbers (see
docs/reviews/alm-reqif-ibm-doors.md Part 1), so a ReqIF file can
never update a DOORS 9 module in place; the spreadsheet/CSV import
can, when it is run in "Update existing objects" mode with a
designated key column. This tool emits the files that path consumes:

- doors-exchange.json -- the canonical intermediate: every document,
  section, traceable element and text node of the generated SDoc,
  with UID, MID, type, title, statement, grammar fields, the
  ALM-owned fields recorded in the state, and every relation
  (source UID, target UID, role). Lossless with respect to the SDoc
  content: re-reading it rebuilds the same inventory.
- one CSV per SDoc document, shaped for the DOORS 9 spreadsheet
  import (IBM DOORS 9.7.2, "Importing spreadsheets"): the first row
  carries column labels, and DOORS assigns each column to the
  attribute of that name, creating the attribute if it does not
  exist. Columns: "Object Heading" (the DOORS system attribute that
  receives the element title) and "Object Text" (the element
  statement), then "StrictDoc MID" -- the element's MID carried as a
  regular attribute column; this is the cross-reference key on the
  DOORS side and the column to designate as the import key for
  update-style re-imports -- then "StrictDoc UID", "StrictDoc
  Type", and one column per grammar/extension attribute present in
  the document (CATEGORY, UNIT, ARTIFACT, ALM_ID, ALM_STATUS, and
  one column per further ALM-returned attribute, under its recorded
  name).
- links.csv -- every relation as (source MID, target MID, link
  type/role, plus UIDs and documents for the operator). The DOORS
  spreadsheet import has no link concept: DOORS links live in link
  modules / linksets and are created inside DOORS (manually or via
  DXL), locating the objects by their "StrictDoc MID" attribute.
  This file is the operating-procedure input for that step; see
  docs/design/doors-exchange.md.

The source of truth is the generated SDoc (the persistent record,
proposal section 10 item 3) plus the extension state, which is used
to cross-check that every traceable node's MID is on record.

Validation is explicit (no silence) and happens BEFORE anything is
written: duplicate element UIDs, and relation targets that do not
resolve to an element of the inventory, abort the export with exit
1 and no output files. After writing, the tool re-reads its own
JSON and CSVs from disk and recounts them against the inventory;
any mismatch is exit 1. (The counts printed are that recount.)

Field values written in SDoc multiline syntax (`FIELD: >>>`, the
content lines, a closing `<<<` line) are captured whole by the
parser: the JSON statement and the CSV Object Text carry the full
multiline text, never the literal opening marker. An earlier
version of the parser read only the remainder of the `FIELD:` line
and silently exported `>>>` as the statement (Codex review of
WP4, Medium; docs/design/review-fixes-3.md).

Standard library only.
"""

import argparse
import csv
import io
import json
import re
import sys
from pathlib import Path

from strictdoc_mid_guard import guard_message


def old_scheme_mid_message(state: dict) -> str | None:
    """Refusal message if `state` may not be loaded, else None:
    scheme-v1 MIDs in any MID-bearing location, or recorded MIDs
    that do not match their deterministic derivation. Delegates to
    the shared guard (strictdoc_mid_guard.py) so every
    state-loading tool enforces exactly the same check."""
    return guard_message(state)


TRACEABLE_TAGS = ("REQUIREMENT", "DESIGN_ELEMENT", "VERIFICATION")

# Grammar/extension attribute columns, in canonical order, after the
# fixed prefix. A column appears in a document's CSV when at least
# one element of that document carries the attribute (or an
# ALM_ATTRIBUTES key of that name).
FIXED_COLUMNS = ["Object Heading", "Object Text", "StrictDoc MID",
                 "StrictDoc UID", "StrictDoc Type"]
ATTRIBUTE_COLUMNS = ["CATEGORY", "UNIT", "ARTIFACT", "ALM_ID", "ALM_STATUS"]

FIELD_PREFIXES = ("MID:", "UID:", "TITLE:", "STATEMENT:", "CATEGORY:",
                  "UNIT:", "ARTIFACT:", "ALM_ID:", "ALM_STATUS:",
                  "ALM_ATTRIBUTES:")


def parse_sdoc(text: str) -> tuple[dict, list[dict], list[dict]]:
    """Parse one generated .sdoc file into (document, sections, nodes).

    Nodes carry their section title; traceable nodes carry their
    fields and relations (parents, as emitted by the generator).
    """
    document = None
    sections: list[dict] = []
    nodes: list[dict] = []
    current_section = None
    block_tag = None
    block: dict = {}
    relations: list[dict] = []
    in_relations = False
    pending_rel: dict | None = None
    multiline_field: str | None = None
    multiline_lines: list[str] = []

    def flush_block() -> None:
        nonlocal document, current_section, block_tag, block, relations
        nonlocal multiline_field, multiline_lines
        if multiline_field is not None:
            # Unterminated multiline value (StrictDoc itself would
            # reject the file): keep the accumulated text rather
            # than dropping it silently.
            block[multiline_field] = "\n".join(multiline_lines)
            multiline_field = None
            multiline_lines = []
        if block_tag == "DOCUMENT":
            document = {"uid": block.get("UID"), "mid": block.get("MID"),
                        "title": block.get("TITLE")}
        elif block_tag == "SECTION":
            current_section = {"uid": block.get("UID"),
                               "mid": block.get("MID"),
                               "title": block.get("TITLE")}
            sections.append(current_section)
        elif block_tag in TRACEABLE_TAGS or block_tag == "TEXT":
            node = dict(block)
            node["tag"] = block_tag
            node["section"] = current_section["title"] if current_section else None
            node["relations"] = relations
            nodes.append(node)
        block_tag = None
        block = {}
        relations = []

    for raw_line in text.splitlines():
        line = raw_line.rstrip("\n")
        stripped = line.strip()
        if multiline_field is not None:
            # Inside a >>> ... <<< multiline field value: every line
            # is content (blank lines included) until the closing
            # marker. Nothing else in the grammar may interrupt it.
            if stripped == "<<<":
                block[multiline_field] = "\n".join(multiline_lines)
                multiline_field = None
                multiline_lines = []
            else:
                multiline_lines.append(line)
            continue
        if stripped.startswith("[[SECTION]]"):
            flush_block()
            block_tag = "SECTION"
            in_relations = False
            continue
        if stripped == "[[/SECTION]]":
            flush_block()
            current_section = None
            continue
        if stripped.startswith("[") and stripped.endswith("]") \
                and not stripped.startswith("[["):
            flush_block()
            block_tag = stripped[1:-1]
            in_relations = False
            continue
        if block_tag is None:
            continue
        if stripped == "RELATIONS:":
            in_relations = True
            pending_rel = None
            continue
        if in_relations:
            if stripped.startswith("- TYPE:"):
                pending_rel = {"type": stripped.split(":", 1)[1].strip()}
                relations.append(pending_rel)
            elif stripped.startswith("VALUE:") and pending_rel is not None:
                pending_rel["value"] = stripped.split(":", 1)[1].strip()
            elif stripped.startswith("ROLE:") and pending_rel is not None:
                pending_rel["role"] = stripped.split(":", 1)[1].strip()
            elif stripped == "":
                in_relations = False
            continue
        for prefix in FIELD_PREFIXES:
            if line.startswith(prefix):
                value = line[len(prefix):].strip()
                if value == ">>>":
                    # SDoc multiline syntax: the value is the text
                    # between this marker and the closing <<< line.
                    multiline_field = prefix[:-1]
                    multiline_lines = []
                else:
                    block[prefix[:-1]] = value
                break
    flush_block()
    return document, sections, nodes


def build_inventory(sdoc_dir: Path, state: dict) -> tuple[dict, list[str]]:
    """Build the exchange inventory from the SDoc files + state.

    Returns (inventory, problems). Problems are fatal: the caller
    reports them and writes nothing.
    """
    problems: list[str] = []
    documents: list[dict] = []
    sections: list[dict] = []
    elements: list[dict] = []
    texts: list[dict] = []
    by_uid: dict[str, dict] = {}

    for sdoc_path in sorted(sdoc_dir.glob("*.sdoc")):
        document, doc_sections, nodes = parse_sdoc(
            sdoc_path.read_text(encoding="utf-8"))
        if document is None:
            problems.append(f"{sdoc_path.name}: no [DOCUMENT] block")
            continue
        document["file"] = sdoc_path.name
        documents.append(document)
        for section in doc_sections:
            sections.append({**section, "document": document["uid"]})
        for node in nodes:
            if node["tag"] == "TEXT":
                texts.append({
                    "mid": node.get("MID"),
                    "document": document["uid"],
                    "section": node.get("section"),
                    "statement": node.get("STATEMENT"),
                })
                continue
            uid = node.get("UID")
            if uid in by_uid:
                problems.append(f"duplicate element UID in SDoc: {uid}")
                continue
            fields = {k: node[k] for k in ("CATEGORY", "UNIT", "ARTIFACT")
                      if node.get(k) is not None}
            alm_attrs = {}
            if node.get("ALM_ATTRIBUTES"):
                try:
                    alm_attrs = json.loads(node["ALM_ATTRIBUTES"])
                except json.JSONDecodeError:
                    problems.append(
                        f"{uid}: ALM_ATTRIBUTES is not valid JSON: "
                        f"{node['ALM_ATTRIBUTES']!r}")
            alm = {"id": node.get("ALM_ID"), "status": node.get("ALM_STATUS"),
                   "attributes": alm_attrs}
            relations = [
                {"source": uid, "target": rel.get("value"),
                 "role": rel.get("role")}
                for rel in node.get("relations", [])
            ]
            element = {
                "uid": uid,
                "mid": node.get("MID"),
                "type": node["tag"],
                "document": document["uid"],
                "section": node.get("section"),
                "title": node.get("TITLE"),
                "statement": node.get("STATEMENT"),
                "fields": fields,
                "alm": alm,
                "relations": relations,
            }
            by_uid[uid] = element
            elements.append(element)

    flat_relations: list[dict] = []
    for element in elements:
        for rel in element["relations"]:
            target = by_uid.get(rel["target"])
            if target is None:
                problems.append(
                    f"unresolved relation target: {rel['source']} -> "
                    f"{rel['target']} (role {rel['role']}); the target "
                    "UID is not an element of the inventory, so no "
                    "target MID exists for the links CSV")
                continue
            flat_relations.append({
                **rel,
                "source_mid": element["mid"],
                "target_mid": target["mid"],
            })

    recorded_mids = set(state.get("mids", {}).values())
    unrecorded = [el["uid"] for el in elements if el["mid"] not in recorded_mids]
    if unrecorded:
        problems.append(
            "traceable elements whose MID is not on record in the "
            f"state file: {unrecorded}; regenerate with "
            "strictdoc-generate so the state and the SDoc agree")

    inventory = {
        "format": "aidlc-strictdoc/doors-exchange",
        "version": 1,
        "documents": documents,
        "sections": sections,
        "elements": elements,
        "texts": texts,
        "relations": flat_relations,
    }
    return inventory, problems


def element_attribute_value(element: dict, column: str) -> str:
    if column == "Object Heading":
        return element["title"] or ""
    if column == "Object Text":
        return element["statement"] or ""
    if column == "StrictDoc MID":
        return element["mid"] or ""
    if column == "StrictDoc UID":
        return element["uid"] or ""
    if column == "StrictDoc Type":
        return element["type"] or ""
    if column in element["fields"]:
        return element["fields"][column]
    if column == "ALM_ID":
        return element["alm"]["id"] or ""
    if column == "ALM_STATUS":
        return element["alm"]["status"] or ""
    return element["alm"]["attributes"].get(column, "")


def document_columns(elements: list[dict]) -> list[str]:
    extra: set[str] = set()
    for element in elements:
        extra.update(k for k in element["alm"]["attributes"])
    ordered = [c for c in ATTRIBUTE_COLUMNS
               if any(element_attribute_value(el, c) != "" or c in el["fields"]
                      for el in elements)]
    return FIXED_COLUMNS + ordered + sorted(extra - set(ATTRIBUTE_COLUMNS))


def render_csv(rows: list[list[str]]) -> str:
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerows(rows)
    return buf.getvalue()


def write_outputs(inventory: dict, out_dir: Path) -> dict[str, str]:
    """Write doors-exchange.json, one CSV per document, links.csv.
    Returns {filename: text} for everything written."""
    out_dir.mkdir(parents=True, exist_ok=True)
    written: dict[str, str] = {}

    json_text = json.dumps(inventory, indent=2, sort_keys=True,
                           ensure_ascii=False) + "\n"
    (out_dir / "doors-exchange.json").write_text(json_text, encoding="utf-8")
    written["doors-exchange.json"] = json_text

    doc_files = {d["uid"]: d["file"] for d in inventory["documents"]}
    for doc_uid, sdoc_file in doc_files.items():
        doc_elements = [el for el in inventory["elements"]
                        if el["document"] == doc_uid]
        columns = document_columns(doc_elements)
        rows = [columns]
        for element in doc_elements:
            rows.append([element_attribute_value(element, c) for c in columns])
        csv_text = render_csv(rows)
        name = Path(sdoc_file).stem + ".csv"
        (out_dir / name).write_text(csv_text, encoding="utf-8", newline="")
        written[name] = csv_text

    doc_of = {el["uid"]: el["document"] for el in inventory["elements"]}
    link_rows = [["Source MID", "Target MID", "Link Type", "Source UID",
                  "Target UID", "Source Document", "Target Document"]]
    for rel in inventory["relations"]:
        link_rows.append([
            rel["source_mid"], rel["target_mid"], rel["role"] or "Parent",
            rel["source"], rel["target"],
            doc_of[rel["source"]], doc_of[rel["target"]],
        ])
    links_text = render_csv(link_rows)
    (out_dir / "links.csv").write_text(links_text, encoding="utf-8",
                                       newline="")
    written["links.csv"] = links_text
    return written


def verify_outputs(inventory: dict, out_dir: Path) -> list[str]:
    """Re-read the written files from disk and recount them against
    the inventory. Returns a list of mismatches (empty = verified)."""
    problems: list[str] = []
    reread = json.loads((out_dir / "doors-exchange.json").read_text(
        encoding="utf-8"))
    if reread != inventory:
        problems.append("doors-exchange.json re-read differs from the "
                        "inventory it was written from")
    inv_elements = inventory["elements"]
    inv_mids = [el["mid"] for el in inv_elements]
    if len(set(inv_mids)) != len(inv_mids):
        problems.append("duplicate MIDs in the element inventory")

    csv_mids: list[str] = []
    for doc in inventory["documents"]:
        name = Path(doc["file"]).stem + ".csv"
        with open(out_dir / name, newline="", encoding="utf-8") as fh:
            rows = list(csv.reader(fh))
        if not rows or "StrictDoc MID" not in rows[0]:
            problems.append(f"{name}: no 'StrictDoc MID' column")
            continue
        mid_col = rows[0].index("StrictDoc MID")
        csv_mids.extend(row[mid_col] for row in rows[1:])
        want = sum(1 for el in inv_elements if el["document"] == doc["uid"])
        if len(rows) - 1 != want:
            problems.append(
                f"{name}: {len(rows) - 1} data rows, inventory has "
                f"{want} elements for this document")
    if sorted(csv_mids) != sorted(inv_mids):
        problems.append(
            "CSV MID columns do not reproduce the element inventory "
            f"({len(csv_mids)} CSV rows vs {len(inv_mids)} elements)")

    with open(out_dir / "links.csv", newline="", encoding="utf-8") as fh:
        link_rows = list(csv.reader(fh))
    mid_set = set(inv_mids)
    for row in link_rows[1:]:
        for endpoint in (row[0], row[1]):
            if endpoint not in mid_set:
                problems.append(
                    f"links.csv endpoint does not resolve to an element "
                    f"MID: {endpoint}")
    if len(link_rows) - 1 != len(inventory["relations"]):
        problems.append(
            f"links.csv has {len(link_rows) - 1} rows, inventory has "
            f"{len(inventory['relations'])} relations")
    return problems


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--sdoc-dir", required=True,
                        help="directory holding the generated .sdoc files")
    parser.add_argument("--state", required=True,
                        help="extension state file (JSON)")
    parser.add_argument("--out", required=True,
                        help="output directory for the exchange files")
    args = parser.parse_args()

    sdoc_dir = Path(args.sdoc_dir)
    state = json.loads(Path(args.state).read_text(encoding="utf-8"))
    scheme_msg = old_scheme_mid_message(state)
    if scheme_msg:
        print(f"DOORS EXPORT REFUSED: {scheme_msg}")
        return 1
    inventory, problems = build_inventory(sdoc_dir, state)
    if problems:
        for problem in problems:
            print(f"DOORS EXPORT REFUSED: {problem}")
        print(f"{len(problems)} problem(s); nothing written.")
        return 1

    out_dir = Path(args.out)
    written = write_outputs(inventory, out_dir)
    mismatches = verify_outputs(inventory, out_dir)
    if mismatches:
        for mismatch in mismatches:
            print(f"DOORS EXPORT VERIFICATION FAILED: {mismatch}")
        return 1

    elements = inventory["elements"]
    print(f"doors export: {args.sdoc_dir} -> {out_dir}")
    print(f"  documents: {len(inventory['documents'])}; "
          f"sections: {len(inventory['sections'])}; "
          f"text nodes (JSON only, no UID to key in DOORS): "
          f"{len(inventory['texts'])}")
    print(f"  traceable elements: {len(elements)} "
          f"(each exactly once across the per-document CSVs; "
          f"MID column complete)")
    print(f"  relations: {len(inventory['relations'])} "
          "(links.csv; every endpoint resolves to an element MID)")
    for name in written:
        print(f"  wrote {name}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
