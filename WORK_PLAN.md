# Work Plan

The [roadmap](docs/ROADMAP.md) records project priorities. Epic #10 tracks T1
progress against the [graded signoff report](signoff/report.json).

<!-- guide:plan-body:start -->
_Generated: 2026-12-06T23:50:39Z (snapshot; compare against live labels)_
## Operator Attention: Merge-Risk-Hold Pileup

Judge-approved PRs under a hold (`loom:blocked` or `loom:operator`) — a human merge decision, or the prerequisite shown, is missing.

_None._

## Very Important

`loom:very-important` (one counts per workspace); every stage takes these first.

- **#780**: Time-to-breakdown capture: latch a cycle count at breakdown detect during the program pulse
- **#783**: Breakdown-detect front end for the program leg: the die has no signal to time a breakdown
- **#813**: Breakdown detect 1/7: record the program leg's electrical signature at breakdown over the filament distribution and PVT *(held)*
- **#814**: Breakdown detect 2/7: decision record for the sensed quantity, the circuit and its targets
- **#815**: Breakdown detect 3/7: schematic and netlist, with threshold, latency and assertion time across PVT *(held)*
- **#816**: Breakdown detect 4/7: false detects on an intact cell, detection efficiency and blind interval at schematic level *(held)*
- **#817**: Breakdown detect 5/7: layout of the front end with DRC and LVS *(held)*
- **#818**: Breakdown detect 6/7: connect the front end to the program leg and the standalone top, export the detect and its bench level *(held)*
- **#819**: Breakdown detect 7/7: post-layout simulation and final figures in the decision records *(held)*
- **#820**: Re-synthesize and re-route the digital macros with the breakdown-detect input (amendment A2) *(held)*

## Important

`loom:important`; taken before unlabelled work.

- **#203**: Antifuse breakdown test chip for the confirmed shared wafer.space Run 3 full slot (GDS 2026-12-16)
- **#448**: T1 item 3 (analog): regenerate the generated GDS at dbu 0.001 and re-run the native DRC reports once klayout-tools#5721 lands *(held)*
- **#595**: Define the minimum demo-size Run 3 variant (about 0.25 mm²) *(held)*
- **#634**: Run 3 demo: lay out and route the program and read legs *(held)*
- **#754**: MDN.10d on the rotated Region II access transistors: back the orientation control and settle the orientation question *(held)*

## Ready

Human-approved issues (`loom:issue`) ready for implementation — excluding held (`loom:blocked`/`loom:operator`/`loom:frozen`), `loom:building`, and issues with an open linked PR (native admission `OPEN_PR`; listed under Issues with Open PRs).

_None._

## Issues with Open PRs (Not Dispatchable)

`loom:issue` issues an open linked PR already holds — native admission would refuse them (`OPEN_PR`); listed with the PR and its stage, not counted above.

_None._

## In Progress

Issues currently being built (`loom:building`).

- **#780**: Time-to-breakdown capture: latch a cycle count at breakdown detect during the program pulse
- **#806**: Decide the physical exposure limit for longer Run 3 A2 programming holds
- **#824**: Remove the private klt job-record readers in three sim benches: read through harness.klt.remote_jobs

## PRs Awaiting Review

PRs waiting on Judge (`loom:review-requested`).

- **#796**: feat(spi): add time-to-breakdown capture (register-map amendment A2)
- **#825**: refactor(sim): read job records via harness.klt in three sim benches

## Approved (Awaiting Merge)

PRs that passed review (`loom:pr`); unmarked PRs are queued for Champion auto-merge, PRs marked `*(held …)*` are not (the hold decides).

_None._

## Proposed

Issues carrying `loom:curated`.

