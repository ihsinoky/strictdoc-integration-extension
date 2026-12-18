"""Fix package 21 tests: the expectation-derivation tool
(strictdoc-expectation) and the doctor's strictdoc-binary advisory.

Origin: trial finding T-F7 -- the stages ran for real but
independent verification stayed DEFER because no expectation file
existed and the package shipped no way to produce one. Pinned here:

- derivation is byte-deterministic and matches the hand-authored
  fixture expectations on every field the verifiers read (clean,
  construction, and the WP1 set derived PRE-apply from the
  elements + approved proposals);
- a full WP1 flow verified against a derived-then-frozen
  expectation (derived from the POST-apply working set) passes;
- tampering with the generated output OR with the frozen
  expectation is caught by strictdoc-verify;
- the construction flow verifies against the derived expectation
  (combined verifier + per-Unit verifier);
- the doctor's binary advisory fires when no pinned StrictDoc
  binary is resolvable and stays silent (passing) when one is
  (STRICTDOC_BIN or PATH).

Run: python3 -m unittest discover -s tests -v   (from the plugin root)
"""

import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

PLUGIN_ROOT = Path(__file__).resolve().parent.parent
REPO_ROOT = PLUGIN_ROOT.parent
TOOLS = PLUGIN_ROOT / "tools"
FIX = PLUGIN_ROOT / "tests" / "fixtures"
STRICTDOC = Path(os.environ.get(
    "STRICTDOC_BIN", REPO_ROOT / "spike" / ".venv" / "bin" / "strictdoc"))
BUN = shutil.which("bun")
INTENT = "intent-expectation"
SCOPE = "strictdoc-integration-extension-traceability"

# Every field the shipped verifiers read (strictdoc_verify_sdoc.py,
# strictdoc_verify_reqif.py, strictdoc_verify_units.py).
TOP_FIELDS = ("nodes_by_type", "relations_total", "traceable_nodes",
              "complete_chains_requirement_design_verification",
              "refined_parent", "refined_children", "refinements")
CONSTRUCTION_FIELDS = ("documents", "mid_total", "mid_split",
                       "cross_unit_relations", "cross_unit_pairs",
                       "absent_stage_units", "unit_chains",
                       "unit_chain_entries", "spec_objects",
                       "spec_relations")


def run(tool, *args, env=None):
    return subprocess.run(
        [sys.executable, str(TOOLS / tool), *map(str, args)],
        capture_output=True, text=True, env=env)


def derive(tmp, name, elements, proposals=None, segments=None,
           stage_units=None):
    out = tmp / name
    args = ["--elements", elements, "--segments", segments, "--out", out]
    if proposals:
        args += ["--proposals", proposals]
    if stage_units:
        args += ["--stage-units", stage_units]
    r = run("strictdoc_expectation.py", *args)
    assert r.returncode == 0, r.stdout + r.stderr
    return out


def assert_parity(case, derived_path, hand_path, construction=False):
    derived = json.loads(Path(derived_path).read_text())
    hand = json.loads(Path(hand_path).read_text())
    for field in TOP_FIELDS:
        if field == "refinements" and field not in hand:
            continue
        case.assertEqual(derived[field], hand[field],
                         f"field {field}")
    case.assertEqual(
        [(g["id"], g["segment"]) for g in derived["gaps"]],
        [(g["id"], g["segment"]) for g in hand["gaps"]], "gaps")
    if construction:
        for field in CONSTRUCTION_FIELDS:
            case.assertEqual(derived["construction"][field],
                             hand["construction"][field],
                             f"construction field {field}")
    return derived


class TmpBase(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="strictdoc-exp-"))
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)


