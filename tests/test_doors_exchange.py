"""WP4 tests: the DOORS exchange shapes.

Outbound (SDoc -> JSON -> CSV -> DOORS): drives
strictdoc_doors_export.py on the WP1 fixture (refinement children,
a TEXT node) and the clean fixture, and checks the JSON and CSVs
against inventories counted independently from the SDoc files
themselves -- not from the tool's own report. Includes the negative
case: an SDoc whose relation target does not resolve must be
refused before anything is written.

Return (DOORS -> ReqIF -> StrictDoc): builds a synthetic
DOORS-originated return file from a real export -- SpecObject
IDENTIFIERs rewritten DOORS-style (the ALM mints its own), our MID
carried back as the value of a "StrictDoc MID" attribute, ALM ID /
ALM STATUS as DOORS would maintain them -- and drives the return
import in the explicitly selected attribute match mode:
attribute-matched objects are reported distinctly, a changed status
lands, an unknown object rejects the whole return atomically, an
IDENTIFIER/attribute disagreement is a conflict and also rejects,
and the same file in the default IDENTIFIER mode matches nothing
(the mode is never guessed). No real DOORS is involved; the file is
built to the documented DOORS 9 behaviour (see
docs/design/doors-exchange.md).

Run: python3 -m unittest discover -s tests -v   (from the plugin root)
"""

import csv
import os
import json
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path

PLUGIN_ROOT = Path(__file__).resolve().parent.parent
REPO_ROOT = PLUGIN_ROOT.parent
TOOLS = PLUGIN_ROOT / "tools"
FIX = PLUGIN_ROOT / "tests" / "fixtures"
STRICTDOC = Path(os.environ.get(
    "STRICTDOC_BIN", REPO_ROOT / "spike" / ".venv" / "bin" / "strictdoc"))
REQIF_NS = "http://www.omg.org/spec/ReqIF/20110401/reqif.xsd"
ET.register_namespace("", REQIF_NS)

TRACEABLE = ("REQUIREMENT", "DESIGN_ELEMENT", "VERIFICATION")

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_merge_and_postprocess import build_alm_return  # noqa: E402


def run(tool, *args):
    return subprocess.run(
        [sys.executable, str(TOOLS / tool), *map(str, args)],
        capture_output=True, text=True)


def local(tag):
    return tag.rsplit("}", 1)[-1]


def q(name):
    return f"{{{REQIF_NS}}}{name}"


def count_sdoc_inventory(sdoc_dir):
    """Independent recount of a generated SDoc tree: a regex/line
    scan deliberately unlike the export tool's parser. Returns
    (elements {uid: (mid, tag, title, statement)}, texts, relations).
    """
    elements = {}
    texts = 0
    relations = 0
    for path in sorted(Path(sdoc_dir).glob("*.sdoc")):
        tag = None
        fields = {}

        def flush():
            nonlocal tag, fields, texts
            if tag in TRACEABLE and fields.get("UID"):
                elements[fields["UID"]] = (
                    fields.get("MID"), tag, fields.get("TITLE"),
                    fields.get("STATEMENT"))
            if tag == "TEXT":
                texts += 1
            tag = None
            fields = {}

        for line in path.read_text().splitlines():
            stripped = line.strip()
            if stripped in ("[[SECTION]]", "[[/SECTION]]"):
                flush()
                tag = "SECTION"
                continue
            m = re.fullmatch(r"\[([A-Z_]+)\]", stripped)
            if m:
                flush()
                tag = m.group(1)
                continue
            if tag in TRACEABLE and line.startswith("  VALUE: "):
                relations += 1
            if ": " in line and not line.startswith(" "):
                key, _, value = line.partition(": ")
                fields[key] = value
        flush()
    return elements, texts, relations


