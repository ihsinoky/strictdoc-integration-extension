"""WP3 tests: merge-preserving regeneration, ReqIF return import,
and the ReqIF post-processing pipeline.

Drives the shipped tools (strictdoc-integration-extension/tools/*.py) plus the pinned
StrictDoc 0.32.2 (spike/.venv) on the clean fixture through a fully
synthetic ALM round trip:

  generate -> export ReqIF -> simulate an ALM return (assign ALM
  IDs, set statuses) -> return-import -> regenerate -> edit content
  on the AI-DLC side -> regenerate (ALM fields must survive
  byte-for-byte) -> second return with one status changed ->
  regenerate (only that status moves) -> re-export (ALM fields ride
  back out).

Plus the negative tests (unknown SpecObject reported and not
merged; missing SpecObject reported; an AI-DLC-side attempt to write
an ALM-owned field flagged and not applied) and the post-processor
tests (ID stabilisation across exports, EXCHANGE-CONVERSATION
minted once and stable, idempotency, StrictDoc import identity,
opt-in enforcement). The review-fix-2 tests add: return-import
atomicity (a mixed unknown+changed return is rejected whole, state
byte-identical; missing+changed still applies) and ReqIF XSD
validation of the post-processed file (TOOL-EXTENSIONS placed
after CORE-CONTENT; schema-error delta vs the raw export is zero).

The ALM is simulated by rewriting the exported .reqif the way an
ALM would (new attribute definitions "ALM ID" / "ALM STATUS" /
"ALM REVIEWER" and values on every object, object IDENTIFIERs --
our MIDs -- kept stable). No real ALM is involved.

Run: python3 -m unittest discover -s tests -v   (from the plugin root)
"""

import json
import os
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


def run(tool, *args):
    return subprocess.run(
        [sys.executable, str(TOOLS / tool), *map(str, args)],
        capture_output=True, text=True)


def local(tag):
    return tag.rsplit("}", 1)[-1]


def q(name):
    return f"{{{REQIF_NS}}}{name}"


def alm_block(sdoc_text, uid):
    """The SDoc block for one UID, as a dict of its ALM_ lines."""
    for block in sdoc_text.split("\n\n"):
        if f"\nUID: {uid}\n" in f"\n{block}\n" or block.startswith(f"UID: {uid}"):
            out = {}
            for line in block.splitlines():
                if line.startswith(("ALM_ID:", "ALM_STATUS:", "ALM_ATTRIBUTES:")):
                    key, _, value = line.partition(": ")
                    out[key] = value
            return out
    raise AssertionError(f"no SDoc block for {uid}")


