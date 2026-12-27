# Compact macro bias bench

[Decision record](../../spec/compact-macro-bias-decision.md) ·
[Record](records/20261226-154523-aacd2bb.md) ·
[Formed-bit record](records/20261226-181922-78dff8a.md) ·
[Corrected reduction](records/20261226-181922-78dff8a-corrected.md) ·
[`cjsw` record](records/20261226-185040-1a6d61e.md) ·
[`fcs` record](records/20261226-193113-0ec9916.md) ·
[Held record](records/20261226-215345-c614bdd.md) ·
[First reconciliation](records/20261226-215345-c614bdd-reconciled.md) ·
[Step-tolerance record](records/20261227-054122-53c2bd3.md) ·
[Stock-card reconciliation](records/20261227-054122-53c2bd3-reconciled.md) ·
[Superseded record](records/20261226-053139-e7c79a2.md) ·
[Generator](run_experiment.py) · [Programming yield against width, built on this bench](../compact-macro-yield/README.md)

The bench asks what voltages the surviving devices see, what the pump
supplies and how far the intact oxide sits below the pin voltage. It forces
the filament states. It cannot establish formation probability, safe
injection current, disturb or read margin.

The first record covers all six benches of the current circuit. Three
further records run the formed-bit supply-loss benches over the same 240
points: the stock card with the `fcs` card, the `cjsw` card alone, and the
`fcs` card alone. A fifth runs the held bench `lossbp` at −40 °C only. A sixth runs the
stock card itself at −40 °C under two relaxed convergence tolerances
(`lossbt`, `lossbx`), and its
[reconciliation](records/20261227-054122-53c2bd3-reconciled.md) lists every
corner of the grid as direct, step tolerance or unresolved. The
superseded record predates the 1 kΩ/sq resistors, the 6 V cascode and the
follower source resistor in the current generator. It does not describe the
current circuit.

The generator now also puts 30 pF from VPP to the CAS tap and 10 pF from CAS
to VSS, and grades the n-well to substrate junctions of the high-side wells.
The offline tests include simulated corners of the pre-select rail ramp and of
supply loss with intact peers, formed peers and a formed addressed bit
(`lossbs`, `lossbc`). They are skipped where klt, ngspice or gf180mcuD is
missing. The driver runs ngspice with one thread.

## Reproduce

Use the [pinned gf180mcuD installation](../harness/pdk.py) and `klt`.
From the repository root, on a batch worker with its launcher configured, run

```sh
python3 -I sim/compact-macro-bias/run_experiment.py
python3 -I sim/compact-macro-bias/record.py "$ID" --publish
```

To run the three formed-bit benches alone, which is what the formed-bit
record did, add `--benches lossb lossbs lossbc`. Each bench may be named once. A run records the benches it
contains and its record lists only those. `--temperatures` restricts a run to
some of the grid's temperatures, which the record keeps as well; the held
bench needs only the cold one:

```sh
python3 -I sim/compact-macro-bias/run_experiment.py --benches lossbp --temperatures -40
python3 -I sim/compact-macro-bias/record.py "$ID" --publish
python3 -I sim/compact-macro-bias/record.py "$ID" --reconcile --publish
```

The third command reconciles that run with the landed stock, `fcs` and
`cjsw` reports, fetched from the artifact store and graded again, into
`records/<ID>-reconciled.md`. It needs the run's record published first and never
writes over either. A run with the step-tolerance benches in place of the held
bench is reconciled the same way:

```sh
python3 -I sim/compact-macro-bias/run_experiment.py --benches lossbt lossbx --temperatures -40
python3 -I sim/compact-macro-bias/record.py "$ID" --publish
python3 -I sim/compact-macro-bias/record.py "$ID" --reconcile --publish
```

