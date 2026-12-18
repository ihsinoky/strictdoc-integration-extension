"""Fix package 27 tests: rework of the --unescape-values pass
after the fix package 26 confirmation review
(docs/reviews/fixes-26-review-codex.md §3, claim 3 DISAGREE).

Three defects of the fix-26 raw-text matcher are pinned here
with the reviewer's own cases:

1. Doubled-backslash corruption: stock export distinguishes a
   literal source \\uXXXX by doubling its backslash; the old
   regex decoder read the second backslash as an escape
   introducer and output \\か for the literal \\u304b. The
   decode is now a left-to-right escape scan: \\\\ collapses
   to one literal backslash (counted separately as a preserved
   literal), the non-ASCII escapes decode, and the other stock
   escapes (\\t, \\n, ...) are skipped as units, undecoded.
2. Comment false positive: an XML comment spelling out an
   ATTRIBUTE-VALUE-STRING tag was edited and counted. Values
   are now located through the parsed tree and paired with
   raw-text spans by a scanner that skips comments; comment
   bytes are untouched and uncounted (29 sequences / 3 values
   stay exact).
3. Namespace-prefix silent no-op: the same file re-serialized
   with the ReqIF namespace bound to a prefix (rq:) matched
   nothing and passed silently. Local-name matching finds the
   values under any prefixing, with identical counts.

Run: python3 -m unittest discover -s tests -v   (from the plugin root)
"""

import re
import shutil
import subprocess
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path

PLUGIN_ROOT = Path(__file__).resolve().parent.parent
TOOLS = PLUGIN_ROOT / "tools"

REQIF_NS = "http://www.omg.org/spec/ReqIF/20110401/reqif.xsd"
KA_ESCAPE = r"\u304b"          # stock spelling of the character か
KA_LITERAL = r"\\u304b"        # stock spelling of literal \u304b


def run(*args):
    return subprocess.run(
        [sys.executable, str(TOOLS / "strictdoc_reqif_postprocess.py"),
         *map(str, args)],
        capture_output=True, text=True)


def local(tag):
    return tag.rsplit("}", 1)[-1]


def string_values(path):
    root = ET.parse(path).getroot()
    return [el.get("THE-VALUE") for el in root.iter()
            if local(el.tag) == "ATTRIBUTE-VALUE-STRING"]


def build_doc(values, prefix="", comment=False):
    """A minimal ReqIF document with one string value per entry
    of `values` (raw file spellings). With prefix="rq", every
    ReqIF element is serialized under the rq: prefix. With
    comment=True, a comment spelling out a string-value tag is
    placed ahead of the content, as in the reviewer's probe."""
    p = f"{prefix}:" if prefix else ""
    ns = f'xmlns:{prefix}="{REQIF_NS}"' if prefix \
        else f'xmlns="{REQIF_NS}"'
    parts = ['<?xml version="1.0" encoding="UTF-8"?>\n',
             f"<{p}REQ-IF {ns}>"]
    if comment:
        parts.append(
            f'<!-- <ATTRIBUTE-VALUE-STRING THE-VALUE="{KA_ESCAPE}"/> -->')
    parts.append(f"<{p}CORE-CONTENT><{p}SPEC-OBJECTS>")
    for idx, value in enumerate(values):
        parts.append(
            f'<{p}SPEC-OBJECT IDENTIFIER="SO-{idx}"><{p}VALUES>'
            f'<{p}ATTRIBUTE-VALUE-STRING THE-VALUE="{value}"/>'
            f"</{p}VALUES></{p}SPEC-OBJECT>")
    parts.append(f"</{p}SPEC-OBJECTS></{p}CORE-CONTENT></{p}REQ-IF>")
    return "".join(parts)


