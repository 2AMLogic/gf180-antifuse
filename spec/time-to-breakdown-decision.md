# Decision Record: Time-to-Breakdown Capture

**Status**: Proposed. This revision carries the **finding** that issue #780
asks for first and nothing else. It amends no register (section 5 of
`spec/architecture.md` is untouched) and builds nothing: the finding is that
the die has no breakdown-detect signal to time, so the capture waits on a new
analog detect front end (#783). Nothing here relaxes a ratified line.
**Date**: 2026-12-05
**Scope**: Issue #780, item "Needs a finding first": whether the program leg
already produces a signal that can serve as breakdown detect, what the
"one-cycle endpoint" of `sim/run3-pad-source-cell` is, and whether the sibling
`2AMLogic/gf180-comparator` supplies one. Circuit and measurement content
only. Statements about files were read against this tree at `fc1931eb` and
the sibling repositories at the commits named in section 5.3, on 2026-12-05;
re-verify before relying on one.

## 1. Question

The capture of #780 counts `clk` cycles from the rise of `prog_en` and
latches the count when a breakdown-detect signal asserts. Issue #780 asks,
before any RTL, whether the program leg already produces that signal or
needs a comparator on the program current, and names the "one-cycle endpoint"
as the candidate.

## 2. Answer

**No signal on the die marks a breakdown.** The "one-cycle endpoint" is the
state node of a simulation-only breakdown model, not a circuit node. The
program leg has no sense element and no detect output; the read leg's
comparator is disconnected from the bit line for the whole armed state; and
neither sibling block can observe the program leg without a new
high-voltage front end. **A new analog detect front end is required
(#783).** It is not designed here: the curation of #780 puts any analog
change out of scope, and its Champion review asks the Builder to stop and
report when a new comparator is required. The RTL, the register-map
amendment and the bench-plan addition of #780 are therefore not built in
this pass (section 7).

## 3. The "one-cycle endpoint"

| Aspect | What it is | Where |
|---|---|---|
| Node read | `st`, the latched breakdown state (0 to 1) of the behavioral element `af_breakdown`: `Bst st 0 V = 'max(prog, v(sd))'` | `design/breakdown/af_breakdown.spice` |
| How the decks reach it | `v(xcell.xbd.st)` in the cell decks and `v(xc_1_1.xbd.st)` in the pad decks, each with `.meas tran ... FIND ... AT` at fixed instants | `sim/run3-pad-source-cell/benches.py` |
| "One cycle" | The deadline `T_DEADLINE = CLK = 50 ns`: one 20 MHz clock, the shortest SPI pulse (`PULSE_WIDTH = 1`) | `sim/run3-pad-source-cell/model.py` |
| Instants sampled | 13, from 44 to 58 ns after onset, in every endpoint deck; 5 more, from 20 to 40 ns, in the pad decks | same |
| Success | `st >= 0.99` at the deadline | `sim/run3-pad-source-cell/README.md` |

The element is attached in parallel with a cell's stock capacitor by the
wrappers `cell_candidate{1,2,3}_bd`
(`design/breakdown/cell_candidates_bd.spice`, `XBD XC.CN PL af_breakdown`).
The wrappers' ports are the stock cells' own (`BL WL PL VB`); `st` is not a
port. The wrappers and the element exist only under `design/breakdown/`:
nothing under `design/netlists/` or `layout/` references either. Every
kinetics number of the model is `assumed` and none is `measured`
(`design/breakdown/README.md`).

`spec/leg-design-record.md` describes the leg; it names no endpoint and no
detect node (no occurrence of "endpoint", "detect" or "comparator" at
`fc1931eb`).

## 4. Is it usable as a timestamp? No.

- **It is not on the die.** `st` is a voltage a simulator computes from the
  model's damage integral. No cell, leg or pad produces it, so no counter on
  the die can be latched by it.
- **Even in simulation it is a pass/fail at fixed instants, not a time.** The
  decks read `st` at fixed instants with `.meas` cards only, no `WHEN`
  targets (the README keeps to measurements the fleet runner grades). That is
  the pass/fail-at-many-pulse-widths method #780 was filed to replace.
- **Its timing is the assumed physics, not a path delay.** `st` rises when
  the damage `D` reaches 1 under the E-model rate `t50(E) = tref * exp(-gam *
  (E - E_bd))` with a per-instance Weibull quantile, then completes over
  `t_comp` (10 ns, `assumed`). The model has no temperature or process
  dependence of its breakdown statistics (the record's "Limits of these
  decks"), so there is no detect-path delay to state across PVT: no detect
  path exists.

What the record does give across PVT, all conditional on the assumed model
(`sim/run3-pad-source-cell/records/20261205-053841-8b5a268.md`):

| Quantity | Range over PVT and VDD | Where in the record |
|---|---|---|
| Turn-on of the committed leg: switched line 2 ns / 5 ns after `PROG_EN` | 68 to 86 % / 93 to 99 % of the pad | "The committed path: pad, program leg, selectors, drawn cell" |
| Completion after `PROG_EN` of the quantile-0.999 cells that latch, 9.60 V pad (min / median / max) | 34.95 / 39.86 to 39.93 / 39.95 ns, 15 of 15 at each VDD | endpoint table |
| Same, 9.65 V pad | 24.95 / 29.94 to 29.95 / 29.95 ns, 15 of 15 at each VDD | endpoint table |
| Same, 9.50 V pad | none by the deadline; Monte Carlo 1452 of 1500 | endpoint table, Monte Carlo table |

These are not a breakdown-time expectation. They are what one assumed model
does on PR #640's proposed pad ladder; none is measured.

## 5. What exists today

### 5.1 Program leg

`.subckt program_leg PROG_EN READ_EN VDD VSS BL VPP`
(`design/netlists/program_leg.spice`): `VPP` -> `MSW` (`pfet_06v0`) -> `RB`
(`ppolyf_u_2k_6p0`) -> `BL` (`spec/leg-design-record.md` section 1).

| Node | What it is | Changes at breakdown? |
|---|---|---|
| `PON`, `PONB` | Interlock output `PROG_EN & ~READ_EN` and its inverse | No: set by the enables |
| `PG`, `PGB` | Cross-coupled level shifter output that drives the gate of `MSW` | No: set by `PON` |
| `RB_TOP` | Drain of `MSW`, top of the ballast | No: it follows the pad while `MSW` is on; the ballast takes the drop |
| `BL` | Leg output, the switched line | **Yes**: it sags as the filament loads the ballast |
| Leg current | Not a node: no sense resistor, mirror or other element develops it | **Yes** |

So the two quantities that move at breakdown are the leg current and the
switched-line voltage. Both live in the pad-voltage domain, and neither is
developed anywhere that 3.3 V logic could compare it.

Recorded size of the step, conditional on the assumed model (same record;
the intact and the formed figures come from different decks):

| Quantity | Intact cell | Forced-formed filament |
|---|---|---|
| Switched line at a 9.5 V pad | 8.82 to 9.42 V, 5 ns after `PROG_EN` | 3.57 to 6.12 V at the deadline (1 ohm) |
| Current through the path | The devices' own leakage; the record summary gives no figure | 0.16 to 0.89 mA over the record's decks, orientation- and filament-dependent |

The forced 1 ohm filament is a limit case far outside the assumed filament
distribution. The threshold of a real front end has to be set over that
distribution, which is #783's work.

### 5.2 Read leg

`.subckt read_leg PROG_EN READ_EN VCLAMP IREF VDD VSS BL SENSE RDATA`
(`design/netlists/read_leg.spice`) is a current-threshold comparator: the
bit-line current is mirrored against a bench-supplied `I_ref` at `SENSE`, and
two inverters give `RDATA`. It cannot serve as the detect:

- Its bit-line connection is the `nfet_06v0` isolation switch `MSW`, gated by
  `RON = READ_EN & ~PROG_EN` (`design/cells/leg_interlock.sch`). During a
  program pulse `READ_EN` is low and the switch is off, so the comparator is
  disconnected from the bit line exactly when a detect is needed.
- `spec/architecture.md` section 1.2 requires that: `READ_EN = NOT(PROG_EN OR
  PROG_ARM)` for the whole armed state, "so a sense amplifier is never exposed
  to a program-voltage transient". Using the read leg during the pulse would
  amend a ratified line.
- Beyond `MSW` it is 3.3 V thin-oxide devices, and its reference is a bench
  `I_ref` sized for read currents (`spec/leg-design-record.md` section 4).

### 5.3 Sibling blocks

A detect for #780 has to do two things: observe the leg current or the
switched-line voltage at the pad voltage, and return a logic decision within
a few `clk` cycles, because its latency adds to every timestamp.

| Block | Read at | What it is | Against the need |
|---|---|---|---|
| `2AMLogic/gf180-comparator` | `cc289f9b`, 2026-12-05 | Dynamic latched comparator: a static differential preamplifier into a StrongARM latch; 3.3 V +-10 % on `nfet_03v3`/`pfet_03v3`; ports `vinp vinn clk ibias dout doutb`; input common mode 1.65 V; ratified decision time 1.5 ns at 50 mV overdrive (post-layout misses at 7 of 45 corners, worst 2.034 ns); 20,596 µm² placed; below T1 (9 of 11 T1 items met) | Right speed, wrong domain. Its inputs are 3.3 V devices specified around mid-rail; the leg offers no low-voltage node and no sense element. Behind a new high-voltage front end it could be the decision element; it cannot connect to the leg as it stands |
| `2AMLogic/gf180-current-adc` | `fc936c75`, 2026-12-05 | Current-input integrating ADC at specification phase: "There is no schematic, no testbench, no RTL and no layout." Draft: 100 pA to 100 µA, conversion time 20 ms at the lowest in-range current, 3.3 V +-10 %, 20 MHz clock; "None is derived from a measurement." | Right quantity, wrong time scale. An integrating conversion cannot timestamp an event at cycle resolution, and nothing of it is designed |

Sources: `gf180-comparator`, its `README.md`, `manifests/integrator.json`
and `spec/consumers.md`; `gf180-current-adc`, its `README.md`. Their facts
are theirs to change; re-read them before designing against either.

## 6. Finding

1. The program leg produces no signal that can serve as breakdown detect.
2. The "one-cycle endpoint" is `st`, a state of the assumed breakdown model
   that exists only in simulation. It is not a timestamp and has no path
   delay.
3. The read leg's comparator is unusable during a program pulse, by design.
4. Neither sibling block supplies a detect. A comparator on the program
   current, or on the switched-line voltage, behind a high-voltage front end
   is needed: a new analog block, filed as #783 with its requirement and
   acceptance list.
5. Nothing here contradicts or changes the results of
   `sim/run3-pad-source-cell`. The endpoint stays a valid
   yield-at-one-pulse-width measurement under its stated assumptions. It is
   not a time measurement.

## 7. What this pass does not build

The remainder of #780, each item waiting on #783 or on a ruling:

- [ ] Register-map amendment in `spec/architecture.md` section 5.
- [ ] RTL and tests: detect mid-pulse, no detect, detect in the first cycle,
  reset during a pulse, both end-of-pulse options.
- [ ] Time resolution and detect latency, from simulation.
- [ ] Bench-plan addition for a time-to-breakdown record, including censored
  samples.

The digital capture could be written ahead of its signal against an
abstract input, as `rtl/antifuse_spi_regs.v` already takes `sense_in` and
`pump_ready` (`rtl/README.md`, "Analog-side handshake"), with the default
pulse unchanged. It is not, for two reasons: the Champion review of #780
asks the Builder to stop and report when a new comparator is required, and
the time base of the capture is better chosen after the detect latency of
#783 is known rather than before.

## Open items

- **OPEN-D1: the detect front end (#783).** Sensed quantity, threshold,
  minimum assertion time, latency across PVT, area and pads on each die.
  The decision record is
  [`breakdown-detect-decision.md`](breakdown-detect-decision.md) (#814); the
  measured figures arrive with #815 to #819.
- **OPEN-D2: sequence.** Whether the digital capture is built before a
  detect source exists, or after #783 lands. Held for the operator on #780.
- **OPEN-D3: time base of the capture.** Resolution, range and prescaler
  follow from the latency under OPEN-D1.
- **OPEN-D4: a bench-side alternative, not evaluated here.** The leg current
  is observable at the `VPP` pad, so a bench current monitor and a scope
  could time the breakdown step without an on-die front end. That would need
  a bench-plan revision, and a monitor that keeps the `VPP` source
  requirements V1 to V4 of `spec/run3-bench-plan.md` section 12.

## References

- `spec/leg-design-record.md` sections 1 and 4.
- `spec/architecture.md` sections 1.2, 4 and 5.
- `design/breakdown/README.md`, `design/breakdown/af_breakdown.spice`,
  `design/breakdown/cell_candidates_bd.spice`.
- `sim/run3-pad-source-cell/README.md` and
  `sim/run3-pad-source-cell/records/20261205-053841-8b5a268.md`.
- `rtl/README.md`, "Analog-side handshake".
- `2AMLogic/gf180-comparator`, `2AMLogic/gf180-current-adc` (public gf180
  canaries; circuit facts only).
