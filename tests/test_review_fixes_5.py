"""Fix package 5 tests: the two residual defects of the Codex
re-review of fix package 4 (docs/reviews/fixes-4-review-codex.md,
sections 1 and 3). Design record: docs/design/review-fixes-5.md.

Pinned here:
- the combined verifier applies ONE sub-result discipline to
  every sub-verifier: a sub-result counts as a pass only when
  the exit code is consistent with success, a fresh report from
  this run exists, it parses and matches the expected shape
  (validated defensively -- no KeyError escapes), and, for
  check-reporting verifiers, checks_total > 0 with
  checks_fail == 0. Fault injection (a child substituted through
  the wrapper's own subprocess path) must yield a FRESH failure
  verdict and a non-zero exit in every case: silent exit 1 with
  zero parseable checks on both stdout paths, a refinement child
  that writes a passing report and then crashes or exits 1, a
  fresh {} report from either JSON-producing child, and a
  stage-units file containing {"expected": [{}]};
- the three verifiers (ReqIF, units, refinement) extract MID
  fields whether the value is empty or not: an empty MID field
  is an explicit named failure and stays in the physical field
  count (48 for WP1, 32 for Construction).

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

STALE = json.dumps({"tool": "strictdoc-verify", "pass": True,
                    "integrity_failures": [], "marker": "STALE"}) + "\n"

PASSING_REFINEMENT = (
    "import json, sys\n"
    "out = sys.argv[sys.argv.index('--json-out') + 1]\n"
    "open(out, 'w').write(json.dumps({'tool': 'stub', 'checks_total': 1,"
    " 'checks_fail': 0, 'failures': [], 'proposed_children': 0,"
    " 'followups': []}) + '\\n')\n")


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


class TmpBase(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="strictdoc-fix5-"))
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)


class TestVerifyAllFaultInjection(TmpBase):
    """Defect 1: sub-verifier faults must never become passes,
    and a stale generation verdict must never survive a run."""

    def setUp(self):
        super().setUp()
        self.fix = FIX / "clean"
        self.state, self.sdoc = generate(self.tmp, self.fix / "elements.json")
        self.gen_check = self.tmp / "gen-check.json"
        self.ref_check = self.tmp / "ref-check.json"

    def verify_all(self, stub=None, stage_units=None, with_reqif=False):
        tools = self.tmp / "tools-copy"
        if tools.exists():
            shutil.rmtree(tools)
        shutil.copytree(TOOLS, tools,
                        ignore=shutil.ignore_patterns("__pycache__"))
        if stub:
            script, body = stub
            (tools / script).write_text(body)
        self.gen_check.write_text(STALE)  # stale passing verdict
        argv = [sys.executable, str(tools / "strictdoc_verify_all.py"),
                "--generated", str(self.sdoc), "--state", str(self.state),
                "--elements", str(self.fix / "elements.json"),
                "--segments", str(self.fix / "traceability"),
                "--proposals", str(self.fix / "proposals.json"),
                "--expectation", str(self.fix / "expectation.json"),
                "--out-generation", str(self.gen_check),
                "--out-refinement", str(self.ref_check)]
        if with_reqif:
            dummy = self.tmp / "dummy.reqif"
            dummy.write_text("<REQ-IF/>\n")
            argv += ["--reqif", str(dummy)]
        if stage_units is not None:
            su = self.tmp / "stage-units.json"
            su.write_text(json.dumps(stage_units))
            argv += ["--stage-units", str(su)]
        return subprocess.run(argv, capture_output=True, text=True)

    def assert_fresh_failure(self, r, needle):
        self.assertNotEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertNotIn("Traceback", r.stderr, r.stdout + r.stderr)
        content = self.gen_check.read_text()
        self.assertNotEqual(content, STALE,
                            "the stale passing verdict survived the run")
        check = json.loads(content)
        self.assertFalse(check["pass"], check)
        self.assertTrue(
            any(needle in f for f in check["integrity_failures"]),
            check["integrity_failures"])

    def test_sdoc_silent_exit1_zero_checks(self):
        r = self.verify_all(
            stub=("strictdoc_verify_sdoc.py", "import sys\nsys.exit(1)\n"))
        self.assert_fresh_failure(r, "verify_sdoc")

    def test_reqif_silent_exit1_zero_checks(self):
        r = self.verify_all(
            stub=("strictdoc_verify_reqif.py", "import sys\nsys.exit(1)\n"),
            with_reqif=True)
        self.assert_fresh_failure(r, "verify_reqif")

    def test_refinement_passing_report_then_traceback(self):
        body = (PASSING_REFINEMENT
                + "print('Traceback (most recent call last):', file=sys.stderr)\n"
                + "print('RuntimeError: injected', file=sys.stderr)\n"
                + "sys.exit(1)\n")
        r = self.verify_all(
            stub=("strictdoc_verify_refinement.py", body))
        self.assert_fresh_failure(r, "verify_refinement")

    def test_refinement_passing_report_exit1_no_traceback(self):
        r = self.verify_all(
            stub=("strictdoc_verify_refinement.py",
                  PASSING_REFINEMENT + "sys.exit(1)\n"))
        self.assert_fresh_failure(r, "verify_refinement")

    def test_aggregate_empty_object_report(self):
        body = ("import sys\n"
                "out = sys.argv[sys.argv.index('--out') + 1]\n"
                "open(out, 'w').write('{}\\n')\n")
        r = self.verify_all(stub=("strictdoc_aggregate.py", body))
        self.assert_fresh_failure(r, "aggregate")

    def test_refinement_empty_object_report(self):
        body = ("import sys\n"
                "out = sys.argv[sys.argv.index('--json-out') + 1]\n"
                "open(out, 'w').write('{}\\n')\n")
        r = self.verify_all(
            stub=("strictdoc_verify_refinement.py", body))
        self.assert_fresh_failure(r, "verify_refinement")

    def test_stage_units_entry_missing_keys(self):
        r = self.verify_all(stage_units={"expected": [{}], "found": []})
        self.assert_fresh_failure(r, "stage-units")

    def test_control_no_fault_still_passes(self):
        r = self.verify_all()
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        check = json.loads(self.gen_check.read_text())
        self.assertTrue(check["pass"], check)


class EmptyMidBase(TmpBase):
    """Construction fixture: 32 physical MID fields."""

    def setUp(self):
        super().setUp()
        self.fix = FIX / "construction"
        self.state, self.sdoc = generate(self.tmp, self.fix / "elements.json")

    def empty_doc_mid_sdoc(self):
        data = json.loads(self.state.read_text())
        doc_mid = next(v for k, v in data["mids"].items()
                       if k.startswith("doc|"))
        out = self.tmp / "sdoc-empty"
        shutil.copytree(self.sdoc, out)
        hit = False
        for path in out.glob("*.sdoc"):
            text = path.read_text()
            if f"MID: {doc_mid}" in text:
                path.write_text(text.replace(f"MID: {doc_mid}", "MID: "))
                hit = True
        assert hit, "document MID not found in generated SDoc"
        return out


class TestEmptyMidField(EmptyMidBase):
    """Defect 2: an empty MID field is an explicit named failure,
    counted in the physical field total -- never dropped."""

    def test_units_flags_empty_mid_and_counts_it(self):
        sdoc_e = self.empty_doc_mid_sdoc()
        r = run("strictdoc_verify_units.py", "--generated", sdoc_e,
                "--elements", self.fix / "elements.json",
                "--state", self.state,
                "--expectation", self.fix / "expectation.json")
        self.assertNotEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("FAIL: every MID field in the generated tree "
                      "matches the scheme-v2 shape", r.stdout)
        self.assertIn("<empty>", r.stdout)
        # The empty field stays in the count: 32 fields, and the
        # total check passes on the strength of it.
        self.assertIn("32 MIDs, 32 unique", r.stdout)
        self.assertIn("PASS: MID total across the tree", r.stdout)

    def test_refinement_flags_empty_mid_and_counts_it(self):
        sdoc_e = self.empty_doc_mid_sdoc()
        r = run("strictdoc_verify_refinement.py", "--generated", sdoc_e,
                "--state", self.state, "--json-out", self.tmp / "ref.json",
                self.fix / "proposals.json")
        self.assertNotEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("FAIL: every MID field in generated SDoc "
                      "matches the scheme-v2 shape", r.stdout)
        self.assertIn("<empty>", r.stdout)
        self.assertIn("32 MIDs, 32 unique", r.stdout)

    @unittest.skipUnless(STRICTDOC.exists(),
                         "pinned StrictDoc (spike/.venv) not present")
    def test_reqif_flags_empty_mid(self):
        sdoc_e = self.empty_doc_mid_sdoc()
        expdir = self.tmp / "exp"
        r = subprocess.run(
            [str(STRICTDOC), "export", str(self.sdoc),
             "--formats", "reqif-sdoc", "--reqif-enable-mid",
             "--output-dir", str(expdir)], capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        r = run("strictdoc_verify_reqif.py", "--generated", sdoc_e,
                "--expectation", self.fix / "expectation.json",
                expdir / "reqif" / "output.reqif")
        self.assertNotEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("FAIL: every MID field in the generated SDoc "
                      "matches the scheme-v2 shape", r.stdout)
        self.assertIn("<empty>", r.stdout)


class TestEmptyMidFieldWP1(TmpBase):
    """The WP1 established run: 48 physical MID fields."""

    def test_refinement_flags_empty_mid_at_48(self):
        fix = FIX / "wp1"
        elements = self.tmp / "elements.json"
        shutil.copy(fix / "elements.json", elements)
        state = self.tmp / "state.json"
        out = self.tmp / "sdoc"
        # --bootstrap: stateless first generation over WP1 data
        # carrying FR-003's parts (fix package 7, F3).
        r = run("strictdoc_generate.py", "--elements", elements,
                "--grammar", TOOLS / "aidlc_grammar.sgra",
                "--out", out, "--state", state, "--bootstrap")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        approval = self.tmp / "approval.json"
        r = run("strictdoc_record_approval.py",
                "--elements", elements, "--state", state,
                "--intent", "test-intent",
                "--scope", "strictdoc-integration-extension-traceability",
                "--approver", "test", "--out", approval,
                fix / "proposals-run1.json")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        r = run("strictdoc_apply_proposals.py",
                "--elements", elements, "--state", state,
                "--approval", approval, "--intent", "test-intent",
                "--scope", "strictdoc-integration-extension-traceability",
                fix / "proposals-run1.json")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        r = run("strictdoc_generate.py", "--elements", elements,
                "--grammar", TOOLS / "aidlc_grammar.sgra",
                "--out", out, "--state", state)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(len(json.loads(state.read_text())["mids"]), 48)

        data = json.loads(state.read_text())
        doc_mid = next(v for k, v in data["mids"].items()
                       if k.startswith("doc|"))
        hit = False
        for path in out.glob("*.sdoc"):
            text = path.read_text()
            if f"MID: {doc_mid}" in text:
                path.write_text(text.replace(f"MID: {doc_mid}", "MID: "))
                hit = True
        assert hit, "document MID not found in generated SDoc"

        r = run("strictdoc_verify_refinement.py", "--generated", out,
                "--state", state, "--json-out", self.tmp / "ref.json",
                fix / "proposals-run1.json")
        self.assertNotEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("FAIL: every MID field in generated SDoc "
                      "matches the scheme-v2 shape", r.stdout)
        self.assertIn("<empty>", r.stdout)
        self.assertIn("48 MIDs, 48 unique", r.stdout)


if __name__ == "__main__":
    unittest.main()
