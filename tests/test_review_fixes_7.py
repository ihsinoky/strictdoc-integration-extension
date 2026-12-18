"""Fix package 7 tests: the findings of the final whole-set
cross-review (docs/reviews/final-cross-review-copilot.md, F1-F6;
F7 is a PO decision, out of scope). Design record:
docs/design/review-fixes-7.md.

Pinned here:
- F1: verify_all on Construction data without --stage-units is an
  integrity failure (the declaration is mandatory), a declaration
  whose found list disagrees with the (stage, unit) pairs derived
  mechanically from the segments directory is an integrity
  failure, and scope differences are computed from the DERIVED
  set -- a found=expected lie no longer silences an absence.
  As amended by fix package 8, the omission failure also NAMES
  the absences: the expectation is derived from the run's own
  inputs (evidenced stages x evidenced Units) and its holes are
  recorded as scope differences in the same ABSENT form, with
  the underivable class (a stage absent for every Unit) stated
  in the diagnostic. As amended by fix package 9, the
  underivable fallback states which axis actually lacks
  evidence (Units derivable from the element data but no
  Unit-carrying segments is a different case from no Units
  anywhere, and the diagnostic names the Units it found);
- F2: the generator writes its ALM FIELD CONFLICT flags as a
  check JSON (--alm-check) and the return import writes its
  UNKNOWN/CONFLICT/MISSING findings as one (--check-out);
  verify_all folds both into the generation check as unfulfilled
  entries, and the shipped generation sensor names them;
- F3: the MID guard's recovery advice directs restoring the state
  from version control (never deletion); bootstrap minting of
  splits requires an explicit --bootstrap flag, and with it the
  minted splits are recorded in the state as unapproved-bootstrap
  and named by verify_all as UNAPPROVED_BOOTSTRAP unfulfilled;
- F4: two id-less notes from one artifact in one section get
  distinct TEXT MIDs (occurrence ordinal in the key from the
  second note on; the first note's key -- and every established
  TEXT MID -- is unchanged), and regeneration is byte-identical;
- F5: verify_sdoc with --state cross-checks SDoc MIDs against the
  state record: a SDoc-only MID edit followed by a ReqIF
  re-export from the tampered tree now fails verify_all;
- F6: test_construction_units honours STRICTDOC_BIN and skips
  (instead of erroring) when the pinned StrictDoc is absent.

Run: python3 -m unittest discover -s tests -v   (from the plugin root)
"""

import copy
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
BUN = shutil.which("bun")
REQIF_NS = "http://www.omg.org/spec/ReqIF/20110401/reqif.xsd"
ET.register_namespace("", REQIF_NS)

NODE_TAGS = ("[REQUIREMENT]", "[DESIGN_ELEMENT]", "[VERIFICATION]", "[TEXT]")


def run(tool, *args):
    return subprocess.run(
        [sys.executable, str(TOOLS / tool), *map(str, args)],
        capture_output=True, text=True)


def run_strictdoc(*args):
    return subprocess.run([str(STRICTDOC), *map(str, args)],
                          capture_output=True, text=True)


def generate(elements, out, state, *extra):
    return run("strictdoc_generate.py",
               "--elements", elements,
               "--grammar", TOOLS / "aidlc_grammar.sgra",
               "--out", out, "--state", state, *extra)


def export_reqif(sdoc, dest):
    r = run_strictdoc("export", sdoc, "--formats", "reqif-sdoc",
                      "--reqif-enable-mid", "--output-dir", dest)
    assert r.returncode == 0, r.stdout + r.stderr
    return dest / "reqif" / "output.reqif"


def local(tag):
    return tag.rsplit("}", 1)[-1]


class TmpBase(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="strictdoc-fix7-"))
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)


@unittest.skipUnless(STRICTDOC.exists(),
                     "pinned StrictDoc (spike/.venv) not present")
class ConstructionBase(TmpBase):
    """The construction fixture, generated and exported once."""

    def setUp(self):
        super().setUp()
        self.fix = FIX / "construction"
        self.state = self.tmp / "state.json"
        self.sdoc = self.tmp / "sdoc"
        r = generate(self.fix / "elements.json", self.sdoc, self.state)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.reqifs = [export_reqif(self.sdoc, self.tmp / n)
                       for n in ("r1", "r2")]

    def verify_all(self, gen_check, stage_units=None, segments=None):
        argv = ["--generated", self.sdoc, "--state", self.state,
                "--elements", self.fix / "elements.json",
                "--segments", segments or self.fix / "traceability",
                "--proposals", self.fix / "proposals.json",
                "--expectation", self.fix / "expectation.json",
                "--reqif", self.reqifs[0], "--reqif", self.reqifs[1],
                "--out-generation", gen_check,
                "--out-refinement", self.tmp / "ref-check.json"]
        if stage_units is not None:
            argv += ["--stage-units", stage_units]
        return run("strictdoc_verify_all.py", *argv)


