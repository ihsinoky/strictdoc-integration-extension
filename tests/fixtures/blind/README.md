# Blind re-run fixture (pre-refinement snapshot)

Purpose: the outstanding reproducibility test for the *semantic*
half of refinement (proposal §5(e) B+C). Two cross-model reviews of
WP1 verified the mechanical half completely, but both reviewers
found the WP1 answers leaked — by the post-apply fixture, by
outcome labels in element titles ("(compound)", "(atomic control)"),
and by the worked examples that used to sit in criteria §8. This
snapshot removes all three leaks:

- `elements.json` — the WP1 fixture in its **pre-refinement**
  state: `FR-005`, `FR-006` and `DE-007` carry no `parts`, and all
  outcome labels are stripped from titles. `FR-003` keeps its
  stage-1 parts because that split is established history, not a
  decision to re-take.
- `state-stage1.json` — the stage-1 state file (36 MIDs, the
  `FR-003` split only), extracted from commit `b6df885`.

## Blind re-run protocol

1. Give the agent ONLY: this `elements.json`, the shipped criteria
   (the plugin's `knowledge/strictdoc-refinement-agent/
   granularity-criteria.md` — rules only, no worked examples), the
   shipped agent brief, the grammar, and `state-stage1.json` as the
   state file. Not this README's parent directories, not
   `docs/design/granularity-examples.md`, not any proposals file.
2. The agent writes one proposals file (one decision per element).
   Seal it (commit or hash it) before anyone opens the WP1 producer
   proposals or either review.
3. A reviewer then diffs the sealed proposals against
   `spike/fixture/refinement/proposals-run1.json` and the two
   reviews (`docs/reviews/refinement-review-*.md`), element by
   element, and reports agreement/divergence with the criteria rule
   that supports each side.

Note: even this snapshot reuses the WP1 element *statements*, so a
model that has read the public WP1 record can still recognise the
cases. A fully fresh test needs new compound/atomic elements; this
snapshot removes the mechanical leaks (labels, applied parts,
shipped examples) and is the committed baseline until such a fresh
fixture is authored.
