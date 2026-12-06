# Decision Record (PROPOSED): Program-Voltage Pad and Protection Approach, Run 3 Test Chip

**Status**: PROPOSED for operator ratification. Relaxes and amends nothing in
`spec/program-voltage-decision.md` (off-die `VPP` through a dedicated pad stays
as ratified), `spec/supply-domains-decision.md`, `spec/cell-candidates.md` or
any other ratified record. It fills the gap `spec/program-voltage-decision.md`
left: what pad and protection makes the `VPP` pad survive, and keeps an
unprogrammed neighbour intact.
**Date**: 2026-10-29

**Revision 2026-12-06 (#797).** Adds the section "A `dw2ps` diode on the
shared-die `VPP` pad": the same check re-run where one `VPP` pad feeds the
committed program leg. Nothing above it changes.
**Scope**: Issue #210, part of #203. The pad / protection path of the 36 private
plate (`PL`) pads reserved as "HV" in `spec/run3-test-chip-floorplan.md`. Not in
scope: cell layouts (#207), floorplan (#206), on-die `VPP` generation (ratified
off-die). Antifuse physics and program-circuit content only.

**Conditionality.** Every number is CONDITIONAL ON THE ASSUMED breakdown
parameters (`design/breakdown/breakdown_params.spice`: V_bd = 8.0 / 15.2 / 7.9 V
for Candidates 1 / 2 / 3). The filament is a threshold switch, not the
stochastic model; the benches rate a path, they make **no yield claim**. Source,
cable, coupling, access and filament values are placeholders, listed in
`sim/hv-pad-protection/README.md`. Candidates are never merged below.

## Answer (proposed)

1. **Pad: a bare bond pad per `PL`, wired straight to the instance's plate, on
   no shared rail.** No standard pad cell, no clamp to `DVDD`/`DVSS`, and no
   on-die series element between pad and plate.
2. **Current limiting is off-die**: a series resistor at the bench socket plus
   the source's current compliance (the bench plan's OPEN-B1). It is the
   program current-limiting element of `spec/architecture.md` §2 for this
   chip, which has no on-die mux path to host the on-die ballast.
3. **Neighbour protection is bench policy (b)**: unselected `PL` pads are driven
   to 0 V, not left high-impedance. Both policies are within rating; (b) has
   3 to 4.5x less stress on the neighbour (table below).
4. **Constraints this places on the plate node** (for #207 and the bench plan,
   not decided here): see "Plate-node junction" below.
5. **ESD**: a bare pad has no on-die ESD structure. That is accepted for this
   private characterization die and handled by bench discipline; the open PDK
   cannot demonstrate any high-voltage ESD protection (see "What is not
   demonstrated").

**Principal dependency (OPEN, operator / shuttle offering).** The slot template
page says "The IO ring contains the pad cells" and says nothing on whether a
slot's pad cell can be omitted or bypassed, on pad voltage, or on ESD (read
2026-10-29, `https://mith.ro/gf180mcu-project-template/`). The answer above
requires that the `PL` route can reach a bond pad that has **no** pad-cell
diodes on it. If the ring's pad cells are fixed and every `PL` must go through
one, then the "standard pad" result below applies and no program voltage above
about 6.5 V can reach a cell on this chip. That is the "no approach is
demonstrable" outcome of this issue's fourth criterion for that case.

## Rated limits of each device in the path (from the PDK files)

| Device / structure | Limit | Source |
|---|---|---|
| Standard pad cell, `gf180mcu_fd_io__asig_5p0` | characterised to the 5.50 V corner; clamp `D3` pad-to-`DVDD` is `diode_pd2nw_06v0`, `D2` is `diode_nd2ps_06v0` to `DVSS` | `libs.ref/gf180mcu_fd_io/lib/*_5v50.lib`; `spice/gf180mcu_fd_io.spice` (cell netlist, copied verbatim into `design/hv-pad/hv_pad_path.spice`). `bi_t` / `bi_24t` carry the same `pfet_06v0_dss` / `nfet_06v0_dss` drain junctions to `DVDD` / `DVSS` |
| `ppolyf_u_2k_6p0` (on-die ballast alternative) | "6.0V area" is an area designation; voltage rating **OPEN** (field-oxide limit not stated anywhere) | `sm141064.ngspice` line 78; `spec/leg-design-record.md` §3 |
| Junction n+/p-substrate, `diode_nd2ps_06v0` | `bv` = 11 V | `sm141064.ngspice` `.model diode_nd2ps_06v0` |
| Junction n-well/p-substrate, `diode_nw2ps_06v0` | `bv` = 14 V | same, `.model diode_nw2ps_06v0` |
| Junction deep n-well/p-substrate, `diode_dw2ps` | `bv` = 30.48 V | same, `.model diode_dw2ps` |
| Junction p+/n-well, `diode_pd2nw_06v0` | `bv` = 10.5 V | same, `.model diode_pd2nw_06v0` |
| Cell capacitor oxide | the intended breakdown; the no-disturb limit for a neighbour is the rated 3.3 V (Candidates 1, 3) / 6.0 V (Candidate 2) | `spec/cell-candidates.md` |
| Bond pad, metal route | no device; no rating in the PDK models | n/a |

