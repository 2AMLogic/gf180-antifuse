# Work Plan

The [roadmap](docs/ROADMAP.md) records project priorities. Epic #10 tracks T1
progress against the [graded signoff report](signoff/report.json).

<!-- guide:plan-body:start -->
_Generated: 2026-12-03T01:11:07Z (snapshot; compare against live labels)_
## Operator Attention: Merge-Risk-Hold Pileup

Judge-approved PRs under a hold (`loom:blocked` or `loom:operator`) — a human merge decision, or the prerequisite shown, is missing.

- **#256**: docs(spec): propose constant-voltage TDDB and sub-programming soak plan *(held: champion ratification hold)*
- **#484**: feat(signoff): cite digital gate-level LVS (match/match) as 4.digital *(held: champion ratification hold)*
- **#599**: feat: size the nine-bit (3 × 3) SPI demo for a shared Run 3 slot *(held: champion ratification hold)*

## Very Important

`loom:very-important` (one counts per workspace); every stage takes these first.

- **#696**: README: show the layout, regenerated as it changes (commit and DRC state stated) *(held)*

## Important

`loom:important`; taken before unlabelled work.

- **#203**: wafer.space Run 3 quarter slot (space not yet secured; GDS 2026-12-16 only if obtained): cut-down antifuse breakdown test chip
- **#595**: Define the minimum demo-size Run 3 variant (about 0.25 mm²)
- **#636**: Run 3 demo: DRC, LVS and wafer.space precheck on the assembled demo top
- **#637**: Run 3 demo: generate the program voltage on-die with the gf180-charge-pump and drop the VPP pad *(held)*
- **#638**: Specify the loaded VPP envelope and fallback for the nine-bit demo
- **#696**: README: show the layout, regenerated as it changes (commit and DRC state stated) *(held)*

## Ready

Human-approved issues (`loom:issue`) ready for implementation — excluding held (`loom:blocked`/`loom:operator`/`loom:frozen`), `loom:building`, and issues with an open linked PR (native admission `OPEN_PR`; listed under Issues with Open PRs).

- **#712**: Split sim/demo-pump-integration/run_experiment.py (800 LOC) into model, benches, and render siblings behind facade_hooks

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
- **#708**: Reuse the post-layout stress probes in the nine-bit pump bench
- **#714**: Split layout/demo_top/generate_demo_top.py (682 LOC) into demo_floorplan and demo_supply siblings and remove dead/duplicated code

## PRs Awaiting Review

PRs waiting on Judge (`loom:review-requested`).

- **#715**: ci: render the layout preview without text labels

## Approved (Awaiting Merge)

PRs that passed review (`loom:pr`); unmarked PRs are queued for Champion auto-merge, PRs marked `*(held …)*` are not (the hold decides).

- **#256**: docs(spec): propose constant-voltage TDDB and sub-programming soak plan — closes #255 *(held: champion ratification hold)*
- **#484**: feat(signoff): cite digital gate-level LVS (match/match) as 4.digital — closes #176 *(held: champion ratification hold)*
- **#599**: feat: size the nine-bit (3 × 3) SPI demo for a shared Run 3 slot — closes #595 *(held: champion ratification hold)*
- **#703**: test: record intended-top LVS and quarter-slot precheck for the nine-bit demo — closes #636
- **#710**: refactor(sim): share post-layout stress probes with the pump bench — closes #708

## Proposed

Issues carrying `loom:curated`.

- **#12**: Champion: Merge-Risk Hold Digest *(curated)* *(held)*
- **#176**: T1 item 4 (LVS clean, digital partition): klt lvs against the gate-level netlist with power_connectivity *(curated)*
- **#255**: Measurement plan: constant-voltage time-to-breakdown statistics (Weibull slope, voltage acceleration) and a sub-programming soak *(curated)*
- **#338**: wafer.space: precheck treatment and foundry conversation on the unmodified nfet_10v0_asym PCell's CO.4/DF.6_MV/PL.4_MV findings (#299) *(curated)* *(held)*
- **#595**: Define the minimum demo-size Run 3 variant (about 0.25 mm²) *(curated)*
- **#636**: Run 3 demo: DRC, LVS and wafer.space precheck on the assembled demo top *(curated)*
- **#638**: Specify the loaded VPP envelope and fallback for the nine-bit demo *(curated)*
- **#696**: README: show the layout, regenerated as it changes (commit and DRC state stated) *(curated)* *(held)*
- **#714**: Split layout/demo_top/generate_demo_top.py (682 LOC) into demo_floorplan and demo_supply siblings and remove dead/duplicated code *(curated)*

## Proposed (Architect / Hermit)

- **#560**: Draw each Run 3 top-edge power pad in a single strip *(hermit)* *(held)*

## Epics

- **#10**: Track the gap to T1 sim-validated / bronze (klayout-tools design-evidence tiers) *(held)*
- **#203**: wafer.space Run 3 quarter slot (space not yet secured; GDS 2026-12-16 only if obtained): cut-down antifuse breakdown test chip

## Backlog Balance

| Bucket | Count |
|------|-------|
| Operator merge-risk holds | 3 |
| Very important | 1 |
| Important | 6 |
| Ready (`loom:issue`, net of holds/building/open-linked-PRs) | 1 |
| In Progress (`loom:building`) | 7 |
| Held, no other bucket | 6 |
| PRs awaiting review | 1 |
| Approved PRs awaiting merge | 5 |
| Curated | 9 |
| Architect / Hermit proposals | 1 |
| Active epics | 2 |
<!-- guide:plan-body:end -->
