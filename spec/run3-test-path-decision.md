# Decision Record (PROPOSED): Bit-Line Test Path for Direct Resistance Measurement, Run 3 Demo

**Status**: PROPOSED for operator ratification. Relaxes and amends nothing in
`spec/architecture.md`, `spec/leg-design-record.md`,
`spec/measurement-matrix.md`, `spec/run3-demo-variant.md`,
`spec/hv-pad-protection-decision.md`, `spec/run3-bench-plan.md` (which gets a
cross-referencing section only) or any other record. It adds a bench-only
measurement path to the nine-bit demo; the ratified 32 x 32 plan is untouched.
**Date**: 2026-12-05
**Scope**: Issue #781, under #203 (a standalone slot is not secured). A
switch from the Region I bit line to a pad, a low-leakage pad pair, a
selectable normally-protected pad, calibration resistors, and the answers to
the issue's three "needs findings first" questions. Not in scope: placing the
block in the demo top, the pad ring, host wiring, or the sibling canary's
converter.

**Conditionality.** Every electrical number is a reading of one simulation
record of the committed netlist and its extraction,
[`sim/run3-test-path/records/20261206-001519-d7fa70c.md`](../sim/run3-test-path/records/20261206-001519-d7fa70c.md):
five decks, 1,035 simulated units, the full -40 / 27 / 125 C matrix. The pad
cell's leakage is the PDK diode models' reverse current, not characterised
data. Nothing here is a measurement.

## Answer (proposed)

1. **A bit-line test path** (`design/cells/test_path.sch`, drawn as
   [`layout/test_path`](../layout/test_path/README.md)): one `nfet_06v0`
   switch from the Region I bit-line bus `BLG_I` to the force node `BTF`
   (`MTSW`, 10 x 0.7 um), one from `BLG_I` to the sense node `BTS` (`MNSW`,
   2 x 0.7 um), and one from `BTF` to the protected pad `BTP` (`MPSW`). It
   bypasses the read leg's clamp and mirror: the bench reaches the bit line
   itself.
2. **A low-leakage pad pair**: the force pad `BLT` as a bare site (bond metal
   and passivation opening, no pad cell) with the guard pad `BGRD` as its
   bench-driven neighbour. A normally-protected analog pad `BLP` sits on the
   same force node behind `MPSW`, selectable, because a bare pad is fragile in
   handling.
3. **Calibration rungs**, switched onto `BLG_I` like a cell: a short to VSS
   (`MSSW`) and three `ppolyf_u_2k_6p0` bodies behind their own switch, 2 x 4,
   2 x 10 and 2 x 100 um (nominal 4, 10 and 100 kohm at 2000 ohm/sq).
4. **The comparator read stays.** Nothing on the read path changes; sweeping
   the bench `I_ref` remains the cross-check and the fast read.
5. **An on-die gate in front of every switch.** Each switch gate is
   `EN & ~PROG_EN` (an inverter and a NOR in the 3.3 V thin-oxide family), so
   a program pulse turns the test path off whatever the bench holds on the
   enables. `READ_EN` is not in the gate: a comparator read and a direct
   measurement are never taken together, which is a bench rule (§Bench).

The die is complete and useful without an on-die converter. The reserved core
site for the sibling canary `gf180-current-adc` reads the sense node `BTS` if
that block is ready; nothing in this record depends on it.

## Findings first

### 1. The analog pad cell's leakage

The selected pad library `gf180mcu_fd_io` (open_pdks `f6eeac7d`) has one
analog cell, `gf180mcu_fd_io__asig_5p0`: the pad, a clamp to `DVSS`
(`D2`, `diode_nd2ps_06v0`, m = 4, 150 um^2) and a clamp to `DVDD` (`D3`,
`diode_pd2nw_06v0`, m = 4, 150 um^2). The library's `.lib` files carry timing
and power for the digital cells and state no leakage for this one. The
committed copy of the two clamps (`design/hv-pad/hv_pad_path.spice`) is
checked against the library file at run time.

