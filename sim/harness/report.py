"""Record-id allocation, git provenance, the append-only record writer, the
committed form of a klt report (written by ``klt_report_payload``, read back
by ``read_report`` / ``report_paths`` and collected into a deck result by
``load_deck_reports``), and the shared ``--check`` / write driver of the
generated-bench CLIs.

Ports the shape of gf180-bandgap's ``sim/harness/report.py``: a
``<record-id>`` is ``<YYYYMMDD>-<HHMMSS>-<short-git-sha>``; nothing under
``records/``, ``netlist-snapshots/`` or ``corners/`` is ever overwritten.
"""

from __future__ import annotations

import gzip
import hashlib
import json
import os
import re
import subprocess
import sys
import tempfile
import time
from collections.abc import Iterable
from datetime import datetime, timezone
from pathlib import Path


def git_short_sha(repo_root: Path | None = None) -> str:
    try:
        out = subprocess.run(
            ["git", "rev-parse", "--short=7", "HEAD"],
            cwd=repo_root,
            capture_output=True,
            text=True,
            timeout=10,
            check=True,
        )
        return out.stdout.strip() or "nogit"
    except (OSError, subprocess.SubprocessError):
        return "nogit"


def git_is_dirty(repo_root: Path | None = None, ignore: tuple[Path, ...] = ()) -> bool:
    """Whether the checkout differs from HEAD: a modified tracked file, or an untracked one.

    ``ignore`` names directories under ``repo_root`` whose contents do not
    count. A deck experiment passes its run directory: an earlier run's saved
    reports are not a change to the sources a record is hashed on, and without
    this a second run in one checkout would read as dirty.
    """
    root = Path(repo_root).resolve() if repo_root else Path.cwd()
    inside = [Path(path).resolve() for path in ignore]       # a directory outside the checkout has nothing to exclude
    excludes = [f":(exclude){path.relative_to(root).as_posix()}" for path in inside if path.is_relative_to(root)]
    try:
        out = subprocess.run(
            ["git", "status", "--porcelain", *(["--", ".", *excludes] if excludes else [])],
            cwd=repo_root,
            capture_output=True,
            text=True,
            timeout=10,
            check=True,
        )
        return bool(out.stdout.strip())
    except (OSError, subprocess.SubprocessError):
        return False


def allocate_record_id(experiment_dir: Path, repo_root: Path | None = None) -> str:
    """Mint a `<YYYYMMDD>-<HHMMSS>-<sha>` id, unique within experiment_dir.

    Retries a second later on the (very unlikely) collision case rather than
    silently reusing an id -- records/netlist-snapshots/corners are
    append-only, so a re-used id would look like an edit-in-place.
    """
    sha = git_short_sha(repo_root)
    records_dir = experiment_dir / "records"
    for _ in range(5):
        now = datetime.now(timezone.utc)
        record_id = f"{now:%Y%m%d}-{now:%H%M%S}-{sha}"
        if not (records_dir / f"{record_id}.md").exists():
            return record_id
        time.sleep(1.1)
    raise RuntimeError("could not allocate a unique record-id after 5 attempts")


def write_once(path: Path, content: str) -> None:
    """Install the whole file or none of it, never over an existing one.

    A process stopped partway through leaves ``path`` absent, never truncated.
    """
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        raise FileExistsError(f"refusing to overwrite existing evidence file: {path}")
    with tempfile.TemporaryDirectory(dir=path.parent) as tmp:
        draft = Path(tmp) / path.name
        draft.write_text(content)
        os.link(draft, path)


def git_out(repo_root: Path, *args: str) -> str:
    """Stripped stdout of ``git -C repo_root <args>`` ("" on any failure)."""
    return subprocess.run(["git", "-C", str(repo_root), *args], capture_output=True, text=True).stdout.strip()


