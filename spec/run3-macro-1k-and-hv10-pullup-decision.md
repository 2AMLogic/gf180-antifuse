# Decision Record (PROPOSED): `antifuse_macro` `poly_res=1k` Ballast and `ls_hv10` `pfet_06v0` Pull-Up Substitutions for Run-3 Integration

**Status**: Proposed. Merging this PR does not ratify this decision record;
ratification is deferred to a separate PR. Records the operator ruling posted
on PR #866 (`2026-12-08`, `@rjwalters`,
`https://github.com/2AMLogic/gf180-antifuse/pull/866#issuecomment-7504980284`)
and the supporting `ngspice` PVT evidence in
[`sim/antifuse-macro-substitutions/`](../sim/antifuse-macro-substitutions/README.md).
Nothing in any existing ratified record (`spec/architecture.md`,
`spec/cell-candidates.md`, `spec/leg-design-record.md`,
`spec/supply-domains-decision.md`) is edited here.
**Date**: 2026-12-08
**Scope**: Part of #203 (PR #866). Scoped strictly to the pad-free integration
macro [`layout/antifuse_macro/`](../layout/antifuse_macro/README.md)
(`array_32x32` default, `region_i`, `demo_top`). Standalone characterization
streams (`layout/demo_legs/`, `layout/array_32x32/`, `layout/cell_candidate*/`,
`layout/test_path/`, `layout/run3_standalone/`) remain byte-for-byte unchanged.

## 1. Premise and Operator Ruling

Multi-project core integration on the wafer.space GF180MCU Run-3 shuttle
imposes two fixed foundry/shuttle constraints on `layout/antifuse_macro/`:

1. **Fixed MPW wafer `poly_res=1k` implant option (`gf180mcuD`):**
   - Wafer.space GF180MCU Run-3 fixes the process stack to `gf180mcuD` (`5LM`,
     `11K` top metal, `mim_option=B`, `poly_res=1k`), matching the stock
     `open_pdks` KLayout LVS deck default in
     `gf180mcuD/libs.tech/klayout/tech/lvs/gf180mcu.lvs:224`
     (`POLY_RES = $poly_res || '1k'`, as used in
     `wafer-space/gf180mcu-project-template`).
   - In `gf180mcuD/libs.tech/klayout/tech/lvs/rule_decks/res_extraction.lvs:191-279`,
     `ppolyf_u_1k_6p0` (`when '1k'`) and `ppolyf_u_2k_6p0` (`when '2k'`) extract
     from the **identical drawn GDS recognition layer** (`ppolyf_u_6p0_h_sub`:
     `Poly2` + `Pplus` + `SAB` + `RES_MK` + `Dualgate`). No mask layer selects
     between `1 kΩ/sq` and `2 kΩ/sq` per block on the same die; sheet
     resistance is fixed per wafer lot by the high-sheet-rho implant option.
   - Consequently, a `2.0 × 7.5 µm` (`3.75`-square) poly body drawn as
     `ppolyf_u_2k_6p0` physically fabricates on a `poly_res=1k` shuttle wafer as
     `ppolyf_u_1k_6p0` (`3.75 kΩ` nominal, `2.89 kΩ` at `res_ff, 125 °C` —
     below the `5.0 kΩ` floor of `spec/leg-design-record.md` §2) and fails
     whole-die `gf180mcu.lvs` (`poly_res=1k`).
2. **Unwaived stock `open_pdks 90e033b` KLayout DRC gate (`wafer-space/gf180mcu-precheck @ 2b68a0b`):**
   - `wafer-space/gf180mcu-precheck` (`commit 2b68a0b`) executes unmodified
     stock `open_pdks 90e033ba34bd5ee3091c8ea0d61c04c5f038fd74`
     `gf180mcu.drc` (`variant=D`, `decks=all,-antenna,-density,-cup` and
     `decks=antenna`) with `ERROR_ON_KLAYOUT_DRC: true` and no user waiver
     input.
   - In stock `open_pdks 90e033b`, `ldnmos.rb` and `ldpmos.rb` create an
     unsatisfiable constraint on `pfet_10v0_asym` (`LDPMOS`, `ldp8`):
     `ldpmos.rb` rule `MDP.9d` requires `Poly2`-to-drain-`PCOMP` field spacing
     `== 0.16 µm`, whereas `ldnmos.rb:400` rule `MDN.17` forbids any `Dualgate`
     + `LDMOS_XTOR` region without `MVSD`, and adding `MVSD` places `Poly2` into
     `poly_mdn10` where `MDN.10ei` (`>= 0.40 µm` to `pcomp.not_interacting(ncomp)`)
     and `MDN.10eii` (`>= 0.32 µm` to `pcomp.interacting(ncomp)`) partition all
     of `PCOMP` (`0.16 µm < 0.32 µm < 0.40 µm`). Thus no GDS stream containing
     `pfet_10v0_asym` can exit `0` on stock `open_pdks 90e033b`.
   - All 352 Candidate 2 measurement cells (`cell_candidate2*`) and all 43
     Region II column switches (`pg_n10`) use `nfet_10v0_asym` (`LDNMOS`,
     `ldn20`/`ldn25`), which has **zero** markers on stock `open_pdks 90e033b`
     once drain `COMP` contact enclosure is widened to `0.070 µm`. Only
     `ls_hv10`'s cross-coupled PMOS pull-up pair (`XM5`, `XM6`, provisional open
     item (d) in `design/gen_array.py:58,260`) instantiated `pfet_10v0_asym`.

