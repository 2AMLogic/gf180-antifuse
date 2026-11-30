#!/usr/bin/env python3
"""sim/characterization-report loaders.py -- the two evidence loaders and report assembly.

``load_klt_record`` (#603: the ``klt sim`` campaign's ``ioff`` / ``ron`` and C-V ``ilk`` /
``cval`` run reports, decoded by the campaign's own klt/model.py) and ``load_record`` (the
retired local-ngspice harness's raw logs) each verify a selection's presence, pins,
supersession and compatibility, then hand model.py's shared grid walk a per-corner loader
for each sub-configuration; ``assemble_report`` runs every selected record and decides the
bundle's status. Imports model.py one-way (loaded via harness.modload under its fixed
unique name, reusing the copy the CLI facade already loaded); nothing in model.py imports
this module.
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
SIM_DIR = HERE.parent

sys.path.insert(0, str(SIM_DIR))
from harness.modload import load_module  # noqa: E402

# Reuse the current runner's model, or load one when the loaders are used alone.
M = sys.modules.get("sim_cr_model") or load_module(HERE / "model.py", "sim_cr_model")

#: The klt campaign's decoding library, loaded by path (its directory name has a hyphen).
KLT = load_module(HERE.parent / "cell-device-characterization" / "klt" / "model.py", "sim_cdc_klt_model")
#: klt/model.py's ``BENCH_REQS`` under this report's bench names (it calls the capacitor bench ``cv``).
KLT_REQS = {"access": KLT.BENCH_REQS["access"], "capacitor": KLT.BENCH_REQS["cv"]}


# ---------------------------------------------------------------------------
# klt_run_report inputs
# ---------------------------------------------------------------------------


def load_klt_record(root: Path, manifest: dict, sel: dict, sup_map: dict):
    """A ``klt_run_report`` selection -> (region_report, disclosures).

    Hard rejections (whole record excluded, like the legacy loader): a missing or
    re-pinned record / report file, a superseded record, a PDK revision off the
    pin, a report whose recorded design-netlist sha256 is not the current one, an
    errored report. Soft (per corner, disclosed): a corner the reports do not
    carry (``missing_corner``) or carry with a non-pass klt status (``failed_corner``).
    """
    grid = manifest["grid"]
    exp_dir = manifest["experiment_dir"]
    cand = sel["candidate"]
    rid = sel["record_id"]
    stim = manifest["stimulus"][str(cand)]
    region = {
        "region": sel["region"],
        "candidate": cand,
        "record_id": rid,
        "input_type": M.KLT_INPUT,
        "record_status": "ok",
        "inputs": {"record": f"{exp_dir}/records/{rid}.md"},
        "provenance": {},
        "sub_configs": {},
    }
    disc: list[dict] = []

    def reject(status: str, detail: str):
        region["record_status"] = status
        disc.append({"kind": status, "region": sel["region"], "record_id": rid, "detail": detail})
        return region, disc

    # --- the two per-region record files: presence, pins, supersession, compatibility
    texts: dict[str, str] = {}
    record_pins: dict[str, str] = {}
    for bench in M.KLT_BENCHES:
        b = sel[bench]
        bpath = f"{exp_dir}/records/{b['record_id']}.md"
        if not (root / bpath).is_file():
            return reject("missing", f"{bench} record file {bpath} not found")
        got = M.sha256_file(root / bpath)
        if got != b.get("record_sha256"):
            return reject("hash_mismatch", f"pinned hash differs for the {bench} record_sha256 "
                        "(committed evidence changed after selection; values excluded)")
        text = (root / bpath).read_text()
        why = M._record_incompatibility(text, b["record_id"], sel, manifest)
        if why:
            return reject("incompatible", f"{bench} record: {why}")
        newer = sup_map.get(b["record_id"], [])
        if newer:
            return reject("superseded", f"{bench} record superseded by committed record(s) {', '.join(newer)}")
        texts[bench] = text
        record_pins[bench] = got
        region["inputs"][bench] = {"record": bpath, "run_dir": b["run_dir"]}

    # --- the design netlist every run report must have simulated
    design = sel.get("design_netlist")
    dp, design_sha, stale = M._check_design_netlist(root, design)
    if stale:
        return reject("stale", stale)

    # --- every selected run report: presence, pin, PDK / netlist-closure compatibility
    reports: dict = {bench: {} for bench in M.KLT_BENCHES}
    report_pins: dict = {bench: {} for bench in M.KLT_BENCHES}
    for bench in M.KLT_BENCHES:
        b = sel[bench]
        for sub_id, reqs in b["reports"].items():
            for req, pin in reqs.items():
                rel = M.klt_report_path(b["run_dir"], cand, sub_id, req)
                if not (root / rel).is_file():
                    return reject("missing", f"klt run report {rel} not found")
                got = M.sha256_file(root / rel)
                if got != pin:
                    return reject("hash_mismatch", f"pinned hash differs for klt run report {rel} "
                                "(committed evidence changed after selection; values excluded)")
                rep = json.loads((root / rel).read_text())
                bad = M._report_incompatibility(rep, design, design_sha, manifest)
                if bad:
                    return reject(bad[0], f"{rel}: {bad[1]}")
                reports[bench].setdefault(sub_id, {})[req] = rep
                report_pins[bench].setdefault(sub_id, {})[req] = got

    run_provenance: dict = {bench: {} for bench in M.KLT_BENCHES}
    for bench in M.KLT_BENCHES:
        for sub_id, reqs in reports[bench].items():
            for req, rep in reqs.items():
                env = rep.get("environment") or {}
                remote = env.get("remote") or {}
                run_provenance[bench].setdefault(sub_id, {})[req] = {
                    "path": M.klt_report_path(sel[bench]["run_dir"], cand, sub_id, req),
                    "backend": (env.get("backend") or {}).get("resolved"),
                    "job_id": remote.get("job_id"),
                    "runner_klt_version": remote.get("runner_klt_version"),
                    "client_klt_version": remote.get("client_klt_version"),
                    "engine_version": env.get("engine_version"),
                }
    region["provenance"] = {
        "pins": {"record_sha256": record_pins, "reports": report_pins},
        "pdk_revision": manifest["pdk_revision"],
        "netlist_provenance": M.read_field(texts["access"], "Netlist provenance"),
        "timestamp_author": {b: M.read_field(t, "Timestamp / author") for b, t in texts.items()},
        "supersedes": {b: M.read_field(t, "Supersedes") for b, t in texts.items()},
        "design_netlist": design,
        "design_netlist_sha256": design_sha,
        "run_reports": run_provenance,
    }

    # --- geometry from the design netlist the reports' closure pinned, then the grid
    M._populate_sub_configs(region, disc, grid, stim, None if dp is None else dp.read_text(),
                            _klt_access_for(reports["access"], stim, sel["access"]["run_dir"], cand),
                            _klt_cap_for(reports["capacitor"], stim, sel["capacitor"]["run_dir"], cand))
    _klt_cross_check(region, texts["access"], grid, disc, sel)
    return region, disc


def _klt_index(reps: dict, req: str, decode, key) -> dict | None:
    """One of a sub-configuration's selected run reports decoded once by klt/model.py's
    ``decode`` (``ioff_points`` / ``ron_points`` / ``cv_leak_points`` / ``cv_cap_points``
    walk ``report["corners"]`` in order, so each point zips with its corner for the
    ``corner_id`` locator) -> ``{key(point): (corner_id, point)}``; None when that
    report was not selected."""
    rep = reps.get(req)
    if rep is None:
        return None
    return {key(p): (c["corner_id"], p) for c, p in zip(rep["corners"], decode(rep))}


def _ioff_key(p: dict) -> tuple:
    return (p["process"], p["temp"], round(p["vread"], 6), round(p["voff"], 6))


def _ron_key(p: dict) -> tuple:
    return (p["process"], p["temp"], round(p["vread"], 6))


def _klt_access_for(reports: dict, stim: dict, run_dir: str, cand: int):
    """-> ``access_for(sub_id)``: that sub-configuration's per-corner access entry
    (``(proc, temp, supply) -> entry``) off its ``ioff`` / ``ron`` reports, which are
    decoded and indexed once per sub-configuration rather than once per corner."""
    def access_for(sub_id: str):
        reps = reports.get(sub_id, {})
        ioffs = _klt_index(reps, "ioff", KLT.ioff_points, _ioff_key)
        rons = _klt_index(reps, "ron", KLT.ron_points, _ron_key)
        return lambda proc, temp, sup: _klt_access_corner(
            ioffs, rons, proc, temp, M.supply_volts(sup), stim, run_dir, cand, sub_id)
    return access_for


def _klt_cap_for(reports: dict, stim: dict, run_dir: str, cand: int):
    """-> ``cap_for(sub_id)``: the same for the ``ilk`` / ``cval`` reports, each point
    keyed by klt/model.py's ``cv_key``."""
    def cap_for(sub_id: str):
        reps = reports.get(sub_id, {})
        leaks = _klt_index(reps, "ilk", KLT.cv_leak_points, KLT.cv_key)
        caps = _klt_index(reps, "cval", KLT.cv_cap_points, KLT.cv_key)
        return lambda proc, temp: _klt_cap_corner(leaks, caps, proc, temp, stim, run_dir, cand, sub_id)
    return cap_for