Largest pad current over pad biases 0.3 .. 3.0 V and `DVDD` 2.97 / 3.30 /
3.63 V, deck `pad_leak` (the diode library has typical / ff / ss sections
only; `fs` and `sf` have none):

| Diode section | -40 C | 27 C | 125 C |
|---|---:|---:|---:|
| typical | < 1e-15 A | < 1e-15 A | 1.50e-10 A |
| ff | < 1e-15 A | 3.55e-15 A | 1.72e-10 A |
| ss | < 1e-15 A | 2.66e-15 A | 1.27e-10 A |

Readings below 1e-15 A are at the solver's double-precision floor. The net
pad current is `D2` minus `D3` (one draws from the pad, the other feeds it).

**Finding.** At 27 C and below the protected pad's leakage is negligible
against the intact cell's read current of at most 0.87 pA
(`sim/demo-legs-post-layout`, record `20261201-050946-de604aa`). At 125 C it
is 127 to 172 pA, 146 to 198 times that current: a normally protected pad
cannot resolve an intact cell when hot. The low-leakage pad pair is needed
for the hot intact-cell reading, and for any confidence at room temperature
that does not rest on an uncharacterised diode model. The protected pad stays
selectable for readings that do not need it (§Bench).

### 2. What the test switch sees during a program pulse; its rating

The test switch sits on `BLG_I` with its gate at 0 V while the program leg
brings the bit line up, exactly as the read leg's isolation switch and the
column pass gates do. Deck `sw_off` runs the committed path (pad, program
and read legs, `ls_hv06` / `pg_n06` selectors, the nine drawn cells, site
(1,1) selected) through one 50 ns pulse with every enable low. Largest
terminal pair over the settled pulse and the 15 PVT points and three VDD
values:

