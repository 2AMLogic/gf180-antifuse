# Decision Record (PROPOSED): Compact Macro Sense Scheme, Read Margin and Read Time

**Status**: PROPOSED, for operator ratification. Design-stage decision record,
part 6 of #922 (issue #928). It chooses the sense path of the
[512 × 22 compact macro](compact-macro-decision.md), its on-macro reference and
clamp bias, and records the read margin, the read time, the sense devices'
terminal voltages and the read disturb over PVT. The evidence is one batch
record made with the [bench](../sim/compact-macro-read/README.md):
[`20261227-201923-5ab9ce7`](../sim/compact-macro-read/records/20261227-201923-5ab9ce7.md),
which runs both benches over the whole grid and the mismatch Monte Carlo at
three points, 540 corner-samples in all, none failed or incomplete. A second
record, [`20261227-211800-754c3a3`](../sim/compact-macro-read/records/20261227-211800-754c3a3.md),
adds 240 corners: the `dist` grid again with the input current at the trip,
and the `read` grid with the word's peers intact (`read-intact`). It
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

**Basis.** Statements about this tree were read at `5ab9ce7` on 2026-12-27;
re-verify before relying on one.

**Kinds of figure in this record.** A **recorded** value is the record's
extreme over the grid of section 3, with its corner. A **derived** value is
arithmetic on recorded or assumed ones. A **target** is a bound of the
organization record that a figure is measured against. An **assumed** value
is a bench input: the filament medians and spread
([`breakdown_params.spice`](../design/breakdown/breakdown_params.spice)), the
300 fF bit-line capacitance, the MIM timer capacitor, the reduced array and
the stock PDK models' own parameters. Assumed values are not gf180 numbers.

**Timer capacitor model name.** `CT` is `cap_mim_2f0_m4m5_noshield`, the
GF180MCU-D MIM capacitor (between Metal4 and Metal5). The records of
2026-12-27 cited here were run with the netlist naming
`cap_mim_2f0_m2m3_noshield`, so their hash of `compact_sense_reference.spice`
is not the committed file's. The two cards in the pinned ngspice models differ
only in their names, so their figures are carried over, not re-run over the
grid.

## 1. Answer

| Item | Decision | Section |
|---|---|---|
| Scheme | Current threshold. Each bit line is driven by a source follower at about 1 V and its current, mirrored from the pull-up, is compared with a reference current at a high-impedance node; `DO` = 1 when `I_bit > I_ref` | 2 |
| Reference | A replica of the front end whose cell is a 600 kΩ resistor (`R_REF`, 600 squares of 1 kΩ/sq poly), so the trip point is the filament resistance `R_REF` to first order and the clamp voltage cancels. Clamp bias is a divider across `VDD`. Supplies `VDD` and `VSS` only; no `IREF`, `VCLAMP` or test pin | 2 |
| Trip point | Recorded 5.08σ to 5.93σ of the assumed filament distribution (349 to 635 kΩ), lowest at fs, 125 °C, 3.0 V. Mismatch Monte Carlo moves it by up to ±0.07σ (1σ) | 4 |
| Margins | The 3.75σ filament (one cell in 11,264) draws ×2.29 the input current at the trip at the least corner, with formed peers at 10 kΩ; the unprogrammed leakage with 63 formed neighbours is at most 4.06 nA, the trip current ×428 the leakage at the least corner | 4 |
| `t_RD` | First read from powered idle at most 8.01 µs over the grid (ss, −40 °C, 3.0 V), 512 words at that time 6.40 ms. Conditioned reference: recorded 1.47 µs to 5.35 µs from the accepted `RD` edge to `RDY` rising, against the 15 µs target, over two word patterns (20 peers formed, all peers intact). 512 words at the slowest recorded read take 5.04 ms with the controller's 4.5 µs, against 10 ms | 5 |
| Ratings | Every pair of every sense device stays within 3.648 V of its 6 V screen while the array programs, `VPP` ramps and falls, and the pin floats | 6 |
| `VPP` | The same word with `VPP` off, on, falling, floating, and read after floating: decisions hold at the 60 corners that drive `VPP` | 5 |
| Read disturb | On the assumed oxide model, at most 1.88 × 10⁻⁹ units of damage over ten years of continuous read, at an argued 1.8 V bound on the intact cell's oxide voltage. Retention is an assumption: ten years at 85 °C with no drift model | 7 |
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
slices of 8 devices and one reference of 13. The other would
be 176 slices. The switch gate is `RD` and the column-group select, which
#932 drives; with `RD` low every switch is off and every slice rests with
`SIN` at `VCLAMP − Vth`, below the inhibited bit line's 2.87 V.

