"""Compact macro read. Generate, measure and grade the #928 grid.

The bench attaches the sense path netlisted from
``design/compact_macro/compact_sense_{slice,reference}.sch`` to the #925
bench's reduced array ([proposed](../../spec/compact-macro-bias-decision.md),
not ratified) in place of its two 1 V test sources. It asks where the sense
path's trip point lies in the filament distribution, how far the unprogrammed
leakage and the programmed tail sit from it over PVT, how long a word's read
takes, and whether every sense device stays inside its screen while the array
programs and while ``VPP`` ramps, falls and floats. The filament medians and
spread are assumed (``design/breakdown/breakdown_params.spice``); the bench
forces them and measures the circuit against them.
"""

import argparse
import itertools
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
from harness import corners, deck_runner, klt, pdk, report
from harness.modload import load_module

bench = load_module(HERE.parent / "compact-macro-bias" / "run_experiment.py", "compact_bias_driver")
REPO_ROOT = HERE.parents[1]
NETLIST_DIR = REPO_ROOT / "design" / "netlists"
#: The committed netlists the bench includes, copied beside each deck. The
#: bank is what the deck instantiates; its devices are the other two's.
NETLISTS = ("compact_sense_slice", "compact_sense_reference", "compact_sense")
SLICE, REFERENCE, BANK = NETLISTS
BITS = 22
GRID_TEMPS_C = bench.GRID_TEMPS_C
#: The read grid zips each logic supply with ``VPP`` off (0 V) and on (8.5 V).
READ_SUPPLIES = ((3.0, 0.0), (3.3, 0.0), (3.6, 0.0), (3.0, 8.5), (3.3, 8.5), (3.6, 8.5))
#: The assumed filament (breakdown_params.spice): median 10 kOhm, ln sigma 0.7.
RF_MEDIAN, LN_SIGMA = 1e4, 0.7
#: One cell in 11,264 is about 3.75 sigma one-sided: the array's tail.
SIGMA_TAIL = 3.75
#: The filament the read transient forms: the programmed tail, not a strong one.
RF_TAIL = RF_MEDIAN * math.exp(LN_SIGMA * SIGMA_TAIL)
#: The DC sweep of the addressed filament, in sigma: intact below -0.5.
SWEEP = ("-1", "6.5", "0.05")
#: Bit-line capacitance to ground, assumed until #931 extracts it: 64 access
#: devices' source junctions and about 1.6 mm of wire (layout/compact_macro_array).
C_BL_F = 300e-15
#: Read windows, in us. ``r`` is the read strobe's logic; the array's order of
#: release (bias record section 2) is kept around the pulse. The run starts
#: with the read asserted, as the parent's benches do: the idle array has
#: floating nodes its cold slow operating point does not converge from.
R0_OFF = 1.0
R1_ON, R1_OFF = 2.0, 9.0
RAMP = (9.5, 12.0)
R2_ON, R2_OFF = 12.5, 19.5
PULSE = (19.7, 23.7)
FORM_AT = PULSE[0] + 2.0
#: The pulse's release: clear the word line, then clamp the plate line again.
CLEAR_AT, CLAMP_AT = PULSE[1] + 0.205, PULSE[1] + 0.28
R3_ON, R3_OFF = 25.5, 36.0
#: The read after the program session: its edge follows the rail's disconnect.
R4_ON, R4_OFF = 37.0, 44.0
FALL, FLOAT_AT = (29.0, 32.0), 32.1
#: End of each read's window: the decisions are read there.
READ_ENDS = (R1_OFF, R2_OFF, 32.6, R4_OFF)
RD_EDGES = (R1_ON, R2_ON, R3_ON, R4_ON)
READS_PER_RUN = range(1, len(RD_EDGES) + 1)
#: Samples after the first read's edge, in us: the decision's settling.
SETTLE_AT = (0.5, 1.0, 2.0, 3.0)
#: The read strobe and RDY cross here; 1.5 V is VDD / 2 at the lowest supply.
EDGE_V = 1.5
T_RD_LIMIT = 15e-6
#: Every sense device is a 6 V one at VDD or below; the resistors' 6 V screen
#: is the bias record's. The DOUT latch and BUSY are #932's.
#: The MIM capacitor has no screen: it sits between RD and VSS.
SCREENS = {"nfet_06v0": 6.0, "pfet_06v0": 6.0, "ppolyf_u_1k_6p0": 6.0, "cap_mim_2f0_m4m5_noshield": None}
#: ``read`` and ``read-intact`` are the same transient with the selected
#: word's 20 peers formed or intact: the read time depends on word contents.
#: ``read-cold`` and ``read-cold-tail`` are the first read from powered idle:
#: the supplies ramp with ``RD`` low, the reference bias has not been charged
#: by an earlier read, the word's peers are intact (the slower word) and the
#: addressed bit is intact or formed at the 3.75 sigma tail.
COLD_KINDS = ("read-cold", "read-cold-tail")
KINDS = ("read", "read-intact", *COLD_KINDS, "dist")
#: Cold bench, in us: VDD ramps first, then ``VPP``; the first read's window is
#: the whole 15 us limit; the second follows 4.5 us with ``RD`` low.
COLD_VDD_UP = 2.0
COLD_VPP = (3.0, 5.5)
COLD_EDGES = (22.0, 41.5)
COLD_ENDS = (37.0, 48.5)
#: Mismatch Monte Carlo (klt ``monte_carlo``, vary=mismatch): the reference
#: and comparison spread at three PVT points: nominal, slow cold low, fast hot
#: high with ``VPP`` on.
MC_POINTS = (("typical", 27, 3.3, 0.0), ("ss", -40, 3.0, 0.0), ("ff", 125, 3.6, 8.5))
MC_N, MC_SEED = 100, 20261227
# The fleet admits a few launches at a time (the parent's finding).
IN_FLIGHT = 10
SUBMIT_BUDGET_S = 5400
TRAN_TIMEOUT_S = 240
COLD_TIMEOUT_S = 900


