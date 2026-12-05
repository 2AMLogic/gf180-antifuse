# Work Plan

The [roadmap](docs/ROADMAP.md) records project priorities. Epic #10 tracks T1
progress against the [graded signoff report](signoff/report.json).

<!-- guide:plan-body:start -->
_Generated: 2026-12-05T04:06:18Z (snapshot; compare against live labels)_
## Operator Attention: Merge-Risk-Hold Pileup

Judge-approved PRs under a hold (`loom:blocked` or `loom:operator`) — a human merge decision, or the prerequisite shown, is missing.

_None._

## Very Important

`loom:very-important` (one counts per workspace); every stage takes these first.

- **#696**: README: show the layout, regenerated as it changes (commit and DRC state stated) *(held)*
- **#721**: Route and integrate demo_top for Run 3: the 16 inter-block joins, pad ring and host frame, and fill; then die-level DRC, LVS and the precheck *(held)*

## Important

`loom:important`; taken before unlabelled work.

- **#203**: wafer.space Run 3 quarter slot (space not yet secured; GDS 2026-12-16 only if obtained): cut-down antifuse breakdown test chip
- **#448**: T1 item 3 (analog): regenerate the generated GDS at dbu 0.001 and re-run the native DRC reports once klayout-tools#5721 lands *(held)*
- **#638**: Specify the loaded VPP envelope and fallback for the nine-bit demo
- **#724**: Connect the routed demo to the agreed Run 3 host pads and supplies *(held)*
- **#725**: Fill the wired quarter die and record native DRC, curated DRC and wafer.space precheck *(held)*
- **#745**: test flake: CI 'design netlist checks' cancelled by stalled KLayout apt fetch in install step

## Ready

Human-approved issues (`loom:issue`) ready for implementation — excluding held (`loom:blocked`/`loom:operator`/`loom:frozen`), `loom:building`, and issues with an open linked PR (native admission `OPEN_PR`; listed under Issues with Open PRs).

_None._

## Issues with Open PRs (Not Dispatchable)

`loom:issue` issues an open linked PR already holds — native admission would refuse them (`OPEN_PR`); listed with the PR and its stage, not counted above.

_None._

## In Progress

Issues currently being built (`loom:building`).

- **#177**: T1 item 11 (Power delivery, digital partition): digital klt erc supply spec, PDN response and LVS power match
- **#638**: Specify the loaded VPP envelope and fallback for the nine-bit demo
- **#760**: Native DRC marker counts vary between macOS runs (MDP.4b); Ubuntu reference rests on one run
- **#761**: KLayout-dependent layout tests are skipped in CI
- **#762**: Find the cause of the KLT 0.9.2 LVS mismatch on the compact array_32x32
- **#763**: Decide on nine tracked files that nothing references
- **#764**: Root README and roadmap: stale tool-version, count and status statements

## PRs Awaiting Review

PRs waiting on Judge (`loom:review-requested`).

- **#744**: feat(signoff): cite digital ERC, P&R and LVS as 11.digital *(held)*
- **#757**: spec: except MDN.10d on the rotated Region II access transistors as a deck artefact

## Approved (Awaiting Merge)

PRs that passed review (`loom:pr`); unmarked PRs are queued for Champion auto-merge, PRs marked `*(held …)*` are not (the hold decides).

_None._

## Proposed

Issues carrying `loom:curated`.

- **#12**: Champion: Merge-Risk Hold Digest *(curated)* *(held)*
- **#177**: T1 item 11 (Power delivery, digital partition): digital klt erc supply spec, PDN response and LVS power match *(curated)*
- **#338**: wafer.space: precheck treatment and foundry conversation on the unmodified nfet_10v0_asym PCell's CO.4/DF.6_MV/PL.4_MV findings (#299) *(curated)* *(held)*
- **#638**: Specify the loaded VPP envelope and fallback for the nine-bit demo *(curated)*
- **#696**: README: show the layout, regenerated as it changes (commit and DRC state stated) *(curated)* *(held)*
- **#760**: Native DRC marker counts vary between macOS runs (MDP.4b); Ubuntu reference rests on one run *(curated)*
- **#761**: KLayout-dependent layout tests are skipped in CI *(curated)*
- **#762**: Find the cause of the KLT 0.9.2 LVS mismatch on the compact array_32x32 *(curated)*
- **#763**: Decide on nine tracked files that nothing references *(curated)*
- **#764**: Root README and roadmap: stale tool-version, count and status statements *(curated)*

## Proposed (Architect / Hermit)

- **#560**: Draw each Run 3 top-edge power pad in a single strip *(hermit)* *(held)*

## Epics

- **#10**: Track the gap to T1 sim-validated / bronze (klayout-tools design-evidence tiers) *(held)*
- **#203**: wafer.space Run 3 quarter slot (space not yet secured; GDS 2026-12-16 only if obtained): cut-down antifuse breakdown test chip

## Backlog Balance

| Bucket | Count |
|------|-------|
| Operator merge-risk holds | 0 |
| Very important | 2 |
| Important | 6 |
| Ready (`loom:issue`, net of holds/building/open-linked-PRs) | 0 |
| In Progress (`loom:building`) | 7 |
| Held, no other bucket | 7 |
| PRs awaiting review | 2 |
| Approved PRs awaiting merge | 0 |
| Curated | 10 |
| Architect / Hermit proposals | 1 |
| Active epics | 2 |
<!-- guide:plan-body:end -->
