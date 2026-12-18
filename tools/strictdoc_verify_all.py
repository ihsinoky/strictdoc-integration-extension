#!/usr/bin/env python3
"""Verification orchestrator for the SDoc generation stage.

Runs the ported deterministic verifiers as subprocesses and folds
their results into the two check files the plugin's sensors read:

- the generation check (--out-generation): integrity verdict plus
  the explicit unfulfilled-state list (GAP / DANGLING / ORPHAN from
  cross-stage aggregation, plus the WP6 projection findings
  UNREALIZED / ORPHAN-LINK from the aggregator's finest-level
  graph, GC-L5), per proposal section 5(c) decision B --
  unfulfilled states are reported as state, never silently passed;
- the refinement check (--out-refinement): written by
  strictdoc_verify_refinement.py itself (proposals <-> SDoc <-> state
  cross-consistency, plus GC-L4 follow-ups).

Numbers in the check files come only from the verifier tools' own
output; this orchestrator counts PASS/FAIL lines and parses the
ReqIF inventory the ReqIF verifier prints. It makes no judgements
of its own.

Output discipline (fix package 4; Codex review of MID scheme v2,
section 4): inputs are validated BEFORE anything is written --
the state file must parse and pass the shared MID guard
(strictdoc_mid_guard: scheme + derivation), and every other input
must exist and parse. A refused input means exit 1 and no output
files at all, like every other tool's refusal. Sub-reports are
only ever consumed from THIS run: the refinement and aggregation
output paths are unlinked before the sub-tools run, and a
sub-verifier that exits abnormally or produces no fresh report
stops the whole verification with a failure verdict -- a verdict
is never derived from a stale report left by a previous run.

Sub-result discipline (fix package 5; Codex re-review of fix
package 4, sections 1 and 3): fix package 4 still let a faulty
sub-verifier become a pass -- both stdout-protocol verifiers
accepted ZERO parseable checks even on exit 1, the refinement
path accepted exit 1 whenever a fresh parseable JSON report
existed (traceback unchecked, so a child that wrote a passing
report and then crashed was believed), and a fresh `{}` report
-- or a stage-units entry missing its keys -- raised KeyError in
this wrapper, leaving a STALE passing generation verdict
untouched. A sub-result now counts as a pass ONLY when (a) the
exit code is consistent with success for that tool, (b) a fresh
report/output from THIS run exists, (c) it parses and matches
the expected shape (validated defensively -- no KeyError
escapes; a malformed shape is a failure), and (d) for
check-reporting verifiers, checks_total > 0 with
checks_fail == 0. Any deviation is a FAILURE verdict for that
section, and every run that gets past input refusal writes a
FRESH generation verdict reflecting this run.

Verdict guarantee and sensor agreement (fix package 6; Codex
re-review of fix package 5, section 1): three residual shapes
still escaped the discipline. (i) A sub-report containing invalid
UTF-8 raised UnicodeDecodeError in this wrapper -- it is neither
JSONDecodeError nor OSError, so the report loaders did not catch
it -- and the wrapper died before publishing any verdict, leaving
a stale passing verdict byte-identical. Report loading now treats
ANY read/parse failure (decode, syntax, I/O, shape) as an unusable
report, and everything past input refusal runs under a guard that
writes a FRESH failure verdict even on an unexpected exception:
no stale verdict survives any run that gets past refusal.
(ii) A rejected refinement report stayed at --out-refinement,
where the shipped refinement sensor read it as a pass; the wrapper
now replaces any non-genuine refinement artefact with a
failure-shaped report, so the consumed artefact agrees with the
generation verdict, and the sensors treat a malformed report
(missing required fields, e.g. {}) as a non-pass with findings,
never a silent pass. (iii) The ReqIF known-amended classification
could leave a section with ZERO passing checks contributing to
an overall pass; after amended filtering a ReqIF section passes
only with at least one passing check -- the same positive-check
requirement as every other path.

One ReqIF check is classified, not counted as a failure: "SPEC-
RELATION IDENTIFIER set stable across two exports". StrictDoc
0.32.2 re-mints relation identifiers per export (as did 0.31.0,
re-verified at the fix package 31 re-pin); proposal condition
8 was amended at the stage-1 gate (2026-11-21) to require stability
of SpecObject identifiers only, after the ALM specification checks
showed the premise ALM (classic DOORS 9) does not key on relation
identifiers. The check still runs and its outcome is recorded under
`known_amended` so the behaviour stays visible.

Scope differences (WP5, proposal section 6 stage 2): with
--stage-units, the caller declares which (stage, unit) pairs the
scope was expected to produce element-inventory side-inputs for
and which were actually found. Every expected-but-absent pair is
recorded under `scope_differences` in the generation check AND
mirrored into `unfulfilled` with kind ABSENT, so the shipped
generation sensor names each absence at the gate. An absent stage
is reported state, not an integrity failure: generation does not
fail because a scoped stage did not run for a Unit.

Scope-difference integrity (fix package 7; final whole-set
cross-review F1): the declaration above is agent-authored, and
the review showed both failure shapes -- omitting --stage-units,
or declaring found == expected -- made a real absence pass
silently. Two changes close that. (a) The declaration is
MANDATORY when the element data carries Construction data (a
`units` list or unit-scoped elements): omitting it is an
integrity failure recorded in the verdict. (b) The `found` list
is never trusted: the (stage, unit) pairs are ALSO derived
mechanically from the segments directory this tool already reads
(every segment carrying a `unit` field is presence evidence for
its stage), a declaration that disagrees with the derived set is
an integrity failure, and scope differences are computed against
the DERIVED set. Omission naming (fix package 8): the omission
failure also derives the expectation as far as the run's inputs
allow -- the grid of evidenced stages (segments) x evidenced
Units (element data, segments) -- and names its holes in the same
ABSENT form; the one underivable class (a stage absent for every
Unit leaves no evidence) is stated in the diagnostic itself.

ALM check folding (fix package 7; F2): --alm-check files written
by the generator (--alm-check: ALM FIELD CONFLICT flags) and by
the return import (--check-out: UNKNOWN / CONFLICT / MISSING
findings) are folded into the generation check as unfulfilled
entries (kinds ALM_CONFLICT / ALM_UNKNOWN / ALM_MISSING), so the
generation sensor reports them at the gate. Previously both
reports existed only on the producing tools' stdout.

Unapproved-bootstrap naming (fix package 7; F3): splits minted
under an explicit --bootstrap generation are recorded in the
state's `unapproved_bootstrap` section by the generator; every
parent named there is folded into `unfulfilled` with kind
UNAPPROVED_BOOTSTRAP, so the sensor names bootstrap minting at
the gate instead of its passing as an ordinary established split.

First Construction run (fix package 22; Codex review of fix
package 21, section 4): when the element data carries
Construction data but the frozen expectation has NO construction
section, the run is the Construction stage's first run for the
intent -- the construction section is baselined at that stage,
as an amendment presented at its gate. Running the combined
verifier naively then fails every inventory count (the SDoc and
ReqIF verifiers count over the EXPANDED tree, the expectation
covers only the Inception portion) and the stage stops before
its gate. This orchestrator therefore runs the SDoc and ReqIF
legs SCOPED to the baselined portion -- the documents the
element data lists without a Unit (the Inception documents) --
so tampering with a baselined document is still caught on that
run, and records the two legs that cannot run yet as named
DEFER entries (mirrored into `unfulfilled`, kind DEFER, so the
generation sensor names them at the gate; they are reported
state, not integrity failures, and the exit code stays 0 when
the scoped legs pass): the full-tree SDoc/ReqIF inventory
verification, and the per-Unit verification leg. Once the
amended expectation (the baselined documents' per-document
inventories unchanged + the construction section) is presented,
approved and frozen,
the same command runs unscoped, exactly as in steady state. A
construction section that is present but mismatched is an
ordinary integrity failure, unchanged.

Exit code: 0 when every verifier's integrity checks pass (unfulfilled
trace states are findings, reported in the check file, and do not
fail this command); 1 on any integrity failure.
Standard library only.
"""