def pwl(points):
    return "PWL(" + " ".join(f"{t:g}u {v:g}" for t, v in points) + ")"


def read_stimulus(peers_intact=False):
    """Idle, then read with ``VPP`` off, read with it on, program, read through its fall."""
    return [
        "Evdd vdd 0 pin 0 1",
        "Vramp ramp 0 " + pwl([(0, 0), (RAMP[0], 0), (RAMP[1], 1), (FALL[0], 1), (FALL[1], 0)]),
        "Bdrive drive 0 V='v(amp)*v(ramp)'",
        f"Vconnect connected 0 {pwl([(0, 1), (100e-3, 1), (110e-3, 0), (400e-3, 0), (410e-3, 1), (FLOAT_AT, 1), (FLOAT_AT + 0.01, 0)])}",
        ".model connect sw(ron=0.01 roff=1e18 vt=0.5 vh=0.1)",
        "Srail drive rail connected 0 connect",
        "Fbank rail 0 Vufeed 510",
        f"Vsel sel 0 {pwl([(0, 0), (PULSE[0], 0), (PULSE[0] + 0.2, 1), (PULSE[1], 1), (PULSE[1] + 0.2, 0)])}",
        "Ben en 0 V='v(vdd)*v(sel)'",
        "Vr r 0 " + pwl([(0, 1), (R0_OFF, 1), (R0_OFF + 0.02, 0), (R1_ON, 0), (R1_ON + 0.02, 1),
                        (R1_OFF, 1), (R1_OFF + 0.02, 0),
                        (R2_ON, 0), (R2_ON + 0.02, 1), (R2_OFF, 1), (R2_OFF + 0.02, 0),
                        (R3_ON, 0), (R3_ON + 0.02, 1), (R3_OFF, 1), (R3_OFF + 0.02, 0),
                        (R4_ON, 0), (R4_ON + 0.02, 1), (R4_OFF, 1), (R4_OFF + 0.02, 0)]),
        "Brd rd 0 V='v(vdd)*v(r)'",
        "Vrst rst 0 " + pwl([(0, 1), (R2_OFF + 0.15, 1), (R2_OFF + 0.17, 0), (CLAMP_AT - 0.02, 0), (CLAMP_AT, 1)]),
        "Breset reset 0 V='v(vdd)*v(rst)'",
        "Bground gndbl 0 V='v(reset)*(1-v(r))'",
        "Vearly early 0 " + pwl([(0, 1), (R2_OFF + 0.15, 1), (R2_OFF + 0.17, 0), (CLEAR_AT - 0.02, 0), (CLEAR_AT, 1)]),
        "Bclear clear 0 V='v(vdd)*v(early)*(1-v(r))'",
        f"Vused used 0 {0 if peers_intact else 1}",
        f"Vgfil gfil 0 {pwl([(0, 0), (FORM_AT, 0), (FORM_AT + 0.01, 1 / RF_TAIL)])}",
    ]


def cold_stimulus(tail):
    """Power up with ``RD`` low, wait, read, release for 4.5 us, read again."""
    (e1, e2), (end1, end2) = COLD_EDGES, COLD_ENDS
    lines = read_stimulus(True)
    swap = {
        "Evdd": ["Vpup pup 0 " + pwl([(0, 0), (COLD_VDD_UP, 1)]), "Bvdd vdd 0 V='v(pin)*v(pup)'"],
        "Vramp": ["Vramp ramp 0 " + pwl([(0, 0), (COLD_VPP[0], 0), (COLD_VPP[1], 1)])],
        "Vconnect": ["Vconnect connected 0 1"],
        "Vsel": ["Vsel sel 0 0"],
        "Vr": ["Vr r 0 " + pwl([(0, 0), (e1, 0), (e1 + 0.02, 1), (end1, 1), (end1 + 0.02, 0),
                                (e2, 0), (e2 + 0.02, 1), (end2, 1), (end2 + 0.02, 0)])],
        "Vrst": ["Vrst rst 0 1"],
        "Vearly": ["Vearly early 0 1"],
        "Vgfil": [f"Vgfil gfil 0 {1 / RF_TAIL if tail else 0:g}"],
    }
    return [new for line in lines for new in swap.get(line.split()[0], [line])]


