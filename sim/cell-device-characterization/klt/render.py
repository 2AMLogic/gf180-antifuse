#!/usr/bin/env python3
"""sim/cell-device-characterization/klt/render.py -- the per-region Markdown record.

``render_record`` produces the text of ``records/<run-id>-c<N>.md`` and
``render_cv_record`` that of the capacitor C-V record; both share the record
preamble, the ``NOT RESOLVED`` bullet and the footer through the private
``_record_header`` / ``_render_unresolved`` / ``_record_footer`` helpers
(issue #717) and stay byte-for-byte identical to the committed records.
Imports one-way from model.py (loaded via harness.modload under its fixed unique
name, reusing the copy the CLI facade already loaded); nothing in model.py
imports this module.
"""

from __future__ import annotations

import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent.parent))

from harness import numfmt as NF  # noqa: E402
from harness import pdk as PDK  # noqa: E402
from harness.modload import load_module  # noqa: E402

M = sys.modules.get("sim_cdc_klt_model") or load_module(HERE / "model.py", "sim_cdc_klt_model")

sci = NF.sci


def _record_header(L: list, rid: str, n: int, summary: dict, claim: str, *, pdk_text: str | None,
                   timestamp: str | None) -> tuple[str, str, str]:
    """The preamble ``render_record`` and ``render_cv_record`` shared by copy-paste (issue
    #717): the legacy reproduction baseline, the PDK field and the clock (live unless given),
    then the title, the record-specific ``claim``, the PDK revision, the netlist provenance and
    the lead-in of the corner matrix. -> ``(pdk_text, timestamp, leg_id)`` as resolved."""
    leg_id = summary["regions"].get(str(n), {}).get("legacy_record")
    if leg_id is None:
        leg_id = M.legacy_record_for(n)[0]
    pdk_text = M.pdk_field() if pdk_text is None else pdk_text
    timestamp = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()) if timestamp is None else timestamp
    L.append(f"# Record {rid}")
    L.append("")
    L.append(f"- **Record ID**: {rid}")
    L.append(claim)
    L.append(f"- **PDK revision**: {pdk_text}; fleet runner image bakes the same revision (2AMLogic/2am#6871)")
    L.append(f"- **Netlist provenance**: schematic (`design/netlists/cell_candidate{n}.spice`, included unchanged)")
    L.append("- **Corner matrix run** (every axis below is a `klt sim` request axis except geometry/sizing):")
    return pdk_text, timestamp, leg_id


def _render_unresolved(L: list, *reports: tuple[str, dict | None]) -> None:
    """The ``NOT RESOLVED`` bullet of a sub-configuration whose submit produced no usable
    report, followed by up to two verbatim diagnostics of each report that did come back
    (``(what, report)`` pairs)."""
    L.append("    - NOT RESOLVED: the klt submit for this sub-configuration produced no usable report "
             "(see `submit-errors*.txt` and the per-request `report.json` in the run directory). No local fallback was run.")
    for w, rep_ in reports:
        if rep_ is not None:
            msgs = sorted({d["message"] for c in rep_["corners"] for d in c["diagnostics"]})
            for m in msgs[:2]:
                L.append(f"      - `{w}` report diagnostic (verbatim): {m}")


def _record_footer(L: list, links: list[str], timestamp: str, prior: str | None, supersedes: str) -> str:
    """``- **Links**`` with the record's ``links`` lines, the timestamp and the ``Supersedes``
    line -- ``prior`` is the record this one re-qualifies (``(none)`` when there is none) and
    ``supersedes`` the text after its id, which names the legacy baseline. -> the record text."""
    L.append("- **Links**:")
    L.extend(links)
    L.append(f"- **Timestamp / author**: {timestamp}, agent-builder")
    L.append(f"- **Supersedes**: {('`' + prior + '`') if prior else '(none)'} {supersedes}")
    L.append("")
    return "\n".join(L)


