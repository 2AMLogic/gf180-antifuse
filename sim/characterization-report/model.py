#!/usr/bin/env python3
"""sim/characterization-report model.py -- schema, policies and the shared record checks.

What both evidence loaders and the renderer agree on, with no sibling imports: the
constants every bundle carries (generator version, input types, scope statement,
unmeasured quantities, input and supersession policies), the hashing and record-text
helpers, the sha256 ``record_pins`` block of a selection, the ``Supersedes`` scanner,
the record / run-report compatibility and design-netlist staleness checks, the grid
reduction both loaders share (``_populate_sub_configs``, ``_worst_case``) and the
record-headline verdict both cross-checks share (``_headline_verdict``). loaders.py and
render.py import this module one-way; build_report.py is the CLI facade over the three.

Stdlib plus sim/harness only.
"""

from __future__ import annotations

import hashlib
import json
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
SIM_DIR = HERE.parent

sys.path.insert(0, str(SIM_DIR))
from harness import corners as C  # noqa: E402
from harness import numfmt  # noqa: E402

corner_id = C.corner_id

GENERATOR_VERSION = 2

LEGACY_INPUT = "legacy_log"
KLT_INPUT = "klt_run_report"
INPUT_TYPES = (LEGACY_INPUT, KLT_INPUT)
#: The bench names a klt_run_report selection carries (each a record id, run dir and pinned reports).
KLT_BENCHES = ("access", "capacitor")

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

#: Record ids as the ``Supersedes`` field names them: legacy ``<YYYYMMDD>-<HHMMSS>-<sha>``,
#: klt ``<run-id>-c<N>`` (access) or ``<run-id>-c<N>-cv`` (capacitor).
LEGACY_RECORD_ID = r"\d{8}-\d{6}-[0-9a-f]+"
KLT_RECORD_ID = r"\d{8}-\d{6}-[0-9a-f]+-c\d+(?:-cv)?"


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
# Selection pins, supersession and compatibility
# ---------------------------------------------------------------------------


def record_pins(root: Path, exp_dir: str, sel: dict) -> dict:
    """A selection's committed evidence hashed as of now, in the shape of its inputs.json
    block: a legacy_log record's ``record_sha256`` / ``snapshot_sha256`` / ``logs_tree_sha256``;
    a klt_run_report record's ``access`` and ``capacitor`` blocks, each its record file's
    sha256, run directory and the sha256 of every selected run report. This is what
    ``--print-pins`` prints for a selection and what its pins are compared against."""
    if sel.get("input_type", LEGACY_INPUT) != KLT_INPUT:
        rid = sel["record_id"]
        return {
            "record_sha256": sha256_file(root / exp_dir / "records" / f"{rid}.md"),
            "snapshot_sha256": sha256_file(root / exp_dir / "netlist-snapshots" / f"{rid}.spice"),
            "logs_tree_sha256": logs_tree_digest(root, root / exp_dir / "corners" / rid),
        }
    out = {}
    for bench in KLT_BENCHES:
        b = sel[bench]
        out[bench] = {
            "record_id": b["record_id"],
            "record_sha256": sha256_file(root / exp_dir / "records" / f"{b['record_id']}.md"),
            "run_dir": b["run_dir"],
            "reports": {sub: {req: sha256_file(root / klt_report_path(b["run_dir"], sel["candidate"], sub, req))
                              for req in reqs}
                        for sub, reqs in b["reports"].items()},
        }
    return out


def _superseders(root: Path, records_dir: str, glob_pat: str, id_pattern: str) -> dict[str, list[str]]:
    """Map record-id -> committed record stems (files matching ``glob_pat`` under
    ``records_dir``) whose ``Supersedes`` field names it, over ids matching ``id_pattern``."""
    out: dict[str, list[str]] = {}
    d = root / records_dir
    if not d.is_dir():
        return out
    for p in sorted(d.glob(glob_pat)):
        sup = read_field(p.read_text(), "Supersedes") or ""
        for rid in re.findall(id_pattern, sup):
            out.setdefault(rid, []).append(p.stem)
    return out


def superseders(root: Path, records_dir: str) -> dict[str, list[str]]:
    """Map record-id -> committed records whose Supersedes field names it."""
    return _superseders(root, records_dir, "*.md", LEGACY_RECORD_ID)


def klt_superseders(root: Path, records_dir: str) -> dict[str, list[str]]:
    """Map klt record-id (``<run-id>-c<N>`` access, ``<run-id>-c<N>-cv`` capacitor)
    -> committed klt records whose Supersedes field names it."""
    return _superseders(root, records_dir, "2*-c*.md", KLT_RECORD_ID)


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