def dist_stimulus():
    """The array held in its read state; the addressed filament is the sweep."""
    return [
        "Vstate state 0 DC 0",
        "Evdd vdd 0 pin 0 1",
        "Bramp ramp 0 V='v(amp)>1 ? 1 : 0'",
        "Bdrive drive 0 V='v(amp)*v(ramp)'",
        "Vconnect connected 0 1",
        ".model connect sw(ron=0.01 roff=1e18 vt=0.5 vh=0.1)",
        "Srail drive rail connected 0 connect",
        "Fbank rail 0 Vufeed 510",
        "Vsel sel 0 0",
        "Ben en 0 V='v(vdd)*v(sel)'",
        "Vr r 0 1",
        "Brd rd 0 V='v(vdd)*v(r)'",
        "Vrst rst 0 1",
        "Breset reset 0 V='v(vdd)*v(rst)'",
        "Bground gndbl 0 V='v(reset)*(1-v(r))'",
        "Vearly early 0 1",
        "Bclear clear 0 V='v(vdd)*v(early)*(1-v(r))'",
        "Vused used 0 1",
        "Bgfil gfil 0 V='v(state)<-0.5 ? 0 : "
        f"{1 / RF_MEDIAN:g}*exp(-{LN_SIGMA:g}*v(state))'",
    ]


#: The parent's sense test sources, replaced by the netlisted sense path.
TEST_SOURCES = ("Vsense ref 0 1", "Rblread ref blsense 100k", "Rinhread ref inhsense 100k")


def sense_devices():
    """Every device of the committed netlists: (instance prefix, name, nodes, model).

    Nodes are the subcircuit's own names; ports are mapped to the deck's by
    ``nodes_of``. ``X`` lines only: a resistor's pins are P, M and its body,
    a MOS's are D, G, S and B, the MIM's two.
    """
    devices = []
    for sub in (SLICE, REFERENCE):
        text = (NETLIST_DIR / f"{sub}.spice").read_text()
        ports = re.search(r"^\.subckt \S+ (.+)$", text, re.M)[1].split()
        for line in text.splitlines():
            tokens = line.split()
            if len(tokens) < 4 or not tokens[0].startswith("X") or tokens[0] == "X":
                continue
            # Nodes precede the model; every parameter after it carries an "=".
            model = next(i for i, t in enumerate(tokens[2:], start=2) if t in SCREENS)
            devices.append((sub, tokens[0][1:], tokens[1:model], tokens[model], ports))
    return devices


def nodes_of(device, inst, wiring):
    """``inst``'s node names for one device, its ports wired through ``wiring``."""
    _, _, nodes, _, ports = device
    return [wiring[ports.index(n)] if n in ports else f"{inst}.{n}" for n in nodes]


def pairs_of(model, nodes):
    if model.startswith(("nfet", "pfet")):
        d, g, s, b = nodes
        return [("ds", d, s), ("dg", d, g), ("db", d, b), ("gs", g, s), ("gb", g, b), ("sb", s, b)]
    if model.startswith("ppolyf"):
        p, m, b = nodes
        return [("ab", p, m), ("ac", p, b), ("bc", m, b)]
    return [("ab", *nodes)]


#: The bench instantiates the 22-slice bank, ``Xbank``. Bit 0 is the addressed
#: bit's column and bit 1 an inhibited column of the same word with a formed
#: cell. In ``read``, a post-program word, bit 2 is an inhibited column with an
#: intact cell and bits 3 to 21 follow bit 1's sense input; in ``dist``, the
#: addressed bit among 21 formed neighbours, bits 2 to 21 all follow bit 1. So the shared clamp and reference nodes carry
#: all 22 slices and RDY is the bank's public port. ``sin0`` is the bit
#: current's sensor and ``Viref`` the reference current's, through an MNO copy
#: of the netlists' geometry (gen_compact_sense.py W_I, L_IN). WIRING maps each
#: monitored block's ports to deck nodes; PATHS gives its hierarchical name.
W_I, L_IN = "20u", "4.0u"
VCLAMP, IREFG = "Xbank.VCLAMP", "Xbank.IREFG"
WIRING = {"Xs0": ("vdd", "0", "sin0", VCLAMP, IREFG, "do0"),
          "Xs1": ("vdd", "0", "sin1", VCLAMP, IREFG, "do1"),
          "Xs2": ("vdd", "0", "sin2", VCLAMP, IREFG, "do2"),
          "Xref": ("vdd", "0", "rd", VCLAMP, IREFG, "rdy")}
PATHS = {"Xs0": "Xbank.Xs_0", "Xs1": "Xbank.Xs_1", "Xs2": "Xbank.Xs_2", "Xref": "Xbank.Xref"}


#: Each sense input serves eight columns: the selected switch and seven off.
OFF_COLUMNS = 7
TAPS = ("blsense", "inhsense", "intsense")
#: Monitored instances whose stimulus is distinct, per bench.
MONITORED = {"read": ("Xs0", "Xs1", "Xs2", "Xref"), "read-intact": ("Xs0", "Xs1", "Xs2", "Xref"),
             "read-cold": ("Xs0", "Xs1", "Xs2", "Xref"), "read-cold-tail": ("Xs0", "Xs1", "Xs2", "Xref"),
             "dist": ("Xs0", "Xs1", "Xref")}
