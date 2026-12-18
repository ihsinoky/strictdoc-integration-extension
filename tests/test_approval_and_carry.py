"""Approval-binding and fresh-slice carry tests for the packaged tools.

Closes the Codex WP2-review findings
(docs/reviews/plugin-packaging-review-codex.md):

- High: the apply command accepted any proposal file with no
  approval at all. Application is now bound to an approval record
  (strictdoc_record_approval.py) carrying the proposals file's
  sha256, the intent, the scope, the approver and a timestamp;
  the record is single-use (consumed on apply), and the generator
  refuses element data carrying a split no approved application
  produced.
- Medium: a rerun from freshly assembled element slices (which do
  not carry established parts) passed validation and apply, then
  failed generation. Established parts are now recorded in the
  state (established_parts) and carried into the working set by
  both the apply tool and the generator; the fresh-slice rerun
  produces byte-identical output.

Run: python3 -m unittest discover -s tests -v   (from the plugin root)
"""

import copy
import hashlib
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
INTENT = "intent-approval-test"
SCOPE = "strictdoc-integration-extension-traceability"
APPROVER = "po.test"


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


class ApprovalBase(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="strictdoc-approval-"))
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.elements = self.tmp / "elements.json"
        shutil.copy(FIX / "wp1" / "elements.json", self.elements)
        self.proposals = FIX / "wp1" / "proposals-run1.json"
        self.state = self.tmp / "state.json"
        self.out = self.tmp / "sdoc"

    def generate(self, elements=None, out=None, state=None):
        # --bootstrap: the WP1 fixture data carries FR-003's parts,
        # and the first generation here is the stage-1 bootstrap
        # (no state file). Since fix package 7 (F3) bootstrap
        # minting requires the explicit flag; on later runs (state
        # present) the flag is inert.
        return run("strictdoc_generate.py",
                   "--elements", elements or self.elements,
                   "--grammar", TOOLS / "aidlc_grammar.sgra",
                   "--out", out or self.out, "--state", state or self.state,
                   "--bootstrap")

    def baseline(self):
        """First generation: no state file exists yet (bootstrap)."""
        r = self.generate()
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(count_nodes(self.out), 30)

    def record(self, proposals=None, intent=INTENT, scope=SCOPE,
               out=None, elements=None, state=None):
        out = out or (self.tmp / "approval.json")
        r = run("strictdoc_record_approval.py",
                "--elements", elements or self.elements,
                "--state", state or self.state,
                "--intent", intent, "--scope", scope,
                "--approver", APPROVER, "--out", out,
                proposals or self.proposals)
        return r, out

    def apply(self, proposals=None, approval=None, intent=INTENT,
              scope=SCOPE, elements=None, dry_run=False):
        args = ["--elements", elements or self.elements,
                "--state", self.state]
        if dry_run:
            args.append("--dry-run")
        if approval is not None:
            args += ["--approval", approval]
        if intent is not None:
            args += ["--intent", intent]
        if scope is not None:
            args += ["--scope", scope]
        args.append(proposals or self.proposals)
        return run("strictdoc_apply_proposals.py", *args)

    def establish(self):
        """The full approved flow: baseline, record, apply, generate."""
        self.baseline()
        r, approval = self.record()
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        r = self.apply(approval=approval)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        r = self.generate()
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(count_nodes(self.out), 38)
        return approval


