# strictdoc-integration-extension plugin tests

From the plugin root (the repository root):

```bash
# Split-integrity + migration tests (packaged Python tools, stdlib only).
# Suites that exercise stock StrictDoc skip unless STRICTDOC_BIN points
# at the pinned install:
python3 -m pip install strictdoc==0.32.2
STRICTDOC_BIN="$(command -v strictdoc)" python3 -m unittest discover -s tests -v

# Package content tests (manifest/naming conventions, shipped-knowledge
# hygiene, fixture hygiene)
bun test tests/plugin.test.ts

# The same, plus the official AIDLC plugin validator
AIDLC_TOOLS_DIR=<copied aidlc tools dir> bun test tests/plugin.test.ts

# Official validation / build / compose-test
bun <tools-dir>/aidlc-plugin-validate.ts .
bun <tools-dir>/aidlc-plugin-build.ts . claude
bun <tools-dir>/aidlc-plugin-test.ts . --install <scratch-project> --harness claude
```

## Fixtures

- `fixtures/wp1/` — the WP1 verification fixture as evidence data:
  pre-refinement element data (the FR-005/FR-006/DE-007 splits not yet
  applied), the run-1 proposals, the expectation, and the three
  traceability segments. Titles here intentionally keep their WP1
  labels; this fixture replays a recorded run, it is not a blind
  input.
- `fixtures/blind/` — the blind re-run input: the same elements with
  the WP1 splits unapplied **and** every outcome label stripped from
  titles, plus the stage-1 state file. Protocol in its `README.md`.
- `fixtures/clean/` — a minimal gap-free set (one requirement → design
  → verification chain) proving the generation sensor can pass.
- `fixtures/construction/` — the WP5 two-Unit Construction fixture: a
  small Inception slice (FR1/FR2/NFR1, Units U1/U2) plus per-Unit
  Construction inventories for both Units (business rules and detailed
  NFRs numbered per Unit — `BR1.1` and `NFR1.1` exist in both Units as
  different elements), one cross-unit relation (U2's BR2.1 implements
  U1's BR1.1), per-(stage, unit) traceability segments, and one Unit
  missing a stage (no infrastructure-design inventory for U2 — the
  scope difference the generation check must name). Driven by
  `test_construction_units.py`.
