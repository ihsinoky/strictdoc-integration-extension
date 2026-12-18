"""Fix package 30 tests: the generated grammar must register every
relation type/role combination the generator can emit.

Defect (found by a dogfooding formal run on v0.3.3, stage
2.12, first formal execution of sdoc-generation): generation
succeeded, but EVERY stock export (HTML and ReqIF) of the
generated tree failed with

    Semantic error: Requirement relation type/role is not
    registered: Parent / Verifies.  (AC1.1.1)

The generator emits relations verbatim from the element data:
emit_node writes `- TYPE: Parent` plus `ROLE: <role>` for every
`parents` entry of every REQUIREMENT / DESIGN_ELEMENT /
VERIFICATION node (TEXT returns early and never emits relations),
and refinement children additionally emit Parent/Refines to their
parent. Roles are data, not code: the element-data contract (the
stage side-input contributions) declares for REQUIREMENT and
DESIGN_ELEMENT elements a parents role of "Refines | Implements |
Verifies, when the trace is typed" (role optional = untyped
Parent); the Construction contributions pin subsets (Implements
for functional-design, Refines for nfr-requirements); VERIFICATION
is a first-class element type under the same element-data shape.
So the emittable matrix is, for each of the three tags:

    Parent x {no role, Refines, Implements, Verifies}

The shipped grammar registered only a per-type subset inherited
from the WP1 fixture set (REQUIREMENT: Parent, Refines;
DESIGN_ELEMENT: Parent, Implements, Refines; VERIFICATION:
Verifies, Refines) — the WP1 fixtures never exercised an
acceptance criterion verifying a user story, so the gap stayed
invisible until a formal run emitted AC --Verifies--> US
(32 instances). Sibling gaps of the same class: REQUIREMENT /
Implements, DESIGN_ELEMENT / Verifies, VERIFICATION / (no role),
VERIFICATION / Implements.

Fix: tools/aidlc_grammar.sgra now registers the full matrix for
all three tags. The fix touches grammar registration ONLY: no
Python changed, and derive_mid(scope, key) takes no grammar
input, so UID/MID/state behaviour is untouched (pinned below by
regenerating an established-state fixture byte-for-byte).

These tests pin the contract mechanically so a future
emission/registration drift fails the suite:
- the emittable matrix is DERIVED from the contributions (role
  vocabulary + element types) and the fixture element data, and
  must equal the grammar's registrations exactly, both ways;
- an end-to-end smoke generates a fixture exercising the full
  matrix (including the defect combination AC --Verifies--> US)
  and runs REAL stock exports (HTML and ReqIF) to exit 0.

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
CONTRIBUTIONS = PLUGIN_ROOT / "contributions"
GRAMMAR = TOOLS / "aidlc_grammar.sgra"
STRICTDOC = Path(os.environ.get(
    "STRICTDOC_BIN", REPO_ROOT / "spike" / ".venv" / "bin" / "strictdoc"))

RELATION_TAGS = ("REQUIREMENT", "DESIGN_ELEMENT", "VERIFICATION")


def run(tool, *args):
    return subprocess.run(
        [sys.executable, str(TOOLS / tool), *map(str, args)],
        capture_output=True, text=True)


def parse_grammar(path):
    """Registered {(tag, role)} from a .sgra file; role None is the
    untyped Parent relation."""
    entries = {}
    tag = None
    in_relations = False
    pending = None  # index of the entry a following ROLE: refines
    for raw in Path(path).read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if line.startswith("- TAG:"):
            tag = line.split(":", 1)[1].strip()
            entries.setdefault(tag, [])
            in_relations = False
            pending = None
        elif line == "RELATIONS:":
            in_relations = True
        elif line.startswith("FIELDS:"):
            in_relations = False
        elif in_relations and line.startswith("- TYPE:"):
            entries[tag].append((line.split(":", 1)[1].strip(), None))
            pending = len(entries[tag]) - 1
        elif in_relations and line.startswith("ROLE:") and pending is not None:
            rtype, _ = entries[tag][pending]
            entries[tag][pending] = (
                rtype, line.split(":", 1)[1].strip())
            pending = None
    return {tag: set(items) for tag, items in entries.items()}


def contribution_contract():
    """(element types, role vocabulary) declared by the stage
    side-input contributions — the element-data contract the
    generator consumes."""
    types, roles = set(), set()
    for md in sorted(CONTRIBUTIONS.rglob("*.md")):
        text = md.read_text(encoding="utf-8")
        types.update(re.findall(r'"type":\s*"([A-Z_]+)"', text))
        for raw in re.findall(r'"role":\s*"([^"]*)"', text):
            for token in raw.strip("<>").split("|"):
                token = token.split(",")[0].strip()
                if token:
                    roles.add(token)
    return types, roles


def fixture_element_data():
    """Every (type, role) combination exercised by the shipped
    fixture element data, including parts' parents; a part also
    implies (type, 'Refines') for its generator-emitted relation
    to the parent."""
    used = set()
    types = set()
    for path in sorted(FIX.rglob("*.json")):
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (ValueError, UnicodeDecodeError):
            continue
        if not isinstance(data, dict) or "elements" not in data:
            continue
        for el in data["elements"]:
            types.add(el["type"])
            for parent in el.get("parents") or []:
                used.add((el["type"], parent.get("role")))
            for part in el.get("parts") or []:
                used.add((el["type"], "Refines"))
                for parent in part.get("parents") or []:
                    used.add((el["type"], parent.get("role")))
    return types, used


class TestGrammarRegistrationMatrix(unittest.TestCase):
    """Mechanical consistency: grammar registrations == the
    emittable matrix derived from the element-data contract."""

    def test_role_vocabulary_and_types_derive_as_audited(self):
        types, roles = contribution_contract()
        self.assertEqual(roles, {"Refines", "Implements", "Verifies"})
        self.assertTrue({"REQUIREMENT", "DESIGN_ELEMENT"} <= types)
        fixture_types, _ = fixture_element_data()
        self.assertIn("VERIFICATION", fixture_types)

    def test_registered_equals_emittable_exactly(self):
        types, roles = contribution_contract()
        fixture_types, _ = fixture_element_data()
        emit_types = (types | fixture_types) - {"TEXT"}
        self.assertEqual(emit_types, set(RELATION_TAGS))
        emittable = {(tag, role) for tag in emit_types
                     for role in {None} | roles}
        registered = parse_grammar(GRAMMAR)
        flat = {(tag, role) for tag in RELATION_TAGS
                for (_, role) in registered[tag]}
        # every relation the grammar registers is type Parent
        for tag in RELATION_TAGS:
            for (rtype, _) in registered[tag]:
                self.assertEqual(rtype, "Parent")
        self.assertEqual(flat, emittable,
                         "grammar registrations drifted from the "
                         "element-data contract: "
                         f"missing={sorted(map(str, emittable - flat))} "
                         f"extra={sorted(map(str, flat - emittable))}")
        # structural tags register no relations
        for tag in ("SECTION", "TEXT"):
            self.assertEqual(registered.get(tag, set()), set())

    def test_every_fixture_combination_is_registered(self):
        _, used = fixture_element_data()
        registered = parse_grammar(GRAMMAR)
        for (tag, role) in used:
            self.assertIn(("Parent", role), registered[tag],
                          f"fixture combination {tag}/{role} "
                          "is not registered in the grammar")


def matrix_elements():
    """Element data exercising the full emittable matrix,
    including the defect combination (AC --Verifies--> US)."""
    def el(uid, type_, doc, section, parents, **kw):
        d = {"uid": uid, "type": type_, "doc": doc,
             "section": section, "title": f"Title of {uid}",
             "statement": f"Statement of {uid}.",
             "artifact": "fixture.md", "parents": parents}
        d.update(kw)
        return d

    def p(uid, role=None):
        entry = {"uid": uid}
        if role:
            entry["role"] = role
        return entry

    req, des, ver = "DOC-REQ", "DOC-DESIGN", "DOC-VERIF"
    return {
        "documents": [
            {"file": "requirements.sdoc", "title": "Matrix Requirements",
             "uid": req},
            {"file": "design.sdoc", "title": "Matrix Design", "uid": des},
            {"file": "verification.sdoc", "title": "Matrix Verification",
             "uid": ver},
        ],
        "elements": [
            el("US-001", "REQUIREMENT", req, "Requirements", [],
               category="US"),
            el("FR-001", "REQUIREMENT", req, "Requirements",
               [p("US-001", "Refines")], category="FR"),
            el("FR-002", "REQUIREMENT", req, "Requirements",
               [p("US-001")], category="FR"),
            # the defect combination: an acceptance criterion
            # verifying the user story it accepts
            el("AC-001", "REQUIREMENT", req, "Requirements",
               [p("US-001", "Verifies")], category="AC"),
            # sibling gap: REQUIREMENT / Implements
            el("NFR-001", "REQUIREMENT", req, "Requirements",
               [p("FR-001", "Implements")], category="NFR"),
            el("DE-001", "DESIGN_ELEMENT", des, "Design",
               [p("FR-001", "Implements")], unit="U-1"),
            # sibling gap: DESIGN_ELEMENT / Verifies
            el("DE-002", "DESIGN_ELEMENT", des, "Design",
               [p("AC-001", "Verifies")], unit="U-1"),
            el("DE-003", "DESIGN_ELEMENT", des, "Design",
               [p("FR-001", "Refines")], unit="U-1"),
            el("DE-004", "DESIGN_ELEMENT", des, "Design",
               [p("FR-002")], unit="U-1"),
            el("VT-001", "VERIFICATION", ver, "Verification",
               [p("FR-001", "Verifies")]),
            # sibling gap: VERIFICATION / (no role)
            el("VT-002", "VERIFICATION", ver, "Verification",
               [p("DE-001")]),
            # sibling gap: VERIFICATION / Implements
            el("VT-003", "VERIFICATION", ver, "Verification",
               [p("DE-001", "Implements")]),
            el("VT-004", "VERIFICATION", ver, "Verification",
               [p("VT-001", "Refines")]),
        ],
    }


def emitted_combinations(outdir):
    """(tag, role) pairs actually emitted into generated .sdoc
    files, read back from the RELATIONS blocks."""
    combos = []
    for path in sorted(Path(outdir).glob("*.sdoc")):
        tag = None
        in_relations = False
        pending = None  # index of the entry a following ROLE: refines
        for raw in path.read_text(encoding="utf-8").splitlines():
            line = raw.strip()
            if re.fullmatch(r"\[[A-Z_]+\]", line):
                tag = line.strip("[]")
                in_relations = False
                pending = None
            elif line == "RELATIONS:":
                in_relations = True
            elif in_relations and line.startswith("- TYPE:"):
                combos.append((tag, None))
                pending = len(combos) - 1
            elif in_relations and line.startswith("ROLE:"):
                role = line.split(":", 1)[1].strip()
                combos[pending] = (tag, role)
                pending = None
            elif line and not line.startswith(("VALUE:", "- TYPE:")):
                in_relations = False
    return set(combos)


@unittest.skipUnless(STRICTDOC.exists(),
                     "pinned StrictDoc (spike/.venv) not present")
class TestFullMatrixExportSmoke(unittest.TestCase):
    """End-to-end: generate the full-matrix fixture and run REAL
    stock exports (HTML and ReqIF) to exit 0."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="strictdoc-fp30-"))
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.elements = self.tmp / "elements.json"
        self.elements.write_text(json.dumps(matrix_elements()))
        self.state = self.tmp / "state.json"
        self.out = self.tmp / "sdoc"
        r = run("strictdoc_generate.py",
                "--elements", self.elements,
                "--grammar", GRAMMAR,
                "--out", self.out, "--state", self.state)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)

    def test_generated_combinations_cover_matrix_and_are_registered(self):
        emitted = emitted_combinations(self.out)
        _, roles = contribution_contract()
        expected = {(tag, role) for tag in RELATION_TAGS
                    for role in {None} | roles}
        self.assertEqual(emitted, expected)
        registered = parse_grammar(GRAMMAR)
        for (tag, role) in emitted:
            self.assertIn(("Parent", role), registered[tag])

    def test_stock_html_export_passes(self):
        r = subprocess.run(
            [str(STRICTDOC), "export", str(self.out),
             "--formats", "html", "--output-dir", str(self.tmp / "html")],
            capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertNotIn("not registered", r.stdout + r.stderr)

    def test_stock_reqif_export_passes(self):
        r = subprocess.run(
            [str(STRICTDOC), "export", str(self.out),
             "--formats", "reqif-sdoc", "--reqif-enable-mid",
             "--output-dir", str(self.tmp / "reqif")],
            capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertNotIn("not registered", r.stdout + r.stderr)


class TestEstablishedStateStability(unittest.TestCase):
    """Identifier stability: with an established state (the WP1
    fixture's approved splits), regeneration under the fixed
    grammar reproduces every UID/MID byte-for-byte. The grammar
    is not an input to MID derivation, and no generator code
    changed — this pins that the fix cannot move the formal
    run's 109 permanently assigned child UIDs."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="strictdoc-fp30s-"))
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.elements = self.tmp / "elements.json"
        shutil.copy(FIX / "wp1" / "elements.json", self.elements)
        self.state = self.tmp / "state.json"

    def generate(self, out):
        # --bootstrap: the WP1 fixture carries parts and the first
        # generation is the stage-1 bootstrap (no state file yet);
        # on the second run the state exists and the flag is inert
        # (same pattern as test_approval_and_carry.py).
        return run("strictdoc_generate.py",
                   "--elements", self.elements,
                   "--grammar", GRAMMAR,
                   "--out", out, "--state", self.state, "--bootstrap")

    def test_regeneration_reproduces_established_ids(self):
        out1, out2 = self.tmp / "sdoc1", self.tmp / "sdoc2"
        r = self.generate(out1)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        state1 = json.loads(self.state.read_text(encoding="utf-8"))
        self.assertTrue(state1.get("mids"),
                        "WP1 bootstrap must establish MIDs")
        bytes1 = {p.name: p.read_bytes()
                  for p in sorted(out1.glob("*.sdoc"))}
        r = self.generate(out2)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        state2 = json.loads(self.state.read_text(encoding="utf-8"))
        bytes2 = {p.name: p.read_bytes()
                  for p in sorted(out2.glob("*.sdoc"))}
        self.assertEqual(state2.get("mids"), state1.get("mids"))
        self.assertEqual(bytes2, bytes1)


if __name__ == "__main__":
    unittest.main()