def _klt_access_corner(ioffs: dict | None, rons: dict | None, proc: str, temp: int, vread: float, stim: dict,
                       run_dir: str, cand: int, sub_id: str) -> dict:
    """One access corner off the sub-configuration's indexed ``ioff`` / ``ron`` points
    (``_klt_access_for``; None = that report was not selected)."""
    rel = {req: M.klt_report_path(run_dir, cand, sub_id, req) for req in KLT_REQS["access"]}
    kread = round(vread, 6)

    def at(idx, key):
        return None if idx is None else idx.get(key)

    hits = [(b, at(ioffs, (proc, temp, kread, round(b, 6)))) for b in stim["off_gate_bias_v"]]
    ron = at(rons, (proc, temp, kread))
    found = [h for _, h in hits] + [ron]
    if all(h is None for h in found):
        return {"status": "missing", "locator": rel,
                "klt_status": {"ioff": None if ioffs is None else "corner_absent",
                               "ron": None if rons is None else "corner_absent"}}
    problems = []
    if ioffs is None:
        problems.append("ioff report not selected")
    if rons is None:
        problems.append("ron report not selected")
    for b, h in hits:
        if h is None:
            problems.append(f"ioff at gate bias {b:+g} V absent")
        elif h[1]["status"] != "pass" or h[1]["ioff"] is None:
            problems.append(f"ioff at gate bias {b:+g} V klt status {h[1]['status']}")
    if ron is None:
        problems.append("ron point absent")
    elif ron[1]["status"] != "pass" or ron[1]["ron"] is None:
        problems.append(f"ron klt status {ron[1]['status']}")
    if problems:
        return {"status": "failed", "locator": rel, "detail": "; ".join(problems),
                "klt_status": {"ioff": sorted({h[1]["status"] for _, h in hits if h}),
                               "ron": ron[1]["status"] if ron else None}}
    return {
        "status": "ok", "locator": rel, "klt_status": {"ioff": "pass", "ron": "pass"},
        "ioff_a": {f"{b:+g}V": {"value": h[1]["ioff"], "gate_bias_v": b,
                                "source": f"{rel['ioff']}#corners[{h[0]}].ibl"}
                   for b, h in hits},
        "ron_ohm": {"value": ron[1]["ron"], "on_gate_bias_v": stim["on_gate_bias_v"],
                    "source": f"{rel['ron']}#corners[{ron[0]}].ire,iim,vre,vim"},
    }


