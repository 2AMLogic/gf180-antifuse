# Work Plan

The [roadmap](docs/ROADMAP.md) records project priorities. Epic #10 tracks T1
progress against the [graded signoff report](signoff/report.json).

<!-- guide:plan-body:start -->
_Generated: 2026-12-03T09:07:30Z (snapshot; compare against live labels)_
## Operator Attention: Merge-Risk-Hold Pileup

Judge-approved PRs under a hold (`loom:blocked` or `loom:operator`) — a human merge decision, or the prerequisite shown, is missing.

- **#256**: docs(spec): propose constant-voltage TDDB and sub-programming soak plan *(held: champion ratification hold)*
- **#484**: feat(signoff): cite digital gate-level LVS (match/match) as 4.digital *(held: champion ratification hold)*

## Very Important

`loom:very-important` (one counts per workspace); every stage takes these first.

- **#696**: README: show the layout, regenerated as it changes (commit and DRC state stated) *(held)*
- **#721**: Route and integrate demo_top for Run 3: the 16 inter-block joins, pad ring and host frame, and fill; then die-level DRC, LVS and the precheck *(held)*

## Important

`loom:important`; taken before unlabelled work.

- **#203**: wafer.space Run 3 quarter slot (space not yet secured; GDS 2026-12-16 only if obtained): cut-down antifuse breakdown test chip
- **#448**: T1 item 3 (analog): regenerate the generated GDS at dbu 0.001 and re-run the native DRC reports once klayout-tools#5721 lands *(held)*
- **#638**: Specify the loaded VPP envelope and fallback for the nine-bit demo
- **#696**: README: show the layout, regenerated as it changes (commit and DRC state stated) *(held)*
- **#723**: Close intended-top LVS on the routed digital and analog demo blocks
- **#724**: Connect the routed demo to the agreed Run 3 host pads and supplies *(held)*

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
- **#638**: Specify the loaded VPP envelope and fallback for the nine-bit demo
- **#723**: Close intended-top LVS on the routed digital and analog demo blocks

## PRs Awaiting Review

PRs waiting on Judge (`loom:review-requested`).

- **#736**: feat(demo_top): verify intended-top LVS across both domains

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
- **#638**: Specify the loaded VPP envelope and fallback for the nine-bit demo *(curated)*
- **#696**: README: show the layout, regenerated as it changes (commit and DRC state stated) *(curated)* *(held)*
- **#723**: Close intended-top LVS on the routed digital and analog demo blocks *(curated)*

## Proposed (Architect / Hermit)

- **#560**: Draw each Run 3 top-edge power pad in a single strip *(hermit)* *(held)*

## Epics

- **#10**: Track the gap to T1 sim-validated / bronze (klayout-tools design-evidence tiers) *(held)*
- **#203**: wafer.space Run 3 quarter slot (space not yet secured; GDS 2026-12-16 only if obtained): cut-down antifuse breakdown test chip

## Backlog Balance

| Bucket | Count |
|------|-------|
| Operator merge-risk holds | 2 |
| Very important | 2 |
| Important | 6 |
| Ready (`loom:issue`, net of holds/building/open-linked-PRs) | 0 |
| In Progress (`loom:building`) | 4 |
| Held, no other bucket | 7 |
| PRs awaiting review | 1 |
| Approved PRs awaiting merge | 2 |
| Curated | 7 |
| Architect / Hermit proposals | 1 |
| Active epics | 2 |
<!-- guide:plan-body:end -->
