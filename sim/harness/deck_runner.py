"""The deck-runner lifecycle the ``klt sim`` deck experiments share.

One record is ``plan()``'s decks, each a circuit body and one or more ``klt
sim`` requests, carried from the working tree to a published record:

1. ``stage`` writes a deck's files and request(s) write-once under
   ``corners/<record-id>/<deck>/``;
2. ``submit`` sends each request to the batch fleet and saves its report;
3. ``run`` reads every saved report back, then ``finish`` renders the record
   (``render_only``) and stores the run (``evidence_store.publish_for_runner``).

The contract every driver in the family keeps, wherever a check is added
here once (the ``88ec26f6`` checks, landed in one copy before this module):

* a resume never rewrites the inputs of a saved report. A deck directory
  without a report for any request is staged afresh; one with a request
  report is regenerated and must be identical;
* the recorded input hashes must match the checkout before anything recorded
  is reused: ``checked_snapshot`` hashes the inputs and builds the netlist
  snapshot from those very bytes, so a snapshot can never come from a
  different tree than the one that was verified;
* ``--resume``, ``--render`` and ``--correct`` refuse a changed input, a deck
  outside the recorded plan or a malformed provenance before a deck is staged
  and before a byte is written; ``--resume`` also refuses a different PDK
  (``--render`` checks the input hashes only, not the PDK revision);
* ``--correct`` reads the published manifest's provenance and reports, never
  the files a partial cleanup left in the run directory.

A driver plugs in by passing its own module as ``runner``. The lifecycle
reads ``runner.M`` (``plan``, ``report_paths``, ``load_deck``, ``ISSUE``,
``EXPERIMENT``, ``BM.KLT_CMD``), ``runner.DECKS.snapshot``, ``runner.RENDER.render``,
``runner.THIS_DIR`` and ``runner.REPO_ROOT`` live, and calls five hooks on it:

* ``inputs(pdk=None)`` -- ``{recorded key: file}``, the files a record is hashed on;
* ``provenance_extras(pdk, *extra)`` -- what the experiment records beyond the common fields;
* ``evidence_problem(res)`` -- why a deck's saved reports are not evidence, else ``None``;
* ``request_units(deck, pdk, *extra, bdir)`` -- the deck's staged files and its request units;
* ``saved_results(root, names)`` -- the recorded decks' saved reports a render reads.

It also reaches the driver's own ``provenance``, ``stage``, ``submit``,
``finish`` and ``run_dir_for_rendering`` through the module, so each stays a
name a test can patch on the driver. The lifecycle passes driver-specific
``*extra`` arguments after ``pdk`` (the breakdown parameters for
run3-pad-source-cell and breakdown-detect). ``stage(deck, pdk, *extra, bdir)``
returns the request units or ``None`` if saved inputs would change. ``pdk`` is the
resolved PDK where an input lives outside the repository (run3-test-path's
pad library) and ``None`` elsewhere.

A deck has a mapping of request units ``{suffix: request}``: one empty suffix
for a single-request deck, one suffix per process corner for a Monte Carlo
deck. The request is ``request<suffix>.json``, the report
``report<suffix>.json`` (``.gz`` for a deck that says so with ``mc``), the
fleet's scratch ``.work/klt<suffix>``. Split decks expose ``request_suffixes`` so
the runner can select their stored reports without rebuilding the deck.

Outside that family, the five compact macro drivers (``sim/compact-macro-bias``,
``-disturb``, ``-yield``, ``-read`` and ``-periphery``) stage one directory
``<kind>-<process>`` at a time (the periphery's one kind is ``top``) and share
their write-once policies here. Each opens a run with ``write_run_provenance``
and sends every staged request to the fleet with ``submit_and_persist``: the
campaign's absolute deadline, the capacity wait and retry budget, the refusal
marker and the save-before-grade order live here, and each driver passes its
own ``SUBMIT_ERROR`` name. ``finalize_stopped`` is what the yield and disturb
recorders apply to a stopped driver's decks; each passes its own driver module
and the name of the report digest it keys on, so the skip conditions and the
order of writes are changed here once.

stdlib only; needs ``klt`` on PATH for a real submit.
"""

from __future__ import annotations

import gzip
import hashlib
import json
import os
import shutil
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from contextlib import nullcontext
from pathlib import Path
from tempfile import TemporaryDirectory

from harness import corners
from harness import evidence_store as ES
from harness import klt as K
from harness import report as R

