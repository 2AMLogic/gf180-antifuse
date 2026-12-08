#!/usr/bin/env python3
"""Reproducible ngspice PVT characterization for antifuse_macro Run-3 device substitutions.

Characterizes the two shuttle-specific device substitutions authorized for
``layout/antifuse_macro`` (issue #203 / PR #866):

1. ``RRB`` program-leg ballast: ``ppolyf_u_1k_6p0`` (``W = 2.0 um, L = 15.0 um``)
   vs ratified ``ppolyf_u_2k_6p0`` (``W = 2.0 um, L = 7.5 um``) and standalone
   ``demo_legs`` geometry (``W = 2.0 um, L = 7.5 um``) on a ``poly_res=1k``
   wafer across ``(res_ff, res_typical, res_ss) x (-40, 25, 27, 125 C)``.
2. ``ls_hv10`` cross-coupled PMOS pull-ups ``XM5``/``XM6``: ``pfet_06v0``
   (``L = 0.60 um, W = 5.0 um, nf = 1``) vs ``pfet_10v0_asym`` baseline across
   ``VDDH_II in {5.0, 6.0, 6.6, 7.5, 8.4, 9.0 V}`` and
   ``(typical, ff, ss) x (-40, 25, 125 C)`` at ``VDDL = 3.3 V, C_load = 100 fF``.
"""
from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
LS_HV10_SOURCE = ROOT / "design/netlists/ls_hv10.spice"
DEFAULT_RECORD_ID = "20261208-034500-67a6ade"

RES_CORNERS = ("res_ff", "res_typical", "res_ss")
RES_TEMPS_C = (-40, 25, 27, 125)
BALLAST_FLOOR_OHM = 5000.0

MOS_CORNERS = ("typical", "ff", "ss")
MOS_TEMPS_C = (-40, 25, 125)
VDDH_LEVELS_V = (5.0, 6.0, 6.6, 7.5, 8.4, 9.0)
VDDL_V = 3.3
LOAD_FF = 100.0


def resolve_ngspice_model_dir() -> tuple[Path, str]:
    """Locate ``gf180mcuD/libs.tech/ngspice`` and read its ``open_pdks`` commit."""
    candidates: list[Path] = []
    if os.environ.get("PDK_ROOT"):
        candidates.append(Path(os.environ["PDK_ROOT"]).expanduser())
    candidates.append(Path.home() / ".ciel")
    for root in candidates:
        ng_dir = root / "gf180mcuD/libs.tech/ngspice"
        if ng_dir.is_dir():
            sources = root / "gf180mcuD/SOURCES"
            pdk_rev = "unknown"
            if sources.is_file():
                for line in sources.read_text().splitlines():
                    parts = line.split()
                    if len(parts) >= 2 and parts[0] == "open_pdks":
                        pdk_rev = parts[1]
                        break
            return ng_dir.resolve(), pdk_rev
    raise FileNotFoundError(
        "Could not locate gf180mcuD/libs.tech/ngspice under $PDK_ROOT or ~/.ciel"
    )


def analytic_body_ohm(device: str, w_um: float, l_um: float, corner: str, temp_c: float) -> float:
    """Analytic body-only formula from spec/leg-design-record.md section 2."""
    if device == "ppolyf_u_1k_6p0":
        rsh = {"res_ff": 800.0, "res_typical": 1000.0, "res_ss": 1200.0}[corner]
        r_dl_um, r_dw_um = 3.85e-5, 0.0148
        tc1, tc2 = -9.39e-4, 2.51e-6
    elif device == "ppolyf_u_2k_6p0":
        rsh = {"res_ff": 1600.0, "res_typical": 2000.0, "res_ss": 2400.0}[corner]
        r_dl_um, r_dw_um = -0.0932, 0.02256
        tc1, tc2 = -1.669823e-3, 3.74326e-6
    else:
        raise ValueError(f"Unsupported resistor model: {device}")
    dt = temp_c - 25.0
    r_temp = 1.0 + tc1 * dt + tc2 * dt * dt
    r_l = l_um - 2.0 * r_dl_um
    r_w = w_um - 2.0 * r_dw_um
    return r_temp * (r_l / r_w) * rsh


