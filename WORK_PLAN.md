# Work Plan

The [roadmap](docs/ROADMAP.md) records project priorities. Epic #10 tracks T1
progress against the [graded signoff report](signoff/report.json).

<!-- guide:plan-body:start -->
_Generated: 2026-12-02T20:52:49Z (snapshot; compare against live labels)_
## Operator Attention: Merge-Risk-Hold Pileup

Judge-approved PRs under a hold (`loom:blocked` or `loom:operator`) — a human merge decision, or the prerequisite shown, is missing.

- **#256**: docs(spec): propose constant-voltage TDDB and sub-programming soak plan *(held: champion ratification hold)*
- **#484**: feat(signoff): cite digital gate-level LVS (match/match) as 4.digital *(held: champion ratification hold)*

## Very Important

`loom:very-important` (one counts per workspace); every stage takes these first.

_None._

## Important

`loom:important`; taken before unlabelled work.

- **#203**: wafer.space Run 3 quarter slot (space not yet secured; GDS 2026-12-16 only if obtained): cut-down antifuse breakdown test chip
- **#595**: Define the minimum demo-size Run 3 variant (about 0.25 mm²)
- **#636**: Run 3 demo: DRC, LVS and wafer.space precheck on the assembled demo top
- **#637**: Run 3 demo: generate the program voltage on-die with the gf180-charge-pump and drop the VPP pad *(held)*
- **#638**: Specify the loaded VPP envelope and fallback for the nine-bit demo
- **#639**: Connect and verify the HV pump and sequencer enable on the nine-bit demo

## Ready

Human-approved issues (`loom:issue`) ready for implementation — excluding held (`loom:blocked`/`loom:operator`/`loom:frozen`), `loom:building`, and issues with an open linked PR (native admission `OPEN_PR`; listed under Issues with Open PRs).

_None._

## Issues with Open PRs (Not Dispatchable)

`loom:issue` issues an open linked PR already holds — native admission would refuse them (`OPEN_PR`); listed with the PR and its stage, not counted above.

_None._

## In Progress

Issues currently being built (`loom:building`).

- **#176**: T1 item 4 (LVS clean, digital partition): klt lvs against the gate-level netlist with power_connectivity
- **#255**: Measurement plan: constant-voltage time-to-breakdown statistics (Weibull slope, voltage acceleration) and a sub-programming soak
- **#595**: Define the minimum demo-size Run 3 variant (about 0.25 mm²)
- **#636**: Run 3 demo: DRC, LVS and wafer.space precheck on the assembled demo top
- **#638**: Specify the loaded VPP envelope and fallback for the nine-bit demo
- **#639**: Connect and verify the HV pump and sequencer enable on the nine-bit demo

## PRs Awaiting Review

PRs waiting on Judge (`loom:review-requested`).

- **#599**: feat: size the nine-bit (3 × 3) SPI demo for a shared Run 3 slot
- **#640**: spec: specify the loaded VPP envelope, pump footprint budget and fallback for the nine-bit demo

## Approved (Awaiting Merge)

PRs that passed review (`loom:pr`); unmarked PRs are queued for Champion auto-merge, PRs marked `*(held …)*` are not (the hold decides).

- **#256**: docs(spec): propose constant-voltage TDDB and sub-programming soak plan — closes #255 *(held: champion ratification hold)*
- **#484**: feat(signoff): cite digital gate-level LVS (match/match) as 4.digital — closes #176 *(held: champion ratification hold)*

## Proposed

Issues carrying `loom:curated`.

- **#12**: Champion: Merge-Risk Hold Digest *(curated)* *(held)*
- **#176**: T1 item 4 (LVS clean, digital partition): klt lvs against the gate-level netlist with power_connectivity *(curated)*
- **#255**: Measurement plan: constant-voltage time-to-breakdown statistics (Weibull slope, voltage acceleration) and a sub-programming soak *(curated)*
- **#338**: wafer.space: precheck treatment and foundry conversation on the unmodified nfet_10v0_asym PCell's CO.4/DF.6_MV/PL.4_MV findings (#299) *(curated)* *(held)*
- **#595**: Define the minimum demo-size Run 3 variant (about 0.25 mm²) *(curated)*
- **#636**: Run 3 demo: DRC, LVS and wafer.space precheck on the assembled demo top *(curated)*
- **#638**: Specify the loaded VPP envelope and fallback for the nine-bit demo *(curated)*
- **#639**: Connect and verify the HV pump and sequencer enable on the nine-bit demo *(curated)*

## Proposed (Architect / Hermit)

- **#560**: Draw each Run 3 top-edge power pad in a single strip *(hermit)* *(held)*
- **#701**: Extract Candidate 3 read-bias study (#75) out of sim/cell-breakdown-model/model.py and render.py into read_bias.py *(hermit)*

## Epics

- **#10**: Track the gap to T1 sim-validated / bronze (klayout-tools design-evidence tiers) *(held)*
- **#203**: wafer.space Run 3 quarter slot (space not yet secured; GDS 2026-12-16 only if obtained): cut-down antifuse breakdown test chip

## Backlog Balance

| Bucket | Count |
|------|-------|
| Operator merge-risk holds | 2 |
| Very important | 0 |
| Important | 6 |
| Ready (`loom:issue`, net of holds/building/open-linked-PRs) | 0 |
| In Progress (`loom:building`) | 6 |
| Held, no other bucket | 7 |
| PRs awaiting review | 2 |
| Approved PRs awaiting merge | 2 |
| Curated | 8 |
| Architect / Hermit proposals | 2 |
| Active epics | 2 |
<!-- guide:plan-body:end -->