def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def klt_version(runner) -> str:
    """What `klt --version` prints; "unknown" when the command fails."""
    try:
        return subprocess.run([*runner.M.BM.KLT_CMD, "--version"], capture_output=True, text=True,
                              timeout=30, check=True).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        return "unknown"


def gzipped(deck) -> bool:
    """A Monte Carlo deck stores its reports gzipped (``deck.mc``); a deck that says nothing stores plain JSON."""
    return bool(getattr(deck, "mc", False))


def request_suffixes(deck) -> tuple[str, ...]:
    """The request names of a planned deck, without building it."""
    return getattr(deck, "request_suffixes", ("",))


def has_report(bdir: Path, suffix: str, gz: bool = False) -> bool:
    """Whether one request unit of a deck holds its saved report."""
    return (bdir / f"report{suffix}.json{'.gz' if gz else ''}").is_file()


# ---------------------------------------------------------------------------
# Provenance
# ---------------------------------------------------------------------------

def run_inputs(runner, pdk, deck_names):
    """Include optional DUTs only for the decks named in this run's provenance."""
    if hasattr(runner, "inputs_for_decks"):
        return runner.inputs_for_decks(pdk, deck_names)
    return runner.inputs(pdk)


def input_hashes(runner, pdk=None, deck_names=()) -> dict[str, str]:
    """``{recorded key: sha256}`` of the files a record's evidence is hashed on."""
    return {key: sha256(path) for key, path in run_inputs(runner, pdk, deck_names).items()}


def recorded_decks(runner, prov: dict) -> list[str]:
    """The decks ``run-provenance.json`` names: a nonempty list of distinct decks of the plan."""
    names = prov.get("decks")
    known = {d.name for d in runner.M.plan()}
    if not isinstance(names, list) or not names or any(n not in known for n in names) or len(names) != len(set(names)):
        raise ValueError("expected a nonempty list of distinct experiment decks in run-provenance.json")
    return names


def checked_snapshot(runner, prov: dict, pdk=None) -> str:
    """Hash the very bytes used in the snapshot, including when finishing a deferred run."""
    sources = run_inputs(runner, pdk, prov.get("decks", ()))
    inputs = {path: path.read_bytes() for path in sources.values()}
    current = {key: hashlib.sha256(inputs[path]).hexdigest() for key, path in sources.items()}
    recorded = prov.get("inputs")
    if not isinstance(recorded, dict):
        raise ValueError("missing input hashes in run-provenance.json")
    changed = sorted(k for k in current.keys() | recorded.keys() if k not in current or current[k] != recorded.get(k))
    if changed:
        raise ValueError(f"run-provenance.json input hashes differ for {', '.join(changed)}")
    return runner.DECKS.snapshot(inputs)


def provenance(runner, pdk, *extra, decks, issue=None) -> str:
    """``run-provenance.json``: the fields every deck experiment records, then the experiment's own.

    The experiment's extras name what the common fields do not; one of the
    common names would replace the recorded value, so none may be reused.
    """
    names = [d.name for d in decks]
    return json.dumps({
        "git_sha": R.git_short_sha(runner.REPO_ROOT),
        "dirty": R.git_is_dirty(runner.REPO_ROOT, ignore=(runner.THIS_DIR / "corners",)),
        "issue": runner.M.ISSUE if issue is None else issue, "klt_version": klt_version(runner),
        "pdk": {"variant": pdk.variant, "revision": pdk.revision},
        "inputs": input_hashes(runner, pdk, names), "decks": names,
        **runner.provenance_extras(pdk, *extra),
    }, indent=2, sort_keys=True) + "\n"


def write_run_provenance(root: Path, here: Path, driver: Path, paths, selection: dict, *,
                         input_hashes: dict | None = None, parent_drivers: dict | None = None) -> None:
    """Write a compact macro run's ``provenance.json``, announcing the run id first.

    ``root`` is the run directory, named by the run id; ``here`` the tree
    checked for uncommitted changes and ``driver`` the submitting script;
    ``paths`` the resolved PDK. ``selection`` is what the driver chose to run
    and ``input_hashes`` the extra files it hashed, both recorded in the given
    order, as is ``parent_drivers`` (``{recorded key: script}``). A missing
    ``klt`` or an existing file raises: there is no fallback version here,
    unlike ``provenance``.
    """
    record = {
        "run": root.name,
        "backend": "batch",
        **selection,
        "revision": paths.revision,
        "variant_dir": str(paths.variant_dir),
        "models": {f.name: sha256(f) for f in (paths.design_ngspice, paths.sm141064, paths.smbb000149)},
        **(input_hashes or {}),
        "dirty": R.git_is_dirty(here),
        "driver": sha256(driver),
        **{key: sha256(path) for key, path in (parent_drivers or {}).items()},
        "klt": subprocess.check_output(["klt", "--version"], text=True).strip(),
    }
    print(f"Run {root.name}", flush=True)
    R.write_once(root / "provenance.json", json.dumps(record, indent=2))


