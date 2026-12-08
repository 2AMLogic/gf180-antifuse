"""Deterministic LEF, Verilog blackbox, Liberty stub, and CDL emitters for ``antifuse_macro``."""
from __future__ import annotations

from pathlib import Path
import sys

import macro_config as mcfg

STANDALONE_DIR = mcfg.LAYOUT_DIR / "run3_standalone"
if str(STANDALONE_DIR) not in sys.path:
    sys.path.insert(0, str(STANDALONE_DIR))
import reference_cdl as refcdl  # noqa: E402


def _r(v: float) -> float:
    return round(round(float(v) / 0.005) * 0.005, 3)


def subtract_boxes_to_rects(
    outer: tuple[float, float, float, float],
    cutouts: list[tuple[float, float, float, float]],
) -> list[tuple[float, float, float, float]]:
    """Partition ``outer - union(cutouts)`` into minimal non-overlapping axis-aligned rectangles."""
    ox0, oy0, ox1, oy1 = (_r(v) for v in outer)
    clipped: list[tuple[float, float, float, float]] = []
    for cx0, cy0, cx1, cy1 in cutouts:
        x0, y0 = max(ox0, _r(min(cx0, cx1))), max(oy0, _r(min(cy0, cy1)))
        x1, y1 = min(ox1, _r(max(cx0, cx1))), min(oy1, _r(max(cy0, cy1)))
        if x0 < x1 and y0 < y1:
            clipped.append((x0, y0, x1, y1))

    xs = sorted({ox0, ox1, *(b[0] for b in clipped), *(b[2] for b in clipped)})
    ys = sorted({oy0, oy1, *(b[1] for b in clipped), *(b[3] for b in clipped)})

    # Build horizontal runs per y-slice, then merge identical vertical neighbours.
    active_by_col: dict[tuple[float, float], tuple[float, float]] = {}
    finished: list[tuple[float, float, float, float]] = []

    for yi in range(len(ys) - 1):
        y0, y1 = ys[yi], ys[yi + 1]
        ym = (y0 + y1) / 2.0
        row_runs: list[tuple[float, float]] = []
        run_start: float | None = None
        for xi in range(len(xs) - 1):
            x0, x1 = xs[xi], xs[xi + 1]
            xm = (x0 + x1) / 2.0
            inside_cut = any(cx0 < xm < cx1 and cy0 < ym < cy1 for cx0, cy0, cx1, cy1 in clipped)
            if not inside_cut:
                if run_start is None:
                    run_start = x0
            else:
                if run_start is not None:
                    row_runs.append((run_start, x0))
                    run_start = None
        if run_start is not None:
            row_runs.append((run_start, xs[-1]))

        next_active: dict[tuple[float, float], tuple[float, float]] = {}
        row_set = set(row_runs)
        for xspan, (ay0, ay1) in active_by_col.items():
            if xspan in row_set and abs(ay1 - y0) < 1e-9:
                next_active[xspan] = (ay0, y1)
            else:
                finished.append((xspan[0], ay0, xspan[1], ay1))
        for xspan in row_runs:
            if xspan not in next_active:
                next_active[xspan] = (y0, y1)
        active_by_col = next_active

    for xspan, (ay0, ay1) in active_by_col.items():
        finished.append((xspan[0], ay0, xspan[1], ay1))

    return sorted(finished, key=lambda r: (r[1], r[0], r[3], r[2]))