def _klt_cap_corner(leaks: dict | None, caps: dict | None, proc: str, temp: int, stim: dict,
                    run_dir: str, cand: int, sub_id: str) -> dict:
    """One capacitor corner off the sub-configuration's indexed ``ilk`` / ``cval`` points
    (``_klt_cap_for``; None = that report was not selected); the bias is -V(PL), the
    bench's sign convention."""
    rel = {req: M.klt_report_path(run_dir, cand, sub_id, req) for req in KLT_REQS["capacitor"]}

    def at(idx, b):
        return None if idx is None else idx.get((proc, temp, round(b, 6)))  # the KLT.cv_key of (proc, temp, b)

    hits = [(b, at(leaks, b), at(caps, b)) for b in stim["cv_bias_v"]]
    found = [x for _, l, c in hits for x in (l, c)]
    if all(h is None for h in found):
        return {"status": "missing", "locator": rel,
                "klt_status": {"ilk": None if leaks is None else "corner_absent",
                               "cval": None if caps is None else "corner_absent"}}
    problems = []
    if leaks is None:
        problems.append("ilk report not selected")
    if caps is None:
        problems.append("cval report not selected")
    for b, l, c in hits:
        if l is None:
            problems.append(f"leakage at bias {b:+g} V absent")
        elif l[1]["status"] != "pass" or l[1]["leak"] is None:
            problems.append(f"leakage at bias {b:+g} V klt status {l[1]['status']}")
        if c is None:
            problems.append(f"capacitance at bias {b:+g} V absent")
        elif c[1]["status"] != "pass" or c[1]["cap"] is None:
            problems.append(f"capacitance at bias {b:+g} V klt status {c[1]['status']}")
    if problems:
        return {"status": "failed", "locator": rel, "detail": "; ".join(problems),
                "klt_status": {"ilk": sorted({l[1]["status"] for _, l, _ in hits if l}),
                               "cval": sorted({c[1]["status"] for _, _, c in hits if c})}}
    return {
        "status": "ok", "locator": rel, "klt_status": {"ilk": "pass", "cval": "pass"},
        "capacitance_f": {f"{b:+g}V": {"value": c[1]["cap"], "vpl_v": c[1]["vpl"],
                                        "source": f"{rel['cval']}#corners[{c[0]}].ire,iim"}
                           for b, _, c in hits},
        "leakage_a": {f"{b:+g}V": {"value": l[1]["leak"], "vpl_v": l[1]["vpl"],
                                    "source": f"{rel['ilk']}#corners[{l[0]}].ipl"}
                       for b, l, _ in hits},
    }


