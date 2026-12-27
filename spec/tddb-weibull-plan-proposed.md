# Decision Record (PROPOSED): Constant-Voltage Time-to-Breakdown (Weibull Slope, Voltage Acceleration) and Sub-Programming Soak

**Status**: PROPOSED -- nothing here is ratified, and nothing here amends or
relaxes a ratified spec. Ratified region map, replicate counts and split axes
(`spec/split-axis-plan.md`, `spec/measurement-matrix.md`) are unchanged; the cell
budget below is drawn from them and its cost is stated, not applied. The
ratified unit of replication is the **measurement cell** (one sub-combination
x one pulse condition, `spec/measurement-matrix.md` §1). A `tddb` record keeps
its no-pooling rule: one candidate, one sub-combination, one stress voltage (the
stress voltage takes the place of the pulse condition). Any fit that shares
parameters across sub-combinations is a labelled analysis model (§2, §4), not a
record.
Returns the ratification decision to the operator.
**Date**: 2026-11-10
**Scope**: Issue #255. Antifuse physics, array and measurement-record content
only. States no measured or sourced breakdown, slope or acceleration value.
Every model number used is `assumed` as labelled in
`docs/breakdown-oxide-model.md`.

## 1. Gap

- `spec/run3-bench-plan.md` §8 measures breakdown by one voltage ramp per
  instance (n = 4 or 5 per measurement cell) and states the count "does not
  support per-cell tail or Weibull-slope claims".
- `spec/measurement-matrix.md` §1 gives about 16-18 replicates per pulse
  condition per sub-combination, one voltage per condition, one pulse per cell
  per record, and no time-to-breakdown record.
- `docs/breakdown-vbd-sources.md` §5 plans constant-voltage stress at 3 or more
  voltages, but only on pad-accessible shuttle structures; no spec says how the
  array does it. `bd_gam` and `bd_beta` are `assumed`.

## 2. Experiment definition (Wanted items 1 and 4)

**Stress by repeated fixed-width pulses.** The array has no DC hold: voltage is
`VPP` and duration is `PULSE_WIDTH` (`spec/architecture.md` §5), each pulse
needing a fresh arm/strobe. A "constant-voltage" run is therefore: at one `VPP`
level and one `PULSE_WIDTH` code, repeat {arm + strobe, read} on a cell until
the read returns 1 or `N_max` pulses have been applied. Per cell the outcome is
the pulse count `N` at first read = 1 (stress time `t = N x width`, rise/fall
ignored), or right-censored at `N_max`.

Assumptions this makes, each to be checked, none asserted:
- Pulsed stress with intervening reads is equivalent to continuous stress at the
  same voltage (no recovery or duty-cycle effect). Unverified. §7 rules out any
  hold on the Run 3 instances, so they are not the venue. The only planned
  true-DC venue is the probed, pad-accessible structures of
  `docs/breakdown-vbd-sources.md` §5 (constant-voltage stress at 3 or more
  voltages); the array cannot supply one. The pulsed-vs-pulsed check is made
  **inside the array** (see "Equivalence check" below).
- Detection is the comparator flipping (`I_cell > I_ref`), not first oxide
  damage. "Time to breakdown" here is time to a read-1 outcome. A soft
  breakdown that stays below `I_ref` is not seen. The threshold is recorded.
- Every read adds read-bias exposure (no certified safe read-disturb limit
  exists; `spec/run3-bench-plan.md` §3). The read count per cell is recorded.
- **The read-1 can come from the access path, not only the oxide.** The series
  thick-oxide access device sees the same up to `N_max` (about 1e4) pulses at
  program voltage, and its ratings are already called marginal at *one* pulse
  (`spec/run3-bench-plan.md` §10, citing the HV-pad and program-bias records).
  With `r_post` = `n/a_onebit` the one-bit read cannot tell access-path wear or
  failure from oxide breakdown: a path that degrades to a leak could read 1 in
  an unbroken cell, and one that opens would read 0 in a broken cell, which is
  then wrongly kept as right-censored. `pulses_to_bd` is therefore the time to a
  comparator event on the whole path, not proven oxide breakdown. The array has
  one discriminator, the ratified sizing contrast: an access-limited event
  moves with access sizing, an oxide event with oxide area. It is a contrast of
  locations at the cell counts of §3 and cannot isolate the cause. An
  access-device-free reference exists only in the C2-fallback variant of Run 3
  (`spec/run3-bench-plan.md` §9), as a ramp rather than a hold. Stated as a
  limit; not closed (OPEN-T10).
- A repeated-pulse run is a retry campaign in the sense of
  `spec/measurement-matrix.md` §2 (retrying confounds the condition with the
  attempt count). It is a `tddb` record, never a programming-yield record, and
  the ratified one-pulse yield records are unaffected.

