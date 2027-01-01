# Compact-macro periphery (issue #933, part 8b of #922)

The periphery of [`compact_periphery.spice`](../../design/netlists/compact_periphery.spice)
(#932), placed and routed by [`generate.py`](generate.py) about the
[#929 array](../compact_macro_array/README.md) and pitch-matched to it:

- all 512 `WL`, 512 `PL` and 176 `BL` face the array at its row, column and word
  pitch, in its order ([`interface.json`](interface.json));
- the **native GF180D LVS is a strict match** and the stock DRC deck returns
  **no marker on geometry this repository draws** (the decks are not clean:
  see [DRC](#drc));
- the outline is **4531.54 × 2448.55 µm (11.10 mm²)**, 9.14 mm² without the
  array's footprint: 12 % and 14 % under the PR #999 layout (#996). It is still
  many times the die's 1.362 mm² reserve. #930 owns the outline decision;
- the supplies are sized far above signal wiring but **do not meet the stated
  voltage-drop budgets**: see [Supplies](#supplies).

[GDS (gzipped)](compact_periphery.gds.gz) · [DRC record](drc/drc.json) ·
[LVS record](lvs/result.json) · [Interface check](interface.json) ·
[Measurements](measurements.json) · [Supply analysis](supply.json)

## Floorplan

The stream is in the **array's coordinates**: place both at the origin, with no
rotation or mirroring. The array sits in the notch of a U.

| Region | What it holds |
| --- | --- |
| West, rows 0 to 63 | one slice per array row: that row's predecoder and the word drivers of groups 0 to 3 |
| East, rows 0 to 63 | the same slice cell mirrored: groups 4 to 7 |
| South | the 176 bit-line drivers, row and group decoder, control, sense path and cascode bias |
| Outer side of each slice stack | a Metal2 strip: row selects, shared slice nets, and 8 µm `VSS` and `VDD` and 2 µm `VPP` columns |
| Under the south block | the 4 µm Metal3 bus that joins the two `VPP` columns |

A slice is 25.3 µm high, the array's row pitch, and 1.58 mm wide. Its devices
stack in columns with no two pins at one x, so any pin reaches any track by a
straight Metal2 riser. Each net takes one horizontal track: Metal3 in the upper
part of the row, Metal4 below it. The netlist is unchanged from #932, and there
is one slice cell, placed 128 times.

In the south block the cascode bias, control, decoder and sense path share the
first row, the cascode bias next to the `VPP` column that feeds it; the 176
bit-line drivers fill the rows above, ordered by bit and then group so that a
row carries few `BITSEL` and `SIN` nets. The control block is placed in netlist
order, which keeps connected gates together.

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

Measured from the stream by [`measure.py`](measure.py), against the same
measurement of the PR #999 stream.

| Region | #999 mm² | now mm² | change |
| --- | ---: | ---: | ---: |
| Row slices, west and east, routing included | 5.317 | 5.377 | +1 % |
| South block, routing included | 5.181 | 3.592 | **−31 %** |
| Strips, interface margins, `VPP` bus, logic stubs, empty corners | 0.153 | 0.173 | +13 % |
| Array footprint inside the U (not periphery) | 1.954 | 1.954 | 0 |
| **Outline** | **12.605** | **11.096** | **−12 %** |
| Outline without the array | 10.651 | 9.142 | −14 % |
| Width × height, µm | 4494.53 × 2804.55 | 4531.54 × 2448.55 | +37, −356 |

| Block | One cell (µm) | Count | Total (mm²) | #999 total (mm²) |
| --- | --- | ---: | ---: | ---: |
| `compact_word_driver`, devices only | 235.8 × 22.3 | 512 | 2.689 | 2.689 |
| `compact_predecoder`, devices only | 615.6 × 23.0 | 128 | 1.808 | 1.808 |
| `compact_decode` | 653.2 × 215.4 | 1 | 0.141 | 0.183 |
| `compact_control` | 2083.4 × 256.9 | 1 | 0.535 | 0.808 |
| `compact_bl_driver` | 164.9 × 30.4 | 176 | 0.881 | 0.881 |
| `compact_sense` | 730.6 × 192.2 | 1 | 0.140 | 0.158 |
| `compact_cas` | 447.5 × 114.5 | 1 | 0.051 | 0.030 |

The word-driver and predecoder cells hold no wiring, which runs over them in
the slice. The level shifter and limiter are inside `compact_word_driver`.

Tradeoffs and unmet goals:

- **Supply sizing costs 0.27 mm².** The same placement drawn with 0.3 µm
  supplies measured 4494.53 × 2409.05 µm (10.83 mm², south block 3.406 mm²).
  That is an intermediate build, not a committed stream. The Metal5 straps over
  the slices cost no area; the strap tracks and supply columns grow the south
  block, and the strip columns add 37 µm of width.
- **The 1.362 mm² reserve is not approached** (#930, OI-4). The array alone is
  1.954 mm², and the row slices are unchanged in this increment: they are now
  the largest region.

## Supplies

`VDD` and `VSS` run on Metal5 straps over every row slice (6 and 3 µm) and
south-block channel (6 µm), tapped about every 10 µm into the thin track that
reaches the pins, with 4 µm Metal4 columns between a block's straps and 8 µm
Metal2 columns in the strips. `VPP` has a 2 µm strap over the cascode bias and
south channels, 2 µm strip columns and a 4 µm bus. A device is still reached by
a 0.3 µm Metal2 riser through single via cuts.

[`supply.py`](supply.py) extracts each rail from the emitted stream into a
resistor network and solves it; [`supply.json`](supply.json) records the loads,
limits, resistances, and the worst current density and via current by layer.
It first checks that each pin's net holds every device terminal of the rail
(`TERMINALS`: 22,650 `VDD`, 24,243 `VSS`, 2,051 `VPP`: 2,049 Via1 landings and the two cascode
capacitors' top plates), and the expected MIM plates
(`ELECTRODES`: those two tops on `VPP`; 523 bottom plates on `VSS`, 512 of them
the slew capacitors'), so that a branch lost in
extraction is refused and cannot lower a reported drop. A plate is one electrode
however many of its cuts survive. A change to the devices
must update these counts.

**Loads.** No record holds a `VDD` or `VSS` current. They are a bound computed
from the committed netlists, not a simulation: every gate charges once per
operation (the fast ones within 5 ns), plus 200 µA of static current per sensed
column and the inhibited bit lines' dividers. Of the 200 µA, `VDD` delivers
100 µA to each of the two PFET sources of a sense slice (`XMPI`, `XMPO`) and
`VSS` takes 100 µA from the source of `XMNO`; both are drawn at those terminals.
In a read the selected word's 22 cell legs (2.2 mA) return to `VSS` through that
word's plate clamp (`XMclamp`, two sources); every one of the 512 words is
solved, the drop is the worst word's and each element's current its largest over
the words. The sense reference and the switching current are spread evenly over
their block's terminals. `VSS` also returns the
33 µA the unselected word drivers draw from `VPP` during a pulse. Each broadcast net is charged to
the block that drives it: `PSEL`, `PREL`, `RDG`, `RPOR` and `PINH` to control,
`GSEL_*` to the decoder. `VPP` uses the schematic bench's
whole-macro figures (472 µA peak, 120 µA during a pulse), ×1.25 because five
ss 85 °C corners are incomplete. `compact_cas` puts two 15 pF MIM top plates on
`VPP`, each fed by three Via4 cuts. They are terminals: the peak is also tried
at them, each is charged 52.5 µA in a mode of its own (the 2.5 µs ramp with the
other plate held still, an upper bound), and neither draws sustained current.
The plate itself is one node. Each of the 523 bottom plates on `VSS` (the
`CAS`-to-`VSS` capacitor's among them) returns its marked area's charge in a
peak mode of its own, all at once, as if swinging 8.75 V in 2.5 µs (0.31 mA in
total, an upper bound); it sets no drop figure.

**The `VSS` straps load `VPP`.** The Metal5 `VSS` straps run over the slices'
Metal4 `VPP` tracks (94,530 µm² in plan view), at most 20.1 pF with fringe at
the PDK's maximum capacitance corner. Over the bench's 2.5 µs ramp to 8.75 V that
is 70 µA, which `supply.py` adds to the `VPP` and `VSS` ramp load: it changes no
drop figure above, and `VPP` current with it (660 µA) stays within 1.4 × the
record's 472 µA peak. The current scales inversely with the ramp time, so a
faster `VPP` edge than the bench's needs it rechecked (#931).

**Limits.** Sheet and via resistance are the technology LEF's maximum corner,
metal raised to 125 °C (×1.35). Current limits are the LEF's DC figures
(0.67 mA/µm on Metal2 to Metal4, 1.5 on Metal5, 0.18 mA per cut) derated ×0.6
to 125 °C, applied to the sustained current. Budgets: 75 mV peak and 30 mV
sustained on each of `VDD` and `VSS` (5 % of the 3.0 V minimum for the pair at
peak); 100 mV and 50 mV on `VPP`.

| Rail | Pin to worst load, Ω | Peak drop, mV (budget) | Sustained drop, mV (budget) | Worst sustained current / limit |
| --- | --- | ---: | ---: | --- |
| `VDD` | 87–299 | 2140 (75) | 347 (30) | Metal4: 1.13 / 0.402 mA/µm (margin 0.35) |
| `VSS` | 83–305 | 2101 (75) | 500 (30) | Via2 and Via3: 2.32 / 0.108 mA (margin 0.04) |
| `VPP` | 239–885 | 141 (100) | 102 (50) | Via1 to Via3: 0.11 / 0.108 mA (margin 0.98) |

The resistances include the device's own Via1 cut. The #999 stream measured
1884–2918 (`VDD`), 1885–2905 (`VSS`) and 3605–4232 Ω (`VPP`) with an earlier
analysis that left that 15 Ω cut out and ranked taps by a spread load, so those
figures are low by at least that much.

**Not met.** All three rails exceed both budgets, and the current limit is
exceeded in places (margins under 1 in `supply.json`, listed in `over_limit`):

- the sustained `VDD` figure is set by the sense bank's assumed 4.5 mA through
  about 260 Ω, mostly the 0.3 µm wiring inside the block;
- the sustained `VSS` figure is set by the 2.2 mA cell return through the
  selected clamp's single riser cuts and 0.3 µm wiring;
- the peak figure adds about 17 mA of control switching, which a resistive
  analysis charges to the wires although on-die capacitance would supply part of
  an edge of a few ns. None is drawn or assumed;
- sustained `VPP` is limited by the 0.46 µm track that runs 1.6 mm along a row
  slice; its peak figure is the whole 0.59 mA placed on a capacitor plate, at the
  end of that plate's single-cut feed.

The currents are bounds and the result may be pessimistic by a large factor;
a simulated or extracted `VDD` current is the first thing #931 should supply.
Meeting these budgets needs wider distribution inside the blocks and slices,
or a relaxed budget backed by such currents.

**What the DC limits ask for.** `supply.json` → `rails.*.sustained.required`
lists, per block and layer, every element over its derated DC limit: the width
or the parallel cut count that would carry its worst current. `slice` is all
metal above the south block, strip columns included; `distribution` is south
block metal outside every cell. The largest are:

| Where | Now → needed (`VDD` / `VSS`) |
| --- | --- |
| Word clamp, Via2 and Via3 (`VSS`) | single cut → 22 cuts |
| Word clamp, Via1 (`VSS`) | single cut → 12 cuts |
| Word clamp, 0.3 µm Metal2 and Metal3 (`VSS`) | → 5.77 and 3.03 µm |
| Slice Metal4 and Via4 on the return path (`VSS`) | 0.46 µm → 3.37 µm; single cut → 5 cuts |
| Metal2 above the south block | 8 µm → 14.18 / 14.55 µm |
| Metal4 columns between the blocks | 8 µm → 14.18 / 14.51 µm; 4 µm → 11.22 µm |
| Sense block and distribution, Via2 and Via3 | single cut → 2 cuts |
| Terminal cuts in the slices, Via1 (`VPP`) | single cut → 2 cuts |
| Sense block, 0.3 µm Metal2 to Metal4 | → 0.40 to 0.69 µm |
| Sense block, 4 µm Metal4 | → 5.66 µm |

The clamp figures apply to all 512 word drivers, since any word can be selected.
These are first-order: widening one path moves current, so rerun `supply.py`
after any change. Peak limits are not enforced; their entries carry
`"enforced": false`, and a margin below 1 there is not a pass.

## What is not done

- **The supply budgets are not met** ([Supplies](#supplies)), and no
  decoupling capacitance is drawn.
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

**`klt lvs` does not match** ([`klt-lvs/summary.json`](klt-lvs/summary.json)).
The word-driver result was repeated on this generator with klt
0.10.15.dev961 and is unchanged. **The full-periphery run was not repeated**:
its recorded verdict is of the PR #999 stream (klt 0.10.15.dev615), where it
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

The supply pins moved with the wider strips (`VDD` at x = −1662.77, `VSS` at
−1653.77, `VPP` at (−1672.77, −814.75)); every logic pin moved too, because
the south block is shorter. Array-side pins are where they were. #934 must
take the new stream and coordinates.

This follows organization record §6, taking the west edge as the one facing
the pump. §6 does not fix `VDD` and `VSS`.

### `VPP` to 3.3 V pin spacing (OI-1)

**Stated: at least 10 µm between `VPP` metal and any logic pin's access
area.** The access area is the pin's metal within 0.5 µm of its label: for a
logic pin, the southernmost 0.5 µm of its Metal2 stub. **#934 must connect to a
logic pin there, from the south, and draw nothing on the stub further north.**
`interface.py` measures edge to edge, in plan view, from the whole extracted
`VPP` net (Metal1 to Metal5) to each access area, and refuses less than 10 µm
for a logic pin: **10.5 µm** to the nearest logic pin (`A_0`), 18.52 µm to the
`VDD` and `VSS` pins and 16.5 µm to the nearest array-side pin. At the top of the quoted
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

The supply routing adds these neighbours of `VPP` (#996): the Metal5 `VSS`
strap of every row slice and of the cascode-bias and south channels overlaps a
Metal4 `VPP` track in plan view, one dielectric apart, along the strap; the
`VPP` straps run 4.4 µm from the `VDD` straps on Metal5; the strip's `VPP`
column stays 3 µm from the `VDD` column; and the slice's `VPP` track, widened to
0.46 µm, is 0.32 µm from its neighbours.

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
uv run --no-project --script $d/supply.py --check        # about 5 minutes; exits 1 while a budget is unmet
uv run --no-project --script $d/verify.py drc --output $d/drc   # about 6 minutes
uv run --no-project --script $d/verify.py lvs --output $d/lvs   # about 15 minutes
uv run --no-project --script $d/interface.py --composite /tmp/composite.gds
uv run --no-project --script $d/verify.py drc --gds /tmp/composite.gds --top compact_interface --output $d/drc/interface
python3 -m unittest discover -s tests -p 'test_compact_macro_periphery_layout.py'
uv run --no-project --with klayout==0.30.13 python -m unittest tests/test_compact_macro_periphery_interface.py
uv run --no-project --with klayout==0.30.13 --with numpy==2.3.5 --with scipy==1.16.3 \
    python -m unittest tests/test_compact_macro_periphery_supply.py
```
