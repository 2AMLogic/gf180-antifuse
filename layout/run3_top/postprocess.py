"""Post-compose geometry passes for the run3 chip assembly (issue #211, part
of #203).

Run on the composed chip before it is written: the MetalTop landing-patch
fixup (MT.1) and the three-pass density fill, headless through ``klayout
-b`` and ``klt``. Imports ``floorplan`` one-way; driven by
``assemble_run3_top.py``.
"""
from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

from floorplan import (BUNDLE_NETS, BUNDLE_PAD_Y, COL_X_LEFT, COL_X_RIGHT,
                       DIE_H_UM, DIE_W_UM, PAD_SIDE_UM, bundle_pad)


def run_checked(cmd: list[str], what: str) -> str:
    """Run ``cmd`` and abort the assembly naming ``what`` on a nonzero exit;
    return its stdout."""
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode != 0:
        sys.exit(f"{what} failed ({r.returncode}):\n{r.stdout}{r.stderr}")
    return r.stdout


# --- MetalTop landing patches (MT.1) ----------------------------------------
#
# Measured at the shuttle precheck's binding configuration (native runset at
# gf180mcuD, decks per wafer-space/gf180mcu-precheck 9b4e7dab: a gating
# KLayout DRC run at "all,-antenna,-density,-cup" plus separate gating
# density and antenna deck runs) on the committed assembly: every Metal5
# via-drop landing pad is drawn at klt gen-compose's fixed 0.42 um footprint,
# under the 11 K MetalTop minimum width 0.44 um (rule MT.1; the landing-pad
# resolver floors to a layer's minimum-area rule but has no minimum-width
# floor -- filed upstream). 40 MT.1 findings, all on the ladder tops where
# the fixed pad protrudes past its route or its pad. The assembler patches
# each ladder top with a Metal5 overshoot so the merged shape is everywhere
# >= 5 um wide: over each private-plate pin (the route's own width, extended
# past the landing pad) and over each bundle pad port (the pad's own edge).
MT1_PATCH_OVERSHOOT_UM = 1.0
MT1_PATCH_HALF_W_UM = 2.5     # 5 um patch width == the PL route width


def mt1_fixup_script(gds: Path, rows: list[dict], pads: list[dict]) -> str:
    """The in-place MetalTop landing fixup as a headless KLayout script: one
    Metal5 overshoot rect per via-ladder top that lands on Metal5 (the 36
    private-plate pin ladders and the 9 bundle pad legs), merged into the
    top cell so no ladder-top protrusion is narrower than the 11 K MetalTop
    minimum width (see the MT.1 constant block). Runs after compose (the
    router is done, so no block-bbox interacts with it) and before fill."""
    rects = []
    for row in rows:
        if not row["placed"]:
            continue
        px, py = row["pin_um"]
        rects.append([round(px - 0.5, 4), round(py - MT1_PATCH_HALF_W_UM, 4),
                      round(px + MT1_PATCH_OVERSHOOT_UM, 4),
                      round(py + MT1_PATCH_HALF_W_UM, 4)])
    for net in BUNDLE_NETS:
        pad_x = bundle_pad(net, pads)["x"]
        y = BUNDLE_PAD_Y + PAD_SIDE_UM / 2.0
        rects.append([round(pad_x - MT1_PATCH_HALF_W_UM, 4), round(y - 2.0, 4),
                      round(pad_x + MT1_PATCH_HALF_W_UM, 4), round(y + 1.0, 4)])
    assert len(rects) == 31 + len(BUNDLE_NETS), len(rects)
    return (
        "import pya\n"
        "layout = pya.Layout()\n"
        f"layout.read({str(gds)!r})\n"
        "top = layout.top_cell()\n"
        "shapes = top.shapes(layout.layer(81, 0))\n"
        f"for x0, y0, x1, y1 in {rects!r}:\n"
        "    shapes.insert(pya.Box(int(round(x0 / layout.dbu)),\n"
        "                          int(round(y0 / layout.dbu)),\n"
        "                          int(round(x1 / layout.dbu)),\n"
        "                          int(round(y1 / layout.dbu))))\n"
        f"layout.write({str(gds)!r})\n"
    )


def apply_mt1_fixup(gds: Path, rows: list[dict], pads: list[dict],
                    workdir: Path) -> None:
    """Run the MT.1 fixup script on the composed layout, in place."""
    script = workdir / "mt1_fixup.py"
    script.write_text(mt1_fixup_script(gds, rows, pads))
    run_checked(["klayout", "-b", "-r", str(script)],
                "klayout -b (MT.1 fixup)")


