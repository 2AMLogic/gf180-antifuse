#!/usr/bin/env python3
"""Generate the breakdown-detect front end (`bd_detect`) xschem sources in design/cells/.

    python3 design/tools/gen_bd_detect_schematic.py            write the sources
    python3 design/tools/gen_bd_detect_schematic.py --check    fail if the committed
                                                          sources differ from a
                                                          fresh generation

stdlib only. Writes, into design/cells/:

    bd_detect.sch / .sym    the front end of spec/breakdown-detect-decision.md section 5:
                            two switched resistor chains across the ballast, a static
                            comparator, the blank delay, the hold timer and the output gate

Same reason as a generator as design/tools/gen_leg_schematics.py (xschem connects a
pin to a net by coincident coordinates): the net list lives here once and the shared
emitter (xschem_emit.py) computes every pin coordinate from the PDK symbol geometry.

The circuit content below is the design, part 3 of 7 of #783 (issue #815), and the
sizes are the ones sim/breakdown-detect's `fe` decks record. The decision record fixes
the circuit and its targets; this file fixes the sizes:

* Chains: `ppolyf_u_2k_6p0` at the PDK symbol's 1 um width, the body the ballast uses.
  The tap capacitance of a poly body is its area (the PDK puts half of it on each
  end), so a chain's area, and with it the tap lag, falls with the square of the
  width. 2.25 Mohm nominal a chain meets the decision record's divider-current target
  (6.5 uA at the fast sheet and 125 C) where the 2 Mohm it hand-estimated does not.
* Comparator: an `nfet_10v0_asym` pair (the taps float to the pad voltage when the
  chains are open), a 6 V tail whose gate is PROG_EN, a 3.3 V mirror load, a
  common-source gain stage into a diode and an inverter. Self-biased: no bias port.
* Blank delay and hold timer: RC delays on VDD, reset by PROG_EN low. The delay nodes
  are read by inverter pairs, so each delay is `tau * ln(2)` at the typical corner:
  17 ns of blanking and 180 ns of hold, chosen so the PVT spread of the poly body
  (0.70 .. 1.35 of nominal over the resistor bundles and -40 .. 125 C) keeps the
  blind interval under 30 ns and the hold over 100 ns.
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

# ---------------------------------------------------------------------------
# Sizes
# ---------------------------------------------------------------------------

#: The `ppolyf_u_2k_6p0` body: sheet resistance and the effective-width and
#: effective-length corrections of the pinned PDK model (sm141064.ngspice,
#: `ppolyf_u_2k_6p0`): `r_w = w - 2*r_dw`, `r_l = l - 2*r_dl`.
RS_OHM_PER_SQ = 2000.0
RS_DW_UM = 0.02256
RS_DL_UM = -0.0932
RS_WIDTH_UM = 1.0                    # the PDK symbol's own default width


def rs_length_um(ohms: float, width_um: float = RS_WIDTH_UM) -> str:
    """The drawn length of a `ppolyf_u_2k_6p0` element of `ohms` at the typical sheet."""
    w_eff = width_um - 2 * RS_DW_UM
    l_eff = ohms / RS_OHM_PER_SQ * w_eff
    return f"{l_eff - 2 * RS_DL_UM:.2f}u"


#: Chain totals (nominal, typical sheet): 0.9 + 0.9 + 0.45 Mohm for `RB_TOP`, the tap at
#: one fifth of the node. The `BL` chain's bottom element makes its tap fraction 3.175 %
#: larger, 0.45 * 1.8 / (0.9 + 0.9 - ... see rbn): fraction rbn / (1.8 Mohm + rbn).
RT_OHMS = 0.90e6
RBP_OHMS = 0.45e6
TAP_P = RBP_OHMS / (2 * RT_OHMS + RBP_OHMS)            # 0.2
TAP_N_RATIO = 1.03175                                   # the decision record's 3.16 % larger tap fraction
RBN_OHMS = TAP_N_RATIO * TAP_P * 2 * RT_OHMS / (1 - TAP_N_RATIO * TAP_P)

#: The RC delays, `tau = ln(2)` delays of 17 ns (blank) and 180 ns (hold) at the typical
#: corner, on MIM capacitors (`cap_mim_2f0fF`, 2 fF/um^2): linear, and their capacitance
#: is the oxide's, not a threshold's. (A MOS capacitor's C(v) made the transient fail at a
#: slow crossing.) The blank resistor stands across VDD for the whole pulse, so its
#: capacitor is small and its resistor large: the branch draws 6.7 uA, not the 67 uA a
#: 0.5 pF / 49 kohm pair would.
CAP_BL_F = 50e-15
CAP_HL_F = 0.5e-12
RBL_OHMS = 17e-9 / 0.693 / CAP_BL_F           # 490.6 kohm
RHL_OHMS = 180e-9 / 0.693 / CAP_HL_F          # 519.4 kohm
CAP_BL_W_UM, CAP_BL_L_UM = 5.0, 5.0           # 25 um^2
CAP_HL_W_UM, CAP_HL_L_UM = 25.0, 10.0         # 250 um^2
MIM = "cap_mim_2f0_m2m3_noshield"             # the metal 2 / metal 3 MIM the symbol's default model name misses
#: The comparator's bias branch: (VDD - 1.1 V) / 6 uA at VDD 3.3 V, through the NMOS diode
#: `vb` (1 Mohm/sq ... see gen): the tail and the gain stage's load take `vb` as their gate.
RBIAS_OHMS = 370e3

TEMPLATE = (
    "name=x1 rw=1u rt_l={rt} rbp_l={rbp} rbn_l={rbn} wsw=20u lsw=0.6u wi=4u li=0.6u "
    "wt=6u lt=5u wm=5u lm=1u wg=5u lgp=1u wnl=1u lnl=2u wnb=1u lnb=2u "
    "rbl_l={rbl} rhl_l={rhl} rbias_l={rbias} cbl_w={cblw} cbl_l={cbl} chl_w={chlw} chl_l={chl} "
    "lg=0.28u wn=1u wp=2u whs=4u m=1"
).format(rt=rs_length_um(RT_OHMS), rbp=rs_length_um(RBP_OHMS), rbn=rs_length_um(RBN_OHMS),
         rbl=rs_length_um(RBL_OHMS), rhl=rs_length_um(RHL_OHMS), rbias=rs_length_um(RBIAS_OHMS),
         cblw=f"{CAP_BL_W_UM:g}u", cbl=f"{CAP_BL_L_UM:g}u",
         chlw=f"{CAP_HL_W_UM:g}u", chl=f"{CAP_HL_L_UM:g}u")

FORMAT = ("@name @pinlist @symname rw=@rw rt_l=@rt_l rbp_l=@rbp_l rbn_l=@rbn_l wsw=@wsw lsw=@lsw "
          "wi=@wi li=@li wt=@wt lt=@lt wm=@wm lm=@lm wg=@wg lgp=@lgp wnl=@wnl lnl=@lnl "
          "wnb=@wnb lnb=@lnb rbl_l=@rbl_l rhl_l=@rhl_l rbias_l=@rbias_l "
          "cbl_w=@cbl_w cbl_l=@cbl_l chl_w=@chl_w chl_l=@chl_l lg=@lg wn=@wn wp=@wp whs=@whs m=@m")

BD_PINS_L = [("PROG_EN", "in"), ("RB_TOP", "in"), ("BL", "in"), ("VDD", "inout"), ("VSS", "inout")]
BD_PINS_R = [("BD_DET", "out")]


# ---------------------------------------------------------------------------
# Emission helpers
# ---------------------------------------------------------------------------

def comment_lines(hdr: str) -> list[str]:
    return [ln[2:] if ln.startswith("* ") else "" for ln in hdr.strip().splitlines()]


def nmos(s: Sch, name: str, x: float, y: float, W: str, d: str, g: str, src: str = "VSS", L: str = "lg") -> None:
    """A 3.3 V NMOS to VSS; `L` is the logic gate length unless an analog device names its own."""
    s.mos("nfet_03v3", name, x, y, W, L, d, g, src, "VSS")


def pmos(s: Sch, name: str, x: float, y: float, W: str, d: str, g: str, src: str = "VDD", L: str = "lg") -> None:
    """A 3.3 V PMOS from VDD; `L` as in nmos()."""
    s.mos("pfet_03v3", name, x, y, W, L, d, g, src, "VDD")


def inv(s: Sch, tag: str, x: float, y: float, a: str, z: str, wn: str = "wn", wp: str = "wp") -> None:
    nmos(s, f"MN{tag}", x, y + 70, wn, z, a)
    pmos(s, f"MP{tag}", x, y - 70, wp, z, a)


def nor(s: Sch, tag: str, x: float, y: float, a: str, b: str, z: str, wn: str, wp: str) -> None:
    """z = NOT (a OR b): series PMOS stack (a upper), parallel NMOS pull-down."""
    pmos(s, f"MP{tag}a", x, y - 100, wp, f"{tag}_pm", a, "VDD")
    pmos(s, f"MP{tag}b", x, y, wp, z, b, f"{tag}_pm")
    nmos(s, f"MN{tag}a", x + 120, y + 70, wn, z, a)
    nmos(s, f"MN{tag}b", x + 240, y + 70, wn, z, b)


def nand(s: Sch, tag: str, x: float, y: float, ins: tuple[str, str, str], z: str, wn: str, wp: str) -> None:
    """z = NOT (a AND b AND c): parallel PMOS pull-up, series NMOS stack (a at the top)."""
    a, b, c = ins
    pmos(s, f"MP{tag}a", x, y - 100, wp, z, a)
    pmos(s, f"MP{tag}b", x + 120, y - 100, wp, z, b)
    pmos(s, f"MP{tag}c", x + 240, y - 100, wp, z, c)
    nmos(s, f"MN{tag}a", x, y + 70, wn, z, a, f"{tag}_m1")
    nmos(s, f"MN{tag}b", x, y + 170, wn, f"{tag}_m1", b, f"{tag}_m2")
    nmos(s, f"MN{tag}c", x, y + 270, wn, f"{tag}_m2", c)


# ---------------------------------------------------------------------------
# bd_detect
# ---------------------------------------------------------------------------

def gen_bd_detect(out: dict[Path, str]) -> None:
    hdr = """
