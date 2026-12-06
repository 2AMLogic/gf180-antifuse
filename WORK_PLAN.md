# Work Plan

The [roadmap](docs/ROADMAP.md) records project priorities. Epic #10 tracks T1
progress against the [graded signoff report](signoff/report.json).

<!-- guide:plan-body:start -->
_Generated: 2026-12-06T04:38:41Z (snapshot; compare against live labels)_
## Operator Attention: Merge-Risk-Hold Pileup

Judge-approved PRs under a hold (`loom:blocked` or `loom:operator`) — a human merge decision, or the prerequisite shown, is missing.

- **#757**: spec: except MDN.10d on the rotated Region II access transistors as a deck artefact *(held: champion merge-risk hold)*

## Very Important

`loom:very-important` (one counts per workspace); every stage takes these first.

- **#721**: Route and integrate demo_top for Run 3: the 16 inter-block joins, pad ring and host frame, and fill; then die-level DRC, LVS and the precheck *(held)*
- **#780**: Time-to-breakdown capture: latch a cycle count at breakdown detect during the program pulse
- **#783**: Breakdown-detect front end for the program leg: the die has no signal to time a breakdown

## Important

`loom:important`; taken before unlabelled work.

- **#203**: wafer.space Run 3 quarter slot (space not yet secured; GDS 2026-12-16 only if obtained): cut-down antifuse breakdown test chip
- **#448**: T1 item 3 (analog): regenerate the generated GDS at dbu 0.001 and re-run the native DRC reports once klayout-tools#5721 lands *(held)*
- **#724**: Connect the routed demo to the agreed Run 3 host pads and supplies *(held)*
- **#725**: Fill the wired quarter die and record native DRC, curated DRC and wafer.space precheck *(held)*
- **#745**: test flake: CI 'design netlist checks' cancelled by stalled KLayout apt fetch in install step

## Ready

Human-approved issues (`loom:issue`) ready for implementation — excluding held (`loom:blocked`/`loom:operator`/`loom:frozen`), `loom:building`, and issues with an open linked PR (native admission `OPEN_PR`; listed under Issues with Open PRs).

- **#783**: Breakdown-detect front end for the program leg: the die has no signal to time a breakdown
- **#790**: docs/ROADMAP.md: drop the stale #225 lines (closed as superseded by the #346 grandfather ruling)

## Issues with Open PRs (Not Dispatchable)

`loom:issue` issues an open linked PR already holds — native admission would refuse them (`OPEN_PR`); listed with the PR and its stage, not counted above.

_None._

## In Progress

Issues currently being built (`loom:building`).

- **#177**: T1 item 11 (Power delivery, digital partition): digital klt erc supply spec, PDN response and LVS power match
- **#780**: Time-to-breakdown capture: latch a cycle count at breakdown detect during the program pulse
- **#788**: Share cdl_line between demo_legs and test_path native_lvs runners
- **#789**: Record the Run 3 access-device overstress condition and bench source requirements V1–V4 in spec/run3-bench-plan.md

## PRs Awaiting Review

PRs waiting on Judge (`loom:review-requested`).

- **#744**: feat(signoff): cite digital ERC, P&R and LVS as 11.digital *(held)*
- **#791**: refactor(layout): share cdl_line through native_deck

## Approved (Awaiting Merge)

PRs that passed review (`loom:pr`); unmarked PRs are queued for Champion auto-merge, PRs marked `*(held …)*` are not (the hold decides).

- **#757**: spec: except MDN.10d on the rotated Region II access transistors as a deck artefact *(held: champion merge-risk hold)*

## Proposed

Issues carrying `loom:curated`.

- **#12**: Champion: Merge-Risk Hold Digest *(curated)* *(held)*
- **#177**: T1 item 11 (Power delivery, digital partition): digital klt erc supply spec, PDN response and LVS power match *(curated)*
- **#338**: wafer.space: precheck treatment and foundry conversation on the unmodified nfet_10v0_asym PCell's CO.4/DF.6_MV/PL.4_MV findings (#299) *(curated)* *(held)*
- **#638**: Specify the loaded VPP envelope and fallback for the nine-bit demo *(curated)* *(held)*
- **#780**: Time-to-breakdown capture: latch a cycle count at breakdown detect during the program pulse *(curated)*
- **#783**: Breakdown-detect front end for the program leg: the die has no signal to time a breakdown *(curated)*
- **#789**: Record the Run 3 access-device overstress condition and bench source requirements V1–V4 in spec/run3-bench-plan.md *(curated)*
- **#790**: docs/ROADMAP.md: drop the stale #225 lines (closed as superseded by the #346 grandfather ruling) *(curated)*

## Proposed (Architect / Hermit)

- **#560**: Draw each Run 3 top-edge power pad in a single strip *(hermit)* *(held)*

## Epics

- **#10**: Track the gap to T1 sim-validated / bronze (klayout-tools design-evidence tiers) *(held)*
- **#203**: wafer.space Run 3 quarter slot (space not yet secured; GDS 2026-12-16 only if obtained): cut-down antifuse breakdown test chip

## Backlog Balance

| Bucket | Count |
|------|-------|
| Operator merge-risk holds | 1 |
| Very important | 3 |
| Important | 5 |
| Ready (`loom:issue`, net of holds/building/open-linked-PRs) | 2 |
| In Progress (`loom:building`) | 4 |
| Held, no other bucket | 4 |
| PRs awaiting review | 2 |
| Approved PRs awaiting merge | 1 |
| Curated | 8 |
| Architect / Hermit proposals | 1 |
| Active epics | 2 |
<!-- guide:plan-body:end -->
