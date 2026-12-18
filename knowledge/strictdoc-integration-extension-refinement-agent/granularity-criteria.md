# Granularity criteria for refinement (aidlc-strictdoc)

Shipped copy of `docs/design/granularity-criteria.md` in the
aidlc-strictdoc repository -- the yardstick the refinement agent
applies and the deterministic tools verify against. It is
element-type agnostic: it applies to requirements, design elements
and verification items alike.

This copy carries **rules only**. The worked examples live in the
repository (`docs/design/granularity-examples.md`) and are
deliberately not shipped: they state decided answers for specific
cases and would prime any run that must decide cold.

Amended 2026-11-21: GC-N8 added (§3), following the blind re-run
comparison (`docs/reviews/blind-rerun-comparison.md` in the
repository). The design document carries the full amendment record.

Amended 2026-11-22: GC-L3/GC-L4/GC-L5 (§5) — the link model is
inverted from parent-level to finest-level (relations distribute
over the children; parent-level retention is the flagged
exception; projection rule GC-L5 added), following the PO decision
recorded in the repository (`docs/design/link-distribution.md`).
The design document carries the full amendment record.

## 1. The core rule

**GC-0 (one node = one verifiable intent).** An element is at StrictDoc
granularity when its statement carries exactly one intent that can be
verified on its own: a single acceptance test (or a single design
review question, for design elements) that can pass or fail without
dragging any other part of the statement with it.

Operational test, applied in this order:

1. Underline every obligation or decision in the statement
   (every "shall …", every design choice that was made one way and
   could have been made another).
2. For each underlined part ask: *can this pass/fail (or be
   reversed) independently of the others?*
3. If two or more parts answer yes, the element is compound and is a
   split candidate under §2. If exactly one part answers yes, the
   element is atomic; §3 decides whether the remaining text is part of
   that one intent.

The parent element is **retained** as a node after a split (it is the
statement of record the children refine); refinement never deletes or
rewrites the parent.

## 2. Split rules (an element MUST be split when one applies)

- **GC-S1 — multiple obligations.** The statement coordinates two or
  more obligations ("shall A, shall B, and shall C") whose acceptance
  can be decided independently. Split into one child per obligation.
- **GC-S2 — embedded enumeration of conjunctive items.** The statement
  embeds a list (numbered, lettered, or comma/semicolon separated)
  whose items are *all* required and each independently verifiable.
  Split into one child per item, in list order. (For enumerations of
  alternatives see GC-N5 — do not split.)
- **GC-S3 — mixed independent decisions (design elements).** A design
  element records two or more decisions that could be reversed
  independently (e.g. a buffering decision and an encoding decision in
  one statement). Split into one child per decision, each child
  stating the decision and its immediate consequence.
- **GC-S4 — independent triggers.** One statement binds distinct
  behaviours to distinct triggers/conditions, where each
  trigger→behaviour pair is testable without the other. Split per
  pair. (A single trigger for a single behaviour is GC-N1, not S4.)

## 3. No-split rules (an element MUST NOT be split when one applies)

- **GC-N0 — atomic, no condition.** The statement carries exactly
  one intent and no condition, qualifier or second clause that could
  bind another intent: the GC-0 operational test ends at step 3 with
  a single independently verifiable part. Cite GC-N0 for plain
  atomic elements. (GC-N1 below is only for a single intent that
  carries a condition; citing it for unconditioned atomic statements
  was a recurring miscitation in the WP1 runs.)
