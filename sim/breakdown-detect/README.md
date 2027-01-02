# sim/breakdown-detect/

The program leg's electrical signature at breakdown (issue #813, part 1 of 7
of the breakdown-detect front end, #783): what a detector on the program leg
would see at breakdown, on the committed path, over the assumed filament
distribution and PVT. Each deck is a `klt sim` request on the batch fleet.
This part records and chooses nothing: the sensed quantity and the circuit
are parts 2 and 3 (#814, #815).

> **Every number is conditional on the ASSUMED breakdown statistics** of
> `design/breakdown/breakdown_params.spice`: the filament median and spread
> and every kinetics number are `assumed`, only the oxide thicknesses are
> `literature`, nothing is `measured`. These results are **not a prediction
> of gf180 silicon**. They show what the committed leg, selectors and cell do
> under that stated model.

## Schematic front end (#815)

Run the three front-end decks together on a batch worker with access to the
artifact store. The runner writes a new record ID for each campaign.

```sh
python3 sim/breakdown-detect/run_experiment.py --only fe_det,fe_lat,fe_stress
```

The timing deck alone runs the same way. `--defer` returns once the report is
on disk, so the readings can be checked before the record is written:

```sh
python3 sim/breakdown-detect/run_experiment.py --only fe_lat --defer
python3 sim/breakdown-detect/run_experiment.py --render RECORD_ID --note TEXT
python3 sim/breakdown-detect/run_experiment.py --publish RECORD_ID
```

The runner submits one deck at a time (`--workers` defaults to 1), so the three
decks' jobs do not compete for the shared fleet vCPU budget.

`fe_det` attaches the generated `bd_detect` to all eight committed path
copies. `fe_lat` applies the ramp, seven independent post-blank steps and a
self-clearing hold stimulus to ideal RB_TOP and BL sources. In the committed
`fe_lat` deck RB_TOP stays at the pad and the BL source drops below it: the
drop ramps from 0 to 0.65 V at 0.2 mV/ns from 200 ns after PROG_EN rises, and
the comparator output and the tap difference are sampled every 10 ns over the
3250 ns of ramp, so a trip point is measured up to 0.65 V or reported as a
bound. Both decks cover 225 settings. `fe_stress` runs a first enable, an idle
gap and a re-enable on the intact path at 135 settings. The record compares the
9.85 V pin results with the device limits in the decision record.
Single-corner `--probe` runs are diagnostics and produce no record.

### Solver conditions, OI-B verification, and schematic front-end record

Both signature decks (`sig_bl`, `sig_pl`) use gmin = 1e-13 S. The three
front-end decks (`fe_det`, `fe_lat`, `fe_stress`) use gmin = 1e-12 S and keep
the ngspice defaults of cshunt = 0 F and reltol = 1e-3. `fe_det` adds
rshunt = 1e13 Ω and a 1 Ω source impedance on `BPEN` to eliminate floating-node
and zero-impedance B-source branch collapses at 125 °C. `fe_stress` adds
rshunt = 1e13 Ω, itl4 = 100, abstol = 1e-8 A, C-infinity 10 ps enable edges,
and a 1 Ω source impedance on `BPEN` / `BPEN_OIB` so idle unselected-cell
`cap_nmos_03v3` internal branches (`vcurrmeasc_moscap#branch`) do not collapse
the timestep at −40 °C (`VPP = VDD`). The three capture decks (`fe_intact`,
`fe_idle`, `fe_mc`) use the stress deck's itl4 = 100 and abstol = 1e-8 A, with
rshunt = 1e9 Ω and trtol = 1e5 as committed (`fe_idle` was published under
rshunt = 1e13 Ω and the default trtol). `fe_intact` also takes its C-infinity 10 ps `PROG_EN` edges,
`fe_mc` keeps the ideal 10 ps step, both behind the 1 Ω source impedance, and
`fe_idle` holds `PROG_EN` at 0 V. The reason is measured, below. Every record
of a front-end or capture deck reports the options of the circuit body saved
with the run, so a deferred run keeps the settings with which it was simulated.

The published schematic front-end record
[`20261212-044106-664e2b0`](records/20261212-044106-664e2b0.md) covers all 585
units (`fe_det` 225/225, `fe_lat` 225/225, `fe_stress` 135/135), every unit
carrying all expected readings and zero engine diagnostics. Its `fe_lat` deck
ran the original 0.52 V ramp (sampled through 2600 ns); the extended-ramp
timing record below supersedes its trip-point and latency readings, and its
detection and stress readings stand. Key findings against
`spec/breakdown-detect-decision.md` section 6 (no target relaxed):

- **Trip point & timing (`fe_lat`, ideal sources, original 0.52 V ramp)**:
  186/225 units trip within
  0–0.52 V (0.4252–0.5192 V; 39/225 do not trip by 0.52 V; 204/225 miss
  0.15–0.45 V). Comparator offset passes 186/186 (2.892–4.686 mV vs ≤15 mV).
  All 225 assertion widths satisfy 100 ns. In 204 rows the output stayed high
  through the `PROG_EN` fall at 450 ns, giving lower bounds of 122.2–217.2 ns.
  The 21 measured falling edges give widths of 194.3–219.5 ns.
  Blank release spans 14.49–34.30 ns (45/225 miss ≤30 ns). Post-blank
  latency misses ≤20 ns on all 186 tripping units (34.63–48.83 ns at `zm3`,
  279–384 ns at `zp3`), confirming the section 5.1 tap-lag feasibility gap.
- **Detection on the committed path (`fe_det`)**: pre-enable output passes
  225/225 (≤1.51 µV vs ≤0.3 V). All 7/7 post-breakdown filament draws
  (`zm3..zp3`) read ≥0.8 VDD at 50 ns and settled 100–120 ns across all 225/225
  units. The intact cell false-detects on 225/225 units because blanking
  releases 35.2–62.8 ns before the intact comparator recovers from the line-charging
  transient. Divider chain currents at 9.85 V pass 45/45 (`RB_TOP` ≤6.316 µA,
  `BL` ≤6.283 µA vs ≤6.5 µA).
- **Quiescent current (`fe_stress`)**: `VPP` off (≤0.0416 µA vs ≤0.1 µA),
  `VDD` off (≤0.0885 µA vs ≤1.0 µA), and `VPP` on (≤12.52 µA vs ≤15 µA) pass
  135/135; `VDD` on reaches 284.1 µA (52/135 miss ≤50 µA).
  **Resolution limit:** this deck ran at abstol = 1e-8 A (10 nA), which is
  24 % of the 0.0416 µA `VPP`-off reading and 11 % of the 0.0885 µA `VDD`-off
  reading. Do not read either below the 10 nA level; abstol is a convergence
  tolerance, not a verified error bound.
- **Device stress & OI-B at 9.85 V (`fe_stress`)**: on the committed intact 3x3
  path (`xfe_in`), first-enable transients (OI-C) drive `RTP1` to 8.163 V and
  `RTN1` to 7.352 V across their 6.0 V bodies, and 3.3 V stages see capacitive
  overshoots above 3.63 V at `VDD = 3.63 V` (worst `MND1A` ds 4.300 V). Charge
  sharing during the idle gap leaves `xfe_in` inputs and divider nodes near 5 V
  before re-enable. The dedicated OI-B instance (`xfe_oib`) precharges all six
  divider nodes to 9.8471–9.8494 V before re-enable (`VPP = 9.8500 V`): at
  re-enable `RBP` peaks at 9.840 V (>6 V for up to 22.65 ns) and `RBN` peaks at
  9.841 V (>6 V for up to 23.96 ns), `XMXSWP`/`XMXSWN` drains bootstrap to
  11.892 V / 11.873 V (>10.0 V rating), and `XMINP`/`XMINN` reach 9.851 V
  gate-to-bulk (OI-A unstated gate-oxide rating).

**The published stress deck has no solver-sensitivity control.** The effect of
abstol = 1e-8 A on its currents, idle node voltages (`in_pre_*`, `oib_pre_*`)
and rating verdicts is unmeasured. A local single-corner comparison against
abstol = 1e-12 A did not finish within 900 s for either setting. The control
below is for the earlier PWL deck and does not cover this one.

A single-corner control used ngspice 47, the typical bundle, 27 °C,
VDD = 3.30 V and VPP = 9.85 V. From revision `fb9a3a345` (the PWL stress deck), run
`python3 sim/breakdown-detect/run_experiment.py --probe fe_stress --corner typical:27 --point 5`.
Rerun that local request with only `cshunt=1e-15 reltol=0.003` appended to
the stress deck's second `.options` card. Both configurations converged
with all deck measurements. The table shows the largest absolute
change in each group on the earlier PWL stress deck. The resistor readings retain their probe polarity.

| Measurement group | Reading with largest change | Default cshunt and reltol | 1 fF and 0.003 |
|---|---|---:|---:|
| 99 terminal minima | `min_s2_vss` | 1.27938 V | 1.17705 V |
| 99 terminal maxima | `max_swp_vss` | 7.13523 V | 6.97777 V |
| 24 resistor extrema over the two pulses | `rbp_p2_max` | 2.10331 V | 1.95610 V |
| Six end-of-idle body drops | `rtp1_idle` | −2.93827 mV | −3.66999 mV |

The 157 mV change in switch-drain peak rules out using the added shunt
and looser tolerance for rating evidence. A third run varied only gmin,
from 1e-12 S to 1e-13 S with default cshunt and reltol. The largest change
among the 198 terminal extrema was 6.26 mV, and all rating verdicts agreed at
this corner.

### Extended-ramp timing record

[`20261227-163351-24e8de3`](records/20261227-163351-24e8de3.md) re-runs the
`fe_lat` deck alone on the committed extended ramp from a clean tree at
`24e8de3`: 225/225 units, every reading present, no engine diagnostic, ten
fleet jobs (runner klt 0.10.0). It is the timing evidence of #815. The
detection and stress readings stay in `20261212-044106-664e2b0`, whose
`fe_lat` ramp stopped at 0.52 V. **Every number is conditional on the assumed
breakdown model** of `design/breakdown/breakdown_params.spice`: the seven step
levels are fixed draws of an `assumed` filament distribution, and these are
schematic simulations, not a prediction of gf180 silicon.

Against section 6 of `spec/breakdown-detect-decision.md` (no target relaxed;
the record's tables mark each miss at its corner):

- **Trip point**: 225/225 trip inside the 0.65 V ramp, 0.4252–0.5592 V, so the
  39 corners the 0.52 V ramp left unmeasured now read 0.5209–0.5592 V
  (`sf / −40 °C, VDD 3.63 V, VPP 9.85 V` trips highest, at 0.5592 V). 204/225
  miss 0.15–0.45 V, all of them above 0.45 V (0.4513–0.5592 V); the 21 that
  pass (0.4252–0.4492 V) are the `fs` and `ff` bundles at 27 °C or 125 °C on
  VDD 2.97 or 3.3 V.
- **Offset**: 2.892–4.686 mV, 225/225 pass ≤15 mV.
- **Assertion**: 204 rows stay high through the `PROG_EN` fall at 450 ns,
  giving lower bounds of 122.2–217.2 ns; the 21 measured falling edges give
  194.3–219.5 ns. 225/225 satisfy 100 ns.
- **Blank release**: 14.49–34.30 ns, 45/225 miss ≤30 ns, widest at
  `sf / −40 °C, VDD 3.63 V`. The formed-at-enable rise is 29.8–74 ns.
- **Post-blank latency** (crossing to 0.8 VDD, against 20 ns): every measured
  step misses, at every corner: `zm3` 34.63–50.8 ns (0.693–1.02 cycles at
  20 MHz), `zm2` 35.8–52.8 ns, `zm1` 38.8–56.8 ns, `zp0` 44.29–66.38 ns,
  `zp1` 55.8–84 ns, `zp2` 84–119 ns (1.68–2.38 cycles) and `zp3` 279–389 ns
  (5.58–7.78 cycles) on the 194 corners whose trip is below 0.5232 V. At the
  other 31 corners the `zp3` step is below the measured threshold: no
  threshold-relative delay exists there, and the output still rises 379–424 ns
  after the step. No step lacks a threshold, a rise or data in this record.

## What the capture needs stated (#816)

Three more decks attach the same front end to the committed path. Their
records are rendered by `capture.py`, which accepts any subset of the three:
a record says which decks it ran and lists what the others would have
measured under "Not measured in this record". A record that also holds
signature or #815 decks carries the same findings, tables and statistical
convention for its capture decks. Its "Run conditions" table gives
each deck's process, temperature, `VDD` and pad voltage axes, read from the
simulated units, and the solver options of its saved circuit body.

### Running the capture decks

The client must be klt 0.10.0 or later (`model.CAPTURE_KLT_MIN`). The requests
rely on `batch.capacity_retries` and, under `batch.max_concurrent_jobs`, on a
capacity wait that starts with each shard's own launch. An older client, 0.9.2
included, accepts the same request and does neither: a shard whose turn comes
after the first 600 s has no wait left, and one refusal loses the deck. The
runner checks the client on the decks it is about to submit, before it creates
a run directory, and so does `--check-env`; a command that fails, or does not
answer `--version` as klt does, is refused. An `--only` that names no deck is
an error, not the whole plan. `--klt` names another client when the
one on `PATH` is older:

```sh
python3 sim/breakdown-detect/run_experiment.py --check-env --klt "uvx --from klayout-tools==0.10.15 klt"
```

Give the same `--klt` to the commands below.

```sh
python3 sim/breakdown-detect/run_experiment.py --only fe_intact --defer     # one record per deck:
python3 sim/breakdown-detect/run_experiment.py --only fe_idle --defer       # each lands on its own
python3 sim/breakdown-detect/run_experiment.py --only fe_mc --workers 3 --defer
```

A record is written only if every deck of its run passes at every unit, so
decks submitted together fail together. On a full fleet, run them apart.

| Deck | Stimulus | Reads |
|---|---|---|
| `fe_intact` | `PROG_EN` high for 500 ns; one copy to a unit: the intact cell, and the intact cell beside a 10 kohm, 81.7 kohm or 1 Mohm resistor from its bit line to its plate line (the shunt is the swept parameter `rflt`, 900 units) | the first and last instant `BD_DET` reads high, and its level over the last 50 ns |
| `fe_idle` | `PROG_EN` low; the pad at its DC level, or ramping from 0 in the pin rise times of `sim/run3-pad-source-cell` (10 ps .. 5 ns) | any instant `BD_DET` reads high |
| `fe_mc` | one copy, the cell integrating damage (`dyn=1`), 500 ns of pulse, the length of `fe_intact`'s; klt `monte_carlo` draws the breakdown-time quantile and the filament, one request per process bundle | the transition instant, whether `BD_DET` is high after it and at the pulse's end, the ballast drop reaching the nominal trip point behind the rupture, the comparator at the pulse's end, and the delays |

All three run over 5 process bundles x 3 temperatures x 3 `VDD` x 5 pad
voltages with gmin 1e-12 S, itl4 100 and abstol 1e-8 A. `fe_idle` was published
with rshunt 1e13 ohm (record `20270102-013254-ee2da30`). As committed all three
take rshunt 1e9 ohm, 1 GOhm to ground on every node, and trtol 1e5, for the
reason measured below.
Times are stamps kept by unloaded B-sources, so a condition that never holds
reads 0 and no measurement fails for want of an edge. A first and a last stamp
that no condition could leave (a first instant without a last one, or one
outside the watched window) are refused before a record is written.
A stamp, like the level over the last 50 ns, is read from the solver's samples,
the last of which lies up to one 20 ps step before the pulse's end; an end
level is interpolated at the end itself. So a low or a high "through the last
50 ns" needs the end level too. A rupture or a trip that only the end level
shows is reported apart, without an instant, and a stamp and an end level that
one step cannot reconcile are refused, among them a breakdown state that lapses.

### Why the capture decks take the stress deck's solver options

As first committed the capture decks set rshunt = 1e13 Ω only, the `fe_det`
setting. Two fleet runs on 2027-01-01 (`20270101-225759-0d98603` and
`20270101-232944-874ddb4`) were stopped without a record. Between them the
fleet executed 137 distinct units, and 24 aborted with ngspice "timestep too
small". **This is a diagnostic of the deck, not evidence about the detector**:
neither run has a record or a manifest.

| Deck | Units run | Aborted | Where | Node ngspice names |
|---|---|---|---|---|
| `fe_intact` | 45 (the whole `fs` bundle) | 8 | `fs`: seven at 125 °C, one at 27 °C; none of 15 at −40 °C. 341 to 532 ns into the transient, inside the pulse | the `VDDH` source's branch (7); an unselected cell's `cap_nmos_03v3` branch of the 81.7 kohm copy (1) |
| `fe_idle` | 92 (`typical`, `ff`, `ss`) | 16 | 11 at −40 °C, 5 at 27 °C; none of 30 at 125 °C. 179 to 586 ns into the transient, after every ramp has ended | an unselected cell's `cap_nmos_03v3` branch of the 5 ns ramp copy (16) |

One 23-unit `fe_idle` job ran in both runs and aborted on the same four units
each time, so the failure is reproducible, not a fleet artifact. A deck with
an unconverged unit writes no record, so these decks could not have produced
one at any fleet capacity.

Both collapses are the ones the stress deck met (an unselected cell's
`cap_nmos_03v3` branch at −40 °C, a B-source branch at 125 °C) and its options
are the ones its published record converged under, 135 of 135 units. They are
a convergence setting, not a verified error bound: abstol = 1e-8 A is 10 nA,
so no current of these decks is to be read below that, and the capture decks
read voltages and times only.

**The options reduce the aborts and do not remove them.** Run
`20270101-235003-36f8414` put all 225 `fe_intact` units through one fleet job
under them (25 min, 37 to 84 s a unit): 217 passed and 8 aborted, again with
"timestep too small", so that run has no record either. Seven of the eight
are on the `VDDH` source's branch and one on an unselected cell's
`cap_nmos_03v3` branch of the 81.7 kohm copy, 375 to 596 ns into the
transient: `typical` −40 °C (1) and 125 °C (2), `ff` 125 °C (1), `fs` 125 °C
(1), `sf` −40 °C (1), `ss` −40 °C (1) and 27 °C (1). In the `fs` bundle, the
one measured under both settings, the aborts fell from 8 of 45 to 1 of 45.

**The options do not move the readings, on the units that can be compared.**
37 `fs` units of `fe_intact` passed under both settings. Between the two, the
first and last instants `BD_DET` reads high differ by at most 0.018 ns, the
output levels by at most 0.18 mV and the ballast drop at the pulse's end by
0.2 µV, and no copy changes between asserting and never asserting. This is
one bundle of one deck, from runs without a record: a control on the solver
setting, not a result about the detector.

`fe_intact` was then changed once more, alone among the decks: it takes
`VDDH_I` as the same `VDD + VPP` from two stacked linear sources behind 1 Ω
(the impedance `BPEN` already has) in place of the B-source whose branch the
seven aborts named, and the stress deck's C-infinity 10 ps `PROG_EN` edges.

**That change did not converge the deck either.** Run
`20270102-002948-461c815` put the changed deck through one fleet job (1927 s,
50 to 118 s a unit): 216 passed and 9 aborted with "timestep too small", 360
to 596 ns into the transient, so `fe_intact` still has no record. No abort
names the `VDDH` source any more. Seven name the branch of `ECSEL1`, the
linear source that holds the second column-select line at `VDDL`, and two an
unselected cell's `cap_nmos_03v3` branch of the intact copy: `typical` 27 °C
(1), `ss` −40 °C (1), `fs` −40 °C (1), 27 °C (1) and 125 °C (3), `sf` 125 °C
(2). None of the nine units is among the eight of the run before it. The
node ngspice names moves with the source model and the failing units move
with it, so the named branch is where the step collapses, not its cause; the
cause is not found. The deck is committed as that run used it, and it is an
unproven deck: the next run of `fe_intact` has to converge it first, and
nothing here shows that the linear `VDDH` sources are better than the
B-source they replaced.

The 216 units that passed are not evidence (no record, no manifest), and they
are not a sample of the matrix: the nine missing points are the ones the
solver failed at.

**What the collapse is (2027-01-02, local reproduction).** One of the nine
units, `fs / 125 C, VDD 3.30 V, VPP 9.65 V`, was run alone with the committed
deck (ngspice 47, 20 ps steps, 600 ns) and a dump of every node. It aborts the
same way (`timestep too small; time = 5.52e-07 s, timestep = 2.5e-23: trouble
with node "v.xc_in_1_2.xc1.vcurrmeasc_moscap#branch"`), and the dump shows
why. The circuit is quiet: the intact copy's `BD_DET` fell at 219 ns, the hold
timers discharge at 22 uV/ns, every step is the full 20 ps. What is not quiet
are the currents that flow only into a capacitance. From the `PROG_EN` edge on
each of them carries the trapezoidal ring, an alternating current that never
decays: 0.2 to 1 A in the floating unselected-column cells' `cap_nmos_03v3`
branches, 20 uA in the `READ_EN` source, 5 uA in the front ends' `VDD`
ammeters, while the voltages they belong to hold to 1 uV. A floating node has
no damping (gmin 1e-12 S against 0.2 fF is a 2 us time constant), so the
integrator's memory of the edge stays. At a steady step it is harmless: the
predictor forecasts an alternating sequence exactly. Then at 452.12 ns, for a
reason the dump cannot show (the rejected steps are not saved), the step is
cut, and the cut is what kills the run: a step-size change rescales the ring
currents by the whole of their amplitude, 0.17 A to 1.5 mA here, which is
1000 times their truncation tolerance. Every later attempt to grow the step
fails on them again, the step falls by 8 each try, and the run ends within
five steps. The branch ngspice names is where the step collapses, not its
cause; the cause is the ring, and it is met whenever a cut lands, at a
different point each run (552 ns here, 360 ns under klt, 273 ns under
`method=gear`).

**What was tried, on eleven units in all** (the reproduced unit, `typical /
125 C, VDD 2.97 V, VPP 9.85 V`, and nine others across the five bundles and
three temperatures):

| Change to `rshunt=1e13 itl4=100 abstol=1e-8` | Converged | The reproduced unit's intact copy | Local run |
|---|---|---|---|
| nothing (the committed deck) | no, 452 ns | first high 15.24 ns, last high 218.80 ns before the abort | 103 s |
| `method=gear` | no, 173 ns | | 63 s |
| `cshunt=1e-17` (10 aF) | 10 of 11; `typical / 125 C, VDD 2.97 V` aborted at 405 ns | 15.24 and 218.85 ns | 85 to 228 s |
| `cshunt=1e-15` (1 fF) | 2 of 2 | 15.70 and 223.17 ns | 124 s |
| `abstol=1e-6` | 2 of 2 | 16.83 and 204.15 ns | 72 s |
| `rshunt=1e9` (1 GOhm) | 8 of 8 local; on the fleet 5 of 112 units **aborted** (run `20270102-042214-5356cfa`, stopped) | 16.84 and 203.78 ns | 64 to 72 s |
| `rshunt=1e9 trtol=1e5` | 2 of 2, the full 20 ps step throughout | 16.84 and 203.78 ns | 108 s |
| `rshunt=1e13 trtol=1e4` | 2 of 2 | 16.84 and 204.10 ns | 106 s |
| `rshunt=1e9 trtol=1e5`, every copy its own ideal sources (the decks as committed) | 1 of 1 | 15.24 and 218.52 ns | 112 s |

**None of it ends the collapse on the fleet.** The `rshunt=1e9` settings
converge the local units, and the fleet loses units to the same message anyway, different
ones each time, mostly at -40 C:

| Fleet run of `fe_intact` | Options and deck | Units | Aborted | Where |
|---|---|---|---|---|
| `20270102-042214-5356cfa` | `rshunt=1e9`, shared select sources | 112 (stopped) | 5 | 330 to 450 ns; `fs / VDD 3.30 V` at all three temperatures, `ss / 27 C, VDD 3.63 V`; four name `ecsel1#branch`, one a moscap branch |
| `20270102-045807-016003e` | `rshunt=1e9 trtol=1e5`, shared select sources | 225 | 4 | 338 to 472 ns; `ff`, `fs` and `sf` at -40 C (three of the four); three name `ecsel1#branch`; 22,000 to 28,600 rows to the abort, so the step had been cut for a long stretch |
| `20270102-052306-eb7751f` | the same options, every copy its own ideal select, `VDDL`, `READ_EN` and `PROG_EN` sources | 113 (stopped) | 1 | 434 ns; `sf / -40 C, VDD 3.63 V, VPP 9.65 V`, on the 1 Mohm copy's own `ecsel1_r1m#branch`; 26,727 rows |

`trtol` showed that the truncation check is not the only thing cutting the
step: with it lifted the step still fell over thousands of steps before the
end, which is a Newton iteration that does not converge at a time point, on
the same currents. The branch named is the current into the `ls_hv06` input
gates of the selected column of one copy (the 1 Mohm copy when its sources
are its own), a current of about 1 uA that carries the ring and must settle
to 10 nA while the nodes that set it settle to millivolts. Against that,
`fe_mc`, one copy to a unit, was seen to abort on 0 of 4,500 fleet units
through the same 600 ns (run `20270102-042350-5356cfa`, submitted with
`rshunt=1e9` and the default trtol). That run is not published: no report or
manifest of it is in this repository, so the count is a note on convergence
and nothing about the detector is read from it. The decks are committed as the last run used them (`rshunt=1e9
itl4=100 abstol=1e-8 trtol=1e5`, a source per copy). Run to the end on the
reproduced unit, they read its first and last high at 15.2 and 219 ns, not the
16.8 and 204 ns of the same options with shared sources (next paragraph). 1 GOhm
to ground is 10 nA at the pin, the order of a junction leakage at 125 C, and
0.1 % against the front end's own 470 kohm to 2 Mohm impedances.

**What the next run of `fe_intact` should try.** One copy to a unit, the
structure that converges: four decks of one copy (`in`, 10 kohm, 81.7 kohm,
1 Mohm) over the same 225 points, 900 units, run and recorded apart, as
`fe_mc` is. Or find the trigger: dump every node of a fleet-aborting unit
under the fleet's own conditions (the -40 C `sf` and `fs` units abort on the
fleet and converge here), and read which node fails first.

**`fe_intact` is one copy to a unit (2027-01-02).** The deck holds one copy:
the intact cell with `RFLT_IN` across it, whose value is the parameter
`rflt`, which klt sweeps (`corners.params`, innermost under process, supplies
and temperature) over 1 TOhm, 10 kohm, 81.7 kohm and 1 Mohm: 900 units, one
copy to a unit, eight jobs. The teraohm is the intact copy, 10 pA at the pin
bound and a thousandth of rshunt, because a parameter cannot remove the
element. The copy takes `fe_mc`'s sources, supplies and `PROG_EN` step, so
the control is the pulse the breakdown deck sees; the two stacked linear
`VDDH` sources and the C-infinity edges went with the four copies. When the
reports are read, the four units of a point are joined under the four copy
prefixes (`model.rows_of_intact`), so the record's columns are those of the
four-copy deck; a unit that is missing or did not pass leaves its point short
and writes no record. One local probe, the reproduced unit (`fs / 125 C,
VDD 3.30 V, VPP 9.65 V`, its four units): all converge, 17.5 to 18.2 s each
against 64 to 72 s for the four-copy unit. First high 15.24 ns and last high
218.5 ns on the intact copy, the 15.2 and 219 ns its four-copy decks read
(the group `cshunt=1e-17` and the committed options share, above); 10 kohm
and 81.7 kohm high through the end, ballast drops 3.29 V and 0.63 V; 1 Mohm
last high at 226.6 ns, ballast drop 0.087 V at the end.
A probe is a diagnostic of the deck, not a result for the matrix: the record
is.

**The instants are solver-sensitive at the 10 % level; the verdicts are
not.** The reproduced unit's first and last high fall in two groups, and
convergence does not choose between them. `rshunt=1e9`, `abstol=1e-6` and
`trtol=1e4`, all with shared sources, read 16.8 and 204 ns. The run that
collapsed at 452 ns read 15.2 and 219 ns, and so do two that converge:
`cshunt=1e-17`, and the decks as committed. Which group is nearer the circuit's
own answer is not established. The blank
release (a 470 kohm timer) and the comparator's recovery from the line-charging
transient move by 1.6 and 15 ns between them. Every reading of these decks is
to be read with that spread: a difference under 10 % between two instants is
not a finding. What does not move: the intact cell asserts at every unit
under every setting, and its last high is over 200 ns after `PROG_EN` under
every setting, against the 30 ns target. This control is a statement about
the solver, not a result about the detector.

**`fe_mc`'s pulse is 500 ns, as `fe_intact`'s.** As first committed it was
200 ns. The intact cell's `BD_DET` is high from 16 to 31 ns after `PROG_EN`
until 204 to 369 ns after it (above), so the whole of a 200 ns pulse lies
inside that window: a high output in `fe_mc` would have separated nothing.
At 500 ns the intact copy read low at each of the eight units run locally under
rshunt 1e9 (its last high was 369 ns at the latest). That is not a result for
the matrix: `fe_mc`'s record calls a `BD_DET` still high at the pulse's end the
filament's only at a point where the intact cell of a complete `fe_intact` in
the same record is a measured low, at most 0.3 V through the last 50 ns, and
marks every other point ambiguous or without a control. Both decks read their
levels at 500 ns, where the stamps' window closes too. The record gives no
efficiency verdict: the deck stamps a first and a last high, not how long a
high lasts, so an output that is low at the end may still have met the 100 ns
minimum assertion of section 6.

**What `fe_mc`'s timing can show.** The deck stamps the ballast drop at or above
the nominal trip point (0.30 V) behind the rupture. The line's own charging
carries the drop through 0.30 V at 0.26 ns, so a drop can already be there at
the rupture; no crossing is then observed and the draw enters no crossing time.
A rise is timed only if the output was low at the crossing, and a crossing with
no rise in the 20 ns after it is a miss, unless the pulse ends first. An output
that was high between the rupture and the crossing, low at the crossing and high
again later is left untimed: no stamp holds that rise. These are
a proxy for the section 6 latency, not its verdict: the detector's own trip and
release differ by corner (record `20261227-163351-24e8de3`), and the deck stamps
neither. One local unit
(`typical / 27 C, VDD 3.30 V, VPP 9.65 V`, under `cshunt=1e-17`) shows what
the assumed model does: the rupture at 4.35 ns after `PROG_EN`, inside the
blind interval, the output rising at 23.3 ns with the blank release and
holding to 500 ns, the comparator tripped at the end, the ballast drop 3.57 V.

A rise behind a rupture is not by itself a response to it. The intact cell's
output rises too, on the line-charging transient, and a rupture before that
instant finds the same rise still to come. The record therefore compares each
rise with the intact cell's first high at the same point (`capture.rises_beside_intact`):
within two 20 ps steps of it the output rose when it would have risen with no
rupture, and the interval from the rupture is not the detector's delay.

208 units passed in both that run and the one before it. Between the B-source
and the linear sources, the first and last instants `BD_DET` reads high differ
by at most 0.033 ns, the output levels by at most 0.35 mV and the ballast drop
at the pulse's end by 10 µV, and no copy changes between asserting and never
asserting. On the units that converge the two source models read the same;
this is again a control from runs without a record, not a result about the
detector.

### Sizing on a full fleet

A fleet job runs eight units at a time and holds a 32 vCPU reservation of the
shared budget whatever its unit count. When the budget is full, a campaign
waits for admissions, not for simulation. Measured with the decks as
committed (`model.CAPTURE_UNIT_S`): `fe_idle` took 133 to 191 s a unit (mean
167 s) and its three 75-unit jobs 1593 to 1708 s. `fe_intact` took 50 to 118 s
a unit (mean 66 s) and its 225 units, then one job, 1927 s: inside the 3600 s
ceiling, but not by a factor of two. `fe_idle` therefore takes three jobs
(`model.FE_HOSTS`). `fe_intact`, one copy to a unit since 2027-01-02, is 900
units in eight jobs of at most 113: on the fleet (run
`20270102-100948-95a875c`) a unit took 9.2 to 17.0 s (mean 11.2 s), where the
four-copy unit took 66 s, and a job 149 to 209 s. `fe_mc`, also one copy, took
9.3 to 16.3 s (mean 11.5 s) a unit in the same run and 146 to 269 s a job. It
keeps eight jobs a request, at most three in flight (`model.CAPTURE_BATCH`), and a refused
shard is asked for again in eight further passes. A local unit of the four-copy
`fe_intact` under rshunt 1e9 took 64 to 72 s single-threaded against 85 to
228 s under rshunt 1e13 with the ring cutting its steps.

### Capture records

| Deck | Record | What it has |
|---|---|---|
| `fe_idle` | [`20270102-013254-ee2da30`](records/20270102-013254-ee2da30.md), which adds the run conditions to [`20270101-235009-36f8414`](records/20270101-235009-36f8414.md) from the same published run and changes no reading | 225 of 225 units, every reading, no engine diagnostic. **0 asserted detects over 1800 cases** (225 PVT points and pad voltages by 8 pad waveforms: the DC level, and ramps of 10 ps to 5 ns); the largest `BD_DET` in any case is 3.0 µV against the 0.3 V low level. No exception to list. |
| `fe_intact` | [`20270102-125945-354c42a`](records/20270102-125945-354c42a.md), with `fe_mc`; it corrects the findings of [`20270102-100948-95a875c`](records/20270102-100948-95a875c.md) from the same published run and changes no reading | 900 of 900 units (one copy to a unit, joined by point into 225 lines), every reading, no engine diagnostic, no abort. **False detect on the intact cell at 225 of 225 points**: first high 15.18 to 34.58 ns after `PROG_EN` (fs 15.18 to 18.94, ff 16.80 to 20.96, typical 20.96 to 26.08, ss 25.18 to 31.24, sf 27.92 to 34.58 ns), last high 202.9 to 378.1 ns (4.06 to 7.56 `clk`), against the 30 ns blind-interval target. The intact cell is a measured low at the pulse's end at 225 of 225 points. 10 kohm and 81.7 kohm across the cell assert and stay high through the last 50 ns at 225 of 225 (ballast drops 3.24 to 4.99 V and 0.62 to 1.16 V); 1 Mohm asserts on 225 of 225 and is never high through the last 50 ns (0.085 to 0.139 V, under the trip point's lower limit). |
| `fe_mc` | [`20270102-125945-354c42a`](records/20270102-125945-354c42a.md), with `fe_intact` (corrects [`20270102-100948-95a875c`](records/20270102-100948-95a875c.md)) | 4,500 of 4,500 draws, every reading, no engine diagnostic, no abort. Every draw ruptures inside the pulse (2.8 to 7.6 ns after `PROG_EN`), every one is high at the pulse's end beside a low intact control, none is high before the rupture; the ballast drop is already at the nominal trip point at the rupture in all 4,500, so no crossing is observed and the proxy latency is not exercised. **No rise delay caused by a breakdown is measured**: every one of the 4,500 rises comes at the intact cell's own first high at the same point (largest difference 0.018 ns). The rupture-to-rise interval, 9.9 to 29.8 ns, is that turn-on less the instant of the rupture, not a response time. Only the level at the pulse's end, beside the low intact control, separates the filament from the transient. No efficiency verdict (the deck stamps no duration); the section 6 timing bounds are not evaluated. |