The junction `bv` branch does not scale with area in these models (checked
2026-10-29: a 1 um^2 `nd2ps` diode conducts 0.4 mA at 12 V, none at 11 V), so
the knee voltages above are the model's, not a layout-area prediction.

## Evidence

All under `sim/hv-pad-protection/` (README there). Each bench is 45 corners:
3 process (typical, ff, ss) x 3 temperatures (-40, 27, 125 C) x 5 pad levels
(0.5, 0.95, 1.05, 1.10 x V_bd and 17.6 V = 16 V + 10 % bench overshoot), run
with `klt sim` on the batch fleet; 45/45 corners converged on every bench.
Records (artifact manifests under `manifests/artifacts/`):

| Candidate | Records |
|---|---|
| 1 / Region I | `20261029-070350-2431fbc` (all benches); `20261029-073858-f2a1299` (re-run: `astd_f` and `jn_*`, rule corrected) |
| 2 / Region II | `20261029-070354-2431fbc`; `20261029-074603-f2a1299` |
| 3 / Region III | `20261029-070358-2431fbc`; `20261029-075207-f2a1299` |

The first records' `astd_f` and `jn_*` tables carry `rail-injection` /
`junction-conducts` flags from the start-up and edge-charging peak currents; the
re-run records judge the late-hold current (append-only: the first records stay,
the re-run supersedes their `astd_f` / `jn_*` verdicts). Numbers below are the
worst corner within one level.

### Rejected A: standard pad cell on the plate (`astd_f`)

| Candidate | Level | Cell sees (max) | Programmed | Into `DVDD` / `DVSS` (hold) | Pad over 5.5 V |
|---|---|---|---|---|---|
| 1 (V_bd 8.0) | 7.6 V / 8.4 V / 17.6 V | 6.44 / 6.46 / 6.57 V | 0/9 at every level >= 8.4 V | 14 mA / 22 mA / 112 mA into `DVDD` | 9/9 corners |
| 2 (V_bd 15.2) | 14.44 V / 15.96 V / 17.6 V | 6.54 / 6.56 / 6.57 V | 0/9 | 81 / 96 / 112 mA into `DVDD` | 9/9 |
| 3 (V_bd 7.9, negative) | -7.5 V / -8.29 V / -17.6 V | 1.01 / 1.02 / 1.07 V | 0/9 | 67 / 75 / 168 mA into `DVSS` | n/a (pad is pulled to about -1 V) |

The cell's own clamp holds the plate at about `DVDD` + 1 V (positive) or one
diode drop below `DVSS` (negative) and dumps the bench current into the rail
shared with the logic and every other pad. No candidate programs. Any
"standard pad plus protection" variant keeps `D2`/`D3` on the pad, so it is
covered by this result; raising `DVDD` to the program voltage is excluded by
the 5.5 V rating of everything else on that rail.

### Rejected B: bare pad + on-die `ppolyf_u_2k_6p0` ballast (`c1_f`)

The cell is programmed at every level >= 1.05 x V_bd. But after breakdown the
resistor carries the pad-to-plate difference: Candidate 2 7.8 / 8.2 / 8.6 V at
15.96 / 16.72 / 17.6 V (above the 6.0 V area designation in 7 to 8 of 9 corners
per level), Candidate 1 and 3 8.6 V at 17.6 V (8/9 corners; 4.3 V at the
intended 8.4 and 8.8 V levels, within the designation). The rating is OPEN, so
Candidate 2's 7.8 to 8.6 V cannot be called in-rating; and it did not reduce
the programmed-filament current materially against `c0_f` (Candidate 2:
1.1 mA with the ballast, 1.5 mA bare, at 15.96 V). An unverifiable device on
the path with little benefit is rejected.