## 3. What was run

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
| `dist`, second record | 120 | 0 | 0 | 120 |
| `read-intact`, second record | 120 | 0 | 0 | 120 |

Every planned corner is in its record's ledger with its readings.

## 4. Margins

**Peer resistance.** The programmed margin assumes the selected word's
formed peers each at the 10 kΩ median; the bench does not vary it. A review
probe (ff, 125 °C, 3.6/8.5 V; not a record) set them to their −3σ resistance
and the trip moved from 5.079σ to 4.784σ, still above 3.75σ. That is one
corner, not a bound.

The trip point is read as the σ of the assumed log-normal at which `DO`
falls; 3.75σ is the one-sided quantile of one cell in 11,264.

| Figure | Recorded | Corner |
|---|---|---|
| Trip point, σ of the filament distribution | 5.075 to 5.929 | lowest at fs 125 °C 3/0 V, highest at ss −40 °C 3.6/0 V |
| Trip point as filament resistance | 349 kΩ to 635 kΩ | |
| Current of the 3.75σ filament | 2.21 µA to 4.88 µA | ss −40 °C 3/0 V to ff 125 °C 3.6/0 V |
| Input current at the trip | 561 nA to 2.09 µA | ss −40 °C 3/0 V to ff 125 °C 3.6/8.5 V |
| Margin of that filament to the trip, in current | ×2.29 least | fs 125 °C 3/0 V |
| The same filament against the reference current (not the trip) | ×2.17 least | fs 125 °C 3/0 V |
| Margin of that filament to the trip, in σ | 1.33 least | fs 125 °C 3/0 V |
| Unprogrammed leakage, 63 formed neighbours | 4.4 pA to 4.06 nA | ss −40 °C to ff 125 °C 3.6/0 V |
| Reference current | 619 nA to 2.22 µA | ss −40 °C 3/0 V to ff 125 °C 3.6/0 V |
| Margin of the leakage to the trip, `I_trip / I_leak` | ×428 least | ff 125 °C 3/0 V |
| Reference current over leakage, `I_ref / I_leak` (not the trip) | ×448 least | ff 125 °C 3/0 V |
| Intact bit-line voltage, `dist` pattern | 0.70 V to 1.18 V | ss −40 °C 3/0 V to ff 27 °C 3.6/8.5 V |
| Trip point under mismatch, mean ± 1σ | 5.55 ± 0.05, 5.93 ± 0.07, 5.10 ± 0.04 | typical 27 °C, ss −40 °C, ff 125 °C |

The trip current is measured at the bit line's sensor where `DO` falls
([`20261227-211800-754c3a3`](../sim/compact-macro-read/records/20261227-211800-754c3a3.md)).
The reference current is that of a copy of the sink with its drain at `VDD`,
which the comparison node's channel-length modulation and the mirror do not
share, so its ratios are kept only as labelled.

**Reading the margins.** The two sides are not symmetric and are not meant
to be. The programmed side is a spread that the assumed distribution puts at
×2.0 per σ; the unprogrammed side is a leakage the stock model makes small.
The trip is placed where the assumed tail clears with a factor of two in
current at the worst corner and the leakage is more than two orders below the
reference. Under the assumed distribution a programmed cell reads
unprogrammed with probability Φ(−σ_trip): 1.9 × 10⁻⁷ per cell at the lowest
trip point, **derived**: 0.002 cells of 11,264 expected per array at that
corner. This is arithmetic on an assumed spread, not a measured yield.

