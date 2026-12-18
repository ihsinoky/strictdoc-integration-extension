---
target: functional-design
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

Write `strictdoc-elements-functional-design.json` beside this stage's other
outputs, under the engine-resolved per-unit record dir (the same dir
this stage's `.md` artifacts and `traceability.json` land in). This is
a sensor/stage SIDE-INPUT for the strictdoc plugin, not a stage
deliverable — it is not in `produces:` (which resolves to `.md`
artifacts).

The file carries the elements this stage issues for THIS Unit, in the
strictdoc element-data shape. This stage's element IDs are the
business rules of `rules.md` (`BR{group}.{seq}`, from the fenced yaml
source-of-truth block):

```json
{"elements": [
  {"uid": "<BR ID exactly as this stage spells it, e.g. BR1.1>",
    "key": "<Unit UID>:<BR ID>",
    "type": "DESIGN_ELEMENT",
    "title": "<short title>",
    "statement": "<the rule's statement, verbatim in substance>",
    "doc": "DOC-CONSTRUCTION-<Unit UID>",
    "section": "Functional Design",
    "unit": "<owning Unit UID>",
    "artifact": "rules.md",
    "parents": [{"uid": "<source FR/NFR ID from the rule's source field>", "role": "Implements"},
                {"uid": "<an element of another Unit, when a rule implements that Unit's element>",
                 "unit": "<that Unit's UID>", "role": "Implements"}]}
]}
```

Rules: business-rule IDs are numbered PER UNIT — `BR1.1` in this Unit
and `BR1.1` in another Unit are different elements. The `key` field
(`<Unit UID>:<local ID>`) is therefore mandatory for every element
here: it is the element's identity in the SDoc tree, where UIDs must
be unique across documents. The bare local ID stays in `uid`, exactly
as this stage spells it. A reference to an element of ANOTHER Unit
must name that Unit in the parent's `unit` field; a reference without
one resolves to this Unit's own element of that ID first. Use only
IDs this stage actually issued — never invent an ID to fill the file.

`entities.md` carries named entities in its yaml catalogue but no ID
series: record it once at artifact level in a top-level
`id_less_artifacts` list (`{"doc": "DOC-CONSTRUCTION-<Unit UID>",
"section": "Functional Design", "file": "entities.md", "text":
"<one-line summary>"}`), and likewise `functional-spec.md` when it
carries no element IDs. Decomposition to StrictDoc granularity is
the refinement stage's job, not this stage's.
