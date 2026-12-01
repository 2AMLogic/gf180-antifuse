#!/usr/bin/env python3
"""sim/demo-legs-post-layout/run_experiment.py -- post-layout record of the routed demo analog assembly.

The decks drive the extracted `demo_analog` assembly (layout/demo_analog/pex,
klt extract of the routed legs + 3 x 3 array + selectors on
layout/demo_analog/demo_analog.gds: 110 devices, lumped series R per net
terminal, net-to-substrate and overlap coupling C, every body biased) at the
demo bias PR #599 sizes: a checkerboard 3 x 3 Region I matrix of Candidate 1
cells, one pg_n06 pass gate per column (BLG_I to BL_c) and per row (PLG_I
return, tied to VSS by the assembly's routing), the six ls_hv06 level
shifters, and the legs' shared bit line. Every device in the deck comes from
the extraction; the deck copy only

  * renames the anonymous nets ($ does not survive klt's print block),
  * binds the ballast to its 6.0 V-area model (klt names the base class),
  * re-binds the nine extracted linear capacitor cards to the PDK
    `cap_nmos_03v3` model at the drawn geometry, the committed cell model,
  * carries the observed internal nets under schematic names, and
  * splits the selected cell's bit-line star resistor around a 0 V source:
    the series ammeter in the selected cell's bit line, in every variant.

Ideal or modelled elements, stated in every record: the selects come from
ideal logic-level sources (the digital macro is not extracted), the
supplies are bench rails, the breakdown element and the programmed-state
filaments are the assumed models every sim/ record uses.

prog_a11 / prog_a10  one VPP pulse at the demo bias, selected site (1,1)
                      [Gmin] then (1,0) [G2x], stock and breakdown-element
                      selected cell, with the two unselected same-row
                      neighbours observed on both.
read                 the extracted sense path on an intact and two assumed-
                      filament programmed selected sites.
excl                 both enables in every state with the bit line held at 0 V
                      and at VPP; the current each leg puts on the line.

stdlib only; the harness (sim/harness) and sim/cell-breakdown-model are used
as libraries.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import sys
import tempfile
import time
from pathlib import Path

THIS_DIR = Path(__file__).resolve().parent
SIM_DIR = THIS_DIR.parent
REPO_ROOT = SIM_DIR.parent
sys.path.insert(0, str(SIM_DIR))
from harness import evidence_store as ES  # noqa: E402
from harness import pdk as P  # noqa: E402
from harness import report as R  # noqa: E402
from harness.modload import load_module  # noqa: E402

# sim/cell-breakdown-model's CLI facade, loaded under the fixed unique name
# every downstream driver of it in sim/ uses (never a bare `import`).
CB = load_module(SIM_DIR / "cell-breakdown-model" / "run_experiment.py", "sim_cb_lib")
CHAR = CB.CHAR
CANDIDATE = next(c for c in CHAR.CANDIDATES if c.n == 1)

ANALOG = REPO_ROOT / "layout/demo_analog"
EXTRACTED = ANALOG / "pex/extracted.spice"
GDS = ANALOG / "demo_analog.gds"
OUTLINE = ANALOG / "outline.json"
BENCHES = ("prog_a11_vdd", "prog_a11_ride", "prog_a10_ride", "read", "excl")
ADDRESSES = {"prog_a11_vdd": (1, 1), "prog_a11_ride": (1, 1), "prog_a10_ride": (1, 0), "read": (1, 1), "excl": (1, 1)}
# Selector gate drive during the pulse. `vdd`: the read on-bias (VDDH_I = VDD)
# held through it, the only bias a 6 V-class level shifter can hold.
# `ride`: the program-bias study's convention -- VDDH_I rides on VPP with the
# on-bias added, so the extracted shifters' outputs, the pass-gate gates and
# the selected WL, ride with it.

# --- demo bias and assumptions (each is repeated in the record) -------------
VPP_DEMO = 6.0          # V, top of the 6 V device tier (PR #599, BL-driven baseline)
VDD_NOM = 3.3           # V, host logic supply; VDDL, the shifters' logic rail, tracks it
VCLAMP_NOM = 1.8        # V, bench-supplied read clamp gate
IREF = 1e-6             # A, bench-supplied reference current
VDD_POINTS = (VDD_NOM * 0.9, VDD_NOM, VDD_NOM * 1.1)
VCLAMP_POINTS = (VCLAMP_NOM * 0.9, VCLAMP_NOM, VCLAMP_NOM * 1.1)
# The program-bias study's stress pulse and edge (sim/program-bias-scheme).
T1, TR, TW = CB.TRIG_T1, CB.TRIG_TR, CB.TRIG_TW
TSTEP, TSTOP = CB.TRIG_TSTEP, CB.TRIG_TSTOP
TMID = CB.TRIG_TMID
# The extractor's linear capacitor value encodes the drawn capacitor width
# (4.4 fF/um^2 x W x 0.28 um); the deck re-binds each to the PDK model.
CAP_VALUE = {"Gmin": 1.232e-15, "G2x": 2.464e-15}
CAP_WIDTH = {"Gmin": "1.0u", "G2x": "2.0u"}
CAP_MODEL = "cap_nmos_03v3"
R_PROG_ASSUMED = {"p10k": 10e3, "p100k": 100e3}   # ohm, ASSUMED filament (no breakdown model)
I_TARGET_MAX_ASSUMED = 1e-3                      # A, spec/leg-design-record.md section 2 (assumed)
RATING_V = CB.ACCESS_RATING_V[1]                 # 6.0 V, nfet_06v0 / pfet_06v0
DRIVE_THRESHOLD = 1e-6                           # A, a leg "drives" (sources into) the line above this
PROCESSES = (("typical", "typical", "moscap_typical", "res_typical"),
             ("ff", "ff", "moscap_ff", "res_ff"),
             ("ss", "ss", "moscap_ss", "res_ss"),
             ("fs", "fs", "moscap_typical", "res_typical"),
             ("sf", "sf", "moscap_typical", "res_typical"))
TEMPS = (-40, 27, 125)
PER_UNIT_TIMEOUT_S = 300
MAX_UNITS_PER_SHARD = (3600 - 120) // PER_UNIT_TIMEOUT_S
BATCH_OPTS = {"capacity_wait_s": 1800}

# ---------------------------------------------------------------------------
# The extracted assembly: devices by identity and position
# ---------------------------------------------------------------------------

MODELS = ("nfet_03v3", "pfet_03v3", "nfet_06v0", "pfet_06v0", "ppolyf_u_2k", "ppolyf_u_2k_6p0")
# The legs' drawn device set (model, L, W) from layout/demo_legs/generate.py's
# MOS table; nothing in the array shares one of these triples.
LEG_SIZES = {("nfet_03v3", "0.28U", "1U"), ("nfet_03v3", "1U", "2U"), ("nfet_03v3", "0.28U", "4U"),
             ("pfet_03v3", "0.28U", "2U"), ("pfet_03v3", "1U", "4U"), ("nfet_06v0", "0.7U", "2U"),
             ("pfet_06v0", "0.7U", "0.5U"), ("pfet_06v0", "0.7U", "4U"), ("ppolyf_u_2k_6p0", "7.5U", "2U")}
BALLAST = "ppolyf_u_2k_6p0"
NAMED = ("RB_TOP", "PG", "PGB", "PON", "PONB", "CS", "RON", "PIN", "SENSE")
ACCESS_MODEL, ACCESS_W = "nfet_06v0", "0.42U"


def hub(node):
    """The net's hub name behind a star-resistor terminal (N3__t0 -> N3)."""
    return node.split("__")[0]


def cards(text):
    """Every extracted device with the placement the extractor records before it."""
    lines = text.splitlines()
    out = []
    for i, line in enumerate(lines):
        if not line.startswith("* device instance $"):
            continue
        words = line.split()
        card = [lines[i + 1]]
        j = i + 2
        while j < len(lines) and lines[j].startswith("+"):
            card.append(lines[j])
            j += 1
        w = " ".join(card).split()
        at = tuple(float(v) for v in words[6].split(","))
        if w[0].startswith("C"):
            out.append({"name": w[0], "kind": "cap", "nodes": w[1:3], "model": CAP_MODEL,
                        "value": float(w[3]), "at": at, "card": " ".join(card)})
        else:
            model = next(t for t in w if t in MODELS)
            index = w.index(model)
            params = dict(t.split("=", 1) for t in w[index + 1:] if "=" in t)
            if model.startswith("ppolyf"):
                # the resistor card states r_length / r_width; normalise to the MOS keys
                params["L"], params["W"] = params["r_length"], params["r_width"]
            out.append({"name": w[0], "kind": "mos", "nodes": w[1:index], "model": model,
                        **params, "at": at, "card": " ".join(card)})
    return out


def star_resistors(text):
    """{terminal node: (resistor name, ohms)} of the net star."""
    out = {}
    for line in text.splitlines():
        w = line.split()
        if w and w[0].startswith("R") and len(w) == 4 and w[2] == hub(w[1]) and w[1] != w[2]:
            out[w[1]] = (w[0], float(w[3]))
    return out


