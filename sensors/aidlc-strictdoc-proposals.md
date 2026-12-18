---
id: strictdoc-proposals
kind: deterministic
command: bun {{HARNESS_DIR}}/tools/aidlc-sensor-strictdoc-proposals.ts
default_severity: advisory
description: Reports whether a refinement proposals file is mechanically valid (one decision per element, derivation-shaped child UIDs, no agent-assigned MIDs, no contradiction with established splits) before the human approval gate (strictdoc plugin, advisory)
category: document-shape
matches: "**/{aidlc-docs,intents}/**"
input_schema:
  output_path: string
  stage_slug: string
output_schema:
  pass: boolean
  findings_count: integer
  invalid_items: string[]
  proposed_splits: string[]
  flagged: string[]
timeout_seconds: 10
---

# strictdoc-proposals sensor (strictdoc)

ADVISORY. Reads `strictdoc-proposals-check.json`, the verdict written by the
refinement stage's deterministic validation step
(`strictdoc-validate-proposals`, a read-only run of the apply tool), and
reports any mechanical defect in the proposals: missing or duplicate
decisions, malformed child UIDs, a MID-like field anywhere (the agent never
assigns MIDs), or a contradiction with a split already established in the
state file.

This sensor does not judge the splits themselves. Whether a proposed split
is right is the human's call at the refinement stage's approval gate — the
gate is also where borderline split choices are adjudicated, because an
approved split mints child identifiers that are never renumbered or removed
afterwards. The sensor's job is narrower: no proposal reaches that gate in a
shape the deterministic machinery would reject or misapply.

## Advisory note

The framework has no blocking sensor severity yet, so a `SENSOR_FAILED` here
is REPORTED, not enforced — the stage gate and the human approver carry the
decision.