import argparse
import ast
import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from strictdoc_mid_guard import guard_message

HERE = Path(__file__).resolve().parent

KNOWN_AMENDED = {
    "SPEC-RELATION IDENTIFIER set stable across two exports":
        "proposal condition 8 as amended at the stage-1 gate (2026-11-21): "
        "SpecObject identifier stability is required; relation/type "
        "identifier stability is an optional post-processing item",
}


def run_tool(script: str, argv: list[str]) -> tuple[int, str]:
    result = subprocess.run(
        [sys.executable, str(HERE / script), *argv],
        capture_output=True,
        text=True,
    )
    return result.returncode, result.stdout + result.stderr


def parse_checks(output: str) -> tuple[int, list[str]]:
    passes = 0
    failures: list[str] = []
    for line in output.splitlines():
        if line.startswith("PASS: "):
            passes += 1
        elif line.startswith("FAIL: "):
            failures.append(line[len("FAIL: "):].split(" (")[0])
    return passes, failures


def stdout_report(tool: str, code: int, out: str) -> tuple[int, list[str]] | None:
    """Validate a stdout-protocol sub-verifier's run (verify_sdoc,
    verify_reqif). Returns (passes, failures) when the output is a
    usable report, or None -- after printing the reason -- when it
    is not: abnormal exit, a traceback, ZERO parseable checks
    (a silent exit 1 previously recorded a pass with zero checks),
    or an exit code that contradicts the parsed checks (exit 1
    with no FAIL line, exit 0 with FAIL lines)."""
    if code not in (0, 1) or "Traceback" in out:
        print(f"FAIL: {tool}: exited {code} without a usable report")
        return None
    passes, failures = parse_checks(out)
    if passes + len(failures) == 0:
        print(f"FAIL: {tool}: exited {code} and produced no parseable checks")
        return None
    if (code == 0) != (not failures):
        print(f"FAIL: {tool}: exit code {code} contradicts its parsed "
              f"checks ({passes} pass, {len(failures)} fail)")
        return None
    return passes, failures


def load_json_report(path: str) -> tuple[object, str | None]:
    """Read and parse a sub-verifier's JSON report. ANY failure --
    I/O error, UTF-8 decode error, JSON syntax error -- makes the
    report unusable and returns (None, reason): UnicodeDecodeError
    is neither JSONDecodeError nor OSError and previously escaped
    report loading entirely, killing the wrapper before it could
    publish a verdict (fix package 6)."""
    try:
        return json.loads(Path(path).read_text(encoding="utf-8")), None
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        return None, f"report does not parse: {exc}"


def refinement_failure_report(reason: str) -> dict:
    """The failure-shaped refinement report written at
    --out-refinement whenever this run produced no genuine
    refinement report (the child was rejected, or an earlier
    section stopped the run): the artefact consumers read must
    agree with the generation verdict, so a rejected child report
    never remains at the path (fix package 6). Shaped exactly like
    a genuine report with one failing check."""
    return {
        "tool": "strictdoc-verify-refinement",
        "checks_total": 1,
        "checks_fail": 1,
        "failures": [f"verify_refinement: {reason}"],
        "proposed_children": 0,
        "followups": [],
    }


def aggregation_shape_error(obj: object) -> str | None:
    """Defensive shape check for the aggregation report: a fresh
    `{}` (or any malformed structure) is a failure, never a
    KeyError in this wrapper."""
    if not isinstance(obj, dict):
        return "report is not a JSON object"
    findings = obj.get("findings")
    if not isinstance(findings, list):
        return "'findings' is missing or not a list"
    for finding in findings:
        if not isinstance(finding, dict) or not all(
                isinstance(finding.get(k), str)
                for k in ("kind", "segment", "detail")):
            return f"finding {finding!r} lacks string kind/segment/detail"
    if not isinstance(obj.get("segments_read"), (list, int)):
        return "'segments_read' is missing"
    for key in ("chains", "complete_chains"):
        if not isinstance(obj.get(key), list):
            return f"'{key}' is missing or not a list"
    return None


