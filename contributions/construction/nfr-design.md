---
target: nfr-design
plugin: strictdoc-integration-extension
adds:
  scopes:
    - strictdoc-integration-extension-traceability
fragments:
  - anchor: end-of-steps
    order: 100
---

## fragment: end-of-steps

### Step (strictdoc): Emit the element inventory side-input

Write `strictdoc-elements-nfr-design.json` beside this stage's other
outputs, under the engine-resolved per-unit record dir (the same dir
this stage's `.md` artifacts and `traceability.json` land in). This
is a sensor/stage SIDE-INPUT for the strictdoc plugin, not a stage
deliverable — it is not in `produces:` (which resolves to `.md`
artifacts).

This stage issues NO element IDs: its traceability targets are the
concrete design solutions in prose (a caching architecture, a retry
policy), not elements. The side-input therefore carries an empty
`elements` list and records this stage's artifacts at artifact level:

```json
{"elements": [],
 "id_less_artifacts": [
   {"doc": "DOC-CONSTRUCTION-<Unit UID>", "section": "NFR Design",
    "file": "<design artifact file>", "text": "<one-line summary>"}
 ]}
```

Record each produced design artifact once (`performance-design.md`,
`security-design.md`, `scalability-design.md`, `reliability-design.md`,
`observability-design.md`, `logical-components.md`, as produced for
this Unit's kind). The file's PRESENCE is the record that this stage
ran for this Unit: the strictdoc construction generation stage
compares the side-inputs found against the (stage, Unit) pairs the
scope expected, and an absent stage is reported by name at the gate
— never write this file for a stage run that did not happen, and
never omit it for one that did. The stage's `traceability.json`
segment (detailed NFR -> design solution) is collected separately
by the generation stage; its prose targets are coverage evidence,
not element links.
