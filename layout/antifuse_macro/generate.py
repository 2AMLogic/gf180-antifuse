#!/usr/bin/env python3
# /// script
# dependencies = ["klayout==0.30.13", "klayout-tools==0.9.2"]
# ///
"""Generator for the pad-free ``antifuse_macro`` core block.

Composes ``antifuse_digital_top``, ``demo_legs``, and the selected array macro
(``--variant {region_i,array_32x32,demo_top}``, default ``region_i``) inside a
pad-free, ``(0, 0)``-normalized ``896.000 x 1274.000 um`` core macro outline
with identical boundary pin names, layers, and coordinates across all variants.

Writes into ``--output`` (default ``layout/antifuse_macro``):
  * ``antifuse_macro.gds``      0.001 um DBU stream, 0 ``37/0`` pad openings
  * ``antifuse_macro.lef``      CLASS BLOCK LEF abstract with PINs, OBS, and antenna areas
  * ``antifuse_macro.v``        ``(* blackbox *)`` Verilog stub with ``USE_POWER_PINS`` guard
  * ``antifuse_macro.lib``      blackbox Liberty model matching ``gf180mcu_fd_sc_mcu7t5v0`` units
  * ``antifuse_macro.cdl``      native GF180D CDL reference netlist matching all 25 ports
  * ``macro_manifest.json``     placement bboxes, pin table, cell sizing, and SHA-256 digests

``--check`` regenerates the default ``region_i`` variant into a scratch directory
and verifies every committed artifact.
"""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import sys
import tempfile

import klayout.db as db