#: Columns of the word the parent copies from its one formed peer.
PEER_COPIES = 20
#: The parent's replica sources: the peer's plate and word-line currents, and
#: the same columns' off-row cells.
REPLICAS = ("Fpeer pl 0 Vpeerpl", "Fpeerwl wl 0 Vpeerwl", "Fother upl 0 Votherpl", "Fotherwl uwl 0 Votherwl")


def intact_column(lines):
    """An inhibited column of the addressed word whose cell is intact.

    The inhibited column's own network, copied node for node from the parent's
    deck, with a cell that has no filament, and the column's 63 off-row cells:
    a copy of the parent's off-row cell and 62 copies of its bit-line current.
    The column is one of the parent's replicas made explicit, so ``deck`` takes
    one from each of ``REPLICAS``.
    """
    rename = {"inh": "intb", "inhhi": "intbhi", "inhlo": "intblo", "inhsense": "intsense"}
    copied = []
    for line in lines:
        tokens = line.split()
        if tokens and re.match(r"X(inhlow|inhsense|inhhigh|inhup0|inhdown0|inhsink)$", tokens[0]):
            copied.append(" ".join([tokens[0] + "_int"] + [rename.get(t, t) for t in tokens[1:]]))
    if len(copied) != 6:
        raise ValueError(f"expected the parent's six inhibited-column devices, found {len(copied)}")
    off_row = {"otherbl": "intcol", "othercn": "intothercn", "otherpl": "upl", "otherwl": "uwl"}
    cells = []
    for line in lines:
        tokens = line.split()
        if tokens and tokens[0] in ("Xother", "Cother", "BFother"):
            name, rest = tokens[0], line[len(tokens[0]):]
            for old, new in off_row.items():
                rest = re.sub(rf"\b{old}\b", new, rest)
            cells.append(f"{name}_int{rest}")
    if len(cells) != 3:
        raise ValueError(f"expected the parent's off-row cell, found {len(cells)} lines")
    return copied + cells + ["Vintcol intb intcol 0", "Fintcol intb 0 Vintcol 62",
                             f"Cintcap intb 0 {C_BL_F * 1e15:g}f",
                     "Xintact intcn wl intb 0 nfet_10v0_asym w=8u nf=2 l=0.6u",
                     "Cintact intcn pl 1.232f"]


def off_switches(taps=TAPS):
    """The seven disabled column switches on each sense input.

    Gate and bulk at VSS; each unselected bit line is held low by a copy of the
    parent's 12 um return transistor.
    """
    lines = []
    for tap in taps:
        for i in range(1, OFF_COLUMNS + 1):
            node = f"off_{tap}_{i}"
            lines.append(f"Xoffsw_{tap}_{i} {node} 0 {tap} 0 nfet_06v0 w=4u ad=1.2p as=1.2p pd=8.6u ps=8.6u l=0.7u")
            lines.append(f"Xoffret_{tap}_{i} {node} vdd 0 0 nfet_06v0 w=12u ad=3.6p as=3.6p pd=24.6u ps=24.6u l=0.7u")
    return lines


def sense_lines(intact):
    # ``Viref`` reads the current an MNO copy sinks at VDD: the comparison's
    # other side, outside the netlisted blocks.
    lines = ["Vsin0 blsense sin0 0", "Vsin1 inhsense sin1 0"]
    lines += ["Vsin2 intsense sin2 0"] if intact else []
    lines += ["Viref vdd irefp 0",
             f"Xmnop irefp {IREFG} 0 0 nfet_06v0 W={W_I} L={L_IN}"]
    lines += [f"Ecopy{b} sin{b} 0 sin1 0 1" for b in range(3 if intact else 2, BITS)]
    nets = [f"sin{b}" for b in range(BITS)] + ["vdd", "0", "rd"] + [f"do{b}" for b in range(BITS)] + ["rdy"]
    lines.append(f"Xbank {' '.join(nets)} {BANK}")
    return lines


def replace_block(lines, old, new):
    hits = [i for i in range(len(lines) - len(old) + 1) if lines[i : i + len(old)] == old]
    if len(hits) != 1:
        raise ValueError(f"expected exactly one block starting {old[0]!r}, found {len(hits)}")
    lines[hits[0] : hits[0] + len(old)] = new


