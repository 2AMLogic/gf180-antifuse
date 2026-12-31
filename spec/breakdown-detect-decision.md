# Decision Record: Breakdown-Detect Front End, Sensed Quantity, Circuit and Targets

**Status**: Design-stage decision, proposed (part 2 of 7 of #783, issue #814).
It chooses the sensed quantity and the circuit of the breakdown-detect front
end and fixes the targets and the port list that parts 3 to 7 (#815 to #819)
build to. Nothing is drawn or simulated here: every figure of the front end
itself arrives with a later part and is entered here by revision. It relaxes
no ratified line and changes no register; the `spec/architecture.md` section
1.2 interlock stays as it is, `READ_EN` low for the whole armed state.
**Date**: 2026-12-07
**Scope**: Issue #814. Circuit and measurement content only. Statements about
files were read against this tree at `4ae22aef` on 2026-12-07, the sibling
`2AMLogic/gf180-comparator` at `cc289f9b` (2026-12-05), the models of the
pinned open_pdks `f6eeac7d`, and PR #796's revision of
`spec/time-to-breakdown-decision.md` at `3fd2533f` on `feature/issue-780`
(its section 7.7); re-verify before relying on one.

> **Every signature figure is conditional on the ASSUMED breakdown statistics**
> of `design/breakdown/breakdown_params.spice`: the filament median and spread
> and every kinetics number are `assumed`, nothing is `measured`. The readings
> quoted here are not a prediction of gf180 silicon.
>
> **Kinds of figure in this record.** A **reading** is a value of a cited
> record. A **derived** value is computed here from readings and stated
> inputs. A **target** is a bound that a later part measures against and is
> not a result. An **assumption** is a design input with no record behind it,
> labelled where it stands.

## 1. Question

The time-to-breakdown capture of #780 (PR #796) counts `clk` cycles from the
rise of `prog_en` and records the bin closed by the first eligible rising
edge that samples `bd_detect` high. The die has
no signal to drive it (`spec/time-to-breakdown-decision.md`). Part 1 (#813)
recorded what the program leg shows at breakdown; this part chooses what to
sense, with which circuit, and fixes the numbers the rest of #783 is measured
against.

## 2. Answer

| Item of #814 | Decision | Section |
|---|---|---|
| 1. Candidates compared | The **ballast drop**, `V(RB_TOP) - V(BL)`: the leg current developed across the committed ballast. It has the largest voltage separation (0.5232 V at the worst case) and an intact reading of 0 V at every pad voltage | 4 |
| 2. Devices | Two switched resistor chains in `ppolyf_u_2k_6p0`, switches and input pair in `nfet_10v0_asym`, a 6 V `nfet_06v0` comparator tail, and 3.3 V devices for the remaining stages. At the 9.85 V pin the input pair sees 9.85 V gate-to-bulk. Its 10 V drain-extension rating leaves the gate-oxide limit open (OI-A). Section 5.4 lists the other terminal stresses. Every resistor element is within its area designation across its body in its **settled** states only; the transient across each element on first enable and at charged re-enable, bottom and top, is open (OI-B, OI-C), as are the on-state switch and comparator-input values that follow from it. **No detector device relies on the #775 acceptance**; the other open rating is the resistor body's limit to the substrate, which the committed ballast already faces | 5.4 |
| 3. Threshold element | A **dedicated static comparator**, asynchronous, with no clock and no bias input; the threshold is a ratio of the two chains. The public `gf180-comparator` is not reused. No shared instrument of `gf180-ws-run3` #17 is used | 5.2 |
| 4. Targets | Trip point 0.30 V nominal, inside 0.15 to 0.45 V; latency at most 20 ns (0.4 `clk` at 20 MHz only; the ns limit holds at any clock); blind interval at most 30 ns (0.6 `clk` at 20 MHz only; the ns limit holds at any clock, so 0.6 `clk` of a 53 ns period, 31.8 ns, is not permitted); assertion at least 2 `clk` cycles of the operating capture clock (section 6) or until `PROG_EN` falls; a low of at most 0.3 V before the pulse | 6 |
| 5. Bench-observable level | `BD_DET` on one pad of the standalone frame, a spare bidirectional site | 7 |
| 6. Bias and reference | None from outside: the threshold is ratiometric in the resistor chains, the comparator is self-biased from `VDD`. Quiescent current at most 0.1 µA from `VPP` and 1 µA from `VDD` outside a pulse | 5.5 |
| 7. Area and pads | Present on the three standalone variants (at most 15,000 µm², one pad); absent on the compact nine-bit demo, whose capture input is tied low; the shared Run 3 die decides in its own repository | 8 |
| 8. Port list | `.subckt bd_detect PROG_EN RB_TOP BL VDD VSS BD_DET`; `program_leg` gains the tap port `RB_TOP` | 9 |

The third acceptance criterion of #814 does not apply: the signature record
shows observables that separate (section 3), so parts 3 to 7 proceed.

## 3. The basis: what the signature record shows

The signature record is
[`sim/breakdown-detect/records/20261206-200123-88ec26f.md`](../sim/breakdown-detect/records/20261206-200123-88ec26f.md):
the committed path (pad, `program_leg`, the `ls_hv06` / `pg_n06` selectors,
the nine drawn cells, site (1,1) wrapped by the breakdown element) at 5
process bundles, 3 temperatures, 3 `VDD` values and 5 pad voltages from 9.50
to 9.85 V, 225 units per deck, each holding an intact copy and seven formed
copies at the fixed filament draws z = -3 to +3 (1.225 to 81.66 kohm). The
`sig_bl` deck is the path as the top wires it, BL-driven, and every figure
below is its reading unless a table says otherwise.

| Fact | Reading | Where in `20261206-200123-88ec26f` |
|---|---|---|
| Observables that separate an intact cell from a broken-down one at every corner and quantile | 6 of 6, 225 of 225 units each | section 2 |
| Observables with one common threshold over the whole 9.50 to 9.85 V ladder | 5 of 6; `V(RB_TOP)` has none, it follows the pad | section 2 |
| The formed reading that binds every worst case | the +3-sigma draw, 81.66 kohm, at the lowest pad voltage or the slowest corner | section 2 |
| The intact line's charging puts every observable on the formed side until | 8 ns (10 ns for `V(BL)`); the excursion reaches 5.9667 V across the ballast, 7.1717 V across the switch, 1.7 mA in the `VPP` feed and 0.9 mA in the BL branch | section 3 |
| `RB_TOP` and the switched line settle | 2 to 4 ns and 6 to 10 ns after `PROG_EN` | section 3 |
| The formed readings are flat from 15 ns to the deadline | the signed separation is within 3 % of its 50 ns value from 15 ns on | section 6 |

So an on-die detector has a signal, and the bench-side alternative
(OPEN-D4) is not the only route on a die that carries the front end.

## 4. Candidates compared (item 1)

Settled readings over every unit and draw, as wired. Per-pad separations and
the binding unit of each worst case are in section 2 of
`20261206-200123-88ec26f`.

| Candidate | Intact, settled | Formed, settled, z = -3 .. +3 | Worst-case separation | One threshold over the ladder | Valid from | What sensing it takes | Verdict |
|---|---|---|---|---|---|---|---|
| Ballast drop, `V(RB_TOP) - V(BL)` | 0 V | 0.5232 .. 5.5376 V | 0.5232 V | yes: 0.2616 V | 8 ns | two matched chains across the committed ballast; no series element and nothing in the pad feed | **chosen** |
| Switched line through a divider, `V(BL)` | 9.500 .. 9.850 V | 4.021 .. 9.269 V | 0.231 V | yes: 9.3846 V | 10 ns | a chain on `BL` and a reference that follows the pad, so a second chain from `VPP` | rejected |
| Leg current, `VPP` feed | -1.2e-11 .. 3.9e-09 A | 8.7e-05 .. 7.3e-04 A | 8.7e-05 A (2.24e4x) | yes: 4.326573e-05 A | 8 ns | a series element in the pad feed, or a mirror on the switch's gate drive | rejected |
| Switch drop, `V(VPP) - V(RB_TOP)` | 0 V | 0.0222 .. 0.2179 V | 0.0222 V | yes: 0.0111 V | 8 ns | two chains, from `VPP` and from `RB_TOP` | rejected |
| `V(RB_TOP)` alone | 9.500 .. 9.850 V | 9.283 .. 9.827 V | -0.327 V | no | none | a threshold per pad voltage | rejected |

**Choice: the ballast drop.** The reasons, in order of weight:

1. **It is the largest voltage signal.** 0.5232 V at the worst case against
   0.231 V for `V(BL)` and 0.0222 V for the switch drop, and the intact
   reading is 0 V at every pad voltage, so the comparison is between a fixed
   differential and zero, not between a level and a reference that has to
   follow the pad.
2. **It is the leg current, already developed.** The BL-branch current
   (8.7e-05 .. 7.3e-04 A formed, at most 4.9e-10 A intact, same record)
   flows through the committed ballast, whose hand-calculated range is 5,476
   to 10,610 ohm over PVT (`spec/leg-design-record.md` section 2,
   provisional). At the binding current, 87 µA, the ballast gives 0.5232 V
   where a 1 kohm sense resistor would give 0.087 V. The current has the
   largest ratio, 1.76e5x, and sensing the drop keeps that ratio without
   adding an element.
3. **Sensing the feed current needs a series element in the committed path.**
   A resistor between the pad and the leg drops 0.73 V at the 7.3e-04 A draw
   (7 % of the pin bound, taken off the programming voltage at the
   low-resistance draws) to give a 43 mV threshold signal, and sags the leg's
   supply by 1.7 V during the 1.7 mA edge (derived: the resistor's value
   times the record's readings); `spec/run3-bench-plan.md` V1 already
   records that a 2 to 3 ns edge at the ballast input costs the 0.999 cell the
   one-cycle endpoint. A mirror on the switch would take its gate drive
   from the leg's level shifter, which pulls the switch's gate to `VSS` when
   on (`design/netlists/program_leg.spice`): the gate-to-source voltage is
   the pad voltage, 9.85 V at the pin bound on a 6 V device (derived). That
   is the leg's own recorded condition, 8.02 V at the 8.40 V level
   (`spec/hv-pad-protection-decision.md`, record `20261206-080413-7963c3c`),
   and a detector device relying on it would rely on an overstress that
   #775 does not cover. The master switch also works in the triode region,
   0.0222 to 0.2179 V across it when formed, which a saturation copy would
   not mirror.
4. **The feed is the dirtier of the two currents**: it carries the level
   shifter's pull-up current, an edge peak of 1.7 mA against 0.9 mA in the BL
   branch, and an intact floor of 3.9 nA at hot corners against 0.49 nA
   (same record).
5. **`V(BL)` through a divider has the tighter window and an idle problem.**
   Its threshold lies 0.115 V (9.500 - 9.3846 V) below the lowest intact
   line, 1.2 % of the level (the whole intact-to-formed gap is 0.231 V,
   section 3 of the record), so the divider and its reference must agree to about 1 % while the
   reference tracks the pad. Before the pulse the line sits at 2.811 to
   3.184 V (section 3 of the record), below the threshold: the comparison
   reads "formed" whenever `PROG_EN` is low unless it is gated. It is also
   the last to become valid, at 10 ns.

The PL-driven deck (`sig_pl`, a bench swap) gives the same verdicts for the
ballast drop: separation 0.5575 V, a fixed threshold valid from 8 ns (section
2 of the record). The choice does not depend on the drive orientation; the
targets below use the as-wired readings because the committed top wires
BL-driven.

## 5. The circuit (items 2, 3 and 6)

The front end is one block, `bd_detect`, beside the program leg. It taps two
nodes of the leg, `RB_TOP` (a new port) and `BL` (an existing port), and
returns one VDD-level signal, `BD_DET`. It takes `PROG_EN` as its enable and
as the reference for its blanking. It has no clock port: the decision is
asynchronous to `clk`, as #783 requires.

```
RB_TOP --[RTP1]--[RTP2]--+---- SDP ----> comparator (+), trips when V(SDP) > V(SDN)
                        |
                     [RBP] 0.4 Mohm
                        |
                    XSWP  nfet_10v0_asym, gate on PROG_EN
                        |
                       VSS

BL    --[RTN1]--[RTN2]--+---- SDN ----> comparator (-)
                        |
                     [RBN] 0.416 Mohm
                        |
                    XSWN  nfet_10v0_asym, gate on PROG_EN
                        |
                       VSS

SDP, SDN --> [ nfet_10v0_asym pair, 3.3 V mirror load, gain stage, inverter ] --> CMP
CMP, PROG_EN --> [ output gate: forced low while PROG_EN is low and for the blind
                   interval; then CMP; hold at least 2 `clk` cycles once high, or until
                   PROG_EN falls ] --> BD_DET
```

### 5.1 Sense element: two switched chains

- **Each chain**: 2 Mohm nominal of `ppolyf_u_2k_6p0`, the body the ballast
  uses, in three series elements: two of 0.8 Mohm from the node and one of
  0.4 Mohm to the switch, with the tap between them at one fifth of the
  node: 1.97 V at the 9.85 V pin (derived). The `BL` chain's bottom element
  is 0.416 Mohm, 4.0 % larger than the `RB_TOP` chain's, so its tap sits at
  a fraction 3.16 % larger (2.03 V); that is the threshold (section 5.2).
- **Three elements, not one.** Each top element sees two fifths of the node
  voltage once settled, 3.94 V at the pin bound, inside the body's 6.0 V area
  designation; the first-pulse transient is not bounded by it (OI-C). One 1.6 Mohm element would see 7.88 V.
- **The switches are open outside the pulse.** With `PROG_EN` low the chains
  are no path from `RB_TOP` or `BL` to `VSS`. This is a requirement, not a
  convenience:
  - The read leg is a current comparator that needs `I_sneak_max < I_ref <
    I_prog_min` (`spec/architecture.md` section 4). For the committed
    Candidate 1 the sneak floor is at most 9.8192e-12 A (its 1.10 V corner)
    and the worst-case `I_prog_min` is 8.35 µA (its 0.90 V corner) (record
    [`20261009-020137-66efd11`](../sim/cell-breakdown-model/records/20261009-020137-66efd11.md),
    conditional on the same assumed parameters). A 2 Mohm path would draw
    about 0.5 µA at the 0.90 to 1.10 V read range (0.45 to 0.55 µA,
    derived; at the 9.85 V pin bound it would be 4.925 µA, a program-time
    figure). That current is added to the
    bit line's and consumes read margin; whether it reads as a programmed
    cell depends on the chosen `I_ref` (`spec/architecture.md` section 4
    defines the comparison). The repository's nominal bench uses
    `I_REF = 1e-6` A (`sim/program-read-legs/benches.py:31`), above 0.5 µA,
    so 0.5 µA alone does not flip that bench's decision, but it is far above
    the 9.8e-12 A sneak floor and is taken from the margin to `I_ref`.
  - The bit-line test path measures intact cells and calibration rungs
    directly on the same bus (`spec/run3-test-path-decision.md`).
  - Before the pulse the leg's nodes float where leakage leaves them; the
    chains must not define them.
- **The switches and the input pair are drain-extended 10 V devices.** After a pulse on an
  intact cell the switched line stays charged near the pad voltage, because
  the leg's switch is off and only leakage drains it
  (`spec/run3-test-path-decision.md` section 2). Everything tied to `RB_TOP`
  or `BL` sees the pin voltage whatever `PROG_EN` is, and with the chains
  open every element of a chain, its tap included, floats to that voltage.
  A 3.3 V comparator input cannot be connected to a tap.
- **What the chains load.** Inside a pulse the `BL` chain's current, 4.9 µA
  nominal and 7.07 µA at the pin bound at the fast sheet and 125 C (derived,
  next item), flows through the ballast. The intact drop becomes 38 mV
  nominal and at most 75 mV over the ballast's range (7.07 µA x 10,610 ohm); the formed readings rise by about
  0.02 V at the binding case. The `VPP` feed gains both chains' current,
  9.85 µA nominal and 14.1 µA at the bound (7.07 + 7.02 µA), against a
  formed minimum of 87 µA.
- **The chain current at the PVT extreme** (derived). The fast sheet
  resistance is 0.8 of typical (`sm141064.ngspice:475`) and the temperature
  factor is `1 - 0.001669823 x dT + 0.00000374326 x dT^2`, 0.87 at 125 C
  (`sm141064.ngspice:38888-38894`; `spec/leg-design-record.md` lines 64-67),
  together 0.69636 of the typical value at 25 C. With the nominal totals of
  2.000 Mohm (`RB_TOP` chain) and 2.016 Mohm (`BL` chain) the current at
  9.85 V is **7.07 and 7.02 µA**; with the drawn 2 µm width and the PDK's
  effective-width and length corrections it is about 6.91 and 6.86 µA. Both
  exceed the 6.5 µA per-chain target of section 6. Meeting it takes a larger
  total resistance (about 2.2 Mohm nominal, which also raises the tap
  capacitance below), or a miss reported with its corner: #815 meets the
  target or reports the miss; it is not relaxed here.
- **The taps lag their nodes** by the chain's own RC. The PDK puts half of
  each resistor body's oxide capacitance on **each end**, the tap included
  (`sm141064.ngspice:38906-38912`, pinned `f6eeac7d`), so the tap of the
  `RB_TOP` chain next to `SDP` carries half the 0.8 Mohm and half the
  0.4 Mohm element. Hand estimate from drawn area at the 2 µm width:
  `(800 + 400) µm x 2 µm / 2 x 0.0885 fF/µm^2` = **106 fF**, against the
  0.32 Mohm of the top and bottom elements in parallel: **34 ns** for the
  single-node time constant and **23 ns** at the 0.68 crossing factor of the
  binding two-to-one overdrive, before the chain's other node and the
  comparator's input capacitance (derived, not measured). That is more than
  the 20 ns latency target of section 6 on its own. This record therefore
  does not claim the target is met by this divider: **#815 either identifies
  a divider geometry with a smaller tap capacitance** (for example less body
  area adjoining each tap; a lower total resistance would shorten the time
  constant but conflicts with the divider current of the previous item)
  **or records the feasibility gap** against
  the 20 ns latency and the 30 ns blind interval, with the corner. The
  chains also add their switches' junction capacitance and their bodies'
  capacitance to the substrate on `RB_TOP` and `BL`. #815's decks measure
  the edge of the committed path with the front end attached.

### 5.2 Threshold element: a dedicated static comparator

A continuous-time differential pair into a current-mirror load, a second gain
stage and an inverter, on `VDD`, enabled through its tail current by
`PROG_EN`. The pair is `nfet_10v0_asym` (section 5.1); the load, the gain
stage, the inverter and everything after them are `nfet_03v3` /
`pfet_03v3`. Input-referred offset: at most 15 mV (target, section 6).

**The threshold is a ratio of the chains.** The `BL` chain taps at a
fraction 3.16 % larger than the `RB_TOP` chain's. With `S` the ballast drop
and `k` = 1/5, the comparator's input is `k` x (`S` - 0.0316 x `V(BL)`), and
it trips when `S` exceeds 0.0316 x `V(BL)`: 0.300 V at the 9.50 V pad and
0.311 V at 9.85 V (derived). The threshold so moves with the pad as the
record's own per-pad midpoints do, 0.2616 to 0.2714 V over the ladder, and
it needs no bandgap, no reference voltage and no pad.

**Why not the public `2AMLogic/gf180-comparator` at a pinned commit**
(`cc289f9b`: `.subckt comparator_dut vinp vinn clk ibias dout doutb vdd vss`,
3.3 V +-10 % on `nfet_03v3` / `pfet_03v3`, per its `design/comparator.spice`
and `manifests/integrator.json`):

1. **It is a strobed dynamic latch**, `clk` low resets and high evaluates,
   with the outputs held between strobes (its `spec/consumers.md`). It yields
   a decision per strobe, not the asynchronous level that #783 asks for and
   that PR #796 section 7.7 samples on every eligible `clk` edge. Strobing
   it from `clk` would add up to one period, 50 ns at 20 MHz, a whole capture
   bin, before its own decision time of at most 1.5 ns (2.034 ns post-layout
   worst).
2. **It needs a bias current**, `ibias`, and the die has no bias source for
   the program phase: the read leg's `IREF` is a bench pad and serves reads.
   A bias pad or a bias generator would be a second new block.
3. **Its inputs are 3.3 V devices at a 1.65 V common mode.** The taps here
   float to the pad voltage when the chains are open; a 3.3 V input pair
   cannot connect. Its latch also kicks back 8.49 to 14.58 mV into a 1 kohm
   source post-layout (its target table); the chains present about 0.3 Mohm.
4. **It is 20,596 µm² placed** (`manifests/integrator.json`), and the
   compact demo has no headroom at its placed route's floorplan (section 8),
   for a decision that needs 50 mV-class margins and not its 3 mV-class
   offset.
5. **It is not yet T1** (9 of 11 T1 items met,
   `spec/time-to-breakdown-decision.md` section 5.3; `maturity.rung` is null
   in its integrator manifest).

The margins here do not need its offset grade (2.994 to 3.795 mV 3-sigma
whole-comparator, its `spec/consumers.md`); a dedicated element of about
2,000 µm² is enough, which is the reason a second comparator is drawn.

**No shared instrument of `2AMLogic/gf180-ws-run3` #17 is used.** The shared
platform plans a frequency counter, a CBCM drive and a current measurement
that routes a DC current to `gf180-current-adc`'s converter and reads it
through the counter. The detect is a one-bit threshold with a nanosecond
latency, not a current measurement: the integrating converter answers in
milliseconds (`spec/time-to-breakdown-decision.md` section 5.3). The
standalone frame's reserved `current_adc_site` and its `BLG_SENSE` tap are
for that converter and stay untouched. Neither block is a second design of
the other.

### 5.3 Blanking, hold and output gate

`BD_DET` is:

- **low whenever `PROG_EN` is low**, whatever the comparator says;
- **held low for the blind interval after the `PROG_EN` rise** (20 ns
  nominal, at most 30 ns, section 6);
- **the comparator's decision after the blind interval**, while `PROG_EN`
  stays high;
- **released at the end of the blind interval with the decision as it then
  stands**: a decision that has already settled high rises at the release
  plus the output gate's release delay `t_gate` (an upper bound `t_gate_max`
  that #815 fixes and counts into the figures of section 6); a decision still in flight rises when it
  arrives, after the release (see the rupture-to-rise target, section 6);
- **held high for at least 2 `clk` cycles of the operating capture clock once
  it has risen** (section 6 gives the ns figure for each clock), or until
  `PROG_EN` falls when that is sooner.

The delays are RC or current-starved delays in the `VDD` domain, referenced
to `PROG_EN`; their circuit is #815's to draw.

**Why the output gate.** The intact line's charging puts the ballast drop on
the formed side until 8 ns after `PROG_EN` (section 3), so an ungated
comparator would raise a false detect on every pulse. PR #796 section 7.7
lets the first eligible high sample win, so nothing downstream can tell that
pulse from a rupture in the first cycle; the front end has to suppress it
itself. Gating on `PROG_EN` also gives the settled low that section 7.7 asks
for before `FIRE` and through a pump wait.

**Why the hold.** Section 7.7 needs 2 `clk` cycles (100 ns at the 20 MHz RTL bench clock, the figure for the assumed 3.3 V class of `spec/supply-domains-decision.md` row 1, OI-1 still open; 106 ns only if 53 ns is chosen as the planning period for a 1.8 V-class domain, which is not ratified; see `spec/time-to-breakdown-decision.md` section 7.4) of assertion to span
an eligible edge with setup and hold margin while eligible edges remain.
The formed state persists, so the comparator stays tripped
until `PROG_EN` falls (section 6 of the record: flat from 15 ns to 50 ns);
the hold turns that into a bound that does not depend on the filament.

### 5.4 Devices and their terminal-pair voltages at a 9.85 V pin (item 2)

The pin bound is 9.85 V (`spec/run3-bench-plan.md` section 12). Voltages are
derived from the circuit and that bound; ratings are the repo's convention,
one rating per device applied to every terminal pair
(`sim/cell-breakdown-model`).

| Element | Device | Tier and rating | Largest terminal-pair voltage at the 9.85 V pin | Over its rating? | Under the #775 acceptance? |
|---|---|---|---|---|---|
| Top elements `RTP1`, `RTP2`, `RTN1`, `RTN2`, 0.8 Mohm each | `ppolyf_u_2k_6p0` | 6.0 V area designation; the limit from the poly body to the substrate is not stated in the PDK (OI-5 of `spec/supply-domains-decision.md`) | **Settled:** 3.94 V across each; the first element's upper terminal 9.85 V above the substrate. **First enable:** the junction between the two top elements carries tap capacitance (141.6 fF by the area rule of section 5.1) and lags the node, so the upper element can see more than 3.94 V; hand illustration, not a peak: from 3.184 V (the signature record's `RB_TOP` at the pulse start) a 56.64 ns time constant reaches 3.639 V after 4 ns, leaving 6.21 V across the first element at 9.85 V | settled: within the designation across the body; first-enable transient **open (OI-C)**; open to the substrate | **No.** Not a transistor and not the access device. The exposure is the committed ballast's own: its `RB_TOP` terminal sits at the pad voltage whenever the leg's switch is on (record `20261206-200123-88ec26f`: 9.500 .. 9.850 V) |
| Bottom elements `RBP` (0.400 Mohm) and `RBN` (0.416 Mohm), settled on-state | `ppolyf_u_2k_6p0` | same | **Settled:** 1.97 V across `RBP`, 2.03 V across `RBN` (peak with the divider attached unmeasured; OI-B, OI-C) | settled: within the designation | No |
| Bottom elements `RBP` and `RBN`, **off state** (`PROG_EN` low, switches open, after an intact pulse) | `ppolyf_u_2k_6p0` | same | every terminal of both chains, the bottom terminals included, floats up to 9.85 V above the substrate (section 5.1); across each bottom element about 0 V while the chain is charged, a leakage-set difference otherwise | across the body within the designation; to the substrate **open** (OI-5, same exposure as the top elements) | No |
| Bottom elements `RBP` and `RBN`, **at re-enable** (next `PROG_EN` rise) | `ppolyf_u_2k_6p0` | same | the switch pulls the bottom terminal from up to 9.85 V toward `VSS` while the capacitive tap is still high: up to 9.85 V across the bottom element until the tap discharges (derived upper bound, not a simulated peak; the settled 1.97 / 2.03 V does not bound it). The top elements see the opposite transient, near 0 V across them while the tap is at the node voltage | **Open (OI-B).** The upper bound exceeds the 6.0 V area designation across the body for a time of the order of the bottom element's RC into the tap capacitance, tens of ns (section 5.1). The peak is unmeasured and is left to #815 | No |
| Switches `XSWP`, `XSWN` | `nfet_10v0_asym` | 10 V | open: drain at up to 9.85 V with gate and source at `VSS`, 9.85 V drain-to-source and drain-to-gate; closed, settled: gate-to-source at most 3.63 V, drain-to-source below 10 mV (the transient drain-to-source follows the bottom element's open peak, OI-B) | no, 1.5 % under at the pin bound. The drain-to-source and drain-to-gate stress is the blocking direction of a drain-extended device, taken up by the drift region and not the thin gate oxide; the gate-oxide exposure is the input pair's, in the next row | No |
| Comparator input pair | `nfet_10v0_asym` | 10 V | `PROG_EN` low: gates at up to 9.85 V, sources and drains near `VDD`: 9.85 V gate-to-bulk and 6.88 V gate-to-source; `PROG_EN` high, settled: 2.03 V gate-to-source and at most `VDD` drain-to-source (the transient follows the tap peaks, OI-B, OI-C) | **Open (OI-A).** The device's gate oxide is 13.98 nm (`toxe` in the pinned PDK's `smbb000149.ngspice`), thinner than the 6 V device's 15.20 nm, so the 10 V is a drain-extension rating and not a gate-oxide rating. 9.85 V across 13.98 nm is 7.05 MV/cm, about 1.8 times the roughly 4 MV/cm of the 3.3 V and 6 V tiers at their ratings. This is the resting state (`PROG_EN` low). Not resolved here | No |
| Comparator tail device | `nfet_06v0` | 6 V | 3.63 V drain-to-source, the tail node near `VDD` while disabled | no | No |
| Load, gain stage, inverter | `nfet_03v3`, `pfet_03v3` | 3.3 V | at most `VDD`, 2.97 to 3.63 V | no, `VDD` is the 3.3 V rail +-10 % | No |
| Blank delay, hold timer and its capacitor, output buffer | `nfet_03v3`, `pfet_03v3` | 3.3 V | at most `VDD` | no | No |

**No detector device relies on the #775 acceptance**, which covers the
selected cell's access device. Four ratings this record cannot close.

- **OI-A, the input pair's gate oxide at 9.85 V.** The `nfet_10v0_asym`
  10 V rating is a drain-extension rating; its gate oxide is thinner than
  the 6 V device's (row above). Whether the gate supports 9.85 V
  gate-to-bulk is not established here, and the record cites no source
  that says it does. The resolution is left to #815.
- **OI-B, the bottom elements' across-body voltage at re-enable.** With
  the switches open every tap floats to as much as 9.85 V; at the next
  `PROG_EN` rise the switch pulls the bottom terminal low while the tap is
  still high. The settled drops of 1.97 and 2.03 V are not the maximum. The
  derived upper bound, 9.85 V across a bottom element, exceeds its 6.0 V
  area designation; the peak and its duration are #815's to simulate, with
  both chains charged to the pin bound before the rise, and
  `spec/leg-design-record.md` section 3 leaves the across-body voltage
  rating of this body open as well.
- **OI-C, the top elements' first-pulse stress.** The 3.94 V is the settled
  drop. On the first `PROG_EN` rise the junction between the two top
  elements has capacitance and its voltage can lag the rising node, so the
  drop across the first element can exceed 3.94 V (illustration in the
  table, 6.21 V, a hand figure and not a peak). #815 simulates the peak and
  its duration across **each element of both chains**, on first enable and at
  charged re-enable, with the divider attached, against the 6.0 V area
  designation and the spec's rating convention. The settled values above
  bound neither.
- **The resistor body's limit to the substrate (OI-5).** It places that
  under neither #775 nor any other acceptance; it notes that the committed
  ballast faces it at the same node and the same voltage, and it does not
  resolve it.

What the front end adds to the committed path: the `RB_TOP` port, the
chains' capacitance on `RB_TOP` and `BL`, and the chains' current inside a
pulse (section 5.1). It adds nothing to the pad feed, changes no device or
size of the leg, and is open outside the pulse.

### 5.5 Bias, reference and quiescent current (item 6)

| Item | Where it comes from |
|---|---|
| Threshold | the 3.16 % ratio between the two chains (section 5.2); ratiometric in `V(BL)`, no reference voltage |
| Comparator bias | self-biased from `VDD` through its tail device and mirror; no `ibias` pin, no `IREF` |
| Blank and hold delays | RC or current-starved delays on `VDD`, started by `PROG_EN` |
| Supply | the leg's own `VDD` and `VSS` (`LEG_VDD` and the analog return on the standalone frame), 2.97 to 3.63 V |
| New pads for bias or reference | none |

Quiescent current, as targets for #815's deck (section 6): at most 0.1 µA
from `VPP` and 1 µA from `VDD` with `PROG_EN` low, over PVT and `VPP` from 0
to 9.85 V; at most 15 µA from `VPP` (both chains at the pin bound at the fast
sheet and 125 C: 14.1 µA, derived in section 5.1; 0.9 µA of headroom) and 50 µA from `VDD` with `PROG_EN`
high and an intact cell. The committed leg's own feed before a pulse is at
most 3.5e-09 A (record `20261206-200123-88ec26f`, section 3).

## 6. Targets for parts 3 to 7 (item 4)

`S` is the ballast drop `V(RB_TOP) - V(BL)`, read at the leg's nodes. "Every
PVT point" is the signature record's matrix: 5 process bundles, -40 / 27 /
125 C, `VDD` 2.97 / 3.30 / 3.63 V, and the 9.50 to 9.85 V pad ladder. A
target is not a result. A later part that misses one reports the miss with
its corner; it does not relax the target.

| Quantity | Target | Basis | Filled by |
|---|---|---|---|
| Sensed quantity | `S`, the ballast drop | record `20261206-200123-88ec26f`: 225 of 225, one threshold over the ladder, valid from 8 ns | decided |
| Trip point (the `S` at which `BD_DET`'s comparator trips) | 0.30 V nominal at the 9.50 V pad, 0.0316 x `V(BL)`; **inside 0.15 V to 0.45 V** at every PVT point | derived: the midpoint of the worst-case loaded intact drop, 0.075 V (7.07 µA through 10,610 ohm, section 5.1), and the formed minimum, 0.5232 V (record), is 0.30 V; the window leaves 0.075 V above the loaded intact and 0.07 V below the formed minimum | #815, #819 |
| Threshold error budget (design allocation) | comparator offset at most 15 mV input-referred (0.075 V at the ballast); chain ratio mismatch at most 0.3 % (0.03 V at the ballast) | derived: both together stay inside the 0.15 V half-window. The 0.3 % is an **assumption** about matched poly chains until #815's layout and #819's extraction show it | #815, #819 |
| Divider current | at most 6.5 µA per chain at the 9.85 V pin over the resistor spread | derived: keeps the loaded intact drop at most 0.069 V over the ballast's 5,476 to 10,610 ohm (`spec/leg-design-record.md` section 2). **The hand estimate of the proposed 2 Mohm chains at the fast sheet and 125 C is 7.07 and 7.02 µA (section 5.1), over this target**: #815 meets it or reports the miss; at 7.07 µA the loaded intact drop is 0.075 V, still inside the trip window | #815 |
| Latency | **at most 20 ns (under half a `clk` cycle at 20 MHz and at the 52 ns ideal-clock estimate alike)** from `S` crossing the trip point to `BD_DET` rising, for a crossing after the blind interval, at every PVT point and each of the seven draws | the capture's bin is 1 `clk` cycle (section 7.4 quotes the ns figure as provisional, so none is fixed here); a delay spread under half a bin adds less than the capture's own quantization. A **target**: the sibling's 1.5 ns at 50 mV shows the comparator class is faster than this budget. The tap lag of the proposed divider alone is a hand estimate of 23 to 34 ns (section 5.1), so the divider as proposed has a **feasibility gap** against this target that #815 closes or records | #815, #819 |
| Blind interval | **at most 30 ns (0.6 `clk` at 20 MHz only; the ns limit holds at any clock)** from the `PROG_EN` rise. For a rupture during blanking, `BD_DET` stays low until at least `t_release + t_gate`. If the pulse stays active, the rupture-to-rise bound below applies (section 5.3) | record `20261206-200123-88ec26f` section 3: the excursion reaches 5.9667 V and settles by 6 to 10 ns, the fixed threshold is valid from 8 ns; the taps' lag (section 5.1) and the comparator's recovery follow. A **target** | #815, #816, #819 |
| Minimum assertion time | **at least 2 `clk` cycles: 100 ns at the 20 MHz RTL bench clock (the assumed 3.3 V class of `spec/supply-domains-decision.md` row 1, OI-1 still open), or 106 ns (2 x a 53 ns planning period, an assumption) if a 1.8 V-class logic domain is ratified and 53 ns is chosen** from the rise, or until `PROG_EN` falls when that is sooner; the ns figure follows the qualified capture clock (2 x that period) once the propagated-clock run exists | PR #796 section 7.7: 2 `clk` cycles to span an eligible edge with margin. The #815 front end is analog and has no clock, so it needs a ns figure to build to; 100 ns is the 2-cycle span at the 20 MHz bench clock, and, if 53 ns is chosen as the planning period for a 1.8 V-class domain (an assumption, `spec/time-to-breakdown-decision.md` section 7.4), the requirement stays two cycles, which is 106 ns. The 52 ns ideal-clock estimate sets no downstream figure there | #815 |
| Level before the pulse and while waiting for the program supply | `BD_DET` at most 0.3 V with `PROG_EN` low, over PVT and `VDD`, with `VPP` present, absent or ramping at the pad-edge rates of `sim/run3-pad-source-cell` | a logic low for the 3.3 V synchronizer flop; PR #796 section 7.7's settled low before `FIRE` | #815, #816 |
| Output levels | high at least 0.8 x `VDD`, low at most 0.3 V, into the pad driver's input and one standard-cell input | the 3.3 V logic thresholds of the digital macro and the pad cell | #815 |
| False detects on an intact cell | **0** after the blind interval over the full pulse, at every PVT point and pad voltage | a false assertion can produce a timestamp if an eligible edge samples it high | #816, #819 |
| Detection efficiency | **7 of 7** fixed draws (z = -3 .. +3) at every PVT point and pad voltage; **at least 99.87 %** per PVT point and pad voltage over the assumed filament distribution | `bd_zrf_wc = 3`: 99.87 % of the assumed distribution lies at or below the +3-sigma resistance (`design/breakdown/breakdown_params.spice`, assumed) | #815, #816, #819 |
| Rupture to rise (own target, separate from the latency) | measured from the **rupture** (the instant the filament forms), not from the threshold crossing. The actual rise is `t_rise = max(t_rupture + d_rc + d_dec, t_release + t_gate)`: `d_rc` is the leg's rupture-to-crossing delay, `d_dec` the actual crossing-to-rise delay of the decision (**at most** the 20 ns latency target), `t_release` the end of the blind interval (at most 30 ns after `PROG_EN`), `t_gate` the output gate's release delay. The **upper bound** `T_rr_max = d_rc_max + 20 ns` gives `t_rise <= max(t_rupture + T_rr_max, t_release + t_gate_max)`. An actual `T_rr` is a measured extremum, not the bound. A decision still in flight at the release rises after it | the latency starts at the crossing and a rupture can precede it. Example: release at 30 ns, rupture and crossing at 29 ns (`d_rc` = 0), actual `d_dec` = 5 ns: `t_rise` = max(34, 30 + `t_gate`) ns = 34 ns when `t_gate` is under 4 ns; the bound with 20 ns would give 49 ns and is not the value of this case. A rupture that settles by the release rises at `t_release + t_gate`. `d_rc` is #816's dynamic measurement; `d_dec` and `t_gate` are #815's, #816 reports measured rupture-to-rise extrema against this rule | #816, #819 |
| Sampled timestamp | If the first eligible rising edge to sample `BD_DET` high is edge `n` (counting from 1 after launch), it closes bin `n − 1` and `TTB_TIME = n − 1`. If earlier edges sampled low, a guarantee for a particular bin requires `BD_DET` high across the first flop's setup and hold window at **that bin's closing edge**, with clock-edge and late-sampling uncertainty qualified at the operating corner. A transition in the aperture can yield a later bin if another eligible edge samples high. If none samples high through the edge ending the pulse, the register returns `CENS`. #816 reports missed events separately | PR #796 sections 7.4 and 7.7 | #816, #819 |
| Quiescent current from `VPP` | at most 0.1 µA with `PROG_EN` low; at most 15 µA with `PROG_EN` high and an intact cell | section 5.5 | #815 |
| Quiescent current from `VDD` | at most 1 µA with `PROG_EN` low; at most 50 µA with `PROG_EN` high | section 5.5 | #815 |
| Terminal-pair voltages | every transistor of the front end within its rating at the 9.85 V pin, the input pair's gate oxide (OI-A) and the resistor elements' first-enable and re-enable transients (OI-B, OI-C) excepted until #815 closes them, and every resistor element within its area designation across its body in its settled states, as tabled in section 5.4 | the pin bound | #815 |
| Area | at most 15,000 µm² drawn | section 8 | #817 |

For example, take a three-cycle pulse at 20 MHz. A rupture and crossing at
29.9 ns, a 20 ns decision delay, release at 30 ns and a 1 ns gate delay
give an analog rise at 49.9 ns. With an illustrative 0.25 ns setup time,
the 50 ns edge needs a high by 49.75 ns and can sample low. If the 100 ns
edge is the first to sample high, it records bin 1. With a one-cycle pulse,
the same low sample at 50 ns yields `CENS`. Both outcomes satisfy the
analog delay target.

What the detection target covers: at the upper trip bound, 0.45 V, the
binding corner still detects a filament of about 96 kohm (z = 3.2); at the
nominal 0.30 V, about 146 kohm (z = 3.8) (derived from the record's z = +3
readings). No detection is claimed beyond the +3-sigma draw.

## 7. Bench-observable level (item 5)

The bench sees the detector's level on **one pad of the standalone frame**:
`BD_DET`, on one of the eleven spare bidirectional sites `SPARE_W0` to
`SPARE_W10` (`gf180mcu_fd_io__bi_24t`, today tied idle;
`layout/run3_standalone/README.md`), with the pad cell's driver enabled. #818
assigns the site through `pad_config.py` and `pad_table.json` and moves no
existing signal. The pad is a standard 3.3 V bidirectional cell with its
clamps to `DVDD` / `DVSS`, which suits a `VDD`-level signal; no `asig_5p0`
site is taken. The same net is what a re-routed digital macro's `bd_detect`
input takes when that macro exists.

Two limits are stated with it:

- **On the standalone frame the detect ends at its pad.** The routed
  digital macros there predate register-map amendment A2 and have no
  `bd_detect` port (#818); the capture register cannot be driven on that die
  until the macro is re-routed, which is separate work.
- **The time reference of a bench reading is the bench plan's.** `BUSY`
  (pad S5) covers the pulse and, with external `VPP`, `FIRE` asserts
  `prog_en` immediately (`rtl/README.md`); the record's reference instant,
  its sampling rule and its censoring classes are those of the bench plan's
  time-to-breakdown section (section 14, PR #796). This record supplies the
  detector's level and the delay bounds of section 6, nothing more.

## 8. Area and pads on each die (item 7)

**Estimate (derived, schematic level; #817 states the drawn footprint).**

| Part | Estimate | Basis |
|---|---:|---|
| Two chains | 8,000 µm² | 1,000 squares each (2 Mohm at the 2 kohm-per-square body) at the ballast's own 2 µm width: 2,000 µm of body per chain |
| Four `nfet_10v0_asym` | 700 µm² | about 20 x 8 µm each |
| Comparator, delays, output buffer, hold capacitor | 2,000 µm² | about 30 transistors including the 6 V tail and the remaining 3.3 V stages, plus a capacitor of the order of 1 pF |
| Spacing, 15 % | 1,600 µm² | |
| Total | about 12,300 µm² | **budget: at most 15,000 µm²** |

For scale: `demo_legs` is 143.92 x 68.80 µm (9,901.7 µm²) and `program_leg`
140.78 x 31.46 µm (`layout/demo_legs/README.md`); `gf180-comparator` is
20,596 µm². A 3 kohm-per-square body or a narrower serpentine would cut the
chains' share; that is #815's and #817's choice inside the divider-current
target.

| Die | Front end | Area | Pads | The capture's input |
|---|---|---|---|---|
| Compact nine-bit demo (the shared-host placement budget of `spec/run3-demo-variant.md`) | **absent** | none | none | **tied low** |
| Standalone frame, all three variants of `layout/run3_standalone/` (`array_32x32`, `region_i`, `demo_top`) | **present** | at most 15,000 µm² | one: `BD_DET` (section 7) | the register exists only in a re-routed A2 macro; until then the detect ends at its pad |
| Shared Run 3 die (`2AMLogic/gf180-ws-run3`) | decided in that repository; no part of #783 assembles it | at most 15,000 µm², as the prerequisite row | one output pad | **tied low** until the front end is assembled there |

**Implemented on the placed compact demo (2026-12-31, #946).** The table
records the compact demo's capture input as tied low. The `layout/demo_top/`
stream that places the post-A2 N = 3 macro routes its `bd_detect` pin, the `D`
pin of `\u_regs/_1371_` (`dffrnq_1`), to digital `VSS`. The committed endpoint
probe reads the pin on the digital return's metal island, and the full and
diagnostic LVS references bind the terminal to `VSS`. The requirement is
unchanged.

**Why the compact demo does not carry it.** At an assumed 8 V with four
full-pitch pads, the compact estimate on the placed post-A2 N = 3 macro is
already 42,656 µm² over 0.25 mm², before omitted circuitry and routing
(`spec/run3-demo-variant.md`), so there is no room for the block on the compact
demo as this macro is placed today (42.253 % P&R utilization). A denser
trial that the demo does not place (#1019, `spec/run3-demo-variant.md`) does
not settle this. The block brings one output pad (section 7), and how many
dedicated pads that makes depends on the word-line bias. With shared bias it is
the fifth, so the five-pad rows apply. On that die the five-pad estimate is
27,081 µm² over 0.25 mm² with full-pitch pads, but 23,669 µm² under it with
LEF-footprint pads, which is 8,669 µm² more than the block's 15,000 µm² bound
before omitted circuitry and routing. With independent bench control,
`GATE_BIAS` already takes the fifth site and `BD_DET` needs a sixth. The
six-pad estimate on that die (the 95,081 µm² core plus six pads) is 252,581 µm²
with LEF-footprint pads, 2,581 µm² over 0.25 mm², and 313,481 µm² with
full-pitch pads, 63,481 µm² over, before the detector's circuitry or routing.
"No room" on the dense die therefore holds under either convention with
independent bias; with shared bias it depends on charging pads at full ring
pitch. For the placed macro it holds in every case (the shared-bias LEF
five-pad estimate is already 28,306 µm² over). A fifth pad site costs
104 x 350 µm = 36,400 µm² at full pitch (the N = 3 five-pad estimate on the
placed macro is 79,056 µm² over 0.25 mm²). On that die, with `bd_detect` tied
to digital `VSS`, a pulse
launched with capture enabled (`TTB_CTRL.TTB_EN` = 1) and run to completion
returns the raw no-detect code (`TTB_STATUS.TTB_CENS`); with capture disabled
no result is recorded. With the front end
absent, the no-detect code gives no lower bound on oxide survival. The
bench-side alternative (OPEN-D4 of `spec/time-to-breakdown-decision.md`) is
what remains.

**Why the standalone frame does.** Its core is 1052 x 1647 µm (1,732,644
µm²), every variant places `demo_legs`, and the `VPP` program leg reaches
Candidate 1 on all three (`spec/hv-pad-protection-decision.md`, record
`20261206-080413-7963c3c`, "The path as placed").

The standalone frame's reserved `current_adc_site` is for `gf180-current-adc`
and is not taken.

## 9. Port list (item 8)

```
.subckt program_leg PROG_EN READ_EN VDD VSS BL VPP RB_TOP
.subckt bd_detect PROG_EN RB_TOP BL VDD VSS BD_DET
```

`program_leg` gains one port: `RB_TOP`, its existing internal node between
the switch `XMSW` and the ballast `XRB`, brought out unchanged. No device
and no size of the leg changes (#815); `design/regen-netlists.sh` regenerates
the netlist with the seventh pin.

| Port of `bd_detect` | Direction | Domain | Meaning |
|---|---|---|---|
| `PROG_EN` | input | `VDD` | the leg's own enable: switches the chains on, enables the comparator, starts the blank interval, gates the output |
| `RB_TOP` | input | pad domain | the tap on the leg's new port; top of the ballast |
| `BL` | input | pad domain | the leg's switched line; bottom of the ballast |
| `VDD`, `VSS` | power | 3.3 V | the leg's logic-side supply and return |
| `BD_DET` | output | `VDD` | active high: the selected path conducts above the trip point (section 6) |

`BL` and `RB_TOP` are inputs of the block only: no current leaves the leg
through them outside a pulse (section 5.1). The block has no `clk`, no
`READ_EN`, no `VDDH_I` and no bias port. #818 composes it with the leg and
brings `BD_DET` to its pad.

## 10. What the detector cannot tell

- **It reports conduction, not the oxide event.** A conducting access path
  with an intact oxide, or a selected cell that already conducts when the
  pulse is launched, raises the same detect. If the comparator has settled
  high by release, either an already-conducting cell or a rupture during
  blanking can give a `BD_DET` rise at `t_release + t_gate`. The bench plan
  uses read-back and controls to attribute the event (PR #796, section 14).
- **It does not resolve the blind interval.** If the decision is still in
  flight at release, the output can rise later, within the analog bound in
  section 6 while the pulse stays active. The register identifies the bin
  closed by the first eligible high sample. Even a bin 0 capture cannot
  locate a rupture within blanking. A pulse with no eligible high sample
  is censored.
- **It does not see a rupture after `PROG_EN` falls**, which the capture
  right-censors.
- **Its efficiency is bounded by the assumed distribution.** No detection is
  claimed beyond the +3-sigma filament (section 6), and a silicon population
  more resistive than assumed moves every margin in this record.
- **It is not the bench-side route.** OPEN-D4 stays open for a die without
  the front end.

## 11. Verification status

No figure of the front end itself exists yet. Each row is filled by a new
record under `sim/breakdown-detect/records/`, cited here by revision.

| Figure | Target | Part | Record | Status |
|---|---|---|---|---|
| Trip point over PVT and supply | section 6 | #815 | none | open |
| Threshold error budget: offset and ratio mismatch | section 6 | #815, #819 | none | open |
| Latency, schematic and extracted (tap-lag feasibility gap, section 5.1) | at most 20 ns | #815, #819 | none | open |
| Divider current at the fast sheet and 125 C | at most 6.5 µA per chain (7.07 / 7.02 µA hand estimate) | #815 | none | open |
| Blind interval, schematic and extracted | at most 30 ns | #815, #816, #819 | none | open |
| Minimum assertion time | at least 2 `clk` cycles at the operating capture clock (100 ns at 20 MHz, 106 ns at the 53 ns planning period, section 6), or until `PROG_EN` falls when that is sooner | #815 | none | open |
| Levels before the pulse, idle and waiting | at most 0.3 V | #815, #816 | none | open |
| False detects on an intact cell | 0 | #816, #819 | none | open |
| Detection efficiency | at least 99.87 % | #816, #819 | none | open |
| Rupture to rise (actual `d_dec` against the 20 ns bound), `t_gate`, sampled bin and censored events | section 6 | #816, #819 | none | open |
| Quiescent currents | section 5.5 | #815 | none | open |
| Every device's largest terminal-pair voltage, and the peak and duration across each resistor element (OI-A, OI-B, OI-C) | section 5.4 | #815 | none | open |
| Drawn footprint against the budget | at most 15,000 µm² | #817 | none | open |

OPEN-D1 of `spec/time-to-breakdown-decision.md` closes when #819 has entered
the post-layout figures.

## References

- `sim/breakdown-detect/records/20261206-200123-88ec26f.md` (the signature
  record, #813) and `sim/breakdown-detect/README.md`.
- `spec/time-to-breakdown-decision.md` sections 5 and 7 (section 7 on PR
  #796's branch).
- `spec/leg-design-record.md` sections 1, 2, 3 and 5.
- `spec/run3-bench-plan.md` section 12 (the 9.85 V pin bound; the #775
  selection).
- `spec/hv-pad-protection-decision.md` (record `20261206-080413-7963c3c`).
- `spec/run3-test-path-decision.md` section 2.
- `spec/run3-demo-variant.md`; `spec/supply-domains-decision.md` (OI-5).
- `spec/architecture.md` sections 1.2 and 4.
- `sim/cell-breakdown-model/records/20261009-020137-66efd11.md` and its
  README.
- `design/netlists/program_leg.spice`; `design/breakdown/breakdown_params.spice`.
- `layout/demo_legs/README.md`; `layout/run3_standalone/README.md`;
  `rtl/README.md`.
- `2AMLogic/gf180-comparator` at `cc289f9b`: `design/comparator.spice`,
  `README.md`, `spec/consumers.md`, `manifests/integrator.json` (public gf180
  canary; circuit facts only).
- `2AMLogic/gf180-ws-run3` #17 (the shared on-die instruments; named for the
  question of reuse only).
- open_pdks `f6eeac7d`: `sm141064.ngspice` (`ppolyf_u_2k_6p0`),
  `smbb000149.ngspice` (`nfet_10v0_asym`).