class TestDerivationParity(TmpBase):
    def test_clean_and_construction_match_hand_expectations(self):
        for name in ("clean", "construction"):
            fix = FIX / name
            stage_units = fix / "stage-units.json" if name == "construction" else None
            out = derive(self.tmp, f"{name}.json", fix / "elements.json",
                         fix / "proposals.json", fix / "traceability",
                         stage_units)
            assert_parity(self, out, fix / "expectation.json",
                          construction=(name == "construction"))

    def test_wp1_pre_apply_derivation_matches(self):
        """The WP1 fixture elements are PRE-apply (the run-1 splits
        live only in the proposals): the derivation must still
        reproduce the hand expectation, parts and link
        distributions included."""
        fix = FIX / "wp1"
        out = derive(self.tmp, "wp1.json", fix / "elements.json",
                     fix / "proposals-run1.json", fix / "traceability")
        assert_parity(self, out, fix / "expectation.json")

    def test_derivation_is_byte_deterministic(self):
        fix = FIX / "construction"
        a = derive(self.tmp, "a.json", fix / "elements.json",
                   fix / "proposals.json", fix / "traceability",
                   fix / "stage-units.json")
        b = derive(self.tmp, "b.json", fix / "elements.json",
                   fix / "proposals.json", fix / "traceability",
                   fix / "stage-units.json")
        self.assertEqual(a.read_bytes(), b.read_bytes())

    def test_construction_without_stage_units_refused(self):
        fix = FIX / "construction"
        r = run("strictdoc_expectation.py",
                "--elements", fix / "elements.json",
                "--segments", fix / "traceability",
                "--out", self.tmp / "x.json")
        self.assertEqual(r.returncode, 1)
        self.assertIn("--stage-units", r.stdout + r.stderr)
        self.assertFalse((self.tmp / "x.json").exists())


@unittest.skipUnless(STRICTDOC.exists(),
                     "pinned StrictDoc (spike/.venv) not present")
class TestDerivedExpectationVerifies(TmpBase):
    """End-to-end: derive, freeze, generate, export, verify."""

    def export_reqifs(self, sdoc):
        reqifs = []
        for name in ("reqif1", "reqif2"):
            r = subprocess.run(
                [str(STRICTDOC), "export", str(sdoc), "--formats",
                 "reqif-sdoc", "--reqif-enable-mid",
                 "--output-dir", str(self.tmp / name)],
                capture_output=True, text=True)
            assert r.returncode == 0, r.stdout + r.stderr
            reqifs.append(self.tmp / name / "reqif" / "output.reqif")
        return reqifs

    def verify_all(self, sdoc, state, elements, segments, proposals,
                   expectation, reqifs, stage_units=None):
        args = ["--generated", sdoc, "--state", state,
                "--elements", elements, "--segments", segments,
                "--proposals", proposals, "--expectation", expectation,
                "--out-generation", self.tmp / "gen-check.json",
                "--out-refinement", self.tmp / "ref-check.json"]
        for reqif in reqifs:
            args += ["--reqif", reqif]
        if stage_units:
            args += ["--stage-units", stage_units]
        return run("strictdoc_verify_all.py", *args)

    def test_wp1_flow_with_derived_frozen_expectation(self):
        fix = FIX / "wp1"
        elements = self.tmp / "elements.json"
        shutil.copy(fix / "elements.json", elements)
        state = self.tmp / "state.json"
        sdoc = self.tmp / "sdoc"
        # Baseline generation, then the gated apply (as in the
        # stage flow), producing the post-apply working set.
        r = run("strictdoc_generate.py", "--elements", elements,
                "--grammar", TOOLS / "aidlc_grammar.sgra",
                "--out", sdoc, "--state", state, "--bootstrap")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        approval = self.tmp / "approval.json"
        r = run("strictdoc_record_approval.py", "--elements", elements,
                "--state", state, "--intent", INTENT, "--scope", SCOPE,
                "--approver", "po.test", "--out", approval,
                fix / "proposals-run1.json")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        r = run("strictdoc_apply_proposals.py", "--elements", elements,
                "--state", state, "--approval", approval,
                "--intent", INTENT, "--scope", SCOPE,
                fix / "proposals-run1.json")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        # First-run baselining: derive from the run's inputs and
        # freeze the result as the intent's expectation.
        frozen = derive(self.tmp, "expectation.json", elements,
                        fix / "proposals-run1.json", fix / "traceability")
        assert_parity(self, frozen, fix / "expectation.json")
        r = run("strictdoc_generate.py", "--elements", elements,
                "--grammar", TOOLS / "aidlc_grammar.sgra",
                "--out", sdoc, "--state", state)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        reqifs = self.export_reqifs(sdoc)
        r = self.verify_all(sdoc, state, elements, fix / "traceability",
                            fix / "proposals-run1.json", frozen, reqifs)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)

        # Tamper with the generated output: verification catches it.
        target = sdoc / "requirements.sdoc"
        original = target.read_bytes()
        target.write_bytes(original.replace(
            b"  VALUE: US-001\n", b"", 1))
        r = self.verify_all(sdoc, state, elements, fix / "traceability",
                            fix / "proposals-run1.json", frozen, reqifs)
        self.assertEqual(r.returncode, 1,
                         "tampered SDoc must fail verification")
        target.write_bytes(original)
        r = self.verify_all(sdoc, state, elements, fix / "traceability",
                            fix / "proposals-run1.json", frozen, reqifs)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)

        # Tamper with the frozen expectation: verification catches
        # it too (the baseline is the independent record).
        data = json.loads(frozen.read_text())
        data["relations_total"] += 1
        frozen.write_text(json.dumps(data, indent=2) + "\n")
        r = self.verify_all(sdoc, state, elements, fix / "traceability",
                            fix / "proposals-run1.json", frozen, reqifs)
        self.assertEqual(r.returncode, 1,
                         "tampered expectation must fail verification")

    def test_construction_flow_with_derived_expectation(self):
        fix = FIX / "construction"
        state = self.tmp / "state.json"
        sdoc = self.tmp / "sdoc"
        r = run("strictdoc_generate.py", "--elements", fix / "elements.json",
                "--grammar", TOOLS / "aidlc_grammar.sgra",
                "--out", sdoc, "--state", state)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        frozen = derive(self.tmp, "expectation.json", fix / "elements.json",
                        fix / "proposals.json", fix / "traceability",
                        fix / "stage-units.json")
        reqifs = self.export_reqifs(sdoc)
        r = self.verify_all(sdoc, state, fix / "elements.json",
                            fix / "traceability", fix / "proposals.json",
                            frozen, reqifs, fix / "stage-units.json")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        r = run("strictdoc_verify_units.py", "--generated", sdoc,
                "--elements", fix / "elements.json", "--state", state,
                "--expectation", frozen,
                "--generation-check", self.tmp / "gen-check.json",
                "--aggregation", self.tmp / "gen-check.aggregation.json")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("0 failing check(s)", r.stdout)


