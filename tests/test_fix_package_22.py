"""Fix package 22 tests: the first Construction run reaches its
baselining gate (P1), and the doctor probes every StrictDoc
binary candidate for executability and the pinned version (P2).

Origin: Codex review of fix package 21, sections 4-5.

P1 replays the reviewer's exact scenario: an Inception baseline
is derived and frozen for the UNSCOPED (Inception-only) portion
of the Construction fixture, its state is copied forward, the
exact Construction fixture inputs are added, and Construction
Step 4 is replayed against the frozen Inception expectation.
Required behaviour:
- the combined verifier exits 0: the SDoc/ReqIF inventory checks
  run scoped to the baselined (Inception) documents, and the
  full-tree and per-Unit legs are named DEFER in the generation
  check (never silent, never integrity failures);
- the per-Unit verifier prints the named DEFER and exits 0 --
  no raw KeyError: 'construction';
- tampering with a baselined (Inception) document on that run
  is still caught (exit 1);
- after the amended expectation (Inception portion re-derived
  identically + the construction section) is frozen, the full
  combined and per-Unit verifications run and pass as in steady
  state, with no DEFER entries;
- a present-but-mismatched construction section remains an
  integrity failure.

P2 is the reviewer's doctor probe matrix: no candidate ->
advisory; the real pinned 0.32.2 via each route (STRICTDOC_BIN,
PATH, project .venv, project venv) -> silent; a non-executable
file via STRICTDOC_BIN or via .venv -> advisory; a PATH stand-in
reporting 0.30.0 -> advisory; a failed probe continues the
search to the next candidate.

Run: python3 -m unittest discover -s tests -v   (from the plugin root)
"""

import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

PLUGIN_ROOT = Path(__file__).resolve().parent.parent
REPO_ROOT = PLUGIN_ROOT.parent
TOOLS = PLUGIN_ROOT / "tools"
FIX = PLUGIN_ROOT / "tests" / "fixtures" / "construction"
STRICTDOC = Path(os.environ.get(
    "STRICTDOC_BIN", REPO_ROOT / "spike" / ".venv" / "bin" / "strictdoc"))
BUN = shutil.which("bun")


def run(tool, *args):
    return subprocess.run(
        [sys.executable, str(TOOLS / tool), *map(str, args)],
        capture_output=True, text=True)


def derive(tmp, name, elements, proposals, segments, stage_units=None):
    out = tmp / name
    args = ["--elements", elements, "--proposals", proposals,
            "--segments", segments, "--out", out]
    if stage_units:
        args += ["--stage-units", stage_units]
    r = run("strictdoc_expectation.py", *args)
    assert r.returncode == 0, r.stdout + r.stderr
    return out


def inception_slice(tmp):
    """The unscoped portion of the Construction fixture: the
    documents the element data lists without a Unit (requirements
    + design) and their elements -- the reviewer's Inception
    baseline inputs."""
    data = json.loads((FIX / "elements.json").read_text())
    docs = [d for d in data["documents"] if not d.get("unit")]
    doc_uids = {d["uid"] for d in docs}
    sliced = {
        "system": data["system"],
        "documents": docs,
        "elements": [e for e in data["elements"]
                     if e["doc"] in doc_uids],
    }
    elements = tmp / "inception-elements.json"
    elements.write_text(json.dumps(sliced, indent=2) + "\n")
    segments = tmp / "inception-segments"
    segments.mkdir()
    shutil.copy(FIX / "traceability" / "seg-requirements.json",
                segments / "seg-requirements.json")
    return elements, segments


@unittest.skipUnless(STRICTDOC.exists(),
                     "pinned StrictDoc (spike/.venv) not present")
