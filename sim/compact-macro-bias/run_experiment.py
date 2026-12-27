"""Compact macro PL drive. Generate, measure and grade the #925 PVT grid."""

import argparse
import itertools
import json
import math
import os
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
from harness import corners, deck_runner, klt, pdk, report

SUPPLIES = list(itertools.product((3.0, 3.3, 3.6), (8.09, 8.49, 8.5, 8.75)))
# State index in the DC sweep. Filament resistance from breakdown_params.spice
# (median 10k, ln sigma 0.7). No yield or kinetics inferred.
RF_LOW = 1e4 * math.exp(-2.1)
# The three loss sequences drop VPP with intact cells, with 21 formed peers on
# the plate, and with the addressed bit formed as well. ``lossbs`` repeats the
# last one with FCS_CARD and ``lossbc`` with NOSW_CARD, because ``lossb``
# does not finish at every corner. ``lossbp`` keeps the stock card and holds
# the selected MID well just short of the card's charge step (WELL_HOLD_V).
STOCK_LOSS_KINDS = ("loss", "lossf", "lossb")
SENSITIVITY_KINDS = ("lossbs", "lossbc")
HELD_KIND = "lossbp"
# ``lossbt`` and ``lossbx`` are ``lossb`` with the stock card unchanged and
# only the solver's convergence tolerances relaxed (STEP_TOLERANCE), so the
# Newton iteration is declared converged across the card's charge step. Two
# tolerance pairs are run, so a reading that depends on the pair is seen.
TOLERANCE_KINDS = ("lossbt", "lossbx")
STEP_TOLERANCE = {"lossbt": "vntol=1e-2 abstol=1e-5", "lossbx": "vntol=1e-2 abstol=1e-4"}
LOSS_KINDS = (*STOCK_LOSS_KINDS, *TOLERANCE_KINDS, *SENSITIVITY_KINDS, HELD_KIND)
KINDS = ("dc", "tran", *LOSS_KINDS)
GRID_TEMPS_C = (*corners.TEMPS_C, 85)
# n-well to substrate junction of one 8 x 0.55 um pfet_06v0 (klt gen mos_array,
# layer 21/0). The cascode well also holds the MID clamp: two such wells are
# assumed. The macro wells are not drawn.
PASS_WELL = "area=74.8608p pj=38.02u"
MID_WELL = "area=149.7216p pj=76.04u"
# The parameters of the gf180mcuD ``diode_nw2ps_06v0`` card. With the stock
# card ngspice can abort with a timestep error at -40 C, once the selected
# MID well's forward voltage reaches the sidewall capacitance's linearization
# point, ``fcs`` times the sidewall potential (default 0.5). Two modified cards
# show the sensitivity to that capacitance. Neither bounds the stock card: the
# order of their differential capacitances does not order their charge.
STOCK_CARD = (
    "level=3 bv=14 n=1 eg=1.1763 ik=100000 ikr=0"
    " is='1.6119e-006*jsa' jsw='2e-012*jsa' rs='2e-010*rsa'"
    " cjo='0.00014914*cja' cjsw='5.8719e-010*cjswa' mj=0.30525 mjsw=0.21757"
    " pb=0.43905 php=0.48991 cta=0.0028626 ctp=0.00091707 tlev=1 tlevc=1"
    " tpb=0.0024779 tphp=0.00125 tref=25 trs=0 xti=3"
)


def stock_card(**changes):
    """The stock card's parameters with ``changes`` replacing or appended."""
    params = dict(x.split("=", 1) for x in STOCK_CARD.split())
    params.update(changes)
    return " ".join(f"{k}={v}" for k, v in params.items())


def check_temperatures(temperatures):
    """``None`` selects the whole grid; else a non-empty subset of it, in grid order."""
    if temperatures is None:
        return list(GRID_TEMPS_C)
    chosen = set(temperatures)
    if not chosen or not chosen <= set(GRID_TEMPS_C):
        raise ValueError(f"temperatures must be a non-empty subset of {GRID_TEMPS_C}")
    return [t for t in GRID_TEMPS_C if t in chosen]