class TestStageUnitsIntegrity(ConstructionBase):
    """F1: the absence report must not depend on an agent's
    truthful manifest."""

    def test_missing_manifest_is_an_integrity_failure(self):
        gen_check = self.tmp / "g.json"
        r = self.verify_all(gen_check)
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        check = json.loads(gen_check.read_text())
        self.assertFalse(check["pass"])
        self.assertTrue(
            any("stage-units" in f and "mandatory" in f
                for f in check["integrity_failures"]),
            check["integrity_failures"])
        # Fix package 8: the omission failure NAMES the absence,
        # derived from the run's own inputs (evidenced stages x
        # evidenced Units), in the same ABSENT form the
        # declaration path produces -- not a generic error alone.
        self.assertEqual(
            check["scope_differences"],
            [{"stage": "infrastructure-design", "unit": "u2-exporter",
              "kind": "ABSENT_STAGE"}])
        self.assertTrue(
            any(u["kind"] == "ABSENT"
                and u["segment"] == "infrastructure-design"
                for u in check["unfulfilled"]),
            check["unfulfilled"])
        failure = next(f for f in check["integrity_failures"]
                       if "stage-units" in f)
        self.assertIn("(infrastructure-design, u2-exporter)", failure)
        # The underivable class is stated, not silently skipped.
        self.assertIn("absent for every Unit", failure)
        stage_units = check["subtools"]["stage_units"]
        self.assertEqual(stage_units["expected_source"], "derived")
        self.assertEqual(stage_units["expected"], 10)
        self.assertEqual(stage_units["absent"], 1)

    def test_missing_manifest_complete_grid_names_no_absence(self):
        # With the missing segment present, the derived grid has
        # no holes: omission still fails (the declaration is
        # mandatory), but the diagnostic states that no absent
        # pair exists among the evidenced stages and Units, and
        # names the underivable class instead of inventing one.
        segments = self.tmp / "segments"
        shutil.copytree(self.fix / "traceability", segments)
        seg = json.loads(
            (segments / "seg-infrastructure-design-u1.json").read_text())
        seg["unit"] = "u2-exporter"
        (segments / "seg-infrastructure-design-u2.json").write_text(
            json.dumps(seg, indent=2))
        gen_check = self.tmp / "g.json"
        r = self.verify_all(gen_check, segments=segments)
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        check = json.loads(gen_check.read_text())
        self.assertEqual(check["scope_differences"], [])
        failure = next(f for f in check["integrity_failures"]
                       if "stage-units" in f)
        self.assertIn("no absent pair exists among the evidenced", failure)
        self.assertIn("absent for every Unit", failure)
        self.assertEqual(check["subtools"]["stage_units"]["absent"], 0)

    def test_missing_manifest_no_unit_segments_names_the_missing_axis(self):
        # Fix package 9 (Codex probe 2a on fix package 8): with
        # every Unit-bearing segment removed, the element data
        # still lists both Units -- Units ARE derivable; what is
        # missing is segment evidence for stages. The fallback
        # diagnostic must say exactly that (naming the Units it
        # found), must not claim "no derivable Units", and must
        # still fabricate no absences.
        segments = self.tmp / "segments"
        shutil.copytree(self.fix / "traceability", segments)
        for seg_path in segments.glob("*.json"):
            seg = json.loads(seg_path.read_text())
            if isinstance(seg, dict) and "unit" in seg:
                seg_path.unlink()
        gen_check = self.tmp / "g.json"
        r = self.verify_all(gen_check, segments=segments)
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        check = json.loads(gen_check.read_text())
        self.assertFalse(check["pass"])
        self.assertEqual(check["scope_differences"], [])
        failure = next(f for f in check["integrity_failures"]
                       if "stage-units" in f)
        self.assertIn("Units are derivable from the element data "
                      "(u1-sampler, u2-exporter)", failure)
        self.assertIn("no unit-carrying segments", failure)
        self.assertNotIn("no derivable Units", failure)
        stage_units = check["subtools"]["stage_units"]
        self.assertEqual(stage_units["expected_source"], "underivable")
        self.assertEqual(stage_units["derivation_blocker"],
                         "no unit-carrying segments")
        self.assertEqual(stage_units["derived_units"],
                         ["u1-sampler", "u2-exporter"])

    def test_lying_manifest_is_cross_checked(self):
        manifest = json.loads((self.fix / "stage-units.json").read_text())
        manifest["found"] = manifest["expected"]  # the lie
        lie = self.tmp / "stage-units-lie.json"
        lie.write_text(json.dumps(manifest, indent=2))
        gen_check = self.tmp / "g.json"
        r = self.verify_all(gen_check, lie)
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        check = json.loads(gen_check.read_text())
        self.assertTrue(
            any("does not match" in f for f in check["integrity_failures"]),
            check["integrity_failures"])
        # The absence is still reported, from the DERIVED set.
        self.assertEqual(
            check["scope_differences"],
            [{"stage": "infrastructure-design", "unit": "u2-exporter",
              "kind": "ABSENT_STAGE"}])

    def test_truthful_manifest_reports_absence_from_derived_set(self):
        gen_check = self.tmp / "g.json"
        r = self.verify_all(gen_check, self.fix / "stage-units.json")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        check = json.loads(gen_check.read_text())
        self.assertEqual(check["integrity_failures"], [])
        self.assertEqual(len(check["scope_differences"]), 1)
        self.assertEqual(check["subtools"]["stage_units"]["found_mechanical"], 9)
        self.assertEqual(check["subtools"]["stage_units"]["found_declared"], 9)


