"""Review-fix package 3 tests (docs/design/review-fixes-3.md).

Closes the two findings of the Codex review of the fix packages
and WP4 (docs/reviews/fixes-and-doors-review-codex.md):

- High (WP2, partially open): after an approved apply journalled a
  new split, editing a journalled child's content in the element
  data and generating SUCCEEDED -- the edited content was
  established as if approved. The generator now compares journalled
  splits' parts against the parts recorded at apply time, exactly
  as it does for established splits, and refuses before writing.
- Medium (WP4): the DOORS exporter silently replaced a valid
  multiline SDoc statement with the literal `>>>` marker in both
  JSON and CSV. The exporter's parser now captures the full
  multiline value (>>> ... <<<), so both formats carry the complete
  statement; single-line behaviour is unchanged.

Run: python3 -m unittest discover -s tests -v   (from the plugin root)
"""

import csv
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
NODE_TAGS = ("[REQUIREMENT]", "[DESIGN_ELEMENT]", "[VERIFICATION]", "[TEXT]")
INTENT = "intent-fix3-test"
SCOPE = "strictdoc-integration-extension-traceability"


def run(tool, *args):
    return subprocess.run(
        [sys.executable, str(TOOLS / tool), *map(str, args)],
        capture_output=True, text=True)


def count_nodes(outdir):
    n = 0
    for f in Path(outdir).glob("*.sdoc"):
        for line in f.read_text().splitlines():
            if line.strip() in NODE_TAGS:
                n += 1
    return n


