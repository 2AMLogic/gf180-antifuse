# Decision Record: Time-to-Breakdown Capture

**Status**: Proposed. **Revision 2 (2026-12-06) records the digital capture**
built against an abstract `bd_detect` input: amendment A2 of
`spec/architecture.md` section 5 (section 7 below), built by the operator
ruling on #780 (option b). Revision 1 (2026-12-05) is the **finding** that
issue #780 asked for first: the die has no breakdown-detect signal to time,
so the analog front end is a separate block (#783) and is not designed here.
A2 preserves all pre-A2 reset defaults and A1 command-distance guarantees while
explicitly amending `spec/architecture.md` §5 step 6 and
`spec/spi-register-implementation-decision.md` to align the disarm-on-write
boundary with #639's post-`FIRE` pump wait (idle arm `BUSY = 0` rather than
pre-strobe; section 7.6); it grants no physical stress or access-device
exposure relaxation.
**Date**: 2026-12-05 (revision 2: 2026-12-06; revision 3: 2026-12-07)
**Scope**: Issue #780. Revision 1: whether the program leg already produces
a signal that can serve as breakdown detect, what the "one-cycle endpoint" of
`sim/run3-pad-source-cell` is, and whether the sibling
`2AMLogic/gf180-comparator` supplies one (sections 3 to 6). Revision 2: the
registers, RTL behaviour, time base and figures of the capture (section 7)
and the time-to-breakdown record it feeds
(`spec/run3-bench-plan.md` section 14). Revision 3 (2026-12-07, #857, on the
operator's ratification of PR #796): the routed multi-corner STA of the
post-A2 RTL under an ideal clock, which re-quotes the ns figures of
section 7.4 as an ideal-clock estimate and leaves OPEN-D3 open for routed
(propagated) clock qualification; the cycle counts are unchanged. Circuit and measurement content
only. Revision 1 examined this tree at `fc1931eb`. Revision 2's digital
timing evidence comes from the RTL and five bench configurations re-run at
`bf1e6331` (first reviewed at `080527c7`; `read_en` gating and the bench
runner changed after that commit, and the figures in section 7.4 were
reproduced at `bf1e6331`). Revision 3's routed evidence is the committed
route and STA reports under `rtl/pnr/a2` and `rtl/sta/a2`, produced at
`d8a254a3`. Section 5.3 identifies the sibling revisions.

## 1. Question

The capture of #780 counts `clk` cycles from the rise of `prog_en` and
latches the count when a breakdown-detect signal asserts. Issue #780 asks,
before any RTL, whether the program leg already produces that signal or
needs a comparator on the program current, and names the "one-cycle endpoint"
as the candidate.

## 2. Answer

**No signal on the die marks a breakdown.** The "one-cycle endpoint" is the
state node of a simulation-only breakdown model, not a circuit node. The
program leg has no current-sense circuit or detect output; the read leg's
comparator is disconnected from the bit line for the whole armed state; and
neither sibling block can observe the program leg without a new
high-voltage front end. **A new analog detect front end is required
(#783).** It is not designed here: the curation of #780 puts any analog
change out of scope, and its Champion review asks the Builder to stop and
report when a new comparator is required. Revision 1 therefore built nothing
else. The operator ruling on #780 (2026-12-06, option b) then chose to build
the digital capture ahead of its signal: revision 2 (section 7) is that
capture, against an abstract `bd_detect` input that nothing on the die
drives until #783 lands.

## 3. The "one-cycle endpoint"

| Aspect | What it is | Where |
|---|---|---|
| Node read | `st`, the latched breakdown state (0 to 1) of the behavioral element `af_breakdown`: `Bst st 0 V = 'max(prog, v(sd))'` | `design/breakdown/af_breakdown.spice` |
| How the decks reach it | `v(xcell.xbd.st)` in the cell decks and `v(xc_1_1.xbd.st)` in the pad decks, each with `.meas tran ... FIND ... AT` at fixed instants | `sim/run3-pad-source-cell/benches.py` |
| "One cycle" | The deck deadline `T_DEADLINE = CLK = 50 ns`, equal in duration to the shortest SPI pulse at 20 MHz (`PULSE_WIDTH = 1`) | `sim/run3-pad-source-cell/model.py` |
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
- **The decks sample model state at fixed instants.** Their `.meas` cards
  read `st` at scheduled times. The endpoint table estimates a crossing
  from those samples.
- **Its timing is the assumed physics, not a path delay.** `st` rises when
  the damage `D` reaches 1 under the E-model rate `t50(E) = tref * exp(-gam *
  (E - E_bd))` with a per-instance Weibull quantile, then completes over
  `t_comp` (10 ns, `assumed`). The model has no temperature or process
  dependence of its breakdown statistics (the record's "Limits of these
  decks"), so there is no detect-path delay to state across PVT: no detect
  path exists.

The pad deck holds row 1 and column 1 selected before `PROG_EN` rises
(`sim/run3-pad-source-cell/benches.py`, `pad_body`). In the SPI top the
program strobe enables both decoders at launch. Timing from that integrated
launch remains open. These are the preselected deck's results across PVT
under the assumed model
(`sim/run3-pad-source-cell/records/20261205-053841-8b5a268.md`).

| Quantity | Range over PVT and VDD | Where in the record |
|---|---|---|
| Turn-on of the committed leg: switched line 2 ns / 5 ns after `PROG_EN` | 68 to 86 % / 93 to 99 % of the pad | "The committed path: pad, program leg, selectors, drawn cell" |
| Completion after `PROG_EN` of the quantile-0.999 cells that latch, 9.60 V pad (min / median / max) | 34.95 / 39.86 to 39.93 / 39.95 ns, 15 of 15 at each VDD | endpoint table |
| Same, 9.65 V pad | 24.95 / 29.94 to 29.95 / 29.95 ns, 15 of 15 at each VDD | endpoint table |
| Same, 9.50 V pad | none by the deadline; Monte Carlo 1452 of 1500 | endpoint table, Monte Carlo table |

The completion times are interpolated model estimates. In
`sim/run3-pad-source-cell/model.py`, `latch_time()` linearly interpolates the
`st = 0.99` crossing. At 9.60 V the earliest estimate is bracketed by the
30 and 35 ns samples, and the latest by 35 and 40 ns. At 9.65 V the
corresponding brackets are 20–25 and 25–30 ns. The hundredths of a
nanosecond in the table are interpolation output from this 5 ns grid.

## 5. What exists today

### 5.1 Program leg

`.subckt program_leg PROG_EN READ_EN VDD VSS BL VPP`
(`design/netlists/program_leg.spice`): `VPP` -> `MSW` (`pfet_06v0`) -> `RB`
(`ppolyf_u_2k_6p0`) -> `BL` (`spec/leg-design-record.md` section 1).

| Node | What it is | Changes at breakdown? |
|---|---|---|
| `PON`, `PONB` | Interlock output `PROG_EN & ~READ_EN` and its inverse | No: set by the enables |
| `PG`, `PGB` | Cross-coupled level shifter output that drives the gate of `MSW` | No: set by `PON` |
| `RB_TOP` | Drain of the conducting `MSW`, top of the ballast | Can sag below `VPP` as filament current increases the switch drop (approximately `I × R_on`) |
| `BL` | Leg output, bottom of the ballast | Can sag further. The ballast drop `V(RB_TOP) − V(BL)` increases with leg current |
| Leg current | Current through the switch and series ballast | Can rise when the filament forms |

These voltages and the current through the ballast are analog observables
in the pad-voltage domain. The leg has no circuit that compares them and
exports a logic-level detect.

Recorded size of the step, conditional on the assumed model (same record;
the intact and the formed figures come from different decks):

| Quantity | Intact cell | Forced-formed filament |
|---|---|---|
| Switched line at a 9.5 V pad | 8.82 to 9.42 V, 5 ns after `PROG_EN` | 3.57 to 6.12 V at the deadline (1 ohm) |
| Current through the path | Leakage after settling. At turn-on the switched line also draws charging current. The record summary gives no intact-current bound | 0.16 to 0.89 mA over the record's decks, orientation- and filament-dependent |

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
  program pulse the switch is commanded off, so the comparator has no
  enabled path to the bit line when a detect is needed. The switch's
  bit-line terminal still sees the program transient.
- An accepted `READ_STROBE` sets `RD_BUSY`. The controller drives
  `READ_EN = RD_BUSY AND NOT(PROG_ARM OR PROG_EN)`, including the inhibit
  during pump wait (`spec/architecture.md` §1.2, as corrected by its
  Amendment A3).
- Beyond `MSW` it is 3.3 V thin-oxide devices, and its reference is a bench
  `I_ref` sized for read currents (`spec/leg-design-record.md` section 4).

### 5.3 Sibling blocks

A detect for #780 has to do two things: observe the leg current or the
switched-line voltage at the pad voltage, and return a logic decision within
a few `clk` cycles, because its latency adds to every timestamp.

| Block | Read at | What it is | Against the need |
|---|---|---|---|
| `2AMLogic/gf180-comparator` | `cc289f9b`, 2026-12-05 | Dynamic latched comparator: a static differential preamplifier into a StrongARM latch; 3.3 V +-10 % on `nfet_03v3`/`pfet_03v3`; ports `vinp vinn clk ibias dout doutb`; input common mode 1.65 V; ratified decision time 1.5 ns at 50 mV overdrive (post-layout misses at 7 of 45 corners, worst 2.034 ns); 20,596 µm² placed; below T1 (9 of 11 T1 items met) | Its 3.3 V inputs operate around mid-rail. Using it to compare a ballast voltage or leg current requires a front end that brings the pad-domain signal into this input range |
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

## 7. The digital capture (revision 2026-12-06, #780 option b)

**Operator ruling (2026-12-06, attended round `20261206-attended`, question
`af780-ttb`).** Asked whether to build the high-voltage detect front end for
Run 3 or defer time-to-breakdown, the operator answered: "let's push to get
as much in on antifuse as possible; we will have several days next week to
downsize if needed." Applied on #780 as option b: build the digital capture
now against an abstract `bd_detect` input, in parallel with the detect front
end (#783). The operator accepts possible rework if the front end is a slow
converter rather than a fast comparator, and scope may be cut if the die does
not close. The resolution is recorded on #780; a change of option or scope
needs a new one.

### 7.1 What is built

`rtl/antifuse_spi_regs.v` gains one input, `bd_detect`, passed through
`rtl/antifuse_digital_top.v`: the breakdown-detect decision of the program
leg's front end (1 = detected), asynchronous and double-flop synchronized
like `sense_in` and `pump_ready`. Nothing on the die drives it until #783
lands. Drive the input low for a digital no-detect test. Physical breakdown
observations are unavailable until the front end is qualified.

Amendment A2 of `spec/architecture.md` section 5 defines the following
device-specific SPI registers, detector flags and pulse cutoff behavior.

| Addr | Name | R/W | Reset | Content |
|---|---|---|---|---|
| `0x06` | `TTB_CTRL` | R/W | `0x00` | `bit0` = `TTB_EN` (capture each pulse). `bit1` = `TTB_END_ON_DETECT` (end early on a captured detect). ARM and FIRE retain both bits until an accepted `TTB_CTRL` write or reset. `bits[7:2]` reserved: a write with any of them set is rejected whole |
| `0x07` | `TTB_STATUS` | RO | `0x00` | `bit0` = `TTB_DET` (a detect was captured), `bit1` = `TTB_CENS` (the pulse ended with no detect: right-censored), `bit2` = `TTB_FIRST` (captured in the first cycle). `bits[7:3]` read 0 |
| `0x09` | `TTB_TIME_L` | RO | `0x00` | `TTB_TIME[7:0]`, the latched count |
| `0x0A` | `TTB_TIME_H` | RO | `0x00` | `TTB_TIME[15:8]` |
| `0x0B` | `PULSE_WIDTH_H` | R/W | `0x00` | High byte of the pulse width |

`TTB_DET` and `TTB_CENS` are never both set. Both clear means there is no
captured result. Reset and each accepted ARM clear the flags and both time bytes. They stay
zero while a result is pending or for a pulse launched with capture disabled.

### 7.2 The default is unchanged

With `TTB_CTRL = 0x00` and `PULSE_WIDTH_H = 0x00`, both reset values, the
pulse is the fixed-width pulse of section 5 and `bd_detect` has no effect:
`prog_en` is high for exactly `PULSE_WIDTH` cycles. Writing zero to
`TTB_CTRL` after a completed capture disables capture for subsequent pulses
and preserves the previous `TTB_STATUS` and both `TTB_TIME` bytes until an
accepted ARM or reset. A `PULSE_WIDTH` write of `0x00` is rejected while
the high byte is zero.
The bench checks the disabled pulse in `ttb_default_pulse_unchanged_when_disabled`
and the retained cycle-5 hit in `ttb_result_cleared_by_next_arm`.

### 7.3 What the count means

When `TTB_EN` is 1 at pulse launch, a 17-bit counter starts at the
`prog_en` rise, including after a pump wait. The first flop samples
`bd_detect` on each rising clock edge. Only edges that close a `prog_en`
cycle are eligible, including the final edge. The first eligible high
sample identifies capture cycle `n`. Two clocks later the sequencer
latches the result.

- `TTB_TIME` = `n - 1`: the complete `clk` cycles from the `prog_en` rise to
  the start of the capture cycle. The detector sampled high at the end of cycle
  `TTB_TIME + 1`.
- `TTB_FIRST` = 1 exactly when `TTB_TIME = 0`: the detect was captured in
  the first `prog_en` cycle, including a level already high at launch that
  persists through the first sample.
- `TTB_DET` = 1.

The two synchronizer cycles are removed inside the RTL, so the count names
the capture cycle and not the latch cycle. If the pulse ends with no detect,
the detector observation is right-censored: `TTB_CENS` = 1 and `TTB_TIME` = the pulse
length in cycles. The censoring becomes final two `clk` cycles after
`prog_en` falls, so a detect captured in the last pulse cycle still counts
as a detection and a `bd_detect` that rises after `prog_en` fell does not.

`TTB_STATUS` and `TTB_TIME` clear when the next arm is accepted, or on
reset, as `PROG_DONE` does. A read strobe between two pulses leaves them
alone.

### 7.4 Resolution, latency and range (from simulation)

Every figure below is a cycle count measured by the bench
(`verification/tb_antifuse_spi_regs.v`: `ttb_latency_sweep_every_cycle`,
`ttb_end_on_detect_truncates_pulse`, `ttb_detect_in_first_cycle`,
`ttb_no_detect_is_right_censored`). A `bd_detect` rise was driven in every
cycle `n` = 1..24 of a 24-cycle pulse, and the bench checked its own
stimulus: that the DUT's first synchronizer flop captured the rise in cycle
`n`. A2 specifies the figures in cycles. The ns values are conversions
for the 20 MHz RTL bench configuration (`verification/run_spi_regs.sh`,
fifth configuration). Converting the cycle counts for silicon requires a
measured operating clock qualified by routed multi-corner STA with a propagated clock. Physical
breakdown timing also requires the detector timing budget (#783). The
other configurations run a 10 ns bench clock and report the same cycle counts.

| Quantity | Cycles | RTL ns at 20 MHz | Where it comes from |
|---|---|---|---|
| Resolution | 1 `clk` | 50 | the counter increments once per `clk`; adjacent capture cycles read back as adjacent counts |
| `TTB_TIME` | `n - 1` | (`n - 1`) x 50 | hold option, every `n` = 1..24 |
| Residual synchronizer offset in the encoded bin | 0 | 0 | `TTB_TIME = n − 1` identifies the cycle closed by the first high sample |
| First flop samples high to result valid | 2 | 100 | `TTB_DET` asserts and `TTB_TIME` latches two rising edges after that sample, including a sample on the last pulse edge |
| Quantization of an in-pulse rise, ideal sampling | 0 to 1 `clk` | 0 to 50 | the capture cycle starts up to one `clk` before the `bd_detect` rise, so `TTB_TIME x T_clk` is up to one period below the rise instant and never above it |
| First eligible high sample to `prog_en` falling with `TTB_END_ON_DETECT` | 0 to 2 | 0 to 100 | the programmed end still applies, including on the sampling edge (section 7.5) |
| Censoring final after `prog_en` falls | 2 | 100 | a detect in the last pulse cycle is still detected; a rise in the first cycle after the fall is not |
| Metastability | uncharacterized | uncharacterized | two flops reduce the probability of late resolution. The ideal RTL sweep supplies no upper bound on silicon sampling delay |

For an initially low, qualified detector and an ideal in-pulse transition,
let `C = TTB_TIME` and `T = 1/f_clk`. Relative to the `prog_en` rise,
`t_detect = C·T + q`, where the sampling residual spans up to one period.
A positive front-end delay `d` runs from rupture to detector rise, so
`t_breakdown = t_detect − d`. For a cell verified intact at launch, calibrated delay
bounds `[d_min, d_max]` yield a conservative rupture interval of
`[C·T − d_max, (C+1)·T − d_min]`. A delayed or missed sample can invalidate
that interval. Section 14 of the bench plan records the assumptions, stress
onset and censor limits. A zero post-read alone leaves intactness unknown at
any retry cadence. Section 14 requires read-path settling and missed-event
evidence or an independent intact-state check before assigning rupture
to one pulse. Physical delay and silicon sampling behavior await
characterization.

**Evidence tier of the range.** The 1..65,535-cycle pulse width and the
17-bit counter behind it are RTL and ideal-clock routed-STA evidence: the testbenches
exercise the widened datapath functionally, and the post-A2 route meets
setup and hold at 52 ns with an ideal clock at all 15 corners. At 50 ns,
all five assumed 3.3 V-class corners pass (+33.165 ns at `ss_125C_3v00`),
and 14 of 15 corners pass across the full matrix. The sole 50 ns failure
is at the out-of-class `ss_125C_1v62` (below and section 7.9).
Gate-level results for the A2 routes cover zero delay and nominal
TT/25 °C/1.8 V SDF only (`rtl/README.md`, "Post-A2 routes").

**Range and clock choice.** A 17-bit internal counter spans the two drain
cycles, reaching 65,536 at the final decision for a 65,535-cycle pulse.
The 16-bit readback holds either the zero-based detector bin or the full
pulse width. At one clock rate the pulse spans 1..65,535 cycles (4.8
decades). At the 20 MHz RTL bench clock the bin is 50 ns and the longest
single pulse is 3.27675 ms; at the 52 ns ideal-clock estimate for the post-A2 route
(below) they are 52 ns and 3.40782 ms. At a constant 6 V across a fresh
8 nm oxide (`D₀ = 0`, quantile floor `ubd = 10⁻⁶`), the E-model predicts
initiation
at 3.96 ms using the Region I reference of 8 V at 1 µs. For that model
example, `W / f_clk ≥ 3.96 ms` at full width implies a clock of at most
`65,535 / 3.96 ms` (about 16.55 MHz), with bins of at least 60.4 ns.
Using the pad deck's 9 V reference at 1 µs with the same oxide bias and
quantile gives 22.05 s and a crossover of about 2.97 kHz. Both are
model calculations. The ideal-clock routed STA below estimates the digital-side limit
(OPEN-D3 stays open for propagated-clock qualification); the measured
silicon clock remains open. At the
same field and quantile, a retry starting with damage `D₀` has
`(1 − D₀)` times the fresh-cell time remaining to initiation.
[E-model](../design/breakdown/af_breakdown.spice#L27-L39)
· [Region I parameters](../design/breakdown/breakdown_params.spice#L38-L57)
· [Pad-deck reference](../sim/run3-pad-source-cell/model.py#L199)

A physical soak requires the measured clock and resulting bin in its §14
record, a voltage–duration assessment and the §10 operator go-ahead for
that exposure. The Weibull plan §2 specifies a separate window in
cumulative pulse count, `N_max / N_min`.

A prescaler would lose resolution at the fast end. In the pad deck with
row 1 and column 1 already selected, all 45 quantile-0.999 cases at
9.60 V latched by the 50 ns deadline. The model places their 0.99 crossings
in the 30–35 or 35–40 ns sample intervals, and the 9.65 V crossings in
the 20–25 or 25–30 ns intervals (§4). Timing after integrated SPI launch
remains open. With negligible detector delay these deck endpoints share
bin 0 at 20 MHz and at the 52 ns clock re-quoted below, and would all
report FIRST. Resolving those crossings
individually requires a separately qualified bench measurement (OPEN-D4).
Use a pulsed waveform instrument as the reference for end-to-end
breakdown timing, comparing the detector bins against its time-aligned
stress and current traces at a common electrical endpoint.
With ideal sampling, an in-pulse detector rise after the first sampling edge
can reach bin 1 or higher. At 20 MHz that edge is 50 ns after `PROG_EN`
rises (52 ns at the re-quoted clock). The voltage window for multi-bin
silicon measurements remains open.

On constrained paths in the pre-#639, pre-A2 N=32 route, STA reported
Fmax of 20.26 MHz at `ss_125C_1v62` and 65.81 MHz at `ss_125C_3v00`
(periods of 49.4 and 15.2 ns) with four unconstrained endpoints. That
route carries none of the A2 datapath, so it is not evidence for A2.
[Historical STA report](../rtl/sta/antifuse_digital_top.sta.report.json#L990-L1001).

**Routed STA of the post-A2 RTL (revision 3).** The post-A2 N=32 RTL at
its default parameters (`ARM_TIMEOUT` 4096, `READ_SETTLE` 8,
`PUMP_WAIT_EN` 0) is synthesized, placed and routed with the request of
the pre-A2 route and timed with SPEF-annotated routed STA at the same 15
corners: ideal clock, zero output delay, no input delay on the
asynchronous inputs, klayout-tools 0.8.0, OpenROAD `26Q3-1510-g6cb3f2b704`
(`rtl/pnr/a2`, `rtl/sta/a2`; `rtl/README.md`, "A2: the post-A2 route").
**It does not close 20 MHz at one corner, `ss_125C_1v62`; 14 of 15 corners (all five 3.3 V-class corners) pass.** At the 50 ns clock, `ss_125C_1v62` fails
setup by 1.798 ns on 7 paths (total negative slack 7.120 ns); the committed
report records the count and the worst path only and does not identify the
individual paths; the other 14 corners meet 50 ns. Hold, max-transition and max-capacitance
are met at all 15 corners at both clocks (worst hold +0.336 ns at
`ff_n40C_5v50`). Fmax is 19.31 MHz at `ss_125C_1v62`, a 51.80 ns period;
every other corner lies above 20 MHz. A second STA at 52 ns (19.23 MHz),
the first whole-nanosecond period above that limit, meets setup and hold
at all 15 corners with +0.202 ns to spare at `ss_125C_1v62`. The
first-stage synchronizer inputs `cs_n`, `sclk`, `mosi`, `sense_in` and
`bd_detect` stay unconstrained, 5 endpoints per corner reported as
incomplete constraints; no input delay was added to hide them. The
per-corner figures are in `rtl/README.md`.
[50 ns STA report](../rtl/sta/a2/antifuse_digital_top.sta.report.json)
· [52 ns STA report](../rtl/sta/a2/antifuse_digital_top.sta.52ns.report.json).

**A2 timing re-quoted at the ideal-clock estimate, 52 ns (19.23 MHz).**
At `T = 52 ns`, the timestamp resolution is 52 ns and the result is valid
104 ns after the first eligible high sample. With `TTB_END_ON_DETECT`,
`prog_en` falls 0 to 104 ns after that sample (0 on the programmed final
edge, 52 ns one edge earlier). When the pulse runs its programmed width of
`W` cycles, the last eligible sample is on the pulse-end edge, `W × T`
after `prog_en` rises (52 ns to 3.40782 ms). If no eligible sample was high,
`TTB_CENS` becomes final two clocks after that edge, another 104 ns at this period.
The 20 MHz column above gives the conversions for the RTL bench clock.

**Which corner binds.** The only corner that fails 20 MHz, `ss_125C_1v62`, is
a 1.62 V library corner. It lies outside the 3.3 V-class `VDD_LOGIC` of row 1
of `spec/supply-domains-decision.md` (OI-1 still open), the same caveat
`rtl/README.md` keeps for the pre-A2 route. At the in-class slow corner
`ss_125C_3v00` the post-A2 route closes 50 ns by +33.165 ns (Fmax 59.40 MHz).
So the 52 ns re-quote is conditional: it is the STA test point that closes
the 1.62 V corner under an ideal clock, and 53 ns remains the planning
assumption. Ratifying a supply class does not qualify a clock: the capture
clock stays unqualified under OPEN-D3 whichever class is ratified, until a
propagated-clock STA and a measured silicon clock exist. For a 3.3 V-class `VDD_LOGIC` the 20 MHz statements keep their
ideal-clock STA support and 52 ns is not the binding figure.

**In-class figure is the normative one (the sibling's precedent).** The
sibling controller's ratified clock decision
([DR-0006](https://github.com/2AMLogic/gf180-efuse-otp/blob/eb2febe58f1ee195a11d2b238af5c996cc71c8c5/spec/decisions/0006-controller-clock-rate.md))
holds its corner set to its own 3.00 V to 3.60 V class and keeps a failing
out-of-spec period (its 10 ns, which fails at `ss_125C_3v00`, a corner inside
that class) on record as headroom, not as the clock. That sibling case is not a
corner outside the voltage class, so it is not precedent for setting a failing
corner aside. The argument here rests on this record's own reasoning: the
corner set of the supply class a row assumes is the normative one, and the
`ss_125C_1v62` corner lies outside the assumed class of row 1 of
`spec/supply-domains-decision.md` (OI-1 still open; neither class is ratified).
For the assumed 3.3 V class the ideal-clock figure is the 50 ns
(20 MHz) closure at `ss_125C_3v00`, and the `ss_125C_1v62` failure and the 52 ns
re-quote are disclosed out-of-class evidence that sets no clock for any
downstream row. Rows that need a figure for a 1.8 V-class domain (not ratified)
use the 53 ns planning assumption below, not 52 ns.

**The nanosecond conversions here are provisional; the cycle counts are the
normative figures.** The +0.202 ns margin is 0.39 % of the period and is
smaller than the same corner's STA clock skew (0.415 ns) and the P&R
route-stage skew (0.60608 ns), so a propagated clock could move the limiting path's
slack in either direction. The signed capture-minus-launch delay of that path
is not known from either report, so no minimum period is inferred from the
skew figures. 52 ns is the first whole nanosecond above the ideal-clock Fmax,
not a period chosen with skew headroom. Until the propagated-clock run exists,
quote capture timing in cycles and treat every ns figure above as an
ideal-clock estimate with no headroom; where a ns planning figure for a
1.8 V-class domain is unavoidable, 53 ns is a planning assumption (one
nanosecond above the 52 ns estimate), not a derived minimum.

**Hold is equally unqualified.** The worst hold slack is +0.336 ns
(`ff_n40C_5v50`), below the route's own 0.60608 ns clock skew, so a
propagated clock can turn hold negative as well as setup. A slower clock
recovers setup but cannot recover hold, so the 52 ns figure does not
mitigate it. Hold, like setup, is an ideal-clock result until the
propagated-clock run exists.

Both committed A2 STA reports use an ideal clock (`clock_mode` `ideal`,
`clock_propagation` null at all 15 corners). The 52 ns result is therefore
an ideal-clock estimate, not a qualified routed-clock result. The P&R
report's 0.60608 ns route-stage clock skew is an aggregate and cannot
establish the slack of the limiting path in either direction. Qualifying 52 ns needs setup and hold at all
15 corners from the routed DEF/SPEF with the pinned tool's
`constraints.propagated_clock` option; that run has not been made. At 50 ns
(20 MHz) 5 of 5 3.3 V-class corners and 14 of 15 corners overall pass; the one
failing corner is `ss_125C_1v62` (seven setup violations, -1.79781 ns).
For the selected supply class, a propagated-clock hold violation requires
repair on the failing path even at a slower operating clock. Recheck setup
and hold after any route change. If 20 MHz is also required at
`ss_125C_1v62`, check the existing route at 50 ns with a propagated clock.
If setup fails, use the reported path timing to guide the re-route.

The GF180 eFuse controller specifies a 1–100 µs controller pulse range and
ratified 10 MHz from routed multi-corner STA. A2 specifies a cycle range
for characterization and leaves the physical hold limit and routed clock
qualification open.
[eFuse pulse-width assumption](https://github.com/2AMLogic/gf180-efuse-otp/blob/eb2febe58f1ee195a11d2b238af5c996cc71c8c5/spec/efuse-otp.md)
· [eFuse clock decision](https://github.com/2AMLogic/gf180-efuse-otp/blob/eb2febe58f1ee195a11d2b238af5c996cc71c8c5/spec/decisions/0006-controller-clock-rate.md)

The programmed width is `{PULSE_WIDTH_H, PULSE_WIDTH}`, 1..65535 cycles. `PULSE_WIDTH = 0x00` stays illegal while `PULSE_WIDTH_H = 0x00`, so
the reset state keeps the pre-A2 rule; under a nonzero `PULSE_WIDTH_H` the
low byte may be 0, and `PULSE_WIDTH_H = 0x00` is rejected while the low byte
is 0. A host that wants a width whose low byte is 0 writes `PULSE_WIDTH_H`
first.

### 7.5 The two end-of-pulse options

- **Hold (`TTB_END_ON_DETECT = 0`).** The pulse runs for the programmed
  width `W`, including any time remaining after rupture.
- **End on detect (`TTB_END_ON_DETECT = 1`).** A hit in bin `C` delivers
  `min(W, C + 3)` cycles of `prog_en`. For example a last-cycle hit at
  `W = 40` gives `C = 39` and 40 delivered cycles. A level already high at
  launch can qualify only at the first in-pulse sample and gives FIRST if
  it persists. A level that ended in pump wait cannot shorten the pulse.
  CENS delivers `W` cycles. In each case the pulse end sets `PROG_DONE`
  and clears `PROG_ARM`, `BUSY` and `pump_en`.

The two give different post-breakdown stress and are different conditions: a
record taken with one is never pooled with one taken with the other
(`spec/run3-bench-plan.md` section 14).

### 7.6 Register rules under A2

- **Writes before FIRE.** A valid write to `TTB_CTRL` or `PULSE_WIDTH_H`
  while armed and idle takes effect, clears the arm and sets
  `PROTOCOL_ERROR` (architecture §5, program sequence item 6). Writes to
  the read-only `TTB_STATUS`, `TTB_TIME_L` or `TTB_TIME_H` preserve the
  result and set `PROTOCOL_ERROR`. This error also clears an idle arm, so
  a subsequent `FIRE` is rejected until the host arms again.
- **Writes while busy.** Every write — including target, width, `TTB_CTRL`, or
  `CTRL = 0x00` disarm — is rejected and sets `PROTOCOL_ERROR`. Once `FIRE`
  commits (`BUSY = 1`), #639's pump wait is an explicit exception to the
  pre-#639 "before `PROG_STROBE`" disarm wording even though `PROG_STROBE` and
  `PROG_EN` have yet to rise: **a target, width, or control write cannot cancel
  a committed `FIRE`**. Rejected writes preserve the frozen target, width and
  capture settings, and waiting consumes the remainder of the original
  `ARM_TIMEOUT` deadline. Synchronized `pump_ready` in time launches the
  committed pulse; timeout clears the wait and arm with zero `prog_en` cycles
  and `PROG_DONE = 0`; only `rst_n` aborts a committed wait or pulse. Why
  continuing the committed `FIRE` is acceptable: before #639, `FIRE` and
  `PROG_STROBE` asserted on the same cycle so no post-`FIRE` SPI cancel path
  existed; the host has already issued the explicit two-frame `ARM` + `FIRE`
  commitment with target and width frozen (preventing silent retargeting);
  keeping `BUSY = 1` uniformly write-rejecting avoids a nondeterministic cancel
  race against asynchronous `pump_ready` in the synchronizer; the original
  `ARM_TIMEOUT` bounds the wait; and `rst_n` remains the hard abort. During an
  active pulse the programmed end and detect rules still apply. SPI
  register reads remain available throughout. Starting an array read
  requires an accepted `READ_STROBE`.
- **Address `0x08` is left unused.** A1 requires every defined-register
  command byte to be at Hamming distance >= 4 from `FIRE` (`0xF8`). The
  write frame of address `0x08` is `0x88`, distance 3, so a writable register
  there would break A1's claim C1. The eleven defined registers give 22
  command bytes at minimum distance 4 (`0x80`, and the new `0x89` and
  `0x8A`); the bench computes it
  (`a2_defined_frames_keep_distance_from_fire`) and the single-bit-fault
  sweep runs over all 22.
- **Reset** truncates a captured pulse like any pulse, clears the capture
  and restores every A2 register. A `bd_detect` that arrives after the reset
  records nothing.

### 7.7 What the digital side needs from `bd_detect` (#783)

- It is sampled on each rising `clk` edge that closes a `prog_en` cycle (the
  last eligible edge is the rising edge where `prog_en` falls at `W·T`; edges
  after `prog_en` falls are not eligible). To be reliably captured on an
  eligible edge, `bd_detect` must meet the first synchronizer flop's setup and
  hold times (`t_su`, `t_h`) around that edge; for an asynchronous assertion to
  guarantee spanning an eligible edge with margin, hold it high for at least
  2 `clk` cycles (100 ns at 20 MHz, or 106 ns only if 53 ns is chosen as the planning period of a 1.8 V-class domain, for an analog front end that has no clock; section 7.4)
  while eligible edges remain. Holding
  `bd_detect` only until `prog_en` falls provides no setup margin if it rises
  just before the final eligible edge, and holding it high after `prog_en`
  falls creates no additional eligible edge. Apply bench-plan §14's
  sampling-uncertainty rule (including setup/hold aperture and metastability at
  that final edge) before assigning a physical censor bound from `CENS`.
- The first eligible high sample wins. For physical timing, verify a settled
  low detector before FIRE and through pump wait until launch. #783 must
  expose a bench-observable detector level or equivalent qualified baseline
  indication for that interval. SPI alone leaves the baseline unknown, so
  every SPI-only FIRST is `ambiguous_first` (§14 of the bench plan).
- Before inferring oxide timing, #783 must characterize intact-cell turn-on
  (including line charging), distinguish access-path faults from oxide
  events, and establish detection efficiency across the intended filament
  range. Record any blind interval and missed-event limits. Bench plan §14
  gives the rule for retaining whole-path observations under OPEN-T10.
- At the record's clock and corner, #783 must supply rupture-to-rise delay
  bounds and a sampling-uncertainty budget, including edge uncertainty and
  late sampling. Section 7.4 uses these and the measured stress-onset offset.
  Until qualified, the register supplies a sampled detector bin.

### 7.8 Evidence

`verification/run_spi_regs.sh` runs the capture tests in every configuration
(51 named tests in the suite, with configuration-specific skips), and
`verification/run_spi_mutations.sh` kills eight single-line mutants of the
capture. The five cases the issue names:

| Case | Named tests |
|---|---|
| Detect mid-pulse | `ttb_detect_mid_pulse_holds_full_pulse` (hold: cycles 2, 20, 39 and 40 of a 40-cycle pulse); `ttb_end_on_detect_truncates_pulse` (one control write, then six ARM/FIRE pairs with hits in cycles 1, 2, 10, 20, 39 and 40) |
| No detect | `ttb_no_detect_is_right_censored` (both options, 1- and 40-cycle pulses, and a rise after `prog_en` fell) |
| Detect in cycle 1 | `ttb_detect_in_first_cycle` (a rise in the first cycle, and a level already high at the pulse start; both options) |
| Reset during a pulse | `ttb_reset_during_captured_pulse` (reset with the detect inside the synchronizer, after the latch, and a clean capture afterwards) |
| Both end-of-pulse options | `ttb_latency_sweep_every_cycle` (hold and end on detect, a rise in every cycle of a 24-cycle pulse) |

Around them: `ttb_registers_reset_and_decode`,
`ttb_default_pulse_unchanged_when_disabled`, `pulse_width_16bit_range`,
`ttb_result_cleared_by_next_arm`, `ttb_max_pulse_width_no_wrap`,
`ttb_capture_after_pump_ready_wait` and
`ttb_ignores_detect_that_ended_in_pump_wait` (a high sample from the wait
cannot terminate the delayed pulse). Named tests and mutants are listed
in `verification/README.md`.

### 7.9 Signoff evidence for the A2 revision

The synthesized netlists, the placed-and-routed macro, the STA reports and
the gate-level reports under `rtl/synth/`, `rtl/pnr/`, `rtl/sta/` and
`verification/cocotb/report_digital_top*` were produced before #639 and
before A2: they carry neither `pump_en`/`pump_ready` nor `bd_detect`. Since
revision 3 the post-A2 RTL has its own synthesized netlist, route and
15-corner routed STA under `rtl/synth/a2`, `rtl/pnr/a2` and `rtl/sta/a2`
(section 7.4). The A2 routes also have gate-level reports
(`verification/cocotb/report_digital_top*_a2.json`, issue #820).

The signoff manifest archives the pre-A2 source and layout citations
(digital items 1–3 and 11), LVS (4), SDF simulation (7) and routed
characterization (8) in `historical_evidence`. The checked GDS and netlist
implement the earlier interface, so those rows graded `unmet` with reason
`no_evidence` while no corresponding A2 artifact existed. Since 2027-01-01
(issue #820) items 1–4, 7 and 11 cite the post-A2 N = 32 build and grade
`met`: the synthesized netlist with a freshness replay (1), the route's
attestation (2), DRC (3), LVS (4), the TT/25 °C/1.8 V SDF simulation at
50 ns (7) and the ERC, place-and-route and LVS triple (11). Item 8 stays
`unmet`: the routed characterization covers the pre-A2 route only. Item 5
stays `unmet` for the timing reasons below. This is an evidence record, not
a change to any requirement; `signoff/README.md` states what each citation
does and does not show, and `signoff/pre-a2-audit.json` what remains of the
pre-A2 builds.
Digital item 9 grades the shipped testbenches on the current RTL and uses
the cold-start attestation from the merged verification inventory.
The routed N=32 macro has ideal-clock setup and hold evidence at 52 ns at
all 15 corners; at 50 ns it meets setup and hold at every in-class corner and
fails setup only at the out-of-class `ss_125C_1v62` (seven setup violations,
worst slack -1.79781 ns; section 7.4). The committed report names one path, whose endpoints
the routed Verilog maps to `arm_cnt[1]` and `arm_cnt[11]`, and does not name
the other six endpoints, so no claim is made here about which datapath, the 16-bit
`PULSE_WIDTH_H` range (W = 1..65,535) or the capture, owns the failure. The
range and capture are simulated at gate level at zero delay and with nominal
TT/25 °C/1.8 V SDF at 50 ns, not at the other corners. Both setup and hold are ideal-clock
results: the worst hold slack (+0.336 ns) is under the route's 0.60608 ns
skew, so neither is qualified under a propagated clock.

## Open items

- **OPEN-D1: the detect front end (#783).** Sensed quantity, threshold,
  minimum assertion time, delay bounds, sampling uncertainty and event
  discrimination across PVT, area and pads on each die (section 7.7).
  The decision record is
  [`breakdown-detect-decision.md`](breakdown-detect-decision.md) (#814); the
  measured figures arrive with #815 to #819.
- **OPEN-D2: sequence.** Closed 2026-12-06 by the operator ruling on #780:
  option b, the digital capture built before its signal (section 7).
- **OPEN-D3: time base of the capture.** Decided in revision 2 for the
  digital side as 1-cycle resolution with a 16-bit range (section 7.4).
  Partly answered 2026-12-07 (revision 3, #857): routed multi-corner STA
  of the post-A2 N=32 RTL under an ideal clock meets setup and hold at 52 ns
  at all 15 corners and fails 20 MHz at `ss_125C_1v62` by 1.798 ns, so the
  ideal-clock estimate is 1-cycle resolution at a clock of at most
  19.31 MHz, re-quoted at 52 ns in section 7.4. The binding corner
  is outside row 1's 3.3 V-class `VDD_LOGIC` (in-class `ss_125C_3v00` closes
  50 ns, Fmax 59.40 MHz), so 52 ns is the tested ideal-clock period, not a
  qualified silicon period (53 ns stays an optional planning assumption for a
  1.8 V-class domain, and the silicon operating period stays open); and its +0.202 ns margin is below the route's own clock skew (and the
  +0.336 ns worst hold is too), so ns figures stay provisional, hold is as
  unqualified as setup, and cycles are normative. Open work includes
  propagated-clock setup and hold at 52 ns on the routed DEF/SPEF, measuring
  the bench clock, and routing the A2 RTL at N = 3. Repair any in-class
  hold violation regardless of clock rate. Setup recovery for 20 MHz at
  `ss_125C_1v62` is optional and depends on whether that operating point is
  required (§7.4). Revisit the resolution choice with those results and the
  latency under OPEN-D1.
- **OPEN-D4: a bench-side alternative, not evaluated here.** The leg current
  is observable at the `VPP` pad, so a bench current monitor and a scope
  could time the breakdown step without an on-die front end. That would need
  a bench-plan revision, and a monitor that keeps the `VPP` source
  requirements V1 to V4 of `spec/run3-bench-plan.md` section 12.
- **OPEN-D5: a record template and format check.** Section 14 of
  `spec/run3-bench-plan.md` defines the fields of a time-to-breakdown record.
  Added by #953:
  [`measurements/TEMPLATE-time-to-breakdown.md`](../measurements/TEMPLATE-time-to-breakdown.md)
  and the `time_to_breakdown` rules of `scripts/check_measurements.py`; the
  `tddb` quantity (OPEN-T5 of the Weibull plan) has its own. This checks a
  Proposed format and ratifies nothing.

## References

- `spec/leg-design-record.md` sections 1 and 4.
- `spec/architecture.md` sections 1.2, 4 and 5.
- `design/breakdown/README.md`, `design/breakdown/af_breakdown.spice`,
  `design/breakdown/cell_candidates_bd.spice`.
- `sim/run3-pad-source-cell/README.md` and
  `sim/run3-pad-source-cell/records/20261205-053841-8b5a268.md`.
- `rtl/README.md`, "Analog-side handshake" and "Time-to-breakdown capture".
- `verification/README.md`, the capture's named tests and mutants.
- `spec/tddb-weibull-plan-proposed.md` section 2 (the observation window the
  range of section 7.4 is sized against; PROPOSED).
- `spec/run3-bench-plan.md` section 14 (the time-to-breakdown record).
- `2AMLogic/gf180-comparator`, `2AMLogic/gf180-current-adc` (public gf180
  canaries; circuit facts only).
