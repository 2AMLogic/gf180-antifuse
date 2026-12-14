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
import re
import sys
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
              "runner_compatibility", "worker_environment", "worker_pdk", "pdk_stamp_comparison")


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


def unit_job_ids(report: dict, units: list[dict]) -> dict[str, str]:
    """The fleet job that ran each unit; refuses a resumed unit or a missing job id."""
    env = report.get("environment") or {}
    backend = report.get("backend") or env.get("backend")
    if backend != "batch":
        raise ValueError(f"not a batch fleet report: backend {backend!r}")
    jobs = {uid: job.get("job_id") for job in fleet_jobs(report, units) for uid in job.get("unit_ids", [])}
    resumed = (env.get("resume") or {}).get("resumed_ids", [])
    for unit in units:
        if unit.get("resumed") or unit["id"] in resumed:
            raise ValueError(f"{unit['id']}: a resumed unit needs its original fleet report")
        if not jobs.get(unit["id"]):
            raise ValueError(f"{unit['id']}: no fleet job id in the report")
    return jobs


def check_unit(run_dir: Path, unit: dict, provenance: dict) -> None:
    """The unit ran the rendered deck on the rendered inputs, never host models."""
    uid = unit["id"]
    try:
        key = read_json(run_dir / uid / "unit.json")["key"]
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
    return log.read_text(errors="replace") if log.is_file() else ""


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
               reference: Path | None = None) -> dict:
    """The record of one collected run of ``request``, or ``ValueError``.

    Every unit must have passed, not resumed, on the rendered deck and the
    rendered inputs; a batch run must name the fleet job behind each unit.
    """
    render_dir, run_dir = Path(render_dir), Path(run_dir)
    provenance = read_json(render_dir / "inputs.json")
    report = read_json(run_dir / "report.json")
    units = report.get("units") or []
    if [unit["id"] for unit in units] != [deck["id"] for deck in request["decks"]]:
        raise ValueError(f"unit ids differ from the request: {[unit['id'] for unit in units]}")
    jobs = unit_job_ids(report, units) if request["backend"] == "batch" else {}
    rows = {}
    for unit in units:
        uid = unit["id"]
        if unit.get("status") != "pass" or unit.get("timed_out"):
            raise ValueError(f"{uid}: status {unit.get('status')!r}, the unit did not complete")
        check_unit(run_dir, unit, provenance)
        text = unit_log(run_dir, unit)
        rows[uid] = {
            "job_id": jobs.get(uid),
            "deck_sha256": unit["deck_sha256"],
            "duration_s": unit.get("duration_s"),
            "engine_version": unit.get("engine_version"),
            "measurements": M.parse_log(text),
            "log": log_progress(text),
            "spiceinit": unit_spiceinit(run_dir, unit),
        }
    env = report.get("environment") or {}
    remote = env.get("remote") or {}
    job_ids = []
    for job_id in jobs.values():
        if job_id not in job_ids:
            job_ids.append(job_id)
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
            "max_workers": env.get("max_workers"),
            "ngspice_init": env.get("ngspice_init"),
            "threads_per_worker": env.get("threads_per_worker"),
            "engine_build": env.get("engine_build"),
            "pool_diagnostic": remote.get("pool_diagnostic"),
            "job_ids": job_ids,
            "unit_count": len(rows),
            "passed_count": len(rows),
            "max_duration_s": max(durations) if durations else None,
        },
        "jobs": [{**{field: job[field] for field in JOB_FIELDS if field in job},
                  "worker_pdk": (job.get("worker_pdk") or {}).get("stamp_text")}
                 for job in (fleet_jobs(report, units) if request["backend"] == "batch" else [])],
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


def control_summary(request: dict, run_dir: Path) -> dict:
    """A run that is evidence without passing: how far each deck got before its budget ran out."""
    run_dir = Path(run_dir)
    report = read_json(run_dir / "report.json")
    env = report.get("environment") or {}
    remote = env.get("remote") or {}
    units = {}
    for unit in report.get("units", []):
        units[unit["id"]] = {
            "status": unit.get("status"),
            "timed_out": bool(unit.get("timed_out")),
            "duration_s": unit.get("duration_s"),
            "deck_sha256": unit.get("deck_sha256"),
            "spiceinit": unit_spiceinit(run_dir, unit),
            "log": log_progress(unit_log(run_dir, unit)),
        }
    return {
        "job_id": remote.get("job_id"),
        "instance_type": remote.get("instance_type"),
        "max_workers": env.get("max_workers"),
        "worker_omp_num_threads": (remote.get("worker_environment") or {}).get("omp_num_threads"),
        "job_ceiling": remote.get("job_ceiling"),
        "request": request_summary(request),
        "units": units,
    }


