# Compact macro bias bench

[Decision record](../../spec/compact-macro-bias-decision.md) ·
[Record](records/20261226-154523-aacd2bb.md) ·
[Superseded record](records/20261226-053139-e7c79a2.md) ·
[Generator](run_experiment.py)

The bench asks what voltages the surviving devices see, what the pump
supplies and how far the intact oxide sits below the pin voltage. It forces
the filament states. It cannot establish formation probability, safe
injection current, disturb or read margin.

The record is the first batch run of the current circuit. The superseded
record predates the 1 kΩ/sq resistors, the 6 V cascode and the follower
source resistor in the current generator. It does not describe the current
circuit.

The generator now also puts 30 pF from VPP to the CAS tap and 10 pF from CAS
to VSS, and grades the n-well to substrate junctions of the high-side wells.
The offline tests include simulated corners of the pre-select rail ramp and of
supply loss with intact peers, formed peers and a formed addressed bit
(`lossbs`). They are skipped where klt, ngspice or gf180mcuD is missing.
The driver runs ngspice with one thread.

## Reproduce

Use the [pinned gf180mcuD installation](../harness/pdk.py) and `klt`.
From the repository root, on a batch worker with its launcher configured, run

```sh
python3 -I sim/compact-macro-bias/run_experiment.py
python3 -I sim/compact-macro-bias/record.py "$ID" --publish
```

Set `ID` to the run ID printed by the first command. It sends 30 requests, each with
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
broker and writes a new Markdown record. It refuses changed inputs. Use a
new ID for a correction. Without `--publish` it prints the record as a
preview and writes no record, so the same ID can still be published.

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
| `loss`, `lossf`, `lossb`, `lossbs` | Same logic with intact cells on the shared lines (`loss`), with 21 formed peers (`lossf`), and with the addressed bit formed as well (`lossb`, repeated as `lossbs` with one model change, below). VPP starts at zero, rises at 7.25–7.75 µs and falls at 10–10.5 µs inside the request. | Out-of-range request and rail loss under bias. The fast edge is a forced voltage stress, independent of pump drive strength. |

Every transient bench raises and drops word select in 200 ns, the fastest
edge the draft assumes.

### The formed-bit supply loss at −40 °C

With the stock `diode_nw2ps_06v0` card, `lossb` can abort with a timestep
error once VPP has fallen and MID has decayed to about −0.3 V. Those corners
stay in the `lossb` ledger as incomplete. `lossbs` runs the same stimulus and
keeps the diode on the selected driver's MID well, adding only `fcs=0.95` to
its card. `fcs` sets the forward bias, as a fraction of the sidewall junction
potential, where the sidewall depletion capacitance is linearized (default
0.5). Both benches are planned over all 240 points.

Local single corners at VPP 8.75 V, with one ngspice thread:

| Process °C VDD | `mwellfwd` V, stock / `fcs` | `casc_ds` V, stock / `fcs` | Peak pin current µA, stock / `fcs` |
|---|---|---|---|
| FS 125 3.0 | 0.208249 / 0.184375 | 1.96014 / 1.96014 | 1921.22 / 1921.22 |
| FF 125 3.6 | 0.146358 / 0.146358 | 1.39420 / 1.39420 | 1865.38 / 1865.38 |
| typical 27 3.3 | 0.342625 / 0.342178 | 1.88764 / 1.88764 | 2049.15 / 2049.15 |
| SS −40 3.0 | 0 / 0 | 2.43961 / 2.43961 | 2213.12 / 2213.12 |

The raised `fcs` adds capacitance above the default linearization point, so
`lossbs` can read `mwellfwd` low: 24 mV at FS 125 °C. It is not an upper
bound, and at an aborting corner its error is unbounded by these comparisons.
In a review rerun at SS −40 °C 3.6/8.75 V, `fcs=0.95` / `fcs=0.80` gave
`mwellfwd` 0.480582 / 0.524801 V and `lim0_bc` 4.08083 / 4.10515 V. Treat
`lossbs` as a sensitivity measurement. It does not supply the missing `lossb`
stresses, and the record keeps its peaks in a separate column.

In the recorded grid only the typical process's `lossb` request landed; the
fleet refused the other four and all five `lossbs` requests within the run's
budget. Its 36 corners at 27 °C and above are in screen, and all 12 at −40 °C
abort this way. No `lossbs` corner is recorded, so the sensitivity
measurement has no grid beside `lossb` yet.

Solver options were also tried on stock `lossb` at SS −40 °C 3.6/8.75 V.
`cshunt` of 2e-14 F or more reaches the end, but peak pin current and
`mwellfwd` then change with its value, so those runs are not a reference.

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
