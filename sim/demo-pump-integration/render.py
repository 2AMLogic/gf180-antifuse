#!/usr/bin/env python3
"""sim/demo-pump-integration render.py -- Markdown record renderer.

The full record (``render_markdown``) from the collected `klt sim` run:
provenance and working contract, the separation of evidence classes, and the
three result sections (loaded transient on the extracted `demo_analog`,
disabled-pump backfeed, switched-load comparison). Imports one-way from
model.py (loaded via harness.modload under its fixed unique name, reusing the
copy the CLI facade already loaded); nothing in model.py imports this module.
Model constants and helpers are read live through `M.` at call time.

stdlib only; the harness (sim/harness) is used as a library.
"""

from __future__ import annotations

import sys
from pathlib import Path

THIS_DIR = Path(__file__).resolve().parent
SIM_DIR = THIS_DIR.parent

sys.path.insert(0, str(SIM_DIR))
from harness.modload import load_module  # noqa: E402

M = sys.modules.get("sim_dpi_model") or load_module(THIS_DIR / "model.py", "sim_dpi_model")


def read_clamp_findings(res: dict) -> dict:
    """The read clamp (``XMCL``) against its 3.3 V threshold over every hookup case.

    A gate-terminal pair over the threshold is a device-limit failure. A junction pair
    over it is a screening hit only: OI-11 (``spec/supply-domains-decision.md``) leaves the
    clamp's reverse drain-junction rating open, so no junction limit can be cited.
    """
    cases = [(res[b][c]["leg_roles"]["cl"], b, c) for b in M.HOOKUP_BENCHES for c in M.SENTINELS]
    worst, bench, corner = max(cases, key=lambda case: case[0]["max_v"])
    over = [set(role["pairs_over_limit"]) for role, _b, _c in cases]
    return {
        "max_v": worst["max_v"],
        "pair": worst["worst_pair"],
        "bench": bench,
        "corner": corner,
        "n_over": sum(1 for pairs in over if pairs - M.GATE_PAIRS),
        "n_cases": len(cases),
        "gate_pairs": sorted(set().union(*over) & M.GATE_PAIRS),
        "junction_pairs": sorted(set().union(*over) - M.GATE_PAIRS),
    }


def _named_pairs(pairs) -> str:
    return " and ".join(f"`{p}` ({M.PAIR_NAME[p]})" for p in pairs)


def _read_clamp_class(findings: dict) -> tuple[str, str]:
    """The clamp's clause in the device-limit class and its own screening-threshold class."""
    threshold = M.ROLE_LIMITS["cl"][1]
    gate_note = (
        f" and {threshold:g} V gate-terminal exceedances on read clamp (`XMCL`: "
        + ", ".join(f"`{p}`" for p in findings["gate_pairs"]) + ")"
        if findings["gate_pairs"] else ""
    )
    peak = (f"its worst peak is **{findings['max_v']:.4f} V** {M.PAIR_NAME[findings['pair']]} "
            f"(`{findings['bench']}`, `{findings['corner']}`)")
    rating_open = ("OI-11 (`spec/supply-domains-decision.md#oi-11`) leaves the clamp's reverse "
                   "drain-junction rating open")
    if findings["junction_pairs"]:
        screening = (
            "**Screening-threshold exceedance, not a device-limit failure**: the read clamp "
            f"(`XMCL`, `nfet_03v3`) exceeds the campaign's {threshold:g} V comparison limit on "
            f"{_named_pairs(findings['junction_pairs'])} in {findings['n_over']} of {findings['n_cases']} "
            f"hookup cases; {peak}. For a junction pair that {threshold:g} V figure is a screening "
            f"threshold: {rating_open}, so this record cites no junction limit and claims no "
            "device-limit failure for `XMCL`."
        )
    else:
        screening = (
            "**Screening-threshold check**: the read clamp (`XMCL`, `nfet_03v3`) stays within the "
            f"campaign's {threshold:g} V comparison limit on every junction pair; {peak}. {rating_open}."
        )
    return gate_note, screening


