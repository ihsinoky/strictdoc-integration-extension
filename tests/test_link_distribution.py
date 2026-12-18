"""Link distribution tests (stage-2 WP6; criteria GC-L3/GC-L4/GC-L5).

The link model is inverted from parent-level to finest-level:

- a split proposal for a relation-carrying element must distribute
  every relation it touches over the children (or retain it at the
  parent, with a reason, as a flagged exception) — a proposal
  missing distributions is invalid;
- the generator emits the distributed child-level relations; the
  parent keeps only its Refines structure and approved retentions;
- established splits from before WP6 (the fixture's FR-003) get no
  invented distributions: generation and verification name them as
  LINK DISTRIBUTION MIGRATION findings, with the coarse relations
  listed;
- the aggregator checks the projection both ways (UNREALIZED /
  ORPHAN-LINK) and emits the finest graph plus a derived parent
  rollup; the impact demonstration at the end computes the before /
  after impact sets of a change to FR-003.1 from those tool
  outputs: parent-granularity reading implicates 12 nodes, the
  finest-level graph exactly 5.

Run: python3 -m unittest discover -s tests -v   (from the plugin root)
"""

import json
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

PLUGIN_ROOT = Path(__file__).resolve().parent.parent
TOOLS = PLUGIN_ROOT / "tools"
FIX = PLUGIN_ROOT / "tests" / "fixtures"
INTENT = "intent-link-distribution-test"
SCOPE = "strictdoc-integration-extension-traceability"
NODE_TAGS = ("REQUIREMENT", "DESIGN_ELEMENT", "VERIFICATION", "TEXT")


def run(tool, *args):
    return subprocess.run(
        [sys.executable, str(TOOLS / tool), *map(str, args)],
        capture_output=True, text=True)


def parse_sdoc(outdir):
    """uid -> list of (target, role) Parent relations. Role-less
    relations (no ROLE line) are flushed when the next relation or
    the block ends."""
    nodes = {}
    for path in sorted(Path(outdir).glob("*.sdoc")):
        uid = None
        in_rel = False
        pending = None

        def flush():
            nonlocal pending
            if pending is not None and uid is not None:
                nodes[uid].append((pending["value"], pending["role"]))
            pending = None

        for line in path.read_text().splitlines():
            m = re.fullmatch(r"\[([A-Z_]+)\]", line)
            if m and m.group(1) in NODE_TAGS:
                flush()
                uid = None
                in_rel = False
                continue
            if line.startswith("[["):
                flush()
                uid = None
                in_rel = False
                continue
            if line.startswith("UID: "):
                uid = line[5:]
                nodes.setdefault(uid, [])
            elif line == "RELATIONS:":
                in_rel = True
            elif in_rel and line.startswith("- TYPE: "):
                flush()
                pending = {"value": None, "role": None}
            elif in_rel and line.startswith("  VALUE: "):
                pending["value"] = line[9:]
            elif in_rel and line.startswith("  ROLE: "):
                pending["role"] = line[8:]
            elif line == "":
                flush()
                in_rel = False
        flush()
    return nodes


def count_nodes(outdir):
    n = 0
    for f in Path(outdir).glob("*.sdoc"):
        for line in f.read_text().splitlines():
            if line.strip() in tuple(f"[{t}]" for t in NODE_TAGS):
                n += 1
    return n


