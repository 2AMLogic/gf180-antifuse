# Candidate 1 cell pitch (issue #924, part 2 of #922)

The smallest pitch at which one drawn Candidate 1 cell tiles clean on the
stock `open_pdks` native deck is **7.315 × 3.905 µm = 28.565 µm² per cell**.
It is the same with and without the BL, WL, PL and body wiring. One 5 nm
step below it fails on each axis: 7.31 × 3.905 µm on the capacitor seam and
7.315 × 3.90 µm on the row seam. [Record](pitch-sweep.json) · [Sweep](sweep.py) · [Tile generator](tile.py)

| Quantity | Value |
| --- | ---: |
| Smallest clean pitch, devices only | 7.315 × 3.905 µm |
| Smallest clean pitch, with the Region I wiring | 7.315 × 3.905 µm |
| Area per cell at that pitch | 28.565 µm² |
| Cell array for 11,264 bits at that pitch | 321,757 µm² (0.322 mm²) |
| Region I pitch of the same cell, 7.62 × 5.7 µm | 43.434 µm²; 489,241 µm² (0.489 mm²) for 11,264 bits |
| `array_32x32` device rectangle, 148 µm² per bit | 1.663 mm² for 11,264 bits |

The two `array_32x32` figures are different scopes. The 148 µm² per bit is
the whole device rectangle of the characterization array (0.151162 mm² over
1,024 bits) with its selectors and its three regions of different cells. A
cell array has no periphery. The like-for-like comparison is the Region I
pitch, which uses this same cell; the new pitch is 34 % smaller than it.

## The cell and the arrangement

- **Drawn variant.** `cell_candidate1`, grid point `C1_Amin_Gmin`: thin-oxide
  NMOS capacitor W = 1.0 µm, L = 0.28 µm, in series with `nfet_06v0` W = 0.42
  µm, L = 0.70 µm. Its committed GDS is read unchanged.