**How the evidence of `20270102-100948-95a875c` was stored.** The submitting
client's run directory stayed on another host without a manifest. On 2027-01-02
each of the run's 48 fleet jobs was collected again by its job id
(`klt sim --attach`), and no simulation was run. Rendered from those reports,
the record and the netlist snapshot are the committed ones byte for byte. The
manifest stores the reports joined over each request's eight jobs, the
requests and bodies, and one archive a job with every file klt collected,
under its corner directory: an archive a job, not an object a corner file,
unlike the other runs here. `run-provenance.json` states this under
`recollected`.

The `fe_idle` result is a statement about a de-asserted `PROG_EN` only, and
about ramps of 10 ps to 5 ns only: a supply's own slower start-up is not
simulated. Like every number here it is a schematic simulation.

## Results so far

The corrected record covers both decks and all 450 simulated units. Each unit has
all 1,040 requested readings and none carries an engine diagnostic. The record
reuses the original fleet reports and netlist snapshot.
[Corrected record](records/20261206-200123-88ec26f.md)

| question, as filed in the issue | reading, as wired (`sig_bl`) | PL-driven (`sig_pl`) |
|---|---|---|
| which observables separate an intact cell from a broken-down one at every corner and quantile | all six: `V(RB_TOP)`, `V(BL)`, the switch drop, the ballast drop and the leg current in both branches, 225 of 225 units each, over 9.50 .. 9.85 V and z = -3 .. +3 | all six |
| which admit one common threshold over the whole pad ladder | five: `V(BL)` by 0.231 V at the worst case (intact at or above 9.500 V, formed at or below 9.269 V), the switch drop by 0.0222 V, the ballast drop by 0.5232 V, and the leg current by 87 uA against an intact 3.9 nA at most on the VPP feed (2.2e4x) and 0.49 nA in the BL branch (1.8e5x) | the same five |
| which do not | `V(RB_TOP)`: it follows the pad, 9.500 V intact at a 9.50 V pad against 9.827 V formed at 9.85 V and z = +3. Each pad voltage separates on its own, by 0.022 V | the same |
| first sample after `PROG_EN` from which each fixed settled midpoint classifies every corner, draw and pad voltage through 50 ns | both leg currents and both voltage drops from 8 ns, `V(BL)` from 10 ns. `V(RB_TOP)` has no common threshold | both leg currents from 6 ns, both voltage drops from 8 ns, `V(BL)` from 10 ns. `V(RB_TOP)` has no common threshold |
| the intact cell through the `PROG_EN` edge | `RB_TOP` settles 2 .. 4 ns after `PROG_EN` and the switched line 6 .. 10 ns after it; the line's charging transient reaches 7.17 V across the switch, 5.97 V across the ballast, 1.7 mA in the VPP feed and 0.9 mA in the BL branch, on the formed side of every threshold until it decays | the same |

