---
target: nfr-requirements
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

Write `strictdoc-elements-nfr-requirements.json` beside this stage's
other outputs, under the engine-resolved per-unit record dir (the
same dir this stage's `.md` artifacts and `traceability.json` land
in). This is a sensor/stage SIDE-INPUT for the strictdoc plugin, not
a stage deliverable — it is not in `produces:` (which resolves to
`.md` artifacts).

The file carries the elements this stage issues for THIS Unit, in
the strictdoc element-data shape. This stage's element IDs are the
detailed NFRs (`NFR{n}.{m}`), each inheriting its Inception
`NFR{n}` and appending a sub-number:

```json
{"elements": [
  {"uid": "<detailed NFR ID exactly as this stage spells it, e.g. NFR1.1>",
    "key": "<Unit UID>:<detailed NFR ID>",
    "type": "REQUIREMENT",
    "title": "<short title>",
    "statement": "<the detailed requirement's statement, verbatim in substance>",
    "doc": "DOC-CONSTRUCTION-<Unit UID>",
    "section": "NFR Requirements",
    "category": "NFR",
    "unit": "<owning Unit UID>",
    "artifact": "<the per-kind requirements file the NFR sits in>",
    "parents": [{"uid": "<the Inception NFR{n} this one details>", "role": "Refines"}]}
]}
```

Rules: detailed NFR IDs are derived PER UNIT — this Unit's `NFR1.1`
and another Unit's `NFR1.1` are different requirements. The `key`
field (`<Unit UID>:<local ID>`) is therefore mandatory: it is the
element's identity in the SDoc tree, where UIDs must be unique
across documents. The bare local ID stays in `uid`, exactly as this
stage spells it, and the parent is the global Inception `NFR{n}` it
details. Use only IDs this stage actually issued — never invent an
ID to fill the file. An artifact of this stage that carries no
element IDs (e.g. `tech-stack-decisions.md`) is recorded once at
artifact level in a top-level `id_less_artifacts` list rather than
being decomposed here. Decomposition to StrictDoc granularity is
the refinement stage's job, not this stage's.
