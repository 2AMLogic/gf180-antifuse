# Decision Record: Run 3 Test Chip Bench Plan (Direct-Pad Cells)

**Status**: Proposed for operator ratification. Adds a bench and extraction
plan for the Run 3 test chip (quarter-slot target; space not yet secured);
relaxes and amends nothing in `spec/measurement-matrix.md` (ratified, tied to
the SPI path of the 32x32 array), `spec/run3-test-chip-floorplan.md`,
`spec/cell-candidates.md` or any other record. Numeric values not derived from a model, a ratified record or a
measurement are **OPEN items**; none is invented here.
**Date**: 2026-10-29
**Scope**: Issue #212, part of #203. For the direct-pad cells of the floorplan
record: instrument list and limits, stimulus, what is recorded per instance,
the extraction of V_bd, programmed and unprogrammed resistance and read
margin, per-measurement-cell sample sizes and minimum detectable effect, the
physical-programming safety statement, and the `measurements/` layout. Does
**not** run any measurement, set pad/HV structure (#210) or change the
floorplan (#206). Silicon is not expected before Q2 2027 at the earliest.

**Revision 2026-12-05 (#770).** Adds §12: what the nine-bit SPI demo's
dedicated `VPP` pad places on the bench source, taken from the simulation
record cited there. Nothing above it changes; the pad set point (OPEN-B9)
and the disposition of the access-device overstress (#775) stay open.

**Revision 2026-12-05 (#781).** Adds §13: the direct resistance measurement
through the bit-line test path
([`spec/run3-test-path-decision.md`](run3-test-path-decision.md)): what is
forced, what is read, the floor measurement and how the calibration rungs are
used. Nothing above it changes; OPEN-B1 to OPEN-B9 stay open.

**Revision 2026-12-06 (#789).** Brings §12, OPEN-B9 and the Decision
paragraph into agreement with the selection recorded on #775: for Run 3 the
selected cell's 6 V access-device overstress in the post-breakdown hold is
accepted as a recorded condition, with 9.85 V the upper bound at the `VPP`
pin. No limit moves: the §10 physical-programming limits are unchanged and
the set point inside the bound stays OPEN-B9.

**Revision 2026-12-06 (#780).** Adds §14: the time-to-breakdown record of
one program pulse, from the on-die capture of register-map amendment A2
([`spec/time-to-breakdown-decision.md`](time-to-breakdown-decision.md) §7):
what is recorded per instance and how censored samples are kept. Nothing
above it changes; OPEN-B1 to OPEN-B9 and OPEN-T4 to OPEN-T5 stay open. No
sample can be taken until the detect front end (#783) drives `bd_detect`.

**Revision 2026-12-24 (#937).** Adds §15: the decision on ramping the thin
NMOS cells (M1-M4) at two or more ramp rates. The decision keeps **one ramp
rate** for every instance and states what that gives up; the rate is recorded
with its unit per instance. §2's first fixed limit, OPEN-B8 and the Decision
paragraph are brought into agreement with it. Nothing else above it changes;
no rate value is chosen (OPEN-B8 stays open) and OPEN-B1 to OPEN-B7 and
OPEN-B9 to OPEN-B10 are untouched.

## Context

The chip has no SPI path, no on-die sense amplifier and no on-die `I_ref`
(`spec/run3-test-chip-floorplan.md`): every instance is reached by pad. The
questions the silicon must answer are, per candidate and per split, the V_bd
distribution, the programmed resistance and the read margin.
`spec/measurement-matrix.md` §2-§3 define "programmed" and "read margin" from
the one-bit `RDATA` comparator; that path does not exist here, so those two
definitions are re-derived from bench-measured pad current in §4-§6 below.
What is reused unchanged from the matrix record: one record = one measurement
cell; Clopper-Pearson exact intervals; programmed and unprogrammed
distributions never merged; raw per-instance outcomes listed, exclusions never
dropped; append-only records. Extending `measurement-matrix.md` in place was
rejected (it is ratified and SPI-specific); it receives a cross-reference only.

## 1. Unit of replication and the eight measurement cells

An **instance** is one cell with a private plate pad (PL); a **group** is the
set of instances sharing one BL and one WL pad (floorplan). A **measurement
cell** is one (candidate x capacitor geometry x access sizing) combination.
There is **no pulse-condition axis** on this chip: each instance gets exactly
one voltage ramp, so one instance gives one V_bd sample (floorplan, "Program
pulse voltage/width"). Result tables are per measurement cell:

| Measurement cell | Group (shared BL/WL) | Geometry | Sizing | n | PL pads |
|---|---|---|---|---|---|
| M1 | C1-Amin | Gmin | Amin | 4 | L01-L04 |
| M2 | C1-Amin | G2x | Amin | 4 | L05-L08 |
| M3 | C1-A2x | Gmin | A2x | 4 | L09-L12 |
| M4 | C1-A2x | G2x | A2x | 4 | L13-L16 |
| M5 | C2-Amin | Gmin | Amin | 5 | L17-L21 |
| M6 | C2-Amin | G2x | Amin | 5 | L22-L26 |
| M7 | C3-Amin | Gmin | Amin | 5 | L27-L31 |
| M8 | C3-Amin | G2x | Amin | 5 | L32-L36 |

Rules (inherited from `spec/measurement-matrix.md` §1 and `CLAUDE.md`): a
record covers exactly one row of this table; no record, table or summary line
pools rows (not Gmin with G2x, not Amin with A2x, not candidates), and no
pooling is allowed to raise n. A cross-split comparison is a report built from
several records. The wiring caveat of the floorplan applies: M1 and M2 share a
BL and a sense path, as do M3/M4, M5/M6 and M7/M8; they are separate records
but not electrically independent (see §5 leakage term).

If the operator ratifies BL-driven programming for any candidate, the HV
terminal moves from PL to BL and the private/shared roles swap for that
candidate; this plan assumes **PL-driven** (the PROPOSED scheme of
`spec/program-bias-scheme-proposed-decision.md`, not ratified). Under the swap,
the per-instance ramp channel would be the BL of a group, which breaks
one-ramp-per-instance independence for a shared BL; that case needs its own
plan revision, not a silent reinterpretation of this one.

## 2. Instruments, channels and limits

| Function | Needed capability | Limit / value |
|---|---|---|
| PL ramp source (36 pads) | Voltage source with current compliance and current readback, reaching the program voltage | Maximum voltage and rated compliance: **OPEN-B1** (depends on #210, the HV pad and protection record; the floorplan only reserves HV slots, ~8-16 V per #203) |
| BL sense (4 pads) | Pad current measurement at read bias, resolution below the lowest expected programmed read current | Candidate 3 programmed read current is near fA scale in the proposed read-bias record (conditional on assumed filament parameters); the instrument floor must be **measured** (§5), not assumed. Required resolution: **OPEN-B2** |
| WL drive (4 pads) | DC supply | WL on/off levels per candidate: **OPEN-B3** (proposed bias records, unratified) |
| `VBW_C3` (1 pad) | DC supply tied to the read rail for C3 (`spec/candidate3-read-bias-decision.md`, PROPOSED) | Must track the C3 read rail; value follows that record's status |
| Channel multiplexing | One ramp/sense channel per PL, or a switch matrix | Matrix leakage and offset are in the sense path and are measured as part of the floor (§5). Channel count vs matrix: **OPEN-B4** |
| Environment | Guarded fixture, temperature control with measured (not set-point) temperature | Temperature points: reuse **OPEN-M2** of the matrix record |

Limits that are fixed regardless of the OPEN values:

- One ramp rate and one compliance setting apply to **every** instance of
  every measurement cell, so ramp rate and compliance are controlled, not
  split axes. Both are recorded per instance, each with its unit (ramp rate
  in V/s). Whether V_bd depends on ramp
  rate is **not measured on this chip** and is not assumed either way; the
  plan states this gap rather than closing it. For M1-M4 one rate is a
  recorded decision, not a default: §15 (#937) weighs a second rate and
  keeps one.
- Compliance is set on the source, not left to the on-die access device
  alone, because the post-breakdown filament current must be bounded on every
  candidate (C2-fallback has no access device at all, §9).
- Unselected PL pads are at 0 V during any program ramp (floorplan: no oxide
  stress with the shared WL on); the group BL is at 0 V.
- No instance receives voltage above the OPEN-B1 maximum, and no value of
  OPEN-B1 may exceed what the HV pad record (#210) establishes for the pad.

## 3. Procedure per instance

Within a group, the instance order is randomized and the order is recorded;
geometry levels must be interleaved (not all Gmin then all G2x) so position and
session drift are not confounded with the level. For each instance:

1. **Floor reading** (once per group per session): WL off, BL read at the read
   bias; this is the bench and fixture floor `I_floor`, not a cell property.
2. **Pre-read** at the read condition (§7) under *both* unselected-PL policies
   (a) unselected PL high-impedance and (b) unselected PL driven to the BL
   potential. Both are non-destructive at the read bias. The difference of the
   two readings estimates the unselected-pad leakage in the sense path under
   policy (a). The policy used for all recorded margins and R_prog values is
   stated per record (policy (b) when the channel count allows).
3. **Ramp**: PL swept from 0 V upward at the single bench ramp rate, to the
   OPEN-B1 maximum or until compliance, current read back throughout (the full
   I-V trace is kept as raw data).
4. **Post-read** at the same read condition and policy as the pre-read, then a
   second post-read after a stated settle interval, to detect drift.
5. **Group sneak stages**: for each group, unprogrammed-instance reads are
   repeated after one-third and two-thirds of the group's instances are
   programmed (the sneak-relevant condition of `spec/architecture.md` §3), and
   the fraction programmed at read time is recorded.

Every read adds to a cumulative exposure that is not a certified safe
read-disturb limit (the proposed read-bias record states none exists); the
number of reads and the exposure time per instance are recorded.

## 4. V_bd distribution

- **Per-instance V_bd**: the PL voltage at which the PL current first exceeds
  the breakdown-detection current `I_det` (an OPEN value, **OPEN-B5**, to be
  fixed from the first unprogrammed I-V traces before any instance is ramped,
  and recorded per record). An instance whose ramp reaches the maximum with no
  detection has `V_bd > V_max`: a **right-censored** sample, kept in the table
  as `no_breakdown_at_vmax` and handled as censored in the distribution.
- **Per-measurement-cell result**: the empirical CDF of V_bd over the n
  instances (this is the yield-vs-condition curve of `CLAUDE.md`, with the
  ramp voltage as the condition), plus the exact binomial interval on
  "broke down below V_max" (`k/n_eff`). With n = 4 or 5 only the median, the
  range and a first-order spread are reported; no Weibull slope, no
  percentile below the sample resolution, and no curve fitted across cells.
- All 4 of 4 (or 5 of 5) successes give, with the matrix record's two-sided
  95 % exact interval, a lower bound of 0.40 (n = 4) and 0.48 (n = 5) on the
  yield; that is the strongest yield statement these counts allow.

## 5. Programmed and unprogrammed resistance, leakage term

Both distributions are recorded for every measurement cell and are never
merged.

- **Unprogrammed**: the pre-read current of each instance, minus `I_floor`,
  at the read condition. The group-size leakage term (the other group
  members' pad leakage, scaling with group size minus one) is the difference
  between policy (a) and policy (b) readings of the same instance, and is
  **measured at the three sneak stages of §3.5**, not assumed. Candidate 3 is
  the most exposed (floorplan, shared-BL section).
- **Programmed**: the post-read current of each programmed instance, minus
  `I_floor`, at the same read condition; `R_total = V_read / I`.
- **R_prog** is reported as `R_total` **minus a stated correction interval**
  for the shared-BL route resistance (floorplan estimate: tens of ohms, sheet
  resistance not looked up, **OPEN-B6**) and for the access device on-resistance
  (a model value from `sim/` records, labelled model-derived). There are no
  Kelvin pads, so the route term cannot be measured on this chip. The record
  carries `R_total`, the correction interval, its source, and the resulting
  R_prog interval. If `R_total` is large against the correction the record
  says so; if not, R_prog is reported as the interval, never as a point.
- The correction applies equally within a group, so within-group comparisons
  (the geometry comparison M1 vs M2, etc.) are insensitive to it; comparisons
  across groups (e.g. M1 vs M3, sizing) are not, and use the interval.

## 6. Outcome classes (neither silently programmed nor unprogrammed)

An instance gets exactly one outcome:

| Outcome | Definition |
|---|---|
| `programmed` | Breakdown detected in the ramp and both post-reads, floor-subtracted, at or above the programmed threshold `I_prog_thr` and agree within the drift criterion |
| `not_programmed` | No breakdown detected up to V_max (V_bd censored) and post-read consistent with the pre-read within the drift criterion |
| `partial_conduction` | Anything between: a breakdown event was detected but the post-read current is below `I_prog_thr`; **or** the post-read lies above the instance's own pre-read and below `I_prog_thr`; **or** the two post-reads disagree beyond the drift criterion (a cell that conducts after partial breakdown) |
| `excluded_preread_high` | Pre-read above `I_unprog_hi` before the ramp; not a valid unprogrammed start |
| `excluded_setup_error` | Compliance, channel or fixture fault during the sequence |

`I_prog_thr`, `I_unprog_hi` and the drift criterion are **OPEN-B7**. They must
be set before the first ramp from the measured unprogrammed distribution of the
same chip (the pre-read data of all 36 instances is non-destructive), and
`I_prog_thr` must exceed the largest unprogrammed pre-read (plus the measured
group leakage term) of that measurement cell's *group* by a factor the
operator fixes. A cell with `partial_conduction` counts in `n_eff` and in
neither the numerator of programming yield nor `not_programmed`; the record
reports the bracket `k/n_eff` and `(k + partial)/n_eff`, so partial breakdown
is visible in every yield statement. Its post-read current still enters the
read-margin table as a third, separate population.

## 7. Read margin extraction

`spec/measurement-matrix.md` §3 defines margin as one-bit agreement at an
on-die `I_ref`; here the pad current is observable (the matrix's OPEN-M1 is
closed for this chip by construction). Per measurement cell:

- `I_prog,min` = the smallest floor-subtracted post-read current among
  `programmed` instances; `I_unprog,max` = the largest floor-subtracted
  current among all unprogrammed reads of the cell's *group* (all sneak
  stages, both policies stated), including the group leakage term.
- **Window** `W = I_prog,min / I_unprog,max` for that measurement cell. The
  full per-instance currents (both populations, and the `partial_conduction`
  population separately) are the primary result; `W` is a summary of two
  distributions, never a substitute for them. `W > 1` is the necessary
  condition `I_sneak_max < I_ref < I_prog_min` of `spec/architecture.md` §4,
  stated as an observation, not as verification of a chosen `I_ref`.
- **Read condition**: one bias and temperature per record. A packaged die at
  one temperature bounds only one side of the §4 worst case (slow/cold for the
  selected device, fast/hot for the unselected ones); the record states the
  temperature and does not claim to be the worst case. The read bias values
  and the temperature matrix remain **OPEN-M2** (matrix record) and the
  C3 well tracking follows the status of its proposed record.
- A read-margin claim for a measurement cell also requires the group sneak
  stage at which `I_unprog,max` was taken to be stated, because the number
  depends on how many neighbours are programmed.

## 8. Sample sizes and minimum detectable effect

n is 4 (M1-M4) or 5 (M5-M8), set by the pad budget, not by a power target
(floorplan). There is no spread estimate before data exists, so the minimum
detectable effect is stated as a **criterion on the observed samples**, not as
a standard-deviation multiple that would assume a spread:

A shift between two levels of one split axis is called detected, for V_bd or
for programmed current, only when it passes an exact two-sided rank test at the
5 % level on the two n-instance samples. The attainable cases, by exact
enumeration of the rank-sum distribution:

| Comparison (levels never pooled) | Sample sizes | Detected at two-sided 5 % only if |
|---|---|---|
| Gmin vs G2x within M1/M2, within M3/M4 | 4 vs 4 | complete separation (every instance of one level beyond every instance of the other); next-best case has p = 0.057 |
| Gmin vs G2x within M5/M6, within M7/M8 | 5 vs 5 | exact rank-sum statistic U <= 2, i.e. at most two instance pairs out of order (p = 0.032); U = 3 gives 0.056 |
| Amin vs A2x at fixed geometry (M1 vs M3, M2 vs M4) | 4 vs 4 | complete separation |
| C1-Amin vs C3-Amin at fixed geometry (M1 vs M7, M2 vs M8) | 4 vs 5 | U <= 1 (p = 0.032); U = 2 gives 0.063 |

Stated minimum detectable effect, per comparison: the shift that moves one
level's samples entirely beyond (4 vs 4) or, for 5 vs 5 and 4 vs 5, almost
entirely beyond the range of the other level's samples. Any smaller shift is
**not detectable on this chip**. A shift beyond the other level's observed
range is reported as a range separation with its p-value; the effect size in
volts or amperes is the observed gap, with no interval claimed beyond the
sample. The test needs no distribution assumption, which matters because the
shape is unknown at these counts. C2 and C3 comparisons are never made on
pooled instances, and no comparison across oxide flavors is described as an
isolated effect of oxide thickness, because the access class changes with the
oxide (floorplan, "Which axes vary where").

Yield: with all n of n instances programmed the two-sided 95 % exact lower
bound is 0.40 (n = 4) and 0.48 (n = 5); anything weaker than a clean sweep
widens the interval correspondingly (the interval is computed per record, not
looked up). The count does not support per-cell tail or Weibull-slope claims;
tighter statistics need an array or more pads (out of scope).
See `spec/tddb-weibull-plan-proposed.md` §7 (PROPOSED) for the decision on a
constant-voltage hold and the instance count a slope would need.

## 9. Variant deltas

- **C2-fallback** (no `nfet_10v0_asym`; floorplan): M5/M6 become bare
  `cap_nmos_06v0` instances with no access device and no WL. The series
  device no longer limits current, so compliance is wholly bench-supplied (or
  a pad-side series resistor, whose value then enters `R_total` and is
  recorded); the R_prog correction loses the access-device term; the data are
  a different experiment from the full Candidate 2 and the record's Candidate
  field must say so (`2F`).
- **BL-driven programming**: see §1; a plan revision, not a silent swap.

## 10. Safety and physical-programming limits

- **Every physical programming run requires its own operator go-ahead**, per
  the standing ruling in #127 (programming of carried candidates is
  conditional on a measured V_bd; Candidates 2 and 3 are both carried until
  then). Approval of this plan is not that go-ahead.
- Unprogrammed characterization (floor and pre-reads, §3.1-§3.2) involves no
  breakdown stimulus and may precede any program ramp; it is also the input
  that sets the OPEN-B5 and OPEN-B7 thresholds, so it is done first and
  recorded.
- No ramp above the OPEN-B1 maximum, no compliance above the OPEN-B1 rating;
  both are bounded by the HV pad record (#210) and the proposed program-bias
  record, whose findings (marginal access-device ratings on a selected cell)
  are the reason the ramp is stopped at compliance and the full trace kept.
- Programming is irreversible and each instance has exactly one ramp: a failed
  or aborted ramp on an instance is recorded and the instance is not retried
  (a retry is a different, separately recorded experiment).
- The bench never places two instances on the same group at program voltage
  at once; unselected PL stay at 0 V.

## 11. Records and layout

Direct-pad records use `measurements/TEMPLATE-run3.md` and live under
`measurements/run3/records/`, one file per measurement cell (M1-M8) per
quantity (yield/V_bd, resistance and read margin), keyed by PL pad name.
`scripts/check_measurements.py` reads only `measurements/records/` and is
SPI-specific (row/col 0..31, regions I-III); it is left unchanged. Extending it
to the Run 3 directory is out of scope for this record. Records are
append-only (matrix record §6); a re-measurement is a new record whose
`Supersedes` names the earlier one.

## 12. Nine-bit demo: the VPP pad source (revision 2026-12-05, #770)

**Scope of this section.** The nine-bit SPI demo programs through its on-die
program leg (`spec/run3-demo-variant.md`, `spec/leg-design-record.md`):
`FIRE` raises `PROG_EN`, and the bench holds `VPP` as a level on the
dedicated pad. This section states what that places on the bench source and
records the Run 3 selection on the selected cell's access-device overstress.
It relaxes nothing above and sets no set point. Every voltage and current
comes from one simulation record of the committed cell and leg,
[`sim/run3-pad-source-cell/records/20261205-053841-8b5a268.md`](../sim/run3-pad-source-cell/records/20261205-053841-8b5a268.md),
and is conditional on that record's **assumed** breakdown model: none is a
measurement.

| # | Requirement on the VPP source | Basis | Status |
|---|---|---|---|
| V1 | `VPP` is a level, present and settled at the pad before the `ARM`/`FIRE` that programs. The bench does not shape the programming pulse: `PROG_EN` and the on-die leg do. | `spec/leg-design-record.md` §1 item 1; record, Finding 3: a 2 to 3 ns edge at the ballast input costs the 99.9 % cell the one-cycle deadline, and the committed leg's own turn-on already takes that long (68 to 86 % of the pad 2 ns after `PROG_EN`) | derived (model) |
| V2 | Current capability at the set voltage, without droop: at least 2.1 mA. | record, committed-path hold: 0.81 mA in the hold with a 1 ohm filament and a 2.06 mA inrush peak over 9.50 to 10.00 V, PVT and VDD; the peak rounded up | derived (model) |
| V3 | Source compliance, if set, stays above the inrush peak; below it the edge is clipped. The on-die ballast, not the source, bounds the post-breakdown current. | record: the passive ceiling is the pad voltage over the ballast, 1.8 mA at 9.85 V over 5476 ohm (`spec/leg-design-record.md` §2) | derived (model) |
| V4 | If a procedure steps `VPP` at the pad inside the pulse window instead of using `PROG_EN` (not the SPI path), the voltage at the ballast input reaches its final value within 1 ns of the step. | record, Finding 3 ladder at 9.65 V: 30 of 30 cases latched in one cycle up to 1 ns, 26 of 30 at 2 ns, 0 of 30 at 3 ns | derived (model) |

**Condition recorded, not a source requirement.** Anywhere on PR #640's
proposed 9.50 to 9.85 V envelope the selected cell's 6 V access device is
overstressed in the post-breakdown hold: 8.69 to 8.95 V drain-to-source over
PVT when the pad drives the plate (9.06 V at the 10.0 V clamp; 8.09 V even
at the 10 kohm median filament), or `VDD` + pad on its gate under the
committed BL-driven `ride` drive. The record relaxes no limit.

**Run 3 selection (recorded on #775, 2026-12-06).** For Run 3 this
overstress is **accepted as a recorded condition** at the roughly 9.6 to
9.85 V `VPP` envelope: option (a) of #775. Per the selection's own record it
was "auto-selected under `--yolo` (confidence 70%), not an operator ruling"
(attended `/fleet:decide` round `20261206-r27`). The options not taken:
(b) protect the access path. Finding 3 imposed a 3 ns or 5 ns source
rise on the existing circuit at 9.65 V. At each of those rise times, 0 of
30 drawn PL-driven cases latched by 50 ns. The endpoint of a redesigned
protected path remains open and requires evaluating that circuit. Option
(c), a 6 V cap, was evaluated at the historical limit of 255 cycles
(12.75 µs at 20 MHz). A2 extends the digital limit to 65,535 cycles
(3.27675 ms at the 20 MHz RTL bench clock). For a fresh cell (`D₀ = 0`)
at a constant 6 V across the 8 nm oxide and the model's quantile floor
(`ubd = 10⁻⁶`), the calculated time to initiation is 3.96 ms using the
Region I reference of 8 V at 1 µs. Substituting the pad deck's reference
of 9 V at 1 µs gives 22.05 s under the same assumptions. With prior damage
`D₀`, the model gives `(1 − D₀)` times the fresh-cell time at the same
field and quantile. Slower clocks and extended post-breakdown exposure
were outside the #775 assessment.
[Model and clock calculation](time-to-breakdown-decision.md#74-resolution-latency-and-range-from-simulation)

Each physical run requires the §10 go-ahead. To change the voltage
selection, reopen #775, re-add
`loom:operator` and restore the decision block from its edit history.

**Scope of A2 ratification.** The #775 selection is historical. A2 covers
digital capture. Physical exposure of the access devices and shared read
and program legs at the proposed pad bias requires separate qualification
at every proposed width, including one cycle. The BL-driven
`ride` pad deck (`sim/run3-pad-source-cell/benches.py`, `pad_body`) forces
row 1 and column 1 selected before the `PROG_EN` step. With the word line at
`VDDH = VPP + VDD` and the bulks grounded, all three access devices on
that row see about 13.23 V gate-to-bulk at 9.60 V pad and 3.63 V logic
(13.48 V at the 9.85 V pin bound). The model omits oxide wear and junction
avalanche.

In the SPI top (`rtl/antifuse_digital_top.v`), `prog_en | read_en` enables
both decoders. An accepted `READ_STROBE` drives `read_en` for the read
transaction. Idle, address writes, ARM and pump wait leave both sets of
selects low. At program launch, `prog_en` enables both decoders. For a
physical exposure record, measure or bound the word-line and
bulk voltages from assertion through level-shifter settling and release,
including reads made while the high rail is present. A forced row select
also includes its pre-pulse dwell. Record the time above rating for every
site sharing the selected row. Track selected-column bit-line bias as well.
With (1,1) selected, the forced-formed pad deck reaches 6.192 V on `BL_1`
at the deadline at 9.60 V pad. The access devices at (0,1) and (2,1) share
that bit line and have grounded bulks, so this bias exceeds their 6 V
BL-to-bulk rating even with their word lines low.
[Pad-path hold results](../sim/run3-pad-source-cell/records/20261205-053841-8b5a268.md#result)

The separate extracted `ext_vpp9p6_ride_b1m_vbd9` and
`ext_vpp9p6_vdd_b1m_vbd9` cases include both legs at a 9.60 V pad bias.
Across five sentinel corners, peak terminal-pair magnitudes exceed the
6.0 V limit on the program switch, all four level shifters and the read
switch. The read-leg clamp exceeds the campaign's 3.3 V drain-to-bulk
comparison limit. Its reverse drain-junction rating remains open. The
program switch and all four level shifters show reverse drain-to-bulk
excursions. Forward bias occurs on both switches and all four shifters.
[OI-11](supply-domains-decision.md#oi-11) gives the per-device peaks and
the junction qualification still needed.
In OI-11's full-area oxide scenarios, which use the archived pre-migration
(pre-1 nm) extraction, the program switch has the shortest modeled lifetime
in both columns. The read-switch lifetime is 4.2 times the program
switch's at common thickness and 1.23 times it in the per-corner sweep;
both ratios and the device ranking are pre-migration figures that have not
been recomputed on the current extraction. The smaller margin is within the stated model
uncertainty, so qualification carries both devices. OI-11 also models
the selected-row access device at full area and full gate-to-bulk voltage,
using maxima that match the pinned replay. The field along its channel
and the physical lifetime ranking remain open. OI-11 gives a
common-thickness reference ceiling and a shorter per-corner figure
(about 7x shorter for the program switch). That column is isothermal and
corner-only, not a worst-corner claim and not a bound: the model has no
temperature term, and the statistical oxide-thickness Monte Carlo has not
been run. The campaign limit remains open. For each 6 V leg device, qualify
pulses, retries and pump waits using field-dependent oxide damage over the
full bias history or a justified conservative damage bound covering that
history. Record time above rating for the device-rating check. The
sense-amplifier input waveform and silicon lifetime still need qualification.
[Extracted 9.60 V results](../sim/demo-pump-integration/records/pre-1nm-91e923af.md#leg-and-cell-terminal-pair-peaks-worst-sentinel-corner-per-bench)

For each site, including controls, record both bias histories and their
durations, including pulses before its first addressed pulse. Mark any
unbounded interval as unknown when attributing later failures. An early
cutoff bounds the digital `PROG_EN` interval. Use the waveforms or bounds
to establish physical exposure through release. The §10 go-ahead remains
a separate requirement for each physical run.

**What the selection does not change.** The 6 V rating of the access
`nfet_06v0` stays: what is accepted is that the selected cell's access
device exceeds it after breakdown. Every physical programming run still
requires its own operator go-ahead (§10); the selection is not that
go-ahead.

**Extended programming holds.** The operator excluded programming holds
longer than the historical 255-cycle digital limit from the physical
bench plan pending qualification (#806). A2 supports a programmed
`PROG_EN` duration of 1 to 65,535 cycles through `PULSE_WIDTH` and
`PULSE_WIDTH_H` (PR #796). The physical hold restriction still applies.
The voltage–duration assessment for a proposed run
must state the `VPP` pad voltage and hold duration and include terminal-pair
bias histories or bounds for the shared program and read legs as well as
the access devices sharing the selected row or column. Include forced-select
dwell, pulse, post-breakdown hold and release until the biases return within
rating. Record peak voltages, time above each applicable limit and any
unbounded interval. A programmed bit can survive a pulse while a shared
device exceeds its limit. Before seeking the §10 go-ahead, provide both the
programmed-bit survival evidence and a disposition of the device stress at
that exposure. [Longer-hold qualification](https://github.com/2AMLogic/gf180-antifuse/issues/806)

**Bound at the `VPP` pin.** 9.85 V is the upper bound at the `VPP` pin.
The roughly 9.6 V lower end comes from the one-cycle endpoint in the pad
deck with both selectors already asserted (below).
`VPP` comes from the bench on a dedicated pad (`spec/run3-demo-variant.md`),
its own pad in every variant (#775), so the bench can choose a lower set
point (OPEN-B9). #783 (breakdown detect), #781 (bit-line test path) and
PR #640 (program supply) take this section and the 9.85 V pin bound as
their reference.

**Endpoint against the pad voltage (record evidence, not a set point).**
With row 1 and column 1 already selected before `PROG_EN` rises, all 45
fixed-quantile cases (site (1,1), quantile 0.999, PVT and VDD) in the pad
deck latched by 50 ns at 9.60 V and 9.65 V. At 9.50 V none of the 45
met the deadline. In the same preselected deck, 96.8 % [95.8, 97.6] of
the Monte Carlo population latched by 50 ns at 9.50 V and 100 %
[99.7, 100.0] at 9.60 V and 9.65 V. Timing from integrated SPI launch
with both decoders enabled by `prog_en` remains open. The set point is
**OPEN-B9**.

## 13. Direct measurement through the bit-line test path (revision 2026-12-05, #781)

**Scope of this section.** The nine-bit demo with the bit-line test path of
[`spec/run3-test-path-decision.md`](run3-test-path-decision.md): a switch from
the Region I bus `BLG_I` to a low-leakage force pad, a sense-pad switch on the
same line, a selectable normally-protected force pad, and four calibration
rungs switched onto the line like a cell. The bench reaches the bit line
around the read leg's clamp and mirror and reads a cell's resistance
directly. The comparator read of §12 and `spec/run3-demo-variant.md` stays
the cross-check and the fast read; nothing here changes it. Every number
quoted is a reading of
[`sim/run3-test-path/records/20261206-001519-d7fa70c.md`](../sim/run3-test-path/records/20261206-001519-d7fa70c.md)
and is conditional on its models.

**Rules that stay.** One record covers one measurement cell (`Gmin` or
`G2x` of the demo's checkerboard); programmed and unprogrammed distributions
are never merged; raw per-instance values are listed and exclusions never
dropped; records are append-only (`measurements/TEMPLATE-run3-demo-direct.md`,
`spec/measurement-matrix.md` §1, §5, §6). The calibration rungs are shared
by both cells: their readings are taken in the same session and written into
each cell's record.

**What is forced.**

| Forced | Where | Value | Status |
|---|---|---|---|
| Read or calibration voltage `V_f` | `BLT` (bare force pad) or `BLP` (protected pad, `PT_EN` selected) by the source-meter, with current compliance set | one bias and temperature per record (OPEN-M2); `V_f` stays below `DVDD` on `BLP`, whose clamp to `DVDD` conducts above it; `BLP` needs both `PT_EN` and `TS_EN` asserted (`BTP` through `MPSW` to `BTF`, then through `MTSW` to `BLG_I`) | OPEN-T4 |
| Guard potential | `BGRD`, the neighbour of `BLT` | the force potential `V_f`, so surface leakage is collected before it reaches `BLT`; `BLP` is held at `V_f` too while `BLT` is in use | derived |
| Enables | `TS_EN`, `SN_EN`, `PT_EN`, `CS_EN`, `C1_EN` .. `C3_EN` | static; all low through any program pulse (`FIRE`). The on-die gate holds every switch off during a pulse whatever the bench holds (finding 2 of the test-path record) | bench rule |
| Cell selection | `ADDR_ROW`, `ADDR_COL` over SPI | the column pass gate and the row's word line and plate return, as for a comparator read | unchanged |

**What is read.**

| Read | Where | Used for |
|---|---|---|
| Current `I_f` | the source-meter at the force pad | every reading; positive into the die |
| Node voltage `V_node` | `BLS` through the sense switch (`SN_EN`), by a high-impedance voltmeter | programmed-cell readings: `R_total = V_node / I_f` is taken from the bit line, without the force switch's drop. The sense pad carries the pad cell's leakage (127 to 172 pA at 125 C, at most 3.6 fA at 27 C in the model) and the meter's own current, so it is left off an intact-cell reading |
| Comparator trip | `I_ref` swept, `RDATA[0]` read | the cross-check: the trip current next to the direct current of the same instance |

**Floor measurement.** The floor is measured, never assumed, at the
temperature, bias and sneak stage of every reading:

1. `F0`: `TS_EN` alone, no column and no row selected, no rung: the pad, the
   test path's own off-state leakage and the three column pass gates.
2. `F1(column)`: the column selected, no row: adds the off-state leakage of
   the column's three cells and their access devices. Taken before any cell
   on that column is programmed and again after each programming on it
   (the sneak stage, recorded as the fraction programmed).

The test path's own floor is set by temperature: at 1.0 V it is at most
0.054 pA at -40 C, 11 pA at 27 C and 3.1 nA at 125 C over process and `VDD`
(extracted deck, sense and protected pads held at 0 V). An intact cell reads
at most 0.87 pA, so at 125 C its reading is floor-limited by the path itself
and the record says so rather than resolving it.

**How the calibration rungs are used.**

| Rung | Switches on | Reading | Gives |
|---|---|---|---|
| Short | `TS_EN`, `CS_EN` | `R_short = V_f / I_f` | the force switch `MTSW` and the short switch `MSSW` in series to `VSS`, plus the route to `BLG_I`. With `SN_EN` also asserted the two separate: `(V_f - V_node) / I_f` is `R(MTSW)` plus the route, and `V_node / I_f` is `R(MSSW)` |
| k = 1, 2, 3 | `TS_EN`, `Ck_EN` | `R_k = V_f / I_f` | an on-die reference: `R_k - R_short` is the rung's body plus its own switch. At the typical corner (27 C, `VDD` 3.30 V, 1.0 V) the three read 4.43, 10.57 and 102.4 kohm above the short, for bodies drawn 2 x 4, 2 x 10 and 2 x 100 um (L/W over 2000 ohm/sq: 4, 10 and 100 kohm nominal; the model's sheet resistance runs 1600 to 2400 ohm/sq over the corners) |

A cell's reading removes the floor on the current first, `I_net = I_f - F1`,
then divides. With the sense pad enabled, `R_net = V_node / I_net`: the node
is the bit line, so the force switch and the force-pad route are already
outside it and nothing is subtracted for them. Without a sense reading
(2-wire), `R_net = V_f / I_net - R_force`, where `R_force = (V_f - V_node) / I_f`
is measured on the short with `SN_EN` on: the force switch and its route
alone, never `R_short`, which also holds `MSSW`. What remains is the
column pass gate, the access device, the filament and the row return. Of
those, the pass gates and the access device are a **model-derived correction
interval** with its source stated (OPEN-T5), as §5 has it for the direct-pad
chip; the rungs cannot remove them, because the access device is a different
size from the rung switches. If `R_total` is large against the correction the
record says so; if not, the resistance is reported as an interval, never a
point.

**Procedure per instance** (within a cell: randomized order, interleaved
geometries as §3 has it): pre-read intact (`V_f`, `I_f`, `F0`, `F1`, the
comparator trip), program per the SPI recipe of `spec/run3-demo-variant.md`,
post-read at the same bias, then a second post-read after a stated settle
interval. Every read adds to a cumulative exposure that is recorded.

**Limits.** No enable is high through a `FIRE`. `BLT` is a bare pad: it is
kept shorted to `BGRD` when not bonded, and `BLP` is the route when a
protected pad can be used. The test switch carries the bit-line path's 6 V
tier and nothing wider (finding 2 of the test-path record): the bench holds
the §10 limits.

## 14. Time-to-breakdown record of one pulse (revision 2026-12-07, #780)

**Scope of this section.** The nine-bit demo's sequencer can timestamp a
detector assertion inside one program pulse. Register-map amendment A2
([`spec/architecture.md`](architecture.md) §5;
[`spec/time-to-breakdown-decision.md`](time-to-breakdown-decision.md) §7)
latches, when the capture is on, the number of `clk` cycles from the
`PROG_EN` rise to the cycle in which the abstract `bd_detect` input was
captured, and holds it to be read over SPI. This section says what a record
of that measurement contains and how censored samples are kept. It sets no
voltage, no threshold and no expectation of breakdown time; none exists from
measurement. `bd_detect` has no source on the die until the detect front end
(#783) lands. Drive it low for the digital no-detect test. A floating input
has no defined value. Physical data are unavailable until there is a
qualified detector.

**Rules that stay.** One record covers one measurement cell (`Gmin` or `G2x`
of the demo's checkerboard) at one stress voltage; raw per-instance values
are listed and exclusions never dropped; records are append-only
(`spec/measurement-matrix.md` §1, §5, §6). It is a time-to-breakdown record
in the sense of `spec/tddb-weibull-plan-proposed.md` §2: a retry campaign on
the same instances, never a programming-yield record, and the ratified
one-pulse yield records are unaffected.

**What is recorded per record.**

| Field | Content | Status |
|---|---|---|
| `VPP` | pad set point as measured at the pad, with the `VPP` source settings of §12 (V1 to V4) | bench reading |
| `temp` | measured temperature, one per record | OPEN-M2 |
| `f_clk` | the sequencer clock, measured or taken from its source; one detector bin spans `1 / f_clk` | bench reading |
| `ttb_end_on_detect` | 0 (hold: the pulse runs its full width) or 1 (end on detect), fixed for the whole record | bench setting |
| `width_code` | `{PULSE_WIDTH_H, PULSE_WIDTH}` of every pulse. Set the bytes before ARM, writing the nonzero byte first when the other byte will be zero, so neither intermediate nor final width is zero | bench setting |
| `detect_source` | detector, threshold and #783 qualification record for this corner and clock, including intact turn-on and access-path controls, detectable filament range, blind interval, missed-event limit, rupture-to-rise bounds `[d_min, d_max]`, persistence and sampling uncertainty | pending #783 |
| `stress_onset` | cell-stress reference and measured or bounded offset from the `PROG_EN` rise | required for physical timing from stress onset |

**What is recorded per instance.** One row per pulse on one instance, keyed
by site (row, column) and pulse number. Assign `read_every_k` independently
of pulse width as in Weibull plan §2. Read after every *k*th pulse. For
*k* = 2, pulse 1 has no post-read and pulse 2 gets the first one.

| Field | Read from | Meaning |
|---|---|---|
| `ttb_status` | `TTB_STATUS` (`0x07`), after the pulse | `TTB_DET`, `TTB_CENS` and `TTB_FIRST` exactly as read |
| `ttb_time` | `TTB_TIME_L`, `TTB_TIME_H` (`0x09`, `0x0A`) | complete `clk` cycles from the `PROG_EN` rise to the capture cycle; for a right-censored row, the pulse length in cycles |
| `pre_pulse_valid` | time-aligned detector observation and independent cell-state evidence | Cite the detector observation from before FIRE through launch (settled low, high or unknown). Separately cite the last qualified intact-state observation, its time and its coverage through launch. Enter `unverified_intact` when that evidence is missing, including after an ordinary zero post-read. |
| `censor` | status and pre-pulse observation | detector class from the table below |
| `detector_bin` | raw count `C = ttb_time` and period `T = 1/f_clk` | sampled bin or last eligible sampling edge, relative to the `PROG_EN` rise |
| `t_bd` | calibrated interval or lower bound | report the origin, intact-at-launch basis and delay/sampling bounds used. Leave unavailable when the detector, sampling assumptions or intact-at-launch state are unqualified (or bound across pulses under the retry rule below) |
| `delivered_cycles` | derived from known `width_code` and `ttb_end_on_detect` for a completed pulse, or observed on `PROG_EN` | identify the source: hold and `CENS` deliver `W`; completed end-on-detect `DET` delivers `min(W, C + 3)` (including `ambiguous_first`, which encodes `C = 0` and delivers `min(W, 3)`). Mark indeterminate only if the pulse did not complete normally (reset/abort) or if width/mode is unknown with no direct trace |
| `read_every_k` | assigned retry schedule for the instance | number of pulses between scheduled post-reads |
| `rdata_bit` | fresh `RDATA[0]` after the assigned read strobe and `READ_VALID` | Record `0` as “read below threshold”, `1` as “read above threshold”, and `unsampled` between reads. Retain the raw bit alongside detector history. |
| `r_post` | independent resistance measurement if available | use `n/a_onebit` for the array's one-bit readback (Weibull plan §2) |
| `reads_n` | actual cumulative reads per instance | increment only for a read performed. An unsampled pulse adds zero reads |
| `row_bias_history` | row, time interval, bias and waveform or bound (§12) | Link each site, including controls, to all exposures of its shared word line through this pulse. Retain individual intervals and cumulative time above rating at each bias. Record unknown intervals explicitly. |
| `column_bias_history` | column, time interval, bit-line-to-bulk bias and waveform or bound (§12) | Link each site, including controls with the word line low, to all selected-column exposures including earlier pulses. Retain individual intervals and cumulative time above rating at each bias. Record unknown intervals explicitly for failure attribution. |

**Detector outcomes.** Retain every attempted pulse and the raw SPI bytes.
Classify a completed, capture-enabled pulse after the two drain clocks.
Record resets, incomplete captures and detector faults separately.
SPI exposes only the in-pulse result. A FIRST observed solely over SPI
always takes the `ambiguous_first` row. A `first_cycle` classification
requires a qualified observation of the settled low through launch, for
example a trace of the #783 detector output aligned to `PROG_EN`.

| `censor` | Raw observation | Handling |
|---|---|---|
| `exact` | DET, FIRST clear | The raw detector bin spans `C·T` to `(C+1)·T` under ideal sampling. The historical class name denotes a detected pulse. Fit a qualified single-pulse physical interval only with intact-at-launch evidence; otherwise apply the multi-pulse carryover rule below |
| `first_cycle` | DET and FIRST, valid pre-pulse baseline | First eligible sample high. An in-pulse detector rise lies in the first period under ideal sampling. Keep the bin including its upper limit `T`; single-pulse physical attribution still requires intact-at-launch evidence |
| `ambiguous_first` | DET and FIRST, high or unverified pre-pulse baseline | An existing high can persist to the first sample. Retain the row and any observed settling event. FIRST alone supplies no physical event interval (digital `delivered_cycles` remains `min(W, 3)` for completed end-on-detect or `W` for hold when `W` and mode are known) |
| `right` | CENS | No high was sampled through the last eligible edge at `W·T` (`W = width_code`). A rupture near pulse end (within `d_max` plus final-edge setup/sampling uncertainty) can miss capture and return CENS |

For comparison with JESD35-2 endpoint criteria or JESD92 constant-voltage
stress data, report the qualified electrical endpoint, the stress-time
origin and the qualified observation window. In that comparison, use
`exact` and `first_cycle` as interval observations when the endpoint
qualifies, leave `ambiguous_first` unresolved unless independent evidence
bounds the event, and use `right` as a right-censored observation only
through the qualified limit derived below. Retain the original A2 class.

**Qualifying an oxide event (OPEN-T10 of the Weibull plan).** By default
DET and CENS describe the whole program path. An intact cell can cross the
threshold as the line charges at turn-on. A damaged access device can
produce a crossing or mask one, and a weak filament can remain below
threshold. A settled pre-pulse level and a later comparator bit alone
cannot distinguish these cases. To assign an oxide time, cite #783 controls
at the recorded conditions that separate intact-cell turn-on and access-path
responses from the intended oxide event. To infer survival, those controls
must also establish which events the detector would reliably observe.
Record the qualified event range, observation window after any turn-on
blanking, and the detection or missed-event limit. If event identity or
coverage is unresolved, retain the raw whole-path observation, record the
reason, leave oxide `t_bd` unavailable and exclude it from oxide fits.

**Physical inference.** Within that qualified event range and observation
window, for an initially low detector whose response meets the first
synchronizer flop's setup and hold times (`t_su`, `t_h`) on an eligible edge,
ideal sampling places the rise at `C·T + q`, where `0 ≤ q ≤ T`. The positive
delay `d` is from rupture to detector rise. Thus rupture relative to `PROG_EN`
lies in `[C·T − d_max, (C+1)·T − d_min]` **only when the cell is also known to
be intact at the launch of that pulse** (see multi-pulse retry rule below).
For `CENS` under the same assumptions, the last eligible edge is the rising
`clk` edge at `W·T` where `PROG_EN` falls; holding `bd_detect` high after
`PROG_EN` falls creates no additional eligible edge, and a rise within `t_su`
of `W·T` (or subject to silicon metastability / late-sampling uncertainty
`u_samp`) can still miss capture and return `CENS`. A physical lower bound on
rupture time from `CENS` therefore subtracts both `d_max` and the characterized
final-edge setup/sampling-uncertainty margin (`W·T − d_max − u_samp`) rather
than `W·T − d_max` alone; later ruptures can escape detection. Apply the censor
limit only over the qualified window and at the stated detection limit.
A blind interval cannot support a survival claim from stress onset. If the
cutoff precedes the start of observation, no physical bound is available.
When the silicon sampling path can add delay, include a characterized
sampling uncertainty in these limits or leave physical timing unavailable.
The two synchronizer flops alone supply no deterministic metastability bound.
For time under cell stress, also subtract the offset from `PROG_EN` to the
defined stress onset, propagating its uncertainty. The leg turn-on in
`sim/run3-pad-source-cell` is model evidence only. Keep unqualified rows in
the record with the reason for exclusion from physical fits.

**Retry attribution at every read cadence.** A rupture near the end of
pulse *m* − 1 can miss its final detector sample. A weak filament below
the read threshold or an open series access device can then give
`RDATA=0`, even with a fresh `READ_VALID` after every pulse. The detector
can settle low between pulses and rise again on pulse *m*. Keep the DET
bin on *m* and the earlier CENS, read bits and unsampled entries on their
original pulses.

Assign rupture to pulse *m* only with an intact-state check qualified for
the claimed oxide events and access-path faults through launch. To use a
prior post-read, cite its transient response at the edge that samples the
sense result, including the sense synchronizer and configured
`READ_SETTLE`. Establish settling margin and a missed-event limit over
the claimed filament range, read biases and PVT, with controls for an open
access path. The 45-corner read deck demonstrates DC discrimination for
the intact model and imposed 10 kΩ and 100 kΩ filaments. Its DC result
supplies neither sampling-edge settling nor a missed-event limit.
[Post-layout read record](../sim/demo-legs-post-layout/records/20261201-050946-de604aa.md)

If intactness at launch is unverified, bound the event from the last
qualified intact observation through the first qualified evidence of
rupture, including the possible missed tail of every intervening pulse.
Record the pulse span and its time reference. If either endpoint lacks a
qualified bound, record oxide rupture time as unknown. Keep both outcomes
out of single-pulse oxide fits, including when `read_every_k = 1`.

**Width and stress.** Hold and end-on-detect are separate records at a
fixed width and clock. For a completed pulse with known `W` and mode, hold and
`CENS` deliver `W` cycles, and end-on-detect `DET` delivers `min(W, C + 3)`
cycles. At width 40, a last-cycle hit reads 39 and delivers 40. Because the
capture ignores pre-launch samples (`ttb_cnt >= 2`), a completed end-on-detect
pulse with `ambiguous_first` still encodes `C = 0` and delivers `min(W, 3)`
cycles (3 cycles at `W = 40`; hold delivers `W`). Record `min(W, 3)` (or `W`
for hold) whenever width and mode are known and the pulse completed normally,
while keeping the ambiguity on physical rupture time (`t_bd` unavailable); mark
`delivered_cycles` indeterminate only if the pulse did not complete normally
(reset/abort) or if width/mode is unknown with no direct `PROG_EN` trace. For
post-breakdown exposure use the actual stress end relative to the bounded
rupture time, including the leg waveform where available. In the committed
BL-driven `ride` path, use `row_bias_history` and `column_bias_history`
to establish cumulative bias exposure (§12).

**Limits.**

- In RTL simulation the raw resolution and FIRST bin are one period
  (50 ns at 20 MHz). The post-A2 **N=32** route gives a provisional 52 ns bin under
  an ideal clock; the nine-bit demo's own A2 route is untimed, so its bin
  stays in cycles pending its own STA. For a 1.8 V-class domain, 53 ns is a planning assumption, not a derived minimum
  (time-to-breakdown decision §7.4). Establishing the bin width in silicon requires a
  qualified A2 clock and detector path.
  Resolving the modeled fast endpoints in decision §4 requires a finer
  bin or an independent bench measurement with qualified timing. At the
  20 MHz RTL bench clock a full-width pulse lasts 3.27675 ms. For a fresh
  cell held at 6 V across the 8 nm oxide and `ubd = 10⁻⁶`, the Region I
  E-model reference of 8 V at 1 µs gives 3.96 ms to initiation. Covering
  that model example in 65,535 cycles gives a clock of at most 16.55 MHz
  and bins of at least 60.4 ns. The 9 V reference at 1 µs gives a
  different crossover (2.97 kHz, decision §7.4). A partly damaged cell can
  initiate sooner (§12). Record the actual clock, width and exposure assessment.
- In a repeat-pulse campaign retain each raw CENS. Apply a physical censor
  bound only when justified for that pulse. OPEN-T1 of the Weibull plan
  governs the analysis window.
- The record is written from
  [`measurements/TEMPLATE-time-to-breakdown.md`](../measurements/TEMPLATE-time-to-breakdown.md)
  into `measurements/records/`, where `scripts/check_measurements.py` reads it
  (OPEN-D5 of the decision record).

## 15. Ramp rate for the thin NMOS cells (M1-M4): decision (revision 2026-12-24, #937)

**Scope of this section.** #937 asks whether the four thin NMOS measurement
cells (M1-M4, Candidate 1) should be ramped at two or more ramp rates at
least two decades apart, each on the same capacitor geometry, so that a ramp
V_bd can be placed in time. This section records the decision and its
reason. It sets no rate value (OPEN-B8), moves no limit and needs no die
change. M5-M8 are not part of it.

**Decision: one ramp rate for every instance of M1-M4; the rate stays a
controlled condition, not a split axis.** The request's first item is
adopted: the ramp rate is recorded with its unit for every instance (§2,
`measurements/TEMPLATE-run3.md`). Its second item, two or more rates on the
same geometry, is not adopted. The reasons, against the four constraints of
#937:

1. **No allocation gives a rate contrast that §8 can call detected.** A
   measurement cell holds four instances and each is ramped once (§1, §10).
   Splitting a cell across two rates leaves two per rate, so the rate
   contrast inside the cell is 2 vs 2. By exact enumeration of the rank-sum
   distribution that test reaches two-sided p = 1/3 at best (complete
   separation, 2 of 6 arrangements), never the 5 % of §8. However the
   samples fall, no rate shift can be called detected on this chip.
2. **Pairing rates across cells confounds rate with another axis.** M1/M3
   and M2/M4 differ in access sizing; M1/M2 and M3/M4 differ in geometry.
   Giving one rate to one cell of such a pair and the other rate to the
   other makes every geometry or sizing comparison of that pair a rate
   comparison too: a shift between the two cells could be any of the axes,
   and §1 keeps rows unpooled to keep each comparison on one. Every
   cross-cell pairing does this, so the split of item 1 is the only
   unconfounded two-rate design, and it cannot be detected.
3. **The split costs the existing comparisons.** At two instances per rate,
   Gmin vs G2x (M1/M2, M3/M4) and Amin vs A2x (M1/M3, M2/M4) each drop from
   4 vs 4 to 2 vs 2. None of the Candidate 1 geometry or sizing comparisons
   could pass at 5 % either: adopting two rates trades four comparisons that
   can reach it (complete separation, p = 0.029) for a set in which none
   can. The geometry and sizing axes are the ones the chip was laid out to
   vary (§1); rate is not.
4. **Same case as the constant-voltage hold the Weibull plan declined**
   (`spec/tddb-weibull-plan-proposed.md` §7). Same: a second stimulus
   condition on instances that can each be stressed once lowers n per
   condition below what the ramp comparisons need, and the cost is the same
   one, the geometry and sizing comparisons at 5 % two-sided. Same in what a
   slope needs: that section counts about 180 instances per candidate for a
   slope with intervals and finds that 4 or 5 instances at three voltages
   yield none; two instances at each of two rates yield none either.
   Different: a hold replaces an instance's ramp, so the instance yields no
   ramp V_bd, while a second rate is the same ramp at another condition and
   every instance still yields one. The loss then falls on n per condition
   rather than on instances. The difference does not change the outcome.

**What the decision gives up.** By the model note
(`docs/breakdown-oxide-model.md` §1; §7, P2) two decades of ramp rate move
the thin-oxide V_bd by 0.40, 0.53 or 0.80 V at `gamma` 4, 3 or 2 (`gamma` is
`assumed`, 2 to 4), against a 0.1 % to 99.9 % width of 0.32 V for the
intrinsic shape and 0.68 V for the extrinsic bound (spread table of the model
note's §4, both shapes `assumed`). Over the assumed range the modeled shift
exceeds the intrinsic width at every `gamma` and the extrinsic width only at
`gamma` 2. Had two rates been adopted, a range separation inside a cell would
be the model's expectation; it would still be reported at p = 1/3, as an
observed gap and not as detected, and the two medians of two could not be
turned into `gamma` or into a voltage-against-pulse-width figure: §4 of this
plan reports no slope from such counts, and the note's own test of P2 needs
at least three decades of pulse width. One rate at four instances keeps the
comparisons that §8 can decide.

**Consequence.** A V_bd at the single rate remains one voltage at one
effective time, `t_eff = tox / (gamma * R)` (model note §1), with `gamma`
assumed. No record of this chip turns it into a figure against pulse width;
a record states the rate it was taken at and claims nothing about rate
dependence. The gap is as §2 states it.

**What would reopen this.** (a) The array, at the Weibull plan's count for a
slope. (b) A second die of the same measurement cell at a rate two decades
away gives a 4 vs 4 comparison that can reach 5 %; the die is then a confound
to state, and §2's one-rate limit would need its own plan revision. (c) The
operator, at ratification or by reopening #937: this plan is proposed and
the choice is not a ruling.

## Open items (explicit; no numbers invented)

- **OPEN-B1**: maximum ramp voltage and rated compliance current; set by the
  HV pad/protection record (#210) and the program-bias scheme.
- **OPEN-B2**: required BL current resolution and floor; set after the first
  measured `I_floor`.
- **OPEN-B3**: WL on/off levels per candidate; depends on the proposed bias
  records.
- **OPEN-B4**: channel count versus switch matrix, and which unselected-PL
  policy is used.
- **OPEN-B5**: breakdown-detection current `I_det`.
- **OPEN-B6**: shared-BL route resistance (needs layout-derived length and a
  looked-up sheet resistance).
- **OPEN-B7**: `I_prog_thr`, `I_unprog_hi` and the drift criterion.
- **OPEN-B8**: the single ramp rate (one value in V/s for every instance;
  one rate is the recorded decision of §15, #937) and settle intervals. The
  dependence of V_bd on ramp rate is unmeasured here.
- **OPEN-B9**: the `VPP` set point at the nine-bit demo's pad, inside the
  9.85 V upper bound at the pin (§12; PR #640's envelope itself stays
  proposed and parked). The disposition of the access-device overstress every
  point of that envelope produces is no longer part of this item: §12 records
  the selection of #775, which accepts it as a recorded condition for Run 3.
- **OPEN-T4**: the forced voltage, compliance and settle interval of the
  direct measurement (§13); follows OPEN-M2.
- **OPEN-T5**: the correction interval for the column pass gate and the
  access device in a direct reading (§13), from `sim/` records.
- **OPEN-B10**: the source of `bd_detect` for a time-to-breakdown record
  (§14): the detect front end of #783, its threshold and its delay across
  PVT. Until it drives the input, no record of §14 is taken.
- Inherited from the matrix record: OPEN-M2 (read bias and temperature
  matrix); retention (OPEN-R1 to R5) is not part of this chip's questions.

## References

- `spec/run3-test-chip-floorplan.md` (instances, pad table, wiring scheme,
  C2-fallback).
- `spec/measurement-matrix.md` (§1 unit of replication, §5 record fields,
  §6 append-only; cross-reference only).
- `spec/architecture.md` §3-§4 (sneak paths, `I_sneak_max < I_ref < I_prog_min`).
- `spec/program-bias-scheme-proposed-decision.md`,
  `spec/candidate3-read-bias-decision.md`: PROPOSED, unratified.
- `spec/vbd-sensitivity-comparison-proposed.md` (conditional on assumed V_bd).
- `spec/run3-bench-fixture-requirements.md` (pad-ring needs of the bench fixture, delivery form and measurement route; cross-reference only).
- `spec/leg-design-record.md` §1-§2 and
  `sim/run3-pad-source-cell/records/20261205-053841-8b5a268.md` (the demo's
  `VPP` source requirements of §12; model-derived, conditional on assumed
  breakdown statistics).
- `spec/run3-test-path-decision.md` and
  `sim/run3-test-path/records/20261206-001519-d7fa70c.md` (the direct
  measurement of §13; model-derived).
- #775 (the Run 3 selection on the access-device overstress that §12
  records, 2026-12-06; automated, not an operator ruling).
- `spec/time-to-breakdown-decision.md` §7 and `spec/tddb-weibull-plan-proposed.md`
  §2 (the capture and the censoring vocabulary of §14; the Weibull plan is
  PROPOSED).
- `docs/breakdown-oxide-model.md` §1, §4 and §7 (the effective time of a
  ramp, the modeled V_bd spread and the pulse-width slope P2 that §15
  weighs; `assumed` parameters, not measurements).

## Decision

Propose: the eight measurement cells of §1 with one record each per quantity;
the procedure of §3; the V_bd, resistance and margin extraction of §4-§7 with
the outcome classes of §6 (partial conduction is a separate outcome);
the exact-rank-test detection criterion of §8 as the stated minimum
detectable effect, per comparison and unpooled; the safety statement of
§10; the `VPP` source requirements of §12 (V1 to V4) for the nine-bit
demo, with its recorded Run 3 condition on the access device and 9.85 V as
the upper bound at the `VPP` pin; the direct-measurement procedure of §13;
and the time-to-breakdown record of §14; one ramp rate for every instance
of M1-M4, which §15 keeps against a two-rate split. Numeric limits stay OPEN
(B1-B10, T4-T5) until the HV pad record, the first unprogrammed
characterization and the operator's go-ahead provide them. The `VPP` set
point (OPEN-B9) is the bench's to choose inside the pin bound of §12; the
disposition of the access-device overstress is the selection recorded there
(#775). A2 ratifies no physical access-device exposure. Qualification of a
voltage and hold duration (§12) and the §10 go-ahead are required for
physical use.
