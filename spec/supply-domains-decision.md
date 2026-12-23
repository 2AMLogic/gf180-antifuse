# Decision Record: Supply-Domain Inventory

**Status**: Ratified as an inventory only — it tabulates supply and return
nets already stated in ratified records; it chooses no voltage and changes no
design. Everything unresolved is carried as a named OPEN ITEM (OI-n) below.
**Date**: 2026-10-09
**Scope**: One table of every supply and return net the block needs: name,
voltage class, which candidate regions it serves, the device rating that
bounds it, bench-supplied vs. on-die, owning partition, and the existing spec
section each row derives from. Also states the domain-crossing rule. It does
**not** draft the `klt erc` supply spec file (that follows once this net list
is ratified and layout exists), and it does **not** relax or reopen
`spec/architecture.md`, `spec/program-voltage-decision.md`,
`spec/split-axis-plan.md`, or `spec/cell-candidates.md`.

## Conventions

- **Regions** are those of `spec/split-axis-plan.md` "Region map": **I** =
  Candidate 1 (`cap_nmos_03v3` + `nfet_06v0`), **II** = Candidate 2
  (`cap_nmos_06v0` + `nfet_10v0_asym`), **III** = Candidate 3
  (`cap_pmos_03v3` + `pfet_06v0`). No row below averages across regions; where
  regions differ they get separate rows or separate cells in the row.
- **Device rating** is the rating stated in `spec/cell-candidates.md`
  ("Verified access/isolation (series-device) candidates" and "Candidates").
  A rating bounds what a net may carry; it is not a chosen voltage.
- **Bench / on-die** follows `spec/program-voltage-decision.md` "Answer":
  `VPP` generation is off-die (bench, dedicated pad); switching and routing
  are on-die. That record says nothing about the other supplies, so for them
  the column says "not decided" rather than inferring.
- **Partition** (digital / analog) is classified here from the block roles in
  `spec/architecture.md`: the logic-voltage decode, control logic and SPI slave
  (§1.1, §5) are digital; the high-voltage pass-gates, level shifters, program
  path, cell array and sense path (§1–§4) are analog. The level shifters are
  listed as analog (thick-oxide, program-rail referenced) with the partition
  boundary at their logic-side inputs. See OI-9: no earlier record defines
  this split, so it is this record's classification.
- Voltages are never asserted. "Voltage class" means the class named in the
  cited text, or "unresolved".

## Supply and return nets

