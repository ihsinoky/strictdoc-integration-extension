---
id: strictdoc-generation
kind: deterministic
command: bun {{HARNESS_DIR}}/tools/aidlc-sensor-strictdoc-generation.ts
default_severity: advisory
description: Reports the SDoc generation stage's verification verdict, naming every unfulfilled trace state (GAP, DANGLING, ORPHAN), every absent (stage, Unit) scope difference (ABSENT), every ALM finding folded from the ALM check files (ALM_CONFLICT, ALM_UNKNOWN, ALM_MISSING), every split minted under an explicit bootstrap (UNAPPROVED_BOOTSTRAP), every verification leg deferred for a missing baseline (DEFER), and every integrity failure instead of passing silently (strictdoc plugin, advisory)
category: document-traceability
matches: "**/{aidlc-docs,intents}/**"
input_schema:
  output_path: string
  stage_slug: string
output_schema:
  pass: boolean
  findings_count: integer
  unfulfilled: string[]
  integrity_failures: string[]
timeout_seconds: 10
---

# strictdoc-generation sensor (strictdoc)

ADVISORY. Reads `strictdoc-generation-check.json`, written by
`strictdoc-verify` after SDoc generation and ReqIF export, and reports the
stage's trace state at the phase gate:

- **integrity failures** — any check the deterministic verifiers failed
  (node/relation counts against expectation, trace chains, ReqIF
  SpecObject/SpecRelation counts and types, SpecObject identifier = MID
  stability across two exports);
- **unfulfilled states** — GAP, DANGLING and ORPHAN findings from the
  cross-stage aggregation of the per-stage `traceability.json` segments
  (the segments stay the segment-level record; this sensor reports their
  cross-stage aggregate, per the complement positioning);
- **scope differences** — ABSENT findings: a (stage, Unit) pair the
  scope expected an element-inventory side-input from, where none was
  produced (a Construction stage that did not run for that Unit). Each
  absence is named with its stage and Unit; an absent stage is reported
  state at the gate, not an integrity failure and never a silent skip.
  The found set is derived mechanically by `strictdoc-verify` from the
  traceability segments (the stage's `--stage-units` declaration
  supplies the expectation and is cross-checked against the derived
  set; the declaration is mandatory when Construction data is
  present), so an absence cannot be silenced by omitting or
  misdeclaring the manifest;
- **ALM findings** — ALM_CONFLICT / ALM_UNKNOWN / ALM_MISSING entries
  folded from the ALM check files (`strictdoc-generate --alm-check`,
  `strictdoc-return-import --check-out`): element data that tried to
  write an ALM-owned field (flagged, not applied), and SpecObjects or
  recorded MIDs an ALM return could not account for;
- **unapproved bootstrap splits** — UNAPPROVED_BOOTSTRAP entries: splits
  minted under an explicit `--bootstrap` generation (no state file,
  no approval record), recorded in the state by the generator and
  named here until they go through the approval-bound apply path.
- **deferred verification legs** — DEFER entries (fix package 22):
  on a first Construction run the frozen expectation has no
  baselined construction section, so `strictdoc-verify` runs its
  SDoc/ReqIF inventory checks scoped to the baselined (Inception)
  documents and records the legs that cannot run yet — the
  full-tree inventory verification and the per-Unit verification
  leg — as DEFER state in the check file's `deferred` list,
  mirrored here. A DEFER is named state at the gate, not an
  integrity failure and never a silent pass; the legs run in
  full once the amended expectation is baselined.

Either list being non-empty fails the sensor (advisory). This is the
no-silence rule: an unconnected requirement or a reference to a
non-existent element is presented as explicit state at the gate, never
folded into a pass.

One ReqIF check is classified rather than counted: SpecRelation
IDENTIFIER stability across exports. StrictDoc 0.32.2 re-mints relation
identifiers per export (as did 0.31.0, re-verified at the fix package
31 re-pin); the proposal's condition 8 was amended at the
stage-1 gate to require SpecObject identifier stability only, so the
verifier records that check under `known_amended` in the check file,
visible but not a failure.

## Advisory note

The framework has no blocking sensor severity yet, so a `SENSOR_FAILED` here
is REPORTED, not enforced — the phase gate's human approver decides with
these findings in front of them.
