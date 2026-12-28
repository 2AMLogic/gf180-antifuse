# Compact macro periphery and top bench

[Organization record](../../spec/compact-macro-decision.md) ·
[Bias record](../../spec/compact-macro-bias-decision.md) ·
[Sense record](../../spec/compact-macro-sense-decision.md) (all PROPOSED, not ratified) ·
[Generator](run_experiment.py) · [Reducer](record.py) ·
[Schematic generator](../../design/compact_macro/gen_compact_periphery.py) ·
[Structure check](../../design/compact_macro/check_periphery.py)

The bench drives the compact macro's pins with the organization record's
protocol and asks whether the periphery netlisted from
`design/compact_macro/` (issue #932) does what sections 2.6 and 4 of that record
say:

- which requests are accepted and which ignored: `PROG` while `RD` is high and
  held through `BUSY` falling, `RD` during a program pulse, `PROG` with `B` =
  22 and with `B` = 31, `PROG` and `RD` rising together, `PROG` 20 ns behind
  `RD`;
- whether a program pulse leaves `DOUT` alone, whether the addressed cell keeps
  the pulse when `A` and `B` change during it, and whether the array is ever
  program-biased while a read path is enabled;
- that `BUSY` rises and then falls for every timed request, and that `DOUT`
  leads `BUSY`'s fall by no more than 50 ns;
- `t_RD` over seven reads including the first from powered idle, `t_BRY`,
  `t_REL`, the latch window that is `t_SU`, `t_H` and `t_SK`, against the
  provisional values of section 4.4;
- whether a word programmed at its 3.75σ filament reads back, with `VPP` on, at
  0 V and floating;
- the word-select edge the committed slew stage produces and the last feed
  resistor's margin at that edge;
- every terminal pair of the program-path, periphery and sense devices against
  the bias record's screens, and the voltage on the CAS capacitors against the
  MIM's 6 V.

A forced filament stands for breakdown: the record shows connectivity and
control, not yield. The 52 cold formed-bit corners of the bias record are not
revisited here: no supply loss runs while a bit is formed.

## The circuit in the deck

The deck instantiates the committed blocks: `compact_control`, `compact_decode`,
`compact_cas`, two `compact_predecoder` (the selected row in block 1 and the next
row in block 0), three `compact_word_driver` (the addressed word, one of that
other row and the intact word), four `compact_bl_driver` (the addressed column and an inhibited column
of the programmed word's group, and the same two of the intact word's group, each
pair sharing the two live sense inputs) and the whole `compact_sense`
bank, beside the #925 bench's reduced array: the addressed cell, one peer with
20 current copies, a cell on the addressed bit line in the unselected row with
62 copies and a cell of the inhibited column in that row with 62 copies, two
intact cells of the intact word on its group's live bit lines, the
plate line capacitances and the read bench's 300 fF bit lines and six further disabled
switches per sense input. Sense slice 0 sits directly on the intact bit line;
the other intact slices copy its voltage.

**The 509 unselected word drivers are a current copy of one unselected driver**
(the parent's `Fbank`), their cascode gate current a copy too (`Fcas`), and the
172 other bit line networks are the four real ones. The deck has about 1,500
devices where the macro has about 30,000, so a corner runs in minutes. The
committed top's connectivity, the one-hot decode at every address and every
driver's devices are `design/compact_macro/check_periphery.py`'s, which
`design/check-netlists.sh` runs; this bench shows the blocks' behaviour, not the
full macro's extracted timing (#931).

## Stimulus

`VDD` rises in 2 µs and `VPP` from 3 to 5.5 µs with both strobes low. In µs:

| Time | Event |
|---|---|
| 12 | `RD`: the first read, of an intact word (row 22, group 2); `BUSY` must fall within 15 µs |
| 26.998 | `PROG` raised as `RD`, high since 12, falls 2 ns later (27): ignored |
| 28, 28.5, 29 | `RD` accepted; `PROG` raised while `RD` is high and held to 34.5, past `BUSY` falling: ignored |
| 34.498 | `RD` raised as `PROG` falls 2 ns later (34.5): ignored |
| 35.5 | `A` = row 21, group 5; `B` = 5 |
| 36 | `PROG` accepted: plate released at once, word select through its slew-limited stage |
| 36.5 | `A` and `B` changed during the pulse |
| 37.5 | the addressed filament formed at 3.75σ (138 kΩ) |
| 37.8 | `RD` raised during the pulse: ignored, and `RDG` must stay low |
| 39.5 | `PROG` falls: `t_REL` to `BUSY` low |
| 39.65 → 41.8 | a second `PROG` pulse during release: no select, plate not re-biased |
| 48 | `RD`: `DOUT` = bit 5 |
| 57.5, 59 | `PROG` with `B` = 22, then with `B` = 31: `BUSY` must stay low |
| 62 | `RD` of the intact word: `DOUT` = 0 |
| 72 → 73 | `VPP` to 0 V |
| 74 | `RD` of the programmed word with `VPP` at 0 V |
| 84 | `VPP` disconnected (the bleeder discharges the pin) |
| 86 | `RD` of the intact word with `VPP` floating: `DOUT` = 0, replacing the programmed word |
| 97 | `PROG` and `RD` rise together: neither accepted |
| 101, 101.02 | `RD` then `PROG` 20 ns later: the read accepted, `PROG` ignored |
| 112 | end |

Strobe edges take 5 ns; `A` and `B` change 0.5 µs before their strobe. The
run starts with every supply at zero, so no operating point has to converge
from floating nodes.

## Grid

The `sim/harness/corners.py` grid, typical/ff/ss/fs/sf at −40, 27, 85 and 125 °C,
with the supplies zipped: (3.0 V, 8.09 V), (3.0, 8.75), (3.6, 8.09), (3.6, 8.75)
and (3.3, 8.5): 100 corners. Each corner runs once, with every check on the same
transient; a corner is `pass` only if every measurement is finite, no terminal
pair is over its screen and every electrical check holds.

## Record

See `records/`. The record gives every figure's extreme with its corner, the
tightest pair of every device class, the warnings, and a ledger row per corner.
Records are append-only: `20261228-081645-41fd69f` is superseded, being of an
earlier control netlist and bench.

`20261228-125128-7697d83` was graded before two changes to the checks, so its
driver digest is not the committed bench's: `t_REL` is now held to section
4.4's 5 µs (the record's run allowed 6.5 µs; its greatest is 4.20 µs), and a
`DOUT` lead on `BUSY` of zero or less now passes (its least is 0.03 ns).
Neither changes a corner's status. When OI-7 is settled, revisit the 50 ns
lead ceiling and `dnew_max_4`, which still requires the new word once `BUSY`
is below 1 V.

## Reproduce

Use the [pinned gf180mcuD installation](../harness/pdk.py) and `klt`. From the
repository root, on a batch worker with its launcher configured:

```sh
python3 -I sim/compact-macro-periphery/run_experiment.py
python3 -I sim/compact-macro-periphery/record.py "$ID" --publish
```

The driver sends one request per process with `--backend batch
--wait-for-capacity 600`, four workers each, resubmits a refused one with
backoff until 90 minutes after the run began, and exits nonzero if any corner is
missing, incomplete, over a screen or out of check. The reducer re-derives each
deck's screens from the committed generator, refuses to publish when the
committed netlists differ from the ones the run staged, and writes the record
once.

The driver only submits. A single corner may be run locally with
`klt sim --backend local` (set `OMP_NUM_THREADS=1`); a shared worker never runs
the grid. One corner takes three to four minutes with one thread.

Offline checks:

```sh
python3 -I -m unittest discover -s tests -p test_compact_macro_periphery.py
```

## Counting corners

A missing row, a nonconvergence or error diagnostic, a failed analysis or a
missing or nonfinite reading cannot pass. A repeated or unplanned corner
invalidates the report. A batch report counts only when klt shows every job's
worker ran the submitter's PDK and model bytes; otherwise its corners stay in
the ledger as `unverified` without values. Only the analog devices of the
committed blocks, the reduced array's access devices and the monitored sense
devices are graded; the `cm_*` logic cells are 6 V devices on `VDD` and `VSS`
only, and their terminals are within the supply by construction. The MIM
capacitors have no screen in the bias record: their voltage is reported against
the model file's "usable for Volt <= 6V".