What the numbers say:

- **Every worst case is the +3-sigma draw** (81.7 kohm, the highest filament
  resistance of the assumed distribution), at the lowest pad voltage or the
  slowest corner: the binding formed readings are 87 uA (ss/125C) and a
  0.52 V ballast drop (fs/125C), both at the 9.50 V pad. The -3-sigma draw,
  1.22 kohm, draws up to 0.73 mA and sags the line to 4.02 V.
- **The ballast is the largest voltage signal and the current the largest
  ratio.** The formed ballast drop is 0.52 V at the worst case against an
  intact 0 V; the formed `V(BL)` is 0.23 V below the lowest intact line at the
  worst case, because the intact line follows the pad and the comparison spans
  the ladder. The formed current is 2.2e4x the intact VPP feed and 1.8e5x the
  intact BL branch.
- **Line charging delays fixed-threshold detection.** Across the pad ladder,
  the as-wired BL-branch midpoint of 43.26405 µA classifies every sampled
  state from 8 ns through 50 ns. The 9.384615 V `V(BL)` midpoint does so
  from 10 ns. Section 2 of the record gives each pad's midpoint and onset.
- **`V(RB_TOP)` needs a pad-referenced threshold.** It moves only by the
  switch's own drop, 0.022 V at the worst case, on top of the pad voltage; it
  separates within a pad voltage but not across the 9.50 .. 9.85 V ladder.