# The linearization point raised: more differential sidewall capacitance than
# the stock card beyond the stock point.
FCS_MODEL = "nw2ps_fcs"
FCS = 0.95
FCS_CARD = f".model {FCS_MODEL} d {stock_card(fcs=FCS)}"
# The same current without sidewall depletion capacitance.
NOSW_MODEL = "nw2ps_nosw"
NOSW_CARD = f".model {NOSW_MODEL} d {stock_card(cjsw=0)}"
# The selected driver's MID well diode in each formed-bit bench. Every other
# diode keeps the stock card.
MID_WELL_MODELS = {"lossbs": (FCS_MODEL, FCS_CARD), "lossbc": (NOSW_MODEL, NOSW_CARD)}
# In ngspice 47 the stock card's sidewall charge steps by 1.20 fC at -40 C once
# the MID well's forward voltage reaches fcs times php, 0.2868 V; by 0 C the
# step is gone. The step makes the stock card discontinuous there and the
# transient stops. Any completion of it either stays at that point, chattering
# by the step over the node's capacitance, or crosses it like the fcs card.
# ``lossbp`` is the first: the stock card with that well held by a soft clamp
# 2 mV short of the step. Its clamp draws nothing until the well gets there, so
# it is the stock card up to that moment.
WELL_HOLD_V = 0.2848
WELL_HOLD_S = 0.1
# The step is 15.43 mV on the diode's own capacitance at -40 C, its largest
# chattering amplitude. The stock-card bound adds this, rounded up, to the
# larger reading of the fcs card and the held bench.
STEP_ALLOWANCE_V = 0.02
# Capacitive divider across the CAS tap, VPP to CAS and CAS to VSS. The 1.2 Mohm
# string alone cannot charge 512 cascode gates and MID wells during a rail ramp.
# The upper value is larger because that load is in parallel with the lower one.
C_CAS_TOP_PF, C_CAS_BOTTOM_PF = 30, 10
# Fastest allowed 0 to VDD word-select transition. The follower's gate-drain
# coupling lifts the last feed resistor above its 6 V screen to the well on a
# faster rise (6.05 V at 80 ns, SS, -40 C, 3.0/8.75 V). Every transient bench
# drives this edge. It is a bench assumption, not yet a driver limit.
SELECT_EDGE_NS = 200
SELECT_ON_NS, SELECT_OFF_NS = 7000 + SELECT_EDGE_NS, 11000 + SELECT_EDGE_NS
# The fleet admits a launch only while the vCPU running, in flight and
# unconfirmed stays within its shared budget, and a waiting request holds 32
# vCPU in flight. Thirty at once refused 28 of their own number on 2026-12-26,
# so a few wait at a time. A request still refused after its capacity wait is
# submitted again, until this many seconds after the run began.
IN_FLIGHT = 4
SUBMIT_BUDGET_S = 5400


