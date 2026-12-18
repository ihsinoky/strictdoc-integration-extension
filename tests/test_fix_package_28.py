"""Fix package 28 tests: closure of the two residuals in the
fix package 27 confirmation review
(docs/reviews/fixes-27-review-codex.md, claims 2 and 4
DISAGREE).

Residual 1 — CRLF byte loss. The byte-preservation invariant
of --unescape-values ("bytes outside the edited values are
identical") held on LF input but failed on a CRLF copy of the
same file: the CLI read its input with Path.read_text, whose
universal-newline translation removed every carriage return
in the file before the span edits (the reviewer's copy lost
357 CRs outside the edited values). The I/O layer is now
byte-exact: input is read and output written as UTF-8 bytes
with no newline translation. The whole read -> edit -> write
path was audited for other byte-level normalization:

- encoding: explicit UTF-8 on both sides before and after
  (strict decode — invalid UTF-8 raises, never replaced);
  no BOM stripping either way (utf-8, not utf-8-sig);
- newline translation on write: write_text would also have
  translated to os.linesep; the binary write removes that
  platform dependence;
- trailing newline: neither the old nor the new I/O adds or
  strips one — the output ends exactly as the edited text
  ends (pinned below);
- the edit path itself: span edits slice the untranslated
  string verbatim, and parsed values are only ever compared
  against raw spans (the pairing guard), never written back,
  so the XML parser's own line-ending normalization of parsed
  values cannot leak into the output.

Residual 2 — retained-escape ambiguity (record only; the
behaviour is forced and unchanged). The fix-27 record confined
the residual ambiguity to the control escapes. That was
incomplete: ANY escape the pass retains — the control escapes
and the escapes for code points that cannot appear in XML 1.0
(e.g. \\ufffe for U+FFFE, retained because the decoded
character is not representable) — is indistinguishable after
one pass from the collapsed literal spelling of the same
sequence. The pairs are pinned below as the documented
behaviour: both members yield the same output string, 0
decoded, collapses counted.

Run: python3 -m unittest discover -s tests -v   (from the plugin root)
"""

import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path

PLUGIN_ROOT = Path(__file__).resolve().parent.parent
REPO_ROOT = PLUGIN_ROOT.parent
TOOLS = PLUGIN_ROOT / "tools"
FIX = PLUGIN_ROOT / "tests" / "fixtures"
STRICTDOC = Path(os.environ.get(
    "STRICTDOC_BIN", REPO_ROOT / "spike" / ".venv" / "bin" / "strictdoc"))

REQIF_NS = "http://www.omg.org/spec/ReqIF/20110401/reqif.xsd"
KA_ESCAPE = r"\u304b"          # stock spelling of the character か

JA_TITLE = "日本語タイトル 🐛\U00020bb7"
JA_STATEMENT = ("日本語の要求文です。絵文字🐛と非BMP\U00020bb7と"
                "アクセントéとダッシュ—を含みます。")
COMMENT = b'<!-- <ATTRIBUTE-VALUE-STRING THE-VALUE="\\u304b"/> -->'


def run_cli(*args):
    return subprocess.run(
        [sys.executable, str(TOOLS / "strictdoc_reqif_postprocess.py"),
         *map(str, args)],
        capture_output=True, text=True)


def run_tool(tool, *args):
    return subprocess.run(
        [sys.executable, str(TOOLS / tool), *map(str, args)],
        capture_output=True, text=True)


def local(tag):
    return tag.rsplit("}", 1)[-1]


def string_values(path):
    root = ET.parse(path).getroot()
    return [el.get("THE-VALUE") for el in root.iter()
            if local(el.tag) == "ATTRIBUTE-VALUE-STRING"]


def action_lines(stdout):
    return [line.strip() for line in stdout.splitlines()
            if "sequence(s) decoded" in line
            or "backslash(es)" in line]


