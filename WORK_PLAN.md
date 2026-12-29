# Work Plan

The [roadmap](docs/ROADMAP.md) records project priorities. Epic #10 tracks T1
progress against the [graded signoff report](signoff/report.json).

<!-- guide:plan-body:start -->
_Generated: 2026-12-29T14:35:00Z (snapshot; compare against live labels)_
## Operator Attention: Merge-Risk-Hold Pileup

Judge-approved PRs under a hold (`loom:blocked` or `loom:operator`) — a human merge decision, or the prerequisite shown, is missing.

- **PR #945** *(held)*

## Very Important

`loom:very-important` (one counts per workspace); every stage takes these first.

- **#783**: Breakdown-detect front end for the program leg: the die has no signal to time a breakdown
- **#817**: Breakdown detect 5/7: layout of the front end with DRC and LVS
- **#818**: Breakdown detect 6/7: connect the front end to the program leg and the standalone top, export the detect and its bench level *(held)*
- **#819**: Breakdown detect 7/7: post-layout simulation and final figures in the decision records *(held)*
- **#820**: Re-synthesize and re-route the digital macros with the breakdown-detect input (amendment A2)

## Important

`loom:important`; taken before unlabelled work.

- **#816**: Breakdown detect 4/7: false detects on an intact cell, detection efficiency and blind interval at schematic level
- **#934**: Compact macro 8c: pad-free macro assembly, fill, DRC and LVS signoff, views and area *(held)*

## Ready

Human-approved issues (`loom:issue`) ready for implementation — excluding held (`loom:blocked`/`loom:operator`/`loom:frozen`), `loom:building`, and issues with an open linked PR (native admission `OPEN_PR`; listed under Issues with Open PRs).

_None._

## Issues with Open PRs (Not Dispatchable)

`loom:issue` issues an open linked PR already holds — native admission would refuse them (`OPEN_PR`); listed with the PR and its stage, not counted above.

_None._

## In Progress

Issues currently being built (`loom:building`).

- **#817**: Breakdown detect 5/7: layout of the front end with DRC and LVS
- **#820**: Re-synthesize and re-route the digital macros with the breakdown-detect input (amendment A2)
- **#996**: Compact macro: compact the south periphery and size supply routing

## PRs Awaiting Review

PRs waiting on Judge (`loom:review-requested`).

- **PR #1002** compact macro periphery
- **PR #1006** breakdown detection decks

## Approved (Awaiting Merge)

PRs that passed review (`loom:pr`); unmarked PRs are queued for Champion auto-merge, PRs marked `*(held …)*` are not (the hold decides), and PRs marked `*(draft: not queued)*` are drafts the Champion queue skips.

- **PR #945** demo placement *(held)*

## Proposed

Issues carrying `loom:curated`.

- **#12**: Champion: Merge-Risk Hold Digest *(held)*
- **#338**: wafer.space: precheck treatment and foundry conversation on the unmodified nfet_10v0_asym PCell's CO.4/DF.6_MV/PL.4_MV findings (#299) *(held)*
- **#638**: Specify the loaded VPP envelope and fallback for the nine-bit demo *(held)*
- **#816**: Breakdown detect 4/7: false detects on an intact cell, detection efficiency and blind interval at schematic level
- **#817**: Breakdown detect 5/7: layout of the front end with DRC and LVS
- **#818**: Breakdown detect 6/7: connect the front end to the program leg and the standalone top, export the detect and its bench level *(held)*
- **#819**: Breakdown detect 7/7: post-layout simulation and final figures in the decision records *(held)*
- **#820**: Re-synthesize and re-route the digital macros with the breakdown-detect input (amendment A2)
- **#858**: Refresh the array cells and 2.analog evidence after the Run 3 freeze *(held)*
- **#934**: Compact macro 8c: pad-free macro assembly, fill, DRC and LVS signoff, views and area *(held)*
- **#935**: Retire the re-export facade on the simulation runners that only tests import *(held)*
- **#996**: Compact macro: compact the south periphery and size supply routing
- **#1003**: Compact macro periphery: supply rails exceed their voltage-drop budgets *(held)*

## Proposed (Architect / Hermit)

- **#560**: Draw each Run 3 top-edge power pad in a single strip *(held)*
- **#998**: Remove seven unused helpers and constants from the compact-macro and breakdown-detect scripts
- **#1005**: Deduplicate stored-object footers and corner warning summaries in compact-macro recorders

## Epics

- **#10**: Track the gap to T1 sim-validated / bronze (klayout-tools design-evidence tiers) *(held)*
- **#203**: Antifuse breakdown test chip for the confirmed shared wafer.space Run 3 full slot (GDS 2026-12-16)
- **#783**: Breakdown-detect front end for the program leg: the die has no signal to time a breakdown
- **#922**: Compact antifuse macro: 11,264 cells (512 × 22), one cell type, pad-free

## Backlog Balance

| Bucket | Count |
|------|-------|
| Operator merge-risk holds | 1 |
| Very important | 5 |
| Important | 2 |
| Ready (`loom:issue`, net of holds/building/open-linked-PRs) | 0 |
| In Progress (`loom:building`) | 3 |
| Held, no other bucket | 9 |
| PRs awaiting review | 2 |
| Approved PRs awaiting merge | 1 |
| Curated | 11 |
| Architect / Hermit proposals | 3 |
| Active epics | 4 |
<!-- guide:plan-body:end -->