HERE = Path(__file__).resolve().parent
LAYOUT_DIR = HERE.parent
ROOT = LAYOUT_DIR.parent
STANDALONE_DIR = LAYOUT_DIR / "run3_standalone"
for _p in (str(LAYOUT_DIR), str(STANDALONE_DIR), str(HERE)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import delivery  # noqa: E402
from gds_helpers import check_stream, import_cell, place_bbox_origin, write_gds  # noqa: E402
import array_32x32_macro  # noqa: E402
import legs_1k_macro  # noqa: E402
import macro_config as mcfg  # noqa: E402
import macro_routing as mrouting  # noqa: E402
import macro_views as mviews  # noqa: E402
import reference_cdl as refcdl  # noqa: E402
import region_i_macro  # noqa: E402

NAME = "layout/antifuse_macro/antifuse_macro.gds"    # its selected revision: layout/delivered.json
ARRAY_32_GDS = ROOT / "layout/array_32x32/array_32x32.gds"
ARRAY_32_REF = ROOT / "layout/array_32x32/reference.spice"
ARRAY_3X3_GDS = ROOT / "layout/array_3x3/array_3x3.gds"
ARRAY_3X3_REF = ROOT / "layout/array_3x3/reference.spice"


def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def drop_covered_offgrid_boxes(cell: db.Cell) -> int:
    """Delete off-5-nm-grid Metal1 boxes that the rest of the cell's Metal1 already covers.

    The post-A2 routes carry a few 2 nm square Metal1 boxes that ``klt precheck``
    rejects. Removing a covered one leaves the merged geometry unchanged; an
    uncovered one raises rather than altering the drawn metal.
    """
    layout = cell.layout()
    layer = layout.layer(34, 0)
    grid = round(0.005 / layout.dbu)
    slivers = []
    for shape in cell.shapes(layer).each():
        box = shape.bbox()
        if (shape.is_box() or shape.is_polygon()) and max(box.width(), box.height()) < grid:
            if any(v % grid for v in (box.left, box.bottom, box.right, box.top)):
                slivers.append(shape.dup())
    removed = db.Region()
    for shape in slivers:
        removed.insert(shape.bbox())
        cell.shapes(layer).erase(cell.shapes(layer).find(shape))
    if not (removed - db.Region(cell.begin_shapes_rec(layer))).is_empty():
        raise ValueError(f"Off-grid Metal1 box in {cell.name} is not covered by other Metal1")
    return len(slivers)


def verify_non_overlapping(bboxes: dict[str, list[float]]) -> None:
    """Assert every placed sub-block stays strictly inside ``MACRO_BBOX_UM`` with zero overlaps."""
    mx0, my0, mx1, my1 = mcfg.MACRO_BBOX_UM
    names = list(bboxes.keys())
    for name, (x0, y0, x1, y1) in bboxes.items():
        if not (mx0 < x0 and my0 < y0 and x1 < mx1 and y1 < my1):
            raise ValueError(
                f"Sub-block {name} bbox {[x0, y0, x1, y1]} escapes macro outline {list(mcfg.MACRO_BBOX_UM)}"
            )
    for i in range(len(names)):
        for j in range(i + 1, len(names)):
            a, b = bboxes[names[i]], bboxes[names[j]]
            if a[0] < b[2] and b[0] < a[2] and a[1] < b[3] and b[1] < a[3]:
                raise ValueError(f"Sub-blocks {names[i]} ({a}) and {names[j]} ({b}) overlap")


def write_stream(layout, gds_path: Path) -> None:
    """Write the macro stream. Its own place in the tree is a delivery (layout/DELIVERY.md): over the
    limit as produced it goes to the artifact store and the tracked stream stays as it was. Any
    other path is scratch and uploads nothing."""
    with tempfile.TemporaryDirectory() as scratch:
        staged = Path(scratch) / gds_path.name
        write_gds(layout, staged)
        delivery.write(NAME, staged.read_bytes(), gds_path, tools={"klayout": db.__version__},
                       command=" ".join(["layout/antifuse_macro/generate.py", *sys.argv[1:]]))


def generate_macro(variant: str, out_dir: Path) -> dict:
    """Build all views for ``variant`` in ``out_dir`` and return the manifest dictionary."""
    if variant not in mcfg.VARIANTS:
        raise ValueError(f"Unsupported variant {variant}; expected one of {mcfg.VARIANTS}")
    out_dir.mkdir(parents=True, exist_ok=True)

    layout = db.Layout()
    layout.dbu = mcfg.DBU_UM
    top = layout.create_cell(mcfg.MACRO_NAME)

    dig_gds = mcfg.digital_gds(variant)
    digital_cell = import_cell(layout, dig_gds, "antifuse_digital_top", "antifuse_digital_top")
    drop_covered_offgrid_boxes(digital_cell)

    with tempfile.TemporaryDirectory() as tmp_str:
        tmp = Path(tmp_str)
        legs_gds, legs_ref_path = legs_1k_macro.build_legs_1k_macro(tmp / "legs_1k")
        legs_ref_text = legs_ref_path.read_text()
        if legs_ref_text.strip() != mviews.default_legs_1k_spice().strip():
            raise ValueError("Generated legs_1k reference.spice drifted from macro_views.default_legs_1k_spice()")
        legs_cell = import_cell(layout, legs_gds, "demo_legs", "demo_legs")

        arr_tmp = tmp / "array"
        if variant == "array_32x32":
            array_gds, array_ref_path = array_32x32_macro.build_array_32x32_macro(arr_tmp)
            array_ref_text = array_ref_path.read_text()
            if array_ref_text.strip() != mviews.default_array_32x32_spice().strip():
                raise ValueError("Generated array_32x32 reference.spice drifted from default_array_32x32_spice()")
            array_name = array_32x32_macro.TOP
        elif variant == "region_i":
            array_gds, array_ref_path = region_i_macro.build_region_i_macro(arr_tmp)
            array_ref_text = array_ref_path.read_text()
            array_name = region_i_macro.TOP
        else:
            array_gds, array_ref_text, array_name = ARRAY_3X3_GDS, ARRAY_3X3_REF.read_text(), "array_3x3"
        array_cell = import_cell(layout, array_gds, array_name, array_name)
        if variant in ("region_i", "demo_top"):
            array_cell.shapes(layout.layer(204, 0)).clear()
            array_32x32_macro.embed_bitcell_cap_wells_and_inset_mk(layout)
            if variant == "region_i":
                array_32x32_macro.restore_region_i_subarray_labels(layout)

    # The post-A2 routes bring their signal pins out on the south edge; mirrored,
    # they face the routing corridor north of the digital block.
    digital_trans = place_bbox_origin(top, digital_cell, mcfg.DIGITAL_ORIGIN_UM, mirror_x_axis=True)
    legs_trans = place_bbox_origin(top, legs_cell, mcfg.LEGS_ORIGIN_UM)
    array_trans = place_bbox_origin(top, array_cell, mcfg.VARIANT_ARRAY_ORIGIN_UM[variant])

    rt = mrouting.MacroRouter(layout, top)
    route_info = mrouting.route_macro(
        rt,
        variant,
        digital_cell,
        digital_trans,
        legs_cell,
        legs_trans,
        array_cell,
        array_trans,
    )

    bboxes = {
        "digital": route_info["digital_bbox_um"],
        "legs": route_info["legs_bbox_um"],
        "array": route_info["array_bbox_um"],
    }
    verify_non_overlapping(bboxes)

    # Invariant 1: exact (0, 0)-(896, 1274) um bounding box
    expected_box = db.DBox(*mcfg.MACRO_BBOX_UM)
    if top.dbbox() != expected_box:
        raise ValueError(f"Macro bbox drifted on {variant}: got {top.dbbox()}, expected {expected_box}")

    # Invariant 2: strictly zero 37/0 (Pad/Glass) shapes anywhere in the hierarchy
    pad_shapes = db.Region(top.begin_shapes_rec(layout.layer(*mcfg.PAD_OPENING_LAYER)))
    if not pad_shapes.is_empty():
        raise ValueError(f"Forbidden 37/0 pad opening shapes found in {variant}: count={pad_shapes.count()}")

    gds_path = out_dir / f"{mcfg.MACRO_NAME}.gds"
    write_stream(layout, gds_path)

    lef_text = mviews.render_lef(variant)
    v_text = mviews.render_verilog()
    lib_text = mviews.render_liberty()
    cdl_text = mviews.render_cdl(variant, array_ref_text, legs_ref_text=legs_ref_text)

    lef_path = out_dir / f"{mcfg.MACRO_NAME}.lef"
    v_path = out_dir / f"{mcfg.MACRO_NAME}.v"
    lib_path = out_dir / f"{mcfg.MACRO_NAME}.lib"
    cdl_path = out_dir / f"{mcfg.MACRO_NAME}.cdl"

    delivery.write_scratch(lef_path, lef_text.encode())
    delivery.write_scratch(v_path, v_text.encode())
    delivery.write_scratch(lib_path, lib_text.encode())
    delivery.write_scratch(cdl_path, cdl_text.encode())

    cell_counts = refcdl.count_measurement_cells(array_ref_text)
    manifest = {
        "schema": "antifuse-macro-export/1",
        "macro_name": mcfg.MACRO_NAME,
        "variant": variant,
        "dbu_um": layout.dbu,
        "site": {
            "name": mcfg.SITE_NAME,
            "width_um": mcfg.SITE_WIDTH_UM,
            "height_um": mcfg.SITE_HEIGHT_UM,
            "cols": round(mcfg.MACRO_WIDTH_UM / mcfg.SITE_WIDTH_UM),
            "rows": round(mcfg.MACRO_HEIGHT_UM / mcfg.SITE_HEIGHT_UM),
        },
        "size_um": [mcfg.MACRO_WIDTH_UM, mcfg.MACRO_HEIGHT_UM],
        "bbox_um": list(mcfg.MACRO_BBOX_UM),
        "pad_openings_37_0_count": 0,
        "array_macro": array_name,
        "digital_macro": str(dig_gds.relative_to(ROOT)),
        "variant_digital_macros": {
            v: {
                "gds": str(mcfg.digital_gds(v).relative_to(ROOT)),
                "gds_sha256": _sha256(mcfg.digital_gds(v).read_bytes()),
                "routed_verilog": f"{mcfg.DIGITAL_DIR[v]}/antifuse_digital_top_routed.v",
                "routed_verilog_sha256": _sha256(
                    (ROOT / mcfg.DIGITAL_DIR[v] / "antifuse_digital_top_routed.v").read_bytes()
                ),
                "tied_to_vss": list(mcfg.DIGITAL_TIED_LOW),
            }
            for v in mcfg.VARIANTS
        },
        "legs_macro": "layout/antifuse_macro/legs_1k_macro.py",
        "total_measurement_cells": sum(cell_counts.values()),
        "measurement_cells_by_master": dict(sorted(cell_counts.items())),
        "blocks_bbox_um": bboxes,
        "routed_select_lines": route_info["routed_select_lines"],
        "pin_count": len(mcfg.BOUNDARY_PINS),
        "pins": [
            {
                "name": p.name,
                "direction": p.lef_dir,
                "use": p.lef_use,
                "side": p.side,
                "layer": p.layer,
                "rect_um": list(p.rect_um),
                "label_um": list(p.label_um),
                "extra_ports": [
                    {"layer": el, "rect_um": list(er)} for el, er in p.extra_ports
                ],
                "active_in_variant": variant in p.active_variants,
                "active_variants": list(p.active_variants),
                "domain": p.domain,
                "purpose": p.purpose,
            }
            for p in mcfg.BOUNDARY_PINS
        ],
        "views": {
            "gds": gds_path.name,
            "lef": lef_path.name,
            "lef_sha256": _sha256(lef_text.encode("utf-8")),
            "verilog": v_path.name,
            "verilog_sha256": _sha256(v_text.encode("utf-8")),
            "liberty": lib_path.name,
            "liberty_sha256": _sha256(lib_text.encode("utf-8")),
            "cdl": cdl_path.name,
            "cdl_sha256": _sha256(cdl_text.encode("utf-8")),
        },
    }
    delivery.write_scratch(out_dir / "macro_manifest.json",
                           (json.dumps(manifest, indent=2, sort_keys=True) + "\n").encode())
    return manifest


def check_committed(variant: str) -> None:
    """Regenerate ``variant`` into a temp directory and verify against committed files."""
    with tempfile.TemporaryDirectory() as tmp_str:
        tmp = Path(tmp_str)
        generate_macro(variant, tmp)
        revision = delivery.selected(NAME)
        if revision.stored:
            # No delivered file in a hosted checkout: the regenerated stream must be the manifest
            # entry itself, by SHA-256 and size. The hierarchy comparison needs both streams.
            revision.require((tmp / f"{mcfg.MACRO_NAME}.gds").read_bytes())
        else:
            check_stream(revision.tracked, tmp / f"{mcfg.MACRO_NAME}.gds")
        for rel in (
            f"{mcfg.MACRO_NAME}.lef",
            f"{mcfg.MACRO_NAME}.v",
            f"{mcfg.MACRO_NAME}.lib",
            f"{mcfg.MACRO_NAME}.cdl",
            "macro_manifest.json",
        ):
            ref = HERE / rel
            gen = tmp / rel
            if not ref.exists() or ref.read_bytes() != gen.read_bytes():
                raise SystemExit(f"Stale generated artifact: layout/antifuse_macro/{rel}")
    print(f"OK: layout/antifuse_macro ({variant}) matches committed views byte-for-byte.")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--variant",
        choices=mcfg.VARIANTS,
        default=mcfg.DEFAULT_VARIANT,
        help=f"Which array variant to compose inside antifuse_macro (default: {mcfg.DEFAULT_VARIANT}).",
    )
    parser.add_argument(
        "--output",
        type=Path,
        help="Output directory (default: layout/antifuse_macro).",
    )
    parser.add_argument(
        "--check",
        action="store_true",
        help="Regenerate into a temporary directory and compare against committed views.",
    )
    args = parser.parse_args()

    if args.check:
        if args.variant != mcfg.DEFAULT_VARIANT:
            raise SystemExit(f"--check compares committed default variant ({mcfg.DEFAULT_VARIANT}).")
        check_committed(args.variant)
        return

    dest = args.output.resolve() if args.output else HERE
    try:
        manifest = generate_macro(args.variant, dest)
    except delivery.DeliveryError as error:
        raise SystemExit(f"NOT DELIVERED: {error}")
    print(
        f"[{args.variant}] wrote {mcfg.MACRO_NAME}.{{gds,lef,v,lib,cdl}} -> {dest} "
        f"(size={manifest['size_um'][0]:.3f}x{manifest['size_um'][1]:.3f} um, "
        f"cells={manifest['total_measurement_cells']}, pins={manifest['pin_count']}, "
        f"pad_37_0={manifest['pad_openings_37_0_count']})",
        flush=True,
    )


if __name__ == "__main__":
    main()
