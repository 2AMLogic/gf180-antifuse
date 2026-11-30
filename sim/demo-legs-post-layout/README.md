# sim/demo-legs-post-layout/

Post-layout record of the Run 3 demo program and read legs (issue #634): the
extracted `demo_legs` block ([`layout/demo_legs/pex`](../../layout/demo_legs/README.md#extraction))
driven inside the nine-bit arrangement PR #599 sizes, on the 45-corner grid
every `sim/` record uses (process typical / ff / ss / fs / sf, -40 / 27 /
125 C, `VDD` 2.97 / 3.30 / 3.63 V with `VCLAMP` tracking at 1.62 / 1.80 /
1.98 V). `VPP` is fixed at the demo bias, 6.0 V.

## STATUS: no 45-corner record yet (fleet capacity, 2026-11-30)

The first submission, `20261130-221823-69d10df`, was refused by the Spot
fleet: four of five shards of the first deck were lost to `batch_no_capacity`
(256 vCPU already running against `BATCH_MAX_VCPU = 224`; the 1800 s capacity
wait exhausted after nine launch attempts). It is kept under `corners/` as
failed evidence with its record stub under `records/`; it claims no result.
The remaining six decks were not submitted and no local grid was run. Every
bench passed a single-corner local `--probe` (typical / 27 C / 3.30 V) before
submission; those probe values are debug aids, quoted nowhere as evidence.
Resume the record with `--resume 20261130-221823-69d10df` once the fleet has
capacity.

## What the decks hold

- **Legs**: the extracted netlist (lumped series R per net terminal,
  net-to-substrate and overlap coupling C, every body biased). The deck copy
  binds the ballast to the 6.0 V-area model `ppolyf_u_2k_6p0` (klt's deck
  names the base class) and carries the nine internal nets the benches
  observe under schematic names, because `$` does not survive klt's print
  block. The legs' currents are read across the star resistor at each
  switch's `BLG_I` terminal (Ohm's law; ngspice cannot address a resistor
  inside a subcircuit by name here).
- **Cells and selectors**: the committed schematic netlists -- nine
  Candidate 1 sites in the PR #599 checkerboard (`Gmin` at even row + col,
  `G2x` elsewhere), one `pg_n06` pass gate per column (`BLG_I` to `BL_c`)
  and per row (`PLG_I` return to VSS for the selected row), drawn Amin
  access geometry. The level shifters are #633's; their outputs are ideal
  sources at `VDDH_I` here.

## Benches

| Bench | Stimulus | Measures |
|---|---|---|
| `prog_a11_vdd.b1m` | one 10 us VPP pulse (1 us start, 100 ns C-infinity edges: the program-bias study's stress definition, = SPI `PULSE_WIDTH` 200 at 20 MHz) through the extracted program leg, selected site (1,1) `Gmin` with the breakdown element at the median quantile, selector gates held at the read on-bias (`VDDH_I = VDD`) | VPP, VDDH, BLG, BL, PL, WL, CN at mid-pulse; selected-cell current (peak, minimum, mid; the series ammeter in the selected cell's bit line, present in every variant, from the first run after `d5a72cf5` — the refused `20261130-221823-69d10df` deck recorded the program leg's current under these names for `b1m`); the six access-device terminal pairs on the selected cell and both unselected same-row neighbours (max and min); the neighbours' BL, CN; sixteen 6 V-device terminal pairs across the program switch, the shifter's four devices and the read switch; the breakdown state at pulse end. |
| `prog_a11_ride.st`, `prog_a11_ride.b1m` | the same pulse with selector gates and the selected WL riding on VPP (`VDDH_I = VDD + VPP`, the study's BL-driven convention: every NMOS gate keeps its read-time Vgs while its source is at VPP) | as above. `st` is the stock cell (before breakdown), `b1m` the element enabled (after). |
| `prog_a10_ride.st`, `prog_a10_ride.b1m` | as `prog_a11_ride`, selected site (1,0) `G2x`, whose same-row neighbours are one `Gmin` (1,1) and one `G2x` (1,2) | as above. |
| `read` | `READ_EN` alone, `VPP` idling at 6.0 V (the worst case), three copies: intact selected site, and assumed filaments of 10 kohm and 100 kohm | read current, BL, CN, SENSE, RDATA, program-leg leakage into the line. |
| `excl` | both enables in every state with the bit line held at 0 V and at 6.0 V | the current each leg puts on the line. |

Two gate drives are recorded because the committed baseline needs both
readings. With `VDDH_I = VDD` -- the only bias a 6 V-class level shifter can
hold -- the NMOS pass gates pass a threshold drop of the 6 V line and the
pulse does not reach the cell. The ride convention reaches the cell and is
what the program-bias study's stress numbers were taken under; its 9.3 V
selector and word-line gates are over the 6 V access-device rating, the
overstress PR #599 already records.

## Assumptions (repeated in every record)

- Demo bias: BL-driven, `VPP` = 6.0 V (top of the 6 V device tier), selected
  row plate returned to VSS, unselected columns floating.
- Compliance: `I_target_max` = 1 mA (`spec/leg-design-record.md` section 2,
  assumed). Access-device rating 6.0 V applied to every 6 V device terminal
  pair, cells and legs alike.
- Breakdown parameters from `design/breakdown/breakdown_params.spice`
  (`V_bd` = 8.0 V for Candidate 1): assumed, not gf180 numbers.
- Programmed state: assumed filament of 10 kohm or 100 kohm. No breakdown
  model gives `I_prog_min`.
- `I_ref` = 1 uA, `VCLAMP` = 1.8 V, bench-supplied; no on-die reference.
- Selector pass gates and the level-shifter outputs are schematic and
  ideal; array wiring parasitics are not in these decks (#633).
- Process corners only; no Monte Carlo.

## Limits of these decks

- The breakdown element is a simulation assumption. At 6.0 V against an
  assumed 8.0 V oxide the selected cell does not break down, so "after
  modelled breakdown" is a recorded negative at the demo bias, not a
  programmed state.
- Neighbour capacitor stress is only as good as the stock cell model's
  floating-node behaviour under `uic`; the decks carry no array wiring
  capacitance on the unselected bit lines, which in silicon would hold them
  nearer their leakage equilibrium.
- The pulse edges are the study's 100 ns C-infinity shape; the SPI
  sequencer's actual `PROG_EN` edge and the level shifters' delay are not in
  these decks.

## Running

```
python3 sim/demo-legs-post-layout/run_experiment.py --probe read          # ONE typical corner locally, records nothing
python3 sim/demo-legs-post-layout/run_experiment.py                       # batch fleet, 7 decks x 45 corners
python3 sim/demo-legs-post-layout/run_experiment.py --resume RECORD_ID    # finish an interrupted run
```

Default mode submits to the Spot fleet (`backend: batch`, `capacity_wait_s`
1800 s). A failed submit writes `submit-error.txt` and no local grid runs.
Each run writes `corners/<id>/<bench>/` (`body.spice`, the deck's extraction
copy, `request.json`, `report.json` with its sha256) and `records/<id>.md`.

```
sim/demo-legs-post-layout/
  run_experiment.py   deck builders, net resolver, CLI; stdlib only
  records/, corners/  written by each successful run (append-only)
  .work/              git-ignored local probe debris with host paths
```
