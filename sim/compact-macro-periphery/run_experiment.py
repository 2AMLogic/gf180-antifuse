"""Compact macro periphery and top. Generate, measure and grade the #932 grid.

The bench wires the blocks netlisted from ``design/compact_macro/`` (the
committed control, decode, CAS divider, two row pre-drivers, two final word
drivers, three bit line drivers and the #928 sense bank) to the #925 bench's
reduced array, drives the macro's pins with the organization record's protocol
(proposed, not ratified) and asks:

- which requests are accepted and which ignored, whether ``B`` = 22 to 31 is
  refused, whether a program pulse leaves ``DOUT`` alone, and whether the array
  is ever program-biased while a read path is enabled;
- ``t_RD`` including the first read from powered idle, ``t_BRY``, ``t_REL``, the
  latch window that is ``t_SU``, ``t_H`` and ``t_SK``, against the provisional
  values of organization record section 4.4;
- whether a programmed word reads back after the pulse, with ``VPP`` at 0 V and
  with ``VPP`` floating;
- the word-select edge the committed slew stage produces, and the last feed
  resistor's margin at that edge;
- whether every program-path, periphery and sense device stays inside the bias
  record's screens, and the voltage on the CAS capacitors.

The 509 unselected word drivers are a current copy of one unselected driver and
the 172 other bit line networks are four real ones: the deck has about
1,500 devices where the macro has 30,000, so a corner runs in minutes. The
committed top's connectivity is design/compact_macro/check_periphery.py's, not
this bench's. A forced filament stands for breakdown: that shows connectivity
and control, not yield. Multi-corner grids go to the batch fleet through
``klt sim``.
"""

import argparse
import json
import math
import os
import re
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
from harness import corners, deck_runner, klt, pdk, report  # noqa: E402
from harness.modload import load_module

read = load_module(HERE.parent / "compact-macro-read" / "run_experiment.py", "compact_read")
bench = read.bench
REPO_ROOT = HERE.parents[1]
NETLIST_DIR = REPO_ROOT / "design" / "netlists"
#: The committed netlists the deck includes, copied beside each deck.
NETLISTS = ("compact_control", "compact_decode", "compact_cas", "compact_predecoder", "compact_word_driver",
            "compact_bl_driver", "cm_inv", "cm_nand2", "cm_nand3", "cm_nor2", "cm_nor4", "cm_tg", "cm_dlat",
            "cm_bit", "cm_winv", "cm_slew", "cm_tgw", "compact_sense_slice", "compact_sense_reference", "compact_sense")
CTL, DEC, CAS, PD, WD, BL, BANK = ("compact_control", "compact_decode", "compact_cas", "compact_predecoder",
                                  "compact_word_driver", "compact_bl_driver", "compact_sense")
ROWS, GROUPS, BITS = 64, 8, 22
#: The programmed word: row 0x15, column group 5 (block 1, its second group), bit 5.
R_SEL, G_SEL, B_SEL = 0x15, 5, 5
A_PROG = R_SEL * GROUPS + G_SEL
#: An intact word on the next row and in block 0, so nothing of it is ever selected.
R_OFF, G_OFF = (R_SEL + 1) % ROWS, 2
A_INTACT = R_OFF * GROUPS + G_OFF
B_OTHER = 7                                   # an inhibited column of the selected word
GRID_TEMPS_C = bench.GRID_TEMPS_C
#: The corners.py grid, with the supplies zipped: both rails at each end and the middle.
SUPPLIES = ((3.0, 8.09), (3.0, 8.75), (3.6, 8.09), (3.6, 8.75), (3.3, 8.5))
RF_TAIL = read.RF_TAIL                        # the 3.75 sigma filament the pulse forms
C_BL_F = read.C_BL_F
C_PL_F = 100e-15                              # the parent's plate line capacitance per word
EDGE_V = 1.5
T_RD_LIMIT, T_BRY_LIMIT, T_REL_LIMIT = 15e-6, 1e-6, 5e-6   # organization record section 4.4
T_DOUT_LEAD = 50e-9                           # DOUT may lead BUSY's fall by this much at most
T_SU_PROV, T_H_PROV = 100e-9, 20e-9           # organization record section 4.4, provisional
HIGH_V = 2.0
#: Before breakdown: the returned line's ceiling in V, and as fractions of VDD the inhibited
#: line's floor and how far its cell's oxide bias sits under the addressed cell's.
RETURN_MAX_V, INHIBIT_MIN, INHIBIT_RELIEF = 0.3, 0.5, 0.25
#: Ceilings on the protocol's own readings, in V: a breach is a failed check, not device overstress.
PROTOCOL_MAX = {"pl_rel": 0.3, "pl_idle": 0.3, "pl_u_max": 0.3, "wl_idle": 0.3,
                **dict.fromkeys(("pl_ign1", "busy_ign1", "rdg_pulse", "busy_bvalid", "pl_bvalid", "busy_skew0",
                                 "pl_skew0", "pl_skew2", "xlok1", "xlok2", "dall_max_1", "doth_max_3",
                                 "doth_max_5", "doth_max_6", "doth_max_8",
                                 "busy_ign0", "pl_ign0", "pl_again", "psel_again"), 0.5)}
#: Screens of bias record section 7 and the sense record's section 6.
SCREENS = {"nfet_06v0": 6.0, "pfet_06v0": 6.0, "ppolyf_u_1k_6p0": 6.0, "nfet_10v0_asym": 10.0,
           "diode_nw2ps_06v0": 10.0, "diode_dw2ps": 10.0, "cap_mim_2f0_m4m5_noshield": None}