Set `ID` to the run ID printed by the first command. The default run sends 40
requests, the held bench at every temperature included, each with
`--backend batch --wait-for-capacity 600`, four at a time. A request the fleet
still refuses is submitted again with backoff until 90 minutes after the run
began, so a request queued behind the others still gets its turn. One refused
then gets `submit-error.json`, and a request whose turn comes after that is
not sent at all, so the run ends within one capacity wait of its budget.
Thirty at once were refused for the vCPU their
own waiting launches held in flight (28 of 30 on 2026-12-26). The driver exits
nonzero if any request is missing, incomplete or over a screen.
The second command verifies the driver, regenerated requests, bodies and
reported netlist hashes, stores the raw files via the configured artifact
broker and writes a new Markdown record. It refuses changed inputs, so a run
is recorded against the tree it was submitted from. Use a
new ID for a correction. Without `--publish` it prints the record as a
preview and writes no record, so the same ID can still be published.
`record.py <ID> --correction` reduces a stored run again, from its manifest,
into `records/<ID>-corrected.md` and leaves the record as it was. It too
refuses a run whose generator has since changed.

The driver only submits to the fleet. If a submission fails, report it; do
not run the grid on a shared worker. Local simulation is for single-corner
spot checks with `klt sim --backend local`, as the simulated tests do. The
superseded record was produced locally before this restriction.

The driver exports `PDK_ROOT` and uses absolute paths underneath it.
This lets klt rewrite library paths for batch staging. It treats the two
includes as environment references, so the driver separately fingerprints
the submitter's three model files. For a published run use the manifest to
fetch the raw files. The broker removes the staged copies after storage.

Run the offline checks with
`python3 -I -m unittest discover -s tests -p test_compact_macro_bias.py`.

Batch requests set `require_pdk_match`, and `record.py` counts a batch job's
corners only if every worker reports that its PDK stamp matches the
submitter's. The driver's printed counts and exit status apply the same rule. Other jobs stay in the denominator as incomplete and are named in
the record. Stamp equality shows the same PDK build, not a byte comparison of
the model files.

## Grid and measurements

Each of the six benches covers 5 processes × 4 temperatures × 3 logic supplies × 4
pump settings = 240 points. The two supplies are **zipped** by klt, so
the generator first builds all 12 pairs. One body per process selects
the same MOS section in `smbb000149` as in `sm141064`. As in
[run3-pad-source-cell](../run3-pad-source-cell/model.py), FS uses fast
passives and SF slow. The diode section follows that same pairing.
Temperatures include the three harness values and 85 °C.

| Bench | Stimulus | What is measured |
|---|---|---|
| `dc` | Sweep a dummy state index 0…7 at fixed rails. At even indices the 21 neighbours are intact, at odd indices all have 10 kΩ filaments. Successive pairs use the addressed cell intact, +3σ (81.66 kΩ), median (10 kΩ), −3σ (1.225 kΩ). | Pair maxima at indices 0–1 and 2–7 separately. Branch currents and node voltages at every index. For the scalar names `s0…s3` are the even indices and `s4…s7` the odd indices, in order. |
| `tran` | Read through a 6 µs rail rise, program 7–11 µs with formed neighbours, read through a 6 µs fall. Force the selected conductance from zero to its −3σ value over 10 ns at 9 µs. | Absolute peaks over the whole run including capacitor discharge. `pulse` samples oxide voltage 1 µs after the start of select. |
| `loss`, `lossf`, `lossb`, `lossbs`, `lossbc`, `lossbp`, `lossbt`, `lossbx` | Same logic with intact cells on the shared lines (`loss`), with 21 formed peers (`lossf`), and with the addressed bit formed as well (`lossb`, repeated as `lossbs` and `lossbc` with one model change each, as `lossbp` with the stock card and the well held short of its charge step, and as `lossbt` and `lossbx` with the stock card and circuit unchanged under a relaxed convergence tolerance, below). VPP starts at zero, rises at 7.25–7.75 µs and falls at 10–10.5 µs inside the request. | Out-of-range request and rail loss under bias. The fast edge is a forced voltage stress, independent of pump drive strength. |

Every transient bench raises and drops word select in 200 ns, the fastest
edge the draft assumes.

### The formed-bit supply loss at −40 °C

With the stock `diode_nw2ps_06v0` card, `lossb` aborts with a timestep
error at the corners where the selected MID well is driven far enough
forward at −40 °C. Those corners stay in the `lossb` ledger as incomplete,
and the record names each with the engine's diagnostic. Three benches stand
beside `lossb`:

- `lossbs` changes only that diode's card: `fcs` raised to 0.95. The current
  is the stock one.
- `lossbc` changes only that diode's card: the sidewall depletion
  capacitance `cjsw` set to zero. The current is the stock one.
