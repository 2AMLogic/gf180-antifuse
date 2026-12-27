# Compact macro disturb bench

[Bias decision record](../../spec/compact-macro-bias-decision.md) (PROPOSED, not ratified) ·
[Organization record](../../spec/compact-macro-decision.md) ·
[Record](records/20261227-115531-1406cf1.md) ·
[DC record](records/20261227-115817-1406cf1.md) ·
[Generator](run_experiment.py) · [Reducer](record.py)

The bench asks what an unselected cell's oxide sees during a programming
pulse of the [proposed compact bias](../compact-macro-bias/README.md), for
how long, and how much damage the assumed oxide model accumulates over a
programming session. It holds the #925 bench's circuit, reduced array model
and line voltages, stretches its pulse to 1 s and integrates damage in the
deck. It forces the filament states like its parent. Every disturb
probability is arithmetic on the assumed constants of
`design/breakdown/breakdown_params.spice`; nothing here measures a disturb
rate, and nothing here relaxes the bias scheme, the constants or the spec.

## Records

Two records carry the current circuit. Each is complete for what it holds and
names every corner it does not; the fleet's shared vCPU budget and the time
limit of the run left the rest unsent.

| Record | Holds |
|---|---|
| [`20261227-115531-1406cf1`](records/20261227-115531-1406cf1.md) | `p176_intact` 60/60, `p176_model` 60/60, `p176_formed` 46/60, `p128_intact` 48/60; `p128_model` and `p128_formed` not measured |
| [`20261227-115817-1406cf1`](records/20261227-115817-1406cf1.md) | `dc` 106/240, `dc_g12` 105/240 paired with stock, `dc_l10` 50/240 paired with stock; `dc_g14`, `dc_a14`, `dc_l100` and the transient gmin variants not measured |

Not established: the 64 × 128 array with a bit that forms, the effect of
solver tolerance, of junction leakage ×100 and of gmin on the transient.
Paired DC results cover only the corners counted above. A later run needs
`--benches p128_model p128_formed p176_formed p128_intact p176_intact p176_intact_g12 p176_intact_g14 dc dc_g14 dc_a14 dc_l10 dc_l100`.

The three earlier records
([092729](records/20261227-092729-a41fee0.md),
[102555](records/20261227-102555-a41fee0.md),
[103607](records/20261227-103607-a41fee0.md)) are **superseded** and kept as
append-only evidence. Their circuit left a filament across the off-row
witnesses, added one load to the selected word and started the damage
integrators above zero, so their class, dose and probability figures should
not be used.

## Classes and organizations

Each observed class is one intact cell with its own oxide capacitor and a
damage integrator. It sees its class's word line, bit line and plate voltages
through unity-gain copies, so it adds no load to the parent's lines and the
selected word keeps exactly 21 or 127 peers. In `formed` the same-word
witness instead sits on the lines themselves as one of those peers, with one
fewer formed:

| Class | Shares with the addressed bit | Lines during the pulse |
|---|---|---|
| Same word | plate line and word line | plate at `VPP`, word line at the follower's level, bit line at the inhibit divider |
| Same column | the addressed bit line | plate clamped, word line low, bit line sunk |
| Other rows on inhibited columns | a column group | plate clamped, word line low, bit line at the divider |
| Other column groups | nothing | all low |

The same-word class is the one the bias record hands to #927. It is 21 cells
in the macro's 64 × 176 organization (a 22-bit word) and 127 in requirement
3's 64 × 128 array, whose row lines 128 cells share. The 64 × 128 decks copy
the parent's peer 126 times instead of 20 and scale each plate line's own
capacitance with the cell count (100 fF per 22 cells, assumed); every driver
and the other classes are the macro's.

## States

| State | Peers | Addressed bit | What it stands for |
|---|---|---|---|
| `intact` | intact | never forms | the pulse that does not take: the plate stays up and the whole pulse is exposure; also the start of every pulse |
| `model` | intact | forms when its own damage reaches 1 | a bit that takes under the same assumed model; the plate collapses after it |
| `formed` | all formed | forms over 10 ns at 9 µs, as in the parent's pulse bench | the last pulses of a word, with an intact cell observed beside the formed peers |

In `model` the bit carries `af_breakdown`'s damage integral with its
completion term, driven by the median instance (`tq` = 1), and a filament of
the parent's −3σ value. The state ramps over one unit of damage rather than
the element's `bd_num_dw`, so the event is no stiffer than the parent's
10 ns ramp; a PWL flag keeps the completion term out of the operating point.
The fallback the bit needs with the parent's ramp does not finish with
formed peers, which is why `formed` keeps the parent's timing.

## Grid

The transient benches cross typical, ff, ss, fs, sf at −40, 27, 85 and
125 °C with three zipped supply pairs, VDD/VPP 3.0/8.75, 3.3/8.5 and
3.6/8.09 V: 60 corners each. The lowest VDD puts the word line lowest and the
top of the `VPP` range puts the plate highest, which is the worst pairing for
an unselected oxide at each supply. The DC benches keep the parent's grid of
240 corners. Incomplete and missing corners stay in the record's
denominators and are named there.