def stimulus(kind):
    if kind == "dc":
        return [
            "Vstate state 0 DC 0",
            ".nodeset v(wl)=1.6 v(cp)=1 v(pl)=8.5 v(pg)=5.6 v(top)=8.5 v(inh)=3.3",
            "+ v(sink)=0.1 v(upg)=8.5 v(umid)=8.5 v(usink)=8.5 v(utop)=0 v(upl)=0 v(bl)=0 v(cn)=0",
            "Erail rail 0 amp 0 1",
            "Evdd vdd 0 pin 0 1",
            "Eprog en 0 vdd 0 1",
            "Vread rd 0 0",
            "Vreset reset 0 0",
            "Vground gndbl 0 0",
            "Vearly clear 0 0",
            "Bcode code 0 V='floor(v(state)/2)'",
            "Bused used 0 V='v(state)-2*v(code)'",
            "Bgfil gfil 0 V='v(code)<0.5 ? 0 : 1e-4*exp(2.1*(v(code)-2))'",
        ]
    return [
        # Read while VPP rises from zero. Release the clamps before programming,
        # then form the filament, turn off and read on the falling rail.
        "Evdd vdd 0 pin 0 1",
        (
            "Vramp ramp 0 PWL(0 0 500n 0 6.5u 1 12u 1 18u 0)"
            if kind == "tran"
            else "Vramp ramp 0 PWL(0 0 7.25u 0 7.75u 1 10u 1 10.5u 0)"
        ),
        "Bdrive drive 0 V='v(amp)*v(ramp)'",
        "Vconnect connected 0 PWL(0 1 100n 1 110n 0 400n 0 410n 1 18.1u 1 18.11u 0)",
        ".model connect sw(ron=0.01 roff=1e18 vt=0.5 vh=0.1)",
        "Srail drive rail connected 0 connect",
        "Fbank rail 0 Vufeed 510",
        f"Vsel sel 0 PWL(0 0 7u 0 {SELECT_ON_NS}n 1 11u 1 {SELECT_OFF_NS}n 0)",
        "Ben en 0 V='v(vdd)*v(sel)'",
        "Vr r 0 PWL(0 1 6.75u 1 6.77u 0 11.7u 0 11.72u 1)",
        "Brd rd 0 V='v(vdd)*v(r)'",
        "Vrst rst 0 PWL(0 1 6.9u 1 6.92u 0 11.28u 0 11.3u 1)",
        "Breset reset 0 V='v(vdd)*v(rst)'",
        "Bground gndbl 0 V='v(reset)*(1-v(r))'",
        "Vearly early 0 PWL(0 1 6.90u 1 6.92u 0 11.205u 0 11.225u 1)",
        "Bclear clear 0 V='v(vdd)*v(early)*(1-v(r))'",
        "Vused used 0 0" if kind == "loss" else "Vused used 0 1",
        f"Vgfil gfil 0 PWL(0 0 9u 0 9.01u {1 / RF_LOW})"
        if kind == "tran"
        else f"Vgfil gfil 0 {1 / RF_LOW if kind.startswith('lossb') else 0}",
    ]


