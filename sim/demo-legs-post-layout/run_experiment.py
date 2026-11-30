#!/usr/bin/env python3
"""sim/demo-legs-post-layout/run_experiment.py -- post-layout record of the Run 3 demo legs.

Four benches drive the extracted demo_legs netlist (layout/demo_legs/pex,
klt extract: lumped series R per net terminal, net-to-substrate and overlap
coupling C, every body biased) inside the nine-bit arrangement PR #599 sizes:
a checkerboard 3 x 3 Region I matrix of Candidate 1 cells, one committed
pg_n06 pass gate per column (BLG_I to BL_c) and per row (PLG_I return), the
selected WL at the VDDH_I on-bias. Cells and pass gates are the committed
schematic netlists; only the legs carry layout parasitics.

prog_a11 / prog_a10  one VPP pulse through the extracted program leg at the
                     demo bias, selected site (1,1) [Gmin] then (1,0) [G2x],
                     stock and breakdown-element selected cell, with the two
                     unselected same-row neighbours observed on both.
read                 the extracted read leg on an intact and two assumed-
                     filament programmed selected sites.
excl                 both enables in every state with the bit line held at 0 V
                     and at VPP; the current each leg puts on the line.

Everything conditional on the assumed breakdown parameters and the assumed
programmed-state resistances is labelled so in the record. stdlib only; the
harness (sim/harness) and sim/cell-breakdown-model are used as libraries.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import sys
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

EXTRACTED = REPO_ROOT / "layout/demo_legs/pex/extracted.spice"
NETLISTS = REPO_ROOT / "design/netlists"
BENCHES = ("prog_a11_vdd", "prog_a11_ride", "prog_a10_ride", "read", "excl")
ADDRESSES = {"prog_a11_vdd": (1, 1), "prog_a11_ride": (1, 1), "prog_a10_ride": (1, 0)}
# Selector gate drive during the pulse. `vdd`: the read on-bias (VDDH_I = VDD)
# held through it, the only bias a 6 V-class level shifter can hold.
# `ride`: the program-bias study's convention -- pass-gate gates and the
# selected WL ride on VPP with the on-bias added, so every NMOS gate keeps
# its read-time Vgs while its source is at VPP.
GATE_DRIVE = {"vdd": "VDDH_I = VDD (read on-bias) held through the pulse",
              "ride": "VDDH_I = VDD + VPP during the pulse (program-bias study convention)"}

# --- demo bias and assumptions (each is repeated in the record) -------------
VPP_DEMO = 6.0          # V, top of the 6 V device tier (PR #599, BL-driven baseline)
VDD_NOM = 3.3           # V, host logic supply
VCLAMP_NOM = 1.8        # V, bench-supplied read clamp gate
IREF = 1e-6             # A, bench-supplied reference current
VDD_POINTS = (VDD_NOM * 0.9, VDD_NOM, VDD_NOM * 1.1)
VCLAMP_POINTS = (VCLAMP_NOM * 0.9, VCLAMP_NOM, VCLAMP_NOM * 1.1)
# The program-bias study's stress pulse and edge (sim/program-bias-scheme).
T1, TR, TW = CB.TRIG_T1, CB.TRIG_TR, CB.TRIG_TW
TSTEP, TSTOP = CB.TRIG_TSTEP, CB.TRIG_TSTOP
TMID = CB.TRIG_TMID
# Drawn Region I geometry at Amin access (layout/README.md), both capacitor levels.
GEOMETRY = {"Gmin": "wcap=1.0u", "G2x": "wcap=2.0u"}
ACCESS_DRAWN = "lcap=0.28u wacc=0.42u lacc=0.70u"
R_PROG_ASSUMED = {"p10k": 10e3, "p100k": 100e3}   # ohm, ASSUMED filament (no breakdown model)
I_TARGET_MAX_ASSUMED = 1e-3                      # A, spec/leg-design-record.md section 2 (assumed)
RATING_V = CB.ACCESS_RATING_V[1]                 # 6.0 V, nfet_06v0 / pfet_06v0
DRIVE_THRESHOLD = 1e-6                           # A, a leg "drives" the line above this (exclusion)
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
# The extracted legs: anonymous nets resolved by device identity
# ---------------------------------------------------------------------------

MODELS = ("nfet_03v3", "pfet_03v3", "nfet_06v0", "pfet_06v0", "ppolyf_u_2k_6p0")


NAMED = ("RB_TOP", "PG", "PGB", "PON", "PONB", "CS", "RON", "PIN", "SENSE")


def extracted_text():
    """The deck's copy of the extraction: the ballast bound to its 6.0 V-area model
    (klt's deck names the base class) and the nine observed internal nets carried
    under their schematic names, because `$` does not survive klt's print block."""
    raw = EXTRACTED.read_text()
    if raw.count(" ppolyf_u_2k ") != 1:
        raise ValueError("Expected exactly one ballast card in the extracted netlist")
    text = raw.replace(" ppolyf_u_2k ", " ppolyf_u_2k_6p0 ")
    nodes = leg_nodes(cards(text), text.splitlines())
    for key in NAMED:
        text = re.sub(r"\\\$" + nodes[key][1:] + r"(?!\d)", "N_" + key, text)
    return text, {key: "N_" + key for key in NAMED} | {k: v for k, v in nodes.items() if k.endswith("CURRENT")}


def hub(node):
    """The net's hub name behind a star-resistor terminal (BLG_I__t3 -> BLG_I)."""
    return node.replace("\\", "").split("__")[0]


def esc(name):
    return name.replace("$", "\\$")


def cards(text):
    out = []
    for line in text.splitlines():
        words = line.split()
        if words and words[0] == "+":
            out[-1] += " " + " ".join(words[1:])
        elif words and words[0].startswith("X$"):
            out.append(line)
    devices = []
    for card in out:
        words = card.split()
        model = next(w for w in words if w in MODELS)
        index = words.index(model)
        params = dict(w.split("=", 1) for w in words[index + 1:] if "=" in w)
        devices.append({"name": words[0], "nodes": words[1:index], "model": model, **params})
    return devices


def leg_nodes(devices, cards_text):
    """Schematic node names of the extracted legs' 6 V devices, found by size and return net."""
    def width(d):
        return float(d["W"].rstrip("U"))

    def hubs(d):
        return tuple(hub(n) for n in d["nodes"])

    def by(model, w):
        return [d for d in devices if d["model"] == model and abs(width(d) - w) < 1e-9]

    # Five 4 um fingers make the 20 um program switch. The extraction keeps each
    # finger's own drain/source assignment, so a channel is an unordered pair.
    fingers = by("pfet_06v0", 4.0)
    channels = {frozenset((hubs(d)[0], hubs(d)[2])) for d in fingers}
    gates = {hubs(d)[1] for d in fingers}
    if len(fingers) != 5 or len(channels) != 1 or len(gates) != 1:
        raise ValueError("Program switch fingers do not share one set of terminals")
    pg = gates.pop()
    vpp = {hubs(d)[3] for d in fingers}.pop()
    rb_top, = channels.pop() - {vpp}
    pullups = {hubs(d)[:2] for d in by("pfet_06v0", 0.5)}
    pgb, = {g for d, g in pullups if d == pg}
    # The read switch's fingers put BLG_I in their channel; the shifter
    # pull-downs connect PG or PGB to VSS.
    nfet = by("nfet_06v0", 2.0)
    read_switch = [d for d in nfet if "BLG_I" in (hubs(d)[0], hubs(d)[2])]
    pulldowns = {hubs(d)[:2] for d in nfet if d not in read_switch}
    pon, = {g for d, g in pulldowns if d == pg}
    ponb, = {g for d, g in pulldowns if d == pgb}
    ballast, = [d for d in devices if d["model"].startswith("ppolyf")]
    if hub(ballast["nodes"][0]) != "BLG_I" or hub(ballast["nodes"][1]) != rb_top:
        raise ValueError("Ballast is not between BLG_I and the switch output")
    cs = set().union(*({hubs(d)[0], hubs(d)[2]} for d in read_switch)) - {"BLG_I"}
    ron = {hubs(d)[1] for d in read_switch}
    if len(read_switch) != 5 or len(cs) != 1 or len(ron) != 1:
        raise ValueError("Read switch terminals are not unique")
    clamp, = [d for d in devices if d["model"] == "nfet_03v3" and width(d) == 4.0]
    sense, = {hubs(d)[0] for d in devices if d["model"] == "pfet_03v3"
              and width(d) == 4.0 and hubs(d)[0] != hubs(clamp)[0]}
    # ngspice cannot address a resistor inside a subcircuit by name; each leg's
    # BLG_I current is read across the star resistor at its own switch terminal.
    star = {}
    for line in cards_text:
        words = line.split()
        if words and words[0].startswith("RBLG_I_t"):
            star[words[0]] = (words[1].replace("\\", ""), float(words[3]))
    return {"RB_TOP": rb_top, "PG": pg, "PGB": pgb, "PON": pon, "PONB": ponb, "VPP": vpp,
            "CS": cs.pop(), "RON": ron.pop(), "PIN": hubs(clamp)[0], "SENSE": sense,
            "PROG_CURRENT": star["RBLG_I_t" + ballast["nodes"][0].split("__t")[1]],
            "READ_CURRENT": star["RBLG_I_t" + read_switch[0]["nodes"][2].split("__t")[1]]}


# ---------------------------------------------------------------------------
# Decks
# ---------------------------------------------------------------------------

LEG_PINS = "BLG_I IREF PROG_EN RDATA READ_EN VCLAMP VDD VPP VSS"


def header(title, body_dir, pdk, lib_root):
    lines = [CB.body_header(pdk, body_dir, title, CANDIDATE, "progc", lib_root).rstrip()]
    for target in (NETLISTS / "cell_candidate1.spice", NETLISTS / "pg_n06.spice", body_dir / "extracted.spice"):
        lines.append(f".include {CB.rel_from(body_dir, target)}")
    return "\n".join(lines) + "\n"


def shared_supplies():
    """One swept supply per corner axis, shared by every copy in the deck."""
    return ["VDD vdd 0 DC 3.3", "EVDDH vddh 0 vdd 0 1",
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


def leg(prefix, nodes):
    p = prefix.lower()
    pins = [f"{p}blg", f"{p}iref", f"{p}prog_en", f"{p}rdata", f"{p}read_en", "vclamp",
            "vdd", "vpp", "0"]
    return f"X{prefix}LEG {' '.join(pins)} demo_legs"


def matrix(prefix, selected, variant):
    """Nine Candidate 1 sites, three column and three row pg_n06 pass gates."""
    p = prefix.lower()
    r, c = selected
    lines, cells = [], {}
    for cc in range(3):
        lines.append(f"X{prefix}PC{cc} {p}blg {p}cg{cc} {p}bl{cc} 0 pg_n06")
        lines.append(f"E{prefix}CG{cc} {p}cg{cc} 0 vddh 0 1" if cc == c else f"V{prefix}CG{cc} {p}cg{cc} 0 DC 0")
    for rr in range(3):
        lines.append(f"X{prefix}PR{rr} {p}plg {p}rg{rr} {p}pl{rr} 0 pg_n06")
        for role in ("RG", "WL"):
            node = f"{p}{role.lower()}{rr}"
            lines.append(f"E{prefix}{role}{rr} {node} 0 vddh 0 1" if rr == r else f"V{prefix}{role}{rr} {node} 0 DC 0")
    lines.append(f"V{prefix}PLG {p}plg 0 DC 0")
    for rr in range(3):
        for cc in range(3):
            geom = "Gmin" if (rr + cc) % 2 == 0 else "G2x"
            geo = f"{GEOMETRY[geom]} {ACCESS_DRAWN}"
            name, bl, chosen = f"{prefix}C{rr}{cc}", f"{p}bl{cc}", (rr, cc) == selected
            if chosen and variant == "st":
                # ammeter in series with the selected cell's bit line
                lines.append(f"V{prefix}AMC {p}bl{cc} {p}blc DC 0")
                bl = f"{p}blc"
            if chosen and variant != "st":
                lines.append(f"X{name} {bl} {p}wl{rr} {p}pl{rr} 0 {CB.conv_dut(CANDIDATE, variant, geo)}")
                cn = f"x{p}c{rr}{cc}.{CB.conv_cn(variant).split('.', 1)[1]}"
            else:
                lines.append(f"X{name} {bl} {p}wl{rr} {p}pl{rr} 0 cell_candidate1 {geo}")
                cn = f"x{p}c{rr}{cc}.cn"
            cells[rr, cc] = {"geom": geom, "cn": cn, "bl": bl, "wl": f"{p}wl{rr}", "pl": f"{p}pl{rr}"}
    return lines, cells


def cell_pairs(tag, cell, meas, prefix=""):
    node = {"cn": cell["cn"], "pl": cell["pl"], "wl": cell["wl"], "bl": cell["bl"], "vb": "0"}
    lines = []
    for key, (a, b, _) in CB.TERMINAL_PAIRS.items():
        lines.append(f"BD{tag}_{key} d{tag}_{key} 0 V = 'v({node[a]})-v({node[b]})'")
        meas.append({"name": f"{prefix}{tag}_mx_{key}", "spice": f".meas tran {prefix}{tag}_mx_{key} MAX v(d{tag}_{key})", "unit": "V"})
        meas.append({"name": f"{prefix}{tag}_mn_{key}", "spice": f".meas tran {prefix}{tag}_mn_{key} MIN v(d{tag}_{key})", "unit": "V"})
    return lines


LEG_PAIRS = (("sw_ds", "RB_TOP", "VPP"), ("sw_gs", "PG", "VPP"), ("sw_gd", "PG", "RB_TOP"),
             ("lsp1_gs", "PGB", "VPP"), ("lsp1_ds", "PG", "PGB"), ("lsp2_ds", "PGB", "PG"),
             ("lsn1_ds", "PG", "VSS"), ("lsn1_gd", "PON", "PG"), ("lsn1_gs", "PON", "VSS"),
             ("lsn2_ds", "PGB", "VSS"), ("lsn2_gd", "PONB", "PGB"), ("lsn2_gs", "PONB", "VSS"),
             ("rsw_ds", "CS", "BLG_I"), ("rsw_gs", "RON", "BLG_I"), ("rsw_gd", "RON", "CS"),
             ("rsw_gb", "RON", "VSS"))
# The block's ports are not internal nodes; each is the top-level node it is tied to.
PORTS = {"VPP": "vpp", "VSS": "0"}


def leg_pairs(meas, nodes, instance, blg, prefix):
    lines = []
    for key, a, b in LEG_PAIRS:
        def ref(net):
            return {"VPP": "vpp", "VSS": "0", "BLG_I": blg}[net] if net in ("VPP", "VSS", "BLG_I") else f"{prefix}.{nodes[net].lower()}"
        va, vb = ref(a), ref(b)
        lines.append(f"BDL_{key} dl_{key} 0 V = 'v({va})-v({vb})'")
        meas.append({"name": f"leg_mx_{key}", "spice": f".meas tran leg_mx_{key} MAX v(dl_{key})", "unit": "V"})
        meas.append({"name": f"leg_mn_{key}", "spice": f".meas tran leg_mn_{key} MIN v(dl_{key})", "unit": "V"})
    return lines


def current(instance, blg_node, star):
    """Current into a leg's BLG_I pin across the star resistor at one switch terminal.
    The pin itself is a port, so its hub is the top-level node the pin is tied to."""
    terminal, ohms = star
    return f"(v({instance}.{terminal.lower()})-v({blg_node}))/{ohms:.6g}"


def find(meas, name, quantity, at, unit):
    meas.append(CB.meas("tran", name, quantity, at, unit))


def prog_body(pdk, nodes, body_dir, lib_root, bench, variant):
    selected = ADDRESSES[bench]
    drive = bench.rsplit("_", 1)[1]
    L = [header(f"post-layout program pulse, selected site {selected}, {drive} gate drive, {variant}",
                body_dir, pdk, lib_root).rstrip()]
    L += shared_supplies() + enables("M", None, 0.0)
    L += CB.edge_lines("cinf")
    if drive == "ride":
        L = [line for line in L if not line.startswith("EVDDH")] + [ride()]
    L.append("BPEN mprog_en 0 V = 'v(vdd)*(af_edge((time-t1)/tr) - af_edge((time-t1-tr-tw)/tr))'")
    L.append(f".param t1={CB.fmt(T1)} tr={CB.fmt(TR)} tw={CB.fmt(TW)}")
    L.append(leg("M", nodes))
    m, cells = matrix("M", selected, variant)
    L += m
    meas = []
    r, c = selected
    sel, cn = cells[r, c], cells[r, c]["cn"]
    for name, quantity in (("vpp_mid", "v(vpp)"), ("vddh_mid", "v(vddh)"), ("vblg_mid", "v(mblg)"),
                           ("vbl_mid", f"v({sel['bl']})"), ("vpl_mid", f"v({sel['pl']})"),
                           ("vwl_mid", f"v({sel['wl']})"), ("vcn_mid", f"v({cn})")):
        find(meas, name, quantity, TMID, "V")
    # Selected-cell current: the series ammeter, or the ballast's BLG_I terminal in the wrapper variant.
    L.append(f"BIPG ipg 0 V = '{current('xmleg', 'mblg', nodes['PROG_CURRENT'])}'")
    L.append(f"BIRD ird 0 V = '{current('xmleg', 'mblg', nodes['READ_CURRENT'])}'")
    sel_i = "i(vmamc)" if variant == "st" else "v(ipg)"
    meas.append({"name": "isel_mx", "spice": f".meas tran isel_mx MAX {sel_i}", "unit": "A"})
    meas.append({"name": "isel_mn", "spice": f".meas tran isel_mn MIN {sel_i}", "unit": "A"})
    find(meas, "isel_mid", sel_i, TMID, "A")
    find(meas, "ipg_mid", "v(ipg)", TMID, "A")
    find(meas, "ird_mid", "v(ird)", TMID, "A")
    L += cell_pairs("sel", sel, meas)
    for cc in range(3):
        if cc != c:
            tag = f"nb{cc}"
            L += cell_pairs(tag, cells[r, cc], meas)
            find(meas, f"{tag}_vbl_mid", f"v({cells[r, cc]['bl']})", TMID, "V")
            find(meas, f"{tag}_vcn_mid", f"v({cells[r, cc]['cn']})", TMID, "V")
    L += leg_pairs(meas, nodes, "xmleg", "mblg", "xmleg")
    if variant != "st":
        find(meas, "st_end", f"v(xmc{r}{c}.xbd.st)", CB.TRIG_TMEAS, "1")
    return "\n".join(L) + "\n", meas


def read_body(pdk, nodes, body_dir, lib_root):
    L = [header("post-layout read through the extracted sense path", body_dir, pdk, lib_root).rstrip()]
    L += shared_supplies()
    meas = []
    for prefix, filament in (("U", None), ("P10K", "p10k"), ("P100K", "p100k")):
        L += enables(prefix, 0.0, 1.0)
        L.append(leg(prefix, nodes))
        m, cells = matrix(prefix, (1, 1), "st")
        L += m
        p, sel = prefix.lower(), cells[1, 1]
        if filament:
            L.append(f"R{prefix}PRG {sel['cn']} {sel['pl']} {CB.fmt(R_PROG_ASSUMED[filament])}")
        for key, quantity in (("ird", f"i(v{prefix}amc)"), ("vbl", f"v({sel['bl']})"), ("vcn", f"v({sel['cn']})"),
                              ("vsense", f"v(x{p}leg.{nodes['SENSE'].lower()})"), ("vrdata", f"v({p}rdata)"),
                              ("leg_ipg", current(f"x{p}leg", f"{p}blg", nodes["PROG_CURRENT"])),
                              ("leg_ird", current(f"x{p}leg", f"{p}blg", nodes["READ_CURRENT"]))):
            meas.append({"name": f"{p}_{key}", "expr": quantity})
    return "\n".join(L) + "\n", meas


def excl_body(pdk, nodes, body_dir, lib_root):
    L = [header("post-layout mutual exclusion, both legs on one bit line", body_dir, pdk, lib_root).rstrip()]
    L += shared_supplies()
    meas = []
    for prog_en, read_en in ((0, 0), (1, 0), (0, 1), (1, 1)):
        for level in (0.0, VPP_DEMO):
            tag = f"p{prog_en}r{read_en}_bl{int(level)}"
            L += enables(tag, float(prog_en), float(read_en))
            L.append(f"V{tag}BL {tag.lower()}blg 0 DC {CB.fmt(level)}")
            L.append(leg(tag, nodes))
            meas.append({"name": f"{tag}_ipg", "expr": current(f"x{tag.lower()}leg", f"{tag.lower()}blg", nodes["PROG_CURRENT"])})
            meas.append({"name": f"{tag}_ird", "expr": current(f"x{tag.lower()}leg", f"{tag.lower()}blg", nodes["READ_CURRENT"])})
            meas.append({"name": f"{tag}_vbl", "expr": f"v({tag.lower()}blg)"})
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


def build(bench, variant, pdk, body_dir, lib_root):
    text, nodes = extracted_text()
    (body_dir / "extracted.spice").write_text(text)
    if bench.startswith("prog"):
        return prog_body(pdk, nodes, body_dir, lib_root, bench, variant)
    if bench == "read":
        return read_body(pdk, nodes, body_dir, lib_root)
    return excl_body(pdk, nodes, body_dir, lib_root)


def probe(bench, variant, pdk, idx=4):
    """ONE typical corner of ONE bench, locally -- a debug aid, not evidence."""
    work = THIS_DIR / ".work" / f"probe-{time.strftime('%Y%m%d-%H%M%S')}-{bench}-{variant}"
    work.mkdir(parents=True)
    body, ms = build(bench, variant, pdk, work, CB.fleet_lib_root(pdk))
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


def run(pdk, note, resume, benches):
    rid = resume or R.allocate_record_id(THIS_DIR, REPO_ROOT)
    results, rc = {}, 0
    for bench in benches:
        for variant in VARIANTS[bench]:
            name = f"{bench}.{variant}" if variant else bench
            bdir = THIS_DIR / "corners" / rid / name
            if bdir.exists():
                if resume and (bdir / "report.json").is_file():
                    continue
                shutil.rmtree(bdir)
            bdir.mkdir(parents=True)
            body, ms = build(bench, variant, pdk, bdir, CB.fleet_lib_root(pdk))
            R.write_once(bdir / "body.spice", body)
            req = make_request(bench, ms, 45)
            R.write_once(bdir / "request.json", json.dumps(req, indent=2) + "\n")
            t0 = time.time()
            report, err = CB.run_klt(bdir / "request.json", bdir / ".work" / "klt", None)
            if report is not None:
                text, full_sha = R.klt_report_payload(report, indent=2)
                R.write_once(bdir / "report.json", text)
                R.write_once(bdir / "report.json.sha256", full_sha + "\n")
            env = (report or {}).get("environment", {})
            status = (report or {}).get("status", "submit-error")
            results[name] = {"status": status, "remote": env.get("remote"), "error": err}
            print(f"   {name}: {status} ({time.time()-t0:.0f}s, job {env.get('remote')})"
                  + (f" ERROR {str(err)[:300]}" if err else ""), flush=True)
            if status not in ("pass", "pass_partial"):
                rc = 1
                R.write_once(bdir / "submit-error.txt", str(err) + "\n")
    R.write_once(THIS_DIR / "records" / f"{rid}.md", render(pdk, rid, results, note))
    rc |= ES.publish_for_runner("demo-legs-post-layout", rid, THIS_DIR / "corners" / rid, REPO_ROOT)
    return rc


def render(pdk, rid, results, note):
    out = [f"# Post-layout demo legs record `{rid}`", "",
           f"Generated {time.strftime('%Y-%m-%d %H:%M')} from `{R.git_short_sha(REPO_ROOT)} "
           f"{'(dirty)' if R.git_is_dirty(REPO_ROOT) else ''}` on `{os.uname().nodename}`.", ""]
    if note:
        out += [f"Note: {note}", ""]
    out += ["## Inputs", "",
            f"- Extracted legs: `{EXTRACTED.relative_to(REPO_ROOT)}` sha256 `{CB.sha256(EXTRACTED)}`",
            f"  (klt extract, deck gf180mcu, poly_res=2k, of `{(REPO_ROOT / 'layout/demo_legs/demo_legs.gds').relative_to(REPO_ROOT)}`)",
            f"- Cells and pass gates: committed schematic netlists `{CANDIDATE.netlist}`, `pg_n06.spice` at the drawn Amin access geometry",
            f"- Breakdown parameters: `{CB.BD_DIR.relative_to(REPO_ROOT) / 'breakdown_params.spice'}` sha256 `{CB.sha256(CB.BD_DIR / 'breakdown_params.spice')}` (ASSUMED)", ""]
    out += ["## Assumptions", "",
            f"- Demo bias: BL-driven, VPP = {VPP_DEMO} V, WL and pass-gate gates at VDDH_I = VDD (3.3 V nominal), pulse {TW*1e6:g} us after {T1*1e6:g} us with {TR*1e9:g} ns C-infinity edges",
            f"  (the program-bias study's stress definition; equals SPI PULSE_WIDTH = {round(TW/50e-9)} clk cycles at 20 MHz).",
            f"- Compliance: I_target_max = {I_TARGET_MAX_ASSUMED*1e3:g} mA (spec/leg-design-record.md section 2, ASSUMED).",
            f"- Access-device rating {RATING_V:g} V applied to every 6 V device terminal pair (cells and legs).",
            f"- Programmed state: ASSUMED filament of {', '.join(f'{v/1e3:g} kohm' for v in R_PROG_ASSUMED.values())}.",
            "- Selector pass gates and level shifters are schematic (#633 draws them); the legs carry the layout parasitics.", ""]
    out += ["## Benches", ""]
    for name, res in results.items():
        out.append(f"- `{name}`: status **{res['status']}**, job `{res['remote']}`"
                   + (f", error: {res['error']}" if res.get("error") else ""))
    return "\n".join(out) + "\n"


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--pdk-root", default=None)
    ap.add_argument("--probe", metavar="BENCH[/VARIANT]", help="one typical corner locally, records nothing")
    ap.add_argument("--note", default=None)
    ap.add_argument("--resume", default=None, metavar="RECORD_ID")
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
    benches = [b for b in args.benches.split(",") if b]
    unknown = [b for b in benches if b not in BENCHES]
    if unknown:
        ap.error(f"unknown benches {unknown}")
    return run(pdk, args.note, args.resume, benches)


if __name__ == "__main__":
    raise SystemExit(main())
