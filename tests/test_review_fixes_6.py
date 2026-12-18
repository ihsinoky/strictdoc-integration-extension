"""Fix package 6 tests: the three residuals of the Codex
re-review of fix package 5 (docs/reviews/fixes-5-review-codex.md,
section 1). Design record: docs/design/review-fixes-6.md.

Pinned here:
- a sub-report containing invalid UTF-8 (byte 0xff) from either
  file-based child is an unusable report -> section failure with
  a FRESH failure verdict (report loading previously caught JSON
  syntax and I/O errors but not UnicodeDecodeError, which killed
  the wrapper before verdict publication and left a seeded stale
  passing verdict byte-identical);
- verdict publication is unconditional once input refusal is
  past: a child writing invalid UTF-8 to STDOUT raises inside the
  wrapper's own subprocess handling, and the run still writes a
  fresh failure verdict (and a failure-shaped refinement report)
  before exiting non-zero;
- a REJECTED refinement report never remains at --out-refinement:
  the wrapper replaces it with a failure-shaped report, and the
  shipped refinement sensor reads that artefact as a non-pass.
  All three shipped sensors treat a malformed report (missing
  required fields, e.g. {}) as a non-pass WITH findings, never a
  silent pass with zero findings;
- the ReqIF known-amended exception keeps its positive-check
  requirement: a ReqIF child printing ONLY the amended relation-ID
  FAIL line and exiting 1 fails the section (zero passing checks
  after filtering), while a substantive run (passes + the amended
  line) still passes with the item recorded as known_amended.

Run: python3 -m unittest discover -s tests -v   (from the plugin root)
"""

import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

PLUGIN_ROOT = Path(__file__).resolve().parent.parent
TOOLS = PLUGIN_ROOT / "tools"
FIX = PLUGIN_ROOT / "tests" / "fixtures"
BUN = shutil.which("bun")

STALE = json.dumps({"tool": "strictdoc-verify", "pass": True,
                    "integrity_failures": [], "marker": "STALE"}) + "\n"

PASSING_REFINEMENT = (
    "import json, sys\n"
    "out = sys.argv[sys.argv.index('--json-out') + 1]\n"
    "open(out, 'w').write(json.dumps({'tool': 'stub', 'checks_total': 1,"
    " 'checks_fail': 0, 'failures': [], 'proposed_children': 0,"
    " 'followups': []}) + '\\n')\n")

FF_AGGREGATION = (
    "import sys\n"
    "out = sys.argv[sys.argv.index('--out') + 1]\n"
    "open(out, 'wb').write(b'\\xff')\n")
FF_REFINEMENT = (
    "import sys\n"
    "out = sys.argv[sys.argv.index('--json-out') + 1]\n"
    "open(out, 'wb').write(b'\\xff')\n")
EMPTY_REFINEMENT = (
    "import sys\n"
    "out = sys.argv[sys.argv.index('--json-out') + 1]\n"
    "open(out, 'w').write('{}\\n')\n")
STDOUT_GARBAGE_SDOC = (
    "import sys\n"
    "sys.stdout.buffer.write(b'\\xff\\xfe binary garbage\\n')\n"
    "sys.stdout.flush()\n")
AMENDED_ONLY_REQIF = (
    "print('FAIL: SPEC-RELATION IDENTIFIER set stable across two exports (probe)')\n"
    "import sys\nsys.exit(1)\n")
SUBSTANTIVE_REQIF = (
    "print('PASS: probe check one')\n"
    "print('PASS: probe check two')\n"
    "print('FAIL: SPEC-RELATION IDENTIFIER set stable across two exports (probe)')\n"
    "import sys\nsys.exit(1)\n")


def run(tool, *args):
    return subprocess.run(
        [sys.executable, str(TOOLS / tool), *map(str, args)],
        capture_output=True, text=True)


def run_sensor(script, path):
    r = subprocess.run(
        [BUN, "run", str(TOOLS / script), "--output-path", str(path)],
        capture_output=True, text=True)
    assert r.returncode == 0, (script, r.stdout, r.stderr)
    return json.loads(r.stdout)


def generate(tmp, elements):
    state = tmp / "state.json"
    out = tmp / "sdoc"
    r = run("strictdoc_generate.py", "--elements", elements,
            "--grammar", TOOLS / "aidlc_grammar.sgra",
            "--out", out, "--state", state)
    assert r.returncode == 0, r.stdout + r.stderr
    return state, out