HV_GATE_SCREEN = 4.0
MIM_RATING_V = 6.0                            # sm141064.ngspice: cap_mim_2f0fF "usable for Volt <= 6V"

# The stimulus, in us. VDD rises first, then VPP, with both strobes low.
T_VDD, T_VPP = (0.0, 2.0), (3.0, 5.5)
RD_EDGES = (12.0, 28.0, 48.0, 62.0, 74.0, 86.0, 101.0)
RD_ENDS = (27.0, 29.0, 57.0, 71.0, 83.0, 95.0, 108.0)
#: Ignored program requests: PROG while RD is high and held through BUSY falling; PROG with
#: B = 22 and with B = 31; both strobes together; PROG 20 ns after RD (beyond t_SK).
PROG_IGNORED = ((26.998, 27.5), (28.5, 34.5), (57.5, 58.0), (59.0, 59.5), (97.0, 99.0), (101.02, 102.0))
PROG_PULSE = (36.0, 39.5)
PROG_AGAIN = (39.65, 41.8)                    # a second edge during release: it must bias nothing
#: PROG rose while RD was high and RD falls 2 ns later (26.998 us, above), and the converse.
RD_REFUSED = (34.498, 35.2)
RD_SKEW0 = (97.0, 99.0)
RD_IN_PULSE = (37.8, 38.5)                    # ignored while BUSY is high: the read path must stay off
FORM_AT = 37.5                                # 1.5 us into the pulse, after the plate has settled
VPP_OFF, VPP_FLOAT = (72.0, 73.0), 84.0
END = 112.0
A_BITS = ((0, A_INTACT), (35.5, A_PROG), (36.5, A_INTACT), (47.5, A_PROG), (61.5, A_INTACT), (73.5, A_PROG),
          (85.5, A_INTACT), (95.5, A_PROG))
B_BITS = ((0, B_SEL), (36.5, B_OTHER), (57.0, 22), (58.5, 31), (60.5, B_SEL))
# The fleet admits a few launches at a time (the parent's finding).
IN_FLIGHT = 5
SUBMIT_BUDGET_S = 5400
TRAN_TIMEOUT_S = 1800
#: Corners a batch job runs at once: five jobs of four workers is 20 vCPUs.
BATCH_WORKERS = 4


def pwl(points):
    return "PWL(" + " ".join(f"{t:g}u {v:g}" for t, v in points) + ")"


def steps(changes):
    """A PWL of steps: `changes` are (time in us, value) and each step takes 5 ns."""
    points = [(changes[0][0], changes[0][1])]
    for t, v in changes[1:]:
        points += [(t - 5e-3, points[-1][1]), (t, v)]
    return pwl(points)


def stimulus():
    """The pins, VDD-referenced: a 1 in a PWL is VDD. Strobe edges take 5 ns."""
    lines = [
        "Vdd vddraw 0 DC 3.3",
        "Vpp vppraw 0 DC 8.5",
        "Vpup pup 0 " + pwl([(T_VDD[0], 0), (T_VDD[1], 1)]),
        "Bvdd vdd 0 V='v(vddraw)*v(pup)'",
        "Vppramp ppramp 0 " + pwl([(0, 0), (T_VPP[0], 0), (T_VPP[1], 1), (VPP_OFF[0], 1), (VPP_OFF[1], 0)]),
        "Bdrive drive 0 V='v(vppraw)*v(ppramp)'",
        f"Vconnect connected 0 {pwl([(0, 1), (VPP_FLOAT, 1), (VPP_FLOAT + 0.01, 0)])}",
        ".model connect sw(ron=0.01 roff=1e18 vt=0.5 vh=0.1)",
        "Srail drive vpp connected 0 connect",
    ]
    for k in range(9):
        lines += [f"Vak{k} ak{k} 0 " + steps([(t, (a >> k) & 1) for t, a in A_BITS]),
                  f"Ba{k} a_{k} 0 V='v(vdd)*v(ak{k})'"]
    for k in range(5):
        lines += [f"Vbk{k} bk{k} 0 " + steps([(t, (b >> k) & 1) for t, b in B_BITS]),
                  f"Bb{k} b_{k} 0 V='v(vdd)*v(bk{k})'"]
    strobe = [(0, 0)]
    # RD_SKEW0 and RD_IN_PULSE are ignored, so they are not among the timed reads.
    for on, off in sorted([*zip(RD_EDGES, RD_ENDS), RD_SKEW0, RD_IN_PULSE, RD_REFUSED]):
        strobe += [(on, 0), (on + 5e-3, 1), (off, 1), (off + 5e-3, 0)]
    lines += ["Vrd rd 0 " + pwl(strobe), "Brd rdn 0 V='v(vdd)*v(rd)'"]
    strobe = [(0, 0)]
    for on, off in sorted(PROG_IGNORED + (PROG_PULSE, PROG_AGAIN)):
        strobe += [(on, 0), (on + 5e-3, 1), (off, 1), (off + 5e-3, 0)]
    lines += ["Vprog prog 0 " + pwl(strobe), "Bprog progn 0 V='v(vdd)*v(prog)'"]
    lines.append(f"Vgfil gfil 0 {pwl([(0, 0), (FORM_AT, 0), (FORM_AT + 0.01, 1 / RF_TAIL)])}")
    return lines


def ports_of(name):
    text = (NETLIST_DIR / f"{name}.spice").read_text()
    return re.search(r"^\.subckt \S+ (.+)$", text, re.M)[1].split()


