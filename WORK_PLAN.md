# Work Plan

The [roadmap](docs/ROADMAP.md) records project priorities. Epic #10 tracks T1
progress against the [graded signoff report](signoff/report.json).

<!-- guide:plan-body:start -->
_Generated: 2026-12-27T08:18:14Z (snapshot; compare against live labels)_
## Operator Attention: Merge-Risk-Hold Pileup

Judge-approved PRs under a hold (`loom:blocked` or `loom:operator`) — a human merge decision, or the prerequisite shown, is missing.

_None._

## Very Important

`loom:very-important` (one counts per workspace); every stage takes these first.

- **#783**: Breakdown-detect front end for the program leg: the die has no signal to time a breakdown
- **#815**: Breakdown detect 3/7: schematic and netlist, with threshold, latency and assertion time across PVT
- **#816**: Breakdown detect 4/7: false detects on an intact cell, detection efficiency and blind interval at schematic level *(held)*
- **#817**: Breakdown detect 5/7: layout of the front end with DRC and LVS *(held)*
- **#818**: Breakdown detect 6/7: connect the front end to the program leg and the standalone top, export the detect and its bench level *(held)*
- **#819**: Breakdown detect 7/7: post-layout simulation and final figures in the decision records *(held)*
- **#820**: Re-synthesize and re-route the digital macros with the breakdown-detect input (amendment A2)

## Important

`loom:important`; taken before unlabelled work.

- **#928**: Compact macro 6/9: word-parallel on-macro sensing, read margin and retention
- **#929**: Compact macro 7/9: cell-array schematic and layout with DRC and LVS

## Ready

Human-approved issues (`loom:issue`) ready for implementation — excluding held (`loom:blocked`/`loom:operator`/`loom:frozen`), `loom:building`, and issues with an open linked PR (native admission `OPEN_PR`; listed under Issues with Open PRs).

- **#928**: Compact macro 6/9: word-parallel on-macro sensing, read margin and retention

## Issues with Open PRs (Not Dispatchable)

`loom:issue` issues an open linked PR already holds — native admission would refuse them (`OPEN_PR`); listed with the PR and its stage, not counted above.

_None._

## In Progress

Issues currently being built (`loom:building`).

- **#815**: Breakdown detect 3/7: schematic and netlist, with threshold, latency and assertion time across PVT
- **#820**: Re-synthesize and re-route the digital macros with the breakdown-detect input (amendment A2)
- **#929**: Compact macro 7/9: cell-array schematic and layout with DRC and LVS

## PRs Awaiting Review

PRs waiting on Judge (`loom:review-requested`).

_None._

## Approved (Awaiting Merge)

PRs that passed review (`loom:pr`); unmarked PRs are queued for Champion auto-merge, PRs marked `*(held …)*` are not (the hold decides).

_None._

## Proposed

Issues carrying `loom:curated`.

- **#12**: Champion: Merge-Risk Hold Digest *(curated)* *(held)*
- **#338**: wafer.space: precheck treatment and foundry conversation on the unmodified nfet_10v0_asym PCell's CO.4/DF.6_MV/PL.4_MV findings (#299) *(curated)* *(held)*
- **#638**: Specify the loaded VPP envelope and fallback for the nine-bit demo *(curated)* *(held)*
- **#815**: Breakdown detect 3/7: schematic and netlist, with threshold, latency and assertion time across PVT *(curated)*
- **#816**: Breakdown detect 4/7: false detects on an intact cell, detection efficiency and blind interval at schematic level *(curated)* *(held)*
- **#817**: Breakdown detect 5/7: layout of the front end with DRC and LVS *(curated)* *(held)*
- **#818**: Breakdown detect 6/7: connect the front end to the program leg and the standalone top, export the detect and its bench level *(curated)* *(held)*
- **#819**: Breakdown detect 7/7: post-layout simulation and final figures in the decision records *(curated)* *(held)*
- **#820**: Re-synthesize and re-route the digital macros with the breakdown-detect input (amendment A2) *(curated)*
- **#858**: Refresh the array cells and 2.analog evidence after the Run 3 freeze *(curated)* *(held)*
- **#926**: Compact macro 4/9: programming yield against pulse width at 8.09, 8.49 and 8.75 V *(curated)*
- **#927**: Compact macro 5/9: disturb of unselected cells over a programming session, and soak condition *(curated)*
- **#928**: Compact macro 6/9: word-parallel on-macro sensing, read margin and retention *(curated)*
- **#929**: Compact macro 7/9: cell-array schematic and layout with DRC and LVS *(curated)*

## Proposed (Architect / Hermit)

- **#560**: Draw each Run 3 top-edge power pad in a single strip *(hermit)* *(held)*
- **#935**: Retire the re-export facade on the simulation runners that only tests import *(hermit)* *(held)*
- **#964**: Share saved-deck report loading across the three deck-runner models *(hermit)* *(held)*

## Epics

- **#10**: Track the gap to T1 sim-validated / bronze (klayout-tools design-evidence tiers) *(held)*
- **#203**: Antifuse breakdown test chip for the confirmed shared wafer.space Run 3 full slot (GDS 2026-12-16)
- **#783**: Breakdown-detect front end for the program leg: the die has no signal to time a breakdown
- **#922**: Compact antifuse macro: 11,264 cells (512 × 22), one cell type, pad-free

## Backlog Balance

| Bucket | Count |
|------|-------|
| Operator merge-risk holds | 0 |
| Very important | 7 |
| Important | 2 |
| Ready (`loom:issue`, net of holds/building/open-linked-PRs) | 1 |
| In Progress (`loom:building`) | 3 |
| Held, no other bucket | 12 |
| PRs awaiting review | 0 |
| Approved PRs awaiting merge | 0 |
| Curated | 14 |
| Architect / Hermit proposals | 3 |
| Active epics | 4 |
<!-- guide:plan-body:end -->
