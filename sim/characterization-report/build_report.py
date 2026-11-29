#!/usr/bin/env python3
"""Deterministic per-split characterization report (T1 item 8 groundwork).

Pure post-processing: reads the committed, append-only evidence named in
``inputs.json``, verifies it against the hashes pinned there, and emits a
content-addressed bundle (``bundles/<bundle-id>/report.json`` + ``report.md``).
No simulation is run.

Two input types, selected per record by ``input_type``:

* ``legacy_log`` -- the retired local-ngspice harness's record, netlist
  snapshot and raw ``corners/<rid>/*.log`` files (#97).
* ``klt_run_report`` (#603) -- the ``klt sim`` campaign's per-region records
  and the ``klt/runs/<run-id>/<sub-config>/<request>/report.json`` files they
  summarise: the access-device ``ioff`` / ``ron`` pair and the capacitor C-V
  ``ilk`` / ``cval`` pair. Per-corner decoding is the campaign's own
  (``klt/model.py``: ``ioff_points``, ``ron_points``, ``cv_leak_points``,
  ``cv_cap_points``), every corner keeps its klt status, and every value's
  locator names the report and the ``corner_id`` it came from. The design
  netlist is checked against the sha256 each report's ``netlist_closure``
  recorded for it, and the PDK against the worker's executed stamp.

Rules this generator enforces (see README.md in this directory):

* Input selection is explicit: only records listed in ``inputs.json`` are
  read, and each is pinned by sha256 (legacy: record file, netlist snapshot,
  and a digest over every raw log it covers; klt: record file and every
  run report it selects).
* Split populations are never pooled: every value is keyed by region
  (candidate), access-sizing x capacitor-geometry sub-configuration and corner,
  and carries a source locator (file path + measurement name).
* Missing, hash-mismatched, superseded, incompatible and failed inputs are
  disclosed, and any disclosure forces ``status`` != ``complete``.
* Programming yield, full sense margin and retention are always emitted as
  ``unmeasured`` until a supported input type exists.
* The item-8 generic envelope is only emitted for a ``complete`` report.

Stdlib only. Usage::

    python3 sim/characterization-report/build_report.py            # write bundle
    python3 sim/characterization-report/build_report.py --check    # verify committed bundle
    python3 sim/characterization-report/build_report.py --print-pins  # hashes for inputs.json
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from pathlib import Path

GENERATOR_VERSION = 2
HERE = Path(__file__).resolve().parent
DEFAULT_ROOT = HERE.parent.parent
sys.path.insert(0, str(HERE.parent))
from harness import numfmt  # noqa: E402
from harness.modload import load_module  # noqa: E402

#: The klt campaign's decoding library, loaded by path (its directory name has a hyphen).
KLT = load_module(HERE.parent / "cell-device-characterization" / "klt" / "model.py", "sim_cdc_klt_model")

LEGACY_INPUT = "legacy_log"
KLT_INPUT = "klt_run_report"
INPUT_TYPES = (LEGACY_INPUT, KLT_INPUT)
#: The bench names a klt_run_report selection carries (each a record id, run dir and pinned reports).
KLT_BENCHES = ("access", "capacitor")
#: klt/model.py's ``BENCH_REQS`` under this report's bench names (it calls the capacitor bench ``cv``).
KLT_REQS = {"access": KLT.BENCH_REQS["access"], "capacitor": KLT.BENCH_REQS["cv"]}

SCOPE_STATEMENT = (
    "This report covers antifuse cell DEVICE characterization only (access-device "
    "OFF-state leakage, ON-state series resistance, pre-breakdown capacitance and "
    "the stock-model leakage floor) for the selected candidate/region records. It "
    "does not cover the whole block: no array, addressing, program-path, sense-path "
    "or SPI evidence is summarized here."
)

UNMEASURED = [
    {
        "quantity": "programming_yield",
        "status": "unmeasured",
        "reason": "needs a breakdown-augmented cell model and a yield-vs-condition "
                  "Monte Carlo/corner campaign; no supported input record exists",
    },
    {
        "quantity": "full_sense_margin",
        "status": "unmeasured",
        "reason": "needs programmed and unprogrammed resistance distributions through "
                  "the sense path at its worst-case corner; only the access-device "
                  "R_on and I_off inputs to that margin are measured here",
    },
    {
        "quantity": "retention",
        "status": "unmeasured",
        "reason": "no retention/stress measurement input exists",
    },
]

SELECTION_POLICY = (
    "Only records listed in inputs.json are consumed (no directory globbing). A legacy_log "
    "input is pinned by sha256 of its record file, its netlist snapshot, and a digest over all "
    "raw logs under its corners/ directory. A klt_run_report input is pinned by sha256 of its "
    "access and capacitor record files and of every klt run report it selects; each report's "
    "recorded netlist_closure sha256 must equal the current design netlist and its executed PDK "
    "stamp the pinned revision. A pin mismatch means the committed evidence moved after "
    "selection: the record is excluded and disclosed as hash_mismatch."
)
SUPERSESSION_POLICY = (
    "A selected record is stale if any committed record in the experiment's records/ "
    "directory names it in its 'Supersedes' field, or if its netlist snapshot (legacy_log) or "
    "the design-netlist sha256 recorded in its run reports' netlist_closure (klt_run_report) no "
    "longer matches the current design netlist. Stale records are excluded and disclosed; the "
    "replacement must be selected explicitly by a new inputs.json (new bundle id). "
    "Newer same-region records that do not name the selected record are listed as "
    "informational 'unselected_same_region' notes, never silently preferred."
)

def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_file(path: Path) -> str:
    return sha256_bytes(path.read_bytes())


def logs_tree_digest(root: Path, logs_dir: Path) -> str | None:
    """Digest over (relative path, sha256) of every regular file under logs_dir."""
    if not logs_dir.is_dir():
        return None
    lines = []
    for p in sorted(q for q in logs_dir.rglob("*") if q.is_file() and ".work" not in q.parts):
        lines.append(f"{p.relative_to(root).as_posix()} {sha256_file(p)}\n")
    return sha256_bytes("".join(lines).encode())


parse_scalar = numfmt.parse_scalar


def supply_volts(token: str) -> float:
    m = re.fullmatch(r"bl(\d)p(\d\d)v", token)
    if not m:
        raise ValueError(f"unrecognized supply token {token!r}")
    return float(f"{m.group(1)}.{m.group(2)}")


def read_field(record_text: str, label: str):
    m = re.search(rf"^- \*\*{re.escape(label)}\*\*:\s*(.*)$", record_text, re.MULTILINE)
    return m.group(1).strip() if m else None


def canonical(obj) -> str:
    return json.dumps(obj, indent=2, sort_keys=True, ensure_ascii=True) + "\n"


# ---------------------------------------------------------------------------
# Record loading
# ---------------------------------------------------------------------------


def superseders(root: Path, records_dir: str) -> dict[str, list[str]]:
    """Map record-id -> committed records whose Supersedes field names it."""
    out: dict[str, list[str]] = {}
    d = root / records_dir
    if not d.is_dir():
        return out
    for p in sorted(d.glob("*.md")):
        text = p.read_text()
        sup = read_field(text, "Supersedes") or ""
        for rid in re.findall(r"\d{8}-\d{6}-[0-9a-f]+", sup):
            out.setdefault(rid, []).append(p.stem)
    return out


KLT_RECORD_ID = r"\d{8}-\d{6}-[0-9a-f]+-c\d+(?:-cv)?"


def klt_superseders(root: Path, records_dir: str) -> dict[str, list[str]]:
    """Map klt record-id (``<run-id>-c<N>`` access, ``<run-id>-c<N>-cv`` capacitor)
    -> committed klt records whose Supersedes field names it."""
    out: dict[str, list[str]] = {}
    d = root / records_dir
    if not d.is_dir():
        return out
    for p in sorted(d.glob("2*-c*.md")):
        text = p.read_text()
        sup = read_field(text, "Supersedes") or ""
        for rid in re.findall(KLT_RECORD_ID, sup):
            out.setdefault(rid, []).append(p.stem)
    return out


def expected_corners(grid: dict):
    access = [
        (p, t, s)
        for p in grid["access_process"]
        for t in grid["temps_c"]
        for s in grid["access_supply"]
    ]
    cap = [(p, t) for p in grid["moscap_process"] for t in grid["temps_c"]]
    return access, cap


def _record_incompatibility(text: str, rid: str, sel: dict, manifest: dict):
    """None when a record file is compatible with the selection, else the detail why not."""
    pdk = re.search(r"open_pdks `([0-9a-f]+)`", text)
    pdk_rev = pdk.group(1) if pdk else None
    if pdk_rev != manifest["pdk_revision"]:
        return f"PDK revision {pdk_rev} != pinned {manifest['pdk_revision']}"
    if read_field(text, "Record ID") != rid:
        return "record file's Record ID field does not match its filename"
    claim = read_field(text, "Claim") or ""
    if f"Region {sel['region']} / Candidate {sel['candidate']}" not in claim:
        return "record's Claim does not name the selected region/candidate"
    return None


def klt_report_path(run_dir: str, cand: int, sub_id: str, req: str) -> str:
    return f"{run_dir}/c{cand}_{sub_id}/{req}/report.json"


def _report_incompatibility(rep: dict, design: str | None, design_sha: str | None, manifest: dict):
    """(status, detail) when a klt run report cannot be consumed, else None."""
    version = ((rep.get("provenance") or {}).get("pdk") or {}).get("version") or ""
    pdk = re.search(r"open_pdks ([0-9a-f]+)", version)
    pdk_rev = pdk.group(1) if pdk else None
    if pdk_rev != manifest["pdk_revision"]:
        return "incompatible", f"report PDK revision {pdk_rev} != pinned {manifest['pdk_revision']}"
    env = rep.get("environment") or {}
    stamp = (((env.get("remote") or {}).get("worker_environment") or {}).get("pdk") or {}).get("stamp_text") or ""
    m = re.search(r"open_pdks ([0-9a-f]+)", stamp)
    if m and m.group(1) != manifest["pdk_revision"]:
        return "incompatible", f"executed worker PDK stamp {m.group(1)} != pinned {manifest['pdk_revision']}"
    if design and design_sha is not None:
        closure = {e.get("path"): e.get("sha256") for e in env.get("netlist_closure") or []}
        if closure.get(design) != design_sha:
            return "stale", f"report's netlist_closure sha256 for {design} no longer matches the current file"
    if not isinstance(rep, dict) or "corners" not in rep or rep.get("errored"):
        return "failed", "klt run report carries no corner results or is errored"
    return None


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
    region = {
        "region": sel["region"],
        "candidate": cand,
        "record_id": rid,
        "input_type": KLT_INPUT,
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
    for bench in KLT_BENCHES:
        b = sel[bench]
        bpath = f"{exp_dir}/records/{b['record_id']}.md"
        if not (root / bpath).is_file():
            return reject("missing", f"{bench} record file {bpath} not found")
        got = sha256_file(root / bpath)
        if got != b.get("record_sha256"):
            return reject("hash_mismatch", f"pinned hash differs for the {bench} record_sha256 "
                        "(committed evidence changed after selection; values excluded)")
        text = (root / bpath).read_text()
        why = _record_incompatibility(text, b["record_id"], sel, manifest)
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
    design_sha = None
    dp = None
    if design:
        dp = root / design
        if not dp.is_file():
            return reject("stale", f"current design netlist {design} not found")
        design_sha = sha256_file(dp)

    # --- every selected run report: presence, pin, PDK / netlist-closure compatibility
    reports: dict = {bench: {} for bench in KLT_BENCHES}
    report_pins: dict = {bench: {} for bench in KLT_BENCHES}
    for bench in KLT_BENCHES:
        b = sel[bench]
        for sub_id, reqs in b["reports"].items():
            for req, pin in reqs.items():
                rel = klt_report_path(b["run_dir"], cand, sub_id, req)
                if not (root / rel).is_file():
                    return reject("missing", f"klt run report {rel} not found")
                got = sha256_file(root / rel)
                if got != pin:
                    return reject("hash_mismatch", f"pinned hash differs for klt run report {rel} "
                                "(committed evidence changed after selection; values excluded)")
                rep = json.loads((root / rel).read_text())
                bad = _report_incompatibility(rep, design, design_sha, manifest)
                if bad:
                    return reject(bad[0], f"{rel}: {bad[1]}")
                reports[bench].setdefault(sub_id, {})[req] = rep
                report_pins[bench].setdefault(sub_id, {})[req] = got

    run_provenance: dict = {bench: {} for bench in KLT_BENCHES}
    for bench in KLT_BENCHES:
        for sub_id, reqs in reports[bench].items():
            for req, rep in reqs.items():
                env = rep.get("environment") or {}
                remote = env.get("remote") or {}
                run_provenance[bench].setdefault(sub_id, {})[req] = {
                    "path": klt_report_path(sel[bench]["run_dir"], cand, sub_id, req),
                    "backend": (env.get("backend") or {}).get("resolved"),
                    "job_id": remote.get("job_id"),
                    "runner_klt_version": remote.get("runner_klt_version"),
                    "client_klt_version": remote.get("client_klt_version"),
                    "engine_version": env.get("engine_version"),
                }
    region["provenance"] = {
        "pins": {"record_sha256": record_pins, "reports": report_pins},
        "pdk_revision": manifest["pdk_revision"],
        "netlist_provenance": read_field(texts["access"], "Netlist provenance"),
        "timestamp_author": {b: read_field(t, "Timestamp / author") for b, t in texts.items()},
        "supersedes": {b: read_field(t, "Supersedes") for b, t in texts.items()},
        "design_netlist": design,
        "design_netlist_sha256": design_sha,
        "run_reports": run_provenance,
    }

    # --- geometry from the design netlist the reports' closure pinned
    keys = ("wcap", "lcap", "wacc", "lacc")
    d = numfmt.parse_defaults(dp.read_text(), raw=True) if dp is not None else {}
    region["netlist_defaults"] = {k: d[k] for k in keys} if set(keys) <= d.keys() else None
    region["geometry_note"] = (
        "Levels 'min' and '2x' are the committed netlist's subcircuit-parameter defaults "
        "and a x2 width; they are placeholders, NOT the ratified split-axis levels."
    )

    stim = manifest["stimulus"][str(cand)]
    access_expected, cap_expected = expected_corners(grid)
    failed_total = 0
    for sizing in grid["sizing_levels"]:
        for geometry in grid["geometry_levels"]:
            sub_id = f"access-{sizing}_cap-{geometry}"
            sub = {
                "access_sizing": sizing,
                "cap_geometry": geometry,
                "width_multipliers": {"access_wacc_x": 1 if sizing == "min" else 2,
                                      "cap_wcap_x": 1 if geometry == "min" else 2},
                "access_corners": {},
                "cap_corners": {},
            }
            for proc, temp, sup in access_expected:
                cid = f"{proc}_{temp}c_{sup}"
                entry = _klt_access_corner(reports["access"].get(sub_id, {}), proc, temp, supply_volts(sup), stim,
                                           sel["access"]["run_dir"], cand, sub_id)
                if entry["status"] != "ok":
                    failed_total += 1
                    disc.append({"kind": "failed_corner" if entry["status"] == "failed" else "missing_corner",
                                 "region": sel["region"], "record_id": rid,
                                 "detail": f"{sub_id}/{cid}: {entry['status']}" + (
                                     f" ({entry['detail']})" if entry.get("detail") else ""),
                                 "locator": entry["locator"]})
                entry.update({"process": proc, "temp_c": temp, "supply": sup, "vread_v": supply_volts(sup)})
                sub["access_corners"][cid] = entry
            for proc, temp in cap_expected:
                cid = f"{proc}_{temp}c_nosupply"
                entry = _klt_cap_corner(reports["capacitor"].get(sub_id, {}), proc, temp, stim,
                                        sel["capacitor"]["run_dir"], cand, sub_id)
                if entry["status"] != "ok":
                    failed_total += 1
                    disc.append({"kind": "failed_corner" if entry["status"] == "failed" else "missing_corner",
                                 "region": sel["region"], "record_id": rid,
                                 "detail": f"{sub_id}/{cid}: {entry['status']}" + (
                                     f" ({entry['detail']})" if entry.get("detail") else ""),
                                 "locator": entry["locator"]})
                entry.update({"process": proc, "temp_c": temp})
                sub["cap_corners"][cid] = entry
            sub["worst_case"] = _worst_case(sub, grid)
            region["sub_configs"][sub_id] = sub
    if failed_total:
        region["record_status"] = "failed"

    _klt_cross_check(region, texts["access"], grid, disc, sel)
    return region, disc


def _klt_access_corner(reps: dict, proc: str, temp: int, vread: float, stim: dict,
                       run_dir: str, cand: int, sub_id: str) -> dict:
    """One access corner off the ``ioff`` / ``ron`` reports, decoded by klt/model.py's
    ``ioff_points`` / ``ron_points`` (which walk ``report["corners"]`` in order, so each
    point zips with its corner for the ``corner_id`` locator)."""
    rel = {req: klt_report_path(run_dir, cand, sub_id, req) for req in KLT_REQS["access"]}
    ioff_rep, ron_rep = reps.get("ioff"), reps.get("ron")
    ioffs = {}
    if ioff_rep is not None:
        for c, p in zip(ioff_rep["corners"], KLT.ioff_points(ioff_rep)):
            ioffs[(p["process"], p["temp"], round(p["vread"], 6), round(p["voff"], 6))] = (c["corner_id"], p)
    rons = {}
    if ron_rep is not None:
        for c, p in zip(ron_rep["corners"], KLT.ron_points(ron_rep)):
            rons[(p["process"], p["temp"], round(p["vread"], 6))] = (c["corner_id"], p)
    kread = round(vread, 6)
    hits = [(b, ioffs.get((proc, temp, kread, round(b, 6)))) for b in stim["off_gate_bias_v"]]
    ron = rons.get((proc, temp, kread))
    found = [h for _, h in hits] + [ron]
    if all(h is None for h in found):
        return {"status": "missing", "locator": rel,
                "klt_status": {"ioff": None if ioff_rep is None else "corner_absent",
                               "ron": None if ron_rep is None else "corner_absent"}}
    problems = []
    if ioff_rep is None:
        problems.append("ioff report not selected")
    if ron_rep is None:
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


def _klt_cap_corner(reps: dict, proc: str, temp: int, stim: dict,
                    run_dir: str, cand: int, sub_id: str) -> dict:
    """One capacitor corner off the ``ilk`` / ``cval`` reports (klt/model.py's
    ``cv_leak_points`` / ``cv_cap_points``); the bias is -V(PL), the bench's sign convention."""
    rel = {req: klt_report_path(run_dir, cand, sub_id, req) for req in KLT_REQS["capacitor"]}
    ilk_rep, cval_rep = reps.get("ilk"), reps.get("cval")
    leaks, caps = {}, {}
    if ilk_rep is not None:
        for c, p in zip(ilk_rep["corners"], KLT.cv_leak_points(ilk_rep)):
            leaks[(p["process"], p["temp"], round(p["bias"], 6))] = (c["corner_id"], p)
    if cval_rep is not None:
        for c, p in zip(cval_rep["corners"], KLT.cv_cap_points(cval_rep)):
            caps[(p["process"], p["temp"], round(p["bias"], 6))] = (c["corner_id"], p)
    hits = [(b, leaks.get((proc, temp, round(b, 6))), caps.get((proc, temp, round(b, 6))))
            for b in stim["cv_bias_v"]]
    found = [x for _, l, c in hits for x in (l, c)]
    if all(h is None for h in found):
        return {"status": "missing", "locator": rel,
                "klt_status": {"ilk": None if ilk_rep is None else "corner_absent",
                               "cval": None if cval_rep is None else "corner_absent"}}
    problems = []
    if ilk_rep is None:
        problems.append("ilk report not selected")
    if cval_rep is None:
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
            m = re.search(pattern, block)
            if m is None or got is None:
                res[name] = "not_checkable"
                continue
            want = float(m.group(1))
            ok = abs(got - want) <= 6e-5 * abs(want)  # record prints 4 significant digits
            res[name] = "consistent" if ok else "inconsistent"
            if not ok:
                disc.append({"kind": "inconsistent_record_headline", "region": sel["region"],
                             "record_id": region["record_id"],
                             "detail": f"{sub_id} {name}: recomputed {got:.4e} vs record text {want:.4e}"})
        checks[sub_id] = res
    region["record_headline_cross_check"] = {
        "corners": {"fast_hot": fh, "slow_cold": sc},
        "note": "the klt access record's per-sub-configuration fast/hot |I_off| and slow/cold R_on "
                "lines, recomputed from the same run reports; a consistency check on the record "
                "text only, not a reported pooled value",
        "result": checks,
    }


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
        "input_type": LEGACY_INPUT,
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
    digest = logs_tree_digest(root, root / logs_path)
    if digest is None:
        return reject("missing", f"raw log directory {logs_path} not found")
    got = {
        "record_sha256": sha256_file(root / rec_path),
        "snapshot_sha256": sha256_file(root / snap_path),
        "logs_tree_sha256": digest,
    }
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
    if design:
        dp = root / design
        if not dp.is_file():
            return reject("stale", f"current design netlist {design} not found")
        if sha256_file(dp) != got["snapshot_sha256"]:
            return reject("stale", f"netlist snapshot no longer matches current {design}")
        region["provenance"]["design_netlist"] = design

    # --- compatibility
    text = (root / rec_path).read_text()
    pdk = re.search(r"open_pdks `([0-9a-f]+)`", text)
    pdk_rev = pdk.group(1) if pdk else None
    if pdk_rev != manifest["pdk_revision"]:
        return reject("incompatible", f"PDK revision {pdk_rev} != pinned {manifest['pdk_revision']}")
    if read_field(text, "Record ID") != rid:
        return reject("incompatible", "record file's Record ID field does not match its filename")
    claim = read_field(text, "Claim") or ""
    if f"Region {sel['region']} / Candidate {sel['candidate']}" not in claim:
        return reject("incompatible", "record's Claim does not name the selected region/candidate")
    region["provenance"].update({
        "pdk_revision": pdk_rev,
        "netlist_provenance": read_field(text, "Netlist provenance"),
        "timestamp_author": read_field(text, "Timestamp / author"),
        "supersedes": read_field(text, "Supersedes"),
    })
    if "dirty tree" in (region["provenance"]["netlist_provenance"] or ""):
        disc.append({"kind": "provenance_caveat", "region": sel["region"], "record_id": rid,
                     "detail": "record states the working tree was dirty at run time; the "
                               "netlist snapshot is the frozen DUT actually simulated"})
    for other in sel.get("unselected_same_region", []):
        disc.append({"kind": "unselected_same_region", "region": sel["region"],
                     "record_id": rid, "detail": f"committed record {other} covers the same "
                     "region and was not selected"})

    # --- geometry from the frozen snapshot
    snap = (root / snap_path).read_text()
    keys = ("wcap", "lcap", "wacc", "lacc")
    d = numfmt.parse_defaults(snap, raw=True)
    geom_defaults = {k: d[k] for k in keys} if set(keys) <= d.keys() else None
    region["geometry_note"] = (
        "Levels 'min' and '2x' are the committed netlist's subcircuit-parameter defaults "
        "and a x2 width; they are placeholders, NOT the ratified split-axis levels."
    )
    region["netlist_defaults"] = geom_defaults

    stim = manifest["stimulus"][str(sel["candidate"])]
    access_expected, cap_expected = expected_corners(grid)
    failed_total = 0
    for sizing in grid["sizing_levels"]:
        for geometry in grid["geometry_levels"]:
            sub_id = f"access-{sizing}_cap-{geometry}"
            sub = {
                "access_sizing": sizing,
                "cap_geometry": geometry,
                "width_multipliers": {"access_wacc_x": 1 if sizing == "min" else 2,
                                      "cap_wcap_x": 1 if geometry == "min" else 2},
                "access_corners": {},
                "cap_corners": {},
            }
            for proc, temp, sup in access_expected:
                cid = f"{proc}_{temp}c_{sup}"
                rel = f"{logs_path}/{sub_id}/{cid}.log"
                entry = _parse_access(root, rel, stim)
                if entry["status"] != "ok":
                    failed_total += 1
                    disc.append({"kind": "failed_corner" if entry["status"] == "failed" else "missing_corner",
                                 "region": sel["region"], "record_id": rid,
                                 "detail": f"{sub_id}/{cid}: {entry['status']}", "locator": rel})
                entry.update({"process": proc, "temp_c": temp, "supply": sup, "vread_v": supply_volts(sup)})
                sub["access_corners"][cid] = entry
            for proc, temp in cap_expected:
                cid = f"{proc}_{temp}c_nosupply"
                rel = f"{logs_path}/{sub_id}/{cid}.log"
                entry = _parse_cap(root, rel, stim)
                if entry["status"] != "ok":
                    failed_total += 1
                    disc.append({"kind": "failed_corner" if entry["status"] == "failed" else "missing_corner",
                                 "region": sel["region"], "record_id": rid,
                                 "detail": f"{sub_id}/{cid}: {entry['status']}", "locator": rel})
                entry.update({"process": proc, "temp_c": temp})
                sub["cap_corners"][cid] = entry
            sub["worst_case"] = _worst_case(sub, grid)
            region["sub_configs"][sub_id] = sub
    if failed_total:
        region["record_status"] = "failed"

    _cross_check(region, text, grid, disc, sel)
    return region, disc


