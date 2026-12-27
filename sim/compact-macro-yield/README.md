# Compact macro programming-yield bench

[Bias decision record](../../spec/compact-macro-bias-decision.md) (PROPOSED, not ratified) ·
[Organization record](../../spec/compact-macro-decision.md) ·
[Record](records/20261227-143057-b5fac88.md) ·
[Generator](run_experiment.py) · [Arithmetic](model.py) · [Reducer](record.py)

The bench asks how the per-cell probability that the addressed cell's oxide
initiates breakdown rises with the command width, at `VPP` 8.09, 8.49 and
8.75 V, for the [proposed compact bias](../compact-macro-bias/README.md). It
holds the #925 bench's circuit, reduced array model and line voltages, keeps
its pulse up for the protocol's first-pulse maximum of 1 s and reads the
addressed cell's oxide voltage and the damage the assumed oxide model
accumulates, at command widths from the accepted edge. It forces the filament
states like its parent. Every probability is arithmetic on the assumed
constants of `design/breakdown/breakdown_params.spice`; nothing here measures
a yield, and nothing here relaxes the bias scheme, the constants or the spec.

> **Every figure is conditional on ASSUMED breakdown statistics.** Only the
> oxide thickness is `literature`; the kinetics, the Weibull shape and the
> filament distribution are `assumed`; nothing is `measured`. These are not a
> prediction of silicon. Each record opens with a banner saying so.

## Results

Record [`20261227-143057-b5fac88`](records/20261227-143057-b5fac88.md) is
complete for the four damage benches (180 of 180 corners each); the `model`
bench measured 179 of 180, its ss 125 °C 3.6/8.75 V corner stopping with a
timestep error, and keeps that corner in its denominator. All figures are
**conditional on the assumed breakdown statistics** (banner above), and are
the worst corner of each pin unless stated:

| Model, β = 1.5 | 8.09 V | 8.49 V | 8.75 V |
|---|---|---|---|
| Committed E0, committed γ | 57.7 % at 1 µs intact, 0.02 % with 21 formed peers; 99.99 % between 2 and 5 µs | 99.99 % at 1 µs intact; 2.5 % with formed peers, 99.99 % between 1 and 2 µs | 99.99 % at 1 µs intact; 42 % with formed peers, 99.99 % between 1 and 2 µs |
| `E0` + 2 MV/cm, intact peers | 99.99 % at 2.54 s; at γ = 4 only 96 % by 100 s | 99.99 % between 50 and 100 ms | 99.99 % between 5 and 10 ms |
| Variant B, intact peers | 12.6 % by 100 s; its constant-field 99.99 % point is 27.8 min, beyond the interface | 99.99 % at 53 s | 99.99 % at 5.63 s |

A figure "at" a time beyond 999 ms is solved on the settled-rate extension,
not a simulated pulse.

- **The limiter of the 1 µs pulse is the settling, not the ballast.** At DC
  the oxide is within 130 µV of the pin with intact peers and 330 µV with 21
  formed peers. At 1 µs the formed-peer slow corners are still 0.475 V below
  it (ss, −40 °C, 3.0/8.75 V) and reach it by 10 µs; each 0.1 V of that costs
  a factor of 2.37 in time.
- **The width axis is set by the assumed E0.** Committed, the worst corner of
  every pin, in both peer states, has reached the modelled 99.99 % per-cell
  initiation by 5 µs. That is a probability threshold, not every cell: at
  8.09 V with formed peers a cell of the ss, −40 °C, 3.0 V corner still fails
  to initiate at 5 µs with a probability of about 1.9 × 10⁻⁶. Two MV/cm
  higher, 8.09 V needs seconds; variant B needs minutes at 8.09 V, beyond the 100 s interface.
- **Monte Carlo against the model.** Over the 35 cells (both peer states)
  where the pooled mean lies between 2 % and 98 %, the frequency differs from
  the model by at most 0.002. Beyond that band the tail figures are the
  model's: 60,000 zero-failure trials bound a lower limit at 99.9936 %, and
  99.99 % needs about 38,400 per cell.
- **Initiation against completion.** The `model` bench shows the plate
  landing at 0.14 to 3.9 V after the event with the filament at 32 to 99 µA,
  set by the ballast; the whole macro's `VPP` current rises from 39 to 81 µA
  before to 71 to 180 µA after. No compliance limit is modelled.
- **Reference quantiles.** At 8.09 V the 99.99 % points are 2.58 µs, 2.54 s
  and 27.8 min (nominal, `E0` + 2, variant B) at the committed `bd_gam`,
  correcting the issue's table, which was computed at γ of about 3.

## Method

One transient per corner gives the whole curve of that corner. The damage
only grows, and a cell of quantile `tq` initiates when the median instance's
damage reaches `tq`, so the damage read at width `w` is every cell's
initiation threshold at that width: `P(initiate by w) = 1 − 2^(−D(w)^β)`,
the disturb bench's conversion. The Monte Carlo draws `tq` per cell and
compares; it is a check of that bookkeeping where it can resolve, not the
source of the tail figures.