- **The VPP feed carries a larger edge transient than the BL branch** (1.7 mA
  against 0.9 mA at the peak; the level shifter's pull-up current is in the
  feed), and its intact floor at hot corners is the higher as wired (3.9 nA
  against 0.49 nA at 125 C): the BL branch is the cleaner of the two current
  readings.

**Reading.** Six of the six observables separate an intact cell from a broken-down one at every corner and quantile by the deadline; five of them admit one common threshold over the whole 9.50 .. 9.85 V pad ladder; `V(RB_TOP)` does not, because it follows the pad.

The PL-driven deck is a comparison, labeled apart in every table: the bench
puts the leg's output on `PLG_I` and holds `BLG_I` at 0 V. The settled separation verdicts agree for the two orientations. Its intact floor of the two currents is the higher at hot corners (43 nA at most on the VPP feed against 3.9 nA as wired), so its formed-to-intact ratios are the lower (2.3e3x and 2.5e3x). That floor is the stock cell's own leakage under the reversed cell voltage, read through the leg, not a property of the leg.

## Device under test

- `design/netlists/{leg_interlock,program_leg,ls_hv06,pg_n06}.spice` around
  the nine cells of `layout/array_3x3/reference.spice` (the array and its
  selectors at the drawn geometry): the committed path, at schematic level.
  Site (1,1), a `Gmin` leaf, is selected and wrapped by
  `design/breakdown/cell_candidates_bd.spice`; the other eight cells are the
  stock model.
