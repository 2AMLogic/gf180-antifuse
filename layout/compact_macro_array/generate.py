# /// script
# requires-python = ">=3.10"
# dependencies = ["klayout==0.30.13"]
# ///
"""Draw the compact-macro cell array: 64 rows x 176 columns of the bias record's cell (issue #929).

    layout/compact_macro_array/generate.py [--rows R --groups G] --output DIR
    layout/compact_macro_array/generate.py --check

DIR receives ``compact_array.gds``; ``--check`` regenerates the full array and
byte-compares the committed ``layout/compact_macro_array/compact_array.gds``.

WHAT IS DRAWN
-------------
The cell of the PROPOSED bias record (spec/compact-macro-bias-decision.md
section 2), in the 64 x 176 organization of the PROPOSED organization record
(spec/compact-macro-decision.md section 2), in the arrangement that record's
section 2.1 implies:

- word (row, group) = 22 cells on one word line and one plate line;
- a word's 22 capacitors share one p-well (LVPWELL) inside one deep n-well
  (DNWELL); both wells and both capacitor diffusions are tied to the word's
  PL; the deep n-well has its own P+ guard ring at the substrate (DN.3), and
  nothing of the plate is shared with VB or with another word;
- the 22 access devices sit in the substrate beside their word's deep n-well,
  each in the PDK PCell's own P+ ring; their bulk is VB, the substrate;
- rows stack in y, the eight words of a row sit side by side in x, block 0
  (groups 0-3) west of block 1 (groups 4-7).

The access device is the PDK `nfet_10v0_asym` PCell at w = 4 um, l = 0.6 um,
which draws two 4 um gate fingers sharing the centre drain: 8/0.6 um in two
fingers, as the record asks. The PCell is read from the committed
`layout/cell_candidate2/cell_candidate2.gds` (its `nfet_10v0_asym` cell, the
stock PCell as klt 0.10.0 instantiates it), not regenerated. The drain, the
PCell's centre COMP stripe between the two fingers, faces the capacitor gate
(CN); the two outer stripes are the sources (BL). That is the opposite of
the Candidate 2 cell, whose drain faces BL.

WHY THE PITCH IS WHAT IT IS
---------------------------
Three stock-deck rules set the row pitch, and none of them is a wiring rule:

- MDN.14: the PCell's MVSD marker (its drift region) stays 6.0 um from any
  DNWELL, so one row of access devices sits between each pair of words' wells
  with 6.0 um clear on both sides.
- LPW.3: DNWELL encloses the LVPWELL by 2.5 um on every side.
- DN.2b / DF.18: two words' wells are 5.42 um apart at different potential
  and the P+ ring that DN.3 asks for sits 2.5 um outside its well.

The stock deck is the only judge: nothing is waived and no rule is switched
off. `drc.py` runs it and `native_lvs.py` compares the result with the
committed schematic netlists.

Per-cell wiring, all of it inside one leaf placed beside each PCell:

- CN  drain -> capacitor gate on Metal2 over Via1, straight down in x;
- BL  both sources on a Metal2 bar, leaving the cell upward on Metal2 along
      the column to the cell of the next row;
- WL  both gate pads on Metal3 over stacked Via1/Via2, one track per word;
- PL  Metal1 inside the well: the capacitor diffusions, the p-well tap and the
      deep n-well tap of a word;
- VB  the substrate rings, labelled on the DN.3 ring.
"""
from __future__ import annotations

import argparse
import hashlib
import sys
import tempfile
from pathlib import Path

import klayout.db as db

HERE = Path(__file__).resolve().parent
LAYOUT = HERE.parent
sys.path.insert(0, str(LAYOUT))
from gds_helpers import write_gds  # noqa: E402

TOP = "compact_array"     # the layout's top cell carries the schematic's name: design/netlists/compact_array.spice
WORD_CELL, WIRE_CELL, CAP_CELL, ACC_CELL = "compact_word", "cell_wire", "cell_cap", "nfet_10v0_asym"
ACC_SOURCE = LAYOUT / "cell_candidate2" / "cell_candidate2.gds"