def _klt_cross_check(region: dict, text: str, grid: dict, disc: list, sel: dict):
    """Recompute each sub-configuration's fast/hot worst |I_off| and slow/cold R_on from
    the run reports and compare with the klt access record's own per-sub-configuration
    lines (the record prints 4 significant digits). Mismatch is an inconsistency disclosure."""
    fh, sc = grid["fast_hot_corner"], grid["slow_cold_corner"]
    parts = re.split(r"\n  - \*\*(access-[^*\n]+)\*\*\n", text)
    blocks = dict(zip(parts[1::2], parts[2::2]))
    checks: dict = {}
    for sub_id, sub in region["sub_configs"].items():
        block = blocks.get(sub_id, "")
        ioff_e = sub["access_corners"].get(fh, {})
        ron_e = sub["access_corners"].get(sc, {})
        got_i = max((v["value"] for v in ioff_e.get("ioff_a", {}).values()), default=None)
        got_r = ron_e.get("ron_ohm", {}).get("value")
        res = {}
        for name, got, pattern in (("fast_hot_worst_ioff_a", got_i, r"worst \|I_off\| over OFF-gate biases = ([0-9.e+-]+) A"),
                                    ("slow_cold_worst_ron_ohm", got_r, r"R_on = ([0-9.e+-]+) ohm")):
            res[name] = M._headline_verdict(got, re.search(pattern, block), 6e-5, disc, region, f"{sub_id} {name}")
        checks[sub_id] = res
    region["record_headline_cross_check"] = {
        "corners": {"fast_hot": fh, "slow_cold": sc},
        "note": "the klt access record's per-sub-configuration fast/hot |I_off| and slow/cold R_on "
                "lines, recomputed from the same run reports; a consistency check on the record "
                "text only, not a reported pooled value",
        "result": checks,
    }