| # | Net | Voltage class | Regions served | Bounding device rating | Bench / on-die | Partition | Derives from |
|---|---|---|---|---|---|---|---|
| 1 | Logic rail (`VDD_LOGIC`, placeholder name) | 3.3 V-class, stated as an assumption ("assumed 3.3 V-class") | I, II, III (global decode and SPI are not region-specific) | Rating of the `gf180mcu_fd_sc_mcu7t5v0` standard cells and `gf180mcu_fd_io` pads is not stated in `spec/cell-candidates.md`; see OI-1 | Not decided by `spec/program-voltage-decision.md` (OI-2) | digital | `spec/architecture.md` §1.1 (global decode, "never at the programming voltage"), §5 "Physical/protocol layer" |
| 2 | Logic ground / return (`VSS_LOGIC`, placeholder name) | 0 V reference of the logic rail | I, II, III | As row 1 | Not decided (OI-2) | digital | `spec/architecture.md` §1.1, §5; relationship to rows 12 and 13 is OI-6 |
| 3 | `VPP`, Region I program rail | Unresolved. Thin-oxide regime, "expected to be several times the 3.3 V rated voltage", "not asserted here as a specific number" | I | `nfet_06v0`, 6.0 V (access and pass-gate); `ppolyf_u_2k_6p0` ballast, 6.0 V-class by naming convention only (OI-5) | Generation off-die (bench pad); switching on-die | analog | `spec/program-voltage-decision.md` "Answer" and Evidence 1; `spec/cell-candidates.md` Candidate 1; `spec/architecture.md` §1.2, §2 |
| 4 | `VPP`, Region II program rail | Unresolved. Thick-oxide regime, "materially higher than Candidate 1", "not a fixed multiple asserted here" | II | `nfet_10v0_asym`, 10 V (access); pass-gate stage `nfet_10v0_asym`-class; ballast `ppolyf_u_2k_6p0` unverified at this level (OI-5) | Generation off-die (bench pad); switching on-die | analog | `spec/program-voltage-decision.md` "Answer" and Evidence 1; `spec/cell-candidates.md` Candidate 2; `spec/architecture.md` §1.1, §2 |
| 5 | `VPP`, Region III program rail | Unresolved. Thin-oxide regime, "same expected regime as Candidate 1", not asserted | III | `pfet_06v0`, 6.0 V (access and pass-gate) | Generation off-die (bench pad); switching on-die | analog | `spec/program-voltage-decision.md` Evidence 1; `spec/cell-candidates.md` Candidate 3; `spec/architecture.md` §1.1 |
| 6 | Level-shifter high-side rail, 6 V tier | Follows the served region's program rail during a program operation; a fixed logic-compatible "fully on" bias during read (value unresolved, OI-7) | I, III | `nfet_06v0` / `pfet_06v0`, 6.0 V | Switching on-die; source rails are rows 3, 5 and the read bias | analog | `spec/architecture.md` §1.1 "Level shifters" |
| 7 | Level-shifter high-side rail, Region II tier | Unresolved. `spec/architecture.md` §1.1 spells out only the 6 V tier; Region II's tier is OI-4 | II | Not stated for the shifter itself. The 10 V pair `nfet_10v0_asym` / `pfet_10v0_asym` is the family named in `spec/program-voltage-decision.md` "Answer" | Switching on-die | analog | `spec/architecture.md` §1.1; `spec/program-voltage-decision.md` "Answer" |
| 8 | Pass-gate gate-drive levels (selected ON level, defined OFF level), per region | Unresolved. Selected ON is a controlled overdrive during program (§2 item 2); OFF must be an actively driven defined level (§3 item 1); neither value is stated | I, II, III separately (pass-gate family is per region) | Region I and III: 6.0 V (`nfet_06v0` / `pfet_06v0`). Region II: 10 V (`nfet_10v0_asym`) | On-die (level shifter output) | analog | `spec/architecture.md` §1.1, §2 item 2, §3 item 1 |
| 9 | Access-device gate bias for active compliance limit (`GATE_BIAS`, placeholder name) | Unresolved; "controlled overdrive" toward saturation, tunable | I, II, III separately | Region I and III: 6.0 V. Region II: 10 V | Not decided (OI-8) | analog | `spec/architecture.md` §2 item 2 |
| 10 | Read bias (`VREAD`, placeholder name) | Unresolved; "fixed, sub-disturb read voltage", "a separate, smaller value than `VPP`" | I, II, III | Below each region's access and capacitor rating by definition; value left to `sim/` and `measurements/` | Not decided (OI-8) | analog | `spec/architecture.md` §4 "Electrical basis" |
| 11 | Sense-amplifier supply and `I_ref` bias | Unresolved; not stated in any record | I, II, III | Not stated | Not decided (OI-8) | analog | `spec/architecture.md` §1.2 (READ leg), §4 |
| 12 | `PL` plate-line program return | Return net; its level during program and read is not stated. Which array rail it ties to is "deferred with the rest of the array" | I, II, III separately: `PL` is a cell port in every candidate | Capacitor and access ratings of the served region (see rows 3 to 5 and 17) | Not decided: the return may be a tie or an on-die switched leg (OI-6) | analog | `design/README.md` "Cell interface" and the sentence following it; `spec/architecture.md` §2 item 1 (return-side leg) |
| 13 | Analog ground reference (`VSS_ANALOG`, placeholder name) | 0 V reference for rows 3 to 12 | I, II, III | As rows 3 to 5 | Not decided (OI-6) | analog | `spec/architecture.md` §2 item 1 ("ground return"); whether it is separate from row 2 is OI-6 |
| 14 | `VB` access-device bulk tie, Regions I and II | p-substrate tie | I, II | `nfet_06v0` 6.0 V (I); `nfet_10v0_asym` 10 V (II) | On-die | analog | `design/README.md` "Cell interface" (`VB`) |
| 15 | `VB` access-device bulk tie, Region III | n-well tie | III | `pfet_06v0`, 6.0 V | On-die | analog | `design/README.md` "Cell interface" (`VB`) |
| 16 | Pass-gate and level-shifter bulk / well ties | Unresolved | I, II, III separately | Same families as rows 6 to 8 | On-die | analog | `spec/architecture.md` §1.1; no record assigns these (OI-3) |
| 17 | Capacitor body / well tie | The capacitor's second terminal is the plate `PL` (row 12) per the cell port list; no separate tie net is defined | I, II, III | `cap_nmos_03v3` (I), `cap_nmos_06v0` (II), `cap_pmos_03v3` (III): rated oxide flavors per `spec/cell-candidates.md`; the `_b` body-tap variants are not in the ratified set | On-die | analog | `design/README.md` "Cell interface" (`PL`); `spec/cell-candidates.md` open question on `_b` variants |

Rows 3 to 5 are logical program rails, one per region, because the ratings
and expected regimes differ per region (`spec/cell-candidates.md`,
`spec/split-axis-plan.md` "Oxide flavor"). They are not asserted to be three
physical nets; see the next section.

## `VPP`: what is already required, and what is unresolved

**Already required by ratified text**

1. `VPP` is bench-supplied through a dedicated program-voltage pad, and
   nothing on-die generates or regulates it (`spec/program-voltage-decision.md`
   "Answer").
2. The program pulse voltage is a split axis, with a nominal center point that
   differs per region and a voltage sweep inside each region
   (`spec/split-axis-plan.md` "Program pulse voltage/width", fourth bullet of
   the list). Programming voltage is set by whatever supplies `VPP`, not by a
   register (`spec/architecture.md` §5, `PULSE_WIDTH`).
3. The level shifters reference "that region's programming-voltage rail"
   during a program operation (`spec/architecture.md` §1.1), and the rail
   must stay within the rating of the devices that see it (rows 3 to 5).

**Not required by ratified text**