- `design/breakdown/{af_breakdown,breakdown_params}.spice`: the element and
  its parameter file, read, not edited.

A redrawn leaf or a changed leg changes every deck;
`tests/test_breakdown_detect.py` pins what each deck wraps.

## Benches

Every deck is a circuit body submitted as a `klt sim` request (`backend:
batch`, the standing capacity wait); klt emits the corner's `.lib` cards, the
analysis and the measurements. The decks use `.meas` cards, DC-source supply
sweeps and process bundles only: no `.param` axis, no Monte Carlo.

| Deck | Stimulus | Measures |
|---|---|---|
| `sig_bl` | the committed path as wired: the pad a DC source at `VPP` 9.50 .. 9.85 V, `PROG_EN` an ideal 10 ps step, `VDD` 2.97 .. 3.63 V, `VDDH_I = VDD + VPP` (the `ride` drive), `READ_EN` low, the leg's output on `BLG_I`; eight copies of the whole path to a unit: the intact copy (`bden=1 prog=0 dyn=0`) and one formed copy per filament draw `z` = -3 .. +3 (`bden=1 prog=1 dyn=0`) | per copy: `V(RB_TOP)`, `V(BL)`, the switch drop, the ballast drop, the leg current in its VPP feed (`i(vamm)`) and in its BL branch (`i(vleg)`), before the pulse, at 16 instants through the 50 ns after `PROG_EN`, and over the edge window (0 .. 10 ns) and the settled window (40 .. 50 ns); the selected cell's `CN` and driven-side terminal at the deadline |
| `sig_pl` | the same with the leg's output on `PLG_I` and `BLG_I` at 0 V: the PL-driven comparison | the same |