**Read cadence (decouples read exposure from stress time).** If one read
followed every pulse, the read count would equal the pulse count, and at fixed
stress time *t* a narrower width would apply proportionally more reads: a
width-dependent shift would be explained equally by recovery/duty-cycle or by
read-bias exposure, for which no certified safe limit exists. So a read follows
every *k*-th pulse, and *k* is assigned independently of the width code
(round-robin over a *k* x width grid within the stratum and voltage, *k* = 1
as the finest level). Then read count at fixed stress time and fixed width
varies with *k* alone. The identified contrasts are on the randomized design
levels (*k* and the width code), not on `reads_n`: `reads_n` is about `N/k`, a
function of the response `N`, so it is not a regressor and a coefficient on it
is not separately identified from the time scale (substituting gives
`(1-a) ln t = mu - g*k_V - a ln(width*k)`, the same combination the width
contrast uses). Cumulative read damage, if modelled, is a time-varying hazard
term driven by the randomized *k*. `N` becomes interval-censored `(N-k, N]`; *k* is
chosen so that `k` stays at or below about a tenth of the shortest expected
`N` (OPEN-T7), which keeps the censoring interval small against the 4-decade
window. Cost: the *k* levels split the same cells again (see below).

**Equivalence check (within the array).** At one stress voltage per candidate,
cells are assigned round-robin to two or more `PULSE_WIDTH` codes (for example
the nominal width and a multiple of it), the same stratum, same voltage, each
crossed with at least two read cadences *k*. If
pulsed stress is equivalent to continuous stress, time-to-breakdown `t = N x
width` agrees across width codes, so `N` scales inversely with width; trap
recovery or duty-cycle effects show as a width-dependent `t` (a location shift
between codes in the fit). This tests pulsed-vs-pulsed consistency, so it can
reject the equivalence but cannot by itself prove it equals true DC stress; that
residual limit is stated, not closed. Cost: the width codes and read cadences split the cells of
that one voltage level, and the width-by-voltage cells must stay on the ratified
`PULSE_WIDTH` codes. `N` is recorded as interval-censored `(N-k, N]`; the
effect is negligible at the planned window (`N_max / N_min` about 1e4) for the
*k* bound above.

*Power, stated.* Cells per width code depend on how the check is fitted. With a
width coefficient shared across the three Option L strata the pool is 33 cells
per code (about 16-17 per width-by-*k* cell); with the check kept inside one
stratum, as specified, it is 11 per code (5-6 per width-by-*k* cell). At
beta = 1.5 (`assumed`, complete samples, known beta, two-sided 5 %), the sd of
the location difference between two codes is 0.164 ln-units (0.071 decade) at 33
cells per code, 0.284 (0.123 decade) at 11 and 0.385 (0.167 decade) at 6. A
0.2-decade width effect (the size of a 2x-area shift) is then 2.8 sd, 1.6 sd and
1.2 sd, with power 0.80, 0.37 and 0.22 (`scripts/tddb_ci_width.py`, section
(a)); censoring lowers it further. Within one stratum the check is weak: a null
result there does not support the equivalence, and effects below about 0.3
decade are not excluded.