| Bench | Change |
|---|---|
| `p176_intact`, `p176_model`, `p176_formed` | the macro's organization, each state |
| `p128_intact`, `p128_model`, `p128_formed` | the 64 × 128 array, each state |
| `p176_intact_g12`, `p176_intact_g14` | `p176_intact` with gmin 10⁻¹² and 10⁻¹⁴ S |
| `dc` | the parent's DC sweep at its two states, intact and formed peers |
| `dc_g12`, `dc_g14` | gmin 10⁻¹² and 10⁻¹⁴ S |
| `dc_a14` | abstol 10⁻¹⁴ A |
| `dc_l10`, `dc_l100` | the access device's junction leakage ×10 and ×100 |

The leakage variants copy the PDK's `nfet_10v0_asym` subcircuit and core
model at run time under new names and multiply the core's six junction
leakage parameters (`jsd`, `jss`, `jswd`, `jswgd`, `jswgs`, `jsws`) on the
peers and the observed cells. Nothing else in the card changes; its
temperature laws stay the PDK's.

## Measurements

Oxide voltage is `|plate − CN|` of the observed cell, as a behavioural
probe. Damage is the E-model rate of the median instance,
`exp(min(γ(E − E_bd), x_max))/t_ref` with `E = V_ox/t_ox`, integrated on a
1 F capacitor from 1 to 2 ns after the start of the run (the rate is gated off
in the operating point, so the integrator starts at zero); it has the parent's 10¹⁵ Ω DC path
and so no decay on any simulated time scale. The DC benches carry the oxide
probes only: a source equal to the exponential of a floating node's voltage
makes the DC operating point fall back to the solver's transient one, and the
record forms the DC rate from the oxide voltage. Both are read with `FIND` at
7.2, 7.3, 7.4, 7.5, 7.6, 7.8, 8, 9, 10, 15, 20, 30, 50, 70, 100, 200 and
500 µs, 1, 2, 5, 10, 20, 50, 100, 200 and 500 ms, and 1.5 ms before select falls, the end of the pulse.
The 8 µs sample is 0.8 µs after select is fully on, the parent's 1 µs
figure. The plate, word line, inhibit and addressed bit lines and the CN of
every observed cell are read at 8 µs and at the end.

A cell with quantile `tq` breaks down when the damage reaches `tq`, and
`tq` is Weibull with shape `bd_beta` and median 1, so the disturb
probability at damage `D` is `1 − 2^(−D^β)`: 0.5 at `D` = 1, 2.2 % at 0.1
and 6.9 × 10⁻⁴ at 0.01. The record sums the damage over the pulses that
reach a cell of each class, with the session of section 2.5 of the
organization record, and converts.

## Reproduce

Use the [pinned gf180mcuD installation](../harness/pdk.py) and `klt`. From
the repository root, on a batch worker with its launcher configured, run

```sh
python3 -I sim/compact-macro-disturb/run_experiment.py
python3 -I sim/compact-macro-disturb/record.py "$ID" --publish
```

Set `ID` to the run ID printed by the first command. The driver sends one
request per bench and process, each with `--backend batch --wait-for-capacity
600`, four at a time, and resubmits a refused one with backoff until 90
minutes after the run began. The reducer verifies the drivers, regenerates
every deck and request, checks the reported netlist hashes, counts a batch
job's corners only when every worker's PDK stamp matches the submitter's,
stores the raw files through the configured artifact broker and writes the
record once. If the upload fails it still writes the record, ending in a
"Raw files not stored" footer in place of the object table, and exits nonzero.
A reducer that is killed during the upload writes nothing. Without `--publish`
it prints a preview.

Record `20261227-115531-1406cf1` was not produced that way. Its upload did not
finish within the session, at a time when the reducer wrote no record without a
stored upload, and its "Raw files not stored" footer was added by hand. That
footer is not reducer output. The run has no manifest, so its deck and report
hashes cannot be checked against stored files.

The driver only submits. A single corner may be run locally with
`klt sim --backend local`; a shared worker never runs the grid.

Run the offline checks with
`python3 -I -m unittest discover -s tests -p test_compact_macro_disturb.py`.

## Model limits

- The breakdown constants are assumed, shared by all candidates and without
  temperature or process dependence (`design/breakdown/README.md`). The
  leakage is the PDK's; the floating CN has no measured leakage path.
- The oxide capacitor is ideal: no oxide leakage, no defect population, no
  area. The integrator has no stochastic draws; the probability comes from
  the Weibull conversion above.
- The reduced array model, the ideal CAS capacitors, the plate shunt and the
  well areas are the parent's assumptions. The line capacitance of the
  64 × 128 array is scaled from the macro's and is assumed.