def refinement_shape_error(obj: object, code: int) -> str | None:
    """Defensive shape + consistency check for the refinement
    report: totals must be present, positive and self-consistent,
    and the exit code must agree with the reported failures (a
    fresh passing report left by a child that exited 1 is not a
    usable report)."""
    if not isinstance(obj, dict):
        return "report is not a JSON object"
    total, fail = obj.get("checks_total"), obj.get("checks_fail")
    if not isinstance(total, int) or isinstance(total, bool) or total <= 0:
        return f"'checks_total' is missing or not positive: {total!r}"
    if not isinstance(fail, int) or isinstance(fail, bool) or fail < 0:
        return f"'checks_fail' is missing or negative: {fail!r}"
    failures = obj.get("failures")
    if not isinstance(failures, list) or not all(
            isinstance(f, str) for f in failures):
        return "'failures' is missing or not a list of strings"
    if not isinstance(obj.get("followups"), list):
        return "'followups' is missing or not a list"
    if fail != len(failures):
        return f"'checks_fail' is {fail} but 'failures' lists {len(failures)}"
    if fail > total:
        return f"'checks_fail' ({fail}) exceeds 'checks_total' ({total})"
    if (code == 0) != (fail == 0):
        return (f"exit code {code} contradicts the report "
                f"({fail} failing check(s))")
    return None


def alm_check_shape_error(obj: object) -> str | None:
    """Defensive shape check for an --alm-check report (generator
    or return import): a malformed report is a verification
    failure recorded in the generation verdict, never a KeyError
    and never silently ignored."""
    if not isinstance(obj, dict):
        return "alm-check file is not a JSON object"
    if obj.get("tool") != "strictdoc-alm-check":
        return f"alm-check 'tool' is {obj.get('tool')!r}, not 'strictdoc-alm-check'"
    source = obj.get("source")
    if source == "generation":
        conflicts = obj.get("conflicts")
        if not isinstance(conflicts, list) or not all(
                isinstance(c, str) for c in conflicts):
            return "generation alm-check 'conflicts' is missing or not a list of strings"
    elif source == "return-import":
        unknown = obj.get("unknown")
        if not isinstance(unknown, list) or not all(
                isinstance(u, dict) and isinstance(u.get("identifier"), str)
                for u in unknown):
            return "return-import alm-check 'unknown' is missing or malformed"
        conflicts = obj.get("conflicts")
        if not isinstance(conflicts, list) or not all(
                isinstance(c, str) for c in conflicts):
            return "return-import alm-check 'conflicts' is missing or not a list of strings"
        missing = obj.get("missing")
        if not isinstance(missing, list) or not all(
                isinstance(m, dict) and isinstance(m.get("key"), str)
                and isinstance(m.get("mid"), str) for m in missing):
            return "return-import alm-check 'missing' is missing or malformed"
    else:
        return f"alm-check 'source' is {source!r}, not 'generation'/'return-import'"
    return None