**The compliance behind the distribution.** The filament median, spread and
shape are assumed and do not depend on the limiter. They are quoted at the
bias record's limiter, 83 to 144 kΩ, which gives **as little as 59.8 µA into a
short** (**derived** from a review probe, not a record: ss, −40 °C, 3.6/8.75 V,
word selected, peers intact), with up
to 371 µA reaching the addressed filament when 21 neighbours are formed; the
first bit formed in a word has no formed neighbours and draws the limiter's
current alone. The earlier 10 µA compliance warning does not apply.

**Correction.** Earlier text here, and section 6 of the records
`20261227-144411-b5fac88`, `20261227-201923-5ab9ce7` and
`20261227-211800-754c3a3`, gave "at least 105 µA into a short". That is the
low-resistance end of the limiter and not a minimum over PVT. The records are
left as published; read their sentence with this correction.

**The worst data pattern.** Formed neighbours leak more than intact ones:
their CN sits at the plate through the filament, so their off access devices
see the full bit-line voltage, while an intact neighbour's CN floats up to it.
`I_leak` is therefore measured with all 63 formed. The programme-path return
(`bllow`), the inhibit divider and its sink are off during a read and are in
the deck. The plate line's resting voltage under the word's peer current is the plate
clamp's on-resistance; the margins above include it.

## 5. Read time

`t_RD` here is the accepted `RD` edge to `RDY` rising, the sense path's share
of the organization record's 15 µs; the DOUT latch and `BUSY` add their own
delay and are #932's.

**First read from powered idle.** The `t_RD` figures from the `read` and
`read-intact` records below are of a reference already conditioned: their runs
start with `RD` high. From powered idle the first read is slower. Record
[`20261227-230836-621ed1b`](../sim/compact-macro-read/records/20261227-230836-621ed1b.md)
ramps the supplies with `RD` low and reads twice over the whole grid, peers
intact: `read-cold` (addressed bit intact) and `read-cold-tail` (addressed bit
at 3.75σ), 120/120 each in margin. The first read takes at most 8.01 µs and
7.98 µs respectively, the next, after 4.5 µs with `RD` low, at most 5.34 µs and
5.31 µs, all at ss, −40 °C, `VDD` 3.0 V, `VPP` 0 V. Charging every word the
first-read time, 512 × (8.01 + 4.5) µs = 6.40 ms, against 10 ms. The first
read is timed with intact peers only.

**Word contents.** Delay depends on what the selected word holds. Two
patterns are timed over the whole grid: 20 formed peers with one intact peer
(`read`), and all 21 peers intact (`read-intact`,
[`20261227-211800-754c3a3`](../sim/compact-macro-read/records/20261227-211800-754c3a3.md)). In
both, the addressed bit is read intact and then formed at 3.75σ. The intact
word is the slower at the slowest corner. Mixtures between the two are not
run, so 5.35 µs is the slowest recorded read, not a proven bound over every
word; the 15 µs target leaves ×2.8.

| Figure | Recorded | Corner |
|---|---|---|
| `t_RD`, least over four reads, both patterns and the grid | 1.47 µs | ff 125 °C 3.6/0 V |
| `t_RD`, greatest, 20 formed peers | 5.10 µs | ss −40 °C 3/8.5 V |
| `t_RD`, greatest, all peers intact | 5.35 µs | ss −40 °C 3/8.5 V |
| Against the 15 µs target | ×2.8 | |
| 512 words at the slowest conditioned-reference read, with the controller's 4.5 µs | 5.04 ms | ss −40 °C 3/8.5 V |
| Against 10 ms | within, ×1.98 | |

`DO` when `RDY` rises agrees with `DO` at the end of each window at 120 of
120. No settling time shorter than `t_RD` is claimed. The same word reads
alike with `VPP` off and on at 60 of 60 corners that drive it (the other 60
hold it at 0 V throughout); the formed bit reads programmed through the `VPP`
fall and with the pin floating at 60 of 60, and a read started with the pin
floating decides correctly. The floating pin reads 1.21e-08 to 0.0581 V,
sampled at 44 µs after the source has driven the rail down to zero and then
disconnected; it is not the voltage of a pin disconnected while still driven,
which these records do not run. The timer's
inverter trips near 0.47 `VDD`; a weaker `PMOS` in it would shorten the slow
corner and is not adopted until #931 repeats the figure with extracted
capacitances.