def deck(process, kind, variant_dir, backend="batch", temperatures=None, point=None, mc=False):
    """``(body, request, limits)`` of one deck: the parent's circuit with the sense path."""
    if kind not in KINDS:
        raise ValueError(kind)
    temperatures = bench.check_temperatures(temperatures)
    analysis = "dc" if kind == "dist" else "tran"
    supplies = READ_SUPPLIES if point is None else (point[2:],)
    body, request, _ = bench.deck(
        process, "dc" if analysis == "dc" else "tran", variant_dir, backend, list(temperatures)
    )
    lines = body.splitlines()
    replace_block(lines, bench.stimulus("dc" if analysis == "dc" else "tran"),
                  dist_stimulus() if analysis == "dc" else
                  cold_stimulus(kind == "read-cold-tail") if kind in COLD_KINDS else
                  read_stimulus(kind == "read-intact"))
    for source in TEST_SOURCES:
        replace_block(lines, [source], [])
    if mc:
        # The PDK's per-instance mismatch switch, on for the Monte Carlo decks.
        i = next(i for i, ln in enumerate(lines) if ln.startswith(".include "))
        lines.insert(i + 1, ".param sw_stat_mismatch=1")
    measurements = []

    def measure(name, spice, unit="V", limit=None):
        measurements.append({"name": name, "spice": f".meas {analysis} {name} {spice}", "unit": unit})
        if limit is not None:
            limits[name] = limit

    limits = {}
    # The sense path, netlisted from the committed schematics, beside the deck.
    # The timer's MIM capacitor: the same skew rule as the parent's passives.
    skew = {"fs": "ff", "sf": "ss"}.get(process, process)
    i = next(i for i, ln in enumerate(lines) if ln.startswith(".lib ") and "smbb000149" in ln)
    lines.insert(i + 1, f'.lib "{variant_dir}/libs.tech/ngspice/sm141064.ngspice" mimcap_{skew}')
    # Relative includes resolve beside the netlist; the off-host stager ships them.
    lines += [f'.include "{sub}.spice"' for sub in NETLISTS]
    intact = analysis == "tran"
    if intact:
        for source in REPLICAS:
            replace_block(lines, [f"{source} {PEER_COPIES}"], [f"{source} {PEER_COPIES - 1}"])
        lines += intact_column(lines)
    lines += off_switches(TAPS if intact else TAPS[:2])
    lines += sense_lines(intact)
    lines += [f"Cblcap bl 0 {C_BL_F * 1e15:g}f", f"Cinhcap inh 0 {C_BL_F * 1e15:g}f"]

    def sense_monitors():
        for device in sense_devices():
            _, name, _, model, _ = device
            for inst in MONITORED[kind]:
                if (device[0] == REFERENCE) != (inst == "Xref"):
                    continue
                for pair, a, b in pairs_of(model, nodes_of(device, PATHS[inst], WIRING[inst])):
                    key = f"{inst}_{name}_{pair}"
                    lines.append(f"B{key} {key} 0 V='abs(v({a})-v({b}))'")
                    measure(key, f"MAX v({key})", limit=SCREENS[model])

    sense_monitors()
    if analysis == "dc":
        for name, expr, unit in (
            ("ibit_leak", "FIND i(vsin0) AT=-1", "A"),
            ("iref", "FIND i(viref) AT=-1", "A"),
            ("bl", "FIND v(bl) AT=-1", "V"),
            ("pl", "FIND v(pl) AT=-1", "V"),
            ("cn", "FIND v(cn) AT=-1", "V"),
            ("sin", "FIND v(sin0) AT=-1", "V"),
            ("vclamp", f"FIND v({VCLAMP}) AT=-1", "V"),
            ("csr", "FIND v(Xbank.Xref.CSR) AT=-1", "V"),
            ("sense", "FIND v(Xbank.Xs_0.SENSE) AT=-1", "V"),
            ("do_leak", "FIND v(do0) AT=-1", "V"),
        ):
            measure(name, expr, unit=unit)
        for sigma in (0, 2, 3, 3.5, 3.75, 4, 4.5, 5, 5.5, 6):
            measure(f"ibit_{sigma:g}", f"FIND i(vsin0) AT={sigma:g}", "A")
            measure(f"do_{sigma:g}", f"FIND v(do0) AT={sigma:g}")
        measure("do1", "FIND v(do1) AT=-1")
        measure("strip", f"WHEN v(do0)={EDGE_V:g} FALL=1", "sigma")
        # The bit current at that crossing: the current margins are to this.
        measure("ibit_trip", f"FIND i(vsin0) WHEN v(do0)={EDGE_V:g} FALL=1", "A")
        request["analysis"] = {"kind": "dc", "args": f"vstate {SWEEP[0]} {SWEEP[1]} {SWEEP[2]}"}
    elif kind in COLD_KINDS:
        measure("used", f"FIND v(used) AT={COLD_EDGES[0]:g}u")
        measure("tail", f"FIND v(gfil) AT={COLD_EDGES[0]:g}u")
        for k, (edge, end) in enumerate(zip(COLD_EDGES, COLD_ENDS), start=1):
            # TD keeps a power-up glitch on RDY out of the edge count.
            after = f"TD={edge - 0.1:g}u"
            measure(f"trd_{k}", f"TRIG v(rd) VAL={EDGE_V:g} RISE=1 {after} TARG v(rdy) VAL={EDGE_V:g} RISE=1 {after}", "s")
            measure(f"irefg_{k}", f"FIND v({IREFG}) AT={edge - 0.01:g}u")
            for b in (0, 1, 2):
                measure(f"do{b}_rdy_{k}", f"FIND v(do{b}) WHEN v(rdy)={EDGE_V:g} RISE=1 {after}")
                measure(f"do{b}_{k}", f"FIND v(do{b}) AT={end:g}u")
        request["analysis"] = {"kind": "tran", "args": f"5n {COLD_ENDS[-1] + 0.5:g}u"}
        request["options"]["timeout_s"] = COLD_TIMEOUT_S
    else:
        # The word pattern of the deck, read back: 1 formed peers, 0 intact.
        measure("used", f"FIND v(used) AT={R1_ON:g}u")
        for k, (edge, end) in enumerate(zip(RD_EDGES, READ_ENDS), start=1):
            measure(f"trd_{k}", f"TRIG v(rd) VAL={EDGE_V:g} RISE={k} TARG v(rdy) VAL={EDGE_V:g} RISE={k}", "s")
            measure(f"do0_rdy_{k}", f"FIND v(do0) WHEN v(rdy)={EDGE_V:g} RISE={k}")
            measure(f"do1_rdy_{k}", f"FIND v(do1) WHEN v(rdy)={EDGE_V:g} RISE={k}")
            measure(f"do2_rdy_{k}", f"FIND v(do2) WHEN v(rdy)={EDGE_V:g} RISE={k}")
            for name, node in (("do0", "do0"), ("do1", "do1"), ("do2", "do2"), ("bl", "bl"), ("pl", "pl"), ("cn", "cn"),
                               ("sin", "sin0"), ("sense", "Xbank.Xs_0.SENSE"), ("vclamp", VCLAMP),
                               ("csr", "Xbank.Xref.CSR"), ("rdy", "rdy")):
                measure(f"{name}_{k}", f"FIND v({node}) AT={end:g}u")
            measure(f"ibit_{k}", f"FIND i(vsin0) AT={end:g}u", "A")
            measure(f"iref_{k}", f"FIND i(viref) AT={end:g}u", "A")
            measure(f"ibit_pk_{k}", f"MIN i(vsin0) FROM={edge:g}u TO={end:g}u", "A")
        for at in SETTLE_AT:
            for name, node in (("do0", "do0"), ("do1", "do1"), ("bl", "bl")):
                measure(f"{name}_a{at:g}", f"FIND v({node}) AT={R1_ON + at:g}u")
        measure("do0_3a", f"FIND v(do0) AT={FALL[0] - 0.5:g}u")
        measure("bl_3a", f"FIND v(bl) AT={FALL[0] - 0.5:g}u")
        measure("ibit_3a", f"FIND i(vsin0) AT={FALL[0] - 0.5:g}u", "A")
        measure("rail_float", f"FIND v(rail) AT={R4_OFF:g}u")
        request["analysis"] = {"kind": "tran", "args": f"5n {R4_OFF + 0.5:g}u"}
        request["options"]["timeout_s"] = TRAN_TIMEOUT_S
    request["measurements"] = measurements
    request["corners"]["supply_v"] = {"vdd": [x for x, _ in supplies], "vamp": [y for _, y in supplies]}
    if point is not None:
        proc, temp, _, _ = point
        request["corners"]["temperature_c"] = [temp]
    if mc:
        request["monte_carlo"] = {"n": MC_N, "seed": MC_SEED, "vary": "mismatch"}
    return "\n".join(lines) + "\n", request, limits