def _run_ngspice(deck_text: str, ngspice_bin: str, work_dir: Path, stem: str) -> str:
    spice_path = work_dir / f"{stem}.spice"
    spice_path.write_text(deck_text)
    proc = subprocess.run(
        [ngspice_bin, "-b", str(spice_path)],
        capture_output=True,
        text=True,
        check=False,
    )
    out = proc.stdout + "\n" + proc.stderr
    if proc.returncode != 0:
        raise RuntimeError(f"ngspice failed on {stem} (rc={proc.returncode}):\n{out[-1200:]}")
    return out


def sim_resistor_point(
    point: tuple[str, int],
    model_dir: Path,
    ngspice_bin: str,
    work_dir: Path,
) -> list[dict]:
    corner, temp_c = point
    cases = (
        ("macro_1k_w2_l15", "ppolyf_u_1k_6p0", 2.0, 15.0),
        ("ratified_2k_w2_l7p5", "ppolyf_u_2k_6p0", 2.0, 7.5),
        ("standalone_legs_on_1k_w2_l7p5", "ppolyf_u_1k_6p0", 2.0, 7.5),
    )
    lines = [
        f"* RRB multi-corner resistance bench ({corner}, {temp_c} C)",
        f'.include "{model_dir}/design.ngspice"',
        f'.lib "{model_dir}/sm141064.ngspice" {corner}',
        f".temp {temp_c}",
        "V_sweep vbias 0 DC 1.0",
    ]
    for tag, model, w_um, l_um in cases:
        lines += [
            f"V_{tag} vbias n_{tag} DC 0.0",
            f"XR_{tag} n_{tag} 0 0 {model} r_width={w_um}u r_length={l_um}u m=1",
            f".meas dc i_{tag} FIND i(V_{tag}) AT=1.0",
        ]
    lines += [".dc V_sweep 0.5 1.0 0.5", ".end", ""]
    out = _run_ngspice("\n".join(lines), ngspice_bin, work_dir, f"res_{corner}_{temp_c}")
    vals = {
        k.lower(): float(v)
        for k, v in re.findall(r"(?m)^\s*(i_[a-z0-9_]+)\s*=\s*([+\-0-9.eE]+)", out, re.I)
    }
    rows = []
    for tag, model, w_um, l_um in cases:
        curr = abs(vals[f"i_{tag}".lower()])
        r_total = 1.0 / curr
        r_body = analytic_body_ohm(model, w_um, l_um, corner, float(temp_c))
        rows.append(
            {
                "case": tag,
                "model": model,
                "w_um": w_um,
                "l_um": l_um,
                "corner": corner,
                "temp_c": temp_c,
                "r_ngspice_total_ohm": round(r_total, 2),
                "r_analytic_body_ohm": round(r_body, 2),
                "headroom_vs_5k_pct": round((r_total / BALLAST_FLOOR_OHM - 1.0) * 100.0, 2),
                "meets_5k_floor": r_total >= BALLAST_FLOOR_OHM,
            }
        )
    return rows


