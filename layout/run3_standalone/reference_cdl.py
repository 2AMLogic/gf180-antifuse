"""Generate full-die native CDL reference netlists and the per-variant sizing record.

Zero Yosys or PDK dependency at runtime: reads the committed routed Verilog/DEF
under ``rtl/pnr/``, the committed ``demo_legs`` and array SPICE references, and
the bundled Apache-2.0 standard-cell subset ``padring/stdcell_subset.cdl``.
"""
from __future__ import annotations

from collections import Counter
from pathlib import Path
import re

import pad_config as cfg

HERE = Path(__file__).resolve().parent
ROOT = cfg.ROOT
STDCELL_CDL = HERE / "padring/stdcell_subset.cdl"
IO_CDL = HERE / "padring/io_subset.cdl"
LEGS_SPICE = ROOT / "layout/demo_legs/reference.spice"
RES_SHEET_OHM_PER_SQUARE = 2000.0  # ppolyf_u_2k_6p0 body in the 6.0 V area

# Foundry IO blackbox pin orders (exact match to gf180mcu_fd_io.cdl / LEF).
IO_SUBCKT_PINS = {
    "gf180mcu_fd_io__asig_5p0": ("ASIG5V", "DVDD", "DVSS", "VDD", "VSS"),
    "gf180mcu_fd_io__bi_24t": ("A", "CS", "DVDD", "DVSS", "IE", "OE", "PAD", "PD", "PU", "SL", "VDD", "VSS", "Y"),
    "gf180mcu_fd_io__in_c": ("DVDD", "DVSS", "PAD", "PD", "PU", "VDD", "VSS", "Y"),
    "gf180mcu_fd_io__in_s": ("DVDD", "DVSS", "PAD", "PD", "PU", "VDD", "VSS", "Y"),
    "gf180mcu_fd_io__dvdd": ("DVDD", "DVSS", "VSS"),
    "gf180mcu_fd_io__dvss": ("DVDD", "DVSS", "VDD"),
    "gf180mcu_fd_io__cor": ("DVDD", "DVSS", "VDD", "VSS"),
    "gf180mcu_fd_io__fill1": ("DVDD", "DVSS", "VDD", "VSS"),
    "gf180mcu_fd_io__fill5": ("DVDD", "DVSS", "VDD", "VSS"),
    "gf180mcu_fd_io__fill10": ("DVDD", "DVSS", "VDD", "VSS"),
    "gf180mcu_fd_io__fillnc": ("DVDD", "DVSS", "VDD", "VSS"),
}


def _clean_ident(name: str) -> str:
    """Turn a Verilog escaped identifier into a safe CDL identifier."""
    s = name.strip()
    if s.startswith("\\"):
        s = s[1:].strip()
    return re.sub(r"[^A-Za-z0-9_\[\]]", "_", s)


def digital_cdl_subckt(pnr_dir: Path) -> tuple[list[str], list[str]]:
    """Parse ``antifuse_digital_top_routed.v`` and ``.def`` into a native CDL subckt."""
    v_text = (pnr_dir / "antifuse_digital_top_routed.v").read_text()
    def_text = (pnr_dir / "antifuse_digital_top.def").read_text()

    # Verify wildcard rail pin bindings from DEF SPECIALNETS (same check as demo_top)
    section = re.search(r"^SPECIALNETS \d+ ;(.*?)^END SPECIALNETS", def_text, re.M | re.S)
    if not section:
        raise ValueError(f"Missing SPECIALNETS in {pnr_dir}/antifuse_digital_top.def")
    rails = {}
    for rail in ("VDD", "VSS"):
        m = re.search(rf"- {rail} \( PIN {rail} \) ((?:\( \* \w+ \) )+)\+ USE", section[1])
        if not m:
            raise ValueError(f"Missing wildcard binding for {rail} in {pnr_dir}")
        for pin in re.findall(r"\( \* (\w+) \)", m[1]):
            rails[pin] = rail
    if rails != {"VDD": "VDD", "VNW": "VDD", "VSS": "VSS", "VPW": "VSS"}:
        raise ValueError(f"Unexpected DEF rail bindings in {pnr_dir}: {rails}")

    # Load stdcell CDL pin orders
    lib_text = STDCELL_CDL.read_text()
    header = lib_text[: lib_text.index(".SUBCKT")].rstrip()
    cells = {
        m[1]: m[0]
        for m in re.finditer(r"^\.SUBCKT (\S+) [^\n]+\n[\s\S]*?^\.ENDS\b[^\n]*", lib_text, re.M)
    }

    # Parse module ports (expand vector ports LSB..MSB to match demo_top convention)
    port_order: list[str] = []
    for m in re.finditer(r"^\s*(?:input|output|inout)\s+(?:\[(\d+):(\d+)\]\s+)?(\w+)\s*;", v_text, re.M):
        hi, lo, name = m.groups()
        if hi is None:
            port_order.append(name)
        else:
            for bit in range(int(lo), int(hi) + 1):
                port_order.append(f"{name}[{bit}]")
    pins = [*port_order, "VDD", "VSS"]

    # Parse every standard-cell instance
    inst_re = re.compile(
        r"^\s*(gf180mcu_fd_sc_mcu7t5v0__\w+)\s+(\\[^\s]+|\w+)\s*\(([\s\S]*?)\)\s*;",
        re.M,
    )
    used_masters = set()
    body_lines = []
    for idx, m in enumerate(inst_re.finditer(v_text)):
        master, inst_name, conn_blob = m.groups()
        used_masters.add(master)
        order = cells[master].splitlines()[0].split()[2:]
        signals = {}
        for pm in re.finditer(r"\.(\w+)\s*\(\s*([^)]*?)\s*\)", conn_blob):
            pin_name, net_raw = pm.group(1), pm.group(2).strip()
            if net_raw:
                signals[pin_name] = _clean_ident(net_raw)
        clean_inst = _clean_ident(inst_name)
        conns = [rails.get(p) or signals.get(p) or f"nc_{idx}_{p}" for p in order]
        body_lines.append(" ".join([f"X{clean_inst}", *conns, master]))

    lines = [header]
    lines.extend(cells[name] for name in sorted(used_masters))
    lines.append(" ".join([".SUBCKT", "antifuse_digital_top", *pins]))
    lines.extend(body_lines)
    lines.append(".ENDS antifuse_digital_top")
    return lines, pins


