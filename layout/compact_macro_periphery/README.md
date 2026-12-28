# Compact-macro periphery (issue #933, part 8b of #922)

The periphery of [`compact_periphery.spice`](../../design/netlists/compact_periphery.spice)
(#932) is placed and routed by [`generate.py`](generate.py). On the committed
stream the **native GF180D LVS is a strict match** (30,092 devices, 15,720
nets, 1,242 pins) and the stock DRC deck returns **no marker on geometry this
repository draws**. It is **4670.5 × 5615.95 µm (26.23 mm²)**: 13 times the
drawn array and 19 times the die's reserve. Area is the main layout goal and
**this layout does not meet it**. It is a correct, regenerable layout of the
netlist, not a compact or pitch-matched one. It is an intermediate layout: issue
#933 stays open for the pitch match.

[GDS (gzipped)](compact_periphery.gds.gz) · [DRC record](drc/drc.json) ·
[LVS record](lvs/result.json) · [Measurements](measurements.json)

## What is not done

- **Not pitch-matched to the array.** The array has a 25.3 µm row pitch and a
  6.3 µm column pitch. The 1,201 array-side pins (512 `WL`, 512 `PL`, 176
  `BL`, `VB`) leave the south edge from a column strip 0.7 µm apart, not at the
  array's pitch or in its order. #934 cannot abut the two; it has to route
  between them.
- **Area.** 60 % of the outline is routing channel, spacing and empty space.
- **Supplies are signal wires.** `VDD`, `VSS` and `VPP` are routed on the same
  0.3 µm tracks as any net. No electromigration or IR-drop sizing was done.
- **No guard rings** beyond each device's own body tap. The deck run here does
  not check latch-up.
- No post-layout simulation (#931), fill or macro signoff (#934).

## How it is drawn

| Item | As drawn |
| --- | --- |
| `nfet_06v0`, `pfet_06v0` | hand-drawn, one finger, a body tap column beside the source; each `pfet` in its own n-well |
| `nfet_10v0_asym` | the stock PDK PCell at w = 4 µm (8/0.6 µm in two fingers) and w = 12 µm (24/0.6 µm), committed as [`nfet_10v0_asym.gds`](nfet_10v0_asym.gds): `klt gen --pdk-pcell gf180mcu_klayoutapi/nfet_10v0_asym --pdk gf180mcuA` with `{"w": 4 or 12, "l": 0.6}` (klt 0.10.15.dev615), flattened |
| `ppolyf_u_1k_6p0` | straight 1 µm bars at their full length, stacked, one bulk tap per stack; `VDD` bulk in an n-well, `VSS` bulk on the substrate |
| MIM | FuseTop between Metal4 and Metal5 at the schematic size |
| Cells | one per netlisted block; the `cm_*` gates are flattened into their block; 128 `slice_*` cells each hold a predecoder and its four word drivers |
| Routing | Metal2 up from each pin, Metal3 tracks over each row, Metal4 trunks and Metal2 port stubs in a strip west of the rows, Metal4 bridges to break long Metal3 (ANT.16) |

## Area

Follow-up work on area and pitch is #996.

Each block's area is its cell's bounding box, routing inside it included,
times its placements (`measure.py`).

| Block | Cells | One cell (µm) | Count | Total (mm²) |
| --- | --- | --- | ---: | ---: |
| Word drivers, with level shifters and limiters | `compact_word_driver` | 178.0 × 55.1 | 512 | 5.023 |
| Row and group decoders | `compact_predecoder` | 398.8 × 69.0 | 128 | 3.626 (both rows) |
| | `compact_decode` | 208.9 × 500.3 | 1 | |
| Control | `compact_control` | 2124.6 × 380.1 | 1 | 0.808 |
| Bit-line drivers, with isolation switches | `compact_bl_driver` | 81.5 × 48.6 | 176 | 0.697 |
| Sense path | `compact_sense` | 651.1 × 221.7 | 1 | 0.144 |
| Cascode bias | `compact_cas` | 432.3 × 70.4 | 1 | 0.030 |
| Routing, spacing and empty space between blocks | | | | 15.901 |
| **Total outline** | `compact_periphery` | 4670.5 × 5615.95 | | **26.229** |

Level shifter and limiter are both inside `compact_word_driver` and are not
separate areas. Of its 668 µm of resistor body, the level shifter's `Rdiv` is
240 µm, the limiter's `Rlim` 108 µm, and the feed, isolation and bleed
resistors 320 µm.

## DRC

Variant D, `decks=all`, `open_pdks` `f6eeac7d`. Nothing is waived.

| Class | Markers |
| --- | --- |
| Geometry this repository draws | none |
| Inside the stock `nfet_10v0_asym` PCell (once per cell master) | `DF.6_MV` and `PL.4_MV`, 2 each in the w = 4 µm and w = 12 µm cells: **8, not clean** |
| Die-level density (no fill drawn; #934) | `DCF.1b`, `PL.8`, `M1.4` to `M5.4`, `MT.3` |

## LVS

**Native deck** (`verify.py lvs`, flat, top-level pin names checked, devices
combined): strict match against [`reference.cdl`](reference.cdl), which
`generate.py` translates from the committed `klt netlist` exports. The
translation does three things (any other diode card, a multiplier or an
unhandled instance parameter stops it):

- flattens the `cm_*` gates into their block;
- names the MIM class `cap_mim_2f0fF`, which is what the deck calls the
  extracted Metal4/Metal5 `cap_mim_2f0_m4m5_noshield`;
- **drops the diode cards** (next section).

**`klt lvs` does not match** (klt 0.10.15.dev615,
[`klt-lvs/summary.json`](klt-lvs/summary.json)). On one word driver with the
diode cards removed it pairs 10 of 15 devices. On the full periphery it
reached **no verdict**: it was stopped after 45 minutes, still comparing. The
native verdict is the one claimed. To rerun, concatenate the netlists the
block reaches and compare with `reference.form` `subckt-call`, `flatten_layout`,
`flatten_reference` and `combine_devices` on.

### Diode cards

| Card | What it models | Treatment |
| --- | --- | --- |
| `Dwell` (`diode_dw2ps`, 512) | the array's per-word deep n-well | drawn in #929; not periphery geometry |
| `Dpwell` (`diode_nw2ps_06v0`) | the driver's `VPP` n-well | the well of `Mpass`, drawn 3.85 × 9.4 µm; the netlist assumes 5.57 × 13.44 µm |
| `Dmwell` (`diode_nw2ps_06v0`) | the driver's `MID` n-well | two wells, `Mcasc` 3.85 × 9.4 µm and `Mhold` 3.85 × 5.4 µm; the netlist assumes one of 4.46 × 33.56 µm |

The junctions exist in silicon but carry no `diode_mk`, so the deck extracts no
device. The drawn wells are smaller than assumed. The `casc` well is tied to
`MID`, separate from the `VPP` well of `pass`; high-side resistor wells are at
`VDD`, low-side at `VSS`, and the resistors' third terminal matches in
extraction.

## Pins

| Edge | Pins |
| --- | --- |
| North | all 39 logic pins (`A`, `B`, `PROG`, `RD`, `BUSY`, `DOUT`), `VDD`, `VSS` |
| West, at its south end | `VPP` alone |
| South | `WL`, `PL`, `BL`, `VB` |

This follows organization record §6, taking the west edge as the one facing
the pump. `VB` touches no periphery device; its pin is a bare Metal2 stub.

### `VPP` to 3.3 V pin spacing (OI-1)

**Stated: at least 10 µm between `VPP` pin metal and any 3.3 V pin.** At the
top of the quoted range, 8.75 V, that is under 1 V/µm (0.01 MV/cm) across the
inter-metal dielectric, two orders of magnitude or more below the MV/cm fields
at which such oxides break down. The PDK's metal rules do not depend on
voltage and give no figure, so this is an engineering margin, not a foundry
rule, and it costs one 10 µm gap. #934 should keep it in the macro.

As drawn: the `VPP` column has 10 µm to the next column; the nearest logic pin
is 5,377 µm away and the nearest pin of any kind (`BL_175`, array side) 240 µm.
The figure covers pins only. Inside the block `VPP` wires run beside other nets
at the routing space (0.3 µm or so, about 0.3 MV/cm).

## Inputs that can still move

The organization, bias and sense records are PROPOSED, OI-7 (`DOUT` hold) is
open and could change the control circuit, and #932's grid has five ss 85 °C
corners incomplete. `measurements.json` records the digest of every netlist
this stream was drawn from. After a netlist change, regenerate.

## Reproduce

From the repository root, with the pinned `open_pdks` under `PDK_ROOT` and a
`klayout` executable:

```sh
d=layout/compact_macro_periphery
uv run --no-project --script $d/generate.py --check      # about 1 minute
uv run --no-project --script $d/measure.py --check
uv run --no-project --script $d/verify.py drc --output $d/drc   # about 8 minutes
uv run --no-project --script $d/verify.py lvs --output $d/lvs   # about 11 minutes
python3 -m unittest tests/test_compact_macro_periphery_layout.py
```
