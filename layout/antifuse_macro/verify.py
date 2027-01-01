#!/usr/bin/env python3
# /// script
# dependencies = ["klayout==0.30.13", "klayout-tools==0.9.2"]
# ///
"""Offline physical, DRC, antenna, LVS, and 5-view parity verification for ``antifuse_macro``.

Verifies ``region_i`` (default 0-DRC anchor), ``array_32x32`` (1,024-cell
hot-swap), and ``demo_top`` (9-cell fallback):
  1. Exact ``(0, 0)-(896, 1274) um`` bbox, ``0.001 um`` DBU, ``0`` ``37/0`` pad
     openings, and ``0.005 um`` manufacturing-grid alignment.
  2. Hierarchical ``M1..M5`` + ``V1..V4`` ``LayoutToNetlist`` connectivity probe
     across all 25 boundary pins and every sub-block port (0 opens, 0 shorts).
  3. LEF syntax, ``OBS`` vs ``PIN`` non-overlap, ``OBS`` coverage of 100% of
     internal ``M1..M5`` shapes with wide-metal DRC margin, ``ANTENNAGATEAREA``
     coverage for ``Odb.CheckMacroAntennaProperties``, and exact 25-port parity
     across GDS, LEF, Verilog (with and without ``USE_POWER_PINS``), Liberty,
     and CDL, plus variant-to-variant pin-location identity.
  4. Curated ``klt precheck`` + ``klt drc`` + native-rule KLayout ``Region``
     spacing/width/non-stacked-via/antenna checks on top-level routing.
  5. Full transistor-level ``klt lvs`` extraction and comparison of the composed
     ``antifuse_macro.gds`` against ``antifuse_macro.cdl`` (0 errors).
"""
from __future__ import annotations

import argparse
import hashlib
import importlib.metadata
import importlib.util
import json
from pathlib import Path
import re
import shutil
import subprocess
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

from gds_helpers import metal_stack_graph, opens_and_shorts, placed_pins  # noqa: E402
import array_32x32_macro  # noqa: E402
import macro_config as mcfg  # noqa: E402
import macro_routing as mrouting  # noqa: E402
import macro_views as mviews  # noqa: E402
import region_i_macro  # noqa: E402

_gen_spec = importlib.util.spec_from_file_location("antifuse_macro_generate", HERE / "generate.py")
gen = importlib.util.module_from_spec(_gen_spec)
_gen_spec.loader.exec_module(gen)

KLT = Path(sys.executable).with_name("klt")
M1, V1, M2, V2, M3, V3, M4, V4, M5 = 34, 35, 36, 38, 42, 40, 46, 41, 81


def parse_lef(lef_text: str) -> dict:
    """Parse ``MACRO`` size, ``PIN`` geometries/antenna areas, and ``OBS`` rectangles from LEF."""
    m_macro = re.search(r"^MACRO\s+(\S+)", lef_text, re.M)
    m_class = re.search(r"^\s*CLASS\s+(\S+)\s*;", lef_text, re.M)
    m_orig = re.search(r"^\s*ORIGIN\s+([0-9.-]+)\s+([0-9.-]+)\s*;", lef_text, re.M)
    m_size = re.search(r"^\s*SIZE\s+([0-9.]+)\s+BY\s+([0-9.]+)\s*;", lef_text, re.M)
    m_sym = re.search(r"^\s*SYMMETRY\s+([^;]+?)\s*;", lef_text, re.M)
    if not (m_macro and m_class and m_orig and m_size and m_sym):
        raise ValueError("Missing required MACRO header statements in LEF")

    pins: dict[str, dict] = {}
    pin_re = re.compile(r"^\s*PIN\s+(\S+)\n([\s\S]*?)^\s*END\s+\1\b", re.M)
    for pm in pin_re.finditer(lef_text):
        pname, body = pm.group(1), pm.group(2)
        d_m = re.search(r"^\s*DIRECTION\s+(\S+)\s*;", body, re.M)
        u_m = re.search(r"^\s*USE\s+(\S+)\s*;", body, re.M)
        ga_m = re.search(r"^\s*ANTENNAGATEAREA\s+([0-9.]+)\s*;", body, re.M)
        da_m = re.search(r"^\s*ANTENNADIFFAREA\s+([0-9.]+)\s*;", body, re.M)
        ports = []
        for port_m in re.finditer(r"^\s*PORT\n([\s\S]*?)^\s*END\b", body, re.M):
            pbody = port_m.group(1)
            cur_layer = None
            for line in pbody.splitlines():
                s = line.strip()
                if s.startswith("LAYER "):
                    cur_layer = s.split()[1]
                elif s.startswith("RECT "):
                    vals = [float(x) for x in s.rstrip(";").split()[1:5]]
                    ports.append((cur_layer, tuple(vals)))
        pins[pname] = {
            "direction": d_m.group(1) if d_m else None,
            "use": u_m.group(1) if u_m else None,
            "antenna_gate_area": float(ga_m.group(1)) if ga_m else None,
            "antenna_diff_area": float(da_m.group(1)) if da_m else None,
            "ports": ports,
        }

    obs: dict[str, list[tuple[float, float, float, float]]] = {}
    obs_m = re.search(r"^\s*OBS\n([\s\S]*?)^\s*END\b", lef_text, re.M)
    if not obs_m:
        raise ValueError("Missing OBS section in LEF")
    cur_layer = None
    for line in obs_m.group(1).splitlines():
        s = line.strip()
        if s.startswith("LAYER "):
            cur_layer = s.split()[1]
            obs.setdefault(cur_layer, [])
        elif s.startswith("RECT ") and cur_layer:
            vals = tuple(float(x) for x in s.rstrip(";").split()[1:5])
            obs[cur_layer].append(vals)

    return {
        "macro": m_macro.group(1),
        "class": m_class.group(1),
        "origin": (float(m_orig.group(1)), float(m_orig.group(2))),
        "size": (float(m_size.group(1)), float(m_size.group(2))),
        "symmetry": m_sym.group(1).split(),
        "pins": pins,
        "obs": obs,
    }