def stage_units_shape_error(declared: object) -> str | None:
    """Defensive shape check for the --stage-units declaration:
    every expected/found entry must carry string 'stage' and
    'unit' keys. A malformed entry (e.g. {"expected": [{}]}) is a
    verification failure recorded in the generation verdict, not
    a KeyError that leaves a stale verdict untouched."""
    if not isinstance(declared, dict):
        return "stage-units file is not a JSON object"
    for key in ("expected", "found"):
        pairs = declared.get(key, [])
        if not isinstance(pairs, list):
            return f"'{key}' is not a list"
        for pair in pairs:
            if not isinstance(pair, dict) or not isinstance(
                    pair.get("stage"), str) or not isinstance(
                    pair.get("unit"), str):
                return (f"'{key}' entry {pair!r} lacks string "
                        f"'stage'/'unit' keys")
    return None


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--generated", required=True, help="directory containing the generated .sdoc files")
    parser.add_argument("--state", required=True, help="MID/split state file (JSON)")
    parser.add_argument("--elements", required=True, help="element data JSON")
    parser.add_argument("--segments", required=True, help="directory of traceability segment JSON files")
    parser.add_argument("--proposals", required=True, help="proposals JSON (approved)")
    parser.add_argument("--expectation", required=True, help="expectation JSON")
    parser.add_argument("--reqif", action="append", default=[],
                        help="a .reqif export to verify (repeat for the two-export stability check)")
    parser.add_argument("--stage-units", required=False, default=None,
                        help="JSON file {expected: [{stage, unit}], found: [{stage, unit}]} "
                             "declaring the (stage, unit) side-input coverage; absent pairs "
                             "are reported as scope differences, never silently skipped. "
                             "Mandatory when the element data carries Construction "
                             "data; the declared found list is cross-checked against "
                             "the (stage, unit) pairs derived from the segments "
                             "directory, and differences are computed from the "
                             "derived set. When omitted on Construction data, "
                             "the expectation is derived from the segments and "
                             "element data as far as the inputs allow and the "
                             "absent pairs are named in the diagnostic")
    parser.add_argument("--alm-check", action="append", default=[],
                        help="an ALM check JSON written by strictdoc_generate.py "
                             "(--alm-check) or strictdoc_return_import.py "
                             "(--check-out); repeatable. Its findings are folded "
                             "into the generation check as unfulfilled entries "
                             "so the generation sensor reports them at the gate")
    parser.add_argument("--out-generation", required=True, help="generation check JSON output path")
    parser.add_argument("--out-refinement", required=True, help="refinement check JSON output path")
    args = parser.parse_args()

    # 0. Validate every input BEFORE writing any output. A refused
    # input exits 1 with nothing written, like every other tool.
    def refuse(detail: str) -> int:
        print(f"FAIL: verify inputs refused: {detail}")
        return 1

    if not Path(args.generated).is_dir():
        return refuse(f"generated directory {args.generated} does not exist")
    if not Path(args.segments).is_dir():
        return refuse(f"segments directory {args.segments} does not exist")
    state_path = Path(args.state)
    if not state_path.exists():
        return refuse(f"state file {args.state} does not exist")
    try:
        state_data = json.loads(state_path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, UnicodeDecodeError) as exc:
        return refuse(f"state file {args.state} is not valid JSON: {exc}")
    message = guard_message(state_data)
    if message:
        return refuse(message)
    parsed_inputs: dict[str, object] = {}
    for label, path in (("elements", args.elements),
                        ("expectation", args.expectation),
                        ("proposals", args.proposals),
                        ("stage-units", args.stage_units)):
        if path is None:
            continue
        if not Path(path).exists():
            return refuse(f"{label} file {path} does not exist")
        try:
            parsed_inputs[label] = json.loads(
                Path(path).read_text(encoding="utf-8"))
        except (json.JSONDecodeError, UnicodeDecodeError) as exc:
            return refuse(f"{label} file {path} is not valid JSON: {exc}")
        if not isinstance(parsed_inputs[label], dict):
            return refuse(f"{label} file {path} is not a JSON object")
    for reqif_path in args.reqif:
        if not Path(reqif_path).exists():
            return refuse(f"reqif file {reqif_path} does not exist")
    # ALM check files: existence and JSON syntax are input refusal
    # (like every other input); their SHAPE is validated here but,
    # like the stage-units shape, a malformed shape is recorded as
    # an integrity failure in the verdict, not a refusal.
    alm_reports: list[dict] = []
    alm_error = None
    for alm_path in args.alm_check:
        if not Path(alm_path).exists():
            return refuse(f"alm-check file {alm_path} does not exist")
        try:
            report = json.loads(Path(alm_path).read_text(encoding="utf-8"))
        except (json.JSONDecodeError, UnicodeDecodeError) as exc:
            return refuse(f"alm-check file {alm_path} is not valid JSON: {exc}")
        shape_error = alm_check_shape_error(report)
        if shape_error:
            alm_error = f"alm-check {alm_path}: malformed report: {shape_error}"
        else:
            alm_reports.append(report)
    # The stage-units SHAPE is validated here, but a malformed
    # shape is not an input refusal: it is recorded as an integrity
    # failure below, so the run still writes a FRESH failure
    # verdict (a KeyError here previously left a stale passing
    # verdict byte-identical).
    su_error = None
    if args.stage_units:
        su_error = stage_units_shape_error(parsed_inputs["stage-units"])
    # Construction presence (F1): element data carrying a `units`
    # list or any unit-SCOPED element (an identity `key`) makes
    # the --stage-units declaration mandatory. (A design element's
    # plain `unit` attribute -- the Unit it belongs to -- is an
    # Inception feature too and does NOT mark Construction data.)
    elements_data = parsed_inputs.get("elements")
    construction_present = bool(
        isinstance(elements_data, dict)
        and (elements_data.get("units")
             or any(isinstance(el, dict) and el.get("key")
                    for el in elements_data.get("elements", [])))
    )
    # First Construction run (fix package 22): Construction data
    # is present but the frozen expectation carries no
    # construction section -- the SDoc/ReqIF legs run scoped to
    # the baselined (Inception) portion and the full-tree and
    # per-Unit legs are named DEFER (see the module docstring).
    expectation_data = parsed_inputs.get("expectation")
    first_construction_run = bool(
        construction_present
        and isinstance(expectation_data, dict)
        and "construction" not in expectation_data
    )
    # Unapproved-bootstrap entries recorded in the state (F3): a
    # malformed section is an integrity failure in the verdict,
    # never a crash and never silently dropped.
    bootstrap_parents: list[str] = []
    bootstrap_error = None
    raw_bootstrap = state_data.get("unapproved_bootstrap")
    if raw_bootstrap is not None:
        if isinstance(raw_bootstrap, list) and all(
                isinstance(p, str) for p in raw_bootstrap):
            bootstrap_parents = list(raw_bootstrap)
        else:
            bootstrap_error = ("state 'unapproved_bootstrap' is not a "
                               "list of parent UID strings")

    # Everything past input refusal runs under the verdict
    # guarantee (fix package 6): an unexpected exception anywhere
    # in the verification flow still publishes a FRESH failure
    # verdict -- and a failure-shaped refinement report, so the
    # consumed artefacts agree -- before exiting non-zero. No
    # stale verdict survives any run that gets past refusal.
    try:
        return _run_verification(args, parsed_inputs, su_error,
                                 construction_present, bootstrap_parents,
                                 bootstrap_error, alm_reports, alm_error,
                                 first_construction_run)
    except Exception as exc:  # noqa: BLE001 -- the guarantee is the point
        detail = (f"verify_all: unexpected error during verification: "
                  f"{type(exc).__name__}: {exc}")
        print(f"FAIL: {detail}")
        emergency = {
            "tool": "strictdoc-verify",
            "pass": False,
            "integrity_failures": [detail],
            "unfulfilled": [],
            "deferred": [],
            "scope_differences": [],
            "known_amended": [],
            "counts": {},
            "subtools": {},
        }
        try:
            Path(args.out_generation).write_text(
                json.dumps(emergency, indent=2) + "\n", encoding="utf-8")
            print(f"wrote {args.out_generation}: pass=False "
                  f"(emergency failure verdict)")
        except OSError as write_exc:
            print(f"FAIL: verify_all: could not write the failure "
                  f"verdict: {write_exc}")
        try:
            Path(args.out_refinement).write_text(
                json.dumps(refinement_failure_report(detail), indent=2)
                + "\n", encoding="utf-8")
        except OSError:
            pass
        return 1