def translate_analog_spice_to_cdl(text: str) -> str:
    """Translate repository analog SPICE subcircuits (array / demo_legs) to native CDL."""
    out = []
    for line in text.splitlines():
        fields = line.split()
        if not fields:
            out.append(line)
            continue
        if fields[0].startswith("X") and " ppolyf_u" in line:
            size = {
                key: float(val.rstrip("u"))
                for key, val in (f.split("=") for f in fields if f.startswith(("r_width=", "r_length=")))
            }
            ohms = RES_SHEET_OHM_PER_SQUARE * size["r_length"] / size["r_width"]
            area = size["r_length"] * size["r_width"]
            edge = 2.0 * (size["r_length"] + size["r_width"])
            body = (
                " ".join(fields[1:])
                .replace("r_width=", "W=")
                .replace("r_length=", "L=")
                .replace(" m=1", f" R={ohms:g} A={area:g} P={edge:g}")
            )
            out.append("R" + fields[0][1:] + " " + body)
        elif fields[0].startswith("X") and len(fields) >= 6 and fields[5].startswith(("nfet_", "pfet_")):
            if fields[-1] != "m=1" or not fields[-2].startswith("nf="):
                raise ValueError(f"Unrecognized transistor multiplicity: {line}")
            out.append("M" + fields[0][1:] + " " + " ".join(fields[1:-2]))
        elif fields[0].startswith("XC") and len(fields) >= 4 and fields[3].startswith("cap_"):
            out.append("C" + fields[0][1:] + " " + " ".join(fields[1:]).replace("c_width=", "w=").replace("c_length=", "l="))
        else:
            out.append(line)
    return "\n".join(out)


