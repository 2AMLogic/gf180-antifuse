#!/usr/bin/env python3
"""sim/demo-pump-integration benches.py -- SPICE deck and `klt sim` request builders.

The deck builders (``build_hookup_deck`` on the extracted `demo_analog`
assembly with its leg and cell monitors, ``build_backfeed_deck`` and
``build_load_deck`` on the vendored pump alone), the input staging and the
bench dispatch they share (``stage_inputs``, ``build_deck``) and the batch
matrix rendered for submission (``render_matrix``). Imports one-way from
model.py (loaded via harness.modload under its fixed unique name, reusing the
copy the CLI facade already loaded); nothing in model.py imports this module.
Model constants and helpers are read live through `M.` at call time.

stdlib only; the harness (sim/harness) and sim/demo-legs-post-layout are used
as libraries.
"""

from __future__ import annotations

import json
import shutil
import sys
from pathlib import Path

THIS_DIR = Path(__file__).resolve().parent
SIM_DIR = THIS_DIR.parent

sys.path.insert(0, str(SIM_DIR))
from harness.modload import load_module  # noqa: E402
from harness.pdk import read_sources_revision, resolve_pdk  # noqa: E402

M = sys.modules.get("sim_dpi_model") or load_module(THIS_DIR / "model.py", "sim_dpi_model")
DL_BENCHES = sys.modules.get("sim_dl_benches") or load_module(SIM_DIR / "demo-legs-post-layout" / "benches.py", "sim_dl_benches")


def corner_header(title: str, corner_name: str, models_dir: str, *, include_hv10: bool = True,
                  gear: bool = False) -> list[str]:
    mos, mim, res, bjt, moscap, temp_c, _vdd, _vclamp = M.SENTINELS[corner_name]
    lines = [
        f"* {title} [{corner_name}]",
        f'.include "{models_dir}/design.ngspice"',
        f'.lib "{models_dir}/sm141064.ngspice" {mos}',
        f'.lib "{models_dir}/sm141064.ngspice" {mim}',
        f'.lib "{models_dir}/sm141064.ngspice" {res}',
        f'.lib "{models_dir}/sm141064.ngspice" {bjt}',
        f'.lib "{models_dir}/sm141064.ngspice" {moscap}',
    ]
    if include_hv10:
        lines.append(f'.lib "{models_dir}/smbb000149.ngspice" {mos}')
    lines.append(f".temp {temp_c}")
    if gear:
        lines.append(".options gmin=1e-13 reltol=3e-3 method=gear maxord=2")
    else:
        lines.append(".options gmin=1e-13 reltol=3e-3")
    return lines


def _analog_inst(nodes: dict, vpp_node: str = "vpp_leg") -> str:
    nets = {
        "BLG_I": "mblg",
        "CSEL_0": "mcsel0", "CSEL_1": "mcsel1", "CSEL_2": "mcsel2",
        "IREF": "miref", "PROG_EN": "mprog_en", "RDATA": "mrdata", "READ_EN": "mread_en",
        "RSEL_0": "mrsel0", "RSEL_1": "mrsel1", "RSEL_2": "mrsel2",
        "VCLAMP": "vclamp", "VDD": "vdd", "VDDH_I": "vddh", "VDDL": "vddl",
        "VPP": vpp_node, "VSS": "0",
    }
    return f"XMDA {' '.join(nets[p] for p in nodes['PORTS'])} demo_analog"


def _leg_and_cell_monitors(nodes: dict, inst: str = "xmda") -> tuple[list[str], list[str]]:
    """Linear difference sources + MAX/MIN .meas lines (smooth Jacobian, matches sim/demo-legs-post-layout)."""
    sel = {**nodes["CELLS"][1, 1], "cap_cn": nodes["SEL_CN"], "pl": nodes["SEL_PL"]}
    meas: list[dict[str, str]] = []
    lines = DL_BENCHES.cell_pairs("sel", sel, meas, inst)
    lines += DL_BENCHES.leg_pairs(meas, nodes, inst)
    return lines, [m["spice"] for m in meas]


