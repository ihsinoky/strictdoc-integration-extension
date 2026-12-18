---
id: strictdoc-refinement
kind: deterministic
command: bun {{HARNESS_DIR}}/tools/aidlc-sensor-strictdoc-refinement.ts
default_severity: advisory
description: Reports the refinement cross-consistency verdict (approved proposals vs generated SDoc vs state file) and names refinement children that nothing traces to yet as open follow-ups (strictdoc plugin, advisory)
category: document-traceability
matches: "**/{aidlc-docs,intents}/**"
input_schema:
  output_path: string
  stage_slug: string
output_schema:
  pass: boolean
  findings_count: integer
  failures: string[]
  followups: string[]
timeout_seconds: 10
---

# strictdoc-refinement sensor (strictdoc)

ADVISORY. Reads `strictdoc-refinement-check.json`, written by the
refinement cross-verifier inside `strictdoc-verify`, which checks three
artefacts against each other: the human-approved proposals, the generated
SDoc (parsed directly), and the generator state file. Child titles and
statements must be byte-equal to the approved proposals, state splits
must equal the proposals, every SDoc MID must equal the state file's
MID, and all MIDs must be unique. Any mismatch fails the sensor
(advisory) with the failing checks named.

The sensor also reports **follow-ups**: children created by this run's
splits that no other element traces to yet (granularity criteria
GC-L4). A refinement run legitimately opens such trace work; what it
must never do is present it as completed traceability. Follow-ups are
therefore findings, and the sensor does not pass while any remain —
closing them is the design/verification stages' work, surfaced here so
the gate sees it.

Two WP6 states are likewise named in the verdict, not folded into a
pass: **parent-retained relations** (the GC-L3 exception — a relation
an approved proposal deliberately kept at the parent, with its
reason) and **migration findings** (established splits that predate
link distribution, with the relations still at parent level listed;
no distribution is invented for them).

## Advisory note

The framework has no blocking sensor severity yet, so a `SENSOR_FAILED` here
is REPORTED, not enforced.
