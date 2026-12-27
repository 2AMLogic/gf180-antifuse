# Decision Record (PROPOSED): Compact Macro Sense Scheme, Read Margin and Read Time

**Status**: PROPOSED, for operator ratification. Design-stage decision record,
part 6 of #922 (issue #928). It chooses the sense path of the
[512 × 22 compact macro](compact-macro-decision.md), its on-macro reference and
clamp bias, and records the read margin, the read time, the sense devices'
terminal voltages and the read disturb over PVT. The evidence is one batch
record made with the [bench](../sim/compact-macro-read/README.md):
[`20261227-144411-b5fac88`](../sim/compact-macro-read/records/20261227-144411-b5fac88.md),
which runs both benches over the whole grid and the mismatch Monte Carlo at
three points, 540 corner-samples in all, none failed or incomplete. It
relaxes, amends and reinterprets no ratified line of `spec/cell-candidates.md`,
`spec/architecture.md` or any other record. The characterization array, its
splits, Run 3 and the ratified candidate definitions are unchanged. It rests on
the organization record and the bias record, both PROPOSED, and ratifies
neither. #931 repeats its figures after layout and #932 builds `BUSY` and the
`DOUT` hold on its `RDY`.
**Date**: 2026-12-27
**Scope**: The circuit beyond the array's 6 V isolation switches, its
reference, its self-timed end, the margins, the read time and the read
disturb. Not decided here: the isolation switches, the bit-line returns and
inhibit drivers and the plate clamp (the bias record), the decoders and
control (#932), the bit-line capacitance (#929, #931), yield (#926),
programming disturb (#927) and filament retention, which no record models.

**Evidence pending.** The record cited here was made before the bank's `RDY`
port was connected: it wires the reference and two slices itself and forms a
−3σ filament in the read transient. It also leaves out the seven disabled
column switches on each sense input, so its leakage and margin figures are low
on load, and it starts no read with `VPP` already floating. Its `t_RD`, read-decision and terminal
figures are therefore not evidence for the 22-slice bank's public ports, and
`compact_sense.spice` as it now stands has no PVT record. A new run of the
bench, which instantiates the bank, loads all eight columns, forms the +3.75σ
filament and reads after the rail floats, must replace those figures before
ratification. The statement that a decision settles within about 0.5 µs is
not supported for the bank either.

**Basis.** Statements about this tree were read at `b5fac88` on 2026-12-27;
re-verify before relying on one.

**Kinds of figure in this record.** A **recorded** value is the record's
extreme over the grid of section 3, with its corner. A **derived** value is
arithmetic on recorded or assumed ones. A **target** is a bound of the
organization record that a figure is measured against. An **assumed** value
is a bench input: the filament medians and spread
([`breakdown_params.spice`](../design/breakdown/breakdown_params.spice)), the
300 fF bit-line capacitance, the MIM timer capacitor, the reduced array and
the stock PDK models' own parameters. Assumed values are not gf180 numbers.

## 1. Answer

| Item | Decision | Section |
|---|---|---|
| Scheme | Current threshold. Each bit line is driven by a source follower at about 1 V and its current, mirrored from the pull-up, is compared with a reference current at a high-impedance node; `DO` = 1 when `I_bit > I_ref` | 2 |
| Reference | A replica of the front end whose cell is a 600 kΩ resistor (`R_REF`, 600 squares of 1 kΩ/sq poly), so the trip point is the filament resistance `R_REF` to first order and the clamp voltage cancels. Clamp bias is a divider across `VDD`. Supplies `VDD` and `VSS` only; no `IREF`, `VCLAMP` or test pin | 2 |
| Trip point | **Superseded, old bench:** Recorded 5.08σ to 5.93σ of the assumed filament distribution (349 to 635 kΩ), lowest at fs, 125 °C, 3.0 V. Mismatch Monte Carlo moves it by ±0.06σ (1σ) | 4 |
| Margins | **Superseded, old bench:** The 3.75σ filament (one cell in 11,264) draws ×2.17 the trip current at the least corner; the unprogrammed leakage with 63 formed neighbours is at most 2.42 nA against a reference of at least 619 nA, ×738. With all eight columns loaded, a single-corner review probe (ff, 125 °C, 3.6/0 V; not a record) found 4.062 nA, not 2.422 nA, and 546× at that corner, so ×738 is not a minimum | 4 |
| `t_RD` | **Superseded, old bench:** Recorded 1.38 µs to 4.96 µs from the accepted `RD` edge to `RDY` rising, against the 15 µs target. 512 words at the slowest corner take 4.84 ms with the controller's 4.5 µs, against 10 ms | 5 |
| Ratings | **Superseded, old bench:** Every pair of every sense device stays within 3.664 V of its 6 V screen while the array programs, `VPP` ramps and falls, and the pin floats | 6 |
| `VPP` | **Superseded, old bench:** The same word with `VPP` off, on, falling and floating: `DO` agrees at the 60 corners that drive `VPP` | 5 |
| Read disturb | **Superseded, old bench:** On the assumed oxide model, 1.05 × 10⁻¹¹ units of damage over ten years of continuous read at the highest read voltage, 1.198 V. Retention is an assumption: ten years at 85 °C with no drift model | 7 |
| Organization | One sense path per bit position behind the select: 22 slices, each wired to the isolation switches of the eight columns at its bit position, the switch gate being `RD` and the column-group select | 2 |

## 2. The circuit

The schematic is `design/compact_macro/compact_sense_{reference,slice}.sch`,
netlisted by `klt netlist` into `design/netlists/compact_sense*.spice` from
`compact_sense_library.sch`, emitted by `design/compact_macro/gen_compact_sense.py`.
Every device is a 6 V one at `VDD` or below; no terminal of the block sees
`VPP`. `tests/test_compact_macro_read.py` re-reads the committed netlists.

| Function | Connection and sizing |
|---|---|
| Slice, pull-up and follower | `VDD` → `MPI` (diode `pfet_06v0`, 20/4 µm) → `PIN` → `MCL` (`nfet_06v0`, 20/4 µm, gate `VCLAMP`) → `SIN`, the node behind the array's isolation switch. `SIN` sits at `VCLAMP − Vgs`, about 1 V, driven at the follower's output impedance, so a bit line of any likely capacitance settles in well under a microsecond |
| Slice, comparison | `MPO` (mirror of `MPI`) sources the bit current into `SENSE`; `MNO` (20/4 µm, gate `IREFG`) sinks `I_ref`. `SENSE` is high when `I_bit > I_ref`; two 6 V inverters give `DO` |
| Clamp bias | `RD1` = `RD2` = 200 kΩ across `VDD`: `VCLAMP = VDD / 2` |
| Reference leg | `VDD` → `MPIR` → `MCLR` (gate `VCLAMP`) → `CSR` → `MSWR` (the array switch's twin, 4/0.7 µm, gate `RD`) → `RREF` 600 kΩ → `VSS`. Its current is the current a cell of `R_REF` draws at the same bit-line voltage. `MPOR` and the diode `MNI` carry it to `IREFG` |
| Self-timer | With `RD` low `MPT` holds `TRD` at `VDD` and `RDY`, one inverter, is low. With `RD` high `MNT`, a copy of `MNO`, discharges `CT`, 1.5 pF MIM, at `I_ref`, and `RDY` rises when the inverter trips. The DOUT hold latch and `BUSY` are #932's; `RDY` is their input |

**Why a current threshold with a replica reference.** A voltage-mode read
would discharge the bit line through the filament: with the assumed 300 fF and
the 349 kΩ trip that is a 0.105 µs time constant, well inside the 15 µs
target, so speed does not rule it out. It would need a sampling instant and a
voltage reference; the current comparison needs neither, holds the bit line at
a bounded voltage and makes the response the follower's, not the filament's. Making the reference a replica of the front end with a
resistor in place of the cell puts the trip at `R_f + R_acc = R_REF`: the clamp
voltage, the follower's threshold and the switch's on-resistance cancel to
first order, and the comparison is between two resistors. The clamp voltage
itself is only a divider: the record puts the intact bit line at 0.70 to
1.20 V, which is what the read-disturb figure uses.

**What does not cancel.** The mirror ratios (`MPI`/`MPO`, `MPOR`/`MNI`) and
the access device's on-resistance move the trip by about ±0.4σ between
corners: at 2 µm channels and a 240 kΩ reference the trip ran from 3.73σ at
ff, 125 °C, 3.6 V to 4.63σ at ss, −40 °C, 3.0 V in a local probe, and the fast
corner failed the 3.75σ cell. Four-micron channels and 600 kΩ were chosen for
that: the recorded spread is 5.08σ to 5.93σ and the fast corners
(ff, fs) are still where it comes lowest.

**Select.** The organization record leaves a sense path per bit behind the
select or one per bit line with the select after it. This is the first: 22
slices of 9 devices and one reference of 12. The other would
be 176 slices. The switch gate is `RD` and the column-group select, which
#932 drives; with `RD` low every switch is off and every slice rests with
`SIN` at `VCLAMP − Vth`, below the inhibited bit line's 2.87 V.

## 3. What was run

> **Superseded figures.** The counts below are the old bench's run.
> No figure here is evidence for `compact_sense.spice` as committed; see
> "Evidence pending" above.

The grid is typical, ff, ss, fs and sf at −40, 27, 85 and 125 °C, `VDD` 3.0,
3.3 and 3.6 V zipped with `VPP` at 0 V (off) and 8.5 V (on): 120 corners a
bench. Two benches: `dist`, a DC sweep of the addressed filament from intact
to 6.5σ in 0.05σ steps with the array in its read state and 63 formed
neighbours on the bit line and 21 on the word; and `read`, the transient of
section 5. The mismatch Monte Carlo is `klt sim` `monte_carlo` with `n` = 100
at typical 27 °C 3.3 V, ss −40 °C 3.0 V and ff 125 °C 3.6/8.5 V. The PDK's
resistor mismatch is disabled, so `R_REF`'s intra-die mismatch is **not**
sampled; its process spread is in the `res_*` corners.

| Bench | In margin | Over | Incomplete | Planned |
|---|---:|---:|---:|---:|
| `dist` | 120 | 0 | 0 | 120 |
| `read` | 120 | 0 | 0 | 120 |
| `dist` Monte Carlo | 300 | 0 | 0 | 300 |
| **All** | 540 | 0 | 0 | 540 |

Every planned corner is in the record's ledger with its readings.

## 4. Margins

> **Superseded figures.** The table and its reading are from the old bench, without the seven
> disabled column switches per sense input. Leakage is higher with them (4.062 nA
> against 2.422 nA at ff, 125 °C, 3.6/0 V in a review probe, not a record), so
> `I_leak` and `I_ref / I_leak` are optimistic.
> No figure here is evidence for `compact_sense.spice` as committed; see
> "Evidence pending" above.

The trip point is read as the σ of the assumed log-normal at which `DO`
falls; 3.75σ is the one-sided quantile of one cell in 11,264.

| Figure | Recorded | Corner |
|---|---|---|
| Trip point, σ of the filament distribution | 5.075 to 5.929 | lowest at fs 125 °C 3/0 V, highest at ss −40 °C 3.6/0 V |
| Trip point as filament resistance | 349 kΩ to 635 kΩ | |
| Current of the 3.75σ filament | 2.21 µA to 4.88 µA | ss −40 °C 3/0 V to ff 125 °C 3.6/0 V |
| Margin of that filament to the trip, in current | ×2.17 least | fs 125 °C 3/0 V |
| Margin of that filament to the trip, in σ | 1.33 least | fs 125 °C 3/0 V |
| Unprogrammed leakage, 63 formed neighbours | 3.9 pA to 2.42 nA | ss −40 °C to ff 125 °C 3.6/0 V |
| Reference current | 619 nA to 2.22 µA | ss −40 °C 3/0 V to ff 125 °C 3.6/0 V |
| Margin of the leakage to the trip, `I_ref / I_leak` | ×738 least | ff 125 °C 3/0 V |
| Intact bit-line voltage | 0.70 V to 1.20 V | ss −40 °C 3/0 V to ff 85 °C 3.6/0 V |
| Trip point under mismatch, mean ± 1σ | 5.55 ± 0.04, 5.93 ± 0.06, 5.10 ± 0.03 | typical 27 °C, ss −40 °C, ff 125 °C |

**Reading the margins.** The two sides are not symmetric and are not meant
to be. The programmed side is a spread that the assumed distribution puts at
×2.0 per σ; the unprogrammed side is a leakage the stock model makes small.
The trip is placed where the assumed tail clears with a factor of two in
current at the worst corner and the leakage is three orders below the
reference. Under the assumed distribution a programmed cell reads
unprogrammed with probability Φ(−σ_trip): 1.9 × 10⁻⁷ per cell at the lowest
trip point, **derived**: 0.002 cells of 11,264 expected per array at that
corner. This is arithmetic on an assumed spread, not a measured yield.

**The compliance behind the distribution.** The filament median, spread and
shape are assumed and do not depend on the limiter. They are quoted at the
bias record's limiter, 83 to 144 kΩ and at least 105 µA into a short, with up
to 371 µA reaching the addressed filament when 21 neighbours are formed; the
first bit formed in a word has no formed neighbours and draws the limiter's
current alone. The earlier 10 µA compliance warning does not apply.

**The worst data pattern.** Formed neighbours leak more than intact ones:
their CN sits at the plate through the filament, so their off access devices
see the full bit-line voltage, while an intact neighbour's CN floats up to it.
`I_leak` is therefore measured with all 63 formed. The programme-path return
(`bllow`), the inhibit divider and its sink are off during a read and are in
the deck. The plate line rests at up to 0.19 V while a word's 21 formed peers are
read (ff, 125 °C), the plate clamp's on-resistance under their current; the
margins above include it.

## 5. Read time

> **Superseded figures.** The figures are from the old bench: two slices, not the 22-slice bank's
> public `RDY`, and no read started with the pin floating.
> No figure here is evidence for `compact_sense.spice` as committed; see
> "Evidence pending" above.

`t_RD` here is the accepted `RD` edge to `RDY` rising, the sense path's share
of the organization record's 15 µs; the DOUT latch and `BUSY` add their own
delay and are #932's.

| Figure | Recorded | Corner |
|---|---|---|
| `t_RD`, least over three reads and the grid | 1.38 µs | ff 125 °C 3.6/0 V |
| `t_RD`, greatest | 4.96 µs | ss −40 °C 3/8.5 V |
| Against the 15 µs target | ×3.0 | |
| 512 words at the slowest corner, with the controller's 4.5 µs | 4.84 ms | ss −40 °C 3/0 V |
| Against 10 ms | within, ×2.1 | |

On the old bench `DO` when `RDY` rises equals `DO` at the end of the window
at 120 of 120. Its suggestion that a decision settles within about 0.5 µs of
the edge does not hold for the bank and is withdrawn: at ss, −40 °C,
3.0/8.5 V a review probe found the intact output still at 3.0 V at 0.5 µs and
low by 1 µs. The
same word reads alike with `VPP` off and on at 60 of 60 corners that drive it
(the other 60 hold it at 0 V throughout), and the formed bit reads programmed
through the `VPP` fall and with the pin floating at 60 of 60. The pin rests at up to 24 mV when left floating. The timer's
inverter trips near 0.47 `VDD`; a weaker `PMOS` in it would shorten the slow
corner and is not adopted until #931 repeats the figure with extracted
capacitances.

## 6. Sense devices within their ratings

> **Superseded figures.** The voltages are from the old bench's transient.
> No figure here is evidence for `compact_sense.spice` as committed; see
> "Evidence pending" above.

Over the `read` transient (read, 4 µs pulse with the word selected and the
plate at `VPP`, release, `VPP` fall, pin floating), every pair of every device
of the two slices and the reference, against the 6 V screen of the 6 V
devices and the bias record's resistor screen:

| Device | Worst pair | Recorded V | Margin V | Corner |
|---|---|---:|---:|---|
| `MNO`, `MN1`, `MP1` | `ds`, `dg` | 3.664 | 2.336 | fs 125 °C 3.6/8.5 V |
| `MNT1`, `MPT1`, `MPT`, `MNT`, `CT` | `dg`, `ds`, `ab` | 3.619 | 2.381 | ss −40 °C 3.6/8.5 V |
| `MPO`, `MP2`, `MN2`, `MSWR` | `ds`, `gs`, `gb` | 3.61 to 3.6 | 2.39 to 2.4 | fs and typical, 3.6 V |
| `MPOR`, `MCL`, `MCLR`, `MPI` | `ds`, `db` | 3.435 to 2.658 | 2.565 to 3.342 | |
| `RD1`, `RD2` | `ab` | 2.32 to 2.296 | 3.68 to 3.704 | ff 125 °C 3.6 V |
| `MPIR`, `RREF`, `MNI` | `ds`, `ab` | 1.214 to 0.955 | 4.786 to 5.045 | ss −40 °C 3.6 V |

Every pair is a `VDD`-referred one at most `VDD` plus a coupling excursion;
no pair reaches 3.7 V, and no sense device sees `VPP`. The 52 cold corners
where the parent's stock card stops are not revisited: this bench runs no
formed-bit supply loss. The parent's own 284 pairs are the bias record's.

## 7. Read disturb and retention

**Read disturb, derived on the assumed oxide model.** During a read an intact
cell's CN charges to its bit line's voltage through its access device while
the plate line is clamped low, so its oxide sees the bit-line voltage: at most
1.198 V over the grid, 1.50 MV/cm against the assumed breakdown field of
10 MV/cm. With the E-model of `breakdown_params.spice` (γ = 6.9 × 10⁻⁸ m/V,
`t_ref` = 1 µs, both assumed) the damage is 1.05 × 10⁻¹¹ over **ten years of
continuous read** at that voltage, and 3.3 × 10⁻¹⁶ over 10⁶ full-array reads
at the protocol's 10 ms each. Damage of 1 is the median cell's breakdown.
A formed cell's oxide sees less: the bit line of a strongly formed bit sags
to 0.15 to 0.36 V under its 37 to 85 µA, and its CN sits at `I_bit × R_f`.

**Retention, an assumption.** No record models filament retention. The read
assumes a programmed filament keeps a resistance below the trip point for
**ten years at 85 °C**, with no drift model behind it; the margin of section 4
is the only allowance the design makes for growth, and the unprogrammed side
assumes a stressed, unbroken cell leaks no more than the stock model's
unstressed one, which the model cannot show. The characterization array's
OPEN-R1 to R5 are the measurements that would replace both assumptions; this
record sets none of them.

## 8. What later parts settle, and open items

| To settle | Part |
|---|---|
| `BUSY`, the `DOUT` hold latch, the column-group select on the switch gates, the provisional timing values | #932 |
| Bit-line capacitance from layout; the timer's trip point and the read time repeated with extraction | #931 |
| Filament distribution and its dependence on compliance; the read yield it implies | #926 |
| Retention and the stressed-unbroken tail | the characterization array's OPEN-R1 to R5; not modelled |

- **SI-1: filament tail beyond the model.** The trip is placed by an assumed
spread. A measured spread with a heavier tail moves the trip point's
quantile, not the circuit: `R_REF` is the one number to change, and 600
squares (600 kΩ, a 349 kΩ trip at the lowest corner)
leaves 211 kΩ to the 138 kΩ 3.75σ cell.
- **SI-2: the stressed-unprogrammed tail.** `I_leak` is the stock model's
figure for unstressed junctions. The margin's grid minimum is to be
re-measured (the old bench's ×738 omits the column load); the tail that would
consume it is not modelled.
- **SI-3: `R_REF`'s intra-die mismatch** is disabled in the PDK; its process
spread is in the corners. #931 should size it from the extracted resistor.