def stage(directory, body):
    """Write the deck and copy the committed netlists beside it."""
    for sub in NETLISTS:
        report.write_once(directory / f"{sub}.spice", (NETLIST_DIR / f"{sub}.spice").read_text())
    report.write_once(directory / "body.spice", body)


def grade_corner(c, request, limits):
    """One reported corner or sample: its status, readings and violations.

    A failed measurement, a nonconvergence or an engine error makes it
    ``incomplete``; a pair over its screen is ``over``; an electrical check
    that does not hold is ``fail``. An ``over`` row lists both.
    """
    expected = {m["name"] for m in request["measurements"]}
    values = {m["name"]: m["value"] for m in c.get("measurements") or []
              if m["status"] == "pass" and m.get("value") is not None and math.isfinite(m["value"])}
    bad = any(d["code"] == "nonconvergence" or d["severity"] == "error" for d in c.get("diagnostics") or [])
    if bad or c["status"] != "pass" or values.keys() != expected or len(c.get("measurements") or []) != len(expected):
        return {"status": "incomplete"}
    over = [name for name, limit in limits.items() if values[name] > limit]
    failed = [name for name, broken in electrical_checks(request["analysis"]["kind"], values) if broken]
    status = "over" if over else "fail" if failed else "pass"
    return {"status": status, "values": values, "over": over, "failed": failed}