def leg_nodes(devices):
    """Schematic node names of the extracted legs' 6 V devices, found by size and return net."""
    legs = [d for d in devices if d["kind"] == "mos" and (d["model"], d["L"], d["W"]) in LEG_SIZES]
    if len(legs) != 50:
        raise ValueError("The legs' device set is not the fifty cards layout/demo_legs draws")
    hubs = {d["name"]: tuple(hub(n) for n in d["nodes"]) for d in devices}

    def by(model, w):
        return [d for d in legs if d["model"] == model and d["W"] == w]

    # Five 4 um fingers make the 20 um program switch. The extraction keeps each
    # finger's own drain/source assignment, so a channel is an unordered pair.
    fingers = by("pfet_06v0", "4U")
    channels = {frozenset((hubs[d["name"]][0], hubs[d["name"]][2])) for d in fingers}
    gates = {hubs[d["name"]][1] for d in fingers}
    if len(fingers) != 5 or len(channels) != 1 or len(gates) != 1:
        raise ValueError("Program switch fingers do not share one set of terminals")
    pg = gates.pop()
    vpp = {hubs[d["name"]][3] for d in fingers}.pop()
    rb_top, = channels.pop() - {vpp}
    pullups = {hubs[d["name"]][:2] for d in by("pfet_06v0", "0.5U")}
    pgb, = {g for d, g in pullups if d == pg}
    # The read switch's fingers put BLG_I in their channel; the shifter
    # pull-downs connect PG or PGB to VSS.
    nfet = by("nfet_06v0", "2U")
    read_switch = [d for d in nfet if "BLG_I" in (hubs[d["name"]][0], hubs[d["name"]][2])]
    pulldowns = {hubs[d["name"]][:2] for d in nfet if d not in read_switch}
    pon, = {g for d, g in pulldowns if d == pg}
    ponb, = {g for d, g in pulldowns if d == pgb}
    ballast, = [d for d in devices if d["model"] == BALLAST]
    if hub(ballast["nodes"][0]) != "BLG_I" or hub(ballast["nodes"][1]) != rb_top:
        raise ValueError("Ballast is not between BLG_I and the switch output")
    cs = set().union(*({hubs[d["name"]][0], hubs[d["name"]][2]} for d in read_switch)) - {"BLG_I"}
    ron = {hubs[d["name"]][1] for d in read_switch}
    if len(read_switch) != 5 or len(cs) != 1 or len(ron) != 1:
        raise ValueError("Read switch terminals are not unique")
    clamp, = by("nfet_03v3", "4U")
    sense, = {hubs[d["name"]][0] for d in by("pfet_03v3", "4U") if hubs[d["name"]][0] != hubs[clamp["name"]][0]}
    # Each probed device by role, as the extracted cards: leg_terminals binds a probe to the
    # card's own terminal nodes, never to the net hub behind the star resistors.
    pull_p = by("pfet_06v0", "0.5U")
    nfet_pd = [d for d in nfet if d not in read_switch]
    roles = {"sw": fingers,
             "lsp1": [d for d in pull_p if hubs[d["name"]][0] == pg],
             "lsp2": [d for d in pull_p if hubs[d["name"]][0] == pgb],
             "lsn1": [d for d in nfet_pd if hubs[d["name"]][0] == pg],
             "lsn2": [d for d in nfet_pd if hubs[d["name"]][0] == pgb],
             "rsw": read_switch, "cl": [clamp]}
    if {k: len(v) for k, v in roles.items()} != {"sw": 5, "lsp1": 1, "lsp2": 1, "lsn1": 1, "lsn2": 1, "rsw": 5, "cl": 1}:
        raise ValueError("The legs' 6 V and clamp devices do not resolve to their schematic roles")
    return {"ROLES": roles, "RB_TOP": rb_top, "PG": pg, "PGB": pgb, "PON": pon, "PONB": ponb, "VPP": vpp,
            "CS": cs.pop(), "RON": ron.pop(), "PIN": hubs[clamp["name"]][0], "SENSE": sense,
            "ballast_bl": ballast["nodes"][0],
            # every read-switch finger has its own BLG_I terminal: the leg's current is their sum
            "read_bl": [n for d in read_switch for n in d["nodes"] if hub(n) == "BLG_I"]}


# Schematic drain nets. Folded switches alternate the physical D/S orientation.
LEG_DRAINS = {"sw": "RB_TOP", "lsp1": "PG", "lsp2": "PGB", "lsn1": "PG",
              "lsn2": "PGB", "rsw": "CS", "cl": "PIN"}
MOS_PAIRS = ("ds", "gs", "gd", "gb", "db", "sb")
LEG_PAIRS = tuple(f"{role}_{pair}" for role in LEG_DRAINS for pair in MOS_PAIRS)
# sm141064.ngspice identifies nfet_03v3 as the 3.3 V NMOS. Use the device
# class as the design comparison, independent of the swept supply.
RATING_33_V = 3.3


def leg_terminals(nodes):
    """All six differences across the four distinct extracted pins of each MOS."""
    out = {key: [] for key in LEG_PAIRS}
    for role, drain_net in LEG_DRAINS.items():
        for card in nodes["ROLES"][role]:
            d, g, s, b = card["nodes"]
            if hub(d) != nodes[drain_net]:
                d, s = s, d
            if hub(d) != nodes[drain_net]:
                raise ValueError(f"{card['name']} has no channel terminal on {drain_net}")
            pin = {"d": d, "g": g, "s": s, "b": b}
            for pair in MOS_PAIRS:
                out[f"{role}_{pair}"].append((pin[pair[0]], pin[pair[1]]))
    return out


def cells(devices):
    """The nine sites: {(row, col): {bl, wl, cn, cap_cn, pl, geom, position}}.

    Access devices are the only W = 0.42 um nfet_06v0 cards; rows share a gate
    net, columns a drain net, and each capacitor shares the access device's
    source net. Row and column order is the placement order."""
    access = [d for d in devices if d["kind"] == "mos" and d["model"] == ACCESS_MODEL and d["W"] == ACCESS_W]
    caps = [d for d in devices if d["kind"] == "cap"]
    if len(access) != 9 or len(caps) != 9:
        raise ValueError("Expected nine access devices and nine capacitors")
    # Rows share the gate NET (one hub, one terminal per cell); columns the drain net.
    row_nets = sorted({hub(d["nodes"][1]) for d in access}, key=lambda g: next(x["at"][1] for x in access if hub(x["nodes"][1]) == g))
    col_nets = sorted({hub(d["nodes"][0]) for d in access}, key=lambda b: next(x["at"][0] for x in access if hub(x["nodes"][0]) == b))
    if len(row_nets) != 3 or len(col_nets) != 3:
        raise ValueError("The nine sites do not form three rows and three columns")
    out = {}
    for d in access:
        r, c = row_nets.index(hub(d["nodes"][1])), col_nets.index(hub(d["nodes"][0]))
        cn = d["nodes"][2]
        cap, = [k for k in caps if hub(cn) in {hub(n) for n in k["nodes"]}]
        cap_cn, pl = cap["nodes"] if hub(cap["nodes"][0]) == hub(cn) else cap["nodes"][::-1]
        geom = "Gmin" if (r + c) % 2 == 0 else "G2x"
        if abs(cap["value"] - CAP_VALUE[geom]) > 1e-20:
            raise ValueError(f"Site ({r}, {c}) capacitor {cap['value']} is not the {geom} checkerboard site")
        out[r, c] = {"bl": d["nodes"][0], "wl": d["nodes"][1], "cn": cn, "vb": d["nodes"][3], "cap_cn": cap_cn, "pl": pl,
                     "geom": geom, "position_um": list(d["at"])}
    return out


