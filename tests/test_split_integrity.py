"""Split-integrity tests for the packaged strictdoc tools.

Drives the shipped tools (strictdoc-integration-extension/tools/*.py) on copies of the WP1
fixture and checks the guards the Codex cross-model review of WP1
required: an established split must not be deletable through element
data (omitting its parts is carried from the state record, per the
WP2 review's Medium finding; removing the parent element refuses),
an established child's content must not be rewritable under its UID,
a partial change of a split must be refused, regeneration must be
byte-identical, and a legacy (stage-1/WP1) state file must migrate
to content-hashed protection on first use.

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
NODE_TAGS = ("[REQUIREMENT]", "[DESIGN_ELEMENT]", "[VERIFICATION]", "[TEXT]")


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


class EstablishedSplitBase(unittest.TestCase):
    """Establish the WP1 run-1 state in a temp dir."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="strictdoc-test-"))
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.elements = self.tmp / "elements.json"
        shutil.copy(FIX / "wp1" / "elements.json", self.elements)
        self.proposals = FIX / "wp1" / "proposals-run1.json"
        self.state = self.tmp / "state.json"
        self.out = self.tmp / "sdoc"

    def generate(self, elements=None):
        # --bootstrap: first generation is the stage-1 bootstrap
        # over WP1 data carrying FR-003's parts (fix package 7, F3:
        # bootstrap minting requires the explicit flag; inert once
        # a state exists).
        return run("strictdoc_generate.py",
                   "--elements", elements or self.elements,
                   "--grammar", TOOLS / "aidlc_grammar.sgra",
                   "--out", self.out, "--state", self.state,
                   "--bootstrap")

    def establish(self):
        r = self.generate()
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(count_nodes(self.out), 30)
        approval = self.tmp / "approval.json"
        r = run("strictdoc_record_approval.py",
                "--elements", self.elements, "--state", self.state,
                "--intent", "test-intent", "--scope", "strictdoc-integration-extension-traceability",
                "--approver", "test-po", "--out", approval, self.proposals)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        r = run("strictdoc_apply_proposals.py",
                "--elements", self.elements, "--state", self.state,
                "--approval", approval, "--intent", "test-intent",
                "--scope", "strictdoc-integration-extension-traceability", self.proposals)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        r = self.generate()
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(count_nodes(self.out), 38)
        state = json.loads(self.state.read_text())
        self.assertEqual(len(state["mids"]), 48)
        self.assertEqual(len(state["splits"]), 4)
        self.assertIn("child_content", state)

    def edit_elements(self, fn):
        data = json.loads(self.elements.read_text())
        fn(data)
        path = self.tmp / "elements-edited.json"
        path.write_text(json.dumps(data, indent=2))
        return path


class TestSplitIntegrity(EstablishedSplitBase):

    def test_establish_baseline(self):
        self.establish()

    def test_split_parts_omission_carried_not_deleted(self):
        """Fresh-slice semantics (Codex WP2 review, Medium; behaviour
        changed by the approval/carry fix package): omitting an
        established split's parts from the element data no longer
        deletes the split and no longer refuses — the generator
        carries the parts recorded in the state, and the established
        nodes stay in the output. This supersedes the pre-carry
        expectation that omission refuses. Deleting an established
        split remains impossible through element data: it takes a
        deliberate state amendment. Content changes and partial
        child lists still refuse (tests below), and removing the
        parent element itself still refuses (next test)."""
        self.establish()

        def drop_parts(data):
            for el in data["elements"]:
                if el["uid"] == "FR-005":
                    el.pop("parts", None)
        edited = self.edit_elements(drop_parts)
        r = self.generate(elements=edited)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("carried established parts for FR-005", r.stdout)
        self.assertEqual(count_nodes(self.out), 38)

    def test_parent_removal_refused(self):
        self.establish()

        def drop_parent(data):
            data["elements"] = [el for el in data["elements"]
                                if el["uid"] != "FR-005"]
        edited = self.edit_elements(drop_parent)
        r = self.generate(elements=edited)
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("FR-005", r.stdout + r.stderr)
        self.assertIn("no longer exists", r.stdout + r.stderr)

    def test_child_content_rewrite_refused(self):
        self.establish()

        def rewrite(data):
            for el in data["elements"]:
                for part in el.get("parts", []):
                    if part["uid"] == "FR-005.1":
                        part["statement"] = "Silently rewritten content."
        edited = self.edit_elements(rewrite)
        r = self.generate(elements=edited)
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("FR-005.1", r.stdout + r.stderr)
        self.assertIn("content", r.stdout + r.stderr)

    def test_partial_split_change_refused(self):
        self.establish()

        def truncate(data):
            for el in data["elements"]:
                if el["uid"] == "FR-005":
                    el["parts"] = el["parts"][:2]
        edited = self.edit_elements(truncate)
        r = self.generate(elements=edited)
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("FR-005", r.stdout + r.stderr)

    def test_regeneration_byte_identical(self):
        self.establish()
        before = {f.name: f.read_bytes() for f in self.out.glob("*.sdoc")}
        state_before = self.state.read_bytes()
        r = self.generate()
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        after = {f.name: f.read_bytes() for f in self.out.glob("*.sdoc")}
        self.assertEqual(before, after)
        self.assertEqual(state_before, self.state.read_bytes())

    def test_apply_rejects_content_rewrite_proposal(self):
        self.establish()
        proposals = json.loads(self.proposals.read_text())
        for d in proposals["decisions"]:
            if d["parent"] == "FR-005":
                d["action"] = "split"
                d["parts"][0]["statement"] = "Rewritten via proposal."
        tampered = self.tmp / "proposals-tampered.json"
        tampered.write_text(json.dumps(proposals, indent=2))
        r = run("strictdoc_apply_proposals.py",
                "--elements", self.elements, "--state", self.state,
                "--dry-run", tampered)
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("FR-005.1", r.stdout + r.stderr)


class TestLegacyStateMigration(unittest.TestCase):
    """A stage-1 state (MIDs + splits, no content hashes) must gain
    hash protection on first packaged-generator run, then enforce it."""

    def test_legacy_migration_then_enforcement(self):
        tmp = Path(tempfile.mkdtemp(prefix="strictdoc-legacy-"))
        self.addCleanup(shutil.rmtree, tmp, ignore_errors=True)
        elements = tmp / "elements.json"
        shutil.copy(FIX / "wp1" / "elements.json", elements)
        state = tmp / "state.json"
        shutil.copy(FIX / "blind" / "state-stage1.json", state)
        out = tmp / "sdoc"

        def gen(els):
            return run("strictdoc_generate.py", "--elements", els,
                       "--grammar", TOOLS / "aidlc_grammar.sgra",
                       "--out", out, "--state", state)

        r = gen(elements)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("legacy state", r.stdout)
        migrated = json.loads(state.read_text())
        self.assertIn("FR-003.1", migrated["child_content"])

        data = json.loads(elements.read_text())
        for el in data["elements"]:
            for part in el.get("parts", []):
                if part["uid"] == "FR-003.1":
                    part["title"] = "Rewritten title"
        edited = tmp / "elements-edited.json"
        edited.write_text(json.dumps(data, indent=2))
        r = gen(edited)
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("FR-003.1", r.stdout + r.stderr)


if __name__ == "__main__":
    unittest.main()