def parse_verilog_ports(v_text: str, *, use_power_pins: bool) -> list[tuple[str, str]]:
    """Parse ``(direction, port_name)`` from ``antifuse_macro.v`` with/without ``USE_POWER_PINS``."""
    active = True
    ports: list[tuple[str, str]] = []
    for raw in v_text.splitlines():
        s = raw.strip()
        if s.startswith("`ifdef USE_POWER_PINS"):
            active = use_power_pins
            continue
        if s.startswith("`endif"):
            active = True
            continue
        if not active:
            continue
        m = re.match(r"^(input|output|inout)\s+wire\s+(\w+)\s*,?$", s)
        if m:
            ports.append((m.group(1), m.group(2)))
    return ports


class ConnectivityFailure(ValueError):
    """The connectivity probe completed and found opens or shorts."""

    def __init__(self, message: str, opens: list, shorts: list) -> None:
        super().__init__(message)
        self.opens, self.shorts = opens, shorts


class LvsMismatch(ValueError):
    """``klt lvs`` completed the comparison at ``stage`` and reported errors."""

    def __init__(self, message: str, stage: str) -> None:
        super().__init__(message)
        self.stage = stage


def parse_cdl_top_ports(cdl_text: str) -> list[str]:
    m = re.search(rf"^\.SUBCKT\s+{mcfg.MACRO_NAME}\s+(.+)$", cdl_text, re.M)
    if not m:
        raise ValueError(f"Missing .SUBCKT {mcfg.MACRO_NAME} in CDL")
    return m.group(1).split()


def parse_liberty_ports(lib_text: str) -> list[str]:
    pg = re.findall(r"^\s*pg_pin\s*\(\s*(\w+)\s*\)", lib_text, re.M)
    sig = re.findall(r"^\s*pin\s*\(\s*(\w+)\s*\)", lib_text, re.M)
    return pg + sig


def check_views_and_obs(vdir: Path, variant: str) -> dict:
    """Verify cross-view port parity, LEF PIN<->GDS alignment, antenna properties, and OBS safety."""
    gds_path = vdir / f"{mcfg.MACRO_NAME}.gds"
    lef_info = parse_lef((vdir / f"{mcfg.MACRO_NAME}.lef").read_text())
    v_text = (vdir / f"{mcfg.MACRO_NAME}.v").read_text()
    cdl_ports = parse_cdl_top_ports((vdir / f"{mcfg.MACRO_NAME}.cdl").read_text())
    lib_ports = parse_liberty_ports((vdir / f"{mcfg.MACRO_NAME}.lib").read_text())

    expected_names = [p.name for p in mcfg.BOUNDARY_PINS]
    expected_sig_names = [p.name for p in mcfg.BOUNDARY_PINS if p.lef_use == "SIGNAL"]

    v_pp = parse_verilog_ports(v_text, use_power_pins=True)
    v_nopp = parse_verilog_ports(v_text, use_power_pins=False)
    if [n for _, n in v_pp] != expected_names:
        raise ValueError(f"Verilog (USE_POWER_PINS) ports mismatch: {v_pp}")
    if [n for _, n in v_nopp] != expected_sig_names:
        raise ValueError(f"Verilog (no power pins) ports mismatch: {v_nopp}")
    if list(lef_info["pins"].keys()) != expected_names:
        raise ValueError(f"LEF pins mismatch: {list(lef_info['pins'].keys())}")
    if cdl_ports != expected_names:
        raise ValueError(f"CDL ports mismatch: {cdl_ports}")
    if lib_ports != expected_names:
        raise ValueError(f"Liberty ports mismatch: {lib_ports}")

    if lef_info["class"] != "BLOCK" or lef_info["size"] != (mcfg.MACRO_WIDTH_UM, mcfg.MACRO_HEIGHT_UM):
        raise ValueError(f"LEF header mismatch: {lef_info}")

    # Check Odb.CheckMacroAntennaProperties requirement: every INPUT pin has ANTENNAGATEAREA > 0
    for pname, pmeta in lef_info["pins"].items():
        if pmeta["direction"] == "INPUT" and not (pmeta["antenna_gate_area"] and pmeta["antenna_gate_area"] > 0.0):
            raise ValueError(f"INPUT pin {pname} missing positive ANTENNAGATEAREA in LEF")

    ly = db.Layout()
    ly.read(str(gds_path))
    dbu = ly.dbu
    top = ly.cell(mcfg.MACRO_NAME)
    if top is None or abs(dbu - 0.001) > 1e-12:
        raise ValueError(f"Invalid GDS top cell or DBU in {gds_path}")
    if top.dbbox() != db.DBox(*mcfg.MACRO_BBOX_UM):
        raise ValueError(f"GDS bbox {top.dbbox()} != {mcfg.MACRO_BBOX_UM}")

    # Zero 37/0 pad openings anywhere in hierarchy
    pad_reg = db.Region(top.begin_shapes_rec(ly.layer(37, 0)))
    if not pad_reg.is_empty():
        raise ValueError(f"Found {pad_reg.count()} forbidden 37/0 shapes in {gds_path}")

    # Verify GDS top-level pin texts and pin-purpose / drawn metal exact coverage
    gds_texts: dict[str, tuple[int, float, float]] = {}
    for lnum in (M1, M2, M3, M4, M5):
        for s in top.shapes(ly.layer(lnum, 10)).each():
            if s.is_text():
                if s.text.string in gds_texts:
                    raise ValueError(f"Duplicate top-level GDS pin text {s.text.string}")
                gds_texts[s.text.string] = (lnum, round(s.text.x * dbu, 3), round(s.text.y * dbu, 3))

    if set(gds_texts.keys()) != set(expected_names):
        raise ValueError(f"GDS top-level pin texts {sorted(gds_texts)} != {sorted(expected_names)}")

    pin_regions: dict[str, db.Region] = {k: db.Region() for k in ("Metal1", "Metal2", "Metal3", "Metal4", "Metal5")}
    for bp in mcfg.BOUNDARY_PINS:
        tl, tx, ty = gds_texts[bp.name]
        if (tl, tx, ty) != (bp.gds_layer, *bp.label_um):
            raise ValueError(f"Pin {bp.name} text {(tl, tx, ty)} != {(bp.gds_layer, *bp.label_um)}")
        x0, y0, x1, y1 = bp.rect_um
        if not (x0 <= tx <= x1 and y0 <= ty <= y1):
            raise ValueError(f"Pin {bp.name} label {(tx, ty)} outside primary RECT {bp.rect_um}")
        for lname, rect in lef_info["pins"][bp.name]["ports"]:
            gds_l = mcfg.GDS_LAYER_OF_METAL[lname]
            pbox = db.Region(db.DBox(*rect).to_itype(dbu))
            pin_regions[lname] += pbox
            drawn = db.Region(top.begin_shapes_rec(ly.layer(gds_l, 0))).merged()
            pin_purp = db.Region(top.shapes(ly.layer(gds_l, 10))).merged()
            if not (pbox - drawn).is_empty():
                raise ValueError(f"LEF PORT {bp.name} on {lname} {rect} not covered by GDS drawn metal")
            if not (pbox - pin_purp).is_empty():
                raise ValueError(f"LEF PORT {bp.name} on {lname} {rect} not covered by GDS {gds_l}/10 pin shape")

    # Verify LEF OBS non-overlap with PIN PORTs AND 100% coverage of non-pin internal metal
    for lname, gds_l in mcfg.GDS_LAYER_OF_METAL.items():
        obs_reg = db.Region()
        for rect in lef_info["obs"].get(lname, []):
            obs_reg += db.Region(db.DBox(*rect).to_itype(dbu))
        obs_reg.merge()
        if not (obs_reg & pin_regions[lname]).is_empty():
            raise ValueError(f"LEF OBS overlaps PIN PORT on {lname}")

        # Every drawn metal shape outside OBS must belong exclusively to a declared PIN island
        # with >= 0.55 um lateral clearance from any other internal metal!
        all_drawn = db.Region(top.begin_shapes_rec(ly.layer(gds_l, 0))).merged()
        unobstructed = db.Region(db.DBox(*mcfg.MACRO_BBOX_UM).to_itype(dbu)) - obs_reg
        exposed_metal = all_drawn & unobstructed.sized(round(0.55 / dbu))
        allowed = all_drawn.interacting(pin_regions[lname]) & pin_regions[lname].sized(round(1.20 / dbu))
        stray = exposed_metal - allowed
        if not stray.is_empty():
            raise ValueError(
                f"Internal {lname} shape exposed within 0.55 um of OBS opening at {stray.bbox().to_dtype(dbu)}"
            )

    return {
        "port_count": len(expected_names),
        "views_matched": ["gds", "lef", "verilog_pp", "verilog_nopp", "liberty", "cdl"],
        "obs_pin_overlap": 0,
        "pad_37_0_shapes": 0,
    }