def write_or_check_outputs(outputs: dict[Path, str], repo_root: Path, check: bool) -> int:
    """The ``--check`` / write driver of a generated-bench CLI (make_bench.py).

    ``outputs`` maps each generated file to the text it must hold. ``check``
    is False: write every file (creating its directory) and print
    ``wrote: <path relative to repo_root>``. ``check`` is True: write nothing,
    print ``DRIFT: <rel>`` to stderr for every file that is missing or differs
    from a fresh generation. -> the process exit status: 1 on any drift in
    check mode, else 0. Mirrors design/tools/xschem_emit.py's write_or_check
    under the plainer wording these CLIs always printed (issue #717).
    """
    rc = 0
    for path, text in outputs.items():
        rel = path.relative_to(repo_root)
        if check:
            if not path.exists() or path.read_text() != text:
                print(f"DRIFT: {rel}", file=sys.stderr)
                rc = 1
        else:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text)
            print(f"wrote: {rel}")
    return rc


# ---------------------------------------------------------------------------
# The committed form of a klt report
# ---------------------------------------------------------------------------

#: The two `coverage` members that are per-measurement id lists rather than
#: results. Everything else under `coverage` (the counters, the booleans, the
#: short `skipped`/`unknown`/`nothing_checked_reasons` lists) is kept verbatim.
COVERAGE_ID_KEYS = ("checked", "inapplicable")

#: Marker left in place of an elided list. It names the count, so the committed
#: report still answers every question the list itself answered on these
#: characterization benches -- where `measurements_with_limits` is 0 and every
#: `inapplicable` entry carries the single reason `characterization_without_limits`.
ELISION_MARKER = "<{n} entries elided by sim/harness/report.py elide_coverage()>"


def elide_coverage(report: dict) -> dict:
    """Return a deep copy of a klt report with the coverage id lists elided.

    `coverage.checked` and `coverage.inapplicable` run to tens of thousands of
    entries per report -- one per (corner x declared measurement) -- and on a
    characterization bench they carry nothing the rest of the report does not:
    every `checked` id is a `.../observation` suffix over the measurements
    already in `measurements`, and with `measurements_with_limits: 0` every
    `inapplicable` entry carries the one reason `characterization_without_limits`.
    They are replaced by `ELISION_MARKER`, which keeps the count; every
    measurement value, corner status, diagnostic, `environment`, `provenance`
    and coverage counter is left untouched.

    `measurements_with_limits` stays in the committed report, so a bench that
    ever does declare limits -- where `inapplicable` would carry varied reasons
    worth keeping -- is visible in the evidence rather than silently elided.

    Pair this with the full report's sha256 (`klt_report_payload`) so the
    elision stays auditable.
    """
    r = json.loads(json.dumps(report))
    cov = r.get("coverage")
    if isinstance(cov, dict):
        for k in COVERAGE_ID_KEYS:
            v = cov.get(k)
            if isinstance(v, list):
                cov[k] = ELISION_MARKER.format(n=len(v))
    return r


def coverage_is_elided(report: dict) -> bool:
    """True when `report` is already in the committed, elided form.

    Decided structurally -- a present coverage id value that is not a list has
    been replaced by an elision marker -- never by matching the marker text:
    reports committed before the marker moved here carry an older
    `run_bench.py slim()` marker. A report with no `coverage` key, or with
    both id keys still lists (including empty ones), was not elided and a
    full-text digest of it is still attestable.
    """
    cov = report.get("coverage")
    return isinstance(cov, dict) and any(k in cov and not isinstance(cov[k], list) for k in COVERAGE_ID_KEYS)


def klt_report_payload(report: dict, *, indent: int | None = 2,
                       separators: tuple[str, str] | None = None) -> tuple[str, str]:
    """-> (text of the coverage-elided report to commit, sha256 of the full text).

    Both texts are serialised with the same options and a trailing newline, so
    the digest commits to exactly the bytes the runner would have written had
    it not elided -- that is what makes the elision auditable against a
    re-fetched report.
    """
    def dump(obj: dict) -> str:
        return json.dumps(obj, indent=indent, separators=separators) + "\n"

    return dump(elide_coverage(report)), hashlib.sha256(dump(report).encode()).hexdigest()


def read_report(path: Path) -> dict:
    """-> the parsed JSON of a saved klt report, read through gzip for a `.gz` path."""
    if path.suffix == ".gz":
        with gzip.open(path, "rt") as fh:
            return json.load(fh)
    return json.loads(path.read_text())


