# Work Plan

The [roadmap](docs/ROADMAP.md) records project priorities. Epic #10 tracks T1
progress against the [graded signoff report](signoff/report.json).

<!-- guide:plan-body:start -->
_Generated: 2027-01-01T17:02:20Z (snapshot; compare against live labels)_
## Operator Attention: Merge-Risk-Hold Pileup

Judge-approved PRs under a hold (`loom:blocked` or `loom:operator`) — a human merge decision, or the prerequisite shown, is missing.

_None._

## Very Important

`loom:very-important` (one counts per workspace); every stage takes these first.

- **#783**: Breakdown-detect front end for the program leg: the die has no signal to time a breakdown
- **#818**: Breakdown detect 6/7: connect the front end to the program leg and the standalone top, export the detect and its bench level
- **#819**: Breakdown detect 7/7: post-layout simulation and final figures in the decision records
- **#820**: Re-synthesize and re-route the digital macros with the breakdown-detect input (amendment A2)

## Important

`loom:important`; taken before unlabelled work.

- **#930**: Compact macro 8/9: periphery and pad-free macro assembly, DRC and LVS clean with fill *(held)*
- **#931**: Compact macro 9/9: post-layout confirmation of ratings, yield, disturb and read margin *(held)*
- **#934**: Compact macro 8c: pad-free macro assembly, fill, DRC and LVS signoff, views and area *(held)*
- **#1031**: Cut a tagged release with layout renders and signoff files (Bronze requirement) *(held)*

## Ready

Human-approved issues (`loom:issue`) ready for implementation — excluding held (`loom:blocked`/`loom:operator`/`loom:frozen`), `loom:building`, and issues with an open linked PR (native admission `OPEN_PR`; listed under Issues with Open PRs).

_None._

## Issues with Open PRs (Not Dispatchable)

`loom:issue` issues an open linked PR already holds — native admission would refuse them (`OPEN_PR`); listed with the PR and its stage, not counted above.

_None._

## In Progress

Issues currently being built (`loom:building`).

- **#820**: Re-synthesize and re-route the digital macros with the breakdown-detect input (amendment A2)
- **#996**: Compact macro: compact the south periphery and size supply routing

## PRs Awaiting Review

PRs waiting on Judge (`loom:review-requested`).

_None._

## Approved (Awaiting Merge)

PRs that passed review (`loom:pr`); unmarked PRs are queued for Champion auto-merge, PRs marked `*(held …)*` are not (the hold decides), and PRs marked `*(draft: not queued)*` are drafts the Champion queue skips.

_None._

## Proposed

Issues carrying `loom:curated`.

- **#12**: Champion: Merge-Risk Hold Digest *(curated)* *(held)*
- **#338**: wafer.space: precheck treatment and foundry conversation on the unmodified nfet_10v0_asym PCell's CO.4/DF.6_MV/PL.4_MV findings (#299) *(curated)* *(held)*
- **#638**: Specify the loaded VPP envelope and fallback for the nine-bit demo *(curated)*
- **#818**: Breakdown detect 6/7: connect the front end to the program leg and the standalone top, export the detect and its bench level *(curated)*
- **#819**: Breakdown detect 7/7: post-layout simulation and final figures in the decision records *(curated)*
- **#820**: Re-synthesize and re-route the digital macros with the breakdown-detect input (amendment A2) *(curated)*
- **#858**: Refresh the array cells and 2.analog evidence after the Run 3 freeze *(curated)* *(held)*
- **#934**: Compact macro 8c: pad-free macro assembly, fill, DRC and LVS signoff, views and area *(curated)* *(held)*
- **#996**: Compact macro: compact the south periphery and size supply routing *(curated)*
- **#1003**: Compact macro periphery: supply rails exceed their voltage-drop budgets *(curated)* *(held)*

## Proposed (Architect / Hermit)

- **#560**: Draw each Run 3 top-edge power pad in a single strip *(hermit)* *(held)*
- **#1016**: Share the in-memory GDS writer for the compact macro and periphery *(hermit)*
- **#1018**: Share native LVS cross-reference parsing with the compact array *(hermit)*
- **#1020**: Share the Wilson confidence interval across three simulation models *(hermit)*
- **#1021**: Draw single-finger MOS bodies once for the detector and compact periphery *(hermit)*
- **#1025**: Check and record flat LVS control results in one place *(hermit)*
- **#1026**: Share DEF rail-binding validation across Run 3 references *(hermit)*
- **#1030**: Reuse the compact macro fleet submission helper for the periphery bench *(hermit)*

## Epics

- **#10**: Track the gap to T1 sim-validated / bronze (klayout-tools design-evidence tiers) *(held)*
- **#203**: Antifuse breakdown test chip for the confirmed shared wafer.space Run 3 full slot (GDS 2026-12-16)
- **#783**: Breakdown-detect front end for the program leg: the die has no signal to time a breakdown
- **#922**: Compact antifuse macro: 11,264 cells (512 × 22), one cell type, pad-free

## Backlog Balance

| Bucket | Count |
|------|-------|
| Operator merge-risk holds | 0 |
| Very important | 4 |
| Important | 4 |
| Ready (`loom:issue`, net of holds/building/open-linked-PRs) | 0 |
| In Progress (`loom:building`) | 2 |
| Held, no other bucket | 4 |
| PRs awaiting review | 0 |
| Approved PRs awaiting merge | 0 |
| Curated | 10 |
| Architect / Hermit proposals | 8 |
| Active epics | 4 |
<!-- guide:plan-body:end -->