def build_record(root: Path, plan: dict, *, reference: Path | None = None) -> dict:
    """The qualification record over one probe's evidence tree, or ``ValueError``.

    Every run under ``plan["runs"]`` must pass ``verify_run``; the controls
    are summarized as they are, timeouts included.
    """
    root = Path(root)
    render_dir = root / plan["render"]
    provenance = read_json(render_dir / "inputs.json")
    runs = {}
    compared = None
    for name, (request_path, run_dir) in plan["runs"].items():
        run = verify_run(render_dir, read_json(root / request_path), root / run_dir,
                         run_id=plan["run_id"], reference=reference)
        compared = run.get("reference")
        runs[name] = {key: run[key] for key in ("request", "execution", "jobs", "units")}
    qualified = runs[plan["qualified"]]

    statuses = {}
    if plan.get("job_status_dir"):
        for path in sorted((root / plan["job_status_dir"]).glob("*.txt")):
            listing = job_status(path.read_text())
            if listing["job_id"]:
                statuses[listing["job_id"]] = listing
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
            jobs.append(entry)

    def listed(run: str, job_id: str | None, unit_count: int) -> None:
        entry = {"run": run, "job_id": job_id, "unit_count": unit_count}
        entry.update(statuses.get(job_id, {}))
        jobs.append(entry)

    unpinned = local = identity = None
    if plan.get("unpinned_control"):
        request_path, run_dir = plan["unpinned_control"]
        unpinned = control_summary(read_json(root / request_path), root / run_dir)
        listed("control-unpinned", unpinned["job_id"], len(unpinned["units"]))
    if plan.get("local_control"):
        request_path, run_dir = plan["local_control"]
        control = verify_run(render_dir, read_json(root / request_path), root / run_dir,
                             run_id=plan["run_id"], reference=reference)
        local = {key: control[key] for key in ("request", "execution", "units")}
    if plan.get("canary"):
        canary = read_json(root / plan["canary"][1] / "report.json")
        identity = runner_identity(canary["environment"]["remote"])
        client = canary["environment"].get("client_engine_build") or {}
        identity["client_ngspice_banner"] = banner_lines(client.get("version_banner"))
        identity["client_ngspice_binary_sha256"] = client.get("binary_sha256")
        identity["ami_id"] = plan.get("ami_id")
        listed("canary", identity["job_id"], len(canary.get("corners", [])))
    if local is not None and identity is not None:
        local["client_ngspice_binary_sha256"] = identity["client_ngspice_binary_sha256"]

    timeouts = qualified["request"]["timeout_s"]
    if len(timeouts) != 1:
        raise ValueError(f"the qualified run must state one per-unit timeout, not {timeouts}")
    default = plan["load_default_timeout_s"]
    max_duration = max(row["duration_s"] for run in runs.values() for row in run["units"].values())
    batch = qualified["request"]["batch"]
    ceiling = (unpinned or {}).get("job_ceiling") or {}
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
            "load_only_override": None if timeouts[0] == default else timeouts[0],
            "max_duration_s": max_duration,
            "margin": round(timeouts[0] / max_duration, 1),
        },
        "runs": runs,
        "jobs": jobs,
        "runner_identity": identity,
        "workstation_control": local,
        "unpinned_control": unpinned,
        "reference": compared,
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
    names = list(runs)
    override = qualified["load_only_override"]
    first = runs[names[0]]
    ceiling = qualified.get("profile_ceiling_s")
    timeout_line = (
        f"- Per-unit load timeout: {override} s (load-only override of the "
        f"{qualified['load_default_timeout_s']} s default)." if override is not None else
        f"- Per-unit load timeout: {qualified['load_timeout_s']} s (the request's default; "
        "no load-only override).")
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
        timeout_line,
        f"- Job bound: {qualified['job_timeout_s']} s on the `{runner['image_profile']}` profile"
        + (f", whose fleet ceiling is {ceiling:g} s (`{qualified['profile_ceiling_source']}`)."
           if ceiling else "."),
        f"- Shard layout: {first['shard_count']} jobs of at most {runner['max_units_per_job']} units, "
        f"launched within {first.get('launch_spread_s', 0)} s of each other; a worker pool of "
        f"{runner['max_workers']} per job, {runner['max_concurrent_jobs']} jobs allowed in flight.",
        f"- Runner option `options.ngspice_init = {json.dumps(runner['ngspice_init'])}`.",
        f"- Slowest probe unit: {qualified['max_duration_s']} s, a {qualified['margin']}x margin "
        "under the load timeout.",
        "",
        "## Units",
        "",
        *_table(["Unit", "Deck SHA-256", *[cell for name in names for cell in (f"`{name}` job", "s")]],
                [[f"`{uid}`", f"`{row['deck_sha256'][:12]}`",
                  *[piece for name in names
                    for piece in (f"`{runs[name]['units'][uid]['job_id']}`",
                                  str(runs[name]['units'][uid]['duration_s']))]]
                 for uid, row in first["units"].items()]),
        "",
    ]
    reference = record.get("reference")
    if reference:
        lines += [f"{reference['equal_count']} of {len(reference['units'])} units equal the archived "
                  f"`{reference['execution']['backend']}` measurements of `{reference['record']}` "
                  f"(sha256 `{reference['sha256'][:12]}`) at the logs' printed precision.", ""]
    lines += [
        "## Fleet jobs",
        "",
        *_table(["Fleet job", "Run", "Units", "Instance", "State", "Job elapsed (s)"],
                [[f"`{job['job_id']}`", job["run"], str(job["unit_count"]),
                  f"{job.get('instance_type')} {job.get('lifecycle')}", str(job.get("state")),
                  str(job.get("elapsed_seconds"))] for job in record["jobs"]]),
        "",
    ]
    identity = record.get("runner_identity")
    control = record.get("workstation_control")
    shared = [uid for uid in control["units"] if uid in first["units"]] if control else []
    if identity:
        comparison = identity["engine_build_comparison"] or {}
        fleet_banner = identity["ngspice_banner"] + ["-"]
        client_banner = identity["client_ngspice_banner"] + ["-", "-"]
        lines += [
            "## Runner identity",
            "",
            *_table(["Fact", "Fleet runner", "Workstation control"],
                    [["ngspice binary SHA-256", _code(identity["ngspice_binary_sha256"]),
                      _code(identity["client_ngspice_binary_sha256"])],
                     ["ngspice banner", fleet_banner[0], client_banner[0]],
                     ["Solver build in the banner", fleet_banner[1], client_banner[1]],
                     ["Runner klt", _code(identity["runner_klt_version"]),
                      _code(control["execution"]["worker_klt_version"]) if control else "-"],
                     ["Worker pool", _code(runner["max_workers"]),
                      _code(control["execution"]["max_workers"]) if control else "-"],
                     ["Thread pin read by ngspice",
                      _code(next(iter(first["units"].values()))["spiceinit"]),
                      _code(next(iter(control["units"].values()))["spiceinit"]) if control else "-"],
                     ["CPU", identity["cpu_model"] or "-", "-"]]),
            "",
            f"Banner comparison: `{comparison.get('status')}`; binary digest: `{comparison.get('digest')}`.",
            "",
        ]
    if control and shared:
        ratios = [first["units"][uid]["duration_s"] / control["units"][uid]["duration_s"] for uid in shared]
        span = f"{min(ratios):.2f}" if max(ratios) == min(ratios) else f"{min(ratios):.2f} to {max(ratios):.2f}"
        lines += [
            "## Workstation control",
            "",
            *_table(["Unit", "Fleet (s)", "Workstation (s)", "Timesteps, fleet and workstation"],
                    [[f"`{uid}`", str(first["units"][uid]["duration_s"]), str(control["units"][uid]["duration_s"]),
                      f"{first['units'][uid]['log']['data_rows']} / {control['units'][uid]['log']['data_rows']}"]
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
            f"The same decks without `options.ngspice_init`, one job of {len(unpinned['units'])} on "
            f"{unpinned['instance_type']}:",
            "",
            *_table(["Unit", "Pinned complete (s)", "Unpinned status", "Unpinned budget (s)",
                     "LTE prints, unpinned and pinned"],
                    [[f"`{uid}`", str(first["units"][uid]["duration_s"]), row["status"], str(row["duration_s"]),
                      f"{row['log']['reference_values']} / {first['units'][uid]['log']['reference_values']}"]
                     for uid, row in unpinned["units"].items() if uid in first["units"]]),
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