# ---------------------------------------------------------------------------
# legacy_log inputs
# ---------------------------------------------------------------------------


def load_record(root: Path, manifest: dict, sel: dict, sup_map: dict):
    """Return (region_report, disclosures)."""
    grid = manifest["grid"]
    rid = sel["record_id"]
    exp_dir = manifest["experiment_dir"]
    rec_path = f"{exp_dir}/records/{rid}.md"
    snap_path = f"{exp_dir}/netlist-snapshots/{rid}.spice"
    logs_path = f"{exp_dir}/corners/{rid}"
    region = {
        "region": sel["region"],
        "candidate": sel["candidate"],
        "record_id": rid,
        "input_type": M.LEGACY_INPUT,
        "record_status": "ok",
        "inputs": {"record": rec_path, "netlist_snapshot": snap_path, "logs": logs_path},
        "provenance": {},
        "sub_configs": {},
    }
    disc: list[dict] = []

    def reject(status: str, detail: str):
        region["record_status"] = status
        disc.append({"kind": status, "region": sel["region"], "record_id": rid, "detail": detail})
        return region, disc

    # --- presence and pins
    for label, rel in (("record", rec_path), ("netlist_snapshot", snap_path)):
        if not (root / rel).is_file():
            return reject("missing", f"{label} file {rel} not found")
    got = M.record_pins(root, exp_dir, sel)
    if got["logs_tree_sha256"] is None:
        return reject("missing", f"raw log directory {logs_path} not found")
    bad = [k for k in got if got[k] != sel.get(k)]
    if bad:
        return reject("hash_mismatch", f"pinned hash differs for {', '.join(bad)} "
                      "(committed evidence changed after selection; values excluded)")
    region["provenance"]["pins"] = got

    # --- supersession / staleness
    newer = sup_map.get(rid, [])
    if newer:
        return reject("superseded", f"superseded by committed record(s) {', '.join(newer)}")
    design = sel.get("design_netlist")
    _, _, stale = M._check_design_netlist(root, design, got["snapshot_sha256"])
    if stale:
        return reject("stale", stale)
    if design:
        region["provenance"]["design_netlist"] = design

    # --- compatibility
    text = (root / rec_path).read_text()
    why = M._record_incompatibility(text, rid, sel, manifest)
    if why:
        return reject("incompatible", why)
    region["provenance"].update({
        "pdk_revision": manifest["pdk_revision"],
        "netlist_provenance": M.read_field(text, "Netlist provenance"),
        "timestamp_author": M.read_field(text, "Timestamp / author"),
        "supersedes": M.read_field(text, "Supersedes"),
    })
    if "dirty tree" in (region["provenance"]["netlist_provenance"] or ""):
        disc.append({"kind": "provenance_caveat", "region": sel["region"], "record_id": rid,
                     "detail": "record states the working tree was dirty at run time; the "
                               "netlist snapshot is the frozen DUT actually simulated"})
    for other in sel.get("unselected_same_region", []):
        disc.append({"kind": "unselected_same_region", "region": sel["region"],
                     "record_id": rid, "detail": f"committed record {other} covers the same "
                               "region and was not selected"})

    # --- geometry from the frozen snapshot, then the grid
    stim = manifest["stimulus"][str(sel["candidate"])]
    access_for, cap_for = _legacy_corners(root, logs_path, stim)
    M._populate_sub_configs(region, disc, grid, stim, (root / snap_path).read_text(), access_for, cap_for)
    _cross_check(region, text, grid, disc, sel)
    return region, disc