def build_doors_return(export_reqif, out_path, status_overrides=None,
                       keep_mids=(), add_unknown=False):
    """Rewrite an exported .reqif the way a DOORS 9 export back to
    us would look: DOORS mints its own SpecObject IDENTIFIERs (the
    originals in keep_mids are left untouched), our MID survives as
    the value of a "StrictDoc MID" attribute, and DOORS-side data
    rides in "ALM ID" / "ALM STATUS" attributes.

    status_overrides maps an original MID to its ALM STATUS value.
    Returns {original_mid: doors_identifier}.
    """
    status_overrides = status_overrides or {}
    tree = ET.parse(export_reqif)
    root = tree.getroot()
    new_defs = [("SDOC_MID", "StrictDoc MID"), ("ALM_ID", "ALM ID"),
                ("ALM_STATUS", "ALM STATUS")]
    type_defs = {}
    for el in root.iter():
        if local(el.tag) != "SPEC-OBJECT-TYPE":
            continue
        tid = el.get("IDENTIFIER")
        attrs = next((c for c in el if local(c.tag) == "SPEC-ATTRIBUTES"),
                     None)
        if attrs is None:
            attrs = ET.SubElement(el, q("SPEC-ATTRIBUTES"))
        type_defs[tid] = {}
        for suffix, long_name in new_defs:
            d = ET.SubElement(attrs, q("ATTRIBUTE-DEFINITION-STRING"))
            d.set("IDENTIFIER", f"{tid}_{suffix}")
            d.set("LONG-NAME", long_name)
            d.set("LAST-CHANGE", "2026-11-21T00:00:00Z")
            t = ET.SubElement(d, q("TYPE"))
            r = ET.SubElement(t, q("DATATYPE-DEFINITION-STRING-REF"))
            r.text = "SDOC_DATATYPE_SINGLE_LINE_STRING"
            type_defs[tid][long_name] = f"{tid}_{suffix}"
    objects = [el for el in root.iter() if local(el.tag) == "SPEC-OBJECT"]
    id_map = {}
    for n, el in enumerate(objects, start=1):
        original = el.get("IDENTIFIER")
        tref, values = None, None
        for ch in el:
            if local(ch.tag) == "TYPE":
                tref = ch.find(q("SPEC-OBJECT-TYPE-REF")).text.strip()
            elif local(ch.tag) == "VALUES":
                values = ch
        if values is None:
            values = ET.Element(q("VALUES"))
            el.insert(0, values)
        vals = {
            "StrictDoc MID": original,
            "ALM ID": f"DOORS-{n:04d}",
            "ALM STATUS": status_overrides.get(original, "Accepted"),
        }
        for long_name, value in vals.items():
            av = ET.SubElement(values, q("ATTRIBUTE-VALUE-STRING"))
            av.set("THE-VALUE", value)
            dfn = ET.SubElement(av, q("DEFINITION"))
            ref = ET.SubElement(dfn, q("ATTRIBUTE-DEFINITION-STRING-REF"))
            ref.text = type_defs[tref][long_name]
        if original not in keep_mids:
            id_map[original] = f"_DOORS{n:06d}"
    if add_unknown:
        container = next(el for el in root.iter()
                         if local(el.tag) == "SPEC-OBJECTS")
        req_type = next(el.get("IDENTIFIER") for el in root.iter()
                        if local(el.tag) == "SPEC-OBJECT-TYPE"
                        and el.get("LONG-NAME") == "REQUIREMENT")
        unk = ET.SubElement(container, q("SPEC-OBJECT"))
        unk.set("IDENTIFIER", "_DOORS999999")
        unk.set("LAST-CHANGE", "2026-11-21T00:00:00Z")
        values = ET.SubElement(unk, q("VALUES"))
        for long_name, value in (("StrictDoc MID", "0" * 32),
                                 ("ALM ID", "DOORS-9999"),
                                 ("ALM STATUS", "Accepted")):
            av = ET.SubElement(values, q("ATTRIBUTE-VALUE-STRING"))
            av.set("THE-VALUE", value)
            dfn = ET.SubElement(av, q("DEFINITION"))
            ref = ET.SubElement(dfn, q("ATTRIBUTE-DEFINITION-STRING-REF"))
            ref.text = type_defs[req_type][long_name]
        typ = ET.SubElement(unk, q("TYPE"))
        tr = ET.SubElement(typ, q("SPEC-OBJECT-TYPE-REF"))
        tr.text = req_type
    text = ET.tostring(root, encoding="unicode")
    for old, new in id_map.items():
        text = text.replace(f'IDENTIFIER="{old}"', f'IDENTIFIER="{new}"')
        text = text.replace(f">{old}<", f">{new}<")
    out_path.write_text(
        '<?xml version="1.0" encoding="UTF-8"?>\n' + text,
        encoding="utf-8")
    return id_map


class DoorsBase(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="strictdoc-wp4-"))
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.state = self.tmp / "state.json"
        self.out = self.tmp / "sdoc"

    def generate(self, fixture="clean"):
        elements = self.tmp / "elements.json"
        shutil.copy(FIX / fixture / "elements.json", elements)
        # --bootstrap: the wp1 fixture data carries FR-003's parts
        # and this generation is a first (stateless) one; since fix
        # package 7 (F3) bootstrap minting requires the explicit
        # flag. Inert for the part-free clean fixture.
        r = run("strictdoc_generate.py",
                "--elements", elements,
                "--grammar", TOOLS / "aidlc_grammar.sgra",
                "--out", self.out, "--state", self.state, "--bootstrap")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        return r

    def doors_export(self, out_name="doors"):
        out_dir = self.tmp / out_name
        r = run("strictdoc_doors_export.py",
                "--sdoc-dir", self.out, "--state", self.state,
                "--out", out_dir)
        return r, out_dir

    def state_json(self):
        return json.loads(self.state.read_text())

    def mid(self, uid):
        return self.state_json()["mids"][f"node|{uid}"]


