---
slug: strictdoc-integration-extension-sdoc-generation
number: 2.8
name: StrictDoc SDoc Generation
plugin: strictdoc-integration-extension
phase: inception
execution: CONDITIONAL
condition: Execute when the strictdoc-integration-extension-traceability scope is selected and strictdoc-integration-extension-refinement has been approved for this intent. Applies the approved proposals, generates the SDoc tree, exports ReqIF, and reports the cross-stage trace state at the gate.
lead_agent: aidlc-architect-agent
mode: inline
produces:
  - strictdoc-integration-extension-traceability-report
consumes:
  - artifact: strictdoc-integration-extension-refinement-report
    required: true
requires_stage:
  - strictdoc-integration-extension-refinement
sensors:
  - strictdoc-generation
  - strictdoc-refinement
scopes:
  - strictdoc-integration-extension-traceability
ars:
  targets: [ve]
  cost: 3
inputs: The approved strictdoc-proposals.json, strictdoc-elements.json and strictdoc-approval.json from the refinement stage's record dir; the per-stage traceability.json segments; the intent's strictdoc-expectation.json (baselined on the intent's first generation — Step 4; absent before that); the previous run's strictdoc-state.json if one exists
outputs: strictdoc-integration-extension-traceability-report.md (under this stage's record dir, engine-resolved); side outputs in the same dir — strictdoc-elements.json (post-apply working set), strictdoc-state.json, sdoc/ (generated .sdoc + grammar), reqif exports, strictdoc-generation-check.json, strictdoc-refinement-check.json
---

# StrictDoc SDoc Generation

> Numbering note: the authored frontmatter `number: 2.8` is a
> composition hint, not the effective stage number. The AI-DLC graph
> compiler preserves existing stage numbers and assigns plugin
> stages fresh numbers past the phase's highest existing one; in
> the WP2 compose test this stage was assigned **2.11** (and
> strictdoc-integration-extension-refinement **2.10**). Route and refer by slug, never by
> the authored number. See docs/design/plugin-packaging.md §4
> ("Assigned stage numbers").

MANDATORY: Follow stage-protocol.md for approval gates, question format, and completion messages.

This stage turns the intent's element data into the persistent SDoc
record: it applies the refinement proposals **the human approved at the
previous stage's gate**, generates the SDoc documents deterministically
(MIDs and established splits preserved by the state file), exports HTML
and ReqIF, and verifies everything with the deterministic verifiers. The
SDoc tree produced here is a first-class record, not a disposable view:
regeneration must never overwrite identifiers or state that an ALM tool
has taken over through ReqIF, which is why generation is stateful and
refuses to run against data that contradicts an established split.

## Steps

### Step 1: Apply the Approved Proposals

Copy `strictdoc-elements.json` from the refinement stage's record dir
into this stage's record dir. Apply exactly the approved proposals file,
bound by the approval record the refinement stage's gate produced:

`{{INVOKE}} strictdoc-apply-proposals --elements <record>/strictdoc-elements.json --state <record>/strictdoc-state.json --approval <refinement-record>/strictdoc-approval.json --intent <intent-id> --scope strictdoc-integration-extension-traceability <refinement-record>/strictdoc-proposals.json`

(For `--state`, use this stage's state file: copy the previous run's
`strictdoc-state.json` here first if one exists; the tools create it on
first use.) The apply step verifies the approval record before writing
anything — the proposals file's hash must equal the record's, the
record's intent and scope must match this intent, and the record must
not be consumed — and consumes it on success. If the apply step or the
generator refuses — a missing, mismatched or consumed approval record,
proposals changed after approval, a proposal that contradicts an
established split, element data that removed or rewrote an established
child — STOP and report the refusal verbatim. Never edit the proposals,
the element data, or the state file to make a refusal go away, and
never record an approval yourself: approval records are written only
at the refinement stage's gate, on the human's decision there. An
established split changes only through a deliberate, human-approved
state amendment.

### Step 2: Generate the SDoc Tree

Run `{{INVOKE}} strictdoc-generate --elements <record>/strictdoc-elements.json --grammar {{HARNESS_DIR}}/tools/aidlc_grammar.sgra --out <record>/sdoc --state <record>/strictdoc-state.json --alm-check <record>/strictdoc-alm-generation-check.json`.
Generation is deterministic: re-running it on unchanged inputs
reproduces byte-identical documents and an unchanged state file.
The `--alm-check` file carries any ALM FIELD CONFLICT flags (element
data that tried to write an ALM-owned field) in machine-readable
form, for Step 4 to fold into the generation check. If the generator
refuses because the state file was lost, restore the state from
version control — never delete-and-regenerate: the state carries
the ALM correspondence, the applied journal and the established
splits, and a stateless run over part-carrying data is refused
unless it is a genuinely new intent run with `--bootstrap` (whose
minted splits are recorded as unapproved-bootstrap and named at
verification).

### Step 3: Export HTML and ReqIF

Run StrictDoc (pinned version; the plugin doctor checks it) over the
generated tree:

- `strictdoc export <record>/sdoc --output-dir <record>/html`
- `strictdoc export <record>/sdoc --formats reqif-sdoc --reqif-enable-mid --output-dir <record>/reqif1`
- the same export again into `<record>/reqif2` (the two-export pair is
  what the ReqIF identifier-stability check compares)

Any export error stops the stage; report it verbatim.

### Step 4: Verify Deterministically

Collect the per-stage `traceability.json` segments from the Inception
stages' record dirs into `<record>/segments/` (copies — the originals
remain the segment-level record).

**First generation of an intent — baseline the expectation first.**
The expectation is the independent half of this stage's verification:
it is intent-owned and frozen, and the verifiers compare generated
output against it, so it must be fixed before they run. If the intent
has no baselined `strictdoc-expectation.json` yet, derive the
candidate from THIS RUN'S INPUTS ONLY (never from the generated tree,
the ReqIF exports or the state file):

