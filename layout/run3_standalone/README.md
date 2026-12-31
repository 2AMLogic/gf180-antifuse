# Run 3 standalone quarter-slot top (`run3_standalone`)

One top-level generator ([`generate.py`](generate.py)) composes all three Run 3
standalone array variants inside the same wafer.space `0p5x0p5` quarter-slot
frame (1936 × 2531 µm die, 1052 × 1647 µm core, 56 pads), selected by
`--variant {array_32x32,region_i,demo_top,all}`. Pad assignments, the 4
power/ground pairs, the dedicated bench `VPP` pad, the reserved on-die pump
pads, and the placed, pinned empty site for `gf180-current-adc` do not move
between variants (issue #779).

## Variants

| Variant | Array macro | Digital macro | Cells | Distinct cell variants | Purpose |
|---|---|---|---:|---:|---|
| `array_32x32` (primary) | Compact `array_32x32` (`746.23 × 228.10 µm`) | Routed post-A2 N = 32 (`rtl/pnr/a2/antifuse_digital_top.gds`, `288.79 µm` square) | 1,024 | 12 | Full Regions I/II/III characterization grid |
| `region_i` (first fallback) | Compact `array_region_i_addressed` (`193.14 × 199.72 µm`) | Routed post-A2 N = 32 (`rtl/pnr/a2/antifuse_digital_top.gds`, `288.79 µm` square) | 352 | 4 | Region I only (11 cols × 32 rows, all 4 C1 variants) if #754 is unresolved at freeze |
| `demo_top` (second fallback) | `array_3x3` (`190.71 × 510.44 µm`) | Routed post-A2 N = 3 (`rtl/pnr/n3/a2/antifuse_digital_top.gds`, `274.28 µm` square) | 9 | 2 | Nine-bit demo circuit (`digital_n3` + `demo_legs` + `array_3x3`) in the same frame |

Every variant places `demo_legs` (`143.92 × 68.80 µm`) at `(760.0, 960.0)` µm,
the digital macro at `(540.0, 620.0)` µm, the reserved empty `current_adc_site`
(`400.0 × 300.0 µm`) at `(1040.0, 520.0)` µm, and its swappable array macro
inside the `(540.0, 1380.0)–(1340.0, 1950.0)` µm bay. None of the placed blocks
overlaps another or escapes `CORE_AREA` `(442, 442)–(1494, 2089)` µm.

The post-A2 routes bring their Metal2 signal pins out on the south edge, so the
digital macro is mirrored about the x-axis to face them into the routing
corridor above it. The GDS placed and the netlist in each `reference.cdl` come
from the same build directory (`pad_config.py`).

The three ports the pre-A2 macros did not have are handled on die, with no
change to the pad table:

| Macro port | On these dies | Why |
|---|---|---|
| `bd_detect` (input) | Tied to digital `VSS` | The breakdown front end and its `BD_DET` pad are not assembled here (#818); the capture input must not float. A capture therefore reads no-detect, which says nothing about oxide survival. |
| `pump_ready` (input) | Tied to digital `VSS` | No on-die pump; the routed netlists do not load it. The `PUMP_READY_RSVD` pad stays unconnected to the macro. |
| `pump_en` (output) | Open | No on-die pump. The `PUMP_EN_RSVD` pad stays tied idle. |

## Frame and `librelane-padring` build

The padring ([`padring/padring_0p5x0p5.oas`](padring/padring_0p5x0p5.oas),
SHA-256 `1dbfc2f2fab0…`) was built with the wafer.space project template's
`librelane-padring` flow (`OpenROAD.Floorplan` → `OpenROAD.PadRing` →
`Odb.ManualMacroPlacement` → `KLayout.StreamOut` → `KLayout.SealRing`) from
`wafer-space/gf180mcu-project-template` @ `64eb55cd` (`slot_0p5x0p5.yaml`) using
[`padring/slot_0p5x0p5_standalone.yaml`](padring/slot_0p5x0p5_standalone.yaml)
and [`padring/padring_top.v`](padring/padring_top.v), generated directly from
[`pad_config.py`](pad_config.py).

- **Pad count verified against upstream template:** `slot_0p5x0p5.yaml` and
  `src/slot_defines.svh` define **38 bidirectional**, 4 input, 4 analog, 1
  clock, 1 reset, and 4 power/ground pairs = **56 pads** (the issue body noted
  39 bidirectional, which would sum to 57).
- **CoB bondpad mask preserved:** All 56 `60 × 60 µm` Glass/Pad (`37/0`)
  openings match the template's official `0p5x0p5` frame
  (`layout/demo_top/precheck/frame_only.oas`) to `0.000 µm`.
- **Power/ground pads unchanged:** All 4 power/ground pairs (`S2/S3`, `E8/E9`,
  `N2/N3`, `W13/W14`) remain unmodified `gf180mcu_fd_io__dvss` /
  `gf180mcu_fd_io__dvdd`.
- **Retyped signal pads:** 17 template bidirectional pads (`bi_24t`) are retyped
  to analog (`asig_5p0`), leaving 21 `bi_24t`, 21 `asig_5p0`, 5 `in_c`, 1
  `in_s`, 4 `dvdd`, and 4 `dvss` = 56 pads.

## Retyped pads

All 17 pads whose cell type changed from the `slot_0p5x0p5.yaml` template
default (machine-readable source: [`pad_table.json`](pad_table.json)):

| Slot | Side | Template instance | From cell | To cell | Signal | Active variants | Purpose |
|---|---|---|---|---|---|---|---|
| E1 | EAST | `bidir[8].pad` | `gf180mcu_fd_io__bi_24t` | `gf180mcu_fd_io__asig_5p0` | `CADC_AVSS` | All 3 | Reserved `gf180-current-adc` analog return |
| E2 | EAST | `bidir[9].pad` | `gf180mcu_fd_io__bi_24t` | `gf180mcu_fd_io__asig_5p0` | `CADC_AVDD` | All 3 | Reserved `gf180-current-adc` analog supply |
| E3 | EAST | `bidir[10].pad` | `gf180mcu_fd_io__bi_24t` | `gf180mcu_fd_io__asig_5p0` | `CADC_IBIAS` | All 3 | Reserved `gf180-current-adc` bias current |
| E4 | EAST | `bidir[11].pad` | `gf180mcu_fd_io__bi_24t` | `gf180mcu_fd_io__asig_5p0` | `CADC_VREF` | All 3 | Reserved `gf180-current-adc` reference voltage |
| E5 | EAST | `bidir[12].pad` | `gf180mcu_fd_io__bi_24t` | `gf180mcu_fd_io__asig_5p0` | `CADC_IIN` | All 3 | Reserved `gf180-current-adc` current input |
| E10 | EAST | `bidir[15].pad` | `gf180mcu_fd_io__bi_24t` | `gf180mcu_fd_io__asig_5p0` | `PUMP_OUT_RSVD` | Reserved | On-die pump HV output (joined to `VPP` at board if populated) |
| E11 | EAST | `bidir[16].pad` | `gf180mcu_fd_io__bi_24t` | `gf180mcu_fd_io__asig_5p0` | `PLG_I` | All 3 | Region I plate-line bus |
| E12 | EAST | `bidir[17].pad` | `gf180mcu_fd_io__bi_24t` | `gf180mcu_fd_io__asig_5p0` | `PLG_III` | `array_32x32` | Region III plate-line bus |
| E13 | EAST | `bidir[18].pad` | `gf180mcu_fd_io__bi_24t` | `gf180mcu_fd_io__asig_5p0` | `BLG_III` | `array_32x32` | Region III bit-line bus |
| E14 | EAST | `bidir[19].pad` | `gf180mcu_fd_io__bi_24t` | `gf180mcu_fd_io__asig_5p0` | `PLG_II` | `array_32x32` | Region II plate-line bus |
| E15 | EAST | `bidir[20].pad` | `gf180mcu_fd_io__bi_24t` | `gf180mcu_fd_io__asig_5p0` | `BLG_II` | `array_32x32` | Region II bit-line bus |
| E16 | EAST | `bidir[21].pad` | `gf180mcu_fd_io__bi_24t` | `gf180mcu_fd_io__asig_5p0` | `BLG_I_MON` | All 3 | Region I shared bit-line bus (`demo_legs.BLG_I`, array, `current_adc_site.BLG_SENSE`) |
| N6 | NORTH | `bidir[26].pad` | `gf180mcu_fd_io__bi_24t` | `gf180mcu_fd_io__asig_5p0` | `VDDL` | All 3 | Array level-shifter logic-side rail |
| N7 | NORTH | `bidir[25].pad` | `gf180mcu_fd_io__bi_24t` | `gf180mcu_fd_io__asig_5p0` | `LEG_VDD` | All 3 | `demo_legs` logic-side supply |
| N8 | NORTH | `bidir[24].pad` | `gf180mcu_fd_io__bi_24t` | `gf180mcu_fd_io__asig_5p0` | `VDDH_I` | All 3 | Region I level-shifter high-side rail |
| N9 | NORTH | `bidir[23].pad` | `gf180mcu_fd_io__bi_24t` | `gf180mcu_fd_io__asig_5p0` | `VDDH_II` | `array_32x32` | Region II level-shifter high-side rail |
| N10 | NORTH | `bidir[22].pad` | `gf180mcu_fd_io__bi_24t` | `gf180mcu_fd_io__asig_5p0` | `VDDH_III` | `array_32x32` | Region III level-shifter high-side rail |

## Full 56-pad table

All 56 pads in `slot_0p5x0p5.yaml` order. Pad positions and signal assignments
are identical across all three variants.

| Slot | Side | Signal | Cell | Retyped | Domain | Active variants |
|---|---|---|---|---|---|---|
| S0 | SOUTH | `CLK` | `in_s` | no | digital | All 3 |
| S1 | SOUTH | `RST_N` | `in_c` | no | digital | All 3 |
| S2 | SOUTH | `DVSS_0` | `dvss` | no | power | All 3 |
| S3 | SOUTH | `DVDD_0` | `dvdd` | no | power | All 3 |
| S4 | SOUTH | `MISO` | `bi_24t` | no | digital | All 3 |
| S5 | SOUTH | `BUSY` | `bi_24t` | no | digital | All 3 |
| S6 | SOUTH | `CADC_VALID` | `bi_24t` | no | reserved_cadc | All 3 |
| S7 | SOUTH | `CADC_DOUT` | `bi_24t` | no | reserved_cadc | All 3 |
| S8 | SOUTH | `CADC_CS_N` | `bi_24t` | no | reserved_cadc | All 3 |
| S9 | SOUTH | `CADC_SCLK` | `bi_24t` | no | reserved_cadc | All 3 |
| S10 | SOUTH | `CADC_CLK` | `bi_24t` | no | reserved_cadc | All 3 |
| E0 | EAST | `CADC_EN` | `bi_24t` | no | reserved_cadc | All 3 |
| E1 | EAST | `CADC_AVSS` | `asig_5p0` | yes | reserved_cadc | All 3 |
| E2 | EAST | `CADC_AVDD` | `asig_5p0` | yes | reserved_cadc | All 3 |
| E3 | EAST | `CADC_IBIAS` | `asig_5p0` | yes | reserved_cadc | All 3 |
| E4 | EAST | `CADC_VREF` | `asig_5p0` | yes | reserved_cadc | All 3 |
| E5 | EAST | `CADC_IIN` | `asig_5p0` | yes | reserved_cadc | All 3 |
| E6 | EAST | `PUMP_CLK_RSVD` | `bi_24t` | no | reserved_pump | Reserved |
| E7 | EAST | `PUMP_EN_RSVD` | `bi_24t` | no | reserved_pump | Reserved |
| E8 | EAST | `DVSS_1` | `dvss` | no | power | All 3 |
| E9 | EAST | `DVDD_1` | `dvdd` | no | power | All 3 |
| E10 | EAST | `PUMP_OUT_RSVD` | `asig_5p0` | yes | reserved_pump | Reserved |
| E11 | EAST | `PLG_I` | `asig_5p0` | yes | analog | All 3 |
| E12 | EAST | `PLG_III` | `asig_5p0` | yes | hv_analog | `array_32x32` |
| E13 | EAST | `BLG_III` | `asig_5p0` | yes | hv_analog | `array_32x32` |
| E14 | EAST | `PLG_II` | `asig_5p0` | yes | hv_analog | `array_32x32` |
| E15 | EAST | `BLG_II` | `asig_5p0` | yes | hv_analog | `array_32x32` |
| E16 | EAST | `BLG_I_MON` | `asig_5p0` | yes | hv_analog | All 3 |
| N0 | NORTH | `VPP` | `asig_5p0` | no | hv_analog | All 3 |
| N1 | NORTH | `VCLAMP` | `asig_5p0` | no | analog | All 3 |
| N2 | NORTH | `DVSS_2` | `dvss` | no | power | All 3 |
| N3 | NORTH | `DVDD_2` | `dvdd` | no | power | All 3 |
| N4 | NORTH | `IREF` | `asig_5p0` | no | analog | All 3 |
| N5 | NORTH | `VSS_ANALOG` | `asig_5p0` | no | analog | All 3 |
| N6 | NORTH | `VDDL` | `asig_5p0` | yes | analog | All 3 |
| N7 | NORTH | `LEG_VDD` | `asig_5p0` | yes | analog | All 3 |
| N8 | NORTH | `VDDH_I` | `asig_5p0` | yes | hv_analog | All 3 |
| N9 | NORTH | `VDDH_II` | `asig_5p0` | yes | hv_analog | `array_32x32` |
| N10 | NORTH | `VDDH_III` | `asig_5p0` | yes | hv_analog | `array_32x32` |
| W0 | WEST | `SPARE_W0` | `bi_24t` | no | spare | Spare (tied idle) |
| W1 | WEST | `SPARE_W1` | `bi_24t` | no | spare | Spare (tied idle) |
| W2 | WEST | `SPARE_W2` | `bi_24t` | no | spare | Spare (tied idle) |
| W3 | WEST | `SPARE_W3` | `bi_24t` | no | spare | Spare (tied idle) |
| W4 | WEST | `SPARE_W4` | `bi_24t` | no | spare | Spare (tied idle) |
| W5 | WEST | `SPARE_W5` | `bi_24t` | no | spare | Spare (tied idle) |
| W6 | WEST | `SPARE_W6` | `bi_24t` | no | spare | Spare (tied idle) |
| W7 | WEST | `SPARE_W7` | `bi_24t` | no | spare | Spare (tied idle) |
| W8 | WEST | `SPARE_W8` | `bi_24t` | no | spare | Spare (tied idle) |
| W9 | WEST | `SPARE_W9` | `bi_24t` | no | spare | Spare (tied idle) |
| W10 | WEST | `SPARE_W10` | `bi_24t` | no | spare | Spare (tied idle) |
| W11 | WEST | `PUMP_READY_RSVD` | `in_c` | no | reserved_pump | Reserved |
| W12 | WEST | `MOSI` | `in_c` | no | digital | All 3 |
| W13 | WEST | `VSS_0` | `dvss` | no | power | All 3 |
| W14 | WEST | `VDD_0` | `dvdd` | no | power | All 3 |
| W15 | WEST | `CS_N` | `in_c` | no | digital | All 3 |
| W16 | WEST | `SCLK` | `in_c` | no | digital | All 3 |

**Electrical clamp note (`asig_5p0`):** Standard `gf180mcu_fd_io__asig_5p0` pads
carry `D2`/`D3` ESD diodes to `DVSS`/`DVDD` (clamping around 5.5–6.5 V,
[`spec/hv-pad-protection-decision.md`](../../spec/hv-pad-protection-decision.md)).
Using `asig_5p0` keeps the `librelane-padring` continuous supply ring and CoB
bondpad mask intact; no `VPP` voltage set point is baked in. The `VPP` set point
(`OPEN-B9` in [`spec/run3-bench-plan.md`](../../spec/run3-bench-plan.md)), the
access-device overstress ruling (#775), and whether a bare-pad / clamp-bypass
override is permitted on the shuttle (#210) remain open. A deep n-well diode
on a bare `VPP` pad leaves programming unchanged in the shared-die program-path
check (verdict and limits in
[`spec/hv-pad-protection-decision.md`](../../spec/hv-pad-protection-decision.md),
revision of 2026-12-06).

## Reserved `gf180-current-adc` site

In every variant, an empty reservation cell `current_adc_site` (`400 × 300 µm`
at `(1040, 520)–(1440, 820)` µm) is placed in the southeast quadrant with 12
pinned Metal4/Metal5 boundary stubs routed to its 11 dedicated pads (`CADC_IIN`,
`CADC_VREF`, `CADC_IBIAS`, `CADC_AVDD`, `CADC_AVSS`, `CADC_EN`, `CADC_CLK`,
`CADC_SCLK`, `CADC_CS_N`, `CADC_DOUT`, `CADC_VALID`) plus a sense tap
(`BLG_SENSE`) on the shared `BLG_I_MON` bus. All unused digital pad inputs on
those pads are tied to `VSS` so the die is electrically complete with zero
floating gates while `gf180-current-adc` is unpopulated.

## Full-die DRC and LVS verdicts (Ubuntu x86-64 reference platform)

All checks ran on the **complete 1936 × 2531 µm integrated die OASIS** for each
variant on Ubuntu 24.04 x86-64 with KLayout 0.30.12 and the repository's pinned
open_pdks `gf180mcuD` (`f6eeac7d`), zero blackboxing in LVS (100% of padring,
digital, legs, and array devices extracted; see per-variant `verification.json`
and `drc_geometry.lyrdb.gz`):

| Variant | Physical probe (56 CoB pads, M2–M5) | Native GF180D LVS (`gf180mcu.lvs`, `poly_res=2k`) | Native Geometry DRC (`all,-antenna,-density,-cup`) | Native Antenna DRC (`antenna`) | Native Density DRC (`density`, unfilled die) |
|---|---|---|---|---|---|
| `array_32x32` | **PASS** (104/104 nets, 0 opens, 0 shorts) | **MATCH** (19/19 subcircuits, top `Match`, 49/49 pins) | **252 violations** (100% inherited from `array_32x32` Region II 10 V masters; **0 new top-level markers**) | **35 violations** (`ANT.16_i_ANT.6` on top-level `RSEL`/`CSEL` connections into `array_32x32`) | **1 violation** (`PL.8`) |
| `region_i` | **PASS** (77/77 nets, 0 opens, 0 shorts) | **MATCH** (16/16 subcircuits, top `Match`, 49/49 pins) | **CLEAN (0 violations across 737 rules)** | **CLEAN (0 violations)** | **2 violations** (`M1.4`, `PL.8`) |
| `demo_top` | **PASS** (40/40 nets, 0 opens, 0 shorts) | **MATCH** (17/17 subcircuits, top `Match`, 49/49 pins) | **CLEAN (0 violations across 737 rules)** | **CLEAN (0 violations)** | **2 violations** (`M1.4`, `PL.8`) |

Notes on the recorded verdicts:
- **Zero new geometry DRC markers in all three variants:** Every one of the 252
  geometry markers on `array_32x32` (`CO.4`: 210, `DF.13_MV`: 3, `DF.6_MV`: 14,
  `MDN.10d`: 8, `MDN.17`: 3, `PL.4_MV`: 14) sits inside the 7 inherited Region
  II 10 V masters (`cell_candidate2*_acc`, `ldn20`, `ldn25`, `ldp8`), matching
  [`layout/array_32x32/README.md`](../array_32x32/README.md)'s Ubuntu baseline
  marker-for-marker (`259 = 252 geometry + 7 standalone density`). Both
  `region_i` and `demo_top` report **0 geometry DRC markers** and **0 antenna
  DRC markers** across the entire die.
- **LVS ground-label pairing:** `VSS_ANALOG` (pad N5) has a dedicated Metal5
  Kelvin return to `demo_legs.VSS` and `array.VSS`, and physically shares the
  common GF180 p-substrate with the four `DVSS`/`VSS` pads (OI-6), so KLayout
  names the merged ground net `VSS,VSS_ANALOG` vs `VSS` in the CDL; all other 48
  top-level pins match by exact name.
- **LVS foundry IO CDL note:** Seven `diode_nd2ps_06v0` lines are omitted from
  [`padring/io_subset.cdl`](padring/io_subset.cdl) because stock `gf180mcu.lvs`
  (`rule_decks/diode_extraction.lvs:40`) requires `lvpwell_con` for
  `diode_nd2ps_06v0`, which is absent outside DNWELL in foundry
  `gf180mcu_fd_io` GDS. Zero cells are blackboxed.
- **Unfilled density and `array_32x32` antenna:** Final whole-die dummy fill
  (for `PL.8`/`M1.4`) and antenna-diode/jumper insertion on the 35
  `ANT.16_i_ANT.6` nets in `array_32x32` belong to final tapeout signoff.

## Sizing record (cells per measurement cell, never averaged)

Counts parsed directly from each variant's array reference netlist
([`sizing_record.json`](sizing_record.json)). Capacitor W × L follows ratified
[`spec/capacitor-geometry-decision.md`](../../spec/capacitor-geometry-decision.md);
access W × L follows the drawn `XM1` literals in
`layout/cell_*/lvs_reference.spice`:

| Measurement cell | Cand. | Region | Access | Cap. | Capacitor device (W × L µm) | Access device (W × L µm, nf) | `array_32x32` | `region_i` | `demo_top` |
|---|---|---|---|---|---|---|---:|---:|---:|
| `cell_candidate1` | C1 | I | Amin | Gmin | `cap_nmos_03v3` (1.0 × 0.28) | `nfet_06v0` (0.42 × 0.70, 1) | 88 | 88 | 5 |
| `cell_candidate1_Amin_G2x` | C1 | I | Amin | G2x | `cap_nmos_03v3` (2.0 × 0.28) | `nfet_06v0` (0.42 × 0.70, 1) | 88 | 88 | 4 |
| `cell_candidate1_A2x_Gmin` | C1 | I | A2x | Gmin | `cap_nmos_03v3` (1.0 × 0.28) | `nfet_06v0` (0.84 × 0.70, 1) | 88 | 88 | 0 |
| `cell_candidate1_A2x_G2x` | C1 | I | A2x | G2x | `cap_nmos_03v3` (2.0 × 0.28) | `nfet_06v0` (0.84 × 0.70, 1) | 88 | 88 | 0 |
| `cell_candidate2` | C2 | II | Amin | Gmin | `cap_nmos_06v0` (1.0 × 0.70) | `nfet_10v0_asym` (8.0 × 0.60, 2) | 88 | 0 | 0 |
| `cell_candidate2_Amin_G2x` | C2 | II | Amin | G2x | `cap_nmos_06v0` (2.0 × 0.70) | `nfet_10v0_asym` (8.0 × 0.60, 2) | 88 | 0 | 0 |
| `cell_candidate2_A2x_Gmin` | C2 | II | A2x | Gmin | `cap_nmos_06v0` (1.0 × 0.70) | `nfet_10v0_asym` (16.0 × 0.60, 2) | 88 | 0 | 0 |
| `cell_candidate2_A2x_G2x` | C2 | II | A2x | G2x | `cap_nmos_06v0` (2.0 × 0.70) | `nfet_10v0_asym` (16.0 × 0.60, 2) | 88 | 0 | 0 |
| `cell_candidate3` | C3 | III | Amin | Gmin | `cap_pmos_03v3` (1.0 × 0.28) | `pfet_06v0` (0.42 × 0.55, 1) | 80 | 0 | 0 |
| `cell_candidate3_Amin_G2x` | C3 | III | Amin | G2x | `cap_pmos_03v3` (2.0 × 0.28) | `pfet_06v0` (0.42 × 0.55, 1) | 80 | 0 | 0 |
| `cell_candidate3_A2x_Gmin` | C3 | III | A2x | Gmin | `cap_pmos_03v3` (1.0 × 0.28) | `pfet_06v0` (0.84 × 0.55, 1) | 80 | 0 | 0 |
| `cell_candidate3_A2x_G2x` | C3 | III | A2x | G2x | `cap_pmos_03v3` (2.0 × 0.28) | `pfet_06v0` (0.84 × 0.55, 1) | 80 | 0 | 0 |
| **Total** | | | | | | | **1,024** | **352** | **9** |

## Reproduction

From the repository root:

```sh
# Offline deterministic byte-comparison of padring inputs and all 3 integrated dies:
python3 -I layout/run3_standalone/padring/build_padring.py --check
uv run --no-project --script layout/run3_standalone/generate.py --check

# Generate a single variant selected by parameter:
uv run --no-project --script layout/run3_standalone/generate.py --variant region_i --output /tmp/out

# Offline physical connectivity & 56-pad CoB mask probe on all 3 variants:
uv run --no-project --script layout/run3_standalone/verify.py --probe-only

# Full-die native GF180D LVS + DRC (requires PDK_ROOT set to pinned open_pdks f6eeac7d):
PDK_ROOT=/home/ubuntu/.ciel uv run --no-project --script layout/run3_standalone/verify.py --workers 2
```

The committed records were produced on the Spot batch fleet's heavy image,
one shard per variant, with [`fleet_verify.sh`](fleet_verify.sh).
`verify.py` writes each record and then exits non-zero on an LVS mismatch, or on
geometry or antenna markers above the per-rule limits in
[`acceptance.py`](acceptance.py). Density is recorded but not limited.

## Open items not decided here

- Slot availability and size (#203).
- Access-device overstress ruling (#775) and the `VPP` set point (`OPEN-B9` in
  `spec/run3-bench-plan.md`).
- Bare-pad / ESD clamp bypass above 5.5–6.5 V on `asig_5p0` HV pads (#210).
- The 252 geometry DRC markers inherited from the compact `array_32x32` Region
  II 10 V masters (#754) and the 35 top-level `ANT.16_i_ANT.6` antenna markers
  on `array_32x32`.
- Final die-level dummy fill (`PL.8`, `M1.4`) and designing the contents of
  `gf180-current-adc`.