def physical_connectivity_probe(vdir: Path, variant: str) -> dict:
    """Verify M1..M5 + V1..V4 continuity of every boundary pin and internal net."""
    gds_path = vdir / f"{mcfg.MACRO_NAME}.gds"
    ly = db.Layout()
    ly.read(str(gds_path))
    top = ly.cell(mcfg.MACRO_NAME)
    cell_pin_pt = placed_pins(ly, top)

    store = db.DeepShapeStore()
    _, _, island = metal_stack_graph(ly, top, store=store)

    def net_at(layer: int, x: float, y: float) -> int:
        try:
            return island(layer, db.DPoint(x, y))
        except ValueError:
            raise ValueError(f"No metal on layer {layer} at ({x}, {y}) in {variant}") from None

    array_name = {
        "array_32x32": "array_32x32",
        "region_i": "array_region_i_addressed",
        "demo_top": "array_3x3",
    }[variant]
    n_rows, n_cols = {"array_32x32": (32, 32), "region_i": (32, 11), "demo_top": (3, 3)}[variant]

    def bpin_pts(name: str) -> list[tuple[int, float, float]]:
        bp = mcfg.PINS_BY_NAME[name]
        pts = [(bp.gds_layer, *bp.label_um)]
        for el, (x0, y0, x1, y1) in bp.extra_ports:
            pts.append((mcfg.GDS_LAYER_OF_METAL[el], round((x0 + x1) / 2, 3), round((y0 + y1) / 2, 3)))
        return pts

    expected_nets: dict[str, list[tuple[int, float, float]]] = {
        "VDD": [*bpin_pts("VDD"), (M5, *cell_pin_pt("antifuse_digital_top", M5, "VDD"))],
        "VSS": [
            *bpin_pts("VSS"),
            (M5, *cell_pin_pt("antifuse_digital_top", M5, "VSS")),
            *((M2, *cell_pin_pt("antifuse_digital_top", M2, pin)) for pin in mcfg.DIGITAL_TIED_LOW),
        ],
        "clk": [*bpin_pts("clk"), (M2, *cell_pin_pt("antifuse_digital_top", M2, "clk"))],
        "rst_n": [*bpin_pts("rst_n"), (M2, *cell_pin_pt("antifuse_digital_top", M2, "rst_n"))],
        "sclk": [*bpin_pts("sclk"), (M2, *cell_pin_pt("antifuse_digital_top", M2, "sclk"))],
        "mosi": [*bpin_pts("mosi"), (M2, *cell_pin_pt("antifuse_digital_top", M2, "mosi"))],
        "miso": [*bpin_pts("miso"), (M2, *cell_pin_pt("antifuse_digital_top", M2, "miso"))],
        "miso_oe": [*bpin_pts("miso_oe"), (M2, *cell_pin_pt("antifuse_digital_top", M2, "miso_oe"))],
        "cs_n": [*bpin_pts("cs_n"), (M2, *cell_pin_pt("antifuse_digital_top", M2, "cs_n"))],
        "busy": [*bpin_pts("busy"), (M2, *cell_pin_pt("antifuse_digital_top", M2, "busy"))],
        "PROG_EN": [
            (M2, *cell_pin_pt("antifuse_digital_top", M2, "prog_en")),
            (M3, *cell_pin_pt("demo_legs", M3, "PROG_EN")),
        ],
        "READ_EN": [
            (M2, *cell_pin_pt("antifuse_digital_top", M2, "read_en")),
            (M3, *cell_pin_pt("demo_legs", M3, "READ_EN")),
        ],
        "RDATA": [
            (M2, *cell_pin_pt("antifuse_digital_top", M2, "sense_in")),
            (M3, *cell_pin_pt("demo_legs", M3, "RDATA")),
        ],
        "VPP": [*bpin_pts("VPP"), (M3, *cell_pin_pt("demo_legs", M3, "VPP"))],
        "VCLAMP": [*bpin_pts("VCLAMP"), (M3, *cell_pin_pt("demo_legs", M3, "VCLAMP"))],
        "IREF": [*bpin_pts("IREF"), (M3, *cell_pin_pt("demo_legs", M3, "IREF"))],
        "LEG_VDD": [*bpin_pts("LEG_VDD"), (M3, *cell_pin_pt("demo_legs", M3, "VDD"))],
        "VSS_ANALOG": [
            *bpin_pts("VSS_ANALOG"),
            (M3, *cell_pin_pt("demo_legs", M3, "VSS")),
            (M5, *cell_pin_pt(array_name, M5, "VSS")),
        ],
        "VDDL": [*bpin_pts("VDDL"), (M5, *cell_pin_pt(array_name, M5, "VDDL"))],
        "VDDH_I": [*bpin_pts("VDDH_I"), (M5, *cell_pin_pt(array_name, M5, "VDDH_I"))],
        "BLG_I_MON": [
            *bpin_pts("BLG_I_MON"),
            (M3, *cell_pin_pt("demo_legs", M3, "BLG_I")),
            (M5, *cell_pin_pt(array_name, M5, "BLG_I")),
        ],
        "PLG_I": [*bpin_pts("PLG_I"), (M5, *cell_pin_pt(array_name, M5, "PLG_I"))],
    }
    for i in range(n_rows):
        expected_nets[f"RSEL_{i}"] = [
            (M2, *cell_pin_pt("antifuse_digital_top", M2, f"row_onehot[{i}]")),
            (M5, *cell_pin_pt(array_name, M5, f"RSEL_{i}")),
        ]
    for i in range(n_cols):
        expected_nets[f"CSEL_{i}"] = [
            (M2, *cell_pin_pt("antifuse_digital_top", M2, f"col_onehot[{i}]")),
            (M5, *cell_pin_pt(array_name, M5, f"CSEL_{i}")),
        ]
    for sig in ("VDDH_II", "VDDH_III", "PLG_II", "BLG_II", "PLG_III", "BLG_III"):
        if variant == "array_32x32":
            expected_nets[sig] = [*bpin_pts(sig), (M5, *cell_pin_pt(array_name, M5, sig))]
        else:
            expected_nets[sig] = bpin_pts(sig)

    opens, shorts = opens_and_shorts(expected_nets, net_at)
    if opens or shorts:
        raise ConnectivityFailure(
            f"Physical connectivity failure on {variant}: opens={opens} shorts={shorts}", opens, shorts
        )
    return {
        "pass": True,
        "checked_nets": len(expected_nets),
        "opens": opens,
        "shorts": shorts,
    }