Per the attended operator ruling on PR #866 (`2026-12-08`, `@rjwalters`), both
substitutions are authorized in `layout/antifuse_macro/`:
- Realize `program_leg` ballast `RRB` in `legs_1k_macro.py` as
  `ppolyf_u_1k_6p0` (`W = 2.0 µm`, `L = 15.0 µm`, `7.5` squares = `7.5 kΩ`
  nominal).
- Realize `ls_hv10` pull-ups `XM5`/`XM6` in `array_32x32_macro.py` as
  thick-oxide `Dualgate` `pfet_06v0` (`L = 0.60 µm`, `W = 5.0 µm`, `nf = 1`,
  matching `design/netlists/ls_hv10.spice` `lpup = 0.60u, wpup = 5u`) while
  retaining 10 V `nfet_10v0_asym` (`ldn20`/`ldn25`) for `ls_hv10` pull-downs
  `XM3`/`XM4`, `pg_n10` pass-gates, and all 352 Candidate 2 access FETs.

## 2. Program-Leg Ballast `RRB` (`ppolyf_u_1k_6p0`) Multi-Corner Verification and Repo-Wide `1 kΩ/sq` Consequences

Model parameters in `gf180mcuD/libs.tech/ngspice/sm141064.ngspice`
(`open_pdks f6eeac7dad085ffcc829ccfd721f7b4ce39edcf7`):

| Parameter | `ppolyf_u_2k_6p0` (`spec/leg-design-record.md` §2) | `ppolyf_u_1k_6p0` (`antifuse_macro` `RRB`) |
| --- | --- | --- |
| `rsh` (`res_ff` / `res_typical` / `res_ss`, Ω/sq) | `1600 / 2000 / 2400` | `800 / 1000 / 1200` |
| `r_dl` (µm) | `-0.0932` | `3.85e-5` (`≈ 0`) |
| `r_dw` (µm) | `0.02256` | `0.0148` |
| `r_tc1` (`1/°C`) / `r_tc2` (`1/°C²`) | `-1.669823e-3 / 3.74326e-6` | `-9.39e-4 / 2.51e-6` |
| Terminal contact sheet `rsh_t` (Ω/sq) | `124.2` | `85.45` |

Simulated 2-terminal DC resistance (`ngspice-46`, including end-terminal
resistance) and analytic body-only resistance from
[`sim/antifuse-macro-substitutions/records/20261208-034500-67a6ade.md`](../sim/antifuse-macro-substitutions/records/20261208-034500-67a6ade.md):