def extracted_text(selected, source=None):
    """The deck's copy of the extraction, prepared as the module docstring says."""
    raw = (source or EXTRACTED).read_text()
    if raw.count(" ppolyf_u_2k ") != 1:
        raise ValueError("Expected exactly one ballast card in the extracted netlist")
    text = re.sub(r"\\\$(\d+)", r"N\1", raw)
    text = text.replace(" ppolyf_u_2k ", " ppolyf_u_2k_6p0 ")
    devices = cards(text)
    nodes = leg_nodes(devices)
    sites = cells(devices)
    terms = leg_terminals(nodes)
    for cap in (d for d in devices if d["kind"] == "cap"):
        geom = next(s["geom"] for s in sites.values() if s["cap_cn"] == cap["nodes"][0])
        bound = f"X{cap['name'][1:]} {cap['nodes'][0]} {cap['nodes'][1]} {CAP_MODEL} c_width={CAP_WIDTH[geom]} c_length=0.28u m=1"
        text = text.replace(cap["card"], bound)
    # The selected site's capacitor terminals under names the benches can reach.
    sel = sites[selected]
    subs = [(r"(?<![\w])" + nodes[key] + r"(?!\d)", "N_" + key) for key in NAMED]
    subs += [(r"(?<![\w])" + sel["cap_cn"] + r"(?![\w])", "N_SEL_CN"), (r"(?<![\w])" + sel["pl"] + r"(?![\w])", "N_SEL_PL")]

    def rename(chunk):
        for pattern, name in subs:
            chunk = re.sub(pattern, name, chunk)
        return chunk
    text = rename(text)
    terms = {key: [(rename(a), rename(b)) for a, b in pairs] for key, pairs in terms.items()}
    nodes.update({key: "N_" + key for key in NAMED})
    nodes["LEG_TERMS"] = terms
    # The series ammeter: the star resistor at the selected cell's bit-line
    # terminal is split around a 0 V source, + toward the column net.
    star = star_resistors(text)
    name, ohms = star[sel["bl"]]
    hub_name = hub(sel["bl"])
    old = f"{name} {sel['bl']} {hub_name} "
    line, = [row for row in text.splitlines() if row.startswith(old)]
    text = text.replace(line, f"{line.replace(sel['bl'] + ' ', 'N_AMC ', 1)}\nVAMC N_AMC {sel['bl']} DC 0")
    head = []
    for row in text.splitlines():
        if row.startswith(".SUBCKT demo_analog "):
            head = [row]
        elif head and row.startswith("+"):
            head.append(row)
        elif head:
            break
    ports = " ".join(head).replace("+ ", " ").split()[2:]
    # ngspice cannot address a resistor inside a subcircuit by name; each leg's
    # BLG_I current is read across the star resistors at its own BLG_I terminals.

    def branch(node):
        terminal = "BLG_I__t" + node.split("__t")[1]
        return terminal, star[terminal][1]
    if len(nodes["read_bl"]) != 5:
        raise ValueError("The read switch's five fingers do not each reach BLG_I by their own terminal")
    nodes.update({"SEL_CN": "N_SEL_CN", "SEL_PL": "N_SEL_PL", "AMMETER": "vamc", "PORTS": ports,
                  "PROG_CURRENT": [branch(nodes["ballast_bl"])],
                  "READ_CURRENT": [branch(n) for n in nodes["read_bl"]],
                  "CELLS": sites, "AMMETER_OHMS": ohms})
    nodes["SELECTED_CELL"] = sel
    if text.count("\nVAMC ") != 1 or text.count(" cap_nmos_03v3 ") != 9:
        raise ValueError("The deck copy did not take its ammeter and capacitor bindings")
    return text, nodes


# ---------------------------------------------------------------------------
# Decks
# ---------------------------------------------------------------------------


def header(title, body_dir, pdk, lib_root):
    lines = [CB.body_header(pdk, body_dir, title, CANDIDATE, "progc", lib_root).rstrip()]
    lines.append(f".include {CB.rel_from(body_dir, body_dir / 'extracted.spice')}")
    return "\n".join(lines) + "\n"


def shared_supplies():
    """One swept supply per corner axis, shared by every copy in the deck."""
    return ["VDD vdd 0 DC 3.3", "EVDDL vddl 0 vdd 0 1", "EVDDH vddh 0 vdd 0 1",
            f"VCLAMP vclamp 0 DC {CB.fmt(VCLAMP_NOM)}", f"VPP vpp 0 DC {CB.fmt(VPP_DEMO)}"]


def ride():
    """VDDH_I rides on VPP over the pulse window (the `ride` gate drive)."""
    return "BVDDH vddh 0 V = 'v(vdd) + v(vpp)*(af_edge((time-t1)/tr) - af_edge((time-t1-tr-tw)/tr))'"


def enables(prefix, prog_en, read_en):
    """Per-copy reference current and enable levels tracking VDD."""
    p = prefix.lower()
    return [f"I{prefix}IREF 0 {p}iref DC {CB.fmt(IREF)}",
            f"E{prefix}REN {p}read_en 0 vdd 0 {CB.fmt(read_en)}"] + (
            [] if prog_en is None else [f"E{prefix}PEN {p}prog_en 0 vdd 0 {CB.fmt(prog_en)}"])


def selects(prefix, selected):
    """The digital macro's one-hot selects at the VDDL logic level."""
    p = prefix.lower()
    r, c = selected
    lines = []
    for kind, n, chosen in (("CSEL", 3, c), ("RSEL", 3, r)):
        for i in range(n):
            node = f"{p}{kind.lower()}{i}"
            lines.append(f"E{prefix}{kind}{i} {node} 0 vddl 0 1" if i == chosen else f"V{prefix}{kind}{i} {node} 0 DC 0")
    return lines


def analog(prefix, ports, blg):
    """One extracted assembly; the shared line is the copy's own top-level node."""
    p = prefix.lower()
    nets = {"BLG_I": blg, "CSEL_0": f"{p}csel0", "CSEL_1": f"{p}csel1", "CSEL_2": f"{p}csel2",
            "IREF": f"{p}iref", "PROG_EN": f"{p}prog_en", "RDATA": f"{p}rdata", "READ_EN": f"{p}read_en",
            "RSEL_0": f"{p}rsel0", "RSEL_1": f"{p}rsel1", "RSEL_2": f"{p}rsel2", "VCLAMP": "vclamp",
            "VDD": "vdd", "VDDH_I": "vddh", "VDDL": "vddl", "VPP": "vpp", "VSS": "0"}
    if set(nets) != set(ports):
        raise ValueError(f"The extracted interface {ports} differs from the assembly's")
    return f"X{prefix}DA {' '.join(nets[port] for port in ports)} demo_analog"


def cell_pairs(tag, cell, meas, inst, prefix=""):
    # The access device's own terminals (drain BL, gate WL, source CN, bulk) and the capacitor
    # card's own terminals: the oxide is measured at the capacitor's CN terminal, which sits
    # behind its own extracted resistance from the access device's CN terminal.
    node = {"cn": cell["cn"], "pl": cell["pl"], "wl": cell["wl"], "bl": cell["bl"], "vb": cell["vb"]}
    lines = []
    for key, (a, b, _) in CB.TERMINAL_PAIRS.items():
        va = f"{inst}.{(cell['cap_cn'] if key == 'ox' and a == 'cn' else node[a]).lower()}"
        vb = f"{inst}.{node[b].lower()}"
        lines.append(f"BD{tag}_{key} d{tag}_{key} 0 V = 'v({va})-v({vb})'")
        meas.append({"name": f"{prefix}{tag}_mx_{key}", "spice": f".meas tran {prefix}{tag}_mx_{key} MAX v(d{tag}_{key})", "unit": "V"})
        meas.append({"name": f"{prefix}{tag}_mn_{key}", "spice": f".meas tran {prefix}{tag}_mn_{key} MIN v(d{tag}_{key})", "unit": "V"})
    return lines


def leg_pairs(meas, nodes, inst):
    lines = []
    for key in LEG_PAIRS:
        # one probe per device finger, each across that card's own extracted terminals
        for i, (a, b) in enumerate(nodes["LEG_TERMS"][key]):
            tag = f"{key}_f{i}"
            lines.append(f"BDL_{tag} dl_{tag} 0 V = 'v({inst}.{a.lower()})-v({inst}.{b.lower()})'")
            meas.append({"name": f"leg_mx_{tag}", "spice": f".meas tran leg_mx_{tag} MAX v(dl_{tag})", "unit": "V"})
            meas.append({"name": f"leg_mn_{tag}", "spice": f".meas tran leg_mn_{tag} MIN v(dl_{tag})", "unit": "V"})
    return lines


def current(instance, blg_node, branches):
    """Current a leg puts on the line: the sum over its BLG_I terminals of the
    star-resistor drops (Ohm's law), positive into the line. The ballast has one
    such terminal, the read switch one per finger."""
    return "+".join(f"(v({instance}.{terminal.lower()})-v({blg_node}))/{ohms:.6g}" for terminal, ohms in branches)


def ammeter(instance):
    """Current through the subcircuit's series ammeter; positive is current into the cell.
    ngspice names a subcircuit-level voltage source's branch vector v.<instance>.<name>."""
    return f"i(v.{instance}.vamc)"


def find(meas, name, quantity, at, unit):
    meas.append(CB.meas("tran", name, quantity, at, unit))