# ---------------------------------------------------------------------------
# Execution
# ---------------------------------------------------------------------------

def persist(bdir: Path, suffix: str, report: dict, *, gz: bool = False) -> None:
    """Write ONE parsed klt report write-once in its committed form with its sha256 sidecar."""
    text, full_sha = R.klt_report_payload(report, indent=2)
    plain = bdir / f"report{suffix}.json"
    compressed = plain.with_suffix(".json.gz")
    digest = plain.with_suffix(".json.sha256")
    for path in (plain, compressed):
        if path.exists():
            raise FileExistsError(f"refusing to overwrite existing evidence file: {path}")
    if gz:
        with compressed.open("xb") as output, gzip.GzipFile(fileobj=output, mode="wb", mtime=0) as fh:
            fh.write(text.encode())
    else:
        R.write_once(plain, text)
    # A report moved away from its request name can leave its old checksum behind.
    digest.unlink(missing_ok=True)
    R.write_once(digest, full_sha + "\n")


def finalize_stopped(root: Path, provenance: dict, paths, bench, report_digest: str) -> None:
    """The driver has ended: every deck without a report is staged, if it never was, and marked unsent.

    ``bench`` is the stopped driver's module and ``report_digest`` the name of
    the sidecar it leaves after a report is completely saved (``persist``'s
    ``report.json.sha256``). The decks are ``provenance["benches"]`` by
    ``corners.MOS_CORNERS``, one directory ``<kind>-<process>`` each. A deck
    holding the digest or the driver's own ``bench.SUBMIT_ERROR`` is left as
    it is; one staged without either gets only the marker; one never staged is
    built by ``bench.deck`` and written as the driver writes it, then marked.
    Every write is ``write_once``, so a repeated call writes nothing.
    """
    for kind in provenance["benches"]:
        for process in corners.MOS_CORNERS:
            d = root / f"{kind}-{process}"
            if (d / report_digest).is_file() or (d / bench.SUBMIT_ERROR).is_file():
                continue
            if not (d / "request.json").is_file():
                body, request = bench.deck(
                    process, kind, provenance["variant_dir"], provenance["backend"],
                    provenance["temperatures_c"], paths,
                )
                R.write_once(d / "body.spice", body)
                R.write_once(d / "request.json", json.dumps(request, indent=2))
            R.write_once(
                d / bench.SUBMIT_ERROR,
                json.dumps({"error": None, "diagnostic": "the driver ended before this request was sent"}, indent=2),
            )


def submit_and_persist(directory: Path, request: dict, backend: str, env: dict, deadline: float,
                       submit_error: str) -> dict | None:
    """One staged compact macro request to the batch fleet, its report saved; -> the report, or None.

    ``request.json`` is written first (indent 2, no trailing newline, write-once),
    then the campaign's absolute ``deadline`` (``time.monotonic`` seconds) is
    checked: a request whose turn came after it is never sent. A sent request
    waits 600 s for capacity and retries within the budget that is left, which
    is never negative. ``submit_error`` is the driver's own marker name.
    -> the parsed report once ``persist`` has saved it gzipped with its digest,
    or ``None`` after that marker was written: the budget was spent, klt
    returned no report, or the report carries an error, so the record can count
    the deck as missing. A failed or partial report without one is saved and
    returned for the caller to grade.
    """
    path = directory / "request.json"
    R.write_once(path, json.dumps(request, indent=2))
    if time.monotonic() > deadline:
        failure = {"error": None, "diagnostic": "submit budget spent before this request was sent"}
        R.write_once(directory / submit_error, json.dumps(failure, indent=2))
        print(f"{directory.name} not sent: submit budget spent", flush=True)
        return None
    result, diagnostic = K.run_klt(
        path, directory / ".work", backend, env=env, capacity_wait_s=600,
        retry=K.RetryPolicy(max_submits=10_000, base_s=60, max_s=600,
                            budget_s=max(0.0, deadline - time.monotonic()), backoff=True),
    )
    if result is None or K.error_of(result):
        # Keep the refusal, so the record can count these corners as missing.
        failure = {"error": K.error_of(result or {}), "diagnostic": diagnostic}
        R.write_once(directory / submit_error, json.dumps(failure, indent=2))
        print(f"{directory.name} submission failed:\n{diagnostic}", flush=True)
        if result is not None:
            print(json.dumps(failure["error"], indent=2), flush=True)
        return None
    persist(directory, "", result, gz=True)
    return result