class LinkDistributionBase(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="strictdoc-wp6-"))
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.elements = self.tmp / "elements.json"
        shutil.copy(FIX / "wp1" / "elements.json", self.elements)
        self.proposals = FIX / "wp1" / "proposals-run1.json"
        self.state = self.tmp / "state.json"
        self.out = self.tmp / "sdoc"

    def generate(self, elements=None, out=None):
        return run("strictdoc_generate.py",
                   "--elements", elements or self.elements,
                   "--grammar", TOOLS / "aidlc_grammar.sgra",
                   "--out", out or self.out, "--state", self.state,
                   "--bootstrap")

    def baseline(self):
        r = self.generate()
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(count_nodes(self.out), 30)
        return r

    def record(self, proposals):
        out = self.tmp / "approval.json"
        r = run("strictdoc_record_approval.py",
                "--elements", self.elements, "--state", self.state,
                "--intent", INTENT, "--scope", SCOPE,
                "--approver", "po.test", "--out", out, proposals)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        return out

    def apply(self, proposals, approval=None, dry_run=False):
        args = ["--elements", self.elements, "--state", self.state]
        if dry_run:
            args.append("--dry-run")
        if approval is not None:
            args += ["--approval", approval, "--intent", INTENT,
                     "--scope", SCOPE]
        args.append(proposals)
        return run("strictdoc_apply_proposals.py", *args)

    def establish(self, proposals=None):
        """baseline -> record -> apply -> generate, with the given
        proposals (default: the WP1 fixture run-1 set)."""
        self.baseline()
        proposals = proposals or self.proposals
        approval = self.record(proposals)
        r = self.apply(proposals, approval=approval)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        r = self.generate()
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(count_nodes(self.out), 38)
        return r

    def variant(self, mutate):
        data = json.loads(self.proposals.read_text())
        mutate(data)
        path = self.tmp / "proposals-variant.json"
        path.write_text(json.dumps(data))
        return path

    def aggregate(self, elements=None):
        out = self.tmp / "aggregation.json"
        r = run("strictdoc_aggregate.py",
                "--elements", elements or self.elements,
                "--segments", FIX / "wp1" / "traceability",
                "--out", out)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        return json.loads(out.read_text())


class TestDistributionValidation(LinkDistributionBase):

    def test_missing_distribution_is_invalid(self):
        """A split proposal for a relation-carrying parent without
        distributions for every touched relation is refused, in
        dry-run and in apply mode, naming the unclaimed relation."""
        def strip(data):
            for dec in data["decisions"]:
                if dec["parent"] == "FR-005":
                    del dec["link_distributions"]
        proposals = self.variant(strip)
        self.baseline()
        r = self.apply(proposals, dry_run=True)
        self.assertEqual(r.returncode, 1, r.stdout)
        self.assertIn("FR-005", r.stdout)
        self.assertIn("US-001", r.stdout)
        self.assertIn("must distribute every relation", r.stdout)
        approval = self.record(proposals)
        before = self.elements.read_bytes()
        r = self.apply(proposals, approval=approval)
        self.assertEqual(r.returncode, 1, r.stdout)
        self.assertEqual(self.elements.read_bytes(), before)

    def test_retention_without_reason_is_invalid(self):
        def retain(data):
            for dec in data["decisions"]:
                if dec["parent"] == "FR-006":
                    entry = dec["link_distributions"][0]
                    del entry["endpoints"]
                    entry["retain_parent"] = True
        proposals = self.variant(retain)
        self.baseline()
        r = self.apply(proposals, dry_run=True)
        self.assertEqual(r.returncode, 1, r.stdout)
        self.assertIn("without a stated reason", r.stdout)

    def test_retention_with_non_string_reason_is_invalid(self):
        """A reason must be a stated string: an object such as
        {"note": null} is not a reason, however truthy its string
        conversion (Codex review of WP6, claim 4)."""
        def retain(data):
            for dec in data["decisions"]:
                if dec["parent"] == "FR-006":
                    entry = dec["link_distributions"][0]
                    del entry["endpoints"]
                    entry["retain_parent"] = True
                    entry["reason"] = {"note": None}
        proposals = self.variant(retain)
        self.baseline()
        r = self.apply(proposals, dry_run=True)
        self.assertEqual(r.returncode, 1, r.stdout)
        self.assertIn("without a stated reason", r.stdout)