class TestFirstConstructionRun(unittest.TestCase):
    """The reviewer's scenario, built once: Inception baseline
    frozen on the unscoped portion, state copied forward, then
    the expanded Construction tree generated from the same
    state."""

    @classmethod
    def setUpClass(cls):
        cls.tmp = Path(tempfile.mkdtemp(prefix="strictdoc-fp22-"))
        cls.addClassCleanup(shutil.rmtree, cls.tmp,
                            ignore_errors=True)
        tmp = cls.tmp
        cls.inc_elements, cls.inc_segments = inception_slice(tmp)
        # Derive and freeze the Inception baseline.
        cls.frozen_inc = derive(tmp, "expectation-inception.json",
                                cls.inc_elements, FIX / "proposals.json",
                                cls.inc_segments)
        inc = json.loads(cls.frozen_inc.read_text())
        assert inc["nodes_by_type"] == {
            "REQUIREMENT": 3, "DESIGN_ELEMENT": 2,
            "VERIFICATION": 0, "TEXT": 0}, inc["nodes_by_type"]
        assert inc["relations_total"] == 0
        assert inc["traceable_nodes"] == 5
        assert "construction" not in inc
        # Generate the Inception tree; verify it against the
        # frozen baseline (the reviewer's successful baseline).
        cls.state = tmp / "state.json"
        cls.sdoc_inc = tmp / "sdoc-inception"
        r = run("strictdoc_generate.py", "--elements", cls.inc_elements,
                "--grammar", TOOLS / "aidlc_grammar.sgra",
                "--out", cls.sdoc_inc, "--state", cls.state)
        assert r.returncode == 0, r.stdout + r.stderr
        cls.reqifs_inc = cls.export_reqifs(cls.sdoc_inc, "inc")
        r, _ = cls.verify_all(cls.sdoc_inc, cls.frozen_inc,
                              cls.inc_elements, cls.inc_segments,
                              None, "inc", cls.reqifs_inc)
        assert r.returncode == 0, r.stdout + r.stderr
        # Copy the state forward and add the exact Construction
        # fixture inputs: generate the expanded tree.
        cls.sdoc = tmp / "sdoc-expanded"
        r = run("strictdoc_generate.py", "--elements",
                FIX / "elements.json",
                "--grammar", TOOLS / "aidlc_grammar.sgra",
                "--out", cls.sdoc, "--state", cls.state)
        assert r.returncode == 0, r.stdout + r.stderr
        cls.reqifs = cls.export_reqifs(cls.sdoc, "exp")

    @classmethod
    def export_reqifs(cls, sdoc, tag):
        reqifs = []
        for name in ("reqif1", "reqif2"):
            out_dir = cls.tmp / f"{tag}-{name}"
            r = subprocess.run(
                [str(STRICTDOC), "export", str(sdoc), "--formats",
                 "reqif-sdoc", "--reqif-enable-mid",
                 "--output-dir", str(out_dir)],
                capture_output=True, text=True)
            assert r.returncode == 0, r.stdout + r.stderr
            reqifs.append(out_dir / "reqif" / "output.reqif")
        return reqifs

    @classmethod
    def verify_all(cls, sdoc, expectation, elements, segments,
                   stage_units, tag, reqifs=()):
        gen = cls.tmp / f"{tag}-gen.json"
        args = ["--generated", sdoc, "--state", cls.state,
                "--elements", elements, "--segments", segments,
                "--proposals", FIX / "proposals.json",
                "--expectation", expectation,
                "--out-generation", gen,
                "--out-refinement", cls.tmp / f"{tag}-ref.json"]
        for reqif in reqifs:
            args += ["--reqif", reqif]
        if stage_units:
            args += ["--stage-units", stage_units]
        r = run("strictdoc_verify_all.py", *args)
        check = json.loads(gen.read_text()) if gen.exists() else None
        return r, check

    def first_run(self, tag, sdoc=None):
        return self.verify_all(sdoc or self.sdoc, self.frozen_inc,
                               FIX / "elements.json",
                               FIX / "traceability",
                               FIX / "stage-units.json", tag,
                               self.reqifs)

    def test_first_run_reaches_gate_with_named_defer(self):
        r, check = self.first_run("first")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(check["integrity_failures"], [])
        # The SDoc leg ran scoped to the baselined documents.
        self.assertEqual(
            check["subtools"]["verify_sdoc"]
            ["scoped_to_baselined_documents"],
            ["requirements.sdoc", "design.sdoc"])
        self.assertEqual(
            check["subtools"]["verify_reqif"]
            ["scoped_to_baselined_documents"],
            ["requirements.sdoc", "design.sdoc"])
        # Both deferred legs are named, in `deferred` and
        # mirrored into `unfulfilled` as DEFER (no silence).
        legs = [d["leg"] for d in check["deferred"]]
        self.assertEqual(len(legs), 2)
        self.assertTrue(any("full-tree" in leg for leg in legs))
        self.assertTrue(any("per-Unit" in leg for leg in legs))
        defer = [u for u in check["unfulfilled"]
                 if u["kind"] == "DEFER"]
        self.assertEqual(len(defer), 2)
        # The per-Unit verifier itself reports the named DEFER
        # and exits 0 -- no raw KeyError.
        r = run("strictdoc_verify_units.py", "--generated", self.sdoc,
                "--elements", FIX / "elements.json",
                "--state", self.state,
                "--expectation", self.frozen_inc,
                "--generation-check", self.tmp / "first-gen.json",
                "--aggregation",
                self.tmp / "first-gen.aggregation.json")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("DEFER", r.stdout)
        self.assertIn("no baselined construction section", r.stdout)
        self.assertNotIn("KeyError", r.stdout + r.stderr)
        self.assertNotIn("Traceback", r.stdout + r.stderr)

    def test_amended_baseline_then_steady_state(self):
        # Derive the construction-inclusive candidate from the
        # expanded run's inputs and freeze it as the amendment.
        amended = derive(self.tmp, "expectation-amended.json",
                         FIX / "elements.json", FIX / "proposals.json",
                         FIX / "traceability", FIX / "stage-units.json")
        cand = json.loads(amended.read_text())
        hand = json.loads((FIX / "expectation.json").read_text())
        # The full candidate matches the hand-authored fixture
        # expectation, and its Inception documents re-derive
        # identically to the frozen Inception baseline's counts.
        self.assertEqual(cand["nodes_by_type"], hand["nodes_by_type"])
        self.assertEqual(cand["relations_total"],
                         hand["relations_total"])
        self.assertEqual(cand["construction"]["documents"]
                         ["requirements.sdoc"],
                         {"nodes_by_type": {"REQUIREMENT": 3},
                          "total": 3, "relations": 0})
        self.assertEqual(cand["construction"]["documents"]
                         ["design.sdoc"],
                         {"nodes_by_type": {"DESIGN_ELEMENT": 2},
                          "total": 2, "relations": 0})
        # Steady state: full combined + per-Unit verification.
        r, check = self.verify_all(self.sdoc, amended,
                                   FIX / "elements.json",
                                   FIX / "traceability",
                                   FIX / "stage-units.json", "steady",
                                   self.reqifs)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(check["integrity_failures"], [])
        self.assertEqual(check["deferred"], [])
        self.assertEqual(
            [u for u in check["unfulfilled"] if u["kind"] == "DEFER"],
            [])
        r = run("strictdoc_verify_units.py", "--generated", self.sdoc,
                "--elements", FIX / "elements.json",
                "--state", self.state, "--expectation", amended,
                "--generation-check", self.tmp / "steady-gen.json",
                "--aggregation",
                self.tmp / "steady-gen.aggregation.json")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("0 failing check(s)", r.stdout)

    def test_tamper_with_baselined_document_caught_on_first_run(self):
        sdoc = self.tmp / "sdoc-tampered"
        shutil.copytree(self.sdoc, sdoc)
        state = json.loads(self.state.read_text())
        mid = state["mids"]["node|FR1"]
        target = sdoc / "requirements.sdoc"
        text = target.read_text()
        self.assertIn(mid, text)
        target.write_text(text.replace(mid, "M" + "0" * 32, 1))
        r, check = self.first_run("tamper", sdoc=sdoc)
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertTrue(
            any(f.startswith("verify_sdoc:")
                for f in check["integrity_failures"]),
            check["integrity_failures"])

    def test_mismatched_construction_section_still_fails(self):
        amended = derive(self.tmp, "expectation-mismatch.json",
                         FIX / "elements.json", FIX / "proposals.json",
                         FIX / "traceability", FIX / "stage-units.json")
        data = json.loads(amended.read_text())
        data["construction"]["mid_total"] += 1
        amended.write_text(json.dumps(data, indent=2) + "\n")
        r = run("strictdoc_verify_units.py", "--generated", self.sdoc,
                "--elements", FIX / "elements.json",
                "--state", self.state, "--expectation", amended)
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertIn("FAIL: MID total across the tree", r.stdout)