`{{INVOKE}} strictdoc-expectation --elements <record>/strictdoc-elements.json --proposals <refinement-record>/strictdoc-proposals.json --segments <record>/segments --out <record>/strictdoc-expectation.candidate.json`

Present the derived file at the gate as the baseline candidate. Once
baselined, it is copied to the intent's `strictdoc-expectation.json`
and frozen: later runs verify against the frozen file as-is, and a
changed baseline is a deliberate amendment, presented and recorded —
never a silent re-derivation. **Until a baselined file exists, do not
run `strictdoc-verify`** (its `--expectation` input is absent, by
design): the generation itself and the exports still run, but the
independent-verification leg is **DEFER — no baselined expectation
(first generation; the derived candidate is presented for
baselining)**, and Step 5's report must state exactly that, by name,
with the reason. DEFER is a designed state, not an improvisation —
and it is never reported as a verification pass.

With a baselined expectation in place, run:

`{{INVOKE}} strictdoc-verify --generated <record>/sdoc --state <record>/strictdoc-state.json --elements <record>/strictdoc-elements.json --segments <record>/segments --proposals <refinement-record>/strictdoc-proposals.json --expectation <record>/strictdoc-expectation.json --reqif <record>/reqif1/reqif/output.reqif --reqif <record>/reqif2/reqif/output.reqif --alm-check <record>/strictdoc-alm-generation-check.json --out-generation <record>/strictdoc-generation-check.json --out-refinement <record>/strictdoc-refinement-check.json`

(When a return import ran for this intent, pass its check file too:
a second `--alm-check <record>/strictdoc-alm-return-check.json`,
written by `strictdoc-return-import --check-out`.)

The expectation file is the intent's baselined expectation (node and
relation counts, chains, gaps — schema in the plugin README,
"Verification expectation"): derived from the run's inputs by
`strictdoc-expectation` at the intent's first generation, baselined
into the intent, and changed only deliberately afterwards. An
integrity failure (exit 1) stops the stage: report the failing
checks, do not patch outputs by hand.

### Step 5: Write the Traceability Report

Write `strictdoc-integration-extension-traceability-report.md` from the two check files —
every number quoted from tool output, never from your own count:

- node and relation counts (SDoc and ReqIF), identifier stability
  outcome, and the verification tallies per sub-verifier — or, on an
  intent's first generation, the independent-verification leg stated
  as **DEFER — no baselined expectation**, with the reason and the
  derived candidate's disposition (presented for baselining); a
  first-generation report that presents verification as passed, or
  omits the DEFER, is a defect;
- **input rule for the DEFER case**: on a first generation Step 4
  produced NO check files (the verifier did not run), so this
  report is written from the generation and export outputs and
  the derived candidate only. State the node and relation counts
  as generation outputs, not as verification results; state the
  DEFER by name, with its reason and the candidate's disposition;
  and quote NO verification tallies, NO unfulfilled-state list
  (GAP / DANGLING / ORPHAN / projection / ALM / bootstrap
  findings), NO GC-L4 follow-ups and NO identifier-stability
  outcome — none were produced on this run. The unfulfilled-state
  enumeration below applies from the first run that has check
  files; on a DEFER run, say so instead of filling the sections
  from other sources;
- **every unfulfilled state by name**: each GAP, DANGLING and ORPHAN
  finding from the generation check, each UNREALIZED and ORPHAN-LINK
  projection finding (GC-L5), each ALM finding folded into it
  (ALM_CONFLICT / ALM_UNKNOWN / ALM_MISSING) and each
  UNAPPROVED_BOOTSTRAP split, and each GC-L4 follow-up (a
  refinement child nothing traces to yet), each parent-retained
  relation (the GC-L3 exception) and each LINK DISTRIBUTION
  MIGRATION parent from the refinement check.
  Unfulfilled states are presented as state at the gate; a report that
  omits them is a defect, not a summary;
- the known-amended item (ReqIF SpecRelation identifier stability) as
  classified in the check file, so it stays visible without failing
  the stage.

### Step 6: Open the Approval Gate

Run `{{INVOKE}} engine orchestrate report --stage strictdoc-integration-extension-sdoc-generation --result awaiting-approval`.

### Step 7: Present Completion & Request Approval

Completion emoji: :link:
Review path: this stage's engine-resolved record dir.
Standard 2-option approval (Approve / Request Changes).
STOP for the human response. Report Approve with
`--result approved --user-input '<exact choice>'`; report
Request Changes with `--result rejected --user-input '<feedback>'`, revise
the artifacts, then report `--result revised` before re-presenting.

## Sensors

Two advisory sensors read this stage's check files. `strictdoc-generation`
reports the trace state (integrity failures and unfulfilled items, by
name). `strictdoc-refinement` reports the proposals↔SDoc↔state
cross-consistency verdict and the GC-L4 follow-ups. Both REPORT; neither
blocks — the gate's human decides with their findings in front of them.

## Learn

While running this stage, record observations in the engine-created
`<record>/<phase>/<stage>/memory.md`. Treat it as an output-only target:
never read, probe, create, or initialize it. Follow the active harness's
diary-write discipline when inserting entries under Interpretations,
Deviations, Tradeoffs, and Open questions, each with an ISO 8601 timestamp.

Stage files are immutable framework artefacts — the ritual writes into the
harness, not into this file.