def select_report_names(available: set[str], suffixes: Iterable[str], *, prefix: str = "") -> list[str]:
    """Select one report per request, preferring plain JSON when both encodings exist."""
    selected = []
    for suffix in suffixes:
        plain = f"{prefix}report{suffix}.json"
        if plain in available:
            selected.append(plain)
        elif (compressed := plain + ".gz") in available:
            selected.append(compressed)
    return sorted(selected)


def report_paths(bdir: Path, *, suffixes: Iterable[str] | None = None) -> list[Path]:
    """Find saved klt reports, optionally limited to the deck's request suffixes."""
    if not bdir.is_dir():
        return []
    if suffixes is not None:
        available = {path.name for path in bdir.iterdir() if path.is_file()}
        return [bdir / name for name in select_report_names(available, suffixes)]
    return sorted(p for p in bdir.iterdir() if re.fullmatch(r"report.*\.json(\.gz)?", p.name))


def load_deck_reports(res, bdir: Path, rows_of, *, suffixes: Iterable[str] = ("",), job_metadata=None):
    """Fill ``res``, an experiment's empty deck result for the deck ``res.name``, from the saved reports under ``bdir``.

    The one body behind the deck experiments' ``load_deck``: each hands in its
    own result (``name``, ``status`` of ``missing``, ``jobs``, ``rows``) and
    row decoder ``rows_of(deck, report)``, the deck's request ``suffixes`` and,
    where it records more per job, ``job_metadata(report)``. -> ``res`` itself;
    a submit error is carried, not raised.

    * one job per report read, in ``report_paths`` order: ``{status, remote,
      error, file, engine}`` then what ``job_metadata(report)`` adds; its rows
      are ``rows_of(res.name, report)``;
    * a report that cannot be read (``OSError`` / ``ValueError``) is a
      four-field ``unreadable`` job carrying the error text, and the deck is
      ``error``;
    * the deck status starts ``missing``: a report that did not pass sets it to
      its own (``error`` without one), a passing one only while it is still
      ``missing``;
    * a saved ``submit-error.txt`` is the deck's one job (status
      ``submit-error``, with ``job_metadata(None)``) only when no report was
      found.
    """
    extras = job_metadata or (lambda _report: {})
    for path in report_paths(bdir, suffixes=suffixes):
        try:
            report = read_report(path)
        except (OSError, ValueError) as exc:
            res.jobs.append({"status": "unreadable", "remote": None, "error": str(exc), "file": path.name})
            res.status = "error"
            continue
        env = report.get("environment") or {}
        res.jobs.append({"status": report.get("status", "?"), "remote": env.get("remote"), "error": None,
                         "file": path.name, "engine": env.get("engine_version"), **extras(report)})
        res.rows.extend(rows_of(res.name, report))
        if report.get("status") not in ("pass", "pass_partial"):
            res.status = report.get("status", "error")
        elif res.status == "missing":
            res.status = report.get("status", "pass")
    err = bdir / "submit-error.txt"
    if err.is_file() and not res.jobs:
        res.jobs.append({"status": "submit-error", "remote": None, "error": err.read_text(), "file": err.name,
                         **extras(None)})
        res.status = "submit-error"
    return res


def stored_objects(manifest, repo_root, objects):
    return (
        f"\n[Stored objects](../../../{manifest.relative_to(repo_root)})\n\n"
        "| Object | Bytes | SHA-256 |\n|---|---:|---|\n"
        + "".join(f"| {o['name']} | {o['size']} | `{o['sha256']}` |\n" for o in objects)
    )


def corner_diagnostics(result):
    """``{corner key: [codes]}`` for every corner with an engine warning or error."""
    out = {}
    for c in result["corners"]:
        codes = [
            f"{d.get('code')} ({d.get('severity')})"
            for d in c.get("diagnostics") or []
            if d.get("severity") in ("warning", "error")
        ]
        if c["status"] != "pass" or codes:
            supply = c["supply_v"]
            out[(c["process"], c["temperature_c"], supply["vdd"], supply["vamp"])] = codes or [c["status"]]
    return out
