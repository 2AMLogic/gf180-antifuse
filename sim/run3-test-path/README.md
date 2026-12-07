# sim/run3-test-path/

The bit-line test path of the Run 3 demo (issue #781) and the three "needs
findings first" questions of the direct resistance measurement, each answered
by one `klt sim` deck on the batch fleet. The design and its decision record
are `spec/run3-test-path-decision.md`, the schematic
`design/cells/test_path.sch`, the layout `layout/test_path/`.

> **Every number is a model reading** of the committed netlist, its extraction
> and the PDK's device models: the pad cell's leakage is the diode models'
> reverse current, not characterised data; no breakdown statistic is
> involved. These results are **not a prediction of gf180 silicon**.

## Results so far

The latest record is
[`20261206-001519-d7fa70c`](records/20261206-001519-d7fa70c.md): 5 decks,
1,035 simulated units, every one with a saved measurement and none carrying an
engine diagnostic.

| question, as filed in the issue | reading | verdict |
|---|---|---|
| the leakage of the analog pad cell | `gf180mcu_fd_io__asig_5p0`: below 1e-15 A to 3.55e-15 A at -40 and 27 C; 1.27e-10 to 1.72e-10 A at 125 C, against the intact cell's 0.87 pA read current | a normally protected pad cannot resolve an intact cell when hot, in the model |
| what the test switch sees in a program pulse | with the gate at 0 V: the bit line, 6.16 to 6.28 V at the 6 V pad and 9.66 to 10.28 V over PR #640's proposed envelope, the same as the read leg's isolation switch (6.17 V, 10.17 V) | it needs the bit-line path's rating: the 6 V tier of `nfet_06v0`, nothing wider; above it, the operator's #775 |
| the path's own series resistance and floor | force switch 353 to 786 ohm (schematic), 344 to 795 ohm (extracted) at 1.0 V and `VDD` 3.30 V over PVT; floor 0.054 pA at -40 C, 11 pA at 27 C, 3.1 nA at 125 C at 1.0 V | the routed metal adds at most 65 ohm; the floor is set by temperature, not by the pad |

The on-die gate: with every enable held high through the pulse, no switch
gate exceeds 0.027 V and no pad carries more than 2.94 nA. When `PROG_EN`
falls a held enable lets the bit line's own charge out, 1.5 to 1.9 pC through
the force pad.

The precheck question (a pad without ESD protection) is answered from the
public sources in `docs/wafer-space-precheck-sources.md`, in the decision
record; no deck simulates it.

## Device under test

- `design/hv-pad/hv_pad_path.spice`: the two clamp diodes of the pad library's
  analog cell, checked at run time against the library file of the resolved
  PDK install (`libs.ref/gf180mcu_fd_io/spice/gf180mcu_fd_io.spice`); the run
  refuses a drifted copy.
- `design/netlists/{leg_interlock,program_leg,read_leg}.spice` around
  `layout/array_3x3/reference.spice` (the array and its selectors at the
  drawn geometry) and `design/netlists/test_path.spice`: the committed path,
  at schematic level.
- `layout/test_path/pex/extracted.spice`: the extraction of the routed block,
  as a deck copy that renames the anonymous nets and cards for ngspice's
  parser and binds the resistors to `ppolyf_u_2k_6p0`.

A redrawn block changes every deck; `tests/test_run3_test_path.py` pins what
each deck wraps.

## Benches

Every deck is a circuit body submitted as a `klt sim` request (`backend:
batch`, the standing capacity wait); klt emits the corner's `.lib` cards, the
analysis and the measurements. The decks use `.meas` cards, DC-source supply
sweeps and process bundles only.

| Deck | Stimulus | Measures |
|---|---|---|
| `pad_leak` | the pad cell on a forced pad (0.3 .. 3.0 V), `DVDD` 2.97 .. 3.63 V; its two clamps once more, each on its own pad behind an ammeter | the pad current and its split between the clamp to `DVSS` and the clamp to `DVDD`; 3 diode sections x 3 temperatures x 15 bias points |
| `sw_off` | one 50 ns program pulse through the committed path (pad at `VPP` 6.0, 9.5 .. 10.0 V, `PROG_EN` one clock wide, `VDDH_I = VDD`, site (1,1)), the test path on the bit line with every enable low and the pads held at 0 V | every terminal pair of the seven test-path switches and of the bit line's own read-leg switch and selected column pass gate, at the deadline and over the settled pulse; the bit line's rise; the current into each bench-held pad |
| `sw_held` | the same pulse with every enable tied to `VDD` | each gate's voltage before, through and after the pulse; each pad's current through the pulse and the charge that leaves the line after the pulse |
| `path_sch` | eight copies of the netlist, each wired for one reading: force switch alone, the calibration short, each rung, the sense path, the protected-pad path, the floor | the current of each copy at 0.3 .. 3.3 V forced and `VDD` 2.97 .. 3.63 V; a resistance is taken in the renderer as the forced voltage over the current |
| `path_pex` | the same eight copies on the extraction | the same |

A pad current is `.meas AVG` over a steady window or `.meas INTEG` over the
release. A point reading is not: the pad sources are ideal stamps on nodes
that reach the rest of the deck through capacitors alone, and ngspice's
trapezoidal rule rings their branch current at the timestep (alternating
sign, decaying over tens of ns, hundreds of uA at its start). An average or
an integral over a whole number of steps cancels the ring; the first run of
these decks read the ring as current.

The path decks hold a pad the copy does not drive at 0 V, as the bench holds
an input it is not driving. An open pad is not simulated: behind 1e12 ohm the
node kept the extracted deck's operating point from converging at 51 of 225
corners, which klt passes with a `nonconvergence` diagnostic and the engine's
transient-assisted point in place of the DC one. Such a unit is not evidence
here: the loader keeps its diagnostics, a deck with one is not ok, and the
record says so.

## Assumptions (repeated in every record)

- Rating assumption of the test switch: `nfet_06v0`, the 6 V tier applied to
  every terminal pair (`sim/cell-breakdown-model`'s convention). The switches
  sit on the bit line with the same off-state gate drive as the read leg's
  isolation switch and the column pass gates.
- `sw_*` decks: `VPP` is a DC level at the pad and `PROG_EN` an ideal 10 ps
  step one 20 MHz clock wide; the selected cell is the stock model, intact;
  a 100 fF qualification shunt stands on the line. The 9.50 .. 10.0 V rungs
  are a stimulus range over PR #640's proposed envelope, not an operating
  point.
- gmin is 1e-18 S on `pad_leak` and 1e-15 S elsewhere; readings below 1e-15 A
  are at the solver's double-precision floor and print `< 1e-15`.
- `path_*` decks: the ratio V/I at the stated bias, not a small-signal
  resistance; the sense and protected pads are ideal 0 V sources, never pad
  cells. Process corners only, no Monte Carlo.
- The diode library defines typical / ff / ss sections only; `fs` and `sf`
  take the typical one.

## Limits of these decks

- The pad cell's reverse currents are the PDK diode models' (level 3, the
  `dio` section at the pinned open_pdks revision).
- The pulse decks are schematic level: the legs' extracted wiring and the
  sequencer's real timing are not in them (`sim/demo-legs-post-layout/` has
  the post-layout legs).
- The path decks measure the test path alone: the array, the selectors and
  the read leg a cell reading also passes through are not in them; their
  corrections stay model-derived (`spec/run3-bench-plan.md` §13).
- The force, sense and protected pads are 0 V sources: the bench cable, the
  pad capacitance and the source-meter's own impedance are not modelled.

## Running

```
python3 sim/run3-test-path/run_experiment.py --check-env
python3 sim/run3-test-path/run_experiment.py --probe DECK [--corner PROCESS:TEMP] [--point N]   # ONE unit locally, records nothing
python3 sim/run3-test-path/run_experiment.py [--only DECK,...] [--note TEXT]        # batch fleet, all 5 decks
python3 sim/run3-test-path/run_experiment.py --resume RECORD_ID
python3 sim/run3-test-path/run_experiment.py --render RECORD_ID   # then --publish RECORD_ID
```

Default mode submits every deck to the Spot fleet and never falls back to a
local grid. The record is written once the reports are on disk and the run is
then stored in the evidence store: `manifests/artifacts/run3-test-path-<id>.manifest.json`
is the committed index (about 2,500 objects, one `klt artifact put` each, so a
publish takes about half an hour) and the store holds the only copy. A deck
whose report has a unit that did not converge is refused: the record is not
written. `--render` of a published run fetches only its provenance and its
reports. Resume and `--render` verify the recorded input hashes first -- the
committed netlists and the pad library the copy is checked against -- and
refuse a changed input or a deck outside the recorded plan, and resume also a
different PDK (`--render` checks the input hashes, not the PDK revision),
before a deck is staged or a record is written; the snapshot is built from the
bytes that were hashed. The driver runs on the shared deck-runner lifecycle
(`sim/harness/deck_runner.py`).

## Layout

```
sim/run3-test-path/
  model.py              library: sources, pad-copy check, switch table, limits, statistics, saved-report loaders
  benches.py            library: deck and `klt sim` request builders, the netlist snapshot
  render.py             library: the record renderer
  run_experiment.py     CLI driver; re-exports the library modules (stdlib only)
  netlist-snapshots/    frozen DUT sources per record
  records/              append-only summaries
```

`model.py`, `benches.py` and `render.py` import one-way (model first) and are
loaded by `run_experiment.py` through `harness.modload.facade_hooks` under
fixed `sys.modules` names. Offline tests: `tests/test_run3_test_path.py`.