| Pad `VPP` | Bit line at the deadline | Test-path switches | `read_leg` `XMSW` | Selected column pass gate |
|---:|---|---:|---:|---|
| 6.0 V (the committed record level) | 5.995 .. 6.000 V | 6.161 .. 6.279 V | 6.172 V | 6.089 V |
| 9.5 .. 10.0 V (PR #640's proposed envelope) | 9.493 .. 10.000 V | 9.663 .. 10.279 V | 9.673 .. 10.173 V | 9.612 .. 10.115 V |

The pulse-side pairs are the pulse-to-gate and pulse-to-bulk ones; the
other-terminal pairs stay at or below 0.293 V (the pad or calibration node
the bench holds at 0 V). Above the pad voltage the reading carries the bit
line's own overshoot of the pad (89 mV) and the gate's coupling undershoot.
With every enable low the bench-held pads draw at most 2.89 nA (force),
0.66 nA (sense) and 13 pA (protected pad) during a pulse.

**Rating assumption (explicit).** The test switch is `nfet_06v0` of the 6 V
tier, and the 6 V rating is applied to every terminal pair
(`sim/cell-breakdown-model`'s convention). It needs **the same rating as the
bit-line path**: it is on the same node with the same off-state gate drive,
and its overstress is the path's. At the committed 6.0 V pad the test-path
switches read up to 6.28 V, 0.28 V over the tier, as the read leg's own
switch does (6.17 V). Over the proposed 9.5 .. 10 V envelope they are 3.7 ..
4.3 V over the tier, as the path is. Whether the path is accepted above its
tier, or is redesigned to the 10 V tier before the GDS, is the operator's
ruling on #775; this record relaxes nothing. A 10 V-tier path carries the
test switch with it (`pg_n10` exists).

**The on-die gate holds.** Deck `sw_held` ties every enable to `VDD` for the
whole run, the bench error the one-shot sites must survive. Before the pulse
the gates sit at `VDD` and the switches are on. From 1 ns after `PROG_EN`
rises to its fall no switch gate exceeds 0.027 V (limit 0.3 V) and no pad
carries more than 2.94 nA (limit 1 uA), at every rung of the pad ladder.
When `PROG_EN` falls the bit line is still charged and the program leg is
off: a held enable lets the line's own charge out, 1.5 .. 1.9 pC through the
force pad, 0.4 .. 0.5 pC through the sense pad and at most 0.04 pC through
the protected pad in the first 5 ns, and nothing holds the line up. The gate
protects the cells, not the bench; the bench procedure keeps the enables low.

### 3. Whether the precheck accepts a pad without ESD protection

Answered from the public sources in
[`docs/wafer-space-precheck-sources.md`](../docs/wafer-space-precheck-sources.md)
(S14 and S15, revision `493be696`, read 2026-11-29) and re-read 2026-12-06
at the repository's head `2b68a0be` (2026-12-04, "chore: update librelane and
pdk (#53)", one commit later): that commit changes only the Makefile's PDK
pin (now open-pdks `90e033ba`) and `flake.lock`; `precheck.py` and
`scripts/klayout/` are byte-identical to `493be696`. No deck simulates it.

- No stage of the public precheck requires ESD protection on a pad. A pad is
  a passivation opening on layer 37/0: `CheckPadMask` (with CoB only) runs
  `check_mask.drc`, which exclusive-ORs the input's 37/0 against the slot's
  golden mask and **accepts additional openings in the input** ("Additional
  pad openings, e.g. in the center of the die, are fine").
- `CheckSize` requires these layers empty: Via5 82/0, MetalTop 53/0, ESD
  24/0 and FuseWindow / POLYFUSE 96/0. The analog pad cell draws none of
  them: read 2026-12-06 with KLayout 0.30.13 from this repo's pinned install
  (`f6eeac7d`, not the precheck's newer PDK pin),
  `gf180mcu_fd_io__asig_5p0` carries a 3600 um^2 37/0 opening (60 x 60 um)
  and no 24/0; a bare pad is the same opening without the clamp diffusions.
- **So the public precheck does not reject a pad without ESD protection.**
  The unprotected force pad is kept, as the issue asks, with the protected
  pad selectable beside it.

Caveats, as in that note: the submission platform's deployed revision is not
publicly pinned; the antenna stage gates and is unmeasured for any assembled
die (the pad's net reaches no gate directly: it ends in the switch's
diffusion); the precheck runs no LVS.

## The path's own series resistance and floor

Decks `path_sch` (the committed netlist) and `path_pex` (the extraction of
[`layout/test_path`](../layout/test_path/README.md)). Each reading is the
forced voltage over the current, the range over the 15 PVT points at
`VDD` = 3.30 V; the sense and protected pads a reading does not use are held
at 0 V.

| Reading at 1.0 V | Schematic | Extracted | Route adds (typical corner) |
|---|---:|---:|---:|
| Force switch `MTSW` alone | 353 .. 786 ohm | 344 .. 795 ohm | -3 ohm |
| Calibration short (`MTSW` + `MSSW`) | 591 .. 1406 ohm | 580 .. 1428 ohm | -1 ohm |
| Rung 1, nominal 4 kohm | 4082 .. 6827 ohm | 4121 .. 6908 ohm | 61 ohm |
| Rung 2, nominal 10 kohm | 8385 .. 15127 ohm | 8423 .. 15209 ohm | 61 ohm |
| Rung 3, nominal 100 kohm | 72525 .. 139375 ohm | 72551 .. 139451 ohm | 54 ohm |
| Sense path (`MTSW` + `MNSW`) | 1868 .. 4460 ohm | 1926 .. 4538 ohm | 65 ohm |
| Protected-pad path (`MTSW` + `MPSW`) | 591 .. 1406 ohm | 582 .. 1431 ohm | 1 ohm |

The switch resistance falls as `VDD` rises (force switch 412 .. 921 ohm at
2.97 V, 312 .. 692 ohm at 3.63 V, schematic) and rises with the forced
voltage (1042 .. 2123 ohm at 3.3 V): it is the ratio V/I at the bias, not a
small-signal resistance. The routed metal changes no reading by more than
65 ohm at the typical corner.

**The floor** is the current at the force node with only the force switch on:
the off-state leakage of everything the node reaches, extracted deck, at
1.0 V:

| Range over process and `VDD` | -40 C | 27 C | 125 C |
|---|---:|---:|---:|
| Force-node current | 3.6e-14 .. 5.4e-14 A | 6.2e-14 .. 1.1e-11 A | 3.3e-11 .. 3.1e-09 A |

**Finding.** The path's own floor is set by temperature, not by the pad: at
125 C it is 3.1 nA at 1.0 V and 5.5 nA at 3.3 V, about 18 times the protected
pad's leakage and 3,500 times the intact cell's read current; at 27 C it is
at most 11 pA and at -40 C at most 0.054 pA. The bench measures the floor at
each temperature and bias of a session (§Bench); an intact-cell reading at
125 C is floor-limited by the test path itself, in the model.

## Per grid region served

The test path is one block on the Region I bus `BLG_I`. It reaches both
measurement cells of the nine-bit demo and nothing else:

| Measurement cell | Sites (checkerboard) | What the direct measurement reads per instance |
|---|---|---|
| `Gmin`, `cell_candidate1`, 1.0 x 0.28 um, access `Amin` | (0,0), (0,2), (1,1), (2,0), (2,2) | Forced voltage, bit-line node voltage, current |
| `G2x`, `cell_candidate1_Amin_G2x`, 2.0 x 0.28 um, access `Amin` | (0,1), (1,0), (1,2), (2,1) | Forced voltage, bit-line node voltage, current |

Regions II and III and the `A2x` access width are not on this die
(`spec/run3-demo-variant.md`). The calibration rungs are shared by both
cells; their readings are taken in the same session and written into each
cell's record. One record covers one measurement cell; `Gmin` and `G2x` are
never merged and no pooling raises n (`spec/measurement-matrix.md` §1).

## Pad table: standalone quarter-slot frame

The standalone frame has 56 positions (48 signal I/O and 8 power); the
nine-bit demo's baseline takes 18. The test path adds 11; which physical
position each takes is the assembly's (#211). The machine-readable table is
[`layout/test_path/pad_table.json`](../layout/test_path/pad_table.json).

| Pad | Signal | Direction | Site | Protection | Block pin | Note |
|---|---|---|---|---|---|---|
| TP01 | `BLT` | analog (bench sources and senses) | bare site | none: bond metal and passivation opening only | `BTF` | Low-leakage force pad. The bench source-meter forces the read or calibration voltage here and reads the current through the force switch MTSW. Fragile in handling: keep shorted to BGRD when not bonded. |
| TP02 | `BGRD` | analog (bench drives) | bare site | none: bond metal and passivation opening only | none | Guard pad, the neighbour of BLT. The bench drives it to the force potential so surface leakage is collected before it reaches BLT; it has no on-die connection. BLT's other neighbour is BLP, which the bench holds at the same potential while BLT is in use. |
| TP03 | `BLS` | analog (bench senses) | analog site | standard: the pad library's analog cell, with its clamps | `BTS` | Sense pad. A high-impedance voltmeter reads the bit-line node voltage here through the sense switch MNSW; the pad cell's own leakage is in the path, so it is used for programmed-cell readings only. |
| TP04 | `BLP` | analog (bench sources and senses) | analog site | standard: the pad library's analog cell, with its clamps | `BTP` | The normally-protected alternative to BLT on the same force node, behind the protected-pad switch MPSW: the robust route when a protected pad can be used. |
| TP05 | `TS_EN` | input (bench drives) | input-only site | standard input pad cell | `TS_EN` | Force-switch enable, static. On-die it is ANDed with NOT PROG_EN, so a program pulse turns the switch off whatever the bench holds here. |
| TP06 | `SN_EN` | input (bench drives) | input-only site | standard input pad cell | `SN_EN` | Sense-switch enable, static; separately controlled so the sense pad's leakage can be left off an intact-cell reading. |
| TP07 | `PT_EN` | input (bench drives) | input-only site | standard input pad cell | `PT_EN` | Protected-pad switch enable, static: selects BLP instead of the bare force pad. |
| TP08 | `CS_EN` | input (bench drives) | input-only site | standard input pad cell | `CS_EN` | Calibration short: the force switch and a second switch in series to VSS, the rung that gives the switch-and-route term. |
| TP09 | `C1_EN` | input (bench drives) | bidirectional site | standard pad cell, driver disabled | `C1_EN` | Calibration rung 1 enable: a 2 x 4 um ppolyf_u_2k_6p0 body, nominal 4 kohm. The frame has six input-only sites and this is the seventh enable. |
| TP10 | `C2_EN` | input (bench drives) | input-only site | standard input pad cell | `C2_EN` | Calibration rung 2 enable: 2 x 10 um, nominal 10 kohm. |
| TP11 | `C3_EN` | input (bench drives) | input-only site | standard input pad cell | `C3_EN` | Calibration rung 3 enable: 2 x 100 um, nominal 100 kohm. |

Frame site types against the template's standard quarter (38 bidirectional,
6 input-only, 4 analog): the two protected pads take two of the four analog
sites; the six enables fill the input-only sites and the seventh takes a
bidirectional site; the three bare sites (with the baseline's `VPP`) carry
no pad cell.

## Layout

[`layout/test_path/test_path.gds`](../layout/test_path/README.md) draws the
committed netlist, 196.78 x 104.00 um. On its own stream it passes the
curated deck (0 violations), the KLT deck (match, 76 devices, 38 nets, 14
pins) and the native GF180D deck (strict match, 52 devices, 38 nets, 14
pins); a metal probe finds every net on one island and rejects a cut gate
lane and a bridged pin pair in both oracles. The native deck reports only
the eight die-level density minimums every standalone block reports.

## What is not demonstrated

- No measurement. The pad leakage is the PDK diode model's; the switch
  stresses and the floor are schematic-level or lumped-RC readings.
- **Placement in the demo top**: the block is verified alone. Its outline
  fits the 274 x 147 um band in `demo_top`'s left column above the routes that
  run just over the post-A2 digital macro (y 369.25 um to the 5 um core
  margin). That band is not empty: pad routes cross it (six Metal4 risers at
  x 130.8 to 153.6 um, and Metal5 runs from y 492.4 um), and the block uses
  Metal4, so placing it needs those routes moved. It is not placed, routed to
  `BLG_I` and `PROG_EN`, or checked there.
- The load the seven gates add to `PROG_EN` (seven 1 x 0.28 um NMOS and
  2 x 0.28 um PMOS gates) is not in the digital macro's characterized
  timing.
- The control pads pass through whatever input cell the frame gives them; a
  pad cell's delay on an enable is not characterised, and the enables are
  static.
- The pad ring, the bare sites' assembly, the antenna check and the density
  fill of an assembled die.
- An open pad is not simulated: the decks hold an undriven pad at 0 V. In a
  schematic-level comparison the held-pad floor was the larger of the two.

## Open items

- The operator's ruling on #775: the bit-line path's disposition above 6 V.
- OPEN-T1: the read bias and forced voltage of the direct measurement
  (OPEN-M2 of the matrix record applies).
- OPEN-T2: the frame's assignment of the eleven positions and the cell of
  the seventh enable's bidirectional site.
- OPEN-T3: placement of the block in the demo top and the `PROG_EN` load
  check.

## References

- `spec/run3-demo-variant.md` (the nine cells, the checkerboard, the pads).
- `spec/leg-design-record.md` (the legs the path bypasses; the 6 V tier).
- `spec/hv-pad-protection-decision.md` (a bare pad carries no ESD
  structure: accepted there for a private die by bench discipline).
- `spec/run3-bench-plan.md` §13 (the direct measurement procedure).
- `spec/measurement-matrix.md` §1 (one record per measurement cell).
- `docs/wafer-space-precheck-sources.md` (S14, S15: the precheck's stages).
- `sim/run3-test-path/records/20261206-001519-d7fa70c.md` (every number
  above).

## Decision

Propose: the test path of the Answer (seven switches: three pad and sense switches and four calibration-rung switches,
an on-die gate in front of every switch), the low-leakage pad pair with the
selectable protected pad, the rating assumption of finding 2 (the bit-line
path's tier, nothing wider), and the eleven pad-table entries. The three
findings are recorded as above. OPEN-T1 to OPEN-T3 and #775 stay open.