def stage(runner, deck, pdk, *extra, bdir: Path, fill_saved: bool = False) -> dict[str, dict] | None:
    """Write the deck's files and request(s); -> {suffix: request}, or None.

    A resume never rewrites the inputs of a saved report. When the deck
    already holds one, its files are regenerated and must be identical
    (None if they are not). A deck directory without any report is an
    interrupted attempt and is staged afresh. Under a saved report a missing
    file counts as changed too, unless ``fill_saved``: it is then written and
    nothing else is touched (run3-pad-source-cell resumes a Monte Carlo deck
    whose missing request is the unit still to collect).
    """
    files, units = runner.request_units(deck, pdk, *extra, bdir)
    files = {**files, **{f"request{sfx}.json": json.dumps(req, indent=2) + "\n" for sfx, req in units.items()}}
    if R.report_paths(bdir, suffixes=units):
        for name, text in files.items():
            path = bdir / name
            if path.is_file():
                if path.read_bytes() != text.encode():
                    return None
            elif not fill_saved or path.exists():
                return None
        for name, text in files.items():
            if not (bdir / name).exists():
                R.write_once(bdir / name, text)
        return dict(units)
    if bdir.exists():
        unexpected = runner.M.report_paths(bdir)
        if unexpected:
            print(f"   {deck.name}: restaging without a request report; removing unexpected "
                  + ", ".join(path.name for path in unexpected), file=sys.stderr)
        shutil.rmtree(bdir)        # an attempt without a report for any request
    for name, text in files.items():
        R.write_once(bdir / name, text)
    return dict(units)


def submit(runner, deck, bdir: Path, suffix: str = "") -> tuple[str, str | None]:
    """One request to the batch fleet (its own capacity wait); -> (status, error)."""
    t0 = time.time()
    report, err = K.run_klt(bdir / f"request{suffix}.json", bdir / ".work" / f"klt{suffix}", None,
                            klt_cmd=runner.M.BM.KLT_CMD, retry=K.BACKOFF)
    status = "submit-error"
    if report is not None:
        status = report.get("status", "error")
        if status not in ("pass", "pass_partial") and report.get("error"):
            err = err or json.dumps(report["error"])[:2000]
        persist(bdir, suffix, report, gz=gzipped(deck))
    remote = ((report or {}).get("environment") or {}).get("remote")
    job = ", ".join(K.remote_job_ids([remote]))
    print(f"   {deck.name}{suffix}: {status} ({time.time() - t0:.0f}s, job {job})"
          + (f" ERROR {str(err)[:300]}" if err and status not in ("pass", "pass_partial") else ""),
          flush=True)
    if status not in ("pass", "pass_partial") and not R.report_paths(bdir, suffixes=request_suffixes(deck)):
        R.write_once(bdir / f"submit-error{suffix}.txt", str(err) + "\n")
    return status, err


def selected_decks(runner, only: str | None) -> list:
    """The planned decks `--only` names, or the whole plan when the option is absent.

    An option that names no deck (empty, or separators alone) is refused: read
    as absent it would submit every deck.
    """
    plan = list(runner.M.plan())
    if only is None:
        return plan
    names = {x.strip() for x in only.split(",")} - {""}
    if not names:
        raise ValueError(f"--only {only!r} names no deck")
    unknown = names - {d.name for d in plan}
    if unknown:
        raise ValueError(f"unknown deck(s) {sorted(unknown)}")
    return [d for d in plan if d.name in names]


