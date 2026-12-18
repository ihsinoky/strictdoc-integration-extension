"""Fix package 26 tests: disposition of the stock-StrictDoc
findings F-T4-1 / F-T4-2 handed over from the keyboard side's deep
trial of v0.2.4 (trial-findings.md; the trial found zero extension
defects — both findings are in stock StrictDoc 0.31.0,
still present in the pinned 0.32.2 at fix package 31).

F-T4-1 (mitigate): stock ReqIF export writes non-ASCII string
attribute values as literal Python-style escape sequences, so a
standard ReqIF consumer ingests garbled text while XSD stays
green. The mitigation is a third opt-in operation of the ReqIF
post-processor, --unescape-values.

Measured escaping surface on the pinned 0.31.0 (these tests pin
it; re-verified identical on the pinned 0.32.2, fix package 31):
the escaping appears ONLY in the THE-VALUE attribute of
ATTRIBUTE-VALUE-STRING elements — U+007F-U+00FF as \\xXX,
U+0100-U+FFFF as \\uXXXX, above U+FFFF as \\UXXXXXXXX (eight
digits; no surrogate pairs observed). LONG-NAME values (document
title on SPECIFICATION) carry raw UTF-8 and are untouched.

Also measured here: the DOORS export path (doors-exchange.json +
per-document CSVs) carries real UTF-8 Japanese text and is NOT
affected by the escaping — recorded, no fix.

Run: python3 -m unittest discover -s tests -v   (from the plugin root)
"""

import csv
import os
import json
import re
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

ESCAPE_RE = re.compile(r"\\(?:x[0-9a-fA-F]{2}|u[0-9a-fA-F]{4}"
                       r"|U[0-9a-fA-F]{8})")
TAG_RE = re.compile(r"<ATTRIBUTE-VALUE-STRING\b[^>]*>")
VALUE_RE = re.compile(r'THE-VALUE="([^"]*)"')

JA_TITLE = "日本語タイトル 🐛\U00020bb7"
JA_STATEMENT = ("日本語の要求文です。絵文字🐛と非BMP\U00020bb7と"
                "アクセントéとダッシュ—を含みます。")


def run(tool, *args):
    return subprocess.run(
        [sys.executable, str(TOOLS / tool), *map(str, args)],
        capture_output=True, text=True)


def local(tag):
    return tag.rsplit("}", 1)[-1]


def scoped_escape_count(text):
    """Escape sequences in the measured surface only:
    THE-VALUE attributes of ATTRIBUTE-VALUE-STRING tags."""
    n = 0
    for tag in TAG_RE.findall(text):
        vm = VALUE_RE.search(tag)
        if vm:
            n += len(ESCAPE_RE.findall(vm.group(1)))
    return n


def identifier_sets(path):
    root = ET.parse(path).getroot()
    objs, rels = set(), set()
    for el in root.iter():
        if local(el.tag) == "SPEC-OBJECT":
            objs.add(el.get("IDENTIFIER"))
        elif local(el.tag) == "SPEC-RELATION":
            rels.add(el.get("IDENTIFIER"))
    return objs, rels


def string_values(path):
    root = ET.parse(path).getroot()
    return [el.get("THE-VALUE") for el in root.iter()
            if local(el.tag) == "ATTRIBUTE-VALUE-STRING"]