A programming-condition split alone does not require distinct physical `VPP`
rails. The pulse recipe is applied through the SPI program path at test time
with identical hardware (`spec/split-axis-plan.md`, same section), one cell is
programmed per operation (`spec/architecture.md` §5 program sequence), and a
bench supply can be re-set between operations. Whether the three logical
rails of rows 3 to 5 are one pad, one pad per region, or something else is
unresolved (OI-3). One consequence is recorded so it is not lost: if the rails
share a physical net, that net is bounded by the lowest-rated device
connected to it, and unselected-region devices on the net see whatever
voltage a Region II operation sets (derived from the ratings in
`spec/cell-candidates.md`; it is a constraint on OI-3, not a decision).

## Domain-crossing rule

The SPI and logic domain (rows 1 and 2) is electrically isolated from the
programming rail by the level shifters of `spec/architecture.md` §1.1 and
never sees the programming voltage directly (`spec/architecture.md` §5,
"Physical/protocol layer"). Concretely:

1. The only permitted path from the logic domain to the program-voltage
   domain (rows 3 to 8) is through a level shifter. No pad, register or
   decode output in the logic domain connects to `VPP` or to a net carried at
   a program-rail level.
2. `VPP` is not routed to any `gf180mcu_fd_io` SPI pad. The program-voltage
   pad is a separate, dedicated pad (`spec/program-voltage-decision.md`
   "Answer").