ROWS, GROUPS, BITS = 64, 8, 22
COMP, NPLUS, PPLUS, POLY, CONTACT, METAL1, VIA1, METAL2, VIA2, METAL3 = (
    (22, 0), (32, 0), (31, 0), (30, 0), (33, 0), (34, 0), (35, 0), (36, 0), (38, 0), (42, 0))
DNWELL, LVPWELL, MOS_CAP_MK = (12, 0), (204, 0), (166, 5)

# --- x ---------------------------------------------------------------------------------------
PX = 6.3               # um, column pitch: the PCell is 5.8 um wide with 0.5 um between rings
X_DN = (-5.1, 138.1)   # um, the word's DNWELL, about the first and last PCell centres (0, 21 * PX)
X_LV = (-2.6, 135.6)   # um, the word's LVPWELL: the taps' ends + 0.6
X_TAP = (-2.0, 135.0)  # um, both taps and the diffusion strap
# --- y, from the word's DNWELL bottom edge ----------------------------------------------------
Y_DN = (0.0, 8.2)      # um, the DNWELL
Y_NSD = (0.72, 1.22)   # um, the deep n-well's N+ tap (DF.4b: 0.62 inside the DNWELL)
Y_PSD = (2.68, 3.18)   # um, the p-well's P+ tap, inside the LVPWELL (Y_LV)
Y_LV = (2.5, 5.7)      # um, the LVPWELL: LPW.3 gives it 2.5 um of DNWELL below it
Y_CAP = 4.5            # um, the capacitor island's centre; W = 1.0 um spans 4.0 .. 5.0
Y_ACC = 16.8           # um, the PCell centre: its MVSD bottom (Y_ACC - 2.5) sits 6.1 um above the DNWELL top
ROW_PITCH = 25.3       # um: the next row's DNWELL bottom is 6.0 um above this row's MVSD top (19.3), as MDN.14 asks
WELL_GAP = 7.2                                    # um between two words' wells: DN.2b asks 5.42; this keeps their rings apart
WORD_PITCH = X_DN[1] - X_DN[0] + WELL_GAP         # um, origin to origin: the next well starts at X_DN[0] of the next word
RING_GAP, RING_W = 2.6, 0.6                   # um, the DN.3 P+ ring: 2.5 um (DF.18) clear of the DNWELL
TRACE, PAD, CUT = 0.5, 0.42, 0.26             # um, Metal2/Metal3 route width, via pad, via cut


def box(x0, y0, x1, y1):
    """A rectangle in micrometres."""
    return db.DBox(x0, y0, x1, y1)


def region(dbox):
    """A micrometre box as a Region on the layout's 1 nm grid."""
    return db.Region(dbox.to_itype(0.001))


def at(x, y):
    """A pure translation in micrometres, on the layout's 1 nm grid."""
    return db.Trans(round(x * 1000), round(y * 1000))


def put(cell, layer, shape):
    cell.shapes(layer).insert(shape)


def contacts(cell, layer, xs, ys):
    for x in xs:
        for y in ys:
            put(cell, layer, box(x - 0.11, y - 0.11, x + 0.11, y + 0.11))


def frange(a, b, step):
    out, n = [], 0
    while a + n * step <= b + 1e-9:
        out.append(round(a + n * step, 3))
        n += 1
    return out


def via(cell, cut_layer, upper_layer, x, y):
    put(cell, cut_layer, box(x - CUT / 2, y - CUT / 2, x + CUT / 2, y + CUT / 2))
    put(cell, upper_layer, box(x - PAD / 2, y - PAD / 2, x + PAD / 2, y + PAD / 2))


