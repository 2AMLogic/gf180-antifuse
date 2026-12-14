#!/usr/bin/env python3
"""sim/demo-pump-integration/run_experiment.py -- HV pump & fallback integration benches (#639).

Exercises #634's extracted ``demo_analog`` assembly (single ``VPP`` terminal,
BL-driven 6 V-tier legs + 3 x 3 array) with one supply connected at a time:

  1. ``pump_vdd_b1m_vbd9``      -- pinned supplier candidate (2AMLogic/gf180-charge-pump
                                    PR #173 @ dfb683c7) -> demo_analog VPP, VDDH_I = VDD
                                    (`VDDH_I = VDD` selector gate bias), V_bd = 9.0 V typ sensitivity.
  2. ``pump_ride_b1m_vbd9``     -- candidate pump -> demo_analog VPP, VDDH_I = ride,
                                    V_bd = 9.0 V typ sensitivity (exercises the voltage-miss case).
  3. ``pump_ride_b1m_vbd8``     -- candidate pump -> demo_analog VPP, VDDH_I = ride,
                                    V_bd = 8.0 V assumed model (exercises full startup,
                                    switch-on, breakdown, hold, 6.4 us recovery, 400 ns
                                    driven-node settle, and subsequent read).
  4. ``ext_vpp9p6_ride_b1m_vbd9`` -- external F1 fallback VPP = 9.60 V (working contract
                                    nominal, pump disconnected/isolated), VDDH_I = ride,
                                    V_bd = 9.0 V typ sensitivity.
  5. ``ext_vpp9p6_vdd_b1m_vbd9``  -- external F1 fallback VPP = 9.60 V, VDDH_I = VDD.
  6. ``backfeed_en_low``        -- candidate pump with EN = 0: external VPP = 10.0 V and
                                    6.0 V backfeed current (against proposed 50 uA max at
                                    10 V) plus open-circuit EN-low idle VOUT and IDD.
  7. ``pump_load_compare``      -- standalone candidate pump comparing the PROVISIONAL
                                    1.8 mA ballast-only hard-short switched load against
                                    the 45-corner PL-driven C1 evidence bound (112.7 uA,
                                    sim/program-bias-scheme/records/20261028-024025-84a7179.md)
                                    for 12.75 us hold and 6.4 us recovery.

Single-corner probe (local ngspice, records nothing):
    python3 sim/demo-pump-integration/run_experiment.py --probe backfeed_en_low

Full 5-sentinel batch matrix (Spot batch fleet via klt sim):
    python3 sim/demo-pump-integration/run_experiment.py render /tmp/pump-int
    klt sim /tmp/pump-int/request.json --backend batch --wait-for-capacity 600 \\
        --max-units-per-job 4 -o /tmp/pump-int/run --report-out /tmp/pump-int/run/report.json
    python3 sim/demo-pump-integration/run_experiment.py collect /tmp/pump-int/run

The library itself lives in the siblings model.py (constants, log parsing and
analysis), benches.py (deck and request builders) and render.py (the record
renderer); this file is the CLI driver and re-exports their surface, so
loading run_experiment.py as a library (as downstream drivers and tests do)
keeps every attribute unchanged.
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

THIS_DIR = Path(__file__).resolve().parent
SIM_DIR = THIS_DIR.parent

sys.path.insert(0, str(SIM_DIR))
from harness.modload import facade_hooks, load_module  # noqa: E402
from harness.pdk import PDKNotFoundError, resolve_pdk  # noqa: E402

M = load_module(THIS_DIR / "model.py", "sim_dpi_model")
DECKS = load_module(THIS_DIR / "benches.py", "sim_dpi_benches")
RENDER = load_module(THIS_DIR / "render.py", "sim_dpi_render")


# Library surface of model.py/benches.py/render.py, read through live (see modload.facade_hooks).
__getattr__, __dir__ = facade_hooks(globals(), M, DECKS, RENDER)


def probe_local(bench: str, corner: str = "nominal") -> dict[str, float]:
    pdk = resolve_pdk()
    if pdk.variant != M.PDK_VARIANT:
        sys.exit(f"Pump integration requires {M.PDK_VARIANT}, got {pdk.variant}")
    models_dir = str(pdk.design_ngspice.parent.resolve())
    extraction, nodes = M.DL.extracted_text((1, 1))
    with tempfile.TemporaryDirectory(prefix="pump-probe-") as tmp:
        td = Path(tmp)
        DECKS.stage_inputs(td, extraction)
        deck = DECKS.build_deck(bench, corner, models_dir, nodes, inc_dir=td)
        cir = td / f"{bench}.cir"
        log = td / f"{bench}.log"
        cir.write_text(deck)
        env = dict(os.environ, OMP_NUM_THREADS="1")
        r = subprocess.run(["ngspice", "-b", "-o", str(log), str(cir)], capture_output=True, text=True, env=env)
        log_text = log.read_text() if log.is_file() else ""
        if r.returncode != 0:
            sys.exit(f"ngspice probe failed (rc={r.returncode}):\n{r.stderr[-800:]}\n{log_text[-800:]}")
        vals = M.parse_log(log_text)
        print(f"probe {bench} [{corner}]: {len(vals)} measurements")
        for k in sorted(vals):
            if not k.startswith("leg_mx_") and not k.startswith("leg_mn_"):
                print(f"  {k} = {vals[k]:.6g}")
        roles = M.summarize_roles(vals)
        for role, info in roles.items():
            flag = " OVER" if info["over_limit"] else ""
            print(f"  role {role:4s} max={info['max_v']:.3f} V ({info['worst_pair']}) vs {info['limit_v']:.1f} V{flag}")
        return vals


def verify_unit_inputs(run_dir: Path, unit: dict, provenance: dict) -> None:
    uid = unit["id"]
    completed = json.loads((run_dir / uid / "unit.json").read_text())
    key = completed["key"]
    deck = provenance["decks"][uid]
    inputs = provenance["staged_input_sha256"]
    expected_inputs = {Path(name).name: inputs[name] for name in provenance["declared_inputs"]}
    expected_includes = {
        Path(name).relative_to("decks").as_posix(): inputs[name] for name in deck["includes"]
    }
    if unit.get("deck_sha256") != deck["sha256"] or key.get("deck_sha256") != deck["sha256"]:
        raise ValueError(f"{uid}: executed deck differs from the render")
    if (
        key.get("inputs") != expected_inputs
        or key.get("includes") != expected_includes
        or unit.get("host_resolved")
    ):
        raise ValueError(f"{uid}: executed inputs differ from the render or depend on host models")


def batch_unit_jobs(report: dict, units: list[dict]) -> dict[str, str]:
    env = report.get("environment") or {}
    if (report.get("backend") or env.get("backend")) != "batch":
        raise ValueError("Publishing the pump matrix requires a batch fleet report")
    remote = env.get("remote") or {}
    if "shards" in remote:
        jobs = {uid: shard["job_id"] for shard in remote["shards"] for uid in shard["unit_ids"]}
    else:
        job_id = remote.get("job_id") or remote.get("batch_job_id") or report.get("job_id")
        jobs = {unit["id"]: job_id for unit in units}
    resumed_ids = (env.get("resume") or {}).get("resumed_ids", [])
    for unit in units:
        # KLT merges cached completions into the report after submitting the pending units.
        if unit.get("resumed") or unit["id"] in resumed_ids:
            raise ValueError(f"{unit['id']}: resumed unit needs its original fleet report")
        if not jobs.get(unit["id"]):
            raise ValueError(f"{unit['id']}: missing batch job ID in report")
    return jobs


def collect_run(run_dirs: list[Path], *, render_dir: Path | None = None) -> dict:
    by_id: dict[str, tuple[dict, Path, str]] = {}
    first_report = None
    provenance = None
    for run_dir in [Path(d) for d in run_dirs]:
        snapshot = json.loads(((render_dir or run_dir.parent) / "inputs.json").read_text())
        if provenance is not None and provenance != snapshot:
            raise ValueError("Cannot combine runs from different renders")
        provenance = snapshot
        report = json.loads((run_dir / "report.json").read_text())
        if first_report is None:
            first_report = report
        units = report.get("units") or report.get("decks") or []
        jobs = batch_unit_jobs(report, units)
        for u in units:
            by_id[u["id"]] = (u, run_dir, jobs[u["id"]])
    report = first_report or {}
    results: dict[str, dict[str, dict]] = {b: {} for b in M.BENCHES}
    job_ids: list[str] = []
    missing = []
    failed = []
    for bench in M.BENCHES:
        for corner in M.SENTINELS:
            uid = f"{bench}__{corner}"
            hit = by_id.get(uid)
            if hit is None:
                missing.append(uid)
                continue
            u, run_dir, job_id = hit
            status = u.get("status")
            if status not in ("pass", "passed", "ok"):
                failed.append((uid, status))
                continue
            verify_unit_inputs(run_dir, u, provenance)
            log_path = run_dir / uid / "stdout.bin"
            if not log_path.is_file():
                missing.append(f"{uid} (no log)")
                continue
            meas = M.parse_log(log_path.read_text(errors="replace"))
            entry = {"status": status, "measurements": meas}
            if bench in M.HOOKUP_BENCHES:
                entry["leg_roles"] = M.summarize_roles(meas)
            results[bench][corner] = entry
            if job_id not in job_ids:
                job_ids.append(job_id)
    if missing or failed:
        sys.exit(f"incomplete batch run: missing={missing}, failed={failed}")

    env = report.get("environment") or {}
    record = {
        "schema": "demo-pump-integration/1",
        "issue": 639,
        "working_contract": M.WORKING_CONTRACT,
        "pump_candidate": M.PUMP_PROVENANCE,
        "extracted_analog_sha256": provenance["extracted_analog_sha256"],
        "vendored_pump_sha256": provenance["staged_input_sha256"]["decks/charge_pump_hv.spice"],
        "pdk_variant": provenance["pdk_variant"],
        "open_pdks_revision": provenance["open_pdks_revision"],
        "staged_input_sha256": provenance["staged_input_sha256"],
        "sentinels": {k: {"mos": v[0], "mim": v[1], "res": v[2], "bjt": v[3], "moscap": v[4],
                          "temp_c": v[5], "vdd_v": v[6], "vclamp_v": v[7]} for k, v in M.SENTINELS.items()},
        "execution": {
            "backend": report.get("backend") or env.get("backend"),
            "engine": report.get("engine") or env.get("engine"),
            "engine_version": env.get("engine_version") or env.get("ngspice_version"),
            "klt_version": (report.get("provenance") or {}).get("klt_version") or env.get("klt_version"),
            "remote_job_id": ", ".join(job_ids),
            "unit_count": len(M.BENCHES) * len(M.SENTINELS),
            "passed_count": sum(1 for b in results.values() for c in b.values() if c["status"] in ("pass", "passed", "ok")),
        },
        "results": results,
    }
    markdown = RENDER.render_markdown(record)
    M.RECORD_JSON.write_text(json.dumps(record, indent=2, sort_keys=True) + "\n")
    M.RECORD_MD.write_text(markdown)
    print(f"wrote {M.RECORD_JSON.relative_to(M.REPO_ROOT)} and {M.RECORD_MD.relative_to(M.REPO_ROOT)} "
          f"({record['execution']['passed_count']}/{record['execution']['unit_count']} units passed)")
    return record


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="cmd")
    render_help = (f"render all {len(M.BENCHES) * len(M.SENTINELS)} sentinel decks "
                   "and request.json for klt sim --backend batch")
    p_ren = sub.add_parser("render", help=render_help, description=render_help)
    p_ren.add_argument("dest", type=Path)
    p_col = sub.add_parser("collect", help="collect one or more completed klt sim run dirs into records/pump-integration.{json,md}")
    p_col.add_argument("run_dirs", type=Path, nargs="+")
    p_col.add_argument("--render-dir", type=Path, help="directory holding inputs.json (default: each run's parent)")
    parser.add_argument("--probe", choices=M.BENCHES, help="run ONE nominal corner locally via ngspice -b (records nothing)")
    parser.add_argument("--corner", default="nominal", choices=list(M.SENTINELS), help="corner for --probe")
    parser.add_argument("--render-only", action="store_true", help="re-render records/pump-integration.md from saved JSON")
    args = parser.parse_args(argv)

    if args.probe:
        try:
            probe_local(args.probe, args.corner)
        except PDKNotFoundError as exc:
            parser.exit(1, f"{exc}\n")
        return 0
    if args.render_only:
        rec = json.loads(M.RECORD_JSON.read_text())
        M.RECORD_MD.write_text(RENDER.render_markdown(rec))
        print(f"re-rendered {M.RECORD_MD.relative_to(M.REPO_ROOT)}")
        return 0
    try:
        if args.cmd == "render":
            req = DECKS.render_matrix(args.dest)
            print(f"rendered {len(req['decks'])} decks to {args.dest}")
            return 0
        if args.cmd == "collect":
            collect_run(args.run_dirs, render_dir=args.render_dir)
            return 0
    except (OSError, PDKNotFoundError, ValueError, KeyError) as exc:
        parser.exit(1, f"{args.cmd}: {exc}\n")
    parser.print_help()
    return 2


if __name__ == "__main__":
    sys.exit(main())
