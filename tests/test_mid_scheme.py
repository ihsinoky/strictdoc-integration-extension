"""MID scheme v2 tests (PO decision 2026-11-22; docs/design/
mid-scheme-change.md).

Scheme v1 minted MIDs as a bare md5 hex digest (32 chars). A digest
can start with a digit, but a ReqIF IDENTIFIER is an XML ID (NCName)
and cannot: XSD validation of the standard fixture export reported
10 pattern errors (4 on digit-leading MIDs, 6 on references to
them), raw and post-processed alike. Scheme v2 renders the SAME
digest with an "M" prefix: fixed length 33, always letter-leading,
same derivation inputs, same collision behaviour.

These tests pin:
- every minted MID matches ^M[0-9a-f]{32}$, is unique, and
  regeneration under the scheme stays byte-identical;
- the MIDs are actually exercised as ReqIF IDENTIFIERs in an export
  (a zero XSD error count on an export that contains them is the
  evidence, not the string shape alone) — the full XSD assertions
  live in test_merge_and_postprocess.py;
- a state file holding v1 MIDs is refused explicitly by the
  generator (message names the scheme change; state bytes and
  output untouched), never silently mixed or re-minted.

Run: python3 -m unittest discover -s tests -v   (from the plugin root)
"""

import json
import os
import re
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
NEW_MID = re.compile(r"^M[0-9a-f]{32}$")


def run(tool, *args):
    return subprocess.run(
        [sys.executable, str(TOOLS / tool), *map(str, args)],
        capture_output=True, text=True)


class MidSchemeBase(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="strictdoc-mid-"))
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.elements = self.tmp / "elements.json"
        shutil.copy(FIX / "clean" / "elements.json", self.elements)
        self.state = self.tmp / "state.json"
        self.out = self.tmp / "sdoc"

    def generate(self, state=None, out=None):
        return run("strictdoc_generate.py",
                   "--elements", self.elements,
                   "--grammar", TOOLS / "aidlc_grammar.sgra",
                   "--out", out or self.out,
                   "--state", state or self.state)


class TestNewScheme(MidSchemeBase):
    def test_mids_format_unique_deterministic(self):
        r = self.generate()
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        mids = json.loads(self.state.read_text())["mids"]
        self.assertTrue(mids)
        for mid in mids.values():
            self.assertRegex(mid, NEW_MID)
        self.assertEqual(len(set(mids.values())), len(mids), "MIDs unique")
        # Regeneration from scratch is byte-identical (SDoc + state).
        state2, out2 = self.tmp / "state2.json", self.tmp / "sdoc2"
        r = self.generate(state=state2, out=out2)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(self.state.read_bytes(), state2.read_bytes())
        files1 = {p.relative_to(self.out): p.read_bytes()
                  for p in sorted(self.out.rglob("*")) if p.is_file()}
        files2 = {p.relative_to(out2): p.read_bytes()
                  for p in sorted(out2.rglob("*")) if p.is_file()}
        self.assertEqual(files1, files2)

    @unittest.skipUnless(STRICTDOC.exists(),
                         "pinned StrictDoc (spike/.venv) not present")
    def test_mids_exercised_as_reqif_identifiers(self):
        """Every state MID appears verbatim as an IDENTIFIER
        attribute in the ReqIF export — the property that makes the
        zero-pattern-error XSD result in
        test_merge_and_postprocess.py non-vacuous."""
        r = self.generate()
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        expdir = self.tmp / "exp"
        r = subprocess.run(
            [str(STRICTDOC), "export", str(self.out),
             "--formats", "reqif-sdoc", "--reqif-enable-mid",
             "--output-dir", str(expdir)],
            capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        text = (expdir / "reqif" / "output.reqif").read_text()
        mids = json.loads(self.state.read_text())["mids"]
        for mid in mids.values():
            self.assertIn(f'IDENTIFIER="{mid}"', text)


class TestOldSchemeGuard(MidSchemeBase):
    def test_old_scheme_state_refused(self):
        r = self.generate()
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        # Rebuild a v1 state from the v2 one: strip the "M" prefix.
        state = json.loads(self.state.read_text())
        state["mids"] = {k: v[1:] for k, v in state["mids"].items()}
        old_state = self.tmp / "old-state.json"
        old_state.write_text(json.dumps(state, indent=2) + "\n")
        before = old_state.read_bytes()
        out = self.tmp / "must-not-exist"
        r = self.generate(state=old_state, out=out)
        self.assertNotEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("MID SCHEME CHANGE", r.stdout + r.stderr)
        self.assertIn("mid-scheme-change.md", r.stdout + r.stderr)
        self.assertEqual(old_state.read_bytes(), before,
                         "refused state is left byte-identical")
        self.assertFalse(out.exists(), "nothing is written on refusal")


if __name__ == "__main__":
    unittest.main()