def _legacy_corners(root: Path, logs_path: str, stim: dict):
    """-> (access_for, cap_for) over a legacy record's raw logs: a sub-configuration's
    per-corner parser reads ``<logs_path>/<sub_id>/<corner_id>.log``."""
    def access_for(sub_id: str):
        return lambda proc, temp, sup: _parse_access(
            root, f"{logs_path}/{sub_id}/{M.corner_id(proc, temp, sup)}.log", stim)

    def cap_for(sub_id: str):
        return lambda proc, temp: _parse_cap(
            root, f"{logs_path}/{sub_id}/{M.corner_id(proc, temp, 'nosupply')}.log", stim)

    return access_for, cap_for


def _parse_access(root: Path, rel: str, stim: dict) -> dict:
    p = root / rel
    if not p.is_file():
        return {"status": "missing", "locator": rel}
    text = p.read_text()
    vals = {}
    for key in ("ioff_lo", "ioff_mid", "ioff_hi", "ron"):
        vals[key] = M.parse_scalar(text, key)
    if any(v is None for v in vals.values()):
        return {"status": "failed", "locator": rel,
                "unparsed": sorted(k for k, v in vals.items() if v is None)}
    return {
        "status": "ok", "locator": rel,
        "ioff_a": {f"{stim['off_gate_bias_v'][i]:+g}V": {"value": vals[k], "source": f"{rel}#{k}"}
                   for i, k in enumerate(("ioff_lo", "ioff_mid", "ioff_hi"))},
        "ron_ohm": {"value": vals["ron"], "source": f"{rel}#ron", "on_gate_bias_v": stim["on_gate_bias_v"]},
    }


def _parse_cap(root: Path, rel: str, stim: dict) -> dict:
    p = root / rel
    if not p.is_file():
        return {"status": "missing", "locator": rel}
    text = p.read_text()
    ilk = [M.parse_scalar(text, f"ilk_{i}") for i in range(1, 6)]
    cval = [M.parse_scalar(text, f"cval_{i}") for i in range(1, 6)]
    if any(v is None for v in ilk + cval):
        return {"status": "failed", "locator": rel}
    return {
        "status": "ok", "locator": rel,
        "capacitance_f": {f"{b:+g}V": {"value": cval[i], "source": f"{rel}#cval_{i+1}"}
                          for i, b in enumerate(stim["cv_bias_v"])},
        "leakage_a": {f"{b:+g}V": {"value": ilk[i], "source": f"{rel}#ilk_{i+1}"}
                      for i, b in enumerate(stim["cv_bias_v"])},
    }


def _cross_check(region, text, grid, disc, sel):
    """Recompute the record's headline I_off / R_on for the named corners from the logs
    and compare with the record's own text. Mismatch is an inconsistency disclosure."""
    fh = grid["fast_hot_corner"]
    sc = grid["slow_cold_corner"]
    ioffs = [max(v["value"] for v in sub["access_corners"][fh]["ioff_a"].values())
             for sub in region["sub_configs"].values()
             if sub["access_corners"].get(fh, {}).get("status") == "ok"]
    rons = [sub["access_corners"][sc]["ron_ohm"]["value"]
            for sub in region["sub_configs"].values()
            if sub["access_corners"].get(sc, {}).get("status") == "ok"]
    mi = re.search(r"worst-case I_off = ([0-9.e+-]+) A", text)
    mr = re.search(r"R_on = ([0-9.e+-]+) ohm", text)
    checks = {}
    for name, got, m in (("fast_hot_worst_ioff_a", max(ioffs) if ioffs else None, mi),
                         ("slow_cold_worst_ron_ohm", max(rons) if rons else None, mr)):
        checks[name] = M._headline_verdict(got, m, 5e-5, disc, region, name)  # record prints 5 significant digits
    region["record_headline_cross_check"] = {
        "corners": {"fast_hot": fh, "slow_cold": sc},
        "note": "record headlines take a worst case across the four sub-configurations; "
                "this is only a consistency check on the raw logs, not a reported pooled value",
        "result": checks,
    }