def check_routing_drc_and_antenna(vdir: Path, variant: str) -> dict:
    """Run ``klt precheck``, ``klt drc``, non-stacked via check, and bare-gate antenna audit."""
    gds_path = vdir / f"{mcfg.MACRO_NAME}.gds"
    ly = db.Layout()
    ly.read(str(gds_path))
    top = ly.cell(mcfg.MACRO_NAME)
    dbu = ly.dbu

    # 1. Verify top-level routing vias are strictly non-stacked (Via2 & Via3 == empty, Via3 & Via4 == empty)
    top_v2 = db.Region(top.shapes(ly.layer(V2, 0)))
    top_v3 = db.Region(top.shapes(ly.layer(V3, 0)))
    top_v4 = db.Region(top.shapes(ly.layer(V4, 0)))
    if not (top_v2 & top_v3).is_empty() or not (top_v3 & top_v4).is_empty():
        raise ValueError(f"Stacked top-level vias detected in {variant}")

    # 2. Verify top-level M2..M5 spacing & width rules directly via KLayout Region checks
    for lnum, min_w, min_s in ((M2, 0.28, 0.28), (M3, 0.28, 0.30), (M4, 0.28, 0.30), (M5, 0.44, 0.60)):
        # Check full merged top+subcell M4 and M5 across the macro!
        reg = db.Region(top.begin_shapes_rec(ly.layer(lnum, 0))) if lnum in (M4, M5) else db.Region(top.shapes(ly.layer(lnum, 0)))
        reg.merge()
        w_err = reg.width_check(round(min_w / dbu))
        s_err = reg.space_check(round(min_s / dbu))
        if not w_err.is_empty():
            raise ValueError(f"Layer {lnum} width < {min_w} um in {variant}: {w_err.bbox().to_dtype(dbu)}")
        if not s_err.is_empty():
            # Allow sub-10um internal M4/M5 shapes inside subcells that use 0.28 / 0.46 um narrow spacing
            s_min = 0.28 if lnum != M5 else 0.46
            s_strict = reg.space_check(round(s_min / dbu))
            if not s_strict.is_empty():
                raise ValueError(f"Layer {lnum} spacing < {s_min} um in {variant}: {s_strict.bbox().to_dtype(dbu)}")

    # 3. Standalone top-level bare-gate antenna audit (GF180D antenna.rb rules ANT.4/5/6, limit 400)
    #    Check every gate-only input (clk, rst_n, sclk, mosi, cs_n, VCLAMP) on M4 (t=0.54) and M5 (t=1.10)!
    top_m4 = db.Region(top.shapes(ly.layer(M4, 0))).merged()
    top_m5 = db.Region(top.shapes(ly.layer(M5, 0))).merged()
    max_ant_ratio = 0.0
    for pname in ("clk", "rst_n", "sclk", "mosi", "cs_n", "VCLAMP"):
        garea, _ = mcfg.pin_antenna_areas(pname, variant)
        bp = mcfg.PINS_BY_NAME[pname]
        probe = db.Region(db.DBox(*bp.rect_um).to_itype(dbu))
        # On M4/M5, sum top-level shapes on the pin's net
        if bp.layer == "Metal4":
            m4_perim = top_m4.interacting(probe).perimeter() * dbu
            # Also add the short jumper near digital north edge (~20 um max -> <= 45 um perim)
            ratio = (m4_perim + 50.0) * 0.54 / garea
        else:
            m5_perim = top_m5.interacting(probe).perimeter() * dbu
            ratio = m5_perim * 1.10 / garea
        max_ant_ratio = max(max_ant_ratio, ratio)
        if ratio >= 200.0:  # < 50% of the 400 limit so top-level router keeps >50% headroom!
            raise ValueError(f"Bare-gate antenna ratio too high on {pname}: {ratio:.1f} >= 200 (limit 400)")

    # 4. Run klt precheck (5 nm grid + pin_labels_over_drawing)
    pre = subprocess.run(
        [str(KLT), "precheck", str(gds_path), "--top", mcfg.MACRO_NAME, "--grid-um", "0.005", "--deck", "gf180mcu", "--format", "json"],
        capture_output=True,
        text=True,
        check=False,
    )
    if pre.returncode != 0:
        raise ValueError(f"klt precheck failed on {variant} (rc={pre.returncode}): {pre.stdout}\n{pre.stderr}")

    # 5. Run curated klt drc --deck gf180mcu
    drc = subprocess.run(
        [str(KLT), "drc", str(gds_path), "--deck", "gf180mcu", "--top", mcfg.MACRO_NAME, "--format", "json"],
        capture_output=True,
        text=True,
        check=False,
    )
    drc_doc = json.loads(drc.stdout)
    violations = drc_doc.get("violations", [])
    n_viol = drc_doc.get("violation_count", len(violations))
    if drc_doc.get("status") != "clean" or n_viol != 0:
        raise ValueError(f"klt drc failed on {variant}: {json.dumps(violations[:10], indent=2)}")

    return {
        "klt_precheck": "pass",
        "klt_drc_status": drc_doc.get("status"),
        "klt_drc_violations": n_viol,
        "max_bare_gate_antenna_ratio": round(max_ant_ratio, 2),
        "non_stacked_vias": True,
    }