| Bench | State | Transient | What it is for |
|---|---|---|---|
| `intact` | peers intact, cell never forms | 1 s, 1 ms solver step | the first pulse on a word: damage to 1 s |
| `peers` | 21 peers formed, cell never forms | 1 s, 1 ms step | a later pulse on a word whose other bits have taken |
| `intact_fine`, `peers_fine` | the same two states | 210 µs, 10 ns step | the settling, which the 1 ms step under-resolves |
| `model` | peers intact, cell forms when its damage reaches 1 | 1 s, 1 ms step | what follows initiation: the plate collapses, the filament current |

The record stitches each corner: the curve to 200 µs from the fine bench,
then the long bench's growth from there (the long bench's own damage at 200 µs
is replaced by the fine bench's, and the difference is carried through). The
long benches grow at the settled rate from about 10 µs on, which is checked
in the record, so the stitch loses nothing. From 1 s to 10 s and 100 s the
damage is extended at the settled oxide voltage's rate. The two benches side
by side over the first 200 µs are the time-resolution check.

Under the committed γ, a change of E0 is a scale of the integral
(`exp(−γ ΔE0)`), so `E0` + 2 MV/cm and variant B need no further simulation.
Under γ = 3.27 or 4 the integral is rebuilt from the oxide voltage samples
by log-linear interpolation of the rate and compared with the deck's
integrator at the committed γ. Variant B is re-anchored at each γ, as #922's
figures are.

The widths are counted from the start of the select edge, 7 µs into the run,
which stands for the accepted `PROG` edge; the driver's delay from that edge
to select is #932's and is not modelled. The last sample is 1 ms before
select falls and stands for 1 s. The address line `A` and `B` are taken as
stable throughout; the bias is the parent's.

## Grid

Each bench crosses typical, ff, ss, fs and sf at −40, 27, 85 and 125 °C with
the nine zipped VDD/VPP pairs 3.0, 3.3 and 3.6 V against 8.09, 8.49 and
8.75 V: 180 corners. Incomplete and missing corners stay in the record's
denominators and are named there.

## Reproduce

Use the [pinned gf180mcuD installation](../harness/pdk.py) and `klt`. From
the repository root, on a batch worker with its launcher configured, run

```sh
python3 -I sim/compact-macro-yield/run_experiment.py
python3 -I sim/compact-macro-yield/record.py "$ID" --publish
```

Set `ID` to the run ID printed by the first command. The driver sends one
request per bench and process, each with `--backend batch --wait-for-capacity
600`, four at a time, and resubmits a refused one with backoff until its
submit budget (90 minutes by default) is spent. The reducer verifies the
three drivers and `breakdown_params.spice` against the run's provenance,
regenerates every deck and request, checks the reported netlist hashes,
counts a batch job's corners only when every worker's PDK stamp matches the
submitter's, stores the raw files through the configured artifact broker and
writes the record once, with its
[manifest](../../manifests/artifacts/README.md). If the upload fails it
writes nothing and exits nonzero: run the same command again. If the run was
stored but the record was not written, the same command rebuilds the record
from the stored files. Without `--publish` it prints a preview.

To check a published record without writing anything under `records/` or the
artifact store, run

```sh
python3 -I sim/compact-macro-yield/record.py "$ID" --replay
```

It restores the raw files from the record's manifest into `.work/$ID` if they
are not there (this needs the artifact broker), re-renders the report, prints
it and exits nonzero if it differs from the committed record's body. The
drivers and `breakdown_params.spice` must still match the run's provenance.

The record tabulates each pin's worst and mean corner. To get every single
corner's curve from the same inputs, run

```sh
python3 -I sim/compact-macro-yield/record.py "$ID" --corners > corners.csv
```

It writes one CSV row per peer state, E0 case, β, γ, corner and tabulated
width: the damage, the per-cell initiation probability (a fraction, not per
cent) and the Monte Carlo successes and trials. It restores the raw files like
`--replay` and writes nothing else.

The driver only submits. A single corner may be run locally with
`klt sim --backend local`; a shared worker never runs the grid.

Run the offline checks with
`python3 -I -m unittest discover -s tests -p test_compact_macro_yield.py`.

## Model limits

- The breakdown constants are assumed and shared by every cell, without
  temperature or process dependence. Process, temperature and VDD enter only
  through the circuit: the settling and the settled oxide voltage.
- Device mismatch of the stock models is not sampled. The Monte Carlo draws
  the per-cell breakdown quantile only.
- The oxide capacitor is ideal (1.232 fF): no oxide leakage, no defect
  population, no area. The model area is the 1 µm² default.
- The reduced array model, the ideal CAS capacitors, the plate shunt and the
  well areas are the parent's assumptions.
- The γ = 3.27 and 4 curves are reconstructions validated at the committed γ
  only. That check does not bound their error at another γ. A spot check made
  in review of this record, outside its data (ss, −40 °C, 3.0/8.09 V, formed
  peers, 2.5 ns maximum step, the γ = 4 rate integrated directly), put the
  sampled reconstruction 19.8 % low in damage at 1 µs and 26.1 % low at
  1.5 µs. Treat γ = 3.27 and 4 figures that depend on the first few
  microseconds as indicative. The 10 s and 100 s points are extensions, not
  simulated pulses.
- Completion is shown for the committed E0 only, and no compliance current
  is modelled. Sense margin is #928's; disturb is #927's.
