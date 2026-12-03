# Work Plan

The [roadmap](docs/ROADMAP.md) records project priorities. Epic #10 tracks T1
progress against the [graded signoff report](signoff/report.json).

<!-- guide:plan-body:start -->
_Generated: 2026-12-03T03:50:25Z (snapshot; compare against live labels)_
## Operator Attention: Merge-Risk-Hold Pileup

Judge-approved PRs under a hold (`loom:blocked` or `loom:operator`) — a human merge decision, or the prerequisite shown, is missing.

- **#256**: docs(spec): propose constant-voltage TDDB and sub-programming soak plan *(held: champion ratification hold)*

## Very Important

`loom:very-important` (one counts per workspace); every stage takes these first.

- **#721**: Route and integrate demo_top for Run 3: the 16 inter-block joins, pad ring and host frame, and fill; then die-level DRC, LVS and the precheck *(held)*
- **#722**: Route and probe the 16 measured opens on the nine-site demo_top

## Important

`loom:important`; taken before unlabelled work.

- **#203**: wafer.space Run 3 quarter slot (space not yet secured; GDS 2026-12-16 only if obtained): cut-down antifuse breakdown test chip
- **#637**: Run 3 demo: generate the program voltage on-die with the gf180-charge-pump and drop the VPP pad *(held)*
- **#638**: Specify the loaded VPP envelope and fallback for the nine-bit demo

## Ready

Human-approved issues (`loom:issue`) ready for implementation — excluding held (`loom:blocked`/`loom:operator`/`loom:frozen`), `loom:building`, and issues with an open linked PR (native admission `OPEN_PR`; listed under Issues with Open PRs).

- **#712**: Split sim/demo-pump-integration/run_experiment.py (800 LOC) into model, benches, and render siblings behind facade_hooks
- **#722**: Route and probe the 16 measured opens on the nine-site demo_top

## Issues with Open PRs (Not Dispatchable)

`loom:issue` issues an open linked PR already holds — native admission would refuse them (`OPEN_PR`); listed with the PR and its stage, not counted above.

_None._

## In Progress

Issues currently being built (`loom:building`).

- **#176**: T1 item 4 (LVS clean, digital partition): klt lvs against the gate-level netlist with power_connectivity
- **#255**: Measurement plan: constant-voltage time-to-breakdown statistics (Weibull slope, voltage acceleration) and a sub-programming soak
- **#638**: Specify the loaded VPP envelope and fallback for the nine-bit demo
- **#717**: Deduplicate shared sim/ smoke, bench-staging, convergence-table, KLT-record, and make_bench --check helpers
- **#720**: Program-bias --render crashes when a saved KLT error report has no corners
- **#728**: Derive Run 3 low-end clearance segments from the routed pad legs

## PRs Awaiting Review

PRs waiting on Judge (`loom:review-requested`).

- **#727**: fix: reload a saved structured klt error as submit-error instead of crashing

## Approved (Awaiting Merge)

PRs that passed review (`loom:pr`); unmarked PRs are queued for Champion auto-merge, PRs marked `*(held …)*` are not (the hold decides).

- **#256**: docs(spec): propose constant-voltage TDDB and sub-programming soak plan — closes #255 *(held: champion ratification hold)*

## Proposed

Issues carrying `loom:curated`.

- **#12**: Champion: Merge-Risk Hold Digest *(curated)* *(held)*
- **#176**: T1 item 4 (LVS clean, digital partition): klt lvs against the gate-level netlist with power_connectivity *(curated)*
- **#255**: Measurement plan: constant-voltage time-to-breakdown statistics (Weibull slope, voltage acceleration) and a sub-programming soak *(curated)*
- **#338**: wafer.space: precheck treatment and foundry conversation on the unmodified nfet_10v0_asym PCell's CO.4/DF.6_MV/PL.4_MV findings (#299) *(curated)* *(held)*
- **#638**: Specify the loaded VPP envelope and fallback for the nine-bit demo *(curated)*
- **#717**: Deduplicate shared sim/ smoke, bench-staging, convergence-table, KLT-record, and make_bench --check helpers *(curated)*
- **#720**: Program-bias --render crashes when a saved KLT error report has no corners *(curated)*
- **#722**: Route and probe the 16 measured opens on the nine-site demo_top *(curated)*

## Proposed (Architect / Hermit)

- **#560**: Draw each Run 3 top-edge power pad in a single strip *(hermit)*

## Epics

- **#10**: Track the gap to T1 sim-validated / bronze (klayout-tools design-evidence tiers) *(held)*
- **#203**: wafer.space Run 3 quarter slot (space not yet secured; GDS 2026-12-16 only if obtained): cut-down antifuse breakdown test chip

## Backlog Balance

| Bucket | Count |
|------|-------|
| Operator merge-risk holds | 1 |
| Very important | 2 |
| Important | 3 |
| Ready (`loom:issue`, net of holds/building/open-linked-PRs) | 2 |
| In Progress (`loom:building`) | 6 |
| Held, no other bucket | 9 |
| PRs awaiting review | 1 |
| Approved PRs awaiting merge | 1 |
| Curated | 8 |
| Architect / Hermit proposals | 1 |
| Active epics | 2 |
<!-- guide:plan-body:end -->