class TestApprovalBinding(ApprovalBase):

    def test_apply_without_approval_refused(self):
        """The review's exact exploit shape: only --elements/--state
        and a proposal path. Must refuse and write nothing."""
        self.baseline()
        before = self.elements.read_bytes()
        r = run("strictdoc_apply_proposals.py",
                "--elements", self.elements, "--state", self.state,
                self.proposals)
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("approval", r.stdout)
        self.assertEqual(self.elements.read_bytes(), before)
        state = json.loads(self.state.read_text())
        self.assertNotIn("applied", state)

    def test_missing_record_file_refused(self):
        self.baseline()
        r = self.apply(approval=self.tmp / "no-such-record.json")
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("does not exist", r.stdout)

    def test_tampered_proposal_after_approval_refused(self):
        self.baseline()
        r, approval = self.record()
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        proposals = json.loads(self.proposals.read_text())
        proposals["decisions"][0]["notes"] = "edited after approval"
        tampered = self.tmp / "proposals-tampered.json"
        tampered.write_text(json.dumps(proposals, indent=2))
        before = self.elements.read_bytes()
        r = self.apply(proposals=tampered, approval=approval)
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("changed since approval", r.stdout)
        self.assertEqual(self.elements.read_bytes(), before)
        # A refused apply must not consume the record.
        record = json.loads(approval.read_text())
        self.assertNotIn("consumed", record)

    def test_record_for_other_intent_or_scope_refused(self):
        self.baseline()
        r, approval = self.record(intent="intent-A")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        r = self.apply(approval=approval, intent="intent-B")
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("belongs to", r.stdout)
        r, approval2 = self.record(scope="some-other-scope",
                                   out=self.tmp / "approval2.json")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        r = self.apply(approval=approval2, scope=SCOPE)
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("belongs to", r.stdout)

    def test_correct_record_applies_journals_and_consumes(self):
        self.baseline()
        r, approval = self.record()
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        r = self.apply(approval=approval)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        elements = json.loads(self.elements.read_text())
        parts = {e["uid"]: len(e["parts"]) for e in elements["elements"]
                 if e.get("parts")}
        self.assertEqual(parts["FR-005"], 3)
        self.assertEqual(parts["FR-006"], 3)
        self.assertEqual(parts["DE-007"], 2)
        state = json.loads(self.state.read_text())
        self.assertEqual(len(state["applied"]), 1)
        entry = state["applied"][0]
        digest = hashlib.sha256(self.proposals.read_bytes()).hexdigest()
        self.assertEqual(entry["proposals_sha256"], digest)
        self.assertEqual(set(entry["splits"]), {"FR-005", "FR-006", "DE-007"})
        self.assertEqual(entry["approval"]["approver"], APPROVER)
        self.assertIn("FR-005", state["established_parts"])
        record = json.loads(approval.read_text())
        self.assertIn("consumed", record)
        r = self.generate()
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(count_nodes(self.out), 38)

    def test_consumed_record_cannot_be_reused(self):
        approval = self.establish()
        # A second, independent scenario (fresh elements + baseline
        # state): the same record must not authorise a second apply.
        tmp2 = Path(tempfile.mkdtemp(prefix="strictdoc-approval2-"))
        self.addCleanup(shutil.rmtree, tmp2, ignore_errors=True)
        elements2 = tmp2 / "elements.json"
        shutil.copy(FIX / "wp1" / "elements.json", elements2)
        state2 = tmp2 / "state.json"
        r = run("strictdoc_generate.py", "--elements", elements2,
                "--grammar", TOOLS / "aidlc_grammar.sgra",
                "--out", tmp2 / "sdoc", "--state", state2, "--bootstrap")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        r = run("strictdoc_apply_proposals.py",
                "--elements", elements2, "--state", state2,
                "--approval", approval, "--intent", INTENT,
                "--scope", SCOPE, self.proposals)
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("already consumed", r.stdout)

    def test_generator_refuses_unapproved_new_split(self):
        """Hand-editing parts into the element data (bypassing apply)
        must not mint child identifiers once a state exists."""
        self.baseline()
        proposals = json.loads(self.proposals.read_text())
        parts = {d["parent"]: d["parts"] for d in proposals["decisions"]
                 if d.get("action") == "split"}
        data = json.loads(self.elements.read_text())
        for el in data["elements"]:
            if el["uid"] in parts:
                el["parts"] = parts[el["uid"]]
        edited = self.tmp / "elements-hand-edited.json"
        edited.write_text(json.dumps(data, indent=2))
        out = self.tmp / "sdoc-hand-edited"
        r = self.generate(elements=edited, out=out)
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("approval", r.stdout)
        self.assertEqual(list(out.glob("*.sdoc")), [])

    def test_dry_run_needs_no_approval(self):
        """Pre-gate validation stays approval-free and read-only."""
        self.baseline()
        r = self.apply(dry_run=True, approval=None, intent=None, scope=None)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)

    def test_record_refuses_to_overwrite_unconsumed(self):
        r, approval = self.record()
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        r, _ = self.record(out=approval)
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("unconsumed", r.stdout)