def build_variant_cdl(variant: str, array_ref_text: str, pad_meta: dict) -> str:
    """Emit the complete chip-level native CDL for ``variant`` (56 pads + digital + legs + array)."""
    if variant == "array_32x32":
        pnr_dir = ROOT / "rtl/pnr"
        array_subckt = "array_32x32"
        n_rows, n_cols = 32, 32
    elif variant == "region_i":
        pnr_dir = ROOT / "rtl/pnr"
        array_subckt = "array_region_i_addressed"
        n_rows, n_cols = 32, 11
    elif variant == "demo_top":
        pnr_dir = ROOT / "rtl/pnr/n3"
        array_subckt = "array_3x3"
        n_rows, n_cols = 3, 3
    else:
        raise ValueError(f"Unknown variant: {variant}")

    top_name = f"{cfg.TOP_PREFIX}_{variant}"
    lines, dig_pins = digital_cdl_subckt(pnr_dir)

    # Analog blocks (demo_legs + selected array)
    lines.append("")
    lines.append("* --- Program/read legs (layout/demo_legs) ---")
    lines.append(translate_analog_spice_to_cdl(LEGS_SPICE.read_text().strip()))
    lines.append("")
    lines.append(f"* --- Selected array macro ({array_subckt}) ---")
    lines.append(translate_analog_spice_to_cdl(array_ref_text.strip()))

    # Full transistor-level foundry IO pad subcircuits (native GF180D CDL subset)
    lines.append("")
    lines.append("* --- Foundry IO pad cells (native GF180D CDL subset, zero blackboxing) ---")
    lines.append(IO_CDL.read_text().strip())

    # Top-level external pins: VDD, VSS, plus every non-power pad signal (48 signals + VDD + VSS = 50 unique nets)
    # Note: VSS_ANALOG shares the common GF180 p-substrate with VSS (OI-6), so in native
    # physical extraction VSS_ANALOG and VSS merge onto the substrate ground node VSS.
    top_pins = ["VDD", "VSS"] + [
        p.signal for p in cfg.PADS if p.domain != "power" and p.signal != "VSS_ANALOG"
    ]
    lines.append("")
    lines.append(f".SUBCKT {top_name} {' '.join(top_pins)}")

    # Map pad signal -> internal core net
    in_pad_core = {
        "CLK": "dig_clk",
        "RST_N": "dig_rst_n",
        "SCLK": "dig_sclk",
        "CS_N": "dig_cs_n",
        "MOSI": "dig_mosi",
    }
    analog_pad_net = {
        "VPP": "VPP",
        "VCLAMP": "VCLAMP",
        "IREF": "IREF",
        "VSS_ANALOG": "VSS",
        "VDDL": "VDDL",
        "LEG_VDD": "LEG_VDD",
        "VDDH_I": "VDDH_I",
        "VDDH_II": "VDDH_II",
        "VDDH_III": "VDDH_III",
        "BLG_I_MON": "BLG_I_MON",
        "BLG_II": "BLG_II",
        "PLG_II": "PLG_II",
        "BLG_III": "BLG_III",
        "PLG_III": "PLG_III",
        "PLG_I": "PLG_I",
    }

    # Instantiate all 56 IO pads matching our physical connections in routing.py
    for p in cfg.PADS:
        cell = p.standalone_cell
        iname = f"X_{p.inst_name}"
        if p.standalone_type == "dvdd":
            lines.append(f"{iname} VDD VSS VSS {cell}")
        elif p.standalone_type == "dvss":
            lines.append(f"{iname} VDD VSS VDD {cell}")
        elif p.standalone_type == "asig_5p0":
            net = analog_pad_net.get(p.signal, p.signal)
            lines.append(f"{iname} {net} VDD VSS VDD VSS {cell}")
        elif p.standalone_type in ("in_s", "in_c"):
            y_net = in_pad_core.get(p.signal, f"nc_{p.slot_id}_y")
            # DVDD DVSS PAD PD PU VDD VSS Y
            lines.append(f"{iname} VDD VSS {p.signal} VSS VSS VDD VSS {y_net} {cell}")
        elif p.standalone_type == "bi_24t":
            # A CS DVDD DVSS IE OE PAD PD PU SL VDD VSS Y
            if p.signal == "MISO":
                lines.append(f"{iname} dig_miso VSS VDD VSS VSS dig_miso_oe MISO VSS VSS VSS VDD VSS nc_{p.slot_id}_y {cell}")
            elif p.signal == "BUSY":
                lines.append(f"{iname} dig_busy VSS VDD VSS VSS VDD BUSY VSS VSS VSS VDD VSS nc_{p.slot_id}_y {cell}")
            else:
                lines.append(f"{iname} VSS VSS VDD VSS VSS VSS {p.signal} VSS VSS VSS VDD VSS nc_{p.slot_id}_y {cell}")

    # Instantiate frame corners and fillers (exact counts from librelane-padring)
    for cell in ("gf180mcu_fd_io__cor", "gf180mcu_fd_io__fill1", "gf180mcu_fd_io__fill5",
                 "gf180mcu_fd_io__fill10", "gf180mcu_fd_io__fillnc"):
        count = pad_meta["frame_instance_counts"].get(cell, 0)
        for idx in range(count):
            lines.append(f"X_{cell.split('__')[1]}_{idx} VDD VSS VDD VSS {cell}")

    # Digital macro call (bind pins in exact order of dig_pins)
    dig_map = {
        "clk": "dig_clk",
        "rst_n": "dig_rst_n",
        "sclk": "dig_sclk",
        "cs_n": "dig_cs_n",
        "mosi": "dig_mosi",
        "miso": "dig_miso",
        "miso_oe": "dig_miso_oe",
        "busy": "dig_busy",
        "prog_en": "dig_prog_en",
        "read_en": "dig_read_en",
        "sense_in": "dig_sense_in",
        "VDD": "VDD",
        "VSS": "VSS",
    }
    for i in range(n_rows):
        dig_map[f"row_onehot[{i}]"] = f"RSEL_{i}"
    for i in range(n_cols):
        dig_map[f"col_onehot[{i}]"] = f"CSEL_{i}"
    dig_actuals = [dig_map.get(pin, f"nc_dig_{_clean_ident(pin)}") for pin in dig_pins]
    lines.append(" ".join(["XDIGITAL", *dig_actuals, "antifuse_digital_top"]))

    # Program/read legs call: PROG_EN READ_EN VDD VSS BLG_I VPP VCLAMP IREF RDATA
    lines.append("XLEGS dig_prog_en dig_read_en LEG_VDD VSS BLG_I_MON VPP VCLAMP IREF dig_sense_in demo_legs")

    # Array macro call
    if variant == "array_32x32":
        arr_nets = (
            [f"RSEL_{i}" for i in range(32)]
            + [f"CSEL_{i}" for i in range(32)]
            + ["BLG_I_MON", "PLG_I", "BLG_II", "PLG_II", "BLG_III", "PLG_III",
               "VDDH_I", "VDDH_II", "VDDH_III", "VDDL", "VSS"]
        )
    elif variant == "region_i":
        arr_nets = (
            [f"RSEL_{i}" for i in range(32)]
            + [f"CSEL_{i}" for i in range(11)]
            + ["BLG_I_MON", "PLG_I", "VDDH_I", "VDDL", "VSS"]
        )
    else:
        arr_nets = (
            [f"RSEL_{i}" for i in range(3)]
            + [f"CSEL_{i}" for i in range(3)]
            + ["BLG_I_MON", "PLG_I", "VDDH_I", "VDDL", "VSS"]
        )
    lines.append(" ".join(["XARRAY", *arr_nets, array_subckt]))
    lines.append(f".ENDS {top_name}")
    return "\n".join(lines) + "\n"