class TestDistributionApplied(LinkDistributionBase):

    def test_relations_live_at_the_finest_level(self):
        gen = self.establish()
        # The established FR-003 split predates distribution: the
        # generation names it, with its coarse relation, instead of
        # inventing a distribution.
        self.assertIn("LINK DISTRIBUTION MIGRATION", gen.stdout)
        self.assertIn("FR-003", gen.stdout)
        self.assertIn("FR-003 -> US-001", gen.stdout)

        nodes = parse_sdoc(self.out)
        # Distributed: parents no longer carry the moved relations.
        self.assertNotIn(("US-001", "Refines"), nodes["FR-005"])
        self.assertNotIn(("US-001", "Refines"), nodes["FR-006"])
        self.assertNotIn(("FR-003", "Implements"), nodes["DE-007"])
        self.assertNotIn(("U-3", None), nodes["DE-007"])
        # Children carry exactly their distributed shares.
        for child in ("FR-005.1", "FR-005.2", "FR-005.3"):
            self.assertIn(("US-001", "Refines"), nodes[child])
            self.assertIn(("FR-005", "Refines"), nodes[child])
        for child in ("DE-007.1", "DE-007.2"):
            self.assertIn(("FR-003.1", "Implements"), nodes[child])
            self.assertIn(("U-3", None), nodes[child])
            self.assertIn(("DE-007", "Refines"), nodes[child])
        # The migration parent's own relation is untouched.
        self.assertIn(("US-001", "Refines"), nodes["FR-003"])
        # The state records the approved distributions; FR-003 has
        # none recorded (nothing was invented for it).
        state = json.loads(self.state.read_text())
        recorded = state.get("link_distributions", {})
        self.assertEqual(sorted(recorded), ["DE-007", "FR-005", "FR-006"])
        proposals = json.loads(self.proposals.read_text())
        for dec in proposals["decisions"]:
            if dec.get("link_distributions"):
                self.assertEqual(recorded[dec["parent"]],
                                 dec["link_distributions"])

    def test_tampered_distribution_record_refused(self):
        self.establish()
        data = json.loads(self.elements.read_text())
        for el in data["elements"]:
            if el["uid"] == "FR-005":
                el["link_distributions"][0]["endpoints"] = [
                    {"holder": "FR-005.1", "target": "US-001"}]
        self.elements.write_text(json.dumps(data))
        r = self.generate()
        self.assertEqual(r.returncode, 1, r.stdout)
        self.assertIn("link distributions recorded in the element data "
                      "for FR-005 differ", r.stdout)


class TestRetentionException(LinkDistributionBase):

    def test_retention_is_applied_and_flagged(self):
        def retain(data):
            for dec in data["decisions"]:
                if dec["parent"] == "FR-006":
                    entry = dec["link_distributions"][0]
                    del entry["endpoints"]
                    entry["retain_parent"] = True
                    entry["reason"] = ("The story refinement is a property "
                                       "of the indication set as a whole.")
        proposals = self.variant(retain)
        self.establish(proposals)
        nodes = parse_sdoc(self.out)
        # Retained: the parent still carries it, the children do not.
        self.assertIn(("US-001", "Refines"), nodes["FR-006"])
        for child in ("FR-006.1", "FR-006.2", "FR-006.3"):
            self.assertNotIn(("US-001", "Refines"), nodes[child])
        # Flagged by the refinement verifier, in text and in JSON.
        report = self.tmp / "refinement.json"
        r = run("strictdoc_verify_refinement.py",
                "--generated", self.out, "--state", self.state,
                "--json-out", report, proposals)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("PARENT-RETAINED (GC-L3 exception, flagged)", r.stdout)
        verdict = json.loads(report.read_text())
        self.assertEqual(len(verdict["parent_retained"]), 1)
        self.assertEqual(verdict["parent_retained"][0]["holder"], "FR-006")

    def test_retention_flag_is_stable_across_verification_runs(self):
        """Fix package 10 (Codex review of WP6, claim 4): the flag
        derives from the state record, so a later verification whose
        already_refined decisions omit the restatement still flags
        the retention the state records."""
        def retain(data):
            for dec in data["decisions"]:
                if dec["parent"] == "FR-006":
                    entry = dec["link_distributions"][0]
                    del entry["endpoints"]
                    entry["retain_parent"] = True
                    entry["reason"] = ("The story refinement is a property "
                                       "of the indication set as a whole.")
        proposals = self.variant(retain)
        self.establish(proposals)

        def omit(data):
            for dec in data["decisions"]:
                if dec["action"] == "split":
                    dec["action"] = "already_refined"
                    dec.pop("parts", None)
                    dec.pop("link_distributions", None)
        later = self.variant(omit)
        report = self.tmp / "refinement-later.json"
        r = run("strictdoc_verify_refinement.py",
                "--generated", self.out, "--state", self.state,
                "--json-out", report, later)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("PARENT-RETAINED (GC-L3 exception, flagged)", r.stdout)
        self.assertIn("FR-006", r.stdout)
        verdict = json.loads(report.read_text())
        self.assertEqual(len(verdict["parent_retained"]), 1)
        self.assertEqual(verdict["parent_retained"][0]["holder"], "FR-006")
        self.assertEqual(verdict["parent_retained"][0]["target"], "US-001")