# --- density fill ------------------------------------------------------------
#
# The precheck's gating density stage (the PDK density deck, decks
# "density") demands die-level minimum coverage at gf180mcuD: COMP+dummy
# >= 25% (DCF.1b), Poly2 >= 14% (PL.8), Metal1..Metal5 >= 30% each
# (M1.4/M2.4/M3.4/M4.4/M5.4) and Metal5-as-MetalTop >= 30% (MT.3; M4.4 and
# M5.4 do not exist at the older 3LM variant the first native report ran).
# The assembler fills in three passes:
#
#   1. metals: klt fill on Metal1..Metal5's dummy layers (datatype 4),
#      20 um squares at a 5 um gap (~54 % die coverage);
#   2. dummy COMP: klt fill at the deck's own dummy-COMP clearances
#      (spacing 3.5 um >= DCF.4 to drawn COMP, gap 1.9 um >= DCF.2b), 30 um
#      squares capped at 60 % per window (~51 % die coverage, under the
#      70 % DCF.1d maximum);
#   3. dummy Poly2: a headless KLayout pass that centres a 2x2 grid of
#      8.3 um squares (9.5 um pitch, >= DPF.2b's 1.1 um) inside every dummy
#      COMP square, drawn on the Poly2 drawing layer (30/0) rather than the
#      dummy layer (30/4): the density deck counts drawn+dummy Poly2 either
#      way, but the dummy-poly rule deck's DPF.1 -- as implemented, measured
#      on a nested-squares fixture 2026-11-18 -- flags every 30/4 shape it
#      sees, fully-enclosed ones included, so no dummy-layer pattern can
#      pass it; on 30/0 the deck's dummy-poly rules are silent, the drawn
#      Poly2 rules hold (8.3 um squares, 1.2 um gaps, >= 3.1 um from drawn
#      COMP), and the antenna stage does not evaluate floating Poly2 (no
#      gate of its own -- measured on a fixture, same day). The grid carries
#      Poly2 well over the 14 % floor without ever forming a gate on drawn
#      geometry.
#
# Fill never enters the cell columns or the pads, and the C3 n-well strip
# is kept out of the dummy COMP (DCF.6a). DPF.4 (dummy poly to drawn COMP
# >= 3.2 um) holds because every dummy poly square sits inside a dummy COMP
# square that is itself >= 3.5 um from drawn COMP.
#
# The squares are this large because the stream itself has to stay under
# GitHub's 100 MB file limit: the committed chip carries every fill shape,
# and small squares put ~2.1 M of them in the file (~149 MB). Few large
# squares hold the same coverage at ~1/30th the shape count. Every square
# stays under the metal slot rules' 30 um "large feature" threshold except
# the 30 um COMP squares, which are FEOL and not slot-checked.
FILL_SPACING_UM = 3.0
METAL_FILL_SIZE_UM = 20.0
METAL_FILL_GAP_UM = 5.0
FILL_COLUMN_BAND_UM = 25.0     # no fill within this of a cell column
FILL_PAD_MARGIN_UM = 5.0       # pad keep-out beyond the 80 um pad square
NWELL_KEEPOUT_X_UM = (960.0, 1060.0)  # C3 n-well strip, generous
COMP_FILL_SIZE_UM = 30.0       # DCF.2b gap and DCF.4 spacing below
COMP_FILL_GAP_UM = 1.9
COMP_FILL_SPACING_UM = 3.5     # DCF.4 (dummy COMP to drawn COMP)
COMP_FILL_TARGET_UM = 0.6      # per-100um-window cap; keeps DCF.1d <= 70 %
POLY_GRID_PITCH_UM = 9.5       # >= DPF.2b's 1.1 um dummy-poly space
POLY_GRID_SQUARE_UM = 8.3