- `lossbp` keeps the stock card and holds the well with a soft clamp, 0.1 S
  at 0.2848 V, 2 mV short of the stock card's charge step. Until the well
  reaches that voltage it is the stock card. `mwhold` is the clamp's peak
  current, zero where it never acts.

#### The stock card's charge step

`lossbs` and `lossbc` are sensitivity measurements. Neither bounds the stock
card: their differential capacitances lie above and below the stock card's,
but that does not order the charge or the voltages in the coupled circuit.
To see it, drive one diode of the `MID_WELL` geometry from a voltage source
with each card in turn, in ngspice 47 with `sm141064.ngspice` section
`diode_ss` at −40 °C: `.dc V1 0.28675 0.29 0.00025`, `save @d1[charge]`. At
0.29 V the stock, `fcs` and `cjsw` cards hold 21.816, 20.620 and 6.302 fC, so
the stock charge exceeds both.

The stock card's charge is discontinuous at the sidewall depletion
capacitance's linearization point, `fcs` (0.5) times `php`, with the
capacitance continuous across it. The same diode swept from 0.12 to 0.36 V in
0.05 mV steps:

| Temperature | Forward voltage V | Step fC | Capacitance just below, fF | Step on that capacitance, mV |
|---|---|---:|---:|---:|
| −40 °C | 0.28680 to 0.28685 | +1.199 | 77.75 | +15.4 |
| −20 °C | 0.27430 to 0.27435 | +0.570 | 80.81 | +7.0 |
| 0 °C | 0.26180 to 0.26185 | −0.084 | 83.99 | −1.0 |
| 27 °C | 0.24495 to 0.24500 | −1.007 | 88.53 | −11.4 |
| 85 °C | 0.20870 to 0.20875 | −3.143 | 100.00 | −31.5 |
| 125 °C | 0.18370 to 0.18375 | −4.739 | 111.45 | −42.6 |

At −40 °C the stock transient stops with `timestep_too_small` 0.25 to 0.33 µs
after `VPP` has reached zero, once the well is near the step. The warmer
steps are downward and the stock card completes those corners, so the
existence of a step does not by itself explain which corners stop.

`lossbp` is not a bound either. Once its clamp acts it carries current the
circuit does not have, and every later node voltage belongs to the clamped
circuit. A stock transient that dwells at the step and then crosses it has no
demonstrated peak limit from the clamped run, the `fcs` run, or either with an
added voltage allowance.

`record.py <ID> --reconcile` writes the
reconciliation: a corner is direct where the stock card completes at the
default tolerance, step tolerance where it completes under the relaxed one
(below), and unresolved otherwise. The [first](records/20261226-215345-c614bdd-reconciled.md),
with the held bench, has 188 direct and 52 unresolved corners. The
[second](records/20261227-054122-53c2bd3-reconciled.md), with the step-tolerance
benches, has 188 direct, 52 step tolerance and none unresolved. Each ledger
shows the `fcs` and held readings beside each unresolved corner.

The comments in `run_experiment.py` about the step vanishing by 0 °C, and its
`STEP_ALLOWANCE_V` constant with the bound it mentions, are superseded by this
section; nothing reads the constant. The file has since gained the two
step-tolerance benches, so `record.py`, which checks the driver's hash, no
longer replays run `20261226-215345-c614bdd` from the store; its record and
reconciliation stand as published.

#### The stock card under the step tolerance

The step defeats the Newton iteration, not the circuit. Below 0.2868 V the
stock card and the `fcs` card give the same node voltages to the printed
digit, and at the step ngspice cuts the timestep until it is 6 × 10⁻²¹ s.
No method, order or tolerance of those tried lets it cross except the
convergence test itself: with `vntol = 1e-2` V and `abstol = 1e-5` or `1e-4` A
the iteration is declared converged across the step and the transient runs to
its end. `lossbt` and `lossbx` are `lossb` with that change and nothing else,
the same card, circuit, stimulus and measurements, plus a `.nodeset` that
starts the two floating capacitor nodes of the open cells at zero, because
under the relaxed tolerance the first operating point left `othercn` at 15 V
at ff and put `other_db` over its screen. Each runs the 60 cold corners, the 8
where the stock card completes and the 52 where it stops.