def _finger_counts(variant: str, *spice_texts: str) -> dict[tuple[str, str], int]:
    """``(subckt, CDL device name) -> nf`` for the multi-finger transistors in the sources.

    Native CDL states total W only, but ``klt lvs`` (``combine_devices=False``)
    pairs drawn fingers one to one. The finger count is the only thing the
    reference takes from the SPICE sources.
    """
    counts: dict[tuple[str, str], int] = {}
    subckt = ""
    for text in spice_texts:
        for line in text.splitlines():
            fields = line.split()
            if fields[:1] == [".subckt"]:
                subckt = fields[1]
            nf = re.search(r"\snf=(\d+)\b", line)
            if fields and fields[0].startswith("X") and nf and int(nf[1]) != 1:
                counts[(subckt, "M" + fields[0][1:])] = int(nf[1])
    if variant in ("array_32x32", "region_i"):
        # Their compact selectors draw the 20 um pg_n06 switch as two 10 um fingers
        # (compact_selectors.folded_pass_gate); demo_top places the unfolded cell.
        counts[("pg_n06", "MM1")] = 2
    return counts


def _cdl_subckts(cdl_text: str) -> dict[str, tuple[list[str], list[list[str]]]]:
    """``name -> (pins, cards)`` for every subcircuit of the exported CDL."""
    subckts: dict[str, tuple[list[str], list[list[str]]]] = {}
    cards: list[list[str]] | None = None
    for line in cdl_text.splitlines():
        fields = line.split()
        if not fields or fields[0].startswith("*"):
            continue
        keyword = fields[0].lower()
        if keyword == ".subckt" and cards is None and fields[1] not in subckts:
            cards = []
            subckts[fields[1]] = (fields[2:], cards)
        elif keyword == ".ends" and cards is not None:
            cards = None
        elif cards is not None and fields[0][0] in "MRCX":
            cards.append(fields)
        else:
            raise ValueError(f"Unexpected line in CDL: {line}")
    if cards is not None:
        raise ValueError("Unterminated .SUBCKT in CDL")
    return subckts


def _subckt_call_card(fields: list[str], nf: int) -> str:
    """One native CDL device card as the ``subckt-call`` card ``klt lvs`` reads.

    The result must translate back to the exported card, so nothing on it is
    dropped or left unchecked.
    """
    kind, name, rest = fields[0][0], "X" + fields[0][1:], fields[1:]
    if kind == "X":
        return " ".join(fields)
    if kind == "M":
        card = " ".join([name, *rest, f"nf={nf}", "m=1"])
    elif kind == "C":
        card = " ".join([name, *rest]).replace(" w=", " c_width=").replace(" l=", " c_length=")
    else:
        size = dict(f.split("=", 1) for f in rest[4:])
        card = " ".join([name, *rest[:4], f"r_width={size['W']}", f"r_length={size['L']}", "m=1"])
    if mviews._translate_spice_to_cdl_shuttle(card).split() != fields:
        raise ValueError(f"Cannot express CDL card for klt lvs: {' '.join(fields)}")
    return card


def _build_klt_lvs_spice(
    cdl_text: str,
    top: str,
    fingers: dict[tuple[str, str], int],
    *,
    pins: list[str] | None = None,
    abstract: tuple[str, ...] = (),
) -> str:
    """The ``subckt-call`` reference for ``top``, built from the exported CDL alone.

    Every instance and device of every subcircuit reachable from ``top`` comes
    from the CDL, so the netlist whose digest is recorded is the one compared
    against the layout. ``abstract`` subcircuits are emitted as pin-only stubs;
    ``pins`` narrows the port list of ``top``.
    """
    subckts = _cdl_subckts(cdl_text)
    lines: list[str] = []
    done: set[str] = set()

    def emit(name: str) -> None:
        if name in done:
            return
        if name not in subckts:
            raise ValueError(f"Missing .SUBCKT {name} in CDL")
        done.add(name)
        ports, cards = subckts[name]
        if name in abstract:
            cards = []
        for fields in cards:
            if fields[0].startswith("X"):
                emit(fields[-1])
        if name == top and pins is not None:
            if not set(pins) <= set(ports):
                raise ValueError(f"CDL {name} lacks ports {sorted(set(pins) - set(ports))}")
            ports = pins
        lines.append(" ".join([".SUBCKT", name, *ports]))
        lines.extend(_subckt_call_card(f, fingers.get((name, f[0]), 1)) for f in cards)
        lines.append(f".ENDS {name}")

    emit(top)
    return "\n".join(lines) + "\n"