def devices_of(name):
    """Every device card of a committed block: (name, nodes, model). Ports come first."""
    text = (NETLIST_DIR / f"{name}.spice").read_text()
    ports = ports_of(name)
    out = []
    for line in text.splitlines():
        f = line.split()
        if len(f) < 4 or f[0][0] not in "XD" or f[0] in ("X", "D"):
            continue
        model = next((t for t in f[2:] if t in SCREENS), None)
        if model is not None:
            out.append((f[0][1:], f[1:f.index(model)], model))
    return ports, out


def pairs_of(model, nodes):
    """Every screened pair of one device: (pair, a, b, screen)."""
    if model.startswith("nfet_10v0"):
        d, g, s, b = nodes
        return [("ds", d, s, 10.0), ("dg", d, g, 10.0), ("db", d, b, 10.0), ("gs", g, s, HV_GATE_SCREEN),
                ("gb", g, b, HV_GATE_SCREEN), ("sb", s, b, HV_GATE_SCREEN)]
    if model.startswith(("nfet", "pfet")):
        d, g, s, b = nodes
        return [(p, x, y, 6.0) for p, x, y in (("ds", d, s), ("dg", d, g), ("db", d, b), ("gs", g, s),
                                                 ("gb", g, b), ("sb", s, b))]
    if model.startswith("ppolyf"):
        p, m, b = nodes
        return [("ab", p, m, 6.0), ("ac", p, b, 6.0), ("bc", m, b, 6.0)]
    if model.startswith("diode"):
        return [("rev", nodes[1], nodes[0], 10.0)]
    return [("ab", nodes[0], nodes[1], None)]


def monitor(inst, wiring, block, measure, lines):
    """``B`` sources and measurements for every pair of every device of one instance."""
    ports, devices = devices_of(block)

    def node(n):
        return wiring[ports.index(n)] if n in ports else f"{inst}.{n}"

    for dev, nodes, model in devices:
        ns = [node(n) for n in nodes]
        for pair, a, b, screen in pairs_of(model, ns):
            key = f"{inst}_{dev}_{pair}".replace("X", "", 1)
            lines.append(f"B{key} {key} 0 V='abs(v({a})-v({b}))'")
            measure(key, f"MAX v({key})", screen=screen)
        key = f"{inst}_{dev}".replace("X", "", 1)
        if model == "nfet_10v0_asym":
            d, g, s, b = ns
            for suf, other in (("rev", s), ("gdrev", g)):
                lines.append(f"B{key}_{suf} {key}_{suf} 0 V='max(0,v({other})-v({d}))'")
                measure(f"{key}_{suf}", f"MAX v({key}_{suf})", screen=HV_GATE_SCREEN)
        if model.startswith("diode"):
            lines.append(f"B{key}_fwd {key}_fwd 0 V='max(0,v({ns[0]})-v({ns[1]}))'")
            measure(f"{key}_fwd", f"MAX v({key}_fwd)")


#: The deck's instances of the committed blocks: (instance, block, port nets).
def instances():
    out = []
    i = G_SEL - 4                                  # the selected group's place in block 1
    for tag, r, block in (("s", R_SEL, 1), ("u", R_OFF, 0)):
        nets = ["vdd", "0", f"rowsel_{r}"] + [f"gsel_{4 * block + k}" for k in range(4)] + \
               ["psel", "prel", "rdg", "rpor"] + \
               [f"{sig}_{tag}_{k}" for sig in ("sel", "rselb", "clamp", "clear") for k in range(4)] + ["sello_n"]
        out.append((f"Xpd_{tag}", PD, nets))
    out.append(("Xwd_s", WD, ["vdd", "0", "srail", "cas", f"sel_s_{i}", f"rselb_s_{i}", f"clamp_s_{i}",
                              f"clear_s_{i}", "wl", "pl"]))
    out.append(("Xwd_u", WD, ["vdd", "0", "urail", "ucasg", "sel_u_0", "rselb_u_0", "clamp_u_0",
                              "clear_u_0", "uwl", "upl"]))
    # The intact word itself, on the pre-driver's selects of its own group.
    out.append(("Xwd_i", WD, ["vdd", "0", "srail", "cas"] +
                [f"{sig}_u_{G_OFF}" for sig in ("sel", "rselb", "clamp", "clear")] + ["iwl", "ipl"]))
    out.append(("Xbl_s", BL, ["vdd", "0", f"gsel_{G_SEL}", f"bitsel_{B_SEL}", "rdg", "pinh", "bl", "sin_sel"]))
    out.append(("Xbl_i", BL, ["vdd", "0", f"gsel_{G_SEL}", f"bitsel_{B_OTHER}", "rdg", "pinh", "inh", "sin_i"]))
    # The intact word's group shares the same two sense inputs, as the macro's groups do.
    out.append(("Xbl_o", BL, ["vdd", "0", f"gsel_{G_OFF}", f"bitsel_{B_SEL}", "rdg", "pinh", "oth", "sin_sel"]))
    out.append(("Xbl_oi", BL, ["vdd", "0", f"gsel_{G_OFF}", f"bitsel_{B_OTHER}", "rdg", "pinh", "othi", "sin_i"]))
    out.append(("Xcas", CAS, ["vdd", "0", "casvpp", "cas"]))
    return out


SENSE_PATHS = {"Xs_sel": "Xbank.Xs_5", "Xs_0": "Xbank.Xs_0", "Xref": "Xbank.Xref"}
SENSE_WIRING = {"Xs_sel": ("vdd", "0", "sin_sel", read.VCLAMP, read.IREFG, f"do_{B_SEL}"),
                "Xs_0": ("vdd", "0", "sin_i", read.VCLAMP, read.IREFG, "do_0"),
                "Xref": ("vdd", "0", "rdg", read.VCLAMP, read.IREFG, "rdy")}