def _macro_ls_hv10_subckt() -> str:
    """Exact antifuse_macro ls_hv10 subcircuit with pfet_06v0 (L=0.60u, W=5.0u) pull-ups."""
    return "\n".join(
        [
            ".subckt ls_hv10_pfet06v0 IN VDDL VSS OUT OUTB VDDH wpdn=20u lpdn=0.60u wpup=5u lpup=0.60u",
            "XM1 INB IN VSS VSS nfet_03v3 L=0.28u W=2u nf=1 ad='2u*0.18u' as='2u*0.18u' pd='2*(2u+0.18u)' ps='2*(2u+0.18u)' m=1",
            "XM2 INB IN VDDL VDDL pfet_03v3 L=0.28u W=4u nf=1 ad='4u*0.18u' as='4u*0.18u' pd='2*(4u+0.18u)' ps='2*(4u+0.18u)' m=1",
            "XM3 OUTB IN VSS VSS nfet_10v0_asym L=lpdn W=wpdn nf=1 ad='wpdn*1.48u' as='wpdn*0.48u' pd='2*(wpdn+1.48u)' ps='2*(wpdn+0.48u)' nrd=0 nrs=0 sa=0 sb=0 sd=0 m=1",
            "XM4 OUT INB VSS VSS nfet_10v0_asym L=lpdn W=wpdn nf=1 ad='wpdn*1.48u' as='wpdn*0.48u' pd='2*(wpdn+1.48u)' ps='2*(wpdn+0.48u)' nrd=0 nrs=0 sa=0 sb=0 sd=0 m=1",
            "XM5 OUT OUTB VDDH VDDH pfet_06v0 L=lpup W=wpup nf=1 ad='wpup*0.18u' as='wpup*0.18u' pd='2*(wpup+0.18u)' ps='2*(wpup+0.18u)' m=1",
            "XM6 OUTB OUT VDDH VDDH pfet_06v0 L=lpup W=wpup nf=1 ad='wpup*0.18u' as='wpup*0.18u' pd='2*(wpup+0.18u)' ps='2*(wpup+0.18u)' m=1",
            ".ends ls_hv10_pfet06v0",
        ]
    )


