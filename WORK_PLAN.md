# Work Plan

The [roadmap](docs/ROADMAP.md) records project priorities. Epic #10 tracks T1
progress against the [graded signoff report](signoff/report.json).

<!-- guide:plan-body:start -->
_Generated: 2026-12-06T15:45:52Z (snapshot; compare against live labels)_
## Operator Attention: Merge-Risk-Hold Pileup

Judge-approved PRs under a hold (`loom:blocked` or `loom:operator`) — a human merge decision, or the prerequisite shown, is missing.

- **#796**: feat(spi): add time-to-breakdown capture (register-map amendment A2) *(held: champion ratification hold)*

## Very Important

`loom:very-important` (one counts per workspace); every stage takes these first.

- **#780**: Time-to-breakdown capture: latch a cycle count at breakdown detect during the program pulse
- **#783**: Breakdown-detect front end for the program leg: the die has no signal to time a breakdown

## Important

`loom:important`; taken before unlabelled work.

- **#203**: Antifuse breakdown test chip for the confirmed shared wafer.space Run 3 full slot (GDS 2026-12-16)
- **#448**: T1 item 3 (analog): regenerate the generated GDS at dbu 0.001 and re-run the native DRC reports once klayout-tools#5721 lands *(held)*
- **#745**: test flake: CI 'design netlist checks' cancelled by stalled KLayout apt fetch in install step
- **#754**: MDN.10d on the rotated Region II access transistors: back the orientation control and settle the orientation question *(held)*
- **#797**: Check a dw2ps diode on the shared-die VPP pad does not disturb programming (before 12-16)

## Ready

Human-approved issues (`loom:issue`) ready for implementation — excluding held (`loom:blocked`/`loom:operator`/`loom:frozen`), `loom:building`, and issues with an open linked PR (native admission `OPEN_PR`; listed under Issues with Open PRs).

- **#783**: Breakdown-detect front end for the program leg: the die has no signal to time a breakdown
- **#809**: Reuse the selected row and column counts when emitting XARRAY in the Run 3 CDL

## Issues with Open PRs (Not Dispatchable)

`loom:issue` issues an open linked PR already holds — native admission would refuse them (`OPEN_PR`); listed with the PR and its stage, not counted above.

_None._

## In Progress

Issues currently being built (`loom:building`).

- **#177**: T1 item 11 (Power delivery, digital partition): digital klt erc supply spec, PDN response and LVS power match
- **#780**: Time-to-breakdown capture: latch a cycle count at breakdown detect during the program pulse
- **#797**: Check a dw2ps diode on the shared-die VPP pad does not disturb programming (before 12-16)

## PRs Awaiting Review

PRs waiting on Judge (`loom:review-requested`).

- **#744**: feat(signoff): cite digital ERC, P&R and LVS as 11.digital *(held)*

## Approved (Awaiting Merge)

PRs that passed review (`loom:pr`); unmarked PRs are queued for Champion auto-merge, PRs marked `*(held …)*` are not (the hold decides).

- **#796**: feat(spi): add time-to-breakdown capture (register-map amendment A2) — closes #780 *(held: champion ratification hold)*
- **#805**: feat(sim): pair the shared-die VPP program path with and without a dw2ps pad diode — closes #797

## Proposed

Issues carrying `loom:curated`.

- **#12**: Champion: Merge-Risk Hold Digest *(curated)* *(held)*
- **#177**: T1 item 11 (Power delivery, digital partition): digital klt erc supply spec, PDN response and LVS power match *(curated)*
- **#338**: wafer.space: precheck treatment and foundry conversation on the unmodified nfet_10v0_asym PCell's CO.4/DF.6_MV/PL.4_MV findings (#299) *(curated)* *(held)*
- **#638**: Specify the loaded VPP envelope and fallback for the nine-bit demo *(curated)* *(held)*
- **#754**: MDN.10d on the rotated Region II access transistors: back the orientation control and settle the orientation question *(curated)* *(held)*
- **#780**: Time-to-breakdown capture: latch a cycle count at breakdown detect during the program pulse *(curated)*
- **#783**: Breakdown-detect front end for the program leg: the die has no signal to time a breakdown *(curated)*
- **#797**: Check a dw2ps diode on the shared-die VPP pad does not disturb programming (before 12-16) *(curated)*
- **#807**: signoff item-10 attestation asserts pass over stale content hashes, and nothing re-checks them *(curated)* *(held)*

## Proposed (Architect / Hermit)

- **#560**: Draw each Run 3 top-edge power pad in a single strip *(hermit)* *(held)*

## Epics

- **#10**: Track the gap to T1 sim-validated / bronze (klayout-tools design-evidence tiers) *(held)*
- **#203**: Antifuse breakdown test chip for the confirmed shared wafer.space Run 3 full slot (GDS 2026-12-16)

## Backlog Balance

| Bucket | Count |
|------|-------|
| Operator merge-risk holds | 1 |
| Very important | 2 |
| Important | 5 |
| Ready (`loom:issue`, net of holds/building/open-linked-PRs) | 2 |
| In Progress (`loom:building`) | 3 |
| Held, no other bucket | 8 |
| PRs awaiting review | 1 |
| Approved PRs awaiting merge | 2 |
| Curated | 9 |
| Architect / Hermit proposals | 1 |
| Active epics | 2 |
<!-- guide:plan-body:end -->