## 6. Sense devices within their ratings

Over the `read` transient (read, 4 µs pulse with the word selected and the
plate at `VPP`, release, `VPP` fall, pin floating), every pair of every device
of the three slices with distinct stimuli and the reference, against the 6 V screen of the 6 V
devices and the bias record's resistor screen:

| Device | Worst pair | Recorded V | Margin V | Corner |
|---|---|---:|---:|---|
| `MNO`, `MN1`, `MP1` | `ds`, `dg` | 3.648 | 2.352 | fs 27 °C 3.6/8.5 V |
| `MNT1`, `MPT1`, `MPT`, `MNT` | `dg`, `ds` | 3.62 | 2.38 | ss −40 °C 3.6/8.5 V |
| `CT` (no screen, monitored only) | `ab` | 3.62 | — | ss −40 °C 3.6/8.5 V |
| `MP2`, `MPO`, `MN2`, `MSWR` | `ds`, `gb` | 3.612 to 3.6 | 2.388 to 2.4 | fs and typical, 3.6 V |
| `MCL`, `MPOR`, `MCLR`, `MPI` | `db`, `ds` | 3.382 to 2.319 | 2.618 to 3.681 | |
| `RD1`, `RD2` | `ab` | 2.553 to 2.449 | 3.447 to 3.551 | ff 125 °C 3.6 V |
| `MPIR`, `MNI`, `RREF` | `ds`, `ab` | 1.212 to 0.912 | 4.788 to 5.088 | |

The bench declares no screen for the MIM capacitor `CT`, so it has no margin.
Records published before this correction print a 6 V screen and a margin in
`CT`'s row; that figure is not a screen result.

Every pair is a `VDD`-referred one at most `VDD` plus a coupling excursion;
no pair reaches 3.7 V, and no sense device sees `VPP`. The 52 cold corners
where the parent's stock card stops are not revisited: this bench runs no
formed-bit supply loss. The parent's own 284 pairs are the bias record's.

## 7. Read disturb and retention

**Read disturb, derived on the assumed oxide model.** During a read an intact
cell's CN charges to its bit line's voltage through its access device while
the plate line is clamped low, so its oxide sees at most the bit-line voltage.
The recorded 1.181 V (ff 27 °C, 3.6 V) is for one data pattern, and a
review probe with intact neighbours read 1.184 V. The damage is therefore
taken at a bound argued from the circuit, not swept: the bit line is fed only
from the source of the clamp follower, whose gate is `VCLAMP = VDD / 2`, at
most 1.8 V settled. This is a DC argument and does not cover read edges, where
the gate moves: a review probe of `read-intact` (ff 85 °C, 3.6/8.5 V, four read
windows) saw the clamp gate peak at 1.877 V and the intact peer's oxide at
1.108 V. That is one corner and one data pattern, not a swept bound on the
transient. (Even held at 1.877 V for ten years, the model below gives
3.66 × 10⁻⁹.) At 1.8 V, 2.25 MV/cm against the assumed breakdown field of
10 MV/cm, the E-model of `breakdown_params.spice` (γ = 6.9 × 10⁻⁸ m/V,
`t_ref` = 1 µs, both assumed) gives at most 1.88 × 10⁻⁹ over **ten years of
continuous read**, and 5.97 × 10⁻¹⁴ over 10⁶ full-array reads at the
protocol's 10 ms each. Damage of 1 is the median cell's breakdown.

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
figure for unstressed junctions. The margin's grid minimum is ×428; the tail
that would consume it is not modelled.
- **SI-3: `R_REF`'s intra-die mismatch** is disabled in the PDK; its process
spread is in the corners. #931 should size it from the extracted resistor.