def render_record(rundir: Path, run_id: str, n: int, summary: dict, *,
                  pdk_text: str | None = None, timestamp: str | None = None) -> str:
    """Markdown text of `records/<run_id>-c<n>.md` for candidate `n` of `summary`.

    `pdk_text` (the "PDK revision" field) and `timestamp` (the
    "Timestamp / author" field) default to the live values -- `model.pdk_field()`
    and `time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime())` -- so pass both to
    render deterministically offline. The legacy reproduction baseline is read
    off `summary["regions"][str(n)]["legacy_record"]` (what `compute_summary`
    compared against); only a summary that does not carry it falls back to
    `model.legacy_record_for(n)`.
    """
    region = M.CANDS[n]
    sc = summary["regions"].get(str(n), {})
    rid = f"{run_id}-c{n}"
    L = []
    pdk_text, timestamp, leg_id = _record_header(
        L, rid, n, summary,
        "- **Claim**: `spec/architecture.md#3-sneak-path-analysis-partially-programmed-array` "
        "(`I_sneak_max ~= (N-1) x I_off`) and `spec/architecture.md#4-sense-scheme` (the slow/cold "
        f"access-device series-resistance term). Region {region} / Candidate {n} "
        "(`spec/split-axis-plan.md`, `spec/cell-candidates.md`). Re-expression of the access-device "
        "bench as a `klt sim` request set; the capacitor C-V bench is NOT part of this record.",
        pdk_text=pdk_text, timestamp=timestamp)
    L.append("  - Access-device MOS process: typical, ff, ss, fs, sf (bundled with `moscap_typical`"
             + ("; Candidate 2 also binds `smbb000149` at the same section" if n == 2 else "") + ")")
    L.append("  - Temperature: -40, 27, 125 degC")
    L.append("  - Read voltage on BL: 0.90 / 1.00 / 1.10 V; I_off additionally at the three OFF-gate biases "
             "of the legacy bench, enumerated in `corners.supply_v` alongside BL")
    L.append("  - Access-device sizing x capacitor geometry: min/2x x min/2x -- one request pair per "
             "sub-configuration (not a klt corner axis; see README). **Values used are the committed "
             "netlist-default geometry and its doublings, NOT the ratified split-axis levels** "
             "(unchanged caveat from the legacy record).")
    L.append("  - Requests: `sim/cell-device-characterization/klt/requests/c%d_access-*/{ioff,ron}.json`" % n)
    L.append("- **Result** (one block per sub-configuration; nothing is averaged across sub-configurations):")
    for sub in M.sub_names(n):
        ri, rr = M.load_report(rundir, sub, "ioff"), M.load_report(rundir, sub, "ron")
        s = sub.split("_", 1)[1]
        L.append(f"  - **{s}**")
        if ri is None or rr is None or ri["errored"] or rr["errored"]:
            _render_unresolved(L, ("ioff", ri), ("ron", rr))
            continue
        pi, pr = M.ioff_points(ri), M.ron_points(rr)
        bad = sum(1 for p in pi + pr if p["status"] != "pass" or (p.get("ioff", p.get("ron")) is None))
        rem_i = (ri.get("environment") or {}).get("remote") or {}
        rem_r = (rr.get("environment") or {}).get("remote") or {}
        L.append(f"    - klt corners: ioff {ri['corner_count']} (pass {ri['passed']}), ron {rr['corner_count']} "
                 f"(pass {rr['passed']}); unresolved: {bad}; batch jobs `{rem_i.get('job_id')}` / `{rem_r.get('job_id')}`")
        fi = M.worst_ioff(pi, M.FAST_HOT[0], M.FAST_HOT[1], M.FAST_HOT[2])
        L.append(f"    - fast/hot/high-read corner `ff_125c_bl1p10v`: worst |I_off| over OFF-gate biases = {sci(fi)} A "
                 f"-> 31 x = {sci(None if fi is None else (M.N_GRID - 1) * fi)} A")
        gr = M.grid_ron(pr)
        L.append(f"    - slow/cold/low-read corner `ss_-40c_bl0p90v`: R_on = "
                 f"{sci(gr.get((M.SLOW_COLD[0], M.SLOW_COLD[1], M.SLOW_COLD[2])))} ohm")
        gi = M.grid_ioff(pi)
        L.append("    - full grid (worst |I_off| over the three OFF-gate biases, A / R_on, ohm):")
        L.append("")
        L.append("      | process | temp | bl 0.90 V I_off | bl 1.00 V I_off | bl 1.10 V I_off | bl 0.90 V R_on | bl 1.00 V R_on | bl 1.10 V R_on |")
        L.append("      |---|---|---|---|---|---|---|---|")
        for proc in M.MOS:
            for t in M.TEMPS:
                row = [sci(gi.get((proc, t, v))) for v in (0.9, 1.0, 1.1)] + [sci(gr.get((proc, t, v))) for v in (0.9, 1.0, 1.1)]
                L.append(f"      | {proc} | {t} | " + " | ".join(row) + " |")
        L.append("")
    # headline per region
    L.append("  - **Region headline (worst case across this region's four sub-configurations; the per-sub-configuration "
             "values above are the primary record):**")
    L.append(f"    - `I_sneak_max = {M.N_GRID-1} x I_off` at `ff_125c_bl1p10v`: **{sci(sc.get('i_sneak_max'))} A** "
             f"(klt) vs legacy {sci(sc.get('legacy_i_sneak_max'))} A")
    L.append(f"    - `R_on` at `ss_-40c_bl0p90v`: **{sci(sc.get('r_on_worst'))} ohm** (klt) vs legacy {sci(sc.get('legacy_r_on'))} ohm")
    L.append(f"  - **Reproduction check against the legacy harness** (`{leg_id}`): stated tolerance {M.TOL_REL*100:.0f}% relative; "
             f"max relative deviation over {sc.get('n_compared', 0)} compared grid values: I_off "
             f"{sc.get('max_dev_ioff', 'n/a')}, R_on {sc.get('max_dev_ron', 'n/a')}; headline within tolerance: "
             f"**{sc.get('headline_ok')}**; all grid values within tolerance: **{sc.get('grid_ok')}**.")
    L.append("  - I_off remains a gmin-floor-limited upper bound exactly as in the legacy record (`.options gmin=1e-13`, "
             "same bench); stated as the `I_ref > I_sneak_max` lower bound only.")
    return _record_footer(
        L,
        ["  - Request set + generator: `sim/cell-device-characterization/klt/`",
         f"  - klt reports (cited from `signoff/manifest.json` where applicable): `sim/cell-device-characterization/klt/runs/{run_id}/`"],
        timestamp, M.prior_klt_record(n, rid),
        f"(PDK re-pin, open_pdks `c6d73a3...` -> `{PDK.PINNED_OPEN_PDKS[:8]}...`; that record is unchanged). "
        f"Legacy reproduction baseline `{leg_id}` (driver retired, #158) is still compared against above.")


