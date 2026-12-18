# Blind re-run fixture (fresh elements)

This is the blind re-run input for the outstanding
semantic-reproducibility test of the refinement procedure
(proposal §5(e) B+C). Created 2026-11-21.

- `elements.json` — a fresh fixture in a domain not used by any
  earlier fixture. The statements were authored for this test and
  appear in no earlier proposals file, review, or worked example.
- No state file is included: a run starts from an empty state
  (no established splits, no pre-assigned MIDs).

## Protocol pointer

Runners use ONLY the shipped criteria in
`strictdoc/knowledge/strictdoc-refinement-agent/` and the shipped
agent brief in `docs/design/refinement-agent-brief.md`. The
resulting proposals file is sealed (committed or hashed) before
any comparison against other runs.
