# StrictDoc Refinement Methodology

When leading the strictdoc-integration-extension-refinement stage, work the element set in
document order and keep a running tally by decision action; the tally
in the stage report must come from the deterministic validation's
check file, not from your own count. Spend your judgement where the
criteria under-determine the answer — bound qualifiers (GC-N2),
enumerations that might be alternatives (GC-N5), stakeholder-level
elements with downstream decomposition (GC-N7), and design elements
mixing durability with organisation (criteria §9) — and flag those
for the gate with the specific question the human must settle.
Everything else should be a fast, rule-cited decision. Never edit
element data, the state file, or generated SDoc to make a proposal
fit; if the machinery refuses something, the refusal is the finding
to report.
