# Pad-free core macro (`antifuse_macro`)

[`generate.py`](generate.py) composes `antifuse_digital_top`, `demo_legs`, and
one of the three addressed antifuse array variants (`region_i`, `array_32x32`,
or `demo_top`) into a pad-free, `(0, 0)`-normalized hard macro
(`896.000 × 1274.000 µm`, `0.001 µm` DBU) for multi-project core integration
under LibreLane / OpenROAD.

Unlike [`layout/run3_standalone`](../run3_standalone/README.md), this block
omits the quarter-slot padring and contains **zero `37/0` (`Pad`) bondpad
openings**, so a full-die chip-on-board pad-mask check (`KLayout.CheckPadMask
--cob`) sees only the outer die frame's bondpads.

The 512 × 22 compact macro is a separate block with its own views and outline:
[`layout/compact_macro/`](../compact_macro/README.md) (issue #934). It does not
change this macro.

## Outline and hot-swap invariants

- **Fixed outline:** `(0.000, 0.000)–(896.000, 1274.000) µm` (`1.141504 mm²`),
  which is an exact integer multiple (`1600 × 325`) of the
  `GF018hv5v_mcu_sc7` standard-cell site (`0.560 × 3.920 µm`).
- **Fixed 25-pin perimeter interface:** Every variant emits the exact same
  `antifuse_macro` module/macro name, `SIZE 896.000 BY 1274.000`, and 25
  `Metal4` / `Metal5` boundary `PIN` rectangles and `(46/10)` / `(81/10)` pin
  labels. Swapping `--variant region_i` for `--variant array_32x32` requires no
  top-level RTL or pin-routing edits.
- **Default committed variant (`array_32x32`):** Composes the full 1,024-cell
  addressed array (`32 cols × 32 rows`, all 12 measurement-cell splits across
  Regions I, II, and III) with the routed post-A2 `N = 32` digital controller and the
  `poly_res=1k` `demo_legs` sub-macro. In the smaller `region_i` (352 cells) and
  `demo_top` (9 cells) variants, the six Region II/III ports (`VDDH_II`,
  `VDDH_III`, `PLG_II`, `BLG_II`, `PLG_III`, `BLG_III`) remain clean isolated
  `Metal5` / `Metal4` perimeter landing pins at their fixed `array_32x32`
  locations.
- **Bit-line monitor (`BLG_I_MON`) vs standalone `test_path` (#781):**
  `BLG_I_MON` exposes the shared Region I bit-line node (`demo_legs.BLG_I` and
  `array.BLG_I`) directly on a `1.680 µm` wide North `Metal4` boundary pin,
  keeping `region_i` free of extra 6 V switch drains on the `VPP` program node
  and requiring zero additional digital switch-enable ports. The standalone
  `196.78 × 104.18 µm` [`layout/test_path`](../test_path/README.md) block stays
  separate for optional top-level measurement-bus integration.

## Variants

| Variant | Array macro | Digital macro | Measurement cells | Distinct cell masters | Placed array bbox (µm) |
|---|---|---|---:|---:|---|
| `array_32x32` (default) | `array_32x32` (`721.42 × 423.56 µm`) | `rtl/pnr/a2/antifuse_digital_top.gds` (`N = 32`) | 1,024 | 12 | `(76.000, 688.000)–(797.420, 1111.560)` |
| `region_i` | `array_region_i_addressed` (`193.14 × 199.72 µm`) | `rtl/pnr/a2/antifuse_digital_top.gds` (`N = 32`) | 352 | 4 | `(76.000, 860.000)–(269.140, 1059.720)` |
| `demo_top` | `array_3x3` (`190.71 × 510.44 µm`) | `rtl/pnr/n3/a2/antifuse_digital_top.gds` (`N = 3`) | 9 | 2 | `(76.000, 576.000)–(266.710, 1086.440)` |

Without modifying the standalone characterization artifacts under
`layout/demo_legs/`, `layout/array_32x32/`, or `layout/cell_candidate*/`, the
pad-free macro generator constructs shuttle-ready transient sub-macros:
- [`legs_1k_macro.py`](legs_1k_macro.py) builds `demo_legs` (`148.96 × 68.80 µm`,
  identical `68.80 µm` height and 9 `Metal3` port coordinates) with `program_leg`
  ballast `RRB` realized as `ppolyf_u_1k_6p0` (`W = 2.0 µm`, `L = 15.0 µm`,
  `7.5` squares = `7.5 kΩ` nominal on `poly_res=1k` shuttle silicon).
- [`array_32x32_macro.py`](array_32x32_macro.py) places all 352 Region II 10 V
  cells at `0°` (`R0`), widens 10 V asymmetric `nfet_10v0_asym` centre drain
  `COMP` to `0.360 µm` with symmetric `±0.070 µm` source/gate split (`CO.4 = 0`,
  preserving `0.160 µm` `MDN.10d` spacing and exact channel `W`/`L`), uses
  thick-oxide `Dualgate` `pfet_06v0` (`L = 0.60 µm`, `W = 5.0 µm`) cross-coupled
  pull-ups in `ls_hv10` with `≥ 2.15 µm` `MDP.7` clearance (`0` markers on stock
  `open_pdks` KLayout DRC), embeds `LVPWELL` (`204/0`) and insets `MOS_CAP_MK`
  (`166/5`) inside every `cell_candidate1*` / `cell_candidate2*` leaf cell while
  flattening `cell_candidate3*` one level into `array_region_iii`'s column-shared
  `Nwell` (enabling unmodified hierarchical `run_mode=deep` Foundry `gf180mcu.lvs`
  to match 100%), and routes top-level `RSEL`/`CSEL` horizontal trunks on
  `0.54 µm` `Metal3` (`ANT.* = 0`).

Fixed sub-block placements across all three variants:
- `antifuse_digital_top`: mirrored about the x-axis (the post-A2 routes bring
  their signal pins out on the south edge), lower-left `(56.000, 56.000) µm`
  (`(56.000, 56.000)–(344.790, 344.790) µm` for `N = 32`;
  `(56.000, 56.000)–(330.280, 330.280) µm` for `N = 3`).
- `demo_legs`: `(276.000, 380.000)–(424.960, 448.800) µm`.

## Digital build and tied inputs

All three variants place the post-A2 routes, which carry the `bd_detect`
capture input. [`macro_config.py`](macro_config.py) (`DIGITAL_DIR`) is the one
table that the placed GDS, the reference CDL and the `klt lvs` reference read;
`macro_manifest.json` records each variant's paths and SHA-256 digests under
`variant_digital_macros`.

- `bd_detect` (no breakdown front end here, #818) and `pump_ready` (no on-die
  pump) are tied to digital `VSS` inside the macro by a `Metal5` bar `6 µm`
  above the digital block, as `layout/run3_standalone` ties them to its ring.
  `pump_en` is left open. None of the three is a boundary pin: the 25-pin
  interface and the zero bondpad openings are unchanged. With `bd_detect` held
  low, the A2 capture never sees a detect event on this macro.
- Each post-A2 route contains three `2 nm` square `Metal1` boxes off the
  `0.005 µm` grid. The generator drops them from the placed copy, and stops if
  one is not covered by the cell's other `Metal1`, so the merged geometry is
  unchanged. The files under `rtl/pnr/` are not modified.

## Emitted views

| File | Purpose |
|---|---|
| `antifuse_macro.gds` | `0.001 µm` DBU GDSII stream (`0` shapes on `37/0`, `0/0` `PR_bndry`, drawn + `46/10` and `81/10` pin shapes and labels). |
| `antifuse_macro.lef` | `VERSION 5.7`, `CLASS BLOCK`, `SIZE 896.000 BY 1274.000`, `SYMMETRY X Y`, exact `Metal4`/`Metal5` `PIN` ports, per-pin `ANTENNAGATEAREA`/`ANTENNADIFFAREA`, and `Metal1`–`Metal5` `OBS` protecting all internal routes. |
| `antifuse_macro.v` | `(* blackbox *)` Verilog/SystemVerilog module with `` `ifdef USE_POWER_PINS `` guard on `VDD`/`VSS`. |
| `antifuse_macro.lib` | Blackbox Liberty timing/power stub matching `gf180mcu_fd_sc_mcu7t5v0` units and `VDD`/`VSS` `pg_pin` definitions. |
| `antifuse_macro.cdl` | Native GF180D CDL reference netlist matching all 25 macro ports in exact order. |
| `macro_manifest.json` | Machine-readable record of macro dimensions, sub-block bboxes, per-master cell counts, 25-pin coordinates, and view SHA-256 digests. |

The delivered stream is the revision selected in [`layout/delivered.json`](../delivered.json), today the tracked file linked in the table. A later revision over 5 MB as produced is held in the artifact store and published as a release asset ([delivery rules](../DELIVERY.md)).

## 25-pin perimeter table

All `Metal4` vertical pins sit on exact `0.560 µm` OpenROAD vertical routing
tracks; all `Metal5` horizontal pins sit on exact `0.900 µm` OpenROAD
horizontal routing tracks. `VDD` and `VSS` expose both `560 µm` wide South-East
`Metal5` bars (for vertical `Metal4` top-level PDN straps and East ring access)
and `232 µm` tall West `Metal4` bars (for horizontal `Metal5` top-level PDN
straps).

| Pin | Dir | LEF Use | Side | Layer | Primary `RECT` `(x0, y0, x1, y1)` (µm) | Label `(x, y)` (µm) | Active variants |
|---|---|---|---|---|---|---|---|
| `VDD` | `INOUT` | `POWER` | EAST (+WEST PDN) | `Metal5` (+`Metal4`) | `(336.000, 70.000, 896.000, 74.000)` | `(892.000, 72.000)` | All 3 |
| `VSS` | `INOUT` | `GROUND` | EAST (+WEST PDN) | `Metal5` (+`Metal4`) | `(336.000, 34.000, 896.000, 38.000)` | `(892.000, 36.000)` | All 3 |
| `clk` | `INPUT` | `SIGNAL` | SOUTH | `Metal4` | `(83.440, 0.000, 84.560, 8.000)` | `(84.000, 4.000)` | All 3 |
| `rst_n` | `INPUT` | `SIGNAL` | SOUTH | `Metal4` | `(111.440, 0.000, 112.560, 8.000)` | `(112.000, 4.000)` | All 3 |
| `sclk` | `INPUT` | `SIGNAL` | SOUTH | `Metal4` | `(139.440, 0.000, 140.560, 8.000)` | `(140.000, 4.000)` | All 3 |
| `mosi` | `INPUT` | `SIGNAL` | SOUTH | `Metal4` | `(167.440, 0.000, 168.560, 8.000)` | `(168.000, 4.000)` | All 3 |
| `miso` | `OUTPUT` | `SIGNAL` | SOUTH | `Metal4` | `(195.440, 0.000, 196.560, 8.000)` | `(196.000, 4.000)` | All 3 |
| `miso_oe` | `OUTPUT` | `SIGNAL` | SOUTH | `Metal4` | `(223.440, 0.000, 224.560, 8.000)` | `(224.000, 4.000)` | All 3 |
| `cs_n` | `INPUT` | `SIGNAL` | SOUTH | `Metal4` | `(251.440, 0.000, 252.560, 8.000)` | `(252.000, 4.000)` | All 3 |
| `busy` | `OUTPUT` | `SIGNAL` | SOUTH | `Metal4` | `(279.440, 0.000, 280.560, 8.000)` | `(280.000, 4.000)` | All 3 |
| `VPP` | `INOUT` | `SIGNAL` | EAST | `Metal5` | `(888.000, 142.400, 896.000, 145.600)` | `(892.000, 144.000)` | All 3 |
| `VDDH_I` | `INOUT` | `SIGNAL` | EAST | `Metal5` | `(888.000, 179.100, 896.000, 180.900)` | `(892.000, 180.000)` | All 3 |
| `VDDH_II` | `INOUT` | `SIGNAL` | EAST | `Metal5` | `(888.000, 215.100, 896.000, 216.900)` | `(892.000, 216.000)` | `array_32x32` (NC in `region_i`/`demo_top`) |
| `VDDH_III` | `INOUT` | `SIGNAL` | EAST | `Metal5` | `(888.000, 251.100, 896.000, 252.900)` | `(892.000, 252.000)` | `array_32x32` (NC in `region_i`/`demo_top`) |
| `VCLAMP` | `INOUT` | `SIGNAL` | EAST | `Metal5` | `(888.000, 287.100, 896.000, 288.900)` | `(892.000, 288.000)` | All 3 |
| `IREF` | `INOUT` | `SIGNAL` | EAST | `Metal5` | `(888.000, 323.100, 896.000, 324.900)` | `(892.000, 324.000)` | All 3 |
| `LEG_VDD` | `INOUT` | `SIGNAL` | EAST | `Metal5` | `(888.000, 359.100, 896.000, 360.900)` | `(892.000, 360.000)` | All 3 |
| `VDDL` | `INOUT` | `SIGNAL` | EAST | `Metal5` | `(888.000, 395.100, 896.000, 396.900)` | `(892.000, 396.000)` | All 3 |
| `VSS_ANALOG` | `INOUT` | `SIGNAL` | EAST | `Metal5` | `(888.000, 431.100, 896.000, 432.900)` | `(892.000, 432.000)` | All 3 |
| `PLG_I` | `INOUT` | `SIGNAL` | NORTH | `Metal4` | `(671.160, 1266.000, 672.840, 1274.000)` | `(672.000, 1270.000)` | All 3 |
| `BLG_I_MON` | `INOUT` | `SIGNAL` | NORTH | `Metal4` | `(699.160, 1266.000, 700.840, 1274.000)` | `(700.000, 1270.000)` | All 3 |
| `PLG_II` | `INOUT` | `SIGNAL` | NORTH | `Metal4` | `(727.160, 1266.000, 728.840, 1274.000)` | `(728.000, 1270.000)` | `array_32x32` (NC in `region_i`/`demo_top`) |
| `BLG_II` | `INOUT` | `SIGNAL` | NORTH | `Metal4` | `(755.160, 1266.000, 756.840, 1274.000)` | `(756.000, 1270.000)` | `array_32x32` (NC in `region_i`/`demo_top`) |
| `PLG_III` | `INOUT` | `SIGNAL` | NORTH | `Metal4` | `(783.160, 1266.000, 784.840, 1274.000)` | `(784.000, 1270.000)` | `array_32x32` (NC in `region_i`/`demo_top`) |
| `BLG_III` | `INOUT` | `SIGNAL` | NORTH | `Metal4` | `(811.160, 1266.000, 812.840, 1274.000)` | `(812.000, 1270.000)` | `array_32x32` (NC in `region_i`/`demo_top`) |

## Reproduction and verification

From the repository root:

```sh
# Regenerate and byte-compare the committed default (array_32x32) macro views:
uv run --no-project --script layout/antifuse_macro/generate.py --check

# Export another hot-swap variant with identical outline and pin coordinates:
uv run --no-project --script layout/antifuse_macro/generate.py --variant region_i --output /tmp/antifuse_macro_region_i

# Run full offline 5-view parity, physical connectivity, DRC, antenna, and LVS verification:
uv run --no-project --script layout/antifuse_macro/verify.py --variant all

# Same, one variant at a time, also requiring the negative controls to fail and
# rewriting lvs_evidence/<variant>.json:
for v in array_32x32 region_i demo_top; do
  uv run --no-project --script layout/antifuse_macro/verify.py --variant "$v" --controls --record
done
```

The controls are: the tie bar removed from the stream (connectivity probe and
`klt lvs`), and the reference netlist taken from the pre-A2 build (`klt lvs`).
Each must be rejected by the expected failure: the probe by an open on `VSS`
alone, `klt lvs` by a completed comparison with errors at the top-level stage.
A crashed or unreadable run is an error, not a rejection. `--record` always runs
the controls.

The `klt lvs` reference is built from the exported `antifuse_macro.cdl`: every
instance and device of every subcircuit under the top cell, so an edit inside an
exported body is compared against the layout. Native CDL states total transistor
width only, so the finger counts (`nf`) alone come from elsewhere: the SPICE
sources, plus the two fingers of `pg_n06` in `array_32x32` and `region_i`, whose
compact selectors fold it (`demo_top` places the unfolded cell).

`klt lvs` checks how capacitors and resistors are connected, not their size: it
reports their dimensions as not compared, and an exported resistor of twice the
drawn length still matches. The recorded `match` does not cover those values.

These runs are long. On the fleet, run one shard per variant from a commit:

```sh
python3 <2am>/infra/aws/repo-script-submit.py --source-dir . \
    --script layout/antifuse_macro/fleet_verify.sh \
    --shard="--variant array_32x32" --shard="--variant region_i" --shard="--variant demo_top" \
    --shard-output 0:layout/antifuse_macro/lvs_evidence/array_32x32.json \
    --shard-output 1:layout/antifuse_macro/lvs_evidence/region_i.json \
    --shard-output 2:layout/antifuse_macro/lvs_evidence/demo_top.json \
    --pip uv --needs pdk:gf180mcuD --wait-for-capacity 600
```

### Results per variant

Recorded in [`lvs_evidence/`](lvs_evidence/) with `klt` 0.9.2. Each record
binds its result to the SHA-256 of the digital GDS and routed Verilog read and
of the macro GDS and CDL checked. Every variant: curated `klt drc` clean,
`klt precheck` pass, 0 opens and 0 shorts.

| Variant | `klt lvs` | Matched devices | Tie removed: probe / LVS | Pre-A2 reference: LVS errors |
|---|---|---:|---|---:|
| `array_32x32` | `match`, 0 errors | 3,510 (array) + 9,992 (top) | rejected / rejected (4 errors) | 16,212 |
| `region_i` | `match`, 0 errors | 11,040 | rejected / rejected (4 errors) | 16,321 |
| `demo_top` | `match`, 0 errors | 9,412 | rejected / rejected (4 errors) | 16,282 |

Only the `array_32x32` views are committed; the other two are regenerated from
the same sources by the commands above. The checks are single-process runs with
no simulation: `array_32x32` with its controls took about 50 minutes, the other
two together about 30.
