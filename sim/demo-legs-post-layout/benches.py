#!/usr/bin/env python3
"""sim/demo-legs-post-layout benches.py -- SPICE deck and `klt sim` request builders.

The deck bodies (`prog_body`, `read_body`, `excl_body`) built on the deck copy
of the extraction, the per-bench `klt sim` requests (`make_request`) and the
deck files rendered for submission (`deck_files`). Imports one-way from
model.py (loaded via harness.modload under its fixed unique name, reusing the
copy the CLI facade already loaded); nothing in model.py imports this module.
Model constants are read live through `M.` at call time.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

THIS_DIR = Path(__file__).resolve().parent
SIM_DIR = THIS_DIR.parent

sys.path.insert(0, str(SIM_DIR))
from harness.modload import load_module  # noqa: E402

M = sys.modules.get("sim_dl_model") or load_module(THIS_DIR / "model.py", "sim_dl_model")


# ---------------------------------------------------------------------------
# Decks
# ---------------------------------------------------------------------------


def header(title, body_dir, pdk, lib_root):
    lines = [M.CB.body_header(pdk, body_dir, title, M.CANDIDATE, "progc", lib_root).rstrip()]
    lines.append(f".include {M.CB.rel_from(body_dir, body_dir / 'extracted.spice')}")
    return "\n".join(lines) + "\n"


def shared_supplies():
    """One swept supply per corner axis, shared by every copy in the deck."""
    return ["VDD vdd 0 DC 3.3", "EVDDL vddl 0 vdd 0 1", "EVDDH vddh 0 vdd 0 1",
            f"VCLAMP vclamp 0 DC {M.CB.fmt(M.VCLAMP_NOM)}", f"VPP vpp 0 DC {M.CB.fmt(M.VPP_DEMO)}"]


def ride():
    """VDDH_I rides on VPP over the pulse window (the `ride` gate drive)."""
    return "BVDDH vddh 0 V = 'v(vdd) + v(vpp)*(af_edge((time-t1)/tr) - af_edge((time-t1-tr-tw)/tr))'"


def enables(prefix, prog_en, read_en):
    """Per-copy reference current and enable levels tracking VDD."""
    p = prefix.lower()
    return [f"I{prefix}IREF 0 {p}iref DC {M.CB.fmt(M.IREF)}",
            f"E{prefix}REN {p}read_en 0 vdd 0 {M.CB.fmt(read_en)}"] + (
            [] if prog_en is None else [f"E{prefix}PEN {p}prog_en 0 vdd 0 {M.CB.fmt(prog_en)}"])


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
    for key, (a, b, _) in M.CB.TERMINAL_PAIRS.items():
        va = f"{inst}.{(cell['cap_cn'] if key == 'ox' and a == 'cn' else node[a]).lower()}"
        vb = f"{inst}.{node[b].lower()}"
        lines.append(f"BD{tag}_{key} d{tag}_{key} 0 V = 'v({va})-v({vb})'")
        meas.append({"name": f"{prefix}{tag}_mx_{key}", "spice": f".meas tran {prefix}{tag}_mx_{key} MAX v(d{tag}_{key})", "unit": "V"})
        meas.append({"name": f"{prefix}{tag}_mn_{key}", "spice": f".meas tran {prefix}{tag}_mn_{key} MIN v(d{tag}_{key})", "unit": "V"})
    return lines


def leg_pairs(meas, nodes, inst):
    lines = []
    for key in M.LEG_PAIRS:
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
    meas.append(M.CB.meas("tran", name, quantity, at, unit))


def prog_body(pdk, nodes, body_dir, lib_root, bench, variant):
    selected = M.ADDRESSES[bench]
    drive = bench.rsplit("_", 1)[1]
    L = [header(f"post-layout program pulse through the routed assembly, selected site {selected}, {drive} gate drive, {variant}",
                body_dir, pdk, lib_root).rstrip()]
    L += shared_supplies() + enables("M", None, 0.0) + selects("M", selected)
    L += M.CB.edge_lines("cinf")
    if drive == "ride":
        L = [line for line in L if not line.startswith("EVDDH")] + [ride()]
    L.append("BPEN mprog_en 0 V = 'v(vdd)*(af_edge((time-t1)/tr) - af_edge((time-t1-tr-tw)/tr))'")
    L.append(f".param t1={M.CB.fmt(M.T1)} tr={M.CB.fmt(M.TR)} tw={M.CB.fmt(M.TW)}")
    inst = "xmda"
    L.append(analog("M", nodes["PORTS"], "mblg"))
    meas = []
    r, c = selected
    sel = {**nodes["CELLS"][r, c], "cap_cn": nodes["SEL_CN"], "pl": nodes["SEL_PL"]}
    for name, quantity in (("vpp_mid", "v(vpp)"), ("vddh_mid", "v(vddh)"), ("vblg_mid", "v(mblg)"),
                           ("vbl_mid", f"v({inst}.{sel['bl'].lower()})"), ("vpl_mid", f"v({inst}.{sel['pl'].lower()})"),
                           ("vwl_mid", f"v({inst}.{sel['wl'].lower()})"), ("vcn_mid", f"v({inst}.{sel['cn'].lower()})")):
        find(meas, name, quantity, M.TMID, "V")
    sel_i = ammeter(inst)
    meas.append({"name": "isel_mx", "spice": f".meas tran isel_mx MAX {sel_i}", "unit": "A"})
    meas.append({"name": "isel_mn", "spice": f".meas tran isel_mn MIN {sel_i}", "unit": "A"})
    find(meas, "isel_mid", sel_i, M.TMID, "A")
    find(meas, "ipg_mid", "v(ipg)", M.TMID, "A")
    find(meas, "ird_mid", "v(ird)", M.TMID, "A")
    L.append(f"BIPG ipg 0 V = '{current(inst, 'mblg', nodes['PROG_CURRENT'])}'")
    L.append(f"BIRD ird 0 V = '{current(inst, 'mblg', nodes['READ_CURRENT'])}'")
    L += cell_pairs("sel", sel, meas, inst)
    for cc in range(3):
        if cc != c:
            tag = f"nb{cc}"
            L += cell_pairs(tag, nodes["CELLS"][r, cc], meas, inst)
            find(meas, f"{tag}_vbl_mid", f"v({inst}.{nodes['CELLS'][r, cc]['bl'].lower()})", M.TMID, "V")
            find(meas, f"{tag}_vcn_mid", f"v({inst}.{nodes['CELLS'][r, cc]['cn'].lower()})", M.TMID, "V")
    L += leg_pairs(meas, nodes, inst)
    if variant != "st":
        L.append(f"XBD {inst}.{nodes['SEL_CN'].lower()} {inst}.{nodes['SEL_PL'].lower()} af_breakdown en=1 prog=0 dyn=1 ubd=0.5")
        find(meas, "st_end", "v(xbd.st)", M.CB.TRIG_TMEAS, "1")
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
            L.append(f"R{prefix}PRG x{p}da.{nodes['SEL_CN'].lower()} x{p}da.{nodes['SEL_PL'].lower()} {M.CB.fmt(M.R_PROG_ASSUMED[filament])}")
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
        for level in (0.0, M.VPP_DEMO):
            tag = f"p{prog_en}r{read_en}_bl{int(level)}"
            p = tag.lower()
            L += enables(tag, float(prog_en), float(read_en)) + selects(tag, (1, 1))
            L.append(f"V{tag}BL {p}blg 0 DC {M.CB.fmt(level)}")
            L.append(analog(tag, nodes["PORTS"], f"{p}blg"))
            meas.append({"name": f"{tag}_ipg", "expr": current(f"x{p}da", f"{p}blg", nodes["PROG_CURRENT"])})
            meas.append({"name": f"{tag}_ird", "expr": current(f"x{p}da", f"{p}blg", nodes["READ_CURRENT"])})
            meas.append({"name": f"{tag}_vbl", "expr": f"v({p}blg)"})
            meas.append({"name": f"{tag}_vrdata", "expr": f"v({p}rdata)"})
    return "\n".join(L) + "\n", meas


def make_request(bench, measurements, units):
    req = {
        "netlist": "body.spice", "engine": "ngspice", "backend": "batch", "batch": dict(M.BATCH_OPTS),
        "models": {"pdk": "gf180mcuD", "lib": "libs.tech/ngspice/sm141064.ngspice"},
        "corners": {
            "process": [{"name": n, "sections": [m, cap, res]} for n, m, cap, res in M.PROCESSES],
            "supply_v": {"VDD": [round(v, 4) for v in M.VDD_POINTS], "VCLAMP": [round(v, 4) for v in M.VCLAMP_POINTS]},
            "temperature_c": list(M.TEMPS)},
        "measurements": measurements,
        "options": {"timeout_s": M.PER_UNIT_TIMEOUT_S, "keep_artifacts": True, "stage_model_inputs": True},
        "remote": {"hosts": max(1, -(-units // M.MAX_UNITS_PER_SHARD))},
    }
    if bench.startswith("prog"):
        req["analysis"] = {"kind": "tran", "args": f"{M.CB.fmt(M.TSTEP)} {M.CB.fmt(M.TSTOP)} uic"}
    else:
        req["analysis"] = {"kind": "op", "args": ""}
    return req


def deck_parts(bench, variant, pdk, body_dir, lib_root):
    extraction, nodes = M.extracted_text(M.ADDRESSES[bench])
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