def _parse_access(root: Path, rel: str, stim: dict) -> dict:
    p = root / rel
    if not p.is_file():
        return {"status": "missing", "locator": rel}
    text = p.read_text()
    vals = {}
    for key in ("ioff_lo", "ioff_mid", "ioff_hi", "ron"):
        vals[key] = parse_scalar(text, key)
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
    ilk = [parse_scalar(text, f"ilk_{i}") for i in range(1, 6)]
    cval = [parse_scalar(text, f"cval_{i}") for i in range(1, 6)]
    if any(v is None for v in ilk + cval):
        return {"status": "failed", "locator": rel}
    return {
        "status": "ok", "locator": rel,
        "capacitance_f": {f"{b:+g}V": {"value": cval[i], "source": f"{rel}#cval_{i+1}"}
                          for i, b in enumerate(stim["cv_bias_v"])},
        "leakage_a": {f"{b:+g}V": {"value": ilk[i], "source": f"{rel}#ilk_{i+1}"}
                      for i, b in enumerate(stim["cv_bias_v"])},
    }


def _worst_case(sub: dict, grid: dict) -> dict:
    """Worst case WITHIN one sub-configuration, with locator. Never across sub-configs."""
    best_i = best_r = None
    for cid, e in sub["access_corners"].items():
        if e["status"] != "ok":
            continue
        for bias, v in e["ioff_a"].items():
            if best_i is None or v["value"] > best_i["value"]:
                best_i = {"value": v["value"], "corner": cid, "gate_bias": bias, "source": v["source"]}
        r = e["ron_ohm"]
        if best_r is None or r["value"] > best_r["value"]:
            best_r = {"value": r["value"], "corner": cid, "source": r["source"]}
    return {"max_ioff_a_any_corner": best_i, "max_ron_ohm_any_corner": best_r}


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
        if m is None or got is None:
            checks[name] = "not_checkable"
            continue
        want = float(m.group(1))
        ok = abs(got - want) <= 5e-5 * abs(want)  # record prints 5 significant digits
        checks[name] = "consistent" if ok else "inconsistent"
        if not ok:
            disc.append({"kind": "inconsistent_record_headline", "region": sel["region"],
                         "record_id": region["record_id"],
                         "detail": f"{name}: recomputed {got:.4e} vs record text {want:.4e}"})
    region["record_headline_cross_check"] = {
        "corners": {"fast_hot": fh, "slow_cold": sc},
        "note": "record headlines take a worst case across the four sub-configurations; "
                "this is only a consistency check on the raw logs, not a reported pooled value",
        "result": checks,
    }