def electrical_checks(analysis, v):
    """``(name, violated)`` of every electrical requirement on one corner's readings."""
    if analysis == "tran" and "tail" in v:   # the cold-start benches
        reads = range(1, len(COLD_EDGES) + 1)
        formed = v["tail"] > 0
        checks = [(f"trd_{k} > 15 us", v[f"trd_{k}"] > T_RD_LIMIT) for k in reads]
        checks += [(f"trd_{k} not positive", v[f"trd_{k}"] <= 0) for k in reads]
        both = [(k, s) for k in reads for s in ("", "_rdy")]
        checks += [("formed bit read as unprogrammed", formed and any(v[f"do0{s}_{k}"] < 2.0 for k, s in both)),
                   ("intact bit read as programmed", not formed and any(v[f"do0{s}_{k}"] > 1.0 for k, s in both)),
                   ("intact peer read as programmed", any(v[f"do{b}{s}_{k}"] > 1.0 for b in (1, 2) for k, s in both))]
        return checks
    if analysis == "tran":
        checks = [(f"trd_{k} > 15 us", v[f"trd_{k}"] > T_RD_LIMIT) for k in READS_PER_RUN]
        checks += [(f"trd_{k} not positive", v[f"trd_{k}"] <= 0) for k in READS_PER_RUN]
        checks += [("intact bit read as programmed",
                    any(v[n] > 1.0 for n in ("do0_1", "do0_2", "do0_rdy_1", "do0_rdy_2"))
                    or any(v[f"do2_{k}"] > 1.0 or v[f"do2_rdy_{k}"] > 1.0 for k in READS_PER_RUN))]
        checks += [("formed bit read as unprogrammed",
                    any(v[n] < 2.0 for n in ("do0_3", "do0_3a", "do0_rdy_3", "do0_4", "do0_rdy_4")))]
        if v["used"] > 0.5:
            checks += [("formed peer read as unprogrammed",
                        any(v[f"do1_{k}"] < 2.0 or v[f"do1_rdy_{k}"] < 2.0 for k in READS_PER_RUN))]
        else:
            checks += [("intact peer read as programmed",
                        any(v[f"do1_{k}"] > 1.0 or v[f"do1_rdy_{k}"] > 1.0 for k in READS_PER_RUN))]
        checks += [("decision changed between RDY and the end of the read",
                    any(abs(v[f"do{b}_rdy_{k}"] - v[f"do{b}_{k}"]) > 0.5
                        for b in (0, 1, 2) for k in READS_PER_RUN))]
        return checks
    return [("3.75 sigma tail read as unprogrammed", v["do_3.75"] < 2.0 or v["strip"] < SIGMA_TAIL),
            ("unprogrammed bit read as programmed", v["do_leak"] > 1.0),
            ("median filament read as unprogrammed", v["do1"] < 2.0),
            # Margins divide by these; a zero leakage reading is legitimate.
            ("trip current reads zero", v["ibit_trip"] == 0),
            ("reference current reads zero", v["iref"] == 0)]


def corner_key(c):
    return c["process"], c["temperature_c"], c["supply_v"]["vdd"], c["supply_v"]["vamp"]


def planned(request):
    """The request's PVT points, in the order it declares them."""
    grid = request["corners"]
    return [(grid["process"][0]["name"], t, v, a) for t in grid["temperature_c"]
            for v, a in zip(grid["supply_v"]["vdd"], grid["supply_v"]["vamp"])]


#: A job's worker loaded model bytes other than the submitter's.
MODELS_MISMATCH = "models_lib mismatch"


def worker_models(env):
    """``MODELS_MISMATCH`` if klt compared any job's executed model library with
    the submitter's and found them different, else ``match``.

    The worker's PDK revision stamp can match while its model file does not.
    """
    remote = env.get("remote") or {}
    for entry in remote.get("fleet") or [remote]:
        if ((entry or {}).get("models_lib_comparison") or {}).get("status") == "mismatch":
            return MODELS_MISMATCH
    return "match"


def verified(rows, result, backend):
    """Drop the values of a batch job whose worker PDK or models are not the submitter's.

    A request that was never sent has no corners and no environment: its
    planned rows stay ``missing``.
    """
    if backend == "batch" and result["corners"]:
        state = bench.worker_pdk(result["environment"])
        if state == "match":
            state = worker_models(result["environment"])
        if state != "match":
            return bench.unverified(rows, state)
    return rows


def decode(request, limits, result, backend):
    """Corner rows as both the driver and the record count them: every planned corner."""
    rows = {k: {"process": k[0], "temp": k[1], "vdd": k[2], "vpp": k[3], "status": "missing"}
            for k in planned(request)}
    seen = set()
    for c in result["corners"]:
        k = corner_key(c)
        if k in seen or k not in rows:
            raise ValueError(f"duplicate or unplanned corner {k}")
        seen.add(k)
        rows[k].update(grade_corner(c, request, limits))
    return verified(list(rows.values()), result, backend)


def mc_rows(request, limits, result, backend):
    """One row per planned (PVT point, sample index), graded as a corner is."""
    rows = {(k, i): {"process": k[0], "temp": k[1], "vdd": k[2], "vpp": k[3], "index": i, "status": "missing"}
            for k in planned(request) for i in range(request["monte_carlo"]["n"])}
    seen = set()
    for c in result["corners"]:
        k = corner_key(c), c.get("monte_carlo", {}).get("sample_index")
        if k in seen or k not in rows:
            raise ValueError(f"duplicate or unplanned sample {k}")
        seen.add(k)
        rows[k].update(grade_corner(c, request, limits))
    return verified(list(rows.values()), result, backend)


