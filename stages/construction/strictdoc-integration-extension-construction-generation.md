---
slug: strictdoc-integration-extension-construction-generation
number: 3.8
name: StrictDoc Construction Generation (per-Unit)
plugin: strictdoc-integration-extension
phase: construction
execution: CONDITIONAL
condition: Execute when the strictdoc-integration-extension-traceability scope is selected and the per-unit Construction stages have run. Generates one SDoc document per Unit from the per-unit element inventories, sharing the intent's StrictDoc state with the Inception generation, and reports per-Unit trace state — absent stages named — at the gate.
lead_agent: aidlc-architect-agent
mode: inline
produces:
  - strictdoc-integration-extension-construction-report
consumes:
  - artifact: strictdoc-integration-extension-traceability-report
    required: true
  - artifact: code-summary
    required: false
requires_stage:
  - code-generation
  - strictdoc-integration-extension-sdoc-generation
sensors:
  - strictdoc-generation
scopes:
  - strictdoc-integration-extension-traceability
ars:
  targets: [ve]
  cost: 3
inputs: strictdoc-elements-<stage>.json side-inputs from every per-unit Construction stage record dir (<record>/construction/<unit-dir>/<stage>/); the per-unit traceability.json segments from the same dirs plus the Inception segments; the intent's strictdoc-state.json from the SDoc generation stage (the SAME state file — MIDs and correspondence are shared across phases); the intent's strictdoc-expectation.json (baselined at the Inception generation; its construction section is baselined at this stage's first run — Step 4); the scope's expected (stage, unit) coverage for this intent
outputs: strictdoc-integration-extension-construction-report.md (under this stage's record dir, engine-resolved); side outputs in the same dir — strictdoc-elements.json (the assembled working set: Inception elements + per-Unit Construction elements + per-Unit documents), strictdoc-stage-units.json (expected vs found side-input coverage), sdoc/ (the full generated tree: Inception documents + one construction-<unit>.sdoc per Unit), reqif exports, strictdoc-generation-check.json (with scope_differences)
---

# StrictDoc Construction Generation (per-Unit)

> Numbering note: the authored frontmatter `number: 3.8` is a
> composition hint, not the effective stage number. The AI-DLC graph
> compiler preserves existing stage numbers and assigns plugin
> stages fresh numbers past the phase's highest existing one.
> Route and refer by slug, never by the authored number. See
> docs/design/plugin-packaging.md §4 ("Assigned stage numbers").

MANDATORY: Follow stage-protocol.md for approval gates, question format, and completion messages.

This stage extends the intent's persistent SDoc record into
Construction. The Inception generation produced the cross-cutting
documents; this stage adds **one document per Unit** holding that
Unit's Construction elements, generated into the same tree and the
same state file, so the trace runs Inception -> per-Unit
Construction end to end and every identifier stays stable across
phases.

Two Construction facts shape everything here. First, core numbers
Construction elements PER UNIT (business rules `BR{group}.{seq}`,
detailed NFRs `NFR{n}.{m}`): the same local ID in two Units is two
different elements, and StrictDoc rejects duplicate UIDs across a
tree's documents. Unit-scoped elements therefore carry an identity
key (`<Unit UID>:<local ID>`, set by the contributing stages'
side-inputs) which is their SDoc UID and MID key; the bare local ID
remains in the element data exactly as core spells it. Second,
Construction stages are conditional and per-Unit: a stage may
legitimately not have run for a Unit. That is a scope difference to
REPORT BY NAME, never a silent skip and never a stage failure.

Construction elements are generated as issued: the refinement stage
is an Inception stage, and no proposals are drafted or applied here.
Decomposition of Construction elements to StrictDoc granularity is
future work, recorded as such in the report.

## Steps

### Step 1: Assemble the Per-Unit Working Set

Collect the `strictdoc-elements-<stage>.json` side-inputs from every
per-unit Construction record dir and merge them with the Inception
working set (`strictdoc-elements.json` from the SDoc generation
stage's record dir) into this stage's `strictdoc-elements.json`:

- one document per Unit: `DOC-CONSTRUCTION-<Unit UID>` (file
  `construction-<unit-uid-lowercase>.sdoc`, the Unit recorded in the
  document's `unit` field), alongside the Inception documents;
- every Construction element with its `key`, `unit`, `doc` and
  parents as its stage's side-input spelled them — a parent naming
  another Unit's element carries that Unit in its `unit` field;
- the artifact-level entries (`id_less_artifacts`) of the stages
  that issue no element IDs (nfr-design, infrastructure-design,
  code-generation), each under its Unit's construction document;
- a top-level `units` list mapping each Unit's record-directory
  name to its Unit UID (the aggregation resolves segment IDs
  through it).

While collecting, write `strictdoc-stage-units.json`:
`{"expected": [...], "found": [...]}` of `{stage, unit}` pairs —
expected is the five per-unit Construction stages × the intent's
Units (record-directory names); found is the pairs whose side-input
file was actually present. Do not manufacture a side-input for a
stage that did not run, and do not drop one that did: the found
list is evidence, and the absent pairs are reported from it in
Step 4. The declaration is mandatory for this stage, and it is
not trusted on its own: `strictdoc-verify` also derives the found
set mechanically from the traceability segments collected in
Step 4, cross-checks the declaration against it (a disagreement
is an integrity failure), and computes the scope differences from
the derived set — an absence cannot be silenced by omitting the
manifest or by declaring a stage found that did not run.

### Step 2: Generate the SDoc Tree

Copy the intent's `strictdoc-state.json` from the SDoc generation
stage's record dir into this stage's record dir (the SAME state:
MIDs, established splits and ALM correspondence are shared, and an
element belongs to exactly one Unit and one document). Run
`{{INVOKE}} strictdoc-generate --elements <record>/strictdoc-elements.json --grammar {{HARNESS_DIR}}/tools/aidlc_grammar.sgra --out <record>/sdoc --state <record>/strictdoc-state.json`.
Generation is deterministic: re-running it on unchanged inputs
reproduces byte-identical documents and an unchanged state file. A
refusal (element data contradicting an established split or a
journalled application) stops the stage; report it verbatim.

### Step 3: Export HTML and ReqIF

Run StrictDoc (pinned version; the plugin doctor checks it) over
the generated tree, as in the Inception generation stage: HTML,
then the two ReqIF exports (`--formats reqif-sdoc
--reqif-enable-mid`) the identifier-stability check compares. Any
export error stops the stage; report it verbatim. (A duplicate-UID
error here means two elements were given the same identity key —
that is an assembly defect in Step 1, not something to patch in
the generated files.)

### Step 4: Verify Deterministically

Collect ALL `traceability.json` segments — the Inception stages'
and every per-unit Construction stage's — into `<record>/segments/`
(copies; the originals remain the segment-level record).

**First Construction run — baseline the construction section.**
The intent's expectation was baselined at the Inception generation
without a `construction` section (this stage's data did not exist
yet). The per-Unit verifier consumes that section, so on this
stage's first run for the intent, derive the construction-inclusive
candidate from THIS RUN'S INPUTS ONLY (the assembled working set,
the Inception proposals, the collected segments, and
`<record>/strictdoc-stage-units.json` — never from the generated
tree or the state file):

`{{INVOKE}} strictdoc-expectation --elements <record>/strictdoc-elements.json --proposals <refinement-record>/strictdoc-proposals.json --segments <record>/segments --stage-units <record>/strictdoc-stage-units.json --out <record>/strictdoc-expectation.candidate.json`

Present the derived file at the gate: baselining it is a deliberate
amendment of the intent's frozen expectation. Judge the amendment
by this scoped comparison rule — never by a literal comparison of
the candidate's fields against the frozen file. The amendment is
valid iff:

- the per-document inventories of the already-baselined documents
  are unchanged: the candidate's `construction.documents` entries
  for the Inception documents match the inventories the frozen
  baseline was built from — a difference there means the inputs
  changed, which is reported, not absorbed; and
- the scoped verification against the unchanged frozen Inception
  file (below) passes.

The whole-tree top-level fields — the `nodes_by_type` totals,
`relations_total` and `traceable_nodes` — are EXPECTED to change,
by exactly the added Construction documents' contribution. Do not
apply a literal top-level comparison to them: it would flag every
valid first-Construction amendment.

**How verification runs on this first run.** The combined
`strictdoc-verify` below runs against the baselined Inception
expectation, and it knows the shape of this run: the element data
carries Construction data but the frozen expectation has no
construction section, so its SDoc and ReqIF inventory checks run
**scoped to the baselined portion** — the Inception documents (the
documents the element data lists without a Unit) — and integrity-
check that portion on this run: tampering with a baselined
document still fails the stage here. The two legs that cannot run
yet are recorded in the generation check as named **DEFER** entries
(kind DEFER, mirrored into the check's unfulfilled list, so the
sensor names them at the gate; they are reported state, not
integrity failures, and the verifier still exits 0 when the scoped
checks pass):

- the **full-tree SDoc/ReqIF inventory verification** — DEFER, no
  baselined construction section;
- the **per-Unit verification leg** — DEFER, no baselined
  construction section.

Run the per-Unit verifier (below) on this run too: against an
expectation with no construction section it prints that named
DEFER and exits 0, running no per-Unit checks — the DEFER comes
from the tool, never from improvisation. **Once the amended file
is baselined (presented, approved, frozen), re-run BOTH verifiers
against it**: the combined verifier then runs unscoped and the
per-Unit verifier runs in full, gating exactly as in steady
state. On later runs the frozen file, construction section
included, is used as-is from the start.

Then run:

`{{INVOKE}} strictdoc-verify --generated <record>/sdoc --state <record>/strictdoc-state.json --elements <record>/strictdoc-elements.json --segments <record>/segments --proposals <refinement-record>/strictdoc-proposals.json --expectation <record>/strictdoc-expectation.json --reqif <record>/reqif1/reqif/output.reqif --reqif <record>/reqif2/reqif/output.reqif --stage-units <record>/strictdoc-stage-units.json --out-generation <record>/strictdoc-generation-check.json --out-refinement <record>/strictdoc-refinement-check.json`

The aggregation keys segments by (stage, Unit): the same upstream
ID detailed by two Units is two chains, counted separately, never
merged and never double-counted. Then run the per-Unit verifier
(`python3 {{HARNESS_DIR}}/tools/strictdoc_verify_units.py --generated <record>/sdoc --elements <record>/strictdoc-elements.json --state <record>/strictdoc-state.json --expectation <record>/strictdoc-expectation.json --generation-check <record>/strictdoc-generation-check.json --aggregation <record>/strictdoc-generation-check.aggregation.json`): per-document node and relation counts, cross-unit relations, MID uniqueness across the whole tree, and the scope differences. An integrity failure (exit 1 from either verifier) stops the stage: report the failing checks, do not patch outputs by hand. (The per-Unit verifier's named DEFER on a first Construction run is exit 0, not an integrity failure — see above.)

### Step 5: Write the Construction Report

Write `strictdoc-integration-extension-construction-report.md` from the check files —
every number quoted from tool output, never from your own count:

- per-Unit node and relation counts, the cross-unit relations by
  name, MID uniqueness across the tree, and the Inception ->
  per-Unit chain state (which Unit chains are implemented end to
  end);
- **every unfulfilled state by name**: each GAP, DANGLING and
  ORPHAN finding, and **each absent (stage, Unit) pair** from the
  check file's scope differences — a Unit missing a stage is
  presented as state at the gate, with the stage and the Unit
  named;
- the known-amended item (ReqIF SpecRelation identifier stability)
  as classified in the check file;
- the standing limit, in substance: Construction elements are
  traced as issued; the refinement loop does not run on them yet;
- on this stage's first run for the intent, BOTH deferred legs
  stated as **DEFER — no baselined construction section**, with
  the reason and the derived candidate's disposition (presented
  for baselining), exactly as the Inception generation stage
  states its first-generation DEFER: the full-tree SDoc/ReqIF
  inventory verification and the per-Unit verification leg. The
  report takes these from the generation check file's DEFER
  entries (its `deferred` list, mirrored in `unfulfilled`) and
  the per-Unit verifier's own DEFER output — on a first run the
  per-Unit counts and cross-unit/MID verdicts do not exist yet,
  so quote the scoped (Inception-portion) tallies as what they
  are — the baselined portion's integrity result — and the two
  DEFERs by name; never present the deferred legs' numbers as
  if they had run.

### Step 6: Open the Approval Gate

Run `{{INVOKE}} engine orchestrate report --stage strictdoc-integration-extension-construction-generation --result awaiting-approval`.

### Step 7: Present Completion & Request Approval

Completion emoji: :link:
Review path: this stage's engine-resolved record dir.
Standard 2-option approval (Approve / Request Changes).
STOP for the human response. Report Approve with
`--result approved --user-input '<exact choice>'`; report
Request Changes with `--result rejected --user-input '<feedback>'`, revise
the artifacts, then report `--result revised` before re-presenting.

## Sensors

The `strictdoc-generation` advisory sensor reads this stage's
`strictdoc-generation-check.json` and reports the trace state:
integrity failures, unfulfilled items, and every absent (stage,
Unit) scope difference by name. It REPORTS; it does not block —
the gate's human decides with its findings in front of them.

## Learn

While running this stage, record observations in the engine-created
`<record>/<phase>/<stage>/memory.md`. Treat it as an output-only target:
never read, probe, create, or initialize it. Follow the active harness's
diary-write discipline when inserting entries under Interpretations,
Deviations, Tradeoffs, and Open questions, each with an ISO 8601 timestamp.

Stage files are immutable framework artefacts — the ritual writes into the
harness, not into this file.
