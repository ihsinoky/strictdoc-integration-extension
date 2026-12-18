---
target: requirements-analysis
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

Write `strictdoc-elements-requirements-analysis.json` beside this stage's other outputs,
under the engine-resolved record dir (the same dir this stage's `.md`
artifacts and `traceability.json` land in). This is a sensor/stage
SIDE-INPUT for the strictdoc plugin, not a stage deliverable — it is not
in `produces:` (which resolves to `.md` artifacts).

The file carries the elements this stage issues or owns, in the
strictdoc element-data shape:

```json
{"elements": [
  {"uid": "<element ID exactly as this stage spells it>",
    "type": "REQUIREMENT",
    "title": "<short title>",
    "statement": "<the element's statement, verbatim in substance>",
    "doc": "DOC-REQ",
    "section": "<the section of the source artifact the element sits in>",
    "category": "<FR | NFR | US | AC, when the element carries one>",
    "unit": "<owning Unit ID, when the element belongs to a Unit>",
    "artifact": "requirements-analysis.md",
    "parents": [{"uid": "<upstream element ID>", "role": "<Refines | Implements | Verifies, when the trace is typed>"}]}
]}
```

Rules: use only IDs this stage actually issued — never invent an ID to
fill the file; record an element's upstream links as `parents` exactly
as this stage's own traceability records them; an artifact of this
stage that carries no element IDs is recorded once at artifact level
in a top-level `id_less_artifacts` list (`{"doc": "DOC-REQ", "section":
"<section>", "file": "<artifact file>", "text": "<one-line summary>"}`)
rather than being decomposed here. Decomposition to StrictDoc
granularity is the refinement stage's job, not this stage's.
