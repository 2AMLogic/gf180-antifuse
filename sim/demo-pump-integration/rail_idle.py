#!/usr/bin/env python3
"""sim/demo-pump-integration/rail_idle.py -- disabled-pump isolation and idle bias on one rail (#959).

One deck holds the whole shared rail: the pinned candidate pump with ``EN = 0``,
the extracted ``demo_analog`` assembly with its program leg off, and a proposed
isolation and idle-bias circuit built from PDK devices (``GUARD``). It is
instantiated twice: copy ``xd`` has the external 10.0 V source on its rail,
copy ``xu`` has no source attached at all.

    python3 sim/demo-pump-integration/rail_idle.py probe [--corner nominal]   # one local run, records nothing
    python3 sim/demo-pump-integration/rail_idle.py render DEST
    klt sim DEST/request.json --backend batch --wait-for-capacity 600 -o DEST/run --report-out DEST/run/report.json
    python3 sim/demo-pump-integration/rail_idle.py collect DEST/run --records-dir DEST/records

``collect`` writes to ``records/`` by default and refuses to replace a record that is already there; a
replay of the committed one therefore names its own ``--records-dir``.

stdlib only.
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

THIS_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(THIS_DIR.parent))
from harness.modload import load_module  # noqa: E402
from harness.pdk import read_sources_revision, resolve_pdk  # noqa: E402

RUNNER = load_module(THIS_DIR / "run_experiment.py", "sim_dpi_runner_for_rail")
M, DECKS = RUNNER.M, RUNNER.DECKS

RECORD_STEM = "rail-idle-959"
V_EXT = 10.0
T_STOP = 100e-6
T_EARLY = 70e-6
TRAN_STEP = "100n"
# Solver settings of every deck; the record quotes them, because condition 2 turns on a small difference.
SOLVER = {"reltol": "1e-4", "vntol": "1e-6", "abstol": "1e-12", "method": "gear"}

# Each resistor is two equal series elements, so no element holds more than about half the rail.
# (name, node a, node b, total drawn length in um at 1 um width; ppolyf_u_1k_6p0 is 1 kohm/sq)
RESISTORS = (
    ("rdt", "rail", "tap", 1720),   # rail-voltage detector divider, top
    ("rdb", "tap", "0", 280),       # rail-voltage detector divider, bottom
    ("rx", "vdd", "x", 2000),       # detector inverter load (VDD domain)
    ("rgk", "rail", "gk", 4000),    # keeper gate pull-up
    ("rgi", "rail", "gi", 1000),    # isolation gate pull-up
    ("rgl", "gi", "nl", 1000),      # isolation gate level divider (conducts only with EN = 1)
)

# (instance, model, d, g, s, b, geometry)
MOSFETS = (
    # series isolation switch between the rail and the pump output; off with EN = 0
    ("xiso", "pfet_10v0_asym", "pout", "gi", "iso", "iso", "w=40u l=0.6u m=8"),
    # isolation switch enable pull-down; gate is the pump's EN
    ("xnen", "nfet_10v0_asym", "nl", "en", "0", "0", "w=40u l=0.6u m=1"),
    # idle-bias keeper from VDD onto the rail
    ("xkp", "pfet_10v0_asym", "vdd", "gk", "kp", "kp", "w=40u l=0.6u m=8"),
    # rail detector: x falls when the rail is driven high
    ("xndet", "nfet_06v0", "x", "tap", "0", "0", "w=4u l=0.7u m=1"),
    # keeper enable: pulls the keeper gate low unless the rail is driven high
    ("xngk", "nfet_10v0_asym", "gk", "x", "0", "0", "w=40u l=0.6u m=1"),
)

# Limits applied to each |terminal pair| of the added devices. The 10 V figure is the
# drain-extension rating (drain-side pairs only). No rating of the 10 V devices' gate oxide
# is established (spec/breakdown-detect-decision.md OI-A), so their gate pairs are screened
# against the 3.3 V / 6 V tiers' 6.0 V figure.
DRAIN_PAIRS = ("ds", "gd", "db")
MOS_PAIRS = ("ds", "gs", "gd", "gb", "db", "sb")
GATE_PAIRS = ("gs", "gb")
SCREEN_TOL_V = 1e-3  # a peak counts as over a limit only above limit + this


def limit_for(model: str, pair: str) -> float:
    return 10.0 if "10v0" in model and pair in DRAIN_PAIRS else 6.0


def segments() -> list[tuple[str, str, str, float]]:
    """(element name, node a, node b, length um) for every series resistor element."""
    out = []
    for name, a, b, length in RESISTORS:
        mid = f"{name}_m"
        out += [(f"x{name}a", a, mid, length / 2), (f"x{name}b", mid, b, length / 2)]
    return out


def assembly_subckt(nodes: dict) -> list[str]:
    """The shared rail: pump (EN = 0), extracted assembly with the leg off, and the guard circuit."""
    analog = DECKS._analog_inst(nodes, "leg").split()
    off = {"mprog_en", "mread_en", "mrsel0", "mrsel1", "mrsel2", "mcsel0", "mcsel1", "mcsel2"}
    lines = [".subckt shared_rail rail vdd"]
    lines += [f"V{n} {n} 0 DC 0" for n in sorted(off)]
    lines += [
        "Vclamp_ vclamp 0 DC {vclamp_v}",
        "IMIREF 0 miref DC 1u",
        "EVDDL vddl 0 vdd 0 1",
        "EVDDH vddh 0 vdd 0 1",
        "VPUMP_EN en 0 DC 0",
        "XPUMP vdd 0 en pout pgood charge_pump_hv",
        "VAM_LEG rail leg DC 0",
        "VAM_ISO rail iso DC 0",
        "VAM_KP rail kp DC 0",
        " ".join(analog),
    ]
    lines += [f"{n} {d} {g} {s} {b} {model} {geom}" for n, model, d, g, s, b, geom in MOSFETS]
    lines += [f"{n} {a} {b} 0 ppolyf_u_1k_6p0 r_width=1u r_length={length:g}u" for n, a, b, length in segments()]
    lines.append(".ends shared_rail")
    return lines


def _node(copy: str, node: str) -> str:
    if node == "0":
        return "0"
    if node in ("rail", "vdd"):  # ports map to the top-level nets
        return f"{node}_{copy[1]}"
    return f"{copy}.{node}"


def monitors() -> tuple[list[str], list[str]]:
    lines, meas = [], []

    def add(name: str, a: str, b: str) -> None:
        lines.append(f"E{name} mon_{name} 0 {a} {b} 1")
        meas.append(f".meas tran {name}_mx MAX v(mon_{name})")
        meas.append(f".meas tran {name}_mn MIN v(mon_{name})")

    for copy in ("xd", "xu"):
        tag = copy[1]
        for name, _model, d, g, s, b, _geom in MOSFETS:
            term = {"d": d, "g": g, "s": s, "b": b}
            for pair in MOS_PAIRS:
                add(f"{tag}_{name}_{pair}", _node(copy, term[pair[0]]), _node(copy, term[pair[1]]))
        for name, a, b, _length in segments():
            add(f"{tag}_{name}_across", _node(copy, a), _node(copy, b))
            add(f"{tag}_{name}_suba", _node(copy, a), "0")
            add(f"{tag}_{name}_subb", _node(copy, b), "0")
    return lines, meas


def build_deck(corner: str, models_dir: str, nodes: dict, *, inc_extracted: str, inc_pump: str) -> str:
    vdd, vclamp = M.SENTINELS[corner][6:8]
    L = DECKS.corner_header("shared-rail disabled-pump isolation and idle bias", corner, models_dir,
                            include_hv10=True, gear=True)
    L += [
        f".options reltol={SOLVER['reltol']} vntol={SOLVER['vntol']} abstol={SOLVER['abstol']}",
        f'.include "{inc_extracted}"',
        f'.include "{inc_pump}"',
    ]
    L += [line.replace("{vclamp_v}", f"{vclamp:.4f}") for line in assembly_subckt(nodes)]
    L += [
        # Driven copy: VDD up in 1 us, then the external source ramps 0 -> 10.0 V over 2..12 us.
        f"VDD_D vdd_d 0 PWL(0 0 1u {vdd:.4f})",
        f"VEXT ext 0 PWL(0 0 2u 0 12u {V_EXT})",
        "VAM_SRC ext rail_d DC 0",
        "XD rail_d vdd_d shared_rail",
        # Undriven copy: nothing but the assembly touches rail_u.
        f"VDD_U vdd_u 0 PWL(0 0 1u {vdd:.4f})",
        "XU rail_u vdd_u shared_rail",
        "Eudelta udelta 0 rail_u vdd_u 1",
    ]
    mon_lines, mon_meas = monitors()
    L += mon_lines
    at = f"AT={T_STOP * 0.999:.6e}"
    early = f"AT={T_EARLY:.6e}"
    L += [
        f".tran {TRAN_STEP} {T_STOP:.6e} uic",
        # driven case
        f".meas tran d_vpp FIND v(rail_d) {at}",
        f".meas tran d_vdd FIND v(vdd_d) {at}",
        f".meas tran d_isrc FIND i(vam_src) {at}",
        f".meas tran d_isrc_early FIND i(vam_src) {early}",
        f".meas tran d_isrc_ramp_max MAX i(vam_src) FROM=2u TO=20u",
        f".meas tran d_isrc_ramp_min MIN i(vam_src) FROM=2u TO=20u",
        f".meas tran d_i_iso FIND i(v.xd.vam_iso) {at}",
        f".meas tran d_i_leg FIND i(v.xd.vam_leg) {at}",
        f".meas tran d_i_kp FIND i(v.xd.vam_kp) {at}",
        f".meas tran d_vpump FIND v(xd.pout) {at}",
        # undriven case
        f".meas tran u_vpp FIND v(rail_u) {at}",
        f".meas tran u_vdd FIND v(vdd_u) {at}",
        f".meas tran u_delta FIND v(udelta) {at}",
        f".meas tran u_delta_early FIND v(udelta) {early}",
        f".meas tran u_i_iso FIND i(v.xu.vam_iso) {at}",
        f".meas tran u_i_leg FIND i(v.xu.vam_leg) {at}",
        f".meas tran u_i_kp FIND i(v.xu.vam_kp) {at}",
        f".meas tran u_vpump FIND v(xu.pout) {at}",
        *mon_meas,
        ".end",
    ]
    return "\n".join(L) + "\n"


def extraction_for_deck(source: Path) -> tuple[str, dict]:
    text, nodes = M.DL.extracted_text((1, 1), source=source)
    return f"* Source extraction SHA-256: {M.sha256_file(source)}\n{text}", nodes


def require_pdk():
    pdk = resolve_pdk()
    if pdk.variant != M.PDK_VARIANT:
        raise ValueError(f"requires {M.PDK_VARIANT}, got {pdk.variant}")
    return pdk


def probe(corner: str) -> dict[str, float]:
    pdk = require_pdk()
    extraction, nodes = extraction_for_deck(M.DL.EXTRACTED)
    with tempfile.TemporaryDirectory(prefix="rail-idle-") as tmp:
        td = Path(tmp)
        DECKS.stage_inputs(td, extraction)
        deck = build_deck(corner, str(pdk.design_ngspice.parent.resolve()), nodes,
                          inc_extracted=str(td / "extracted.spice"), inc_pump=str(td / "charge_pump_hv.spice"))
        (td / "rail.cir").write_text(deck)
        r = subprocess.run(["ngspice", "-b", "-o", str(td / "rail.log"), str(td / "rail.cir")],
                           capture_output=True, text=True, env=dict(os.environ, OMP_NUM_THREADS="1"))
        log = (td / "rail.log").read_text()
        if r.returncode != 0:
            sys.exit(f"ngspice failed (rc={r.returncode}):\n{log[-3000:]}")
        vals = M.parse_log(log)
    for k, v in vals.items():
        if "_x" not in k:
            print(f"  {k} = {v:.7g}")
    for name, row in judge(vals)["devices"].items():
        print(f"  {name}: {row}")
    return vals


def render(dest: Path) -> dict:
    pdk = require_pdk()
    decks = dest / "decks"
    (decks / "models").mkdir(parents=True, exist_ok=True)
    extraction, nodes = extraction_for_deck(M.DL.EXTRACTED)
    (decks / "extracted.spice").write_text(extraction)
    shutil.copyfile(M.PUMP_NETLIST, decks / "charge_pump_hv.spice")
    models = (pdk.design_ngspice, pdk.sm141064, pdk.sm141064.with_suffix(".spice"),
              pdk.sm141064.with_name("sm141064_mim.spice"), pdk.smbb000149,
              pdk.smbb000149.with_suffix(".spice"), pdk.variant_dir / "SOURCES")
    for f in models:
        shutil.copyfile(f, decks / "models" / f.name)
    if read_sources_revision(decks / "models") != pdk.revision:
        raise ValueError("The PDK SOURCES revision changed while staging models")
    includes = ["decks/extracted.spice", "decks/charge_pump_hv.spice",
                *(f"decks/models/{f.name}" for f in models if f.name != "SOURCES")]
    manifest, provenance_decks = [], {}
    for corner in M.SENTINELS:
        uid = f"rail_idle__{corner}"
        path = f"decks/{uid}.cir"
        (dest / path).write_text(build_deck(corner, "models", nodes, inc_extracted="extracted.spice",
                                            inc_pump="charge_pump_hv.spice"))
        provenance_decks[uid] = {"sha256": M.sha256_file(dest / path), "includes": includes}
        manifest.append({"id": uid, "deck": path, "inputs": ["decks/models/SOURCES"], "outputs": [],
                         "timeout_s": 1800})
    request = {
        "backend": "batch", "engine": "ngspice", "models": {"pdk": M.PDK_VARIANT}, "decks": manifest,
        "options": {"max_workers": 5, "ngspice_init": ["set num_threads=1"], "timeout_s": 1800},
        "batch": {"job_timeout_s": 3500, "capacity_wait_s": 600},
    }
    inputs = {
        "extracted_analog_sha256": M.sha256_file(M.DL.EXTRACTED),
        "pdk_variant": pdk.variant, "open_pdks_revision": pdk.revision,
        "declared_inputs": ["decks/models/SOURCES"], "decks": provenance_decks,
        "staged_input_sha256": {n: M.sha256_file(dest / n) for n in sorted({*includes, "decks/models/SOURCES"})},
    }
    (dest / "inputs.json").write_text(json.dumps(inputs, indent=2, sort_keys=True) + "\n")
    (dest / "request.json").write_text(json.dumps(request, indent=2) + "\n")
    return request


def peak(meas: dict[str, float], key: str) -> float:
    return max(abs(meas[f"{key}_mx"]), abs(meas[f"{key}_mn"]))


def judge(meas: dict[str, float]) -> dict:
    """Verdicts and added-device terminal peaks (both copies, whole transient) for one corner."""
    devices = {}
    for name, model, *_ in MOSFETS:
        pairs = {p: round(max(peak(meas, f"{t}_{name}_{p}") for t in "du"), 4) for p in MOS_PAIRS}
        devices[name] = {
            "model": model, "pairs_v": pairs,
            "over_limit": sorted(p for p, v in pairs.items() if v > limit_for(model, p) + SCREEN_TOL_V),
        }
    resistors = {
        "max_across_element_v": round(max(peak(meas, f"{t}_{n}_across") for t in "du" for n, *_ in segments()), 4),
        "max_to_substrate_v": round(max(peak(meas, f"{t}_{n}_sub{e}")
                                        for t in "du" for n, *_ in segments() for e in "ab"), 4),
    }
    return {
        "i_source_ua": meas["d_isrc"] * 1e6,
        "source_verdict": "PASS" if abs(meas["d_isrc"]) * 1e6 <= M.WORKING_CONTRACT["backfeed_max_ua"] else "FAIL",
        "vpp_minus_vdd_v": meas["u_delta"],
        "idle_verdict": "PASS" if meas["u_delta"] >= 0.0 else "FAIL",
        "devices": devices,
        "resistors": resistors,
    }


#: Body-junction terminal pairs of the added devices; every other terminal pair is not a junction voltage
#: (``ds`` equals ``db`` here, because each source is tied to its body).
JUNCTION_PAIRS = ("db", "sb")


def junction_extrema(res: dict) -> dict:
    """Signed body-junction extrema of the added devices, split by polarity, over corners and both copies.

    Forward is terminal above the n-well for a p-channel device and terminal below the body for an
    n-channel one. Each entry is ``(volts >= 0, corner, copy)``.
    """
    out = {}
    for name, model, *_ in MOSFETS:
        fwd_end, fwd_sign, rev_end = ("mx", 1.0, "mn") if model.startswith("pfet") else ("mn", -1.0, "mx")
        for pair in JUNCTION_PAIRS:
            def worst(end: str, sign: float) -> tuple:
                return max(((max(0.0, sign * r["measurements"][f"{t}_{name}_{pair}_{end}"]), c, t)
                            for c, r in res.items() for t in "du"), key=lambda x: x[0])

            out[name, pair] = {"forward": worst(fwd_end, fwd_sign), "reverse": worst(rev_end, -fwd_sign)}
    return out


def junction_section(res: dict) -> list[str]:
    ext = junction_extrema(res)
    copies = {"d": "source attached", "u": "no source"}
    L = [
        "",
        "## Added-device body junctions, by polarity",
        "",
        "The table above takes the larger magnitude of the two polarities. The 10 V drain-extension figure is a "
        "blocking (reverse) rating and **cannot qualify a forward-biased junction**, so the signed extrema are "
        "split here. Forward is drain or source above the n-well (`pfet`), or below the body (`nfet`).",
        "",
        "| Device | Pair | Forward peak | Where (forward) | Reverse peak |",
        "|---|---|---:|---|---:|",
    ]
    for (name, pair), e in ext.items():
        v, corner, copy = e["forward"]
        where = f"`{corner}`, {copies[copy]}" if v >= SCREEN_TOL_V else "–"
        L.append(f"| `{name}` | `{pair}` | {v:.3f} V | {where} | {e['reverse'][0]:.3f} V |")
    L += [
        "",
        "**The forward-junction limit of these devices is open**: this repo establishes no forward voltage, "
        "injection current or duration limit for them, and no forward peak above is qualified. Junction current "
        "was not measured separately from channel current. These are voltage extrema over a transient; they "
        "establish neither damage nor safety.",
    ]
    return L


def rating_statements(res: dict) -> list[str]:
    """The 10 V devices' drain-side and gate-side statements, worded from the measured peaks."""
    peaks = [(r["devices"][name]["pairs_v"][p], name, p, corner)
             for corner, r in res.items() for name, model, *_ in MOSFETS if "10v0" in model for p in MOS_PAIRS]
    drain = [x for x in peaks if x[2] in DRAIN_PAIRS]
    d_max = max(x[0] for x in drain)
    limit = limit_for("10v0", "ds")
    names = ", ".join(f"`{n}`" for n in sorted({x[1] for x in drain if x[0] >= d_max - SCREEN_TOL_V}))
    if d_max > limit + SCREEN_TOL_V:
        verdict = f"**exceeds** the {limit:g} V drain-side rating"
    elif d_max >= limit - SCREEN_TOL_V:
        verdict = (f"is **at** the {limit:g} V drain-side rating, with no margin (the screen counts a pair as "
                   f"over only above the limit plus {SCREEN_TOL_V * 1e3:g} mV)")
    else:
        verdict = f"is below the {limit:g} V drain-side rating"
    g_max, g_name, g_pair, g_corner = max((x for x in peaks if x[2] in GATE_PAIRS), key=lambda x: x[0])
    vdd = res[g_corner]["measurements"]["u_vdd"]
    return [
        f"- The 10 V devices' largest drain-side peak, {d_max:.3f} V ({names}), {verdict}, at a {V_EXT} V source.",
        "- The 10 V devices' **gate-oxide rating is open** (`spec/breakdown-detect-decision.md` OI-A). Their "
        f"largest gate-to-source or gate-to-bulk peak is {g_max:.3f} V (`{g_name}` `{g_pair}`, corner "
        f"`{g_corner}`, where `VDD` is {vdd:.3f} V).",
    ]