3. The sense path (rows 10 and 11), including the sense amplifier, must
   never be exposed to a program-voltage transient. An accepted
   `READ_STROBE` sets `RD_BUSY`. The controller drives
   `READ_EN = RD_BUSY AND NOT(PROG_ARM OR PROG_EN)`, holding the read
   switch off throughout ARM, pump wait and the program pulse
   ([architecture §1.2](architecture.md#12-shared-bit-line-mutually-exclusive-programread-legs)).
   The switch's source is wired directly to the bit line and still sees
   the program transient while the channel is off. Physical verification
   of sense-amplifier protection at the proposed pad bias remains open
   under [OI-11](#oi-11).
4. Every row and column decoder output is actively driven at all times,
   never high-impedance (`spec/architecture.md` §3 item 1).

## OPEN ITEMS

None of these has a value asserted in this record. Each needs a measurement,
a PDK document, or a `design/` / layout decision, and each is a place a later
`klt erc` spec must not guess.

- **OI-1 Logic-domain device rating.** The rating of
  `gf180mcu_fd_sc_mcu7t5v0` and `gf180mcu_fd_io` cells against the assumed
  3.3 V-class rail is not stated in `spec/cell-candidates.md` and has not been
  checked. The logic rail's class is itself an assumption in
  `spec/architecture.md` §1.1 and §5.
- **OI-2 Logic rail sourcing.** `spec/program-voltage-decision.md` covers
  `VPP` only; whether the logic rail and ground are bench-supplied pads is
  not recorded.
- **OI-3 `VPP` rail topology and well ties.** Whether rows 3 to 5 are one
  physical net, one per region, or otherwise; the pad count; and the well and
  bulk tie assignments of row 16.
- **OI-4 Region II level-shifter tier.** `spec/architecture.md` §1.1 names
  the 6 V-tier shifter only. The device family and rail of the Region II
  shifter are not specified.
- **OI-5 Ballast resistor rating.** The `_6p0` reading of
  `ppolyf_u_2k_6p0` as a 6.0 V-class rating is inferred from naming
  convention and unconfirmed (`spec/architecture.md` "Open questions carried
  forward"); it must be verified before the resistor sits on a Region II
  program path.
- **OI-6 Return and ground topology.** Which array rail `PL` ties to
  (deferred in `design/README.md`), whether the return leg is a tie or an
  on-die pass-gate path (`spec/architecture.md` §2 item 1 leaves placement to
  `design/`), whether Candidate 3's `PL` polarity differs, and whether
  `VSS_LOGIC` and `VSS_ANALOG` are one net.
- **OI-7 Read-time level-shifter bias.** The "fixed logic-compatible fully-on
  bias" of `spec/architecture.md` §1.1 has no stated value or source.
- **OI-8 Analog bias nets.** Value and source (bench or on-die) of
  `GATE_BIAS`, `VREAD`, the sense-amplifier supply and `I_ref`. The latter two
  are bounded by `I_sneak_max` and `I_prog_min`, which are `sim/` and
  `measurements/` deliverables (`spec/architecture.md` §4).
- **OI-9 Partition assignment.** The digital/analog classification in this
  record's Conventions section is not defined by an earlier record and should
  be confirmed against the signoff partition definitions before the net list
  is relied on.
- **OI-10 Actual program voltages.** Gate-oxide breakdown voltages for the
  3.3 V and 6.0 V flavors are unknown until measured
  (`spec/cell-candidates.md` open questions; `spec/program-voltage-decision.md`
  "Reconsideration triggers"). Rows 3 to 5 carry no number until then, and
  this record is to be revisited when they exist.
- <a name="oi-11"></a>**OI-11 Leg oxide stress and sense-path coupling.**
  Qualify the terminal stresses of the read leg and of the program leg's
  switch and shifters, the transient at the sense-amplifier input and silicon
  lifetime at the proposed 9.60 V `VPP` pad bias across the operating
  corners. The extracted
  program transient with a 6.0 V pad reached a peak gate-to-source voltage
  magnitude of 6.415 V on each of the five read-switch fingers
  (`rsw_gs_f0` through `rsw_gs_f4`), above the campaign's 6.0 V design limit,
  and 6.414 V source-to-bulk on each finger (`rsw_sb_f0` through `rsw_sb_f4`,
  a junction stress rather than an oxide stress), also over 6 V.
  The two extracted programming transients, `ext_vpp9p6_ride_b1m_vbd9`
  (`ride`) and `ext_vpp9p6_vdd_b1m_vbd9` (`vdd`), both use an external
  9.60 V DC supply at `VPP` and include both legs. The `vdd` bench holds the
  selector rail `VDDH_I` at `VDD`, selects row 1 and column 1, and pulses
  `PROG_EN` with a 1.5 µs flat top. The cell does not break down (`st_end` 0.00).
  Across the five sentinel corners of **both** cases, the worst peaks are 10.4367 V
  gate-to-source on the 6 V read switch (`release`, `vdd`; its `ride` worst is
  10.3591 V at `low_line`) and 4.0267 V drain-to-bulk on the `XMCL`
  clamp (`high_hot`, `ride`). The clamp exceeds the campaign's 3.3 V
  comparison limit. Its reverse drain-junction rating still needs
  qualification. The program switch and two of the four level
  shifters (`XMLSP1`, `XMLSP2`) exceed the same 6.0 V limit by more than the
  read switch does; the other two shifters exceed their rating but have lower
  peaks than the read switch, `XMLSN1` by 1.5 mV and `XMLSN2` by 0.4 V (peaks
  in the table below). Qualification still requires the sense-input
  waveform and lifetime evidence.

  *Model provenance.* The 6.0 V result above and the 9.60 V peaks and
  derived oxide ceilings below use the pre-1 nm extraction (`91e923af…`).
  The [1 nm replay](../sim/demo-pump-integration/records/pump-integration.json)
  on extraction `23cfc2f2…` measured 10.6472 V gate-to-drain on the
  program switch (`high_cold`, `ride`), above the 6.0 V limit. The
  scenario ceilings below apply to the pre-migration layout.

  The archived batch record names `gf180mcuD`. The
  revision used by those jobs is unverified. The
  [40-unit ngspice 47 archive](../sim/demo-pump-integration/records/pre-1nm-91e923af.json)
  supplies the numerical claims in this item. Its extracted analog and pump
  netlist hashes match the inputs. A
  [separate pinned ngspice 47 replay](../verification/oi-11-ext-vpp-replay.md) of both 9.60 V
  cases at all five sentinel corners matches all 1,800 signed leg terminal
  extrema and the three selected access-device maxima used below at the
  recorded precision. The replay checks the installed `gf180mcuD`
  revision against the [repository pin](pdk-pin-decision.md).

  This item is the single source for those leg-stress figures: the 6.0 V
  pad read-switch voltages above, the 9.60 V per-device peaks and the
  oxide-stress ceilings derived from them. `spec/architecture.md` §1.2 and
  `spec/run3-bench-plan.md` §12 cite this item instead of repeating the
  numbers (tightened 2026-12-07 from a read-switch-only bound on the
  operator's ratification of PR #796; #857).

  *6 V gate oxide: full-area field scenarios.* The 6.0 V device rating
  still applies. Qualifying the proposed 9.60 V pad bias requires a
  calibrated per-device assessment of oxide damage over the full bias
  history of a die, including program pulses, retries and pump waits.
  The table models each device's worst peak from the two 9.60 V cases as a
  constant voltage across its full drawn gate area. During the controller's
  pump wait, `prog_en` and the row and column selects stay low (bench plan §12).
  The bench records terminal-voltage extrema over the whole transient.
  Field histories during programming and pump wait remain open for
  qualification. The shortest scenario lifetime is for the program switch
  `XMSW`, at 10.6518 V gate-to-drain, with a common-thickness reference ceiling of about 0.020 s (0.0028 s
  in the per-corner sweep, below); the read switch is next, at
  0.086 s and 0.0034 s, 4.2 and 1.23 times `XMSW`'s (pre-migration
  extraction: the ratios and this device ranking are not recomputed on the 1 nm extraction). Each ceiling is a
  per-instance 1e-6 quantile; the roll-up of that quantile to a die-level
  probability over the number of instances of each device is not computed
  here, and the bound is not a die-level yield claim. The
  E-model these ceilings come from is **assumed** until gf180-specific TDDB
  data exists (`design/breakdown/breakdown_params.spice`: `bd_ebd` 10 MV/cm
  at `bd_tref` 1 µs, `bd_gam` 6.9e-8 m/V, about 3 decades per MV/cm, Weibull
  `bd_beta` 1.5; none is a gf180 number). The median time to breakdown is
  `t50 = bd_tref × exp(−bd_gam × (E − bd_ebd))` with `E` the peak across
  the 15.2 nm oxide of the 6 V flavor (`c2_bd_tox`). The quantile carries the
  oxide-area term of this repo's breakdown model
  ([`docs/breakdown-oxide-model.md`](../docs/breakdown-oxide-model.md) §1,
  `scripts/breakdown_oxide_model.py`, `quantile_factor`): the per-instance
  1e-6 quantile of a device of gate area `A` is
  `t50 × (ln(1/(1 − 1e-6)) / ln 2 × A0/A)^(1/bd_beta)`, with `A0` = 1 µm²,
  **an assumed reference area**: it is the cell-capacitor default of the
  breakdown model (§2 of that note), not an area at which `bd_ebd` was
  characterized (nothing here is a gf180 measurement). At `A0` that factor is `1.277e-4`; for a
  device of area `A` it is `1.277e-4 × (A0/A)^(2/3)` at `bd_beta` 1.5. The
  area `A` is the drawn gate area `W × L` (one finger, `nf=1`, from
  `program_leg.spice` and `read_leg.spice`; overlap and edge area are not
  modelled): `XMSW` of the program leg 20 µm × 0.7 µm = 14 µm² (factor 0.172),
  `XMLSP1`/`XMLSP2` 0.5 × 0.7 = 0.35 µm² (2.01), `XMLSN1`/`XMLSN2`
  2 × 0.7 = 1.4 µm² (0.799) and the read switch 10 × 0.7 = 7 µm² (0.273).
  For `XMSW`, 10.6518 V across 15.2 nm is 7.008 MV/cm, so
  `t50 = 1 µs × exp(20.65) = 926 s`; the per-instance 1e-6 ceiling at `A0`
  is `1.277e-4 × 926 s = 0.118 s` and at its 14 µm² it is
  `0.118 s × 0.172 = 0.0204 s`. The field is 0.142 MV/cm above the read
  switch's 6.866 MV/cm (10.4367 V), 0.42 decades and a factor of 2.7 in
  `t50` under the model (read switch `t50` 2.46e3 s); with each device's own
  area the read switch's ceiling is 0.0858 s (0.314 s at `A0`), a factor of 4.2
  above `XMSW`'s. The two most stressed shifters (`XMLSP2`, `XMLSP1`) lie
  between the two in field and `t50`; with their areas they (0.588 s and
  0.604 s) fall above the read switch's ceiling, as do `XMLSN1` (0.253 s, a
  field 1.5 mV below the read switch's) and `XMLSN2`, which is the least
  stressed and has the longest ceiling (1.54 s).
  One full-width A2 pulse is about 1/6.2 of the binding reference ceiling at
  20 MHz (3.28 ms) and about 1/6.0 at the 52 ns clock of
  `spec/time-to-breakdown-decision.md` §7.4 (3.41 ms). Against the
  per-corner figure below (0.00279 s) the programmed width is 1.17 times the
  ceiling at 20 MHz and 1.22 times at 52 ns, if the entire pulse holds
  10.6518 V across the modeled gate area. The netlist connects `XMSW`'s drain to
  `RB_TOP`, its gate to `PG`, and its source and bulk to `VPP`
  (`design/netlists/program_leg.spice`); in the `ride/high_cold` transient
  finger 4 records -9.60775 V and +10.6518 V gate-to-drain, extrema of one
  run, so the voltage trajectory and the time spent above rating are
  unknown. Under the same model at 14.6 nm and 14 µm², a constant 9.60 V
  **across the oxide** gives a 402 ms lifetime. A 3.28 ms pulse at that field
  uses about 0.82% of the modeled lifetime even though the entire pulse is
  above rating. For a die 0.4 nm thinner, the constant-peak scenario ceiling
  is 0.000676 s, so sustaining 10.6518 V for a full pulse gives ratios of
  4.85 (20 MHz) to 5.04 (52 ns).
  For each 6 V device, qualification must capture or bound the oxide field
  over the exposed area through pulses, retries and waits, and integrate a
  calibrated field-dependent damage rate over that history or justify a
  conservative damage bound covering it. Record time above 6.0 V for the
  device-rating check. The constant-field lifetimes alone establish no retry
  count.

  *Common-thickness reference, not a campaign limit.* The ceilings above hold
  one 15.2 nm oxide for every device and corner, the typical NFET value
  (`c2_bd_tox`). The PFETs (`XMSW` program switch, `XMLSP1`, `XMLSP2`) are
  15.6 nm devices (`toxe` 1.56e-8 m), and the PDK's MOS corners move the effective thickness of
  both polarities (`pfet_06v0_dtox` of -1 nm at `ff` and +1 nm at `ss`;
  `nfet_06v0_tox` of -1 nm at `ff` and +1 nm at `ss`; the skewed `sf` corner,
which is the `high_hot` sentinel, sets `pfet_06v0_dtox` -0.67 nm and
`nfet_06v0_tox` +0.75 nm, and `fs` the opposite signs, +0.67 and -0.75 nm). The fast corner
  (`high_cold`, `ff`) is also where `XMSW` peaks. There its effective
  thickness is 14.6 nm, the field is 7.296 MV/cm rather than 7.008, and the
  same model gives 16.2 ms rather than 118 ms at `A0`, a factor of 7.3 that
  the area term leaves unchanged (0.0204 s becomes 0.00279 s at 14 µm²).
  Recomputing every device at each of the five sentinel corners with that
  corner's own effective thickness and its own area (same peaks, same
  E-model, still an estimate) gives the shortest ceilings in the last column
  of the table, in table order 0.00279, 0.201, 0.207, 0.0202 and 0.180 s for
  the five gate-to-drain rows, and 0.00343 s for the read switch's
  gate-to-source pair: six values. Each is the minimum over both 9.60 V cases
  and the five corners. The read
  switch's figure comes from the `vdd` case's `high_cold`
  `leg_mn_rsw_gs_f0` to `_f4` peak of 10.4123 V over the 14.2 nm `ff`
  thickness (15.2 nm less 1.0 nm, `nfet_06v0_tox = -1e-9`), a field of
  7.333 MV/cm and a `t50` of 98.4 s. In the `ride` case the same corner peaks
  at 9.66862 V (ceiling 0.127 s). Across the five `vdd` corners, the magnitude
  of the read switch's most negative gate-to-source voltage in each transient
  ranges from 10.38 V to 10.44 V. At `release`, for example, finger 0 ranges
  from −10.4367 V to −0.585672 V over the run.
  `XMLSN2`'s figure (0.180 s) likewise comes from the `vdd` case's `high_cold`
  peak of 9.8187 V (the `ride` case gives 9.6286 V and 0.453 s). The
  read switch's per-corner ceiling is therefore (pre-migration extraction) 1.23 times `XMSW`'s
  (0.00343 s against 0.00279 s): **the program switch has the shorter modeled
  lifetime in this scenario, and the margin is within the stated model
  uncertainty** (below), so qualification must carry both rows.
  In the same external-pad sweeps the
  read-switch gate-to-bulk magnitude peaks at 3.765 V (`ride/high_hot`),
  while its gate-to-source magnitude peaks at 10.4367 V (`vdd/release`).
  A physical lifetime ranking requires the oxide area exposed to each field
  and the field history over that area. The `rsw_sb`
  junction peak at `high_cold` in the `ride` case (9.66899 V) is within
  0.4 mV of that case's gate-to-source peak, a coincidence and not the source
  of any figure here. The common-thickness 0.0204 s
  (0.118 s at `A0` before the area term; it applies the 15.2 nm NFET thickness to
  the 15.6 nm PFETs, so at `XMSW`'s own nominal thickness the ceiling is 0.0705 s, about 3.5 times
  higher, and the common-thickness figure is the conservative one, the binding order unchanged) stays as the reference arithmetic of
  issue #857. **The campaign limit remains open.** Qualifying a retry budget
  requires a calibrated damage model and a way to identify or bound the
  die's corner. The per-corner column is isothermal and takes, at each corner, that
  corner's own deterministic thickness offsets and its own peak voltage; it
  does not isolate thickness. The PDK's
  statistical thickness spread is not run. In the pinned PDK it is entirely
  global (die-level): `pfet_06v0_tox` and `nfet_06v0_tox` are gated by
  `sw_stat_global` and drawn once per run, with a 0.4 nm per-sigma term
  (`mc_toxe`) shared by both polarities plus independent per-polarity terms
  of 0.10 nm (PFET) and 0.13 nm (NFET). The mismatch library varies only
  `delvto` and `mulu0` per instance and has no local oxide-thickness term. A
  tox Monte Carlo must therefore keep the NFET and PFET thicknesses correlated
  through the shared 0.4 nm draw, which also bears on the `XMSW`-versus-read-switch
  comparison above (a PFET against an NFET, whose independent components are
  only 0.10 and 0.13 nm). A die 0.4 nm
  thinner would take `XMSW` from 0.00279 s to about 0.000676 s under the same
  model, so a tox Monte Carlo is needed before any column is called a bound.
  The assumed E-model caveat above applies to both columns. Its
  `bd_ebd` anchor is assumed, not measured. The breakdown model note
  ([`docs/breakdown-oxide-model.md`](../docs/breakdown-oxide-model.md) §2)
  attaches an *assumed* range of ±2 MV/cm to it, an assumption and not a
  measured or sourced interval. With the committed field-acceleration
  coefficient `bd_gam` = 6.9e-8 m/V, raising it by 1 MV/cm multiplies every
  lifetime by `exp(6.9)` ≈ 992 (about 3 decades), so at fixed oxide field and
  fixed `bd_gam` the assumed ±2 MV/cm moves every lifetime in this section by
  a factor of about 10⁶ (`exp(13.8)` ≈ 9.8e5) in either direction, six
  decades up or down. This is an anchor sensitivity only: the shape and
  thickness terms below widen the spread further, and the physical lifetime
  interval is unknown. That sensitivity is reported on its own and is
  not ranked against the shape or thickness terms. The assumed reference area `A0` is a second uncalibrated term: every
  table entry already includes its device area, so with the model anchor and
  device areas fixed, changing the reference area multiplies each existing
  entry by `(A0_new/A0_old)^(2/3)`. Raising `A0` from 1 to 2 µm² takes
  `XMSW`'s 14 µm² ceiling from 0.02035 s to 0.03231 s, a factor of 1.5874 that
  applies to every row alike; the 0.118 s at `A0` is a different quantity (the
  ceiling of a device of area `A0`), not a sensitivity of the table.

  **Weibull shape, field anchor and thickness have no common probability
  basis for ranking their effects on lifetime.** The ±2 MV/cm anchor excursion
  is an assumed range. The 14.6 nm and 14.2 nm `XMSW` cases compare the fast
  PFET corner with a die 0.4 nm thinner at that corner (one standard deviation
  of the shared thickness term). The Weibull shapes represent alternative
  breakdown mechanisms. These scenarios give conditional lifetime ratios.
  Ranking their contributions to uncertainty would require comparable probability
  intervals or calibrated distributions for the three inputs. The breakdown model note gives a
  defect-limited `bd_beta` of 1.5 and an intrinsic
  `beta_i = 0.4/nm × tox` of 6.08 at 15.2 nm
  ([`docs/breakdown-oxide-model.md`](../docs/breakdown-oxide-model.md) §2).
  Both the quantile factor and the area term scale as `1/bd_beta`; at the same
  `t50` of 926 s, `XMSW`'s ceiling is 0.118 s at `A0` and 0.0204 s at 14 µm²
  for `bd_beta` 1.5, and 101 s and 65.7 s for 6.08, 2.9 and 3.5 decades higher.
  Taking 1.5 is a deliberate choice between the two tabulated shapes: it
  gives the shorter ceilings of the two evaluated here (1.5 and 6.08), and it
  is the shape the repo's model already carries as `bd_beta`. It is not the
  shortest the model allows: the breakdown model note gives the defect-limited
  shape an assumed range of 1 to 2 (§2), and a lower shape shortens the
  ceilings further. At `bd_beta` 1 the same `XMSW` 14 µm² common-thickness
  ceiling is 0.0954 ms against 20.4 ms at 1.5 (about 213 times shorter), and
  the per-corner `high_cold` figure of 0.00279 s becomes 0.0131 ms; the factor
  depends on device area, because the area term scales as `(A0/A)^(1/bd_beta)`.
  The range 1 to 2 is an assumption, not a measured interval. It is not a
  measured shape, and no column here is a bound until it is calibrated. **The model is isothermal.** It has no temperature term
  (§1 of the breakdown model note), so the "corner" column ranks the PDK's
  corners by each corner's own peak voltage and effective oxide thickness
  and is **not a worst-corner claim**:
  `high_cold` is the thinnest-oxide, highest-peak corner, not shown to be the
  shortest lifetime. The corners lie 165 C apart (`high_cold` -40 C to `high_hot` 125 C),
  and a thermally activated breakdown with an activation energy of 0.2 to
  0.7 eV, a range given here only to size the omission, would cost the hot
  corner roughly 2 to 6 decades against the cold one, more than the 1.7
  decades between `XMSW`'s `high_cold` and `high_hot` ceilings (51.9 times:
  10.6518 V over 14.60 nm against 10.0379 V over 14.93 nm, of which 0.48
  decades is thickness and 1.23 decades is peak voltage), so `high_hot` could
  bind instead. The minimum
  of the column is therefore an isothermal per-corner figure until a temperature term
  from gf180 data exists. The gf180mcu design manual allows excursions above
  the DC gate rating only at a lifetime-bounded duty cycle it does not
  number. The constant-field calculations above illustrate the model's
  sensitivity. Qualification of any such duty cycle requires gf180 TDDB
  data and the campaign damage assessment above. This departs from the
  sibling gate-driver block's decisions, which decline the duty-cycle
  allowance and bound overstress by a voltage margin; here the intended
  peak is +77 % of the 6 V-class rating, so qualification needs a
  lifetime-based limit that accounts for both field and duration.

  *Junction qualification.* Across the two external-pad cases, the largest reverse
  drain-to-bulk excursions are −10.0102 V for the program switch
  (`ride/high_cold`), +10.3978 V for `XMLSN1` (`ride/release`), +10.0087 V for
  `XMLSN2` (`ride/low_line`), −9.8498 V for `XMLSP1` (`vdd/low_line`) and
  −9.67396 V for `XMLSP2` (`ride/low_line`). The read switch's reverse
  source-to-bulk peak is +10.4354 V (`vdd/release`), and the clamp's reverse
  drain-to-bulk peak is +4.02673 V (`ride/high_hot`). The −10.229 V
  `XMLSP2` minimum belongs to the separate pump-driven
  `pump_vdd_b1m_vbd9/high_cold` case.
  The forward drain-to-bulk peaks are +0.791784 V for `XMLSP1`
  (`ride/release`), +0.408345 V for `XMLSP2` (`ride/low_line`) and
  +0.131386 V for the program switch (`vdd/high_cold`). The forward polarity
  is negative for NFETs: −0.247106 V drain-to-bulk for `XMLSN1`
  (`vdd/low_line`), −0.0730768 V drain-to-bulk for `XMLSN2`
  (`ride/low_line`) and −0.177569 V source-to-bulk for the read switch
  (`ride/high_cold`). The program switch and the four shifters also have
  forward source-to-bulk excursions of at most 1.31 mV in magnitude.
  The replay lists each signed peak. Voltage extrema establish neither
  injection current nor damage. Qualification requires the applicable
  reverse-voltage limits and separate evidence of forward-injection current
  and duration against the applicable junction limits.

  *Drain stress during conduction.* Across the same two cases and all five
  corners, the largest absolute drain-to-source extrema are 10.0102 V for the
  program switch (`ride/high_cold`), 9.17962 V for the read switch
  (`vdd/release`) and, for the four shifters, 10.3977 V for `XMLSN1`
  (`ride/release`), 10.0086 V for `XMLSN2` (`ride/low_line`), 9.84979 V for
  `XMLSP1` (`vdd/low_line`) and 9.67395 V for `XMLSP2` (`ride/low_line`).
  The read clamp `XMCL` reaches 1.74673 V drain-to-source (`ride/high_hot`).
  The gf180mcu design manual ties hot-carrier degradation to the drain voltage
  and the fraction of time the transistor conducts (§§14.1.2 and 14.1.4.1).
  The recorded extrema alone leave unknown whether those voltages coincide
  with drain current and for how long. **Open for qualification**: correlate
  drain-to-source voltage with drain current and duration for these seven
  devices over the pulse, retry and pump-wait sequence. No hot-carrier
  lifetime is computed here and none of these figures bounds one.

  *Access device, outside the leg table.* The table covers the two legs. The
  selected-row `nfet_06v0` access device sees a higher gate-to-bulk voltage
  than any leg device. At the 9.60 V pad in `ride/high_cold` the archived
  and pinned replay maxima agree at 13.2316 V WL-to-bulk, 7.23235 V WL-to-BL
  and 8.97469 V WL-to-CN. **The 2.19 µs below is
  a full-area, full-gate-to-bulk-voltage scenario**: it applies the model to
  13.23 V across 15.2 nm (8.70 MV/cm, `t50` 7.65 ms) over the whole 0.294 µm²
  extracted access area (nine instances with `L=0.7U W=0.42U` in
  `layout/demo_analog/pex/extracted.spice`, the 0.42 µm width the monitor in
  `sim/demo-legs-post-layout/model.py` selects), about 0.97 µs at `A0`. The
  historical schematic's 0.30 µm width (0.21 µm²,
  `design/netlists/cell_candidate1.spice`) is a separate design assumption and
  would give 2.75 µs; it is not the simulated geometry. The
  WL-to-BL and WL-to-CN maxima are lower, so the field along the channel is
  undetermined and **the physical lifetime ranking of the access device
  against `XMSW` is left open**; it is not shown to be shorter by any number
  of decades. The access-device overstress is that of #775, is not part of
  this item's acceptance bound, and the leg bound above does not say the
  program switch is the most-stressed oxide on the die.

  | 9.60 V leg device (worst over both 9.60 V cases; `ride` unless marked `vdd`) | Terminal pair | Worst peak | Sentinel corner | Modeled field | `t50` | 1e-6 scenario ceiling (15.2 nm, full gate area) | Shortest per-corner scenario ceiling (full gate area, isothermal) |
  |---|---|---|---|---|---|---|---|
  | Program switch `XMSW` (`pfet_06v0`) | gate-to-drain | 10.6518 V | `high_cold` | 7.008 MV/cm | 926 s | **0.0204 s (shortest)** | 0.00279 s (`high_cold`) |
  | PFET shifter `XMLSP2` (`pfet_06v0`) | gate-to-drain | 10.4526 V | `release` | 6.877 MV/cm | 2.29e3 s | 0.588 s | 0.201 s (`high_cold`) |
  | PFET shifter `XMLSP1` (`pfet_06v0`) | gate-to-drain | 10.4468 V | `release` | 6.873 MV/cm | 2.35e3 s | 0.604 s | 0.207 s (`high_cold`) |
  | NMOS shifter `XMLSN1` (`nfet_06v0`) | gate-to-drain | 10.4352 V | `release` | 6.865 MV/cm | 2.48e3 s | 0.253 s | 0.0202 s (`high_cold`) |
  | NMOS shifter `XMLSN2` (`nfet_06v0`) | gate-to-drain | 10.0373 V | `low_line` | 6.603 MV/cm | 1.51e4 s | 1.54 s | 0.180 s (`high_cold`, `vdd`) |
  | Read switch `XMSW` (`nfet_06v0`) | gate-to-source | 10.4367 V (`vdd`) | `release` | 6.866 MV/cm | 2.46e3 s | 0.0858 s | 0.00343 s (`high_cold`, `vdd`) |
  | Read clamp `XMCL` (`nfet_03v3`, 3.3 V-class device) | drain-to-bulk | 4.0267 V | `high_hot` | junction stress | n/a | n/a | n/a |
  [Read-leg netlist](../design/netlists/read_leg.spice)
  · [Program-leg netlist](../design/netlists/program_leg.spice)
  · [Per-finger results](../sim/demo-legs-post-layout/records/20261201-050946-de604aa.md?plain=1#L334-L338)
  · [Extracted 9.60 V results](../sim/demo-pump-integration/records/pre-1nm-91e923af.md#leg-and-cell-terminal-pair-peaks-worst-sentinel-corner-per-bench)
  · [Per-corner voltages](../sim/demo-pump-integration/records/pre-1nm-91e923af.json).

## References

- `spec/architecture.md` §1.1, §1.2, §2, §3, §4, §5 and its open-questions
  list.
- `spec/program-voltage-decision.md` "Answer", "Evidence and Rationale" 1 and
  2, "Reconsideration triggers".
- `spec/split-axis-plan.md` "Region map", "Split-axis mapping" 1 and 4.
- `spec/cell-candidates.md` "Verified access/isolation (series-device)
  candidates" and "Candidates".
- `design/README.md` "Cell interface".

## Decision

Ratify rows 1 to 17 and the domain-crossing rule as the single supply and
return net inventory for this block. The SPI and logic domain must remain
electrically isolated from the programming rail. Rule 3 requires both the
digital read inhibit and protection of the sense amplifier from program-voltage
transients. The simulated leg overstress, campaign-limit comparisons and
remaining qualification at the proposed 9.60 V pad bias are recorded in
[OI-11](#oi-11).
OI-1 through OI-11 are the named unresolved items. The `klt erc` supply
spec follows this inventory once layout exists.