| Corner | Temp (°C) | `macro_1k` (`2 × 15 µm`) `R_total` (Ω) | `macro_1k` `R_body` (Ω) | vs `5.0 kΩ` Floor | Ratified `2k` (`2 × 7.5 µm`) `R_total` (Ω) | Standalone `demo_legs` (`2 × 7.5 µm`) on `1k` Wafer `R_total` (Ω) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| `res_ff` | -40 | 6673.34 | 6526.40 | +33.47% | 7116.98 | 3410.14 (**below floor**) |
| `res_ff` | 25 | 6176.84 | 6090.10 | +23.54% | 6324.99 | 3131.77 (**below floor**) |
| `res_ff` | 27 | 6164.09 | 6078.73 | +23.28% | 6303.82 | 3124.73 (**below floor**) |
| `res_ff` | 125 | **5726.00** | **5671.10** | **+14.52%** | 5500.52 (+10.01%) | 2890.44 (**-42.19%, below floor**) |
| `res_typical` | -40 | 8304.96 | 8158.00 | +66.10% | 8885.33 | 4225.94 (**below floor**) |
| `res_typical` | 25 | 7699.36 | 7612.63 | +53.99% | 7897.71 | 3893.03 (**below floor**) |
| `res_typical` | 27 | 7683.80 | 7598.41 | +53.68% | 7871.35 | 3884.57 (**below floor**) |
| `res_typical` | 125 | 7143.78 | 7088.88 | +42.88% | 6869.55 | 3599.32 (**below floor**) |
| `res_ss` | -40 | 9936.51 | 9789.59 | +98.73% | 10653.68 | 5041.72 |
| `res_ss` | 25 | 9221.86 | 9135.15 | +84.44% | 9470.50 | 4654.28 (**below floor**) |
| `res_ss` | 27 | 9203.44 | 9118.09 | +84.07% | 9438.86 | 4644.40 (**below floor**) |
| `res_ss` | 125 | 8561.57 | 8506.66 | +71.23% | 8238.52 | 4308.21 (**below floor**) |

Because `ppolyf_u_1k_6p0` has a substantially weaker negative linear
temperature coefficient (`r_tc1 = -9.39e-4 /°C` vs `-1.67e-3 /°C`), `W = 2.0 µm,
L = 15.0 µm` achieves **`5,726.00 Ω` total (`5,671.10 Ω` body, `+14.52%`
headroom)** at the binding `res_ff, 125 °C` corner — exceeding both the
`5.0 kΩ` floor and the ratified `2k` sizing's `+10.01%` (`+9.5%` body) headroom
without further length adjustment.

### Consequence for other `2 kΩ/sq`-authored blocks on a `poly_res=1k` wafer