def run(runner, pdk, args, *extra) -> int:
    """Stage, submit and read back the selected decks; write the record unless deferred.

    A runner may supply a ``preflight(decks) -> int`` hook. It is called with
    the very decks this run goes on to stage (on a resume, those already saved
    too), before a run directory is made, and a nonzero return refuses the run.
    """
    rid = args.resume or R.allocate_record_id(runner.THIS_DIR, runner.REPO_ROOT)
    root = runner.THIS_DIR / "corners" / rid
    record = runner.THIS_DIR / "records" / f"{rid}.md"
    if record.exists():
        print(f"ERROR: record {rid} already exists; start a new record", file=sys.stderr)
        return 2
    try:
        decks = selected_decks(runner, args.only)
    except ValueError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2
    os.environ["PDK_ROOT"] = str(pdk.variant_dir.parent)   # stage the exact resolved model tree
    if args.resume:
        try:
            prov = json.loads((root / "run-provenance.json").read_text())
            checked_snapshot(runner, prov, pdk)
            if prov["pdk"] != {"variant": pdk.variant, "revision": pdk.revision}:
                raise ValueError("PDK differs from the recorded PDK")
            names = recorded_decks(runner, prov)
            if args.only is not None and any(d.name not in names for d in decks):
                raise ValueError("requested deck is outside the recorded plan")
            decks = [d for d in decks if d.name in names]
        except (OSError, ValueError, KeyError) as exc:
            print(f"ERROR: cannot resume {rid}: {exc}", file=sys.stderr)
            return 2
    rc = runner.preflight(decks) if hasattr(runner, "preflight") else 0
    if rc:
        return rc
    if not args.resume:
        root.mkdir(parents=True, exist_ok=False)
        R.write_once(root / "run-provenance.json", runner.provenance(pdk, *extra, decks))
    print(f"== record {rid}: {len(decks)} deck(s)")
    results, todo, rc, failed = {}, [], 0, set()
    for deck in decks:
        bdir = root / deck.name
        units = runner.stage(deck, pdk, *extra, bdir)
        if units is None:
            print(f"ERROR: {deck.name} holds a saved report whose deck or request would change; a resume "
                  "never rewrites one -- start a new record", file=sys.stderr)
            return 2
        saved = R.report_paths(bdir, suffixes=units)
        if saved:
            res = runner.M.load_deck(deck.name, bdir)
            if not res.ok:
                print(f"ERROR: {deck.name} holds a report that did not pass ({res.status}); a resume never "
                      "rewrites one -- start a new record", file=sys.stderr)
                return 2
            saved_names = {path.name.removesuffix(".gz") for path in saved}
            missing = [sfx for sfx in units if f"report{sfx}.json" not in saved_names]
            if not missing:
                results[deck.name] = res
                print(f"   {deck.name}: {res.status} (saved report reused)", flush=True)
                continue
            todo.append((deck, bdir, missing))
            continue
        todo.append((deck, bdir, list(units)))
    t_start = time.time()
    with ThreadPoolExecutor(max_workers=args.workers) as ex:      # fleet submits, not local simulation
        futures = {ex.submit(runner.submit, deck, bdir, suffix): deck
                   for deck, bdir, suffixes in todo for suffix in suffixes}
        for fut in futures:
            status, _err = fut.result()
            if status not in ("pass", "pass_partial"):
                rc = 1
                failed.add(futures[fut].name)
        for deck, bdir, _suffixes in todo:      # every report of a deck is on disk before it is read
            results[deck.name] = runner.M.load_deck(deck.name, bdir)
            if getattr(results[deck.name], "unconverged", ()):   # klt passes such a unit; it is still not evidence
                rc = 1
                failed.add(deck.name)
    print(f"== record {rid}: {len(results)} deck result(s) in {time.time() - t_start:.0f}s", flush=True)
    if failed:
        print(f"ERROR: deck(s) without a passing report: {', '.join(sorted(failed))}; the record is NOT "
              "written -- fix the cause, `--resume` this record id, or start a new record", file=sys.stderr)
        return rc
    if args.defer:
        return rc          # the reports stay under corners/<rid>; --render and --publish finish the record
    rc |= runner.finish(rid, args.note, complete=args.only is None, pdk=pdk)
    return rc


def finish(runner, rid: str, note: str | None, complete: bool = True, *, pdk=None) -> int:
    """Write the record from the run directory's saved reports, then publish the run."""
    rc = render_only(runner, rid, note, complete, pdk=pdk)
    if rc:
        return rc
    return ES.publish_for_runner(runner.M.EXPERIMENT, rid, runner.THIS_DIR / "corners" / rid, runner.REPO_ROOT)