def compute_lef_obs_rects() -> dict[str, list[tuple[float, float, float, float]]]:
    """Compute exact LEF ``OBS`` rectangles on ``Metal1``..``Metal5``."""
    full = mcfg.MACRO_BBOX_UM
    clr = 0.600  # Wide-metal M4.2b / MT.2b spacing margin around boundary pin rectangles
    m4_cuts: list[tuple[float, float, float, float]] = [mcfg.SE_PDN_M4_WINDOW_UM]
    m5_cuts: list[tuple[float, float, float, float]] = [mcfg.WEST_PDN_M5_WINDOW_UM]

    for pin in mcfg.BOUNDARY_PINS:
        for layer_name, (x0, y0, x1, y1) in pin.all_ports:
            if layer_name == "Metal4":
                if abs(y0 - 0.0) < 1e-9:  # South perimeter pin
                    m4_cuts.append((x0 - clr, 0.0, x1 + clr, y1))
                elif abs(y1 - mcfg.MACRO_HEIGHT_UM) < 1e-9:  # North perimeter pin
                    m4_cuts.append((x0 - clr, y0, x1 + clr, mcfg.MACRO_HEIGHT_UM))
                else:  # West PDN Metal4 bar
                    m4_cuts.append((max(0.0, x0 - clr), y0 - clr, x1 + clr, y1 + clr))
            elif layer_name == "Metal5":
                m5_cuts.append((x0, y0 - clr, mcfg.MACRO_WIDTH_UM, y1 + clr))

    return {
        "Metal1": [full],
        "Metal2": [full],
        "Metal3": [full],
        "Metal4": subtract_boxes_to_rects(full, m4_cuts),
        "Metal5": subtract_boxes_to_rects(full, m5_cuts),
    }


def render_lef(variant: str) -> str:
    """Render ``antifuse_macro.lef`` (identical outline, pin locations, and OBS across variants)."""
    obs_by_layer = compute_lef_obs_rects()
    lines = [
        "VERSION 5.7 ;",
        "  NOWIREEXTENSIONATPIN ON ;",
        '  DIVIDERCHAR "/" ;',
        '  BUSBITCHARS "[]" ;',
        f"MACRO {mcfg.MACRO_NAME}",
        "  CLASS BLOCK ;",
        f"  FOREIGN {mcfg.MACRO_NAME} 0.000 0.000 ;",
        "  ORIGIN 0.000 0.000 ;",
        f"  SIZE {mcfg.MACRO_WIDTH_UM:.3f} BY {mcfg.MACRO_HEIGHT_UM:.3f} ;",
        "  SYMMETRY X Y ;",
    ]
    for pin in mcfg.BOUNDARY_PINS:
        gate_area, diff_area = mcfg.pin_antenna_areas(pin.name, variant)
        lines.append(f"  PIN {pin.name}")
        lines.append(f"    DIRECTION {pin.lef_dir} ;")
        lines.append(f"    USE {pin.lef_use} ;")
        if gate_area > 0.0 or pin.lef_dir == "INPUT":
            lines.append(f"    ANTENNAGATEAREA {gate_area:.6f} ;")
        if diff_area > 0.0:
            lines.append(f"    ANTENNADIFFAREA {diff_area:.6f} ;")
        for layer_name, (x0, y0, x1, y1) in pin.all_ports:
            lines.append("    PORT")
            lines.append(f"      LAYER {layer_name} ;")
            lines.append(f"        RECT {x0:.3f} {y0:.3f} {x1:.3f} {y1:.3f} ;")
            lines.append("    END")
        lines.append(f"  END {pin.name}")

    lines.append("  OBS")
    for layer_name in ("Metal1", "Metal2", "Metal3", "Metal4", "Metal5"):
        lines.append(f"    LAYER {layer_name} ;")
        for x0, y0, x1, y1 in obs_by_layer[layer_name]:
            lines.append(f"      RECT {x0:.3f} {y0:.3f} {x1:.3f} {y1:.3f} ;")
    lines.append("  END")
    lines.append(f"END {mcfg.MACRO_NAME}")
    lines.append("END LIBRARY")
    return "\n".join(lines) + "\n"


def render_verilog() -> str:
    """Render ``antifuse_macro.v`` blackbox stub with ``USE_POWER_PINS`` guard."""
    pwr_pins = [p for p in mcfg.BOUNDARY_PINS if p.lef_use in ("POWER", "GROUND")]
    sig_pins = [p for p in mcfg.BOUNDARY_PINS if p.lef_use == "SIGNAL"]

    lines = [
        "// SPDX-License-Identifier: Apache-2.0",
        "// Pad-free antifuse core macro blackbox for LibreLane / OpenROAD integration.",
        "`default_nettype none",
        "",
        "(* blackbox *)",
        f"module {mcfg.MACRO_NAME} (",
        "`ifdef USE_POWER_PINS",
    ]
    for p in pwr_pins:
        lines.append(f"    {p.verilog_dir:<6s} wire {p.name},")
    lines.append("`endif")
    for idx, p in enumerate(sig_pins):
        comma = "," if idx < len(sig_pins) - 1 else ""
        lines.append(f"    {p.verilog_dir:<6s} wire {p.name}{comma}")
    lines.extend([
        ");",
        "endmodule",
        "",
        "`default_nettype wire",
    ])
    return "\n".join(lines) + "\n"