def in_sentinel_order(res: dict) -> dict:
    """Corners in the experiment's declared order, whatever order the record was loaded in."""
    return {**{c: res[c] for c in M.SENTINELS if c in res},
            **{c: res[c] for c in sorted(res) if c not in M.SENTINELS}}


def render_markdown(rec: dict) -> str:
    ex = rec["execution"]
    res = in_sentinel_order(rec["results"])
    n = len(res)
    n_src = sum(r["source_verdict"] == "PASS" for r in res.values())
    n_idle = sum(r["idle_verdict"] == "PASS" for r in res.values())
    L = [
        "# Record: Disabled-Pump Isolation and Idle Bias on the Shared `VPP` Rail (#959)",
        "",
        f"**Result: source current ≤ 50 µA in {n_src} of {n} sentinel corners; `VPP ≥ VDD` (F1 undriven) "
        f"in {n_idle} of {n}.** Simulation only.",
        "",
        "## Status of the limit",
        "",
        "The 50 µA figure is `WORKING_CONTRACT[\"backfeed_max_ua\"]`, from the **provisional** working contract "
        "(2026-12-02 operator ruling, PR #640 at `cf2ff73d`, still open). It is not a ratified spec limit. "
        "`VPP ≥ VDD` is `spec/leg-design-record.md` §1 item 1. Neither is relaxed here. The candidate on-die "
        "pump is not in Run 3 (2026-12-03 ruling on #637).",
        "",
        "## Circuit",
        "",
        "One `shared_rail` subcircuit, instantiated twice in one deck: the pinned `vendor/charge_pump_hv.spice` "
        "with `EN = 0`, the extracted `layout/demo_analog/pex/extracted.spice` with `PROG_EN`, `READ_EN` and all "
        "selects low, and the proposed guard circuit (PDK device models only):",
        "",
        "- **Isolation:** `xiso` (`pfet_10v0_asym`, source and well on the rail) in series with the pump output. "
        "Its gate is pulled to the rail; `xnen` would pull it down through a divider when `EN = 1`.",
        "- **Idle bias:** `xkp` (`pfet_10v0_asym`, well on the rail) from `VDD` to the rail. `xndet` watches a "
        "0.14 divider on the rail and `xngk` holds the keeper on until the rail is driven high.",
        "- Resistors are `ppolyf_u_1k_6p0`, two series elements each.",
        "",
        "Copy `xd` has the external source on its rail (`VDD` up in 1 µs, source ramped 0 → 10.0 V over "
        "2–12 µs). Copy `xu` has **no source attached**. Both start from zero and are read at 99.9 µs.",
        "",
        "## Condition 1: external 10.0 V, program leg off",
        "",
        "| Corner | Source current | vs. 50 µA | into leg `VPP` | into isolation switch | into keeper | "
        "rest (dividers, pull-ups) | pump `vout` |",
        "|---|---:|---|---:|---:|---:|---:|---:|",
    ]
    for c, r in res.items():
        m = r["measurements"]
        rest = m["d_isrc"] - m["d_i_leg"] - m["d_i_iso"] - m["d_i_kp"]
        L.append(f"| `{c}` | **{r['i_source_ua']:.4f} µA** | {r['source_verdict']} | {m['d_i_leg'] * 1e6:.4f} µA | "
                 f"{m['d_i_iso'] * 1e6:.4f} µA | {m['d_i_kp'] * 1e6:.4f} µA | {rest * 1e6:.4f} µA | "
                 f"{m['d_vpump']:.4f} V |")
    L += [
        "",
        "## Condition 2: external source disconnected, program leg off",
        "",
        "| Corner | Leg-side `VPP` | `VDD` | `VPP − VDD` | vs. `VPP ≥ VDD` | keeper current |",
        "|---|---:|---:|---:|---|---:|",
    ]
    for c, r in res.items():
        m = r["measurements"]
        L.append(f"| `{c}` | {m['u_vpp']:.6f} V | {m['u_vdd']:.6f} V | **{r['vpp_minus_vdd_v'] * 1e3:.4f} mV** | "
                 f"{r['idle_verdict']} | {m['u_i_kp'] * 1e6:.4f} µA |")
    if n_idle < n:
        failing = {c: r for c, r in res.items() if r["idle_verdict"] == "FAIL"}
        L += [
            "",
            "In the failing corners the rail settles below `VDD` with F1 undriven: "
            + ", ".join(f"`{c}` by {-r['vpp_minus_vdd_v'] * 1e3:.4f} mV at "
                        f"{r['measurements']['u_i_kp'] * 1e6:.4f} µA keeper current" for c, r in failing.items())
            + ". Each counts as FAIL against the inequality as written. No other keeper or resistor sizing was "
            "simulated.",
        ]
    L += [
        "",
        "Settling: between 70 µs and 99.9 µs the largest change across corners is "
        f"{max(abs(r['measurements']['d_isrc'] - r['measurements']['d_isrc_early']) for r in res.values()) * 1e6:.2e} µA "
        "in source current and "
        f"{max(abs(r['measurements']['u_delta'] - r['measurements']['u_delta_early']) for r in res.values()) * 1e3:.2e} mV "
        "in `VPP − VDD`.",
        "",
        f"Numeric resolution: the decks run with `reltol={SOLVER['reltol']}`, `vntol={SOLVER['vntol']}` V, "
        f"`abstol={SOLVER['abstol']}` A, `method={SOLVER['method']}` and a {TRAN_STEP}s print step. The smallest "
        f"`|VPP − VDD|` across corners is {min(abs(r['vpp_minus_vdd_v']) for r in res.values()) * 1e6:.1f} µV. "
        "`vntol` is a solver convergence tolerance, not an error bound on the result; no tolerance-tightening "
        "run was made.",
        "",
        "## Added-device terminal voltages (peak over both copies and the whole transient)",
        "",
        "| Device | Model | `ds` | `gs` | `gd` | `gb` | `db` | `sb` | Over screening limit |",
        "|---|---|---:|---:|---:|---:|---:|---:|---|",
    ]
    for name, model, *_ in MOSFETS:
        worst = {p: max(r["devices"][name]["pairs_v"][p] for r in res.values()) for p in MOS_PAIRS}
        over = sorted({p for r in res.values() for p in r["devices"][name]["over_limit"]})
        L.append(f"| `{name}` | `{model}` | " + " | ".join(f"{worst[p]:.3f} / {limit_for(model, p):g}" for p in MOS_PAIRS)
                 + f" | {', '.join(over) or 'none'} |")
    across = max(r["resistors"]["max_across_element_v"] for r in res.values())
    sub = max(r["resistors"]["max_to_substrate_v"] for r in res.values())
    L += [
        "",
        "Each cell is `worst peak over corners / screening limit applied to that pair`, in volts. The 10 V "
        "limit is the drain-extension rating, applied to `ds`, `gd` and `db` of the `_10v0_asym` devices. "
        "**Their gate pairs (`gs`, `gb`) are screened against a substitute 6.0 V figure** (the 3.3 V / 6 V "
        "tiers' value), because no gate-oxide rating of the 10 V devices is established; passing that screen "
        "does not show they are within rating. Ratings:",
        "",
        *rating_statements(res),
        f"- Resistor elements: at most {across:.3f} V across one element. The **resistor body-to-substrate "
        f"rating is open**; the peak is {sub:.3f} V.",
        *junction_section(res),
        "",
        "## Not demonstrated",
        "",
        "- **The leg's own devices are not made compliant.** The extracted assembly's 6 V-tier devices still see "
        "the 10.0 V rail ([`pump-integration.md`](pump-integration.md)). This circuit only isolates the pump "
        "and biases the rail.",
        "- **Source current below 10.0 V.** Largest **transient** source current during the 2-20 µs "
        "window, while the source ramps and the circuit is still switching (source → rail positive): "
        + ", ".join(f"`{c}` {r['measurements']['d_isrc_ramp_min'] * 1e3:.2f} / "
                    f"+{r['measurements']['d_isrc_ramp_max'] * 1e3:.2f} mA" for c, r in res.items())
        + ". These are not currents at a held bias, and this record has no settled measurement below 10.0 V, so "
        "it makes no statement about continuous conduction there. The 50 µA limit is stated at 10.0 V, so these "
        "extrema do not enter the verdict.",
        "- The isolation switch's **on state** (`EN = 1`, pump delivering) is not simulated, nor is supply "
        "sequencing with `VDD` absent.",
        "- No layout, extraction, mismatch or Monte Carlo of the guard circuit. Nothing here is measured silicon.",
        "",
        "## Provenance",
        "",
        f"- Extracted assembly sha256 `{rec['extracted_analog_sha256']}`; vendored pump sha256 "
        f"`{M.PUMP_PROVENANCE['sha256']}`.",
        f"- `{rec['pdk_variant']}`, open_pdks `{rec['open_pdks_revision']}`.",
        f"- Backend `{ex['backend']}`, {ex['engine']} {ex['engine_version']}, klt `{ex['klt_version']}`, "
        f"job(s) `{ex['remote_job_id']}`.",
        f"- Per-corner measurements and deck hashes: [`{RECORD_STEM}.json`]({RECORD_STEM}.json). Raw simulator "
        f"logs: [`{RECORD_STEM}-logs/`]({RECORD_STEM}-logs/).",
        "- Reproduce: `rail_idle.py render`, `klt sim`, `rail_idle.py collect --records-dir` (see the script's "
        "docstring).",
    ]
    return "\n".join(L) + "\n"


