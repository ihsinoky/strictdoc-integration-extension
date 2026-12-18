# strictdoc-integration-extension — AI-DLC StrictDoc traceability plugin

[English](README.md) | [日本語](README.ja.md)

> An **AI-DLC plugin**: realizes AI-DLC's phase documentation as
> StrictDoc SDoc at element granularity, so requirement → design →
> verification traceability is machine-visible and ReqIF-ready for
> ALM-side traceability management and unique-ID numbering.

> **日本語要約**: AI-DLCのフェーズ成果物を要素粒度のStrictDoc
> SDocとして実現し、要求→設計→検証のトレースを機械可視化する
> プラグインです。粒度の細分化はエージェントが提案し、人間が
> ゲートで承認して初めて適用されます。生成・検証は決定的ツールが
> 行い、未達項目は必ず名指しされます。StrictDoc 0.32.2固定、
> AI-DLC 2.12でドッグフーディング実績あり。

> **Disclaimer**: this is a personal project. It is **not** an
> official AI-DLC or StrictDoc project, and it is not endorsed by
> either upstream. "AI-DLC" and "StrictDoc" are used only to name
> the tools this plugin integrates with.

## 1. What it does

- **Adds two Inception stages** under its own opt-in scope
  (`strictdoc-integration-extension-traceability`):
  - `strictdoc-integration-extension-refinement` — a specialist agent
    (`strictdoc-integration-extension-refinement-agent`) proposes granularity refinements
    of the intent's element data as a JSON proposals file; a human
    approves them at the stage gate. **Nothing is applied in this
    stage**: an approved split mints child identifiers that are
    never renumbered or removed, and borderline split choices are
    adjudicated at the gate, not by the proposing agent.
  - `strictdoc-integration-extension-sdoc-generation` — applies the approved proposals,
    generates the SDoc tree deterministically (MIDs and established
    splits preserved by a state file), exports HTML and ReqIF
    (`--reqif-enable-mid`), verifies everything with deterministic
    tools, and reports the cross-stage trace state — unfulfilled
    items named — at the gate.
- **Enriches the four ID-issuing Inception stages** (requirements
  analysis, user stories, domain design, units generation) with a
  contribution that brings them under the plugin scope and has each
  emit its element inventory as a machine-readable side-input.
- **Ships three advisory sensors** (proposals validity, generation
  trace state, refinement cross-consistency) that REPORT findings —
  the framework has no blocking sensor severity — under a no-silence
  rule: GAP/DANGLING/ORPHAN states and refinement follow-ups are
  always named, never folded into a pass.
- **Ships deterministic tools** (the verified spike/WP1 machinery,
  ported): SDoc generation with split-integrity guards, proposal
  validation/application, and independent verifiers for SDoc, ReqIF
  and refinement consistency. The agent proposes and reports;
  numbers always come from the tools.

## 2. Prerequisites

- Python 3 with **StrictDoc pinned at 0.32.2**:
  `python3 -m pip install strictdoc==0.32.2`. StrictDoc is the
  extension's runtime (its CLI performs export/validation), so the
  plugin's tool entrypoints (Bun `.ts`) spawn `python3` on sibling
  Python tools. The plugin doctor check (`tools/strictdoc-integration-extension-doctor.ts`)
  verifies the install and the pin. Its advisory binary check
  probes every candidate (`STRICTDOC_BIN`, PATH, project
  `.venv`/`venv`) the same way — the candidate must execute and
  its `--version` must report the pinned 0.32.2; a failed probe
  continues the search, and the advisory fires only when no
  candidate passes (fix package 22).

## 3. Compatibility and installation

- **AI-DLC**: developed against the 2.11.x plugin surface and
  dogfooded on **AI-DLC 2.12** (a full formal run generated and
  exported SDoc with this plugin at v0.3.5). Other AI-DLC versions
  are untested; the plugin validator/compose rules it relies on are
  pinned by the in-package tests (`tests/plugin.test.ts`).
- **StrictDoc**: pinned at **0.32.2** (see §2). The pin is
  re-evaluated monthly against upstream releases; 0.32.3 was
  evaluated and skipped (HTML-export speedups only, no surface
  impact).
- **Runtime**: Python 3 (standard library only, plus StrictDoc)
  and Bun for the `.ts` tool entrypoints.

Install from GitHub by cloning this repository — the repository
root **is** the plugin root (the manifest name must equal the
plugin root directory name):

```bash
git clone https://github.com/ihsinoky/strictdoc-integration-extension.git
cd strictdoc-integration-extension
python3 -m pip install strictdoc==0.32.2
```