@unittest.skipUnless(BUN, "bun not available")
class TestDoctorBinaryAdvisory(TmpBase):
    def doctor(self, env_extra):
        env = {
            "PATH": "/usr/bin:/bin",
            "AIDLC_PROJECT_DIR": str(self.tmp),
            "AIDLC_HARNESS_DIR": ".claude",
            "HOME": str(self.tmp),
        }
        env.update(env_extra)
        r = subprocess.run(
            [BUN, str(TOOLS / "strictdoc-integration-extension-doctor.ts")],
            capture_output=True, text=True, env=env, cwd=self.tmp)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        checks = json.loads(r.stdout)["checks"]
        return [c for c in checks
                if c["label"].startswith("strictdoc CLI binary resolvable")]

    def test_advisory_fires_when_no_binary_resolvable(self):
        found = self.doctor({})
        self.assertEqual(len(found), 1)
        self.assertFalse(found[0]["pass"])
        self.assertEqual(found[0]["severity"], "advisory")

    def test_advisory_silent_with_strictdoc_bin(self):
        found = self.doctor({"STRICTDOC_BIN": str(STRICTDOC)})
        self.assertEqual(len(found), 1)
        self.assertTrue(found[0]["pass"])

    def test_advisory_silent_with_binary_on_path(self):
        found = self.doctor(
            {"PATH": f"{STRICTDOC.parent}:/usr/bin:/bin"})
        self.assertEqual(len(found), 1)
        self.assertTrue(found[0]["pass"])


if __name__ == "__main__":
    unittest.main()
