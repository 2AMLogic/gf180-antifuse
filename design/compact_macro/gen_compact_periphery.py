#!/usr/bin/env python3
"""Generate the xschem sources of the compact-macro periphery and top (issue #932).

    design/compact_macro/gen_compact_periphery.py            write the sources
    design/compact_macro/gen_compact_periphery.py --check    fail if the committed
                                                             sources differ (no write)

WHAT IT EMITS
-------------
  cm_*.{sch,sym}                        the logic cells: inverter, NAND2, NAND3,
                                        NOR2, NOR4, transmission gate, D latch,
                                        the power-up-safe state bit, the keeper
                                        inverter and the slew-limited stage
  compact_word_driver.{sch,sym}         one final WL/PL driver: the bias record's
                                        circuit, every device and size as its
                                        bench netlists it
  compact_bl_driver.{sch,sym}           one bit line's return, inhibit network
                                        and isolation switch, with its gates
  compact_predecoder.{sch,sym}          one row pre-driver per block: the four
                                        word selects of a row in one block
  compact_decode.{sch,sym}              row (6 -> 64), column group (3 -> 8) and
                                        bit (5 -> 22) decoders and BVALID
  compact_cas.{sch,sym}                 the VPP bleeder and the CAS divider
  compact_control.{sch,sym}             acceptance, BUSY, the address and DOUT
                                        latches, the release sequence
  compact_periphery.{sch,sym}           128 pre-drivers, 512 word drivers, 176 bit
                                        line drivers, decode, control, CAS and the
                                        committed sense bank
  compact_macro.{sch,sym}               the pad-free macro: periphery and array
  compact_periphery_library.sch         netlist driver (not a circuit)

The three decision records the blocks rest on (organization, bias, sense) are all
PROPOSED; nothing here ratifies them. design/compact_macro/check_periphery.py
re-reads the committed netlists of this hierarchy.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

DESIGN_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(DESIGN_DIR / "tools"))
from xschem_emit import Sch, mos_attrs, sym_pin_offsets, sym_text, write_or_check  # noqa: E402

HERE = DESIGN_DIR / "compact_macro"

ROWS, COLS, WORD, BITS = 64, 176, 22, 22       # organization record section 2
GROUPS = COLS // WORD                          # 8 words to a row
WORDS = ROWS * GROUPS                          # 512
BLOCKS = 2                                     # two blocks of 88 columns
GROUPS_PER_BLOCK = GROUPS // BLOCKS            # 4 final drivers per row per block

RES = "ppolyf_u_1k_6p0"                        # bias record: the poly_res = 1k option
MIM_SYM, MIM = "cap_mim_2f0fF", "cap_mim_2f0_m4m5_noshield"
# Logic: the 6 V devices at the bias record's least lengths.
W_N, W_P, L_N, L_P = "2u", "4u", "0.70u", "0.55u"
# The state bit's set pass gate and reset pull-down, against its keeper.
W_B, W_BN = "4u", "4u"
# The keeper inverter: weak enough for the set and reset devices to override.
WK_N, WK_P, LK_N, LK_P = "1u", "2u", "2.0u", "1.5u"
C_BIT = ("5u", "5u")                           # 50 fF MIM, the PDK's least area: the power-up state
# The slew-limited stage that drives a word select: both edges not faster than the
# bias record's 200 ns at the fast corner (sim/compact-macro-periphery measures it).
WS_N, WS_P, LS_N, LS_P = "0.5u", "0.5u", "32u", "16u"
C_SEL = ("5u", "10u")                          # 100 fF MIM on the word-select node
# Edge-detect delay lines, in inverters: about 10 ns of latch window at the typical
# corner, long after a strobe's own edge has settled and before the pending bit's
# decision is made.
EDGE_STAGES, PEND_STAGES = 40, 80
BUSY_STAGES = 40                               # BUSY pin fall behind the DOUT update
# The program sequence's two delays: poly resistor and MIM capacitor, so they do
# not scale with the logic. R x C = 300 ns and 3.6 us; the inverter trips at VDD/2.
D1_R, D1_C = "300u", ("15u", "33u")            # clamp release -> word select: 1 pF, 300 ns
D3_R, D3_C = "2000u", ("15u", "60u")           # plate clamped -> BUSY low: 1.8 pF, 3.6 us
# RDY to RACT reset: the sense bank's RDY edge is slow (TRD at I_ref into CT), so
# the DOUT latches are given 300 ns of RC after it; the capacitor is discharged
# by an NMOS when RDY falls, so the next request is not held off.
D2_R, D2_C = "300u", ("15u", "33u")            # 1 pF, 300 ns
# The word driver's devices, as the bias record's bench netlists them (section 2).
HV_L, HV_W, HV_NF = "0.60u", "8u", 2
HV_CLAMP_W = "24u"
LIM_SECTIONS, DIV_SECTIONS, FEED_SECTIONS, ISO_L, BLEED_L = 3, 3, 3, 80, 120
LIM_L, DIV_L, FEED_L = 36, 80, 40
# n-well geometries of the bench's two high-side wells and of the plate's deep
# well (area and perimeter as the bench's diode cards).
PASS_WELL = ("5.57u", "13.44u")                # 74.86 um^2, 38.02 um
MID_WELL = ("4.46u", "33.56u")                 # 149.72 um^2, 76.04 um
PLATE_WELL = ("5.16u", "194.9u")               # 1.0e-9, 400 um
# CAS divider: four 300 sections, 30 pF and 10 pF MIM (2 fF/um^2).
RAIL_L = 300
# The upper 30 pF is two units: one MIM device is at most 10,000 um^2 (MIMTM.8b).
C_CAS_TOP, C_CAS_BOT = ("150u", "50u"), ("100u", "50u")
# The wired-OR of the pre-drivers' "a word select is high": its pull-up.
SELLO_R = "200u"
# The bit line driver's devices (bias record section 2, "BL").
BL_LOW_W, BL_HIGH_W, BL_SINK_W, BL_SW_W = "12u", "12u", "4u", "4u"
BL_UP_L, BL_DOWN_L = 16, 64


def header(title: str) -> list[str]:
    return [
        f"gf180-antifuse: {title} - GENERATED by design/compact_macro/gen_compact_periphery.py.",
        "Do not hand-edit; edit the generator and rerun design/regen-netlists.sh.",
        "",
    ]


def hv_attrs(name: str, W: str, L: str) -> str:
    """`nfet_10v0_asym` in two fingers, as the array generator and the bench have it."""
    return (
        f"name={name}\nL={L}\nW={W}\nnf={HV_NF}\nm=1\n"
        f"ad=\"'{W} * 1.48u'\"\npd=\"'2 * ({W} + 1.48u)'\"\n"
        f"as=\"'{W} * 0.48u'\"\nps=\"'2 * ({W} + 0.48u)'\"\n"
        f"nrd=0 nrs=0\nsa=0 sb=0 sd=0\nmodel=nfet_10v0_asym\nspiceprefix=X"
    )


DIODE_PINS = {"p": (0, -30), "m": (0, 30)}


def diode(s: Sch, model: str, name: str, x: float, y: float, wl: tuple[str, str], p: str, m: str):
    s.inst(f"symbols/{model}.sym", x, y, f"name={name}\nmodel={model}\nr_w={wl[0]}\nr_l={wl[1]}\nm=1")
    s.pin_labels(x, y, DIODE_PINS, {"p": p, "m": m})


def hv(s: Sch, name: str, x: float, y: float, W: str, d: str, g: str, src: str, b: str):
    s.inst("symbols/nfet_10v0_asym.sym", x, y, hv_attrs(name, W, HV_L))
    s.pin_labels(x, y, {"D": (20, -30), "G": (-20, 0), "S": (20, 30), "B": (20, 0)},
                 {"D": d, "G": g, "S": src, "B": b})


# The logic cells: name -> (left pins, right pins), each (name, direction).
CELLS: dict[str, tuple[list, list]] = {}


def cell_sym(name: str, left, right, comment, label):
    CELLS[name] = (left, right)
    return sym_text(left, right, fmt="@name @pinlist @symname", template="name=x1",
                    comment=comment, label=label)


def cell(s: Sch, name: str, inst: str, x: float, y: float, **nets):
    """Place a logic cell and a net label on each of its pins (nets by pin name)."""
    s.inst(f"{name}.sym", x, y, f"name={inst}")
    for pin, (dx, dy) in sym_pin_offsets(*CELLS[name]).items():
        s.lab(nets[pin], x + dx, y + dy, flip=dx > 0)


class Placer:
    """Distinct coordinates for successive instances, so no two share a pin position."""

    def __init__(self, x0: float = 400, y0: float = 0, dx: float = 400, dy: float = 600, columns: int = 8):
        self.x0, self.y0, self.dx, self.dy, self.columns, self.n = x0, y0, dx, dy, columns, 0

    def slot(self) -> tuple[float, float]:
        x, y = self.x0 + self.dx * (self.n % self.columns), self.y0 + self.dy * (self.n // self.columns)
        self.n += 1
        return x, y


def series(s: Sch, kind: str, tag: str, x: float, y0: float, dy: float, W: str, L: str,
           top: str, gates: list[str], bottom: str, bulk: str, swap: bool = False) -> list[str]:
    """`len(gates)` devices in series from `top` to `bottom`, all gates from `gates`.

    Returns the internal nodes (empty for one device)."""
    nodes = [top] + [f"N{tag}{i}" for i in range(len(gates) - 1)] + [bottom]
    for i, g in enumerate(gates):
        s.mos(kind, f"M{tag}{i}", x, y0 + dy * i, W, L, nodes[i + 1] if swap else nodes[i], g,
              nodes[i] if swap else nodes[i + 1], bulk)
    return nodes[1:-1]


def gen_logic() -> dict[Path, str]:
    out: dict[Path, str] = {}
    c = header("cm_inv") + ["Inverter. 6 V devices at the bias record's least lengths."]
    s = Sch(c, flip_right_labels=True)
    s.mos("nfet_06v0", "MN", 0, 70, W_N, L_N, "Z", "A", "VSS", "VSS")
    s.mos("pfet_06v0", "MP", 0, -70, W_P, L_P, "Z", "A", "VDD", "VDD")
    for i, (k, n) in enumerate((("ipin", "VDD"), ("ipin", "VSS"), ("ipin", "A"))):
        s.port(k, n, -200, 100 + 40 * i)
    s.port("opin", "Z", 200, 100)
    out[HERE / "cm_inv.sch"] = s.render()
    out[HERE / "cm_inv.sym"] = cell_sym("cm_inv", [("VDD", "in"), ("VSS", "in"), ("A", "in")],
                                        [("Z", "out")], c, "inverter")

    for name, np_, kind_p, kind_n, series_p, series_n, label in (
        ("cm_nand2", 2, "pfet_06v0", "nfet_06v0", False, True, "NAND2"),
        ("cm_nand3", 3, "pfet_06v0", "nfet_06v0", False, True, "NAND3"),
        ("cm_nor2", 2, "pfet_06v0", "nfet_06v0", True, False, "NOR2"),
        ("cm_nor4", 4, "pfet_06v0", "nfet_06v0", True, False, "NOR4"),
    ):
        c = header(name) + [f"{label}."]
        s = Sch(c, flip_right_labels=True)
        ins = [chr(ord("A") + i) for i in range(np_)]
        if series_n:
            series(s, "nfet_06v0", "N", 0, 70, 140, W_N, L_N, "Z", ins, "VSS", "VSS")
            for i, g in enumerate(ins):
                s.mos(kind_p, f"MP{i}", 0, -70 - 140 * i, W_P, L_P, "Z", g, "VDD", "VDD")
        else:
            series(s, "pfet_06v0", "P", 0, -70, -140, W_P, L_P, "VDD", ins, "Z", "VDD", swap=True)
            for i, g in enumerate(ins):
                s.mos(kind_n, f"MN{i}", 0, 70 + 140 * i, W_N, L_N, "Z", g, "VSS", "VSS")
        for i, (k, n) in enumerate([("ipin", "VDD"), ("ipin", "VSS")] + [("ipin", n) for n in ins]):
            s.port(k, n, -300, 100 + 40 * i)
        s.port("opin", "Z", 300, 100)
        out[HERE / f"{name}.sch"] = s.render()
        out[HERE / f"{name}.sym"] = cell_sym(name, [("VDD", "in"), ("VSS", "in")] + [(n, "in") for n in ins],
                                             [("Z", "out")], c, label)

    for name, wn, wp, label, text in (
        ("cm_tg", W_N, W_P, "TG", "Transmission gate: A to B while EN is high (NMOS) and ENB low (PMOS)."),
        ("cm_tgw", "4u", "8u", "wide TG", "The latch's input gate: twice cm_tg's width, so a new value wins the "
                                          "overlap of EN and ENB."),
    ):
        c = header(name) + [text]
        s = Sch(c, flip_right_labels=True)
        s.mos("nfet_06v0", "MN", 0, 0, wn, L_N, "A", "EN", "B", "VSS")
        s.mos("pfet_06v0", "MP", 0, -140, wp, L_P, "A", "ENB", "B", "VDD")
        for i, (k, n) in enumerate((("ipin", "VDD"), ("ipin", "VSS"), ("iopin", "A"), ("ipin", "EN"),
                                    ("ipin", "ENB"))):
            s.port(k, n, -200, 200 + 40 * i)
        s.port("iopin", "B", 200, 200)
        out[HERE / f"{name}.sch"] = s.render()
        out[HERE / f"{name}.sym"] = cell_sym(name, [("VDD", "in"), ("VSS", "in"), ("A", "inout"),
                                                    ("EN", "in"), ("ENB", "in")], [("B", "inout")], c, label)

    c = header("cm_winv") + ["The keeper inverter: long channels, weak against a 4 um device."]
    s = Sch(c, flip_right_labels=True)
    s.mos("nfet_06v0", "MN", 0, 70, WK_N, LK_N, "Z", "A", "VSS", "VSS")
    s.mos("pfet_06v0", "MP", 0, -70, WK_P, LK_P, "Z", "A", "VDD", "VDD")
    for i, (k, n) in enumerate((("ipin", "VDD"), ("ipin", "VSS"), ("ipin", "A"))):
        s.port(k, n, -200, 100 + 40 * i)
    s.port("opin", "Z", 200, 100)
    out[HERE / "cm_winv.sch"] = s.render()
    out[HERE / "cm_winv.sym"] = cell_sym("cm_winv", [("VDD", "in"), ("VSS", "in"), ("A", "in")],
                                         [("Z", "out")], c, "keeper")

    c = header("cm_slew") + [
        "The slew-limited stage behind a word select. Its two long-channel devices",
        "charge and discharge the 100 fF MIM capacitor and the final driver's gates",
        "so slowly that no edge is faster than the bias record's 200 ns: the NMOS is",
        "two 32 um devices in series, which holds the fall above that floor too. The",
        "follower's gate-drain coupling lifts the last feed resistor, and the bench's",
        "margin of 0.12 V was read at a 200 ns edge. sim/compact-macro-periphery",
        "measures the edge the committed stage produces.",
    ]
    s = Sch(c, flip_right_labels=True)
    series(s, "nfet_06v0", "N", 0, 70, 140, WS_N, LS_N, "Z", ["A", "A"], "VSS", "VSS")
    s.mos("pfet_06v0", "MP", 0, -70, WS_P, LS_P, "Z", "A", "VDD", "VDD")
    s.cap(MIM_SYM, "CZ", 200, 0, *C_SEL, "Z", "VSS", model=MIM)
    for i, (k, n) in enumerate((("ipin", "VDD"), ("ipin", "VSS"), ("ipin", "A"))):
        s.port(k, n, -200, 100 + 40 * i)
    s.port("opin", "Z", 300, 100)
    out[HERE / "cm_slew.sch"] = s.render()
    out[HERE / "cm_slew.sym"] = cell_sym("cm_slew", [("VDD", "in"), ("VSS", "in"), ("A", "in")],
                                         [("Z", "out")], c, "slew-limited stage")

    c = header("cm_dlat") + [
        "Level-sensitive D latch: transparent while EN is high, holding otherwise.",
        "The input gate (cm_tgw) is twice the feedback gate's (cm_tg), so a new",
        "value wins the overlap of EN and ENB. The state at power-up is undefined: every latch of",
        "the macro holds data the protocol leaves undefined until a request is",
        "accepted (the address, the ignore flags, DOUT).",
    ]
    s = Sch(c, flip_right_labels=True)
    cell(s, "cm_tgw", "Xtg_in", 400, 0, VDD="VDD", VSS="VSS", A="D", EN="EN", ENB="ENB", B="NL")
    cell(s, "cm_inv", "Xi1", 600, 0, VDD="VDD", VSS="VSS", A="NL", Z="NQB")
    cell(s, "cm_inv", "Xi2", 800, 0, VDD="VDD", VSS="VSS", A="NQB", Z="Q")
    cell(s, "cm_tg", "Xtg_fb", 1000, 0, VDD="VDD", VSS="VSS", A="Q", EN="ENB", ENB="EN", B="NL")
    for i, (k, n) in enumerate((("ipin", "VDD"), ("ipin", "VSS"), ("ipin", "D"), ("ipin", "EN"),
                                ("ipin", "ENB"))):
        s.port(k, n, 0, 200 + 40 * i)
    s.port("opin", "Q", 1200, 200)
    out[HERE / "cm_dlat.sch"] = s.render()
    out[HERE / "cm_dlat.sym"] = cell_sym("cm_dlat", [("VDD", "in"), ("VSS", "in"), ("D", "in"),
                                                     ("EN", "in"), ("ENB", "in")], [("Q", "out")], c, "D latch")

    c = header("cm_bit") + [
        "A state bit that powers up reset, with no reset port: Q = 1 after a SET",
        "pulse, 0 after RST, held by a keeper inverter pair around the storage",
        "node N. At power-up N is discharged, so Q is 0 before any device conducts.",
        "SET closes a 4 um pass gate from VDD; RST a 4 um pull-down; either overrides",
        "the long-channel keeper. Q is the keeper's inverted node, buffered. RST wins",
        "a level SET, so a bit may be set and reset by levels that overlap.",
    ]
    s = Sch(c, flip_right_labels=True)
    cell(s, "cm_inv", "Xsetb", 300, 0, VDD="VDD", VSS="VSS", A="SET", Z="SETB")
    s.mos("pfet_06v0", "Mset", 500, -200, W_B, L_P, "N", "SETB", "VDD", "VDD")
    s.mos("nfet_06v0", "Mrst", 500, 200, W_BN, L_N, "N", "RST", "VSS", "VSS")
    s.cap(MIM_SYM, "CN", 700, 0, *C_BIT, "N", "VSS", model=MIM)
    cell(s, "cm_winv", "Xk1", 900, 0, VDD="VDD", VSS="VSS", A="N", Z="NB")
    cell(s, "cm_winv", "Xk2", 1100, 0, VDD="VDD", VSS="VSS", A="NB", Z="N")
    cell(s, "cm_inv", "Xq", 1300, 0, VDD="VDD", VSS="VSS", A="NB", Z="Q")
    for i, (k, n) in enumerate((("ipin", "VDD"), ("ipin", "VSS"), ("ipin", "SET"), ("ipin", "RST"))):
        s.port(k, n, 100, 400 + 40 * i)
    s.port("opin", "Q", 1500, 400)
    out[HERE / "cm_bit.sch"] = s.render()
    out[HERE / "cm_bit.sym"] = cell_sym("cm_bit", [("VDD", "in"), ("VSS", "in"), ("SET", "in"),
                                                   ("RST", "in")], [("Q", "out")], c, "state bit")
    return out


def chain(s: Sch, prefix: str, nodes: list[str], length: int, x0: float, y: float, bulk: str,
          step: float = 200) -> None:
    for i, (a, b) in enumerate(zip(nodes, nodes[1:])):
        s.res(RES, f"{prefix}{i}", x0 + step * i, y, "1u", f"{length}u", a, b, bulk)


WD_PINS = ([("VDD", "in"), ("VSS", "in"), ("VPP", "in"), ("CAS", "in"), ("SEL", "in"), ("RSELB", "in"),
            ("CLAMP", "in"), ("CLEAR", "in")], [("WL", "inout"), ("PL", "inout")])


def gen_word_driver() -> tuple[str, str]:
    c = header("compact_word_driver") + [
        "One final WL/PL driver of the compact macro (issue #932): the bias record's",
        "driver circuit (spec/compact-macro-bias-decision.md section 2), device for",
        "device and size for size as its bench netlists it. 512 of these, one per",
        "word; never two words on one plate line.",
        "",
        "PL level shift: three 80 sections from VPP to Mshift's drain (10 V N, gate",
        "VDD); Mshift's source through Mswitch (gate SEL) to VSS. The first tap PG",
        "drives Mpass. PL select: Mpass (source and well VPP, gate PG) in series with",
        "Mcasc (gate CAS, the shared VPP/2 tap, source and well MID), then three 36",
        "sections to PL and Mclamp (24 um 10 V N, gate CLAMP) to VSS. WL: VPP through",
        "three 40 sections to Mfollow's drain (gate SEL); its source through an 80",
        "section to WL, with a 120 section bleeder to VSS. Mread pulls WL up from VDD",
        "while RSELB is low; Mclear (24 um 6 V N) holds it low while CLEAR is high.",
        "",
        "Mhold is netlisted as the bench has it: gate and source on MID, drain on CAS.",
        "With its gate on its source it does not conduct in the benches; the record's",
        "MID rest level comes from Mcasc. The plate's deep n-well junction is the",
        "array's (#929) and is netlisted here so the driver model carries it.",
        "",
        "Every control is a VDD logic level from compact_predecoder. SEL is the",
        "slew-limited word select (not faster than 200 ns). No VPP-powered logic gate",
        "sees a full VPP swing.",
    ]
    s = Sch(c, flip_right_labels=True)
    chain(s, "Rdiv", ["VPP", "PG", "TAP", "SINK"], DIV_L, 400, -600, "VDD")
    hv(s, "Mshift", 1200, -600, HV_W, "SINK", "VDD", "FOOT", "VSS")
    s.mos("nfet_06v0", "Mswitch", 1400, -600, "4u", L_N, "FOOT", "SEL", "VSS", "VSS")
    s.mos("pfet_06v0", "Mpass", 1600, -600, "8u", L_P, "MID", "PG", "VPP", "VPP")
    s.mos("pfet_06v0", "Mcasc", 1800, -600, "8u", L_P, "TOP", "CAS", "MID", "MID")
    s.mos("pfet_06v0", "Mhold", 2000, -600, "4u", L_P, "CAS", "MID", "MID", "MID")
    diode(s, "diode_nw2ps_06v0", "Dpwell", 1600, -900, PASS_WELL, "VSS", "VPP")
    diode(s, "diode_nw2ps_06v0", "Dmwell", 1800, -900, MID_WELL, "VSS", "MID")
    chain(s, "Rlim", ["TOP", "L1", "L2", "PL"], LIM_L, 400, -300, "VDD")
    hv(s, "Mclamp", 1200, -300, HV_CLAMP_W, "PL", "CLAMP", "VSS", "VSS")
    chain(s, "Rfeedr", ["VPP", "F1", "F2", "F3"], FEED_L, 400, 0, "VDD")
    hv(s, "Mfollow", 1200, 0, HV_W, "F3", "SEL", "FS", "VSS")
    chain(s, "Riso", ["FS", "WL"], ISO_L, 1400, 0, "VDD", step=300)
    s.mos("pfet_06v0", "Mread", 2100, 0, "4u", L_P, "WL", "RSELB", "VDD", "VDD")
    s.mos("nfet_06v0", "Mclear", 2300, 0, "24u", L_N, "WL", "CLEAR", "VSS", "VSS")
    chain(s, "Rbleed", ["FS", "VSS"], BLEED_L, 1400, 300, "VSS")
    diode(s, "diode_dw2ps", "Dwell", 2300, 400, PLATE_WELL, "VSS", "PL")
    for i, (k, n) in enumerate((("ipin", "VDD"), ("ipin", "VSS"), ("ipin", "VPP"), ("ipin", "CAS"),
                                ("ipin", "SEL"), ("ipin", "RSELB"), ("ipin", "CLAMP"), ("ipin", "CLEAR"))):
        s.port(k, n, -100, 500 + 40 * i)
    s.port("iopin", "WL", 2600, 500)
    s.port("iopin", "PL", 2600, 540)
    s.text("Word driver: PL level shift and cascode select, 3 x 36 limiter, WL follower, read pull-up, clear, PL clamp", 0, 900, 0.5)
    sym = sym_text(*WD_PINS, fmt="@name @pinlist @symname", template="name=x1", comment=c,
                   label="word driver", width=300)
    return s.render(), sym


BL_PINS = ([("VDD", "in"), ("VSS", "in"), ("GSEL", "in"), ("BITSEL", "in"), ("RDG", "in"), ("PINH", "in")],
           [("BL", "inout"), ("SIN", "inout")])


def gen_bl_driver() -> tuple[str, str]:
    c = header("compact_bl_driver") + [
        "One bit line's return, inhibit network and isolation switch (issue #932; the",
        "bias record's BL row). 176 of these, one per column.",
        "",
        "Gates: INH = PINH and GSEL and not BITSEL: the column is one of the",
        "selected word's inhibited columns (its column group is selected and the",
        "word's bit position is not the addressed bit). RET = not RDG and not INH:",
        "Mbllow returns the line",
        "to VSS whenever it is neither read nor inhibited. SWEN = RDG and GSEL:",
        "Mblsense takes the line to its sense input during a read of its group.",
        "",
        "Inhibit: Mblhigh (12 um 6 V P) from VDD, a 16 section resistor to BL, a 64",
        "section resistor to Mblsink (4 um 6 V N). The junction of the two resistors",
        "is BL itself: the divider leaves headroom for negative CN coupling on",
        "release. Mbllow is 12 um; Mblsense the array switch's 4/0.7 um.",
    ]
    s = Sch(c, flip_right_labels=True)
    cell(s, "cm_nand2", "Xn_pg", 400, -1000, VDD="VDD", VSS="VSS", A="PINH", B="GSEL", Z="PGB")
    cell(s, "cm_nor2", "Xn_inh", 400, -800, VDD="VDD", VSS="VSS", A="PGB", B="BITSEL", Z="INH")
    cell(s, "cm_inv", "Xi_inh", 600, -800, VDD="VDD", VSS="VSS", A="INH", Z="INHB")
    cell(s, "cm_nand2", "Xn_sw", 400, -600, VDD="VDD", VSS="VSS", A="RDG", B="GSEL", Z="SWB")
    cell(s, "cm_inv", "Xi_sw", 600, -600, VDD="VDD", VSS="VSS", A="SWB", Z="SWEN")
    cell(s, "cm_nor2", "Xn_ret", 400, -400, VDD="VDD", VSS="VSS", A="RDG", B="INH", Z="RET")
    s.mos("nfet_06v0", "Mbllow", 1000, -200, BL_LOW_W, L_N, "BL", "RET", "VSS", "VSS")
    s.mos("nfet_06v0", "Mblsense", 1200, -200, BL_SW_W, L_N, "BL", "SWEN", "SIN", "VSS")
    s.mos("pfet_06v0", "Mblhigh", 1000, 200, BL_HIGH_W, L_P, "HI", "INHB", "VDD", "VDD")
    chain(s, "Rblup", ["HI", "BL"], BL_UP_L, 1200, 200, "VSS", step=300)
    chain(s, "Rbldown", ["BL", "LO"], BL_DOWN_L, 1500, 200, "VSS", step=300)
    s.mos("nfet_06v0", "Mblsink", 2100, 200, BL_SINK_W, L_N, "LO", "INH", "VSS", "VSS")
    for i, (k, n) in enumerate((("ipin", "VDD"), ("ipin", "VSS"), ("ipin", "GSEL"), ("ipin", "BITSEL"),
                                ("ipin", "RDG"), ("ipin", "PINH"))):
        s.port(k, n, 0, 500 + 40 * i)
    s.port("iopin", "BL", 2400, 500)
    s.port("iopin", "SIN", 2400, 540)
    s.text("Bit line driver: return (RET), inhibit divider (INH), isolation switch (RDG and GSEL)", 0, 800, 0.5)
    sym = sym_text(*BL_PINS, fmt="@name @pinlist @symname", template="name=x1", comment=c,
                   label="bit line driver", width=240)
    return s.render(), sym


PD_LEFT = [("VDD", "in"), ("VSS", "in"), ("ROWSEL", "in"), ("GSEL_0", "in"), ("GSEL_1", "in"),
           ("GSEL_2", "in"), ("GSEL_3", "in"), ("PSEL", "in"), ("PREL", "in"), ("RACT", "in"),
           ("RPOR", "in")]
PD_RIGHT = ([("SEL_0", "out"), ("SEL_1", "out"), ("SEL_2", "out"), ("SEL_3", "out")] +
            [(f"RSELB_{i}", "out") for i in range(4)] + [(f"CLAMP_{i}", "out") for i in range(4)] +
            [(f"CLEAR_{i}", "out") for i in range(4)] + [("SELLO_N", "iopin")])
PD_PINS = (PD_LEFT, PD_RIGHT)


def pd_logic_lines(group: int) -> dict:
    """The four gate outputs one of a pre-driver's four words needs, as net names."""
    return {"SEL": f"SEL_{group}", "RSELB": f"RSELB_{group}", "CLAMP": f"CLAMP_{group}",
            "CLEAR": f"CLEAR_{group}"}


