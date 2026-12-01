# 3 × 3 Region I demo array with its selectors

The 190.63 × 510.36 µm macro is the Run 3 nine-bit demo array of
[`design/netlists/array_3x3.spice`](../../design/netlists/array_3x3.spice):
rows 0–2 and columns 0–2 of the 32 × 32 array, all in Region I, with the three
row and three column selection pairs around them. It is drawn by the same two
generators as the [32 × 32 addressed array](../array_32x32/README.md):
`layout/array_core/route_matrix.py` routes the nine cells as a Region I window
(`array_region_i_3x3`, placed at x = 80, y = 20 µm) and
`layout/array_32x32/generate.py` places the selectors and channels. No geometry
is drawn only for the 3 × 3. [Sizing proposal: PR #599](https://github.com/2AMLogic/gf180-antifuse/pull/599)

## The nine sites

The capacitor checkerboard is the one PR #599 describes: capacitor width at
even `row + col` is `Gmin` and at odd `row + col` is `G2x`. Access width is
held at `Amin` in every cell, as PR #599 chooses for nine sites; the
`A2x` access level of the full array is therefore absent here. Each cell is the
full array's cell at the same `(row, col)` except for that held access level,
which `design/check-array.py` enforces.

| Capacitor geometry | Leaf | Sites (`row`, `col`) | Drawn capacitor W × L | Drawn access W × L |
| --- | --- | --- | --- | --- |
| `Gmin` | `cell_candidate1` | (0,0), (0,2), (1,1), (2,0), (2,2) | 1.0 × 0.28 µm | 0.42 × 0.70 µm |
| `G2x` | `cell_candidate1_Amin_G2x` | (0,1), (1,0), (1,2), (2,1) | 2.0 × 0.28 µm | 0.42 × 0.70 µm |

Every row and every column addresses both geometries. A matched intact
control is an unprogrammed site with the same leaf as a programmed site, so
each geometry keeps one whichever site is programmed:

| Geometry | Programmed site (example) | Matched intact controls |
| --- | --- | --- |
| `Gmin` | (0,0) | (1,1), (2,2), and also (0,2), (2,0) |
| `G2x` | (0,1) | (1,0), (1,2), (2,1) |

Which sites are programmed and which stay intact is the bench plan's choice
(PR #599 keeps at least one intact control per geometry); this record states
only which cells can serve. The split axes present in the nine sites are
capacitor geometry (`Gmin`/`G2x`, 5 + 4) and the held access level (`Amin`
only). Results recorded on this array belong per geometry, never averaged
across the two.

The simulated geometry in the netlist uses a 1.0 µm capacitor length and a
0.30 µm access width; the drawn lengths and widths are 0.28 µm and 0.42 µm.
Capacitor widths are 1.0/2.0 µm and access length 0.70 µm on both sides. This
is the divergence [design/geometry-basis.json](../../design/geometry-basis.json)
already records for the Region I cells. The physical check measures the gate
crossing Comp at every placement, using MOS_CAP_MK to tell the capacitor from
the access channel, and reads back the 5 + 4 populations above.

## Verification

| Check | Result |
| --- | --- |
| Released KLT 0.9.2 LVS | 44/44 nets, 60/60 devices and 11/11 same-named public pins match. The reference is the netlist's own topology with the two leaf references at their drawn dimensions. The four informational categories (capacitor secondary parameters not compared, placeholder capacitor value, BJT class absent on both sides, flattened reference) are the ones the Region I macro records. |
| KLayout physical probe | All 29 selector and line nets reach their intended endpoints across 12 selector macros, the Region I master and the 11 public pins. The master's masks are XOR-compared against a fresh `route_matrix` output; the selectors against `layout/array_addressing/`. |
| Per-terminal matrix check | On the Region I master, all 36 cell terminals reach the intended top-level conductor, the nine storage nodes are distinct, and the drawn capacitor and access channels measure 1.0 or 2.0 µm by 0.28 µm and 0.42 µm by 0.70 µm at every placement. Split populations: `cell_candidate1` 5, `cell_candidate1_Amin_G2x` 4. |
| Region I LVS | 19/19 nets, 18/18 devices and 10/10 pins match on the master. |
| Column-select open | A Metal4 cut below the `CSEL_2` landing disconnects exactly that pin. The probe finds the open. KLT's summary verdict stays `match`: it extracts 45 nets against 44 and pairs the layout pin `CSEL_2` with no reference pin, which the check asserts instead. The 32 × 32 README records the same isolated-pin behaviour for the native deck. |
| Row-select short | A Metal5 bridge joins `RSEL_0` and `RSEL_1`. The probe finds the alias; KLT extracts 43 nets against 44 and returns mismatch. |
| Bit-line open | In the Region I master, a Metal4 cut on `BL_0` below row 1 disconnects exactly the two upper cells of column 0. The probe finds both terminals; LVS extracts 20 nets against 19 and returns mismatch. |
| Bit-line short | A Metal4 bridge joins `BL_0` and `BL_1`. The probe finds exactly that alias; LVS extracts 18 nets against 19 and returns mismatch. |
| Curated GF180 DRC | Zero findings. |
| Native GF180D DRC | Eight density findings on the standalone macro: `DCF.1b`, `M1.4`–`M5.4`, `MT.3` and `PL.8`, the same eight categories the standalone Region I and 32 × 32 macros report. No DBU, routing or device-rule finding. |

No `nfet_10v0_asym` device is in this stream: Region I addresses through
`ls_hv06` and `pg_n06`, built from `nfet_03v3`, `pfet_03v3`, `nfet_06v0` and
`pfet_06v0`. The `CO.4`, `DF.6_MV` and `PL.4_MV` findings that #338 tracks
inside the unmodified asymmetric PCell therefore cannot occur here and none is
counted. The density findings are a property of any standalone macro without
fill, not of this geometry; fill belongs to the assembled top (#636).

The LVS deck uses a placeholder capacitor value and omits secondary geometry
parameters; the comparison supports topology and the primary device sizes.
Absolute capacitance, programming yield, read margin and voltage or timing
behaviour are not claimed here. This is geometry and connectivity only.

## Outline against the sizing proposal

PR #599 sizes the nine-bit demo into a 308 × 304 µm core (93,632 µm²), which
also holds the 233.095 µm digital macro and a reserve for the analog legs.
The routed array and selectors measure 190.63 × 510.36 µm (97,290 µm²),
bounding box x 66.75–257.38 µm, y 18.77–529.13 µm, on the 0.001 µm GDS grid.

| | Width | Height |
| --- | ---: | ---: |
| PR #599 core | 308 µm | 304 µm |
| Measured array and selectors | 190.63 µm | 510.36 µm |
| Difference | −117.37 µm | +206.36 µm |

The macro is narrower and taller than the core it must fit: 117.37 µm narrower,
206.36 µm taller, and 3,658 µm² (3.9 %) larger in area than the whole core
allowance, before the digital macro or the legs are placed. The cause is the
selector placement, which this stream inherits unchanged from the 32 × 32
generator: one 80 µm strip per selection pair (`ls_hv06` 41.78 × 23.59 µm over
`pg_n06` 6.96 × 29.84 µm) in a single bank, with the routing channel above.
PR #599 assumed those six pairs pack into a 54 µm column 242 µm tall. The cell
matrix itself matches the proposal's 12 × 9 µm pitch (34.38 × 25.48 µm
including the body spine and landing overhang). The sizing record is not
edited here; the measured outline above is the input for its correction.

## Interface for the sibling blocks

Public pins are Metal5 (81/10) text at these coordinates in µm:

| Pin | x | y | Pin | x | y |
| --- | ---: | ---: | --- | ---: | ---: |
| `RSEL_0` | 228.13 | 518.88 | `CSEL_0` | 198.13 | 506.38 |
| `RSEL_1` | 238.13 | 520.13 | `CSEL_1` | 208.13 | 507.63 |
| `RSEL_2` | 248.13 | 521.38 | `CSEL_2` | 218.13 | 508.88 |
| `BLG_I` | 204.13 | 493.88 | `PLG_I` | 236.13 | 510.13 |
| `VDDH_I` | 203.13 | 522.63 | `VDDL` | 199.13 | 523.88 |
| `VSS` | 77.00 | 525.13 | | | |

The global bit and plate buses keep the Region I names `BLG_I` and `PLG_I`.
`RSEL_<r>` and `CSEL_<c>` are the logic-domain one-hot selects from the
digital macro, `VDDH_I` is the level-shifter rail, and `VDDL`/`VSS` are the
logic supplies. The program leg (#634) attaches to `BLG_I`, `PLG_I`, `VDDH_I`
and `VSS`; the digital macro (#635) drives the selects and supplies `VDDL`.
[`demo_analog`](../demo_analog/README.md) is that attachment drawn: the legs
beside this macro, `BLG_I` and `VSS` joined, `PLG_I` returned to `VSS`, with
this frame mapped as (x + 87.17, y - 18.77).
Cell (`row`, `col`) sits at x = 80 + 12·col, y = 20 + 9·row µm. Each column's
level shifter is at (116.13, 20 + 80·col) with its pass gate 38 µm above it;
row `r`'s pair is at (116.13, 260 + 80·r) and the same offset. The outline
above is what the assembled top (#635) must place; nothing here is placed
against the pad frame.

## Reproduction

From the repository root:

```sh
uv run --no-project --script layout/array_3x3/generate.py --check
uv run --no-project --script layout/array_3x3/check.py
uv run --no-project --script layout/array_region_i/generate.py --check
uv run --no-project --script layout/array_32x32/generate.py --check
```

Omit `--check` on the first command to regenerate `array_3x3.gds`,
`reference.spice` and `outline.json`. The generator draws the Region I master
into a temporary directory; only the addressed stream is committed. The two
`--check` runs after it confirm the 32 × 32 outputs are unchanged by the
shared generators. To reproduce the committed reports, with `PDK_ROOT` set to
open_pdks `f6eeac7dad085ffcc829ccfd721f7b4ce39edcf7`:

```sh
cd layout/array_3x3
uvx --from klayout-tools==0.9.2 --with klayout==0.30.13 klt lvs lvs_request.json --format json -o lvs_report.json
uvx --from klayout-tools==0.9.2 --with klayout==0.30.13 klt drc array_3x3.gds --top array_3x3 --deck gf180mcu --format json -o drc_report.json
uvx --from klayout-tools==0.9.2 --with klayout==0.30.13 klt drc array_3x3.gds --top array_3x3 --engine klayout --pdk gf180mcuD --deck-var decks=all,-mslot --format json -o drc_native_report.json
cd ../..
python3 -I rtl/scrub_report_paths.py layout/array_3x3/lvs_report.json
python3 -I rtl/scrub_report_paths.py layout/array_3x3/drc_report.json
python3 -I rtl/scrub_report_paths.py layout/array_3x3/drc_native_report.json
```

The native run used KLayout CLI 0.30.12 and the pinned open_pdks tree above;
its deck path was normalized with `rtl/scrub_report_paths.py`. It is one
capture on Linux x86-64: the 32 × 32 README records that `MDN.10c`, `MDN.5c`
and `MDP.4b` vary between KLayout builds, none fired here, and this stream
has no capture from another build to compare against. The netlist itself
regenerates through `design/regen-netlists.sh --check`.
