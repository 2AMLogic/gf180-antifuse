# Work Plan

<!-- guide:plan-body:start -->
## Operator Attention: Merge-Risk-Hold Pileup

Judge-approved PRs under a hold (`loom:blocked` or `loom:operator`) — only a human merge decision is missing.

- **#256**: docs(spec): propose constant-voltage TDDB and sub-programming soak plan
- **#599**: feat: size the nine-bit (3 × 3) SPI demo for a shared Run 3 slot

## Very Important

`loom:very-important` (one counts per workspace); every stage takes these first.

_None._

## Important

`loom:important`; taken before unlabelled work.

- **#203**: wafer.space Run 3 quarter slot (space not yet secured; GDS 2026-12-16 only if obtained): cut-down antifuse breakdown test chip
- **#595**: Define the minimum demo-size Run 3 variant (about 0.25 mm²)

## Ready

Human-approved issues ready for implementation (`loom:issue`).

_None._

## In Progress

Issues currently being built (`loom:building`).

- **#176**: T1 item 4 (LVS clean, digital partition): klt lvs against the gate-level netlist with power_connectivity
- **#255**: Measurement plan: constant-voltage time-to-breakdown statistics (Weibull slope, voltage acceleration) and a sub-programming soak
- **#313**: sim/program-read-legs: capacity_wait_s spends the same per-submit subprocess budget as the run, and a subprocess timeout is not retried
- **#454**: Remove the unused Run 3 pad helper that puts L37–L48 on the wrong edge
- **#595**: Define the minimum demo-size Run 3 variant (about 0.25 mm²)
- **#600**: Three simulation runners still carry their own facade __getattr__/__dir__ copies after modload.facade_hooks landed
- **#615**: mk_klt_requests.py's module docstring still reports 24 requests and omits the C-V files; the generator writes 48

## PRs Awaiting Review

PRs waiting on Judge (`loom:review-requested`).

- **#602**: refactor: bind the remaining facade runners to modload.facade_hooks
- **#613**: docs: read the Run 3 precheck against the nine-bit Candidate 1 demo

## Approved (Awaiting Merge)

PRs that passed review and are queued for Champion auto-merge (`loom:pr`).

- **#256**: docs(spec): propose constant-voltage TDDB and sub-programming soak plan
- **#599**: feat: size the nine-bit (3 × 3) SPI demo for a shared Run 3 slot
- **#605**: refactor(run3_top): drop the unused slot_edge_index pad-edge helper
- **#610**: feat(sim): program-read-legs margin1 record 20261129-212237-1f18403 (first sharded fleet run, remote.hosts=5)
- **#617**: docs: correct mk_klt_requests.py docstring: 6 files, 48 requests

## Proposed

Issues carrying `loom:curated`.

- **#12**: Champion: Merge-Risk Hold Digest *(curated)*
- **#118**: T1 item 10: attest repo hygiene once the PR-blocking CI workflow lands *(curated)*
- **#176**: T1 item 4 (LVS clean, digital partition): klt lvs against the gate-level netlist with power_connectivity *(curated)*
- **#255**: Measurement plan: constant-voltage time-to-breakdown statistics (Weibull slope, voltage acceleration) and a sub-programming soak *(curated)*
- **#313**: sim/program-read-legs: capacity_wait_s spends the same per-submit subprocess budget as the run, and a subprocess timeout is not retried *(curated)*
- **#338**: wafer.space: precheck treatment and foundry conversation on the unmodified nfet_10v0_asym PCell's CO.4/DF.6_MV/PL.4_MV findings (#299) *(curated)*
- **#595**: Define the minimum demo-size Run 3 variant (about 0.25 mm²) *(curated)*
- **#600**: Three simulation runners still carry their own facade __getattr__/__dir__ copies after modload.facade_hooks landed *(curated)*
- **#615**: mk_klt_requests.py's module docstring still reports 24 requests and omits the C-V files; the generator writes 48 *(curated)*

## Proposed (Architect / Hermit)

- **#560**: Draw each Run 3 top-edge power pad in a single strip *(hermit)*

## Epics

- **#10**: Track the gap to T1 sim-validated / bronze (klayout-tools design-evidence tiers)
- **#203**: wafer.space Run 3 quarter slot (space not yet secured; GDS 2026-12-16 only if obtained): cut-down antifuse breakdown test chip

## Backlog Balance

| Bucket | Count |
|------|-------|
| Operator merge-risk holds | 2 |
| Very important | 0 |
| Important | 2 |
| Ready (`loom:issue`) | 0 |
| In Progress (`loom:building`) | 7 |
| PRs awaiting review | 2 |
| Approved PRs awaiting merge | 5 |
| Curated | 9 |
| Architect / Hermit proposals | 1 |
| Active epics | 2 |
<!-- guide:plan-body:end -->

The sections above reflect labels. Issue #14 already has implementation PR #15,
which is awaiting operator-mechanical work with a failing design netlist check;
continue that PR rather than starting another implementation. Epic #10 uses
signoff/report.json as its verdict of record; its historical checklist is superseded.
