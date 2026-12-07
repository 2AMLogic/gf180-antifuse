# sim/run3-pad-source-cell/

The Run 3 demo cell with the VPP pad as the source (issue #770). The Judge
review of PR #640 (2026-12-02) raised three findings against the nine-bit
demo cell from an endpoint bench run at the schematic's 0.30 um access width;
the committed GDS draws 0.42 um ([layout/array_3x3/README.md](../../layout/array_3x3/README.md)).
This experiment re-measures each finding on the `array_3x3` cell **as drawn**,
from an ideal source at the ballast input (what a bench holds on the VPP
pad; no on-die pump), and commits the result as append-only evidence.

> **Every number is conditional on the ASSUMED breakdown statistics** of
> `design/breakdown/breakdown_params.spice`: critical field, field
> acceleration, Weibull shape, completion time and filament distribution are
> all `assumed`, only the oxide thicknesses are `literature`, nothing is
> `measured`. These results are **not a prediction of gf180 silicon**. They
> show what the committed cell and path do under that stated model.

## Results so far

The latest record is [`20261205-053841-8b5a268`](records/20261205-053841-8b5a268.md):
18 decks, 10,935 simulated units, every one with a saved measurement, on the
batch fleet. PR #640's own bench reproduces first, to print precision:
263.897 uA and CN 8.40465 V at 9.85 V, 340.009 uA at a 5.0 V WL, 273.838 uA at
10.0 V, and the drawn width's 307.583 uA.

| finding, as filed from the PR #640 review | on the drawn cell | verdict |
|---|---|---|
| 1. about 8.40 V on the 6 V access MOS at 9.85 V | PL-driven (PR #640's orientation): drain-source 8.165 .. 8.954 V over PVT at a 9.85 V pin, 8.69 .. 9.06 V over the 9.5 .. 10 V ladder, and 8.09 V even at the 10 kohm median filament. BL-driven (the committed `ride` drive): VDD + pad, 12.8 .. 13.3 V, on the gate | **reproduced** in both orientations |
| 2. 307.6 uA against the 270 uA hold budget | PL-driven: 307.583 uA at ff/-40 C (3 of 15 PVT points over 270 uA; 318 uA at 10 V). BL-driven: 886 uA at 9.85 V. None over the assumed 1 mA ballast-sizing target | **reproduced** as a measurement; the 270 uA budget is PR #640's proposed pump load, not a limit on `main` |
| 3. 30/30 at a 10 ps pin rise, 0/30 at 3 ns | Control and drawn cell read 30/30 at 10 ps and 0/30 at 3 ns; the drawn cell keeps 30/30 to 1 ns and 26/30 at 2 ns. Monte Carlo: 1500/1500 at 10 ps and 1 ns, 1497/1500 at 3 ns. Committed path (pad at DC, PROG_EN step): 45/45 at 9.60 and 9.65 V, 0/45 at 9.50 V; Monte Carlo 100 %, 100 %, 96.8 % | **reproduced** in PR #640's bench; in the committed path the endpoint follows the pad voltage |

What the numbers say:

- **The hold is set by the access device, not by the filament.** Every rung
  of the PL-driven ladder draws nearly the same current, so the drawn cell
  keeps more than 6 V on its access device down to the median filament. A
  ballast that would hold the rating at a 9.85 V pin needs about 23.5 kohm
  (derived in the record); with the 75 .. 100 fF shunt that is an RC edge as
  long as the rise times at which the 50 ns endpoint fails.
- **The pin rise time matters through the edge that reaches the ballast.**
  In PR #640's bench the pin edge is that edge: a 2 .. 3 ns rise costs the
  99.9 % cell its one-cycle deadline (the cells latch up to 2 ns after it).
  With the pad held at DC the committed program leg shapes the edge (the
  switched line reaches 68 .. 86 % of the pad 2 ns after PROG_EN and 93 .. 99 %
  after 5 ns), and the one-cycle endpoint then follows the pad voltage.
- **The committed path carries no intact-cell load placeholder**, so its
  oxide sees the pad voltage itself where PR #640's bench drops up to 0.11 V
  across a 10 uA placeholder.
- The endpoint's sensitivity is to the 99.9 % cell: at a 9.50 V pad through
  the committed path 96.8 % [95.8, 97.6] of the Monte Carlo cells latch in
  one cycle and none of the fixed 0.999 cells do.

The pin ladder is a stimulus range over PR #640's **proposed** envelope, not
a ratified operating point; nothing here selects a pad voltage or relaxes a
limit. The record's "Limits of these decks" lists what it does not measure.

## Device under test

`model.drawn_geometry()` reads both leaves of the committed 3 x 3 array from
`layout/array_3x3/reference.spice`, the LVS reference of the GDS, at run
time: `nfet_06v0` 0.42 x 0.70 um access devices, `cap_nmos_03v3` 1.0 x 0.28 um
(`Gmin`, `cell_candidate1`) and 2.0 x 0.28 um (`G2x`,
`cell_candidate1_Amin_G2x`). The control width `bench030` is the schematic
netlist's own placeholder default, the cell line of PR #640's bench; it runs
only where it reproduces a published number. A redrawn leaf changes every
deck, and `tests/test_run3_pad_source_cell.py` pins today's dimensions.

## Benches

Every deck is a circuit body submitted as a `klt sim` request
(`backend: batch`, the standing capacity wait); klt emits the corner's
`.lib` cards, the analysis and the measurements. The pin voltage and the pin
rise time are swept through DC sources (`vset`, `vtrps` in picoseconds; klt
spells every swept DC source in volts), so no request uses a `.param` axis or
a measurement the fleet runner may lack: `.meas` cards only, no `WHEN`
targets.

| Deck | Stimulus | Measures |
|---|---|---|
| `hold_pl`, `hold_bl` | forced-formed filament ladder (1 ohm .. 10 kohm), both access widths, both leaves, pin 9.50 .. 10.00 V; PL-driven (PR #640's orientation) with WL 3.3 / 5.0 V, and BL-driven under the committed `ride` gate drive | at the deadline: pin current, CN, the six access terminal pairs, the inrush peak |
| `end_<o>_<a>_<g>_v<V>` | intact cell, quantile 0.999, 10,610 ohm, 75 fF, pin rise 10 ps .. 5 ns at 9.65 V, and the 9.50 V negative control | the breakdown state sampled from 44 ns to 58 ns after the onset, so a latch is read at several deadlines and a late completion is timed |
| `end_mc_pl_drawn_gmin_v9p65` | the same endpoint as a Monte Carlo over the breakdown quantile and filament draw, rise 10 ps / 1 ns / 3 ns, one request per process corner | per sample: the state samples and the instance's own draws |
| `pad_end`, `pad_hold`, `pad_mc_end` | the committed path at schematic level: the pad as a DC source, the sequencer's PROG_EN step, `program_leg`, the `ls_hv06` / `pg_n06` selectors and the nine drawn cells; VDD 2.97 / 3.30 / 3.63 V | switched-line rise, endpoint per pad voltage (9.50 .. 9.65 V), and the hold at 9.50 .. 10.00 V: pad current, inrush, access pairs |

The hold decks bring their sources up from zero over 0.5 ns under `uic`: with
forty forced filaments a jumped start failed the initial time point at the
ss / 5.0 V WL corners. The hold is read 50 ns later, where the start no
longer matters; the control reproduces PR #640 either way.

## Assumptions (repeated in every record)

- PR #640's bench placeholders, none an extraction: the ballast as an ideal
  5476 ohm (hold) or 10,610 ohm (endpoint) resistor, a 100 fF or 75 fF shunt,
  a 10 uA intact-cell load on the driven node of every cell deck.
- The pad-path decks carry no such load and no extracted wiring; a 100 fF
  shunt stands on the switched line, and PROG_EN is an ideal 10 ps step one
  clock wide. `VDDH_I` rides on the pad, the drive that reaches the cell
  (`sim/demo-legs-post-layout/`'s `ride`).
- Breakdown parameters from `design/breakdown/breakdown_params.spice` with
  PR #640's 9.0 V at 1 us sensitivity point; success is a latched state
  (`st >= 0.99`) at the deadline, one 20 MHz clock after the onset. `st` is
  the breakdown model's own state node, read at fixed instants: it exists
  only in simulation, and the endpoint is a pass/fail at one pulse width, not
  a time measurement
  ([`spec/time-to-breakdown-decision.md`](../../spec/time-to-breakdown-decision.md)).
- Monte Carlo: `klt sim` `monte_carlo`, 100 samples per PVT point, a seed per
  process corner, 95 % Wilson intervals; half-formed filaments are
  inconclusive and never counted as a pass. The stock devices' mismatch is
  not sampled.
- Process corners only, the five MOS/moscap pairs of PR #640 x -40 / 27 /
  125 degC on every deck.

## Limits of these decks

- The pad-path decks are schematic level: the leg's own turn-on, the
  extracted wiring and the sequencer's real timing are not in them.
- The unselected cells carry no breakdown element: same-row neighbour
  disturb (PR #640 review item F4) is not measured here.
- The leg's and the selectors' terminal stresses are in
  `sim/demo-pump-integration/` and `layout/demo_analog/README.md`; these decks
  measure the selected cell's access device and the pad current.
- The endpoint and hold decks keep PR #640's placeholders to stay comparable
  with its numbers; the committed path's own numbers are the `pad` decks.

## Running

```
python3 sim/run3-pad-source-cell/run_experiment.py --check-env
python3 sim/run3-pad-source-cell/run_experiment.py --probe DECK [--corner PROCESS:TEMP]   # ONE corner locally, records nothing
python3 sim/run3-pad-source-cell/run_experiment.py [--only DECK,...] [--note TEXT]        # batch fleet, all 18 decks
python3 sim/run3-pad-source-cell/run_experiment.py --resume RECORD_ID
python3 sim/run3-pad-source-cell/run_experiment.py --render RECORD_ID   # then --publish RECORD_ID
```

Default mode submits every deck to the Spot fleet and never falls back to a
local grid. The record is written once the reports are on disk and the run is
then stored in the evidence store: the deterministic hold and pad-path decks
keep each unit's deck and ngspice log, the endpoint and Monte Carlo decks
(13,500 samples) are evidenced by their reports. `--defer` returns before the
record is written, for a run whose record is to be checked first. Resume and
`--render` verify the recorded input hashes first and refuse a changed input,
or a deck outside the recorded plan, and resume also a different PDK
(`--render` checks the input hashes, not the PDK revision), before a deck is
staged or a record is written; the snapshot is built from the bytes that were hashed.
The driver runs on the shared deck-runner lifecycle
(`sim/harness/deck_runner.py`).

## Layout

```
sim/run3-pad-source-cell/
  model.py              library: geometry source, bench constants, limits, statistics, saved-report loaders
  benches.py            library: deck and `klt sim` request builders, the netlist snapshot
  render.py             library: the record renderer
  run_experiment.py     CLI driver; re-exports the library modules (stdlib only)
  netlist-snapshots/    frozen DUT sources per record
  records/              append-only summaries
  corners/              run directories (moved to the evidence store once published)
```

`model.py`, `benches.py` and `render.py` import one-way (model first) and are
loaded by `run_experiment.py` through `harness.modload.facade_hooks` under
fixed `sys.modules` names, so loading `run_experiment.py` as a library keeps
every attribute unchanged. Offline tests: `tests/test_run3_pad_source_cell.py`.