class CleanBase(TmpBase):
    def setUp(self):
        super().setUp()
        self.fix = FIX / "clean"
        self.elements = self.tmp / "elements.json"
        shutil.copy(self.fix / "elements.json", self.elements)
        self.state = self.tmp / "state.json"
        self.sdoc = self.tmp / "sdoc"
        r = generate(self.elements, self.sdoc, self.state)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)

    def verify_all(self, gen_check, *extra):
        return run("strictdoc_verify_all.py",
                   "--generated", self.sdoc, "--state", self.state,
                   "--elements", self.elements,
                   "--segments", self.fix / "traceability",
                   "--proposals", self.fix / "proposals.json",
                   "--expectation", self.fix / "expectation.json",
                   "--out-generation", gen_check,
                   "--out-refinement", self.tmp / "ref-check.json",
                   *extra)


class TestAlmCheckFolding(CleanBase):
    """F2: ALM findings live in check files and reach the sensor,
    not only on stdout."""

    def test_generation_conflict_check_file_and_fold(self):
        # Record an ALM assignment for FR-001 in the state, then
        # let the element data try to overwrite it.
        state = json.loads(self.state.read_text())
        mid = state["mids"]["node|FR-001"]
        state["correspondence"] = {mid: {
            "scope": "node", "key": "FR-001", "uid": "FR-001",
            "local_id": "FR-001", "alm_id": "ALM-1",
            "alm_attributes": {"ALM STATUS": "Approved"}}}
        self.state.write_text(json.dumps(state, indent=2, sort_keys=True) + "\n")
        data = json.loads(self.elements.read_text())
        for el in data["elements"]:
            if el["uid"] == "FR-001":
                el["alm_id"] = "HACKED-1"
        self.elements.write_text(json.dumps(data, indent=2))
        alm_check = self.tmp / "alm-generation-check.json"
        r = generate(self.elements, self.sdoc, self.state,
                     "--alm-check", alm_check)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("ALM FIELD CONFLICT", r.stdout)  # stdout kept
        report = json.loads(alm_check.read_text())
        self.assertEqual(report["source"], "generation")
        self.assertEqual(report["conflict_count"], 1)
        self.assertIn("FR-001", report["conflicts"][0])
        gen_check = self.tmp / "g.json"
        r = self.verify_all(gen_check, "--alm-check", alm_check)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        check = json.loads(gen_check.read_text())
        alm = [u for u in check["unfulfilled"] if u["kind"] == "ALM_CONFLICT"]
        self.assertEqual(len(alm), 1, check["unfulfilled"])
        self.assertIn("FR-001", alm[0]["detail"])
        self.assertFalse(check["pass"])

    @unittest.skipUnless(BUN, "bun not available for sensor invocation")
    def test_generation_sensor_names_alm_conflict(self):
        state = json.loads(self.state.read_text())
        mid = state["mids"]["node|FR-001"]
        state["correspondence"] = {mid: {
            "scope": "node", "key": "FR-001", "uid": "FR-001",
            "local_id": "FR-001", "alm_id": "ALM-1",
            "alm_attributes": {"ALM STATUS": "Approved"}}}
        self.state.write_text(json.dumps(state, indent=2, sort_keys=True) + "\n")
        data = json.loads(self.elements.read_text())
        for el in data["elements"]:
            if el["uid"] == "FR-001":
                el["alm_id"] = "HACKED-1"
        self.elements.write_text(json.dumps(data, indent=2))
        alm_check = self.tmp / "alm-generation-check.json"
        r = generate(self.elements, self.sdoc, self.state,
                     "--alm-check", alm_check)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        # The generation sensor only reads a file named
        # strictdoc-generation-check.json (anything else is a
        # pass-through for writes it does not own).
        gen_check = self.tmp / "strictdoc-generation-check.json"
        r = self.verify_all(gen_check, "--alm-check", alm_check)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        r = subprocess.run(
            [BUN, str(TOOLS / "aidlc-sensor-strictdoc-generation.ts"),
             "--stage", "strictdoc-integration-extension-sdoc-generation",
             "--output-path", gen_check],
            capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        sensor = json.loads(r.stdout)
        self.assertFalse(sensor["pass"])
        self.assertTrue(
            any("ALM_CONFLICT" in u for u in sensor["unfulfilled"]),
            sensor)

    @unittest.skipUnless(STRICTDOC.exists(),
                         "pinned StrictDoc (spike/.venv) not present")
    def test_return_import_check_out_and_fold(self):
        reqif = export_reqif(self.sdoc, self.tmp / "export")
        tree = ET.parse(reqif)
        root = tree.getroot()
        parents = {child: parent for parent in root.iter()
                   for child in parent}
        first_object = next(el for el in root.iter()
                            if local(el.tag) == "SPEC-OBJECT")
        objects_parent = parents[first_object]
        # Unknown object: a clone under a fabricated MID.
        clone = copy.deepcopy(first_object)
        clone.set("IDENTIFIER", "M" + "1" * 32)
        objects_parent.append(clone)
        unknown_file = self.tmp / "return-unknown.reqif"
        tree.write(unknown_file, xml_declaration=True, encoding="UTF-8")
        alm_check = self.tmp / "alm-return-check.json"
        state_before = self.state.read_bytes()
        r = run("strictdoc_return_import.py", "--state", self.state,
                "--check-out", alm_check, unknown_file)
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertEqual(self.state.read_bytes(), state_before)
        report = json.loads(alm_check.read_text())
        self.assertEqual(report["source"], "return-import")
        self.assertTrue(report["rejected"])
        self.assertEqual([u["identifier"] for u in report["unknown"]],
                         ["M" + "1" * 32])
        gen_check = self.tmp / "g.json"
        r = self.verify_all(gen_check, "--alm-check", alm_check)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        check = json.loads(gen_check.read_text())
        unknown = [u for u in check["unfulfilled"]
                   if u["kind"] == "ALM_UNKNOWN"]
        self.assertEqual(len(unknown), 1, check["unfulfilled"])
        self.assertIn("M" + "1" * 32, unknown[0]["detail"])

        # Missing object: drop one SpecObject from a fresh export.
        tree = ET.parse(reqif)
        root = tree.getroot()
        parents = {child: parent for parent in root.iter()
                   for child in parent}
        victim = next(el for el in root.iter()
                      if local(el.tag) == "SPEC-OBJECT")
        dropped_mid = victim.get("IDENTIFIER")
        parents[victim].remove(victim)
        missing_file = self.tmp / "return-missing.reqif"
        tree.write(missing_file, xml_declaration=True, encoding="UTF-8")
        alm_check2 = self.tmp / "alm-return-check2.json"
        r = run("strictdoc_return_import.py", "--state", self.state,
                "--check-out", alm_check2, missing_file)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        report = json.loads(alm_check2.read_text())
        self.assertEqual([m["mid"] for m in report["missing"]],
                         [dropped_mid])
        gen_check2 = self.tmp / "g2.json"
        r = self.verify_all(gen_check2, "--alm-check", alm_check2)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        check = json.loads(gen_check2.read_text())
        missing = [u for u in check["unfulfilled"]
                   if u["kind"] == "ALM_MISSING"]
        self.assertEqual(len(missing), 1, check["unfulfilled"])
        self.assertIn(dropped_mid, missing[0]["detail"])


class TestBootstrapRestriction(TmpBase):
    """F3: recovery advice and the bootstrap exemption."""

    def wp1_with_hand_split(self):
        data = json.loads((FIX / "wp1" / "elements.json").read_text())
        for el in data["elements"]:
            if el["uid"] == "FR-007":
                el["parts"] = [
                    {"uid": "FR-007.1", "title": "Part A",
                     "statement": "First half."},
                    {"uid": "FR-007.2", "title": "Part B",
                     "statement": "Second half."}]
        elements = self.tmp / "elements.json"
        elements.write_text(json.dumps(data, indent=2))
        return elements

    def test_guard_messages_direct_restore_not_delete(self):
        # Scheme-v1 state.
        clean = FIX / "clean" / "elements.json"
        state_path = self.tmp / "state.json"
        out = self.tmp / "sdoc"
        r = generate(clean, out, state_path)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        data = json.loads(state_path.read_text())
        v1 = {k: v[1:] for k, v in data["mids"].items()}
        data["mids"] = v1
        state_path.write_text(json.dumps(data, indent=2, sort_keys=True) + "\n")
        r = generate(clean, out, state_path)
        self.assertEqual(r.returncode, 1)
        out_text = r.stdout + r.stderr
        self.assertIn("Restore the state file from version control", out_text)
        self.assertNotIn("Delete the state file and regenerate", out_text)
        # Fabricated (derivation-mismatch) state.
        data = json.loads(state_path.read_text())
        data["mids"] = {k: "M" + "0" * 32 for k in data["mids"]}
        state_path.write_text(json.dumps(data, indent=2, sort_keys=True) + "\n")
        r = generate(clean, out, state_path)
        self.assertEqual(r.returncode, 1)
        out_text = r.stdout + r.stderr
        self.assertIn("restore the state file from version control", out_text)
        self.assertNotIn("delete the state file and regenerate", out_text)

    def test_bootstrap_minting_requires_the_flag(self):
        elements = self.wp1_with_hand_split()
        state = self.tmp / "state.json"
        out = self.tmp / "sdoc"
        r = generate(elements, out, state)
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertIn("--bootstrap", r.stdout + r.stderr)
        self.assertFalse(state.exists(), "a refused run writes no state")
        self.assertFalse(out.exists(), "a refused run writes no SDoc")

    def test_bootstrap_flag_records_and_verify_names(self):
        elements = self.wp1_with_hand_split()
        state = self.tmp / "state.json"
        out = self.tmp / "sdoc"
        r = generate(elements, out, state, "--bootstrap")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        recorded = json.loads(state.read_text())
        self.assertEqual(recorded["unapproved_bootstrap"],
                         ["FR-003", "FR-007"])
        gen_check = self.tmp / "g.json"
        r = run("strictdoc_verify_all.py",
                "--generated", out, "--state", state,
                "--elements", elements,
                "--segments", FIX / "wp1" / "traceability",
                "--proposals", FIX / "wp1" / "proposals-run1.json",
                "--expectation", FIX / "wp1" / "expectation.json",
                "--out-generation", gen_check,
                "--out-refinement", self.tmp / "ref-check.json")
        check = json.loads(gen_check.read_text())
        named = [u for u in check["unfulfilled"]
                 if u["kind"] == "UNAPPROVED_BOOTSTRAP"]
        self.assertEqual(
            sorted(u["detail"].split("split of ")[1].split(" was")[0]
                   for u in named),
            ["FR-003", "FR-007"])


class TestTextMidKeys(TmpBase):
    """F4: duplicate id-less notes get distinct TEXT MIDs."""

    def wp1_with_duplicate_note(self):
        data = json.loads((FIX / "wp1" / "elements.json").read_text())
        note = dict(data["id_less_artifacts"][0])
        second = dict(note)
        second["text"] = "A second, different note from the same file."
        data["id_less_artifacts"] = [note, second]
        elements = self.tmp / "elements.json"
        elements.write_text(json.dumps(data, indent=2))
        return elements

    def text_mids(self, sdoc):
        mids = []
        for path in sorted(sdoc.glob("*.sdoc")):
            lines = path.read_text().splitlines()
            for i, line in enumerate(lines):
                if line == "[TEXT]":
                    mids.append(lines[i + 1].removeprefix("MID: "))
        return mids

    def test_duplicate_notes_distinct_mids_byte_identical_regen(self):
        elements = self.wp1_with_duplicate_note()
        state = self.tmp / "state.json"
        out = self.tmp / "sdoc"
        r = generate(elements, out, state, "--bootstrap")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        mids = self.text_mids(out)
        self.assertEqual(len(mids), 2)
        self.assertEqual(len(set(mids)), 2, "TEXT MIDs must be distinct")
        recorded = json.loads(state.read_text())
        text_keys = sorted(k for k in recorded["mids"]
                           if k.startswith("text|"))
        self.assertEqual(len(text_keys), 2)
        self.assertTrue(any(k.endswith("|2") for k in text_keys),
                        text_keys)
        self.assertTrue(any(not k.endswith("|2") for k in text_keys),
                        text_keys)
        first = {p.name: p.read_bytes() for p in out.glob("*.sdoc")}
        out2 = self.tmp / "sdoc-again"
        r = generate(elements, out2, state)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        second = {p.name: p.read_bytes() for p in out2.glob("*.sdoc")}
        self.assertEqual(first, second)

    def test_single_note_key_unchanged(self):
        elements = self.tmp / "elements.json"
        shutil.copy(FIX / "wp1" / "elements.json", elements)
        state = self.tmp / "state.json"
        r = generate(elements, self.tmp / "sdoc", state, "--bootstrap")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        recorded = json.loads(state.read_text())
        self.assertIn(
            "text|DOC-REQ|Unstructured Material|ideation-notes.md",
            recorded["mids"])


@unittest.skipUnless(STRICTDOC.exists(),
                     "pinned StrictDoc (spike/.venv) not present")
class TestSdocMidCrossCheck(CleanBase):
    """F5: a SDoc-only MID edit must fail verification even after
    a ReqIF re-export from the tampered tree."""

    def test_state_checks_pass_on_clean_tree(self):
        r = run("strictdoc_verify_sdoc.py",
                "--generated", self.sdoc,
                "--expectation", self.fix / "expectation.json",
                "--state", self.state)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("PASS: SDoc MIDs are unique across the generated tree",
                      r.stdout)
        self.assertIn("PASS: SDoc node MIDs equal the state record",
                      r.stdout)

    def test_sdoc_only_mid_edit_fails_verify_all(self):
        import re
        target = None
        for path in sorted(self.sdoc.glob("*.sdoc")):
            text = path.read_text()
            m = re.search(
                r"\[(?:REQUIREMENT|DESIGN_ELEMENT|VERIFICATION)\]\n"
                r"MID: M[0-9a-f]{32}\nUID: (\S+)", text)
            if m:
                path.write_text(re.sub(
                    r"(\[(?:REQUIREMENT|DESIGN_ELEMENT|VERIFICATION)\]\n)"
                    r"MID: M[0-9a-f]{32}",
                    r"\1MID: M" + "0" * 32, text, count=1))
                target = m.group(1)
                break
        self.assertIsNotNone(target)
        reqifs = [export_reqif(self.sdoc, self.tmp / n) for n in ("r1", "r2")]
        gen_check = self.tmp / "g.json"
        r = run("strictdoc_verify_all.py",
                "--generated", self.sdoc, "--state", self.state,
                "--elements", self.elements,
                "--segments", self.fix / "traceability",
                "--proposals", self.fix / "proposals.json",
                "--expectation", self.fix / "expectation.json",
                "--reqif", reqifs[0], "--reqif", reqifs[1],
                "--out-generation", gen_check,
                "--out-refinement", self.tmp / "ref-check.json")
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        check = json.loads(gen_check.read_text())
        self.assertTrue(
            any("SDoc node MIDs equal the state record" in f
                for f in check["integrity_failures"]),
            check["integrity_failures"])


class TestConstructionSkipGuard(unittest.TestCase):
    """F6: with the StrictDoc binary missing (STRICTDOC_BIN
    pointing nowhere), the construction suite skips cleanly
    instead of erroring."""

    def test_missing_strictdoc_skips(self):
        env = dict(os.environ, STRICTDOC_BIN="/nonexistent/strictdoc")
        r = subprocess.run(
            [sys.executable, "-m", "unittest", "test_construction_units"],
            cwd=PLUGIN_ROOT / "tests", env=env,
            capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("skipped", r.stderr)


if __name__ == "__main__":
    unittest.main()