* gf180-antifuse: BREAKDOWN-DETECT FRONT END (spec/breakdown-detect-decision.md 5).
*
*   BD_DET = PROG_EN AND (comparator decision after the blind interval OR the hold)
*
* The sensed quantity is the ballast drop S = V(RB_TOP) - V(BL) of the program
* leg. Two switched chains tap it: the RB_TOP chain's tap sits at one fifth of
* its node, the BL chain's at a fraction 3.16 % larger, so the comparator's
* input is 0.2 x (S - 0.0316 x V(BL)) and the comparator trips when S exceeds
* 0.0316 x V(BL): a ratio of two bodies of one kind, no reference voltage.
*
* The switches and the input pair are nfet_10v0_asym: with PROG_EN low the
* chains are open and every node of a chain floats to its leg node's voltage,
* the pin voltage included, so no 3.3 V device connects to a tap. The switches
* open outside the pulse: the chains are no path from RB_TOP or BL to VSS then.
*
* Comparator: a static differential pair into a current-mirror load, a
* common-source gain stage over a current-source load, and an inverter. Its
* bias is its own: a resistor from VDD into an NMOS diode, switched by
* PROG_EN at its VDD end, sets the tail and the load (the tail is the 6 V
* device on that bias). No clock, no bias port, and no current when PROG_EN
* is low.
*
* Blanking and hold (RC delays on VDD on MIM capacitors, referenced to
* PROG_EN, reset by PROG_EN low): the output gate holds BD_DET low while
* PROG_EN is low and for the blind interval after its rise, then passes the
* comparator, and keeps BD_DET high for the hold time once it has risen or
* until PROG_EN falls.
"""
    s = Sch(comment_lines(hdr), flip_right_labels=True)
    for i, (pin, d) in enumerate(BD_PINS_L):
        s.port("ipin" if d == "in" else "iopin", pin, -100, -340 + 40 * i)
    s.port("opin", "BD_DET", 1400, -340)

    # --- the two chains and their switches ---
    s.res("ppolyf_u_2k_6p0", "RTP1", 160, 0, "rw", "rt_l", "RB_TOP", "mp", "VSS")
    s.res("ppolyf_u_2k_6p0", "RTP2", 320, 0, "rw", "rt_l", "mp", "sdp", "VSS")
    s.res("ppolyf_u_2k_6p0", "RBP", 480, 0, "rw", "rbp_l", "sdp", "swp", "VSS")
    s.mos("nfet_10v0_asym", "MXSWP", 480, 180, "wsw", "lsw", "swp", "PROG_EN", "VSS", "VSS")
    s.res("ppolyf_u_2k_6p0", "RTN1", 160, 420, "rw", "rt_l", "BL", "mn", "VSS")
    s.res("ppolyf_u_2k_6p0", "RTN2", 320, 420, "rw", "rt_l", "mn", "sdn", "VSS")
    s.res("ppolyf_u_2k_6p0", "RBN", 480, 420, "rw", "rbn_l", "sdn", "swn", "VSS")
    s.mos("nfet_10v0_asym", "MXSWN", 480, 600, "wsw", "lsw", "swn", "PROG_EN", "VSS", "VSS")

    # --- comparator ---
    s.mos("nfet_10v0_asym", "MINP", 760, 60, "wi", "li", "s1", "sdp", "tail", "VSS")
    s.mos("nfet_10v0_asym", "MINN", 920, 60, "wi", "li", "s2", "sdn", "tail", "VSS")
    s.mos("nfet_06v0", "MTAIL", 840, 200, "wt", "lt", "tail", "vb", "VSS", "VSS")
    pmos(s, "MPM1", 760, -120, "wm", "s1", "s1", L="lm")
    pmos(s, "MPM2", 920, -120, "wm", "s2", "s1", L="lm")
    pmos(s, "MPG", 1100, -120, "wg", "s3", "s2", L="lgp")
    nmos(s, "MNL", 1100, 20, "wnl", "s3", "vb", L="lnl")
    inv(s, "C", 1260, -120, "s3", "cmp")

    # --- the comparator's own bias: a resistor into an NMOS diode, behind a PROG_EN switch ---
    # The switch is at the VDD end, so the branch draws nothing while PROG_EN is low.
    pmos(s, "MPS", 1420, -440, "2u", "vbias", "penb")
    s.res("ppolyf_u_2k_6p0", "RBIAS", 1420, -300, "rw", "rbias_l", "vbias", "vb", "VSS")
    nmos(s, "MNB", 1420, -100, "wnb", "vb", "vb", "VSS", L="lnb")

    # --- PROG_EN inverter, blank delay ---
    inv(s, "I", 160, -240, "PROG_EN", "penb")
    s.res("ppolyf_u_2k_6p0", "RBL", 420, -260, "rw", "rbl_l", "PROG_EN", "blkc", "VSS")
    s.cap("cap_mim_2f0fF", "CBL", 600, -260, "cbl_w", "cbl_l", "blkc", "VDD", model=MIM)
    nmos(s, "MBR", 600, -120, "2u", "blkc", "penb")
    nmos(s, "MNR", 1600, -260, "2u", "vb", "penb")
    inv(s, "B1", 760, -240, "blkc", "blk1")
    inv(s, "B2", 920, -240, "blk1", "blk")

    # --- output gate: dec = cmp AND blk AND PROG_EN; hold; BD_DET = (dec OR hold) AND PROG_EN ---
    nand(s, "D1", 1120, -560, ("cmp", "blk", "PROG_EN"), "nand3", "3u", "wp")
    inv(s, "D2", 1560, -560, "nand3", "dec")
    pmos(s, "MHS", 1120, -860, "whs", "hld", "nand3")
    s.res("ppolyf_u_2k_6p0", "RHL", 1300, -880, "rw", "rhl_l", "hld", "VSS", "VSS")
    s.cap("cap_mim_2f0fF", "CHL", 1480, -880, "chl_w", "chl_l", "hld", "VSS", model=MIM)
    nmos(s, "MHR", 1480, -740, "2u", "hld", "penb")
    inv(s, "H1", 1640, -860, "hld", "hld1")
    inv(s, "H2", 1800, -860, "hld1", "hold")
    nor(s, "G1", 1120, -1200, "dec", "hold", "n1", "2u", "4u")
    nor(s, "G2", 1480, -1200, "n1", "penb", "BD_DET", "4u", "8u")

    s.text("BD_DETECT: S = V(RB_TOP) - V(BL) through two switched chains -> comparator -> gated by the blind interval, held for the hold time", -100, -1420)
    out[CELLS / "bd_detect.sch"] = s.render()
    out[CELLS / "bd_detect.sym"] = sym_text(
        BD_PINS_L, BD_PINS_R, fmt=FORMAT, template=TEMPLATE,
        comment=["gf180-antifuse: symbol for the breakdown-detect front end."],
        label="ballast-drop comparator, blank + hold", pitch=30)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--check", action="store_true", help="diff against the committed sources; write nothing")
    args = ap.parse_args()
    out: dict[Path, str] = {}
    gen_bd_detect(out)
    return write_or_check(out, REPO, args.check, "design/tools/gen_bd_detect_schematic.py")


if __name__ == "__main__":
    raise SystemExit(main())