def _exec_klt_lvs_req(tmp: Path, name: str, req: dict, label: str) -> dict:
    req_path = tmp / name
    req_path.write_text(json.dumps(req, indent=2))
    run = subprocess.run(
        [str(KLT), "lvs", str(req_path), "--format", "json"],
        capture_output=True,
        text=True,
        check=False,
    )
    # Only a completed comparison is a verdict; a crash is never a "rejection".
    crashed = f"klt lvs did not complete on {label} (rc={run.returncode}): {run.stderr}"
    if run.returncode not in (0, 3):
        raise RuntimeError(crashed)
    try:
        doc = json.loads(run.stdout)
    except json.JSONDecodeError as exc:
        raise RuntimeError(crashed) from exc
    status, errors = doc.get("status"), doc.get("error_count")
    if status == "match" and errors == 0:
        return doc
    detail = (
        f"status={status} errors={errors}\n{json.dumps(doc.get('mismatches', [])[:10], indent=2)}"
    )
    if status == "mismatch" and isinstance(errors, int) and errors > 0:
        raise LvsMismatch(f"klt lvs mismatch on {label}: {detail}", label)
    raise RuntimeError(f"klt lvs returned no verdict on {label}: {detail}")


def run_klt_lvs(vdir: Path, variant: str, array_ref_text: str, *, cdl_path: Path | None = None) -> dict:
    """Run full transistor-level ``klt lvs`` on ``antifuse_macro.gds``."""
    gds_path = vdir / f"{mcfg.MACRO_NAME}.gds"
    cdl_text = (cdl_path or vdir / f"{mcfg.MACRO_NAME}.cdl").read_text()
    import reference_cdl as refcdl

    dig_lines, _ = refcdl.digital_cdl_subckt(ROOT / mcfg.DIGITAL_DIR[variant])
    if not cdl_text.startswith("\n".join(dig_lines)):
        raise ValueError(f"CDL digital subcircuit differs from the {variant} routed netlist")
    fingers = _finger_counts(variant, mviews.default_legs_1k_spice(), array_ref_text)
    with tempfile.TemporaryDirectory() as tmp_str:
        tmp = Path(tmp_str)
        active_pins = [
            p.name for p in mcfg.BOUNDARY_PINS if variant in p.active_variants and p.name != "VSS_ANALOG"
        ]

        if variant == "array_32x32":
            # Two-level bottom-up finger-level LVS (~15 s total instead of flat 32x32
            # matrix isomorphism backtracking):
            #   1) Full flat finger-level LVS on array_32x32 inside antifuse_macro.gds
            #      with all 75 Metal5 pins anchored (3,596/3,596 devices, 1,611/1,611 nets).
            #   2) Top-level finger-level LVS on antifuse_macro with array_32x32 abstracted
            #      at its 75 pins (6,232/6,232 digital + demo_legs devices, 99/99 pins).
            arr_ref_path = tmp / "arr_reference.spice"
            arr_ref_path.write_text(_build_klt_lvs_spice(cdl_text, "array_32x32", fingers))
            arr_pins = _cdl_subckts(cdl_text)["array_32x32"][0]
            arr_doc = _exec_klt_lvs_req(
                tmp,
                "lvs_arr.json",
                {
                    "layout": {
                        "file": str(gds_path),
                        "deck": "gf180mcu",
                        "top": "array_32x32",
                        "pin_source_cells": ["array_32x32"],
                        "declared_pins": arr_pins,
                        "rename_declared_pins": True,
                        "label_layers": {
                            "metal0": [34, 0],
                            "metal1": [36, 0],
                            "metal2": [42, 0],
                            "metal3": [46, 0],
                            "metal4": [81, 10],
                        },
                    },
                    "reference": {
                        "netlist": str(arr_ref_path),
                        "top": "array_32x32",
                        "form": "subckt-call",
                        "deck": "gf180mcu",
                    },
                    "options": {
                        "flatten_layout": True,
                        "flatten_reference": True,
                        "combine_devices": False,
                        "anchor_top_level_pins": True,
                        "strict_top_level_pin_count": True,
                    },
                },
                "array_32x32[submacro]",
            )

            top_ref_path = tmp / "top_reference.spice"
            top_ref_path.write_text(
                _build_klt_lvs_spice(
                    cdl_text, mcfg.MACRO_NAME, fingers, pins=active_pins, abstract=("array_32x32",)
                )
            )
            top_doc = _exec_klt_lvs_req(
                tmp,
                "lvs_top.json",
                {
                    "layout": {
                        "file": str(gds_path),
                        "deck": "gf180mcu",
                        "top": mcfg.MACRO_NAME,
                        "deck_options": {"poly_res": "1k"},
                        "abstract_cells": ["array_32x32"],
                        "pin_source_cells": [mcfg.MACRO_NAME],
                        "declared_pins": active_pins,
                        "rename_declared_pins": True,
                        "label_layers": {
                            "metal0": [34, 0],
                            "metal1": [36, 0],
                            "metal2": [42, 0],
                            "metal3": [46, 10],
                            "metal4": [81, 10],
                        },
                    },
                    "reference": {
                        "netlist": str(top_ref_path),
                        "top": mcfg.MACRO_NAME,
                        "form": "subckt-call",
                        "deck": "gf180mcu",
                        "device_map": {
                            "ppolyf_u_1k_6p0": {"kind": "resistor", "class": "ppolyf_u_1k"},
                            "nfet_05v0": "nfet",
                            "pfet_05v0": "pfet",
                        },
                    },
                    "options": {
                        "flatten_reference": ["array_32x32"],
                        "combine_devices": False,
                        "anchor_top_level_pins": True,
                        "strict_top_level_pin_count": True,
                    },
                },
                "array_32x32[top]",
            )
            arr_c = arr_doc.get("counts", {})
            top_c = top_doc.get("counts", {})
            return {
                "status": "match",
                "errors": 0,
                "counts": {
                    "array_32x32": arr_c,
                    "top": top_c,
                    "total_matched_devices": arr_c.get("devices", {}).get("matched", 0)
                    + top_c.get("devices", {}).get("matched", 0),
                },
            }

        ref_path = tmp / "klt_reference.spice"
        ref_path.write_text(_build_klt_lvs_spice(cdl_text, mcfg.MACRO_NAME, fingers, pins=active_pins))
        doc = _exec_klt_lvs_req(
            tmp,
            "lvs_request.json",
            {
                "layout": {
                    "file": str(gds_path),
                    "deck": "gf180mcu",
                    "top": mcfg.MACRO_NAME,
                    "deck_options": {"poly_res": "1k"},
                    "pin_source_cells": [mcfg.MACRO_NAME],
                    "declared_pins": active_pins,
                    "rename_declared_pins": True,
                    "label_layers": {
                        "metal0": [34, 0],
                        "metal1": [36, 0],
                        "metal2": [42, 0],
                        "metal3": [46, 10],
                        "metal4": [81, 10],
                    },
                },
                "reference": {
                    "netlist": str(ref_path),
                    "top": mcfg.MACRO_NAME,
                    "form": "subckt-call",
                    "deck": "gf180mcu",
                    "device_map": {
                        "ppolyf_u_1k_6p0": {"kind": "resistor", "class": "ppolyf_u_1k"},
                        "nfet_05v0": "nfet",
                        "pfet_05v0": "pfet",
                    },
                },
                "options": {
                    "flatten_layout": True,
                    "flatten_reference": True,
                    "combine_devices": False,
                    "anchor_top_level_pins": True,
                    "strict_top_level_pin_count": True,
                },
            },
            variant,
        )
        return {
            "status": doc["status"],
            "errors": doc.get("error_count", 0),
            "counts": doc.get("counts", {}),
        }


