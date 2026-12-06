#!/usr/bin/env python3
"""Build the retyped 0p5x0p5 wafer.space padring using LibreLane's PadringFlow.

Reads the 56-pad definition from ``../pad_config.py``, writes the exact
LibreLane inputs (``slot_0p5x0p5_standalone.yaml`` and ``padring_top.v``), and
runs the wafer.space project template's ``librelane-padring`` steps
(``OpenROAD.Floorplan`` -> ``OpenROAD.PadRing`` -> ``Odb.ManualMacroPlacement``
-> ``KLayout.StreamOut`` -> ``KLayout.SealRing``) to produce the pinned
``padring_0p5x0p5.oas`` frame and ``padring_meta.json``.

Offline CI checks can run ``--emit-only --check`` without LibreLane or a PDK to
verify that the committed slot YAML and structural Verilog match ``pad_config.py``.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
STANDALONE = HERE.parent
sys.path.insert(0, str(STANDALONE))
import pad_config as cfg  # noqa: E402


def render_slot_yaml() -> str:
    """Render the wafer.space 0p5x0p5 slot YAML with our retyped pad instances."""
    by_side = {side: [p for p in cfg.PADS if p.side == side] for side in ("SOUTH", "EAST", "NORTH", "WEST")}
    lines = [
        "# Generated from layout/run3_standalone/pad_config.py — do not edit by hand.",
        "# wafer.space 0p5x0p5 quarter-slot frame with retyped signal pads (issue #779).",
        "FP_SIZING: absolute",
        f"DIE_AREA: {[int(v) for v in cfg.DIE_AREA_UM]}",
        f"CORE_AREA: {[int(v) for v in cfg.CORE_AREA_UM]}",
        'VERILOG_DEFINES: ["SLOT_0P5X0P5"]',
        "",
    ]
    for side in ("SOUTH", "EAST", "NORTH", "WEST"):
        lines.append(f"PAD_{side}: [")
        for idx, p in enumerate(by_side[side]):
            comma = "," if idx + 1 < len(by_side[side]) else ""
            tag = f"  # {p.slot_id}: {p.signal} ({p.standalone_type}" + (
                f", retyped from {p.template_type})" if p.retyped else ")"
            )
            lines.append(f"    {p.inst_name}{comma}{tag}")
        lines.append("]")
        lines.append("")
    return "\n".join(lines)


def render_padring_verilog() -> str:
    """Render structural Verilog instantiating all 56 pads and wafer.space IP."""
    ports = [f"    inout wire {p.signal}_PAD" for p in cfg.PADS if p.domain != "power"]
    lines = [
        "// Generated from layout/run3_standalone/pad_config.py — do not edit by hand.",
        "// Structural padring top for wafer.space 0p5x0p5 librelane-padring (issue #779).",
        "module chip_top (",
        ",\n".join(ports),
        ");",
        "    wire VDD, VSS, DVDD, DVSS;",
        "",
    ]
    for p in cfg.PADS:
        cell = p.standalone_cell
        if p.standalone_type in ("dvdd", "dvss"):
            lines.append(f"    {cell} {p.inst_name} ();")
        elif p.standalone_type == "asig_5p0":
            lines.append(f"    {cell} {p.inst_name} (.ASIG5V({p.signal}_PAD));")
        else:
            lines.append(f"    {cell} {p.inst_name} (.PAD({p.signal}_PAD));")
    lines += [
        "",
        "    // Required wafer.space tapeout IP macros",
        "    gf180mcu_ws_ip__qrcode_id qrcode_id ();",
        "    gf180mcu_ws_ip__shuttle_id shuttle_id ();",
        "    gf180mcu_ws_ip__project_id project_id ();",
        "    gf180mcu_ws_ip__marker marker ();",
        "    gf180mcu_ws_ip__logo wafer_space_logo ();",
        "endmodule",
        "",
    ]
    return "\n".join(lines)


def extract_padring_metadata(gds_path: Path, def_path: Path) -> tuple[dict, bytes]:
    """Read back exact pad transforms/bondpads and write deterministic OASIS."""
    import klayout.db as db
    import re

    # Map instance name -> (x_um, y_um, orient) from OpenROAD DEF so we match
    # every single placed cell to its exact PadSpec slot_id.
    def_text = def_path.read_text()
    comp_match = re.search(r"^COMPONENTS \d+ ;(.*?)^END COMPONENTS", def_text, re.M | re.S)
    if not comp_match:
        raise ValueError("Missing COMPONENTS section in padring DEF")
    placed = {}
    for m in re.finditer(
        r"-\s+(\S+)\s+(\S+)\s+\+\s+(?:FIXED|PLACED)\s+\(\s*(-?\d+)\s+(-?\d+)\s*\)\s+(\S+)",
        comp_match.group(1),
    ):
        inst_name, cell_name, x_dbu, y_dbu, orient = m.groups()
        placed[inst_name] = (cell_name, int(x_dbu) / 2000.0, int(y_dbu) / 2000.0, orient)

    ly = db.Layout()
    ly.read(str(gds_path))
    top = ly.top_cell()
    if top.name != "chip_top":
        raise ValueError(f"Expected top cell chip_top, got {top.name}")

    # Verify exact die bbox (0,0)-(1936,2531) and 56 pad openings on layer 37/0 (Pad/Glass)
    bbox = top.dbbox()
    if bbox != db.DBox(*cfg.DIE_AREA_UM):
        raise ValueError(f"Unexpected padring die bbox: {bbox}")

    pad_coords = {}
    # Layer 37/0 (Pad/Glass) contains the 56 60x60 um bondpad openings plus the
    # sealring's outer passivation frame; check the 60x60 um pad openings directly.
    all_glass = db.Region(top.begin_shapes_rec(ly.layer(37, 0))).merged()
    pad_openings = [
        p.bbox().to_dtype(ly.dbu)
        for p in all_glass.each()
        if abs(p.bbox().width() * ly.dbu - 60.0) < 0.1
        and abs(p.bbox().height() * ly.dbu - 60.0) < 0.1
    ]
    if len(pad_openings) != len(cfg.PADS):
        raise ValueError(f"Expected {len(cfg.PADS)} 60x60 um pad openings on 37/0, found {len(pad_openings)}")

    # Match each PadSpec to its GDS instance by DEF bbox/origin
    gds_insts = []
    for inst in top.each_inst():
        if inst.cell.name.startswith("gf180mcu_fd_io__") and not any(
            k in inst.cell.name for k in ("fill", "cor", "brk")
        ):
            b = inst.dbbox()
            t = inst.dtrans
            gds_insts.append((inst.cell.name, t, b))

    if len(gds_insts) != len(cfg.PADS):
        raise ValueError(f"Expected {len(cfg.PADS)} IO pad instances in GDS, found {len(gds_insts)}")

    # For each PadSpec, match its DEF placement coordinate to the GDS instance
    matched_idx = set()
    for p in cfg.PADS:
        if p.inst_name not in placed:
            raise ValueError(f"Missing {p.inst_name} in padring DEF")
        d_cell, dx, dy, d_orient = placed[p.inst_name]
        if d_cell != p.standalone_cell:
            raise ValueError(f"{p.inst_name}: DEF cell {d_cell} != expected {p.standalone_cell}")
        best = None
        for idx, (g_cell, tr, box) in enumerate(gds_insts):
            if idx in matched_idx or g_cell != p.standalone_cell:
                continue
            # DEF origin is lower-left of the cell's 75x350 footprint (within 0.2 um of GDS bbox)
            if abs(box.left - dx) < 0.5 and abs(box.bottom - dy) < 0.5:
                best = (idx, tr, box)
                break
        if best is None:
            raise ValueError(f"Could not match GDS instance for {p.inst_name} at DEF ({dx}, {dy})")
        idx, tr, box = best
        matched_idx.add(idx)
        # Find the glass opening inside this pad instance
        pad_cell = ly.cell(p.standalone_cell)
        local_glass = db.Region(pad_cell.begin_shapes_rec(ly.layer(37, 0))).bbox().to_dtype(ly.dbu)
        world_glass = tr * local_glass
        # Collect core-facing M2 signal pin coordinates in die space
        m2_pins = {}
        for s in pad_cell.shapes(ly.layer(36, 10)).each():
            if s.is_text():
                pt = tr * db.DPoint(s.text.x * ly.dbu, s.text.y * ly.dbu)
                m2_pins.setdefault(s.text.string, []).append([round(pt.x, 3), round(pt.y, 3)])
        for k in m2_pins:
            m2_pins[k].sort()
        pad_coords[p.slot_id] = {
            "def_origin_um": [round(dx, 3), round(dy, 3)],
            "orient": d_orient,
            "trans": {"x": round(tr.disp.x, 3), "y": round(tr.disp.y, 3), "rot": tr.rot, "mirror": tr.is_mirror()},
            "bbox_um": [round(box.left, 3), round(box.bottom, 3), round(box.right, 3), round(box.top, 3)],
            "pad_opening_um": [
                round(world_glass.left, 3),
                round(world_glass.bottom, 3),
                round(world_glass.right, 3),
                round(world_glass.top, 3),
            ],
            "pad_centre_um": [
                round((world_glass.left + world_glass.right) / 2, 3),
                round((world_glass.bottom + world_glass.top) / 2, 3),
            ],
            "core_m2_pins_um": m2_pins,
        }

    # Count all frame cell instances (for LVS reference generation)
    from collections import Counter
    frame_counts = Counter(inst.cell.name for inst in top.each_inst())

    # Write deterministic OASIS (canonical compression, no extra metadata)
    with tempfile.TemporaryDirectory() as tmp:
        oas_path = Path(tmp) / "padring_0p5x0p5.oas"
        opts = db.SaveLayoutOptions()
        opts.format = "OASIS"
        opts.oasis_compression_level = 6
        ly.write(str(oas_path), opts)
        oas_bytes = oas_path.read_bytes()

    meta = {
        "schema": "run3-standalone-padring-meta/1",
        "slot": cfg.SLOT_NAME,
        "die_area_um": list(cfg.DIE_AREA_UM),
        "core_area_um": list(cfg.CORE_AREA_UM),
        "padring_oas": "padring_0p5x0p5.oas",
        "padring_oas_sha256": hashlib.sha256(oas_bytes).hexdigest(),
        "template_repo": cfg.TEMPLATE_REPO,
        "template_commit": cfg.TEMPLATE_COMMIT,
        "pad_openings_count": len(pad_openings),
        "frame_instance_counts": dict(sorted(frame_counts.items())),
        "pads": pad_coords,
    }
    return meta, oas_bytes


def run_librelane_padring(template_dir: Path, pdk_root: Path, threads: int) -> tuple[dict, bytes]:
    """Run the wafer.space template's LibreLane PadringFlow on our retyped slot."""
    import yaml
    from librelane.flows.sequential import SequentialFlow
    from librelane.state import DesignFormat, State
    from librelane.steps import KLayout, Odb, OpenROAD

    slot_yaml = HERE / "slot_0p5x0p5_standalone.yaml"
    padring_v = HERE / "padring_top.v"
    flow_cfg = {}
    for path in (
        slot_yaml,
        template_dir / "librelane/macros/macros_5v.yaml",
        template_dir / "librelane/config.yaml",
    ):
        flow_cfg.update(yaml.safe_load(path.read_text()))
    flow_cfg["MACROS"].pop("gf180mcu_fd_ip_sram__sram512x8m8wm1", None)
    flow_cfg.pop("PDN_MACRO_CONNECTIONS", None)
    flow_cfg["VERILOG_FILES"] = [str(padring_v)]
    flow_cfg["OPENROAD_THREADS"] = threads

    class StandalonePadringFlow(SequentialFlow):
        Steps = [
            OpenROAD.Floorplan,
            OpenROAD.PadRing,
            Odb.ManualMacroPlacement,
            KLayout.StreamOut,
            KLayout.SealRing,
        ]

    flow = StandalonePadringFlow(
        flow_cfg,
        design_dir=str(template_dir / "librelane"),
        pdk_root=str(pdk_root),
        pdk="gf180mcuD",
        scl="gf180mcu_fd_sc_mcu7t5v0",
        pad="gf180mcu_fd_io",
    )
    final_state = flow.start(
        with_initial_state=State({DesignFormat.NETLIST: str(padring_v)})
    )
    gds_path = Path(str(final_state[DesignFormat.GDS]))
    def_path = Path(str(final_state[DesignFormat.DEF]))
    return extract_padring_metadata(gds_path, def_path)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--template-dir", type=Path, help="Checkout of wafer-space/gf180mcu-project-template")
    parser.add_argument("--pdk-root", type=Path, default=Path(os.environ.get("PDK_ROOT", "/home/ubuntu/.ciel")))
    parser.add_argument("--threads", type=int, default=2)
    parser.add_argument("--emit-only", action="store_true", help="Only emit slot YAML and padring Verilog")
    parser.add_argument("--check", action="store_true", help="Check emitted slot YAML and Verilog against committed files")
    args = parser.parse_args()

    slot_text = render_slot_yaml()
    verilog_text = render_padring_verilog()
    slot_path = HERE / "slot_0p5x0p5_standalone.yaml"
    verilog_path = HERE / "padring_top.v"

    if args.check:
        for p, expected in ((slot_path, slot_text), (verilog_path, verilog_text)):
            if not p.exists() or p.read_text() != expected:
                raise SystemExit(f"Stale generated padring input: {p.relative_to(cfg.ROOT)}")
        print("OK: padring inputs match pad_config.py")
        return

    slot_path.write_text(slot_text)
    verilog_path.write_text(verilog_text)
    if args.emit_only:
        print(f"Wrote {slot_path.name} and {verilog_path.name}")
        return

    if not args.template_dir:
        raise SystemExit("--template-dir is required unless --emit-only or --check is set")
    meta, oas_bytes = run_librelane_padring(args.template_dir.resolve(), args.pdk_root.resolve(), args.threads)
    (HERE / "padring_0p5x0p5.oas").write_bytes(oas_bytes)
    (HERE / "padring_meta.json").write_text(json.dumps(meta, indent=2, sort_keys=True) + "\n")
    print(f"Wrote padring_0p5x0p5.oas ({len(oas_bytes)} bytes, sha256={meta['padring_oas_sha256'][:12]}...)")


if __name__ == "__main__":
    main()