def off_switches(tap, tag):
    """The six other disabled column switches on one sense input (the read bench's)."""
    lines = []
    for i in range(6):
        node = f"off_{tag}_{i}"
        lines.append(f"Xoffsw_{tag}_{i} {node} 0 {tap} 0 nfet_06v0 w=4u ad=1.2p as=1.2p pd=8.6u ps=8.6u l=0.7u")
        lines.append(f"Xoffret_{tag}_{i} {node} vdd 0 0 nfet_06v0 w=12u ad=3.6p as=3.6p pd=24.6u ps=24.6u l=0.7u")
    return lines


def cell_lines(name, cn, wl, bl, pl, conductance, measure, lines):
    """One array cell as the parent's bench has it, with its access device's pairs."""
    lines += [f"X{name} {cn} {wl} {bl} 0 nfet_10v0_asym w=8u nf=2 l=0.6u",
              f"C{name} {cn} {pl} 1.232f",
              f"BF{name} {pl} {cn} I='({conductance})*(v({pl})-v({cn}))'"]
    for pair, a, b, screen in pairs_of("nfet_10v0_asym", [cn, wl, bl, "0"]):
        key = f"cell_{name}_{pair}"
        lines.append(f"B{key} {key} 0 V='abs(v({a})-v({b}))'")
        measure(key, f"MAX v({key})", screen=screen)
    for suf, other in (("rev", bl), ("gdrev", wl)):          # reverse DS and DG, as for the drivers'
        key = f"cell_{name}_{suf}"
        lines.append(f"B{key} {key} 0 V='max(0,v({other})-v({cn}))'")
        measure(key, f"MAX v({key})", screen=HV_GATE_SCREEN)


def deck(process, variant_dir, backend="batch", temperatures=None, max_workers=1):
    """``(body, request, limits)`` of one deck: the committed blocks around the reduced array."""
    temperatures = bench.check_temperatures(temperatures)
    skew = {"fs": "ff", "sf": "ss"}.get(process, process)
    sections = [process, f"moscap_{skew}", f"res_{skew}", f"diode_{skew}"]
    measurements, limits = [], {}

    def measure(name, spice, unit="V", screen=None):
        measurements.append({"name": name, "spice": f".meas tran {name} {spice}", "unit": unit})
        if screen is not None:
            limits[name] = screen

    lines = [
        f"* Compact macro periphery and top, {process}",
        f'.include "{variant_dir}/libs.tech/ngspice/design.ngspice"',
        f'.lib "{variant_dir}/libs.tech/ngspice/smbb000149.ngspice" {process}',
        ".options gmin=1e-13 method=gear itl4=100",
        *stimulus(),
        "Vfeed vpp srail 0",
        "Vufeed vpp urail 0",
        "Fbank vpp 0 Vufeed 509",
        "Vucasg cas ucasg 0",
        "Fcas cas 0 Vucasg 509",
        "Vbleeder vpp casvpp 0",
        "Btotal total 0 V='i(vfeed)+510*i(vufeed)+i(vbleeder)'",
    ]
    a, b = (" ".join(f"a_{k}" for k in range(9)), " ".join(f"b_{k}" for k in range(5)))
    la, lb = (" ".join(f"la_{k}" for k in range(9)), " ".join(f"lb_{k}" for k in range(5)))
    do, dout = (" ".join(f"do_{k}" for k in range(BITS)), " ".join(f"dout_{k}" for k in range(BITS)))
    lines.append(f"Xctl vdd 0 progn rdn {a} {b} rdy bvalid {do} sello_n {la} {lb} psel prel rdg rpor pinh "
                 f"busy {dout} {CTL}")
    rowsel = " ".join(f"rowsel_{r}" for r in range(ROWS))
    gsel = " ".join(f"gsel_{g}" for g in range(GROUPS))
    bitselb = " ".join(f"bitsel_{k}" for k in range(BITS))
    lines.append(f"Xdec vdd 0 {la} {lb} {rowsel} {gsel} {bitselb} bvalid {DEC}")
    insts = instances()
    for inst, block, nets in insts:
        lines.append(f"{inst} {' '.join(nets)} {block}")
    # The process, moscap, resistor and diode sections come from the request's `sections`;
    # the MIM capacitor's skew is added here, as the read bench does.
    lines += [f'.lib "{variant_dir}/libs.tech/ngspice/sm141064.ngspice" mimcap_{skew}']
    lines += [f'.include "{sub}.spice"' for sub in NETLISTS]
    # The sense bank: bit 5 is the addressed column, every other bit an inhibited one.
    # Slice 0 is the real representative on the intact bit line `sin_i` (it sources the clamp
    # current, as in the read bench); the other intact slices copy its voltage.
    nodes = ["sin_sel" if k == B_SEL else "sin_i" if k == 0 else f"sin_{k}" for k in range(BITS)]
    lines.append(f"Xbank {' '.join(nodes)} vdd 0 rdg {do} rdy {BANK}")
    lines += [f"Ecopy{k} sin_{k} 0 sin_i 0 1" for k in range(1, BITS) if k != B_SEL]
    lines += off_switches("sin_sel", "s") + off_switches("sin_i", "i")
    # The reduced array (the parent's): the addressed cell, one of its 20 formed-or-intact
    # peers with 20 copies, a cell on the addressed bit line in an unselected row with 62
    # copies, and a cell of an inhibited column in an unselected row with 62 copies.
    cell_lines("bit", "cn", "wl", "bl", "pl", "v(gfil)", measure, lines)
    cell_lines("peer", "cp", "pwl", "inh", "peerpl", "0", measure, lines)
    lines += ["Vpeerpl pl peerpl 0", "Fpeer pl 0 Vpeerpl 20", "Vpeerwl wl pwl 0", "Fpeerwl wl 0 Vpeerwl 20"]
    cell_lines("col", "colcn", "uwl", "colbl", "upl", "0", measure, lines)
    lines += ["Vcolbl bl colbl 0", "Fcol bl 0 Vcolbl 62"]
    cell_lines("other", "othercn", "otherwl", "otherbl", "otherpl", "0", measure, lines)
    lines += ["Votherpl upl otherpl 0", "Fother upl 0 Votherpl 20", "Votherwl uwl otherwl 0",
              "Fotherwl uwl 0 Votherwl 20", "Votherbl inh otherbl 0", "Fotherbl inh 0 Votherbl 62"]
    # The intact word's cells on its group's two live bit lines.
    cell_lines("ibit", "icn", "iwl", "oth", "ipl", "0", measure, lines)
    cell_lines("iinh", "iicn", "iwl", "othi", "ipl", "0", measure, lines)
    lines.append(f"Ciline ipl 0 {C_PL_F * 1e15:g}f")
    lines += [f"Cline pl 0 {C_PL_F * 1e15:g}f", f"Culine upl 0 {C_PL_F * 1e15:g}f",
              f"Cblcap bl 0 {C_BL_F * 1e15:g}f", f"Cinhcap inh 0 {C_BL_F * 1e15:g}f",
              f"Cothcap oth 0 {C_BL_F * 1e15:g}f", f"Cothicap othi 0 {C_BL_F * 1e15:g}f",
              "Box ox 0 V='v(pl)-v(cn)'"]
    # Every pair of every device of the committed blocks and the monitored sense slices.
    for inst, block, nets in insts:
        monitor(inst, nets, block, measure, lines)
    for tag, path in SENSE_PATHS.items():
        for device in read.sense_devices():
            _, name, _, model, _ = device
            if (device[0] == read.REFERENCE) != (tag == "Xref"):
                continue
            for pair, x, y in read.pairs_of(model, read.nodes_of(device, path, SENSE_WIRING[tag])):
                key = f"{tag}_{name}_{pair}".replace("X", "", 1)
                lines.append(f"B{key} {key} 0 V='abs(v({x})-v({y}))'")
                measure(key, f"MAX v({key})", screen=read.SCREENS[model])
    lines += protocol_probes(measure)
    request = {
        "netlist": "body.spice",
        "engine": "ngspice",
        "backend": backend,
        "models": {"pdk": "gf180mcuD", "lib": "libs.tech/ngspice/sm141064.ngspice"},
        "corners": {
            "process": [{"name": process, "sections": sections}],
            "temperature_c": temperatures,
            "supply_v": {"vdd": [x for x, _ in SUPPLIES], "vpp": [y for _, y in SUPPLIES]},
        },
        "measurements": measurements,
        "options": {"timeout_s": TRAN_TIMEOUT_S, "keep_artifacts": False, "max_workers": max_workers},
        "analysis": {"kind": "tran", "args": f"10n {END:g}u"},
    }
    if backend == "batch":
        request["options"]["require_pdk_match"] = True
    return "\n".join(lines) + "\n", request, limits