# ---------------------------------------------------------------------------
# Report assembly
# ---------------------------------------------------------------------------


def assemble_report(root: Path, manifest_path: Path) -> tuple[dict, str]:
    """inputs.json -> (report dict, bundle id): every selected record loaded by its
    ``input_type``, the disclosures collected and ``status`` decided. No rendering."""
    raw = manifest_path.read_bytes()
    manifest = json.loads(raw)
    if manifest.get("generator_version") != M.GENERATOR_VERSION:
        raise SystemExit(f"inputs.json generator_version {manifest.get('generator_version')} "
                         f"!= generator {M.GENERATOR_VERSION}")
    manifest_sha = M.sha256_bytes(raw)
    bundle_id = manifest_sha[:12]
    records_dir = f"{manifest['experiment_dir']}/records"
    legacy_sup = M.superseders(root, records_dir)
    klt_sup = M.klt_superseders(root, records_dir)
    regions, disclosures = [], []
    for sel in manifest["records"]:
        kind = sel.get("input_type", M.LEGACY_INPUT)
        if kind not in M.INPUT_TYPES:
            raise SystemExit(f"inputs.json: unknown input_type {kind!r} on record {sel.get('record_id')!r}")
        r, d = (load_record(root, manifest, sel, legacy_sup) if kind == M.LEGACY_INPUT
                else load_klt_record(root, manifest, sel, klt_sup))
        regions.append(r)
        disclosures.extend(d)
    blocking = [d for d in disclosures if d["kind"] not in ("provenance_caveat", "unselected_same_region")]
    required = set(manifest["required_regions"])
    present_ok = {r["region"] for r in regions if r["record_status"] == "ok"}
    for missing in sorted(required - {r["region"] for r in regions}):
        blocking.append({"kind": "missing_region", "region": missing, "detail": "no input selected"})
        disclosures.append(blocking[-1])
    status = "complete" if not blocking and not M.UNMEASURED and required <= present_ok else "incomplete"
    report = {
        "schema_version": 1,
        "generator_version": M.GENERATOR_VERSION,
        "bundle_id": bundle_id,
        "inputs_manifest": {"path": manifest_path.relative_to(root).as_posix(), "sha256": manifest_sha},
        "scope": M.SCOPE_STATEMENT,
        "status": status,
        "status_reason": (
            "unmeasured quantities remain" if M.UNMEASURED else "") + (
            "; " if M.UNMEASURED and blocking else "") + (
            f"{len(blocking)} blocking input disclosure(s)" if blocking else ""),
        "unmeasured": M.UNMEASURED,
        "item_8_contract": {
            "met": False,
            "reason": "T1 item 8 asks for one aggregated artifact of per-spec-row performance "
                      "across conditions; this report covers device characterization only and "
                      "lists programming yield, full sense margin and retention as unmeasured, "
                      "and has no digital-partition (Fmax/area/power) content",
        },
        "policies": {"input_selection": M.SELECTION_POLICY, "supersession": M.SUPERSESSION_POLICY},
        "grid": manifest["grid"],
        "stimulus": manifest["stimulus"],
        "stimulus_note": manifest.get("stimulus_note"),
        "measurement_notes": manifest["measurement_notes"],
        "disclosures": disclosures,
        "regions": regions,
    }
    return report, bundle_id