def build_doc_eol(values, eol="\n", trailing=True):
    """A minimal ReqIF document, one string value per entry of
    `values` (raw file spellings), joined with the given line
    ending, with or without a final line ending."""
    lines = ['<?xml version="1.0" encoding="UTF-8"?>',
             f'<REQ-IF xmlns="{REQIF_NS}">',
             "<CORE-CONTENT><SPEC-OBJECTS>"]
    for idx, value in enumerate(values):
        lines.append(
            f'<SPEC-OBJECT IDENTIFIER="SO-{idx}"><VALUES>'
            f'<ATTRIBUTE-VALUE-STRING THE-VALUE="{value}"/>'
            "</VALUES></SPEC-OBJECT>")
    lines.append("</SPEC-OBJECTS></CORE-CONTENT></REQ-IF>")
    doc = eol.join(lines)
    return doc + eol if trailing else doc


@unittest.skipUnless(STRICTDOC.exists(),
                     "pinned StrictDoc (spike/.venv) not present")
class TestCrlfFixtureBytePreservation(unittest.TestCase):
    """The reviewer's claim-2 probe: the Japanese stock export
    (with the fake-tag comment of the fix-27 probe) and a CRLF
    copy of it. The CRLF run must preserve every byte outside
    the edited values — all CRs included — with decoded values
    and counts unchanged from the LF run."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="strictdoc-fp28-"))
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        data = json.loads((FIX / "clean" / "elements.json").read_text())
        data["documents"][0]["title"] = "日本語ドキュメント標題 🐛"
        for el in data["elements"]:
            if el["uid"] == "FR-001":
                el["title"] = JA_TITLE
                el["statement"] = JA_STATEMENT
                el["section"] = "機能要求セクション"
        elements = self.tmp / "elements.json"
        elements.write_text(json.dumps(data, ensure_ascii=False))
        state = self.tmp / "state.json"
        out = self.tmp / "sdoc"
        r = run_tool("strictdoc_generate.py",
                     "--elements", elements,
                     "--grammar", TOOLS / "aidlc_grammar.sgra",
                     "--out", out, "--state", state)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        outdir = self.tmp / "exp"
        r = subprocess.run(
            [str(STRICTDOC), "export", str(out),
             "--formats", "reqif-sdoc", "--reqif-enable-mid",
             "--output-dir", str(outdir)],
            capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        lf_bytes = (outdir / "reqif" / "output.reqif").read_bytes()
        self.assertNotIn(b"\r", lf_bytes)  # stock export is LF
        first_nl = lf_bytes.index(b"\n") + 1
        self.lf_bytes = lf_bytes[:first_nl] + COMMENT + b"\n" \
            + lf_bytes[first_nl:]
        self.crlf_bytes = self.lf_bytes.replace(b"\n", b"\r\n")
        self.assertGreater(self.crlf_bytes.count(b"\r"), 0)

    def process(self, name, payload):
        src = self.tmp / f"{name}.reqif"
        src.write_bytes(payload)
        out = self.tmp / f"{name}-out.reqif"
        r = run_cli("--out", out, "--unescape-values", src)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        # The input file is never modified.
        self.assertEqual(src.read_bytes(), payload)
        return out.read_bytes(), r.stdout

    def test_crlf_copy_preserves_every_byte_outside_values(self):
        lf_out, lf_stdout = self.process("lf", self.lf_bytes)
        crlf_out, crlf_stdout = self.process("crlf", self.crlf_bytes)
        # Counts are unchanged from the LF case.
        self.assertEqual(action_lines(crlf_stdout),
                         action_lines(lf_stdout))
        self.assertIn("in 3 value(s)", crlf_stdout)
        # Every CR survives: none lost, none invented.
        self.assertEqual(crlf_out.count(b"\r"),
                         self.crlf_bytes.count(b"\r"))
        # Byte-exact outside the edited values: undoing the
        # line-ending difference reproduces the LF output byte
        # for byte.
        self.assertEqual(crlf_out.replace(b"\r\n", b"\n"), lf_out)
        # The comment is byte-identical, CRs included.
        self.assertIn(COMMENT + b"\r\n", crlf_out)
        # Decoded values are unchanged from the LF case.
        lf_path = self.tmp / "lf-values.reqif"
        lf_path.write_bytes(lf_out)
        crlf_path = self.tmp / "crlf-values.reqif"
        crlf_path.write_bytes(crlf_out)
        self.assertEqual(string_values(crlf_path),
                         string_values(lf_path))


class TestIoLayerByteExactness(unittest.TestCase):
    """The audit pins at the I/O layer, on synthetic documents
    (no StrictDoc needed): CRLF endings survive a pass, and no
    trailing newline is added to or removed from the output."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="strictdoc-fp28-io-"))
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)

    def process_bytes(self, payload):
        src = self.tmp / "in.reqif"
        src.write_bytes(payload)
        out = self.tmp / "out.reqif"
        r = run_cli("--out", out, "--unescape-values", src)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        return out.read_bytes()

    def test_crlf_document_keeps_its_line_endings(self):
        doc = build_doc_eol([KA_ESCAPE], eol="\r\n",
                            trailing=False).encode("utf-8")
        out = self.process_bytes(doc)
        expected = doc.replace(KA_ESCAPE.encode("utf-8"),
                               "か".encode("utf-8"))
        self.assertEqual(out, expected)
        self.assertEqual(out.count(b"\r"), doc.count(b"\r"))
        self.assertFalse(out.endswith(b"\n"))

    def test_no_trailing_newline_is_added(self):
        doc = build_doc_eol([KA_ESCAPE],
                            trailing=False).encode("utf-8")
        out = self.process_bytes(doc)
        self.assertEqual(out, doc.replace(KA_ESCAPE.encode("utf-8"),
                                          "か".encode("utf-8")))
        self.assertFalse(out.endswith(b"\n"))

    def test_trailing_newline_is_preserved(self):
        doc = build_doc_eol([KA_ESCAPE],
                            trailing=True).encode("utf-8")
        out = self.process_bytes(doc)
        self.assertEqual(out, doc.replace(KA_ESCAPE.encode("utf-8"),
                                          "か".encode("utf-8")))
        self.assertTrue(out.endswith(b"\n"))
        self.assertFalse(out.endswith(b"\n\n"))


