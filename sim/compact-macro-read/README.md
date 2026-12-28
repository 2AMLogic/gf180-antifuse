# Compact macro read bench

[Sense decision record](../../spec/compact-macro-sense-decision.md) (PROPOSED, not ratified) ·
[Record](records/20261227-201923-5ab9ce7.md) ·
[Generator](run_experiment.py) · [Reducer](record.py) ·
[Schematic generator](../../design/compact_macro/gen_compact_sense.py)

The bench attaches the sense path netlisted from
`design/compact_macro/compact_sense_{slice,reference}.sch` to the #925
bench's reduced array ([proposed](../../spec/compact-macro-bias-decision.md),
not ratified) in place of its two 1 V, 100 kΩ test sources, and asks:

- where the trip point lies in the assumed filament distribution, and how
  far the 3.75σ tail (one cell in 11,264) and the unprogrammed leakage sit
  from it over PVT and under mismatch;
- how long a word's read takes, against the organization record's 15 µs;
- whether every sense device stays inside its 6 V screen while the array
  programs and while `VPP` ramps, falls and floats;
- that the same word reads alike with `VPP` off and on.

It forces the filament states like its parent and establishes no filament
distribution, no retention and no yield: every probability is arithmetic on
the assumed constants of `design/breakdown/breakdown_params.spice`.

**Current records**, both of the committed bank: [`20261227-201923-5ab9ce7`](records/20261227-201923-5ab9ce7.md)
(`read`, `dist`, Monte Carlo) and [`20261227-211800-754c3a3`](records/20261227-211800-754c3a3.md)
(`dist` with the current at the trip, and `read-intact`).

- `read`, a post-program word: the addressed bit, 20 formed peers (bit 1 and
  the 19 slices that follow it) and one intact peer in an inhibited column
  (bit 2) with its own 63 off-row cells. The parent's replica current sources
  drop from 20 copies to 19 to make room for it.
- `read-intact`: the `read` transient with all 20 peers and the intact peer
  intact, for the dependence of read time on word contents.
- `read-cold`, `read-cold-tail`: the first read from powered idle. `VDD`
  ramps in 2 µs and `VPP` after it with `RD` low; `RD` rises at 22 µs with a
  15 µs window and again after 4.5 µs low. Peers intact; the addressed bit is
  intact or formed at 3.75σ.
- `dist`, the worst unprogrammed pattern: the addressed bit and 21 formed
  peers (bit 1 and the 20 slices that follow it), with no intact peer.

## The circuit

Per bit, a source follower holds the sense input at `VCLAMP − Vgs`, about
1 V, and the bit current, the diode pull-up's, is mirrored into `SENSE`,
where `MNO` sinks the reference current; `DO` = 1 when `I_bit > I_ref`. The
reference is a replica of the front end whose cell is `RREF`, 600 kΩ, so the
trip point is a filament resistance of `RREF` to first order and the clamp
voltage, a divider across `VDD`, cancels. `RDY` is self-timed: a copy of
`MNO` discharges a 1.5 pF MIM at `I_ref` into an inverter. Every device is a
6 V one at `VDD` or below. The decision record has the sizing and the
reasons; `design/compact_macro/gen_compact_sense.py` emits the sources and
`design/regen-netlists.sh` netlists them.

## Grid and benches

| Bench | Stimulus | What is measured |
|---|---|---|
| `dist` | DC sweep of the addressed filament from intact (below −0.5σ) to 6.5σ in 0.05σ steps; the array in its read state with 63 formed neighbours on the bit line and 21 on the word, the worst unprogrammed pattern | `strip`, the σ at which `DO` falls; `I_leak` and `I_ref` at intact; `DO` and the current at 0, 2, 3, 3.5, 3.75, 4, 4.5, 5, 5.5 and 6σ; `V_BL`, `VCLAMP`, `CSR`, `PL`; every pair of every device of the slices for bits 0 and 1 and of the reference |
| `read` | Read with `VPP` off (2 to 9 µs), `VPP` ramping, read with it on (12.5 to 19.5 µs), a 4 µs program pulse that forms the bit at its +3.75σ filament, read through the `VPP` fall and with the pin disconnected (25.5 to 36 µs), then a read started with the pin floating (37 to 44 µs); 44.5 µs | `t_RD` per read (`RD` at 1.5 V to `RDY` at 1.5 V); `DO` of the bit and of a formed peer when `RDY` rises and at the end of each window; `V_BL`, `PL`, `I_bit`, `I_ref`; the bit line's approach at 0.5, 1, 2 and 3 µs; the pin when floating; every pair of every device of the slices for bits 0, 1 and 2 (the three distinct stimuli) and of the reference |
| `read-intact` | as `read`, the word's peers intact | as `read`; the peers must read unprogrammed |
| `dist` MC | `dist` at three points with `.param sw_stat_mismatch=1`: typical 27 °C 3.3 V, ss −40 °C 3.0 V, ff 125 °C 3.6/8.5 V; `monte_carlo` {n = 100, seed = 20261227, vary = "mismatch"} | the same readings per sample |