class VerifyAllBase(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="strictdoc-fix6-"))
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.fix = FIX / "clean"
        self.state, self.sdoc = generate(self.tmp, self.fix / "elements.json")
        self.gen_check = self.tmp / "strictdoc-generation-check.json"
        self.ref_check = self.tmp / "strictdoc-refinement-check.json"

    def verify_all(self, stub=None, with_reqif=False):
        tools = self.tmp / "tools-copy"
        if tools.exists():
            shutil.rmtree(tools)
        shutil.copytree(TOOLS, tools,
                        ignore=shutil.ignore_patterns("__pycache__"))
        if stub:
            script, body = stub
            (tools / script).write_text(body)
        self.gen_check.write_text(STALE)  # stale passing verdict
        if self.ref_check.exists():
            self.ref_check.unlink()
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
        return subprocess.run(argv, capture_output=True, text=True)

    def assert_fresh_failure(self, r, needle):
        self.assertNotEqual(r.returncode, 0, r.stdout + r.stderr)
        content = self.gen_check.read_text()
        self.assertNotEqual(content, STALE,
                            "the stale passing verdict survived the run")
        check = json.loads(content)
        self.assertFalse(check["pass"], check)
        self.assertTrue(
            any(needle in f for f in check["integrity_failures"]),
            check["integrity_failures"])
        return check

    def assert_refinement_artefact_is_failure(self):
        report = json.loads(self.ref_check.read_text())
        self.assertEqual(report["tool"], "strictdoc-verify-refinement")
        self.assertEqual(report["checks_fail"], 1, report)
        self.assertEqual(len(report["failures"]), 1, report)
        self.assertIn("verify_refinement", report["failures"][0])


class TestInvalidUtf8Reports(VerifyAllBase):
    """Residual 1: invalid UTF-8 in a file-based sub-report is an
    unusable report -> section failure, fresh verdict, no escape."""

    def test_aggregation_report_invalid_utf8(self):
        r = self.verify_all(stub=("strictdoc_aggregate.py", FF_AGGREGATION))
        self.assertNotIn("Traceback", r.stderr, r.stdout + r.stderr)
        self.assert_fresh_failure(r, "aggregate")

    def test_refinement_report_invalid_utf8(self):
        r = self.verify_all(
            stub=("strictdoc_verify_refinement.py", FF_REFINEMENT))
        self.assertNotIn("Traceback", r.stderr, r.stdout + r.stderr)
        self.assert_fresh_failure(r, "verify_refinement")
        self.assert_refinement_artefact_is_failure()

    def test_child_stdout_invalid_utf8_still_publishes_verdict(self):
        # The decode error now happens inside the wrapper itself
        # (subprocess text decoding): the verdict guarantee must
        # still publish a FRESH failure verdict.
        r = self.verify_all(
            stub=("strictdoc_verify_sdoc.py", STDOUT_GARBAGE_SDOC))
        self.assertNotIn("Traceback", r.stderr, r.stdout + r.stderr)
        self.assert_fresh_failure(r, "verify_all")
        self.assert_refinement_artefact_is_failure()


@unittest.skipUnless(BUN, "bun not available for sensor invocation")
class TestRejectedRefinementArtefact(VerifyAllBase):
    """Residual 2 (wrapper side): a rejected refinement report is
    replaced at --out-refinement by a failure-shaped report, and
    the shipped sensor agrees with the generation verdict."""

    def assert_rejected(self, body):
        r = self.verify_all(stub=("strictdoc_verify_refinement.py", body))
        self.assert_fresh_failure(r, "verify_refinement")
        self.assert_refinement_artefact_is_failure()
        result = run_sensor("aidlc-sensor-strictdoc-refinement.ts",
                            self.ref_check)
        self.assertFalse(result["pass"], result)
        self.assertGreaterEqual(result["findings_count"], 1, result)

    def test_passing_report_then_exit1(self):
        self.assert_rejected(PASSING_REFINEMENT + "sys.exit(1)\n")

    def test_passing_report_then_crash(self):
        body = (PASSING_REFINEMENT
                + "print('Traceback (most recent call last):', file=sys.stderr)\n"
                + "print('RuntimeError: injected', file=sys.stderr)\n"
                + "sys.exit(1)\n")
        self.assert_rejected(body)

    def test_empty_object_report(self):
        self.assert_rejected(EMPTY_REFINEMENT)

    def test_genuine_run_keeps_genuine_report_and_sensor_passes(self):
        r = self.verify_all()
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        report = json.loads(self.ref_check.read_text())
        self.assertEqual(report["checks_fail"], 0, report)
        self.assertGreater(report["checks_total"], 1, report)
        result = run_sensor("aidlc-sensor-strictdoc-refinement.ts",
                            self.ref_check)
        self.assertTrue(result["pass"], result)
        self.assertEqual(result["findings_count"], 0, result)