class TestMigrationFinding(LinkDistributionBase):

    def test_verify_refinement_names_the_migration(self):
        self.establish()
        report = self.tmp / "refinement.json"
        r = run("strictdoc_verify_refinement.py",
                "--generated", self.out, "--state", self.state,
                "--json-out", report, self.proposals)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("MIGRATION (link distribution)", r.stdout)
        verdict = json.loads(report.read_text())
        findings = {f["parent"]: f["relations"]
                    for f in verdict["migration_findings"]}
        self.assertIn("FR-003", findings)
        self.assertIn("FR-003 -> US-001", findings["FR-003"])


class TestProjection(LinkDistributionBase):

    def test_projection_clean_then_both_directions(self):
        self.establish()
        agg = self.aggregate()
        kinds = [f["kind"] for f in agg["findings"]]
        self.assertNotIn("UNREALIZED", kinds)
        self.assertNotIn("ORPHAN-LINK", kinds)
        # The derived parent rollup is labelled derived.
        self.assertTrue(agg["parent_links_derived"]["derived"])

        # Direction 1: delete a finest link that realises a recorded
        # parent-level link -> UNREALIZED names the parent link.
        data = json.loads(self.elements.read_text())
        for el in data["elements"]:
            if el["uid"] == "DE-004":
                el["parents"] = [p for p in el["parents"]
                                 if p["uid"] != "FR-003.2"]
        broken = self.tmp / "elements-unrealized.json"
        broken.write_text(json.dumps(data))
        agg = self.aggregate(elements=broken)
        unreal = [f for f in agg["findings"] if f["kind"] == "UNREALIZED"]
        self.assertTrue(any("DE-004 -> FR-003" in f["detail"]
                            for f in unreal), agg["findings"])

        # Direction 2: invent a child-level link no record backs ->
        # ORPHAN-LINK names the finest link and its projection.
        data = json.loads(self.elements.read_text())
        for el in data["elements"]:
            if el["uid"] == "FR-005":
                el["parts"][0]["parents"] = [
                    {"uid": "DE-001", "role": "Implements"}]
        broken = self.tmp / "elements-orphan.json"
        broken.write_text(json.dumps(data))
        agg = self.aggregate(elements=broken)
        orphans = [f for f in agg["findings"] if f["kind"] == "ORPHAN-LINK"]
        self.assertTrue(any("FR-005.1 -> DE-001" in f["detail"]
                            for f in orphans), agg["findings"])


class TestImpactDemonstration(LinkDistributionBase):

    def test_impact_sets_before_and_after(self):
        """Computed from the aggregator's own outputs: the parent
        rollup view (the pre-WP6 reading) vs the finest graph."""
        self.establish()
        agg = self.aggregate()
        data = json.loads(self.elements.read_text())
        children = {}
        for el in data["elements"]:
            for part in el.get("parts", []):
                children[part["uid"]] = el["uid"]

        def closure(edges, start):
            incoming = {}
            for h, t in edges:
                incoming.setdefault(t, set()).add(h)
            seen, frontier = {start}, [start]
            while frontier:
                nxt = []
                for node in frontier:
                    for h in incoming.get(node, ()):
                        if h not in seen:
                            seen.add(h)
                            nxt.append(h)
                frontier = nxt
            return seen

        def is_decomp(h, t, role):
            return role == "Refines" and children.get(h) == t

        finest_edges = [(l["holder"], l["target"])
                        for l in agg["finest_links"]
                        if not is_decomp(l["holder"], l["target"], l["role"])]
        after = closure(finest_edges, "FR-003.1")
        self.assertEqual(after, {"FR-003.1", "DE-003", "VT-003",
                                 "DE-007.1", "DE-007.2"})

        parent_edges = [(l["holder"], l["target"])
                        for l in agg["parent_links_derived"]["links"]
                        if l["holder"] != l["target"]]
        rolled = closure(parent_edges, "FR-003")
        before = set(rolled)
        for node in rolled:
            before.update(c for c, p in children.items() if p == node)
        self.assertEqual(before, {
            "FR-003", "FR-003.1", "FR-003.2", "FR-003.3",
            "DE-003", "DE-004", "DE-005", "DE-007", "DE-007.1", "DE-007.2",
            "VT-003", "VT-004"})
        self.assertEqual(len(before), 12)
        self.assertEqual(len(after), 5)


if __name__ == "__main__":
    unittest.main()
