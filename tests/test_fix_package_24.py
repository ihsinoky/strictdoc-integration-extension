"""Fix package 24 tests: the doctor's probe identifies the
candidate's REPORTED version (first version-shaped token of the
`--version` stdout), and relative PATH entries (`.` and the
empty entry) are resolved to the process working directory
before probing.

Origin: Codex confirmation review of fix package 23, section 1
(claim 1 DISAGREE) and section 2 (claim 2 DISAGREE).

Doctor behaviour pinned here:
- a stand-in reporting `StrictDoc 0.31.0-rc.1 (stable release
  0.32.2 recommended)` is REJECTED on every route
  (STRICTDOC_BIN, PATH, project .venv, project venv): fix
  package 23's predicate accepted any exact pin token anywhere
  in the combined stdout+stderr, so the unrelated mention of
  the pin satisfied it even though the reported version was
  the RC -- presence, not identity;
- a stand-in that reports the RC on stdout and prints the pin
  only on stderr is likewise rejected -- stderr no longer
  counts toward the reported version;
- the genuine reported forms still pass: bare `0.32.2` and
  `StrictDoc 0.32.2`;
- with PATH [absolute dir holding 0.30.0, `.`] and the real
  0.32.2 in the working directory, the resolver probes the
  working-directory binary and stays silent; the same holds
  for an empty PATH entry in place of `.`. Fix package 23
  skipped the empty entry outright, and `join(".", ...)`
  collapsed to the bare name, whose spawn re-resolved through
  PATH and hit the first entry again, so neither form ever
  probed the working directory.

Run: python3 -m unittest discover -s tests -v   (from the plugin root)
"""

import json
import os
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

RC_MENTION_LINE = ('echo "StrictDoc 0.31.0-rc.1 '
                   '(stable release 0.32.2 recommended)"')
STDERR_PIN_LINES = ('echo "strictdoc 0.31.0-rc.1"\n'
                    'echo "0.32.2" >&2')


@unittest.skipUnless(BUN, "bun not available")
@unittest.skipUnless(STRICTDOC.exists(),
                     "pinned StrictDoc (spike/.venv) not present")
class TestDoctorReportedVersionAndRelativePath(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="strictdoc-doc24-"))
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

    def stand_in(self, name, lines):
        bin_dir = self.tmp / name
        bin_dir.mkdir(parents=True, exist_ok=True)
        script = bin_dir / "strictdoc"
        script.write_text(f"#!/bin/sh\n{lines}\n")
        script.chmod(0o755)
        return script

    def version_stand_in(self, name, version):
        return self.stand_in(name, f'echo "strictdoc {version}"')

    def real_in_cwd(self):
        (self.tmp / "strictdoc").symlink_to(STRICTDOC)

    def assert_advisory(self, found):
        self.assertFalse(found["pass"], found)
        self.assertEqual(found["severity"], "advisory")

    def assert_passes_via_path(self, found):
        self.assertTrue(found["pass"], found)
        self.assertIn("PATH", found["label"])

    # -- reported version: an RC that mentions the pin is
    #    rejected on every route ------------------------------

    def test_rc_with_pin_mention_rejected_via_strictdoc_bin(self):
        script = self.stand_in("rcm-bin", RC_MENTION_LINE)
        self.assert_advisory(
            self.doctor({"STRICTDOC_BIN": str(script)}))

    def test_rc_with_pin_mention_rejected_via_path(self):
        script = self.stand_in("rcm-path", RC_MENTION_LINE)
        self.assert_advisory(self.doctor(
            {"PATH": f"{script.parent}:/usr/bin:/bin"}))

    def test_rc_with_pin_mention_rejected_via_project_venvs(self):
        for venv in (".venv", "venv"):
            script_dir = self.tmp / venv / "bin"
            script_dir.mkdir(parents=True)
            script = script_dir / "strictdoc"
            script.write_text(f"#!/bin/sh\n{RC_MENTION_LINE}\n")
            script.chmod(0o755)
            self.assert_advisory(self.doctor({}))
            shutil.rmtree(self.tmp / venv)

    # -- reported version: the pin on stderr does not count ---

    def test_pin_only_on_stderr_rejected_via_strictdoc_bin(self):
        script = self.stand_in("stderr-bin", STDERR_PIN_LINES)
        self.assert_advisory(
            self.doctor({"STRICTDOC_BIN": str(script)}))

    def test_pin_only_on_stderr_rejected_via_path(self):
        script = self.stand_in("stderr-path", STDERR_PIN_LINES)
        self.assert_advisory(self.doctor(
            {"PATH": f"{script.parent}:/usr/bin:/bin"}))

    # -- reported version: the genuine forms still pass -------

    def test_genuine_reported_forms_pass(self):
        for name, line in (
                ("bare", 'echo "0.32.2"'),
                ("prefixed", 'echo "StrictDoc 0.32.2"')):
            script = self.stand_in(f"genuine-{name}", line)
            found = self.doctor({"STRICTDOC_BIN": str(script)})
            self.assertTrue(found["pass"], found)

    # -- relative PATH entries probe the working directory ----

    def test_dot_entry_probes_working_directory(self):
        wrong = self.version_stand_in("early-wrong", "0.30.0")
        self.real_in_cwd()
        found = self.doctor(
            {"PATH": f"{wrong.parent}:.:/usr/bin:/bin"})
        self.assert_passes_via_path(found)

    def test_empty_entry_probes_working_directory(self):
        wrong = self.version_stand_in("early-wrong", "0.30.0")
        self.real_in_cwd()
        found = self.doctor(
            {"PATH": f"{wrong.parent}::/usr/bin:/bin"})
        self.assert_passes_via_path(found)


if __name__ == "__main__":
    unittest.main()