class TestJournalledContentGuard(unittest.TestCase):
    """The review's exact scenario: baseline, record approval,
    apply (split journalled, not yet established), then edit one
    journalled child's statement in the element data and generate."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="strictdoc-fix3a-"))
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.elements = self.tmp / "elements.json"
        shutil.copy(FIX / "wp1" / "elements.json", self.elements)
        self.proposals = FIX / "wp1" / "proposals-run1.json"
        self.state = self.tmp / "state.json"
        self.out = self.tmp / "sdoc"

    def generate(self, out=None):
        # --bootstrap: the first generation is the stage-1
        # bootstrap over WP1 data carrying FR-003's parts (fix
        # package 7, F3; inert once a state exists).
        return run("strictdoc_generate.py",
                   "--elements", self.elements,
                   "--grammar", TOOLS / "aidlc_grammar.sgra",
                   "--out", out or self.out, "--state", self.state,
                   "--bootstrap")

    def apply_approved(self):
        r = self.generate()
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        r = run("strictdoc_record_approval.py",
                "--elements", self.elements, "--state", self.state,
                "--intent", INTENT, "--scope", SCOPE,
                "--approver", "po.test", "--out", self.tmp / "approval.json",
                self.proposals)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        r = run("strictdoc_apply_proposals.py",
                "--elements", self.elements, "--state", self.state,
                "--approval", self.tmp / "approval.json",
                "--intent", INTENT, "--scope", SCOPE, self.proposals)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        state = json.loads(self.state.read_text())
        self.assertEqual(len(state["applied"]), 1)
        self.assertNotIn("FR-005", state.get("splits", {}),
                         "the split must be journalled, not yet established")

    def edit_child(self, parent="FR-005", child_index=0,
                   statement="Edited after approval: a different obligation."):
        data = json.loads(self.elements.read_text())
        for el in data["elements"]:
            if el["uid"] == parent:
                el["parts"][child_index]["statement"] = statement
        self.elements.write_text(json.dumps(data, indent=2))

    def test_edited_journalled_child_refused_before_writing(self):
        self.apply_approved()
        applied_bytes = self.elements.read_bytes()
        state_bytes = self.state.read_bytes()
        self.edit_child()
        out = self.tmp / "sdoc-edited"
        r = self.generate(out=out)
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("journalled split of FR-005", r.stdout)
        self.assertIn("recorded at apply time", r.stdout)
        # Nothing written: no SDoc output, state byte-identical.
        self.assertEqual(list(out.glob("*.sdoc")), [])
        self.assertEqual(self.state.read_bytes(), state_bytes)
        # Restoring the applied element data generates cleanly and
        # establishes exactly the approved content.
        self.elements.write_bytes(applied_bytes)
        r = self.generate()
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(count_nodes(self.out), 38)
        text = (self.out / "requirements.sdoc").read_text()
        self.assertNotIn("Edited after approval", text)

    def test_unaltered_journalled_split_generates_byte_identical(self):
        """The guard must not disturb the legitimate flow: apply,
        generate, regenerate -- byte-identical SDoc and state."""
        self.apply_approved()
        r = self.generate()
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(count_nodes(self.out), 38)
        first = {f.name: f.read_bytes() for f in self.out.glob("*.sdoc")}
        state_first = self.state.read_bytes()
        out2 = self.tmp / "sdoc-again"
        r = self.generate(out=out2)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        second = {f.name: f.read_bytes() for f in out2.glob("*.sdoc")}
        self.assertEqual(first, second)
        self.assertEqual(self.state.read_bytes(), state_first)


MULTILINE = (">>>\n"
             "The logger shall record one sample when the interval elapses.\n"
             "\n"
             "The sample shall carry a timestamp taken at acquisition.\n"
             "<<<")
MULTILINE_TEXT = ("The logger shall record one sample when the interval elapses.\n"
                  "\n"
                  "The sample shall carry a timestamp taken at acquisition.")
SINGLE_LINE = "The logger shall store each sample in non-volatile memory."


class TestMultilineDoorsExport(unittest.TestCase):

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="strictdoc-fix3b-"))
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        elements = {
            "documents": [{"file": "requirements.sdoc",
                           "title": "ML Requirements", "uid": "DOC-REQ"}],
            "elements": [
                {"uid": "FR-001", "type": "REQUIREMENT", "category": "FR",
                 "doc": "DOC-REQ", "section": "Functional Requirements",
                 "artifact": "requirements-analysis.md",
                 "title": "Multiline statement element",
                 "statement": MULTILINE, "parents": []},
                {"uid": "FR-002", "type": "REQUIREMENT", "category": "FR",
                 "doc": "DOC-REQ", "section": "Functional Requirements",
                 "artifact": "requirements-analysis.md",
                 "title": "Single line element",
                 "statement": SINGLE_LINE,
                 "parents": [{"uid": "FR-001", "role": "Refines"}]},
            ],
        }
        self.elements = self.tmp / "elements.json"
        self.elements.write_text(json.dumps(elements, indent=2))
        self.state = self.tmp / "state.json"
        self.sdoc = self.tmp / "sdoc"
        r = run("strictdoc_generate.py",
                "--elements", self.elements,
                "--grammar", TOOLS / "aidlc_grammar.sgra",
                "--out", self.sdoc, "--state", self.state)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.out = self.tmp / "doors"
        r = run("strictdoc_doors_export.py",
                "--sdoc-dir", self.sdoc, "--state", self.state,
                "--out", self.out)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)

    def test_json_carries_full_multiline_statement(self):
        inventory = json.loads((self.out / "doors-exchange.json").read_text())
        by_uid = {e["uid"]: e for e in inventory["elements"]}
        self.assertEqual(by_uid["FR-001"]["statement"], MULTILINE_TEXT)
        self.assertNotIn(">>>", by_uid["FR-001"]["statement"])
        self.assertEqual(by_uid["FR-002"]["statement"], SINGLE_LINE)

    def test_csv_carries_full_multiline_statement(self):
        with (self.out / "requirements.csv").open(newline="") as fh:
            rows = {row["StrictDoc UID"]: row for row in csv.DictReader(fh)}
        self.assertEqual(rows["FR-001"]["Object Text"], MULTILINE_TEXT)
        self.assertEqual(rows["FR-002"]["Object Text"], SINGLE_LINE)


if __name__ == "__main__":
    unittest.main()