def sim_shifter_point(
    point: tuple[float, str, int],
    model_dir: Path,
    ngspice_bin: str,
    work_dir: Path,
) -> list[dict]:
    vddh, corner, temp_c = point
    dio_corner = f"diode_{corner}"
    lines = [
        f"* ls_hv10 pfet_06v0 vs pfet_10v0_asym bench (VDDH={vddh}V, {corner}, {temp_c}C)",
        f'.include "{model_dir}/design.ngspice"',
        f'.lib "{model_dir}/sm141064.ngspice" {corner}',
        f'.lib "{model_dir}/sm141064.ngspice" {dio_corner}',
        f'.lib "{model_dir}/smbb000149.ngspice" {corner}',
        f'.include "{LS_HV10_SOURCE}"',
        _macro_ls_hv10_subckt(),
        f".temp {temp_c}",
        f"VVDDL vddl 0 DC {VDDL_V}",
        "VIN in 0 PULSE(0 3.3 100n 2n 2n 200n 600n)",
    ]
    variants = (
        ("pfet_06v0_macro", "ls_hv10_pfet06v0"),
        ("pfet_10v0_asym_ref", "ls_hv10"),
    )
    for tag, subckt in variants:
        lines += [
            f"VVDDH_{tag} vddh_{tag} 0 DC {vddh}",
            f"X_{tag} in vddl 0 out_{tag} outb_{tag} vddh_{tag} {subckt} wpup=5u lpup=0.60u",
            f"CA_{tag} out_{tag} 0 {LOAD_FF}f",
            f"CB_{tag} outb_{tag} 0 {LOAD_FF}f",
            f".meas tran {tag}_tplh TRIG v(in) VAL={VDDL_V/2.0} RISE=1 TARG v(out_{tag}) VAL={vddh/2.0} RISE=1",
            f".meas tran {tag}_tphl TRIG v(in) VAL={VDDL_V/2.0} FALL=1 TARG v(out_{tag}) VAL={vddh/2.0} FALL=1",
            f".meas tran {tag}_out_hi FIND v(out_{tag}) AT=295n",
            f".meas tran {tag}_outb_lo FIND v(outb_{tag}) AT=295n",
            f".meas tran {tag}_out_lo FIND v(out_{tag}) AT=550n",
            f".meas tran {tag}_outb_hi FIND v(outb_{tag}) AT=550n",
            f".meas tran {tag}_ipeak MIN i(VVDDH_{tag}) FROM=98n TO=340n",
            f".meas tran {tag}_ileak_on FIND i(VVDDH_{tag}) AT=295n",
            f".meas tran {tag}_ileak_off FIND i(VVDDH_{tag}) AT=95n",
            f".meas tran {tag}_vout_min MIN v(out_{tag}) FROM=50n TO=560n",
            f".meas tran {tag}_vout_max MAX v(out_{tag}) FROM=50n TO=560n",
            f".meas tran {tag}_voutb_min MIN v(outb_{tag}) FROM=50n TO=560n",
            f".meas tran {tag}_voutb_max MAX v(outb_{tag}) FROM=50n TO=560n",
        ]
    lines += [".tran 0.2n 560n", ".end", ""]
    stem = f"shifter_{vddh:.1f}V_{corner}_{temp_c}".replace(".", "p")
    out = _run_ngspice("\n".join(lines), ngspice_bin, work_dir, stem)
    vals = {
        k.lower(): float(v)
        for k, v in re.findall(r"(?m)^\s*([a-z0-9_]+)\s*=\s*([+\-0-9.eE]+)", out, re.I)
    }

    if vddh <= 6.0 + 1e-9:
        soa = "within_6v0_nominal"
    elif vddh <= 6.6 + 1e-9:
        soa = "within_6v6_max_10pct"
    else:
        soa = "over_6v6_soa_pulsed_only"

    rows = []
    for tag, subckt in variants:
        p = tag.lower()
        out_hi = vals[f"{p}_out_hi"]
        outb_lo = vals[f"{p}_outb_lo"]
        out_lo = vals[f"{p}_out_lo"]
        outb_hi = vals[f"{p}_outb_hi"]
        tplh_ns = vals[f"{p}_tplh"] * 1e9
        tphl_ns = vals[f"{p}_tphl"] * 1e9
        vout_min = vals[f"{p}_vout_min"]
        vout_max = vals[f"{p}_vout_max"]
        voutb_min = vals[f"{p}_voutb_min"]
        voutb_max = vals[f"{p}_voutb_max"]
        # XM5: D=OUT, G=OUTB, S=B=VDDH; XM6: D=OUTB, G=OUT, S=B=VDDH
        vds_steady_pup = max(abs(vddh - out_lo), abs(vddh - outb_lo))
        vds_max_pup = max(abs(vddh - vout_min), abs(vddh - voutb_min), abs(vout_max - vddh), abs(voutb_max - vddh))
        vgs_max_pup = vds_max_pup
        vds_max_pdn = max(vout_max, voutb_max)
        switched = (
            min(out_hi, outb_hi) >= 0.95 * vddh
            and max(out_lo, outb_lo) <= 0.05 * vddh
            and tplh_ns > 0.0
            and tphl_ns > 0.0
        )
        rows.append(
            {
                "variant": tag,
                "subckt": subckt,
                "vddh_v": vddh,
                "vddl_v": VDDL_V,
                "load_ff": LOAD_FF,
                "corner": corner,
                "temp_c": temp_c,
                "tplh_ns": round(tplh_ns, 4),
                "tphl_ns": round(tphl_ns, 4),
                "i_peak_ma": round(abs(vals[f"{p}_ipeak"]) * 1e3, 4),
                "i_quiescent_on_na": round(abs(vals[f"{p}_ileak_on"]) * 1e9, 4),
                "i_quiescent_off_na": round(abs(vals[f"{p}_ileak_off"]) * 1e9, 4),
                "vds_steady_pup_v": round(vds_steady_pup, 4),
                "vds_max_pup_v": round(vds_max_pup, 4),
                "vgs_max_pup_v": round(vgs_max_pup, 4),
                "vds_max_pdn_v": round(vds_max_pdn, 4),
                "switched_rail_to_rail": switched,
                "pfet06v0_soa_status": soa if tag == "pfet_06v0_macro" else "within_10v0_asym_soa",
            }
        )
    return rows


