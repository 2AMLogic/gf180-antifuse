#!/usr/bin/env python3
# /// script
# dependencies = ["klayout==0.30.13", "klayout-tools==0.9.2"]
# ///
"""Top-level generator for the Run 3 standalone quarter-slot die (issue #779).

Produces all three array variants inside the identical wafer.space ``0p5x0p5``
frame (built with ``librelane-padring``), selected by ``--variant``:

  * ``array_32x32`` — compact 32 x 32 array (1,024 cells, Regions I/II/III)
                      with the routed N = 32 digital macro (primary).
  * ``region_i``    — compact addressed Region I only (11 cols x 32 rows =
                      352 cells, all 4 C1 variants) with N = 32 digital macro
                      (first fallback if #754 is unresolved at freeze).
  * ``demo_top``    — nine-bit demo (``array_3x3``, 9 cells, with N = 3
                      digital macro and ``demo_legs``) in the same frame
                      (second fallback).

Pad assignments, the 4 power/ground pairs, the dedicated ``VPP`` pad, the
reserved on-die pump pads, and the placed, pinned empty ``gf180-current-adc``
site are fixed across all three variants.

Writes:
  * ``pad_table.json``                     56-pad table with every retyped pad listed
  * ``sizing_record.json``                 per-variant cell counts by measurement cell
  * ``variants/<v>/run3_standalone_<v>.oas`` integrated die stream (0.001 um DBU)
  * ``variants/<v>/reference.cdl``         full-die native CDL reference netlist
  * ``variants/<v>/floorplan_report.json`` placement bboxes, route summary & hashes

``--check`` regenerates into a temporary directory and byte-compares every
committed artifact.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import subprocess
import sys
import tempfile
from pathlib import Path

import klayout.db as db

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(HERE))

import pad_config as cfg  # noqa: E402
import reference_cdl as refcdl  # noqa: E402
import region_i_macro  # noqa: E402
import standalone_routing as routing  # noqa: E402

PADRING_OAS = HERE / "padring/padring_0p5x0p5.oas"
PADRING_META = HERE / "padring/padring_meta.json"
LEGS_GDS = ROOT / "layout/demo_legs/demo_legs.gds"
DIGITAL_N32_GDS = ROOT / "rtl/pnr/antifuse_digital_top.gds"
DIGITAL_N3_GDS = ROOT / "rtl/pnr/n3/antifuse_digital_top.gds"
ARRAY_32_GDS = ROOT / "layout/array_32x32/array_32x32.gds"
ARRAY_32_REF = ROOT / "layout/array_32x32/reference.spice"
ARRAY_3X3_GDS = ROOT / "layout/array_3x3/array_3x3.gds"
ARRAY_3X3_REF = ROOT / "layout/array_3x3/reference.spice"


def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def import_cell(dst_layout: db.Layout, src_path: Path, src_top_name: str, dst_name: str) -> db.Cell:
    """Import ``src_top_name`` from ``src_path`` into ``dst_layout`` (KLayout ``copy_tree`` scales across DBU)."""
    src_ly = db.Layout()
    src_ly.read(str(src_path))
    src_cell = src_ly.cell(src_top_name)
    if src_cell is None:
        raise ValueError(f"Cell {src_top_name} not found in {src_path}")
    src_box = src_cell.dbbox()
    dst_cell = dst_layout.create_cell(dst_name)
    dst_cell.copy_tree(src_cell)
    dst_box = dst_cell.dbbox()
    if (
        abs(dst_box.width() - src_box.width()) > 0.005
        or abs(dst_box.height() - src_box.height()) > 0.005
    ):
        raise ValueError(
            f"DBU scale mismatch importing {src_top_name}: src={src_box} dst={dst_box}"
        )
    return dst_cell


def place_bbox_origin(top: db.Cell, cell: db.Cell, target_xy: tuple[float, float], dbu: float) -> db.DTrans:
    """Place ``cell`` so its bounding box lower-left lands at ``target_xy`` (um)."""
    b = cell.dbbox()
    dx = round(target_xy[0] - b.left, 3)
    dy = round(target_xy[1] - b.bottom, 3)
    trans = db.DTrans(dx, dy)
    top.insert(db.DCellInstArray(cell.cell_index(), trans))
    return trans


def verify_non_overlapping(bboxes: dict[str, list[float]]) -> None:
    """Assert every placed core block stays inside CORE_AREA_UM and no two overlap."""
    cx0, cy0, cx1, cy1 = cfg.CORE_AREA_UM
    names = list(bboxes.keys())
    for name, (x0, y0, x1, y1) in bboxes.items():
        if not (cx0 <= x0 and y0 >= cy0 and x1 <= cx1 and y1 <= cy1):
            raise ValueError(f"Block {name} bbox {[x0, y0, x1, y1]} escapes CORE_AREA {list(cfg.CORE_AREA_UM)}")
    for i in range(len(names)):
        for j in range(i + 1, len(names)):
            a, b = bboxes[names[i]], bboxes[names[j]]
            if a[0] < b[2] and b[0] < a[2] and a[1] < b[3] and b[1] < a[3]:
                raise ValueError(f"Blocks {names[i]} ({a}) and {names[j]} ({b}) overlap")


def generate_variant(variant: str, out_dir: Path, pad_meta: dict) -> tuple[str, dict, dict]:
    """Generate one integrated die variant into ``out_dir`` and return ``(array_ref_text, bboxes, report)``."""
    if variant not in cfg.VARIANTS:
        raise ValueError(f"Unsupported variant {variant}; expected one of {cfg.VARIANTS}")
    out_dir.mkdir(parents=True, exist_ok=True)
    top_name = f"{cfg.TOP_PREFIX}_{variant}"

    # 1. Start from the pinned librelane-padring frame (identical across all 3 variants)
    layout = db.Layout()
    layout.read(str(PADRING_OAS))
    if abs(layout.dbu - 0.001) > 1e-12:
        raise ValueError(f"Expected 0.001 um DBU in padring, got {layout.dbu}")
    top = layout.top_cell()
    top.name = top_name
    # Clear OpenROAD's temporary *_PAD top-level M5 texts so our canonical pad labels are unique
    top.shapes(layout.layer(81, 10)).clear()

    # 2. Import core blocks (swapping only the array macro and N=32 vs N=3 digital macro)
    dig_gds = DIGITAL_N3_GDS if variant == "demo_top" else DIGITAL_N32_GDS
    digital_cell = import_cell(layout, dig_gds, "antifuse_digital_top", "antifuse_digital_top")
    legs_cell = import_cell(layout, LEGS_GDS, "demo_legs", "demo_legs")

    with tempfile.TemporaryDirectory() as tmp_str:
        tmp = Path(tmp_str)
        if variant == "array_32x32":
            array_gds, array_ref_text, array_name = ARRAY_32_GDS, ARRAY_32_REF.read_text(), "array_32x32"
        elif variant == "region_i":
            array_gds, array_ref_path = region_i_macro.build_region_i_macro(tmp)
            array_ref_text = array_ref_path.read_text()
            array_name = region_i_macro.TOP
        else:
            array_gds, array_ref_text, array_name = ARRAY_3X3_GDS, ARRAY_3X3_REF.read_text(), "array_3x3"
        array_cell = import_cell(layout, array_gds, array_name, array_name)

    # 3. Place reserved empty gf180-current-adc site at its fixed coordinates
    cadc_cell = routing.build_current_adc_site(layout)
    top.insert(db.DCellInstArray(cadc_cell.cell_index(), db.DTrans(cfg.CURRENT_ADC_SITE_UM[0], cfg.CURRENT_ADC_SITE_UM[1])))

    # 4. Place digital, legs, and swappable array macro
    digital_trans = place_bbox_origin(top, digital_cell, cfg.DIGITAL_ORIGIN_UM, layout.dbu)
    legs_trans = place_bbox_origin(top, legs_cell, cfg.LEGS_ORIGIN_UM, layout.dbu)
    array_trans = place_bbox_origin(top, array_cell, cfg.VARIANT_ARRAY_ORIGIN_UM[variant], layout.dbu)

    # 5. Route the complete integrated die
    rt = routing.Router(layout, top)
    route_info = routing.route_chip(
        rt, variant, pad_meta,
        digital_cell, digital_trans,
        legs_cell, legs_trans,
        array_cell, array_trans,
    )

    bboxes = {
        "digital": route_info["digital_bbox_um"],
        "legs": route_info["legs_bbox_um"],
        "array": route_info["array_bbox_um"],
        "current_adc_site": route_info["current_adc_site_um"],
    }
    verify_non_overlapping(bboxes)

    # Verify exact die extent (0,0)-(1936,2531) and exact 56 CoB pad openings
    if top.dbbox() != db.DBox(*cfg.DIE_AREA_UM):
        raise ValueError(f"Die bbox drifted on {variant}: {top.dbbox()}")
    all_glass = db.Region(top.begin_shapes_rec(layout.layer(37, 0))).merged()
    pad_openings = [
        p.bbox().to_dtype(layout.dbu)
        for p in all_glass.each()
        if abs(p.bbox().width() * layout.dbu - 60.0) < 0.1
        and abs(p.bbox().height() * layout.dbu - 60.0) < 0.1
    ]
    if len(pad_openings) != len(cfg.PADS):
        raise ValueError(f"{variant}: expected 56 60x60 um pad openings, found {len(pad_openings)}")

    # 6. Write deterministic OASIS stream and full-die native CDL reference
    oas_path = out_dir / f"{top_name}.oas"
    opts = db.SaveLayoutOptions()
    opts.format = "OASIS"
    opts.oasis_compression_level = 6
    layout.write(str(oas_path), opts)
    oas_bytes = oas_path.read_bytes()

    cdl_text = refcdl.build_variant_cdl(variant, array_ref_text, pad_meta)
    cdl_path = out_dir / "reference.cdl"
    cdl_path.write_text(cdl_text)

    report = {
        "schema": "run3-standalone-floorplan/1",
        "variant": variant,
        "top_cell": top_name,
        "slot": cfg.SLOT_NAME,
        "die_area_um": list(cfg.DIE_AREA_UM),
        "core_area_um": list(cfg.CORE_AREA_UM),
        "dbu_um": layout.dbu,
        "pad_openings_count": len(pad_openings),
        "array_macro": array_name,
        "digital_macro": str(dig_gds.relative_to(ROOT)),
        "padring_oas_sha256": pad_meta["padring_oas_sha256"],
        "output_oas": oas_path.name,
        "output_oas_sha256": _sha256(oas_bytes),
        "reference_cdl_sha256": _sha256(cdl_text.encode("utf-8")),
        "blocks_bbox_um": bboxes,
        "routed_select_lines": route_info["routed_select_lines"],
        "array_escapes": route_info["array_escapes"],
    }
    (out_dir / "floorplan_report.json").write_text(json.dumps(report, indent=2, sort_keys=True) + "\n")
    return array_ref_text, bboxes, report


def _generate_variant_isolated(variant: str, out_dir: Path) -> tuple[str, dict, dict]:
    """Build one variant in a fresh interpreter.

    KLayout's property-string table is process-global, so building several variants in one
    process shifts the ``prop_id`` numbering (and thus instance iteration order / OASIS bytes)
    of later variants. A fresh process per variant makes ``--variant <v>`` and
    ``--variant all`` byte-identical.
    """
    with tempfile.TemporaryDirectory() as tmp:
        result = Path(tmp) / "result.json"
        subprocess.run(
            [sys.executable, str(Path(__file__).resolve()), "--_worker", variant,
             "--_worker-out", str(out_dir), "--_worker-result", str(result)],
            check=True,
        )
        ref_text, bboxes, rep = json.loads(result.read_text())
    return ref_text, bboxes, rep


def build_all(dest_root: Path, selected: list[str]) -> None:
    """Build selected variants (and shared pad_table.json / sizing_record.json when all are selected)."""
    pad_meta = json.loads(PADRING_META.read_text())
    pad_table = cfg.build_pad_table(pad_meta["pads"])
    pad_table["padring_oas_sha256"] = pad_meta["padring_oas_sha256"]
    (dest_root / "pad_table.json").write_text(json.dumps(pad_table, indent=2, sort_keys=True) + "\n")

    variant_refs: dict[str, str] = {}
    variant_bboxes: dict[str, dict] = {}
    for variant in selected:
        vdir = dest_root / "variants" / variant
        ref_text, bboxes, rep = _generate_variant_isolated(variant, vdir)
        variant_refs[variant] = ref_text
        variant_bboxes[variant] = bboxes
        print(
            f"[{variant}] wrote {rep['output_oas']} (sha256={rep['output_oas_sha256'][:12]}..., "
            f"selects={rep['routed_select_lines']['total']}, pads={rep['pad_openings_count']})",
            flush=True,
        )

    if set(selected) == set(cfg.VARIANTS):
        sizing = refcdl.build_sizing_record(variant_refs, variant_bboxes)
        (dest_root / "sizing_record.json").write_text(json.dumps(sizing, indent=2, sort_keys=True) + "\n")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--variant",
        choices=(*cfg.VARIANTS, "all"),
        default="all",
        help="Which array variant to generate inside the 0p5x0p5 frame (default: all).",
    )
    parser.add_argument("--output", type=Path, help="Output directory (default: layout/run3_standalone).")
    parser.add_argument("--_worker", choices=cfg.VARIANTS, help=argparse.SUPPRESS)
    parser.add_argument("--_worker-out", type=Path, help=argparse.SUPPRESS)
    parser.add_argument("--_worker-result", type=Path, help=argparse.SUPPRESS)
    parser.add_argument("--check", action="store_true", help="Regenerate into a temp dir and byte-compare.")
    args = parser.parse_args()

    if args._worker:
        pad_meta = json.loads(PADRING_META.read_text())
        args._worker_out.mkdir(parents=True, exist_ok=True)
        res = generate_variant(args._worker, args._worker_out, pad_meta)
        args._worker_result.write_text(json.dumps(res))
        return

    selected = list(cfg.VARIANTS) if args.variant == "all" else [args.variant]

    if args.check:
        with tempfile.TemporaryDirectory() as tmp_str:
            tmp = Path(tmp_str)
            build_all(tmp, selected)
            checked = ["pad_table.json"]
            if set(selected) == set(cfg.VARIANTS):
                checked.append("sizing_record.json")
            for v in selected:
                checked += [
                    f"variants/{v}/{cfg.TOP_PREFIX}_{v}.oas",
                    f"variants/{v}/reference.cdl",
                    f"variants/{v}/floorplan_report.json",
                ]
            for rel in checked:
                gen = tmp / rel
                ref = HERE / rel
                if not ref.exists() or gen.read_bytes() != ref.read_bytes():
                    raise SystemExit(f"Stale generated artifact: layout/run3_standalone/{rel}")
        print(f"OK: {len(checked)} generated artifacts match byte-for-byte.")
        return

    dest = args.output.resolve() if args.output else HERE
    dest.mkdir(parents=True, exist_ok=True)
    build_all(dest, selected)


if __name__ == "__main__":
    main()