Then register the cloned directory as a plugin in your AI-DLC
project by your harness's usual plugin mechanism, and select the
`strictdoc-integration-extension-traceability` scope for an intent.

### Quickstart (verify the package itself)

```bash
# Deterministic Python machinery (stdlib only)
python3 -m unittest discover -s tests

# Package content tests
bun test tests/plugin.test.ts
```

Both suites run offline against the shipped fixtures and need no
AI-DLC checkout. With a copied AI-DLC tools bundle you can also
run the official validator (see §4).

## 4. How to use it

Author / build / compose-test from this directory (the plugin root)
with a copied AIDLC tools bundle:

```bash
bun <tools-dir>/aidlc-plugin-validate.ts .
bun <tools-dir>/aidlc-plugin-build.ts . claude
bun <tools-dir>/aidlc-plugin-test.ts . --install <claude-project> --harness claude
```

In a project, select the plugin and run an intent under the
`strictdoc-integration-extension-traceability` scope; the two plugin stages then run after
units generation in Inception. Plugin commands (also invoked by the
stage prose): `strictdoc-validate-proposals`,
`strictdoc-record-approval`, `strictdoc-apply-proposals`,
`strictdoc-generate`, `strictdoc-verify`, `strictdoc-expectation`
(§8) (plus the WP3
`strictdoc-return-import` and `strictdoc-reqif-postprocess`, and the
WP4 `strictdoc-doors-export` — the DOORS 9 outbound leg,
SDoc → JSON → CSV).
Application of refinement proposals is bound to the approval record
the record-approval command writes at the refinement gate
(proposal-hash + intent + scope, single-use).

## 5. Layout

```text
strictdoc-integration-extension/   (repository root = plugin root)
  .aidlc-plugin/plugin.json            # the manifest (name: strictdoc-integration-extension)
  stages/inception/                    # strictdoc-integration-extension-refinement, strictdoc-integration-extension-sdoc-generation
  contributions/inception/             # element-inventory + scope wiring for 4 core stages
  agents/strictdoc-integration-extension-refinement-agent.md # the proposing specialist
  knowledge/strictdoc-integration-extension-refinement-agent/ # granularity criteria (rules only) + methodology
  scopes/strictdoc-integration-extension-traceability.md     # the opt-in scope
  sensors/                             # 3 advisory sensor manifests
  tools/                               # .ts entrypoints + deterministic Python machinery + grammar
  tests/                               # content tests, split-integrity tests, fixtures
  LICENSE / CHANGELOG.md               # Apache-2.0; release history
```

## 6. Extension specification (boundary with stock tooling)

This plugin is an extension, not a fork: **AI-DLC core and
StrictDoc 0.32.2 are used unmodified.** Stock StrictDoc provides
the SDoc format and parser, the grammar mechanism, validation,
the MID mechanism and every exporter; the plugin provides the
stages, the deterministic SDoc generator, the approval-gated
refinement, the state/correspondence machinery and the ReqIF/DOORS
exchange tools. Two boundary facts worth knowing:

- **Generated SDoc trees are self-contained.** Each generated
  document references the plugin's grammar
  (`aidlc_grammar.sgra`), which the generator copies into the tree
  root, so a generated tree is fully usable with stock StrictDoc
  alone — the plugin is needed to *produce* it, not to read,
  validate or export it.
- **MID values are extension-minted**, by deterministic derivation
  (`"M"` + an md5 over scope and key), not by stock assignment, so
  that regeneration reproduces identical identifiers. The full
  deviation list (MID generation, grammar content, ReqIF
  post-processing, DOORS exchange shapes, and the formats this
  plugin owns) is summarized in this section; the tool docstrings
  in `tools/` carry the per-format details.

> **UNVERIFIED:** no live ALM or DOORS system has ever been
> exercised against this plugin. The DOORS 9 exchange shapes and
> the ReqIF return leg are verified against synthetic fixtures and
> vendor documentation only. Treat ALM-side behaviour as
> unproven until exercised against a real system.

## 7. Naming note

The plugin is named `strictdoc-integration-extension`, and the
repository root is the plugin root. (It was originally named
`strictdoc`; renamed on 2026-11-22 because the bare name read as
the upstream StrictDoc project itself.) The AI-DLC validator
requires the manifest name to equal the plugin root directory
name and reserves the `aidlc-` namespace, so the cloned
directory must keep the name `strictdoc-integration-extension`.