def max_expr(terms):
    """ngspice's two-argument max over a list."""
    out = terms[0]
    for term in terms[1:]:
        out = f"max({out},{term})"
    return out


def protocol_probes(measure):
    """The protocol's own probes: timing, ignored requests, DOUT, interlock, slew, supply."""
    lines = [
        "Bseln seln 0 V='v(sel_s_1)/v(vdd)'",
        "Bseldt seldt 0 V='ddt(v(sel_s_1))'",
        "Bxlok1 xlok1 0 V='v(pl)>1 ? v(rdg) : 0'",
        "Bxlok2 xlok2 0 V='v(rdg)>1 ? v(prel) : 0'",
        "Bdall dall 0 V='" + max_expr([f"v(dout_{k})" for k in range(BITS)]) + "'",
        "Bdoth doth 0 V='" + max_expr([f"v(dout_{k})" for k in range(BITS) if k != B_SEL]) + "'",
        "Bdnew dnew 0 V='v(busy)<1 ? v(dall) : 0'",          # DOUT once BUSY has fallen
    ]
    # Timing.
    def tt(name, trig, trig_ev, targ, targ_ev, td, unit="s"):
        """TRIG to TARG, both looked for only after `td` (ngspice takes TD per clause)."""
        measure(name, f"TRIG v({trig}) VAL={EDGE_V:g} {trig_ev} TD={td:g}u "
                      f"TARG v({targ}) VAL={EDGE_V:g} {targ_ev} TD={td:g}u", unit)

    for k, edge in enumerate(RD_EDGES, start=1):
        tt(f"tbry_{k}", "rdn", "RISE=1", "busy", "RISE=1", edge - 0.1)
        tt(f"trd_{k}", "rdn", "RISE=1", "busy", "FALL=1", edge - 0.1)
    tt("tbry_r", "rdn", "RISE=1", "busy", "RISE=1", RD_EDGES[0] - 0.1)
    tt("tbry_p", "progn", "RISE=1", "busy", "RISE=1", PROG_PULSE[0] - 0.1)
    tt("trel", "progn", "FALL=1", "busy", "FALL=1", PROG_PULSE[1] - 0.1)
    for tag, strobe, edge in (("r", "rdn", RD_EDGES[2]), ("p", "progn", PROG_PULSE[0])):
        tt(f"lat_open_{tag}", strobe, "RISE=1", "Xctl.ENL", "RISE=1", edge - 0.1)
        tt(f"lat_close_{tag}", strobe, "RISE=1", "Xctl.ENL", "FALL=1", edge - 0.1)
    # The word-select edge: 10 to 90 per cent of VDD, and back.
    def sel_edge(name, v1, v2, ev1, ev2, td):
        measure(name, f"TRIG v(seln) VAL={v1:g} {ev1} TD={td:g}u TARG v(seln) VAL={v2:g} {ev2} TD={td:g}u", "s")
    sel_edge("sel_rise", 0.1, 0.9, "RISE=1", "RISE=1", PROG_PULSE[0] - 0.1)
    sel_edge("sel_fall", 0.9, 0.1, "FALL=1", "FALL=1", PROG_PULSE[1] - 0.1)
    measure("sel_ddt_max", "MAX v(seldt) FROM=36.05u TO=39.6u", "V/s")
    measure("sel_ddt_min", "MIN v(seldt) FROM=36.05u TO=39.6u", "V/s")
    measure("sel_before", "MAX v(seln) FROM=34u TO=36u")

    # Accepted, ignored and refused requests.
    p0, p1 = PROG_PULSE
    measure("pl_pulse", f"FIND v(pl) AT={FORM_AT - 0.1:g}u")
    measure("pl_max_pulse", f"MAX v(pl) FROM={p0:g}u TO={p1:g}u")
    measure("ox_max_pulse", f"MAX v(ox) FROM={p0:g}u TO={FORM_AT - 0.1:g}u")
    measure("wl_pulse", f"MAX v(wl) FROM={p0 + 0.5:g}u TO={FORM_AT:g}u")
    measure("bl_pulse", f"MAX v(bl) FROM={p0 + 0.5:g}u TO={FORM_AT:g}u")
    measure("inh_pulse", f"MAX v(inh) FROM={p0 + 0.5:g}u TO={FORM_AT:g}u")
    # Selection and inhibition as they stand before the filament is forced.
    lines.append("Boxpeer oxpeer 0 V='v(peerpl)-v(cp)'")
    measure("inh_min", f"MIN v(inh) FROM={p0 + 1:g}u TO={FORM_AT - 0.1:g}u")
    measure("ox_sel_pre", f"FIND v(ox) AT={FORM_AT - 0.1:g}u")
    measure("ox_peer_pre", f"FIND v(oxpeer) AT={FORM_AT - 0.1:g}u")
    # The program handshake: BUSY over the whole pulse, and the plate as BUSY falls.
    measure("busy_min_pulse", f"MIN v(busy) FROM={p0 + T_BRY_LIMIT * 1e6:g}u TO={p1:g}u")
    measure("pl_rel", f"FIND v(pl) WHEN v(busy)={EDGE_V:g} FALL=1 TD={p1:g}u")
    measure("pl_idle", f"MAX v(pl) FROM={p1 + 7:g}u TO={END:g}u")
    measure("pl_u_max", f"MAX v(upl) FROM=0 TO={END:g}u")
    measure("wl_idle", f"MAX v(wl) FROM={p1 + 7:g}u TO={RD_EDGES[2] - 0.1:g}u")
    measure("pl_ign1", "MAX v(pl) FROM=28u TO=35.9u")
    measure("busy_ign1", "MAX v(busy) FROM=34u TO=35.9u")
    measure("rdg_pulse", f"MAX v(rdg) FROM={p0:g}u TO={p1 + 1:g}u")
    measure("busy_bvalid", "MAX v(busy) FROM=57.5u TO=60.9u")
    measure("pl_bvalid", "MAX v(pl) FROM=57.5u TO=60.9u")
    measure("busy_skew0", "MAX v(busy) FROM=97u TO=100.9u")
    measure("pl_skew0", "MAX v(pl) FROM=97u TO=100.9u")
    measure("pl_skew2", "MAX v(pl) FROM=101u TO=112u")
    measure("xlok1", "MAX v(xlok1)")
    measure("xlok2", "MAX v(xlok2)")
    measure("sello_min_pulse", f"MIN v(sello_n) FROM={p0:g}u TO={p1:g}u")
    # DOUT.
    # DOUT's two changes, each as its lead on the BUSY pin's fall.
    tt("tdout_rise", f"dout_{B_SEL}", "RISE=1", "busy", "FALL=1", RD_EDGES[2] - 0.1)
    tt("tdout_fall", f"dout_{B_SEL}", "FALL=1", "busy", "FALL=1", RD_EDGES[3] - 0.1)
    measure("pl_again", f"MAX v(pl) FROM={PROG_AGAIN[0] + 1.15:g}u TO={PROG_AGAIN[1]:g}u")
    measure("psel_again", f"MAX v(psel) FROM={PROG_AGAIN[0]:g}u TO={PROG_AGAIN[1]:g}u")
    measure("busy_ign0", "MAX v(busy) FROM=27u TO=27.9u")
    measure("pl_ign0", "MAX v(pl) FROM=27u TO=27.9u")
    measure("dall_max_1", "MAX v(dall) FROM=21u TO=47.9u")
    measure(f"dout{B_SEL}_3", f"FIND v(dout_{B_SEL}) AT=56u")
    measure("doth_max_3", "MAX v(doth) FROM=48u TO=61.9u")
    measure("dnew_max_4", f"MAX v(dnew) FROM={RD_EDGES[3] + 0.1:g}u TO=73.9u")
    # The addressed word's selects across the ignored RD and the address change.
    for name, node in (("rowsel_min", f"rowsel_{R_SEL}"), ("gsel_min", f"gsel_{G_SEL}"),
                       ("bitsel_min", f"bitsel_{B_SEL}")):
        measure(name, f"MIN v({node}) FROM={p0 + 0.1:g}u TO={p1:g}u")
    measure(f"dout{B_SEL}_5", f"FIND v(dout_{B_SEL}) AT=82u")
    measure("doth_max_5", "MAX v(doth) FROM=74u TO=85.9u")
    measure(f"dout{B_SEL}_6", f"FIND v(dout_{B_SEL}) AT=94u")
    measure("doth_max_6", "MAX v(doth) FROM=86u TO=96.9u")
    measure(f"dout{B_SEL}_8", f"FIND v(dout_{B_SEL}) AT=107u")
    measure("doth_max_8", "MAX v(doth) FROM=101u TO=112u")
    measure("busy_skew2", "MAX v(busy) FROM=101.01u TO=103u")
    # Supply current and the plate's release.
    measure("ivpp_peak", "MAX v(total)", "A")
    measure("ivpp_pulse", f"MAX v(total) FROM={p0 + 0.5:g}u TO={p1:g}u", "A")
    measure("ivpp_read", "FIND v(total) AT=55u", "A")
    measure("ivpp_idle", "FIND v(total) AT=60.9u", "A")
    measure("ivpp_off", "FIND v(total) AT=80u", "A")
    measure("ivpp_float", "FIND v(total) AT=85u", "A")
    measure("vpp_float_v", "FIND v(vpp) AT=85u")
    measure("ivpp_rel", f"FIND i(vfeed) AT={p1 + 7:g}u", "A")
    # The CAS capacitors against the MIM's 6 V.
    measure("castop_v", "MAX v(cas_Ccastop0_ab)")
    measure("casbot_v", "MAX v(cas_Ccasbot_ab)")
    measure("cas_v", "MAX v(cas)")
    return lines