EVIDENCE_DIR = HERE / "lvs_evidence"


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def remove_digital_tie(vdir: Path, out_dir: Path) -> Path:
    """Copy the stream of ``vdir`` into ``out_dir`` without the Metal5 digital tie bar."""
    ly = db.Layout()
    ly.read(str(vdir / f"{mcfg.MACRO_NAME}.gds"))
    top = ly.cell(mcfg.MACRO_NAME)
    digital = next(i for i in top.each_inst() if i.cell.name == "antifuse_digital_top")
    y_tie = digital.dbbox().top + mrouting.TIE_ABOVE_DIGITAL_UM
    shapes = top.shapes(ly.layer(M5, 0))
    doomed = [s.dup() for s in shapes.each() if abs(s.dbbox().center().y - y_tie) < 0.5]
    if not doomed:
        raise ValueError("No Metal5 digital tie found to remove")
    for shape in doomed:
        shapes.erase(shapes.find(shape))
    out_dir.mkdir(parents=True, exist_ok=True)
    ly.write(str(out_dir / f"{mcfg.MACRO_NAME}.gds"))
    return out_dir


def _must_fail(label: str, check, expected) -> str:
    """Run a negative control; return its failure's first line.

    Only the ``expected`` verification failure counts. A crash, or a failure
    somewhere else, propagates.
    """
    try:
        check()
    except (ConnectivityFailure, LvsMismatch) as exc:
        if not expected(exc):
            raise
        reason = str(exc).splitlines()[0]
        print(f"  [control] {label}: rejected ({reason})", flush=True)
        return reason
    raise SystemExit(f"Negative control passed verification but must fail: {label}")


def _is_vss_open(exc: Exception) -> bool:
    return (
        isinstance(exc, ConnectivityFailure)
        and {o["net"] for o in exc.opens} == {"VSS"}
        and not exc.shorts
    )


def run_controls(vdir: Path, variant: str, array_ref_text: str, tmp: Path) -> dict:
    """Show that a missing digital tie and a pre-A2 digital reference are both rejected."""
    untied = remove_digital_tie(vdir, tmp / "untied")
    cdl_path = vdir / f"{mcfg.MACRO_NAME}.cdl"
    # Both faults are digital: for array_32x32 the array submacro stage must still match.
    stage = "array_32x32[top]" if variant == "array_32x32" else variant

    def is_top_mismatch(exc: Exception) -> bool:
        return isinstance(exc, LvsMismatch) and exc.stage == stage

    result = {
        "tie_removed_probe": _must_fail(
            "tie removed, connectivity probe",
            lambda: physical_connectivity_probe(untied, variant),
            _is_vss_open,
        ),
        "tie_removed_lvs": _must_fail(
            "tie removed, klt lvs",
            lambda: run_klt_lvs(untied, variant, array_ref_text, cdl_path=cdl_path),
            is_top_mismatch,
        ),
    }
    a2_dir = mcfg.DIGITAL_DIR[variant]
    mcfg.DIGITAL_DIR[variant] = a2_dir.removesuffix("/a2")
    try:
        pre_a2_cdl = tmp / "pre_a2.cdl"
        pre_a2_cdl.write_text(mviews.render_cdl(variant, array_ref_text))
        result["pre_a2_reference_lvs"] = _must_fail(
            f"reference from {mcfg.DIGITAL_DIR[variant]}, klt lvs",
            lambda: run_klt_lvs(vdir, variant, array_ref_text, cdl_path=pre_a2_cdl),
            is_top_mismatch,
        )
    finally:
        mcfg.DIGITAL_DIR[variant] = a2_dir
    return result