def build_hookup_deck(bench: str, corner_name: str, models_dir: str, nodes: dict,
                      *, inc_extracted: str, inc_pump: str, inc_bd_params: str, inc_bd_elem: str) -> str:
    use_pump = bench.startswith("pump_")
    use_ride = "_ride_" in bench
    vbd = M.VBD_TYP if bench.endswith("vbd9") else M.VBD_ASSUMED
    ebd = vbd / M.C1_TOX
    _mos, _mim, _res, _bjt, _moscap, _temp, vdd, vclamp = M.SENTINELS[corner_name]

    L = corner_header(f"demo pump/fallback integration bench: {bench}", corner_name, models_dir,
                      include_hv10=use_pump, gear=use_pump)
    L += [
        f'.include "{inc_bd_params}"',
        f'.include "{inc_bd_elem}"',
        f".param bd_ebd={ebd:.6e}",
        f'.include "{inc_extracted}"',
    ]
    if use_pump:
        L.append(f'.include "{inc_pump}"')
    L += M.CB.edge_lines("cinf")
    L += [
        f".param t1={M.T_PROG_ON:.6e} tr={M.T_PROG_EDGE:.6e} tw={M.T_PROG_W:.6e}",
        f".param tr1={M.T_READ_ON:.6e} trr={M.T_READ_EDGE:.6e} trw={M.T_READ_W:.6e}",
        f"VDD vdd 0 DC {vdd:.4f}",
        "EVDDL vddl 0 vdd 0 1",
        f"VCLAMP vclamp 0 DC {vclamp:.4f}",
        "IMIREF 0 miref DC 1u",
        # Selected cell (1, 1) Gmin: RSEL_1=VDDL, CSEL_1=VDDL
        "VRSEL0 mrsel0 0 DC 0",
        "ERSEL1 mrsel1 0 vddl 0 1",
        "VRSEL2 mrsel2 0 DC 0",
        "VCSEL0 mcsel0 0 DC 0",
        "ECSEL1 mcsel1 0 vddl 0 1",
        "VCSEL2 mcsel2 0 DC 0",
        # Sequencer PROG_EN: C-infinity pulse at t1 (using BSH SH node from CB.edge_lines)
        "BPEN mprog_en 0 V = 'v(vdd)*v(sh)'",
        # Sequencer READ_EN: C-infinity 400 ns read window after 6.4 us recovery
        "BREN mread_en 0 V = 'v(vdd)*(af_edge((time-tr1)/trr) - af_edge((time-tr1-trr-trw)/trr))'",
    ]

    if use_pump:
        L += [
            f"VPUMP_EN pump_en 0 PWL(0 0 {M.T_EN_RISE:.6e} 0 {M.T_EN_RISE + 1e-9:.6e} {vdd:.4f} "
            f"{M.T_REC_6P4:.6e} {vdd:.4f} {M.T_REC_6P4 + 1e-9:.6e} 0)",
            "XPUMP vdd 0 pump_en vpp_src pgood charge_pump_hv",
            "VVPP_AM vpp_src vpp_leg DC 0",
        ]
    else:
        L += [
            f"VVPP_EXT vpp_src 0 DC {M.WORKING_CONTRACT['vpp_light_load_nom_v']:.4f}",
            "VVPP_AM vpp_src vpp_leg DC 0",
            "VPGOOD pgood 0 DC 0",
        ]

    if use_ride:
        # Smooth C-infinity ride drive matching sim/demo-legs-post-layout/benches.py
        L.append("BVDDH vddh 0 V = 'v(vdd) + v(vpp_leg)*v(sh)'")
    else:
        L.append("EVDDH vddh 0 vdd 0 1")

    L.append(_analog_inst(nodes, "vpp_leg"))
    L.append(f"XBD xmda.{nodes['SEL_CN'].lower()} xmda.{nodes['SEL_PL'].lower()} af_breakdown en=1 prog=0 dyn=1 ubd=0.5")

    mon_lines, mon_meas = _leg_and_cell_monitors(nodes)
    L += mon_lines

    sel = nodes["CELLS"][1, 1]
    vbl = f"v(xmda.{sel['bl'].lower()})"
    vcn = f"v(xmda.{nodes['SEL_CN'].lower()})"
    vpl = f"v(xmda.{nodes['SEL_PL'].lower()})"
    isel = "i(v.xmda.vamc)"

    meas = [
        f".meas tran vpp_pre FIND v(vpp_leg) AT={M.T_PRE_MEAS:.6e}",
        f".meas tran pgood_pre FIND v(pgood) AT={M.T_PRE_MEAS:.6e}",
        f".meas tran vpp_sw_min MIN v(vpp_leg) FROM={M.T_PROG_ON:.6e} TO={M.T_PROG_ON + 0.3e-6:.6e}",
        f".meas tran vpp_hold_min MIN v(vpp_leg) FROM={M.T_PROG_ON:.6e} TO={M.T_PROG_OFF:.6e}",
        f".meas tran vpp_hold_max MAX v(vpp_leg) FROM={M.T_PROG_ON:.6e} TO={M.T_PROG_OFF:.6e}",
        f".meas tran vpp_mid FIND v(vpp_leg) AT={M.T_MID:.6e}",
        f".meas tran vpp_rec_6p4 FIND v(vpp_leg) AT={M.T_REC_6P4:.6e}",
        ".meas tran vpp_peak MAX v(vpp_leg)",
        f".meas tran vblg_mid FIND v(mblg) AT={M.T_MID:.6e}",
        f".meas tran vbl_mid FIND {vbl} AT={M.T_MID:.6e}",
        f".meas tran vcn_mid FIND {vcn} AT={M.T_MID:.6e}",
        f".meas tran vpl_mid FIND {vpl} AT={M.T_MID:.6e}",
        f".meas tran vblg_settle_400n FIND v(mblg) AT={M.T_SETTLE_400N:.6e}",
        f".meas tran vbl_settle_400n FIND {vbl} AT={M.T_SETTLE_400N:.6e}",
        f".meas tran vcn_settle_400n FIND {vcn} AT={M.T_SETTLE_400N:.6e}",
        f".meas tran vblg_read FIND v(mblg) AT={M.T_READ_MEAS:.6e}",
        f".meas tran vrdata_read FIND v(mrdata) AT={M.T_READ_MEAS:.6e}",
        f".meas tran isel_mx MAX {isel}",
        f".meas tran isel_mid FIND {isel} AT={M.T_MID:.6e}",
        ".meas tran ivpp_mx MAX i(vvpp_am)",
        f".meas tran ivpp_mid FIND i(vvpp_am) AT={M.T_MID:.6e}",
        f".meas tran st_end FIND v(xbd.st) AT={M.T_REC_6P4:.6e}",
    ] + mon_meas

    tran_cmd = f".tran 1n {M.T_STOP_HOOKUP:.6e} 0 0.5n uic" if use_pump else f".tran 10n {M.T_STOP_HOOKUP:.6e} uic"
    L += [
        tran_cmd,
        *meas,
        ".end",
    ]
    return "\n".join(L) + "\n"