def gen_predecoder() -> tuple[str, str]:
    c = header("compact_predecoder") + [
        "One row pre-driver of one block (issue #932): the four final WL/PL drivers",
        "of one row in one block. 64 per block, 128 in all, each behind the row",
        "decoder's ROWSEL and the four column-group selects of its block. The",
        "organization record's OI-5 is settled here as one pre-driver per block.",
        "",
        "Per word w = (row, group g): SEL_w = ROWSEL x GSEL_g x PSEL, through the",
        "slew-limited stage cm_slew (its 100 fF makes the edge independent of the",
        "wiring load); RSELB_w = not (ROWSEL x GSEL_g x RACT); CLEAR_w = not (ROWSEL",
        "x GSEL_g x RPOR) with RPOR = RACT or PSEL; CLAMP_w = not (ROWSEL x GSEL_g x",
        "PREL), so it is low while the word is selected and its plate is released.",
        "The address is the latched one (compact_control), so a word keeps",
        "the whole pulse while A and B change.",
        "",
        "SELLO_N is an open-drain wired-OR over the 128 pre-drivers: low while any",
        "word select is high. compact_control pulls it up and releases the plate",
        "clamp only once it is high again with PROG low.",
    ]
    s = Sch(c, flip_right_labels=True)
    pl = Placer(dy=400)
    for g in range(GROUPS_PER_BLOCK):
        cell(s, "cm_nand3", f"Xn_sel{g}", *pl.slot(), VDD="VDD", VSS="VSS", A="ROWSEL", B=f"GSEL_{g}",
             C="PSEL", Z=f"SELB_{g}")
        cell(s, "cm_slew", f"Xslew{g}", *pl.slot(), VDD="VDD", VSS="VSS", A=f"SELB_{g}", Z=f"SEL_{g}")
        cell(s, "cm_nand3", f"Xn_rsel{g}", *pl.slot(), VDD="VDD", VSS="VSS", A="ROWSEL", B=f"GSEL_{g}",
             C="RACT", Z=f"RSELB_{g}")
        cell(s, "cm_nand3", f"Xn_clear{g}", *pl.slot(), VDD="VDD", VSS="VSS", A="ROWSEL", B=f"GSEL_{g}",
             C="RPOR", Z=f"CLEAR_{g}")
        cell(s, "cm_nand3", f"Xn_clamp{g}", *pl.slot(), VDD="VDD", VSS="VSS", A="ROWSEL", B=f"GSEL_{g}",
             C="PREL", Z=f"CLAMP_{g}")
    cell(s, "cm_nor4", "Xn_lo", *pl.slot(), VDD="VDD", VSS="VSS", A="SEL_0", B="SEL_1", C="SEL_2", D="SEL_3",
         Z="SELLO")
    cell(s, "cm_inv", "Xi_any", *pl.slot(), VDD="VDD", VSS="VSS", A="SELLO", Z="SELANY")
    x, y = pl.slot()
    s.mos("nfet_06v0", "Mord", x, y, W_N, L_N, "SELLO_N", "SELANY", "VSS", "VSS")
    for i, (k, n) in enumerate((("ipin", n) for n, _ in PD_LEFT)):
        s.port(k, n, -100, 1200 + 40 * i)
    for i, (k, n) in enumerate([("opin", n) for n, _ in PD_RIGHT[:-1]] + [("iopin", "SELLO_N")]):
        s.port(k, n, 1600, 1200 + 40 * i)
    s.text("Row pre-driver: four slew-limited word selects, read select, clear and clamp per word; select-low wired-OR", 0, pl.y0 + pl.dy * (pl.n // pl.columns + 1), 0.5)
    sym = sym_text(*PD_PINS, fmt="@name @pinlist @symname", template="name=x1", comment=c,
                   label="row pre-driver", width=300)
    return s.render(), sym


DEC_LEFT = ([("VDD", "in"), ("VSS", "in")] + [(f"LA_{i}", "in") for i in range(9)] +
            [(f"LB_{i}", "in") for i in range(5)])
DEC_RIGHT = ([(f"ROWSEL_{r}", "out") for r in range(ROWS)] + [(f"GSEL_{g}", "out") for g in range(GROUPS)] +
             [(f"BITSEL_{b}", "out") for b in range(BITS)] + [("BVALID", "out")])
DEC_PINS = (DEC_LEFT, DEC_RIGHT)


def bits_of(value: int, names: list[str]) -> list[str]:
    """The polarity-coded inputs of a one-hot decode: name if the bit is 1, its inverse otherwise."""
    return [n if (value >> i) & 1 else n + "B" for i, n in enumerate(names)]


def gen_decode() -> tuple[str, str]:
    c = header("compact_decode") + [
        "The decoders of the compact macro (issue #932), from the latched address:",
        "row = LA[8:3] (6 -> 64, two 3-bit predecodes and 64 NOR2), column group =",
        "LA[2:0] (3 -> 8), bit = LB[4:0] (5 -> 22; 22 to 31 select none), and",
        "BVALID, low for LB = 22 to 31 so compact_control does",
        "not accept that program request (organization record section 2.6 and",
        "section 4.2). The predecodes carry the inverse of every bit, so each",
        "output is one gate behind its predecode.",
    ]
    s = Sch(c, flip_right_labels=True)
    for i, n in enumerate([f"LA_{k}" for k in range(9)] + [f"LB_{k}" for k in range(5)]):
        cell(s, "cm_inv", f"Xi_{n}", 300, -200 * i, VDD="VDD", VSS="VSS", A=n, Z=n + "B")
    la = [f"LA_{k}" for k in range(9)]
    for i in range(8):
        b3 = bits_of(i, la[6:9])       # A[8:6]
        b0 = bits_of(i, la[3:6])       # A[5:3]
        cell(s, "cm_nand3", f"Xn_p3_{i}", 700, -200 * i, VDD="VDD", VSS="VSS", A=b3[0], B=b3[1], C=b3[2],
             Z=f"P3B_{i}")
        cell(s, "cm_nand3", f"Xn_p0_{i}", 900, -200 * i, VDD="VDD", VSS="VSS", A=b0[0], B=b0[1], C=b0[2],
             Z=f"P0B_{i}")
    for r in range(ROWS):
        cell(s, "cm_nor2", f"Xn_row_{r}", 1300, -100 * r, VDD="VDD", VSS="VSS", A=f"P3B_{r >> 3}",
             B=f"P0B_{r & 7}", Z=f"ROWSEL_{r}")
    for g in range(GROUPS):
        b = bits_of(g, la[0:3])
        cell(s, "cm_nand3", f"Xn_g_{g}", 1700, -200 * g, VDD="VDD", VSS="VSS", A=b[0], B=b[1], C=b[2],
             Z=f"GSELB_{g}")
        cell(s, "cm_inv", f"Xi_g_{g}", 1900, -200 * g, VDD="VDD", VSS="VSS", A=f"GSELB_{g}", Z=f"GSEL_{g}")
    lb = [f"LB_{k}" for k in range(5)]
    for j in range(8):
        b = bits_of(j, lb[0:3])
        cell(s, "cm_nand3", f"Xn_pb_{j}", 2300, -200 * j, VDD="VDD", VSS="VSS", A=b[0], B=b[1], C=b[2],
             Z=f"PB_{j}")
    for i in range(4):
        b = bits_of(i, lb[3:5])
        cell(s, "cm_nand2", f"Xn_ph_{i}", 2500, -200 * i, VDD="VDD", VSS="VSS", A=b[0], B=b[1], Z=f"PH_{i}")
    for b_ in range(BITS):
        cell(s, "cm_nor2", f"Xn_bit_{b_}", 2800, -100 * b_, VDD="VDD", VSS="VSS", A=f"PH_{b_ >> 3}",
             B=f"PB_{b_ & 7}", Z=f"BITSEL_{b_}")
    cell(s, "cm_nand2", "Xn_bv1", 2800, -2600, VDD="VDD", VSS="VSS", A="LB_2", B="LB_1", Z="BV1")
    cell(s, "cm_nand2", "Xn_bv2", 3000, -2600, VDD="VDD", VSS="VSS", A="LB_3B", B="BV1", Z="BV2")
    cell(s, "cm_nand2", "Xn_bv3", 3200, -2600, VDD="VDD", VSS="VSS", A="LB_4", B="BV2", Z="BVALID")
    for i, (k, n) in enumerate((("ipin", n) for n, _ in DEC_LEFT)):
        s.port(k, n, -100, 1400 + 40 * i)
    for i, (k, n) in enumerate((("opin", n) for n, _ in DEC_RIGHT)):
        s.port(k, n, 3600, 1400 + 40 * i)
    s.text("Decode: row 6->64, column group 3->8, bit 5->22 and BVALID from the latched address", 0, 1400 + 40 * len(DEC_RIGHT) + 200, 0.5)
    sym = sym_text(*DEC_PINS, fmt="@name @pinlist @symname", template="name=x1", comment=c,
                   label="decode", width=400, pitch=20)
    return s.render(), sym


CAS_PINS = ([("VDD", "in"), ("VSS", "in"), ("VPP", "in")], [("CAS", "out")])


def gen_cas() -> tuple[str, str]:
    c = header("compact_cas") + [
        "The VPP bleeder and the CAS divider (issue #932; the bias record's",
        "'Disconnected VPP and CAS'). One string of four 300 sections discharges",
        "the pin; its middle tap CAS, about VPP/2, biases all 512 cascode gates and",
        "draws no DC gate current. The capacitive divider, 30 pF from VPP to CAS",
        "and 10 pF from CAS to VSS, lets CAS follow the rail edges: the string alone",
        "cannot charge 512 cascode gates and MID wells during a ramp.",
        "",
        "The capacitors are the PDK's 2 fF/um^2 MIM, cap_mim_2f0_m4m5_noshield,",
        "two units of 7,500 and one of 5,000 um^2. The model file states that device usable up to",
        "6 V across it; sim/compact-macro-periphery reports the voltage each sees.",
        "Extracted values and the parasitic capacitances beside them are #931's.",
    ]
    s = Sch(c, flip_right_labels=True)
    chain(s, "Rrail", ["VPP", "R1", "CAS", "R3", "VSS"], RAIL_L, 400, 0, "VDD")
    s.cap(MIM_SYM, "Ccastop0", 400, -400, *C_CAS_TOP, "VPP", "CAS", model=MIM)
    s.cap(MIM_SYM, "Ccastop1", 550, -400, *C_CAS_TOP, "VPP", "CAS", model=MIM)
    s.cap(MIM_SYM, "Ccasbot", 700, -400, *C_CAS_BOT, "CAS", "VSS", model=MIM)
    for i, (k, n) in enumerate((("ipin", "VDD"), ("ipin", "VSS"), ("ipin", "VPP"))):
        s.port(k, n, -100, 300 + 40 * i)
    s.port("opin", "CAS", 1800, 300)
    s.text("VPP bleeder (4 x 300 squares) with the CAS tap and its 30 pF / 10 pF MIM divider", 0, 600, 0.5)
    sym = sym_text(*CAS_PINS, fmt="@name @pinlist @symname", template="name=x1", comment=c,
                   label="bleeder and CAS divider", width=300)
    return s.render(), sym


CTL_LEFT = ([("VDD", "in"), ("VSS", "in"), ("PROG", "in"), ("RD", "in")] +
            [(f"A_{i}", "in") for i in range(9)] + [(f"B_{i}", "in") for i in range(5)] +
            [("RDY", "in"), ("BVALID", "in")] + [(f"DO_{i}", "in") for i in range(BITS)] + [("SELLO_N", "in")])
CTL_RIGHT = ([(f"LA_{i}", "out") for i in range(9)] + [(f"LB_{i}", "out") for i in range(5)] +
             [("PSEL", "out"), ("PREL", "out"), ("RDG", "out"), ("RPOR", "out"), ("PINH", "out"),
              ("BUSY", "out")] + [(f"DOUT_{i}", "out") for i in range(BITS)])
CTL_PINS = (CTL_LEFT, CTL_RIGHT)


def gen_control() -> tuple[str, str]:
    c = header("compact_control") + [
        "The control of the compact macro (issue #932): the protocol of the",
        "organization record section 4 with no clock and no reset port.",
        "",
        "Requests. Each strobe's rising edge is a pulse of forty inverter delays",
        "(EDGE_*). The pulse makes the address, B and the two ignore flags (BUSY or",
        "the other strobe) transparent in the latches, and sets PEND_*, a state bit",
        "that stays set for eighty delays more. While PEND_* is set, and once the",
        "latch window has closed, the request is",
        "accepted if its latched ignore flag is low and, for PROG, BVALID from the",
        "latched B is high: PACT or RACT sets and BUSY = PACT or RACT rises within",
        "t_BRY. A strobe held high gives one pulse only, so it starts nothing when",
        "BUSY falls. An ignore flag sees the other strobe as it is and as it was one",
        "latch window earlier. The address and B latches are held shut while BUSY is high, so",
        "an ignored edge cannot move the running operation's address.",
        "Two edges inside one latch window latch both ignore flags and",
        "neither is accepted; the second of two edges farther apart sees the first",
        "strobe high. The latch window is t_SK and the sampling instant t_H.",
        "",
        "Program sequence, PSEL and PREL. PREL = PACT and not RACT and not REL1:",
        "the plate clamp of the addressed word is released and the inhibit networks",
        "of its 21 other columns are on. PSEL = PROG and PREL_D and not ENDED, PREL_D being PREL delayed by",
        "300 ns of poly and MIM: the word select follows, through its slew-limited",
        "stage, only while PROG is high. The cell is biased only while PROG is high",
        "and the bias is over before BUSY falls. ENDED sets at PROG's first fall",
        "in the operation, so a later PROG edge cannot bias the word again.",
        "",
        "Release. When ENDED and SELLO_N (pulled up here) says every word select is low, REL1",
        "sets: PREL falls, so the plate is clamped and the bit lines return to idle",
        "after the word line is cleared (CLEAR follows RPOR). REL1 through 3.6 us of",
        "poly and MIM resets PACT, and BUSY falls: t_REL. The delays are RC, not",
        "gate counts, so they hold over PVT; the release one is discharged when REL1",
        "falls, so PACT can be set again at once.",
        "",
        "Read. RDG is RACT buffered: it reaches the sense bank and the isolation",
        "switches only inside an accepted read, so a read path is enabled only while",
        "no plate is released (PREL requires not RACT). RDY from the sense bank,",
        "whose edge is slow (TRD falls at I_ref into CT), makes the DOUT latches",
        "transparent; 300 ns of RC after it RACT resets, BUSY falls and RDG",
        "releases the switches. The RC is discharged as soon as RDY falls, so the",
        "next request is not held off. DOUT then holds the word until the",
        "next read completes; a program pulse never opens the DOUT latches. A",
        "second latch stage passes the word to DOUT only when the operation ends,",
        "and the BUSY pin falls 40 inverter delays after that.",
        "",
        "Power-up. Every state bit (PACT, RACT, PEND_P, PEND_R, REL1) is a cm_bit:",
        "its capacitor node is discharged at power-up, so all are reset with both",
        "strobes low and BUSY is low without a reset.",
    ]
    s = Sch(c, flip_right_labels=True)
    pl = Placer(dx=400, dy=600, columns=8)

    def inv(tag, a, z):
        cell(s, "cm_inv", f"Xi_{tag}", *pl.slot(), VDD="VDD", VSS="VSS", A=a, Z=z)

    def delay(tag, a, z, n):
        for i in range(n):
            inv(f"{tag}{i}", a if i == 0 else f"{tag}_d{i - 1}", z if i == n - 1 else f"{tag}_d{i}")

    def rc(tag, a, z, r, c_, fast_down=False):
        """A rising edge of `a` delayed by r x c_, through a buffer. `fast_down`: the capacitor
        is discharged by an NMOS gated on the inverted input, so the output falls with `a`."""
        inv(f"{tag}_in", a, f"{tag}_ib")
        x, y = pl.slot()
        s.res(RES, f"R{tag}", x, y, "1u", r, a, f"{tag}_rc", "VSS")
        pl.n -= 1
        x, y = pl.slot()
        s.cap(MIM_SYM, f"C{tag}", x, y + 300, *c_, f"{tag}_rc", "VSS", model=MIM)
        if fast_down:
            s.mos("nfet_06v0", f"M{tag}_dis", x + 300, y, W_N, L_N, f"{tag}_rc", f"{tag}_ib", "VSS", "VSS")
        inv(f"{tag}_m", f"{tag}_rc", f"{tag}_mb")
        inv(f"{tag}_o", f"{tag}_mb", z)

    def or2(tag, a, b, z):
        cell(s, "cm_nor2", f"Xn_{tag}", *pl.slot(), VDD="VDD", VSS="VSS", A=a, B=b, Z=z + "N")
        inv(tag, z + "N", z)

    def bit(tag, **nets):
        cell(s, "cm_bit", f"Xbit_{tag}", *pl.slot(), VDD="VDD", VSS="VSS", **nets)

    # Edge pulses.
    delay("pdp", "PROG", "PROG_D", EDGE_STAGES)
    delay("pdr", "RD", "RD_D", EDGE_STAGES)
    inv("progb", "PROG", "PROGB")
    inv("rdb", "RD", "RDB")
    cell(s, "cm_nor2", "Xn_edgep", *pl.slot(), VDD="VDD", VSS="VSS", A="PROGB", B="PROG_D", Z="EDGE_P")
    cell(s, "cm_nor2", "Xn_edger", *pl.slot(), VDD="VDD", VSS="VSS", A="RDB", B="RD_D", Z="EDGE_R")
    # The latch window and the pending bits.
    cell(s, "cm_nor2", "Xn_enlb", *pl.slot(), VDD="VDD", VSS="VSS", A="EDGE_P", B="EDGE_R", Z="ENLB")
    inv("enl", "ENLB", "ENL")
    delay("pendp", "PEND_P", "PEND_P_D", PEND_STAGES)
    delay("pendr", "PEND_R", "PEND_R_D", PEND_STAGES)
    bit("pendp", SET="EDGE_P", RST="PEND_P_D", Q="PEND_P")
    bit("pendr", SET="EDGE_R", RST="PEND_R_D", Q="PEND_R")
    cell(s, "cm_nor2", "Xn_aen", *pl.slot(), VDD="VDD", VSS="VSS", A="ENLB", B="BUSY_I", Z="AEN")
    inv("aenb", "AEN", "AENB")
    # The latches: address, B and the ignore flags, then DOUT.
    # The other strobe now, or one edge-pulse width ago: the latches close that long after
    # the request edge, so a strobe that was high at the edge and fell since is still seen.
    or2("seenr", "RD", "RD_D", "SEEN_R")
    or2("seenp", "PROG", "PROG_D", "SEEN_P")
    # BUSY as it was at the request edge: this latch follows the pin between windows and shuts
    # as one opens, so BUSY falling inside the window does not make the edge eligible.
    cell(s, "cm_dlat", "Xlat_BUSY", *pl.slot(), VDD="VDD", VSS="VSS", D="BUSY", EN="ENLB", ENB="ENL", Q="LBUSY")
    or2("ignp", "LBUSY", "SEEN_R", "IGN_P")
    or2("ignr", "LBUSY", "SEEN_P", "IGN_R")
    for i, n in enumerate([f"A_{k}" for k in range(9)] + [f"B_{k}" for k in range(5)] + ["IGN_P", "IGN_R"]):
        out = {"IGN_P": "LIGN_P", "IGN_R": "LIGN_R"}.get(n, "L" + n)
        # The address and B latches stay shut while an operation runs, so an ignored edge
        # cannot move the decoder; the ignore flags still follow every edge.
        en, enb = ("ENL", "ENLB") if n.startswith("IGN") else ("AEN", "AENB")
        cell(s, "cm_dlat", f"Xlat_{n}", *pl.slot(), VDD="VDD", VSS="VSS", D=n, EN=en, ENB=enb, Q=out)
    inv("lignpb", "LIGN_P", "LIGN_PB")
    inv("lignrb", "LIGN_R", "LIGN_RB")
    # Acceptance, only once the latch window has closed: the flags and BVALID have settled.
    cell(s, "cm_nand3", "Xn_accp", *pl.slot(), VDD="VDD", VSS="VSS", A="PEND_P", B="LIGN_PB", C="BVALID",
         Z="ACC_PB")
    cell(s, "cm_nor2", "Xn_gatep", *pl.slot(), VDD="VDD", VSS="VSS", A="ACC_PB", B="ENL", Z="ACC_P")
    cell(s, "cm_nand2", "Xn_accr", *pl.slot(), VDD="VDD", VSS="VSS", A="PEND_R", B="LIGN_RB", Z="ACC_RB")
    cell(s, "cm_nor2", "Xn_gater", *pl.slot(), VDD="VDD", VSS="VSS", A="ACC_RB", B="ENL", Z="ACC_R")
    rc("d3", "REL1", "REL3", D3_R, D3_C, fast_down=True)
    bit("pact", SET="ACC_P", RST="REL3", Q="PACT")
    rc("d2", "RDY", "RDY_D", D2_R, D2_C, fast_down=True)
    bit("ract", SET="ACC_R", RST="RDY_D", Q="RACT")
    # BUSY and the program phases.
    or2("busy", "PACT", "RACT", "BUSY_I")
    inv("busy1", "BUSY_I", "BUSY_B")
    # The BUSY pin falls BUSY_STAGES inverters after the operation ends, so the DOUT output
    # latches have passed the new word on by then.
    inv("busy2", "BUSY_B", "BUSY_N")
    delay("busyd", "BUSY_N", "BUSY_D", BUSY_STAGES)
    or2("busyo", "BUSY_N", "BUSY_D", "BUSY")
    inv("ractb", "RACT", "RACTB")
    cell(s, "cm_nand2", "Xn_pb", *pl.slot(), VDD="VDD", VSS="VSS", A="PACT", B="RACTB", Z="PBB")
    inv("pb", "PBB", "PB")
    cell(s, "cm_nand2", "Xn_prel", *pl.slot(), VDD="VDD", VSS="VSS", A="PB", B="REL1B", Z="PRELB")
    inv("prel", "PRELB", "PREL")
    inv("rel1b", "REL1", "REL1B")
    rc("d1", "PREL", "PREL_D", D1_R, D1_C)
    inv("sello", "SELLO_N", "SELLO_B")
    inv("sello2", "SELLO_B", "SEL_LO")
    # The accepted pulse ends at PROG's first fall: no later edge can select the word again.
    cell(s, "cm_nor2", "Xn_end", *pl.slot(), VDD="VDD", VSS="VSS", A="PROG", B="PACTB", Z="END_S")
    bit("end", SET="END_S", RST="PACTB", Q="ENDED")
    inv("endb", "ENDED", "ENDEDB")
    cell(s, "cm_nand3", "Xn_rel1", *pl.slot(), VDD="VDD", VSS="VSS", A="PREL_D", B="ENDED", C="SEL_LO",
         Z="REL1_N")
    inv("rel1", "REL1_N", "REL1_S")
    inv("pactb", "PACT", "PACTB")
    bit("rel1", SET="REL1_S", RST="PACTB", Q="REL1")
    cell(s, "cm_nand3", "Xn_psel", *pl.slot(), VDD="VDD", VSS="VSS", A="PROG", B="PREL_D", C="ENDEDB",
         Z="PSELB")
    inv("psel", "PSELB", "PSEL")
    or2("rpor", "RACT", "PSEL", "RPOR")
    inv("pinh", "PREL", "PINHB")
    inv("pinh2", "PINHB", "PINH")
    inv("rdg1", "RACT", "RDG_B")
    inv("rdg2", "RDG_B", "RDG")
    x, y = pl.slot()
    s.res(RES, "Rsello", x, y, "1u", SELLO_R, "VDD", "SELLO_N", "VSS")
    # The DOUT hold latches.
    cell(s, "cm_nand2", "Xn_den", *pl.slot(), VDD="VDD", VSS="VSS", A="RACT", B="RDY", Z="DENB")
    inv("den", "DENB", "DEN")
    for b in range(BITS):
        cell(s, "cm_dlat", f"Xdl_{b}", *pl.slot(), VDD="VDD", VSS="VSS", D=f"DO_{b}", EN="DEN", ENB="DENB",
             Q=f"DHOLD_{b}")
        # The output stage passes the captured word on only once the operation has ended.
        cell(s, "cm_dlat", f"Xdo_{b}", *pl.slot(), VDD="VDD", VSS="VSS", D=f"DHOLD_{b}", EN="BUSY_B",
             ENB="BUSY_I", Q=f"DOUT_{b}")
    for i, (n, d) in enumerate(CTL_LEFT):
        s.port({"in": "ipin", "iopin": "iopin"}[d], n, -200, 8000 + 40 * i)
    for i, (k, n) in enumerate((("opin", n) for n, _ in CTL_RIGHT)):
        s.port(k, n, 8000, 8000 + 40 * i)
    sym = sym_text(*CTL_PINS, fmt="@name @pinlist @symname", template="name=x1", comment=c,
                   label="control", width=400)
    return s.render(), sym


PER_LEFT = ([("VDD", "in"), ("VSS", "in"), ("VPP", "in")] + [(f"A_{i}", "in") for i in range(9)] +
            [(f"B_{i}", "in") for i in range(5)] + [("PROG", "in"), ("RD", "in")])
PER_RIGHT = ([("BUSY", "out")] + [(f"DOUT_{i}", "out") for i in range(BITS)] +
             [(f"WL_{r}_{g}", "inout") for r in range(ROWS) for g in range(GROUPS)] +
             [(f"PL_{r}_{g}", "inout") for r in range(ROWS) for g in range(GROUPS)] +
             [(f"BL_{c}", "inout") for c in range(COLS)] + [("VB", "in")])
PER_PINS = (PER_LEFT, PER_RIGHT)


def word_nets(row: int, group: int) -> tuple[str, str]:
    return f"WL_{row}_{group}", f"PL_{row}_{group}"


def gen_periphery() -> tuple[str, str]:
    c = header("compact_periphery") + [
        "The periphery of the compact macro (issue #932): everything but the cell",
        "array. 128 row pre-drivers (64 rows, one per block of 88 columns), 512",
        "final WL/PL drivers (four per row per block), 176 bit line drivers, the",
        "decoders, the control, the VPP bleeder and CAS divider, and the sense bank",
        "of #928 (compact_sense). The array (#929) attaches to the WL, PL, BL and VB",
        "ports; the macro top, compact_macro, wires the two.",
        "",
        "Address (organization record section 2.6): word = A[8:0], row = A[8:3],",
        "column group = A[2:0]; block 0 holds groups 0 to 3, block 1 groups 4 to",
        "7; bit = B[4:0], column = 22 x group + bit. Pre-driver Xpd_<row>_<block>",
        "drives the four words Xwd_<row>_<group> of its row in its block; bit line",
        "driver Xbl_<col> takes GSEL of its column group and BITSEL of its bit.",
        "Every word has its own plate line: no two words share one.",
        "",
        "Supplies VDD (3.0 to 3.6 V), VSS and VPP. Logic pins A, B, PROG, RD,",
        "BUSY and DOUT are VDD-referenced. No clock, reset, IREF, VCLAMP or test",
        "pin.",
    ]
    s = Sch(c, flip_right_labels=True)
    ctl = sym_pin_offsets(*CTL_PINS, width=400)
    s.inst("compact_control.sym", 0, 0, "name=Xctl")
    ctl_nets = {"VDD": "VDD", "VSS": "VSS", "PROG": "PROG", "RD": "RD", "RDY": "RDY", "SELLO_N": "SELLO_N",
                "BUSY": "BUSY", "BVALID": "BVALID"}
    for i in range(9):
        ctl_nets[f"A_{i}"] = f"A_{i}"
        ctl_nets[f"LA_{i}"] = f"LA_{i}"
    for i in range(5):
        ctl_nets[f"B_{i}"] = f"B_{i}"
        ctl_nets[f"LB_{i}"] = f"LB_{i}"
    for i in range(BITS):
        ctl_nets[f"DO_{i}"] = f"DO_{i}"
        ctl_nets[f"DOUT_{i}"] = f"DOUT_{i}"
    for n in ("PSEL", "PREL", "RDG", "RPOR", "PINH"):
        ctl_nets[n] = n
    for pin, net in ctl_nets.items():
        dx, dy = ctl[pin]
        s.lab(net, dx, dy, flip=dx > 0)
    dec = sym_pin_offsets(*DEC_PINS, width=400)
    s.inst("compact_decode.sym", 2000, 0, "name=Xdec")
    dec_nets = {"VDD": "VDD", "VSS": "VSS", "BVALID": "BVALID"}  # BVALID: decode -> control
    for i in range(9):
        dec_nets[f"LA_{i}"] = f"LA_{i}"
    for i in range(5):
        dec_nets[f"LB_{i}"] = f"LB_{i}"
    for r in range(ROWS):
        dec_nets[f"ROWSEL_{r}"] = f"ROWSEL_{r}"
    for g in range(GROUPS):
        dec_nets[f"GSEL_{g}"] = f"GSEL_{g}"
    for b in range(BITS):
        dec_nets[f"BITSEL_{b}"] = f"BITSEL_{b}"
    for pin, net in dec_nets.items():
        dx, dy = dec[pin]
        s.lab(net, 2000 + dx, dy, flip=dx > 0)
    cas = sym_pin_offsets(*CAS_PINS, width=300)
    s.inst("compact_cas.sym", 5000, 0, "name=Xcas")
    for pin, net in (("VDD", "VDD"), ("VSS", "VSS"), ("VPP", "VPP"), ("CAS", "CAS")):
        dx, dy = cas[pin]
        s.lab(net, 5000 + dx, dy, flip=dx > 0)
    pd = sym_pin_offsets(*PD_PINS, width=300)
    wd = sym_pin_offsets(*WD_PINS, width=300)
    for r in range(ROWS):
        for b in range(BLOCKS):
            x = 0 + 3000 * b
            y = 3000 + 2000 * r
            s.inst("compact_predecoder.sym", x, y, f"name=Xpd_{r}_{b}")
            nets = {"VDD": "VDD", "VSS": "VSS", "ROWSEL": f"ROWSEL_{r}", "PSEL": "PSEL", "PREL": "PREL",
                    "RACT": "RDG", "RPOR": "RPOR", "SELLO_N": "SELLO_N"}
            for i in range(GROUPS_PER_BLOCK):
                nets[f"GSEL_{i}"] = f"GSEL_{GROUPS_PER_BLOCK * b + i}"
            for pin, net in nets.items():
                dx, dy = pd[pin]
                s.lab(net, x + dx, y + dy, flip=dx > 0)
            for i in range(GROUPS_PER_BLOCK):
                g = GROUPS_PER_BLOCK * b + i
                wl, pl = word_nets(r, g)
                xw, yw = x + 1000, y + 300 * i
                s.inst("compact_word_driver.sym", xw, yw, f"name=Xwd_{r}_{g}")
                for pin, net in (("VDD", "VDD"), ("VSS", "VSS"), ("VPP", "VPP"), ("CAS", "CAS"),
                                 ("SEL", f"SEL_{r}_{b}_{i}"), ("RSELB", f"RSELB_{r}_{b}_{i}"),
                                 ("CLAMP", f"CLAMP_{r}_{b}_{i}"), ("CLEAR", f"CLEAR_{r}_{b}_{i}"),
                                 ("WL", wl), ("PL", pl)):
                    dx, dy = wd[pin]
                    s.lab(net, xw + dx, yw + dy, flip=dx > 0)
                for pin in ("SEL", "RSELB", "CLAMP", "CLEAR"):
                    dx, dy = pd[f"{pin}_{i}"]
                    s.lab(f"{pin}_{r}_{b}_{i}", x + dx, y + dy, flip=dx > 0)
    bl = sym_pin_offsets(*BL_PINS, width=240)
    sense_pins = ([("VDD", "VDD"), ("VSS", "VSS"), ("RD", "RDG")] +
                  [(f"SIN_{b}", f"SIN_{b}") for b in range(BITS)] +
                  [(f"DO_{b}", f"DO_{b}") for b in range(BITS)] + [("RDY", "RDY")])
    sense = sym_pin_offsets([(f"SIN_{b}", "inout") for b in range(BITS)] +
                            [("VDD", "in"), ("VSS", "in"), ("RD", "in")],
                            [(f"DO_{b}", "out") for b in range(BITS)] + [("RDY", "out")], width=400)
    s.inst("compact_sense.sym", 0, 150000, "name=Xsense")
    for pin, net in sense_pins:
        dx, dy = sense[pin]
        s.lab(net, dx, 150000 + dy, flip=dx > 0)
    for c_ in range(COLS):
        x = 10000 + 200 * (c_ % 44)
        y = 1000 + 4000 * (c_ // 44)
        s.inst("compact_bl_driver.sym", x, y, f"name=Xbl_{c_}")
        for pin, net in (("VDD", "VDD"), ("VSS", "VSS"), ("GSEL", f"GSEL_{c_ // WORD}"),
                         ("BITSEL", f"BITSEL_{c_ % WORD}"), ("RDG", "RDG"), ("PINH", "PINH"),
                         ("BL", f"BL_{c_}"), ("SIN", f"SIN_{c_ % WORD}")):
            dx, dy = bl[pin]
            s.lab(net, x + dx, y + dy, flip=dx > 0)
    for i, (k, n) in enumerate((("ipin", n) for n, _ in PER_LEFT)):
        s.port(k, n, -1000, 200000 + 40 * i)
    for i, (k, n) in enumerate([("opin", n) for n, _ in PER_RIGHT if n != "VB"] + [("ipin", "VB")]):
        s.port(k, n, -600, 200000 + 40 * i)
    s.text("Periphery: control, decode, CAS, 128 pre-drivers, 512 word drivers, 176 bit line drivers, sense bank", -1000, 200000 + 40 * len(PER_RIGHT) + 400, 0.8)
    sym = sym_text(*PER_PINS, fmt="@name @pinlist @symname", template="name=x1", comment=c,
                   label="compact periphery", width=400, pitch=20)
    return s.render(), sym


MAC_LEFT = ([("VDD", "in"), ("VSS", "in"), ("VPP", "in")] + [(f"A_{i}", "in") for i in range(9)] +
            [(f"B_{i}", "in") for i in range(5)] + [("PROG", "in"), ("RD", "in")])
MAC_RIGHT = [("BUSY", "out")] + [(f"DOUT_{i}", "out") for i in range(BITS)]
MAC_PINS = (MAC_LEFT, MAC_RIGHT)


def gen_macro() -> tuple[str, str]:
    c = header("compact_macro") + [
        "The compact antifuse macro, pad-free (issue #932): the periphery and the",
        "cell array of the 512 x 22 compact macro. Ports are exactly those of the",
        "organization record section 3: VDD, VSS, VPP, A[8:0], B[4:0], PROG, RD,",
        "BUSY and DOUT[21:0]. No clock, reset, IREF, VCLAMP, test pin or pad.",
        "",
        "Word (row, group) is A[8:3] and A[2:0]; bit is B[4:0]; column = 22 x group",
        "+ bit. The array (#929) attaches word line and plate line to the word's",
        "driver and every bit line to its column's driver; the array's bulk VB is",
        "tied to VSS. The periphery carries the sense bank (#928) and the program path and",
        "control of this issue.",
    ]
    s = Sch(c, flip_right_labels=True)
    per = sym_pin_offsets(*PER_PINS, width=400)
    arr_left = [p for r in range(ROWS) for g in range(GROUPS)
                for p in ((f"WL_{r}_{g}", "in"), (f"PL_{r}_{g}", "inout"))]
    arr_right = [(f"BL_{c}", "inout") for c in range(COLS)] + [("VB", "in")]
    arr = sym_pin_offsets(arr_left, arr_right, width=400)
    s.inst("compact_periphery.sym", 0, 0, "name=Xper")
    s.inst("compact_array.sym", 2000, 0, "name=Xarr")
    for i, (n, _) in enumerate(PER_LEFT):
        dx, dy = per[n]
        s.lab(n, dx, dy, flip=dx > 0)
    for n, _ in MAC_RIGHT:
        dx, dy = per[n]
        s.lab(n, dx, dy, flip=dx > 0)
    for r in range(ROWS):
        for g in range(GROUPS):
            for n in word_nets(r, g):
                dx, dy = per[n]
                s.lab(n, dx, dy, flip=dx > 0)
                dx, dy = arr[n]
                s.lab(n, 2000 + dx, dy, flip=dx > 0)
    for c_ in range(COLS):
        n = f"BL_{c_}"
        dx, dy = per[n]
        s.lab(n, dx, dy, flip=dx > 0)
        dx, dy = arr[n]
        s.lab(n, 2000 + dx, dy, flip=dx > 0)
    # The array bulk is VSS in every operating mode (bias record).
    dx, dy = per["VB"]
    s.lab("VSS", dx, dy, flip=dx > 0)
    dx, dy = arr["VB"]
    s.lab("VSS", 2000 + dx, dy, flip=dx > 0)
    for i, (k, n) in enumerate((("ipin", n) for n, _ in MAC_LEFT)):
        s.port(k, n, -1000, 1400 + 40 * i)
    for i, (k, n) in enumerate((("opin", n) for n, _ in MAC_RIGHT)):
        s.port(k, n, -400, 1400 + 40 * i)
    s.text("compact_macro: compact_periphery + compact_array. Ports: VDD VSS VPP A[8:0] B[4:0] PROG RD BUSY DOUT[21:0]", -1000, 2600, 0.8)
    sym = sym_text(*MAC_PINS, fmt="@name @pinlist @symname", template="name=x1", comment=c,
                   label="compact macro", width=400)
    return s.render(), sym


def gen_driver() -> str:
    c = header("compact_periphery_library") + [
        "Netlist driver for the compact-macro periphery and top (issue #932). Not a circuit.",
        "",
        "As compact_library.sch: split_files writes one netlist per subcircuit the",
        "driver reaches, so netlisting this driver produces compact_macro.spice,",
        "compact_periphery.spice and the blocks and cells under design/netlists/.",
        "Its own top-level netlist is discarded.",
    ]
    s = Sch(c)
    s.inst("compact_macro.sym", 300, 300, "name=X1")
    s.text("Netlist driver - not a circuit. See the header comment in this file.", 160, 120, 0.5)
    return s.render()


def all_outputs() -> dict[Path, str]:
    out: dict[Path, str] = gen_logic()
    for name, gen in (("compact_word_driver", gen_word_driver), ("compact_bl_driver", gen_bl_driver),
                      ("compact_predecoder", gen_predecoder), ("compact_decode", gen_decode),
                      ("compact_cas", gen_cas), ("compact_control", gen_control),
                      ("compact_periphery", gen_periphery), ("compact_macro", gen_macro)):
        sch, sym = gen()
        out[HERE / f"{name}.sch"] = sch
        out[HERE / f"{name}.sym"] = sym
    out[HERE / "compact_periphery_library.sch"] = gen_driver()
    return out


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--check", action="store_true", help="diff against the committed sources; write nothing")
    args = ap.parse_args()
    return write_or_check(all_outputs(), DESIGN_DIR.parent, args.check,
                          "design/compact_macro/gen_compact_periphery.py")


if __name__ == "__main__":
    raise SystemExit(main())