### Chosen: bare pad + off-die series resistor (`cx_f`, `cx_s`)

No device in the path other than the cell. 45/45 converged, **no violation at
any level or corner, fast (100 ns) or slow (100 us) ramp**, all three
candidates: the cell sees the intended voltage (`vox_max` = min(level, V_bd)
within 2 %: Candidate 2 14.4 V at 14.44 V level, 15.1 V at >= 15.96 V), is
unprogrammed at 0.5 and 0.95 x V_bd (0/9) and programmed at >= 1.05 x V_bd
(9/9). After breakdown the plate falls to 7.8 to 9.2 V (Candidates 1, 3) and
15.0 to 15.2 V (Candidate 2) because the 10 kOhm resistor takes the difference;
that resistor is off-die, so its voltage rating is the part's. Its 10 kOhm
value is a placeholder (the bench plan's OPEN-B1).

### Failure case: unprogrammed neighbour (`nbh_f`, `nbh_s`, `nbd_f`)

Selected cell programmed with an unprogrammed cell on the same BL and WL (WL on,
so the neighbour's cell node is held to BL) and 100 fF of plate-route coupling
between them (an estimate). Maximum neighbour oxide voltage over 45 corners and
all 5 levels, against the neighbour's rating:

| Candidate | `nbh_f` (hi-Z, fast) | `nbh_s` (hi-Z, slow) | `nbd_f` (driven 0 V) | Rating | Neighbour programmed |
|---|---|---|---|---|---|
| 1 | 0.76 V | 0.71 V | 0.25 V | 3.3 V | never (<= 7.6e-10 A) |
| 2 | 1.26 V | 1.22 V | 0.28 V | 6.0 V | never (<= 1.3e-9 A) |
| 3 | 0.76 V | 0.71 V | 0.25 V | 3.3 V | never (<= 7.6e-10 A) |

What protects the neighbour is (i) no electrical path between pads on this chip
(no shared rail, no mux, no shared plate) and (ii) the shared access path
holding its cell node at BL while the plate couples only a fraction of the
swing. Both pad policies pass; driven (b) is chosen for the margin and because
a hi-Z pad's stress depends on a coupling capacitance that is an estimate here.

### Plate-node junction (`jn_*`): a constraint on #207, not a pad choice

The stock capacitor macros have no junction, so a junction from the plate to the
substrate or a well was added explicitly, one bench per possibility. Worst
corner within a level:

| Candidate | Junction on the plate | Result at the programming levels |
|---|---|---|
| 1 | `nd2ps` (11 V), `nw2ps` (14 V), `dw2ps` (30.5 V) | plate stays <= 9.2 V; programmed 9/9 at >= 1.05 x V_bd; no violation; late-hold leakage <= 4.4 nA |
| 2 | `nd2ps` | **plate clamped at 12.0 to 12.1 V; 0/9 programmed at every level; 0.3 to 0.6 mA hold current** |
| 2 | `nw2ps` | **clamped at 14.8 to 14.9 V; 0/9 programmed at >= 15.96 V; 0.14 to 0.3 mA** |
| 2 | `dw2ps` | programmed 9/9; no violation; late-hold leakage <= 7.6 nA |
| 3 | `pd2nw` (p+ plate over a well tied at +3.3 V, the #62 bias) | **conducts: programmed only 3/9 at -8.29 V and 6/9 at -8.69 V**; 55 to 93 uA hold current |
| 3 | `nw2ps` (plate on an n-well; negative drive forward-biases it) | **plate held at -1.0 to -1.3 V; 0/9 programmed at every level; 0.3 to 1.6 mA** |

So, as a constraint to carry into #207 and the bench plan: Candidate 2's plate
node must sit on a junction with a knee above the program voltage (here only the
deep n-well, 30.5 V, qualifies); Candidate 3's negatively driven plate must not
be an n-type region over the substrate, and a p+ plate over a well needs the
well tied low enough that tie + program voltage stays under 10.5 V. These
depend on the same plate-isolation question `spec/program-bias-scheme-proposed-decision.md`
left open; this record does not decide it.

Pad leakage with nothing powered (the bare pad has no rail): the late-hold
junction leakage in the table (picoamps to nanoamps in the unprogrammed and
programmed states for the qualifying junctions), at the 0.5 and 0.95 x V_bd levels about 1 to 3 pA.

## A `dw2ps` diode on the shared-die `VPP` pad (revision 2026-12-06, #797)

**Question.** The shared host die's pad decision
([2AMLogic/gf180-ws-run3#14](https://github.com/2AMLogic/gf180-ws-run3/issues/14))
proposes a deep n-well / p-substrate diode (`diode_dw2ps`, modelled `bv`
30.48 V) on the bare `VPP` pad, n side on the pad and p side on the substrate,
to take a negative strike. Is it harmless to programming? **No ESD claim is
made or implied here.** Every number below is CONDITIONAL ON THE ASSUMED
breakdown parameters and the threshold-switch filament, as above.

**Verdict: compatible.** With one `diode_dw2ps` on the bare `VPP` pad, at
either of two sizes, the cell the `VPP` program leg reaches programs exactly as
it does without it in every one of the 45 corners, no device moves past a
limit it was not already past without the diode, and the diode conducts
nothing late in the hold. This check does not drop the diode from `VPP`.

### What was run

Record
[`20261206-080413-7963c3c`](../sim/hv-pad-protection/records/20261206-080413-7963c3c.md)
(`sim/hv-pad-protection/`, run `--shared-die`), from a clean tree on the
batch fleet. Three transient decks differ only in the pad diode, 45 corners
each (3 process x 3 temperatures x the five levels of this record), all
converged; a fourth sweeps the two diodes alone in DC at the nine process and
temperature points. That runner's `--check` re-applies the rules to the
stored reports and renders the record byte for byte.

| Deck | On the bare `VPP` pad |
|---|---|
| `sd_base` | nothing: the paired baseline |
| `sd_dw2ps_a1` | one `diode_dw2ps`, area 1 um^2, perimeter 4 um: the archived `jn_dw2ps_f` size, taken from a cell capacitor |
| `sd_dw2ps_a1k` | one `diode_dw2ps`, area 1024 um^2, perimeter 128 um (a 32 um square; above the 600 um^2 of ESD diode area a stock `asig_5p0` pad cell carries) |
| `sd_dw2ps_dc` | the two diodes alone, reverse-biased, `.dc` 0 to 32 V |

The diode's cathode (deep n-well) is on the pad and its anode on the
substrate, ahead of the leg. The bench front end and its placeholders, the
pulse (1 us start, 100 ns edge, 2 us hold) and the late-hold reading
(`ijn_hold` at t1 + tr + 0.9 tw) are this record's per-plate ones. The leg is
the committed `program_leg`, armed before the level arrives; the array is a
2 x 2 of `array_32x32` around the selected site, each cell its committed
variant at the drawn dimensions, the selected capacitor carrying this record's
threshold filament; the selectors sit under the `ride` drive (`VDDH_I` =
`VDD` + pad, `VDD` 3.3 V).

### The path as placed (populated variants of #779)

Read from each variant's LVS reference under `layout/run3_standalone/variants/`.

| Variant | Candidate | Bit-line bus -> pad | Plate bus -> pad | Word-line rail -> pad | Reached by the `VPP` program leg |
|---|---|---|---|---|---|
| `array_32x32` (primary) | 1 | `BLG_I` -> `BLG_I_MON` -> E16 | `PLG_I` -> E11 | `VDDH_I` -> N8 | **yes**: `BLG_I_MON` is the leg's `BL` |
| `array_32x32` (primary) | 2 | `BLG_II` -> E15 | `PLG_II` -> E14 | `VDDH_II` -> N9 | **no** |
| `array_32x32` (primary) | 3 | `BLG_III` -> E13 | `PLG_III` -> E12 | `VDDH_III` -> N10 | **no** |
| `region_i` (first fallback) | 1 | `BLG_I` -> `BLG_I_MON` -> E16 | `PLG_I` -> E11 | `VDDH_I` -> N8 | **yes** |
| `demo_top` (second fallback) | 1 | `BLG_I` -> `BLG_I_MON` -> E16 | `PLG_I` -> E11 | `VDDH_I` -> N8 | **yes** |

`VPP` is pad N0, and only the pad and `XLEGS.VPP` are on it, in every variant.
Candidates 2 and 3 ride their own bit-line buses, each of which carries only
the array pin and its pad: a diode on `VPP` has no galvanic path to them, so
their programming is unaffected by construction and only Candidate 1 is
simulated. Candidate 1 is bit-line driven, positive, with its plate return at
0 V; Candidate 3's word line is the shifter's inverted output (its access
device is a p-channel one), and the per-plate drive of Candidate 3 above is
not a `VPP` level on this die.

### Paired results

Candidate 1, V_bd 8.0 V. Programmed counts and the cell's readings are the
same in all three decks; the diode columns are the largest magnitude over the
nine corners of the level.

| Level | Programmed: bare, 1 um^2, 1024 um^2 | Cell oxide (max) | Filament current (max) | `ijn_hold`: 1 um^2, 1024 um^2 | `ijn_max`: 1 um^2, 1024 um^2 | State changed / codes added |
|---|---|---|---|---|---|---|
| +4.00 V | 0/9, 0/9, 0/9 | 4.0 V | 4 nA | 0.15 nA, 24 nA | 0.27 uA, 21 uA | none |
| +7.60 V | 0/9, 0/9, 0/9 | 7.6 V | 7.6 nA | 0.11 nA, 24 nA | 0.29 uA, 33 uA | none |
| +8.40 V | 9/9, 9/9, 9/9 | 8.0 V | 0.48 mA | 0.18 nA, 34 nA | 0.40 uA, 40 uA | none |
| +8.80 V | 9/9, 9/9, 9/9 | 8.0 V | 0.48 mA | 0.21 nA, 20 nA | 0.36 uA, 37 uA | none |
| +17.60 V | 9/9, 9/9, 9/9 | 8.0 V | 0.54 mA | 0.32 nA, 77 nA | 0.58 uA, 67 uA | none |

- **Programming**: the cell is unprogrammed at 0.5 and 0.95 x V_bd and
  programmed at 1.05, 1.10 x V_bd and 17.6 V in every corner, with the diode
  as without it, and sees the intended voltage (no `function:` code at any
  level). The committed leg therefore delivers the program voltage under the
  `ride` drive.
- **What the diode moves**: with the 1 um^2 diode no shared reading moves by
  1 % (the largest move is 0.9 %). With the 1024 um^2 diode four do, from
  +7.6 V up, each a maximum over the edge: the leg switch's gate node against
  `VPP` by up to 4.9 % (23 mV on 0.45 V, and 34 mV at most), the selected
  access device's drain-to-source by up to 1.6 % (58 mV on 3.52 V), the
  ballast drop by up to 1.0 % (28 mV at most). The late-hold readings (pad,
  switched line, bit line, cell node, word line, selector rail, filament
  current) agree within 5.1e-6 relative in every corner: the operating point
  does not move.
- **The diode's own current**: the late-hold current is at most 0.32 nA at
  1 um^2 and 77 nA at 1024 um^2, against the 1 uA rule (`junction-conducts`
  in no corner). `ijn_max` is the junction capacitance charging on the edge
  (about 0.24 pF at 1024 um^2), about 0.2 % of the bench current at the edge.
  In DC the model passes `gmin` x V at every pad level: 0.4 to 1.8 pA at
  -40 and 27 C, and at 125 C 1.6 to 3.3 pA at 1 um^2 and 0.44 to 0.60 nA at
  1024 um^2. Its breakdown branch conducts at 31.6 V: 1.1 to 3.5 mA at
  1 um^2, 1.2 to 3.7 A at 1024 um^2. So the transient `ijn_hold` of the large
  diode is its charging tail, not leakage, and the model's DC leakage does not
  grow with area below `bv`.
- **The diode's voltage**: at most 13.7 V of reverse bias (at the 17.6 V
  level, where the program current through the 10 kOhm off-die resistor pulls
  the pad down), against the modelled `bv` of 30.48 V, a figure with no area
  scaling and no ESD data behind it.

### Worst device terminal-pair stress (bare circuit; identical with the diode)

The same worst reading, level and corner in all three decks. Limits as in the
table above: `nfet_06v0` / `pfet_06v0` 6 V.

| Level | Worst pair | Device | Corner | Limit | Status |
|---|---|---|---|---|---|
| +4.00 V | 7.3 V drain-source | selected column shifter's pull-down `XM4` (`VDD` + pad) | typical, 27 C | 6 V | **over** |
| +7.60 V | 10.9 V drain-source | the same | typical, 27 C | 6 V | **over** |
| +8.40 V | 11.3 V drain-source | unselected column shifter's pull-up `XM5` (`VDDH_I`) | ss, 125 C | 6 V | **over** |
| +8.80 V | 11.3 V drain-source | the same | ss, 125 C | 6 V | **over** |
| +17.60 V | 17 V drain-source | selected column shifter's pull-down `XM4` | ss, 125 C | 6 V | **over** |

**These are the bare circuit's own findings, not the diode's**: every rating
code of a diode deck is in the bare deck's same corner. At the programming
levels the `ride` drive puts `VDD` + pad, 11.3 V, on the selected cell's access
gate and on every pass-gate gate, 8.0 V on the access device's drain and
source junctions, and 8.02 V gate-source on the leg switch: the leg is a 6 V
tier and is overstressed at any `VPP` above 6 V, which
`spec/leg-design-record.md` §1 constraint 3 already states and
`sim/demo-legs-post-layout/` already records. The ballast carries at most
2.79 V there (4.66 V at 17.6 V), inside the 6.0 V area designation, whose
rating is OPEN. The unprogrammed neighbours' capacitors see at most 0.70 V
(same row) and 0.13 V (same column) against 3.3 V. The 17.6 V level is this
record's bench overshoot and lies beyond the 9.85 V bound at the `VPP` pin
(`spec/run3-bench-plan.md` §12).

### Limits of this check

- The `VPP` pad is bare, as the question poses it. The placed variants put an
  `asig_5p0` cell on it; what that cell does to a program level is the
  `astd_f` result above, not this check's.
- The leg is armed before the level arrives and the bench pulses the source.
  With `VPP` held as a level and `PROG_EN` shaping the pulse
  (`spec/run3-bench-plan.md` V1) the pad would see no edge at all, so the
  diode would see less, not more; that sequence is not simulated here.
- The array is a 2 x 2 of 1,024 cells; the other bit-line and plate pass
  gates' off-state loading is not in the decks.
- Only positive `VPP` levels are checked. A negative level on the pad would
  forward-bias the diode, which is its purpose and is not simulated.
- No ESD event is simulated and no ESD claim is made.

## What is not demonstrated

- **ESD.** No ESD event is simulated and the PDK carries no characterised
  high-voltage clamp or ESD data. A stack of the `nd2ps`/`pd2nw` diodes cannot
  stand off 16 V and conduct at 10.5 to 11 V. A bare pad is therefore
  unprotected; this is accepted for a private characterization die, not
  demonstrated safe. The generic tool gap met while rating the path is `2AMLogic/klayout-tools#4592` (no ESD claim is made from it).
- Whether the slot template permits a pad without a pad cell (principal
  dependency above).
- The off-die resistor's value and the source compliance (bench plan OPEN-B1).
- The access device's own terminal pairs (`sim/program-bias-scheme`) and the
  real coupling capacitance (layout).
- Stochastic breakdown: no yield claim here (`sim/programming-yield`).

## Rejected alternatives

| Alternative | Why rejected |
|---|---|
| Standard pad cell on `PL` (with or without added protection) | Cell clamps the plate to about 6.5 V (or -1 V), no candidate programs, injects up to 168 mA into the shared rail |
| Bare pad + on-die `ppolyf_u_2k_6p0` ballast | Rating OPEN and above the 6.0 V area designation after breakdown on Candidate 2; little current benefit |
| `DVDD` raised to the program voltage | Every other device on the rail is rated 5.5 V |
| On-die HV pad with clamp | No characterised device in the PDK; `bv` 10.5 to 11 V diodes conduct inside the program range |
| Hi-Z unselected pads | Passes, but 3 to 4.5x more neighbour stress and depends on an estimated coupling |

## Reconsideration triggers

- The slot template is found to fix the pad cell on every signal pad.
- A `VPP` pad diode other than the two sizes of the #797 section, a `VPP`
  level outside +4.0 to +17.6 V, or a changed program leg: re-run
  `run_experiment.py --shared-die`; do not rescale.
- A measured V_bd differs from the assumed values (re-run, do not rescale).
- #207's layouts fix the plate-node junction.
- A characterised high-voltage ESD structure becomes available in the PDK.
