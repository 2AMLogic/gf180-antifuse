# Work Plan

The [roadmap](docs/ROADMAP.md) records project priorities. Epic #10 tracks T1
progress against the [graded signoff report](signoff/report.json).

<!-- guide:plan-body:start -->
_Generated: 2026-12-07T20:37:19Z (snapshot; compare against live labels)_
## Operator Attention: Merge-Risk-Hold Pileup

Judge-approved PRs under a hold (`loom:blocked` or `loom:operator`) — a human merge decision, or the prerequisite shown, is missing.

- **#796**: feat(spi): add time-to-breakdown capture (register-map amendment A2) *(held: champion ratification hold)*

## Very Important

`loom:very-important` (one counts per workspace); every stage takes these first.

- **#780**: Time-to-breakdown capture: latch a cycle count at breakdown detect during the program pulse
- **#783**: Breakdown-detect front end for the program leg: the die has no signal to time a breakdown
- **#815**: Breakdown detect 3/7: schematic and netlist, with threshold, latency and assertion time across PVT
- **#816**: Breakdown detect 4/7: false detects on an intact cell, detection efficiency and blind interval at schematic level *(held)*
- **#817**: Breakdown detect 5/7: layout of the front end with DRC and LVS *(held)*
- **#818**: Breakdown detect 6/7: connect the front end to the program leg and the standalone top, export the detect and its bench level *(held)*
- **#819**: Breakdown detect 7/7: post-layout simulation and final figures in the decision records *(held)*
- **#820**: Re-synthesize and re-route the digital macros with the breakdown-detect input (amendment A2) *(held)*

## Important

`loom:important`; taken before unlabelled work.

- **#203**: Antifuse breakdown test chip for the confirmed shared wafer.space Run 3 full slot (GDS 2026-12-16)
- **#448**: T1 item 3 (analog): regenerate the generated GDS at dbu 0.001 and re-run the native DRC reports once klayout-tools#5721 lands *(held)*
- **#754**: MDN.10d on the rotated Region II access transistors: back the orientation control and settle the orientation question *(held)*

## Ready

Human-approved issues (`loom:issue`) ready for implementation — excluding held (`loom:blocked`/`loom:operator`/`loom:frozen`), `loom:building`, and issues with an open linked PR (native admission `OPEN_PR`; listed under Issues with Open PRs).

- **#815**: Breakdown detect 3/7: schematic and netlist, with threshold, latency and assertion time across PVT

## Issues with Open PRs (Not Dispatchable)

`loom:issue` issues an open linked PR already holds — native admission would refuse them (`OPEN_PR`); listed with the PR and its stage, not counted above.

_None._

## In Progress

Issues currently being built (`loom:building`).

- **#780**: Time-to-breakdown capture: latch a cycle count at breakdown detect during the program pulse

## PRs Awaiting Review

PRs waiting on Judge (`loom:review-requested`).

_None._

## Approved (Awaiting Merge)

PRs that passed review (`loom:pr`); unmarked PRs are queued for Champion auto-merge, PRs marked `*(held …)*` are not (the hold decides).

- **#796**: feat(spi): add time-to-breakdown capture (register-map amendment A2) — closes #780 *(held: champion ratification hold)*

## Proposed

Issues carrying `loom:curated`.

- **#12**: Champion: Merge-Risk Hold Digest *(curated)* *(held)*
- **#338**: wafer.space: precheck treatment and foundry conversation on the unmodified nfet_10v0_asym PCell's CO.4/DF.6_MV/PL.4_MV findings (#299) *(curated)* *(held)*
- **#448**: T1 item 3 (analog): regenerate the generated GDS at dbu 0.001 and re-run the native DRC reports once klayout-tools#5721 lands *(curated)* *(held)*
- **#638**: Specify the loaded VPP envelope and fallback for the nine-bit demo *(curated)* *(held)*
- **#754**: MDN.10d on the rotated Region II access transistors: back the orientation control and settle the orientation question *(curated)* *(held)*
- **#780**: Time-to-breakdown capture: latch a cycle count at breakdown detect during the program pulse *(curated)*
- **#807**: signoff item-10 attestation asserts pass over stale content hashes, and nothing re-checks them *(curated)* *(held)*
- **#815**: Breakdown detect 3/7: schematic and netlist, with threshold, latency and assertion time across PVT *(curated)*
- **#816**: Breakdown detect 4/7: false detects on an intact cell, detection efficiency and blind interval at schematic level *(curated)* *(held)*
- **#817**: Breakdown detect 5/7: layout of the front end with DRC and LVS *(curated)* *(held)*
- **#818**: Breakdown detect 6/7: connect the front end to the program leg and the standalone top, export the detect and its bench level *(curated)* *(held)*
- **#819**: Breakdown detect 7/7: post-layout simulation and final figures in the decision records *(curated)* *(held)*

## Proposed (Architect / Hermit)

- **#560**: Draw each Run 3 top-edge power pad in a single strip *(hermit)* *(held)*

## Epics

- **#10**: Track the gap to T1 sim-validated / bronze (klayout-tools design-evidence tiers) *(held)*
- **#203**: Antifuse breakdown test chip for the confirmed shared wafer.space Run 3 full slot (GDS 2026-12-16)
- **#783**: Breakdown-detect front end for the program leg: the die has no signal to time a breakdown

## Backlog Balance

| Bucket | Count |
|------|-------|
| Operator merge-risk holds | 1 |
| Very important | 8 |
| Important | 3 |
| Ready (`loom:issue`, net of holds/building/open-linked-PRs) | 1 |
| In Progress (`loom:building`) | 1 |
| Held, no other bucket | 7 |
| PRs awaiting review | 0 |
| Approved PRs awaiting merge | 1 |
| Curated | 12 |
| Architect / Hermit proposals | 1 |
| Active epics | 3 |
<!-- guide:plan-body:end -->
