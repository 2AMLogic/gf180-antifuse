#!/usr/bin/env python3
"""sim/demo-legs-post-layout model.py -- the experiment's shared library.

Bench constants and assumptions, the extracted-assembly device / cell /
terminal resolution (the deck copy of the extraction), and the pure per-corner
grading and analysis. The SPICE deck and `klt sim` request builders live in
the sibling benches.py, the Markdown record renderers in render.py. The CLI
entry point is run_experiment.py, which loads this module (and benches.py,
render.py) via harness.modload and re-exports this surface, so consumers keep
loading run_experiment.py as the library. benches.py and render.py import
one-way from this module; nothing here imports them or the CLI.

stdlib only; the harness (sim/harness) and sim/cell-breakdown-model are used
as libraries.
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

THIS_DIR = Path(__file__).resolve().parent
SIM_DIR = THIS_DIR.parent
REPO_ROOT = SIM_DIR.parent
sys.path.insert(0, str(SIM_DIR))
from harness import numfmt as NF  # noqa: E402
from harness.modload import load_module  # noqa: E402

# sim/cell-breakdown-model's CLI facade, loaded under the fixed unique name
# every downstream driver of it in sim/ uses (never a bare `import`).
CB = load_module(SIM_DIR / "cell-breakdown-model" / "run_experiment.py", "sim_cb_lib")
CHAR = CB.CHAR
CANDIDATE = next(c for c in CHAR.CANDIDATES if c.n == 1)

ANALOG = REPO_ROOT / "layout/demo_analog"
EXTRACTED = ANALOG / "pex/extracted.spice"
GDS = ANALOG / "demo_analog.gds"
BENCHES = ("prog_a11_vdd", "prog_a11_ride", "prog_a10_ride", "read", "excl")
ADDRESSES = {"prog_a11_vdd": (1, 1), "prog_a11_ride": (1, 1), "prog_a10_ride": (1, 0), "read": (1, 1), "excl": (1, 1)}
# Selector gate drive during the pulse. `vdd`: the read on-bias (VDDH_I = VDD)
# held through it, the only bias a 6 V-class level shifter can hold.
# `ride`: the program-bias study's convention -- VDDH_I rides on VPP with the
# on-bias added, so the extracted shifters' outputs, the pass-gate gates and
# the selected WL, ride with it.
VARIANTS = {"prog_a11_vdd": ("b1m",), "prog_a11_ride": ("st", "b1m"), "prog_a10_ride": ("st", "b1m"),
            "read": ("",), "excl": ("",)}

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


def expected_decks(benches=BENCHES):
    return [f"{b}.{v}" if v else b for b in benches for v in VARIANTS[b]]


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
# Analysis
# ---------------------------------------------------------------------------

ACCESS = CB.ACCESS_PAIRS
CELL_PAIRS = ("ox",) + ACCESS
PAIR_LABEL = {k: f"{k}: {CB.TERMINAL_PAIRS[k][0].upper()}-{CB.TERMINAL_PAIRS[k][1].upper()}" for k in CB.TERMINAL_PAIRS}
# Candidate 1's assumed oxide breakdown field times its thickness (design/breakdown/breakdown_params.spice)
_BD_PARAMS = dict(re.findall(r"^\.param\s+(\w+)\s*=\s*([0-9.e+-]+)", (CB.BD_DIR / "breakdown_params.spice").read_text(), re.M))
V_BD_ASSUMED = float(_BD_PARAMS["bd_ebd"]) * float(_BD_PARAMS["c1_bd_tox"])


def sci(x):
    return NF.sci(x, placeholder="-", digits=3)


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