def _run_verification(args, parsed_inputs, su_error,
                      construction_present=False, bootstrap_parents=(),
                      bootstrap_error=None, alm_reports=(), alm_error=None,
                      first_construction_run=False) -> int:
    integrity_failures: list[str] = []
    if su_error:
        integrity_failures.append(f"stage-units: malformed declaration: {su_error}")
        print(f"FAIL: stage-units: malformed declaration: {su_error}")
    if bootstrap_error:
        integrity_failures.append(f"state: {bootstrap_error}")
        print(f"FAIL: state: {bootstrap_error}")
    if alm_error:
        integrity_failures.append(alm_error)
        print(f"FAIL: {alm_error}")
    subtools: dict[str, dict] = {}
    unfulfilled: list[dict] = []
    counts: dict = {}
    known_amended: list[dict] = []
    refinement: dict | None = None
    refinement_failure_reason: str | None = None
    scope_differences: list[dict] = []
    deferred: list[dict] = []
    stopped = False

    def hard_stop(tool: str, detail: str) -> None:
        """A sub-verifier that crashed or produced no fresh report
        stops the whole verification: the failure is recorded and
        the verdict written below is a failure, never a pass
        derived from a stale report."""
        nonlocal stopped
        stopped = True
        integrity_failures.append(f"{tool}: {detail}")
        print(f"FAIL: {tool}: {detail}")

    # Freshness: the two report paths this run consumes are
    # unlinked now, so whatever is read later was written by this
    # run's sub-tools -- never by a previous run.
    aggregation_path = str(Path(args.out_generation).with_suffix(".aggregation.json"))
    for stale in (Path(args.out_refinement), Path(aggregation_path)):
        stale.unlink(missing_ok=True)

    # First Construction run (fix package 22): scope the SDoc and
    # ReqIF legs to the baselined portion -- the documents the
    # element data lists WITHOUT a Unit (the Inception documents;
    # per-Unit Construction documents carry their Unit). The
    # scoped SDoc directory is a copy taken at this moment, so it
    # reflects the generated files exactly as they stand: a
    # tampered baselined document fails the scoped checks below.
    # The deferred legs are recorded after the scope-difference
    # step, next to the other reported state.
    sdoc_generated = args.generated
    reqif_scoped = False
    baselined_files: list[str] = []
    scoped_dir: tempfile.TemporaryDirectory | None = None
    if first_construction_run:
        elements = parsed_inputs.get("elements")
        if isinstance(elements, dict):
            baselined_files = [
                d["file"] for d in elements.get("documents", [])
                if isinstance(d, dict)
                and isinstance(d.get("file"), str)
                and not d.get("unit")
            ]
        if baselined_files:
            scoped_dir = tempfile.TemporaryDirectory(
                prefix="strictdoc-verify-baselined-")
            for fname in baselined_files:
                source = Path(args.generated) / fname
                if source.exists():
                    shutil.copyfile(source, Path(scoped_dir.name) / fname)
            sdoc_generated = scoped_dir.name
            reqif_scoped = True
            print(f"first Construction run: no baselined construction "
                  f"section; SDoc/ReqIF inventory checks scoped to the "
                  f"baselined (Inception) documents {baselined_files}; "
                  f"full-tree and per-Unit legs are DEFER (named in "
                  f"the generation check)")
        else:
            hard_stop(
                "verify_sdoc",
                "first Construction run (no baselined construction "
                "section) but the element data names no baselined "
                "(Inception) documents -- documents without a Unit -- "
                "so the scoped integrity check cannot run")

    # 1. SDoc structure vs expectation (with the state record, so
    # the SDoc MIDs are cross-checked against it -- F5). On a
    # first Construction run this reads the scoped copy of the
    # baselined documents only (see above).
    code, out = run_tool(
        "strictdoc_verify_sdoc.py",
        ["--generated", sdoc_generated, "--expectation", args.expectation,
         "--state", args.state],
    )
    print(out, end="")
    report = stdout_report("verify_sdoc", code, out)
    if report is None:
        hard_stop("verify_sdoc", "no usable report (see above)")
    else:
        passes, failures = report
        subtools["verify_sdoc"] = {"checks_pass": passes, "checks_fail": len(failures)}
        if reqif_scoped:
            subtools["verify_sdoc"]["scoped_to_baselined_documents"] = \
                list(baselined_files)
        integrity_failures += [f"verify_sdoc: {f}" for f in failures]

    # 2. Cross-stage aggregation (complement role): unfulfilled states.
    if not stopped:
        code, out = run_tool(
            "strictdoc_aggregate.py",
            ["--elements", args.elements, "--segments", args.segments,
             "--out", aggregation_path],
        )
        print(out, end="")
        aggregation = None
        shape_error = None
        if code == 0 and "Traceback" not in out and Path(aggregation_path).exists():
            aggregation, load_error = load_json_report(aggregation_path)
            shape_error = load_error or aggregation_shape_error(aggregation)
        if aggregation is None or shape_error:
            hard_stop("aggregate",
                      shape_error or
                      f"exited {code} and produced no fresh aggregation report")
        else:
            unfulfilled = [
                {"kind": f["kind"], "segment": f["segment"], "detail": f["detail"]}
                for f in aggregation["findings"]
                if f["kind"] in ("GAP", "DANGLING", "ORPHAN",
                                 "UNREALIZED", "ORPHAN-LINK")
            ]
            subtools["aggregate"] = {
                "segments_read": aggregation["segments_read"],
                "chains": len(aggregation["chains"]),
                "complete_chains": len(aggregation["complete_chains"]),
                "findings": len(aggregation["findings"]),
            }

    # 3. ReqIF exports (optional but expected in the stage flow).
    # On a first Construction run the ReqIF leg is scoped to the
    # baselined portion the same way (its --generated is the
    # scoped SDoc copy and --scoped restricts its inventory
    # counts to that portion's MIDs).
    if args.reqif and not stopped:
        argv = ["--generated", sdoc_generated, "--expectation", args.expectation,
                *args.reqif]
        if reqif_scoped:
            argv.append("--scoped")
        code, out = run_tool("strictdoc_verify_reqif.py", argv)
        print(out, end="")
        report = stdout_report("verify_reqif", code, out)
        if report is None:
            hard_stop("verify_reqif", "no usable report (see above)")
        else:
            passes, failures = report
            real_failures = []
            for failure in failures:
                if failure in KNOWN_AMENDED:
                    known_amended.append({"check": failure, "note": KNOWN_AMENDED[failure]})
                else:
                    real_failures.append(failure)
            if passes == 0:
                # Positive-check requirement (fix package 6): the
                # known-amended classification must not leave a
                # section with zero passing checks contributing to
                # an overall pass. A substantive run (many passes +
                # the one amended failure) is unaffected.
                detail = (f"no passing checks remain after known-amended "
                          f"classification ({len(failures) - len(real_failures)} "
                          f"amended failure(s) filtered); a ReqIF section "
                          f"passes only with at least one passing check")
                integrity_failures.append(f"verify_reqif: {detail}")
                print(f"FAIL: verify_reqif: {detail}")
            subtools["verify_reqif"] = {
                "checks_pass": passes, "checks_fail": len(real_failures),
                "known_amended_fail": len(failures) - len(real_failures),
            }
            if reqif_scoped:
                subtools["verify_reqif"]["scoped_to_baselined_documents"] = \
                    list(baselined_files)
            integrity_failures += [f"verify_reqif: {f}" for f in real_failures]
            try:
                for line in out.splitlines():
                    line = line.strip()
                    if line.startswith("SPEC-OBJECT count:"):
                        counts["spec_objects"] = int(line.rsplit(":", 1)[1])
                    elif line.startswith("SPEC-RELATION count:"):
                        counts["spec_relations"] = int(line.rsplit(":", 1)[1])
                    elif line.startswith("SpecObjects per type:"):
                        counts["spec_objects_by_type"] = ast.literal_eval(line.split(":", 1)[1].strip())
            except (ValueError, SyntaxError) as exc:
                hard_stop("verify_reqif", f"unparseable counts in its output: {exc}")

    # 4. Refinement cross-consistency (writes the refinement check file).
    if not stopped:
        code, out = run_tool(
            "strictdoc_verify_refinement.py",
            ["--generated", args.generated, "--state", args.state,
             "--json-out", args.out_refinement, args.proposals],
        )
        print(out, end="")
        candidate = None
        shape_error = None
        if code not in (0, 1) or "Traceback" in out:
            # A child that wrote a report and THEN crashed (or
            # exited abnormally) is not believed, however parseable
            # the report looks -- fix package 4 skipped this check
            # on the refinement path.
            shape_error = f"exited {code} abnormally (traceback or bad exit)"
        elif not Path(args.out_refinement).exists():
            shape_error = f"exited {code} and produced no fresh refinement report"
        else:
            candidate, load_error = load_json_report(args.out_refinement)
            shape_error = load_error or refinement_shape_error(candidate, code)
        if candidate is None or shape_error:
            refinement_failure_reason = (
                shape_error or "no usable refinement report")
            hard_stop("verify_refinement", refinement_failure_reason)
        else:
            refinement = candidate
            subtools["verify_refinement"] = {
                "checks_pass": refinement["checks_total"] - refinement["checks_fail"],
                "checks_fail": refinement["checks_fail"],
            }
            integrity_failures += [
                f"verify_refinement: {f}" for f in refinement["failures"]
            ]

    # 5. Scope differences: expected (stage, unit) side-inputs that
    # were not produced. Reported by name, never silently skipped;
    # not integrity failures. The found set is DERIVED from the
    # segments directory (F1): every segment carrying a `unit`
    # field is presence evidence for its (stage, unit) pair. The
    # agent-authored declaration supplies the expectation and is
    # cross-checked against the derived set -- a disagreement is
    # an integrity failure, and differences are computed from the
    # derived set, never from the declaration.
    if not stopped:
        # Mechanical derivation from the segments this run already
        # reads (the aggregation in step 2 parsed them all, so a
        # malformed segment has already hard-stopped the run; the
        # defensive parse here keeps that guarantee local).
        mechanical_found: set[tuple[str, str]] = set()
        derivation_error = None
        for seg_path in sorted(Path(args.segments).glob("*.json")):
            try:
                seg = json.loads(seg_path.read_text(encoding="utf-8"))
            except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
                derivation_error = f"segment {seg_path.name} does not parse: {exc}"
                break
            if isinstance(seg, dict) and isinstance(seg.get("unit"), str) \
                    and isinstance(seg.get("stage"), str):
                mechanical_found.add((seg["stage"], seg["unit"]))
        if derivation_error:
            integrity_failures.append(f"stage-units: {derivation_error}")
            print(f"FAIL: stage-units: {derivation_error}")

        def report_absences(absent_pairs: list[tuple[str, str]]) -> None:
            """Record expected-but-absent (stage, unit) pairs as
            scope differences, mirrored into `unfulfilled` with
            kind ABSENT -- the one form the generation sensor
            names, shared by the declaration path and the derived
            expectation of the omission path."""
            for stage, unit in absent_pairs:
                scope_differences.append(
                    {"stage": stage, "unit": unit, "kind": "ABSENT_STAGE"})
                unfulfilled.append({
                    "kind": "ABSENT",
                    "segment": stage,
                    "detail": f"stage {stage} produced no element inventory "
                              f"for unit {unit} (scope difference)",
                })
            print(f"scope differences: {len(absent_pairs)}")
            for stage, unit in absent_pairs:
                print(f"  [ABSENT] ({stage}) stage {stage} produced "
                      f"no element inventory for unit {unit} (scope difference)")

        if construction_present and not args.stage_units:
            # Omission is an integrity failure (fix package 7), but
            # a bare "mandatory" error names nothing. Derive the
            # expectation as far as this run's own inputs allow
            # (fix package 8): the stage prose defines the
            # expectation as a grid -- the per-unit Construction
            # stages x the intent's Units -- so the evidenced axes
            # (stages appearing in the segments directory; Units
            # from the element data's `units` list, union the
            # segments' units) reconstruct the grid, and its holes
            # are absences, reported in the same ABSENT form as
            # the declaration path. One class is NOT derivable and
            # the diagnostic says so: a stage absent for EVERY Unit
            # (or a Unit absent from the element data's units list
            # and from every segment) leaves no evidence in the
            # run's inputs, so its pairs cannot be enumerated
            # here; only the declaration can name them.
            derivation_limit = (
                "a stage absent for every Unit, or a Unit absent "
                "from the element data's units list and from every "
                "segment, leaves no evidence in the run's inputs, "
                "so pairs of that class cannot be enumerated here; "
                "only the --stage-units declaration can name them")
            elements = parsed_inputs.get("elements")
            unit_dirs: set[str] = set()
            if isinstance(elements, dict):
                unit_dirs = {u["dir"] for u in elements.get("units", [])
                             if isinstance(u, dict)
                             and isinstance(u.get("dir"), str)}
            derived_units = sorted(
                unit_dirs | {unit for _, unit in mechanical_found})
            derived_stages = sorted({stage for stage, _ in mechanical_found})
            absent_derived: list[tuple[str, str]] = []
            if derivation_error is not None:
                detail = ("Construction element data is present but no "
                          "--stage-units declaration was given; the (stage, "
                          "unit) expectation is mandatory when Construction "
                          "data is present. The expectation could not be "
                          "derived from the run's inputs either, because "
                          f"the segments directory does not parse "
                          f"({derivation_error}), so no absent pair can be "
                          "named in this run")
                subtools["stage_units"] = {
                    "error": "mandatory declaration missing",
                    "expected_source": "underivable",
                    "derivation_blocker": "segments do not parse",
                    "derivation_limit": derivation_limit,
                }
            elif not derived_stages and derived_units:
                # Fix package 9: name the axis that actually lacks
                # evidence. Units ARE derivable here -- with no
                # unit-carrying segments, every derived Unit comes
                # from the element data's units list -- but no
                # segment evidences any stage, so the grid has no
                # stage axis and no pair can be derived. (An earlier
                # wording claimed "no derivable Units" in this
                # case; that was false whenever the element data
                # still listed Units.)
                named_units = ", ".join(derived_units)
                detail = ("Construction element data is present but no "
                          "--stage-units declaration was given; the (stage, "
                          "unit) expectation is mandatory when Construction "
                          "data is present. Units are derivable from the "
                          f"element data ({named_units}), but the segments "
                          "directory contains no unit-carrying segments, "
                          "so no stage is evidenced for any Unit and no "
                          "(stage, unit) pair can be derived or named in "
                          f"this run; {derivation_limit}")
                subtools["stage_units"] = {
                    "error": "mandatory declaration missing",
                    "expected_source": "underivable",
                    "derivation_blocker": "no unit-carrying segments",
                    "derived_units": derived_units,
                    "derivation_limit": derivation_limit,
                }
            elif not derived_units:
                # No unit-carrying segments (a segment evidencing a
                # stage would also evidence its Unit, so the stage
                # axis is empty too) and no Units in the element
                # data: neither grid axis is evidenced.
                detail = ("Construction element data is present but no "
                          "--stage-units declaration was given; the (stage, "
                          "unit) expectation is mandatory when Construction "
                          "data is present. No (stage, unit) pairs could "
                          "be derived from the run's inputs: the segments "
                          "directory contains no unit-carrying segments "
                          "and the element data lists no Units, so neither "
                          "axis of the (stage, unit) grid is evidenced and "
                          "no absent pair can be named in this run; "
                          f"{derivation_limit}")
                subtools["stage_units"] = {
                    "error": "mandatory declaration missing",
                    "expected_source": "underivable",
                    "derivation_blocker":
                        "no unit-carrying segments and no derivable Units",
                    "derivation_limit": derivation_limit,
                }
            else:
                expected_derived = [(s, u) for s in derived_stages
                                      for u in derived_units]
                absent_derived = [pair for pair in expected_derived
                                  if pair not in mechanical_found]
                report_absences(absent_derived)
                if absent_derived:
                    named = ", ".join(f"({s}, {u})"
                                      for s, u in absent_derived)
                    absent_clause = (f"derived from the run's inputs "
                                     f"(stages evidenced by the segments "
                                     f"directory x Units evidenced by the "
                                     f"element data and the segments), the "
                                     f"absent pair(s) are: {named}")
                else:
                    absent_clause = ("derived from the run's inputs "
                                     "(stages evidenced by the segments "
                                     "directory x Units evidenced by the "
                                     "element data and the segments), no "
                                     "absent pair exists among the "
                                     "evidenced stages and Units")
                detail = ("Construction element data is present but no "
                          "--stage-units declaration was given; the (stage, "
                          "unit) expectation is mandatory when Construction "
                          f"data is present, so an absent stage cannot pass "
                          f"silently; {absent_clause}; {derivation_limit}")
                subtools["stage_units"] = {
                    "error": "mandatory declaration missing",
                    "expected_source": "derived",
                    "expected": len(expected_derived),
                    "found": len(mechanical_found),
                    "found_mechanical": len(mechanical_found),
                    "absent": len(absent_derived),
                    "derivation_limit": derivation_limit,
                }
            integrity_failures.append(f"stage-units: {detail}")
            print(f"FAIL: stage-units: {detail}")
        elif args.stage_units and not su_error:
            declared = parsed_inputs["stage-units"]
            declared_found = {(p["stage"], p["unit"])
                              for p in declared.get("found", [])}
            if derivation_error is None and declared_found != mechanical_found:
                detail = (f"declared found {sorted(declared_found)} does not "
                          f"match the (stage, unit) pairs derived from the "
                          f"segments directory {sorted(mechanical_found)}; "
                          "the declaration is cross-checked, never trusted")
                integrity_failures.append(f"stage-units: {detail}")
                print(f"FAIL: stage-units: {detail}")
            found_pairs = mechanical_found
            absent_pairs = [(pair["stage"], pair["unit"])
                            for pair in declared.get("expected", [])
                            if (pair["stage"], pair["unit"]) not in found_pairs]
            report_absences(absent_pairs)
            subtools["stage_units"] = {
                "expected": len(declared.get("expected", [])),
                "found": len(found_pairs),
                "found_declared": len(declared_found),
                "found_mechanical": len(mechanical_found),
                "absent": len(scope_differences),
            }

    if su_error:
        subtools["stage_units"] = {"error": su_error}

    # 5b. ALM check folding (F2): the generator's ALM FIELD
    # CONFLICT flags and the return import's UNKNOWN / CONFLICT /
    # MISSING findings become unfulfilled entries, so the
    # generation sensor names them at the gate. They are reported
    # state, not integrity failures -- the producing tools already
    # enforced their own contracts (conflicts not applied; a
    # rejected return wrote nothing).
    alm_summary: list[dict] = []
    for report in alm_reports:
        if report["source"] == "generation":
            for conflict in report["conflicts"]:
                unfulfilled.append({
                    "kind": "ALM_CONFLICT",
                    "segment": "strictdoc-generate",
                    "detail": f"ALM field conflict (flagged, not applied): "
                              f"{conflict}",
                })
            alm_summary.append({"source": "generation",
                                "conflicts": len(report["conflicts"])})
        else:
            for obj in report["unknown"]:
                unfulfilled.append({
                    "kind": "ALM_UNKNOWN",
                    "segment": "strictdoc-return-import",
                    "detail": f"UNKNOWN SpecObject {obj['identifier']} "
                              f"(type {obj.get('type')}) in the ALM return: "
                              "reported, NOT merged",
                })
            for conflict in report["conflicts"]:
                unfulfilled.append({
                    "kind": "ALM_CONFLICT",
                    "segment": "strictdoc-return-import",
                    "detail": f"return-import conflict (return rejected): "
                              f"{conflict}",
                })
            for missing in report["missing"]:
                unfulfilled.append({
                    "kind": "ALM_MISSING",
                    "segment": "strictdoc-return-import",
                    "detail": f"recorded MID for {missing['key']} "
                              f"({missing['mid']}) was absent from the "
                              "ALM return file",
                })
            alm_summary.append({
                "source": "return-import",
                "unknown": len(report["unknown"]),
                "conflicts": len(report["conflicts"]),
                "missing": len(report["missing"]),
            })
    if alm_summary:
        subtools["alm_checks"] = alm_summary
        print(f"alm checks folded: {alm_summary}")

    # 5c. Unapproved-bootstrap naming (F3): every split the state
    # records as minted under --bootstrap is named as unfulfilled
    # state, so the sensor reports it at the gate.
    for parent in bootstrap_parents:
        unfulfilled.append({
            "kind": "UNAPPROVED_BOOTSTRAP",
            "segment": "strictdoc-generate",
            "detail": f"split of {parent} was minted under an explicit "
                      "--bootstrap generation with no approval record "
                      "(recorded in the state as unapproved-bootstrap)",
        })
    if bootstrap_parents:
        print(f"unapproved-bootstrap splits named: "
              f"{list(bootstrap_parents)}")

    # 5d. First Construction run DEFER naming (fix package 22):
    # the two legs that cannot run against an expectation with
    # no baselined construction section are named DEFER --
    # reported state in `deferred`, mirrored into `unfulfilled`
    # (kind DEFER) so the generation sensor names them at the
    # gate. They are NOT integrity failures: the scoped legs
    # above integrity-checked the baselined portion on this run,
    # and the deferred legs run in full once the amended
    # expectation is presented, approved and frozen.
    if first_construction_run and reqif_scoped:
        deferred = [
            {
                "leg": "full-tree SDoc/ReqIF inventory verification",
                "reason": "no baselined construction section (first "
                          "Construction run): the SDoc and ReqIF "
                          "inventory checks ran scoped to the "
                          "baselined (Inception) documents only; "
                          "the full-tree inventory runs once the "
                          "amended expectation is baselined",
            },
            {
                "leg": "per-Unit verification "
                       "(strictdoc_verify_units.py)",
                "reason": "no baselined construction section (first "
                          "Construction run): the per-Unit verifier "
                          "consumes that section; it runs once the "
                          "amended expectation is baselined",
            },
        ]
        for entry in deferred:
            unfulfilled.append({
                "kind": "DEFER",
                "segment": "strictdoc-verify",
                "detail": f"{entry['leg']} DEFER -- {entry['reason']}",
            })
        subtools["verify_units"] = {
            "deferred": "no baselined construction section "
                        "(first Construction run)",
        }
        print(f"deferred legs named: {[e['leg'] for e in deferred]}")

    # Artefact agreement (fix package 6): whenever this run
    # produced no genuine refinement report -- the child was
    # rejected, or an earlier section stopped the run -- the file
    # at --out-refinement must not keep the rejected report (or
    # stay absent while the generation verdict fails): replace it
    # with a failure-shaped report naming the reason, so the
    # artefact the refinement sensor reads agrees with the
    # generation verdict written below.
    if refinement is None:
        reason = refinement_failure_reason or (
            "refinement verification did not run to completion "
            "in this run (an earlier section failed)")
        try:
            Path(args.out_refinement).write_text(
                json.dumps(refinement_failure_report(reason), indent=2)
                + "\n", encoding="utf-8")
        except OSError as exc:
            detail = (f"verify_refinement: could not write the "
                      f"failure-shaped report: {exc}")
            integrity_failures.append(detail)
            print(f"FAIL: {detail}")

    generation_check = {
        "tool": "strictdoc-verify",
        "pass": not integrity_failures and not unfulfilled,
        "integrity_failures": integrity_failures,
        "unfulfilled": unfulfilled,
        "deferred": deferred,
        "scope_differences": scope_differences,
        "known_amended": known_amended,
        "counts": counts,
        "subtools": subtools,
    }
    Path(args.out_generation).write_text(
        json.dumps(generation_check, indent=2) + "\n", encoding="utf-8"
    )
    if scoped_dir is not None:
        scoped_dir.cleanup()
    print(f"wrote {args.out_generation}: pass={generation_check['pass']}, "
          f"{len(integrity_failures)} integrity failure(s), "
          f"{len(unfulfilled)} unfulfilled state(s)")
    if refinement is not None:
        print(f"wrote {args.out_refinement}: "
              f"{refinement['checks_fail']} failing check(s), "
              f"{len(refinement['followups'])} follow-up(s)")
    return 1 if integrity_failures else 0
if __name__ == "__main__":
    sys.exit(main())