def prog_body(pdk, nodes, body_dir, lib_root, bench, variant):
    selected = ADDRESSES[bench]
    drive = bench.rsplit("_", 1)[1]
    L = [header(f"post-layout program pulse through the routed assembly, selected site {selected}, {drive} gate drive, {variant}",
                body_dir, pdk, lib_root).rstrip()]
    L += shared_supplies() + enables("M", None, 0.0) + selects("M", selected)
    L += CB.edge_lines("cinf")
    if drive == "ride":
        L = [line for line in L if not line.startswith("EVDDH")] + [ride()]
    L.append("BPEN mprog_en 0 V = 'v(vdd)*(af_edge((time-t1)/tr) - af_edge((time-t1-tr-tw)/tr))'")
    L.append(f".param t1={CB.fmt(T1)} tr={CB.fmt(TR)} tw={CB.fmt(TW)}")
    inst = "xmda"
    L.append(analog("M", nodes["PORTS"], "mblg"))
    meas = []
    r, c = selected
    sel = {**nodes["CELLS"][r, c], "cap_cn": nodes["SEL_CN"], "pl": nodes["SEL_PL"]}
    for name, quantity in (("vpp_mid", "v(vpp)"), ("vddh_mid", "v(vddh)"), ("vblg_mid", "v(mblg)"),
                           ("vbl_mid", f"v({inst}.{sel['bl'].lower()})"), ("vpl_mid", f"v({inst}.{sel['pl'].lower()})"),
                           ("vwl_mid", f"v({inst}.{sel['wl'].lower()})"), ("vcn_mid", f"v({inst}.{sel['cn'].lower()})")):
        find(meas, name, quantity, TMID, "V")
    sel_i = ammeter(inst)
    meas.append({"name": "isel_mx", "spice": f".meas tran isel_mx MAX {sel_i}", "unit": "A"})
    meas.append({"name": "isel_mn", "spice": f".meas tran isel_mn MIN {sel_i}", "unit": "A"})
    find(meas, "isel_mid", sel_i, TMID, "A")
    find(meas, "ipg_mid", "v(ipg)", TMID, "A")
    find(meas, "ird_mid", "v(ird)", TMID, "A")
    L.append(f"BIPG ipg 0 V = '{current(inst, 'mblg', nodes['PROG_CURRENT'])}'")
    L.append(f"BIRD ird 0 V = '{current(inst, 'mblg', nodes['READ_CURRENT'])}'")
    L += cell_pairs("sel", sel, meas, inst)
    for cc in range(3):
        if cc != c:
            tag = f"nb{cc}"
            L += cell_pairs(tag, nodes["CELLS"][r, cc], meas, inst)
            find(meas, f"{tag}_vbl_mid", f"v({inst}.{nodes['CELLS'][r, cc]['bl'].lower()})", TMID, "V")
            find(meas, f"{tag}_vcn_mid", f"v({inst}.{nodes['CELLS'][r, cc]['cn'].lower()})", TMID, "V")
    L += leg_pairs(meas, nodes, inst)
    if variant != "st":
        L.append(f"XBD {inst}.{nodes['SEL_CN'].lower()} {inst}.{nodes['SEL_PL'].lower()} af_breakdown en=1 prog=0 dyn=1 ubd=0.5")
        find(meas, "st_end", "v(xbd.st)", CB.TRIG_TMEAS, "1")
    return "\n".join(L) + "\n", meas


def read_body(pdk, nodes, body_dir, lib_root):
    L = [header("post-layout read through the extracted assembly's sense path", body_dir, pdk, lib_root).rstrip()]
    L += shared_supplies()
    meas = []
    for prefix, filament in (("U", None), ("P10K", "p10k"), ("P100K", "p100k")):
        p = prefix.lower()
        L += enables(prefix, 0.0, 1.0) + selects(prefix, (1, 1))
        L.append(analog(prefix, nodes["PORTS"], f"{p}blg"))
        sel = nodes["CELLS"][1, 1]
        if filament:
            L.append(f"R{prefix}PRG x{p}da.{nodes['SEL_CN'].lower()} x{p}da.{nodes['SEL_PL'].lower()} {CB.fmt(R_PROG_ASSUMED[filament])}")
        for key, quantity in (("ird", ammeter(f"x{p}da")), ("vbl", f"v(x{p}da.{sel['bl'].lower()})"),
                              ("vcn", f"v(x{p}da.{nodes['SEL_CN'].lower()})"),
                              ("vsense", f"v(x{p}da.{nodes['SENSE'].lower()})"), ("vrdata", f"v({p}rdata)"),
                              ("vclamp", "v(vclamp)"), ("iref", f"v({p}iref)"),
                              ("leg_ipg", current(f"x{p}da", f"{p}blg", nodes["PROG_CURRENT"])),
                              ("leg_ird", current(f"x{p}da", f"{p}blg", nodes["READ_CURRENT"]))):
            meas.append({"name": f"{p}_{key}", "expr": quantity})
    return "\n".join(L) + "\n", meas


def excl_body(pdk, nodes, body_dir, lib_root):
    L = [header("post-layout mutual exclusion, both legs of the extracted assembly on one bit line",
                body_dir, pdk, lib_root).rstrip()]
    L += shared_supplies()
    meas = []
    for prog_en, read_en in ((0, 0), (1, 0), (0, 1), (1, 1)):
        for level in (0.0, VPP_DEMO):
            tag = f"p{prog_en}r{read_en}_bl{int(level)}"
            p = tag.lower()
            L += enables(tag, float(prog_en), float(read_en)) + selects(tag, (1, 1))
            L.append(f"V{tag}BL {p}blg 0 DC {CB.fmt(level)}")
            L.append(analog(tag, nodes["PORTS"], f"{p}blg"))
            meas.append({"name": f"{tag}_ipg", "expr": current(f"x{p}da", f"{p}blg", nodes["PROG_CURRENT"])})
            meas.append({"name": f"{tag}_ird", "expr": current(f"x{p}da", f"{p}blg", nodes["READ_CURRENT"])})
            meas.append({"name": f"{tag}_vbl", "expr": f"v({p}blg)"})
            meas.append({"name": f"{tag}_vrdata", "expr": f"v({p}rdata)"})
    return "\n".join(L) + "\n", meas