def _check_design_netlist(root: Path, design: str | None, snapshot_sha: str | None = None):
    """(path, sha256, stale_detail) for the current design netlist a selection names --
    (None, None, None) when it names none. ``stale_detail`` is set when the file is gone,
    or, given the legacy record's ``snapshot_sha``, when it is no longer the byte-identical
    netlist the record froze."""
    if not design:
        return None, None, None
    dp = root / design
    if not dp.is_file():
        return None, None, f"current design netlist {design} not found"
    sha = sha256_file(dp)
    if snapshot_sha is not None and sha != snapshot_sha:
        return None, None, f"netlist snapshot no longer matches current {design}"
    return dp, sha, None


# ---------------------------------------------------------------------------
# Grid reduction
# ---------------------------------------------------------------------------


def _worst_case(sub: dict) -> dict:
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


def _corner_disclosure(region: dict, sub_id: str, cid: str, entry: dict) -> dict:
    """The ``missing_corner`` / ``failed_corner`` disclosure for one corner a loader did
    not return ``ok``: its locator (legacy: the raw log; klt: the run reports) and, when
    the loader gives one, its detail (klt: the klt statuses that failed)."""
    return {"kind": "failed_corner" if entry["status"] == "failed" else "missing_corner",
            "region": region["region"], "record_id": region["record_id"],
            "detail": f"{sub_id}/{cid}: {entry['status']}" + (
                f" ({entry['detail']})" if entry.get("detail") else ""),
            "locator": entry["locator"]}


def _populate_sub_configs(region: dict, disc: list, grid: dict, stim: dict, netlist_text: str | None,
                          access_for, cap_for):
    """Fill a loaded record's ``region`` with its sub-configuration grid: the ``.subckt``
    ``netlist_defaults`` read off ``netlist_text`` (the design netlist / frozen snapshot
    the evidence simulated; None when the selection names none) and the ``geometry_note``,
    then every access-sizing x capacitor-geometry sub-configuration x corner, each with
    its ``_worst_case``. ``access_for(sub_id)`` / ``cap_for(sub_id)`` return that
    sub-configuration's per-corner loader (``(proc, temp, supply) -> entry`` /
    ``(proc, temp) -> entry``), so a loader decodes a sub-configuration's evidence once,
    not once per corner. A corner not returned ``ok`` is disclosed ``missing_corner`` /
    ``failed_corner``; any such corner marks the record ``failed``."""
    keys = ("wcap", "lcap", "wacc", "lacc")
    d = numfmt.parse_defaults(netlist_text, raw=True) if netlist_text is not None else {}
    region["netlist_defaults"] = {k: d[k] for k in keys} if set(keys) <= d.keys() else None
    region["geometry_note"] = (
        "Levels 'min' and '2x' are the committed netlist's subcircuit-parameter defaults "
        "and a x2 width; they are placeholders, NOT the ratified split-axis levels."
    )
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
            access, cap = access_for(sub_id), cap_for(sub_id)
            for proc, temp, sup in access_expected:
                cid = corner_id(proc, temp, sup)
                entry = access(proc, temp, sup)
                if entry["status"] != "ok":
                    failed_total += 1
                    disc.append(_corner_disclosure(region, sub_id, cid, entry))
                entry.update({"process": proc, "temp_c": temp, "supply": sup, "vread_v": supply_volts(sup)})
                sub["access_corners"][cid] = entry
            for proc, temp in cap_expected:
                cid = corner_id(proc, temp, "nosupply")
                entry = cap(proc, temp)
                if entry["status"] != "ok":
                    failed_total += 1
                    disc.append(_corner_disclosure(region, sub_id, cid, entry))
                entry.update({"process": proc, "temp_c": temp})
                sub["cap_corners"][cid] = entry
            sub["worst_case"] = _worst_case(sub)
            region["sub_configs"][sub_id] = sub
    if failed_total:
        region["record_status"] = "failed"


def _headline_verdict(got: float | None, m, tol: float, disc: list, region: dict, label: str) -> str:
    """Judge one recomputed record headline ``got`` against the record's own text (``m``:
    a match whose group 1 is the printed value; the record prints a few significant digits,
    hence the relative ``tol``): ``consistent``, ``inconsistent`` -- disclosed as
    ``inconsistent_record_headline`` under ``label`` -- or ``not_checkable`` when either
    side is absent."""
    if m is None or got is None:
        return "not_checkable"
    want = float(m.group(1))
    if abs(got - want) <= tol * abs(want):
        return "consistent"
    disc.append({"kind": "inconsistent_record_headline", "region": region["region"],
                 "record_id": region["record_id"],
                 "detail": f"{label}: recomputed {got:.4e} vs record text {want:.4e}"})
    return "inconsistent"