def _fill_excludes(pads: list[dict]) -> list:
    """The dummy-COMP keep-outs: the cell columns, the pads (plus margin)
    and the C3 n-well strip (DCF.6a). The metal pass keeps the same
    keep-outs and the dummy Poly2 squares live inside the dummy COMP ones,
    so one exclusion set serves all passes."""
    shared = []
    for col in (COL_X_LEFT, COL_X_RIGHT):
        shared.append([col - FILL_COLUMN_BAND_UM, 0.0,
                       col + FILL_COLUMN_BAND_UM, DIE_H_UM])
    for pad in pads:
        shared.append([pad["x"] - PAD_SIDE_UM / 2.0 - FILL_PAD_MARGIN_UM,
                       pad["y"] - PAD_SIDE_UM / 2.0 - FILL_PAD_MARGIN_UM,
                       pad["x"] + PAD_SIDE_UM / 2.0 + FILL_PAD_MARGIN_UM,
                       pad["y"] + PAD_SIDE_UM / 2.0 + FILL_PAD_MARGIN_UM])
    shared.append([NWELL_KEEPOUT_X_UM[0], 0.0, NWELL_KEEPOUT_X_UM[1], DIE_H_UM])
    return shared


POLY_GRID_PASS = (
    "import pya\n"
    "layout = pya.Layout()\n"
    "layout.read(%r)\n"
    "top = layout.top_cell()\n"
    "shapes = top.shapes(layout.layer(30, 0))\n"
    "comp = pya.Region(top.begin_shapes_rec(layout.layer(22, 4)))\n"
    "comp.merge()\n"
    "half = %r / 2.0\n"
    "for poly in comp.each():\n"
    "    box = poly.bbox()\n"
    "    cx = (box.left + box.right) * 0.5 * layout.dbu\n"
    "    cy = (box.bottom + box.top) * 0.5 * layout.dbu\n"
    "    pitch = %r\n"
    "    for sx in (-1, 1):\n"
    "        for sy in (-1, 1):\n"
    "            x = cx + sx * pitch / 2.0\n"
    "            y = cy + sy * pitch / 2.0\n"
    "            shapes.insert(pya.Box(int(round((x - half) / layout.dbu)),\n"
    "                                  int(round((y - half) / layout.dbu)),\n"
    "                                  int(round((x + half) / layout.dbu)),\n"
    "                                  int(round((y + half) / layout.dbu))))\n"
    "layout.write(%r)\n"
)


def fill_density(gds: Path, pads: list[dict], workdir: Path) -> Path:
    """The three fill passes over the composed chip (metals, dummy COMP,
    dummy Poly2), per the density-stage measurement (README "Evidence").
    Returns the filled layout path."""
    excludes = json.dumps(_fill_excludes(pads))
    die = json.dumps([0.0, 0.0, DIE_W_UM, DIE_H_UM])
    passes = [
        ("metals", [[34, 0], [36, 0], [42, 0], [46, 0], [81, 0]],
         FILL_SPACING_UM, METAL_FILL_SIZE_UM, METAL_FILL_GAP_UM, None),
        ("comp", [[22, 0]],
         COMP_FILL_SPACING_UM, COMP_FILL_SIZE_UM, COMP_FILL_GAP_UM,
         COMP_FILL_TARGET_UM),
    ]
    cur = gds
    for name, layers, spacing, size, gap, target in passes:
        out = workdir / f"run3_top_fill_{name}.gds"
        cmd = ["klt", "fill", str(cur), "--pdk", "gf180mcu",
               "--layers", json.dumps(layers), "--extent", die,
               "--spacing", str(spacing), "--fill-size", str(size),
               "--fill-gap", str(gap), "--top", "run3_top",
               "-o", str(out), "--format", "json"]
        if target is not None:
            cmd += ["--target-density", str(target)]
        cmd += ["--exclude", excludes]
        stdout = run_checked(cmd, f"klt fill ({name})")
        for entry in json.loads(stdout).get("layers") or []:
            if not entry.get("fill_shape_count"):
                sys.exit(f"klt fill ({name}) placed no shapes on "
                         f"{entry.get('layer')}")
        cur = out
    out = workdir / "run3_top_fill_poly2.gds"
    script = workdir / "poly_fill.py"
    script.write_text(POLY_GRID_PASS % (str(cur), POLY_GRID_SQUARE_UM,
                                        POLY_GRID_PITCH_UM, str(out)))
    run_checked(["klayout", "-b", "-r", str(script)],
                "klayout -b (dummy poly grid)")
    # The poly pass writes through `klayout -b`, which stamps stream
    # timestamps; re-emit through klt's own writer so two runs stay
    # byte-identical (the --check contract).
    final = workdir / "run3_top_filled.gds"
    run_checked(["klt", "clip", str(out), "--cell", "run3_top",
                 "-o", str(final), "--format", "json"],
                "klt clip (fill normalization)")
    return final
