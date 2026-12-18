"""Fix package 25 tests: the doctor's reported version is the
first word of the `--version` stdout that FULLY matches the
Semantic Versioning 2.0.0 grammar -- prerelease and build
metadata together allowed -- and it must equal the pin
exactly.

Origin: Codex confirmation review of fix package 24, section 1
(claim 1 DISAGREE).

Doctor behaviour pinned here:
- a stand-in reporting `StrictDoc 0.31.0-rc.1+local (stable
  release 0.32.2 recommended)` is REJECTED on every route
  (STRICTDOC_BIN, PATH, project .venv, project venv): fix
  package 24's version-shaped pattern allowed at most one
  suffix, so the combined prerelease+build token matched
  nothing, the scan moved on, and the later clean `0.31.0`
  mention was picked as the reported version -- the false
  pass returned whenever the reported RC carried build
  metadata;
- the combined-suffix token without the later mention
  (`StrictDoc 0.31.0-rc.1+local` alone) is likewise rejected,
  as is `0.31.0-rc.1+local` when it is the only version word
  in the output: both fully match the SemVer grammar, so they
  ARE the reported version, and they are not the pin;
- `0.31.0+local` as the reported version remains a rejection
  (exact equality with the pin, as settled in the fix package
  23 review): build metadata makes it a different version
  string, not the pin;
- the genuine forms still pass, including the pin followed
  by later noise lines: the first fully-matching word wins,
  so a combined-suffix RC mentioned after the pin does not
  displace it.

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

RC_BUILD_MENTION_LINE = ('echo "StrictDoc 0.31.0-rc.1+local '
                         '(stable release 0.32.2 recommended)"')
RC_BUILD_ALONE_LINE = 'echo "StrictDoc 0.31.0-rc.1+local"'
RC_BUILD_BARE_LINE = 'echo "0.31.0-rc.1+local"'
BUILD_ONLY_LINE = 'echo "strictdoc 0.31.0+local"'
PIN_THEN_NOISE_LINES = ('echo "0.32.2"\n'
                        'echo "strictdoc 0.31.0-rc.1+local '
                        'also available"')


@unittest.skipUnless(BUN, "bun not available")
@unittest.skipUnless(STRICTDOC.exists(),
                     "pinned StrictDoc (spike/.venv) not present")
class TestDoctorCombinedSuffixVersions(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="strictdoc-doc25-"))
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

    def assert_advisory(self, found):
        self.assertFalse(found["pass"], found)
        self.assertEqual(found["severity"], "advisory")

    def assert_rejected_on_bin_and_path(self, name, lines):
        script = self.stand_in(f"{name}-bin", lines)
        self.assert_advisory(
            self.doctor({"STRICTDOC_BIN": str(script)}))
        script = self.stand_in(f"{name}-path", lines)
        self.assert_advisory(self.doctor(
            {"PATH": f"{script.parent}:/usr/bin:/bin"}))

    # -- the reviewer's exact failing string: rejected on
    #    every route ------------------------------------------

    def test_rc_build_with_pin_mention_rejected_via_strictdoc_bin(self):
        script = self.stand_in("rcb-bin", RC_BUILD_MENTION_LINE)
        self.assert_advisory(
            self.doctor({"STRICTDOC_BIN": str(script)}))

    def test_rc_build_with_pin_mention_rejected_via_path(self):
        script = self.stand_in("rcb-path", RC_BUILD_MENTION_LINE)
        self.assert_advisory(self.doctor(
            {"PATH": f"{script.parent}:/usr/bin:/bin"}))

    def test_rc_build_with_pin_mention_rejected_via_project_venvs(self):
        for venv in (".venv", "venv"):
            script_dir = self.tmp / venv / "bin"
            script_dir.mkdir(parents=True)
            script = script_dir / "strictdoc"
            script.write_text(
                f"#!/bin/sh\n{RC_BUILD_MENTION_LINE}\n")
            script.chmod(0o755)
            self.assert_advisory(self.doctor({}))
            shutil.rmtree(self.tmp / venv)

    # -- the combined-suffix token is the reported version,
    #    with or without a later pin mention ------------------

    def test_rc_build_alone_rejected(self):
        self.assert_rejected_on_bin_and_path(
            "rcb-alone", RC_BUILD_ALONE_LINE)

    def test_rc_build_only_version_word_rejected(self):
        self.assert_rejected_on_bin_and_path(
            "rcb-bare", RC_BUILD_BARE_LINE)

    # -- build metadata alone also breaks exact equality ------

    def test_build_metadata_only_rejected(self):
        self.assert_rejected_on_bin_and_path(
            "build-only", BUILD_ONLY_LINE)

    # -- the pin still wins when it is reported first ---------

    def test_pin_followed_by_combined_suffix_noise_passes(self):
        script = self.stand_in("pin-noise", PIN_THEN_NOISE_LINES)
        found = self.doctor({"STRICTDOC_BIN": str(script)})
        self.assertTrue(found["pass"], found)


if __name__ == "__main__":
    unittest.main()