class TestFreshSliceCarry(ApprovalBase):

    def fresh_inputs(self):
        """Simulate a rerun assembled from fresh per-stage slices:
        same elements, but no parts anywhere; the four established
        parents are proposed as already_refined."""
        data = json.loads(self.elements.read_text())
        parents = []
        for el in data["elements"]:
            if el.get("parts"):
                parents.append(el["uid"])
                el.pop("parts")
        fresh_elements = self.tmp / "elements-fresh.json"
        fresh_elements.write_text(json.dumps(data, indent=2))
        proposals = json.loads(self.proposals.read_text())
        for d in proposals["decisions"]:
            if d["parent"] in parents:
                d["action"] = "already_refined"
                d.pop("parts", None)
        fresh_proposals = self.tmp / "proposals-fresh.json"
        fresh_proposals.write_text(json.dumps(proposals, indent=2))
        return fresh_elements, fresh_proposals, parents

    def test_fresh_slice_rerun_byte_identical(self):
        self.establish()
        continuous = {f.name: f.read_bytes() for f in self.out.glob("*.sdoc")}
        state_before = json.loads(self.state.read_text())

        fresh_elements, fresh_proposals, parents = self.fresh_inputs()
        self.assertEqual(sorted(parents),
                         ["DE-007", "FR-003", "FR-005", "FR-006"])

        r = self.apply(proposals=fresh_proposals, elements=fresh_elements,
                       dry_run=True, approval=None, intent=None, scope=None)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("carried", r.stdout)

        r, approval = self.record(proposals=fresh_proposals,
                                  elements=fresh_elements,
                                  out=self.tmp / "approval-fresh.json")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        r = self.apply(proposals=fresh_proposals, elements=fresh_elements,
                       approval=approval)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("carried established parts for FR-005", r.stdout)
        completed = json.loads(fresh_elements.read_text())
        restored = {e["uid"] for e in completed["elements"] if e.get("parts")}
        self.assertEqual(restored, set(parents))

        out = self.tmp / "sdoc-fresh"
        r = self.generate(elements=fresh_elements, out=out)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        rerun = {f.name: f.read_bytes() for f in out.glob("*.sdoc")}
        self.assertEqual(continuous, rerun)
        state_after = json.loads(self.state.read_text())
        self.assertEqual(state_before["mids"], state_after["mids"])
        self.assertEqual(state_before["splits"], state_after["splits"])

    def test_generator_carries_without_apply(self):
        """Safety net: even if the working set reaches generation
        incomplete, the generator carries from the state record."""
        self.establish()
        continuous = {f.name: f.read_bytes() for f in self.out.glob("*.sdoc")}
        fresh_elements, _, _ = self.fresh_inputs()
        out = self.tmp / "sdoc-carried"
        r = self.generate(elements=fresh_elements, out=out)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("carried established parts for FR-005", r.stdout)
        rerun = {f.name: f.read_bytes() for f in out.glob("*.sdoc")}
        self.assertEqual(continuous, rerun)

    def pristine_inputs(self):
        """The documented fresh-stage-slice workflow rebuilt from
        the PRISTINE fixture (fix package 10): the fixture file as
        authored — coarse parent-level relations in place, no
        element-side distribution records anywhere — with all
        inline parts removed and the four established parents
        proposed as already_refined, their recorded distributions
        restated verbatim. Unlike fresh_inputs() (which starts
        from the applied working set, where the records and the
        coarse-link removals already exist), nothing here has been
        through an application: the carry must re-apply everything
        the state records."""
        data = json.loads((FIX / "wp1" / "elements.json").read_text())
        for el in data["elements"]:
            el.pop("parts", None)
            self.assertNotIn("link_distributions", el)
        by_uid = {e["uid"]: e for e in data["elements"]}
        # Pin the pristine shape: the coarse relations the recorded
        # distributions cover are still present at parent level.
        self.assertEqual(
            {(p.get("uid"), p.get("role"))
             for p in by_uid["DE-007"]["parents"]},
            {("U-3", None), ("FR-003", "Implements")})
        self.assertEqual(
            {(p.get("uid"), p.get("role"))
             for p in by_uid["FR-005"]["parents"]},
            {("US-001", "Refines")})
        fresh_elements = self.tmp / "elements-pristine.json"
        fresh_elements.write_text(json.dumps(data, indent=2))
        proposals = json.loads(self.proposals.read_text())
        parents = []
        for d in proposals["decisions"]:
            if d["action"] in ("split", "already_refined"):
                parents.append(d["parent"])
                d["action"] = "already_refined"
                d.pop("parts", None)
        fresh_proposals = self.tmp / "proposals-pristine.json"
        fresh_proposals.write_text(json.dumps(proposals, indent=2))
        return fresh_elements, fresh_proposals, parents

    def test_fresh_slice_from_pristine_byte_identical(self):
        self.establish()
        continuous = {f.name: f.read_bytes() for f in self.out.glob("*.sdoc")}
        state_before = json.loads(self.state.read_text())

        fresh_elements, fresh_proposals, parents = self.pristine_inputs()
        self.assertEqual(sorted(parents),
                         ["DE-007", "FR-003", "FR-005", "FR-006"])

        r = self.apply(proposals=fresh_proposals, elements=fresh_elements,
                       dry_run=True, approval=None, intent=None, scope=None)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("would be restored", r.stdout)

        r, approval = self.record(proposals=fresh_proposals,
                                  elements=fresh_elements,
                                  out=self.tmp / "approval-pristine.json")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        r = self.apply(proposals=fresh_proposals, elements=fresh_elements,
                       approval=approval)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("restored the link distributions recorded for "
                      "DE-007", r.stdout)
        self.assertIn("replaced the coarse relation DE-007 -> FR-003",
                      r.stdout)

        # The carry re-applied the state record to the fresh set:
        # records restored verbatim, covered coarse relations gone.
        completed = json.loads(fresh_elements.read_text())
        by_uid = {e["uid"]: e for e in completed["elements"]}
        state = json.loads(self.state.read_text())
        for parent in ("DE-007", "FR-005", "FR-006"):
            self.assertEqual(by_uid[parent]["link_distributions"],
                             state["link_distributions"][parent])
        self.assertEqual(by_uid["DE-007"].get("parents"), [])
        self.assertEqual(by_uid["FR-005"].get("parents"), [])
        self.assertEqual(by_uid["FR-006"].get("parents"), [])
        restored = {e["uid"] for e in completed["elements"] if e.get("parts")}
        self.assertEqual(restored, set(parents))

        out = self.tmp / "sdoc-pristine"
        r = self.generate(elements=fresh_elements, out=out)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        rerun = {f.name: f.read_bytes() for f in out.glob("*.sdoc")}
        self.assertEqual(continuous, rerun)
        state_after = json.loads(self.state.read_text())
        self.assertEqual(state_before["mids"], state_after["mids"])
        self.assertEqual(state_before["splits"], state_after["splits"])

    def test_generator_carries_from_pristine_without_apply(self):
        """Safety net on the pristine set: generation alone must
        restore the records and replace the covered coarse
        relations, reproducing the continuous run byte-for-byte."""
        self.establish()
        continuous = {f.name: f.read_bytes() for f in self.out.glob("*.sdoc")}
        fresh_elements, _, _ = self.pristine_inputs()
        out = self.tmp / "sdoc-carried-pristine"
        r = self.generate(elements=fresh_elements, out=out)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("carried established parts for FR-005", r.stdout)
        self.assertIn("restored the link distributions recorded for "
                      "FR-005", r.stdout)
        self.assertIn("replaced the coarse relation DE-007 -> FR-003",
                      r.stdout)
        rerun = {f.name: f.read_bytes() for f in out.glob("*.sdoc")}
        self.assertEqual(continuous, rerun)

    def aggregate(self, elements):
        out = self.tmp / "aggregation.json"
        r = run("strictdoc_aggregate.py",
                "--elements", elements,
                "--segments", FIX / "wp1" / "traceability",
                "--out", out)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        return json.loads(out.read_text())

    def impact(self, agg, elements_path, seed="FR-003.1"):
        """Reverse reachability over the aggregator's finest graph,
        decomposition relations excluded, seed included — the
        impact reading of docs/design/link-distribution.md §4."""
        data = json.loads(Path(elements_path).read_text())
        children = {}
        for el in data["elements"]:
            for part in el.get("parts", []):
                children[part["uid"]] = el["uid"]
        incoming = {}
        for link in agg["finest_links"]:
            if link["role"] == "Refines" and \
                    children.get(link["holder"]) == link["target"]:
                continue
            incoming.setdefault(link["target"], set()).add(link["holder"])
        seen, frontier = {seed}, [seed]
        while frontier:
            nxt = []
            for node in frontier:
                for h in incoming.get(node, ()):
                    if h not in seen:
                        seen.add(h)
                        nxt.append(h)
            frontier = nxt
        return seen

    @staticmethod
    def count_relations(outdir):
        n = 0
        for f in Path(outdir).glob("*.sdoc"):
            for line in f.read_text().splitlines():
                if line.startswith("- TYPE: "):
                    n += 1
        return n

    def step1_inputs(self, restate=True):
        """The documented stage workflow (strictdoc-integration-extension-refinement
        Step 1): assemble the working set from the PRISTINE fixture
        and copy the saved established_parts into it — exactly as
        stored in the state, a content record (uid/title/
        statement, no relations) — BEFORE validation and approval.
        The four established parents are proposed as
        already_refined; `restate` selects whether their recorded
        distributions are restated verbatim or omitted (fix
        package 11: the distribution reapplication must be
        complete on this path too, not only when the tools fill
        the parts themselves)."""
        data = json.loads((FIX / "wp1" / "elements.json").read_text())
        saved = json.loads(self.state.read_text())["established_parts"]
        for el in data["elements"]:
            el.pop("parts", None)
            self.assertNotIn("link_distributions", el)
            if el["uid"] in saved:
                el["parts"] = copy.deepcopy(saved[el["uid"]])
                for part in el["parts"]:
                    self.assertNotIn("parents", part)
        fresh_elements = self.tmp / "elements-step1.json"
        fresh_elements.write_text(json.dumps(data, indent=2))
        proposals = json.loads(self.proposals.read_text())
        parents = []
        for d in proposals["decisions"]:
            if d["action"] in ("split", "already_refined"):
                parents.append(d["parent"])
                d["action"] = "already_refined"
                d.pop("parts", None)
                if not restate:
                    d.pop("link_distributions", None)
        fresh_proposals = self.tmp / "proposals-step1.json"
        fresh_proposals.write_text(json.dumps(proposals, indent=2))
        return fresh_elements, fresh_proposals, parents

    def _step1_run(self, restate):
        self.establish()
        continuous = {f.name: f.read_bytes() for f in self.out.glob("*.sdoc")}
        self.assertEqual(self.count_relations(self.out), 46)

        fresh_elements, fresh_proposals, parents = \
            self.step1_inputs(restate=restate)
        self.assertEqual(sorted(parents),
                         ["DE-007", "FR-003", "FR-005", "FR-006"])

        r = self.apply(proposals=fresh_proposals, elements=fresh_elements,
                       dry_run=True, approval=None, intent=None, scope=None)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("10 distributed relation(s) would be restored",
                      r.stdout)

        r, approval = self.record(proposals=fresh_proposals,
                                  elements=fresh_elements,
                                  out=self.tmp / "approval-step1.json")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        r = self.apply(proposals=fresh_proposals, elements=fresh_elements,
                       approval=approval)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("restored the distributed relation "
                      "DE-007.1 -> FR-003.1", r.stdout)

        out = self.tmp / "sdoc-step1"
        r = self.generate(elements=fresh_elements, out=out)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        rerun = {f.name: f.read_bytes() for f in out.glob("*.sdoc")}
        self.assertEqual(continuous, rerun)
        self.assertEqual(self.count_relations(out), 46)

        agg = self.aggregate(fresh_elements)
        kinds = [f["kind"] for f in agg["findings"]]
        self.assertNotIn("UNREALIZED", kinds)
        self.assertEqual(self.impact(agg, fresh_elements),
                         {"FR-003.1", "DE-003", "VT-003",
                          "DE-007.1", "DE-007.2"})

    def test_step1_copied_parts_byte_identical_restated(self):
        """Step-1 workflow, distributions restated verbatim: the
        parts were copied in beforehand, so no carry fills them —
        the distribution reapplication must still place all ten
        distributed child relations."""
        self._step1_run(restate=True)

    def test_step1_copied_parts_byte_identical_omitted(self):
        """Step-1 workflow, distributions omitted from the
        already_refined decisions: same expectation."""
        self._step1_run(restate=False)

    def test_generator_carries_step1_copied_parts(self):
        """Safety net on the Step-1 set: generation alone must
        ensure the distributed relations on the copied-in parts,
        reproducing the continuous run byte-for-byte."""
        self.establish()
        continuous = {f.name: f.read_bytes() for f in self.out.glob("*.sdoc")}
        fresh_elements, _, _ = self.step1_inputs(restate=True)
        out = self.tmp / "sdoc-carried-step1"
        r = self.generate(elements=fresh_elements, out=out)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("restored the distributed relation "
                      "DE-007.1 -> FR-003.1", r.stdout)
        rerun = {f.name: f.read_bytes() for f in out.glob("*.sdoc")}
        self.assertEqual(continuous, rerun)
        self.assertEqual(self.count_relations(out), 46)

    def test_step1_contradicting_part_relation_refused(self):
        """A copied-in part carrying a relation to a distributed
        target under a DIFFERENT role contradicts the recorded
        distribution: both tools refuse (tamper), neither silently
        overwrites nor drops it."""
        self.establish()
        fresh_elements, fresh_proposals, _ = self.step1_inputs(restate=True)
        data = json.loads(fresh_elements.read_text())
        for el in data["elements"]:
            if el["uid"] == "DE-007":
                # The record places DE-007.1 -> FR-003.1 with role
                # Implements; the working set claims Refines.
                el["parts"][0]["parents"] = [
                    {"uid": "FR-003.1", "role": "Refines"}]
        tampered = self.tmp / "elements-step1-tampered.json"
        tampered.write_text(json.dumps(data, indent=2))

        r = self.apply(proposals=fresh_proposals, elements=tampered,
                       dry_run=True, approval=None, intent=None, scope=None)
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("contradicts the state record", r.stdout)

        r = self.generate(elements=tampered,
                          out=self.tmp / "sdoc-step1-tampered")
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("contradicts the state record", r.stdout)

    def _step1_tampered_both_roles(self, roles):
        """Step-1 working set whose copied part DE-007.1 carries
        BOTH the recorded role and a conflicting one toward
        FR-003.1, in the given list order."""
        fresh_elements, fresh_proposals, _ = self.step1_inputs(restate=True)
        data = json.loads(fresh_elements.read_text())
        for el in data["elements"]:
            if el["uid"] == "DE-007":
                # The record places DE-007.1 -> FR-003.1 with role
                # Implements; the working set claims both roles.
                el["parts"][0]["parents"] = [
                    {"uid": "FR-003.1", "role": role} for role in roles]
        tampered = self.tmp / f"elements-step1-{roles[0]}-first.json"
        tampered.write_text(json.dumps(data, indent=2))
        return tampered, fresh_proposals

    def _assert_both_roles_refused(self, roles):
        tampered, fresh_proposals = self._step1_tampered_both_roles(roles)
        before = tampered.read_bytes()

        r = self.apply(proposals=fresh_proposals, elements=tampered,
                       dry_run=True, approval=None, intent=None, scope=None)
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("contradicts the state record", r.stdout)

        r, approval = self.record(
            proposals=fresh_proposals, elements=tampered,
            out=self.tmp / f"approval-step1-{roles[0]}-first.json")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        r = self.apply(proposals=fresh_proposals, elements=tampered,
                       approval=approval)
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("contradicts the state record", r.stdout)
        # A refused apply writes nothing and does not consume the
        # approval record.
        self.assertEqual(tampered.read_bytes(), before)
        self.assertNotIn("consumed", json.loads(approval.read_text()))

        out = self.tmp / f"sdoc-step1-{roles[0]}-first"
        r = self.generate(elements=tampered, out=out)
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("contradicts the state record", r.stdout)
        self.assertFalse(out.exists())

    def test_step1_contradiction_refused_recorded_role_first(self):
        """[Implements (recorded), Refines]: an extra role toward a
        distributed target contradicts the record even when the
        recorded relation appears first in the list — the refusal
        must not depend on list order (fix package 12)."""
        self.establish()
        self._assert_both_roles_refused(["Implements", "Refines"])

    def test_step1_contradiction_refused_conflicting_role_first(self):
        """[Refines, Implements (recorded)]: the same pair in the
        other order is refused identically."""
        self.establish()
        self._assert_both_roles_refused(["Refines", "Implements"])

    def test_legacy_state_without_recorded_content_fails_explicitly(self):
        """A legacy state records the FR-003 split but not its parts'
        content; with the parts also missing from the element data
        there is nothing to carry, and both tools must say so."""
        shutil.copy(FIX / "blind" / "state-stage1.json", self.state)
        data = json.loads(self.elements.read_text())
        for el in data["elements"]:
            if el["uid"] == "FR-003":
                el.pop("parts", None)
        stripped = self.tmp / "elements-stripped.json"
        stripped.write_text(json.dumps(data, indent=2))
        r = self.generate(elements=stripped)
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("FR-003", r.stdout)
        r = self.apply(elements=stripped, dry_run=True,
                       approval=None, intent=None, scope=None)
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("legacy", r.stdout)


if __name__ == "__main__":
    unittest.main()