def build_backfeed_deck(corner_name: str, models_dir: str, *, inc_pump: str) -> str:
    """Measure backfeed into disabled (EN=0) charge_pump_hv at 10.0 V and 6.0 V, plus open idle VOUT."""
    _mos, _mim, _res, _bjt, _moscap, _temp, vdd, _vclamp = M.SENTINELS[corner_name]
    L = corner_header("disabled pump (EN=0) backfeed and idle VOUT screen", corner_name, models_dir,
                      include_hv10=True, gear=True)
    L += [
        f'.include "{inc_pump}"',
        f"VDD vdd 0 DC {vdd:.4f}",
        "VEN_LO en_lo 0 DC 0",
        # Copy A: external VPP ramped 0 -> 10.0 V over 1 us, held to 10 us
        "XP10 vdd 0 en_lo vout10 pgood10 charge_pump_hv",
        "VEXT10 ext10 0 PWL(0 0 1u 10.0 10u 10.0)",
        "VAM10 ext10 vout10 DC 0",
        # Copy B: external VPP ramped 0 -> 6.0 V over 1 us, held to 10 us
        "XP6 vdd 0 en_lo vout6 pgood6 charge_pump_hv",
        "VEXT6 ext6 0 PWL(0 0 1u 6.0 10u 6.0)",
        "VAM6 ext6 vout6 DC 0",
        # Copy C: open output (no external VPP) with EN=0, measuring idle VOUT and IDD
        "EVDD_C vdd_c_src 0 vdd 0 1",
        "VAM_IDD vdd_c_src vdd_c_in DC 0",
        "XPOPEN vdd_c_in 0 en_lo vout_open pgood_open charge_pump_hv",
        ".tran 10n 10u uic",
        ".meas tran i_backfeed_10v_ss FIND i(vam10) AT=9.5u",
        ".meas tran i_backfeed_10v_pk MAX i(vam10) FROM=1.0u TO=10u",
        ".meas tran i_backfeed_6v_ss FIND i(vam6) AT=9.5u",
        ".meas tran i_backfeed_6v_pk MAX i(vam6) FROM=1.0u TO=10u",
        ".meas tran vout_en_low_idle FIND v(vout_open) AT=9.5u",
        ".meas tran idd_en_low FIND i(vam_idd) AT=9.5u",
        ".end",
    ]
    return "\n".join(L) + "\n"