The pad is a DC level and `PROG_EN` an ideal step, as in the reference `pad`
decks (`sim/run3-pad-source-cell/`); the step is 100 ns into every deck, so
the supplies settle under `uic`. The observation window is one 20 MHz clock,
the shortest SPI pulse.

A current is never a point reading: ngspice's trapezoidal rule rings a source
current at the timestep (alternating sign; up to about 9 uA on the VPP feed
in the settled state here), so every current reading at an instant is the
mean over the 0.5 ns ending there and the settled current the mean over the
settled window. A voltage is read at the instant. The currents' minimum and
maximum over the settled window are kept too: they show the ring.

## Assumptions (repeated in every record)

- The filament is a fixed draw of the assumed log-normal, `rf = bd_rf_med *
  exp(bd_rf_sig * z)`: 1.22, 2.47, 4.97, 10, 20.1, 40.6 and 81.7 kohm at
  `z` = -3 .. +3, the two 3-sigma draws and the median among them. No copy
  integrates damage (`dyn=0`): the intact copy's element is inert and each
  formed copy is forced formed from t = 0. This is the signature of the two
  states, not of the breakdown event or its timing.
- `VDDH_I` rides on the pad (`VDD + VPP`), the drive that reaches the cell
  (`sim/demo-legs-post-layout/`'s `ride`). The PL-driven deck is a bench
  swap of the leg's output under that drive; it is not the reference record's
  static-WL PL cell bench: the committed PL pass gate takes its gate from
  the same WL as the access device, so a static 3.3 V WL cannot pass the
  leg's voltage through it.
- A 100 fF qualification shunt stands on each copy's switched line, a
  place-holder and not an extraction. The signature decks use the reference
  `pad` decks' gmin of 1e-13 S. The front-end solver settings are listed above.
- Process corners only, the five MOS/moscap/resistor bundles of the
  reference `pad` decks, at -40 / 27 / 125 C on every deck.
- The pad ladder is a stimulus range inside the 9.85 V pin bound
  (`spec/run3-bench-plan.md` section 12), not an operating point.

## Limits of these decks

- Schematic level: the legs' extracted wiring and the sequencer's real
  timing are not in them.
- The unselected cells carry no breakdown element: same-row neighbour
  disturb is not measured here.
- The model has no temperature or process dependence of the breakdown
  statistics, and the filament draw does not depend on the programming
  current.
- The sample grid (0.5 ns at the edge, 1 ns to 6 ns, then coarser to the
  deadline), not the simulator's step, bounds every time the record quotes.

## Running

```
python3 sim/breakdown-detect/run_experiment.py --check-env
python3 sim/breakdown-detect/run_experiment.py --probe DECK [--corner PROCESS:TEMP] [--point N]   # ONE unit locally, records nothing
python3 sim/breakdown-detect/run_experiment.py [--only DECK,...] [--note TEXT]        # batch fleet, all five decks by default
python3 sim/breakdown-detect/run_experiment.py --resume RECORD_ID
python3 sim/breakdown-detect/run_experiment.py --render RECORD_ID   # then --publish RECORD_ID
python3 sim/breakdown-detect/run_experiment.py --correct PUBLISHED_RECORD_ID
```

Default mode submits every deck to the Spot fleet and never falls back to a
local grid. The record is written once the reports are on disk and the run is
then stored in the evidence store: `manifests/artifacts/breakdown-detect-<id>.manifest.json`
is the committed index and the store holds the only copy. A deck with a unit
that did not converge is refused: the record is not written. `--defer`
returns once the reports are on disk, for a run whose record is to be
checked first (`--render` writes the record, `--publish` stores the run).
For a published run, `--correct` fetches the provenance and the saved deck
reports named in the manifest, checks the run's DUT hashes against the
checkout and frozen snapshot, and writes a new record that cites the source.
Resume also verifies the input hashes before staging a deck. Rendering
requires one passing unit at each expected coordinate and a finite value for
each requested measurement. The driver runs on the shared deck-runner
lifecycle (`sim/harness/deck_runner.py`), which every check above lives in.

## Layout

```
sim/breakdown-detect/
  model.py              library: bench constants, the observables, the settling and separation rules, saved-report loaders
  benches.py            library: deck and `klt sim` request builders, the netlist snapshot
  render.py             library: the record renderer
  run_experiment.py     CLI driver (stdlib only)
  netlist-snapshots/    frozen DUT sources per record
  records/              append-only summaries
```

`model.py`, `benches.py` and `render.py` import one-way (model first) and are
loaded by `run_experiment.py` through `harness.modload.load_module` under
fixed `sys.modules` names. `model.py` imports `sim/run3-pad-source-cell` as a
library (the drawn geometry, the `pad` decks' PVT matrix and timing, the
filament quantiles), so those are identical by construction. Offline tests:
`tests/test_breakdown_detect.py`.