#: Written instead of a report when a submission returns none.
SUBMIT_ERROR = "submit-error.json"


def sim_env(paths):
    return bench.sim_env(paths)


def check_kinds(kinds):
    kinds = list(kinds)
    if not kinds or len(set(kinds)) != len(kinds) or set(kinds) - set(KINDS):
        raise ValueError(f"benches must be distinct names from {KINDS}: {kinds}")
    return kinds


def run(kinds=KINDS, submit_budget_s=SUBMIT_BUDGET_S, temperatures=None, mc=True):
    kinds = check_kinds(kinds)
    temperatures = bench.check_temperatures(temperatures)
    backend = "batch"  # a shared worker never runs the grid
    paths = pdk.resolve_pdk()
    if paths.variant != "gf180mcuD":
        raise ValueError("The compact deck requires gf180mcuD")
    env = sim_env(paths)
    rid = report.allocate_record_id(HERE, HERE)
    root = HERE / ".work" / rid
    netlist_hashes = {f"{sub}.spice": deck_runner.sha256(NETLIST_DIR / f"{sub}.spice") for sub in NETLISTS}
    provenance = {
        "run": rid,
        "backend": backend,
        "benches": kinds,
        "mc": bool(mc and "dist" in kinds),
        "temperatures_c": temperatures,
        "revision": paths.revision,
        "variant_dir": str(paths.variant_dir),
        "models": {f.name: deck_runner.sha256(f)
                   for f in (paths.design_ngspice, paths.sm141064, paths.smbb000149)},
        "netlists": netlist_hashes,
        "dirty": report.git_is_dirty(HERE),
        "driver": deck_runner.sha256(Path(__file__)),
        "klt": subprocess.check_output(["klt", "--version"], text=True).strip(),
    }
    print(f"Run {rid}", flush=True)
    report.write_once(root / "provenance.json", json.dumps(provenance, indent=2))
    deadline = time.monotonic() + submit_budget_s

    def campaign(job):
        kind, process, point = job
        body, request, limits = deck(process, kind, paths.variant_dir, backend, temperatures, point,
                                     mc=point is not None)
        name = f"{kind}-{process}" + (f"-mc{MC_POINTS.index(point)}" if point is not None else "")
        directory = root / name
        stage(directory, body)
        path = directory / "request.json"
        report.write_once(path, json.dumps(request, indent=2))
        if time.monotonic() > deadline:
            failure = {"error": None, "diagnostic": "submit budget spent before this request was sent"}
            report.write_once(directory / SUBMIT_ERROR, json.dumps(failure, indent=2))
            print(f"{name} not sent: submit budget spent", flush=True)
            return True
        result, diagnostic = klt.run_klt(
            path, directory / ".work", backend, env=env, capacity_wait_s=600,
            retry=klt.RetryPolicy(max_submits=10_000, base_s=60, max_s=600,
                                  budget_s=max(0.0, deadline - time.monotonic()), backoff=True),
        )
        if result is None or klt.error_of(result):
            failure = {"error": klt.error_of(result or {}), "diagnostic": diagnostic}
            report.write_once(directory / SUBMIT_ERROR, json.dumps(failure, indent=2))
            print(f"{name} submission failed:\n{diagnostic}", flush=True)
            if result is not None:
                print(json.dumps(failure["error"], indent=2), flush=True)
            return True
        deck_runner.persist(directory, "", result, gz=True)
        if point is not None:
            rows = mc_rows(request, limits, result, backend)
            ok = sum(r["status"] == "pass" for r in rows)
            print(f"{name} {ok}/{MC_N} samples in margin", flush=True)
            return ok != MC_N or result["status"] != "pass"
        rows = decode(request, limits, result, backend)
        passed = sum(r["status"] == "pass" for r in rows)
        print(f"{directory.name} {passed}/{len(rows)} pass", flush=True)
        return passed != len(rows) or result["status"] != "pass"

    jobs = [(kind, process, None) for kind in kinds for process in corners.MOS_CORNERS]
    if mc and "dist" in kinds:
        jobs += [("dist", point[0], point) for point in MC_POINTS]
    with ThreadPoolExecutor(min(len(jobs), IN_FLIGHT)) as pool:
        failed = any(list(pool.map(campaign, jobs)))
    return int(failed)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--benches", nargs="+", choices=KINDS, default=KINDS,
                        help="Benches to run; default all. The record lists what a run contains.")
    parser.add_argument("--temperatures", nargs="+", type=int, choices=GRID_TEMPS_C,
                        help="Temperatures in °C to run; default the whole grid.")
    parser.add_argument("--no-mc", action="store_true", help="Skip the mismatch Monte Carlo points.")
    parser.add_argument("--submit-budget", type=float, default=SUBMIT_BUDGET_S,
                        help=f"Seconds after the run begins until requests stop being sent; default {SUBMIT_BUDGET_S}")
    args = parser.parse_args()
    try:
        check_kinds(args.benches)
        bench.check_temperatures(args.temperatures)
    except ValueError as exc:
        parser.error(str(exc))
    sys.exit(run(args.benches, args.submit_budget, args.temperatures, not args.no_mc))