def render_liberty() -> str:
    """Render ``antifuse_macro.lib`` blackbox Liberty model matching ``gf180mcu_fd_sc_mcu7t5v0`` units."""
    area = round(mcfg.MACRO_WIDTH_UM * mcfg.MACRO_HEIGHT_UM, 3)
    lines = [
        f"library ({mcfg.MACRO_NAME}) {{",
        "  delay_model : table_lookup ;",
        "  time_unit : 1ns ;",
        "  voltage_unit : 1V ;",
        "  current_unit : 1mA ;",
        "  capacitive_load_unit (1, pf) ;",
        "  pulling_resistance_unit : 1ohm ;",
        "  leakage_power_unit : 1uW ;",
        "  input_threshold_pct_fall : 50.0 ;",
        "  input_threshold_pct_rise : 50.0 ;",
        "  output_threshold_pct_fall : 50.0 ;",
        "  output_threshold_pct_rise : 50.0 ;",
        "  slew_lower_threshold_pct_fall : 30.0 ;",
        "  slew_lower_threshold_pct_rise : 30.0 ;",
        "  slew_upper_threshold_pct_fall : 70.0 ;",
        "  slew_upper_threshold_pct_rise : 70.0 ;",
        "  nom_process : 1.0 ;",
        "  nom_temperature : 25.0 ;",
        "  nom_voltage : 5.0 ;",
        "  voltage_map (VDD, 5.0) ;",
        "  voltage_map (VSS, 0.0) ;",
        "",
        f"  cell ({mcfg.MACRO_NAME}) {{",
        f"    area : {area:.3f} ;",
        "    dont_touch : true ;",
        "    dont_use : true ;",
        "    pg_pin (VDD) {",
        "      pg_type : primary_power ;",
        '      voltage_name : "VDD" ;',
        "    }",
        "    pg_pin (VSS) {",
        "      pg_type : primary_ground ;",
        '      voltage_name : "VSS" ;',
        "    }",
    ]
    lib_dir = {"INPUT": "input", "OUTPUT": "output", "INOUT": "inout"}
    for pin in mcfg.BOUNDARY_PINS:
        if pin.lef_use in ("POWER", "GROUND"):
            continue
        lines.append(f"    pin ({pin.name}) {{")
        lines.append(f"      direction : {lib_dir[pin.lef_dir]} ;")
        if pin.lef_dir in ("INPUT", "INOUT"):
            lines.append("      capacitance : 0.020 ;")
        lines.append("    }")
    lines.append("  }")
    lines.append("}")
    return "\n".join(lines) + "\n"


def default_legs_1k_spice() -> str:
    """Return the shuttle ``poly_res=1k`` ``demo_legs`` SPICE reference (``7.5 kohm`` ``RB``)."""
    txt = refcdl.LEGS_SPICE.read_text().strip()
    replaced = txt.replace(
        "XRB BL RB_TOP VSS ppolyf_u_2k_6p0 r_width=2u r_length=7.5u m=1",
        "XRB BL RB_TOP VSS ppolyf_u_1k_6p0 r_width=2u r_length=15u m=1",
    )
    if "ppolyf_u_1k_6p0 r_width=2u r_length=15u" not in replaced:
        raise ValueError("Expected XRB ppolyf_u_2k_6p0 card in layout/demo_legs/reference.spice")
    return replaced + "\n"


def default_array_32x32_spice() -> str:
    """Return the shuttle 0-DRC ``array_32x32`` SPICE reference matching ``array_32x32_macro.py``."""
    txt = (mcfg.ROOT / "layout/array_32x32/reference.spice").read_text().strip()
    return (
        txt.replace(
            "pfet_10v0_asym L=0.6u W=8u nf=2 m=1",
            "pfet_06v0 L=0.6u W=5u nf=1 m=1",
        )
        + "\n"
    )


