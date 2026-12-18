"""WP5 tests: Construction per-Unit generation through the plugin path.

Drives the shipped tools on the two-Unit construction fixture
(tests/fixtures/construction/): a small Inception slice plus per-Unit
Construction inventories for Units U1 and U2. Core numbers
Construction elements per Unit, so BR1.1 and NFR1.1 exist in BOTH
Units as different elements; the fixture also carries one cross-unit
relation (U2's BR2.1 implements U1's BR1.1) and one Unit missing a
stage (U2 has no infrastructure-design inventory).

Checks, all counted by the deterministic tools (never the
generator's own log): per-document and per-Unit node/relation
counts, the cross-unit relation present exactly once, MIDs unique
across the whole tree with the two Units' same-spelled local IDs
holding different MIDs, regeneration byte-identical (SDoc tree and
state), ReqIF SpecObject/SpecRelation totals, and the missing stage
named as a scope difference in the generation check AND in the
generation sensor's output (no silence). Two tamper tests prove the
checks count what they claim: an extra fabricated absence moves the
scope-difference count, and removing the cross-unit parent fails
the cross-unit check.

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
FIX = PLUGIN_ROOT / "tests" / "fixtures" / "construction"
# The pinned StrictDoc binary: by default the spike venv's, as in
# the other StrictDoc-dependent suites; STRICTDOC_BIN overrides it
# so the suite can run from the plugin root alone (fix package 7,
# F6 -- this module previously hard-coded the path with no guard,
# so without the venv it errored instead of skipping).
STRICTDOC = Path(os.environ.get(
    "STRICTDOC_BIN", REPO_ROOT / "spike" / ".venv" / "bin" / "strictdoc"))
EXPECTATION = json.loads((FIX / "expectation.json").read_text())


def run(tool, *args):
    return subprocess.run(
        [sys.executable, str(TOOLS / tool), *map(str, args)],
        capture_output=True, text=True)


def run_strictdoc(*args):
    return subprocess.run([str(STRICTDOC), *map(str, args)],
                          capture_output=True, text=True)


@unittest.skipUnless(STRICTDOC.exists(),
                     "pinned StrictDoc (spike/.venv) not present")
class ConstructionBase(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls.tmp = Path(tempfile.mkdtemp(prefix="strictdoc-wp5-"))
        cls.addClassCleanup(shutil.rmtree, cls.tmp, ignore_errors=True)
        cls.elements = FIX / "elements.json"
        cls.state = cls.tmp / "state.json"
        cls.sdoc = cls.tmp / "sdoc"
        r = run("strictdoc_generate.py",
                "--elements", cls.elements,
                "--grammar", TOOLS / "aidlc_grammar.sgra",
                "--out", cls.sdoc, "--state", cls.state)
        assert r.returncode == 0, r.stdout + r.stderr
        r = run_strictdoc("export", cls.sdoc, "--output-dir", cls.tmp / "html")
        assert r.returncode == 0, r.stdout + r.stderr
        cls.reqifs = []
        for name in ("reqif1", "reqif2"):
            r = run_strictdoc("export", cls.sdoc, "--formats", "reqif-sdoc",
                              "--reqif-enable-mid",
                              "--output-dir", cls.tmp / name)
            assert r.returncode == 0, r.stdout + r.stderr
            cls.reqifs.append(cls.tmp / name / "reqif" / "output.reqif")
        cls.gen_check = cls.tmp / "strictdoc-generation-check.json"
        cls.ref_check = cls.tmp / "strictdoc-refinement-check.json"
        r = cls.verify_all(cls.gen_check, cls.ref_check,
                           FIX / "stage-units.json")
        assert r.returncode == 0, r.stdout + r.stderr

    @classmethod
    def verify_all(cls, gen_check, ref_check, stage_units,
                   elements=None, sdoc=None, state=None, segments=None):
        return run("strictdoc_verify_all.py",
                   "--generated", sdoc or cls.sdoc,
                   "--state", state or cls.state,
                   "--elements", elements or cls.elements,
                   "--segments", segments or FIX / "traceability",
                   "--proposals", FIX / "proposals.json",
                   "--expectation", FIX / "expectation.json",
                   "--reqif", cls.reqifs[0], "--reqif", cls.reqifs[1],
                   "--stage-units", stage_units,
                   "--out-generation", gen_check,
                   "--out-refinement", ref_check)


class TestPerUnitGeneration(ConstructionBase):

    def test_regeneration_byte_identical(self):
        out2 = self.tmp / "sdoc-again"
        state_before = self.state.read_bytes()
        r = run("strictdoc_generate.py",
                "--elements", self.elements,
                "--grammar", TOOLS / "aidlc_grammar.sgra",
                "--out", out2, "--state", self.state)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        first = {f.name: f.read_bytes() for f in self.sdoc.glob("*.sdoc")}
        second = {f.name: f.read_bytes() for f in out2.glob("*.sdoc")}
        self.assertEqual(first, second)
        self.assertEqual(self.state.read_bytes(), state_before)

    def test_verify_units_all_checks_pass(self):
        r = run("strictdoc_verify_units.py",
                "--generated", self.sdoc,
                "--elements", self.elements,
                "--state", self.state,
                "--expectation", FIX / "expectation.json",
                "--generation-check", self.gen_check,
                "--aggregation",
                self.tmp / "strictdoc-generation-check.aggregation.json")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("0 failing check(s)", r.stdout)

    def test_reqif_totals(self):
        root = ET.parse(self.reqifs[0]).getroot()
        objects = [e for e in root.iter()
                   if e.tag.rsplit("}", 1)[-1] == "SPEC-OBJECT"]
        relations = [e for e in root.iter()
                     if e.tag.rsplit("}", 1)[-1] == "SPEC-RELATION"]
        self.assertEqual(len(objects),
                         EXPECTATION["construction"]["spec_objects"])
        self.assertEqual(len(relations),
                         EXPECTATION["construction"]["spec_relations"])

    def test_missing_stage_named_in_check_and_sensor(self):
        check = json.loads(self.gen_check.read_text())
        self.assertEqual(
            check["scope_differences"],
            [{"stage": "infrastructure-design", "unit": "u2-exporter",
              "kind": "ABSENT_STAGE"}])
        self.assertEqual(check["integrity_failures"], [])
        absent = [f for f in check["unfulfilled"] if f["kind"] == "ABSENT"]
        self.assertEqual(len(absent), 1)
        self.assertIn("infrastructure-design", absent[0]["detail"])
        self.assertIn("u2-exporter", absent[0]["detail"])
        r = subprocess.run(
            ["bun", str(TOOLS / "aidlc-sensor-strictdoc-generation.ts"),
             "--stage", "strictdoc-integration-extension-construction-generation",
             "--output-path", self.gen_check],
            capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        sensor = json.loads(r.stdout)
        self.assertFalse(sensor["pass"])
        self.assertEqual(len(sensor["unfulfilled"]), 1)
        self.assertIn("infrastructure-design", sensor["unfulfilled"][0])
        self.assertIn("u2-exporter", sensor["unfulfilled"][0])

    def test_aggregation_counts_both_units_separately(self):
        agg = json.loads(
            (self.tmp / "strictdoc-generation-check.aggregation.json")
            .read_text())
        self.assertEqual(len(agg["unit_chains"]),
                         EXPECTATION["construction"]["unit_chains"])
        self.assertEqual([f for f in agg["findings"]
                          if f["kind"] == "DANGLING"], [])
        # NFR1 is detailed by both Units: two chains, not one merged
        # and not one double-counted.
        nfr = [c for c in agg["unit_chains"] if c["source"] == "NFR1"]
        self.assertEqual({c["unit"] for c in nfr}, {"U1", "U2"})
        self.assertTrue(all(c["implemented"] for c in agg["unit_chains"]))


class TestConstructionTampering(ConstructionBase):

    def test_extra_absence_moves_the_count(self):
        """Fabricate a second absence: the generation check must
        report exactly two scope differences, proving the absence
        list is counted, not hardcoded. Since fix package 7 (F1)
        the found set is derived mechanically from the segments
        directory and the declaration is cross-checked against it,
        so the fabrication removes the stage's segment file AND
        its declared found pair (a declaration-only removal is now
        an integrity failure -- see test_review_fixes_7.py)."""
        segments = self.tmp / "segments-tampered"
        shutil.copytree(FIX / "traceability", segments)
        (segments / "seg-nfr-design-u1.json").unlink()
        manifest = json.loads((FIX / "stage-units.json").read_text())
        manifest["found"] = [
            p for p in manifest["found"]
            if not (p["stage"] == "nfr-design" and p["unit"] == "u1-sampler")
        ]
        tampered = self.tmp / "stage-units-tampered.json"
        tampered.write_text(json.dumps(manifest, indent=2))
        gen_check = self.tmp / "gen-check-tampered.json"
        r = self.verify_all(gen_check, self.tmp / "ref-check-tampered.json",
                            tampered, segments=segments)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        check = json.loads(gen_check.read_text())
        diffs = {(d["stage"], d["unit"]) for d in check["scope_differences"]}
        self.assertEqual(diffs, {("infrastructure-design", "u2-exporter"),
                                 ("nfr-design", "u1-sampler")})

    def test_removed_cross_unit_parent_fails_verification(self):
        """Remove U2 BR2.1's cross-unit parent from a copy of the
        element data: the per-Unit verifier must fail the cross-unit
        checks (the relation is really counted, not assumed)."""
        data = json.loads(self.elements.read_text())
        for el in data["elements"]:
            if el["uid"] == "BR2.1":
                el["parents"] = [p for p in el["parents"]
                                 if p.get("unit") != "U1"]
        elements = self.tmp / "elements-no-cross.json"
        elements.write_text(json.dumps(data, indent=2))
        sdoc = self.tmp / "sdoc-no-cross"
        state = self.tmp / "state-no-cross.json"
        r = run("strictdoc_generate.py",
                "--elements", elements,
                "--grammar", TOOLS / "aidlc_grammar.sgra",
                "--out", sdoc, "--state", state)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        r = run("strictdoc_verify_units.py",
                "--generated", sdoc,
                "--elements", elements,
                "--state", state,
                "--expectation", FIX / "expectation.json")
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("FAIL: cross-unit relation count", r.stdout)


if __name__ == "__main__":
    unittest.main()
