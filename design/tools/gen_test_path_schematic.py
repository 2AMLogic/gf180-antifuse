#!/usr/bin/env python3
"""Generate the bit-line test-path xschem sources in design/cells/.

    python3 design/tools/gen_test_path_schematic.py            write the sources
    python3 design/tools/gen_test_path_schematic.py --check    fail if the committed
                                                                 sources differ from a
                                                                 fresh generation

stdlib only. Writes, into design/cells/:

    test_path.sch / .sym   the direct-resistance-measurement path of the Run 3
                           demo (issue #781): a switch from the Region I bit
                           line BLG_I to a test pad, a sense-pad switch on the
                           same line, a selectable protected-pad switch behind
                           the force pad, and four calibration rungs (a short
                           and three ppolyf resistors) selectable onto the same
                           line like a cell.

WHY A GENERATOR. Same reason as design/tools/gen_leg_schematics.py: xschem
connects a pin to a net by coincident coordinates, so this script holds the
net list once and the shared emitter (xschem_emit.py) computes each pin's
coordinate from the PDK symbols. Pins connect by label. The OUTPUT is an
ordinary xschem schematic; design/regen-netlists.sh derives the SPICE netlist.

The circuit content below is the design. Rationale lives in
spec/run3-test-path-decision.md and the on-canvas notes.

Every control gate is an inverter on its bench enable followed by a 2-input
NOR with PROG_EN, so G = ~(~EN | PROG_EN) = EN & ~PROG_EN: a program pulse
(PROG_EN high) forces every test-path switch OFF on-die whatever the bench
holds on the control pads. The switches sit on the bit line with the same
off-state gate drive (0 V) as the read leg's isolation switch and the column
pass gates, so they see the same pulse and carry the same 6 V tier
(nfet_06v0): spec/run3-test-path-decision.md states that rating assumption and
what #775 leaves open.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

# Shared emitter. regen-netlists.sh runs this under `python3 -I`, which leaves
# the script directory off sys.path, so it is added explicitly.
sys.path.insert(0, str(Path(__file__).resolve().parent))
from xschem_emit import Sch, sym_pin_offsets, sym_text, write_or_check  # noqa: E402

REPO = Path(__file__).resolve().parent.parent.parent
CELLS = REPO / "design" / "cells"

TP_PINS_L = [("PROG_EN", "in"), ("TS_EN", "in"), ("SN_EN", "in"), ("PT_EN", "in"),
             ("CS_EN", "in"), ("C1_EN", "in"), ("C2_EN", "in"), ("C3_EN", "in"),
             ("VDD", "inout"), ("VSS", "inout")]
TP_PINS_R = [("BLG_I", "inout"), ("BTF", "inout"), ("BTP", "inout"), ("BTS", "inout")]

#: (tag, enable port, switch size parameter, far-side net, resistor or None).
#: The switch drain is BLG_I on every row but PT: the terminal that sits at
#: the higher potential during a program pulse (design/README.md convention).
CONTROLS = (
    ("T", "TS_EN", "wts", "BTF", None),     # force pad: BLG_I -> BTF
    ("N", "SN_EN", "wsn", "BTS", None),     # sense pad: BLG_I -> BTS
    ("P", "PT_EN", "wts", "BTP", None),     # protected pad behind the force node: BTF -> BTP
    ("S", "CS_EN", "wcal", "VSS", None),    # calibration short: BLG_I -> VSS, no resistor
    ("A", "C1_EN", "wcal", "CAL1", ("rc1_w", "rc1_l")),
    ("B", "C2_EN", "wcal", "CAL2", ("rc2_w", "rc2_l")),
    ("C", "C3_EN", "wcal", "CAL3", ("rc3_w", "rc3_l")),
)

#: Control slices per row of the gate array in the schematic, and the row pitch.
GATE_ROWS = (4, 3)
GATE_SLICE_PITCH, GATE_ROW_PITCH = 560, 700


def comment_lines(hdr: str) -> list[str]:
    """The "* "-prefixed header blocks below, as the bare lines Sch() expects."""
    return [ln[2:] if ln.startswith("* ") else "" for ln in hdr.strip().splitlines()]


def inv(s: Sch, tag: str, x: float, y: float, a: str, z: str):
    s.mos("nfet_03v3", f"MN{tag}I", x, y + 70, "wn", "lg", z, a, "VSS", "VSS")
    s.mos("pfet_03v3", f"MP{tag}I", x, y - 70, "wp", "lg", z, a, "VDD", "VDD")


def control_gate(s: Sch, tag: str, x: float, y: float, enable: str):
    """G = EN & ~PROG_EN: an inverter on EN, then NOR(ENb, PROG_EN)."""
    inv(s, tag, x, y, enable, f"E{tag}B")
    out, mid = f"G_{tag}", f"P{tag}_MID"
    # series PMOS stack (PROG_EN upper, ENb lower), parallel NMOS pair
    s.mos("pfet_03v3", f"MP{tag}1", x + 120, y - 100, "wp", "lg", out, "PROG_EN", mid, "VDD")
    s.mos("pfet_03v3", f"MP{tag}2", x + 120, y, "wp", "lg", mid, f"E{tag}B", "VDD", "VDD")
    s.mos("nfet_03v3", f"MN{tag}1", x + 240, y + 70, "wn", "lg", out, "PROG_EN", "VSS", "VSS")
    s.mos("nfet_03v3", f"MN{tag}2", x + 360, y + 70, "wn", "lg", out, f"E{tag}B", "VSS", "VSS")


def switch_drain(tag: str) -> str:
    """The `PT` switch sits behind the force node (BTF -> BTP); every other switch drains BLG_I."""
    return "BTF" if tag == "P" else "BLG_I"


def gate_position(k: int) -> tuple[float, float]:
    """(x, y) of control slice k's inverter: slices fill GATE_ROWS row by row."""
    row, col = 0, k
    for row, count in enumerate(GATE_ROWS):
        if col < count:
            break
        col -= count
    return 200 + GATE_SLICE_PITCH * col, GATE_ROW_PITCH * row


