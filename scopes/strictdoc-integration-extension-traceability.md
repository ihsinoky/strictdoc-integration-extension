---
name: strictdoc-integration-extension-traceability
plugin: strictdoc-integration-extension
depth: Comprehensive
keywords:
  - strictdoc
  - traceability
  - reqif
  - sdoc
description: Run the strictdoc plugin's refinement and SDoc generation stages over the Inception element data, and its per-Unit Construction generation over the Construction inventories
skeleton: off
runner: true
---

# strictdoc-integration-extension-traceability scope

Comprehensive depth for work that wants element-level, machine-visible
traceability realized in StrictDoc: the Inception stages that issue
element IDs run under this scope (brought in by the plugin's
contributions), followed by the plugin's refinement stage — where a
specialist agent proposes granularity refinements and a human approves
them — and its SDoc generation stage, which applies the approved
proposals, generates the SDoc tree and reports the cross-stage trace
state, unfulfilled items included, at the gate. The five per-unit
Construction stages also run under this scope (again via the plugin's
contributions), and the plugin's Construction generation stage then
adds one SDoc document per Unit to the same tree and state, reporting
per-Unit trace state — absent stages named — at its gate.

## Why these stages, why skip those

Selecting this scope is the opt-in: the plugin's stages run under no
other scope, so an intent that does not choose strictdoc-integration-extension-traceability
is entirely unaffected by the plugin. Within Inception, the scope
carries the ID-issuing chain (requirements analysis, user stories,
domain design, units generation) because those stages' elements and
per-stage `traceability.json` segments are the refinement and
generation inputs. Within Construction, the scope carries the five
per-unit stages (functional design, NFR requirements, NFR design,
infrastructure design, code generation): two of them issue the
per-Unit element IDs the generation consumes, and all five produce
the per-unit traceability segments the aggregation spans. Build and
test and CI pipeline run once across Units and issue no element
IDs; they are not brought in. Operation remains out of this scope:
no ID series is confirmed there (proposal §5(a)).

## Membership

Keyword triggers: `strictdoc`, `traceability`, `reqif`, `sdoc`.
Membership lives on the stages: the plugin's three stages name this
scope in their `scopes:` list, and the four core Inception stages
and five core Construction stages are brought under it by the
plugin's contributions (`adds.scopes`).
