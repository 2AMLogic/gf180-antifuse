"""Build the compact addressed Region I fallback macro (11 cols x 32 rows = 352 cells).

Reuses the exact compact cell-matrix, selector, and channel-routing builders
from ``layout/array_32x32/compact/`` restricted to Region I (Candidate 1, all
four capacitor/access variants: Amin/A2x x Gmin/G2x, 88 cells each) and its 43
low-voltage selector pairs (32 row + 11 column ``ls_hv06`` / ``pg_n06`` pairs).
Contains zero Region II 10 V LDNMOS devices, avoiding the #754 MDN.10d finding.
"""
from __future__ import annotations

from collections import defaultdict
from dataclasses import replace
from pathlib import Path
import sys
import tempfile

import klayout.db as db

HERE = Path(__file__).resolve().parent
LAYOUT = HERE.parent
ARRAY32 = LAYOUT / "array_32x32"
sys.path[:0] = [str(ARRAY32), str(LAYOUT / "array_core"), str(LAYOUT)]

from generate import (  # noqa: E402
    SOURCE,
    add_capacitor_wells,
    import_master,
    master_path,
    selectors,
    spice_interface,
)
from regions import I  # noqa: E402
from compact.channels import route_channels  # noqa: E402
from compact.compact_selectors import draw as draw_selector, folded_pass_gate  # noqa: E402
from compact.low_voltage import build as draw_matrix  # noqa: E402
from gds_helpers import wire, write_gds  # noqa: E402

TOP = "array_region_i_addressed"
REGION_I = replace(I, pitch=(7.62, 5.7), body_y=4.55)
CONTROLS_I = ("ls_hv06", "pg_n06")


def region_i_selectors(source_text: str) -> list[tuple[str, str, list[str]]]:
    """Extract the 43 Region I selector pairs (86 calls: 32 row + 11 col)."""
    all_calls = selectors(source_text)
    pairs = list(zip(all_calls[::2], all_calls[1::2], strict=True))
    kept: list[tuple[str, str, list[str]]] = []
    for shifter, switch in pairs:
        ident = shifter[0]
        if ident.startswith("XLR_") and ident.endswith("_I"):
            kept.extend((shifter, switch))
        elif ident.startswith("XLC_"):
            col = int(ident.split("_")[1])
            if col in REGION_I.columns:
                kept.extend((shifter, switch))
    if len(kept) != 2 * (len(REGION_I.rows) + len(REGION_I.columns)):
        raise ValueError(f"Expected 86 Region I selector calls, got {len(kept)}")
    return kept


def region_i_interface() -> list[str]:
    """Public pin order of the addressed Region I macro (48 pins)."""
    return (
        [f"RSEL_{r}" for r in REGION_I.rows]
        + [f"CSEL_{c}" for c in REGION_I.columns]
        + ["BLG_I", "PLG_I", "VDDH_I", "VDDL", "VSS"]
    )