def collect(run_dir: Path, records: Path | None = None) -> dict:
    inputs = json.loads((run_dir.parent / "inputs.json").read_text())
    report = json.loads((run_dir / "report.json").read_text())
    units = {u["id"]: u for u in report.get("units") or report.get("decks") or []}
    jobs = RUNNER.batch_unit_jobs(report, list(units.values()))
    records = records or THIS_DIR / "records"
    logs = records / f"{RECORD_STEM}-logs"
    json_path, md_path = records / f"{RECORD_STEM}.json", records / f"{RECORD_STEM}.md"
    taken = [p.name for p in (json_path, md_path, logs) if p.exists() or p.is_symlink()]
    if taken:
        raise ValueError(f"records are append-only; already present in {records}: {', '.join(taken)}")
    results, job_ids, texts = {}, [], {}
    for corner in M.SENTINELS:
        uid = f"rail_idle__{corner}"
        unit = units[uid]
        if unit.get("status") not in ("pass", "passed", "ok"):
            raise ValueError(f"{uid}: status {unit.get('status')}")
        RUNNER.verify_unit_inputs(run_dir, unit, inputs)
        texts[uid] = (run_dir / uid / "stdout.bin").read_text(errors="replace")
        meas = M.parse_log(texts[uid])
        results[corner] = {**judge(meas), "job_id": jobs[uid], "deck_sha256": inputs["decks"][uid]["sha256"],
                           "measurements": meas}
        if jobs[uid] not in job_ids:
            job_ids.append(jobs[uid])
    env = report.get("environment") or {}
    rec = {
        "schema": "demo-pump-rail-idle/1", "issue": 959,
        **{k: inputs[k] for k in ("extracted_analog_sha256", "pdk_variant", "open_pdks_revision",
                                  "staged_input_sha256")},
        "solver": {**SOLVER, "tran_step": TRAN_STEP},
        "limits": {"i_source_max_ua": M.WORKING_CONTRACT["backfeed_max_ua"], "vpp_minus_vdd_min_v": 0.0,
                   "status": "50 uA is provisional (PR #640, unratified)"},
        "execution": {
            "backend": report.get("backend") or env.get("backend"),
            "engine": report.get("engine") or env.get("engine"),
            "engine_version": env.get("engine_version") or env.get("ngspice_version"),
            "klt_version": (report.get("provenance") or {}).get("klt_version") or env.get("klt_version"),
            "remote_job_id": ", ".join(job_ids),
        },
        "results": results,
    }
    outputs = {json_path: json.dumps(rec, indent=2, sort_keys=True) + "\n", md_path: render_markdown(rec)}
    outputs.update({logs / f"{uid}.log": text for uid, text in texts.items()})
    logs.mkdir(parents=True)
    for path, text in outputs.items():
        with path.open("x") as fh:  # exclusive: never replace a record
            fh.write(text)
    return rec


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="cmd", required=True)
    sub.add_parser("probe").add_argument("--corner", default="nominal", choices=list(M.SENTINELS))
    sub.add_parser("render").add_argument("dest", type=Path)
    coll = sub.add_parser("collect")
    coll.add_argument("run_dir", type=Path)
    coll.add_argument("--records-dir", type=Path, help="output directory (default: the committed records/)")
    args = parser.parse_args(argv)
    if args.cmd == "probe":
        probe(args.corner)
    elif args.cmd == "render":
        print(f"rendered {len(render(args.dest)['decks'])} decks to {args.dest}")
    else:
        collect(args.run_dir, args.records_dir)
        print(f"wrote {args.records_dir or THIS_DIR / 'records'}/{RECORD_STEM}.{{json,md}}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