def build_alm_return(export_reqif, out_path, status_overrides=None,
                     add_unknown=False, drop_mids=()):
    """Rewrite an exported .reqif as a returning ALM would.

    Adds ALM attribute definitions to every SpecObjectType and values
    to every SpecObject: ALM ID (ALM-nnnn in document order),
    ALM STATUS ("Accepted" unless overridden per MID),
    ALM REVIEWER ("j.doe"). Object IDENTIFIERs are untouched.
    """
    status_overrides = status_overrides or {}
    tree = ET.parse(export_reqif)
    root = tree.getroot()
    alm_defs = [("ALM_ID", "ALM ID"), ("ALM_STATUS", "ALM STATUS"),
                ("ALM_REVIEWER", "ALM REVIEWER")]
    type_defs = {}
    for el in root.iter():
        if local(el.tag) != "SPEC-OBJECT-TYPE":
            continue
        tid = el.get("IDENTIFIER")
        attrs = next((c for c in el if local(c.tag) == "SPEC-ATTRIBUTES"), None)
        if attrs is None:
            attrs = ET.SubElement(el, q("SPEC-ATTRIBUTES"))
        type_defs[tid] = {}
        for suffix, long_name in alm_defs:
            d = ET.SubElement(attrs, q("ATTRIBUTE-DEFINITION-STRING"))
            d.set("IDENTIFIER", f"{tid}_{suffix}")
            d.set("LONG-NAME", long_name)
            d.set("LAST-CHANGE", "2026-11-21T00:00:00Z")
            t = ET.SubElement(d, q("TYPE"))
            r = ET.SubElement(t, q("DATATYPE-DEFINITION-STRING-REF"))
            r.text = "SDOC_DATATYPE_SINGLE_LINE_STRING"
            type_defs[tid][long_name] = f"{tid}_{suffix}"
    n = 0
    for el in root.iter():
        if local(el.tag) != "SPEC-OBJECT":
            continue
        if el.get("IDENTIFIER") in drop_mids:
            continue  # removed below, once iteration is safe
        n += 1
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
            "ALM ID": f"ALM-{n:04d}",
            "ALM STATUS": status_overrides.get(el.get("IDENTIFIER"), "Accepted"),
            "ALM REVIEWER": "j.doe",
        }
        for long_name, value in vals.items():
            av = ET.SubElement(values, q("ATTRIBUTE-VALUE-STRING"))
            av.set("THE-VALUE", value)
            dfn = ET.SubElement(av, q("DEFINITION"))
            ref = ET.SubElement(dfn, q("ATTRIBUTE-DEFINITION-STRING-REF"))
            ref.text = type_defs[tref][long_name]
    if drop_mids:
        for el in root.iter():
            if local(el.tag) == "SPEC-OBJECTS":
                for ch in list(el):
                    if ch.get("IDENTIFIER") in drop_mids:
                        el.remove(ch)
    if add_unknown:
        container = next(el for el in root.iter()
                         if local(el.tag) == "SPEC-OBJECTS")
        req_type = next(el.get("IDENTIFIER") for el in root.iter()
                        if local(el.tag) == "SPEC-OBJECT-TYPE"
                        and el.get("LONG-NAME") == "REQUIREMENT")
        unk = ET.SubElement(container, q("SPEC-OBJECT"))
        unk.set("IDENTIFIER", "ffffffffffffffffffffffffffffffff")
        unk.set("LAST-CHANGE", "2026-11-21T00:00:00Z")
        values = ET.SubElement(unk, q("VALUES"))
        av = ET.SubElement(values, q("ATTRIBUTE-VALUE-STRING"))
        av.set("THE-VALUE", "ALM-9999")
        dfn = ET.SubElement(av, q("DEFINITION"))
        ref = ET.SubElement(dfn, q("ATTRIBUTE-DEFINITION-STRING-REF"))
        ref.text = type_defs[req_type]["ALM ID"]
        typ = ET.SubElement(unk, q("TYPE"))
        tr = ET.SubElement(typ, q("SPEC-OBJECT-TYPE-REF"))
        tr.text = req_type
    tree.write(out_path, encoding="UTF-8", xml_declaration=True)
    return out_path