@unittest.skipUnless(BUN, "bun not available")
@unittest.skipUnless(STRICTDOC.exists(),
                     "pinned StrictDoc (spike/.venv) not present")
class TestDoctorProbeMatrix(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="strictdoc-doc22-"))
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

    def stand_in(self, version):
        bin_dir = self.tmp / "standin-bin"
        bin_dir.mkdir(exist_ok=True)
        script = bin_dir / "strictdoc"
        script.write_text(f'#!/bin/sh\necho "strictdoc {version}"\n')
        script.chmod(0o755)
        return script

    def test_no_candidate_fires_advisory(self):
        found = self.doctor({})
        self.assertFalse(found["pass"])
        self.assertEqual(found["severity"], "advisory")

    def test_real_binary_via_project_venvs_is_silent(self):
        for venv in (".venv", "venv"):
            binary = self.tmp / venv / "bin" / "strictdoc"
            binary.parent.mkdir(parents=True)
            binary.symlink_to(STRICTDOC)
            found = self.doctor({})
            self.assertTrue(found["pass"], f"via {venv}: {found}")
            self.assertIn(venv, found["label"])
            shutil.rmtree(self.tmp / venv)

    def test_non_executable_strictdoc_bin_fires_advisory(self):
        fake = self.tmp / "strictdoc"
        fake.write_text("not a binary\n")
        fake.chmod(0o644)
        found = self.doctor({"STRICTDOC_BIN": str(fake)})
        self.assertFalse(found["pass"])
        self.assertEqual(found["severity"], "advisory")

    def test_non_executable_venv_candidate_fires_advisory(self):
        binary = self.tmp / ".venv" / "bin" / "strictdoc"
        binary.parent.mkdir(parents=True)
        binary.write_text("not a binary\n")
        binary.chmod(0o644)
        found = self.doctor({})
        self.assertFalse(found["pass"])

    def test_wrong_version_path_stand_in_fires_advisory(self):
        script = self.stand_in("0.30.0")
        found = self.doctor(
            {"PATH": f"{script.parent}:/usr/bin:/bin"})
        self.assertFalse(found["pass"])
        self.assertEqual(found["severity"], "advisory")

    def test_failed_probe_continues_to_next_candidate(self):
        script = self.stand_in("0.30.0")
        found = self.doctor({
            "STRICTDOC_BIN": str(script),
            "PATH": f"{STRICTDOC.parent}:/usr/bin:/bin",
        })
        self.assertTrue(found["pass"])
        self.assertIn("PATH", found["label"])


if __name__ == "__main__":
    unittest.main()