# ---------------------------------------------------------------------------
# Report assembly
# ---------------------------------------------------------------------------


def build(root: Path, manifest_path: Path) -> tuple[dict, str, str]:
    raw = manifest_path.read_bytes()
    manifest = json.loads(raw)
    if manifest.get("generator_version") != GENERATOR_VERSION:
        raise SystemExit(f"inputs.json generator_version {manifest.get('generator_version')} "
                         f"!= generator {GENERATOR_VERSION}")
    manifest_sha = sha256_bytes(raw)
    bundle_id = manifest_sha[:12]
    records_dir = f"{manifest['experiment_dir']}/records"
    legacy_sup = superseders(root, records_dir)
    klt_sup = klt_superseders(root, records_dir)
    regions, disclosures = [], []
    for sel in manifest["records"]:
        kind = sel.get("input_type", LEGACY_INPUT)
        if kind not in INPUT_TYPES:
            raise SystemExit(f"inputs.json: unknown input_type {kind!r} on record {sel.get('record_id')!r}")
        r, d = (load_record(root, manifest, sel, legacy_sup) if kind == LEGACY_INPUT
                else load_klt_record(root, manifest, sel, klt_sup))
        regions.append(r)
        disclosures.extend(d)
    blocking = [d for d in disclosures if d["kind"] not in ("provenance_caveat", "unselected_same_region")]
    required = set(manifest["required_regions"])
    present_ok = {r["region"] for r in regions if r["record_status"] == "ok"}
    for missing in sorted(required - {r["region"] for r in regions}):
        blocking.append({"kind": "missing_region", "region": missing, "detail": "no input selected"})
        disclosures.append(blocking[-1])
    if required - present_ok:
        pass  # already covered by per-record disclosures
    status = "complete" if not blocking and not UNMEASURED and required <= present_ok else "incomplete"
    report = {
        "schema_version": 1,
        "generator_version": GENERATOR_VERSION,
        "bundle_id": bundle_id,
        "inputs_manifest": {"path": manifest_path.relative_to(root).as_posix(), "sha256": manifest_sha},
        "scope": SCOPE_STATEMENT,
        "status": status,
        "status_reason": (
            "unmeasured quantities remain" if UNMEASURED else "") + (
            "; " if UNMEASURED and blocking else "") + (
            f"{len(blocking)} blocking input disclosure(s)" if blocking else ""),
        "unmeasured": UNMEASURED,
        "item_8_contract": {
            "met": False,
            "reason": "T1 item 8 asks for one aggregated artifact of per-spec-row performance "
                      "across conditions; this report covers device characterization only and "
                      "lists programming yield, full sense margin and retention as unmeasured, "
                      "and has no digital-partition (Fmax/area/power) content",
        },
        "policies": {"input_selection": SELECTION_POLICY, "supersession": SUPERSESSION_POLICY},
        "grid": manifest["grid"],
        "stimulus": manifest["stimulus"],
        "stimulus_note": manifest.get("stimulus_note"),
        "measurement_notes": manifest["measurement_notes"],
        "disclosures": disclosures,
        "regions": regions,
    }
    return report, render_md(report), bundle_id