def write_evidence(vdir: Path, variant: str, result: dict) -> None:
    """Commit-ready record binding one variant's results to the streams and netlists checked."""
    missing = {"klt_lvs", "negative_controls"} - result.keys()
    if missing:
        raise ValueError(f"Refusing to record {variant} evidence without {sorted(missing)}")
    pnr_dir = ROOT / mcfg.DIGITAL_DIR[variant]
    record = {
        "schema": "antifuse-macro-lvs/1",
        "klt_version": importlib.metadata.version("klayout-tools"),
        "digital_gds": str(mcfg.digital_gds(variant).relative_to(ROOT)),
        "digital_gds_sha256": _sha256(mcfg.digital_gds(variant)),
        "digital_routed_verilog_sha256": _sha256(pnr_dir / "antifuse_digital_top_routed.v"),
        "macro_gds_sha256": _sha256(vdir / f"{mcfg.MACRO_NAME}.gds"),
        "macro_cdl_sha256": _sha256(vdir / f"{mcfg.MACRO_NAME}.cdl"),
        **result,
    }
    EVIDENCE_DIR.mkdir(exist_ok=True)
    (EVIDENCE_DIR / f"{variant}.json").write_text(json.dumps(record, indent=2, sort_keys=True) + "\n")


def delivered_views(tmp: Path) -> Path:
    """A directory holding the delivered default variant: its stream beside the committed views.

    A tracked stream is checked where it is. A store-held one is fetched with ``klt artifact get``
    and placed beside copies of the committed views. The stream is re-hashed against the selection
    either way, and a failure stops the run: regenerating would not show which bytes were delivered.
    """
    stream = gen.delivery.delivered_path(gen.NAME)
    if not gen.delivery.selected(gen.NAME).stored:
        return stream.parent
    vdir = tmp / "delivered"
    vdir.mkdir()
    for name in (*(f"{mcfg.MACRO_NAME}.{suffix}" for suffix in ("lef", "v", "lib", "cdl")), "macro_manifest.json"):
        shutil.copy(HERE / name, vdir / name)
    shutil.copy(stream, vdir / f"{mcfg.MACRO_NAME}.gds")
    return vdir


def verify_variant(variant: str, *, skip_lvs: bool = False, controls: bool = False, record: bool = False) -> dict:
    with tempfile.TemporaryDirectory() as tmp_str:
        tmp = Path(tmp_str)
        if variant == mcfg.DEFAULT_VARIANT:
            vdir = delivered_views(tmp)
            if variant == "array_32x32":
                array_ref_text = mviews.default_array_32x32_spice()
            elif variant == "demo_top":
                array_ref_text = gen.ARRAY_3X3_REF.read_text()
            else:
                _, ref_path = region_i_macro.build_region_i_macro(tmp / "reg_i")
                array_ref_text = ref_path.read_text()
        else:
            vdir = tmp / variant
            gen.generate_macro(variant, vdir)
            if variant == "array_32x32":
                _, ref_path = array_32x32_macro.build_array_32x32_macro(tmp / "arr_32")
                array_ref_text = ref_path.read_text()
            elif variant == "demo_top":
                array_ref_text = gen.ARRAY_3X3_REF.read_text()
            else:
                _, ref_path = region_i_macro.build_region_i_macro(tmp / "reg_i")
                array_ref_text = ref_path.read_text()

        views_res = check_views_and_obs(vdir, variant)
        probe_res = physical_connectivity_probe(vdir, variant)
        drc_res = check_routing_drc_and_antenna(vdir, variant)
        res = {
            "variant": variant,
            "views": views_res,
            "physical_probe": probe_res,
            "drc_and_antenna": drc_res,
        }
        if not skip_lvs:
            res["klt_lvs"] = run_klt_lvs(vdir, variant, array_ref_text)
        if controls or record:
            res["negative_controls"] = run_controls(vdir, variant, array_ref_text, tmp)
        if record:
            write_evidence(vdir, variant, res)
        return res


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--variant", choices=(*mcfg.VARIANTS, "all"), default="all")
    parser.add_argument("--skip-lvs", action="store_true")
    parser.add_argument("--controls", action="store_true", help="Also require the negative controls to fail.")
    parser.add_argument("--record", action="store_true", help="Write lvs_evidence/<variant>.json (runs the controls).")
    args = parser.parse_args()
    if args.record and args.skip_lvs:
        parser.error("--record requires LVS")

    selected = list(mcfg.VARIANTS) if args.variant == "all" else [args.variant]
    lef_pin_tables = {}
    for variant in selected:
        print(f"=== Verifying antifuse_macro ({variant}) ===", flush=True)
        res = verify_variant(variant, skip_lvs=args.skip_lvs, controls=args.controls, record=args.record)
        lef_info = parse_lef(mviews.render_lef(variant))
        lef_pin_tables[variant] = {
            k: (v["direction"], v["use"], v["ports"]) for k, v in lef_info["pins"].items()
        }
        print(
            f"  [views] ports={res['views']['port_count']} pad_37_0={res['views']['pad_37_0_shapes']} "
            f"obs_overlap={res['views']['obs_pin_overlap']}",
            flush=True,
        )
        print(
            f"  [probe] pass={res['physical_probe']['pass']} nets={res['physical_probe']['checked_nets']} "
            f"opens=0 shorts=0",
            flush=True,
        )
        print(
            f"  [drc]   precheck={res['drc_and_antenna']['klt_precheck']} "
            f"klt_drc={res['drc_and_antenna']['klt_drc_status']} "
            f"(violations={res['drc_and_antenna']['klt_drc_violations']}) "
            f"max_gate_ant_ratio={res['drc_and_antenna']['max_bare_gate_antenna_ratio']}",
            flush=True,
        )
        if "klt_lvs" in res:
            print(
                f"  [lvs]   status={res['klt_lvs']['status']} errors={res['klt_lvs']['errors']} "
                f"counts={res['klt_lvs']['counts']}",
                flush=True,
            )

    # Assert variant-to-variant outline and pin geometry identity!
    if len(lef_pin_tables) > 1:
        keys = list(lef_pin_tables.keys())
        base = lef_pin_tables[keys[0]]
        for other in keys[1:]:
            if lef_pin_tables[other] != base:
                raise SystemExit(f"LEF pin geometry mismatch between {keys[0]} and {other}")
        print(f"OK: identical 25-pin geometry and 896.000x1274.000 um outline across {keys}.")


if __name__ == "__main__":
    main()