def deck(process, kind, variant_dir, backend="batch", temperatures=None):
    if kind not in KINDS:
        raise ValueError(kind)
    skew = {"fs": "ff", "sf": "ss"}.get(process, process)
    sections = [process, f"moscap_{skew}", f"res_{skew}", f"diode_{skew}"]
    analysis = "dc" if kind == "dc" else "tran"
    lines = [
        f"* Compact macro bias, {process} {kind}",
        # klt rewrites absolute paths below the submitter's PDK_ROOT for batch.
        f'.include "{variant_dir}/libs.tech/ngspice/design.ngspice"',
        f'.lib "{variant_dir}/libs.tech/ngspice/smbb000149.ngspice" {process}',
        ".options gmin=1e-13 itl1=300 itl2=300 abstol=1e-13 reltol=1e-4 bypass=0"
        if kind == "dc"
        else ".options gmin=1e-13 method=gear itl4=100"
        + (f" {STEP_TOLERANCE[kind]}" if kind in TOLERANCE_KINDS else ""),
        "Vdd pin 0 DC 3.3",
        "Vamp amp 0 DC 8.5",
        *stimulus(kind),
        "Bnen nen 0 V='v(vdd)-v(en)'",
        "Bnrd nrd 0 V='v(vdd)-v(rd)'",
        "Vsense ref 0 1",
        # With STEP_TOLERANCE the first operating point may stop short on the
        # floating capacitor nodes of the open cells, leaving one at volts.
        # Their DC value is arbitrary; starting them at zero is the stock deck's.
        *([".nodeset v(othercn)=0 v(colcn)=0"] if kind in TOLERANCE_KINDS else []),
    ]
    limits = {}
    measurements = []

    def measure(name, expr, unit="V"):
        measurements.append(
            {"name": name, "spice": f".meas {analysis} {name} {expr}", "unit": unit}
        )

    def monitor(name, a, b, limit):
        limits[name] = limit
        lines.append(f"B{name} {name} 0 V='abs(v({a})-v({b}))'")
        if kind == "dc":
            measure("pre_" + name, f"MAX v({name}) FROM=0 TO=1")
            measure("post_" + name, f"MAX v({name}) FROM=2 TO=7")
        else:
            measure(name, f"MAX v({name})")

    def mos(name, pins, model, w=4):
        d, g, s, b = pins.split()
        hv = "10v0" in model
        length = 0.6 if hv else (0.7 if model.startswith("n") else 0.55)
        geometry = (
            f"w={max(w, 8)}u nf=2"
            if hv
            else f"w={w}u ad={w * 0.3:g}p as={w * 0.3:g}p pd={2 * (w + 0.3):g}u ps={2 * (w + 0.3):g}u"
        )
        lines.append(f"X{name} {pins} {model} {geometry} l={length}u")
        for pair, x, y in (
            ("ds", d, s),
            ("dg", d, g),
            ("db", d, b),
            ("gs", g, s),
            ("gb", g, b),
            ("sb", s, b),
        ):
            monitor(
                f"{name}_{pair}", x, y, (10 if pair.startswith("d") else 4) if hv else 6
            )

        sign = 1 if model.startswith("p") else -1
        if hv:
            # Only the drift direction gets the extended-drain allowance.
            for suffix, other in (("rev", s), ("gdrev", g)):
                probe = name + suffix
                lines.append(
                    f"B{probe} {probe} 0 V='max(0,{sign}*(v({d})-v({other})))'"
                )
                measure(probe, f"MAX v({probe})")
        # Forward junction polarity is different from the absolute blocking limit.
        lines.append(
            f"B{name}fwd {name}fwd 0 V='max(0,max({sign}*(v({d})-v({b})),{sign}*(v({s})-v({b}))))'"
        )
        measure(name + "fwd", f"MAX v({name}fwd)")

    def chain(prefix, nodes, length, bulk="vdd"):
        for i, (a, b) in enumerate(itertools.pairwise(nodes)):
            name = f"{prefix}{i}"
            lines.append(
                f"X{name} {a} {b} {bulk} ppolyf_u_1k_6p0 r_width=1u r_length={length}u"
            )
            for pair, x, y in (("ab", a, b), ("ac", a, bulk), ("bc", b, bulk)):
                monitor(f"{name}_{pair}", x, y, 6)

    def word(p, enable, reset, read_b, clear):
        """One word driver. No VPP-powered logic gate sees a full swing.

        The high-side switch is two series 6 V PMOS. A 10 V PMOS cannot pass
        the stock shuttle DRC deck. ``cas`` is the shared VPP/2 tap.
        """
        rail, pg, sink, pl, wl = [p + n for n in ("hv", "pg", "sink", "pl", "wl")]
        fs = p + "fs"
        lines.append(f"V{p}feed rail {rail} 0")
        lines.append(f"V{p}bias {rail} {p}bias 0")
        chain(p + "div", [p + "bias", pg, p + "tap", sink], 80)
        mos(p + "shift", f"{sink} vdd {p}foot 0", "nfet_10v0_asym")
        mos(p + "switch", f"{p}foot {enable} 0 0", "nfet_06v0")
        mos(p + "pass", f"{p}mid {pg} {rail} {rail}", "pfet_06v0", 8)
        lines.append(f"V{p}casg cas {p}casg 0")
        mos(p + "casc", f"{p}top {p}casg {p}mid {p}mid", "pfet_06v0", 8)
        # Off PMOS leakage cannot charge the MID well during a rail ramp. This
        # diode-connected PMOS in the same well holds MID near the shared tap
        # and draws from the same node as the gate, so Fcas copies both.
        mos(p + "hold", f"{p}casg {p}mid {p}mid {p}mid", "pfet_06v0")
        lines.append(f"D{p}pwell 0 {rail} diode_nw2ps_06v0 {PASS_WELL}")
        model = MID_WELL_MODELS.get(kind, ("diode_nw2ps_06v0",))[0] if not p else "diode_nw2ps_06v0"
        lines.append(f"D{p}mwell 0 {p}mid {model} {MID_WELL}")
        if kind == HELD_KIND and not p:
            lines.append(f"Vmwhold mwhold {p}mid 0")
            lines.append(
                f"Bmwhold 0 mwhold I='{WELL_HOLD_S}*max(0,-v({p}mid)-{WELL_HOLD_V})'"
            )
        chain(p + "lim", [p + "top", p + "l1", p + "l2", p + "end"], 36)
        lines.append(f"V{p}ball {p}end {pl} 0")
        mos(p + "clamp", f"{pl} {reset} 0 0", "nfet_10v0_asym", 24)
        chain(p + "feedr", [rail, p + "f1", p + "f2", p + "f3"], 40)
        mos(p + "follow", f"{p}f3 {enable} {fs} 0", "nfet_10v0_asym")
        # Falling VPP couples WL below ground through formed peers. The series
        # resistor and the bleeder on the follower side keep that excursion off
        # the follower's gate. With the follower driving, the resistor carries no
        # DC load current. During read the WL pull-up drives a DC path through it
        # and the bleeder, which loads VDD.
        chain(p + "iso", [fs, wl], 80)
        mos(p + "read", f"{wl} {read_b} vdd vdd", "pfet_06v0")
        mos(p + "clear", f"{wl} {clear} 0 0", "nfet_06v0", 24)
        chain(p + "bleed", [fs, "0"], 120, "0")
        lines.extend(
            [
                f"V{p}well {pl} {p}well 0",
                f"D{p}well 0 {p}well diode_dw2ps area=1n pj=400u",
                f"C{p}line {pl} 0 100f",
            ]
        )
        monitor(p + "isolation", pl, "0", 10)
        # n-well to substrate junctions of the two high-side wells.
        for well, node in (("pwell", rail), ("mwell", p + "mid")):
            monitor(p + well, node, "0", 10)
            probe = p + well + "fwd"
            lines.append(f"B{probe} {probe} 0 V='max(0,-v({node}))'")
            measure(probe, f"MAX v({probe})")

    if kind in MID_WELL_MODELS:
        lines.append(MID_WELL_MODELS[kind][1])
    # One global discharge path defines the disconnected VPP rail (VDD on).
    lines.append("Vbleeder rail bleeder 0")
    chain("rail", ["bleeder", "r1", "cas", "r3", "0"], 300)
    # Behind Vbleeder so that the charging current counts in the pump load.
    lines.append(f"Ccastop bleeder cas {C_CAS_TOP_PF}p")
    lines.append(f"Ccasbot cas 0 {C_CAS_BOTTOM_PF}p")
    monitor("castop", "bleeder", "cas", 6)
    monitor("casbot", "cas", "0", 6)
    word("", "en", "reset", "nrd", "clear")
    if kind == HELD_KIND:
        # Nonzero only where the clamp holds the well, so it says where it acted.
        measure("mwhold", "MAX i(vmwhold)", "A")
    word("u", "0", "vdd", "vdd", "vdd")
    # The other 510 cascode gates load the shared tap.
    lines.append("Fcas cas 0 Vucasg 510")
    # Bit line group. One BL is the return, the other 21 have identical
    # inhibit drivers. All remaining groups hold their BLs low.
    for p, clear in (("bl", "nrd"), ("inh", "gndbl")):
        mos(p + "low", f"{p} {clear} 0 0", "nfet_06v0", 12)
        lines.append(f"R{p}read ref {p}sense 100k")
        mos(p + "sense", f"{p} rd {p}sense 0", "nfet_06v0")
    for node, enable, enable_b in (("bl", "0", "vdd"), ("inh", "en", "nen")):
        mos(node + "high", f"{node}hi {enable_b} vdd vdd", "pfet_06v0", 12)
        chain(node + "up", [node + "hi", node], 16, "0")
        chain(node + "down", [node, node + "lo"], 64, "0")
        mos(node + "sink", f"{node}lo {enable} 0 0", "nfet_06v0")

    def cell(name, cn, wl, bl, pl, conductance):
        mos(name, f"{cn} {wl} {bl} 0", "nfet_10v0_asym")
        lines.append(f"C{name} {cn} {pl} 1.232f")
        lines.append(f"BF{name} {pl} {cn} I='({conductance})*(v({pl})-v({cn}))'")

    cell("bit", "cn", "wl", "bl", "plate", "v(gfil)")
    lines.append("Vbitpl pl plate 0")
    cell("peer", "cp", "pwl", "inh", "peerpl", "v(used)*1e-4")
    # Copy the currents at shared terminals, including displacement currents.
    lines.extend(
        [
            "Vpeerpl pl peerpl 0",
            "Fpeer pl 0 Vpeerpl 20",
            "Vpeerwl wl pwl 0",
            "Fpeerwl wl 0 Vpeerwl 20",
        ]
    )
    cell("col", "colcn", "uwl", "colbl", "upl", "0" if kind in LOSS_KINDS else "1e-4")
    cell(
        "other",
        "othercn",
        "otherwl",
        "otherbl",
        "otherpl",
        "0" if kind in LOSS_KINDS else "1e-4",
    )
    lines.extend(
        [
            "Votherpl upl otherpl 0",
            "Fother upl 0 Votherpl 20",
            "Votherwl uwl otherwl 0",
            "Fotherwl uwl 0 Votherwl 20",
        ]
    )
    for n, bl in (("col", "bl"), ("other", "inh")):
        lines.extend([f"V{n}bl {bl} {n}bl 0", f"F{n}bl {bl} 0 V{n}bl 62"])
    cell("far", "farcn", "0", "0", "0", "1e-4")

    lines += [
        "Bdrop drop 0 V='v(rail)-v(pl)'",
        "Box ox 0 V='v(pl)-v(cn)'",
        "Bseloss seloss 0 V='v(rail)-v(top)'",
        "Brloss rloss 0 V='v(top)-v(pl)'",
    ]
    if kind == "dc":
        for i, at in enumerate((0, 2, 4, 6, 1, 3, 5, 7)):
            for name in (
                "drop",
                "ox",
                "pl",
                "cn",
                "cp",
                "wl",
                "bl",
                "inh",
                "seloss",
                "pg",
                "cas",
                "mid",
                "rloss",
            ):
                measure(f"s{i}_{name}", f"FIND v({name}) AT={at}")
            for branch in (
                "feed",
                "ufeed",
                "bleeder",
                "bias",
                "well",
                "ball",
                "bitpl",
                "peerpl",
                "colbl",
                "otherbl",
            ):
                measure(f"s{i}_{branch}", f"FIND i(v{branch}) AT={at}", "A")
    else:
        lines.append("Btotal total 0 V='i(vfeed)+511*i(vufeed)+i(vbleeder)'")
        measure("peak", "MAX v(total)", "A")
        measure("program", "MAX v(total) FROM=7u TO=11u", "A")
        for node in ("bl", "inh", "blsense", "inhsense"):
            measure(node + "max", f"MAX v({node}) FROM=7u TO=11u")
        measure("pulse", "FIND v(ox) AT=8u")
        measure("float", "FIND v(rail) AT=18.5u")
        measure("pl_float", "FIND v(pl) AT=18.5u")
        measure("pl_off", "FIND v(pl) AT=80n")
        measure("wl_off", "FIND v(wl) AT=80n")
        if kind == "tran":
            # VPP is still 0 V here in the loss benches. rd is asserted to 6.75 us;
            # by 6.87 us it is released, reset holds and select is still low.
            measure("read_current", "FIND v(total) AT=6.7u", "A")
            measure("idle", "FIND v(total) AT=6.87u", "A")
    request = {
        "netlist": "body.spice",
        "engine": "ngspice",
        "backend": "batch",
        "models": {"pdk": "gf180mcuD", "lib": "libs.tech/ngspice/sm141064.ngspice"},
        "corners": {
            "process": [{"name": process, "sections": sections}],
            "temperature_c": check_temperatures(temperatures),
            "supply_v": {
                "vdd": [x for x, _ in SUPPLIES],
                "vamp": [y for _, y in SUPPLIES],
            },
        },
        "measurements": measurements,
        "options": {
            "timeout_s": 60,
            "keep_artifacts": False,
            "max_workers": 1,
        },
        "analysis": {
            "kind": analysis,
            "args": "vstate 0 7 1" if kind == "dc" else "5n 18.6u",
        },
    }
    if backend == "batch":
        # klt refuses the option elsewhere; local runs use the submitter's models.
        request["options"]["require_pdk_match"] = True
    return "\n".join(lines) + "\n", request, limits