`t_RD` of `read` and `read-intact` is with the reference already conditioned,
since those runs start with `RD` high. The records below give the limiter's
current into a short as "at least 105 µA"; it can be as low as 59.8 µA (see the
decision record's correction).

Each bench crosses typical, ff, ss, fs and sf at −40, 27, 85 and 125 °C with
`VDD` 3.0, 3.3 and 3.6 V zipped with `VPP` 0 V and 8.5 V: 120 corners each.
The run starts with the read asserted, as the parent's benches do: the idle
array's cold slow operating point does not converge. The bit line carries an
assumed 300 fF to ground (#931 extracts it). The reference current is read
through a copy of `MNO` at `VDD`, outside the netlisted blocks; the current
margins are taken instead to the input current where `DO` falls (`ibit_trip`).

## Record

[`20261227-201923-5ab9ce7`](records/20261227-201923-5ab9ce7.md): `dist` 120/120,
`read` 120/120 and Monte Carlo 300/300 in margin. Trip 5.08σ to 5.93σ; no
sense pair over 3.648 V. Its margins are to the reference current (×2.17 and
×448) and its disturb figure uses one data pattern; the second record replaces
those. The driver's submit budget ended before the three Monte Carlo decks
were sent; their staged requests were then submitted unchanged to the batch
fleet with the driver's own `klt.run_klt` and saved into the same run, and
their "not sent" markers removed. The driver has changed since, so
`record.py` does not re-render it.

[`20261227-211800-754c3a3`](records/20261227-211800-754c3a3.md): `dist` 120/120 and
`read-intact` 120/120 in margin. 3.75σ filament ×2.29 the trip current least;
`I_trip / I_leak` ×428 least; `t_RD` at most 5.35 µs with the peers intact;
read disturb at the 1.8 V bound. It was run with
`--benches dist read-intact --no-mc`.

[`20261227-230836-621ed1b`](records/20261227-230836-621ed1b.md): `read-cold` 120/120 and
`read-cold-tail` 120/120 in margin. First read from powered idle at most
8.01 µs, the next at most 5.34 µs; 512 words at the first-read time take
6.40 ms. It was run with `--benches read-cold read-cold-tail --no-mc`.

### Earlier record (superseded)

[`20261227-144411-b5fac88`](records/20261227-144411-b5fac88.md) is of an older
bench (two slices, `RDY` unconnected, no column load) and is not evidence for
the committed bank. The notes below concern it.

Each deck stages a copy of the two committed netlists for klt's include
closure. The reducer does not store those copies: their bytes are committed,
hashed in the record and in every deck's `body.spice` hash, and
`scripts/check_artifact_manifests.py` refuses a stored object that is also
committed. The run's manifest was corrected to that rule before the record
reached `main`: its 26 netlist-copy entries were dropped and nothing else,
and the record's object table follows the manifest.

Two rows of the record's section 2 table were also corrected before it reached
`main`. The `I_leak` range had printed its largest value at both ends
(2.422 nA to 2.422 nA); it is 3.938 pA to 2.422 nA over the 120 `dist`
corners, recomputed from the stored reports. The 3.75σ current range had
printed descending and is now ascending. The reducer is fixed to match. In
this record's ledger and Monte Carlo table, a current shown as 0 is below the
10 pA printing floor the reducer then applied, not a zero reading.

A run fetched from the store has no netlist copies beside its decks; restore
the committed `design/netlists/compact_sense*.spice` there before rendering.

The run predates a fix to the driver's in-run grading. The driver reused the
parent's `decode`, which expects the parent's `pre_`/`post_` DC monitor
names; the `dist` decks do not carry them, so the driver's printed counts for
`dist` raised a `KeyError` and it exited nonzero after every report was
saved. The reducer graded those decks with the driver's present `decode`,
which carries no prefix. The driver's hash is in the run's provenance, so
`record.py` refuses to re-render this run from the store; its record and
manifest stand as published. A new run grades in the driver and records
under its own ID.

## Run time of the `read` transient

One `read` corner takes tens of seconds with one OpenMP thread
(`OMP_NUM_THREADS=1`, `OMP_THREAD_LIMIT=1`), inside the 240 s per-corner
limit. An earlier local probe that advanced only 2 µs of 44.5 µs in about
3 minutes ran on a heavily loaded host without those limits. Set them for a
local single-corner run.

## Reproduce

Use the [pinned gf180mcuD installation](../harness/pdk.py) and `klt`. From
the repository root, on a batch worker with its launcher configured, run

```sh
python3 -I sim/compact-macro-read/run_experiment.py
python3 -I sim/compact-macro-read/record.py "$ID" --publish
```

Set `ID` to the run ID printed by the first command. `--benches read` or
`--benches dist` restricts a run, `--temperatures` its temperatures and
`--no-mc` drops the Monte Carlo points; the record lists what a run contains.
The driver sends one request per bench and process and one per Monte Carlo
point, each with `--backend batch --wait-for-capacity 600`, four at a time,
and resubmits a refused one with backoff until 90 minutes after the run
began. It exits nonzero if any corner is missing, incomplete, over a screen
or out of margin. The reducer verifies the driver and the committed
netlists against the run's provenance, regenerates every deck and request,
checks the reported netlist hashes and that klt's include closure shows
the submitted digest of each of the three sense netlists, counts a batch job's corners only when
every worker's PDK stamp matches the submitter's and klt reports no model-library
mismatch for any of its jobs, stores the raw files
through the configured artifact broker and writes the record once. Without
`--publish` it prints a preview.

If the driver stopped partway, add `--finalize-stopped`. Staged files are
checked and kept, a saved report is read even without its digest, a report
that cannot be read is counted unverified and left in place, and a deck with
no report gets a `submit-error.json` saying how far it got. If the saved copy
is absent or unreadable, klt's own `.work/report.json` is read instead, under
the same checks, and the record's hash table names it. A `submit-error.json`
does not hide that file: its readings count if it passes the checks, and the
hash table lists the marker beside it.

The driver only submits. A single corner may be run locally with
`klt sim --backend local`, as the offline tests do; a shared worker never
runs the grid.

Run the offline checks with
`python3 -I -m unittest discover -s tests -p test_compact_macro_read.py`.
The simulated ones are skipped where klt, ngspice or gf180mcuD is missing.

## Counting corners

A missing row, nonconvergence diagnostic, failed analysis, missing or
nonfinite reading cannot pass. A repeated or unplanned corner invalidates the
report. A report's readings count only when klt's own
`.work/batch-receipt.json` (or `batch-complete.json`) shows that its batch jobs
were sent the planned request: the report does not record the analysis,
measurements or Monte Carlo settings. Otherwise, and for any local report, neither
its circuit is checked nor its corners decoded, and its planned results are counted
unverified. A stopped
run takes whichever of the two saved copies the receipt names. Every planned corner stays in the ledger. A run
that lacks any planned corner or sample in margin says its claim is not
established and supersedes nothing. Only the sense devices'
pairs are graded, against 6 V; the MIM capacitor has no screen. The PDK's
resistor mismatch is disabled, so the Monte Carlo samples MOS mismatch only.

## Model limits

- The filament median, spread and shape are assumed; the bench forces them.
  The distribution is quoted at the bias record's limiter, not at 10 µA.
- The unprogrammed leakage is the stock model's single value; the tail of
  stressed, unbroken cells is not modelled.
- The bit-line capacitance, the reduced array, the MIM capacitor and the
  plate shunt are assumed or stock. No extracted wiring is included.
- Read disturb is arithmetic on the assumed oxide model at an argued
  `VDD / 2` bound on the bit-line voltage; retention is an assumption with no model behind it.
