# Compact-macro cell array (issue #929, part 7 of #922)

The 11,264-cell array of the compact macro is drawn, netlisted and verified:
64 rows × 176 columns of the bias record's cell, 512 words of 22 cells with a
deep n-well per word, in the organization record's two blocks of 88 columns.
It measures **6.3 × 25.3 µm per cell, a drawn outline of 1203.87 × 1622.81 µm
and 173.4 µm² per bit (1.954 mm²)**. That exceeds the reserved outline of
1042.6 × 1306.4 µm (1.362 mm²) in both directions and by 43 % in area, and it
is 6.1 times the area of the #924 pitch. The stock decks return **no marker
on geometry this repository draws**, and the **native GF180D LVS matches**
22,528 devices, 12,465 nets and 1,201 top-level pins. The array rests on two
PROPOSED records; if the operator changes the access device or the plate
isolation at ratification, this layout is redrawn. [GDS](compact_array.gds) ·
[DRC record](drc/drc.json) · [LVS record](lvs/result.json) ·
[Schematic netlists](../../design/netlists/compact_array.spice)

## The cell and the organization, as drawn

| Item | As drawn | Source |
| --- | --- | --- |
| Capacitor | `cap_nmos_03v3`, W/L = 1/0.28 µm, gate on CN, both diffusions on PL, hand-drawn in `cell_cap` | bias record § 2 |
| Access device | `nfet_10v0_asym`, the PDK PCell at w = 4 µm, l = 0.6 µm: two 4 µm fingers sharing the centre drain, 8/0.6 µm in all; read from the committed `cell_candidate2.gds` (the stock PCell as klt 0.10.0 draws it) | bias record § 2 |
| Drain and sources | drain = the centre COMP stripe, under the PCell's MVSD marker, on CN; sources = the two outer stripes, on BL; gate WL; bulk the substrate, VB | bias record § 2 |
| Plate isolation | one LVPWELL (p-well) and one DNWELL (deep n-well) per word; a P+ tap in the p-well and an N+ tap in the deep n-well, both on the word's PL with the 22 diffusions; a closed P+ ring at the substrate (DN.3) around each deep n-well; no tap shared between words or with VB | bias record § 2 |
| Organization | word (row, group) = 22 cells on `WL_<row>_<group>` and `PL_<row>_<group>`; `BL_<column>` runs over 64 cells; block 0 (groups 0–3) west of block 1 (groups 4–7) | organization record § 2 |
| Ports | 512 `WL`, 512 `PL`, 176 `BL` and `VB`; no driver, selector, inhibit network or isolation switch (#932, #933) | issue boundary |

Rows stack in y and the eight words of a row sit side by side in x. Each
word's access devices stand in the substrate between the word's own deep
n-well below and the next row's above; each cell's wiring is one leaf
(`cell_wire`) placed beside its PCell: CN on Metal2 straight down from the
drain contact to the capacitor's gate, BL on Metal2 along the column, WL on
Metal3 over stacked Via1/Via2 along the word, PL on Metal1 inside the well.
**VB is routed, not left to the substrate:** Metal1 straps join each access
device's ring to its neighbour's along the row and the chain to the word's
guard ring; a Metal3 strap over each row, on a Via1 from the word's first
access ring and a Via2 from a Metal2 return down the west edge, joins the
words of the row; the return takes a Via1 on every west word's guard ring.
The test suite grows the conductor from the labelled return through the via
cuts and finds all 512 ring chains on it.

## Pitch, outline and area

| Quantity | Value |
| --- | ---: |
| Column pitch inside a word | 6.3 µm |
| Row pitch | 25.3 µm |
| Word pitch (22 columns and the well gap) | 150.4 µm |
| Cell rectangle at that pitch | 159.39 µm² |
| Drawn array outline (every shape, labels excluded) | 1203.87 × 1622.81 µm |
| Drawn array area | 1.954 mm² |
| Area per bit | 173.4 µm² |

Against the figures the issue names:

| Reference | Per cell | 11,264 cells | Outline |
| --- | ---: | ---: | --- |
| #924, 6.0 V Minimum access device, no per-word well | 28.565 µm² (7.315 × 3.905 µm) | 0.322 mm² | 1287 × 250 µm as one block |
| `array_32x32` device rectangle (selectors and three regions included) | 148 µm² | 1.667 mm² | 745.52 × 202.76 µm for 1,024 bits |
| Organization record § 6 reserve | — | — | 1042.6 × 1306.4 µm, 1.362 mm² |
| **This array** | **159.39 µm² (6.3 × 25.3 µm)** | **1.954 mm²** | **1203.87 × 1622.81 µm** |

**The outline is exceeded and that is a result, not a slip.** The array
needs 15 % more width and 24 % more height than the reserve, in the best of
its three placements: as drawn, the two 88-column blocks side by side. Stacked
as the record's section 6 words it, the blocks would be 616 × 3246 µm. Three
stock-deck rules set the row pitch, and none of them is a wiring rule:

- **MDN.14** keeps the PCell's MVSD marker (its drift region) 6.0 µm from any
  deep n-well. One row of access devices therefore sits between each pair of
  words' wells with 6.0 µm clear on both sides, and a word's plate cannot be
  shared with its neighbour's access row.
- **LPW.3** asks 2.5 µm of deep n-well around the p-well on every side.
- **DN.2b** asks 5.42 µm between two words' deep n-wells at different
  potential, **DF.18** asks 2.5 µm between a deep n-well and any P+ diffusion
  outside it, and **DN.3** asks for a closed P+ ring around every well.
  Neighbouring words' wells are therefore drawn 7.2 µm apart, which leaves
  their rings 0.8 µm from each other, touching neither in COMP nor in PPLUS
  and sharing no contact.

The column pitch is set by the PCell itself, 5.8 µm of PPLUS plus 0.5 µm to
its neighbour's ring; the capacitor, its well and the plate wiring fit under
it. A cell drawn for the macro without the PCell's own ring, or with the two
fingers of one word's 22 devices merged into one drift region, would be
smaller; neither was drawn here. No size or design-rule exception is assumed
and none is taken.

## DRC

The stock `open_pdks` GF180MCU deck, run on the committed stream the way
`array_32x32/compact/repeat.py` runs it: 28 markers, **none on geometry this
repository draws**. [Record](drc/drc.json) · [Raw database](drc/native.lyrdb.gz) · [Log](drc/native.log.gz)

| Class | Rule | Markers | Where |
| --- | --- | ---: | --- |
| Die-level density | `DCF.1b`, `M1.4`, `M2.4`, `M3.4`, `M4.4`, `M5.4`, `MT.3`, `PL.8` | 1 each | computed over the whole layout; the die assembly and its fill settle them (#930, #934) |
| PCell class | `CO.4` | 16 | inside the PDK `nfet_10v0_asym` PCell |
| PCell class | `DF.6_MV`, `PL.4_MV` | 2 each | inside the PDK `nfet_10v0_asym` PCell |
| Repository geometry | — | **0** | — |

The PCell-class markers are the same twenty the committed `cell_candidate2`
carries (`layout/README.md`, "DRC -- native-deck cross-check"), disposed of
by the operator's PDK PCell ruling (`spec/pdk-pcell-drc-exception-decision.md`).
The deck reports them once per cell master, not per placement: over the
11,264 access devices the stream places they stand for 225,280 markers,
which the record carries as `pcell_class_markers_per_placement`, expanded by
the stream's own placement count (`access_device_placements`), so a tile is
expanded by its own. MDN.10d does not appear: the
10 V devices are placed unrotated. A 3 × 2 tile and a one-word stream were
checked the same way before the full array and carry the same set.

## LVS

**Native GF180D LVS matches** (flat, devices combined, top-level pin names
checked): 22,528 devices, 12,465 nets and 1,201 same-named pins, against the
committed schematic netlists translated card by card to CDL. [Record](lvs/result.json) · [Cross-reference](lvs/compact_array.lvsdb.gz) · [Reference CDL](lvs/reference.cdl) · [Extracted netlist](lvs/compact_array.cir.gz)

| Item | Layout | Schematic | Verdict |
| --- | ---: | ---: | --- |
| Devices | 22,528: 11,264 `cap_nmos_03v3`, 11,264 `nfet_10v0_asym` | 22,528 | all Match |
| Nets | 12,465: 11,264 CN, 512 WL, 512 PL, 176 BL, VB | 12,465 | all Match |
| Top-level pins | 1,201 | 1,201 | all Match, no name difference |

- **Drain orientation.** The native deck extracts the PCell as two fingers
  and takes the MVSD-covered diffusion as the drain; with the fingers combined
  it compares one `nfet_10v0_asym` of W = 8 µm, L = 0.6 µm whose drain is on
  the CN net and whose sources are on BL, as the schematic has them. The
  test suite also reads it off the stream: the CN via is over the centre
  COMP stripe under MVSD, the two BL vias over COMP outside it.
- **One well net per word.** The 12,465 nets are exactly the schematic's, so
  no well or tap is an extra net. The test suite reads the plate off the
  stream as well: every `PL_<row>_<group>` label sits on one Metal1 island
  that carries that word's N+ tap, its P+ tap and its diffusion straps,
  touches no other word's island and reaches no substrate ring. The
  capacitor extracts at A = 0.28 µm², the 1.0 × 0.28 µm channel.
- **What the match does not establish.** The substrate is the deck's global
  `SUB`, so the native compare cannot tell a tied ring from an untied one:
  the judge showed that removing every cut of a word's deep n-well tap leaves
  the verdict `Match`. The tests therefore read the geometry: each word's two
  well taps carry 274 cuts each into implanted diffusion, a scratch copy
  with the n-well tap's cuts removed is seen as (0, 274), and every ring
  chain reaches the `VB` return on metal. The deep n-well to substrate
  junction is not a device the deck extracts.

**`klt lvs` (the released KLayout Tools 0.10.0 deck) is a mismatch, and not a
layout finding.** With both hierarchies kept, 5 errors: three on circuit
pairing (the layout's `compact_word` cell holds the PCell, the capacitor and
the wiring as leaf cells rather than `compact_cell` subcircuits, so the word
does not align with the schematic's; the hierarchy finding itself is a
warning) and two on capacitor classes the deck does not map, and 0 of the
layout's 22,528 devices and 0 of its 12,465 nets compared. The extraction
itself reads 22,528 devices and 12,465 nets, the native deck's figures.
Both `klt lvs` runs were made on the stream before the `VB` return was
routed (SHA-256 `b59b579d…`) and were not repeated on the committed one:
the causes they name are deck naming, which the return does not touch.
[Report](lvs/klt-0.10.0-hierarchical.json) · [Request](lvs/klt-0.10.0-hierarchical.request.json)

**With both sides flattened, `klt lvs` 0.10.0 is again a mismatch, and again
a deck-naming one.** Both sides count the same (22,528 devices, 12,465 nets,
1,201 pins) but 0 devices pair: 68,610 errors. The KLT deck extracts a
capacitor inside a deep n-well as its own class, `cap_nmos_03v3_dn`, where the
PDK models and the schematic say `cap_nmos_03v3` (the native deck's default
folds the deep-well capacitor into `cap_nmos_03v3`, which is why it matches),
and it extracts the access PCell as `nfet` where the reference card, with its
area and perimeter expressions, reads as `NFET`: 11,264 unmatched on each
side for each cause, and 23,552 nets unmatched in their wake. About 40
minutes, most of it in extraction. Nothing in the mismatch points at the
geometry; the native verdict above is the one claimed.
[Summary](lvs/klt-0.10.0-flat.summary.json) · [Report](lvs/klt-0.10.0-flat.json.gz) · [Request](lvs/klt-0.10.0-flat.request.json)

## Toolchain

| Item | Value |
| --- | --- |
| Decks | `open_pdks` `f6eeac7dad085ffcc829ccfd721f7b4ce39edcf7`, `gf180mcuD/libs.tech/klayout/tech/drc/gf180mcu.drc` (SHA-256 `e7c7d259…`) and `.../lvs/gf180mcu.lvs` (`09a4f1f1…`) |
| DRC switches | `variant=D`, `decks=all`, `threads=1`; 771 categories declared; 6.1 s |
| LVS switches | `variant=D` (5LM, 11K top metal, MIM B), `run_mode=flat`, `top_lvl_pins`, `combine`, `purge`, `purge_nets` |
| KLayout | 0.30.12, `/usr/bin/klayout`, Ubuntu 24.04 x86-64, binary SHA-256 `1e67b171…`, the compact array's reference executable |
| Generator | Python KLayout 0.30.13 wheel, 1 nm grid |
| Stream | `compact_array.gds`, SHA-256 `7b4ef0af…` |
| Access PCell | `layout/cell_candidate2/cell_candidate2.gds`, cell `nfet_10v0_asym`, SHA-256 `eee4f6b4…` |

## What this does not show

- **Both records are PROPOSED.** The bias record's section 2 still carries
  the heading "not yet a handoff"; this array reads it as the handoff its
  own header names ("#926 to #932 build against it") and the issue's curation
  confirms. A change to the access device or the plate isolation at
  ratification redraws this layout and remeasures the pitch.
- **52 cold supply-loss corners are provisional** in the bias record
  (section 8). That is an open rating item; nothing here resolves it.
- **No fill, no periphery, no die.** The density rules fire on the bare
  array by construction; the outline above is the cells' own.
- **One platform.** Both decks ran on the one Ubuntu x86-64 executable
  above. The macOS-only MDN and MDP rules `array_32x32` reports were not
  observed.
- **Plate isolation is shown to be buildable, not shown to work.** The
  record's reopen condition (a plate that cannot be built and verified this
  way) is not met on the stock decks; whether the isolation holds voltage is
  a device question for the bias record's screens, not a layout verdict.

Reproduce the `klt lvs` cross-checks from `layout/compact_macro_array/lvs/`,
where the requests resolve the committed stream and the committed
concatenation of the three schematic netlists (about 40 minutes each, most of
it extraction):

```sh
uvx --from klayout-tools==0.10.0 --with klayout==0.30.13 klt lvs klt-0.10.0-flat.request.json --format json > flat.json
uvx --from klayout-tools==0.10.0 --with klayout==0.30.13 klt lvs klt-0.10.0-hierarchical.request.json --format json > hierarchical.json
```

## Files and reproduction

| Path | Content |
| --- | --- |
| `generate.py` | Draws the array; `--rows R --groups G` draws a tile, `--check` byte-compares the committed GDS |
| `drc.py` | Runs the native deck on a stream and records the markers by rule and class |
| `native_lvs.py` | Translates the committed netlists to CDL, runs the native deck, reads every circuit pair |
| `compact_array.gds` | The committed stream, top cell `compact_array` |
| `drc/` | `drc.json`, the raw database and the log |
| `lvs/` | `result.json`, the cross-reference, the reference CDL, the extracted netlist and the logs; the two `klt lvs` requests, their reports and `klt-reference.spice` |
| `tests/test_compact_macro_array.py` | Re-derives every verdict from the committed records and the stream |

From the repository root with the pinned `open_pdks` install and a standalone
`klayout`:

```sh
export PDK_ROOT="$HOME/.ciel/ciel/gf180mcu/versions/f6eeac7dad085ffcc829ccfd721f7b4ce39edcf7"
uv run --no-project --script layout/compact_macro_array/generate.py --check
uv run --no-project --script layout/compact_macro_array/drc.py \
  --gds layout/compact_macro_array/compact_array.gds --output "$(mktemp -d)/drc"
uv run --no-project --script layout/compact_macro_array/native_lvs.py --output "$(mktemp -d)/lvs" --run-mode flat
uv run --no-project --with klayout==0.30.13 python -m unittest tests/test_compact_macro_array.py
python3 -I design/compact_macro/check_array.py
```

The 32 × 32 characterization array, its splits and Run 3 do not change.