def decode(request, limits, result):
    grid = request["corners"]
    proc = grid["process"][0]["name"]
    rows = {
        (proc, t, v, a): {
            "process": proc,
            "temp": t,
            "vdd": v,
            "vpp": a,
            "status": "missing",
        }
        for t in grid["temperature_c"]
        for v, a in zip(grid["supply_v"]["vdd"], grid["supply_v"]["vamp"])
    }
    expected = {m["name"] for m in request["measurements"]}
    seen = set()
    for c in result["corners"]:
        key = (
            c["process"],
            c["temperature_c"],
            c["supply_v"]["vdd"],
            c["supply_v"]["vamp"],
        )
        if key in seen or key not in rows:
            raise ValueError(f"duplicate or unplanned corner {key}")
        seen.add(key)
        values = {
            m["name"]: m["value"]
            for m in c.get("measurements") or []
            if m["status"] == "pass"
            and m.get("value") is not None
            and math.isfinite(m["value"])
        }
        bad = any(
            d["code"] == "nonconvergence" or d["severity"] == "error"
            for d in c.get("diagnostics", [])
        )
        if (
            bad
            or c["status"] != "pass"
            or values.keys() != expected
            or len(c.get("measurements") or []) != len(expected)
        ):
            rows[key].update(status="incomplete")
            continue
        prefixes = ("pre_", "post_") if request["analysis"]["kind"] == "dc" else ("",)
        over = [
            pref + name
            for pref in prefixes
            for name, limit in limits.items()
            if values[pref + name] > limit
        ]
        over.extend(k for k, v in values.items() if k.endswith("rev") and v > 4)
        rows[key].update(status="over" if over else "pass", values=values, over=over)
    return list(rows.values())