class TestUnescapeRework(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="strictdoc-fp27-"))
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)

    def process(self, doc):
        src = self.tmp / "in.reqif"
        src.write_text(doc, encoding="utf-8")
        out = self.tmp / "out.reqif"
        r = run("--out", out, "--unescape-values", src)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        return out, r.stdout

    def test_literal_u_sequence_round_trips_as_literal(self):
        """Reviewer's case: the literal \\u304b (source text)
        reaches the file as \\\\u304b and must round-trip as
        the literal 6 characters — not decoded, not corrupted
        to \\か. Counting: 0 decoded sequences; the collapse is
        reported separately as 1 preserved literal backslash."""
        out, stdout = self.process(build_doc([KA_LITERAL]))
        self.assertEqual(string_values(out), [r"\u304b"])
        self.assertEqual(len(string_values(out)[0]), 6)
        self.assertIn("0 sequence(s) decoded in 0 value(s)", stdout)
        self.assertIn("1 backslash(es) in 1 value(s)", stdout)

    def test_comment_escapes_untouched_and_uncounted(self):
        """Reviewer's case: 29 real escapes in 3 values, plus a
        comment spelling out a fourth tag. Counts stay exactly
        29 / 3 and the comment bytes are byte-identical."""
        values = [KA_ESCAPE * 4, KA_ESCAPE * 5, KA_ESCAPE * 20]
        doc = build_doc(values, comment=True)
        out, stdout = self.process(doc)
        self.assertIn("29 sequence(s) decoded in 3 value(s)", stdout)
        self.assertNotIn("collapsed doubled backslashes", stdout)
        text = out.read_text(encoding="utf-8")
        self.assertIn(
            f'<!-- <ATTRIBUTE-VALUE-STRING THE-VALUE="{KA_ESCAPE}"/> -->',
            text)
        self.assertEqual(string_values(out),
                         ["か" * 4, "か" * 5, "か" * 20])

    def test_prefixed_serialization_decodes_identically(self):
        """Reviewer's case: the same file with the ReqIF
        namespace bound to rq: decodes the same values with the
        same counts (previously a silent 0 / 0 no-op), and the
        prefixed serialization is retained."""
        values = [KA_ESCAPE * 4, KA_ESCAPE * 5, KA_ESCAPE * 20]
        out, stdout = self.process(build_doc(values, prefix="rq"))
        self.assertIn("29 sequence(s) decoded in 3 value(s)", stdout)
        self.assertEqual(string_values(out),
                         ["か" * 4, "か" * 5, "か" * 20])
        self.assertIn("<rq:ATTRIBUTE-VALUE-STRING",
                      out.read_text(encoding="utf-8"))

    def test_mixed_content_fragment_for_fragment(self):
        """The review's §3 table in one value: a real escape, a
        literal sequence, \\t, \\n, a doubled backslash before
        plain text, and the \\x / \\U forms round-trip
        fragment-for-fragment to the source text."""
        raw = "|".join([KA_ESCAPE, KA_LITERAL, r"\t", r"\n",
                        r"\\end", r"\xe9", r"\U0001f41b"])
        doc = build_doc([raw])
        out, stdout = self.process(doc)
        expected = "|".join(["か", r"\u304b", r"\t", r"\n",
                             r"\end", "é", "🐛"])
        self.assertEqual(string_values(out), [expected])
        self.assertIn("3 sequence(s) decoded in 1 value(s)", stdout)
        self.assertIn("2 backslash(es) in 1 value(s)", stdout)
        # Bytes outside the edited value are identical: the text
        # before the value and after its closing quote is the
        # input's, unchanged.
        marker = 'THE-VALUE="'
        in_head, in_tail = doc.split(marker, 1)
        in_tail = in_tail.split('"', 1)[1]
        out_text = out.read_text(encoding="utf-8")
        out_head, out_tail = out_text.split(marker, 1)
        out_tail = out_tail.split('"', 1)[1]
        self.assertEqual(in_head, out_head)
        self.assertEqual(in_tail, out_tail)

    def test_out_of_scope_positions_untouched(self):
        """A THE-VALUE attribute on a non-string element is out
        of scope, and a string element without THE-VALUE does
        not break the parsed/raw pairing."""
        doc = build_doc([KA_ESCAPE]).replace(
            "</SPEC-OBJECTS>",
            '<SPEC-OBJECT IDENTIFIER="SO-9"><VALUES>'
            f'<ATTRIBUTE-VALUE-INTEGER THE-VALUE="{KA_ESCAPE}"/>'
            "<ATTRIBUTE-VALUE-STRING/>"
            "</VALUES></SPEC-OBJECT></SPEC-OBJECTS>")
        out, stdout = self.process(doc)
        self.assertIn("1 sequence(s) decoded in 1 value(s)", stdout)
        text = out.read_text(encoding="utf-8")
        self.assertIn(
            f'<ATTRIBUTE-VALUE-INTEGER THE-VALUE="{KA_ESCAPE}"/>', text)
        self.assertEqual(string_values(out), ["か", None])

    def test_scan_edges_left_as_written(self):
        """A trailing lone backslash and a malformed escape are
        not escapes: copied verbatim, nothing decoded, nothing
        collapsed."""
        out, stdout = self.process(build_doc(["end\\", r"\u12"]))
        self.assertIn("0 sequence(s) decoded in 0 value(s)", stdout)
        self.assertNotIn("collapsed doubled backslashes", stdout)
        self.assertEqual(string_values(out), ["end\\", r"\u12"])


if __name__ == "__main__":
    unittest.main()