@unittest.skipUnless(STRICTDOC.exists(), "pinned StrictDoc (spike/.venv) not present")
class TestUnescapeValues(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="strictdoc-fp26-"))
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        data = json.loads((FIX / "clean" / "elements.json").read_text())
        data["documents"][0]["title"] = "日本語ドキュメント標題 🐛"
        for el in data["elements"]:
            if el["uid"] == "FR-001":
                el["title"] = JA_TITLE
                el["statement"] = JA_STATEMENT
                el["section"] = "機能要求セクション"
        self.elements = self.tmp / "elements.json"
        self.elements.write_text(json.dumps(data, ensure_ascii=False))
        self.state = self.tmp / "state.json"
        self.out = self.tmp / "sdoc"
        r = run("strictdoc_generate.py",
                "--elements", self.elements,
                "--grammar", TOOLS / "aidlc_grammar.sgra",
                "--out", self.out, "--state", self.state)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        outdir = self.tmp / "exp"
        r = subprocess.run(
            [str(STRICTDOC), "export", str(self.out),
             "--formats", "reqif-sdoc", "--reqif-enable-mid",
             "--output-dir", str(outdir)],
            capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.export = outdir / "reqif" / "output.reqif"

    def process(self, out, *flags):
        return run("strictdoc_reqif_postprocess.py",
                   "--out", out, *flags, self.export)

    def test_measured_surface_escapes_only_string_the_value(self):
        """Premise pin: in the raw pinned export, escapes occur in
        ATTRIBUTE-VALUE-STRING/@THE-VALUE and nowhere else, while
        the SPECIFICATION LONG-NAME (document title) is raw UTF-8."""
        text = self.export.read_text(encoding="utf-8")
        self.assertGreater(scoped_escape_count(text), 0)
        outside = TAG_RE.sub("", text)
        self.assertEqual(ESCAPE_RE.findall(outside), [])
        self.assertIn('LONG-NAME="日本語ドキュメント標題 🐛"', text)
        values = string_values(self.export)
        self.assertIn("\\u65e5", " ".join(v or "" for v in values))

    def test_unescape_round_trip(self):
        proc = self.tmp / "proc.reqif"
        expected = scoped_escape_count(self.export.read_text())
        r = self.process(proc, "--unescape-values")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        m = re.search(r"(\d+) sequence\(s\) decoded in (\d+) value\(s\)",
                      r.stdout)
        self.assertIsNotNone(m, r.stdout)
        self.assertEqual(int(m.group(1)), expected)  # count reported
        self.assertGreater(int(m.group(2)), 0)

        text = proc.read_text(encoding="utf-8")
        self.assertEqual(scoped_escape_count(text), 0)
        values = string_values(proc)
        self.assertIn(JA_TITLE, values)       # real UTF-8 characters,
        self.assertIn(JA_STATEMENT, values)   # non-BMP included
        self.assertIn("機能要求セクション", values)
        # Out-of-scope positions untouched: document title was and
        # stays raw UTF-8 in LONG-NAME.
        self.assertIn('LONG-NAME="日本語ドキュメント標題 🐛"', text)

    def test_identifier_sets_unchanged(self):
        proc = self.tmp / "proc.reqif"
        r = self.process(proc, "--unescape-values")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(identifier_sets(self.export),
                         identifier_sets(proc))

    def test_xsd_still_zero_errors(self):
        proc = self.tmp / "proc.reqif"
        r = self.process(proc, "--unescape-values")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        venv = STRICTDOC.resolve().parent.parent
        xsd = next(venv.rglob("reqif_schema/reqif.xsd"), None)
        self.assertIsNotNone(xsd)
        script = (
            "import sys, xmlschema\n"
            "schema = xmlschema.XMLSchema(sys.argv[1])\n"
            "for path in sys.argv[2:]:\n"
            "    print('COUNT', len(list(schema.iter_errors(path))))\n"
        )
        r = subprocess.run([str(venv / "bin" / "python"), "-c", script,
                            str(xsd), str(self.export), str(proc)],
                           capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        counts = [int(ln.split()[1]) for ln in r.stdout.splitlines()
                  if ln.startswith("COUNT ")]
        self.assertEqual(counts, [0, 0])

    def test_option_off_leaves_values_escaped(self):
        """Without --unescape-values the other operations behave
        byte-for-byte as before: the escaped THE-VALUE strings ride
        through a --conversation run unchanged."""
        proc = self.tmp / "proc.reqif"
        r = run("strictdoc_reqif_postprocess.py", "--state", self.state,
                "--out", proc, "--conversation", self.export)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        raw_values = string_values(self.export)
        self.assertEqual(string_values(proc), raw_values)
        self.assertGreater(scoped_escape_count(proc.read_text()), 0)

    def test_literal_escape_sequence_is_preserved(self):
        """Fix package 27 correction of the original fix-26 pin:
        source text literally containing an ASCII \\uXXXX sequence
        is NOT decoded. Stock export distinguishes the literal by
        doubling its backslash, and the pass's left-to-right scan
        collapses the doubling back to the literal (reported as a
        collapsed backslash, not a decoded sequence). The fix-26
        record's indistinguishability claim was refuted by the
        fix-26 confirmation review's measurement."""
        data = json.loads(self.elements.read_text())
        for el in data["elements"]:
            if el["uid"] == "FR-001":
                el["statement"] = "literal \\u65e5 sequence"
        elements = self.tmp / "elements-literal.json"
        elements.write_text(json.dumps(data, ensure_ascii=False))
        out = self.tmp / "sdoc-literal"
        state = self.tmp / "state-literal.json"
        r = run("strictdoc_generate.py", "--elements", elements,
                "--grammar", TOOLS / "aidlc_grammar.sgra",
                "--out", out, "--state", state)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        outdir = self.tmp / "exp-literal"
        r = subprocess.run(
            [str(STRICTDOC), "export", str(out),
             "--formats", "reqif-sdoc", "--reqif-enable-mid",
             "--output-dir", str(outdir)],
            capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        proc = self.tmp / "proc-literal.reqif"
        r = run("strictdoc_reqif_postprocess.py", "--out", proc,
                "--unescape-values", outdir / "reqif" / "output.reqif")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        # The literal round-trips as the literal six characters
        # \u65e5 — not decoded to the character, not corrupted.
        self.assertIn("literal \\u65e5 sequence", string_values(proc))
        self.assertIn("collapsed doubled backslashes", r.stdout)

    def test_doors_export_carries_real_utf8(self):
        """Trial open item, measured: the DOORS JSON/CSV path is
        NOT affected by the ReqIF escaping — it carries the real
        UTF-8 text. No fix; this test records the measurement."""
        out = self.tmp / "doors"
        r = run("strictdoc_doors_export.py", "--sdoc-dir", self.out,
                "--state", self.state, "--out", out)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        exchange = json.loads((out / "doors-exchange.json").read_text())
        titles = [el["title"] for el in exchange["elements"]]
        self.assertIn(JA_TITLE, titles)
        with open(out / "requirements.csv", newline="",
                  encoding="utf-8") as fh:
            rows = list(csv.reader(fh))
        flat = [cell for row in rows for cell in row]
        self.assertIn(JA_TITLE, flat)
        self.assertIn(JA_STATEMENT, flat)
        for path in out.iterdir():
            self.assertNotIn("\\u65e5", path.read_text(encoding="utf-8"))


class TestUnescapeSyntheticForms(unittest.TestCase):
    """Forms the pinned exporter did not emit on the measured
    fixtures but the pass must still handle per its contract."""

    def process_text(self, value):
        tmp = Path(tempfile.mkdtemp(prefix="strictdoc-fp26s-"))
        self.addCleanup(shutil.rmtree, tmp, ignore_errors=True)
        src = tmp / "in.reqif"
        src.write_text(
            '<REQ-IF><CORE-CONTENT><SPEC-OBJECTS>'
            f'<SPEC-OBJECT IDENTIFIER="X"><VALUES>'
            f'<ATTRIBUTE-VALUE-STRING THE-VALUE="{value}">'
            '</ATTRIBUTE-VALUE-STRING></VALUES></SPEC-OBJECT>'
            '</SPEC-OBJECTS></CORE-CONTENT></REQ-IF>')
        out = tmp / "out.reqif"
        r = run("strictdoc_reqif_postprocess.py", "--out", out,
                "--unescape-values", src)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        return out.read_text(), r.stdout

    def test_surrogate_pair_combines(self):
        text, stdout = self.process_text(r"\ud83d\udc1b")
        self.assertIn('THE-VALUE="🐛"', text)
        self.assertIn("2 sequence(s) decoded in 1 value(s)", stdout)

    def test_eight_digit_and_hex_forms(self):
        text, stdout = self.process_text(r"\U0001f41b\xe9\u2014")
        self.assertIn('THE-VALUE="🐛é—"', text)
        self.assertIn("3 sequence(s) decoded in 1 value(s)", stdout)

    def test_lone_surrogate_left_as_written(self):
        text, stdout = self.process_text(r"\ud83d alone")
        self.assertIn(r'THE-VALUE="\ud83d alone"', text)
        self.assertIn("0 sequence(s) decoded in 0 value(s)", stdout)

    def test_control_escapes_untouched_doubled_backslash_collapses(self):
        """\\t is a stock control escape: skipped as a unit, left
        as written (settled). The doubled backslash is the
        exporter's spelling of one literal backslash: since fix
        package 27 the scan collapses it and reports it as a
        preserved literal, not a decoded sequence."""
        text, stdout = self.process_text(r"tab\there back\\slash")
        self.assertIn(r'THE-VALUE="tab\there back\slash"', text)
        self.assertIn("0 sequence(s) decoded in 0 value(s)", stdout)
        self.assertIn("1 backslash(es) in 1 value(s)", stdout)


if __name__ == "__main__":
    unittest.main()