def load_access(layout):
    """The stock nfet_10v0_asym PCell (w = 4, l = 0.6) as the committed Candidate 2 cell carries it."""
    source = db.Layout()
    source.read(str(ACC_SOURCE))
    if source.dbu != layout.dbu:
        raise ValueError(f"{ACC_SOURCE} is at dbu {source.dbu}, this layout at {layout.dbu}")
    pcell = source.cell(ACC_CELL)
    if pcell is None:
        raise ValueError(f"no {ACC_CELL} cell in {ACC_SOURCE}")
    leaf = layout.create_cell(ACC_CELL)
    leaf.copy_tree(pcell)
    return leaf


def build_cap(layout):
    """One NMOS capacitor, W/L = 1.0/0.28 um, origin at the island centre: diffusion on PL, gate on CN."""
    cap = layout.create_cell(CAP_CELL)
    L = layout.layer
    put(cap, L(*COMP), box(-0.7, -0.5, 0.7, 0.5))                       # W = 1.0 um along y
    put(cap, L(*NPLUS), box(-0.86, -0.74, 0.86, 0.74))                   # NP.5a: 0.23 um past the gate ends
    put(cap, L(*POLY), box(-0.14, -1.0, 0.14, 1.1))                     # L = 0.28 um along x
    put(cap, L(*POLY), box(-0.4, 1.1, 0.4, 1.6))                        # gate pad, clear of the island
    put(cap, L(*MOS_CAP_MK), box(-0.8, -0.6, 0.8, 0.6))
    contacts(cap, L(*CONTACT), (-0.5, 0.5), (-0.27, 0.23))              # source and drain
    put(cap, L(*CONTACT), box(-0.11, 1.24, 0.11, 1.46))                 # gate contact
    put(cap, L(*METAL1), box(-PX / 2, -0.45, PX / 2, 0.45))             # diffusion strap, PL, cell to cell
    put(cap, L(*METAL1), box(-0.21, 1.14, 0.21, 1.56))
    via(cap, L(*VIA1), L(*METAL2), 0.0, 1.35)                           # CN lands here on Metal2
    return cap


def build_wire(layout):
    """The per-cell wiring about one access PCell's centre; the capacitor sits at (0, Y_CAP - Y_ACC)."""
    wire = layout.create_cell(WIRE_CELL)
    L = layout.layer
    cap_y = Y_CAP - Y_ACC
    # CN: the lower centre drain contact at (0, -0.235) down to the capacitor's gate via.
    # It leaves downward only: the BL bar sits above it at +0.705.
    via(wire, L(*VIA1), L(*METAL2), 0.0, -0.235)
    put(wire, L(*METAL2), box(-TRACE / 2, cap_y + 1.35 - TRACE / 2, TRACE / 2, -0.235 + TRACE / 2))
    # BL: both source contacts at (±1.73, 0.705) on one bar; the column runs from the row's
    # lower boundary (this row's well band) through the via to the row's upper boundary, where
    # the next row's segment takes over.
    for x in (-1.73, 1.73):
        via(wire, L(*VIA1), L(*METAL2), x, 0.705)
    put(wire, L(*METAL2), box(-1.73 - TRACE / 2, 0.705 - TRACE / 2, 1.73 + TRACE / 2, 0.705 + TRACE / 2))
    put(wire, L(*METAL2), box(-1.73 - TRACE / 2, -Y_ACC, -1.73 + TRACE / 2, ROW_PITCH - Y_ACC + TRACE / 2))
    # WL: both gate pad contacts at (±0.635, 2.91) up to the word's Metal3 track.
    for x in (-0.635, 0.635):
        via(wire, L(*VIA1), L(*METAL2), x, 2.91)
        via(wire, L(*VIA2), L(*METAL3), x, 2.91)
    return wire