def publish(runner, rid: str) -> int:
    """Store a rendered, unpublished run; the record and the snapshot must already exist."""
    if not (runner.THIS_DIR / "records" / f"{rid}.md").is_file():
        print(f"ERROR: records/{rid}.md does not exist; --render first", file=sys.stderr)
        return 2
    return ES.publish_for_runner(runner.M.EXPERIMENT, rid, runner.THIS_DIR / "corners" / rid, runner.REPO_ROOT)


def run_dir_for_rendering(runner, rid: str, *, store_dest: Path | None = None, extra_names=()) -> Path:
    """Read an unpublished run from its directory and a published run from its manifest.

    A published run is fetched back selectively -- its provenance and each
    deck's report and any named experiment-specific inputs -- because the whole run is
    thousands of objects, one `klt artifact get` each. For a correction, the
    caller supplies a fresh ``store_dest`` so every file the loader sees
    comes from this fetch of the published manifest.
    """
    root = runner.THIS_DIR / "corners" / rid
    manifest = ES.manifest_path(runner.REPO_ROOT, runner.M.EXPERIMENT, rid)
    if store_dest is None and not manifest.is_file():
        return root
    stored = {e["name"] for e in json.loads(manifest.read_text())["entries"]}
    names = stored.intersection(extra_names)
    provenance_name = "run-provenance.json"
    plan = {deck.name: deck for deck in runner.M.plan()}
    if store_dest is not None:
        root = ES.fetch_run(runner.M.EXPERIMENT, rid, runner.REPO_ROOT, dest=store_dest, names={provenance_name})
        recorded = recorded_decks(runner, json.loads((root / provenance_name).read_text()))
        for name in recorded:
            suffixes = request_suffixes(plan[name])
            reports = R.select_report_names(stored, suffixes, prefix=f"{name}/")
            if len(reports) != len(suffixes):
                raise ValueError(f"{name}: missing request report in the published manifest")
            names.update(reports)
        return ES.fetch_run(runner.M.EXPERIMENT, rid, runner.REPO_ROOT, dest=root, names=names)
    names.add(provenance_name)
    for deck in plan.values():
        names.update(R.select_report_names(stored, request_suffixes(deck), prefix=f"{deck.name}/"))
    return ES.run_dir_for_reading(runner.M.EXPERIMENT, rid, runner.REPO_ROOT, root, names=names)


def render_only(runner, rid: str, note: str | None, complete: bool = True, *,
                correction: bool = False, pdk=None) -> int:
    """Render the recorded inputs. A correction cites the original manifest and frozen snapshot."""
    record = runner.THIS_DIR / "records" / f"{rid}.md"
    if correction:
        if not record.is_file() or not ES.manifest_path(runner.REPO_ROOT, runner.M.EXPERIMENT, rid).is_file():
            print(f"ERROR: correction requires a published record and manifest for {rid}", file=sys.stderr)
            return 2
    elif record.exists():
        print(f"ERROR: record {rid} already exists", file=sys.stderr)
        return 2
    try:
        with TemporaryDirectory() if correction else nullcontext() as dest:
            root = runner.run_dir_for_rendering(rid, store_dest=Path(dest) if dest else None)
            prov = json.loads((root / "run-provenance.json").read_text())
            snapshot = checked_snapshot(runner, prov, pdk)
            names = recorded_decks(runner, prov)
            results = runner.saved_results(root, names)
        for res in results.values():
            problem = runner.evidence_problem(res)
            if problem:
                raise ValueError(problem)
        if not results:
            raise ValueError("no deck report")
        snap = runner.THIS_DIR / "netlist-snapshots" / f"{rid}.spice"
        if snap.exists() or correction:
            if snap.read_bytes() != snapshot.encode():
                raise ValueError(f"snapshot for {rid} differs from the verified run inputs")
        output_id = R.allocate_record_id(runner.THIS_DIR, runner.REPO_ROOT) if correction else rid
        cite = {"supersedes": rid} if correction else {}      # a correction's renderer cites the run it re-analyses
        content = runner.RENDER.render(output_id, results, prov, note,
                                       complete=complete and len(results) == len(names), **cite)
        if not snap.exists():
            R.write_once(snap, snapshot)
        record = runner.THIS_DIR / "records" / f"{output_id}.md"
        record.parent.mkdir(parents=True, exist_ok=True)
        with record.open("x") as output:
            output.write(content)
    except (OSError, ValueError, KeyError, ES.EvidenceStoreError) as exc:
        print(f"ERROR: cannot render {rid}: {exc}", file=sys.stderr)
        return 1
    print(f"rendered {record} from {len(results)} saved deck reports")
    return 0
