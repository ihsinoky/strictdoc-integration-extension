"""Fix package 4 tests: the findings of the Codex review of MID
scheme v2 (docs/reviews/mid-scheme-review-codex.md, section 4 and
the verifier format regression). Design record:
docs/design/review-fixes-4.md.

Pinned here:
- the combined verifier validates inputs (state guard included)
  BEFORE writing any output, and only ever consumes sub-reports
  produced by the current run -- a sub-verifier that produces no
  fresh report stops the verification with a failure, never a
  pass derived from a stale report;
- ONE shared scheme guard (strictdoc_mid_guard) covers every
  MID-bearing location of the state (mids values AND
  correspondence keys) in every state-loading tool, the approval
  recorder included;
- the verifiers' MID fields must full-match the scheme-v2 shape
  M[0-9a-f]{32}; a malformed field is an explicit failure, never
  silently dropped from the extraction counts;
- a recorded MID must recompute from its recorded (scope, key):
  a fabricated v2-shaped MID (M + 32 zeroes) is refused at state
  load by the generator, the apply tool and the return import,
  and an entry whose (scope, key) cannot be recovered is refused
  explicitly as unverifiable.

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
FABRICATED = "M" + "0" * 32


def run(tool, *args):
    return subprocess.run(
        [sys.executable, str(TOOLS / tool), *map(str, args)],
        capture_output=True, text=True)


def generate(tmp, elements, state_name="state.json", out_name="sdoc"):
    state = tmp / state_name
    out = tmp / out_name
    r = run("strictdoc_generate.py", "--elements", elements,
            "--grammar", TOOLS / "aidlc_grammar.sgra",
            "--out", out, "--state", state)
    assert r.returncode == 0, r.stdout + r.stderr
    return state, out


def mutated(state_path, fn, out_name):
    data = json.loads(Path(state_path).read_text())
    fn(data)
    out = Path(state_path).parent / out_name
    out.write_text(json.dumps(data, indent=2, sort_keys=True) + "\n")
    return out


def to_v1(data):
    data["mids"] = {k: v[1:] for k, v in data["mids"].items()}


def with_corr_v1_key(data):
    data["correspondence"] = {
        "0123456789abcdef0123456789abcdef": {
            "scope": "node", "key": "FR1", "uid": "FR1",
            "local_id": "FR1", "alm_id": "ALM-1",
            "alm_attributes": {}}}


class TmpBase(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="strictdoc-fix4-"))
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)


class TestVerifyAllDiscipline(TmpBase):
    """Finding 1: input validation before output; fresh reports only."""

    def setUp(self):
        super().setUp()
        self.fix = FIX / "clean"
        self.state, self.sdoc = generate(self.tmp, self.fix / "elements.json")
        self.gen_check = self.tmp / "gen-check.json"
        self.ref_check = self.tmp / "ref-check.json"
        self.aggregation = self.tmp / "gen-check.aggregation.json"

    def verify_all(self, state=None, proposals=None):
        return run("strictdoc_verify_all.py",
                   "--generated", self.sdoc, "--state", state or self.state,
                   "--elements", self.fix / "elements.json",
                   "--segments", self.fix / "traceability",
                   "--proposals", proposals or self.fix / "proposals.json",
                   "--expectation", self.fix / "expectation.json",
                   "--out-generation", self.gen_check,
                   "--out-refinement", self.ref_check)

    def place_stale_refinement(self):
        self.ref_check.write_text(json.dumps(
            {"tool": "strictdoc-verify-refinement", "checks_total": 1,
             "checks_fail": 0, "failures": [], "proposed_children": 0,
             "followups": []}, indent=2) + "\n")

    def test_v1_state_refused_before_any_output(self):
        v1_state = mutated(self.state, to_v1, "state-v1.json")
        self.place_stale_refinement()
        r = self.verify_all(state=v1_state)
        self.assertNotEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("MID SCHEME CHANGE", r.stdout + r.stderr)
        self.assertFalse(self.gen_check.exists(),
                         "no generation check may be written on refusal")
        self.assertFalse(self.aggregation.exists(),
                         "no aggregation report may be written on refusal")

    def test_stale_refinement_report_never_consumed(self):
        # A proposals file the refinement verifier cannot process
        # (valid JSON, no decisions): it exits without writing a
        # report. The stale passing report must not be consumed.
        # Amended by fix package 6 (artefact agreement): the path
        # no longer stays absent after such a run -- the wrapper
        # replaces the unlinked stale report with THIS run's
        # failure-shaped report, so what the refinement sensor
        # reads agrees with the generation verdict. The stale
        # content itself is still never consumed.
        bad_proposals = self.tmp / "proposals-bad.json"
        bad_proposals.write_text(json.dumps({"nope": True}) + "\n")
        self.place_stale_refinement()
        stale = self.ref_check.read_text()
        r = self.verify_all(proposals=bad_proposals)
        self.assertNotEqual(r.returncode, 0, r.stdout + r.stderr)
        check = json.loads(self.gen_check.read_text())
        self.assertFalse(check["pass"])
        self.assertTrue(
            any("verify_refinement" in f for f in check["integrity_failures"]),
            check["integrity_failures"])
        self.assertNotEqual(self.ref_check.read_text(), stale,
                            "the stale passing report must not survive")
        report = json.loads(self.ref_check.read_text())
        self.assertEqual(report["checks_fail"], 1, report)
        self.assertTrue(
            any("verify_refinement" in f for f in report["failures"]),
            report)

    def test_happy_path_still_passes(self):
        r = self.verify_all()
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        check = json.loads(self.gen_check.read_text())
        self.assertTrue(check["pass"], check)


class GuardBase(TmpBase):
    """Construction fixture: verify_all-ready, 32 MIDs."""

    def setUp(self):
        super().setUp()
        self.fix = FIX / "construction"
        self.state, self.sdoc = generate(self.tmp, self.fix / "elements.json")


class TestGuardCoverage(GuardBase):
    """Finding 2: the shared guard covers correspondence keys in
    every state-loading tool, the approval recorder included."""

    def test_refinement_verifier_refuses_corr_v1_key(self):
        bad = mutated(self.state, with_corr_v1_key, "state-corr.json")
        out = self.tmp / "ref-check.json"
        r = run("strictdoc_verify_refinement.py", "--generated", self.sdoc,
                "--state", bad, "--json-out", out, self.fix / "proposals.json")
        self.assertNotEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("MID SCHEME CHANGE", r.stdout + r.stderr)
        self.assertFalse(out.exists(), "nothing written on refusal")

    def test_unit_verifier_refuses_corr_v1_key(self):
        bad = mutated(self.state, with_corr_v1_key, "state-corr.json")
        r = run("strictdoc_verify_units.py", "--generated", self.sdoc,
                "--elements", self.fix / "elements.json", "--state", bad,
                "--expectation", self.fix / "expectation.json")
        self.assertNotEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("MID SCHEME CHANGE", r.stdout + r.stderr)

    def test_apply_refuses_corr_v1_key(self):
        bad = mutated(self.state, with_corr_v1_key, "state-corr.json")
        r = run("strictdoc_apply_proposals.py",
                "--elements", self.fix / "elements.json", "--state", bad,
                "--dry-run", self.fix / "proposals.json")
        self.assertNotEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("MID SCHEME CHANGE", r.stdout + r.stderr)

    def record_approval(self, state, out_name="approval.json"):
        out = self.tmp / out_name
        r = run("strictdoc_record_approval.py",
                "--elements", FIX / "clean" / "elements.json",
                "--state", state, "--intent", "test-intent",
                "--scope", "strictdoc-integration-extension-traceability", "--approver", "test",
                "--out", out, FIX / "clean" / "proposals.json")
        return r, out

    def test_record_approval_refuses_v1_state(self):
        v1_state = mutated(self.state, to_v1, "state-v1.json")
        r, out = self.record_approval(v1_state)
        self.assertNotEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("MID SCHEME CHANGE", r.stdout + r.stderr)
        self.assertFalse(out.exists(), "no approval written on refusal")

    def test_record_approval_refuses_corr_v1_key(self):
        bad = mutated(self.state, with_corr_v1_key, "state-corr.json")
        r, out = self.record_approval(bad)
        self.assertNotEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertFalse(out.exists(), "no approval written on refusal")

    def test_record_approval_accepts_valid_state(self):
        r, out = self.record_approval(self.state)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertTrue(out.exists())


class TestVerifierMidFormat(GuardBase):
    """Finding 3: MID fields full-match M[0-9a-f]{32}; malformed
    fields are explicit failures, counted, never dropped."""

    def zebra_sdoc(self, mid, name="sdoc-zebra"):
        out = self.tmp / name
        shutil.copytree(self.sdoc, out)
        hit = False
        for path in out.glob("*.sdoc"):
            text = path.read_text()
            if mid in text:
                path.write_text(text.replace(mid, "Zebra123"))
                hit = True
        assert hit, f"{mid} not found in generated SDoc"
        return out

    def test_units_verifier_flags_malformed_mid(self):
        victim = json.loads(self.state.read_text())["mids"]["node|U1:BR1.1"]
        sdoc_z = self.zebra_sdoc(victim)
        r = run("strictdoc_verify_units.py", "--generated", sdoc_z,
                "--elements", self.fix / "elements.json",
                "--state", self.state,
                "--expectation", self.fix / "expectation.json")
        self.assertNotEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("FAIL: every MID field in the generated tree "
                      "matches the scheme-v2 shape", r.stdout)
        self.assertIn("Zebra123", r.stdout)
        # The malformed field is still counted (32 fields), not
        # silently dropped from the totals.
        self.assertIn("32 MIDs, 32 unique", r.stdout)

    def test_refinement_verifier_flags_malformed_mid(self):
        # Tamper a document MID in the SDoc only (state stays
        # valid): no per-child state comparison covers it, so the
        # shape check is the catcher.
        state = json.loads(self.state.read_text())
        doc_mid = next(v for k, v in state["mids"].items()
                       if k.startswith("doc|"))
        sdoc_z = self.zebra_sdoc(doc_mid)
        r = run("strictdoc_verify_refinement.py", "--generated", sdoc_z,
                "--state", self.state, "--json-out", self.tmp / "ref.json",
                self.fix / "proposals.json")
        self.assertNotEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("FAIL: every MID field in generated SDoc "
                      "matches the scheme-v2 shape", r.stdout)
        self.assertIn("Zebra123", r.stdout)

    @unittest.skipUnless(STRICTDOC.exists(),
                         "pinned StrictDoc (spike/.venv) not present")
    def test_reqif_verifier_flags_malformed_mid(self):
        victim = json.loads(self.state.read_text())["mids"]["node|U1:BR1.1"]
        expdir = self.tmp / "exp"
        r = subprocess.run(
            [str(STRICTDOC), "export", str(self.sdoc),
             "--formats", "reqif-sdoc", "--reqif-enable-mid",
             "--output-dir", str(expdir)], capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        reqif_z = self.tmp / "zebra.reqif"
        reqif_z.write_text(
            (expdir / "reqif" / "output.reqif").read_text()
            .replace(victim, "Zebra123"))
        sdoc_z = self.zebra_sdoc(victim)
        r = run("strictdoc_verify_reqif.py", "--generated", sdoc_z,
                "--expectation", self.fix / "expectation.json", reqif_z)
        self.assertNotEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("FAIL: every MID field in the generated SDoc "
                      "matches the scheme-v2 shape", r.stdout)
        self.assertIn("Zebra123", r.stdout)


RETURN_TEMPLATE = """<?xml version="1.0" encoding="UTF-8"?>
<REQ-IF xmlns="http://www.omg.org/spec/ReqIF/20110401/reqif.xsd">
<CORE-CONTENT><REQ-IF-CONTENT>
<SPEC-OBJECTS>
<SPEC-OBJECT IDENTIFIER="{mid}">
<VALUES>
<ATTRIBUTE-VALUE-STRING THE-VALUE="ALM-999">
<DEFINITION><ATTRIBUTE-DEFINITION-STRING-REF>def-alm-id</ATTRIBUTE-DEFINITION-STRING-REF></DEFINITION>
</ATTRIBUTE-VALUE-STRING>
</VALUES>
</SPEC-OBJECT>
</SPEC-OBJECTS>
<DATATYPES>
<ATTRIBUTE-DEFINITION-STRING IDENTIFIER="def-alm-id" LONG-NAME="ALM ID"/>
</DATATYPES>
</REQ-IF-CONTENT></CORE-CONTENT>
</REQ-IF>
"""


class TestDerivationGuard(GuardBase):
    """Finding 4: recorded MIDs must recompute from (scope, key)."""

    def fabricate(self, data):
        data["mids"]["node|U1:BR1.1"] = FABRICATED

    def test_generator_refuses_fabricated_mid(self):
        bad = mutated(self.state, self.fabricate, "state-fab.json")
        before = bad.read_bytes()
        out = self.tmp / "must-not-exist"
        r = run("strictdoc_generate.py",
                "--elements", self.fix / "elements.json",
                "--grammar", TOOLS / "aidlc_grammar.sgra",
                "--out", out, "--state", bad)
        self.assertNotEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("MID DERIVATION MISMATCH", r.stdout + r.stderr)
        self.assertEqual(bad.read_bytes(), before,
                         "refused state is left byte-identical")
        self.assertFalse(out.exists(), "nothing is written on refusal")

    def test_return_import_refuses_fabricated_mid(self):
        bad = mutated(self.state, self.fabricate, "state-fab.json")
        before = bad.read_bytes()
        ret = self.tmp / "return.reqif"
        ret.write_text(RETURN_TEMPLATE.format(mid=FABRICATED))
        r = run("strictdoc_return_import.py", "--state", bad, ret)
        self.assertNotEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("MID DERIVATION MISMATCH", r.stdout + r.stderr)
        self.assertEqual(bad.read_bytes(), before)
        self.assertNotIn("correspondence",
                         json.loads(bad.read_text()))

    def test_apply_refuses_fabricated_mid(self):
        bad = mutated(self.state, self.fabricate, "state-fab.json")
        r = run("strictdoc_apply_proposals.py",
                "--elements", self.fix / "elements.json", "--state", bad,
                "--dry-run", self.fix / "proposals.json")
        self.assertNotEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("MID DERIVATION MISMATCH", r.stdout + r.stderr)

    def test_generator_refuses_fabricated_correspondence_key(self):
        def fab_corr(data):
            mid = data["mids"]["node|FR1"]
            record = {"scope": "node", "key": "FR1", "uid": "FR1",
                      "local_id": "FR1", "alm_id": "ALM-1",
                      "alm_attributes": {}}
            assert mid != FABRICATED
            data["correspondence"] = {FABRICATED: record}
        bad = mutated(self.state, fab_corr, "state-fabcorr.json")
        r = run("strictdoc_generate.py",
                "--elements", self.fix / "elements.json",
                "--grammar", TOOLS / "aidlc_grammar.sgra",
                "--out", self.tmp / "must-not-exist", "--state", bad)
        self.assertNotEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("MID DERIVATION MISMATCH", r.stdout + r.stderr)

    def test_correspondence_record_without_scope_key_unverifiable(self):
        def bare_record(data):
            mid = data["mids"]["node|FR1"]
            data["correspondence"] = {mid: {"alm_id": "ALM-1",
                                            "alm_attributes": {}}}
        bad = mutated(self.state, bare_record, "state-bare.json")
        r = run("strictdoc_generate.py",
                "--elements", self.fix / "elements.json",
                "--grammar", TOOLS / "aidlc_grammar.sgra",
                "--out", self.tmp / "must-not-exist", "--state", bad)
        self.assertNotEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("unverifiable", r.stdout + r.stderr)

    def test_mids_key_without_scope_unverifiable(self):
        def bare_key(data):
            mid = data["mids"].pop("node|FR1")
            data["mids"]["FR1"] = mid
        bad = mutated(self.state, bare_key, "state-barekey.json")
        r = run("strictdoc_generate.py",
                "--elements", self.fix / "elements.json",
                "--grammar", TOOLS / "aidlc_grammar.sgra",
                "--out", self.tmp / "must-not-exist", "--state", bad)
        self.assertNotEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("unverifiable", r.stdout + r.stderr)


if __name__ == "__main__":
    unittest.main()
