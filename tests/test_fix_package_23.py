"""Fix package 23 tests: the doctor's version match is exact and
its PATH route enumerates every candidate; the Construction
Step 4 amendment rule is the scoped comparison, stated verbatim.

Origin: Codex confirmation review of fix package 22, section 3
(claim 3 DISAGREE) and the section 1 note on Step 4 wording.

Doctor behaviour pinned here:
- a stand-in reporting `0.31.0-rc.1` is REJECTED on every route
  (STRICTDOC_BIN, PATH, project .venv, project venv): when it is
  the only candidate, the advisory fires. Fix package 22 matched
  the pinned string as a substring, so the hyphen after 0.31.0
  counted as a boundary and the prerelease passed everywhere;
- a stand-in printing `StrictDoc 0.30.0 (project expects 0.32.2)`
  is likewise rejected -- the pinned string merely mentioned in
  the output is not the reported version;
- the PATH route enumerates all PATH entries in order: with an
  executable 0.30.0 earlier on PATH and the real 0.32.2 later,
  the resolver reaches the 0.32.2 and stays silent; with the
  order reversed it also stays silent (first passing candidate
  wins); with only failing candidates on PATH the advisory
  fires after the whole route is exhausted.

Wording pinned here: the Construction stage text states the
scoped comparison rule (per-document inventories of the
already-baselined documents unchanged + scoped verification
against the unchanged frozen Inception file; whole-tree
top-level fields EXPECTED to change), and the old "Inception
fields identical" phrasing survives nowhere in the shipped
stage text, README or verifier texts.

Run: python3 -m unittest discover -s tests -v   (from the plugin root)
"""

import json
import os
import re
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

PLUGIN_ROOT = Path(__file__).resolve().parent.parent
REPO_ROOT = PLUGIN_ROOT.parent
TOOLS = PLUGIN_ROOT / "tools"
STRICTDOC = Path(os.environ.get(
    "STRICTDOC_BIN", REPO_ROOT / "spike" / ".venv" / "bin" / "strictdoc"))
BUN = shutil.which("bun")

RC_LINE = 'echo "strictdoc 0.31.0-rc.1"'
PAREN_LINE = 'echo "StrictDoc 0.30.0 (project expects 0.32.2)"'


@unittest.skipUnless(BUN, "bun not available")
@unittest.skipUnless(STRICTDOC.exists(),
                     "pinned StrictDoc (spike/.venv) not present")
class TestDoctorExactVersionAndPathEnumeration(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="strictdoc-doc23-"))
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)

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
        found = [c for c in checks if c["label"].startswith(
            "strictdoc CLI binary resolvable")]
        self.assertEqual(len(found), 1)
        return found[0]

    def stand_in(self, name, line):
        bin_dir = self.tmp / name
        bin_dir.mkdir(parents=True, exist_ok=True)
        script = bin_dir / "strictdoc"
        script.write_text(f"#!/bin/sh\n{line}\n")
        script.chmod(0o755)
        return script

    def version_stand_in(self, name, version):
        return self.stand_in(name, f'echo "strictdoc {version}"')

    def real_dir(self, name):
        bin_dir = self.tmp / name
        bin_dir.mkdir(parents=True, exist_ok=True)
        (bin_dir / "strictdoc").symlink_to(STRICTDOC)
        return bin_dir

    def assert_advisory(self, found):
        self.assertFalse(found["pass"], found)
        self.assertEqual(found["severity"], "advisory")

    # -- exact version match: the prerelease is rejected on
    #    every route when it is the only candidate -------------

    def test_prerelease_rejected_via_strictdoc_bin(self):
        script = self.stand_in("rc-bin", RC_LINE)
        self.assert_advisory(
            self.doctor({"STRICTDOC_BIN": str(script)}))

    def test_prerelease_rejected_via_path(self):
        script = self.stand_in("rc-path", RC_LINE)
        self.assert_advisory(self.doctor(
            {"PATH": f"{script.parent}:/usr/bin:/bin"}))

    def test_prerelease_rejected_via_project_venvs(self):
        for venv in (".venv", "venv"):
            script_dir = self.tmp / venv / "bin"
            script_dir.mkdir(parents=True)
            script = script_dir / "strictdoc"
            script.write_text(f"#!/bin/sh\n{RC_LINE}\n")
            script.chmod(0o755)
            self.assert_advisory(self.doctor({}))
            shutil.rmtree(self.tmp / venv)

    def test_mere_mention_of_pin_is_rejected(self):
        script = self.stand_in("paren", PAREN_LINE)
        self.assert_advisory(
            self.doctor({"STRICTDOC_BIN": str(script)}))
        self.assert_advisory(self.doctor(
            {"PATH": f"{script.parent}:/usr/bin:/bin"}))

    # -- PATH enumeration: every entry probed, in order --------

    def test_path_enumeration_reaches_later_real_binary(self):
        wrong = self.version_stand_in("early-wrong", "0.30.0")
        real = self.real_dir("later-real")
        found = self.doctor(
            {"PATH": f"{wrong.parent}:{real}:/usr/bin:/bin"})
        self.assertTrue(found["pass"], found)
        self.assertIn("PATH", found["label"])

    def test_path_first_passing_candidate_wins(self):
        real = self.real_dir("early-real")
        wrong = self.version_stand_in("later-wrong", "0.30.0")
        found = self.doctor(
            {"PATH": f"{real}:{wrong.parent}:/usr/bin:/bin"})
        self.assertTrue(found["pass"], found)
        self.assertIn("PATH", found["label"])

    def test_path_enumeration_exhausts_failing_candidates(self):
        wrong = self.version_stand_in("only-wrong", "0.30.0")
        rc = self.stand_in("only-rc", RC_LINE)
        self.assert_advisory(self.doctor(
            {"PATH": f"{wrong.parent}:{rc.parent}:/usr/bin:/bin"}))


class TestStep4ScopedComparisonWording(unittest.TestCase):
    def test_stage_text_states_the_scoped_rule(self):
        raw = (PLUGIN_ROOT / "stages" / "construction" /
               "strictdoc-integration-extension-construction-"
               "generation.md").read_text()
        stage = re.sub(r"\s+", " ", raw)
        self.assertIn("scoped comparison rule", stage)
        self.assertIn("per-document inventories of the "
                      "already-baselined documents", stage)
        self.assertIn("scoped verification against the unchanged "
                      "frozen Inception file", stage)
        for field in ("nodes_by_type", "relations_total",
                      "traceable_nodes"):
            self.assertIn(field, stage)
        self.assertIn("EXPECTED to change", stage)
        self.assertIn("Do not apply a literal top-level "
                      "comparison", stage)

    def test_old_identical_fields_phrasing_is_gone(self):
        shipped = [
            PLUGIN_ROOT / "stages" / "construction" /
            "strictdoc-integration-extension-construction-"
            "generation.md",
            PLUGIN_ROOT / "README.md",
            TOOLS / "strictdoc_verify_units.py",
            TOOLS / "strictdoc_verify_all.py",
        ]
        for path in shipped:
            text = path.read_text()
            self.assertNotIn("must come out identical", text,
                             str(path))
            self.assertNotIn("Inception fields re-derived "
                             "identically", text, str(path))
            self.assertNotIn("Inception fields must re-derive "
                             "identically", text, str(path))


if __name__ == "__main__":
    unittest.main()