def build_region_i_macro(out_dir: Path) -> tuple[Path, Path]:
    """Generate ``array_region_i_addressed.gds`` and ``reference.spice`` in ``out_dir``."""
    out_dir.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp_str:
        work = Path(tmp_str)
        dirs = {}
        for name in CONTROLS_I:
            dirs[name] = work / name
            (folded_pass_gate if name == "pg_n06" else draw_selector)(
                name, master_path(name), dirs[name]
            )
        reg_dir = work / REGION_I.top
        reg_dir.mkdir(exist_ok=True)
        draw_matrix(REGION_I, reg_dir)
        dirs[REGION_I.top] = reg_dir

        layout = db.Layout()
        layout.dbu = 0.001
        top = layout.create_cell(TOP)
        source_text = SOURCE.read_text()
        public_list = region_i_interface()
        public = set(public_list)
        calls = region_i_selectors(source_text)

        masters, pins, interfaces = {}, {}, {}
        for name, directory in dirs.items():
            masters[name], pins[name] = import_master(layout, name, directory)
            interfaces[name] = spice_interface(
                (directory / "reference.spice").read_text(), name
            )

        names = [REGION_I.top, *CONTROLS_I]
        reference = [(dirs[name] / "reference.spice").read_text().strip() for name in names]
        reference.append(".subckt " + TOP + " " + " ".join(public_list))
        reference.append(
            " ".join(["Xregion_I", *interfaces[REGION_I.top], REGION_I.top])
        )
        reference.extend(" ".join([ident, *nets, name]) for ident, name, nets in calls)
        reference.append(".ends")
        ref_path = out_dir / "reference.spice"
        ref_path.write_text("\n".join(reference) + "\n")

        def place(name, ident, x, y, rotated=False):
            trans = db.DTrans(2 if rotated else 0, False, x, y)
            inst = top.insert(db.DCellInstArray(masters[name].cell_index(), trans))
            inst.set_property(1, ident)
            return trans

        def trace(layer, x, y, ex, ey, width=0.5):
            wire(layout, top, layer, x, y, ex, ey, width)

        def contact(layer, x, y):
            trace({42: 40, 81: 41}[layer], x, y, x, y, 0.26)
            trace(46, x, y, x, y)

        endpoints = defaultdict(lambda: defaultdict(list))
        banks = []

        # 43 low-voltage selector pairs: 3 columns of 13 on the west (x = 0..79.2),
        # Region I matrix beside them, and 4 pairs in a 4th column on the east
        # (no shelf needed, keeping total height compact around 205 um).
        low_w = 26.4
        pairs = list(zip(calls[::2], calls[1::2], strict=True))
        west_cols = [pairs[0:13], pairs[13:26], pairs[26:39]]
        east_cols = [pairs[39:43]]

        left = 3 * low_w
        origin = left - masters[REGION_I.top].dbbox().left + 0.45
        bottom = 3.5
        place(REGION_I.top, "Xregion_I", origin, bottom)
        add_capacitor_wells(
            layout,
            top,
            masters[REGION_I.top],
            origin,
            bottom,
            len(REGION_I.rows) * len(REGION_I.columns),
        )
        obstacles = [
            p.bbox().to_dtype(layout.dbu)
            for p in db.Region(masters[REGION_I.top].begin_shapes_rec(layout.layer(46, 0)))
            .merged()
            .each()
        ]
        lane = 0.0
        for pin in interfaces[REGION_I.top]:
            metal, px, py = pins[REGION_I.top][pin]
            x, y = origin + px, bottom + py
            if metal != 46:
                for obstacle in sorted(obstacles, key=lambda b: b.left):
                    if obstacle.left - 0.535 < lane < obstacle.right + 0.535:
                        lane = round(obstacle.right + 0.535, 3)
                trace(metal, x, y, origin + lane, y)
                x = origin + lane
                contact(metal, x, y)
                lane += 0.80
            endpoints[pin][x].append(y)
        right = origin + max(masters[REGION_I.top].dbbox().right, lane) + 0.8

        placements = []
        for idx, col in enumerate(west_cols):
            placements.append((idx * low_w, 1.0, low_w, col))
        for idx, col in enumerate(east_cols):
            placements.append((right + idx * low_w, 1.0, low_w, col))

        for col_left, base, width, column in placements:
            stops = defaultdict(list)
            for shifter, switch in column:
                for slot, (ident, cname, args) in enumerate((shifter, switch)):
                    tr = place(cname, ident, col_left + (20.65 if slot else 0.45), base)
                    for formal, net in zip(interfaces[cname], args, strict=True):
                        _, px, py = pins[cname][formal]
                        site = tr * db.DPoint(px, py)
                        stops[net].append((site.x, round(site.y, 3)))
                base += 15.4
            banks.append((col_left, width, stops))

        route_channels(layout, top, public, endpoints, banks, [], trace, contact)
        gds_path = out_dir / f"{TOP}.gds"
        write_gds(layout, gds_path)
        return gds_path, ref_path


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as d:
        gds, ref = build_region_i_macro(Path(d))
        ly = db.Layout()
        ly.read(str(gds))
        b = ly.top_cell().dbbox()
        print(f"Built {TOP}: bbox=({b.left:.3f},{b.bottom:.3f})-({b.right:.3f},{b.top:.3f}) wh=({b.width():.3f}x{b.height():.3f})")