def count_measurement_cells(array_ref_text: str) -> Counter:
    """Count exact instantiated measurement cells inside an array SPICE reference."""
    cell_names = {row[0] for row in cfg.MEASUREMENT_CELLS}
    counts: Counter = Counter()
    in_region = False
    for line in array_ref_text.splitlines():
        words = line.split()
        if not words:
            continue
        if words[0].lower() == ".subckt" and words[1].startswith("array_region_"):
            in_region = True
            continue
        if words[0].lower() == ".ends":
            in_region = False
            continue
        if in_region and words[0].startswith("X") and words[-1] in cell_names:
            counts[words[-1]] += 1
    return counts


def build_sizing_record(variant_refs: dict[str, str], variant_bboxes: dict[str, dict]) -> dict:
    """Build the per-variant measurement-cell sizing record (never averaged across splits)."""
    per_variant_counts = {v: count_measurement_cells(variant_refs[v]) for v in cfg.VARIANTS}

    cells_table = []
    for subckt, cand, region, acc, cap in cfg.MEASUREMENT_CELLS:
        geom = cfg.cell_geometry(subckt)
        counts = {v: int(per_variant_counts[v].get(subckt, 0)) for v in cfg.VARIANTS}
        cells_table.append({
            "cell": subckt,
            "candidate": cand,
            "region": region,
            "access_sizing": acc,
            "capacitor_geometry": cap,
            **geom,
            "counts_by_variant": counts,
        })

    variant_summaries = {}
    for v in cfg.VARIANTS:
        c = per_variant_counts[v]
        by_region = {
            reg: sum(c.get(sub, 0) for sub, _ca, r, _a, _g in cfg.MEASUREMENT_CELLS if r == reg)
            for reg in ("I", "II", "III")
        }
        variant_summaries[v] = {
            "total_cells": sum(c.values()),
            "distinct_measurement_cells_populated": sum(1 for val in c.values() if val > 0),
            "cells_by_region": by_region,
            "digital_n": 3 if v == "demo_top" else 32,
            "blocks_bbox_um": variant_bboxes[v],
        }

    return {
        "schema": "run3-standalone-sizing-record/1",
        "slot": cfg.SLOT_NAME,
        "die_area_um": list(cfg.DIE_AREA_UM),
        "core_area_um": list(cfg.CORE_AREA_UM),
        "geometry_basis": (
            "Capacitor W/L from ratified spec/capacitor-geometry-decision.md; "
            "access L/W from drawn XM1 literals in layout/cell_*/lvs_reference.spice. "
            "Counts are parsed directly from each variant's array reference netlist; "
            "nothing is averaged across splits."
        ),
        "variants": variant_summaries,
        "measurement_cells": cells_table,
    }