def render_cv_record(rundir: Path, run_id: str, n: int, summary: dict, *,
                     pdk_text: str | None = None, timestamp: str | None = None) -> str:
    """Markdown text of `records/<run_id>-c<n>-cv.md`, the capacitor C-V bench (issue #603).

    Same inputs and defaults as ``render_record`` (``pdk_text``, ``timestamp``,
    the prior-record lookup pinned through ``model.prior_cv_record``).
    """
    region = M.CANDS[n]
    sc = summary["regions"].get(str(n), {})
    rid = f"{run_id}-c{n}-cv"
    L = []
    pdk_text, timestamp, leg_id = _record_header(
        L, rid, n, summary,
        "- **Claim**: `spec/architecture.md#3-sneak-path-analysis-partially-programmed-array` (the "
        "unprogrammed-cell current floor) and `spec/cell-candidates.md`'s flagged post-breakdown-model gap "
        "(no stock leakage branch exists to characterize; this bench measures what the stock model actually has). "
        f"Region {region} / Candidate {n} (`spec/split-axis-plan.md`, `spec/cell-candidates.md`). Capacitor C-V bench "
        "(pre-breakdown capacitance and leakage through the committed 1T1C cell) re-expressed as a `klt sim` "
        "request set (issue #603); the access-device bench is NOT part of this record.",
        pdk_text=pdk_text, timestamp=timestamp)
    cand = next(c for c in M.RE.CANDIDATES if c.n == n)
    biases = M.RE.cv_bias_points(cand)
    def lab(b: float) -> str:
        return f"{b:+g} V"

    L.append("  - Capacitor moscap process: moscap_typical, moscap_ff, moscap_ss; the access device's own MOS "
             "section is fixed at `typical` (its ON conduction is not the quantity under test here)")
    L.append("  - Temperature: -40, 27, 125 degC")
    L.append(f"  - Capacitor gate(CN)-to-plate(PL) bias: {' / '.join(f'{b:+g}' for b in biases)} V, driven on PL as "
             "V(PL) = -bias with BL held at 0 V (the bench's sign convention, see README); corner naming is "
             "`nosupply` -- the swept quantity is the capacitor's own bias, not a rail")
    L.append("  - Access-device sizing x capacitor geometry: min/2x x min/2x -- one request pair per "
             "sub-configuration (not a klt corner axis; see README). **Values used are the committed "
             "netlist-default geometry and its doublings, NOT the ratified split-axis levels** "
             "(unchanged caveat from the legacy record).")
    L.append(f"  - Requests: `sim/cell-device-characterization/klt/requests/c{n}_access-*/{{ilk,cval}}.json` "
             "(`ilk`: single-point `dc` standing in for `.op`, |I(vpl)| at ingest; `cval`: `ac` at 1 kHz with "
             "AC 1 on vpl, C = |I(vpl)| / (2 pi f) at ingest)")
    L.append("- **Result** (one block per sub-configuration; nothing is averaged across sub-configurations):")
    for sub in M.sub_names(n):
        rl, rc = M.load_report(rundir, sub, "ilk"), M.load_report(rundir, sub, "cval")
        s = sub.split("_", 1)[1]
        L.append(f"  - **{s}**")
        if rl is None or rc is None or rl["errored"] or rc["errored"]:
            _render_unresolved(L, ("ilk", rl), ("cval", rc))
            continue
        pl, pc = M.cv_leak_points(rl), M.cv_cap_points(rc)
        bad = (sum(1 for p in pl if p["status"] != "pass" or p["leak"] is None)
               + sum(1 for p in pc if p["status"] != "pass" or p["cap"] is None))
        expected = {(proc, t, round(b, 6)) for proc in M.MOSCAP for t in M.TEMPS for b in biases}
        missing = len(expected - {M.cv_key(p) for p in pl}) + len(expected - {M.cv_key(p) for p in pc})
        rem_l = (rl.get("environment") or {}).get("remote") or {}
        rem_c = (rc.get("environment") or {}).get("remote") or {}
        L.append(f"    - klt corners: ilk {rl['corner_count']} (pass {rl['passed']}), cval {rc['corner_count']} "
                 f"(pass {rc['passed']}); unresolved: {bad}; missing from the expected grid: {missing}; "
                 f"batch jobs `{rem_l.get('job_id')}` / `{rem_c.get('job_id')}`")
        caps = [p for p in pc if p["cap"] is not None]
        leaks = [p for p in pl if p["leak"] is not None]
        for label, pick in (("C min", min), ("C max", max)):
            if caps:
                e = pick(caps, key=lambda p: p["cap"])
                L.append(f"    - {label} = {sci(e['cap'])} F at `{e['process']}_{e['temp']}c_nosupply`, bias {lab(e['bias'])}")
        if leaks:
            e = max(leaks, key=lambda p: p["leak"])
            L.append(f"    - max |I_lk| = {sci(e['leak'])} A at `{e['process']}_{e['temp']}c_nosupply`, bias {lab(e['bias'])}")
        kc = {M.cv_key(p): p["cap"] for p in caps}
        kl = {M.cv_key(p): p["leak"] for p in leaks}
        L.append("    - full grid (C at 1 kHz, F / |I_lk|, A); columns are the capacitor bias V(CN)-V(PL):")
        L.append("")
        head = " | ".join(f"{b:+g} V C / abs I_lk" for b in biases)
        L.append(f"      | process | temp | {head} |")
        L.append("      |---|---|" + "---|" * len(biases))
        for proc in M.MOSCAP:
            for t in M.TEMPS:
                cells = []
                for b in biases:
                    k = (proc, t, round(b, 6))
                    cells.append(f"{sci(kc.get(k))} / {sci(kl.get(k))}")
                L.append(f"      | {proc} | {t} | " + " | ".join(cells) + " |")
        L.append("")
    resolved = [v for v in sc.get("sub_configs", {}).values() if v.get("resolved")]
    leg_l_max = max((v["legacy_max_abs_leak_a"] or 0.0) for v in resolved) if resolved else None
    L.append(f"  - **Reproduction check against the legacy harness** (`{leg_id}`): stated tolerance {M.TOL_REL*100:.0f}% relative; "
             f"max relative deviation over {sc.get('n_compared', 0)} compared capacitance values: C "
             f"**{sc.get('max_dev_cap', 'n/a')}**; all grid values within tolerance: **{sc.get('grid_ok')}**. "
             f"The legacy `ilk_n` values are the stock model's structural zero (max magnitude {sci(leg_l_max)} A) "
             "and are not compared; the klt leakage is reported above as measured.")
    L.append("  - Capacitor leakage caveat: the stock `cap_*` subcircuit is a single voltage-dependent capacitance "
             "with no DC branch (`spec/cell-candidates.md`), so every |I_lk| above is a model-structural / numerical "
             "floor value, not a measurement of oxide leakage. It is recorded, not omitted, as the zero-order "
             "comparison point for a future breakdown-augmented model's leakage branch. Capacitance values are "
             "pre-breakdown, stock-model results at rated-voltage validity; the bias points are this experiment's "
             "placeholder stimulus, not ratified spec numbers.")
    return _record_footer(
        L,
        ["  - Request set + generator: `sim/cell-device-characterization/klt/` (`mk_klt_requests.py`)",
         f"  - klt reports: `sim/cell-device-characterization/klt/runs/{run_id}/`"],
        timestamp, M.prior_cv_record(n, rid),
        "(first `klt sim` expression of the capacitor C-V bench, issue #603). "
        f"Legacy reproduction baseline `{leg_id}` (driver retired, #158) is compared against above.")