def render_markdown(report: dict) -> str:
    """Render an append-only Markdown evidence summary with aligned tables."""
    res_rows = report["rrb_ballast_corners"]
    sh_rows = report["ls_hv10_envelope"]

    lines = [
        f"# Record `{report['record_id']}` — `antifuse_macro` `ppolyf_u_1k_6p0` Ballast and `ls_hv10` `pfet_06v0` Pull-Up Characterization",
        "",
        f"- **PDK**: `gf180mcuD` (`open_pdks {report['open_pdks_commit']}`)",
        f"- **Simulator**: `{report['ngspice_version']}`",
        "- **Scope**: Issue #203 / PR #866 (`layout/antifuse_macro` device-substitution PVT evidence supporting proposed [`spec/run3-macro-1k-and-hv10-pullup-decision.md`](../../../spec/run3-macro-1k-and-hv10-pullup-decision.md)).",
        "",
        "## 1. Program-Leg Ballast `RRB` Multi-Corner Resistance (`sm141064.ngspice`)",
        "",
        "| Case | Device | `W / L` (µm) | Corner | Temp (°C) | `ngspice` `R_total` (Ω) | Analytic `R_body` (Ω) | vs `5.0 kΩ` Floor | Meets `>= 5.0 kΩ`? |",
        "| --- | --- | --- | --- | ---: | ---: | ---: | ---: | --- |",
    ]
    for r in res_rows:
        sign = "+" if r["headroom_vs_5k_pct"] >= 0 else ""
        lines.append(
            f"| `{r['case']}` | `{r['model']}` | `{r['w_um']:g} / {r['l_um']:g}` | `{r['corner']}` | "
            f"{r['temp_c']} | {r['r_ngspice_total_ohm']:.2f} | {r['r_analytic_body_ohm']:.2f} | "
            f"{sign}{r['headroom_vs_5k_pct']:.2f}% | {'yes' if r['meets_5k_floor'] else '**no**'} |"
        )

    lines += [
        "",
        "## 2. `ls_hv10` (`pfet_06v0` `L = 0.60 µm, W = 5.0 µm` Pull-Ups) Worst-Case Corner Envelope Across `VDDH_II`",
        "",
        "Each row summarizes all 9 PVT corners (`typical`, `ff`, `ss` × `-40`, `25`, `125 °C`) at `VDDL = 3.3 V`, `C_load = 100 fF`:",
        "",
        "| `VDDH_II` (V) | Pull-up variant | Switched | Worst `t_PLH` (ns) | Worst `t_PHL` (ns) | Max `I_peak` (mA) | Max `I_quiescent` (nA) | Steady `|Vds_pup|` (V) | Peak `|Vds_pup|` / `|Vgs_pup|` (V) | `pfet_06v0` SOA Status |",
        "| ---: | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- |",
    ]
    for vddh in VDDH_LEVELS_V:
        for variant in ("pfet_06v0_macro", "pfet_10v0_asym_ref"):
            sub = [r for r in sh_rows if abs(r["vddh_v"] - vddh) < 1e-9 and r["variant"] == variant]
            n_ok = sum(1 for r in sub if r["switched_rail_to_rail"])
            max_tplh = max(r["tplh_ns"] for r in sub)
            max_tphl = max(r["tphl_ns"] for r in sub)
            max_ipeak = max(r["i_peak_ma"] for r in sub)
            max_ileak = max(max(r["i_quiescent_on_na"], r["i_quiescent_off_na"]) for r in sub)
            max_steady = max(r["vds_steady_pup_v"] for r in sub)
            max_vds = max(r["vds_max_pup_v"] for r in sub)
            soa = sub[0]["pfet06v0_soa_status"]
            lines.append(
                f"| {vddh:.1f} | `{variant}` | `{n_ok}/{len(sub)}` | {max_tplh:.3f} | {max_tphl:.3f} | "
                f"{max_ipeak:.3f} | {max_ileak:.3f} | {max_steady:.3f} | {max_vds:.3f} | `{soa}` |"
            )
    lines.append("")
    return "\n".join(lines)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--ngspice", default="ngspice")
    parser.add_argument("--record-id", default=DEFAULT_RECORD_ID)
    parser.add_argument("--out-dir", type=Path, default=HERE / "records")
    args = parser.parse_args()

    model_dir, pdk_rev = resolve_ngspice_model_dir()
    ver_proc = subprocess.run([args.ngspice, "-v"], capture_output=True, text=True, check=True)
    ver_line = next(
        (ln.strip("* ").strip() for ln in ver_proc.stdout.splitlines() if "ngspice-" in ln.lower()),
        "ngspice",
    )

    res_points = [(c, t) for c in RES_CORNERS for t in RES_TEMPS_C]
    sh_points = [(v, c, t) for v in VDDH_LEVELS_V for c in MOS_CORNERS for t in MOS_TEMPS_C]

    with tempfile.TemporaryDirectory() as tmp_str, ThreadPoolExecutor(max_workers=6) as pool:
        work_dir = Path(tmp_str)
        res_groups = list(
            pool.map(lambda pt: sim_resistor_point(pt, model_dir, args.ngspice, work_dir), res_points)
        )
        sh_groups = list(
            pool.map(lambda pt: sim_shifter_point(pt, model_dir, args.ngspice, work_dir), sh_points)
        )

    res_rows = [r for g in res_groups for r in g]
    sh_rows = [r for g in sh_groups for r in g]

    macro_1k_rows = [r for r in res_rows if r["case"] == "macro_1k_w2_l15"]
    min_1k = min(macro_1k_rows, key=lambda r: r["r_ngspice_total_ohm"])
    if not all(r["meets_5k_floor"] for r in macro_1k_rows):
        raise SystemExit(f"FAIL: macro_1k_w2_l15 dropped below 5 kOhm floor: {min_1k}")
    if not all(r["switched_rail_to_rail"] for r in sh_rows):
        bad = [r for r in sh_rows if not r["switched_rail_to_rail"]]
        raise SystemExit(f"FAIL: {len(bad)} shifter corners failed rail-to-rail switching: {bad[:2]}")

    report = {
        "record_id": args.record_id,
        "open_pdks_commit": pdk_rev,
        "ngspice_version": ver_line,
        "summary": {
            "macro_1k_min_r_total_ohm": min_1k["r_ngspice_total_ohm"],
            "macro_1k_min_r_body_ohm": min_1k["r_analytic_body_ohm"],
            "macro_1k_min_corner": f"{min_1k['corner']}_{min_1k['temp_c']}C",
            "macro_1k_min_headroom_pct": min_1k["headroom_vs_5k_pct"],
            "shifter_total_runs": len(sh_rows),
            "shifter_all_switched": True,
            "recommended_dc_vddh_ii_max_v": 6.0,
            "recommended_supply_tol_vddh_ii_max_v": 6.6,
        },
        "rrb_ballast_corners": res_rows,
        "ls_hv10_envelope": sh_rows,
    }

    args.out_dir.mkdir(parents=True, exist_ok=True)
    json_path = args.out_dir / f"{args.record_id}.json"
    md_path = args.out_dir / f"{args.record_id}.md"
    json_path.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n")
    md_path.write_text(render_markdown(report))
    print(
        f"Wrote {json_path.relative_to(ROOT)} and {md_path.relative_to(ROOT)} "
        f"(min R_1k={min_1k['r_ngspice_total_ohm']:.2f} ohm at {min_1k['corner']}/{min_1k['temp_c']}C, "
        f"shifter switched={len(sh_rows)}/{len(sh_rows)})"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