def build_load_deck(bench: str, corner_name: str, models_dir: str, *, inc_pump: str) -> str:
    """Single-pump switched-load deck.

    The load current ramps linearly over ``M.T_LOAD_EDGE`` from ``M.T_LOAD_START``, holds
    full current for ``M.T_LOAD_PLATEAU`` (12.740 us at the committed schedule: 254.8 cycles
    at 20 MHz, with 255 cycles between its half-current points) and is back at zero at
    ``M.T_LOAD_END``. The hold minima span both edges; ``M.T_LOAD_REC`` is the recovery
    sample, 6.4 us after the current reaches zero.
    """
    _mos, _mim, _res, _bjt, _moscap, _temp, vdd, _vclamp = M.SENTINELS[corner_name]
    if bench == "pump_load_1p8m":
        i_load = M.WORKING_CONTRACT["provisional_hard_short_ma"] * 1e-3
        label = "PROVISIONAL 1.8 mA ballast-only hard-short load"
    else:
        i_load = M.WORKING_CONTRACT["pl_driven_45corner_c1_max_ua"] * 1e-6
        label = "45-corner PL-driven C1 evidence bound 112.7 uA"
    t_on = M.T_LOAD_START
    t_edge = M.T_LOAD_EDGE
    t_off = M.T_LOAD_END
    t_rec = M.T_LOAD_REC
    L = corner_header(f"pump switched-load ({label})", corner_name, models_dir, include_hv10=True, gear=True)
    L += [
        f'.include "{inc_pump}"',
        f"VDD vdd 0 DC {vdd:.4f}",
        f"VEN en 0 PWL(0 0 100n 0 101n {vdd:.4f})",
        "XP vdd 0 en vout pgood charge_pump_hv",
        f"IL vout 0 PWL(0 0 {t_on:.6e} 0 {t_on + t_edge:.6e} {i_load:.6e} "
        f"{t_off - t_edge:.6e} {i_load:.6e} {t_off:.6e} 0)",
        ".tran 1n 21.0u 0 0.5n",
        ".meas tran vout_pre FIND v(vout) AT=1.4u",
        f".meas tran vout_hold_min MIN v(vout) FROM={t_on:.6e} TO={t_off:.6e}",
        f".meas tran vout_hold_end FIND v(vout) AT={t_off - 0.05e-6:.6e}",
        f".meas tran vout_rec_6p4 FIND v(vout) AT={t_rec:.6e}",
        f".meas tran pgood_min MIN v(pgood) FROM={t_on:.6e} TO={t_off:.6e}",
        ".end",
    ]
    return "\n".join(L) + "\n"


def stage_inputs(dest_dir: Path, extraction: str) -> None:
    """Write the extracted assembly and copy the pump and breakdown models into ``dest_dir``."""
    dest_dir = Path(dest_dir)
    (dest_dir / "extracted.spice").write_text(extraction)
    shutil.copy2(M.PUMP_NETLIST, dest_dir / "charge_pump_hv.spice")
    shutil.copy2(M.REPO_ROOT / "design/breakdown/breakdown_params.spice", dest_dir / "breakdown_params.spice")
    shutil.copy2(M.REPO_ROOT / "design/breakdown/af_breakdown.spice", dest_dir / "af_breakdown.spice")


def _include(inc_dir: Path | None, filename: str) -> str:
    return filename if inc_dir is None else str(Path(inc_dir) / filename)


def build_deck(bench: str, corner_name: str, models_dir: str, nodes: dict, *, inc_dir: Path | None = None) -> str:
    """The deck for one bench at one corner.

    ``.include`` paths are bare filenames beside the deck (the batch matrix,
    whose inputs klt stages with it) or, under ``inc_dir``, absolute paths into
    that directory (the local probe).
    """
    inc_pump = _include(inc_dir, "charge_pump_hv.spice")
    if bench == "backfeed_en_low":
        return build_backfeed_deck(corner_name, models_dir, inc_pump=inc_pump)
    if bench in M.LOAD_BENCHES:
        return build_load_deck(bench, corner_name, models_dir, inc_pump=inc_pump)
    return build_hookup_deck(
        bench, corner_name, models_dir, nodes,
        inc_extracted=_include(inc_dir, "extracted.spice"),
        inc_pump=inc_pump,
        inc_bd_params=_include(inc_dir, "breakdown_params.spice"),
        inc_bd_elem=_include(inc_dir, "af_breakdown.spice"),
    )