- **GC-N1 — single intent with a condition.** One obligation plus the
  condition under which it applies ("when the interval elapses, the
  logger shall record one sample"). The condition is part of the
  intent's acceptance test, not a second intent.
- **GC-N2 — bound qualifiers.** A qualifier or negative constraint
  that has meaning only as the acceptance condition of another
  obligation in the same statement ("reject … *without changing
  state*", "… *with no persistence across power cycles*") stays
  inside that obligation's child. It becomes a separate node only if
  it can be violated while its host obligation is fully satisfied
  *and* a separate acceptance test would be written for it in
  practice; when in doubt, keep it bound (see §6).
- **GC-N3 — acceptance-criteria form.** A Given/When/Then element is
  one verifiable intent by construction; its clauses are not
  obligations.
- **GC-N4 — rationale and context.** Explanations, motivations and
  examples inside a statement are not obligations and never become
  children. (If rationale needs its own node, that is an artifact-level
  TEXT concern, not refinement.)
- **GC-N5 — enumeration of alternatives.** A list of mutually
  exclusive options under a single choice ("the configured policy:
  (a) …, (b) …, or (c) …") is NOT split into sibling obligations:
  siblings would falsely assert that all options hold at once.
  Keep the parent as one node and emit a `flag` decision recording
  that the choice structure is not representable by Refines splits
  in the current grammar, for a human to resolve (e.g. model the
  choice as an attribute, or rewrite the source statement).
- **GC-N6 — restatement.** A clause that merely restates another
  clause of the same statement in different words is not a second
  intent.
- **GC-N7 — stakeholder-level element already decomposed
  downstream.** An element written at stakeholder level (a user
  story is the typical case) often names several intents in one
  sentence because that is the level it is written at. When those
  intents are already carried by downstream elements that refine
  this one (acceptance criteria, functional requirements), the
  decomposition already exists as nodes: do NOT split the
  stakeholder element, which would duplicate it under new
  identifiers. Split only an intent that no downstream element
  carries, and when it is ambiguous whether downstream elements
  cover an intent, decide `no_split` and `flag` it for the approval
  gate, naming the intent in question.
- **GC-N8 — container / definitional elements.** Some elements
  define a container rather than record an intent: the statement
  fixes the container's scope, membership or responsibility
  assignment (a unit element naming the concerns it is responsible
  for is the typical case), and the decomposition is carried by the
  elements the container contains. Such a statement records no
  obligation and no reversible decision, so the GC-0 operational
  test underlines nothing in it: there is no intent that could pass
  or fail on its own. Do NOT split such an element by enumerating
  the things it contains or is responsible for — GC-S2 does not
  apply, because the enumerated items are coverage, not conjunctive
  obligations, and children manufactured from them would assert
  ownership intents the source does not contain. Boundary: if the
  statement ALSO records an obligation or a decision beyond the
  scope/membership/responsibility assignment, that obligation or
  decision is judged on its own under §2/§3 and may still be split;
  this rule covers only the definitional part.

## 4. Identifier derivation

- **GC-I1.** Children of parent `X` are numbered `X.1`, `X.2`, … in
  the order their intents appear in the parent statement.
- **GC-I2.** A child UID, once established (recorded in the state
  file), is never renumbered, reused for a different intent, or
  removed by refinement. Removing a part is a design change to the
  source artifact, not a refinement action.
- **GC-I3.** If a later run finds a genuinely new intent in an
  already-split parent, the new child takes the next free index
  (`X.4` after `X.1`–`X.3`); existing children are untouched.
- **GC-I4.** The agent proposes child UIDs by this derivation only.
  MIDs are never proposed by the agent: they are assigned by the
  deterministic generator and recorded in the state file
  (proposal §10 decision 6/13 role split).

## 5. Link rules

- **GC-L1.** Every child carries exactly one relation to its parent:
  type `Parent`, role `Refines`. No more, no less.
- **GC-L2.** Children never link to each other; ordering and grouping
  are carried by the numbering and the shared parent.
- **GC-L3 — relations distribute over the children.** When an
  element that carries relations is split, every relation touching
  it — the relations it holds (its `parents` entries) and the
  relations other elements hold that point at it — is distributed
  over the children as part of the same split proposal: one
  distribution entry per relation, naming the finest-level endpoint
  pairs that realise it. An entry names a subset of the children
  (the ones the relation's meaning actually binds), an explicit
  pairing when the relation's other endpoint is also split, or all
  children when the relation genuinely covers the whole element. A
  split proposal for a relation-carrying element that lacks a
  distribution entry for one of its relations is incomplete and
  invalid. Keeping a relation at the parent level is the exception:
  it takes an explicit proposal entry with a stated reason, and
  verification flags every such retention. Refinement never
  silently moves links — and never silently leaves them coarse
  either: a distribution is proposed, approved and recorded like
  the split itself.
- **GC-L4 — distribution refines links; it does not create them.**
  Distributing a recorded link over children (GC-L3) refines that
  existing link at finer granularity; it creates no link that no
  recorded relation backs. Children that end up with no
  design/verification descendants surface as GAPs in aggregation;
  closing them — recording genuinely new links — is the job of the
  design/verification stages, not of refinement.
- **GC-L5 — projection.** The finest-level links must project
  exactly onto the parent-level links recorded in the traceability
  segments. Rollup: parent A links parent B iff some finest-level
  node of A links some finest-level node of B (an unsplit element
  is its own finest level; a relation retained at the parent under
  GC-L3 counts as its own realisation). A recorded parent-level
  link realised by no finest-level pair is an UNREALIZED finding;
  a finest-level link whose rollup is no recorded parent-level
  link is an ORPHAN-LINK finding. Both are named in verification
  output, never silent. Aggregation and impact-style traversal run
  on the finest-level graph; parent-level views are rollups
  computed from it and are labelled derived.

## 6. Statement rewriting rules

- **GC-W1 — self-contained children.** Each child statement names its
  subject and its obligation/decision explicitly; a child must be
  verifiable without reading the parent.
- **GC-W2 — no information loss.** The union of the child statements,
  read with the parent, must cover the parent statement completely:
  every obligation, condition, qualifier and threshold in the parent
  appears in exactly one child (or stays parent-level context).
- **GC-W3 — qualifiers travel with their obligation** (consequence of
  GC-N2): when an obligation becomes a child, its bound qualifiers
  and thresholds move into that child's statement verbatim in
  substance.

## 7. Decision procedure and conservative default

For every element not already refined, the agent records exactly one
decision: `split` (with the rule IDs that fired), `no_split` (with the
rule IDs that fired), or `flag` (criteria do not decide; human review
needed). For every element already refined per the state file, the
decision is `already_refined` and no new parts are proposed.

**When the criteria do not clearly decide, the default is
`no_split` + `flag`, never a guessed split.** A missed split leaves a
coarse node that a later, better-informed run can still refine; a
wrong split mints identifiers that GC-I2 then forbids removing.

## 8. Worked examples

Kept separately in `granularity-examples.md` (repository documents,
not shipped with the plugin). Worked examples state the answers to
specific cases; shipping them with the criteria would prime every
future run on those cases and destroy the blindness of any
reproducibility re-run.

## 9. Known limits of these criteria

- GC-N2's "in practice" test is a judgement call; two competent
  agents can disagree on whether a qualifier earns its own test.
  The conservative default (§7) bounds the damage, but the boundary
  is not mechanical.
- The GC-S3/GC-N2 boundary for design elements is a known
  borderline: a statement whose modifiers mix a durability property
  with an organisation property (a store that is both non-volatile
  and organised as a ring buffer) can be read as one decision with
  bound qualifiers (GC-N2) or as two independently reversible
  decisions (GC-S3). The WP1 cross-model runs diverged on exactly
  this shape. Until operational experience settles it, the agent
  must `flag` such cases for adjudication at the approval gate
  rather than deciding them silently in either direction.
- GC-N5 flags a real modelling gap (choice structures) instead of
  solving it; the grammar has no alternatives construct.
- The criteria judge statements one at a time. Cross-element
  duplication (the same intent stated in two elements) is out of
  scope: that is a source-artifact defect, not a granularity defect.