def _e(x: float) -> str:
    return f"{x:.4e}"


def render_md(rep: dict) -> str:
    L = []
    a = L.append
    a(f"# Device characterization report (bundle {rep['bundle_id']})\n")
    a(f"**Status: {rep['status'].upper()}** ({rep['status_reason']})\n")
    a(f"**Scope.** {rep['scope']}\n")
    a("**Item 8 contract: NOT met.** " + rep["item_8_contract"]["reason"] + ".\n")
    a("Generated by `sim/characterization-report/build_report.py` from "
      f"`{rep['inputs_manifest']['path']}` (sha256 `{rep['inputs_manifest']['sha256']}`). "
      "No simulation was run; every value below is read from a committed raw log or klt run "
      "report and carries its locator in `report.json`. Populations are never pooled: each row "
      "is one region x sub-configuration x corner.\n")
    a("## Unmeasured\n")
    a("| Quantity | Status | Reason |\n|---|---|---|")
    for u in rep["unmeasured"]:
        a(f"| {u['quantity']} | {u['status']} | {u['reason']} |")
    a("")
    a("## Measurement notes\n")
    for n in rep["measurement_notes"]:
        a(f"- {n}")
    a("")
    a("## Input policies\n")
    a(f"- **Selection.** {rep['policies']['input_selection']}")
    a(f"- **Supersession.** {rep['policies']['supersession']}\n")
    a("## Disclosures\n")
    if not rep["disclosures"]:
        a("(none)\n")
    else:
        a("| Kind | Region | Record | Detail |\n|---|---|---|---|")
        for d in rep["disclosures"]:
            a(f"| {d['kind']} | {d.get('region', '')} | {d.get('record_id', '')} | {d['detail']} |")
        a("")
    def _prov(value, label: str) -> str:
        """A scalar provenance field as-is; a per-bench dict as `access ...; capacitor ...`."""
        if isinstance(value, dict):
            return "; ".join(f"{b} {label}: {v}" for b, v in value.items())
        return f"{label}: {value}"

    for r in rep["regions"]:
        a(f"## Region {r['region']} / Candidate {r['candidate']} (record {r['record_id']}, "
          f"record status: {r['record_status']})\n")
        if not r["sub_configs"]:
            a("No values reported: input excluded (see Disclosures).\n")
            continue
        p = r["provenance"]
        a(f"Provenance: PDK open_pdks `{p.get('pdk_revision')}`; netlist: {p.get('netlist_provenance')}; "
          f"{_prov(p.get('timestamp_author'), 'run')}; {_prov(p.get('supersedes'), 'supersedes')}.  ")
        if r.get("input_type") == KLT_INPUT:
            inp = r["inputs"]
            a(f"Input type `klt_run_report`: access record `{inp['access']['record']}` (run "
              f"`{inp['access']['run_dir']}/`), capacitor record `{inp['capacitor']['record']}` (run "
              f"`{inp['capacitor']['run_dir']}/`); every run report is pinned and its batch job id is in "
              "`report.json` under `provenance.run_reports`.\n")
        else:
            a(f"Record `{r['inputs']['record']}`, snapshot `{r['inputs']['netlist_snapshot']}`, "
              f"logs `{r['inputs']['logs']}/`.\n")
        d = r["netlist_defaults"] or {}
        a(f"### Geometry and access sizing (netlist defaults: {d})\n")
        a(r["geometry_note"] + "\n")
        a("| Sub-configuration | Access W x | Cap W x | Worst I_off any corner (A) | at corner / gate bias | Worst R_on any corner (ohm) | at corner |")
        a("|---|---|---|---|---|---|---|")
        for sid, s in r["sub_configs"].items():
            w = s["worst_case"]
            wi, wr = w["max_ioff_a_any_corner"], w["max_ron_ohm_any_corner"]
            a(f"| {sid} | {s['width_multipliers']['access_wacc_x']} | {s['width_multipliers']['cap_wcap_x']} | "
              f"{_e(wi['value']) if wi else 'n/a'} | {wi['corner'] + ' / ' + wi['gate_bias'] if wi else ''} | "
              f"{_e(wr['value']) if wr else 'n/a'} | {wr['corner'] if wr else ''} |")
        a("")
        a("### PVT: access device (worst over the supply axis within each process/temperature row)\n")
        a("Source locators for every value are in `report.json`; the row's extreme is at the named supply.\n")
        a("| Sub-configuration | Process | Temp (C) | max I_off (A) | at supply | max R_on (ohm) | at supply | Status |")
        a("|---|---|---|---|---|---|---|---|")
        for sid, s in r["sub_configs"].items():
            groups: dict = {}
            for cid, e in s["access_corners"].items():
                groups.setdefault((e["process"], e["temp_c"]), []).append((cid, e))
            for (proc, temp), items in groups.items():
                oks = [(c, e) for c, e in items if e["status"] == "ok"]
                bad = [c for c, e in items if e["status"] != "ok"]
                if oks:
                    ci, ei = max(oks, key=lambda t: max(v["value"] for v in t[1]["ioff_a"].values()))
                    cr, er = max(oks, key=lambda t: t[1]["ron_ohm"]["value"])
                    ivals = max(v["value"] for v in ei["ioff_a"].values())
                    a(f"| {sid} | {proc} | {temp} | {_e(ivals)} | {ei['supply']} | "
                      f"{_e(er['ron_ohm']['value'])} | {er['supply']} | "
                      f"{'ok' if not bad else 'INCOMPLETE: ' + ', '.join(bad)} |")
                else:
                    a(f"| {sid} | {proc} | {temp} | n/a | | n/a | | MISSING/FAILED: {', '.join(bad)} |")
        a("")
        a("### PVT: pre-breakdown capacitor (per moscap corner)\n")
        a("Leakage is the stock-model result (no DC branch exists in the stock cap model); "
          "it is not a measurement of oxide leakage.\n")
        a("| Sub-configuration | Corner | C at -V_rated (F) | C at 0 V (F) | C at +V_rated (F) | max abs leakage (A) | Status |")
        a("|---|---|---|---|---|---|---|")
        for sid, s in r["sub_configs"].items():
            for cid, e in s["cap_corners"].items():
                if e["status"] != "ok":
                    a(f"| {sid} | {cid} | n/a | n/a | n/a | n/a | {e['status'].upper()} |")
                    continue
                keys = list(e["capacitance_f"])
                a(f"| {sid} | {cid} | {_e(e['capacitance_f'][keys[0]]['value'])} | "
                  f"{_e(e['capacitance_f'][keys[2]]['value'])} | {_e(e['capacitance_f'][keys[4]]['value'])} | "
                  f"{_e(max(abs(v['value']) for v in e['leakage_a'].values()))} | ok |")
        a("")
    return "\n".join(L) + "\n"