def electrical(v, vdd, vpp):
    """(name, broken) of every electrical check of one corner."""
    tail = f"dout{B_SEL}"
    reads = range(1, len(RD_EDGES) + 1)
    checks = [(f"t_RD read {k} over 15 us", v[f"trd_{k}"] > T_RD_LIMIT) for k in reads]
    # BUSY rises after the request and falls after it rose.
    checks += [(f"BUSY did not rise then fall for read {k}",
                not 0 < v[f"tbry_{k}"] <= T_BRY_LIMIT or v[f"trd_{k}"] <= v[f"tbry_{k}"]) for k in reads]
    # t_REL's section 4.4 ceiling also rejects an edge borrowed from a later read.
    checks += [("BUSY did not rise then fall for the program pulse",
                not 0 < v["tbry_p"] <= T_BRY_LIMIT or not 0 < v["trel"] <= T_REL_LIMIT
                or v["busy_min_pulse"] < HIGH_V)]
    checks += [
        ("the addressed bit line was not returned during the pulse", v["bl_pulse"] > RETURN_MAX_V),
        ("the unaddressed bit line was not inhibited during the pulse", v["inh_min"] < INHIBIT_MIN * vdd),
        ("the inhibited cell saw the addressed cell's oxide bias",
         v["ox_sel_pre"] - v["ox_peer_pre"] < INHIBIT_RELIEF * vdd),
    ]
    # A lead of zero or less is section 4.3's direction: only too long a lead fails (OI-7).
    checks += [(f"DOUT led BUSY's fall by over 50 ns ({edge})", v[f"tdout_{edge}"] > T_DOUT_LEAD)
               for edge in ("rise", "fall")]
    checks += [
        ("the pulse did not reach the plate", v["pl_pulse"] < vpp - 0.7),
        ("the word select rose before PROG", v["sel_before"] > 0.01),
        ("the word-select edge crosses 10 to 90 % of VDD in under 200 ns",
         min(v["sel_rise"], v["sel_fall"]) < bench.SELECT_EDGE_NS * 1e-9),
        ("the select-low wired-OR never said low during the pulse", v["sello_min_pulse"] > 0.5),
        ("the programmed bit did not read 1 after the pulse", v[f"{tail}_3"] < HIGH_V),
        ("the intact word did not read all 0", v["dnew_max_4"] > 0.5),
        ("an ignored edge moved the addressed word or bit during the pulse",
         min(v["rowsel_min"], v["gsel_min"], v["bitsel_min"]) < HIGH_V),
        ("the programmed bit did not read 1 with VPP at 0 V", v[f"{tail}_5"] < HIGH_V),
        ("the intact word did not replace the programmed one with VPP floating", v[f"{tail}_6"] > 0.5),
        ("the read after the 20 ns skew was not accepted", v["busy_skew2"] < HIGH_V),
        ("the programmed bit did not read 1 after the 20 ns skew", v[f"{tail}_8"] < HIGH_V),
    ]
    checks += [(f"{name} over {lim:g} V", v[name] > lim) for name, lim in PROTOCOL_MAX.items()]
    return checks