def _inline_region_iii_bitcells(spice_text: str) -> str:
    """Inline ``cell_candidate3*`` one level into ``array_region_iii`` to match column-shared Nwell."""
    subckts: dict[str, tuple[list[str], list[str]]] = {}
    kept_lines: list[str] = []
    lines = spice_text.splitlines()
    i = 0
    while i < len(lines):
        words = lines[i].split()
        if len(words) >= 3 and words[0].lower() == ".subckt" and words[1].startswith("cell_candidate3"):
            cname = words[1]
            cports = words[2:]
            cbody: list[str] = []
            i += 1
            while i < len(lines) and lines[i].split()[:1] != [".ends"]:
                if lines[i].strip() and not lines[i].lstrip().startswith("*"):
                    cbody.append(lines[i].strip())
                i += 1
            subckts[cname] = (cports, cbody)
            i += 1
            continue
        kept_lines.append(lines[i])
        i += 1

    if not subckts:
        return spice_text

    expanded: list[str] = []
    in_r3 = False
    for line in kept_lines:
        words = line.split()
        if len(words) >= 2 and words[0].lower() == ".subckt" and words[1] == "array_region_iii":
            in_r3 = True
            expanded.append(line)
            continue
        if in_r3 and words[:1] == [".ends"]:
            in_r3 = False
            expanded.append(line)
            continue
        if in_r3 and words and words[0].startswith("X") and words[-1] in subckts:
            inst_tag = words[0][1:]
            actuals = words[1:-1]
            cports, cbody = subckts[words[-1]]
            net_map = dict(zip(cports, actuals, strict=True))
            net_map["CN"] = f"cn_{inst_tag}"
            for card in cbody:
                ctoks = card.split()
                if ctoks[0].startswith("XM"):
                    expanded.append(
                        " ".join(
                            [
                                f"XM_{inst_tag}",
                                *(net_map.get(t, t) for t in ctoks[1:5]),
                                *ctoks[5:],
                            ]
                        )
                    )
                elif ctoks[0].startswith("XC"):
                    expanded.append(
                        " ".join(
                            [
                                f"XC1_{inst_tag}",
                                *(net_map.get(t, t) for t in ctoks[1:3]),
                                *ctoks[3:],
                            ]
                        )
                    )
                else:
                    raise ValueError(f"Unexpected card in {words[-1]}: {card}")
            continue
        expanded.append(line)
    return "\n".join(expanded)


def _translate_spice_to_cdl_shuttle(text: str) -> str:
    """Translate analog SPICE subcircuits to native GF180D CDL (supporting ``poly_res=1k`` and ``2k``)."""
    out: list[str] = []
    for line in text.splitlines():
        fields = line.split()
        if not fields:
            out.append(line)
            continue
        if fields[0].startswith("X") and " ppolyf_u_" in line:
            name = fields[0][1:]
            body = " ".join(fields[1:])
            size = {
                k: float(v.rstrip("u"))
                for k, v in (f.split("=") for f in fields if f.startswith(("r_width=", "r_length=")))
            }
            sheet = 1000.0 if " ppolyf_u_1k" in line else 2000.0
            ohms = sheet * size["r_length"] / size["r_width"]
            area = size["r_length"] * size["r_width"]
            edge = 2.0 * (size["r_length"] + size["r_width"])
            body = (
                body.replace("r_width=", "W=")
                .replace("r_length=", "L=")
                .replace(" m=1", f" R={ohms:g} A={area:g} P={edge:g}")
            )
            out.append("R" + name + " " + body)
        elif fields[0].startswith("X") and len(fields) >= 6 and fields[5].startswith(("nfet_", "pfet_")):
            out.append(refcdl.cdl_line(line))
        elif fields[0].startswith("XC") and len(fields) >= 4 and fields[3].startswith("cap_"):
            out.append(
                "C"
                + fields[0][1:]
                + " "
                + " ".join(fields[1:]).replace("c_width=", "w=").replace("c_length=", "l=")
            )
        else:
            out.append(line)
    return "\n".join(out)