def render_markdown(rec: dict) -> str:
    ex = rec["execution"]
    res = rec["results"]
    job = f", job `{ex['remote_job_id']}`" if ex.get("remote_job_id") else ""
    revision = rec.get("open_pdks_revision")
    models = f", `{rec['pdk_variant']}` open_pdks `{revision}`" if revision else ""
    gate_note, screening = _read_clamp_class(read_clamp_findings(res))
    L = [
        "# Record: HV Pump and External-Fallback Integration on Extracted `demo_analog` (#639)",
        "",
        "## Provenance and Working Contract",
        "",
        f"- **Working contract**: PR #{M.WORKING_CONTRACT['pr']} at `{M.WORKING_CONTRACT['commit'][:8]}` "
        "(operator ruling 2026-12-02, round `20261201-r23`, option 1). Light-load `VPP` at leg input: "
        f"**{M.WORKING_CONTRACT['vpp_light_load_min_v']:.2f}–{M.WORKING_CONTRACT['vpp_light_load_max_v']:.2f} V** "
        f"({M.WORKING_CONTRACT['vpp_light_load_nom_v']:.2f} V nominal; optional adjustable 9.65–9.85 V; clamp ≤ 10.0 V). "
        "The **1.8 mA** switched-load current is a disputed ballast-only hard-short bound: every figure sized from it is **PROVISIONAL**.",
        f"- **Pinned supplier candidate**: `{M.PUMP_PROVENANCE['repo']}` issue #{M.PUMP_PROVENANCE['issue']}, "
        f"PR #{M.PUMP_PROVENANCE['pr']} at `{M.PUMP_PROVENANCE['commit']}` (`{M.PUMP_PROVENANCE['path']}`, "
        f"sha256 `{rec['vendored_pump_sha256']}`). Subcircuit: `.subckt charge_pump_hv vdd vss en vout pgood`.",
        f"- **Extracted #634 analog assembly**: `layout/demo_analog/pex/extracted.spice` "
        f"(sha256 `{rec['extracted_analog_sha256']}`). Topology: **BL-driven** (`VPP -> XMSW (pfet_06v0) -> XRB -> BLG_I -> pg_n06 -> BL_1 -> M_acc (nfet_06v0) -> CN -> XC1 -> PL_1 -> pg_n06 -> PLG_I = VSS`). "
        "The **driven array node** in this routed topology is `BLG_I` / `BL_1` / `CN` (not `PL_r`).",
        "- **Intended pin mapping** (one supply connected at a time to #634's single `VPP` terminal).",
        "  - Pump mode: `antifuse_digital_top.pump_en -> charge_pump_hv.en`, `charge_pump_hv.pgood -> antifuse_digital_top.pump_ready`, `charge_pump_hv.vout -> demo_analog.VPP` ([Metal5 pin](../../../layout/demo_analog/README.md#interface)).",
        "  - External F1 fallback transient: bare bonded `VPP` pad -> `demo_analog.VPP`, with the pump omitted as in the #636 assembly. The separate backfeed bench connects the disabled pump to the fixture and fails the 50 µA limit.",
        "- **Forced transactions**. The hookup decks drive `EN`, `PROG_EN` and `READ_EN` independently "
        "and hold the selected row and column active. They monitor `PGOOD`. "
        "Ready-gated programming still needs verification with the controller in the bench.",
        f"- **Execution**: {ex['passed_count']}/{ex['unit_count']} units passed across 5 PVT sentinel corners "
        f"(backend `{ex['backend']}`, engine `{ex['engine']}` {ex['engine_version']}, klt `{ex['klt_version']}`{job}{models}).",
        "",
        "## Separation of Evidence Classes",
        "",
        "1. **Demonstrated supply delivery**: `VPP` at #634's leg input (`vpp_pre`, `vpp_hold_min`, `vpp_rec_6p4`), "
        "`PGOOD`, backfeed current into disabled `charge_pump_hv`, and switched-load droop/recovery.",
        "2. **Device-limit failures**: 6.0 V terminal-pair exceedances on `demo_legs`'s switch (`XMSW`), shifter (`XMLSP1/2`, `XMLSN1/2`), "
        f"read switch (`rsw`){gate_note}, plus the candidate pump's own reported forward body-junction exceedance.",
        f"3. {screening}",
        "4. **Modeled cell behavior (CONDITIONAL on `assumed` / sensitivity breakdown parameters)**: "
        "`af_breakdown` state (`st_end`), selected-cell current `isel`, and readback `RDATA`. Nothing here is measured silicon.",
        "",
        "## 1. Loaded Transient on Extracted `demo_analog` (Startup -> Switch-On -> Breakdown -> Hold -> Recovery -> Settle -> Read)",
        "",
        "Timeline: `EN` rises at 0.1 µs; light-load `VPP` sampled once at 1.2 µs (an endpoint sample inside the 6.4 µs earliest ARM-to-FIRE interval; the ≤ 0.34 µs startup figure belongs to the pump's own source characterization conditions and is not measured by this single sample); `PROG_EN` high 1.30–3.00 µs "
        "(1.5 µs flat = 30 clk at 20 MHz, 100 ns C-infinity edges); driven array node (`BLG_I`, `BL_1`, `CN`) sampled once at +400 ns (`READ_SETTLE`, 3.40 µs; an endpoint voltage, not a settling time); "
        "recovery `VPP` checked at +6.4 µs (9.40 µs); `READ_EN` asserted 9.50–9.90 µs and `RDATA` sampled at 9.80 µs.",
        "",
        "| Bench | Corner | `VPP` pre (1.2 µs) | `VPP` hold min | `VPP` rec (+6.4 µs) | `BL_1` mid | `BL_1` +400 ns | `I_sel` peak | `st_end` | `RDATA` | Worst 6 V leg pair | `XMCL` peak (3.3 V screening) |",
        "|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---|---:|",
    ]

    clamp_limit = rec["working_contract"]["vpp_clamp_max_v"]
    clamp_violations = []
    for bench in M.HOOKUP_BENCHES:
        for corner in M.SENTINELS:
            m = res[bench][corner]["measurements"]
            if m["vpp_peak"] > clamp_limit:
                clamp_violations.append(
                    f"  - `{bench}` at `{corner}` peaked at **{m['vpp_peak']:.4f} V**. "
                    f"The 1.2 µs sample was {m['vpp_pre']:.5f} V."
                )
            roles = res[bench][corner]["leg_roles"]
            six_v_roles = {r: v for r, v in roles.items() if r != "cl"}
            wr = max(six_v_roles, key=lambda r: six_v_roles[r]["max_v"])
            wv = six_v_roles[wr]
            cl_v = roles["cl"]["max_v"]
            L.append(
                f"| `{bench}` | `{corner}` | {m['vpp_pre']:.3f} V | {m['vpp_hold_min']:.3f} V | {m['vpp_rec_6p4']:.3f} V | "
                f"{m['vbl_mid']:.3f} V | {m['vbl_settle_400n']:.3f} V | {m['isel_mx']*1e6:.2f} µA | "
                f"{m['st_end']:.2f} | {m['vrdata_read']:.2f} V | **{wr}.{wv['worst_pair']} {wv['max_v']:.2f} V** | "
                f"{cl_v:.2f} V |"
            )

    L += [
        "",
        "### Leg and Cell Terminal-Pair Peaks (Worst Sentinel Corner per Bench)",
        "",
        "| Bench | `XMSW` (6 V) | `XMLSP1/2` (6 V) | `XMLSN1/2` (6 V) | `rsw` (6 V) | `XMCL` (3.3 V screening) | Cell `ox` peak | Cell `bc`/`cj` peak | Cell `gb` peak |",
        "|---|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for bench in M.HOOKUP_BENCHES:
        def _wrole(rnames):
            return max(res[bench][c]["leg_roles"][r]["max_v"] for c in M.SENTINELS for r in rnames)
        def _wmeas(k):
            return max(M.cell_pair_peak(res[bench][c]["measurements"], k) for c in M.SENTINELS)
        L.append(
            f"| `{bench}` | **{_wrole(['sw']):.2f} V** | **{_wrole(['lsp1', 'lsp2']):.2f} V** | "
            f"**{_wrole(['lsn1', 'lsn2']):.2f} V** | **{_wrole(['rsw']):.2f} V** | **{_wrole(['cl']):.2f} V** | "
            f"{_wmeas('ox'):.2f} V | {max(_wmeas('bc'), _wmeas('cj')):.2f} V | {_wmeas('gb'):.2f} V |"
        )

    miss_meas = {c: res["pump_ride_b1m_vbd9"][c]["measurements"] for c in M.SENTINELS}
    miss_pre = [m["vpp_pre"] for m in miss_meas.values()]
    oxide_peaks = {c: M.cell_pair_peak(m, "ox") for c, m in miss_meas.items()}
    intact_below_threshold = sum(
        oxide_peaks[c] < 9.0 and m["st_end"] < 0.1 for c, m in miss_meas.items()
    )
    p8_leg = [res["pump_ride_b1m_vbd8"][c]["leg_roles"][r]["max_v"] for c in M.SENTINELS for r in M.ROLE_LIMITS if r != "cl"]
    ext_leg = [res[b][c]["leg_roles"][r]["max_v"] for b in ("ext_vpp9p6_ride_b1m_vbd9", "ext_vpp9p6_vdd_b1m_vbd9")
               for c in M.SENTINELS for r in M.ROLE_LIMITS if r != "cl"]
    p8_rec = [res["pump_ride_b1m_vbd8"][c]["measurements"]["vpp_rec_6p4"] for c in M.SENTINELS]
    p8_cl = [res["pump_ride_b1m_vbd8"][c]["leg_roles"]["cl"] for c in M.SENTINELS]
    p8_cl_worst = max(p8_cl, key=lambda role: role["max_v"])
    ext_ride_high_cold = res["ext_vpp9p6_ride_b1m_vbd9"]["high_cold"]["measurements"]
    ext_ride_selector_v = rec["sentinels"]["high_cold"]["vdd_v"] + ext_ride_high_cold["vpp_mid"]
    ext_ride_cell_gb = M.cell_pair_peak(ext_ride_high_cold, "gb")
    _ew = []
    for b in ("ext_vpp9p6_ride_b1m_vbd9", "ext_vpp9p6_vdd_b1m_vbd9"):
        mv, role, c = max((res[b][c]["leg_roles"][r]["max_v"], r, c) for c in M.SENTINELS for r in M.ROLE_LIMITS if r != "cl")
        pair = res[b][c]["leg_roles"][role]["worst_pair"]
        _ew.append(f"`{b}` peaks at **{mv:.4f} V** on `{role}` ({pair}) at `{c}`, {mv - 6.0:.4f} V over the limit.")
    ext_worst = " ".join(_ew)
    # Read the residual voltages at the sequencer's 400 ns sample, in each cell state.
    hookup_meas = [entry["measurements"] for b in M.HOOKUP_BENCHES for entry in res[b].values()]
    intact_bl = [m["vbl_settle_400n"] for m in hookup_meas if m["st_end"] < 0.1]
    programmed_bl = [abs(m["vbl_settle_400n"]) * 1e3 for m in hookup_meas if m["st_end"] > 0.9]
    settle_notes = []
    if programmed_bl:
        settle_notes.append(f"Programmed cells had a maximum `|BL_1|` of {max(programmed_bl):.2f} mV.")
    if intact_bl:
        settle_notes.append(f"Intact cells retained {min(intact_bl):.2f}–{max(intact_bl):.2f} V on `BL_1`.")
    bf10 = [res["backfeed_en_low"][c]["measurements"]["i_backfeed_10v_ss"] * 1e3 for c in M.SENTINELS]
    bf6 = [res["backfeed_en_low"][c]["measurements"]["i_backfeed_6v_ss"] * 1e6 for c in M.SENTINELS]
    vout_idle = [res["backfeed_en_low"][c]["measurements"]["vout_en_low_idle"] for c in M.SENTINELS]
    idd_open = [res["backfeed_en_low"][c]["measurements"]["idd_en_low"] * 1e3 for c in M.SENTINELS]
    l18 = [res["pump_load_1p8m"][c]["measurements"]["vout_hold_min"] for c in M.SENTINELS]
    lpl = [res["pump_load_pl113u"][c]["measurements"]["vout_hold_min"] for c in M.SENTINELS]
    lpl_pg = [res["pump_load_pl113u"][c]["measurements"]["pgood_min"] for c in M.SENTINELS]
    lpl_rec = [res["pump_load_pl113u"][c]["measurements"]["vout_rec_6p4"] for c in M.SENTINELS]

    L += [
        "",
        "Key findings from the loaded transients:",
        f"- **Leg-input `VPP` transient maximum**. Transient peaks exceeded the {clamp_limit:.1f} V clamp "
        f"in {len(clamp_violations)} of {len(M.HOOKUP_BENCHES) * len(M.SENTINELS)} hookup cases.",
        *clamp_violations,
        f"- **Voltage-miss case (`pump_ride_b1m_vbd9`)**. The 1.2 µs light-load `VPP` samples "
        f"measured **{min(miss_pre):.3f}–{max(miss_pre):.3f} V** against the 9.50–9.70 V supply band. "
        f"At `high_cold`, the rail peaked at {miss_meas['high_cold']['vpp_peak']:.4f} V "
        f"and the selected-cell oxide peaked at {oxide_peaks['high_cold']:.4f} V. "
        f"Across the five corners the oxide peaks were **{min(oxide_peaks.values()):.3f}–{max(oxide_peaks.values()):.3f} V**. "
        f"In {intact_below_threshold} of {len(miss_meas)} corners the oxide stayed below the modeled 9.0 V breakdown threshold "
        f"and the cell remained intact under `ride` drive. The largest absolute `RDATA` readback was "
        f"{max(abs(m['vrdata_read']) for m in miss_meas.values()) * 1e6:.1f} µV.",
        f"- **Candidate pump through breakdown (`pump_ride_b1m_vbd8`)**: against the assumed 8.0 V model (`bd_ebd = 1.0e9 V/m`), the candidate pump breaks down the cell (`st_end = 1.00`, `RDATA = VDD`), reads `|BL_1|` below 2 mV at the single +400 ns sample (an endpoint; no in-band entry or stay time is measured, so no settling time is claimed), and its single `VPP` sample at +6.4 µs reads {min(p8_rec):.3f}–{max(p8_rec):.3f} V, below the 9.50 V contract floor (one endpoint, no timed crossing, so recovery time is not established); however, 6 V leg devices (`XMSW`, `XMLSP1/2`, `XMLSN1/2`, `rsw`) reach **{min(p8_leg):.2f}–{max(p8_leg):.2f} V** (well over 6.0 V, with transient shifter peaks over 10 V at `high_cold`) and the read clamp `XMCL` reaches {p8_cl_worst['max_v']:.2f} V on {M.PAIR_NAME[p8_cl_worst['worst_pair']]}, over the {M.ROLE_LIMITS['cl'][1]:g} V screening threshold in {sum(1 for role in p8_cl if role['over_limit'])} of {len(p8_cl)} corners, a screening hit and not a device-limit failure.",
        "- **External F1 fallback at 9.60 V**. The forced `ride` bench "
        "(`ext_vpp9p6_ride_b1m_vbd9`) breaks down the modeled 9.0 V cell "
        "(`st_end = 1.00`, `RDATA = VDD`, `I_sel` peak 276–455 µA). "
        f"An ideal source forces `VDDH_I = VDD + VPP` during the program plateau "
        f"({ext_ride_selector_v:.2f} V at `high_cold`), where selected-cell gate-to-bulk peaks at "
        f"{ext_ride_cell_gb:.4f} V. A realizable fallback still needs a driver that delivers the selector "
        "bias within device limits. With `VDDH_I = VDD` (`ext_vpp9p6_vdd_b1m_vbd9`), "
        "the `pg_n06` pass gate drops `BL_1` to 2.16–2.88 V and the cell stays intact (`st_end = 0.00`). "
        f"Both benches exceed the 6.0 V device limit. {ext_worst} "
        "In the `VDDH_I = VDD` bench, all three column-selector drains (`X$68`, `X$71`, `X$74`) "
        "are at 9.60 V on `BLG_I` and exceed the 6 V drain-to-body limit. "
        "At 2.15 µs in the nominal corner, the estimated drain-to-gate differences are 9.60 V, 6.30 V "
        "and 9.60 V respectively, using the sampled `BLG_I` and nominal gate levels. "
        "The ideal external source fixes the pre-pulse, hold and +6.4 µs `VPP` at 9.60 V by construction. "
        "These benches characterize the downstream leg and cell response at that applied bias.",
        "- **Driven array node at +400 ns**. The routed `BLG_I` and `BL_1` have no active pull-down between "
        "`PROG_EN` falling and `READ_EN` rising. " + " ".join(settle_notes),
        "",
        "## 2. Disabled-Pump Backfeed (`EN = 0`) and Idle Constraint",
        "",
        "Working contract §6 requires backfeed **≤ 50 µA at 10.0 V** with `EN = 0`, and `spec/leg-design-record.md` §1 item 1 requires idle `VPP ≥ VDD` whenever the program leg is OFF.",
        "",
        "| Corner | `I_backfeed` @ 10.0 V (9.5 µs) | `I_backfeed` @ 10.0 V (peak, 1–10 µs) | 9.5 µs sample vs. 50 µA | `I_backfeed` @ 6.0 V (9.5 µs) | Open `VOUT` (9.5 µs) | Open-output `I_DD` (9.5 µs) |",
        "|---|---:|---:|---|---:|---:|---:|",
    ]
    for corner in M.SENTINELS:
        m = res["backfeed_en_low"][corner]["measurements"]
        i10 = m["i_backfeed_10v_ss"] * 1e6
        i10pk = m["i_backfeed_10v_pk"] * 1e6
        i6 = m["i_backfeed_6v_ss"] * 1e6
        verdict = "FAIL" if i10 > M.WORKING_CONTRACT["backfeed_max_ua"] else "PASS"
        L.append(
            f"| `{corner}` | **{i10:.1f} µA** | {i10pk:.1f} µA | **{verdict}** | {i6:.1f} µA | "
            f"{m['vout_en_low_idle']:.4f} V | {m['idd_en_low']*1e3:.3f} mA |"
        )

    L += [
        "",
        f"At 9.5 µs the 10.0 V F1 pad supplied **{min(bf10):.2f}–{max(bf10):.2f} mA** "
        "to the disabled pump, exceeding the 50 µA limit at every sentinel corner. "
        f"At 6.0 V the same sample gives **{min(bf6):.1f}–{max(bf6):.1f} µA**. "
        "`VAM10` and `VAM6` measure total port current. The nominal 80 kΩ and 620 kΩ dividers "
        "account for about 85 µA at 6 V by Ohm's law. The biased output shunt (`xsh2`) may also "
        "contribute. The bench does not measure individual branch currents.",
        "",
        "At 9.5 µs, the pump alone with `EN = 0` and an open output draws "
        f"`I_DD` of {min(idd_open):.2f}–{max(idd_open):.2f} mA. "
        f"Its `VOUT` is **{min(vout_idle):.4f}–{max(vout_idle):.4f} V**, below `VDD` in every corner. "
        "A 10 V series isolation switch could block backfeed. "
        "The leg-side `VPP` would then depend on its idle bias path while F1 is undriven. "
        "Compliance with `VPP ≥ VDD` (`spec/leg-design-record.md` §1 item 1) remains open "
        "for an assembled shared-rail circuit.",
        "",
        "## 3. Switched-Load Comparison: PROVISIONAL 1.8 mA Hard-Short Bound vs. 45-Corner PL-Driven C1 Evidence",
        "",
        "Per the 2026-12-02 operator ruling, every figure derived from the **1.8 mA** ballast-only hard-short bound (`9.85 V / 5476 Ω`, ff/125 °C) is **PROVISIONAL** and carried alongside the repo's 45-corner PL-driven C1 evidence (`sim/program-bias-scheme/records/20261028-024025-84a7179.md`, 112.7 µA max at 1.1× typ 9.9 V; `20261015-100043-ff07fee.md`, 102.0 µA max at 1.1× 8.8 V; `20261028-024305-84a7179.md`, 105.8 µA max at 1.1× 7.7 V — limited by minimum-geometry `nfet_06v0` access-device saturation at `WL = 3.3 V` in series with the ideal ballast, post-breakdown hold phase).",
        "",
        f"Load waveform (both load benches): the current rises from {M.T_LOAD_START * 1e6:.3f} µs to full current at "
        f"{(M.T_LOAD_START + M.T_LOAD_EDGE) * 1e6:.3f} µs ({M.T_LOAD_EDGE * 1e9:.0f} ns edge), holds full current for "
        f"**{M.T_LOAD_PLATEAU * 1e6:.3f} µs** (to {(M.T_LOAD_END - M.T_LOAD_EDGE) * 1e6:.3f} µs; "
        f"{M.T_LOAD_PLATEAU / M.T_CLK_20MHZ:.1f} cycles at {1 / M.T_CLK_20MHZ / 1e6:.0f} MHz) and is back at zero at "
        f"{M.T_LOAD_END * 1e6:.3f} µs ({M.T_LOAD_EDGE * 1e9:.0f} ns edge). Its half-current points are "
        f"{(M.T_LOAD_PLATEAU + M.T_LOAD_EDGE) * 1e6:.3f} µs apart "
        f"({(M.T_LOAD_PLATEAU + M.T_LOAD_EDGE) / M.T_CLK_20MHZ:.0f} cycles at {1 / M.T_CLK_20MHZ / 1e6:.0f} MHz); "
        "the full-current plateau is one edge shorter. `vout_hold_min` and `pgood_min` span "
        f"{M.T_LOAD_START * 1e6:.3f}–{M.T_LOAD_END * 1e6:.3f} µs, both edges included, and `vout_rec_6p4` is sampled at "
        f"{M.T_LOAD_REC * 1e6:.2f} µs, {M.WORKING_CONTRACT['recovery_us']:.1f} µs after the current reaches zero. "
        "The minima in this section apply to this waveform.",
        "",
        "| Corner | Pre-load `VOUT` | **PROVISIONAL 1.8 mA** hold min | **PROVISIONAL 1.8 mA** +6.4 µs rec | **PROVISIONAL 1.8 mA** `PGOOD` min | **PL-driven C1 112.7 µA** hold min | **PL-driven C1 112.7 µA** +6.4 µs rec | **PL-driven C1 112.7 µA** `PGOOD` min |",
        "|---|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for corner in M.SENTINELS:
        m1 = res["pump_load_1p8m"][corner]["measurements"]
        m2 = res["pump_load_pl113u"][corner]["measurements"]
        L.append(
            f"| `{corner}` | {m2['vout_pre']:.3f} V | **{m1['vout_hold_min']:.3f} V** | "
            f"{m1['vout_rec_6p4']:.3f} V | {m1['pgood_min']:.3f} V | "
            f"{m2['vout_hold_min']:.3f} V | {m2['vout_rec_6p4']:.3f} V | {m2['pgood_min']:.3f} V |"
        )

    L += [
        "",
        f"At the **PROVISIONAL** 1.8 mA ballast-only hard-short load, the candidate pump collapses well below its 8 V floor (`vout_hold_min` = **{min(l18):.3f}–{max(l18):.3f} V**, `PGOOD` drops to ≈ 0 V across every sentinel), whereas at the 45-corner PL-driven C1 access-limited current (112.7 µA) `vout_hold_min` holds **{min(lpl):.3f}–{max(lpl):.3f} V** with `PGOOD ≥ {min(lpl_pg):.3f} V` and its single `VPP` sample at +6.4 µs reads **{min(lpl_rec):.3f}–{max(lpl_rec):.3f} V**, below the 9.50 V contract floor at every sentinel. One endpoint sample does not establish a recovery time; an earlier-recovery claim needs a defined voltage band and a timed crossing. Rerun these switched-load checks when #638 ratifies the final load current.",
        "",
    ]
    return "\n".join(L)
