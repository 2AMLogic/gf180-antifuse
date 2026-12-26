#!/usr/bin/env python3
"""sim/demo-pump-integration/load_probe.py -- Spot fleet probe for the load decks.

The full-matrix replay stalls on the load decks: on the fleet, eight of them
-- every ``pump_load_pl113u`` corner and the ``release``, ``high_cold`` and
``high_hot`` corners of ``pump_load_1p8m`` -- outran a 5400 s per-unit budget,
while a workstation core finishes this class of deck in minutes. The deck
runner, unlike the corner runner, writes no thread pin, so each fleet deck ran
ngspice's default OpenMP team, four to an instance. This tool scopes one probe
to exactly those decks and reads the result back.

``build``    write a ``klt sim`` request beside a fresh ``render_matrix``
             output. The eight decks are taken unchanged -- the same ``deck``,
             ``inputs`` and ``outputs`` entries -- under the probe's per-unit
             timeout, job bound and runner options, with
             ``options.ngspice_init`` pinning one thread per deck.
``verify``   match one collected run back to that render (unit ids, executed
             deck hashes, staged input hashes, fleet job ids).
``record``   the qualification record over a probe's whole evidence tree:
             every passing run, the fleet jobs, the runner identity beside the
             workstation control, and an unpinned control summarized as it is.

stdlib only; model.py is used as a library.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import re
import sys
from collections import Counter
from datetime import datetime
from pathlib import Path

THIS_DIR = Path(__file__).resolve().parent
SIM_DIR = THIS_DIR.parent

sys.path.insert(0, str(SIM_DIR))
from harness.modload import load_module  # noqa: E402

M = sys.modules.get("sim_dpi_model") or load_module(THIS_DIR / "model.py", "sim_dpi_model")

LOAD_PROBE_UNITS = (
    "pump_load_1p8m__release",
    "pump_load_1p8m__high_cold",
    "pump_load_1p8m__high_hot",
    "pump_load_pl113u__nominal",
    "pump_load_pl113u__low_line",
    "pump_load_pl113u__release",
    "pump_load_pl113u__high_cold",
    "pump_load_pl113u__high_hot",
)
THREAD_PIN = "set num_threads=1"
PROBE_REQUEST = "load-probe.request.json"
RECORD_SCHEMA = "demo-pump-integration/load-probe-1"
AMI_NOTE = ("no fleet job carries an AMI ID in this record: klt strips `ami_id` from its reports "
            "(klayout-tools#9187), the runner image publishes no worker-local manifest, and reading "
            "the image pointer is a cloud-CLI call this submit host's session guard denies")
JOB_FIELDS = ("job_id", "unit_ids", "state", "instance_type", "lifecycle", "region", "elapsed_seconds",
              "runner_klt_version", "client_klt_version", "image_profile", "job_ceiling", "pool_diagnostic",
              "runner_compatibility", "worker_environment", "worker_pdk", "pdk_stamp_comparison",
              "max_workers")


def read_json(path: Path) -> dict:
    return json.loads(Path(path).read_text())


def request_text(request: dict) -> str:
    return json.dumps(request, indent=2) + "\n"


def build_request(render_dir: Path, *, timeout_s: int, job_timeout_s: int, backend: str = "batch",
                  image_profile: str = "simlong", max_workers: int = 4, max_units_per_job: int = 4,
                  max_concurrent_jobs: int = 4, thread_pin: str | None = THREAD_PIN,
                  units: tuple[str, ...] = LOAD_PROBE_UNITS, request_name: str = PROBE_REQUEST,
                  write: bool = True) -> dict:
    """The probe request over a fresh render, written beside the render's own ``request.json``.

    Every probed deck keeps its rendered entry; only ``timeout_s`` and the
    request-level ``options`` / ``batch`` blocks are the probe's.
    """
    render_dir = Path(render_dir)
    if not units or len(set(units)) != len(units):
        raise ValueError("request must name distinct load-probe units")
    for uid in units:
        if uid not in LOAD_PROBE_UNITS:
            raise ValueError(f"{uid}: not a load-probe unit")
    full = read_json(render_dir / "request.json")
    provenance = read_json(render_dir / "inputs.json")
    decks = {entry["id"]: entry for entry in full["decks"]}
    probe_decks = []
    for uid in units:
        entry = decks[uid]
        if M.sha256_file(render_dir / entry["deck"]) != provenance["decks"][uid]["sha256"]:
            raise ValueError(f"{uid}: rendered deck changed since inputs.json was written")
        probe_decks.append({**entry, "timeout_s": timeout_s})
    request = {
        "backend": backend,
        "engine": full["engine"],
        "models": full["models"],
        "decks": probe_decks,
        "options": {"max_workers": max_workers, "timeout_s": timeout_s},
        "batch": {
            "job_timeout_s": job_timeout_s,
            "capacity_wait_s": 600,
            "max_units_per_job": max_units_per_job,
            "max_concurrent_jobs": max_concurrent_jobs,
            "image_profile": image_profile,
        },
    }
    if thread_pin:
        request["options"]["ngspice_init"] = [thread_pin]
    if write:
        (render_dir / request_name).write_text(request_text(request))
    return request


def fleet_jobs(report: dict, units: list[dict]) -> list[dict]:
    """The per-job remote blocks of a batch report.

    A split run carries ``environment.remote.shards[]``; a single job has no
    shard list, so its ``remote`` block stands for the whole unit list.
    """
    remote = (report.get("environment") or {}).get("remote") or {}
    if "shards" in remote:
        return list(remote["shards"])
    job_id = remote.get("job_id") or remote.get("batch_job_id") or report.get("job_id")
    return [{**remote, "job_id": job_id, "unit_ids": [unit["id"] for unit in units]}]


def unit_job_ids(units: list[dict], fleet: list[dict]) -> dict[str, str]:
    """Map each unit to the unique fleet job that ran it."""
    job_ids = [job.get("job_id") for job in fleet]
    if not all(job_ids) or len(set(job_ids)) != len(job_ids):
        raise ValueError("missing or duplicate fleet job id in the report")
    members = [uid for job in fleet for uid in job["unit_ids"]]
    if any(not job["unit_ids"] for job in fleet) or Counter(members) != Counter(unit["id"] for unit in units):
        raise ValueError("fleet shard memberships must cover each reported unit exactly once")
    return {uid: job["job_id"] for job in fleet for uid in job["unit_ids"]}


def check_unit(run_dir: Path, unit: dict, provenance: dict, timeout: int) -> None:
    """The unit ran the rendered deck on the rendered inputs, never host models."""
    uid = unit["id"]
    try:
        completion = read_json(run_dir / uid / "unit.json")
        key = completion["key"]
    except (OSError, KeyError) as exc:
        raise ValueError(f"{uid}: no readable completion record ({exc})") from exc
    deck = provenance["decks"][uid]
    staged = provenance["staged_input_sha256"]
    expected_inputs = {Path(name).name: staged[name] for name in provenance["declared_inputs"]}
    expected_includes = {Path(name).relative_to("decks").as_posix(): staged[name] for name in deck["includes"]}
    if unit.get("deck_sha256") != deck["sha256"] or key.get("deck_sha256") != deck["sha256"]:
        raise ValueError(f"{uid}: the executed deck differs from the render")
    if (key.get("inputs") != expected_inputs or key.get("includes") != expected_includes
            or unit.get("host_resolved")):
        raise ValueError(f"{uid}: the executed inputs differ from the render or depend on host models")
    if key.get("timeout_s") != timeout:
        raise ValueError(f"{uid}: completion record timeout differs from the request")
    result = completion.get("result") or {}
    if any(result[field] != unit.get(field) for field in ("status", "timed_out", "duration_s") if field in result):
        raise ValueError(f"{uid}: completion result differs from the collected report")


def check_elapsed(label: str, elapsed, limit) -> None:
    if (type(limit) not in (int, float) or not math.isfinite(limit) or limit <= 0
            or type(elapsed) not in (int, float) or not math.isfinite(elapsed) or not 0 < elapsed <= limit):
        raise ValueError(f"{label}: elapsed time {elapsed!r} does not fit the {limit!r} s limit")


def check_request_binding(run_dir: Path, request: dict, fleet: list[dict]) -> None:
    """Cross-check klt's submit artifacts when the run retained them."""
    batch = request["batch"]
    submitted = {**request, "batch": {key: value for key, value in batch.items()
                                     if key not in ("capacity_wait_s", "max_concurrent_jobs")}}
    shard_hashes = {hashlib.sha256(json.dumps(value, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
                    for value in (request, submitted)}
    shard_path = run_dir / "batch-shards.json"
    shard_map = read_json(shard_path) if shard_path.is_file() else {}
    if shard_map:
        if "request_sha256" in shard_map and shard_map["request_sha256"] not in shard_hashes:
            raise ValueError("shard map request_sha256 differs from the request")
        shards = shard_map["shards"]
        if Counter(shard["job_id"] for shard in shards) != Counter(job["job_id"] for job in fleet):
            raise ValueError("shard map job ids differ from the report")
        if "deck_slices" in shard_map:
            by_job = {job["job_id"]: job["unit_ids"] for job in fleet}
            indexed = sorted(shards, key=lambda shard: shard["index"])
            indices = [shard["index"] for shard in indexed]
            if (indices != list(range(len(fleet)))
                    or shard_map["deck_slices"] != [by_job[shard["job_id"]] for shard in indexed]):
                raise ValueError("shard map unit membership differs from the report")
    receipt_path = run_dir / "batch-receipt.json"
    if receipt_path.is_file():
        receipt = read_json(receipt_path)
        whole_hash = hashlib.sha256(json.dumps(request, sort_keys=True, default=str).encode()).hexdigest()
        if len(fleet) != 1 or receipt["job_id"] != fleet[0]["job_id"]:
            raise ValueError("submit receipt job id differs from the report")
        if "request_sha256" in receipt and receipt["request_sha256"] not in (shard_hashes | {whole_hash}):
            raise ValueError("submit receipt request_sha256 differs from the request")


def check_fleet(request: dict, fleet: list[dict], env: dict, statuses: dict, *, qualification: bool) -> None:
    batch = request["batch"]
    max_workers = request["options"]["max_workers"]
    max_units = batch["max_units_per_job"]
    if type(max_workers) is not int or type(max_units) is not int or min(max_workers, max_units) < 1:
        raise ValueError("invalid requested worker or shard limit")
    if qualification and max(max_workers, max_units) > 4:
        raise ValueError("qualification allows at most four workers and four units per job")
    remote = env.get("remote") or {}
    for job in fleet:
        job_id = job["job_id"]
        if len(job["unit_ids"]) > max_units:
            raise ValueError(f"{job_id}: shard exceeds the requested limit of {max_units} units")
        workers = job.get("max_workers", env.get("max_workers"))
        if type(workers) is not int or not 0 < workers <= max_workers:
            raise ValueError(f"{job_id}: observed worker count {workers!r} exceeds or cannot verify "
                             f"the requested limit of {max_workers}")
        if qualification and (job.get("pool_diagnostic") or remote.get("pool_diagnostic")):
            raise ValueError(f"{job_id}: worker pool diagnostic prevents qualification")
        ceiling = job.get("job_ceiling") or remote.get("job_ceiling") or {}
        profile = job.get("image_profile") or remote.get("image_profile") or ceiling.get("image_profile")
        if profile is not None and profile != batch["image_profile"]:
            raise ValueError(f"{job_id}: fleet image profile differs from the request")
        bound = batch["job_timeout_s"]
        if "job_bound_s" in ceiling and ceiling["job_bound_s"] != bound:
            raise ValueError(f"{job_id}: fleet job bound differs from the request")
        if ceiling.get("max_job_seconds") is not None and bound > ceiling["max_job_seconds"]:
            raise ValueError(f"{job_id}: requested job bound exceeds the profile ceiling")
        listing = statuses.get(job_id, {})
        if qualification:
            lifecycle = [value for value in (job.get("lifecycle"), listing.get("lifecycle"),
                                             (job.get("instance") or {}).get("lifecycle")) if value is not None]
            if not lifecycle or any(value != "spot" for value in lifecycle):
                raise ValueError(f"{job_id}: qualification requires a Spot fleet job")
        elapsed = [row["elapsed_seconds"] for row in (job, listing) if row.get("elapsed_seconds") is not None]
        if qualification and not elapsed:
            raise ValueError(f"{job_id}: missing fleet job elapsed time")
        for duration in elapsed:
            check_elapsed(job_id, duration, bound)
        if qualification and any(row.get("state") not in (None, "done", "collected") for row in (job, listing)):
            raise ValueError(f"{job_id}: fleet job did not complete")


def log_progress(text: str) -> dict:
    """How far an ngspice batch log got: solver, timesteps, analysis time, LTE prints."""
    rows = re.search(r"No\. of Data Rows : (\d+)", text)
    seconds = re.search(r"Total analysis time \(seconds\) = ([\d.]+)", text)
    solver = re.search(r"Using (.+?) as Direct Linear Solver", text)
    return {
        "solver": solver.group(1) if solver else None,
        "reference_values": text.count("Reference value"),
        "data_rows": int(rows.group(1)) if rows else None,
        "analysis_s": float(seconds.group(1)) if seconds else None,
    }


def unit_log(run_dir: Path, unit: dict) -> str:
    log = Path(run_dir) / unit["id"] / "stdout.bin"
    try:
        return log.read_text(errors="replace")
    except OSError as exc:
        raise ValueError(f"{log}: cannot read execution log ({exc.strerror})") from exc


def unit_spiceinit(run_dir: Path, unit: dict) -> list[str] | None:
    """The init file the worker's ngspice read in this unit's directory, or ``None``."""
    path = Path(run_dir) / unit["id"] / ".spiceinit"
    return path.read_text().splitlines() if path.is_file() else None


def request_summary(request: dict) -> dict:
    return {
        "sha256": hashlib.sha256(request_text(request).encode()).hexdigest(),
        "timeout_s": sorted({deck["timeout_s"] for deck in request["decks"]}),
        "job_timeout_s": (request.get("batch") or {}).get("job_timeout_s"),
        "ngspice_init": request["options"].get("ngspice_init"),
        "options": request["options"],
        "batch": request.get("batch"),
    }


def compare_reference(units: dict, source: Path) -> dict:
    """Each unit's measurements against an archived record, at the logs' printed precision."""
    reference = read_json(source)
    rows = {}
    for uid, row in units.items():
        bench, corner = uid.split("__")
        archived = reference["results"][bench][corner]["measurements"]
        measured = row["measurements"]
        differing = sorted(name for name in set(archived) | set(measured)
                           if name not in archived or name not in measured or archived[name] != measured[name])
        rows[uid] = {"equal": not differing, "differing": differing}
    return {
        "record": source.name,
        "sha256": hashlib.sha256(Path(source).read_bytes()).hexdigest(),
        "extracted_analog_sha256": reference.get("extracted_analog_sha256"),
        "execution": reference.get("execution"),
        "equal_count": sum(1 for row in rows.values() if row["equal"]),
        "units": rows,
    }


def verify_run(render_dir: Path, request: dict, run_dir: Path, *, run_id: str | None = None,
               reference: Path | None = None, statuses: dict | None = None,
               qualification: bool = False, allow_timeouts: bool = False) -> dict:
    """The record of one collected run of ``request``, or ``ValueError``.

    Qualification checks the complete fleet matrix. The unpinned control
    may contain timed-out units, with the same deck and input checks.
    """
    render_dir, run_dir = Path(render_dir), Path(run_dir)
    provenance = read_json(render_dir / "inputs.json")
    report = read_json(run_dir / "report.json")
    units = report.get("units") or []
    ids = [deck["id"] for deck in request["decks"]]
    if qualification and Counter(ids) != Counter(LOAD_PROBE_UNITS):
        raise ValueError("qualification requires all eight load-probe units exactly once")
    if not ids or len(set(ids)) != len(ids) or set(ids) - set(LOAD_PROBE_UNITS):
        raise ValueError("request must name distinct load-probe units")
    if [unit["id"] for unit in units] != ids:
        raise ValueError(f"unit ids differ from the request: {[unit['id'] for unit in units]}")
    pins = request["options"].get("ngspice_init")
    if qualification and (request["backend"] != "batch" or pins != [THREAD_PIN]):
        raise ValueError("qualification requires a batch request with the one-thread pin")
    if qualification and report.get("status") != "pass":
        raise ValueError("the fleet report did not pass qualification")
    if allow_timeouts and (request["backend"] != "batch" or pins):
        raise ValueError("the unpinned control requires a batch request without ngspice_init")
    rendered = read_json(render_dir / "request.json")
    rendered_decks = {deck["id"]: deck for deck in rendered["decks"]}
    if any(request[key] != rendered[key] for key in ("engine", "models")):
        raise ValueError("request engine or models differ from the render")
    env = report.get("environment") or {}
    remote = env.get("remote") or {}
    backend = report.get("backend") or env.get("backend")
    if backend != request["backend"] or env.get("backend", backend) != backend:
        raise ValueError(f"report backend {backend!r} differs from the requested {request['backend']!r} backend")
    fleet = fleet_jobs(report, units) if backend == "batch" else []
    jobs = unit_job_ids(units, fleet) if backend == "batch" else {}
    if backend == "batch":
        check_fleet(request, fleet, env, statuses or {}, qualification=qualification)
        check_request_binding(run_dir, request, fleet)
    rows = {}
    resumed = (env.get("resume") or {}).get("resumed_ids", [])
    for deck, unit in zip(request["decks"], units):
        uid = unit["id"]
        timeout = deck["timeout_s"]
        if deck != {**rendered_decks[uid], "timeout_s": timeout}:
            raise ValueError(f"{uid}: request deck entry differs from the render")
        passed = unit.get("status") == "pass" and not unit.get("timed_out")
        timed_out = unit.get("status") == "timeout" and unit.get("timed_out")
        if not (passed or (allow_timeouts and timed_out)):
            raise ValueError(f"{uid}: status {unit.get('status')!r}, the unit did not complete")
        if unit.get("resumed") or uid in resumed:
            raise ValueError(f"{uid}: a resumed unit needs its original report")
        check_unit(run_dir, unit, provenance, timeout)
        if passed:
            check_elapsed(uid, unit.get("duration_s"), timeout)
        spiceinit = unit_spiceinit(run_dir, unit)
        if (spiceinit or []) != (pins or []):
            raise ValueError(f"{uid}: observed .spiceinit differs from the request")
        text = unit_log(run_dir, unit)
        rows[uid] = {
            "job_id": jobs.get(uid),
            "deck_sha256": unit["deck_sha256"],
            "duration_s": unit.get("duration_s"),
            "engine_version": unit.get("engine_version"),
            "measurements": M.parse_log(text),
            "log": log_progress(text),
            "spiceinit": spiceinit,
        }
        if allow_timeouts:
            rows[uid].update(status=unit["status"], timed_out=bool(unit.get("timed_out")))
    durations = [row["duration_s"] for row in rows.values() if row["duration_s"] is not None]
    record = {
        "schema": RECORD_SCHEMA,
        "issue": 881,
        "run_id": run_id,
        "backend": request["backend"],
        "request": request_summary(request),
        "extracted_analog_sha256": provenance["extracted_analog_sha256"],
        "pdk_variant": provenance["pdk_variant"],
        "open_pdks_revision": provenance["open_pdks_revision"],
        "execution": {
            "backend": request["backend"],
            "engine": env.get("engine") or report.get("engine"),
            "engine_version": env.get("engine_version"),
            "client_klt_version": (report.get("provenance") or {}).get("klt_version"),
            "worker_klt_version": env.get("klt_version"),
            "max_workers": max(job.get("max_workers", env.get("max_workers")) for job in fleet)
            if fleet else env.get("max_workers"),
            "ngspice_init": env.get("ngspice_init"),
            "threads_per_worker": env.get("threads_per_worker"),
            "engine_build": env.get("engine_build"),
            "pool_diagnostic": remote.get("pool_diagnostic"),
            "job_ids": list(dict.fromkeys(jobs.values())),
            "unit_count": len(rows),
            "passed_count": sum(unit.get("status") == "pass" for unit in units),
            "max_duration_s": max(durations) if durations else None,
        },
        "jobs": [{**{field: job[field] for field in JOB_FIELDS if field in job},
                  "worker_pdk": (job.get("worker_pdk") or {}).get("stamp_text")}
                 for job in fleet],
        "units": rows,
    }
    if reference is not None:
        record["reference"] = compare_reference(rows, reference)
    return record


def job_status(text: str) -> dict:
    """One ``klt sim --job-status`` listing."""
    fields: dict[str, str] = {}
    for line in text.splitlines():
        for field in re.split(r"\s{2,}", line.strip()):
            key, sep, value = field.partition(": ")
            if sep:
                fields[key] = value
    instance = re.fullmatch(r"(\S+) \((\w+), (\S+)\)", fields.get("instance", ""))
    elapsed = fields.get("elapsed_seconds")
    return {
        "job_id": fields.get("job"),
        "state": fields.get("state"),
        "detail": fields.get("detail") or None,
        "elapsed_seconds": int(elapsed) if elapsed and elapsed.isdigit() else None,
        "updated_at": fields.get("updated_at"),
        "instance_type": instance.group(1) if instance else None,
        "lifecycle": instance.group(2) if instance else None,
        "region": instance.group(3) if instance else None,
    }


def shard_times(run_dir: Path) -> dict[str, dict]:
    """``job_id -> timestamps`` from the shard map a split run writes."""
    path = Path(run_dir) / "batch-shards.json"
    if not path.is_file():
        return {}
    out = {}
    for shard in read_json(path).get("shards", []):
        stamps = {key: shard.get(key) for key in ("submitted_at", "launched_at", "collected_at")}
        if stamps["submitted_at"] and stamps["collected_at"]:
            spent = datetime.fromisoformat(stamps["collected_at"]) - datetime.fromisoformat(stamps["submitted_at"])
            stamps["wall_s"] = round(spent.total_seconds(), 3)
        out[shard["job_id"]] = stamps
    return out


def banner_lines(banner: str | None) -> list[str]:
    """The identity lines of an ngspice banner: version, solver build and creation date."""
    keep = ("** ngspice-", "** Compiled with", "** Creation Date")
    return [line for line in (banner or "").splitlines() if line.startswith(keep)]


def runner_identity(remote: dict) -> dict:
    """What a single-job batch report says about the worker that ran it."""
    worker = remote.get("worker_environment") or {}
    simulator = worker.get("simulator") or {}
    return {
        "job_id": remote.get("job_id"),
        "image_profile": remote.get("image_profile"),
        "instance_type": remote.get("instance_type"),
        "lifecycle": remote.get("lifecycle"),
        "region": remote.get("region"),
        "physical_cores": remote.get("physical_cores"),
        "runner_klt_version": remote.get("runner_klt_version"),
        "client_klt_version": remote.get("client_klt_version"),
        "ngspice_path": simulator.get("selected_path"),
        "ngspice_banner": banner_lines(simulator.get("version_banner")),
        "ngspice_binary_sha256": simulator.get("binary_sha256"),
        "cpu_model": worker.get("cpu_model"),
        "omp_num_threads": worker.get("omp_num_threads"),
        "threads_per_worker": worker.get("threads_per_worker"),
        "ngspice_init": worker.get("ngspice_init"),
        "image_manifest": worker.get("image_manifest"),
        "worker_pdk": (worker.get("pdk") or {}).get("stamp_text"),
        "engine_build_comparison": worker.get("engine_build_comparison"),
        "job_ceiling": remote.get("job_ceiling"),
    }


def control_summary(render_dir: Path, request: dict, run_dir: Path, statuses: dict) -> dict:
    """Validate the unpinned comparison and report how far its decks got."""
    run = verify_run(render_dir, request, run_dir, statuses=statuses, allow_timeouts=True)
    job, = run["jobs"]
    return {
        "job_id": job["job_id"],
        "image_profile": job.get("image_profile") or (job.get("job_ceiling") or {}).get("image_profile"),
        "instance_type": job.get("instance_type"),
        "max_workers": run["execution"]["max_workers"],
        "worker_omp_num_threads": (job.get("worker_environment") or {}).get("omp_num_threads"),
        "job_ceiling": job.get("job_ceiling"),
        "request": run["request"],
        "units": {uid: {key: unit[key] for key in
                       ("status", "timed_out", "duration_s", "deck_sha256", "spiceinit", "log")}
                  for uid, unit in run["units"].items()},
    }


def build_record(root: Path, plan: dict, *, reference: Path | None = None) -> dict:
    """The qualification record over one probe's evidence tree, or ``ValueError``.

    Every run under ``plan["runs"]`` must pass ``verify_run``; the controls
    are summarized as they are, timeouts included.
    """
    root = Path(root)
    render_dir = root / plan["render"]
    provenance = read_json(render_dir / "inputs.json")
    statuses = {}
    if plan.get("job_status_dir"):
        for path in sorted((root / plan["job_status_dir"]).glob("*.txt")):
            listing = job_status(path.read_text())
            if listing["job_id"]:
                statuses[listing["job_id"]] = listing
    runs = {}
    for name, (request_path, run_dir) in plan["runs"].items():
        run = verify_run(render_dir, read_json(root / request_path), root / run_dir,
                         run_id=plan["run_id"], reference=reference, statuses=statuses, qualification=True)
        runs[name] = {key: run[key] for key in ("request", "execution", "jobs", "units", "reference") if key in run}
    qualified = runs[plan["qualified"]]
    jobs = []
    for name, run in runs.items():
        times = shard_times(root / plan["runs"][name][1])
        launched = sorted(stamp["launched_at"] for stamp in times.values() if stamp.get("launched_at"))
        if launched:
            spread = datetime.fromisoformat(launched[-1]) - datetime.fromisoformat(launched[0])
            run["launch_spread_s"] = round(spread.total_seconds(), 3)
        run["shard_count"] = len(run["jobs"])
        for job in run["jobs"]:
            entry = {"run": name, "unit_count": len(job["unit_ids"]),
                     **{key: job.get(key) for key in ("job_id", "state", "worker_pdk", "pdk_stamp_comparison")}}
            entry.update(times.get(job["job_id"], {}))
            entry.update(statuses.get(job["job_id"], {}))
            if entry.get("elapsed_seconds") is None and job.get("elapsed_seconds") is not None:
                entry["elapsed_seconds"] = job["elapsed_seconds"]
            jobs.append(entry)

    def listed(run: str, job_id: str | None, unit_count: int) -> None:
        entry = {"run": run, "job_id": job_id, "unit_count": unit_count}
        entry.update(statuses.get(job_id, {}))
        jobs.append(entry)

    unpinned = local = identity = None
    if plan.get("unpinned_control"):
        request_path, run_dir = plan["unpinned_control"]
        unpinned = control_summary(render_dir, read_json(root / request_path), root / run_dir, statuses)
        listed("control-unpinned", unpinned["job_id"], len(unpinned["units"]))
    if plan.get("local_control"):
        request_path, run_dir = plan["local_control"]
        control = verify_run(render_dir, read_json(root / request_path), root / run_dir,
                             run_id=plan["run_id"], reference=reference)
        if control["backend"] != "local":
            raise ValueError("the workstation control must be a local run")
        local = {key: control[key] for key in ("request", "execution", "units", "reference") if key in control}
    if plan.get("canary"):
        canary = read_json(root / plan["canary"][1] / "report.json")
        identity = runner_identity(canary["environment"]["remote"])
        client = canary["environment"].get("client_engine_build") or {}
        identity["client_ngspice_banner"] = banner_lines(client.get("version_banner"))
        identity["client_ngspice_binary_sha256"] = client.get("binary_sha256")
        identity["ami_id"] = plan.get("ami_id")
        listed("canary", identity["job_id"], len(canary.get("corners", [])))
    timeouts = qualified["request"]["timeout_s"]
    if len(timeouts) != 1:
        raise ValueError(f"the qualified run must state one per-unit timeout, not {timeouts}")
    rendered = read_json(render_dir / "request.json")
    defaults = {deck["timeout_s"] for deck in rendered["decks"] if deck["id"] in LOAD_PROBE_UNITS}
    if len(defaults) != 1:
        raise ValueError("the rendered load-probe decks must share one default timeout")
    default, = defaults
    if type(default) is not int or default <= 0:
        raise ValueError("the rendered load-probe default timeout must be a positive integer")
    max_duration = qualified["execution"]["max_duration_s"]
    batch = qualified["request"]["batch"]
    ceilings = [(job["job_ceiling"], job["job_id"]) for job in qualified["jobs"]
                if (job.get("job_ceiling") or {}).get("max_job_seconds") is not None]
    if not ceilings and unpinned and unpinned["image_profile"] == batch["image_profile"]:
        if (unpinned.get("job_ceiling") or {}).get("max_job_seconds") is not None:
            ceilings = [(unpinned["job_ceiling"], unpinned["job_id"])]
    ceiling, ceiling_job = min(ceilings, key=lambda entry: entry[0]["max_job_seconds"]) if ceilings else ({}, None)
    if ceiling and batch["job_timeout_s"] > ceiling["max_job_seconds"]:
        raise ValueError("qualified job bound exceeds the observed profile ceiling")
    return {
        "schema": RECORD_SCHEMA,
        "issue": 881,
        "run_id": plan["run_id"],
        "render": {
            "commit": plan["render_commit"],
            "extracted_analog_sha256": provenance["extracted_analog_sha256"],
            "pdk_variant": provenance["pdk_variant"],
            "open_pdks_revision": provenance["open_pdks_revision"],
            "decks": {uid: provenance["decks"][uid]["sha256"] for uid in LOAD_PROBE_UNITS},
        },
        "qualified": {
            "run": plan["qualified"],
            "runner": {
                "ngspice_init": qualified["request"]["ngspice_init"],
                "requested_max_workers": qualified["request"]["options"].get("max_workers"),
                "max_workers": qualified["execution"]["max_workers"],
                "max_units_per_job": batch["max_units_per_job"],
                "max_concurrent_jobs": batch["max_concurrent_jobs"],
                "image_profile": batch.get("image_profile"),
            },
            "load_timeout_s": timeouts[0],
            "load_default_timeout_s": default,
            "job_timeout_s": qualified["request"]["job_timeout_s"],
            "profile_ceiling_s": ceiling.get("max_job_seconds"),
            "profile_ceiling_source": ceiling.get("max_job_seconds_source"),
            "profile_ceiling_job_id": ceiling_job,
            "load_only_override": timeouts[0] if timeouts[0] > default else None,
            "max_duration_s": max_duration,
            "margin": round(timeouts[0] / max_duration, 1),
        },
        "runs": runs,
        "jobs": jobs,
        "canary_identity": identity,
        "workstation_control": local,
        "unpinned_control": unpinned,
        "evidence": {
            "manifest": f"manifests/artifacts/demo-pump-integration-{plan['run_id']}.manifest.json",
            "plan": "plan.json",
        },
    }


def _table(header: list[str], rows: list[list[str]]) -> list[str]:
    return ["| " + " | ".join(header) + " |", "|" + "---|" * len(header),
            *("| " + " | ".join(row) + " |" for row in rows)]


def _code(value) -> str:
    if value is None:
        return "-"
    text = json.dumps(value) if isinstance(value, (list, dict)) else str(value)
    return f"`{text}`"


def render_markdown(record: dict) -> str:
    """The probe's Markdown record: the qualified request, the units, the jobs and the runner."""
    qualified = record["qualified"]
    runner = qualified["runner"]
    runs = record["runs"]
    names = list(dict.fromkeys(job["run"] for job in record["jobs"] if job["run"] in runs))
    override = qualified["load_only_override"]
    selected = runs[qualified["run"]]
    ceiling = qualified.get("profile_ceiling_s")
    spread = selected.get("launch_spread_s")
    timeout, default = qualified["load_timeout_s"], qualified["load_default_timeout_s"]
    if override is not None:
        timeout_line = f"- Per-unit load timeout: {override} s (load-only override of the {default} s default)."
    elif timeout == default:
        timeout_line = f"- Per-unit load timeout: {timeout} s (the request's default; no load-only override)."
    else:
        timeout_line = (f"- Per-unit load timeout: {timeout} s (qualification budget; "
                        f"the request's {default} s default needs no load-only override).")
    lines = [
        f"# Spot load-deck probe `{record['run_id']}` (#881)",
        "",
        "Eight unchanged load decks from the render of "
        f"`{record['render']['commit'][:8]}` (extraction `{record['render']['extracted_analog_sha256'][:8]}`, "
        f"{record['render']['pdk_variant']} at open_pdks `{record['render']['open_pdks_revision'][:8]}`), "
        "run on the Spot fleet and matched back to that render.",
        "",
        "## Qualified configuration",
        "",
        f"- Qualification run: `{qualified['run']}`.",
        timeout_line,
        f"- Job bound: {qualified['job_timeout_s']} s on the `{runner['image_profile']}` profile"
        + (f". Job `{qualified['profile_ceiling_job_id']}` reports a {ceiling:g} s ceiling "
           f"from `{qualified['profile_ceiling_source']}`." if ceiling is not None else "."),
        f"- Shard layout: {selected['shard_count']} jobs of at most "
        f"{max(len(job['unit_ids']) for job in selected['jobs'])} units"
        + (f" launched within {spread} s of each other." if spread is not None else ".")
        + f" The collected run reports a worker pool of {runner['max_workers']}. "
        f"The request allows {runner['max_concurrent_jobs']} jobs in flight.",
        f"- Runner option `options.ngspice_init = {json.dumps(runner['ngspice_init'])}`.",
        f"- Slowest unit in this run: {qualified['max_duration_s']} s, a {qualified['margin']}x margin "
        "under the load timeout.",
        "",
        "## Units",
        "",
        *_table(["Unit", "Deck SHA-256", *[cell for name in names for cell in (f"`{name}` job", "s")]],
                [[f"`{uid}`", f"`{selected['units'][uid]['deck_sha256'][:12]}`",
                  *[piece for name in names
                    for piece in (f"`{runs[name]['units'][uid]['job_id']}`",
                                  str(runs[name]['units'][uid]['duration_s']))]]
                 for uid in LOAD_PROBE_UNITS]),
        "",
    ]
    for name in names:
        reference = runs[name].get("reference")
        if reference:
            lines += [f"`{name}`: {reference['equal_count']} of {len(reference['units'])} units match the "
                      f"measurements in `{reference['record']}` (sha256 `{reference['sha256'][:12]}`) "
                      "at the logs' printed precision.", ""]
    lines += [
        "## Fleet jobs",
        "",
        *_table(["Fleet job", "Run", "Units", "Instance", "State", "Job elapsed (s)"],
                [[f"`{job['job_id']}`", job["run"], str(job["unit_count"]),
                  f"{job.get('instance_type')} {job.get('lifecycle')}", str(job.get("state")),
                  str(job.get("elapsed_seconds"))] for job in record["jobs"]]),
        "",
    ]
    if len(selected["jobs"]) > 1 and any("max_workers" not in job for job in selected["jobs"]):
        lines += ["The split report supplies a run-level worker count and per-job deck membership.", ""]
    identity = record.get("canary_identity")
    control = record.get("workstation_control")
    execution = selected["execution"]
    local_execution = control["execution"] if control else {}
    fleet_build = (execution.get("engine_build") or {}).get("binary_sha256")
    local_build = (local_execution.get("engine_build") or {}).get("binary_sha256")
    lines += [
        "## Load-run and workstation observations",
        "",
        *_table(["Fact", f"`{qualified['run']}` deck run", "Workstation deck run"],
                [["ngspice version", _code(execution["engine_version"]),
                  _code(local_execution.get("engine_version"))],
                 ["ngspice binary SHA-256", _code(fleet_build), _code(local_build)],
                 ["klt version", _code(execution["worker_klt_version"]),
                  _code(local_execution.get("worker_klt_version"))],
                 ["Reported worker pool", _code(runner["max_workers"]),
                  _code(local_execution.get("max_workers"))],
                 ["Collected `.spiceinit`", _code(runner["ngspice_init"]),
                  _code(next(iter(control["units"].values()))["spiceinit"])
                  if control and len(control["units"]) == 1 else "-"]]),
        "",
    ]
    if not fleet_build:
        lines += [f"The report for `{qualified['run']}` did not capture its ngspice binary digest.", ""]
    if control and not local_build:
        lines += ["The workstation control did not capture its ngspice binary digest.", ""]
    if identity:
        comparison = identity["engine_build_comparison"] or {}
        lines += [
            "## One-corner canary",
            "",
            f"Job `{identity['job_id']}` used the `{identity['image_profile']}` profile. "
            "Its report captured the worker and submit client binaries.",
            "",
            *_table(["Fact", "Canary worker", "Canary submit client"],
                    [["ngspice binary SHA-256", _code(identity["ngspice_binary_sha256"]),
                      _code(identity["client_ngspice_binary_sha256"])],
                     ["ngspice banner", "<br>".join(identity["ngspice_banner"]) or "-",
                      "<br>".join(identity["client_ngspice_banner"]) or "-"],
                     ["klt version", _code(identity["runner_klt_version"]), _code(identity["client_klt_version"])],
                     ["CPU", identity["cpu_model"] or "-", "-"]]),
            "",
            f"The canary reports banner comparison `{comparison.get('status')}` "
            f"and binary digest comparison `{comparison.get('digest')}`.",
            "",
        ]
    shared = [uid for uid in LOAD_PROBE_UNITS if uid in control["units"]] if control else []
    if control and shared:
        ratios = [selected["units"][uid]["duration_s"] / control["units"][uid]["duration_s"] for uid in shared]
        span = f"{min(ratios):.2f}" if max(ratios) == min(ratios) else f"{min(ratios):.2f} to {max(ratios):.2f}"
        lines += [
            "## Workstation control",
            "",
            *_table(["Unit", f"`{qualified['run']}` (s)", "Workstation (s)", "Timesteps, fleet and workstation"],
                    [[f"`{uid}`", str(selected["units"][uid]["duration_s"]), str(control["units"][uid]["duration_s"]),
                      f"{selected['units'][uid]['log']['data_rows']} / {control['units'][uid]['log']['data_rows']}"]
                     for uid in shared]),
            "",
            f"Fleet time per shared unit: {span} of the workstation's.",
            "",
        ]
    unpinned = record.get("unpinned_control")
    if unpinned:
        lines += [
            "## Unpinned control",
            "",
            f"Job `{unpinned['job_id']}` ran {len(unpinned['units'])} of the same rendered decks "
            f"on {unpinned['instance_type']} without `options.ngspice_init`.",
            "",
            *_table(["Unit", f"`{qualified['run']}` (s)", "Unpinned status", "Unpinned elapsed (s)",
                     "LTE prints, unpinned and pinned"],
                    [[f"`{uid}`", str(selected["units"][uid]["duration_s"]),
                      unpinned["units"][uid]["status"], str(unpinned["units"][uid]["duration_s"]),
                      f"{unpinned['units'][uid]['log']['reference_values']} / "
                      f"{selected['units'][uid]['log']['reference_values']}"]
                     for uid in LOAD_PROBE_UNITS if uid in unpinned["units"]]),
            "",
        ]
    lines += [
        "## Evidence",
        "",
        f"- Raw evidence: `{record['evidence']['manifest']}`, indexed by `{record['evidence']['plan']}`.",
        f"- AMI ID: {AMI_NOTE}.",
        "",
    ]
    return "\n".join(lines)


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="cmd", required=True)
    p_build = sub.add_parser("build", help="write the probe request beside a fresh render")
    p_build.add_argument("render_dir", type=Path)
    p_build.add_argument("--timeout-s", type=int, required=True, help="per-unit timeout in seconds")
    p_build.add_argument("--job-timeout-s", type=int, required=True, help="whole-job bound in seconds")
    p_build.add_argument("--profile", default="simlong", choices=("sim", "simlong"))
    p_build.add_argument("--backend", default="batch")
    p_build.add_argument("--unit", action="append", help="run only this probe unit (repeatable)")
    p_build.add_argument("--no-thread-pin", action="store_true")
    p_build.add_argument("--name", default=PROBE_REQUEST)
    p_verify = sub.add_parser("verify", help="match one collected run to its render")
    p_verify.add_argument("render_dir", type=Path)
    p_verify.add_argument("request", type=Path, help="the request file the run was submitted from")
    p_verify.add_argument("run_dir", type=Path)
    p_verify.add_argument("--reference", type=Path, help="archived record to compare the measurements with")
    p_verify.add_argument("--json-out", type=Path)
    p_record = sub.add_parser("record", help="write the qualification record over a probe's evidence tree")
    p_record.add_argument("plan", type=Path)
    p_record.add_argument("--root", type=Path,
                          help="evidence root the plan's paths are relative to (default: the plan's directory)")
    p_record.add_argument("--reference", type=Path, help="archived record to compare the measurements with")
    p_record.add_argument("--json-out", type=Path)
    p_record.add_argument("--md-out", type=Path)
    args = parser.parse_args(argv)

    if args.cmd == "build":
        units = tuple(args.unit) if args.unit else LOAD_PROBE_UNITS
        request = build_request(args.render_dir, timeout_s=args.timeout_s, job_timeout_s=args.job_timeout_s,
                                backend=args.backend, image_profile=args.profile,
                                thread_pin=None if args.no_thread_pin else THREAD_PIN,
                                units=units, request_name=args.name)
        print(f"wrote {args.render_dir / args.name}: {len(request['decks'])} decks")
        return 0

    try:
        if args.cmd == "verify":
            record = verify_run(args.render_dir, read_json(args.request), args.run_dir,
                                reference=args.reference)
            if args.json_out:
                args.json_out.write_text(json.dumps(record, indent=2, sort_keys=True) + "\n")
            execution = record["execution"]
            print(f"{execution['passed_count']} of {execution['unit_count']} units passed; "
                  f"max elapsed {execution['max_duration_s']} s; workers {execution['max_workers']}; "
                  f"jobs {', '.join(execution['job_ids'])}")
            return 0
        record = build_record(args.root or args.plan.parent, read_json(args.plan), reference=args.reference)
    except (OSError, ValueError, KeyError, TypeError) as exc:
        parser.exit(1, f"{args.cmd}: {exc}\n")
    if args.json_out:
        args.json_out.write_text(json.dumps(record, indent=2, sort_keys=True) + "\n")
    if args.md_out:
        args.md_out.write_text(render_markdown(record))
    qualified = record["qualified"]
    print(f"load timeout {qualified['load_timeout_s']} s, job bound {qualified['job_timeout_s']} s; "
          f"max elapsed {qualified['max_duration_s']} s ({qualified['margin']}x margin); "
          f"{len(record['jobs'])} fleet jobs")
    return 0


if __name__ == "__main__":
    sys.exit(main())