What the relaxation costs is measured in the reconciliation. At the eight
corners where the stock card completes at the default tolerance, the relaxed
benches repeat it to within 0.11 V on every probe. The largest difference is
`casc_ds`, 2.41 V against 2.30 V at ss, −40 °C, 3.0/8.75 V, a pair that peaks
during the pulse, before the step, where the stock card is the `fcs` card. So a
pair that peaks before the step is read by the `fcs` card at the default
tolerance, which is the stock card's there; the relaxed bench supplies what
comes after. The two tolerance pairs agree to 0.28 mV over the 60 corners. At
the 52 corners the stock card's well voltage is below the `fcs` card's in all
52, by at most 3.95 mV, and below the `cjsw` card's; 0.4812 V at ss, −40 °C,
3.6/8.09 V is the largest. Seventy of the 284 pairs have their grid maximum
at a step-tolerance corner, by at most 0.133 V over the direct maximum
(`inhup0_ab`). The least margin among them is 0.25 V, on `udiv2_bc` at ff,
−40 °C, 3.0/8.75 V, which the supply range sets. These margins are
provisional: the stock card's own, read under a tolerance whose effect on a
stiff peak is 0.11 V.

Local single corners at VPP 8.75 V, with one ngspice thread:

| Process °C VDD | `mwellfwd` V, stock / `fcs` / `cjsw` / held | `casc_ds` V, stock / `fcs` / `cjsw` | Peak pin current µA, stock / `fcs` / `cjsw` | Clamp µA, held |
|---|---|---|---|---:|
| FS 125 3.0 | 0.208249 / 0.184375 / 0.189523 / 0.208249 | 1.96014 / 1.96014 / 1.891 | 1921.22 / 1921.22 / 1921.07 | 0 |
| FF 125 3.6 | 0.146358 / 0.146358 / 0.150647 / 0.146358 | 1.39420 / 1.39420 / 1.37858 | 1865.38 / 1865.38 / 1865.24 | 0 |
| typical 27 3.3 | 0.342775 / 0.342327 / 0.352323 / 0.284804 | 1.88366 / 1.88366 / 1.88001 | 1992.83 / 1992.83 / 1992.68 | 0.41 |
| SS −40 3.0 | 0 / 0 / 0.00575424 / 0 | 2.43961 / 2.43961 / 2.46020 | 2213.12 / 2213.12 / 2212.95 | 0 |
| SS −40 3.6 | abort / 0.480582 / 0.493075 / 0.284808 | — / 2.41127 / 2.44750 | — / 2214.67 / 2214.50 | 0.79 |

At 125 °C the well stays below 0.2848 V, so the held bench is the stock card
there. At typical, 27 °C the clamp acts, while the stock card, which has no
step there, goes on to 0.343 V.

The two cards differ from the stock card only where the well goes beyond
the stock linearization point, so they read the same as it at FF, 125 °C
and SS, −40 °C, 3.0 V. At typical, 27 °C the stock reading lies between
them. At FS, 125 °C it exceeds both: the raised `fcs` reads `mwellfwd`
24 mV low there and the `cjsw` card 19 mV low. At SS, −40 °C, 3.6/8.75 V the
stock card stops. There `fcs = 0.7` and `fcs = 0.9` give `mwellfwd`
0.483149 V and 0.480582 V and the `cjsw` card 0.493075 V, all from modified
cards. The held bench keeps the well at 0.2848 V there and draws 0.79 µA
at most, and at SS, −40 °C, 3.0 V, where the stock card completes, it never
draws and reads as the stock card does.
Among the other pairs at these corners the largest change is 0.116 V on
`pass_ds`, against a 6 V screen, and the peak pin current moves by under
0.01 per cent.

Over the grid the stock card completes 188 of 240 corners at the default
tolerance and stops at the other 52, all at −40 °C, with `timestep_too_small`
0.25 to 0.33 µs after `VPP` has reached zero; under the step tolerance it
completes all 60 cold corners, in screen. The `fcs` card and the `cjsw` card complete all 240
and put every graded pair in screen. Where the stock card completes, the
`cjsw` card reads the well at or above it at −40, 27 and 85 °C and the `fcs`
card at or below it everywhere, and at 125 °C both read it low. The
[records](records/20261226-181922-78dff8a.md)
[carry](records/20261226-185040-1a6d61e.md) the
[counts](records/20261226-193113-0ec9916.md) and each incomplete corner's
diagnostic. The fleet admitted few launches while they ran, its launch
reservations holding more vCPU than the shared budget. It refused the `fcs`
card's `ff` request in the first record, so that card ran again as its own
campaign; the first record lists the `cjsw` bench as missing because its
requests were not sent before that run's submit budget ran out.

