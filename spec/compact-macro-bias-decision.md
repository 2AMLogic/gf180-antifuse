# Decision Record (PROPOSED): Compact Macro Programming Bias, Limiter and Pre-Breakdown Drop

**Status**: PROPOSED, for operator ratification. Design-stage decision record,
part 3 of #922 (issue #925). It chooses the bias scheme, the access device,
the selectors and level shifters of the
[512 × 22 compact macro](compact-macro-decision.md), sizes the limiter, and
records what every surviving device sees over PVT. The evidence is five batch
records made with the [bench](../sim/compact-macro-bias/README.md):
[`20261226-154523-aacd2bb`](../sim/compact-macro-bias/records/20261226-154523-aacd2bb.md),
which runs all six benches as first submitted, and
[`20261226-181922-78dff8a`](../sim/compact-macro-bias/records/20261226-181922-78dff8a.md),
[`20261226-185040-1a6d61e`](../sim/compact-macro-bias/records/20261226-185040-1a6d61e.md)
and [`20261226-193113-0ec9916`](../sim/compact-macro-bias/records/20261226-193113-0ec9916.md),
which run the formed-bit fall over the grid with the stock card and two
modified cards, `cjsw` and `fcs`, and
[`20261226-215345-c614bdd`](../sim/compact-macro-bias/records/20261226-215345-c614bdd.md),
which runs the held bench at −40 °C, and
[`20261227-054122-53c2bd3`](../sim/compact-macro-bias/records/20261227-054122-53c2bd3.md),
which runs the stock card itself at −40 °C under two relaxed convergence
tolerances. The
[reconciliation](../sim/compact-macro-bias/records/20261227-054122-53c2bd3-reconciled.md)
lists every corner as direct, step tolerance or unresolved. It relaxes, amends
and reinterprets no ratified line of `spec/cell-candidates.md`,
`spec/architecture.md` or any other record, and takes no exception for 6 V
overstress. The characterization array, its splits, Run 3 and the ratified
candidate definitions are unchanged. #926 to #932 build against it.
**Date**: 2026-12-26, amended 2026-12-27 with the step-tolerance record
**Scope**: Bias scheme, device flavors and sizes in the program path, the
limiter, and the supply current the pump must give. Not decided here: yield,
formation kinetics and the oxide voltage's time dependence (#926), disturb
(#927), read margin and the sense path beyond the isolation switches (#928),
layout (#929, #930, #933, #934) and the control circuit (#932).

**Basis.** Statements about this tree were read at `bfd1c1e` on 2026-12-26, and
those of the amendment at `53c2bd3` on 2026-12-27; re-verify before relying
on one. The `VPP` figures are quoted from #922 and
were not re-checked against the pump repository.

**Kinds of figure in this record.** A **recorded** value is the record's
extreme over the grid of section 3, with its corner. A **quoted** value is
#922's. A **derived** value is arithmetic on those. A **target** is a bound a
later part is measured against. An **assumed** value is a bench input: the
[filament medians, spread and completion time](../design/breakdown/breakdown_params.spice),
the drawn 1.232 fF area proxy for the capacitor, the ideal CAS capacitors, the
plate shunt and the well areas. Assumed values are not gf180 numbers.

## 1. Answer

| Item | Decision | Section |
|---|---|---|
| Scheme | PL-driven. The selected word's plate line rises to `VPP` through a segmented ballast; its word line is driven by a source follower; the addressed BL is sunk and the other 21 BLs of the word sit at a divider from `VDD`. Plate lines are cut per word, so `VPP` reaches one word's 22 cells | 2 |
| Access device | `nfet_10v0_asym`, 8/0.6 µm in two fingers, drain at CN, on the Candidate 1 thin-oxide capacitor. No 6 V device carries `VPP` alone | 2, 3 |
| Selectors and level shifters | 6 V devices only, with a 10 V drain-extended NMOS wherever a `VDD`-driven gate sits above `VPP`/2. The high-side switch is two series 6 V PMOS on a shared `VPP`/2 tap. Every gate has a DC drive, on or off | 2 |
| Ratings | Every graded terminal pair stays inside its screen at every corner: 284 pairs on 69 devices, before and after breakdown, selected and unselected. The stock card's formed-bit fall is direct at 188 corners and completes at the other 52, all at −40 °C, only under a relaxed convergence tolerance, so the margins there are provisional; the relaxation moves a stiff peak by up to 0.11 V. Over the direct corners the tightest margins are 0.12 V on the last feed resistor and 0.147 V on the follower's gate to source, a provisional 4 V screen; among the 70 pairs whose grid maximum is at one of the 52, the least is 0.25 V | 3, 6 |
| Limiter | Three 36-square `ppolyf_u_1k_6p0` sections: 83 to 144 kΩ recorded. About 105 µA into a short at the lowest resistance and about 60 µA at the highest (corrected 2026-12-27, #928: 105 µA is not a minimum) | 4 |
| Loss before breakdown | At 8.5 V and 85 °C, 3.3 to 7.2 µV with intact neighbours and 17.7 to 20.6 µV with 21 formed neighbours, at DC. 1 µs after select the intact oxide is 0.01 to 0.48 V below `VPP`, the worst at ss, −40 °C | 4 |
| Pump current | 39 to 81 µA at DC before breakdown; 118 to 191 µA over the pulse; 153 to 200 µA peak including the edges | 5 |
| `VPP` off or ramping | The read path and idle program path stay in screen with `VPP` at zero, rising and falling, with intact cells and with formed peers. With the addressed bit formed, the stock card completes 188 of 240 corners in screen at the default tolerance and the other 52, all at −40 °C, in screen under the step tolerance; those 52 are provisional. The `cjsw` and `fcs` cards are in screen at all 240 | 6 |
| Higher set point | Not covered. At `VDD` = 3.0 V, 9 V on `VPP` uses the whole 6 V screen of the high-side resistor ends | 4 |
| Word-select edge | Not faster than 200 ns from 0 to `VDD` or back, until #932 shows otherwise. The feed resistor's margin is 0.12 V at that edge | 2, 3, 8 |

## 2. Array and drive

Keep the 64 × 176 organization, two blocks of 88, each with 64 local row
pre-drivers. Each row selects one of four independent final WL/PL drivers per
block, so there are 512 final drivers. Never connect two words' plates. Use
176 BL returns, inhibit networks and isolated read taps. Decode and latch the
address in `VDD` logic per [the protocol](compact-macro-decision.md#4-control-protocol).

| Operation | PL | WL | BL | VB |
|---|---|---|---|---|
| Addressed bit | Ballasted `VPP` | Source follower enabled | Pulled to VSS | VSS |
| Other 21 in word | Same | Same | Switched divider from `VDD` | VSS |
| Other 63 on addressed BL | Clamped low | Low | Same return | VSS |
| Other rows on inhibited columns | Clamped low | Low | Same divider | VSS |
| Other seven column groups | Clamped low | Low | Low | VSS |
| Read | Clamped low | Selected word pulled up from `VDD` | Its 22 BLs connected to separate sense inputs | VSS |
| Idle | Clamped low | Low | Low | VSS |

So the class that shares `VPP` with the addressed cell is the first of
[section 2.5 of the organization record](compact-macro-decision.md#25-shared-lines-and-a-programming-session):
21 cells per word. #927 reports their disturb on its own.

### Cell and pitch implications (not yet a handoff)

Use `cap_nmos_03v3` W/L = 1/0.28 µm, gate CN. The access `nfet_10v0_asym`
is 8/0.6 µm total, two 4 µm fingers, gate WL, sources BL, bulk VB. Route the
centre drift drain to CN. The [two-finger PCell precedent](../layout/README.md#sourcedrain-assignment-deliberate)
faces the opposite way in Candidate 2. Do not exchange D and S on this device.

The [#924 pitch](../layout/compact_cell_pitch/README.md) of 7.315 × 3.905 µm
and its 0.322 mm² estimate assume the 6.0 V Minimum access device and would
**no longer apply** if this circuit is adopted; #929 has been told. The
array of this cell is drawn and measured (#929,
[`layout/compact_macro_array/README.md`](../layout/compact_macro_array/README.md)):
**6.3 × 25.3 µm per cell, 173.4 µm² per bit, a 1203.87 × 1622.81 µm outline
and 1.954 mm²**, which exceeds the organization record's section 6 outline in
both directions. The row pitch is set by MDN.14 (6.0 µm from the access
device's drift region to any deep n-well), LPW.3 and DN.2b, not by wiring.
Besides the access change, the original cell straps the capacitor diffusions
to PL but its tap to VB. For positive PL, isolate the capacitor p-well in a deep
n-well per word, tie both wells and both diffusions to PL, and keep the
access bulk at VSS. This avoids putting the programming voltage across a
3.3 V diffusion-to-substrate junction. The deep-well junction to substrate
now sees PL. No shared tap across words or to VB. Re-establish the pitch,
area, well isolation, native DRC and LVS. An isolated plate that cannot be
built and verified this way reopens this decision. No size or design-rule
exception is assumed.

### Driver circuit

The names match the [bench generator](../sim/compact-macro-bias/run_experiment.py).
Access instances `bit` and `peer` share the active word. `col` and `other`
share the return and inhibit BLs respectively, with a different word. `far`
shares neither. Prefix `u` denotes a deselected word driver. All 10 V devices
use two fingers at L = 0.6 µm and W = 8 µm total except `clamp` at 24 µm. The
6 V devices use L = 0.7 µm N or 0.55 µm P, W = 4 µm unless stated. All
resistor sections are `ppolyf_u_1k_6p0`, W = 1 µm, matching the
[`poly_res=1k` wafer option](run3-macro-1k-and-hv10-pullup-decision.md).
Lengths below are in µm. Use the isolated high-Rs poly option with the well
at `VDD` for the high-side strings. The low-side strings use VSS. The pinned
KLayout PCell `ppolyf_u_high_Rs_resistor` in `klayout_api_cells/res.py`
provides the 5/6 V and deep n-well options. Verify terminal C in extraction.

| Function | Connection and sizing |
|---|---|
| PL level shift | Three equal 80 sections from `VPP` to the extended drain of `shift` (10 V N, gate `VDD`). Its source goes through `switch` (6 V N, gate select) to ground. The first tap PG drives `pass`. Select sinks the chain, giving about `VPP`/3 of P overdrive. Deselect pulls PG back to its source through the first section. |
| PL select | Two series 6 V P, W = 8 µm each. `pass` (source and well `VPP`, gate PG, drain MID), then `casc` (source and own n-well MID, gate CAS, drain TOP). Three 36 sections from TOP to PL, `clamp` (10 V N, drain PL) to VSS. |
| WL | `VPP` through three 40 sections to the drain of `follow` (10 V N, gate select). The source has a 120 section to VSS and an 80 section to WL (well at `VDD`). The series feed limits charging current when the plate collapses. The source section and bleed keep a negative WL excursion off the follower gate. `read` (6 V P) pulls up from `VDD` during read. `clear` (24 µm 6 V N) resets WL. |
| BL | `bllow` or `inhlow` (12 µm 6 V N) returns the line. For inhibit, a 12 µm 6 V P above a 16 section and a 4 µm 6 V N below a 64 section drive the junction of the two resistors. This leaves headroom for negative CN coupling on release. The 6 V N read switch is off during the pulse. |
| Disconnected `VPP` and CAS | One global string of four 300 sections to VSS discharges the pin. Its middle tap CAS, `VPP`/2, biases all 512 `casc` gates and draws no DC gate current. One global capacitive divider, 30 pF from `VPP` to CAS and 10 pF from CAS to VSS, lets CAS follow the rail edges. The off gate PG has a DC path to its own source even with the pin disconnected. |

**Why a 6 V cascode.** The stock shuttle deck cannot pass a `pfet_10v0_asym`
(MDN.17 against MDN.10e and MDP.9d, [documented here](run3-macro-1k-and-hv10-pullup-decision.md#1-premise-and-operator-ruling)),
and one 6 V P cannot block `VPP`. With the driver off, MID rests near CAS plus
a PMOS threshold and the two devices share the rail. With it on, `casc` has
about `VPP`/2 of gate overdrive. `hold`, a diode-connected 6 V P (W = 4 µm)
in the MID well, charges MID from CAS. The record gives `pass` and `casc`
drain-to-source peaks of 5.10 V and 5.37 V against 6 V.

**Why the CAS capacitors.** The resistor string alone cannot charge 512
cascode gates and MID wells during a rail ramp. CAS then lags, and at SS,
−40 °C the deselected pass device saw 7.57 V on a 6 µs ramp before select.
The upper capacitor is larger because the driver load sits in parallel with
the lower one. Both are ideal capacitors in the bench, with a 6 V screen each.
Their construction (for example stock MIM), rating, area and extracted value
are open for #932.

Each `casc` n-well is tied to MID, so it is separate from the `VPP` well of
`pass`. The cascode has not been drawn or run through DRC and LVS.

**Why the follower source resistor.** When `VPP` falls during a request with
formed peers on the plate, coupling pulls WL below ground. With the follower
source on WL, SS, −40 °C, 3.6/8.75 V put 4.085 V on its gate against the 4 V
screen. With the 80 section the follower's reverse gate-to-drain peak is
3.85 V over the grid, at ss, −40 °C, 3.6/8.75 V while `VPP` falls with formed
peers on the plate (section 3). While the follower drives the word line,
the section carries no DC load current. During read the WL pull-up drives a
DC path through the section and the 120-square bleeder, which is a `VDD`
load: a settled probe at SS, −40 °C, `VDD` 3.6 V, `VPP` 8.75 V gave WL
3.57036 V, FS 2.14141 V and 13.4408 µA from WL to FS. A heavier WL bleed or
a shorter feed also cleared the screen, but cost programming current or
raised the pulse peak above 250 µA.

**Word-select edge assumed by the benches.** The final word-select node, which
drives the `shift` path and the `follow` gate, does not cross 0 to `VDD` (or
back) in less than **200 ns** in any bench. That is at most 18 V/µs at
`VDD` = 3.6 V for a linear edge. A faster rise couples through the
follower's gate–drain capacitance and lifts the last feed resistor further
above its well. At SS, −40 °C, `VDD` 3.0 V, `VPP` 8.75 V that end-to-well
voltage is 6.47 V with a 20 ns rise, 6.05 V with 80 ns, 5.96 V with 120 ns
and 5.88 V with 200 ns, against the 6 V screen. Over the grid the margin at
200 ns is 0.12 V (section 3). Whether 200 ns is a sufficient limit over PVT
is established only for the edges the benches drive. A limit, if adopted,
belongs in the pre-driver: the pad-side controller cannot be relied on to
provide it.

Drive every logic-controlled gate to `VDD` or VSS. PG always has a resistive
drive. With `VDD` valid, release the read path before releasing the PL clamp,
then assert bit inhibit and word select. On release turn select off, clear
WL, then clamp PL and restore BL idle levels. Keep BUSY high until these
settle. Keep PL clamped throughout read, even when `VPP` is at zero. This
avoids tying a `VDD`-driven read switch drain directly to a `VPP` well. The
[test timings](../sim/compact-macro-bias/README.md) exercise this order. A
driver would also have to implement non-overlap and be checked for actual
slew and recovery. #928 owns the read circuit beyond the isolation switches.

## 3. What every device sees over PVT

The grid is typical, ff, ss, fs and sf at −40, 27, 85 and 125 °C, `VDD` 3.0,
3.3 and 3.6 V, and `VPP` 8.09, 8.49, 8.5 and 8.75 V: 240 corners. Ten benches
run on it. Seven cover all 240 corners and three, `lossbp`, `lossbt` and
`lossbx`, cover only the 60 corners at −40 °C, so 1,860 corners are planned in
all. The `dc` bench holds the rails and sweeps
the cell states: intact neighbours and the addressed cell intact, then three
filament resistances, each with intact and with 21 formed neighbours. Its
pre and post columns are before and after breakdown. The `tran` bench reads,
pulses for 4 µs and reads again through the rail edges. Eight loss benches
drop `VPP` with intact cells, with formed peers and with the addressed bit
formed: the stock card, two modified cards, the held well and the stock card
again under two relaxed convergence tolerances. The method, the reduced array
model and every timing are in the
[bench notes](../sim/compact-macro-bias/README.md). The records keep every
planned corner in its denominator, with a ledger row per corner. Of the
1,860 planned corners, **1,808 are in screen and none is over a screen**. The `dc`,
`tran`, `loss`, `lossf`, `lossbs` and `lossbc` benches are complete. The
other 52 are the stock card's `lossb` at −40 °C, where it stops with a
timestep error (section 6); the two step-tolerance benches complete the 60
cold corners each, all in screen, and cover those 52.

| Bench | In screen | Over | Missing or incomplete | Planned |
|---|---:|---:|---:|---:|
| dc | 240 | 0 | 0 | 240 |
| tran | 240 | 0 | 0 | 240 |
| loss | 240 | 0 | 0 | 240 |
| lossf | 240 | 0 | 0 | 240 |
| lossb | 188 | 0 | 52 | 240 |
| lossbs | 240 | 0 | 0 | 240 |
| lossbc | 240 | 0 | 0 | 240 |
| lossbp (−40 °C) | 60 | 0 | 0 | 60 |
| lossbt (−40 °C) | 60 | 0 | 0 | 60 |
| lossbx (−40 °C) | 60 | 0 | 0 | 60 |
| **All benches** | 1808 | 0 | 52 | 1860 |

The incomplete corners are named in the records' ledgers, each with the engine's diagnostic. `lossb` is the formed-bit fall (section 6); its incomplete corners are kept in the denominator and not replaced. `lossbt` and `lossbx` are the same card and circuit under a relaxed convergence tolerance (section 6); they complete the 52 and are provisional there.

### Terminal pairs

Every pair of every device, as an absolute voltage, against the screen of
section 7. The table gives, over the records' columns, the pair of each
device that comes closest to its screen: DC before and after breakdown, the
pulse including read, idle and the edges, the stock-diode supply-loss
sequences and the formed-bit fall. On a drain-extended device the reverse
drain-to-source (`rev`) and gate-to-drain (`gdrev`) screens count as pairs
here too.
The formed-bit column takes the largest reading of the stock card and the
`fcs` and `cjsw` sensitivity cards, and names the bench in its corner. It
does not include the 52 corners where the stock card stops at the default
tolerance and completes only under the step tolerance (section 6). Over those
corners 70 of the 284 pairs read higher than their direct maximum, by at most
0.133 V (`inhup0_ab`), and the least margin is 0.25 V; the
[reconciliation](../sim/compact-macro-bias/records/20261227-054122-53c2bd3-reconciled.md)
lists every pair with both maxima. Those margins are provisional. The records' own tables have all 284 pairs. Prefix `u` is the deselected driver;
`bit`, `peer`, `col`, `other` and `far` are the access devices of the
addressed cell, a formed neighbour, a cell on the return, a cell on an
inhibited column and a cell sharing no line. A resistor's pairs are its two
ends to each other and each end to its well or substrate.

| Device | Screen V | Worst pair V | Margin V | Pair | Column | Corner |
|---|---:|---:|---:|---|---|---|
| rail0 | 6 | 5.75 | 0.25 | ac | DC pre | typical 85 3 8.75 |
| rail1 | 6 | 5.64565 | 0.3544 | bc | Formed-bit fall | sf 125 3.6 8.75 (lossb) |
| rail2 | 6 | 5.64565 | 0.3544 | ac | Formed-bit fall | sf 125 3.6 8.75 (lossb) |
| rail3 | 6 | 4.62078 | 1.379 | ac | Formed-bit fall | sf 125 3.6 8.75 (lossb) |
| castop | 6 | 4.73041 | 1.27 | castop | Loss | sf 125 3 8.75 |
| casbot | 6 | 4.61824 | 1.382 | casbot | Formed-bit fall | fs -40 3.3 8.75 (lossbc) |
| div0 | 6 | 5.75007 | 0.2499 | bc | Pulse | ss 85 3 8.75 |
| div1 | 6 | 5.75007 | 0.2499 | ac | Pulse | ss 85 3 8.75 |
| div2 | 6 | 5.74999 | 0.25 | ac | Pulse | ss 85 3 8.75 |
| shift | 4 | 3.60615 | 0.3939 | gs | Loss | ss -40 3.6 8.75 |
| switch | 6 | 3.60001 | 2.4 | dg | Loss | typical 85 3.6 8.75 |
| pass | 6 | 5.10323 | 0.8968 | ds | Pulse | ss 27 3.6 8.75 |
| casc | 6 | 5.37173 | 0.6283 | ds | Pulse | typical -40 3.6 8.75 |
| hold | 6 | 4.7304 | 1.27 | ds | Loss | sf 125 3 8.75 |
| lim0 | 6 | 5.75 | 0.25 | ac | DC pre | typical 85 3 8.75 |
| lim1 | 6 | 5.75 | 0.25 | ac | DC pre | typical 85 3 8.75 |
| lim2 | 6 | 5.75 | 0.25 | ac | DC pre | typical 85 3 8.75 |
| clamp | 4 | 3.74099 | 0.259 | gdrev | Formed-bit fall | ss 85 3.6 8.75 (lossb) |
| feedr0 | 6 | 5.79351 | 0.2065 | bc | Pulse | ss -40 3 8.75 |
| feedr1 | 6 | 5.83701 | 0.163 | bc | Pulse | ss -40 3 8.75 |
| feedr2 | 6 | 5.88052 | 0.1195 | bc | Pulse | ss -40 3 8.75 |
| follow | 4 | 3.853 | 0.147 | gs | Loss | ss -40 3.6 8.75 |
| iso0 | 6 | 4.18973 | 1.81 | bc | Loss | ss -40 3.6 8.75 |
| read | 6 | 4.18973 | 1.81 | ds | Loss | ss -40 3.6 8.75 |
| clear | 6 | 3.6514 | 2.349 | dg | Loss | ss 85 3.6 8.75 |
| bleed0 | 6 | 2.26966 | 3.73 | ab | Loss | fs 125 3.6 8.75 |
| isolation | 10 | 8.75 | 1.25 | isolation | DC pre | typical 85 3.6 8.75 |
| pwell | 10 | 8.75 | 1.25 | pwell | DC pre | typical 85 3.6 8.75 |
| mwell | 10 | 8.75 | 1.25 | mwell | DC pre | typical 85 3.6 8.75 |
| udiv0 | 6 | 5.75 | 0.25 | ac | DC pre | typical 85 3 8.75 |
| udiv1 | 6 | 5.75 | 0.25 | ac | DC pre | typical 85 3 8.75 |
| udiv2 | 6 | 5.75 | 0.25 | ac | DC pre | typical 85 3 8.75 |
| ushift | 4 | 3.6 | 0.4 | gs | Pulse | typical 85 3.6 8.75 |
| uswitch | 6 | 2.84503 | 3.155 | ds | DC pre | fs 27 3.6 8.75 |
| upass | 6 | 5.15388 | 0.8461 | ds | Loss | ss 27 3.6 8.75 |
| ucasc | 6 | 4.61412 | 1.386 | dg | Formed-bit fall | fs -40 3 8.75 (lossbc) |
| uhold | 6 | 2.03306 | 3.967 | ds | Formed-bit fall | sf 125 3 8.75 (lossb) |
| ulim0 | 6 | 3.64128 | 2.359 | ac | Loss | ss -40 3.6 8.75 |
| ulim1 | 6 | 3.62753 | 2.372 | ac | Loss | ss -40 3.6 8.75 |
| ulim2 | 6 | 3.61379 | 2.386 | ac | Loss | ss -40 3.6 8.75 |
| uclamp | 4 | 3.60164 | 0.3984 | gdrev | Pulse | ss 125 3.6 8.75 |
| ufeedr0 | 6 | 5.7506 | 0.2494 | bc | Loss | ff 125 3 8.75 |
| ufeedr1 | 6 | 5.75118 | 0.2488 | bc | Loss | ff 125 3 8.75 |
| ufeedr2 | 6 | 5.75173 | 0.2483 | bc | Loss | ff 125 3 8.75 |
| ufollow | 10 | 8.7625 | 1.238 | ds | Pulse | sf 125 3.6 8.75 |
| uiso0 | 6 | 3.62647 | 2.374 | bc | Loss | sf 125 3.6 8.75 |
| uread | 6 | 3.62647 | 2.374 | ds | Loss | sf 125 3.6 8.75 |
| uclear | 6 | 3.62647 | 2.374 | dg | Loss | sf 125 3.6 8.75 |
| ubleed0 | 6 | 0.0131501 | 5.987 | ab | Loss | sf 125 3.6 8.09 |
| uisolation | 10 | 0.0024526 | 9.998 | uisolation | Pulse | sf 125 3.6 8.75 |
| upwell | 10 | 8.75 | 1.25 | upwell | DC pre | typical 85 3.6 8.75 |
| umwell | 10 | 4.35019 | 5.65 | umwell | DC pre | ff 85 3.6 8.75 |
| bllow | 6 | 3.60139 | 2.399 | dg | Loss | ss 125 3.6 8.75 |
| blsense | 6 | 3.6 | 2.4 | gb | Pulse | typical 85 3.6 8.75 |
| inhlow | 6 | 3.60006 | 2.4 | dg | Loss | ss -40 3.6 8.75 |
| inhsense | 6 | 3.6 | 2.4 | gb | Pulse | typical 85 3.6 8.75 |
| blhigh | 6 | 3.61034 | 2.39 | ds | Formed-bit fall | sf 27 3.6 8.09 (lossb) |
| blup0 | 6 | 0.999999 | 5 | ac | Pulse | typical 27 3.6 8.75 |
| bldown0 | 6 | 0.999999 | 5 | ac | Pulse | typical 27 3.6 8.75 |
| blsink | 6 | 0.999999 | 5 | ds | Pulse | typical 27 3.6 8.75 |
| inhhigh | 6 | 3.61776 | 2.382 | ds | Formed-bit fall | ff -40 3.6 8.75 (lossbs) |
| inhup0 | 6 | 3.58278 | 2.417 | ac | Loss | sf -40 3.6 8.75 |
| inhdown0 | 6 | 2.95654 | 3.043 | ac | Loss | sf 125 3.6 8.75 |
| inhsink | 6 | 3.6 | 2.4 | gs | DC pre | typical 85 3.6 8.75 |
| bit | 4 | 3.61363 | 0.3864 | gb | Loss | sf -40 3.6 8.75 |
| peer | 4 | 3.61363 | 0.3864 | gb | Loss | sf -40 3.6 8.75 |
| col | 4 | 0.999999 | 3 | gs | Pulse | typical 27 3.6 8.75 |
| other | 4 | 2.95654 | 1.043 | gs | Loss | sf 125 3.6 8.75 |
| far | 4 | 0 | 4 | gs | DC pre | typical 85 3.6 8.75 |
**Reading the margins.** The table gives each device's pair with the least
margin under its own screen, so on a drain-extended device it is a 4 V gate
or source pair, not the drain. Three things set the tightest 6 V margins,
and none is a switching device:

- **`VPP` less `VDD` across a resistor end to its well.** Every high-side
  string with its well at `VDD` sees this: 5.75 V at 8.75 and 3.0 V, 0.25 V
  under the screen. It is set by the supply range, not by the circuit, and
  it is what an unfiltered `VPP` ripple or a higher set point would spend.
- **The select edge across the last feed resistor.** The follower's
  gate–drain coupling puts 5.88 V on it at SS, −40 °C, 3.0/8.75 V with the
  200 ns edge, 0.12 V under the screen. A slower edge or a shorter feed
  buys margin at the cost the previous section names.
- **The cascode sharing the rail.** `casc` sees 5.37 V and `pass` 5.10 V
  drain to source. With the driver off they share `VPP` within a threshold.
- **The formed-bit fall.** It sets the worst pair of nine devices, `rail1`,
  `rail2`, `rail3`, `casbot`, `clamp`, `ucasc`, `uhold`, `blhigh` and
  `inhhigh`. It raises `clamp`'s worst screened pair, gate to drain reversed,
  by 9.98 mV over the first record's figure (3.74099 against 3.73101 V,
  leaving 0.259 V), and none of the other eight by more than 0.5 mV. The
  smallest 6 V margin among them is 0.354 V, on the ends of the rail string to
  their well at sf, 125 °C, 3.6/8.75 V. It also raises the selected MID well's
  forward voltage, which has no screen, to 0.494 V at ss, −40 °C, 3.6/8.09 V
  (`cjsw` card), against 0.344 V in the first record. All of these are over
  completed corners; the stock card's stopped corners are not among them.

The tightest 4 V margin is the second smallest in the table: the follower's
gate to source reaches 3.853 V at ss, −40 °C, 3.6/8.75 V while `VPP` falls
with formed peers, 0.147 V under its screen. That is the 3.6 V select drive
on a source pulled below ground. `shift`, `clamp`, `ushift` and `uclamp`
reach 3.6 V gate to source, but the clamps come closer to their screen gate
to drain reversed: `clamp` 0.259 V under and `uclamp` 0.398 V under. `bit`
and `peer` reach 3.614 V gate to bulk, 0.386 V under. These 4 V screens are provisional (section 7). Every
10 V drain pair peaks at 8.91 V (`follow`, drain to bulk, on the pulse),
1.09 V under its screen.

### Direction and junctions

| Probe | Peak | Bench and corner |
|---|---:|---|
| bitfwd V | 0.715847 | lossf ss -40 3.6 8.75 |
| bitgdrev V | 3.54342 | lossbs ff -40 3.6 8.09 |
| bitrev V | 0.728312 | loss ss -40 3 8.75 |
| blhighfwd V | 0 | dc typical 85 3.6 8.75 |
| bllowfwd V | 0.0106559 | lossbc sf 125 3.6 8.09 |
| blsensefwd V | 0.0106559 | lossbc sf 125 3.6 8.09 |
| blsinkfwd V | 0.00924573 | lossbc typical 85 3.6 8.09 |
| cascfwd V | 0.227964 | lossbs ss -40 3.6 8.09 |
| clampfwd V | 0.494624 | lossbc ss -40 3.6 8.09 |
| clampgdrev V | 3.74099 | lossb ss 85 3.6 8.09 |
| clamprev V | 0.494624 | lossbc ss -40 3.6 8.09 |
| clearfwd V | 0.596191 | lossf ss -40 3 8.75 |
| colfwd V | 0.0192397 | loss sf 125 3.6 8.09 |
| colgdrev V | 0.00324666 | tran sf 125 3.6 8.09 |
| colrev V | 0.999999 | tran typical 27 3.6 8.75 |
| farfwd V | 4.21897e-18 | lossf fs 85 3 8.75 |
| fargdrev V | 4.21897e-18 | lossf fs 85 3 8.75 |
| farrev V | 4.21897e-18 | lossf fs 85 3 8.75 |
| followfwd V | 0.302143 | lossf ss -40 3.6 8.75 |
| followgdrev V | 3.85218 | lossf ss -40 3.6 8.75 |
| followrev V | 2.17438 | loss sf -40 3.6 8.75 |
| holdfwd V | 0.720976 | loss ss -40 3.6 8.75 |
| inhhighfwd V | 0 | dc typical 85 3.6 8.75 |
| inhlowfwd V | 0.0158926 | lossb sf 27 3.6 8.09 |
| inhsensefwd V | 0.0158926 | lossb sf 27 3.6 8.09 |
| inhsinkfwd V | 0.0201449 | tran ff 27 3.6 8.09 |
| mwellfwd V | 0.49412 | lossbc ss -40 3.6 8.09 |
| otherfwd V | 0.0192116 | loss sf 125 3.6 8.09 |
| othergdrev V | 0.00324667 | tran sf 125 3.6 8.09 |
| otherrev V | 2.95626 | lossf sf 125 3.6 8.75 |
| passfwd V | 0.852309 | lossf ss -40 3 8.75 |
| peerfwd V | 0.701369 | loss ss -40 3.6 8.75 |
| peergdrev V | 3.46206 | tran sf -40 3.6 8.75 |
| peerrev V | 3.41355 | loss sf -40 3.6 8.09 |
| pwellfwd V | 6.51804e-09 | lossbc ss -40 3 8.75 |
| readfwd V | 0.0950629 | tran ss -40 3 8.75 |
| shiftfwd V | 0.00615428 | lossf ss -40 3.6 8.75 |
| shiftgdrev V | 3.60614 | lossf ss -40 3.6 8.75 |
| shiftrev V | 0.2374 | tran fs 85 3.6 8.75 |
| switchfwd V | 0.00615428 | lossf ss -40 3.6 8.75 |
| ucascfwd V | 0.00269347 | tran fs 125 3.6 8.09 |
| uclampfwd V | 0.00164296 | tran ss 125 3.6 8.75 |
| uclampgdrev V | 3.60164 | tran ss 125 3.6 8.75 |
| uclamprev V | 0.00164296 | tran ss 125 3.6 8.75 |
| uclearfwd V | 0.0264671 | loss sf 125 3.6 8.09 |
| ufollowfwd V | 0.0131501 | loss sf 125 3.6 8.09 |
| ufollowgdrev V | 0.00125233 | lossb ff 85 3 8.75 |
| ufollowrev V | 0.00189665 | loss sf 125 3.6 8.75 |
| uholdfwd V | 0.719957 | lossbc ss -40 3 8.75 |
| umwellfwd V | 0.0419397 | lossf ss -40 3.6 8.75 |
| upassfwd V | 0.00478966 | lossbc fs -40 3.6 8.09 |
| upwellfwd V | 6.51804e-09 | lossbc ss -40 3 8.75 |
| ureadfwd V | 0 | dc typical 85 3.6 8.75 |
| ushiftfwd V | 7.02561e-08 | lossbc ss -40 3 8.75 |
| ushiftgdrev V | 3.6 | tran typical 85 3.6 8.75 |
| ushiftrev V | 0.328863 | loss fs 125 3.6 8.75 |
| uswitchfwd V | 7.02561e-08 | lossbc ss -40 3 8.75 |
| peak µA | 2309.57 | lossf ss 125 3.6 8.75 |
| program µA | 2309.57 | lossf ss 125 3.6 8.75 |
| read_current µA | 11.3845 | tran ff 125 3.6 8.75 |
| idle µA | 10.8114 | tran ff 125 3.6 8.75 |
| float V | 0.00267858 | tran ff 85 3 8.75 |
| pl_float V | 0.0687843 | tran ss 125 3 8.75 |
| pl_off V | 0.0687838 | lossb ss 125 3 8.09 |
| wl_off V | 3.57892 | tran sf -40 3.6 8.75 |
| blmax V | 0.132405 | tran ff 125 3.6 8.75 |
| inhmax V | 2.86686 | lossf sf -40 3.6 8.75 |
| blsensemax V | 1 | tran typical 85 3.6 8.75 |
| inhsensemax V | 1 | tran typical 85 3.6 8.75 |

Greatest reverse drain-to-source (`rev`) and gate-to-drain (`gdrev`) voltage on the drain-extended devices, both against the 4 V screen, and the largest forward junction voltage per MOS and well (`fwd`), over every bench. `dc` rows are before and after breakdown.


Forward excursions of the access, pass, clamp and well junctions have no
qualified limit; the table gives the largest forward voltage the records
measured for each. The four current probes are in µA; every other row is V. A peak named `lossbs` or `lossbc` is the `fcs` card's or
the `cjsw` card's; where all three complete, those cards differ from the
stock card by at most 0.147 V on any graded pair (section 6). Injection needs a pulsed-current, duration, well
resistance and latch-up check that the blocking-voltage class cannot supply.

## 4. Limiter and the voltage lost before breakdown

**Size.** Three 36-square sections of 1 kΩ/sq poly, 108 kΩ by nominal sheet
resistance. Recorded over the grid the operating-point resistance, drop
divided by ballast current with an intact cell, is **83.2 kΩ at fs, 125 °C,
3.0/8.09 V and 144.0 kΩ at ss, −40 °C, 3.6/8.75 V**. The design target is
110 µA from the ballast into a short, reserving current for the drivers and
leakage inside the parent's 250 µA. That needs at least 8.75 V / 110 µA =
79.55 kΩ, so the target is met at every recorded corner, and the ballast's
DC current stays at or below 94.2 µA with the −3σ filament (1.225 kΩ).
Segmentation into three sections keeps each end within 0.25 V of its screen
(section 3). Both ends relative to the well are tested separately.

**What the limiter does not limit.** After PL collapses, the inhibited
columns can feed the addressed bit from `VDD` through formed peers, and the
plate's stored charge bypasses the DC limit while the filament forms. With
21 formed neighbours the addressed filament draws up to 371 µA at ff, −40 °C,
3.6/8.75 V at −3σ, against 52 µA at +3σ and 106 µA at the median. Keep these
currents separate in any compliance or filament study (#926).

**Steady loss at 8.5 V and 85 °C.** The loss is `VPP` − (PL − CN). The `dc`
bench measures both drops before dividing by current, so the table lists
each leakage term with its source. The selected intact cell carries no DC
current in the model: its oxide is a capacitor and the LDMOS models disable
gate tunnelling, so its reading is the solver's zero. The peer current is per
formed neighbour, multiplied by 21 in the balance. The well current is the
plate's deep n-well to substrate. The clamp current is the residual, which
leaves PL through the PL clamp's off-state drain.

| Process | VDD | Formed peers | Selected pA | Peer pA | Well pA | Clamp pA | Ballast pA | Switch kΩ | Limiter kΩ | Cell loss µV |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| typical | 3.0 | 0 | 2.77556e-05 | 0 | 9.80812 | 20.6112 | 30.4193 | 3.10217 | 106.387 | 3.33173 |
| typical | 3.0 | 21 | 0 | 6.24611 | 9.80812 | 20.6106 | 161.587 | 2.94748 | 106.388 | 17.6683 |
| typical | 3.3 | 0 | 0 | 0 | 9.80812 | 20.6112 | 30.4193 | 3.10106 | 106.387 | 3.33164 |
| typical | 3.3 | 21 | 0 | 6.24597 | 9.80812 | 20.6105 | 161.584 | 2.94647 | 106.388 | 17.6678 |
| typical | 3.6 | 0 | 0 | 0 | 9.80812 | 20.6111 | 30.4192 | 3.10022 | 106.388 | 3.33158 |
| typical | 3.6 | 21 | 0 | 6.24584 | 9.80812 | 20.6112 | 161.582 | 2.94567 | 106.387 | 17.6673 |
| ff | 3.0 | 0 | 2.77556e-05 | 0 | 11.1518 | 70.7698 | 81.9216 | 2.49861 | 85.1816 | 7.19268 |
| ff | 3.0 | 21 | 0 | 6.24634 | 11.1518 | 70.7701 | 213.095 | 2.44366 | 85.1813 | 18.6823 |
| ff | 3.3 | 0 | -2.77556e-05 | 0 | 11.1518 | 70.7697 | 81.9215 | 2.49789 | 85.1817 | 7.19203 |
| ff | 3.3 | 21 | -2.77556e-05 | 6.24613 | 11.1518 | 70.7695 | 213.09 | 2.44297 | 85.1818 | 18.6811 |
| ff | 3.6 | 0 | 0 | 0 | 11.1518 | 70.7698 | 81.9216 | 2.49733 | 85.1816 | 7.19153 |
| ff | 3.6 | 21 | 0 | 6.24598 | 11.1518 | 70.7696 | 213.087 | 2.44243 | 85.1816 | 18.6802 |
| ss | 3.0 | 0 | 0 | 0 | 8.4644 | 17.1923 | 25.6567 | 3.90327 | 127.594 | 3.3743 |
| ss | 3.0 | 21 | 0 | 6.24595 | 8.4644 | 17.1927 | 156.822 | 3.68888 | 127.593 | 20.5884 |
| ss | 3.3 | 0 | 0 | 0 | 8.4644 | 17.1923 | 25.6567 | 3.90148 | 127.594 | 3.37424 |
| ss | 3.3 | 21 | -2.77556e-05 | 6.24585 | 8.4644 | 17.1918 | 156.819 | 3.68726 | 127.594 | 20.5879 |
| ss | 3.6 | 0 | -2.77556e-05 | 0 | 8.4644 | 17.1923 | 25.6567 | 3.90011 | 127.594 | 3.37422 |
| ss | 3.6 | 21 | 0 | 6.24576 | 8.4644 | 17.1926 | 156.818 | 3.68597 | 127.593 | 20.5874 |
| fs | 3.0 | 0 | 0 | 0 | 11.1518 | 57.122 | 68.2738 | 3.46193 | 85.1816 | 6.05675 |
| fs | 3.0 | 21 | 0 | 6.24603 | 11.1518 | 57.1216 | 199.44 | 3.39486 | 85.182 | 17.6704 |
| fs | 3.3 | 0 | 2.77556e-05 | 0 | 11.1518 | 57.122 | 68.2738 | 3.4606 | 85.1816 | 6.05635 |
| fs | 3.3 | 21 | 0 | 6.2459 | 11.1518 | 57.1223 | 199.438 | 3.39354 | 85.1814 | 17.6696 |
| fs | 3.6 | 0 | 0 | 0 | 11.1518 | 57.122 | 68.2738 | 3.45956 | 85.1816 | 6.05605 |
| fs | 3.6 | 21 | -2.77556e-05 | 6.24579 | 11.1518 | 57.1216 | 199.435 | 3.39242 | 85.1816 | 17.669 |
| sf | 3.0 | 0 | -2.77556e-05 | 0 | 8.4644 | 17.2831 | 25.7475 | 2.77729 | 127.594 | 3.35779 |
| sf | 3.0 | 21 | 0 | 6.24618 | 8.4644 | 17.2828 | 156.917 | 2.59615 | 127.594 | 20.4301 |
| sf | 3.3 | 0 | -2.77556e-05 | 0 | 8.4644 | 17.2831 | 25.7475 | 2.77634 | 127.593 | 3.35775 |
| sf | 3.3 | 21 | 0 | 6.24603 | 8.4644 | 17.283 | 156.914 | 2.59526 | 127.593 | 20.4296 |
| sf | 3.6 | 0 | 2.77556e-05 | 0 | 8.4644 | 17.2831 | 25.7475 | 2.77561 | 127.594 | 3.35773 |
| sf | 3.6 | 21 | 0 | 6.2459 | 8.4644 | 17.2827 | 156.911 | 2.59464 | 127.594 | 20.429 |

Over the whole grid the steady loss is 0.16 to 126 µV with intact neighbours
and 1.6 to 326 µV with 21 formed neighbours. The formed neighbours raise it
by the peer current through the same 85 to 128 kΩ, not by a lower resistance.
Switch resistance, `pass` and `casc` together, is 2.44 to 5.01 kΩ.

**Loss 1 µs after select.** The steady figures are leakage times resistance,
and they are small because the model has no oxide leakage. The `tran` bench
samples the intact oxide voltage 1 µs after select begins, with 21 formed
neighbours and before formation: **7.66 to 8.74 V, so 0.01 to 0.48 V below
`VPP`**. The largest loss is at ss, −40 °C, 3.0/8.75 V; ss and sf lose up to
0.48 V and 0.41 V, typical at most 0.16 V, and ff and fs under 0.04 V. The DC
solution at the same state has PL
within a µV of `VPP`, so this is not the limiter: it is the intact cell's
floating CN still settling through its own access device, 1.232 fF against a
megaohm-scale on-resistance where `VDD` and WL are lowest. The protocol
allows a 1 µs pulse, and at that width the oxide has not reached `VPP` at the
slow corners. How that trades against formation is #926's.

**Model limits on the loss.** No measured high-field capacitor leakage,
layout leakage or pump source resistance is available here. The DC solver
uses a 0.1 pA absolute tolerance and `gmin` = 10⁻¹³ S. A short pulse also
loses charging time.

**Higher set point.** A rail above 8.75 V, including any higher setting from
[gf180-charge-pump#369](https://github.com/2AMLogic/gf180-charge-pump/issues/369),
is **not covered**. At `VDD` = 3.0 V even 9 V on `VPP` would already use the
entire 6 V screen of the high-side resistor ends to their wells, and the
limiter would need re-sizing for the current target.

## 5. Supply budget

The macro estimate is the selected driver's pin current plus 511 times the
idle driver's pin current plus the single rail bleeder. This counts all 512
PL switches and WL feeds, including the off-state devices, and the CAS
divider's charging current behind the bleeder. It uses the same off-driver
load for all words. The [reduced array model](../sim/compact-macro-bias/README.md#counting-devices)
documents that approximation. #931 must repeat it with extraction.

| Load | Recorded | Where |
|---|---:|---|
| Steady `VPP` current before breakdown, whole macro | 39.0 to 80.9 µA | ss −40 °C 3.0/8.09 to ff 125 °C 3.6/8.75 |
| of which the PL level-shift divider of the selected driver | 25.3 to 47.0 µA | same corners |
| of which the rail bleeder and CAS divider | 5.1 to 9.5 µA | |
| of which one idle driver, before its 511 copies | 0.004 to 0.75 nA | |
| `VPP` current over the 4 µs pulse, neighbours formed | 118 to 191 µA | sf 125 °C 3.0/8.09 to ff 125 °C 3.6/8.75 |
| `VPP` peak over the whole transient, edges included | 153 to 200 µA | ff −40 °C 3.0/8.09 to ss 125 °C 3.6/8.75 |
| `VPP` current while reading | 6.1 to 11.4 µA | sf −40 °C 3.0/8.09 to ff 125 °C 3.6/8.75 |
| `VPP` current idle between requests | 5.7 to 10.8 µA | same corners |

The steady figure is within the parent's 250 µA at 8.09 to 8.75 V. The
10 µA observation covers just one corner and is below every figure here, so
the pump must be specified by its 250 µA curve for this macro. The pulse
figure is the ballast into the −3σ filament plus the dividers; the filament
current that the inhibited columns supply from `VDD` is not in it.

## 6. Ratings with `VPP` off or ramping

The parent record asks that with `VPP` at 0 V, floating, or anywhere up to
the top of its range, every device of the read path and the idle program path
stay within rating. The benches start with `VDD` on and `VPP` at zero, read
while the pin rises, program, and read again while it falls and after it is
left floating. A bench switch disconnects the pin twice more while reading.
The transient starts from a discharged pin and does not measure the decay of
a fully charged disconnected supply. `VDD` first and `VDD` last is assumed;
operation with `VDD` absent is not qualified.

| Probe | dc | tran | loss | lossf | lossb | lossbs | lossbc |
|---|---|---|---|---|---|---|---|
| peak µA | — | 199.954 (ss 125 3.6 8.75) | 2309.53 (ss 125 3.6 8.75) | 2309.57 (ss 125 3.6 8.75) | 2309.57 (ss 125 3.6 8.75) | 2309.57 (ss 125 3.6 8.75) | 2309.43 (ss 125 3.6 8.75) |
| float V | — | 0.00267858 (ff 85 3 8.75) | 0.00212724 (fs -40 3 8.75) | 0.00212716 (fs -40 3 8.75) | 0.00206536 (fs 27 3 8.75) | 0.00212712 (fs -40 3 8.75) | 0.00212687 (fs -40 3 8.75) |
| pl_float V | — | 0.0687843 (ss 125 3 8.75) | 4.58025e-07 (ss 125 3 8.75) | 0.0655907 (ss 125 3 8.75) | 0.0687842 (ss 125 3 8.75) | 0.0687842 (ss 125 3 8.75) | 0.0687842 (ss 125 3 8.75) |
| pl_off V | — | 0.0655902 (ss 125 3 8.75) | 7.44852e-14 (fs 125 3.6 8.75) | 0.0655902 (ss 125 3 8.75) | 0.0687838 (ss 125 3 8.75) | 0.0687838 (ss 125 3 8.75) | 0.0687838 (ss 125 3 8.75) |
| wl_off V | — | 3.57892 (sf -40 3.6 8.75) | 3.57892 (sf -40 3.6 8.75) | 3.57892 (sf -40 3.6 8.75) | 3.57043 (sf 27 3.6 8.75) | 3.57892 (sf -40 3.6 8.75) | 3.57892 (sf -40 3.6 8.75) |
| blmax V | — | 0.132405 (ff 125 3.6 8.75) | 0.000902538 (ss 125 3 8.75) | 0.00167446 (ss 125 3 8.49) | 0.0976803 (ff 125 3.6 8.75) | 0.0976803 (ff 125 3.6 8.75) | 0.0976803 (ff 125 3.6 8.75) |
| inhmax V | — | 2.86506 (sf -40 3.6 8.75) | 2.86553 (sf -40 3.6 8.75) | 2.86686 (sf -40 3.6 8.75) | 2.86473 (sf 27 3.6 8.75) | 2.8667 (sf -40 3.6 8.75) | 2.86667 (sf -40 3.6 8.75) |
Each cell gives the peak over the bench's recorded corners and the corner it occurred at. `float` and `pl_float` are the pin and plate line 1.4 µs after the pin was left floating; `pl_off` and `wl_off` are the plate and word line 80 ns into the run with the pin grounded; `blmax` and `inhmax` are the bit line and inhibited line over the pulse. `peak` in the loss benches is the current the forced 500 ns rail edge drives into the dividers and wells. It is not a pump requirement.

Over `loss` and `lossf`, all 480 corners are in screen. Left floating, the
pin rests under 2.2 mV and the plate line under 66 mV; with the pin grounded
the plate line is under 66 mV and the word line between 2.92 and 3.58 V. The
largest stress these sequences add is the follower's reverse gate-to-drain
voltage of 3.85 V (section 3). Over the formed-bit fall with the `cjsw`
card and with the `fcs` card all 240 corners are in screen. Neither stands for
the stock card at the 52 corners where it stops; there the stock card is read
under the step tolerance (below).

**The formed-bit fall over the grid.** Records `20261226-181922-78dff8a`,
`20261226-185040-1a6d61e` and `20261226-193113-0ec9916` run the sequence
over the 240-point grid three ways, each changing only the selected driver's MID well diode: the
stock card (`lossb`), the stock card with `fcs = 0.95` (`lossbs`) and the
stock card with `cjsw = 0` (`lossbc`). The stock card completes 188
corners. At the other 52, all at −40 °C (12 each at typical, ff and fs, 8
each at ss and sf), it stops with `timestep_too_small` between 10.749 and
10.833 µs, 0.25 to 0.33 µs after `VPP` has reached zero, once the well's
forward voltage has reached about 0.29 V. That is the stock card's
linearization point for the sidewall depletion capacitance at −40 °C,
`fcs` (0.5) times the sidewall potential. The corners stay in the `lossb`
ledger as incomplete. Solver options do not reach the end, and `cshunt`
reaches it only by changing the readings with its value
([method](../sim/compact-macro-bias/README.md#the-formed-bit-supply-loss-at-40-c)).

**The two cards are sensitivity evidence, not a bound.** `fcs = 0.95` and
`cjsw = 0` keep the stock current and change the sidewall capacitance. Their
differential capacitances lie above and below the stock card's, but that does
not order the charge, or the voltages in the coupled circuit. A single diode
with the `MID_WELL` geometry, driven by a source at ss, −40 °C
([method](../sim/compact-macro-bias/README.md#the-formed-bit-supply-loss-at-40-c)),
holds 21.816 fC at 0.29 V forward with the stock card, 20.620 fC with `fcs`
and 6.302 fC with `cjsw`: the stock charge exceeds both. From 0.28675 to
0.28700 V the stock charge steps by 1.215 fC, the `fcs` card's by 0.0194 fC.
That step is at the stock linearization point, where the stock runs stop.
Swept in 0.05 mV steps, the same diode's charge is discontinuous at each
temperature tried, with the step changing sign: +1.199 fC at 0.28685 V at
−40 °C, +0.570 fC at −20 °C, −0.084 fC at 0 °C, −1.007 fC at 0.245 V at
27 °C, −3.143 fC at 85 °C and −4.739 fC at 125 °C. The stock card completes
the corners at 27 °C and above despite these steps, so a step alone does not
explain why only cold corners stop; this record does not establish why.
None of the eight cold corners the stock card completes drives the well
forward (`mwellfwd` = 0), so they do not test the cards in this regime.

**The held bench is also sensitivity evidence.** `lossbp` keeps the stock
card and clamps the selected MID well at 0.2848 V, 2 mV short of the cold
step. All 60 cold corners complete in screen
([record](../sim/compact-macro-bias/records/20261226-215345-c614bdd.md)). Once
the clamp acts it carries current that the circuit does not have, so the
later node voltages are not the stock card's. Neither it nor the `fcs` card,
with or without an added voltage allowance, bounds the stock card.

Over the corners where the stock card completes, the records give:

| Comparison | Corners | `mwellfwd` below stock | `mwellfwd` above stock | Largest difference |
|---|---:|---|---|---|
| `fcs` card less stock card | 188 | 153 | 0 (35 equal) | 25.1 mV low, typical 125 °C 3.3/8.09 V |
| `cjsw` card less stock card | 188 | 40, all at 125 °C | 148 | 22.0 mV low, typical 125 °C 3.0/8.09 V; 17.7 mV high, ss 27 °C 3.0/8.09 V |

At SS, −40 °C, 3.6/8.75 V, where the stock card stops, `fcs = 0.7` and
`fcs = 0.9` read `mwellfwd` 0.483149 V and 0.480582 V and `cjsw = 0`
0.493075 V. All three are modified cards. The largest `mwellfwd` over the grid
is 0.494 V at ss, −40 °C, 3.6/8.09 V (`cjsw` card) and 0.481 V at ss, −40 °C,
3.3/8.09 V (`fcs` card). Over completed corners, among graded pairs the
`cjsw` card differs from the stock card by at most 0.147 V (`pass_db`, sf,
27 °C, 3.0/8.75 V) and the `fcs` card by at most 0.016 V; the peak pin
current is 2309.4 to 2309.6 µA in all three. The first formed-bit record's
comparison table is reduced again in
[`20261226-181922-78dff8a-corrected`](../sim/compact-macro-bias/records/20261226-181922-78dff8a-corrected.md):
the original reported the smallest rather than the largest difference in each
direction.

**The stock card under the step tolerance.** Of the 240 corners, 188 are
direct stock-card results and 52 are the stock card's under a relaxed
convergence tolerance
([reconciliation](../sim/compact-macro-bias/records/20261227-054122-53c2bd3-reconciled.md)).
The step defeats the Newton iteration, not the circuit: the stock card and the
`fcs` card give the same voltages below the step, and no method, order or
tolerance tried lets ngspice cross it except the convergence test itself. With
`vntol` = 10 mV and `abstol` 10 or 100 µA the iteration is declared converged
across the step and the same card, circuit and stimulus run to the end
([method](../sim/compact-macro-bias/README.md#the-stock-card-under-the-step-tolerance)).
Over the 60 cold corners two such tolerance pairs agree to 0.28 mV. At the 52
corners every pair is in screen, the stock card's well voltage is below the
`fcs` card's in all 52, by at most 3.95 mV, and the largest is 0.4812 V at ss,
−40 °C, 3.6/8.09 V. **These margins are provisional.** At the eight cold corners
where the stock card completes at the default tolerance the relaxed benches
repeat it to within 0.11 V on every probe; the largest difference, `casc_ds` at
ss, −40 °C, 3.0/8.75 V, is on a pair that peaks before the step, where the
`fcs` card at the default tolerance is the stock card's reading. Of the 284
pairs, 70 have their grid maximum at a step-tolerance corner; the least margin
among those pairs is 0.25 V, on the ends of the unselected rail string to their
well at ff, −40 °C, 3.0/8.75 V, which the supply range sets; the next pair has
0.37 V, on the access gates at ff, −40 °C, 3.6/8.09 V. The fall is a corner of
the protocol: `VPP` may be removed during a pulse (section 5 of the
organization record). The intact and
formed-peer falls, `loss` and `lossf`, are complete and in screen. The fleet
admitted few launches while these ran, its launch reservations holding more
vCPU than the shared budget, which is why the cards ran as three campaigns.

**A forced fast rail edge is a voltage stress test.** The rail rises and
falls in 500 ns in the loss benches. That shows the devices take the edge; it
does not show that the pump maintains the imposed rail under that load.

## 7. Device limits

Treat all readings as terminal voltages. The [device inventory](cell-candidates.md)
establishes voltage classes. [OI-A](breakdown-detect-decision.md) notes the
13.98 nm gate oxide in the 10 V NMOS model. Extending the drain to block
10 V does nothing to establish a 10 V gate rating. These are the screens the
bench grades against.

| Devices | Pairs | Screen used | Basis and remaining checks |
|---|---|---|---|
| `nfet_10v0_asym` | DS, DG, DB | 10 V | Drain blocking class. Treat the DB junction separately for forward conduction. |
| Same | Reverse DS and DG, GS, GB, SB | 4 V | Provisional design ceiling near the logic swing. Confirm reverse operation, source junction and both gate limits before signoff. |
| `nfet_06v0`, `pfet_06v0` | DS, DG, DB, GS, GB, SB | 6 V | Nameplate for all six magnitudes. Includes both BL networks and the WL read path. |
| `ppolyf_u_1k_6p0` | AB, AC, BC | 6 V | A and B are ends, C is the underlying well or substrate. Area designation only, including to C by assumption. Confirm construction and lifetime limits per [OI-5](supply-domains-decision.md). |
| Plate, `VPP` and MID wells | Deep n-well or n-well to substrate | 10 V reverse | Provisional. Forward voltage is probed and has no qualified limit. Check isolation in layout. |

The only intended oxide breakdown is at the addressed storage capacitor.
Its two diffusions and p-well are shorted, as are the p-well and deep
n-well. Their differential is zero. The voltage across the intact storage
oxide is a programming or disturb stimulus. It is excluded from the
surviving-device screens, including for the peers whose dose #927 owns.

**Injection remains open.** Forward excursions of the access, pass and clamp
junctions need pulsed current, duration, well resistance and latch-up checks.
The blocking-voltage class cannot qualify them.

The voltage screens do not qualify arbitrary edge rates, local wiring
overshoot or operation with `VDD` absent. The sense ports are driven through
100 kΩ from 1 V as stimuli; read margin and timing are for #928.

## 8. Open items handed on

- **The stock card's cold formed-bit corners** (#925): `lossb` stops at 52
  corners at −40 °C at the default tolerance. The same card completes them
  under the step tolerance, in screen, with the relaxation's 0.11 V effect on a
  stiff peak measured; those margins are provisional until a default-tolerance
  run finishes there or the operator accepts the tolerance.
- **Cell pitch and isolation** (#929, #930): #929 measured the pitch of
  this cell with its per-word deep n-well at 6.3 × 25.3 µm (173.4 µm² per
  bit, 1.954 mm² for the array), outside the organization record's outline,
  and drew and verified the isolation on the stock decks (native DRC clean on
  the array's own geometry, native LVS matched, one plate net per word).
  Whether the outline moves or the cell shrinks is open for #930.
- **CAS capacitors** (#932): construction, rating, area and extracted value.
  The bench uses ideal 30 pF and 10 pF.
- **Word-select edge** (#932): a 200 ns limit, or a measured slew with the
  feed resistor's margin re-read against it.
- **Oxide voltage against time** (#926): the 1 µs loss of section 4, and the
  currents the inhibited columns supply after collapse.
- **Disturb** (#927): the dose on the 21 intact peers, whose oxide sees
  6.46 to 8.17 V at DC in this bench. A disturb failure reopens inhibition
  and segmentation.
- **Extracted supply current** (#931): repeat section 5 with extraction.
- **Pump source resistance and `VPP` ripple**: not modelled; they spend the
  0.25 V margin of the high-side resistor ends first.
- **Forward injection and latch-up**: section 3's forward voltages have no
  qualified limit.

## Decision

Propose for ratification: the PL-driven scheme, the `nfet_10v0_asym` access
device at 8/0.6 µm with its drain at CN, the 6 V selectors and level
shifters with the 10 V drain-extended NMOS of section 2; the three-section
108 kΩ limiter; the screens of section 7; and the 200 ns word-select edge as
a limit on #932 until it shows otherwise. A higher `VPP` set point than
8.75 V is outside this record. The stock card's stress in the formed-bit fall
at the 52 cold corners is covered only under the step tolerance and is
provisional there (section 6). Nothing is ratified here.

## References

- #922; #925; #923 to #934. Records
  `sim/compact-macro-bias/records/20261226-154523-aacd2bb.md`,
  `sim/compact-macro-bias/records/20261226-181922-78dff8a.md`,
  `sim/compact-macro-bias/records/20261226-185040-1a6d61e.md`,
  `sim/compact-macro-bias/records/20261226-193113-0ec9916.md` and
  `sim/compact-macro-bias/records/20261227-054122-53c2bd3.md`; bench
  `sim/compact-macro-bias/README.md` and `run_experiment.py`.
- `spec/compact-macro-decision.md` sections 2.5, 5 and 7;
  `spec/program-bias-scheme-proposed-decision.md`;
  `spec/run3-macro-1k-and-hv10-pullup-decision.md`;
  `spec/breakdown-detect-decision.md` (OI-A);
  `spec/supply-domains-decision.md` (OI-5).
- `design/breakdown/breakdown_params.spice`;
  `layout/compact_cell_pitch/README.md` (#924);
  `layout/cell_candidate1/pex/README.md`.
- `2AMLogic/gf180-charge-pump` #369 (public gf180 canary; set point only).