def corner_key(c):
    return c["process"], c["temperature_c"], c["supply_v"]["vdd"], c["supply_v"]["vpp"]


def planned(request):
    grid = request["corners"]
    return [(grid["process"][0]["name"], t, v, a) for t in grid["temperature_c"]
            for v, a in zip(grid["supply_v"]["vdd"], grid["supply_v"]["vpp"])]


def grade_corner(c, request, limits, backend):
    """One reported corner: its status, readings and violations, as the read bench counts them."""
    expected = {m["name"] for m in request["measurements"]}
    values = {m["name"]: m["value"] for m in c.get("measurements") or []
              if m["status"] == "pass" and m.get("value") is not None and math.isfinite(m["value"])}
    bad = any(d["code"] == "nonconvergence" or d["severity"] == "error" for d in c.get("diagnostics") or [])
    if bad or c["status"] != "pass" or values.keys() != expected or len(c.get("measurements") or []) != len(expected):
        return {"status": "incomplete"}
    over = [n for n, lim in limits.items() if lim is not None and values[n] > lim]
    failed = [n for n, broken in electrical(values, c["supply_v"]["vdd"], c["supply_v"]["vpp"]) if broken]
    status = "over" if over else "fail" if failed else "pass"
    row = {"status": status, "values": values}
    if over:
        row["over"] = over
    if failed:
        row["failed"] = failed
    return row