def envelope_for(report: dict) -> dict:
    """Generic item-8 envelope. Refuses unless the report is complete."""
    if report["status"] != "complete" or not report["item_8_contract"]["met"]:
        raise SystemExit("refusing to emit an item-8 envelope: report status is "
                         f"{report['status']!r} and its item-8 contract is not met")
    return {"schema_version": 1, "kind": "generic", "status": "pass",
            "summary": f"characterization bundle {report['bundle_id']}",
            "source": f"sim/characterization-report/bundles/{report['bundle_id']}/report.json"}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--root", type=Path, default=DEFAULT_ROOT, help="repository root")
    ap.add_argument("--inputs", type=Path, default=None, help="inputs manifest (default: <this dir>/inputs.json)")
    ap.add_argument("--check", action="store_true", help="verify the committed bundle reproduces byte-for-byte")
    ap.add_argument("--print-pins", action="store_true", help="print current hashes for each selected record")
    ap.add_argument("--emit-envelope", action="store_true", help="print the generic item-8 envelope (refused unless complete)")
    args = ap.parse_args(argv)
    root = args.root.resolve()
    inputs = (args.inputs or (root / "sim/characterization-report/inputs.json")).resolve()

    if args.print_pins:
        manifest = json.loads(inputs.read_text())
        ed = manifest["experiment_dir"]
        for sel in manifest["records"]:
            rid = sel["record_id"]
            if sel.get("input_type", LEGACY_INPUT) == KLT_INPUT:
                out = {"record_id": rid, "input_type": KLT_INPUT}
                for bench in KLT_BENCHES:
                    b = sel[bench]
                    out[bench] = {
                        "record_id": b["record_id"],
                        "record_sha256": sha256_file(root / ed / "records" / f"{b['record_id']}.md"),
                        "run_dir": b["run_dir"],
                        "reports": {sub: {req: sha256_file(root / klt_report_path(b["run_dir"], sel["candidate"], sub, req))
                                          for req in reqs}
                                    for sub, reqs in b["reports"].items()},
                    }
                print(json.dumps(out, indent=2))
                continue
            print(json.dumps({
                "record_id": rid,
                "input_type": LEGACY_INPUT,
                "record_sha256": sha256_file(root / ed / "records" / f"{rid}.md"),
                "snapshot_sha256": sha256_file(root / ed / "netlist-snapshots" / f"{rid}.spice"),
                "logs_tree_sha256": logs_tree_digest(root, root / ed / "corners" / rid),
            }, indent=2))
        return 0

    report, md, bundle_id = build(root, inputs)
    rj = canonical(report)
    out = inputs.parent / "bundles" / bundle_id
    if args.emit_envelope:
        print(canonical(envelope_for(report)), end="")
        return 0
    if args.check:
        for name, want in (("report.json", rj), ("report.md", md)):
            f = out / name
            if not f.is_file():
                print(f"check: {f} missing", file=sys.stderr)
                return 1
            if f.read_text() != want:
                print(f"check: {f} differs from regenerated output", file=sys.stderr)
                return 1
        print(f"check: bundle {bundle_id} reproduces byte-for-byte (status {report['status']})")
        return 0
    out.mkdir(parents=True, exist_ok=True)
    for name, want in (("report.json", rj), ("report.md", md)):
        f = out / name
        if f.exists() and f.read_text() != want:
            print(f"refusing to overwrite {f}: bundles are append-only; change inputs.json "
                  "(new bundle id) to mint a new bundle", file=sys.stderr)
            return 2
        f.write_text(want)
    print(f"bundle {bundle_id}: status {report['status']} -> {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