class TestOutboundJson(DoorsBase):
    def test_json_round_trip_wp1_fixture(self):
        self.generate(fixture="wp1")
        r, out_dir = self.doors_export()
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)

        want_elements, want_texts, want_relations = \
            count_sdoc_inventory(self.out)
        data = json.loads((out_dir / "doors-exchange.json").read_text())
        got = {el["uid"]: (el["mid"], el["type"], el["title"],
                           el["statement"])
               for el in data["elements"]}
        # The JSON inventory is exactly the SDoc inventory, counted
        # independently from the .sdoc files.
        self.assertEqual(got, want_elements)
        self.assertEqual(len(data["texts"]), want_texts)
        self.assertGreater(want_texts, 0)  # the fixture has a TEXT node
        self.assertEqual(len(data["relations"]), want_relations)
        self.assertEqual(
            sum(len(el["relations"]) for el in data["elements"]),
            want_relations)
        for rel in data["relations"]:
            self.assertIn(rel["target"], want_elements)
            self.assertEqual(rel["source_mid"],
                             want_elements[rel["source"]][0])
            self.assertEqual(rel["target_mid"],
                             want_elements[rel["target"]][0])
        # Refinement children are elements in their own right.
        children = [u for u in want_elements if "." in u]
        self.assertTrue(children)
        for child in children:
            self.assertIn(child, got)


class TestOutboundCsv(DoorsBase):
    def test_csv_shape_and_mid_completeness(self):
        self.generate()
        r, out_dir = self.doors_export()
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)

        state_mids = {mid for key, mid in self.state_json()["mids"].items()
                      if key.startswith("node|")}
        seen_mids = []
        for name, want_rows in (("requirements.csv", 1),
                                ("design.csv", 1),
                                ("verification.csv", 1)):
            with open(out_dir / name, newline="") as fh:
                rows = list(csv.reader(fh))
            self.assertEqual(len(rows) - 1, want_rows, name)
            seen_mids.extend(row[rows[0].index("StrictDoc MID")]
                             for row in rows[1:])
        # Every traceable element exactly once; the MID column is the
        # complete set of node MIDs on record.
        self.assertEqual(sorted(seen_mids), sorted(state_mids))

        with open(out_dir / "requirements.csv", newline="") as fh:
            req_rows = list(csv.reader(fh))
        self.assertEqual(
            req_rows[0],
            ["Object Heading", "Object Text", "StrictDoc MID",
             "StrictDoc UID", "StrictDoc Type", "CATEGORY", "ARTIFACT"])
        self.assertEqual(req_rows[1][0], "Record one sample")
        self.assertEqual(req_rows[1][3], "FR-001")

        with open(out_dir / "links.csv", newline="") as fh:
            link_rows = list(csv.reader(fh))
        self.assertEqual(link_rows[0][:3],
                         ["Source MID", "Target MID", "Link Type"])
        self.assertEqual(len(link_rows) - 1, 2)
        for row in link_rows[1:]:
            self.assertIn(row[0], state_mids)
            self.assertIn(row[1], state_mids)

class TestDanglingTargetRefused(DoorsBase):
    def test_unresolved_relation_target_writes_nothing(self):
        data = json.loads((FIX / "clean" / "elements.json").read_text())
        for el in data["elements"]:
            if el["uid"] == "DE-001":
                el["parents"] = [{"role": "Implements", "uid": "FR-999"}]
        elements = self.tmp / "elements.json"
        elements.write_text(json.dumps(data, indent=2))
        r = run("strictdoc_generate.py",
                "--elements", elements,
                "--grammar", TOOLS / "aidlc_grammar.sgra",
                "--out", self.out, "--state", self.state)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        r, out_dir = self.doors_export()
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertIn("unresolved relation target", r.stdout)
        self.assertIn("FR-999", r.stdout)
        self.assertFalse(out_dir.exists())