def make_request(bench, measurements, units):
    req = {
        "netlist": "body.spice", "engine": "ngspice", "backend": "batch", "batch": dict(BATCH_OPTS),
        "models": {"pdk": "gf180mcuD", "lib": "libs.tech/ngspice/sm141064.ngspice"},
        "corners": {
            "process": [{"name": n, "sections": [m, cap, res]} for n, m, cap, res in PROCESSES],
            "supply_v": {"VDD": [round(v, 4) for v in VDD_POINTS], "VCLAMP": [round(v, 4) for v in VCLAMP_POINTS]},
            "temperature_c": list(TEMPS)},
        "measurements": measurements,
        "options": {"timeout_s": PER_UNIT_TIMEOUT_S, "keep_artifacts": True, "stage_model_inputs": True},
        "remote": {"hosts": max(1, -(-units // MAX_UNITS_PER_SHARD))},
    }
    if bench.startswith("prog"):
        req["analysis"] = {"kind": "tran", "args": f"{CB.fmt(TSTEP)} {CB.fmt(TSTOP)} uic"}
    else:
        req["analysis"] = {"kind": "op", "args": ""}
    return req


# ---------------------------------------------------------------------------
# Driver
# ---------------------------------------------------------------------------

VARIANTS = {"prog_a11_vdd": ("b1m",), "prog_a11_ride": ("st", "b1m"), "prog_a10_ride": ("st", "b1m"),
            "read": ("",), "excl": ("",)}


def deck_parts(bench, variant, pdk, body_dir, lib_root):
    extraction, nodes = extracted_text(ADDRESSES[bench])
    if bench.startswith("prog"):
        body, measurements = prog_body(pdk, nodes, body_dir, lib_root, bench, variant)
    elif bench == "read":
        body, measurements = read_body(pdk, nodes, body_dir, lib_root)
    else:
        body, measurements = excl_body(pdk, nodes, body_dir, lib_root)
    return extraction, body, measurements


def build(bench, variant, pdk, body_dir, lib_root):
    """Prepare the extraction copy and return the body and measurement definitions."""
    extraction, body, measurements = deck_parts(bench, variant, pdk, body_dir, lib_root)
    (body_dir / "extracted.spice").write_text(extraction)
    return body, measurements


def deck_files(bench, variant, pdk, body_dir):
    """Render the bytes to submit to klt without touching a saved deck."""
    extraction, body, measurements = deck_parts(bench, variant, pdk, body_dir, str(pdk.variant_dir))
    request = make_request(bench, measurements, 45)
    if request["models"]["pdk"] != pdk.variant:
        raise ValueError(f"Requested PDK {request['models']['pdk']} differs from resolved {pdk.variant}")
    return {"extracted.spice": extraction, "body.spice": body,
            "request.json": json.dumps(request, indent=2) + "\n"}


def probe(bench, variant, pdk):
    """ONE typical corner of ONE bench, locally -- a debug aid, not evidence."""
    work = THIS_DIR / ".work" / f"probe-{time.strftime('%Y%m%d-%H%M%S')}-{bench}-{variant}"
    work.mkdir(parents=True)
    os.environ["PDK_ROOT"] = str(pdk.variant_dir.parent)
    body, ms = build(bench, variant, pdk, work, str(pdk.variant_dir))
    (work / "body.spice").write_text(body)
    req = make_request(bench, ms, 45)
    req["backend"] = "local"
    req["corners"]["process"] = req["corners"]["process"][:1]
    req["corners"]["temperature_c"] = [27.0]
    req["corners"]["supply_v"] = {k: [v[1]] for k, v in req["corners"]["supply_v"].items()}
    (work / "request.json").write_text(json.dumps(req, indent=2))
    report, err = CB.run_klt(work / "request.json", work / "klt", "local")
    if report is None or "corners" not in report:
        print(f"probe {bench}/{variant}: klt failed: {err or report}")
        return 1
    c = report["corners"][0]
    print(f"probe {bench}/{variant}: {c['corner_id']} status={c['status']}; work dir {work}")
    for m in c["measurements"]:
        print(f"   {m['name']} = {m['value']}")
    for d in c.get("diagnostics") or []:
        print("   DIAG", json.dumps(d)[:400])
    return 0 if c["status"] == "pass" else 1


def deck_plan(pdk, rid):
    root = THIS_DIR / "corners" / rid
    decks = {}
    for name in expected_decks():
        bench, _, variant = name.partition(".")
        decks[name] = deck_files(bench, variant, pdk, root / name)
    return decks


def spice_hashes(root, paths):
    """Hash each file reached by the model library / wrapper include graph once."""
    hashes = {}
    pending = list(paths)
    while pending:
        path = pending.pop()
        key = path.relative_to(root).as_posix()
        if key in hashes:
            continue
        hashes[key] = CB.sha256(path)
        for line in path.read_text().splitlines():
            fields = line.split()
            if len(fields) < 2:
                continue
            op = fields[0].lower()
            if op in (".include", ".inc") or (op == ".lib" and len(fields) >= 3
                                              and not fields[2].startswith(("$", ";", "*"))):
                target = fields[1].strip("\"'")
                pending.append(Path(os.path.normpath(path.parent / target)))
    return hashes


def digest(content):
    return hashlib.sha256(content.encode()).hexdigest()


def input_fingerprint(pdk, decks):
    libraries = {pdk.variant_dir / json.loads(files["request.json"])["models"]["lib"] for files in decks.values()}
    return {
        "assembly_gds": CB.sha256(GDS), "extracted_spice": CB.sha256(EXTRACTED),
        "pex_report": CB.sha256(ANALOG / "pex/pex_report.json"),
        "wrapper_inputs": spice_hashes(REPO_ROOT, [CB.WRAPPERS]),
        "pdk": {"variant": pdk.variant, "revision": pdk.revision,
                "files": spice_hashes(pdk.variant_dir, [pdk.design_ngspice, *libraries])},
        "decks": {name: {filename: digest(content) for filename, content in files.items()}
                  for name, files in decks.items()},
    }


def check_inputs(root, fingerprint):
    """Check all saved inputs and report receipts before reusing any result."""
    path = root / "inputs.json"
    if not path.is_file():
        return f"no inputs.json under {root.name}"
    if json.loads(path.read_text()) != fingerprint:
        return "the generated decks, requests or model inputs differ from inputs.json"
    for name, files in fingerprint["decks"].items():
        directory = root / name
        report = directory / "report.json"
        if not report.exists():
            continue
        for filename, expected in files.items():
            saved = directory / filename
            if not saved.is_file() or CB.sha256(saved) != expected:
                return f"{name}/{filename} differs from the submitted inputs"
        receipt = directory / "report-inputs.json"
        if not receipt.is_file() or json.loads(receipt.read_text()) != report_receipt(fingerprint, name, report):
            return f"{name}/report.json does not match its submission receipt"
    return None


def report_receipt(fingerprint, name, report):
    inputs = json.dumps(fingerprint, sort_keys=True)
    return {"deck": name, "inputs_sha256": digest(inputs), "report_sha256": CB.sha256(report)}


def tracked(path):
    """Whether git tracks the path (committed evidence is never rewritten)."""
    import subprocess
    return subprocess.run(["git", "-C", str(REPO_ROOT), "ls-files", "--error-unmatch", str(path)],
                          capture_output=True).returncode == 0


def run(pdk, note, resume, benches):
    rid = resume or R.allocate_record_id(THIS_DIR, REPO_ROOT)
    root = THIS_DIR / "corners" / rid
    record = THIS_DIR / "records" / f"{rid}.md"
    if resume and (tracked(record.relative_to(REPO_ROOT)) or tracked(root.relative_to(REPO_ROOT))
                   or ES.manifest_path(REPO_ROOT, "demo-legs-post-layout", rid).exists()):
        print(f"ERROR: {rid} already has committed or published evidence; start a new record", file=sys.stderr)
        return 2
    if resume and not (root / "inputs.json").is_file():
        print(f"ERROR: no inputs.json under {rid}; refusing to resume", file=sys.stderr)
        return 2
    os.environ["PDK_ROOT"] = str(pdk.variant_dir.parent)  # stage the exact resolved model tree
    decks = deck_plan(pdk, rid)
    fingerprint = input_fingerprint(pdk, decks)
    results, rc = {}, 0
    if resume:
        problem = check_inputs(root, fingerprint)
        if problem:
            print(f"ERROR: refusing to resume {rid}: {problem}", file=sys.stderr)
            return 2
        # A resumed summary includes previously submitted benches too.
        benches = [b for b in BENCHES if b in benches or any(
            (root / name / "report.json").exists() for name in expected_decks([b]))]
    else:
        root.mkdir(parents=True, exist_ok=False)
        R.write_once(root / "inputs.json", json.dumps(fingerprint, indent=2) + "\n")
    for bench in benches:
        for variant in VARIANTS[bench]:
            name = f"{bench}.{variant}" if variant else bench
            bdir = root / name
            report_path = bdir / "report.json"
            report, err = None, None
            if bdir.exists() and resume and report_path.is_file() and status_of(report_path) in ("pass", "pass_partial"):
                report = json.loads(report_path.read_text())
            else:
                if bdir.exists():
                    if report_path.is_file() or tracked(bdir.relative_to(REPO_ROOT)):
                        print(f"ERROR: {bdir.relative_to(REPO_ROOT)} holds a report that did not pass; a resume never rewrites "
                              "one -- start a new record", file=sys.stderr)
                        return 2
                    shutil.rmtree(bdir)   # an interrupted attempt that never produced a report
                bdir.mkdir(parents=True)
                for filename, content in decks[name].items():
                    R.write_once(bdir / filename, content)
                t0 = time.time()
                report, err = CB.run_klt(bdir / "request.json", bdir / ".work" / "klt", None)
                if report is not None:
                    text, full_sha = R.klt_report_payload(report, indent=2)
                    R.write_once(bdir / "report.json", text)
                    R.write_once(bdir / "report.json.sha256", full_sha + "\n")
                    receipt = report_receipt(fingerprint, name, report_path)
                    R.write_once(bdir / "report-inputs.json", json.dumps(receipt, indent=2) + "\n")
                env = (report or {}).get("environment", {})
                status = (report or {}).get("status", "submit-error")
                print(f"   {name}: {status} ({time.time()-t0:.0f}s, job {env.get('remote')})"
                      + (f" ERROR {str(err)[:300]}" if err else ""), flush=True)
                if status not in ("pass", "pass_partial"):
                    rc = 1
                    if (report or {}).get("error"):
                        err = str(report["error"])
                    R.write_once(bdir / "submit-error.txt", str(err) + "\n")
            env = (report or {}).get("environment", {})
            results[name] = {"status": (report or {}).get("status", "submit-error"), "remote": env.get("remote"), "error": err,
                             "coverage": coverage(report) if report and "corner_count" in report else None, "report": report}
    summary = render(pdk, rid, results, note, expected=expected_decks())
    if resume and record.exists():
        # Complete the new file before atomically replacing an uncommitted summary.
        with tempfile.TemporaryDirectory(dir=record.parent) as temp:
            staged = Path(temp) / record.name
            staged.write_text(summary)
            staged.replace(record)
    else:
        R.write_once(record, summary)
    rc |= ES.publish_for_runner("demo-legs-post-layout", rid, THIS_DIR / "corners" / rid, REPO_ROOT)
    return rc


def status_of(path):
    try:
        return json.loads(path.read_text()).get("status")
    except (OSError, ValueError):
        return None


# ---------------------------------------------------------------------------
# Analysis and record
# ---------------------------------------------------------------------------

ACCESS = CB.ACCESS_PAIRS
CELL_PAIRS = ("ox",) + ACCESS
PAIR_LABEL = {k: f"{k}: {CB.TERMINAL_PAIRS[k][0].upper()}-{CB.TERMINAL_PAIRS[k][1].upper()}" for k in CB.TERMINAL_PAIRS}
# Candidate 1's assumed oxide breakdown field times its thickness (design/breakdown/breakdown_params.spice)
_BD_PARAMS = dict(re.findall(r"^\.param\s+(\w+)\s*=\s*([0-9.e+-]+)", (CB.BD_DIR / "breakdown_params.spice").read_text(), re.M))
V_BD_ASSUMED = float(_BD_PARAMS["bd_ebd"]) * float(_BD_PARAMS["c1_bd_tox"])


def sci(x):
    return "-" if x is None else f"{x:.3e}"


def voltage(v):
    if v is None:
        return "-"
    return sci(v) if abs(v) < 1e-3 else f"{v:.3f}"


def corners_of(report):
    """{corner_id: (supply, {name: value})} for the corners that passed."""
    out = {}
    for c in report.get("corners", []):
        if c["status"] == "pass":
            out[c["corner_id"]] = (c["supply_v"], {m["name"]: m["value"] for m in c["measurements"]})
    return out


def extreme(table, name, high=True):
    """(value, corner) of the largest / smallest non-None value of one measurement."""
    pts = [(v[name], k) for k, (_, v) in table.items() if v.get(name) is not None]
    return (max(pts) if high else min(pts)) if pts else (None, None)


def span(table, name):
    return extreme(table, name, False)[0], extreme(table, name, True)[0]


def peak(table, tag, key):
    """Largest |V| over the window and corners on one terminal pair, and its corner."""
    hi, at_hi = extreme(table, f"{tag}_mx_{key}")
    lo, at_lo = extreme(table, f"{tag}_mn_{key}", False)
    extrema = [(abs(v), at) for v, at in ((hi, at_hi), (lo, at_lo)) if v is not None]
    return max(extrema, default=(None, None))


def leg_peaks(table):
    """Keep the worst corner of each physical finger and terminal pair."""
    peaks = {}
    for pair in LEG_PAIRS:
        fingers = 5 if pair.startswith(("sw_", "rsw_")) else 1
        for i in range(fingers):
            tag = f"{pair}_f{i}"
            peaks[tag] = peak(table, "leg", tag)
    return peaks


def leg_limit(tag):
    return RATING_33_V if tag.startswith("cl_") else RATING_V


def coverage(report):
    if "corner_count" not in report:
        return "no corner counts returned"
    counts = {k: report.get(k) for k in ("corner_count", "passed", "failed", "errored", "inconclusive")}
    return f"corners requested {counts['corner_count']}, passed {counts['passed']}, failed {counts['failed']}, " \
           f"errored {counts['errored']}, inconclusive {counts['inconclusive']}"


def analyze_prog(table, sites, selected, drive):
    """Compliance, stresses and disturb of one program variant over its corners."""
    r, c = selected
    out = {"selected": selected, "geom": sites[selected]["geom"], "drive": drive, "n": len(table),
           "compliance": extreme(table, "isel_mx"), "isel_mid": span(table, "isel_mid"),
           "levels": {k: span(table, k) for k in ("vpp_mid", "vddh_mid", "vblg_mid", "vbl_mid", "vpl_mid", "vwl_mid", "vcn_mid")},
           "ipg_mid": span(table, "ipg_mid"), "ird_mid": span(table, "ird_mid"),
           "sel": {k: peak(table, "sel", k) for k in CELL_PAIRS}, "st_end": extreme(table, "st_end"),
           "nb": {}, "legs": leg_peaks(table), "failures": []}
    for cc in range(3):
        if cc != c:
            tag = f"nb{cc}"
            out["nb"][f"({r}, {cc}) {sites[r, cc]['geom']}"] = {
                "pairs": {k: peak(table, tag, k) for k in CELL_PAIRS}, "vbl_mid": span(table, f"{tag}_vbl_mid"),
                "vcn_mid": span(table, f"{tag}_vcn_mid")}
    if out["compliance"][0] is not None and out["compliance"][0] > I_TARGET_MAX_ASSUMED:
        out["failures"].append(f"compliance: selected-cell current {sci(out['compliance'][0])} A exceeds "
                               f"I_target_max = {I_TARGET_MAX_ASSUMED:.0e} A at `{out['compliance'][1]}`")
    if out["st_end"][0] is not None and out["st_end"][0] > 0.5:
        out["failures"].append(f"breakdown: the element latched (st_end = {out['st_end'][0]:.3f}) at `{out['st_end'][1]}`")
    # every same-row access device's gate rides on VDDH_I under the ride drive: that overstress
    # is the one PR #599 records; it is reported, not counted as a new failure
    ride_pairs = {"gb", "wc", "wb"} if drive == "ride" else set()
    for who, pairs in (("selected", out["sel"]), *((w, nb["pairs"]) for w, nb in out["nb"].items())):
        for k in ACCESS:
            v, at = pairs[k]
            if v is not None and abs(v) > RATING_V and k not in ride_pairs:
                out["failures"].append(f"access rating: {who} {k} reaches {v:.3f} V > {RATING_V:g} V at `{at}`")
    over = [(k, (v, at), leg_limit(k)) for k, (v, at) in out["legs"].items()
            if v is not None and v > leg_limit(k)]
    if over:
        out["failures"].append("leg rating (6.0 V tier, 3.3 V for the clamp): " + "; ".join(
            f"{k} {v:+.3f} V > {limit:g} V `{at}`" for k, (v, at), limit in over))
    return out


def analyze_read(table):
    out = {"n": len(table), "rows": [], "failures": []}
    for side, want in (("u", "intact"), ("p10k", "programmed 10 kohm (ASSUMED)"), ("p100k", "programmed 100 kohm (ASSUMED)")):
        ird = extreme(table, f"{side}_ird")
        lo, at_lo = extreme(table, f"{side}_ird", False)
        vbl = span(table, f"{side}_vbl")
        margin = min(((v[f"{side}_ird"] / IREF, k) for k, (_, v) in table.items() if v.get(f"{side}_ird") is not None),
                     default=(None, None))
        missing = sum(v.get(f"{side}_vrdata") is None for _, v in table.values())
        if missing:
            out["failures"].append(f"read: {want} has no RDATA measurement at {missing}/{len(table)} corners")
        wrong = [k for k, (supply, v) in table.items() if v.get(f"{side}_vrdata") is not None
                 and (v[f"{side}_vrdata"] > supply["VDD"] / 2) != (side != "u")]
        out["rows"].append({"side": want, "ird_max": ird, "ird_min": (lo, at_lo), "vbl": vbl, "margin_min": margin,
                            "vsense": span(table, f"{side}_vsense"), "wrong": wrong})
        if wrong:
            out["failures"].append(f"read: {want} decided wrong at {len(wrong)}/{len(table)} corners, first `{wrong[0]}`")
    out["leg_leak"] = {"program": extreme(table, "u_leg_ipg"), "read": extreme(table, "u_leg_ird")}
    return out


EXCL_STATES = ((0, 0), (1, 0), (0, 1), (1, 1))


def analyze_excl(table):
    """Exclusion in both current directions: at BL = 0 V the enabled leg sources more than
    DRIVE_THRESHOLD into the line and, at BL = VPP, no leg does; a leg that must be OFF
    (disabled, or both enables asserted) carries less than DRIVE_THRESHOLD either way."""
    rows, bad, off_leak, on_min = [], [], (0.0, None), {"program": (None, None), "read": (None, None)}
    for lab, (_, v) in table.items():
        ok = True
        for st in EXCL_STATES:
            for level in (0, 6):
                tag = f"p{st[0]}r{st[1]}_bl{level}"
                ip, ir = v.get(f"{tag}_ipg"), v.get(f"{tag}_ird")
                if ip is None or ir is None:
                    ok, _ = False, bad.append((lab, tag, "no value"))
                    continue
                # An enabled leg is tested for its drive direction: at BL = 0 V it sources above the
                # threshold, at BL = VPP it does not. A leg that must be OFF is tested by magnitude:
                # current in either direction above the threshold is a failure.
                want = (st == (1, 0), st == (0, 1))
                good = True
                for cur, enabled in ((ip, want[0]), (ir, want[1])):
                    if enabled:
                        good &= (cur > DRIVE_THRESHOLD) if level == 0 else not cur > DRIVE_THRESHOLD
                    else:
                        good &= abs(cur) <= DRIVE_THRESHOLD
                if not good:
                    ok = False
                    bad.append((lab, tag, f"prog={ip:.3e} read={ir:.3e}"))
                for name, cur, enabled in (("program", ip, want[0]), ("read", ir, want[1])):
                    if not enabled:
                        if abs(cur) > off_leak[0]:
                            off_leak = (abs(cur), f"`{lab}` {tag} {name} leg")
                    elif level == 0 and (on_min[name][0] is None or cur < on_min[name][0]):
                        on_min[name] = (cur, f"`{lab}` {tag}")
        rows.append((lab, ok))
    return {"rows": rows, "bad": bad, "off_leak": off_leak, "on_min": on_min, "n": len(table)}


def render_prog(name, a):
    r, c = a["selected"]
    L = [f"### `{name}`: selected ({r}, {c}) {a['geom']}, {a['drive']} gate drive, {a['n']} corners", "",
         "| quantity | worst | at corner | limit |", "|---|---:|---|---|"]
    v, at = a["compliance"]
    comparison = "-" if v is None else ("within" if v <= I_TARGET_MAX_ASSUMED else "EXCEEDED")
    L.append(f"| selected-cell current, peak | {sci(v)} A | `{at or '-'}` | "
             f"I_target_max {I_TARGET_MAX_ASSUMED:.0e} A: {comparison} |")
    lo, hi = a["isel_mid"]
    L.append(f"| selected-cell current, mid-pulse | {sci(lo)} .. {sci(hi)} A | -- | -- |")
    for key, label in (("vpp_mid", "VPP"), ("vddh_mid", "VDDH_I"), ("vblg_mid", "BLG_I"), ("vbl_mid", "selected BL"),
                       ("vpl_mid", "selected PL"), ("vwl_mid", "selected WL"), ("vcn_mid", "selected CN")):
        lo, hi = a["levels"][key]
        L.append(f"| {label}, mid-pulse | {voltage(lo)} .. {voltage(hi)} V | -- | -- |")
    if a["st_end"][0] is not None:
        L.append(f"| breakdown state after the pulse (`st_end`, max) | {a['st_end'][0]:.3f} | `{a['st_end'][1]}` | 1 = latched; "
                 f"V_bd = {V_BD_ASSUMED:g} V ASSUMED |")
    L += ["", "Terminal stresses (largest |V| over the pulse window and corners; `!` = over the 6.0 V access rating, "
          "`(ride)` = the word-line overstress the ride convention carries on every same-row access device):", "",
          "| device | " + " | ".join(PAIR_LABEL[k] for k in CELL_PAIRS) + " |",
          "|---|" + "---:|" * len(CELL_PAIRS)]

    def row(who, pairs):
        cells = []
        for k in CELL_PAIRS:
            v, at = pairs[k]
            mark = "!" if k in ACCESS and v is not None and abs(v) > RATING_V else ""
            ride = " (ride)" if mark and k in ride_pairs else ""
            cells.append(f"{v:+.3f}{mark}{ride}" if v is not None else "-")
        return f"| {who} | " + " | ".join(cells) + " |"
    ride_pairs = {"gb", "wc", "wb"} if a["drive"] == "ride" else set()
    L.append(row(f"selected ({r}, {c}) {a['geom']}", a["sel"]))
    for who, nb in a["nb"].items():
        L.append(row(f"neighbour {who}", nb["pairs"]))
    L.append("")
    L.append("Peak and corner of every `!` cell: " + "; ".join(
        f"{who} {k} {pairs[k][0]:+.3f} V `{pairs[k][1]}`"
        for who, pairs in (("selected", a["sel"]), *((w, nb["pairs"]) for w, nb in a["nb"].items()))
        for k in ACCESS if pairs[k][0] is not None and abs(pairs[k][0]) > RATING_V) + ".")
    L += ["", "Same-row disturb by geometry (mid-pulse levels of the two unselected neighbours under their actual BL and PL biases):", "",
          "| neighbour | BL mid (V) | CN mid (V) | capacitor stress peak \\|PL - CN\\| (V) | access pair peak (V) |", "|---|---:|---:|---:|---:|"]
    for who, nb in a["nb"].items():
        ox = nb["pairs"]["ox"][0]
        acc = max((abs(nb["pairs"][k][0]) for k in ACCESS if nb["pairs"][k][0] is not None), default=None)
        bl_lo, bl_hi = nb["vbl_mid"]
        cn_lo, cn_hi = nb["vcn_mid"]
        L.append(f"| {who} | {voltage(bl_lo)} .. {voltage(bl_hi)} | {voltage(cn_lo)} .. {voltage(cn_hi)} | "
                 f"{voltage(ox)} | {voltage(acc)} |")
    L += ["", "Leg terminal stresses by finger (6.0 V switches and shifter, 3.3 V clamp):", "",
          "| pair | peak (V) | at corner | rating |", "|---|---:|---|---|"]
    for tag, (v, at) in a["legs"].items():
        limit = leg_limit(tag)
        L.append(f"| `{tag}` | {v:.3f} | `{at}` | {'over ' if v > limit else ''}{limit:g} V |"
                 if v is not None else f"| `{tag}` | - | - | {limit:g} V |")
    L += ["", "Failures against the limits: " + ("**none**." if not a["failures"] else "")]
    L += [f"  - {f}" for f in a["failures"]]
    return "\n".join(L)


def render_read(a):
    L = ["| side | read current, max (A) | read current, min (A) | BL (V) | SENSE (V) | margin I_read / I_ref, min | wrong RDATA |",
         "|---|---:|---:|---|---|---:|---|"]
    for row in a["rows"]:
        margin, corner = row["margin_min"]
        margin_text = f"{margin:.3g} at `{corner}`" if margin is not None else "-"
        L.append(f"| {row['side']} | {sci(row['ird_max'][0])} at `{row['ird_max'][1]}` | {sci(row['ird_min'][0])} at `{row['ird_min'][1]}` | "
                 f"{voltage(row['vbl'][0])} .. {voltage(row['vbl'][1])} | {voltage(row['vsense'][0])} .. {voltage(row['vsense'][1])} | "
                 f"{margin_text} | {len(row['wrong'])}/{a['n']} |")
    leak = a["leg_leak"]
    L += ["", f"- Program-leg leakage into the line during a read (max over corners): **{sci(leak['program'][0])} A** at `{leak['program'][1]}`.",
          "- Failures against the limits: " + ("**none**: RDATA is 0 on the intact site and 1 on both programmed sites at every corner."
                                                 if not a["failures"] else "")]
    L += [f"  - {f}" for f in a["failures"]]
    return "\n".join(L)


def render_excl(a):
    n_ok = sum(1 for _, ok in a["rows"] if ok)
    L = [f"- Corners where every state and bit-line level matched the exclusive-drive pattern: **{n_ok}/{len(a['rows'])}** "
         f"(8 cases per corner; a leg drives above {DRIVE_THRESHOLD:.0e} A sourced into the line).",
         f"- Largest absolute current through a disabled leg: **{sci(a['off_leak'][0])} A** at {a['off_leak'][1]}.",
         f"- Smallest current through a leg that should be ON with the line at 0 V: program **{sci(a['on_min']['program'][0])} A** at "
         f"{a['on_min']['program'][1]}; read **{sci(a['on_min']['read'][0])} A** at {a['on_min']['read'][1]}."]
    if a["bad"]:
        L.append("- **Violations / unresolved cases**:")
        L += [f"  - `{lab}` `{t}`: {msg}" for lab, t, msg in a["bad"][:40]]
        if len(a["bad"]) > 40:
            L.append(f"  - ... {len(a['bad']) - 40} more")
    else:
        L.append("- No violations: in no corner, state or bit-line level did both legs drive the line, and (PROG_EN, READ_EN) = (1, 1) "
                 "left both legs OFF.")
    return "\n".join(L)


def per_corner(table, columns, fmt=lambda v: sci(v)):
    L = ["| corner | " + " | ".join(columns) + " |", "|---|" + "---:|" * len(columns)]
    for lab, (_, v) in table.items():
        L.append(f"| `{lab}` | " + " | ".join(fmt(v[c]) if v.get(c) is not None else "-" for c in columns) + " |")
    return "\n".join(L)


def job_summary(remote):
    """The fleet job ids and run coverage of one deck's remote block, without the per-job records."""
    if not isinstance(remote, dict):
        return f"job `{remote}`"
    jobs = remote.get("job_ids") or [j.get("job_id") for j in remote.get("fleet") or []]
    run = remote.get("run") or {}
    done = f"{run.get('completed_units')}/{run.get('total_units')} units" if run else ""
    return f"jobs `{', '.join(jobs)}`" + (f", {done}" if done else "")


def expected_decks(benches=BENCHES):
    return [f"{b}.{v}" if v else b for b in benches for v in VARIANTS[b]]


def render(pdk, rid, results, note, expected=None):
    sites = cells(cards(EXTRACTED.read_text()))
    out = [f"# Post-layout demo legs record `{rid}`", "",
           f"Generated {time.strftime('%Y-%m-%d %H:%M')} from `{R.git_short_sha(REPO_ROOT)} "
           f"{'(dirty)' if R.git_is_dirty(REPO_ROOT) else ''}` on `{os.uname().nodename}`.", ""]
    if note:
        out += [f"Note: {note}", ""]
    pex = json.loads((ANALOG / "pex/pex_report.json").read_text())
    ext = pex["extraction"]
    out += ["## Inputs", "",
            f"- Routed analog assembly: `{GDS.relative_to(REPO_ROOT)}` sha256 `{CB.sha256(GDS)}` (layout/demo_analog: the committed "
            f"`demo_legs` and `array_3x3` streams, legs' `BLG_I` joined to the array's `BLG_I` channel, legs' `VSS` to the array's "
            f"`VSS` channel, the array's `PLG_I` tied to `VSS` by one Metal5 riser; LVS match, 17/17 same-named pins)",
            f"- Extraction: `{EXTRACTED.relative_to(REPO_ROOT)}` sha256 `{CB.sha256(EXTRACTED)}` -- klt extract, deck gf180mcu, "
            f"poly_res = 2k, {ext['device_count']} devices, {ext['net_count']} nets, lumped series R per net terminal, net-to-substrate "
            f"and overlap coupling C, body_bias `{pex['body_bias']['status']}`",
            "- Deck copy of the extraction: anonymous nets renamed (`$` does not survive klt's print block); the ballast bound to "
            "`ppolyf_u_2k_6p0`; the nine extracted linear capacitor cards (4.4 fF/um^2 x W x L) re-bound to the PDK `cap_nmos_03v3` "
            "model at the drawn geometry (1.0 / 2.0 x 0.28 um), the committed cell model; a 0 V source in series with the selected "
            "cell's bit-line star resistor -- the branch ammeter, present in every variant; the selected capacitor's terminals "
            "exposed for the parallel breakdown element (`XBD`, as the schematic wrapper attaches it).",
            f"- Breakdown parameters: `{CB.BD_DIR.relative_to(REPO_ROOT) / 'breakdown_params.spice'}` sha256 "
            f"`{CB.sha256(CB.BD_DIR / 'breakdown_params.spice')}` (ASSUMED)", "",
            "## Assumptions", "",
            f"- Demo bias: BL-driven, VPP = {VPP_DEMO} V; pulse {TW*1e6:g} us after {T1*1e6:g} us with {TR*1e9:g} ns C-infinity edges "
            f"(the program-bias study's stress definition; equals SPI PULSE_WIDTH = {round(TW/50e-9)} clk cycles at 20 MHz).",
            "- Gate drive: `vdd` holds VDDH_I = VDD (3.3 V nominal), the only bias a 6 V-class level shifter can hold; `ride` "
            "raises VDDH_I to VDD + VPP over the pulse (the study's convention). The six `ls_hv06` shifters are the extracted "
            "devices, driven by ideal VDDL-level selects (the digital macro is not extracted); VDDL tracks VDD.",
            f"- Compliance: I_target_max = {I_TARGET_MAX_ASSUMED*1e3:g} mA (spec/leg-design-record.md section 2, ASSUMED).",
            f"- Access-device rating {RATING_V:g} V applied to every 6 V device terminal pair, cells and legs alike; "
            f"{RATING_33_V:g} V to the read clamp (nfet_03v3, the 3.3 V NMOS class in the pinned sm141064.ngspice model).",
            f"- Programmed state: ASSUMED filament of {', '.join(f'{v/1e3:g} kohm' for v in R_PROG_ASSUMED.values())}; "
            f"V_bd = {V_BD_ASSUMED:g} V for Candidate 1, ASSUMED.",
            f"- `I_ref` = {IREF*1e6:g} uA, `VCLAMP` = {VCLAMP_NOM:g} V, bench-supplied; no on-die reference.",
            "- Process corners only; no Monte Carlo.", ""]
    out += ["## Benches", ""]
    for name, res in results.items():
        out.append(f"- `{name}`: status **{res['status']}**, {res.get('coverage') or 'no report'}, "
                   f"{job_summary(res.get('remote'))}" + (f", error: {res['error']}" if res.get("error") else ""))
    out.append("")
    failed = [n for n, r in results.items() if r["status"] not in ("pass", "pass_partial")]
    if failed:
        out += ["## Outcome", "", f"**Incomplete: {', '.join(f'`{f}`' for f in failed)} did not pass every corner.** "
                                  "Sections below cover the corners that passed; the single-corner local probes (README) are "
                                  "debug aids, not evidence.", ""]
    else:
        # the coverage statement is derived from the decks that ran and the corners that completed
        absent = [n for n in (expected if expected is not None else expected_decks()) if n not in results]
        ran = sum(r["report"].get("passed", 0) for r in results.values() if r.get("report"))
        asked = sum(r["report"].get("corner_count", 0) for r in results.values() if r.get("report"))
        partial = [n for n, r in results.items() if r["status"] == "pass_partial"]
        text = f"Decks run: {len(results)} ({', '.join(f'`{n}`' for n in results)}); corners passed {ran} of {asked} requested."
        if absent:
            text += f" **Not run in this record: {', '.join(f'`{n}`' for n in absent)}.**"
        if partial:
            text += f" **Partial coverage (`pass_partial`): {', '.join(f'`{n}`' for n in partial)}.**"
        out += ["## Outcome", "", text + " Limits are those of `spec/leg-design-record.md` and the "
                                  "program-bias study; a failure is a finding to record, not a reason to widen a limit.", ""]
    for name, res in results.items():
        report = res.get("report")
        if not report:
            continue
        table = corners_of(report)
        out += [f"## `{name}`", "", coverage(report) + ".", ""]
        diagnostics = {}
        for corner in report.get("corners", []):
            for diag in corner.get("diagnostics") or []:
                code = diag.get("code", "diagnostic")
                diagnostics.setdefault(code, (corner["corner_id"], diag.get("message", "")))
        if report.get("error"):
            out += [f"Submission error: {report['error']}", ""]
        for code, (corner, message) in diagnostics.items():
            out.append(f"- `{code}` at `{corner}` (first occurrence): {message}")
        if not any(value is not None for _, values in table.values() for value in values.values()):
            out += ["No measurements from passing corners.", ""]
            continue
        if name.startswith("prog"):
            bench, variant = name.split(".")
            a = analyze_prog(table, sites, ADDRESSES[bench], bench.rsplit("_", 1)[1])
            out += [render_prog(name, a), "", "Per corner:", "",
                    per_corner(table, ["isel_mx", "isel_mid", "sel_mx_ox", "sel_mx_cj", "sel_mx_gb",
                                       *[f"nb{cc}_mx_ox" for cc in range(3) if cc != ADDRESSES[bench][1]], "st_end"]), ""]
        elif name == "read":
            a = analyze_read(table)
            out += [render_read(a), "", "Per corner:", "",
                    per_corner(table, ["u_ird", "p10k_ird", "p100k_ird", "u_vbl", "p10k_vbl", "p100k_vbl", "u_vsense", "p10k_vsense"]), ""]
        else:
            a = analyze_excl(table)
            out += [render_excl(a), "", "Per corner (currents into the line, A):", "",
                    per_corner(table, [f"p{p}r{r}_bl{level}_{leg}" for p, r in EXCL_STATES for level in (0, 6) for leg in ("ipg", "ird")]), ""]
    return "\n".join(out) + "\n"


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--pdk-root", default=None)
    ap.add_argument("--probe", metavar="BENCH[/VARIANT]", help="one typical corner locally, records nothing")
    ap.add_argument("--note", default=None)
    ap.add_argument("--resume", default=None, metavar="RECORD_ID")
    ap.add_argument("--render-only", default=None, metavar="RECORD_ID",
                    help="re-render an existing record from its decks' saved reports; submits nothing")
    ap.add_argument("--benches", default=",".join(BENCHES))
    args = ap.parse_args()
    try:
        pdk = P.resolve_pdk(args.pdk_root)
    except P.PDKNotFoundError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2
    if args.probe:
        bench, _, variant = args.probe.partition("/")
        return probe(bench, variant or VARIANTS[bench][0] or "st", pdk)
    if args.render_only:
        return render_only(pdk, args.render_only, args.note)
    benches = [b for b in args.benches.split(",") if b]
    unknown = [b for b in benches if b not in BENCHES]
    if unknown:
        ap.error(f"unknown benches {unknown}")
    return run(pdk, args.note, args.resume, benches)


def render_only(pdk, rid, note):
    """Re-render `records/<rid>.md` from every deck's saved report.

    After a run publishes, the evidence store moves the decks' files from
    corners/<rid>/ to its scratch directory (ES.scratch_dir); both are read."""
    record = THIS_DIR / "records" / f"{rid}.md"
    if record.exists() or tracked(record.relative_to(REPO_ROOT)):
        print(f"ERROR: record {rid} already exists; start a new record", file=sys.stderr)
        return 2
    roots = [THIS_DIR / "corners" / rid, ES.scratch_dir(REPO_ROOT, "demo-legs-post-layout", rid)]
    root = next((r for r in roots if (r / "inputs.json").is_file()), None)
    if root is None:
        print(f"ERROR: no inputs.json for {rid}; refusing to re-render", file=sys.stderr)
        return 2
    problem = check_inputs(root, input_fingerprint(pdk, deck_plan(pdk, rid)))
    if problem:
        print(f"ERROR: refusing to re-render: {problem}", file=sys.stderr)
        return 2
    results = {}
    for bench in BENCHES:
        for variant in VARIANTS[bench]:
            name = f"{bench}.{variant}" if variant else bench
            path = root / name / "report.json"
            if not path.is_file():
                continue
            report = json.loads(path.read_text())
            env = report.get("environment", {})
            results[name] = {"status": report.get("status", "submit-error"), "remote": env.get("remote"), "error": None,
                             "coverage": coverage(report), "report": report}
    if not results:
        print(f"ERROR: no deck report for {rid} under either root; nothing written", file=sys.stderr)
        return 2
    R.write_once(record, render(pdk, rid, results, note, expected=expected_decks()))
    print(f"re-rendered {record.relative_to(REPO_ROOT)} from {len(results)} deck report(s)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