*Temperature.* The plan has no temperature axis: every `tddb` record carries one
`temp`, and trap recovery, duty-cycle effects and the voltage acceleration `g`
are temperature dependent. The equivalence check and the fitted `g` therefore
hold at the recorded temperature only. A second temperature would split the same
cells again and is not priced here (OPEN-T11; the retention temperatures are
OPEN-R1 of `spec/measurement-matrix.md`). The §4 intervals assume no such split inside a voltage level;
the width/*k* split is a separate, lower-power contrast and is not part of them.

**Voltage levels.** At least three stress voltages per candidate, chosen so the
assumed median times are about one decade apart inside an observation window of
about 4 decades (`N_max / N_min` about 1e4; the window is an open bench value,
OPEN-T1). At the assumed `gamma` that spacing is roughly 0.27 V (thin oxide) and
0.5 V (thick oxide). No voltage is set here; levels are chosen from the first
ramp data and must not exceed the `VPP` and access-device ratings of the HV pad
and program-bias records. Levels are assigned to cells by checkerboard /
round-robin within each stratum, as the ratified pulse-condition axis is.

**Record fields (additive to `spec/measurement-matrix.md` §5).** Quantity
`tddb`; one record = one candidate, one stress voltage, **one sub-combination**
(geometry x sizing). This is the analogue of the ratified measurement cell
(`spec/measurement-matrix.md` §1: sub-combination x pulse condition); like it, a
record is never pooled across candidates, voltages, geometries or sizings. Per-cell rows keep the split tags
and add: `stress_V`, `width_code`, `read_every_k`, `pulses_to_bd` (or `N_max`),
`censor` (`exact` | `right` | `left_at_first_pulse` | `settling`), `reads_n`,
`temp`, `compliance` and `r_post`. In the array `r_post` is **not measurable**
(one-bit `RDATA`, OPEN-M1): the row carries `n/a_onebit`, and the
compliance column carries the design's on-die limit as a recorded value or
`design_fixed`. A cell that breaks during `VPP` settling or ramp-up is kept as
`settling` and treated as left-censored at the first pulse, never dropped
(OPEN-Y1). `scripts/check_measurements.py` checks these fields and
`measurements/TEMPLATE-tddb.md` carries them (OPEN-T5); the fields remain
proposed, not normative.

## 3. Cell budget and cost (Wanted item 1)

No single sub-combination can hold 3 x 60 cells: sub-combinations have 88
(Regions I, II) and 80 (Region III) cells, and two sub-combinations give 176 /
176 / 160. Three voltages x 60 needs at least three sub-combinations of one
region, so the TDDB population is stratified (sub-combination = stratum, a
location term per stratum in the fit). A candidate's TDDB block is never pooled
with another candidate's.

**Pooling assumption, stated (applies to Options S, M and L).** The §4 fit
shares one Weibull slope `beta` and one voltage acceleration `g` across the
strata and gives each its own location. For strata that differ only in
geometry this is the area-scaling assumption. For strata that differ in access
sizing it is a stronger, physically separate assumption: the access device is
in series with the capacitor, so a different sizing changes the voltage that
reaches the oxide at a given `VPP` and changes the current the sense path
compares against `I_ref`. That moves the apparent location, but it can also
change the apparent acceleration (the divider is current-dependent) and the
detection threshold on the time axis. `r_post` is `n/a_onebit` in the array, so
the array cannot diagnose this. The common-parameter result is therefore reported
only **alongside** the per-stratum results (location, and slope/acceleration
where a stratum has enough cells), never in place of them; a likelihood-ratio
comparison of stratum-specific against common slope/acceleration is part of the
analysis (OPEN-T8). Its power at the §3 cell counts is not computed here. Where
the strata differ in sizing, a shared-parameter fit is a model assumption, not a
measured result, and an aggregate that averages across the sizing split is not
a result of this plan.

| Option | TDDB cells per candidate | Strata | Cost against the ratified plan (cells) | Slope interval (95 %, §4) |
|---|---|---|---|---|
| **S** | 3 x 28 = 84 | 1 sub-combination | one of four sub-combinations; no soak cells left in it | beta_hat/beta 0.86..1.21; g_hat/g 0.93..1.07 |
| **M** | 3 x 40 = 120 | 2 (same geometry, both sizings) | 2 of 4 sub-combinations | 0.89..1.18; 0.94..1.07 |
| **L** | 3 x 66 = 198 (22 per stratum per voltage) | 3 | 3 of 4 sub-combinations (264 of 352 / 264 of 352 / 240 of 320 cells) | 0.92..1.14; 0.95..1.04 |
| **D** | none now | -- | none; deferred, see §8 | -- |

**Cost in surviving ratified contrasts (N = 32).** The ratified geometry x
sizing design has four sub-combinations per candidate and so a geometry
contrast at each sizing, a sizing contrast at each geometry and their
interaction. Cells given to TDDB leave the ratified yield-curve use:

| Option | Sub-combinations left for the yield curve | Ratified contrasts surviving for that candidate |
|---|---|---|
| S | 3 of 4 | one geometry contrast (at the sizing whose pair is intact) and one sizing contrast (at the geometry whose pair is intact); interaction and the other two contrasts lost |
| M | 2 of 4 (the other geometry, both sizings) | one sizing contrast; no geometry contrast, no interaction |
| L | 1 of 4 | none; a single point, no contrast |
| D | 4 of 4 | all |

Option L's TDDB block carries its own geometry contrast (§6) and sizing
contrast, but those are TDDB-record contrasts at three stress voltages, not
the ratified pulse-condition yield curve; they do not replace it.

**Cell ledger per option, per region.** A sub-combination has 88 cells in
Regions I and II and 80 in Region III (352 / 352 / 320 per region). Each cell
is counted once. Soak cells are drawn only from the spare cells of the strata
the TDDB block occupies; the yield-curve sub-combinations are not touched.
Region III has 8 fewer cells per sub-combination, so its spare is smaller than
in Regions I and II.

| Option | Region | Sub-combos used (cells) | TDDB cells | Spare in those strata | Soak cells (4 classes) | Feasible? |
|---|---|---|---|---|---|---|
| S | I, II | 1 (88) | 84 | 4 | 0 (none fit) | soak not run |
| S | III | 1 (80) | 84 | **-4** | -- | **No: 84 > 80; Option S needs 2 sub-combinations in Region III** |
| M | I, II | 2 (176) | 120 | 56 | up to 56 (4 x 14) | yes, 0 spare left if all spent |
| M | III | 2 (160) | 120 | 40 | up to 40 (4 x 10) | soak only at n = 10 per class (zero-failure bound 0.308) |
| L | I, II | 3 (264) | 198 | 66 | 64 of 66 (4 x 16) | yes, 2 spare left |
| L | III | 3 (240) | 198 | 42 | 40 of 42 (4 x 10) | soak only at n = 10 per class (bound 0.308); the §5 figure of 64 soak cells does not exist in Region III |
| D | any | 0 | 0 | -- | see §8 | -- |

The Option S row for Region III is infeasible as written in the table above:
28 cells per voltage per stratum needs 84 cells and a Region III
sub-combination has 80. Option S in Region III therefore needs 2
sub-combinations (160 cells, 76 spare) or a smaller per-voltage count
(3 x 26 = 78); either changes its cost and interval, and neither is computed
here (OPEN-T3 carries the choice). The §4/§5 interval and bound figures for
Options M and L apply as printed to Regions I and II only; Region III's soak
bounds are those in the table above.

Soak cells spent from the spare column are not available to replace excluded
TDDB cells; the operator trades the two (OPEN-T2). A soak class must also be
sited so its neighbour class is true: *isolated* soak cells must have no
programmed or broken-down neighbour, and *adjacent* soak cells must neighbour
cells that the TDDB run breaks down. Both classes sit inside TDDB strata (the
spare cells), so the placement map (OPEN-T4) must put spare cells where each
class definition holds, and *adjacent* soak is read only after the neighbouring
TDDB cells have broken down while *isolated* soak is run on spare cells away
from them. If the layout cannot do both, one class is dropped and the
remaining classes get larger n. Partial offset: the first-pulse outcome of the TDDB
cells is itself a one-pulse yield outcome at (stress voltage, width), provided
the stress levels coincide with ratified pulse-condition voltages and widths.
It is 22 cells per voltage in each of the three sub-combinations, never 66:
`spec/measurement-matrix.md` §1 forbids a record pooling across geometries or
sizings, so each sub-combination is its own yield record (n = 22 against the
ratified about 17.6), and the 66 exists only as an analysis total of §4.

### 3a. Restated against the minimum demo-size array (operator direction, 2026-11-29, #595)

The operator has directed a minimum demo-size variant (about 0.25 mm², #595) as
an additional target; the full-size N = 32 target above is unchanged. #595's
array size is **not yet set** (its record `spec/run3-demo-variant.md` does not
exist), so no demo-size cell count is asserted here. What can be stated is the
arithmetic of §3 as a function of the cells per sub-combination `c`, from the
ratified populations (88 / 88 / 80 per sub-combination at N = 32; cells scale
with the array's cell count, and the region/column split at a smaller N is the
ratified plan's to set, not this record's).

- A TDDB block of `3 x n_v` cells per candidate needs at least `ceil(3 x n_v / c)`
  sub-combinations in one region (and `4` is all there are). Options S/M/L
  need 84 / 120 / 198 cells (§3).
- Illustration only, at one quarter of the N = 32 populations (N = 16, 256
  cells, which `spec/split-axis-plan.md` "Grid size N" rejected as the working
  size): `c` is about 22 (Regions I, II) and 20 (Region III). Option S's 84
  cells then exceed one sub-combination and need all four, about 88 cells in
  Regions I and II, 80 in Region III; Region III's 80 cannot hold 84 at all.
  Options M and L do not fit in any region. The yield-curve population for that
  candidate is zero, not reduced: no ratified contrast survives.
- So at a demo-size array a TDDB block and the ratified yield-curve contrasts
  are mutually exclusive per candidate. Option D (defer to the full-size
  target, §8) is then the only option that keeps every ratified contrast on the
  demo, and the reduced-N soak classes (4 x n) cannot reach n of 14-16. If the
  operator wants TDDB on the demo, it is a choice of one candidate (or a
  reduced `n_v`, which widens the §4 intervals beyond those printed) at the
  full cost of that candidate's yield curve on the demo.
- Any region or axis the demo cannot carry must be named in `spec/run3-demo-variant.md`
  (the grid is the experiment); this record neither selects the demo array
  size nor ranks options for it. Re-stating §3 with the real demo `c` is
  OPEN-T9.

Which candidate gets a block, and whether more than one does, is the operator's
decision; this record does not rank the candidates (open lead question, #127).
Each additional candidate costs the same again.

## 4. Expected interval width (method and assumptions)

To reproduce the Monte Carlo results with the default seed of 255, run
`uvx --from numpy --with scipy python -I scripts/tddb_ci_width.py --reps 200`.
The maximum-likelihood fit uses `ln t = mu_stratum - g*k + (1/beta) w`,
where `w` follows a smallest-extreme-value distribution, with
left/right censoring at the window edges. The table gives the central 95 % range
of the estimator over 200 simulated experiments, as a ratio to the true value.
That is a **finite-sample sampling range, not an asymptotic figure and not a
confidence interval from real data**; 200 repetitions leave the endpoints about
+-0.02 uncertain. The expected-information (asymptotic) half-width, one
stratum, is printed as a cross-check: beta +-0.17 / +-0.11 / +-0.06 and g
+-0.08 / +-0.05 / +-0.03 at 28 / 60 / 200 cells per level, in line with the MC
ranges. For comparison, the ~30 structures per cell with ~25 % relative
uncertainty in `docs/breakdown-vbd-sources.md` §5 is the complete-sample
order of magnitude; a 3 x 28 array block reaches about +-17 % and 3 x 66 about
+-12 % on beta.

Assumed inputs (all `assumed`, none sourced): beta = 1.5 (`bd_beta`; 3.2 and
6.08 are the `beta_i` values), levels 1 decade apart at the design point,
4-decade window, identical cells within a stratum, voltages known exactly,
no cell-to-cell variation beyond the Weibull shape, no recovery.

Support for the spacing: `sim/programming-yield/README.md` gives one-pulse yield
0.010 / 0.513 / 1.000 at 0.96 / 1.00 / 1.04 x V_bd (Region I, `min`), a
simulation under the same assumed `gamma` and `bd_beta`; it is a consistency
check of those assumptions against each other, not a measurement.

**Error terms the table leaves out.** The sampling ranges above hold for
identical cells at exactly known voltages. Two array terms are not in them and
can exceed them:

1. *Voltage error.* The oxide voltage is `VPP` less the access-device drop, and
   the drop depends on the access sizing and on current (§3). A per-cell or
   per-stratum error `sigma_V` is a log-time scatter of `ln-time-per-volt x
   sigma_V` (8.63 per V thin oxide, 4.54 per V thick, from `gamma` and the
   oxide thickness, `assumed`). That scatter is unseparable from the Weibull
   shape and pulls the apparent slope down. Moment approximation
   (`scripts/tddb_ci_width.py`, section (b); direction and size only): thin
   oxide, beta 3.2: 3.13 / 2.69 / 1.35 at `sigma_V` = 0.01 / 0.03 / 0.10 V;
   beta 6.08: 5.63 / 3.84 / 1.44; thick oxide, beta 3.2: 3.18 / 3.03 / 2.12.
   At 30 mV the apparent slope of a steep distribution is already off by 16 %
   (thin), more than the +-12 % of the L block.
2. *Extra cell-to-cell scatter and a shifted detection threshold.* Oxide
   thickness and area variation between cells enters as the same kind of
   log-time scatter (so the same attenuation), and an access-path term (§2)
   moves the location of a stratum with sizing. A scatter sd `s` in ln-time
   replaces the Weibull variance by `pi^2/(6 beta^2) + s^2`; the fit absorbs it
   into a smaller `beta`.

Neither is bounded by this plan. The shared-slope fit across strata (§3) and
the common-parameter test (OPEN-T8) are where it would show up, and a measured
`sigma_V` (OPEN-T12) is the input needed to bound it.

Sensitivity of Option L (3 x 66, 3 strata), same method:

| Departure from assumption | Censored fraction | beta_hat/beta | g_hat/g |
|---|---|---|---|
| none (beta 1.5) | 0.01 | 0.91..1.12 | 0.95..1.05 |
| beta 3.2 / 6.08 | 0.00 | 0.90..1.13 / 0.93..1.12 | 0.98..1.02 / 0.99..1.01 |
| true acceleration half the assumed (levels 0.5 decade apart) | 0.00 | 0.92..1.10 | 0.92..1.09 |
| true acceleration double (levels 2 decades apart) | 0.33 | 0.89..1.13 | 0.97..1.03 |
| median time 1 decade longer than centre | 0.12 | 0.92..1.15 | 0.95..1.07 |
| median time 2 decades longer than centre | 0.44 | 0.89..1.19 | 0.90..1.11 |
| median time 2 decades shorter than centre | 0.56 | 0.88..1.21 | 0.91..1.10 |

Reading: precision degrades slowly with censoring up to about half the cells
censored, because the window is wide; the larger risk is a window that does not
bracket the data at all, which a pilot of a few cells per voltage before the
full run would catch (OPEN-T1). The interval says nothing about bias from the
equivalence assumptions of §2, which a sampling simulation cannot bound.

## 5. Sub-programming soak (Wanted item 2)

On unprogrammed cells, hold `VPP` at fractions **1/2 and 1/3** of the
programming voltage of the region's nominal pulse condition, for **m times the
programming pulse time** (m as repeated pulses of the nominal width; `m = 100`
is a placeholder, OPEN-T2), then read. Two populations per fraction and per
candidate: cells with no programmed line-sharing/physical neighbour
(*isolated*) and cells next to programmed ones (*adjacent*; TDDB cells that have
already broken down supply those neighbours). The neighbour definition
(shared row/column vs physical) and the placement map are layout-stage items
(OPEN-T4). Each soak record fixes one fraction, one `m` and one neighbour class.

Result per record: `k` failures of `n` with the exact two-sided 95 %
Clopper-Pearson interval, computed per record as in `spec/run3-bench-plan.md`.
The script in §4 gives these upper bounds when a soak class has zero failures.

| Cells in class (`n`) | 10 | 14 | 15 | 16 | 22 | 30 | 60 | 100 |
|---|---|---|---|---|---|---|---|---|
| Upper bound | 0.308 | 0.232 | 0.218 | 0.206 | 0.154 | 0.116 | 0.060 | 0.036 |

In the §3 ledger, Option L uses
64 of its 66 spare cells for soak (4 classes of 16), giving an upper bound of
0.206 per class. Option M uses all 56 spare cells (4 classes of 14), giving
0.232 per class. These are Regions I and II; Region III has fewer spare cells
(§3 ledger: 42 for L, 40 for M), so its classes hold n = 10 and the zero-failure
bound is 0.308. A bound of 0.154 (n = 22 per class)
needs 88 soak cells, which Option L's ledger does not have unless the cells come
from the yield-curve sub-combination at a cost the operator must accept, or
from Option D's larger grid (§8).

Bias condition of the soak. `VPP` fractions are fractions of a programming
voltage that is not ratified (`spec/program-voltage-decision.md`); the stress
that matters is the oxide voltage, which is the fraction of `VPP` less the
access-device drop. Each soak record states `VPP`, the fraction, the width and
the oxide voltage and whether it lies above or below the rated no-disturb limit
of the cell oxide (3.3 V Candidates 1 and 3, 6.0 V Candidate 2;
`spec/hv-pad-protection-decision.md`). A fraction above the rated limit is an
overstress screen of the oxide, not a test of a neighbour's real bias; a fraction
at or below it is the neighbour condition. The soak also puts the same `m`
pulses through the access device, with the §2 caveat: a read-1 in a soak cell
may be an access-path event. Which fractions fall on which side is not known
until `VPP` is measured (OPEN-T2).

Limit stated plainly: under the assumed E-model (`gamma` = 3 decades per MV/cm,
`assumed`) halving the voltage lengthens the time by many orders of magnitude,
so a failure is not expected. Even with zero failures, the upper bound is
about 21 % for Option L and 23 % for Option M. The soak checks for large
departures from the extrapolation (e.g. a non-exponential voltage law or a defect tail). It cannot
measure a small disturb probability. The §4 fit does not supply it either: the
fit of about 66 cells per voltage constrains the Weibull body near the median
time, while a disturb probability of 1e-3 or below lies in the lower tail. If
the population has an extrinsic defect mode (`bd_beta` = 1.5 is already the
assumed "defect-limited" shape), the lower tail is set by that mode, not by the
fitted slope and acceleration, and neither source (the zero-failure bound,
a fit of the body) reaches it. Extrapolating the fit to a small disturb
probability is therefore a model assumption, not a result of this plan. The
soak and the fit are complementary checks on gross failure of the extrapolation
and on the body; the tail-sampling limit stands.

### 5.1 The same-word neighbour condition of the compact macro (proposed, #927)

The fractions above are placeholders set before any bias scheme existed. The
[proposed compact bias](compact-macro-bias-decision.md) (PROPOSED, not ratified)
raises the selected word's plate line to `VPP`, so each of the 21 unselected
cells of that word has `VPP` on one terminal of its off access device and a
floating plate for the whole pulse. Its [disturb record](../sim/compact-macro-disturb/records/20261227-092729-a41fee0.md)
puts the unselected cell's oxide at 6.35 to 8.18 V during a pulse, over a grid
that includes 85 and 125 °C, with the worst corner at ss, −40 °C, 3.0 V,
8.75 V (the [64 × 128 record](../sim/compact-macro-disturb/records/20261227-102555-a41fee0.md)
agrees). Under the assumed constants of `design/breakdown/breakdown_params.spice`
that oxide accumulates a damage of 1.7 to 4.4 × 10⁶ in one 1 s pulse when the
addressed bit does not form, and 7.8 × 10⁻⁶ to 1.1 × 10⁻² per pulse in the
macro, 1.2 × 10⁻⁵ to 2.1 × 10⁻² in the array, when it forms under the same
model. Neither fraction of §5 reaches that condition. This
subsection proposes the neighbour condition itself as a soak; it ratifies
nothing and changes the cell budget of §3 not at all.

| Item | Proposed condition |
|---|---|
| Voltage | the plate line at `VPP` with every access device of the word off: a program request that selects a word and no bit (`B` = 22 to 31), so all 22 cells sit at the neighbour's oxide voltage, 0.4 to 2.4 V below `VPP` over the record's grid. The stress is the oxide voltage, not the fraction: this is the neighbour's real bias, not an overstress screen |
| Pulse width | 1 s, the first pulse of the protocol |
| Pulse count | 21 per cell in the 512 × 22 macro (one per other bit of the word) and 127 in requirement 3's 64 × 128 array: the cumulative length of the first-pulse exposure, 21 s and 127 s. The retry ladder would make it 2,331 s per cell; that length is stated, not proposed |
| Neighbour class | same word: shared plate line and word line (OPEN-T4's *adjacent*, line-sharing sense). The same-column and inhibited-column classes see under 10⁻³ V in the record and need no soak |
| Sample count | every cell of a macro before any bit is programmed, 11,264; or 22 cells per word on a test structure, in which case 21 cells per word are neighbours of the addressed one once it is programmed |
| Result | `k` failures of `n` with the two-sided 95 % Clopper-Pearson interval, as in §5. A read-1 after the soak is a disturbed cell; the §2 access-path caveat applies |

Upper bound on the per-cell disturb probability at zero failures, 1 − 0.05^(1/n):

| Cells soaked (`n`) | 21 | 22 | 127 | 11,264 |
|---|---:|---:|---:|---:|
| Upper bound | 0.133 | 0.154 | 0.023 | 2.7 × 10⁻⁴ |

What the soak shows. The assumed model gives every soaked cell a damage of
at least 36 over 21 s at the least damaging corner of the record (1.7 per
pulse), so it predicts that every cell fails; zero failures in 11,264 cells
would show that the constants are wrong by many orders of magnitude at this
voltage, which is the only outcome that clears the same-word class. The soak
cannot measure a small disturb probability (the limit of §5 stands), and a
nonzero count would measure the tail only if the failures are few. It needs a
bias mode the control (#932) has not been asked for (OPEN-T13).

## 6. Area and edge (Wanted item 3)

From `spec/split-axis-plan.md` §2, geometry has two levels per region: minimum
and 2x-area, same device and oxide. The levels are pinned by
`spec/capacitor-geometry-decision.md` (cited from `spec/split-axis-plan.md`
§2): 2x-area doubles W at fixed L (1.0 x 0.28 -> 2.0 x 0.28 um in Regions I and
III, 1.0 x 0.70 -> 2.0 x 0.70 um in Region II). The area ratio is exactly 2.000
and the perimeter ratio is 1.78 (Regions I/III, P 2.56 -> 4.56 um) and 1.59
(Region II, P 3.40 -> 5.40 um). Within a region the two geometries share oxide
and differ in **both** area and perimeter; no pair differs in only one. The
pinned perimeter ratio is too close to the area ratio for this plan's
precision, so the 2-level plan **cannot separate area from perimeter** (numbers
below). The ladder and the perimeter-heavy/area-heavy pair that can are in the
probed structures of `docs/breakdown-vbd-sources.md` §5, not in the array.

What Option L can do: strata with the same access sizing and different geometry
(Gmin/Amin vs G2x/Amin) are compared by their fitted location difference.
Simulated sampling sd of that difference, ln-time units: 0.12 (beta 1.5), 0.05
(beta 3.2), 0.03 (beta 6.08). Weakest-link scaling for 2x area predicts a shift
of `ln2/beta` = 0.46 / 0.22 / 0.11. The area effect at 2x is then about 4 sd at
beta 1.5, 4 sd at 3.2 and 3-4 sd at 6.08 under the assumptions of §4; a
perimeter-dominated effect predicts a shift of `ln(P ratio)/beta` instead. The
two differ by 0.077 / 0.036 / 0.019 (Regions I/III; 0.64 / 0.72 / 0.64 sd) and
0.154 / 0.072 / 0.038 (Region II; 1.28 / 1.44 / 1.26 sd) at beta 1.5 / 3.2 /
6.08, so area and perimeter stay unseparated at no more than 1.44 sd in every
region and beta.
Options S and M have no geometry contrast of this kind (S has one sub-combination;
M's strata differ in sizing, not geometry).

## 7. Run 3 direct-pad chip (Wanted item 5) -- Decision

**Decision: no constant-voltage hold on the Run 3 instances; the ramp stays as
the only stimulus.** Reasons: every instance is destroyed by its single ramp, so
a hold can only replace a ramp, and the ramp comparisons are already at the edge
of detectability (4 vs 4 needs complete separation; 5 vs 5 needs U <= 2,
`spec/run3-bench-plan.md` §8). Moving even one instance per measurement cell
from ramp to hold drops n to 3 or 4, which removes the 4 vs 4 case (3 vs 4 can
reach p = 0.057 at best), and a hold at 3 voltages on 4-5 instances yields no
slope. Cost to the ramp statistics if done anyway: loss of the geometry and
sizing comparisons at 5 % two-sided. Instances reporting `no_breakdown_at_vmax`
are survivors but a selected population; a hold on them is allowed only as a
separate, unpooled, right-censored record and needs its own operator go-ahead
(§10 of that plan). This does not change the Run 3 deadline.

Count needed for a slope from a pad-limited chip: about 180 instances per
candidate (3 voltages x 60) for the intervals of §4; the Run 3 pad budget gives
36 in all. That is why the array is the venue.

## 8. Option D (defer) -- count that would be needed

If the operator prefers not to spend ratified cells on N = 32: the ratified plan
already names N = 64 as available if replication is too thin (`spec/split-axis-plan.md`,
"Grid size N"). At N = 64 (4096 cells, about 1365 per region, about 340 per
sub-combination) the Option L block (198 cells) is under 15 % of a region and
leaves each yield pulse-condition replicate count about 4 times the N = 32 figure
before the block is taken. (For Region III, 1280 cells, the block is about
15.5 %, so "under 15 %" holds for Regions I and II only.) Required counts for a deferred run: 3 voltages x 60
cells per candidate for the intervals above, plus 4 soak classes x 30 cells
per fraction pair per candidate for a 0.116 zero-failure bound.

## 9. Open items

- **OPEN-T1: observation window and pilot.** `N_max`, minimum pulse width and
  the 4-decade window are assumed; a pilot of a few cells per voltage fixes the
  stress levels. Unset.
- **OPEN-T2: soak multiple `m` and fractions.** 100 and 1/2, 1/3 are placeholders.
- **OPEN-T3: which candidate(s) and which option (S/M/L/D).** Operator decision;
  nothing here picks a candidate.
- **OPEN-T4: neighbour class and placement map** for the *adjacent* soak cells
  (layout-stage).
- **OPEN-T5: record-format extension.** Added by #953:
  [`measurements/TEMPLATE-tddb.md`](../measurements/TEMPLATE-tddb.md) (a separate
  template, not a section of `TEMPLATE.md`) and the `tddb` rules of
  `scripts/check_measurements.py`. This checks a Proposed format and ratifies
  nothing.
- **OPEN-T6: pulsed-vs-continuous equivalence** (§2). Tested inside the array by
  the multi-width check; it can reject pulsed/continuous equivalence but cannot
  prove equality with true DC stress. The only planned DC venue is the probed
  structures of `docs/breakdown-vbd-sources.md` §5, not the array and not the
  Run 3 instances (§7). Width codes, read cadences and the cell split are the
  operator's call.
- **OPEN-T7: read cadence *k*.** Levels of `read_every_k` and the bound on *k*
  relative to the shortest expected `N` (§2). Unset.
- **OPEN-T8: common-parameter check across strata.** Likelihood-ratio test of
  stratum-specific against common slope/acceleration, and its power at the §3
  cell counts (not computed here); decides whether a shared-parameter fit may be
  reported where strata differ in sizing (§3).
- **OPEN-T9: restate §3 at the demo-size array.** Needs the demo array's cells per
  sub-combination from `spec/run3-demo-variant.md` (#595); §3a gives the
  arithmetic only.
- **OPEN-T10: access-path contribution.** Whether the read-1 event can be
  attributed to the oxide rather than the series device (§2); only the sizing
  contrast is available in the array.
- **OPEN-T11: temperature.** The plan has one recorded `temp` per record and no
  temperature axis (§2); the temperature set is an operator decision tied to
  OPEN-R1 of the ratified measurement matrix.
- **OPEN-T12: voltage error.** `sigma_V` at the oxide per stratum (§4); needed
  to bound the slope attenuation.
- **OPEN-T13: the neighbour-condition soak's bias mode (#927).** A program
  request that selects a word and no bit, so the plate rises with every access
  device off (§5.1), or an equivalent test structure. Whether the control
  (#932) provides it is unset.

## References

- `spec/split-axis-plan.md`, `spec/measurement-matrix.md` (ratified; unchanged).
- `spec/run3-bench-plan.md` §8, §10; `spec/architecture.md` §5.
- `docs/breakdown-oxide-model.md`, `docs/breakdown-vbd-sources.md` §4-§5.
- `scripts/tddb_ci_width.py` (reproduces every interval in §4-§6).

## Decision requested

Choose option S, M, L or D and the candidates for any TDDB block (§3).
For OPEN-T1 through OPEN-T13 (§9), specify which settings to adopt and which
items need pilot data, layout details or follow-up work. Confirm whether Run 3
should keep the ramp as its only stimulus (§7).