def worker_pdk(env):
    """``match``, or why a batch report does not show the worker ran the submitter's PDK.

    Every shard must match. A report without the worker's comparison, or a shard
    that never launched (``None``), is ``missing``.
    """
    remote = env.get("remote") or {}
    for entry in remote.get("fleet") or [remote]:
        worker = (entry or {}).get("worker_environment") or {}
        status = (worker.get("pdk_stamp_comparison") or {}).get("status", "missing")
        if status != "match":
            return status
    return "match"


def unverified(rows, state):
    """Keep every corner planned, but drop the values of an unverified worker."""
    return [
        {k: v for k, v in r.items() if k not in ("values", "over")}
        | {"status": "unverified", "worker_pdk": state}
        for r in rows
    ]


def grade(request, limits, result, backend):
    """Corner rows as both the driver and the record count them."""
    rows = decode(request, limits, result)
    if backend == "batch":
        state = worker_pdk(result["environment"])
        if state != "match":
            return unverified(rows, state)
    return rows


#: Written instead of a report when a submission returns none.
SUBMIT_ERROR = "submit-error.json"


def sim_env(paths):
    """One ngspice thread. Extra threads stall the transients on a loaded host."""
    return {
        **os.environ,
        "PDK_ROOT": str(paths.variant_dir.parent),
        "OMP_THREAD_LIMIT": "1",
        "OMP_NUM_THREADS": "1",
    }