def render_matrix(dest: Path) -> dict:
    dest = Path(dest)
    pdk = resolve_pdk()
    if pdk.variant != M.PDK_VARIANT:
        raise ValueError(f"Pump integration requires {M.PDK_VARIANT}, got {pdk.variant}")
    decks_dir = dest / "decks"
    decks_dir.mkdir(parents=True, exist_ok=True)

    source = dest / "source-extracted.spice"
    shutil.copyfile(M.DL.EXTRACTED, source)
    source_hash = M.sha256_file(source)
    extraction, nodes = M.DL.extracted_text((1, 1), source=source)
    extraction = f"* Source extraction SHA-256: {source_hash}\n{extraction}"
    stage_inputs(decks_dir, extraction)

    models_dir = decks_dir / "models"
    models_dir.mkdir(exist_ok=True)
    # The corner libraries load their device sections via relative .lib paths.
    core_models = (
        pdk.design_ngspice, pdk.sm141064,
        pdk.sm141064.with_suffix(".spice"), pdk.sm141064.with_name("sm141064_mim.spice"),
    )
    hv_models = (pdk.smbb000149, pdk.smbb000149.with_suffix(".spice"))
    sources = pdk.variant_dir / "SOURCES"
    for model_file in (*core_models, *hv_models, sources):
        shutil.copyfile(model_file, models_dir / model_file.name)
    if read_sources_revision(models_dir) != pdk.revision:
        raise ValueError("The PDK SOURCES revision changed while staging models")

    manifest = []
    deck_provenance = {}
    declared_inputs = ["decks/models/SOURCES"]
    for bench in M.BENCHES:
        for corner in M.SENTINELS:
            uid = f"{bench}__{corner}"
            text = build_deck(bench, corner, "models", nodes)
            hookup = bench in M.HOOKUP_BENCHES
            use_hv_models = not hookup or bench.startswith("pump_")
            if hookup:
                includes = ["decks/extracted.spice", "decks/breakdown_params.spice", "decks/af_breakdown.spice"]
                if use_hv_models:
                    includes.append("decks/charge_pump_hv.spice")
                timeout_s = 5400 if use_hv_models else 300
            else:
                includes = ["decks/charge_pump_hv.spice"]
                timeout_s = 180 if bench == "backfeed_en_low" else 900
            deck_path = f"decks/{uid}.cir"
            (dest / deck_path).write_text(text)
            models = core_models + hv_models if use_hv_models else core_models
            includes.extend(f"decks/models/{model_file.name}" for model_file in models)
            deck_provenance[uid] = {
                "sha256": M.sha256_file(dest / deck_path),
                "includes": includes,
            }
            manifest.append({
                "id": uid,
                "deck": deck_path,
                # KLT stages the deck's include closure itself. Declaring
                # those same files here would collide on the batch worker.
                "inputs": declared_inputs,
                "outputs": [],
                "timeout_s": timeout_s,
            })

    request = {
        "backend": "batch",
        "engine": "ngspice",
        "models": {"pdk": M.PDK_VARIANT},
        "decks": manifest,
        "options": {
            "max_workers": 4,
            "ngspice_init": ["set num_threads=1"],
            "timeout_s": 5400,
        },
        "batch": {
            "image_profile": "simlong",
            "job_timeout_s": 6600,
            "capacity_wait_s": 600,
            "max_units_per_job": 4,
            "max_concurrent_jobs": 4,
        },
    }
    input_paths = set(declared_inputs)
    for deck in deck_provenance.values():
        input_paths.update(deck["includes"])
    provenance = {
        "extracted_analog_sha256": source_hash,
        "pdk_variant": pdk.variant,
        "open_pdks_revision": pdk.revision,
        "staged_input_sha256": {
            name: M.sha256_file(dest / name)
            for name in sorted(input_paths)
        },
        "declared_inputs": declared_inputs,
        "decks": deck_provenance,
    }
    (dest / "inputs.json").write_text(json.dumps(provenance, indent=2, sort_keys=True) + "\n")
    (dest / "request.json").write_text(json.dumps(request, indent=2) + "\n")
    return request