def build_word(layout, acc, cap, wire):
    """One word: 22 cells, their wells, the wells' taps, the DN.3 ring and the WL track."""
    L = layout.layer
    word = layout.create_cell(WORD_CELL)
    for i in range(BITS):
        x = i * PX
        for leaf, y in ((acc, Y_ACC), (wire, Y_ACC), (cap, Y_CAP)):
            word.insert(db.CellInstArray(leaf.cell_index(), at(x, y)))
    # Wells of the plate: one deep n-well per word, one p-well inside it.
    put(word, L(*DNWELL), box(X_DN[0], Y_DN[0], X_DN[1], Y_DN[1]))
    put(word, L(*LVPWELL), box(X_LV[0], Y_LV[0], X_LV[1], Y_LV[1]))
    # The p-well's P+ tap and the deep n-well's N+ tap, both on PL.
    for (y0, y1), imp in ((Y_PSD, PPLUS), (Y_NSD, NPLUS)):
        put(word, L(*COMP), box(X_TAP[0], y0, X_TAP[1], y1))
        put(word, L(*imp), box(X_TAP[0] - 0.16, y0 - 0.16, X_TAP[1] + 0.16, y1 + 0.16))
        put(word, L(*METAL1), box(X_TAP[0] - 0.1, y0 - 0.1, X_TAP[1] + 0.1, y1 + 0.1))
        contacts(word, L(*CONTACT), frange(X_TAP[0] + 0.25, X_TAP[1] - 0.25, 0.5), ((y0 + y1) / 2,))
    # PL joins the taps to the diffusion straps between cells and at both ends.
    for x in [-1.5, *(i * PX + 3.15 for i in range(BITS - 1)), (BITS - 1) * PX + 2.3]:
        put(word, L(*METAL1), box(x - 0.25, Y_NSD[0] - 0.1, x + 0.25, Y_CAP + 0.45))
    # DN.3: a closed P+ ring around the deep n-well, at the substrate (VB).
    inner = box(X_DN[0] - RING_GAP, Y_DN[0] - RING_GAP, X_DN[1] + RING_GAP, Y_DN[1] + RING_GAP)
    outer = box(X_DN[0] - RING_GAP - RING_W, Y_DN[0] - RING_GAP - RING_W,
                X_DN[1] + RING_GAP + RING_W, Y_DN[1] + RING_GAP + RING_W)
    # Region(DBox) would truncate to whole micrometres: go through the 1 nm grid.
    ring = region(outer) - region(inner)
    for layer in (COMP, METAL1):
        word.shapes(L(*layer)).insert(ring)
    word.shapes(L(*PPLUS)).insert(region(outer.enlarged(0.16, 0.16)) - region(inner.enlarged(-0.16, -0.16)))
    y_lo, y_hi = outer.bottom + 0.3, outer.top - 0.3      # the ring's contact rows, 0.3 inside its outer edge
    x_lo, x_hi = outer.left + 0.3, outer.right - 0.3
    contacts(word, L(*CONTACT), frange(x_lo, x_hi, 0.5), (y_lo, y_hi))
    contacts(word, L(*CONTACT), (x_lo, x_hi), frange(y_lo + 0.5, y_hi - 0.5, 0.5))
    # VB: the word's rings on one conductor. Metal1 straps join each access device's
    # ring to its neighbour's along the row and the chain to the word's guard ring;
    # the guard ring's left arm takes a Via1 from the array's Metal2 return, and a
    # Metal3 strap over the row, on a Via1 from the first access ring and a Via2
    # from the return, joins the words of the row.
    y_ring = Y_ACC - 3.05
    x_vb = X_DN[0] - RING_GAP - RING_W / 2
    for i in range(BITS - 1):
        put(word, L(*METAL1), box(i * PX + 2.57, y_ring - 0.15, (i + 1) * PX - 2.57, y_ring + 0.15))
    put(word, L(*METAL1), box(-2.65, Y_DN[1] + RING_GAP + 0.2, -2.35, Y_ACC - 3.86 + 0.5))
    via(word, L(*VIA1), L(*METAL2), x_vb, 4.1)
    put(word, L(*METAL1), box(-0.3, Y_ACC + 3.6, 0.3, Y_ACC + 4.3))
    via(word, L(*VIA1), L(*METAL2), 0.0, Y_ACC + 4.05)
    via(word, L(*VIA2), L(*METAL3), 0.0, Y_ACC + 4.05)
    put(word, L(*METAL3), box(x_vb - PAD / 2, Y_ACC + 4.05 - TRACE / 2, WORD_PITCH + x_vb + PAD / 2, Y_ACC + 4.05 + TRACE / 2))
    # WL: one Metal3 track over the word's 22 cells.
    put(word, L(*METAL3), box(-4.5, Y_ACC + 2.91 - TRACE / 2, (BITS - 1) * PX + 0.635 + PAD / 2, Y_ACC + 2.91 + TRACE / 2))
    return word


