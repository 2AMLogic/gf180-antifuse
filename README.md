# gf180-antifuse

An N×N antifuse array on GlobalFoundries gf180mcu — MUX'd row/column
addressing, SPI program/read — designed and verified by AI agents. A
write-once memory as a **device-physics characterization vehicle**: the grid
deliberately varies antifuse cell design and programming conditions across
regions, so a single die measures the design space (programming yield, read
margin, retention) rather than proving one operating point.

![fleet burndown](https://raw.githubusercontent.com/2AMLogic/2am/main/fleet-metrics/charts/gf180-antifuse.svg)

## Layout

![32×32 addressed antifuse array layout (work in progress)](https://github.com/2AMLogic/gf180-antifuse/releases/download/layout-latest/overview.png)

The [32×32 array GDS](layout/array_32x32/array_32x32.gds) is a work in progress.
The [rolling release](https://github.com/2AMLogic/gf180-antifuse/releases/tag/layout-latest)
identifies the pictured commit and GDS checksum. The preview workflow runs only
the renderer. See the [array verification results](layout/array_32x32/README.md#verification)
and the [layout records](layout/README.md) for DRC and LVS.

## What the block is

- **Cell**: thin-oxide MOS capacitor antifuse (programmed by gate-oxide
  breakdown at elevated voltage) behind a thick-oxide access/isolation
  device. Candidate cell variants and their split axes are the subject of
  the spec, not a given.
- **Array**: N×N grid (N chosen in `spec/`), row/column MUX carrying both
  the program current path and the read sense path. Region-by-region splits
  across the grid (geometry, oxide flavor, program conditions).
- **Interface**: SPI slave — address, program-enable, read. Program voltage
  supplied externally for the test vehicle (a `spec/` decision record covers
  what is on-die vs. off-die).

## Status

The routed nine-bit Run 3 demo passes standalone LVS across its analog and
digital blocks. All 9,412 devices, 4,178 nets and 16 boundary pins match.
The core measures **486 × 521 µm**. With four dedicated pads, the area is
**0.398806 mm²** at full ring pitch or **0.358206 mm²** by LEF footprint.
Both exceed the 0.25 mm² budget. Host pad and supply wiring, fill, and the
final die checks are still pending before pre-GDS disclosure review.
[Checked layout and findings](layout/demo_top/README.md#standalone-findings)

The analog design includes the three antifuse cell candidates, the 32 × 32
array and its row/column selectors, and the program and read legs.
The [addressed array layout](layout/array_32x32/README.md) connects all 1,024
cells across three regions of 352, 352 and 320 cells. Native GF180D LVS
matches all 2,944 devices, 1,611 nets and 75 external pins. Inside the
device bounding rectangle, 9.39% of the compact layout is open. The full
macro occupies 0.1722 mm² and has outstanding native DRC findings. MDN.10d
on all 352 rotated Region II access transistors is excepted as a deck
artefact ([record](spec/mdn-10d-orientation-exception-decision.md)). The released
KLT 0.9.2 LVS deck reports a mismatch. Its size comes from the request
keeping the pass gates' two fingers separate, not from the floorplan. With
fingers combined the deck pairs every device outside 86 shifter pull-up
bodies, a deck gap that a later klayout-tools commit fixes and no release
carries yet, so the released verdict stays a mismatch.
The [design inventory](design/README.md) describes how the circuits connect.
Each region records its own layout checks. [Region I](layout/array_region_i/README.md),
[Region II](layout/array_region_ii/README.md), [Region III](layout/array_region_iii/README.md).

The SPI slave, register file and program/read sequencer have self-checking
Icarus tests in `verification/`. A dedicated `FIRE` command strobes programming
(amendment A1 of `spec/architecture.md` §5). The digital top has both a
[synthesized netlist](rtl/synth/antifuse_digital_top_synth.v) and a
[routed netlist](rtl/pnr/antifuse_digital_top_routed.v).

## Spec table

One row per ratified parameter. Values live only in the linked decision
record; this table does not restate them.

| Parameter | Ratified in |
|---|---|
| Candidate 1 (baseline): capacitor and access device | [`spec/cell-candidates.md`](spec/cell-candidates.md) |
| Candidate 2 (high-voltage): capacitor and access device | [`spec/cell-candidates.md`](spec/cell-candidates.md) |
| Candidate 3 (polarity): capacitor and access device | [`spec/cell-candidates.md`](spec/cell-candidates.md) |
| Grid size N | [`spec/split-axis-plan.md`](spec/split-axis-plan.md#grid-size-n) (working target, subject to revision) |
| Region map and split-axis mapping | [`spec/split-axis-plan.md`](spec/split-axis-plan.md#region-map) |
| Row/column MUX and program/read path | [`spec/architecture.md`](spec/architecture.md#1-rowcolumn-mux--program-and-sense-path) |
| Program current limiting | [`spec/architecture.md`](spec/architecture.md#2-program-current-limiting) |
| Sense scheme | [`spec/architecture.md`](spec/architecture.md#4-sense-scheme) |
| Compact macro sense scheme, read margin and read time (PROPOSED) | [`spec/compact-macro-sense-decision.md`](spec/compact-macro-sense-decision.md) |
| Program-voltage source (on-die vs. off-die) | [`spec/program-voltage-decision.md`](spec/program-voltage-decision.md) (provisional for this die) |
| SPI register map | [`spec/architecture.md`](spec/architecture.md#5-spi-slave-register-map) |

The per-candidate device names are also tabulated in
[`design/README.md`](design/README.md).

## Reproducing results

Run these commands from the repo root. Each command below was re-run on a
shared worker on 2026-12-05 at `main` @ `d6a5fa7a`, except the eight Cold
start campaigns, which are not run there. The netlist export used the host's
`klt` 0.10.1.dev333; the `signoff/` row used its own pinned build.

**Tools and PDK.** `xschem` 3.4.7, `ngspice` 47, `python3` (stdlib only for
`sim/`), and the gf180mcu PDK (`gf180mcuD`, `open_pdks` commit
`f6eeac7dad085ffcc829ccfd721f7b4ce39edcf7`, the revision recorded in
[`spec/cell-candidates.md`](spec/cell-candidates.md)). Point `PDK_ROOT` at a
root containing `gf180mcuD/` (scripts fall back to `~/.ciel`; install with `pip install ciel==2.6.1`, then `ciel enable --pdk-family gf180mcu -l gf180mcu_fd_pr f6eeac7dad085ffcc829ccfd721f7b4ce39edcf7`; a tree whose `SOURCES` differs from the pin is refused). The
`signoff/` grade needs a specific `klt` build, below.

| Dir | Command | Outcome |
|---|---|---|
| `design/` | `design/regen-netlists.sh --check` | ran OK: all 17 netlists reproduce exactly, six from the cell and leg drivers and eleven from the array driver. (Without `--check` it rewrites `design/netlists/`.) |
| `design/` | `design/check-netlists.sh` | ran OK: all seven checks pass — netlist reproducibility, ngspice elaboration, the capacitor-geometry sweep, region-map drift, slice smoke, the leg interlock truth table and the drawn-versus-simulated geometry basis. |
| `design/` | `design/run_analog_cold_start.sh` | ran OK on a worker with no working `xschem` (failing stub first on `PATH`): prints `ANALOG COLD START PASSED`, about 1 s wall-clock. Runs `check-netlists.sh --skip-regen`: ngspice elaboration, capacitor-geometry sweep, region-map drift, slice smoke and leg interlock truth table at the typical corner, plus the geometry-basis record check. It skips the reproducibility step, including the generator checks. Elaboration and mechanism only: no corners, no device evidence. |
| `sim/` | `--help` on each of the eight Cold start commands in [`sim/README.md`](sim/README.md) | ran OK (2026-12-05): every driver printed its usage directly, including the worked-example flags (`--check-env`, `--probe`, `--mc`, `--resume`). |
| `sim/` | the eight Cold start campaigns themselves | **not run here**: every experiment submits its PVT grid as `klt sim` requests instead of looping ngspice locally — to the klt batch fleet when `KLT_SIM_BACKEND=batch` is exported as on the dispatch workers (four drivers also pin `"backend": "batch"` in their requests; the other four default to `local` if `KLT_SIM_BACKEND` is unset — see [`sim/README.md`](sim/README.md); fleet job id in `environment.remote` of each report), and the shared worker does not run the grid itself. Existing results are in each experiment's `records/` (append-only; a re-run mints a new record). |
| `signoff/` | `./signoff/verify.sh` | Passed on 2026-12-05, again for A2 on 2026-12-06, again on 2026-12-08 after the item 10 re-attestation (#807), and on 2027-01-01 after the digital rows moved to the post-A2 N = 32 build (#820), each with `klayout-tools==0.8.0`. The grade reproduces byte for byte with 14 of 22 T1 items met (six analog, eight digital) and `tier: null`. [Current verdict](signoff/README.md#current-verdict). |

Methodology, record format and how to read results:
[`design/README.md`](design/README.md), [`sim/README.md`](sim/README.md),
[`sim/cell-device-characterization/README.md`](sim/cell-device-characterization/README.md),
[`signoff/README.md`](signoff/README.md). The [CI workflow](.github/workflows/ci.yml) runs
netlist, layout and signoff checks on pull requests and pushes to `main`.

## Repo layout

| Dir | Holds |
|---|---|
| `spec/` | Ratified targets, split-axis plan, decision records |
| `design/` | Schematics (xschem), cell and array design |
| `rtl/` | Digital sources (SPI register file and sequencer) |
| `verification/` | RTL benches (Icarus), one-command runner |
| `sim/` | ngspice testbenches + results — append-only evidence |
| `layout/` | Layout, DRC/LVS via klayout-tools |
| `measurements/` | Silicon results, recorded per grid region |
| `signoff/` | `klt signoff` block manifest + graded T1 verdict — the verdict of record |
| `manifests/` | Artifact manifests |
| `scripts/` | Repository check and generator scripts |
| `tests/` | Unit tests for the scripts, runners and layout checks |
| `docs/` | Roadmap and supporting notes |

## Conventions

Follows the fleet's gf180 canary conventions (see the public
`gf180-bandgap` / `gf180-temp-por` repos for the style): verification is the
product, PVT corners on every recorded result, spec changes via decision
record, and tool friction filed upstream at `2AMLogic/klayout-tools`
(generically — no design detail in that public tracker).

Apache License 2.0 — see [LICENSE](LICENSE).