def gen(out: dict[Path, str]):
    hdr = """
* gf180-antifuse: BIT-LINE TEST PATH for direct resistance measurement (issue #781).
*
*   BLG_I --MTSW--> BTF         force switch: BLG_I to the low-leakage test pad
*   BLG_I --MNSW--> BTS         sense switch: BLG_I to the node-voltage pad
*   BTF  --MPSW--> BTP          selectable normally-protected analog pad
*   BLG_I --MSSW--> VSS         calibration short (no resistor)
*   BLG_I --M?SW--> CALn --R?--> VSS   calibration resistors, like a cell
*
* Each switch gate is EN & ~PROG_EN (inverter + NOR), so a program pulse turns
* every test-path switch OFF on-die whatever the bench holds on the enables.
* READ_EN is NOT in the gate: the comparator read and the direct measurement
* are never taken together; that is a bench rule (spec/run3-test-path-decision.md).
* Switches: nfet_06v0, the read leg's isolation-switch family, 6 V tier.
"""
    s = Sch(comment_lines(hdr), flip_right_labels=True)
    for i, (pin, d) in enumerate(TP_PINS_L):
        s.port("ipin" if d == "in" else "iopin", pin, -100, -560 + 40 * i)
    for i, (pin, d) in enumerate(TP_PINS_R):
        s.port("iopin", pin, 2400, -560 + 40 * i)
    s.text("TEST PATH: every gate = EN & ~PROG_EN (inverter + NOR2); switches nfet_06v0 on the bit line", -100, -660)
    for k, (tag, enable, _w, _far, _res) in enumerate(CONTROLS):
        control_gate(s, tag, *gate_position(k), enable)
    s.text("control gates: G = ~(~EN | PROG_EN) = EN & ~PROG_EN", 180, -240, 0.25)
    y_switch = -1700
    for k, (tag, _enable, width, far, _res) in enumerate(CONTROLS):
        s.mos("nfet_06v0", f"M{tag}SW", 200 + 160 * k, y_switch, width, "lsw",
              switch_drain(tag), f"G_{tag}", far, "VSS")
    s.text("switches: drain on the bit line (force node for MPSW), source on the pad / calibration side", 180,
           y_switch + 180, 0.25)
    for k, (tag, _enable, _w, far, res) in enumerate(CONTROLS):
        if res:
            # the resistor symbol's first terminal is its upper pin (the ballast
            # in gen_leg_schematics.py netlists the same way): CALn, then VSS
            s.res("ppolyf_u_2k_6p0", f"R{tag}", 260 + 160 * k, y_switch - 500, res[0], res[1], "VSS", far, "VSS")
    s.text("calibration: ppolyf_u_2k_6p0 (the committed ballast body), each behind its own switch", 180, y_switch - 620, 0.25)
    out[CELLS / "test_path.sch"] = s.render()
    params = ("name=x1 wts=10u wsn=2u wcal=10u lsw=0.7u wn=1u wp=2u lg=0.28u "
              "rc1_w=2u rc1_l=4u rc2_w=2u rc2_l=10u rc3_w=2u rc3_l=100u m=1")
    fmt = ("@name @pinlist @symname wts=@wts wsn=@wsn wcal=@wcal lsw=@lsw wn=@wn wp=@wp lg=@lg "
           "rc1_w=@rc1_w rc1_l=@rc1_l rc2_w=@rc2_w rc2_l=@rc2_l rc3_w=@rc3_w rc3_l=@rc3_l m=@m")
    out[CELLS / "test_path.sym"] = sym_text(
        TP_PINS_L, TP_PINS_R, fmt=fmt, template=params,
        comment=["gf180-antifuse: symbol for the bit-line test path (direct resistance measurement)."],
        label="BLG_I test / sense / calibration switches", pitch=30)
    return sym_pin_offsets(TP_PINS_L, TP_PINS_R, pitch=30)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--check", action="store_true", help="diff against the committed sources; write nothing")
    args = ap.parse_args()
    out: dict[Path, str] = {}
    gen(out)
    return write_or_check(out, REPO, args.check, "design/tools/gen_test_path_schematic.py")


if __name__ == "__main__":
    raise SystemExit(main())
