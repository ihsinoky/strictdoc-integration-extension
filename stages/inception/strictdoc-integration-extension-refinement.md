---
slug: strictdoc-integration-extension-refinement
number: 2.75
name: StrictDoc Refinement (Proposal)
plugin: strictdoc-integration-extension
phase: inception
execution: CONDITIONAL
condition: Execute when the strictdoc-integration-extension-traceability scope is selected and element data slices exist from the ID-issuing Inception stages. This stage PROPOSES granularity refinements and stops at its approval gate; it never applies them.
lead_agent: strictdoc-integration-extension-refinement-agent
mode: inline
produces:
  - strictdoc-integration-extension-refinement-report
consumes:
  - artifact: requirements
    required: false
  - artifact: stories
    required: false
  - artifact: components
    required: false
  - artifact: decisions
    required: false
requires_stage:
  - units-generation
sensors:
  - strictdoc-proposals
scopes:
  - strictdoc-integration-extension-traceability
ars:
  targets: [ve, r]
  cost: 4
inputs: strictdoc-elements-<stage>.json side-inputs from the record dirs of requirements-analysis, user-stories, domain-design and units-generation; the StrictDoc state file (strictdoc-state.json in the SDoc generation stage's record dir from the previous run; absent on the first run)
outputs: strictdoc-integration-extension-refinement-report.md, strictdoc-proposals.json, strictdoc-proposals-check.json, strictdoc-approval.json (on approval only; side outputs under this stage's record dir, engine-resolved)
---

# StrictDoc Refinement (Proposal)

> Numbering note: the authored frontmatter `number: 2.75` is a
> composition hint, not the effective stage number. The AI-DLC graph
> compiler preserves existing stage numbers and assigns plugin
> stages fresh numbers past the phase's highest existing one; in
> the WP2 compose test this stage was assigned **2.10** (and
> strictdoc-integration-extension-sdoc-generation **2.11**). Route and refer by slug,
> never by the authored number. See docs/design/plugin-packaging.md
> §4 ("Assigned stage numbers").

MANDATORY: Follow stage-protocol.md for approval gates, question format, and completion messages.

This stage is the proposal half of the strictdoc B+C hybrid. The lead agent
reads the intent's element data — whose decomposition is uneven: compound
prose elements, artifacts without element IDs, one-hop trace segments — and
proposes, as data, how compound elements decompose into atomic elements at
StrictDoc/ReqIF granularity. **Nothing in this stage applies a proposal.**
Application happens in `strictdoc-integration-extension-sdoc-generation`, after this stage's
approval gate, because an approved split mints child identifiers that are
never renumbered, reused or removed afterwards, and borderline split
choices are real decisions (two competent agents diverge on them) that
belong to the human, not to the proposing agent.

## Steps

### Step 1: Assemble the Working Element Set

Collect the `strictdoc-elements-<stage>.json` side-inputs the contributing
Inception stages emitted into their record dirs and merge them into one
working element set at this stage's record dir as `strictdoc-elements.json`
(documents, elements, id_less_artifacts). Read the StrictDoc state file
(`strictdoc-state.json` from the previous generation run's record dir; on
the first run there is none — treat every split as unestablished). Do not
edit either input beyond the merge, with one exception: **carry
established parts**. The fresh slices carry element metadata and links,
not the parts of splits established in earlier runs. Where the state
file records an established split's parts (`established_parts`) for a
parent whose merged element carries none, carry the recorded parts into
the working set — the state is authoritative for established structure;
the slices supply current content for the parents. The working set
presented at this stage's gate must be complete; the apply tool and the
generator carry the same way as a safety net, but do not rely on them.

### Step 2: Draft the Proposals

The lead agent (strictdoc-integration-extension-refinement-agent) applies the granularity
criteria from its knowledge to every element and writes
`strictdoc-proposals.json`: exactly one decision per element (`split`,
`no_split`, `flag`, `already_refined`), child UIDs by derivation, rule IDs
cited for every decision, and adjudication notes on every flagged or
borderline case. A `split` decision for a relation-carrying element also
carries the link distributions (GC-L3): every relation the element
touches is distributed over the children, or retained at the parent
with a stated reason.

### Step 3: Validate the Proposals Deterministically

Run `{{INVOKE}} strictdoc-validate-proposals --elements <record>/strictdoc-elements.json --state <state-file> --json-out <record>/strictdoc-proposals-check.json <record>/strictdoc-proposals.json`.
This is a read-only validation (schema, UID derivation, no agent-assigned
MIDs, completeness, consistency with established splits, complete link
distributions for relation-carrying splits). If it fails, the
lead agent revises its own proposals and re-validates; it never edits the
element data or the state file to make a proposal pass.

### Step 4: Write the Refinement Report

Write `strictdoc-integration-extension-refinement-report.md` — the document the human approves.
It must contain:

- the decision tally by action, quoted from `strictdoc-proposals-check.json`
  (numbers come from the tools, never from the agent's own count);
- every proposed split in full: parent, criteria cited, and each child's
  UID, title and statement, so approval is approval of the actual content
  that will be minted;
- every `flag` case with the specific question the human must settle,
  including the known borderline shapes (durability-vs-organisation design
  elements; stakeholder-level elements with ambiguous downstream
  decomposition);
- the standing notice, verbatim in substance: approving this stage
  approves these splits; approved splits mint permanent child identifiers
  (never renumbered, reused or removed), and established splits are
  created only through this gate.

### Step 5: Open the Approval Gate

Run `{{INVOKE}} engine orchestrate report --stage strictdoc-integration-extension-refinement --result awaiting-approval`.

### Step 6: Present Completion & Request Approval

Completion emoji: :scissors:
Review path: this stage's engine-resolved record dir.
Standard 2-option approval (Approve / Request Changes).
STOP for the human response. Report Approve with
`--result approved --user-input '<exact choice>'`; report
Request Changes with `--result rejected --user-input '<feedback>'`, revise
the proposals (a revised proposal set is a new run of this stage, never an
in-place edit of an approved one), then report `--result revised` before
re-presenting. **On approval, do not apply anything** — application is the
next stage's first step, and it applies exactly the approved
`strictdoc-proposals.json`, bound by the approval record of Step 7.

### Step 7: Record the Approval (Approve only)

When — and only when — the human approves, record the approval BEFORE
reporting the stage approved:

`{{INVOKE}} strictdoc-record-approval --elements <record>/strictdoc-elements.json --state <state-file> --intent <intent-id> --scope strictdoc-integration-extension-traceability --approver <the approving human's identity> --out <record>/strictdoc-approval.json <record>/strictdoc-proposals.json`

The record binds the exact proposals bytes (sha256), the intent, the
scope, the approver and the timestamp. The generation stage's apply
step requires this record, recomputes the hash, and consumes the
record on use: proposals changed after approval, a record belonging
to another intent or scope, and a second application under the same
record all refuse. A Request Changes outcome writes no record;
revised proposals are a new run of this stage and get their own
record. The record is a plain JSON file — it binds the pipeline to
this gate; it is not a signature, and nobody but this step, at this
gate, on the human's approval, may write one.

## Sensors

The `strictdoc-proposals` advisory sensor reads
`strictdoc-proposals-check.json` and reports any mechanical defect in the
proposals. It does not judge the splits; the gate does.

## Learn

While running this stage, record observations in the engine-created
`<record>/<phase>/<stage>/memory.md`. Treat it as an output-only target:
never read, probe, create, or initialize it. Follow the active harness's
diary-write discipline when inserting entries under Interpretations,
Deviations, Tradeoffs, and Open questions, each with an ISO 8601 timestamp.

Stage files are immutable framework artefacts — the ritual writes into the
harness, not into this file.
