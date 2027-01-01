# Compact-macro periphery (issue #933, part 8b of #922)

The periphery of [`compact_periphery.spice`](../../design/netlists/compact_periphery.spice)
(#932), placed and routed by [`generate.py`](generate.py) about the
[#929 array](../compact_macro_array/README.md) and pitch-matched to it:

- all 512 `WL`, 512 `PL` and 176 `BL` face the array at its row, column and word
  pitch, in its order ([`interface.json`](interface.json));
- the **native GF180D LVS is a strict match** and the stock DRC deck returns
  **no marker on geometry this repository draws** (the decks are not clean:
  see [DRC](#drc));
- the outline is **4494.53 × 2804.55 µm (12.61 mm²)**, 10.65 mm² without the
  array's footprint. That is 48 % of the 26.23 mm² of the PR #997 layout, and
  still many times the die's 1.362 mm² reserve. #930 owns the outline decision.

[GDS (gzipped)](compact_periphery.gds.gz) · [DRC record](drc/drc.json) ·
[LVS record](lvs/result.json) · [Interface check](interface.json) ·
[Measurements](measurements.json)

The delivered stream is the revision selected in [`layout/delivered.json`](../delivered.json), today the tracked file linked above. A later revision over 5 MB as produced is held in the artifact store and published as a release asset ([delivery rules](../DELIVERY.md)).

## Floorplan

The stream is in the **array's coordinates**: place both at the origin, with no
rotation or mirroring. The array sits in the notch of a U.

| Region | What it holds |
| --- | --- |
| West, rows 0 to 63 | one slice per array row: that row's predecoder and the word drivers of groups 0 to 3 |
| East, rows 0 to 63 | the same slice cell mirrored: groups 4 to 7 |
| South | the 176 bit-line drivers, row and group decoder, control, sense path and cascode bias |
| Outer side of each slice stack | a Metal2 strip: row selects, shared slice nets and `VPP` |
| Under the south block | the Metal3 bus that joins the two `VPP` columns |

A slice is 25.3 µm high, the array's row pitch, and 1.58 mm wide. Its devices
stack in columns with no two pins at one x, so any pin reaches any track by a
straight Metal2 riser. Each net takes one horizontal track: Metal3 in the upper
part of the row, Metal4 below it. The netlist is unchanged from #932, and there
is one slice cell, placed 128 times.

## Array interface

| Net | Edge and layer of the periphery pin | Offset from the array's label | Spacing |
| --- | --- | --- | --- |
| `BL_0` to `BL_175` | south block's north edge, Metal2 | 0, 0 | 6.3 µm in a word, 150.4 µm word to word |
| `WL_<r>_<g>`, groups 0 to 3 | west of the array, x = −11.5, Metal3 | y: 0, −0.7, −1.4, −2.1 µm for g = 0 to 3 | 25.3 µm row to row, per group |
| `WL_<r>_<g>`, groups 4 to 7 | east of the array, x = 1198.5, Metal3 | the same for g = 4 to 7 | 25.3 µm |
| `PL_<r>_<g>` | as `WL` | y: +0.18, +0.88, +1.58, +2.28 µm within a side | 25.3 µm |
| `VB` | south block's north edge, Metal2, x = −8.0 | on the array's return trunk | one pin |

[`interface.py`](interface.py) reads both streams, pairs every pin by name and
refuses a wrong pitch, offset or group order. It then draws the routes listed
below into a scratch composite, extracts the metal connectivity (Metal1 to
Metal5; a Via4 on a FuseTop stops at the plate) and requires each periphery pin
to reach its own array conductor and no other pin's: 1,201 matched, no short,
no open. Both blocks are also probed inside themselves, away from the abutment
and the added routes, and all 512 labelled `VB` rings are probed, so one
block's metal cannot hide a break in the other's. `VB` is the shared substrate return. No periphery
device touches it, so its pin is a Metal2 stub that abuts the array's trunk.

The array's word and plate lines are local to each word, so a pin at the edge
cannot reach groups 1 to 3 or 4 to 6 on the array's own layers. **#934 still has
to draw:**

| Nets | Route |
| --- | --- |
| `BL`, `VB` | none: the periphery's Metal2 stubs overlap the array's metal |
| 512 `WL` | Metal4 from the pin over the array to its word; Via3 onto a Metal3 stub up to the word's track (drop at 9.45 µm from the word's origin) |
| 512 `PL` | the same Metal4; a via stack onto the word's Metal1 plate strap (drop at 3.15 µm) |

The array draws nothing on Metal4. These routes are `stitch()` in
`interface.py` and are not in either committed stream. `interface.py
--composite OUT.gds` writes the composite for a deck run.

## Area

Measured from the stream by [`measure.py`](measure.py).

| Region | mm² |
| --- | ---: |
| Row slices, west and east, routing included | 5.317 |
| South block, routing included | 5.181 |
| Strips, interface margins, `VPP` bus, logic stubs, empty corners | 0.153 |
| Array footprint inside the U (not periphery) | 1.954 |
| **Outline** (4494.53 × 2804.55 µm) | **12.605** |
| For comparison: the PR #997 outline, which held no array (4670.5 × 5615.95 µm) | 26.229 |

| Block | One cell (µm) | Count | Total (mm²) | PR #997 total (mm²) |
| --- | --- | ---: | ---: | ---: |
| `compact_word_driver`, devices only | 235.8 × 22.3 | 512 | 2.689 | 5.023 |
| `compact_predecoder`, devices only | 615.6 × 23.0 | 128 | 1.808 | 3.522 |
| `compact_decode` | 1044.5 × 175.1 | 1 | 0.183 | 0.104 |
| `compact_control` | 2124.6 × 380.1 | 1 | 0.808 | 0.808 |
| `compact_bl_driver` | 164.9 × 30.4 | 176 | 0.881 | 0.697 |
| `compact_sense` | 1403.3 × 112.7 | 1 | 0.158 | 0.144 |
| `compact_cas` | 432.3 × 70.4 | 1 | 0.030 | 0.030 |

The word-driver and predecoder cells no longer hold their wiring, which runs
over them in the slice, so these two rows do not compare like with like. Level
shifter and limiter are inside `compact_word_driver`.

Tradeoffs:

- Matching the row pitch removes the long routes from the drivers to one edge
  and most of #997's 15.9 mm² of channel, spacing and empty space. Its cost is a
  periphery on three sides of the array and slices 1.58 mm wide, so the outline
  is 3.7 times the array's width.
- The bit-line drivers became one narrow stack each, with no Metal4, so the 176
  bit lines can rise on Metal4 at the array's columns. They and the decoder are
  larger than in #997.
- The south block is about as large as both slice stacks together and is mostly
  routing channel. It is the next place to recover area (#996).

## What is not done

- **Supplies are signal wires.** `VDD`, `VSS` and `VPP` are 0.3 µm tracks with
  no electromigration or IR-drop sizing (#996).
- **No guard rings** beyond each device's own body tap. The deck run here does
  not check latch-up.
- The `WL` and `PL` routes over the array, fill and macro signoff are #934.
  Post-layout simulation is #931. The routes add up to 0.6 mm of Metal4 to a
  word, which no simulation here includes.

## How devices are drawn

| Item | As drawn |
| --- | --- |
| `nfet_06v0`, `pfet_06v0` | hand-drawn, one finger, a body tap column beside the source; each `pfet` in its own n-well. An `nfet` wider than 16 µm (the driver's 24 µm clear device) is two 12 µm halves, which LVS combines |
| `nfet_10v0_asym` | the stock PDK PCell at w = 4 µm (8/0.6 µm in two fingers) and w = 12 µm (24/0.6 µm), committed as [`nfet_10v0_asym.gds`](nfet_10v0_asym.gds): `klt gen --pdk-pcell gf180mcu_klayoutapi/nfet_10v0_asym --pdk gf180mcuA` with `{"w": 4 or 12, "l": 0.6}` (klt 0.10.15.dev615), flattened. It is not rotated: the deck checks `MDN.10d` in x only |
| `ppolyf_u_1k_6p0` | straight 1 µm bars at their full length, stacked, one bulk tap per stack; `VDD` bulk in an n-well, `VSS` bulk on the substrate |
| MIM | FuseTop between Metal4 and Metal5 at the schematic size; in a slice, above its Metal4 tracks |

## DRC

Variant D, `decks=all`, `open_pdks` `f6eeac7d`. Nothing is waived.

| Class | Markers |
| --- | --- |
| Geometry this repository draws | none |
| Inside the stock `nfet_10v0_asym` PCell | `DF.6_MV` 8, `PL.4_MV` 8: **16, not clean** |
| Die-level density (no fill drawn; #934) | `DCF.1b`, `PL.8`, `M1.4`, `M2.4`, `M3.4`, `M4.4`, `M5.4`, `MT.3`: 1 each, 8 |
| **Total** ([`drc/drc.json`](drc/drc.json)) | **24** |

PR #997 reported 8 PCell markers. The count is per cell variant: the east slices
are mirrored, so the deck now reports the same two markers in the w = 4 µm and
w = 12 µm cells in both orientations.

The composite of array, periphery and the proposed #934 routes
([`drc/interface/drc.json`](drc/interface/drc.json)) has 44 markers and none on
drawn geometry: the 16 above, the array's own 20 PCell-class markers (`CO.4`,
`DF.6_MV`, `PL.4_MV`) and the 8 density rules.

## LVS

**Native deck** (`verify.py lvs`, flat, top-level pin names checked, devices
combined): a **strict match** (30,092 devices, 15,720 nets, 1,242 pins) against [`reference.cdl`](reference.cdl), which
`generate.py` translates from the committed `klt netlist` exports. The
translation does three things (any other diode card, a multiplier or an
unhandled instance parameter stops it):

- flattens the `cm_*` gates into their block;
- names the MIM class `cap_mim_2f0fF`, which is what the deck calls the
  extracted Metal4/Metal5 `cap_mim_2f0_m4m5_noshield`;
- **drops the diode cards** (next section).

The reference has 1,243 top-level ports. The deck pairs 1,242: `VB` reaches no
device and is purged from both sides, so it is checked by `interface.py`
instead.

**`klt lvs` does not match** (klt 0.10.15.dev615,
[`klt-lvs/summary.json`](klt-lvs/summary.json)). On the full periphery it
reports a mismatch after about 25 minutes, pairing 6,311 of 30,092 layout
devices. On one word driver with the diode cards removed it pairs 10 of 15, and
the unpaired devices are its series chains of poly resistors, although their
combined length and width agree on both sides; the cause is not established
(reported as 2AMLogic/klayout-tools#11871).
The native verdict is the one claimed. To rerun, concatenate the netlists the
block reaches and compare with `reference.form` `subckt-call`, `flatten_layout`,
`flatten_reference` and `combine_devices` on. `generate.py --top
compact_word_driver` draws the single driver.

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
| South | all 39 logic pins (`A`, `B`, `PROG`, `RD`, `BUSY`, `DOUT`) |
| West, at its south end | `VPP` alone |
| North, top of the west strip | `VDD`, `VSS` |
| Facing the array | `WL`, `PL`, `BL`, `VB` |

This follows organization record §6, taking the west edge as the one facing
the pump. §6 does not fix `VDD` and `VSS`.

### `VPP` to 3.3 V pin spacing (OI-1)

**Stated: at least 10 µm between `VPP` metal and any logic pin's access
area.** The access area is the pin's metal within 0.5 µm of its label: for a
logic pin, the southernmost 0.5 µm of its Metal2 stub. **#934 must connect to a
logic pin there, from the south, and draw nothing on the stub further north.**
`interface.py` measures edge to edge, in plan view, from the whole extracted
`VPP` net (Metal1 to Metal5) to each access area, and refuses less than 10 µm
for a logic pin: **10.35 µm** to the nearest logic pin (`A_0`), 18.6 µm to the
`VDD` pin and 40.51 µm to the nearest array-side pin. At the top of the quoted
range, 8.75 V, 10 µm is under 1 V/µm (0.01 MV/cm), two orders of magnitude or
more below the MV/cm fields at which inter-metal oxides break down. The PDK's
metal rules do not depend on voltage and give no figure, so this is an
engineering margin, not a foundry rule. It costs an 11 µm band along the south
edge.

**The figure does not cover the stubs north of the access areas.** They are
internal wiring at 3.3 V, and they pass under the Metal3 `VPP` bus: the stub
carrying `A_0` overlaps it by 0.3 × 0.3 µm in plan view, one dielectric apart.
`VPP` reaches the east slices by that bus and the cascode bias by the south
block's routing. Inside the block `VPP` wires also run beside other nets at the
routing space (0.3 µm or so, about 0.3 MV/cm).

## Inputs that can still move

The organization, bias and sense records are PROPOSED, OI-7 (`DOUT` hold) is
open and could change the control circuit, and #932's grid has five ss 85 °C
corners incomplete. `measurements.json` records the digest of every netlist
this stream was drawn from. After a netlist change, regenerate. The generator
refuses a slice whose 64 rows are not wired alike, or one that runs out of
tracks.

## Reproduce

From the repository root, with the pinned `open_pdks` under `PDK_ROOT` and a
`klayout` executable:

```sh
d=layout/compact_macro_periphery
uv run --no-project --script $d/generate.py --check      # under 1 minute
uv run --no-project --script $d/measure.py --check
uv run --no-project --script $d/interface.py --check     # about 2 minutes
uv run --no-project --script $d/verify.py drc --output $d/drc   # about 6 minutes
uv run --no-project --script $d/verify.py lvs --output $d/lvs   # about 15 minutes
uv run --no-project --script $d/interface.py --composite /tmp/composite.gds
uv run --no-project --script $d/verify.py drc --gds /tmp/composite.gds --top compact_interface --output $d/drc/interface
python3 -m unittest discover -s tests -p 'test_compact_macro_periphery_layout.py'
uv run --no-project --with klayout==0.30.13 python -m unittest tests/test_compact_macro_periphery_interface.py
```