- **#12**: Champion: Merge-Risk Hold Digest *(curated)* *(held)*
- **#62**: design: behavioral breakdown-augmented model for the three antifuse cell candidates *(curated)* *(held)*
- **#66**: sim: programming-yield Monte Carlo campaign, yield-vs-condition per grid region (T1 item 6) *(curated)* *(held)*
- **#72**: sim: reproducible per-split characterization report for T1 item 8 *(curated)* *(held)*
- **#74**: sim: breakdown-event transient fails to converge at some PVT corners (cell-breakdown-model trigger bench) *(curated)* *(held)*
- **#77**: spec: supply-domain inventory (net, voltage class, region, owner) for T1 item 11 *(curated)* *(held)*
- **#78**: spec: measurement matrix and extraction protocol for yield, read margin and retention per grid region *(curated)* *(held)*
- **#79**: docs: README spec table and reproduction section for T1 item 10 *(curated)* *(held)*
- **#84**: Auditor Capability Request: klt unavailable for signoff verification *(curated)* *(held)*
- **#177**: T1 item 11 (Power delivery, digital partition): digital klt erc supply spec, PDN response and LVS power match *(curated)* *(held)*
- **#338**: wafer.space: precheck treatment and foundry conversation on the unmodified nfet_10v0_asym PCell's CO.4/DF.6_MV/PL.4_MV findings (#299) *(curated)* *(held)*
- **#595**: Define the minimum demo-size Run 3 variant (about 0.25 mm²) *(curated)* *(held)*
- **#634**: Run 3 demo: lay out and route the program and read legs *(curated)* *(held)*
- **#638**: Specify the loaded VPP envelope and fallback for the nine-bit demo *(curated)* *(held)*
- **#754**: MDN.10d on the rotated Region II access transistors: back the orientation control and settle the orientation question *(curated)* *(held)*
- **#780**: Time-to-breakdown capture: latch a cycle count at breakdown detect during the program pulse *(curated)*
- **#797**: Check a dw2ps diode on the shared-die VPP pad does not disturb programming (before 12-16) *(curated)* *(held)*
- **#806**: Decide the physical exposure limit for longer Run 3 A2 programming holds *(curated)*
- **#807**: signoff item-10 attestation asserts pass over stale content hashes, and nothing re-checks them *(curated)* *(held)*
- **#813**: Breakdown detect 1/7: record the program leg's electrical signature at breakdown over the filament distribution and PVT *(curated)* *(held)*
- **#814**: Breakdown detect 2/7: decision record for the sensed quantity, the circuit and its targets *(curated)*
- **#815**: Breakdown detect 3/7: schematic and netlist, with threshold, latency and assertion time across PVT *(curated)* *(held)*
- **#816**: Breakdown detect 4/7: false detects on an intact cell, detection efficiency and blind interval at schematic level *(curated)* *(held)*
- **#817**: Breakdown detect 5/7: layout of the front end with DRC and LVS *(curated)* *(held)*
- **#818**: Breakdown detect 6/7: connect the front end to the program leg and the standalone top, export the detect and its bench level *(curated)* *(held)*
- **#819**: Breakdown detect 7/7: post-layout simulation and final figures in the decision records *(curated)* *(held)*

## Proposed (Architect / Hermit)

- **#77**: spec: supply-domain inventory (net, voltage class, region, owner) for T1 item 11 *(architect)* *(held)*
- **#78**: spec: measurement matrix and extraction protocol for yield, read margin and retention per grid region *(architect)* *(held)*
- **#79**: docs: README spec table and reproduction section for T1 item 10 *(architect)* *(held)*
- **#560**: Draw each Run 3 top-edge power pad in a single strip *(hermit)* *(held)*

## Epics

- **#10**: Track the gap to T1 sim-validated / bronze (klayout-tools design-evidence tiers) *(held)*
- **#203**: Antifuse breakdown test chip for the confirmed shared wafer.space Run 3 full slot (GDS 2026-12-16)
- **#783**: Breakdown-detect front end for the program leg: the die has no signal to time a breakdown

## Backlog Balance

| Bucket | Count |
|------|-------|
| Operator merge-risk holds | 0 |
| Very important | 10 |
| Important | 5 |
| Ready (`loom:issue`, net of holds/building/open-linked-PRs) | 0 |
| In Progress (`loom:building`) | 3 |
| Held, no other bucket | 8 |
| PRs awaiting review | 2 |
| Approved PRs awaiting merge | 0 |
| Curated | 26 |
| Architect / Hermit proposals | 4 |
| Active epics | 3 |
<!-- guide:plan-body:end -->
