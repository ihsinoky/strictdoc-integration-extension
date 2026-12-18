---
target: code-generation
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

Write `strictdoc-elements-code-generation.json` beside this stage's
other outputs, under the engine-resolved per-unit record dir (the
same dir this stage's `.md` artifacts and `traceability.json` land
in). This is a sensor/stage SIDE-INPUT for the strictdoc plugin, not
a stage deliverable — it is not in `produces:` (which resolves to
`.md` artifacts).

This stage issues NO element IDs: its traceability maps the elements
it was assigned (acceptance criteria, detailed `NFR{n}.{m}`,
`BR{group}.{seq}`) to implementation and test FILES. The side-input
therefore carries an empty `elements` list and records this stage's
summary artifacts at artifact level:

```json
{"elements": [],
 "id_less_artifacts": [
   {"doc": "DOC-CONSTRUCTION-<Unit UID>", "section": "Code Generation",
    "file": "code-summary.md", "text": "<one-line summary>"}
 ]}
```

The file's PRESENCE is the record that this stage ran for this Unit:
the strictdoc construction generation stage compares the side-inputs
found against the (stage, Unit) pairs the scope expected, and an
absent stage is reported by name at the gate — never write this file
for a stage run that did not happen, and never omit it for one that
did. The stage's `traceability.json` segment is collected separately
by the generation stage: it is the terminal hop of the per-Unit
aggregation (which elements this Unit's code actually implements),
and its file targets are coverage evidence, not element links.