def check_benches(benches):
    """A bench named twice would stage one directory twice and count it twice."""
    benches = list(benches)
    if not benches or len(set(benches)) != len(benches) or set(benches) - set(KINDS):
        raise ValueError(f"benches must be distinct names from {KINDS}: {benches}")
    return benches


def run(benches=KINDS, submit_budget_s=SUBMIT_BUDGET_S, temperatures=None):
    benches = check_benches(benches)
    temperatures = check_temperatures(temperatures)
    backend = "batch"  # a shared worker never runs the grid
    paths = pdk.resolve_pdk()
    if paths.variant != "gf180mcuD":
        raise ValueError("The compact deck requires gf180mcuD")
    env = sim_env(paths)
    rid = report.allocate_record_id(HERE, HERE)
    root = HERE / ".work" / rid
    provenance = {
        "run": rid,
        "backend": backend,
        "benches": benches,
        "temperatures_c": temperatures,
        "revision": paths.revision,
        "variant_dir": str(paths.variant_dir),
        "models": {
            f.name: deck_runner.sha256(f)
            for f in (paths.design_ngspice, paths.sm141064, paths.smbb000149)
        },
        "dirty": report.git_is_dirty(HERE),
        "driver": deck_runner.sha256(Path(__file__)),
        "klt": subprocess.check_output(["klt", "--version"], text=True).strip(),
    }
    print(f"Run {rid}", flush=True)
    report.write_once(root / "provenance.json", json.dumps(provenance, indent=2))
    deadline = time.monotonic() + submit_budget_s

    def campaign(job):
        kind, process = job
        body, request, limits = deck(
            process, kind, paths.variant_dir, backend, temperatures
        )
        directory = root / f"{kind}-{process}"
        report.write_once(directory / "body.spice", body)
        path = directory / "request.json"
        report.write_once(path, json.dumps(request, indent=2))
        if time.monotonic() > deadline:
            failure = {
                "error": None,
                "diagnostic": "submit budget spent before this request was sent",
            }
            report.write_once(directory / SUBMIT_ERROR, json.dumps(failure, indent=2))
            print(f"{directory.name} not sent: submit budget spent", flush=True)
            return True
        result, diagnostic = klt.run_klt(
            path,
            directory / ".work",
            backend,
            env=env,
            capacity_wait_s=600,
            retry=klt.RetryPolicy(
                max_submits=10_000,
                base_s=60,
                max_s=600,
                budget_s=max(0.0, deadline - time.monotonic()),
                backoff=True,
            ),
        )
        if result is None or klt.error_of(result):
            # Keep the refusal, so the record can count these corners as missing.
            failure = {"error": klt.error_of(result or {}), "diagnostic": diagnostic}
            report.write_once(directory / SUBMIT_ERROR, json.dumps(failure, indent=2))
            print(f"{directory.name} submission failed:\n{diagnostic}", flush=True)
            if result is not None:
                print(json.dumps(failure["error"], indent=2), flush=True)
            return True
        deck_runner.persist(directory, "", result, gz=True)
        rows = grade(request, limits, result, backend)
        passed = sum(r["status"] == "pass" for r in rows)
        print(f"{directory.name} {passed}/{len(rows)} within screens", flush=True)
        return passed != len(rows) or result["status"] != "pass"

    jobs = list(itertools.product(benches, corners.MOS_CORNERS))
    # A few fleet requests wait at a time; the rest take a slot as one frees.
    with ThreadPoolExecutor(min(len(jobs), IN_FLIGHT)) as pool:
        failed = any(list(pool.map(campaign, jobs)))
    return int(failed)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--benches",
        nargs="+",
        choices=KINDS,
        default=KINDS,
        help="Benches to run; default all. The record lists what a run contains.",
    )
    parser.add_argument(
        "--temperatures",
        nargs="+",
        type=int,
        choices=GRID_TEMPS_C,
        help="Temperatures in °C to run; default the whole grid. The record keeps the selection.",
    )
    parser.add_argument(
        "--submit-budget",
        type=float,
        default=SUBMIT_BUDGET_S,
        help=f"Seconds after the run begins until requests stop being sent; default {SUBMIT_BUDGET_S}",
    )
    args = parser.parse_args()
    try:
        check_benches(args.benches)
        check_temperatures(args.temperatures)
    except ValueError as exc:
        parser.error(str(exc))
    sys.exit(run(args.benches, args.submit_budget, args.temperatures))