Solver options were also tried on stock `lossb` at SS −40 °C 3.6/8.75 V.
`cshunt` of 2e-14 F or more reaches the end, but peak pin current and
`mwellfwd` then change with its value, so those runs are not a reference:
they are chattering completions and bound nothing. Method, integration order, `reltol`, `gmin`, `gshunt`,
`noopiter`, `itl4` and `abstol` do not reach the end.

The [filament medians, spread and completion time](../../design/breakdown/breakdown_params.spice)
are assumed. The capacitor is the [drawn 1.232 fF area proxy](../../layout/cell_candidate1/pex/README.md)
in every state. It keeps the transient charge law explicit and avoids
timestep collapse seen with the stock nonlinear macro. Its capacitance is
fixed even though the process bundle loads a moscap section. Neither model
supplies field-dependent oxide leakage. The PL shunt is an assumed 100 fF
plus one `diode_dw2ps` per word (assumed area 1,000 µm², perimeter 400 µm).
No extracted wiring or mutual coupling is included.

The transient starts with VDD on. A bench switch (10 mΩ on, 10¹⁸ Ω off)
disconnects VPP twice while reading, at about 0.1–0.4 µs and after
18.1 µs. `float` and `pl_float` sample the pin and PL at 18.5 µs.
`pl_off` and `wl_off` sample them with the pin grounded at 80 ns.
In `tran`, `read_current` samples pin current at 6.7 µs, while `rd` is
asserted, and `idle` at 6.87 µs, with read released, reset asserted and
select low. The loss benches take neither, as VPP is still 0 V then. `peak` covers the whole run,
`program` just 7–11 µs. The two isolated sense ports each see a 1 V
Thevenin test source through 100 kΩ. `blmax`, `inhmax`, `blsensemax`
and `inhsensemax` cover the program interval. The source levels and
edge times are stimuli for the later driver and sense designs.

## Failed submissions and interrupted publication

A submission that returns no report leaves `submit-error.json` in its deck
directory, and the driver exits nonzero. The record counts that request's
corners as missing and keeps the others.

If the driver process is terminated while requests are outstanding, those
deck directories have neither a saved report nor `submit-error.json`, and
`record.py` refuses the run. Once the driver has ended, run
`record.py <ID> --finalize-stopped --publish`. It keeps the completed reports,
marks each outstanding request so its corners count as missing, and publishes
under the same ID. It submits nothing.

If `record.py <ID> --publish` stops after the manifest is written but before
the record is, run it again. It fetches the stored inputs named by the
manifest, checks their hashes and writes the record, without uploading or
submitting anything.

## Counting devices

One representative inhibited branch drives its own BL. Its PL and WL
currents are copied 20 times to make 21 neighbours. On each BL, one
other word plus 62 replicas give the other 63 rows. The off word also
has 21 inhibited columns. Its cells use 10 kΩ in DC and during the
ordinary pulse, and are open in the supply-loss test. `far` checks a
formed cell with all lines grounded. The off driver's pin current is
replicated 511 times, treating every other word as if it had the shared
BL loading. That deliberately includes the 448 words in other column
groups in the off-driver budget. It is a symmetry estimate. The two
representative drivers and 510 additional copies load the transient pin.
The off driver's cascode gate current is copied 510 times too, so that all
512 gates load the shared VPP/2 tap.

`decode` starts with the requested grid. A missing row, nonconvergence
diagnostic, failed analysis, missing or nonfinite reading cannot pass.
A repeated or unplanned corner invalidates the report. The driver returns
nonzero for any voltage violation or incomplete grid. Reported maxima
include complete over-limit rows. The ledger keeps every planned point
and gives per-bench denominators. `fwd` reports the larger forward
junction voltage (sign reversed for NMOS). Suffixes `rev` and `gdrev`
give reverse DS and DG excursions on a drain-extended MOS.
Only quantities with explicit screens are graded. Forward-injection
limits remain open.