def attested_models(env):
    """``match`` only if every job's executed model library was compared and matched."""
    remote = env.get("remote") or {}
    for entry in remote.get("fleet") or [remote]:
        status = ((entry or {}).get("models_lib_comparison") or {}).get("status", "missing")
        if status != "match":
            return f"models-{status}"
    return "match"


def decode(request, limits, result, backend):
    rows = {k: {"process": k[0], "temp": k[1], "vdd": k[2], "vpp": k[3], "status": "missing"}
            for k in planned(request)}
    seen = set()
    for c in result["corners"]:
        k = corner_key(c)
        if k in seen or k not in rows:
            raise ValueError(f"duplicate or unplanned corner {k}")
        seen.add(k)
        rows[k].update(grade_corner(c, request, limits, backend))
    rows = list(rows.values())
    if backend == "batch" and result["corners"]:
        state = bench.worker_pdk(result["environment"])
        if state == "match":
            state = attested_models(result["environment"])
        if state != "match":
            rows = [dict({k: v for k, v in r.items() if k not in ("values", "over", "failed")},
                         status="unverified", worker_pdk=state) for r in rows]
    return rows


SUBMIT_ERROR = "submit-error.json"


def stage(directory, body):
    """Write the deck and copy the committed netlists beside it."""
    for sub in NETLISTS:
        report.write_once(directory / f"{sub}.spice", (NETLIST_DIR / f"{sub}.spice").read_text())
    report.write_once(directory / "body.spice", body)


def sim_env(paths):
    return bench.sim_env(paths)


def run(temperatures=None, processes=corners.MOS_CORNERS, submit_budget_s=SUBMIT_BUDGET_S):
    """Submit one request per process to the batch fleet; return the run id."""
    temperatures = bench.check_temperatures(temperatures)
    backend = "batch"                            # a shared worker never runs the grid
    paths = pdk.resolve_pdk()
    if paths.variant != "gf180mcuD":
        raise ValueError("the compact deck requires gf180mcuD")
    env = sim_env(paths)
    rid = report.allocate_record_id(HERE, HERE)
    root = HERE / ".work" / rid
    provenance = {
        "run": rid,
        "backend": backend,
        "temperatures_c": temperatures,
        "processes": list(processes),
        "supplies": SUPPLIES,
        "revision": paths.revision,
        "variant_dir": str(paths.variant_dir),
        "models": {f.name: deck_runner.sha256(f) for f in (paths.design_ngspice, paths.sm141064, paths.smbb000149)},
        "netlists": {f"{sub}.spice": deck_runner.sha256(NETLIST_DIR / f"{sub}.spice") for sub in NETLISTS},
        "dirty": report.git_is_dirty(HERE),
        "driver": deck_runner.sha256(Path(__file__)),
        "klt": subprocess.check_output(["klt", "--version"], text=True).strip(),
    }
    print(f"Run {rid}", flush=True)
    report.write_once(root / "provenance.json", json.dumps(provenance, indent=2))
    deadline = time.monotonic() + submit_budget_s

    def campaign(process):
        body, request, limits = deck(process, paths.variant_dir, backend, temperatures, max_workers=BATCH_WORKERS)
        directory = root / f"top-{process}"
        stage(directory, body)
        path = directory / "request.json"
        report.write_once(path, json.dumps(request, indent=2))
        if time.monotonic() > deadline:
            report.write_once(directory / SUBMIT_ERROR, json.dumps(
                {"error": None, "diagnostic": "submit budget spent before this request was sent"}, indent=2))
            return True
        result, diagnostic = klt.run_klt(
            path, directory / ".work", backend, env=env, capacity_wait_s=600,
            retry=klt.RetryPolicy(max_submits=10_000, base_s=60, max_s=600,
                                  budget_s=max(0.0, deadline - time.monotonic()), backoff=True))
        if result is None or klt.error_of(result):
            report.write_once(directory / SUBMIT_ERROR, json.dumps(
                {"error": klt.error_of(result or {}), "diagnostic": diagnostic}, indent=2))
            print(f"{directory.name} submission failed:\n{diagnostic}", flush=True)
            return True
        deck_runner.persist(directory, "", result, gz=True)
        rows = decode(request, limits, result, backend)
        passed = sum(r["status"] == "pass" for r in rows)
        print(f"{directory.name} {passed}/{len(rows)} pass", flush=True)
        return passed != len(rows) or result["status"] != "pass"

    with ThreadPoolExecutor(min(len(processes), IN_FLIGHT)) as pool:
        failed = any(list(pool.map(campaign, processes)))
    print(f"Done {rid}: {'FAILED' if failed else 'all corners pass'}", flush=True)
    return 0 if not failed else 1


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--temperatures", nargs="+", type=int, choices=GRID_TEMPS_C,
                        help="temperatures in °C to run; default the corners.py grid")
    parser.add_argument("--processes", nargs="+", choices=corners.MOS_CORNERS, default=corners.MOS_CORNERS)
    parser.add_argument("--submit-budget", type=float, default=SUBMIT_BUDGET_S)
    args = parser.parse_args()
    try:
        bench.check_temperatures(args.temperatures)
    except ValueError as exc:
        parser.error(str(exc))
    sys.exit(run(args.temperatures, args.processes, args.submit_budget))