- **Access-device assumption.** The access device stays this 6.0 V Minimum
  device. The program bias scheme (#925) may replace it, and with it the
  pitch.
- **Outline and rings.** The cell outline is 8.44 × 4.96 µm. Each device sits
  in its own P+ tap ring, and the rings of abutting cells are merged by the
  Region I routine (`array_32x32/compact/taps.py`), with LVPWELL added on
  each capacitor island as the array assembly does. The pitch is smaller than
  the outline in both axes because the rings interlock:
  - alternate columns are mirrored, so one access ring arm serves a column
    pair and one capacitor ring arm serves two neighbouring pairs;
  - at the minimum row pitch the north ring of one row merges with the south
    ring of the next. Rows are not mirrored.
- **Test array.** 6 × 6 cells, tiled in x and y with that mirroring, so every
  interior cell has all four neighbours.

## What each tile carries

| Wiring | Content |
| --- | --- |
| `none` | Devices, rings and LVPWELL only. This is a device-only pitch. |
| `region_i` | The Region I wiring on the Region I metals: each cell lands BL on Metal4, WL on Metal3, PL on MetalTop (Metal5) and VB on Metal2 through a via ladder. BL runs down each column on Metal4; WL, PL and VB run along each row on Metal3, MetalTop and Metal2; a Metal4 body bus west of the array collects the VB row tracks. The three row tracks run over the cells. |

The VB row track sits at 3.05 µm above the cell origin, inside the row. Region
I puts it at 4.55 µm, in the next row's ring band; that position is recorded
too (`body-wired-*`).

## Results

Clean means no native marker on geometry this repository draws. Every tile
was run on the full deck; nothing is waived and no rule is switched off.
[Tile streams](tiles) · [Raw reports and logs](drc)

| Series | Clean | Failed, with the marker that fails it |
| --- | --- | --- |
| Control: Region I arrangement, 7.62 × 5.7 µm, no wiring; Region I wiring with its own 4.55 µm body track; Region I wiring with the 3.05 µm track | all three | none |
| Access-access seam only (row pitch 5.7 µm) | 7.48 µm (interlock 0.28 µm) | 7.46 µm: `DF.3a_MV` |
| Capacitor-capacitor seam only (row pitch 5.7 µm) | 7.46 µm (interlock 0.32 µm) | 7.44 µm: `NP.3cii`, `PP.3a` |
| Both seams, column pitch 7.315 µm | access interlock 0.29 µm, capacitor 0.32 µm | 0.285 µm: `NP.3cii`; 0.295 µm: `DF.3a_MV` |
| Both seams, column pitch 7.31 µm | none | 0.29 µm split: `NP.3cii`; 0.30 µm split: `DF.3a_MV` |
| Both seams, column pitch 7.32 µm | 0.285 µm split | not applicable |
| Row pitch, column pitch 7.62 µm, no wiring | 3.905 µm and 4.90 µm | 3.90 µm: `PP.12` |
| Row pitch, column pitch 7.62 µm, with wiring | 3.905, 4.70 and 5.00 µm | 3.90 µm: `PP.12`; 4.80 and 4.90 µm: `M1.2a` |
| Region I's 4.55 µm body track, column pitch 7.62 µm | 5.20 µm | 5.10 µm: `M2.2a` |
| Both axes at the minimum, no wiring | 7.315 × 3.905 µm | 7.31 × 3.905 µm: `NP.3cii`; 7.315 × 3.90 µm: `PP.12` |
| Both axes at the minimum, with wiring | 7.315 × 3.905 µm | 7.31 × 3.905 µm: `NP.3cii`; 7.315 × 3.90 µm: `PP.12` |

The seam and row sweeps were each made with the other axis at the Region I
pitch; the two minimum tiles then show the limits combine.

- **Column pitch.** The access seam takes 0.29 µm of interlock and no more
  (`DF.3a_MV`, the 0.36 µm medium-voltage COMP space, fires at 0.295 µm); the
  capacitor seam takes 0.32 µm (`NP.3cii` fires at 0.325 µm). Together that
  is 0.61 µm, half of it per cell, so the column pitch is 7.62 − 0.305 µm.
- **Row pitch.** At 3.905 µm the row seam is clean; at 3.90 µm `PP.12` reports
  on four merged ring columns.
- **Wiring.** The wiring does not move either limit, but with the 3.05 µm body
  track it opens a dirty band: at 4.80 and 4.90 µm `M1.2a` fires because the
  next row's south ring sits too close to the row's VB landing pad on Metal1
  to clear the spacing rule, yet does not touch it. At 4.70 µm they merge;
  at 5.00 µm they clear. With Region I's own 4.55 µm
  track the row pitch must be 5.20 µm or more (`M2.2a` at 5.10 µm).

### Die-level coverage markers

These are the deck's density rules, each computed over the whole layout, and
they are the only markers on a clean tile. They are settled by the die
assembly and its fill, not by the cell. Counts are the same on every tile
except where noted.

| Rule | Markers per tile | Tiles |
| --- | ---: | --- |
| `M2.4` | 1 | all 40 |
| `M3.4` | 1 | all 40 |
| `M4.4` | 1 | all 40 |
| `M5.4` | 1 | all 40 |
| `MT.3` | 1 | all 40 |
| `PL.8` | 1 | all 40 |
| `M1.4` | 1 | `control-region-i` only |
| `DCF.1b` | 1 | `control-region-i` only |

### PCell-class markers

None on any of the 40 tiles. Candidate 1 instantiates no PDK PCell, so by the
operational test of `spec/pdk-pcell-drc-exception-decision.md` every marker
that is not a die-level density rule is a finding on this repository's own
geometry.

## Toolchain

| Item | Value |
| --- | --- |
| Deck | `open_pdks` `f6eeac7dad085ffcc829ccfd721f7b4ce39edcf7`, `gf180mcuD/libs.tech/klayout/tech/drc/gf180mcu.drc`, `decks=all`, `threads=1` |
| Deck SHA-256 | `e7c7d259…`, the deck of the compact array's reference run |
| Variant | `D` (5LM, 11K top metal, MIM B) |
| KLayout | 0.30.12, `/usr/bin/klayout`, Ubuntu 24.04 x86-64, binary SHA-256 `1e67b171…`, the compact array's reference executable |
| Tile generator | Python KLayout 0.30.13 |
| Cell | `layout/cell_candidate1/cell_candidate1.gds`, SHA-256 `a706d827…` |

The deck was run the way `array_32x32/compact/repeat.py` runs it. The single
cell's own committed native report used variant `gf180mcuA` and omitted the
`mslot` decks; this sweep used variant D and all decks, as the compact array
did. Each run declared 769 rule categories (771 for `control-region-i`).

## What this does not show

- **No LVS on the tiles.** The wired tiles were checked by DRC only. DRC does
  not see nets, and the tiles carry no pin labels.
- **One executable, one platform.** All runs are from the one Ubuntu x86-64
  binary above. The macOS-only MDN and MDP rules of `array_32x32` were not
  observed.
- **A grid, not a continuum.** Pitches were stepped on the 5 nm manufacturing
  grid around each limit; 5 nm below the minimum fails, and nothing between
  was drawn.
- **The limit belongs to this cell's rings.** The two full P+ tap rings and
  the gap between them set the pitch: each ring is 0.42 µm of COMP on every
  side of its device, and 0.78 µm of the cell's 8.44 µm width is the field
  gap between the two rings. A cell drawn for the macro without per-device
  rings would be smaller; that was not drawn or measured here.
- **No fill, no periphery.** The density rules above fire on every tile by
  construction, and the area figures are cell arrays only.

## Files and reproduction

| Path | Content |
| --- | --- |
| `tile.py` | Draws one 6 × 6 test array for a pitch, seam interlock and wiring. |
| `sweep.py` | The candidate table; draws each tile, runs the deck and keeps the record; `--check` regenerates every tile. |
| `pitch-sweep.json` | The record: parameters, stream and report digests, marker counts by rule and class per tile, toolchain identity. |
| `tiles/<name>.gds` | The committed test array of each candidate. |
| `drc/<name>.lyrdb.gz`, `drc/<name>.log.gz` | The native deck's raw report and log for each candidate. |
| `tests/test_compact_cell_pitch.py` | Re-derives every verdict from the committed reports and checks the area arithmetic. |

From the repository root with the pinned `open_pdks` install and a standalone
`klayout`:

```sh
export PDK_ROOT="$HOME/.ciel/ciel/gf180mcu/versions/f6eeac7dad085ffcc829ccfd721f7b4ce39edcf7"
uv run --no-project --script layout/compact_cell_pitch/sweep.py --output "$(mktemp -d)/sweep"
uv run --no-project --script layout/compact_cell_pitch/sweep.py --check
uv run --no-project --with klayout==0.30.13 python -m unittest tests/test_compact_cell_pitch.py
```

The 32 × 32 characterization array, its splits and Run 3 do not change.