| Surface | Drawn poly geometry | Resistance on `2k` wafer | Resistance on Run-3 `1k` wafer | Consequence / disposition |
| --- | --- | --- | --- | --- |
| `layout/antifuse_macro` (`legs_1k_macro.py`) | `2.0 × 15.0 µm` (`7.5` sq) | `~15.0 kΩ` nominal | **`7.70 kΩ` typ (`5.73 kΩ` at `ff, 125 °C`)** | Matches `poly_res=1k` LVS and satisfies `>= 5.0 kΩ` floor across all PVT corners. |
| `layout/demo_legs/` & `layout/run3_standalone/` | `2.0 × 7.5 µm` (`3.75` sq) | `7.87 kΩ` typ (`5.50 kΩ` at `ff, 125 °C`) | **`3.89 kΩ` typ (`2.89 kΩ` at `ff, 125 °C`)** | Left untouched to preserve SHA-pinned standalone artifacts; if fabricated on `1k` silicon, bench socket series resistance (`>= 2.2 kΩ`) must supplement on-die `RRB` and LVS requires `-rd poly_res=2k`. |
| `layout/test_path/` `TP09` calibration rung (`spec/run3-test-path-decision.md:234`) | `2.0 × 4.0 µm` (`2.0` sq) | `~4.0 kΩ` nominal | **`~2.0 kΩ` nominal** | Remains a valid 2-square on-die sheet-resistance witness when bench calibration scales by `1 kΩ/sq`; if integrated on a `poly_res=1k` top-level die, its CDL card must declare `ppolyf_u_1k_6p0`. |
| `spec/breakdown-detect-decision.md` (`2 MΩ` switched divider chains) | Not yet drawn (design-stage record, #783) | `1,000` squares at `2 kΩ/sq` | `2,000` squares at `1 kΩ/sq` (or `1 MΩ` at `1,000` sq) | Future physical layout targeting a `poly_res=1k` shuttle must size divider square count for `1 kΩ/sq`. |

## 3. Region II `ls_hv10` (`pfet_06v0` Pull-Ups) Switching and Safe Operating Envelope

Worst-case values across all 9 PVT corners (`typical`, `ff`, `ss` × `-40`,
`25`, `125 °C`) at `VDDL = 3.3 V`, `C_load = 100 fF` on `OUT` and `OUTB`
([`sim/antifuse-macro-substitutions/records/20261208-034500-67a6ade.md`](../sim/antifuse-macro-substitutions/records/20261208-034500-67a6ade.md)):

| `VDDH_II` (V) | Pull-up variant | Switched | Worst `t_PLH` (ns) | Worst `t_PHL` (ns) | Max `I_peak` (mA) | Max `I_quiescent` (nA) | Steady `|Vds_pup|` / `|Vgs_pup|` (V) | Peak Transient `|Vds_pup|` / `|Vgs_pup|` (V) | `pfet_06v0` SOA Status |
| ---: | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| 5.0 | `pfet_06v0_macro` (`5 × 0.6 µm`) | `9/9` | 1.713 | 1.220 | 2.213 | 2744.510 | 5.000 | 5.376 | `within_6v0_nominal` |
| 6.0 | `pfet_06v0_macro` (`5 × 0.6 µm`) | `9/9` | 1.642 | 1.340 | 2.790 | 2331.550 | 6.000 | 6.386 | `within_6v0_nominal` |
| 6.6 | `pfet_06v0_macro` (`5 × 0.6 µm`) | `9/9` | 1.629 | 1.419 | 3.161 | 2956.730 | 6.600 | 6.987 | `within_6v6_max_10pct` |
| 7.5 | `pfet_06v0_macro` (`5 × 0.6 µm`) | `9/9` | 1.644 | 1.552 | 3.578 | 6232.830 | 7.500 | 7.884 | **`over_6v6_soa_pulsed_only`** |
| 8.4 | `pfet_06v0_macro` (`5 × 0.6 µm`) | `9/9` | 1.681 | 1.703 | 4.056 | 6324.090 | 8.400 | 8.772 | **`over_6v6_soa_pulsed_only`** |
| 9.0 | `pfet_06v0_macro` (`5 × 0.6 µm`) | `9/9` | 1.708 | 1.806 | 4.248 | 9374.070 | 9.000 | 9.359 | **`over_6v6_soa_pulsed_only`** |

### Bench Operating Envelope for `VDDH_II` on `antifuse_macro`

1. **Continuous / DC safe ceiling (`VDDH_II <= 6.0 V` nominal, `6.6 V` `+10%` supply max):**
   - At `VDDH_II <= 6.0 V`, steady-state `|Vds| = |Vgs| <= 6.000 V` and fast-edge
     (`2 ns`) capacitive-undershoot peak `|Vds| = |Vgs| <= 6.386 V` remain
     strictly within `pfet_06v0`'s rated `6.0 V` (`6.6 V` max) safe operating
     area across all 9 PVT corners (`t_PLH <= 1.713 ns`, `t_PHL <= 1.340 ns`).
   - All read, retention, soak, and **plate-driven (`PLG_II`-high,
     `BLG_II = 0 V`)** Region II programming regimes operate wholly inside this
     `<= 6.0 V` DC ceiling: driving `PLG_II` from the dedicated perimeter plate
     pin while holding selected `BLG_II = 0 V` requires only `VDDH_II = 5.0–6.0 V`
     to bias `pg_n10` and the selected row's `XM1` (`nfet_10v0_asym`) ON at
     `Vgs = 5.0–6.0 V`, while unselected rows hold `WL = 0 V` and rely on
     `XM1`'s retained `10 V` drift-extended drain to block `CN`.
2. **Elevated bit-line-driven characterization regime (`6.6 V < VDDH_II <= 9.0 V`):**
   - Because `ls_hv10`'s `OUT` and `OUTB` swing rail-to-rail (`0 V` to
     `VDDH_II`), raising `VDDH_II` above `6.6 V` places steady-state
     `|Vds| = |Vgs| = VDDH_II` across the OFF pull-up (`XM5` or `XM6`), which is
     **over** `pfet_06v0`'s `6.0 V / 6.6 V` oxide and drain-source rating (the
     same `over` classification recorded for `ls_hv06` at `+8.40 V` in
     `spec/hv-pad-protection-decision.md:294`).
   - Although the latch switches cleanly across all `9/9` corners up to `9.0 V`
     and stays below `diode_pd2nw_06v0` (`bv ≈ 11.4 V`) / `diode_nw2ps_06v0`
     (`bv = 14 V`) junction breakdown and within `XM3`/`XM4`
     `nfet_10v0_asym`'s `10 V` drain rating, **`VDDH_II > 6.6 V` must never be
     held as a continuous DC idle bias on the bench**. Plate-driven (`PLG_II`)
     programming with `VDDH_II <= 6.0 V` is the primary SOA-compliant Region II
     bench mode; any elevated `VDDH_II` excursion (`<= 9.0 V` hard ceiling) is
     restricted to short-duty pulsed characterization with `VDDH_II` parked at
     `<= 5.0–6.0 V` between pulses.