class TestRetainedEscapeAmbiguity(unittest.TestCase):
    """The reviewer's claim-4 pairs, pinned as the documented
    retained-escape behaviour: an escape the pass retains and
    the collapsed literal spelling of the same sequence yield
    the same output string, with 0 decoded sequences and the
    literal member's collapse counted."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="strictdoc-fp28-amb-"))
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)

    def process(self, values):
        src = self.tmp / "in.reqif"
        src.write_text(build_doc_eol(values), encoding="utf-8")
        out = self.tmp / "out.reqif"
        r = run_cli("--out", out, "--unescape-values", src)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        return string_values(out), r.stdout

    def test_tab_pair_both_yield_backslash_t(self):
        # Actual tab: the exporter spells it \t and the pass
        # retains it. Literal backslash + t: spelled \\t, its
        # doubling collapsed. Same output string.
        values, stdout = self.process([r"\t", r"\\t"])
        self.assertEqual(values, [r"\t", r"\t"])
        self.assertIn("0 sequence(s) decoded in 0 value(s)", stdout)
        self.assertIn("1 backslash(es) in 1 value(s)", stdout)

    def test_noncharacter_pair_both_yield_backslash_ufffe(self):
        # Actual U+FFFE: spelled \ufffe and retained — the
        # decoded character cannot appear in XML 1.0. Literal
        # \ufffe: spelled \\ufffe, collapsed. Same output.
        values, stdout = self.process([r"\ufffe", r"\\ufffe"])
        self.assertEqual(values, [r"\ufffe", r"\ufffe"])
        self.assertIn("0 sequence(s) decoded in 0 value(s)", stdout)
        self.assertIn("1 backslash(es) in 1 value(s)", stdout)

    def test_combined_probe_matches_reviewer_counts(self):
        # The reviewer's ambiguity probe in one value: both
        # pairs together report 0 decoded sequences in 0 values
        # and 2 collapsed backslashes in 1 value.
        values, stdout = self.process(
            ["|".join([r"\t", r"\\t", r"\ufffe", r"\\ufffe"])])
        self.assertEqual(values,
                         ["|".join([r"\t", r"\t",
                                    r"\ufffe", r"\ufffe"])])
        self.assertIn("0 sequence(s) decoded in 0 value(s)", stdout)
        self.assertIn("2 backslash(es) in 1 value(s)", stdout)


if __name__ == "__main__":
    unittest.main()