The framework-derived names carry the full plugin-name prefix:
the three stage slugs and the doctor script
(`strictdoc-integration-extension-refinement`, `…-sdoc-generation`,
`…-construction-generation`,
`strictdoc-integration-extension-doctor.ts`). An early version
kept pre-rename short slugs, which the validator accepts but the
compose hook drops — the plugin composed nothing in a real
install. The in-package tests pin the naming rules so this cannot
regress silently.

## 8. Verification expectation (the baseline)

`strictdoc-verify` compares the generated tree against an
**expectation file** (`strictdoc-expectation.json`): the
independent half of the verification leg. The division of
ownership is the design:

- **The extension derives and documents.** The
  `strictdoc-expectation` command derives the file
  deterministically from the run's INPUTS ONLY — the element data
  (post-apply working set), the approved proposals, the per-stage
  traceability segments, and the stage-units declaration where
  Construction data is present. It never reads generated SDoc,
  ReqIF exports or the state file: a baseline derived from the
  generator's own output would verify nothing.
- **The intent owns and freezes.** On an intent's first
  generation, the derived file is presented at the gate and
  baselined into the intent. Afterwards it is frozen: steady-state
  runs verify against it as-is, and changing it is a deliberate
  amendment. Until a baselined file exists, the generation stage
  reports the independent-verification leg as **DEFER — no
  baselined expectation**, by name, with the reason — a designed
  state, never a silent pass (the stage texts carry the
  procedure; origin: trial finding T-F7).
- **First Construction run.** The intent's expectation is
  baselined at Inception without a `construction` section. On
  the Construction stage's first run, `strictdoc-verify` runs
  its SDoc/ReqIF inventory checks **scoped to the baselined
  (Inception) documents** — tampering with a baselined document
  is still caught on that run — and records the full-tree
  inventory leg and the per-Unit leg as named **DEFER** entries
  in the generation check until the amended expectation
  (the baselined documents' per-document inventories unchanged
  + the construction section) is presented, approved and
  frozen; the per-Unit
  verifier likewise prints a named DEFER (exit 0) instead of
  failing on the missing section. After the amendment is
  frozen, both verifiers run in full, as in steady state
  (fix package 22).

Schema — every field the shipped verifiers read:

| Field | Meaning |
|---|---|
| `nodes_by_type` | Node counts by type (REQUIREMENT / DESIGN_ELEMENT / VERIFICATION / TEXT) over the expanded set (elements + refinement parts + id-less TEXT notes) |
| `relations_total` | Parent relations the expanded set carries (incl. each refinement child's Refines relation and distributed parents, excl. coarse relations a distribution moved off a parent) |
| `traceable_nodes` | Nodes carrying a UID (all but TEXT) |
| `complete_chains_requirement_design_verification` | `[requirement, design, verification]` triples completing through the Parent relations |
| `gaps` | `[{id, segment, meaning}]` — segment coverage entries with status GAP |
| `dangling_references` | Element IDs the segments reference that do not exist (informational) |
| `refined_parent` / `refined_children` | Legacy single-refinement fields (first established split the proposals do not restate) |
| `refinements` | `[{parent, children}]` for every split decision in the approved proposals |
| `construction` | Per-Unit section (documents / mid_total / mid_split / cross_unit_relations / cross_unit_pairs / absent_stage_units / unit_chains / unit_chain_entries / spec_objects / spec_relations), present when the element data carries Construction data |

Worked example — derived from the package's clean fixture
(`tests/fixtures/clean/`: one requirement → design → verification
chain, no splits, no gaps):

```json
{
  "complete_chains_requirement_design_verification": [["FR-001", "DE-001", "VT-001"]],
  "dangling_references": [],
  "gaps": [],
  "nodes_by_type": {"DESIGN_ELEMENT": 1, "REQUIREMENT": 1, "TEXT": 0, "VERIFICATION": 1},
  "refined_children": [],
  "refined_parent": "FR-001",
  "refinements": [],
  "relations_total": 2,
  "traceable_nodes": 3
}
```

(The derived file additionally carries a provenance `comment`
field, which the verifiers ignore.)

## 9. Support

Issues are welcome on a **best-effort basis — no response-time or
fix guarantee**. Pull requests are welcome; merging is not
guaranteed. The StrictDoc version pin is re-evaluated monthly
against upstream releases. Known unverified boundary: no live
ALM/DOORS system has been exercised (§6).

## 10. License

Apache License 2.0 — see [LICENSE](LICENSE). StrictDoc itself is
Apache-2.0; AI-DLC core is used unmodified.