@unittest.skipUnless(BUN, "bun not available for sensor invocation")
class TestSensorMalformedReports(unittest.TestCase):
    """Residual 2 (sensor side): every shipped sensor treats a
    malformed report as a non-pass WITH findings."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="strictdoc-fix6-sensor-"))
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)

    def write(self, name, text):
        path = self.tmp / name
        path.write_text(text)
        return path

    def test_refinement_sensor_empty_object(self):
        path = self.write("strictdoc-refinement-check.json", "{}\n")
        result = run_sensor("aidlc-sensor-strictdoc-refinement.ts", path)
        self.assertFalse(result["pass"], result)
        self.assertGreaterEqual(result["findings_count"], 1, result)
        self.assertTrue(
            any("malformed" in f for f in result["failures"]), result)

    def test_refinement_sensor_non_object(self):
        for text in ("[]\n", "null\n"):
            path = self.write("strictdoc-refinement-check.json", text)
            result = run_sensor("aidlc-sensor-strictdoc-refinement.ts", path)
            self.assertFalse(result["pass"], (text, result))
            self.assertGreaterEqual(result["findings_count"], 1, result)

    def test_generation_sensor_empty_object(self):
        path = self.write("strictdoc-generation-check.json", "{}\n")
        result = run_sensor("aidlc-sensor-strictdoc-generation.ts", path)
        self.assertFalse(result["pass"], result)
        self.assertGreaterEqual(result["findings_count"], 1, result)
        self.assertTrue(
            any("malformed" in f for f in result["integrity_failures"]),
            result)

    def test_proposals_sensor_empty_object(self):
        path = self.write("strictdoc-proposals-check.json", "{}\n")
        result = run_sensor("aidlc-sensor-strictdoc-proposals.ts", path)
        self.assertFalse(result["pass"], result)
        self.assertGreaterEqual(result["findings_count"], 1, result)
        self.assertTrue(
            any("malformed" in f for f in result["invalid_items"]), result)

    def test_proposals_sensor_valid_without_errors_is_malformed(self):
        path = self.write("strictdoc-proposals-check.json",
                          json.dumps({"valid": True}) + "\n")
        result = run_sensor("aidlc-sensor-strictdoc-proposals.ts", path)
        self.assertFalse(result["pass"], result)
        self.assertTrue(
            any("malformed" in f for f in result["invalid_items"]), result)

    def test_sensors_still_pass_genuine_shapes(self):
        cases = (
            ("aidlc-sensor-strictdoc-refinement.ts",
             "strictdoc-refinement-check.json",
             {"tool": "strictdoc-verify-refinement", "checks_total": 1,
              "checks_fail": 0, "failures": [], "proposed_children": 0,
              "followups": []}),
            ("aidlc-sensor-strictdoc-generation.ts",
             "strictdoc-generation-check.json",
             {"tool": "strictdoc-verify", "pass": True,
              "integrity_failures": [], "unfulfilled": [],
              "scope_differences": [], "known_amended": [],
              "counts": {}, "subtools": {}}),
            ("aidlc-sensor-strictdoc-proposals.ts",
             "strictdoc-proposals-check.json",
             {"tool": "strictdoc-apply-proposals", "mode": "dry-run",
              "valid": True, "errors": [], "proposed_splits": [],
              "flagged": []}),
        )
        for script, name, payload in cases:
            path = self.write(name, json.dumps(payload) + "\n")
            result = run_sensor(script, path)
            self.assertTrue(result["pass"], (script, result))
            self.assertEqual(result["findings_count"], 0, (script, result))

    def test_sensors_still_report_genuine_findings(self):
        path = self.write(
            "strictdoc-refinement-check.json",
            json.dumps({"failures": ["a real failure"], "followups": []})
            + "\n")
        result = run_sensor("aidlc-sensor-strictdoc-refinement.ts", path)
        self.assertFalse(result["pass"], result)
        self.assertEqual(result["failures"], ["a real failure"], result)


class TestReqifAmendedPositiveCheck(VerifyAllBase):
    """Residual 3: after amended filtering, a ReqIF section passes
    only with at least one passing check."""

    def test_amended_exception_only_run_fails(self):
        r = self.verify_all(stub=("strictdoc_verify_reqif.py",
                                   AMENDED_ONLY_REQIF),
                            with_reqif=True)
        check = self.assert_fresh_failure(r, "verify_reqif")
        self.assertEqual(
            check["subtools"]["verify_reqif"]["checks_pass"], 0, check)
        self.assertEqual(
            check["subtools"]["verify_reqif"]["known_amended_fail"], 1,
            check)
        self.assertEqual(len(check["known_amended"]), 1, check)

    def test_substantive_run_with_amended_line_still_passes(self):
        r = self.verify_all(stub=("strictdoc_verify_reqif.py",
                                   SUBSTANTIVE_REQIF),
                            with_reqif=True)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        check = json.loads(self.gen_check.read_text())
        self.assertTrue(check["pass"], check)
        self.assertEqual(
            check["subtools"]["verify_reqif"]["checks_pass"], 2, check)
        self.assertEqual(
            check["subtools"]["verify_reqif"]["known_amended_fail"], 1,
            check)
        self.assertEqual(len(check["known_amended"]), 1, check)
        self.assertEqual(
            check["known_amended"][0]["check"],
            "SPEC-RELATION IDENTIFIER set stable across two exports",
            check)


if __name__ == "__main__":
    unittest.main()