@unittest.skipUnless(STRICTDOC.exists(), "pinned StrictDoc (spike/.venv) not present")
class RoundTripBase(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="strictdoc-wp3-"))
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.elements = self.tmp / "elements.json"
        shutil.copy(FIX / "clean" / "elements.json", self.elements)
        self.state = self.tmp / "state.json"
        self.out = self.tmp / "sdoc"

    def generate(self, elements=None):
        r = run("strictdoc_generate.py",
                "--elements", elements or self.elements,
                "--grammar", TOOLS / "aidlc_grammar.sgra",
                "--out", self.out, "--state", self.state)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        return r

    def export(self, name):
        outdir = self.tmp / name
        r = subprocess.run(
            [str(STRICTDOC), "export", str(self.out),
             "--formats", "reqif-sdoc", "--reqif-enable-mid",
             "--output-dir", str(outdir)],
            capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        return outdir / "reqif" / "output.reqif"

    def state_json(self):
        return json.loads(self.state.read_text())

    def mid(self, uid):
        return self.state_json()["mids"][f"node|{uid}"]

    def sdoc_text(self, name="requirements.sdoc"):
        return (self.out / name).read_text()


class TestSyntheticRoundTrip(RoundTripBase):
    def test_full_round_trip(self):
        self.generate()
        export1 = self.export("exp1")
        ret1 = build_alm_return(export1, self.tmp / "return1.reqif")
        r = run("strictdoc_return_import.py", "--state", self.state, ret1)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("UNKNOWN SpecObjects: none", r.stdout)
        self.assertIn("MISSING recorded MIDs: none", r.stdout)

        corr = self.state_json()["correspondence"]
        node_entries = {e["uid"]: e for e in corr.values() if e["scope"] == "node"}
        self.assertEqual(set(node_entries), {"FR-001", "DE-001", "VT-001"})
        for uid, entry in node_entries.items():
            self.assertEqual(entry["local_id"], uid)
            self.assertTrue(entry["alm_id"].startswith("ALM-"))
            self.assertEqual(entry["alm_attributes"]["ALM STATUS"], "Accepted")
            self.assertEqual(entry["alm_attributes"]["ALM REVIEWER"], "j.doe")
        fr_alm_id = node_entries["FR-001"]["alm_id"]

        # Regenerate: ALM fields land in the SDoc as dedicated fields.
        self.generate()
        block = alm_block(self.sdoc_text(), "FR-001")
        self.assertEqual(block["ALM_ID"], fr_alm_id)
        self.assertEqual(block["ALM_STATUS"], "Accepted")
        self.assertEqual(json.loads(block["ALM_ATTRIBUTES"]),
                         {"ALM REVIEWER": "j.doe"})

        # AI-DLC-side content edit: content moves, ALM lines do not,
        # and regeneration leaves the correspondence section untouched.
        corr_before = json.dumps(self.state_json()["correspondence"],
                                 sort_keys=True)
        data = json.loads(self.elements.read_text())
        for el in data["elements"]:
            if el["uid"] == "FR-001":
                el["statement"] = ("The logger shall record exactly one "
                                   "sample, with its timestamp, when the "
                                   "interval elapses.")
        edited = self.tmp / "elements-edited.json"
        edited.write_text(json.dumps(data, indent=2))
        self.generate(elements=edited)
        text = self.sdoc_text()
        self.assertIn("record exactly one sample", text)
        self.assertEqual(alm_block(text, "FR-001"), block)
        self.assertEqual(json.dumps(self.state_json()["correspondence"],
                                    sort_keys=True), corr_before)

        # Second return: the ALM changes FR-001's status only.
        ret2 = build_alm_return(
            export1, self.tmp / "return2.reqif",
            status_overrides={self.mid("FR-001"): "Changes Requested"})
        r = run("strictdoc_return_import.py", "--state", self.state, ret2)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("correspondence records updated: 1", r.stdout)
        self.generate(elements=edited)
        block2 = alm_block(self.sdoc_text(), "FR-001")
        self.assertEqual(block2["ALM_STATUS"], "Changes Requested")
        self.assertEqual(block2["ALM_ID"], fr_alm_id)  # ALM ID preserved
        self.assertEqual(block2["ALM_ATTRIBUTES"], block["ALM_ATTRIBUTES"])

        # Re-export: the ALM fields ride back out under the SDoc field
        # names, with the recorded values.
        export2 = self.export("exp2")
        root = ET.parse(export2).getroot()
        defs = {el.get("IDENTIFIER"): el.get("LONG-NAME") for el in root.iter()
                if local(el.tag).startswith("ATTRIBUTE-DEFINITION-")
                and not local(el.tag).endswith("-REF")}
        fr_values = {}
        for el in root.iter():
            if local(el.tag) == "SPEC-OBJECT" \
                    and el.get("IDENTIFIER") == self.mid("FR-001"):
                for v in el.iter():
                    if local(v.tag) == "ATTRIBUTE-VALUE-STRING":
                        ref = next((s.text.strip() for s in v.iter()
                                    if local(s.tag).endswith("-REF")), None)
                        if defs.get(ref, "").startswith("ALM"):
                            fr_values[defs[ref]] = v.get("THE-VALUE")
        self.assertEqual(fr_values["ALM_ID"], fr_alm_id)
        self.assertEqual(fr_values["ALM_STATUS"], "Changes Requested")
        self.assertEqual(json.loads(fr_values["ALM_ATTRIBUTES"]),
                         {"ALM REVIEWER": "j.doe"})


class TestReturnImportNegatives(RoundTripBase):
    def establish(self):
        self.generate()
        export1 = self.export("exp1")
        ret1 = build_alm_return(export1, self.tmp / "return1.reqif")
        r = run("strictdoc_return_import.py", "--state", self.state, ret1)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        return export1

    def test_unknown_specobject_reported_not_merged(self):
        export1 = self.establish()
        ret = build_alm_return(export1, self.tmp / "return-unknown.reqif",
                               add_unknown=True)
        state_before = self.state.read_bytes()
        r = run("strictdoc_return_import.py", "--state", self.state, ret)
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertIn("UNKNOWN SpecObjects (reported, NOT merged)", r.stdout)
        self.assertIn("ffffffffffffffffffffffffffffffff", r.stdout)
        self.assertNotIn("ffffffffffffffffffffffffffffffff",
                         self.state_json().get("correspondence", {}))
        self.assertEqual(self.state.read_bytes(), state_before)

    def test_mixed_unknown_and_changed_status_rejected_atomically(self):
        """WP3 review (High): a return mixing an unknown SpecObject
        with a changed known object must be rejected as a whole --
        exit 1 and the state file byte-identical, the pending known
        update NOT persisted. (The shipped unknown test used
        unchanged known values, so it could not see the partial
        write.) build_alm_return appends the unknown object at the
        end of SPEC-OBJECTS, after every changed known object."""
        export1 = self.establish()
        ret = build_alm_return(
            export1, self.tmp / "return-mixed.reqif",
            status_overrides={self.mid("FR-001"): "Mixed changed value"},
            add_unknown=True)
        state_before = self.state.read_bytes()
        r = run("strictdoc_return_import.py", "--state", self.state, ret)
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertIn("return REJECTED", r.stdout)
        self.assertIn("state file unchanged", r.stdout)
        self.assertEqual(self.state.read_bytes(), state_before)
        entry = self.state_json()["correspondence"][self.mid("FR-001")]
        self.assertEqual(entry["alm_attributes"]["ALM STATUS"], "Accepted")

    def test_mixed_unknown_after_several_changed_knowns_rejected(self):
        """Order-independence: several known objects carry pending
        changes before the unknown one appears; none may land."""
        export1 = self.establish()
        overrides = {self.mid(uid): f"Changed {uid}"
                     for uid in ("FR-001", "DE-001", "VT-001")}
        ret = build_alm_return(export1, self.tmp / "return-mixed3.reqif",
                               status_overrides=overrides, add_unknown=True)
        state_before = self.state.read_bytes()
        r = run("strictdoc_return_import.py", "--state", self.state, ret)
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertEqual(self.state.read_bytes(), state_before)
        corr = self.state_json()["correspondence"]
        for uid in ("FR-001", "DE-001", "VT-001"):
            self.assertEqual(
                corr[self.mid(uid)]["alm_attributes"]["ALM STATUS"],
                "Accepted")

    def test_missing_plus_changed_known_still_applies(self):
        """Missing recorded MIDs are reported, NOT a rejection --
        even when the same return also carries a real update."""
        export1 = self.establish()
        ret = build_alm_return(
            export1, self.tmp / "return-missing-changed.reqif",
            status_overrides={self.mid("FR-001"): "Changes Requested"},
            drop_mids={self.mid("DE-001")})
        r = run("strictdoc_return_import.py", "--state", self.state, ret)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("MISSING recorded MIDs", r.stdout)
        self.assertIn("node|DE-001", r.stdout)
        self.assertIn("state file updated", r.stdout)
        corr = self.state_json()["correspondence"]
        self.assertEqual(corr[self.mid("FR-001")]["alm_attributes"]
                         ["ALM STATUS"], "Changes Requested")
        entry = corr[self.mid("DE-001")]  # missing object's record intact
        self.assertEqual(entry["uid"], "DE-001")
        self.assertTrue(entry["alm_id"].startswith("ALM-"))

    def test_missing_specobject_reported(self):
        export1 = self.establish()
        ret = build_alm_return(export1, self.tmp / "return-missing.reqif",
                               drop_mids={self.mid("DE-001")})
        r = run("strictdoc_return_import.py", "--state", self.state, ret)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("MISSING recorded MIDs", r.stdout)
        self.assertIn("node|DE-001", r.stdout)
        # The recorded entry for the missing object is left intact.
        entry = self.state_json()["correspondence"][self.mid("DE-001")]
        self.assertEqual(entry["uid"], "DE-001")
        self.assertTrue(entry["alm_id"].startswith("ALM-"))


class TestAlmFieldConflict(RoundTripBase):
    def test_conflict_flagged_not_applied(self):
        self.generate()
        export1 = self.export("exp1")
        ret1 = build_alm_return(export1, self.tmp / "return1.reqif")
        r = run("strictdoc_return_import.py", "--state", self.state, ret1)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.generate()

        data = json.loads(self.elements.read_text())
        for el in data["elements"]:
            if el["uid"] == "FR-001":
                el["alm_status"] = "Hacked by spreadsheet"
                el["alm_id"] = "FORGED-1"
            if el["uid"] == "DE-001":
                el["alm_status"] = "Accepted"  # equals the record: no flag
        edited = self.tmp / "elements-conflict.json"
        edited.write_text(json.dumps(data, indent=2))
        r = self.generate(elements=edited)
        self.assertIn("ALM FIELD CONFLICT (flagged, not applied): FR-001 alm_status",
                      r.stdout)
        self.assertIn("ALM FIELD CONFLICT (flagged, not applied): FR-001 alm_id",
                      r.stdout)
        flag_lines = [ln for ln in r.stdout.splitlines()
                      if "ALM FIELD CONFLICT" in ln]
        self.assertEqual(len(flag_lines), 2)  # FR-001 only; DE-001 matched
        self.assertTrue(all("FR-001" in ln for ln in flag_lines))
        block = alm_block(self.sdoc_text(), "FR-001")
        self.assertEqual(block["ALM_STATUS"], "Accepted")
        self.assertNotEqual(block["ALM_ID"], "FORGED-1")


def reqif_inventory(path):
    root = ET.parse(path).getroot()
    inv = {"rel": set(), "type": set(), "attrdef": set(), "obj": set()}
    for el in root.iter():
        n = local(el.tag)
        if n == "SPEC-RELATION":
            inv["rel"].add(el.get("IDENTIFIER"))
        elif n == "SPEC-OBJECT-TYPE":
            inv["type"].add(el.get("IDENTIFIER"))
        elif n.startswith("ATTRIBUTE-DEFINITION-") and not n.endswith("-REF"):
            inv["attrdef"].add(el.get("IDENTIFIER"))
        elif n == "SPEC-OBJECT":
            inv["obj"].add(el.get("IDENTIFIER"))
    return inv


PROSTEP_URI = "http://www.prostep.org/reqif"


def conversation_ids(path):
    """Conversation IDs in a .reqif, matched by expanded (namespace
    URI) name — prefix spelling is irrelevant."""
    root = ET.parse(path).getroot()
    ids = []
    for el in root.iter():
        if el.tag == f"{{{PROSTEP_URI}}}EXCHANGE-CONVERSATION":
            ident = el.find(f"{{{PROSTEP_URI}}}IDENTIFIER")
            ids.append(ident.text if ident is not None else None)
    return ids


class TestReqifPostprocess(RoundTripBase):
    def process(self, src, out, *flags):
        return run("strictdoc_reqif_postprocess.py",
                   "--state", self.state, "--out", out, *flags, src)

    def test_stabilisation_and_conversation(self):
        self.generate()
        exp_a = self.export("expA")
        exp_b = self.export("expB")
        raw_a, raw_b = reqif_inventory(exp_a), reqif_inventory(exp_b)
        # Premise (the known StrictDoc instability): disjoint before.
        self.assertEqual(raw_a["rel"] & raw_b["rel"], set())
        self.assertEqual(raw_a["type"] & raw_b["type"], set())
        self.assertEqual(raw_a["obj"], raw_b["obj"])  # MIDs stable

        proc_a, proc_b = self.tmp / "procA.reqif", self.tmp / "procB.reqif"
        r = self.process(exp_a, proc_a, "--stabilise-ids", "--conversation")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("minted conversation ID", r.stdout)
        r = self.process(exp_b, proc_b, "--stabilise-ids", "--conversation")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)

        inv_a, inv_b = reqif_inventory(proc_a), reqif_inventory(proc_b)
        for cls in ("rel", "type", "attrdef", "obj"):
            self.assertEqual(inv_a[cls], inv_b[cls], cls)
            self.assertTrue(inv_a[cls], cls)

        conv_id = self.state_json()["conversation"]["id"]
        for path in (proc_a, proc_b):
            text = path.read_text()
            self.assertEqual(text.count("<reqif-common:EXCHANGE-CONVERSATION>"), 1)
            self.assertIn(
                f"<reqif-common:IDENTIFIER>{conv_id}</reqif-common:IDENTIFIER>",
                text)

        # Minted once: a third export reuses the same conversation ID.
        exp_c = self.export("expC")
        proc_c = self.tmp / "procC.reqif"
        r = self.process(exp_c, proc_c, "--conversation")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(self.state_json()["conversation"]["id"], conv_id)
        self.assertIn(
            f"<reqif-common:IDENTIFIER>{conv_id}</reqif-common:IDENTIFIER>",
            proc_c.read_text())

        # Idempotent: processing the processed file changes nothing.
        proc_a2 = self.tmp / "procA2.reqif"
        r = self.process(proc_a, proc_a2, "--stabilise-ids", "--conversation")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(proc_a.read_bytes(), proc_a2.read_bytes())

    def test_conversation_block_placed_after_core_content(self):
        """WP3 review (High): the ReqIF schema fixes the root child
        order as THE-HEADER, CORE-CONTENT, TOOL-EXTENSIONS?. A fresh
        injection must place the block after CORE-CONTENT."""
        self.generate()
        exp_a = self.export("expA")
        proc = self.tmp / "proc.reqif"
        r = self.process(exp_a, proc, "--conversation")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        root = ET.parse(proc).getroot()
        order = [local(el.tag) for el in root]
        self.assertLess(order.index("THE-HEADER"), order.index("CORE-CONTENT"))
        self.assertLess(order.index("CORE-CONTENT"),
                        order.index("TOOL-EXTENSIONS"))
        conv_id = self.state_json()["conversation"]["id"]
        self.assertEqual(conversation_ids(proc), [conv_id])

    def test_conversation_schema_delta_zero(self):
        """Validate raw vs processed against the ReqIF XSD bundled
        with the reqif package in the spike venv (StrictDoc's own
        conversion tolerates a misplaced TOOL-EXTENSIONS, so it
        cannot be the oracle). Since the MID scheme change
        (2026-11-22, docs/design/mid-scheme-change.md) the raw
        export is schema-clean: MIDs are 'M' + hex, always valid
        ReqIF IDENTIFIERs. The bar is now zero errors on BOTH files
        (before the change both carried 10 digit-leading-MID pattern
        errors), and no 'Unexpected child' error in the processed
        file."""
        self.generate()
        exp_a = self.export("expA")
        proc = self.tmp / "proc.reqif"
        r = self.process(exp_a, proc, "--stabilise-ids", "--conversation")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        venv = STRICTDOC.resolve().parent.parent
        venv_python = venv / "bin" / "python"
        xsd = next(venv.rglob("reqif_schema/reqif.xsd"), None)
        self.assertIsNotNone(xsd)
        script = (
            "import sys, xmlschema\n"
            "schema = xmlschema.XMLSchema(sys.argv[1])\n"
            "for path in sys.argv[2:]:\n"
            "    errs = [str(e) for e in schema.iter_errors(path)]\n"
            "    print(f'COUNT {len(errs)}')\n"
            "    for e in errs:\n"
            "        print('ERR', 'UNEXPECTED' if 'Unexpected child' in e\n"
            "              else 'OTHER')\n"
        )
        r = subprocess.run([str(venv_python), "-c", script, str(xsd),
                            str(exp_a), str(proc)],
                           capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        counts, unexpected = [], 0
        for line in r.stdout.splitlines():
            if line.startswith("COUNT "):
                counts.append(int(line.split()[1]))
            elif line == "ERR UNEXPECTED":
                unexpected += 1
        self.assertEqual(len(counts), 2, r.stdout)
        raw_count, proc_count = counts
        self.assertEqual(raw_count, 0)   # MID scheme v2: no pattern errors
        self.assertEqual(proc_count, 0)  # post-processing adds none
        self.assertEqual(unexpected, 0)

    def test_conversation_prefix_agnostic(self):
        """WP3 review (Medium): a file binding the reqif-common URI
        to a different prefix carries the SAME conversation element.
        Adoption must reuse its ID (not mint a new one and duplicate
        the element), and alignment must rewrite the value under the
        file's own spelling, keeping exactly one element."""
        self.generate()
        exp_a = self.export("expA")
        proc = self.tmp / "proc.reqif"
        r = self.process(exp_a, proc, "--conversation")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        conv_id = self.state_json()["conversation"]["id"]
        self.assertEqual(conversation_ids(proc), [conv_id])

        renamed = (proc.read_text()
                   .replace("xmlns:reqif-common=", "xmlns:exchange=")
                   .replace("<reqif-common:", "<exchange:")
                   .replace("</reqif-common:", "</exchange:"))
        self.assertNotIn("reqif-common", renamed)
        variant = self.tmp / "variant.reqif"
        variant.write_text(renamed)
        self.assertEqual(conversation_ids(variant), [conv_id])

        fresh = self.tmp / "state-fresh.json"
        fresh.write_text("{}\n")
        out = self.tmp / "variant-adopted.reqif"
        r = run("strictdoc_reqif_postprocess.py", "--state", fresh,
                "--out", out, "--conversation", variant)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("adopted conversation ID from file", r.stdout)
        self.assertEqual(conversation_ids(out), [conv_id])
        self.assertEqual(json.loads(fresh.read_text())["conversation"]["id"],
                         conv_id)

        other = self.tmp / "state-other.json"
        other.write_text(json.dumps(
            {"conversation": {"id": "_00000000-0000-4000-8000-000000000000"}}))
        out2 = self.tmp / "variant-aligned.reqif"
        r = run("strictdoc_reqif_postprocess.py", "--state", other,
                "--out", out2, "--conversation", variant)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("aligned to state", r.stdout)
        self.assertEqual(conversation_ids(out2),
                         ["_00000000-0000-4000-8000-000000000000"])
        self.assertIn("<exchange:IDENTIFIER>_00000000-", out2.read_text())

    def test_processed_file_imports_identically(self):
        self.generate()
        exp_a = self.export("expA")
        proc_a = self.tmp / "procA.reqif"
        r = self.process(exp_a, proc_a, "--stabilise-ids", "--conversation")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        trees = {}
        for label, src in (("raw", exp_a), ("proc", proc_a)):
            outdir = self.tmp / f"imp-{label}"
            r = subprocess.run(
                [str(STRICTDOC), "convert", str(src), str(outdir),
                 "--reqif-enable-mid"],
                capture_output=True, text=True)
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
            trees[label] = {p.relative_to(outdir).as_posix(): p.read_bytes()
                            for p in sorted(outdir.rglob("*")) if p.is_file()}
        self.assertEqual(trees["raw"], trees["proc"])

    def test_opt_in_required(self):
        self.generate()
        exp_a = self.export("expA")
        out = self.tmp / "should-not-exist.reqif"
        r = run("strictdoc_reqif_postprocess.py", "--out", out, exp_a)
        self.assertEqual(r.returncode, 2, r.stdout + r.stderr)
        self.assertFalse(out.exists())


if __name__ == "__main__":
    unittest.main()