def render_cdl(
    variant: str,
    array_ref_text: str,
    *,
    legs_ref_text: str | None = None,
    separate_analog_vss: bool = False,
) -> str:
    """Render ``antifuse_macro.cdl`` matching ``antifuse_macro.gds`` port-for-port.

    In stock GF180D native LVS (``gf180mcu.lvs``, ``poly_res=1k``, ``lvs_sub=VSS``),
    ``connect_global(ptap_regular, 'SUB')`` merges ``VSS`` and ``VSS_ANALOG``
    through the common p-substrate onto ``VSS``, so the committed signoff CDL
    binds ``XLEGS`` and ``XARRAY`` ground to ``VSS`` while keeping all 25
    ports in ``.SUBCKT antifuse_macro``. Setting ``separate_analog_vss=True``
    emits the isolated-well variant used by ``klt lvs`` (which does not
    short non-overlapping p-tap islands through a global substrate node).
    """
    if variant == "array_32x32":
        pnr_dir = mcfg.ROOT / "rtl/pnr"
        array_subckt = "array_32x32"
        n_rows, n_cols = 32, 32
    elif variant == "region_i":
        pnr_dir = mcfg.ROOT / "rtl/pnr"
        array_subckt = "array_region_i_addressed"
        n_rows, n_cols = 32, 11
    elif variant == "demo_top":
        pnr_dir = mcfg.ROOT / "rtl/pnr/n3"
        array_subckt = "array_3x3"
        n_rows, n_cols = 3, 3
    else:
        raise ValueError(f"Unknown variant: {variant}")

    legs_spice = (legs_ref_text if legs_ref_text is not None else default_legs_1k_spice()).strip()
    arr_spice = array_ref_text.strip()
    if variant == "array_32x32":
        arr_spice = _inline_region_iii_bitcells(arr_spice)

    lines, dig_pins = refcdl.digital_cdl_subckt(pnr_dir)
    lines.append("")
    lines.append("* --- Program/read legs (shuttle poly_res=1k, 7.5 kohm ballast) ---")
    lines.append(_translate_spice_to_cdl_shuttle(legs_spice))
    lines.append("")
    lines.append(f"* --- Selected array macro ({array_subckt}) ---")
    lines.append(_translate_spice_to_cdl_shuttle(arr_spice))

    port_order = [p.name for p in mcfg.BOUNDARY_PINS]
    lines.append("")
    lines.append(f".SUBCKT {mcfg.MACRO_NAME} {' '.join(port_order)}")

    dig_map = {
        "clk": "clk",
        "rst_n": "rst_n",
        "sclk": "sclk",
        "cs_n": "cs_n",
        "mosi": "mosi",
        "miso": "miso",
        "miso_oe": "miso_oe",
        "busy": "busy",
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
    dig_actuals = [dig_map.get(pin, f"nc_dig_{refcdl._clean_ident(pin)}") for pin in dig_pins]
    lines.append(" ".join(["XDIGITAL", *dig_actuals, "antifuse_digital_top"]))

    analog_gnd = "VSS_ANALOG" if separate_analog_vss else "VSS"
    lines.append(
        f"XLEGS dig_prog_en dig_read_en LEG_VDD {analog_gnd} BLG_I_MON VPP VCLAMP IREF dig_sense_in demo_legs"
    )

    if variant == "array_32x32":
        arr_bus_pins = [
            "BLG_I_MON", "PLG_I", "BLG_II", "PLG_II", "BLG_III", "PLG_III",
            "VDDH_I", "VDDH_II", "VDDH_III", "VDDL", analog_gnd,
        ]
    else:
        arr_bus_pins = ["BLG_I_MON", "PLG_I", "VDDH_I", "VDDL", analog_gnd]
    arr_nets = (
        [f"RSEL_{i}" for i in range(n_rows)]
        + [f"CSEL_{i}" for i in range(n_cols)]
        + arr_bus_pins
    )
    lines.append(" ".join(["XARRAY", *arr_nets, array_subckt]))
    lines.append(f".ENDS {mcfg.MACRO_NAME}")
    return "\n".join(lines) + "\n"