def label(top, layout, layer, text, x, y):
    top.shapes(layout.layer(layer[0], 10)).insert(db.Text(text, round(x * 1000), round(y * 1000)))


def build(rows=ROWS, groups=GROUPS):
    layout = db.Layout()
    layout.dbu = 0.001
    acc = load_access(layout)
    word = build_word(layout, acc, build_cap(layout), build_wire(layout))
    top = layout.create_cell(TOP)
    x_vb = X_DN[0] - RING_GAP - RING_W / 2
    for r in range(rows):
        for g in range(groups):
            top.insert(db.CellInstArray(word.cell_index(), at(g * WORD_PITCH, r * ROW_PITCH)))
            if g == 0:   # the row's strap meets the return at its west end
                via(top, layout.layer(*VIA2), layout.layer(*METAL3), x_vb, r * ROW_PITCH + Y_ACC + 4.05)
            x, y = g * WORD_PITCH, r * ROW_PITCH
            label(top, layout, METAL3, f"WL_{r}_{g}", x - 4.0, y + Y_ACC + 2.91)
            label(top, layout, METAL1, f"PL_{r}_{g}", x - 1.5, y + (Y_NSD[0] + Y_NSD[1]) / 2)
            label(top, layout, METAL1, "VB", x - 8.0, y - RING_GAP - RING_W / 2)
    # VB return: one Metal2 trunk down the west edge, on the Via1 of every west word's guard ring.
    top.shapes(layout.layer(*METAL2)).insert(
        box(x_vb - TRACE / 2, -RING_GAP - RING_W - 0.16, x_vb + TRACE / 2, (rows - 1) * ROW_PITCH + Y_ACC + 4.05 + TRACE / 2))
    for g in range(groups):
        for b in range(BITS):
            x = g * WORD_PITCH + b * PX - 1.73
            # The bit line leaves the array's south edge on Metal2 and is named there.
            top.shapes(layout.layer(*METAL2)).insert(box(x - TRACE / 2, -RING_GAP - RING_W - 0.16, x + TRACE / 2, Y_ACC + 0.705 + TRACE / 2))
            label(top, layout, METAL2, f"BL_{g * BITS + b}", x, -RING_GAP - RING_W / 2)
    return layout


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--rows", type=int, default=ROWS)
    parser.add_argument("--groups", type=int, default=GROUPS)
    parser.add_argument("--output", type=Path, help="directory that receives <TOP>.gds")
    parser.add_argument("--check", action="store_true", help="regenerate the full array and byte-compare the committed GDS")
    args = parser.parse_args(argv)
    if args.check:
        committed = HERE / f"{TOP}.gds"
        if not committed.is_file():
            sys.exit(f"missing {committed}")
        with tempfile.TemporaryDirectory(prefix="compact-array-check-") as tmp:
            new = Path(tmp) / committed.name
            write_gds(build(), new)
            if sha(new) != sha(committed):
                sys.exit(f"DRIFT: {committed.name} differs from a fresh generation")
        print(f"OK: {committed.name} sha256 {sha(committed)}")
        return 0
    if not args.output:
        parser.error("--output is required (or --check)")
    layout = build(args.rows, args.groups)
    args.output.mkdir(parents=True, exist_ok=True)
    out = args.output / f"{TOP}.gds"
    write_gds(layout, out)
    print(f"wrote {out} sha256 {sha(out)} bbox {layout.top_cell().dbbox()} dbu {layout.dbu}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