@unittest.skipUnless(STRICTDOC.exists(), "pinned StrictDoc (spike/.venv) not present")
class TestDoorsReturnAttributeMode(DoorsBase):
    def setUp(self):
        super().setUp()
        self.generate()
        outdir = self.tmp / "exp"
        r = subprocess.run(
            [str(STRICTDOC), "export", str(self.out),
             "--formats", "reqif-sdoc", "--reqif-enable-mid",
             "--output-dir", str(outdir)],
            capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.export_reqif = outdir / "reqif" / "output.reqif"

    def import_doors(self, ret, *extra):
        return run("strictdoc_return_import.py", "--state", self.state,
                   *extra, ret)

    def test_csv_carries_alm_columns_after_identifier_return(self):
        # A WP3-style return first, so the SDoc carries ALM fields;
        # the outbound CSV/JSON must then carry them as columns.
        ret = build_alm_return(self.export_reqif, self.tmp / "return.reqif")
        r = self.import_doors(ret)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.generate()
        r, out_dir = self.doors_export()
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        with open(out_dir / "requirements.csv", newline="") as fh:
            rows = list(csv.reader(fh))
        header = rows[0]
        for column in ("ALM_ID", "ALM_STATUS", "ALM REVIEWER"):
            self.assertIn(column, header)
        row = rows[1]
        self.assertTrue(row[header.index("ALM_ID")].startswith("ALM-"))
        self.assertEqual(row[header.index("ALM_STATUS")], "Accepted")
        self.assertEqual(row[header.index("ALM REVIEWER")], "j.doe")
        data = json.loads((out_dir / "doors-exchange.json").read_text())
        fr = next(el for el in data["elements"] if el["uid"] == "FR-001")
        self.assertEqual(fr["alm"]["status"], "Accepted")
        self.assertEqual(fr["alm"]["attributes"], {"ALM REVIEWER": "j.doe"})

    def test_attribute_mode_status_lands_and_reports_distinctly(self):
        fr_mid = self.mid("FR-001")
        ret = self.tmp / "doors-return.reqif"
        build_doors_return(
            self.export_reqif, ret,
            status_overrides={fr_mid: "DOORS Review"},
            keep_mids={self.mid("VT-001")})
        r = self.import_doors(ret, "--match-mode", "attribute")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("match mode: attribute", r.stdout)
        self.assertIn("matched by IDENTIFIER: 1", r.stdout)
        self.assertIn("matched by MID attribute: 5", r.stdout)
        self.assertIn("ATTRIBUTE-MATCHED SpecObjects", r.stdout)
        self.assertIn("UNKNOWN SpecObjects: none", r.stdout)

        corr = self.state_json()["correspondence"]
        self.assertEqual(len(corr), 6)  # 3 nodes + 3 sections
        fr = corr[fr_mid]
        self.assertEqual(fr["alm_attributes"]["ALM STATUS"], "DOORS Review")
        self.assertTrue(fr["alm_id"].startswith("DOORS-"))

        # The landed status renders into the SDoc on regeneration.
        self.generate()
        text = (self.out / "requirements.sdoc").read_text()
        self.assertIn("ALM_STATUS: DOORS Review", text)

    def test_attribute_mode_unknown_rejects_atomically(self):
        fr_mid = self.mid("FR-001")
        ret = self.tmp / "doors-unknown.reqif"
        build_doors_return(
            self.export_reqif, ret,
            status_overrides={fr_mid: "Changed But Doomed"},
            add_unknown=True)
        before = self.state.read_bytes()
        r = self.import_doors(ret, "--match-mode", "attribute")
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertIn("UNKNOWN SpecObjects (reported, NOT merged)",
                      r.stdout)
        self.assertIn("state file unchanged", r.stdout)
        self.assertEqual(self.state.read_bytes(), before)
        self.assertNotIn("correspondence", self.state_json())

    def test_identifier_attribute_disagreement_is_a_conflict(self):
        ret = self.tmp / "doors-conflict.reqif"
        build_doors_return(self.export_reqif, ret)
        text = ret.read_text()
        fr_mid, de_mid = self.mid("FR-001"), self.mid("DE-001")
        # FR-001's object keeps FR-001's MID as its attribute value
        # but is given DE-001's MID as its IDENTIFIER: the two keys
        # point at different records.
        fr_doors_id = None
        tree = ET.parse(ret)
        for el in tree.getroot().iter():
            if local(el.tag) != "SPEC-OBJECT":
                continue
            for av in el.iter():
                if local(av.tag) == "ATTRIBUTE-VALUE-STRING" \
                        and av.get("THE-VALUE") == fr_mid:
                    fr_doors_id = el.get("IDENTIFIER")
        self.assertIsNotNone(fr_doors_id)
        text = text.replace(f'IDENTIFIER="{fr_doors_id}"',
                            f'IDENTIFIER="{de_mid}"')
        ret.write_text(text)
        before = self.state.read_bytes()
        r = self.import_doors(ret, "--match-mode", "attribute")
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertIn("CONFLICTS (return REJECTED)", r.stdout)
        self.assertEqual(self.state.read_bytes(), before)

    def test_identifier_mode_never_guesses_attribute_matching(self):
        ret = self.tmp / "doors-return2.reqif"
        build_doors_return(self.export_reqif, ret)
        before = self.state.read_bytes()
        r = self.import_doors(ret)  # default mode
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertIn("unknown 6", r.stdout)
        self.assertNotIn("match mode: attribute", r.stdout)
        self.assertEqual(self.state.read_bytes(), before)


if __name__ == "__main__":
    unittest.main()
