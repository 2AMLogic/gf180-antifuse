#!/usr/bin/env python3
"""Where each large layout's delivered revision lives: a tracked file, or an object in the artifact store.

``layout/delivered.json`` selects one revision per layout. A ``git`` selection
pins the uncompressed SHA-256 of a tracked file. A ``store`` selection names one
manifest under ``manifests/artifacts/`` whose single entry for the layout's path
carries the uncompressed size and SHA-256. Every writer, record test and replay
asks this module which bytes are delivered, so neither a stale tracked copy
nor a regenerated stream that differs can stand in for a store-held revision.

    python3 -I layout/delivery.py check                    # hosted: policy, selections, records
    python3 -I layout/delivery.py compare NAME FILE        # hosted: a regenerated GDS against the selection
    python3 -I layout/delivery.py verify-asset [NAME FILE] # hosted: the public release copy
    python3 -I layout/delivery.py custody [NAME ...]       # broker: klt artifact verify reports ok for it
    python3 -I layout/delivery.py fetch NAME -o FILE       # broker: klt artifact get, re-hashed

Standard library only. See layout/DELIVERY.md.
"""
from __future__ import annotations

import argparse
import atexit
import bz2
import contextlib
import datetime
import fcntl
import gzip
import hashlib
import json
import lzma
import os
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
import zlib
from dataclasses import dataclass
from pathlib import Path
from urllib.request import urlopen

ROOT = Path(__file__).resolve().parents[1]
# The fleet limit for a generated file as produced, effective 2027-01-01: 5 MB, read as decimal
# megabytes. A repository may only lower it, and this one sets no lower limit.
LIMIT_BYTES = 5_000_000
MEDIA_TYPE = "application/x-gdsii"
SELECTION = "layout/delivered.json"
MANIFESTS = "manifests/artifacts"
BROKER_ENV = "KLT_ARTIFACT_BROKER"
KLT_ENV = "LAYOUT_DELIVERY_KLT"            # e.g. "uvx --from klayout-tools==X.Y.Z klt"
RELEASES = "https://github.com/2AMLogic/gf180-antifuse/releases/download/"
# A file name that is a layout: any usual extension, in any case, gzipped or not.
EXTENSION = r"\.(gds|gds2|gdsii|oas|oasis)"
WHOLE = re.compile(EXTENSION + r"(\.gz)?$", re.I)
# Anything else after the extension is another wrapper or a part (``split`` takes any suffix, of any
# length): neither is a way past the limit. Only a checksum beside a layout is not one, and it must
# read as one: a single ``sha256sum`` line.
REPACKED = re.compile(EXTENSION + r".+$", re.I)
CHECKSUM = re.compile(EXTENSION + r".*\.sha256$", re.I)
CHECKSUM_LINE = re.compile(rb"[0-9a-f]{64}( [ *][\w./+-]{1,200})?\n?")
GDS_HEADER, GDS_ENDLIB = b"\x00\x06\x00\x02", 0x04
OASIS_MAGIC, OASIS_END = b"%SEMI-OASIS\r\n", 256       # the END record is always the last 256 bytes
# Compressors looked through to see whether a file under some other name begins as a layout.
WRAPPERS = ((b"\x1f\x8b", lambda file: gzip.GzipFile(fileobj=file, mode="rb")), (b"BZh", bz2.BZ2File),
            (b"\xfd7zXZ\x00", lzma.LZMAFile))
WRAPPED_MAX = 8                                        # deeper than this is refused, not followed
LFS_POINTER = b"version https://git-lfs.github.com/spec/"
NEEDS_BROKER = "the delivered stream is held in the artifact store: runs on a broker-connected runner"
SUMMARY_KEYS = {"schema", "manifest", "name", "sha256", "size", "media_type", "design_revision", "tree_clean",
                "tools", "pdk", "command", "checks", "public_asset"}
COMMIT = re.compile(r"^[0-9a-f]{40}$")


class DeliveryError(Exception):
    """The selected revision cannot be established. Nothing else is used in its place."""


class SelectionError(DeliveryError):
    """The selection, its manifest entry or its summary is missing, ambiguous, misplaced or stale."""


class Mismatch(DeliveryError):
    """Some bytes are not the selected revision."""


class FetchError(DeliveryError):
    """The delivered bytes could not be read back."""


class CustodyError(DeliveryError):
    """The broker-backed verify did not report ``ok`` for this exact output."""


@dataclass(frozen=True)
class Selected:
    name: str                 # the path the GDS has, or would have had, in the tree
    source: str               # "git" or "store"
    sha256: str               # of the uncompressed GDS
    size: int                 # of the uncompressed GDS
    root: Path
    spec: dict
    tracked: Path | None = None       # git: the tracked file
    manifest: Path | None = None      # store: the revision's manifest
    entry: dict | None = None
    summary: dict | None = None

    @property
    def stored(self) -> bool:
        return self.source == "store"

    @property
    def stream(self) -> str:
        """The path records use for this revision: the tracked file, or the entry name."""
        return self.name if self.stored else str(self.tracked.relative_to(self.root))

    def require(self, data: bytes, what: str = "the regenerated GDS") -> None:
        """Refuse ``data`` unless it is this revision, by SHA-256 and size. Needs neither store nor file."""
        got = sha256(data)
        if (got, len(data)) != (self.sha256, self.size):
            raise Mismatch(f"{self.name}: {what} is sha256 {got} ({len(data)} bytes); the selected "
                           f"{self.source} revision is {self.sha256} ({self.size} bytes)")


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def route(size: int) -> str:
    """Where a newly produced GDS of ``size`` bytes, as produced, is delivered."""
    return "git" if size <= LIMIT_BYTES else "store"


def unwrapped(data: bytes) -> bytes:
    """The stream as produced: gzip wrappers removed, however many there are."""
    while data[:2] == b"\x1f\x8b":
        try:
            data = gzip.decompress(data)
        except (OSError, EOFError, zlib.error) as error:
            raise Mismatch(f"not a whole gzip file ({error})") from error
    return data


def place_of(dest: Path, root: Path | None = None) -> str | None:
    """The layout whose delivered file is at ``dest``, however that path is spelled or linked. The
    selection and the files beside a manifest are places too, under their own path."""
    root, dest = Path(root or ROOT), Path(dest)
    at = dest.resolve()
    for name, spec in load(root)["layouts"].items():
        for place in (root / name, root / spec["tracked"]):
            if at == place.resolve() or linked(dest, place):
                return name
    if at == (root / SELECTION).resolve() or at.parent == (root / MANIFESTS).resolve():
        return at.relative_to(root.resolve()).as_posix()
    for place in (root / SELECTION, *(root / MANIFESTS).glob("*")):
        if linked(dest, place):
            return place.relative_to(root).as_posix()
    return None


def linked(dest: Path, place: Path) -> bool:
    """Whether both are names of one existing file (a hard link, or a link to it)."""
    return dest.exists() and place.exists() and dest.samefile(place)


def scratch(dest: Path, root: Path | None = None) -> Path:
    """``dest``, for an output that is not a delivery. Refused before anything is written there if it
    is a place of a delivery: only ``deliver`` changes those."""
    place = place_of(dest, root)
    if place:
        raise DeliveryError(f"{dest} is where {place} is delivered: write a scratch output somewhere else")
    return Path(dest)


def write_scratch(dest: Path, data: bytes, root: Path | None = None) -> None:
    """Write an output that is not a delivery. ``dest`` is replaced, never written into, so a file that
    ``dest`` was a link to, tracked or not, keeps its bytes."""
    publish({scratch(dest, root): data})


def other_stream(source: Path, root: Path | None = None) -> Path:
    """``source``, for a check told to read it instead of the delivered revision. Refused at a place of a
    delivery: the file there may be older than the selected revision, and would pass for it."""
    place = place_of(source, root)
    if place:
        raise DeliveryError(f"{source} is where {place} is delivered, and may be older than the selected revision: "
                            "give no path to check the delivered revision, or a scratch stream")
    return Path(source)


def load(root: Path | None = None) -> dict:
    path = Path(root or ROOT) / SELECTION
    try:
        doc = json.loads(path.read_text())
    except (OSError, ValueError) as error:
        raise SelectionError(f"{SELECTION}: {error}") from error
    if doc.get("schema") != "layout-delivery/1" or not isinstance(doc.get("layouts"), dict):
        raise SelectionError(f"{SELECTION}: not a layout-delivery/1 selection")
    return doc


def names(root: Path | None = None) -> list[str]:
    return list(load(root)["layouts"])


def summary_path(manifest: Path) -> Path:
    return manifest.with_name(manifest.name.removesuffix(".manifest.json") + ".summary.json")


def entry_for(manifest: Path, name: str, digest: str, size: int) -> dict:
    """The one entry of ``manifest`` that is ``name`` at ``digest``; anything else is refused."""
    label = manifest.name
    if not manifest.is_file():
        raise SelectionError(f"{name}: the selected manifest {label} is missing")
    try:
        entries = json.loads(manifest.read_text())["entries"]
        named = [e for e in entries if e.get("name") == name]
        same = [e.get("name") for e in entries if e.get("sha256") == digest]
    except (ValueError, KeyError, TypeError, AttributeError) as error:
        raise SelectionError(f"{name}: {label} is not a readable manifest ({error})") from error
    if not named and same:
        raise SelectionError(f"{name}: {label} holds the selected bytes under {same}, not under the layout's path")
    if not named:
        raise SelectionError(f"{name}: {label} has no entry for this layout")
    if len(named) > 1:
        raise SelectionError(f"{name}: {label} is ambiguous, {len(named)} entries carry this name")
    entry = named[0]
    if (entry.get("sha256"), entry.get("size")) != (digest, size):
        raise SelectionError(f"{name}: {label} is stale, its entry is sha256 {entry.get('sha256')} "
                             f"({entry.get('size')} bytes) and the selected revision is {digest} ({size} bytes)")
    if entry.get("media_type") != MEDIA_TYPE:
        raise SelectionError(f"{name}: {label} entry media_type is {entry.get('media_type')!r}, not {MEDIA_TYPE}")
    if not str(entry.get("uri", "")).startswith("artifact:") or not str(entry["uri"]).endswith(digest):
        raise SelectionError(f"{name}: {label} entry uri does not name the selected object")
    return entry


def summary_for(manifest: Path, entry: dict) -> dict:
    """The summary beside ``manifest``, which must describe exactly ``entry``."""
    path = summary_path(manifest)
    name = entry["name"]
    try:
        doc = json.loads(path.read_text())
    except (OSError, ValueError) as error:
        raise SelectionError(f"{name}: no readable summary beside {manifest.name} ({error})") from error
    if not isinstance(doc, dict) or set(doc) != SUMMARY_KEYS or doc["schema"] != "layout-revision/1":
        raise SelectionError(f"{name}: {path.name} must have exactly {sorted(SUMMARY_KEYS)}")
    for key, want in (("manifest", manifest.name), ("name", name), ("sha256", entry["sha256"]),
                      ("size", entry["size"]), ("media_type", entry["media_type"]),
                      ("design_revision", (entry.get("producer") or {}).get("commit"))):
        if doc[key] != want:
            raise SelectionError(f"{name}: {path.name} {key} is {doc[key]!r}, the manifest entry says {want!r}")
    if not COMMIT.match(str(doc["design_revision"])):
        raise SelectionError(f"{name}: {path.name} design_revision is not a commit")
    for key, kind in (("tools", dict), ("pdk", dict), ("command", str), ("checks", list)):
        if not isinstance(doc[key], kind) or not doc[key]:
            raise SelectionError(f"{name}: {path.name} gives no {key}")
    return doc


def selected(name: str, root: Path | None = None) -> Selected:
    """The selected revision of ``name``. A store selection is resolved from its manifest and summary
    alone; a tracked file of the same layout, older or not, is never consulted for it."""
    root = Path(root or ROOT)
    layouts = load(root)["layouts"]
    if name not in layouts:
        raise SelectionError(f"{name}: no revision is selected for this path in {SELECTION}")
    spec = layouts[name]
    try:
        pick = spec["selected"]
        source, digest, size = pick["source"], pick["sha256"], pick["size"]
        if source == "git":
            return Selected(name, source, digest, size, root, spec, tracked=root / spec["tracked"])
        if source != "store":
            raise SelectionError(f"{name}: unknown source {source!r}")
        manifest = root / pick["manifest"]
        if Path(pick["manifest"]).parent.as_posix() != MANIFESTS or not manifest.name.endswith(".manifest.json"):
            raise SelectionError(f"{name}: {pick['manifest']} is not a manifest under {MANIFESTS}")
    except (KeyError, TypeError) as error:
        raise SelectionError(f"{name}: malformed selection ({error!r})") from error
    entry = entry_for(manifest, name, digest, size)
    return Selected(name, source, digest, size, root, spec, manifest=manifest, entry=entry,
                    summary=summary_for(manifest, entry))


# --- the delivered bytes --------------------------------------------------------------------------
def klt_command(klt=None, env=None) -> list[str]:
    if klt:
        return list(klt)
    return shlex.split((os.environ if env is None else env).get(KLT_ENV, "") or "klt")


def broker_env(sel: Selected, env, error):
    env = dict(os.environ if env is None else env)
    if not env.get(BROKER_ENV):
        raise error(f"{sel.name}: the selected revision is held in the artifact store and ${BROKER_ENV} is unset. "
                    "No tracked, regenerated or public copy stands in for it")
    return env


def readable(name: str, root: Path | None = None, env=None) -> bool:
    """Whether this run can read the delivered bytes of ``name``: always for a tracked revision, and
    for a store-held one only where a broker is configured. Hosted CI has none; it runs the
    manifest-only checks, and a check of the bytes is skipped there with ``NEEDS_BROKER``."""
    return not selected(name, root).stored or bool((os.environ if env is None else env).get(BROKER_ENV))


def fetch(sel: Selected, *, klt=None, env=None) -> bytes:
    """``klt artifact get`` of the selected entry. Raises on any failure: there is no fallback."""
    env = broker_env(sel, env, FetchError)
    with tempfile.TemporaryDirectory(prefix="delivered-") as tmp:
        out = Path(tmp) / Path(sel.name).name
        argv = [*klt_command(klt, env), "artifact", "get", f"{sel.manifest}#{sel.sha256}", "-o", str(out),
                "--format", "json"]
        try:
            done = subprocess.run(argv, capture_output=True, text=True, env=env)
        except OSError as error:
            raise FetchError(f"{sel.name}: klt artifact get could not run ({error})") from error
        if done.returncode != 0 or not out.is_file():
            raise FetchError(f"{sel.name}: klt artifact get failed (exit {done.returncode}): "
                             f"{(done.stderr or done.stdout)[-600:].strip()}")
        return out.read_bytes()


@dataclass(frozen=True)
class Delivered:
    """One selection and the bytes verified against it. An operation that needs both, or needs the
    bytes more than once, carries this: looking the selection up again could find another revision."""
    revision: Selected
    data: bytes               # the uncompressed GDS
    held: bytes               # as held: the tracked file's own bytes, gzipped or not, or ``data``

    def path(self) -> Path:
        """A new private file of the bytes as held. No later change of the tree, and no change to a
        file handed out earlier, reaches it."""
        private = Path(tempfile.mkdtemp(prefix="delivered-"))
        atexit.register(shutil.rmtree, private, ignore_errors=True)
        path = private / Path(self.revision.stream).name
        path.write_bytes(self.held)
        return path


def delivered(name: str | Selected, root: Path | None = None, *, klt=None, env=None, rebuild=None) -> Delivered:
    """The delivered revision of ``name`` (or of a selection already made), re-hashed against the
    selection before it is returned. The selection is read once.

    ``rebuild`` is for a run with no broker (hosted CI) that needs a store-held stream as an input:
    it regenerates the stream, which is returned only if it is the selected revision by SHA-256 and
    size, and so is the delivered bytes. Where a broker is configured it is never called: the bytes
    are fetched, and a fetch that fails stops the run."""
    sel = name if isinstance(name, Selected) else selected(name, root)
    what = "the delivered stream"
    if sel.stored and rebuild is not None and not (os.environ if env is None else env).get(BROKER_ENV):
        held, what = rebuild(), "the rebuilt stream"
    elif sel.stored:
        held = fetch(sel, klt=klt, env=env)
    else:
        what = f"the tracked file {sel.stream}"
        try:
            held = sel.tracked.read_bytes()
        except OSError as error:
            raise FetchError(f"{sel.name}: the selected tracked file {sel.stream} is absent or unreadable. "
                             f"Restore it from Git ({error})") from error
    data = held if sel.stored else unwrapped(held)
    sel.require(data, what)
    return Delivered(sel, data, held)


def delivered_bytes(name: str | Selected, root: Path | None = None, **how) -> bytes:
    """The uncompressed GDS of ``delivered``."""
    return delivered(name, root, **how).data


def delivered_path(name: str | Selected, root: Path | None = None, **how) -> Path:
    """A new private file of ``delivered``: a copy of the tracked file (gzipped or not), or the fetched GDS."""
    return delivered(name, root, **how).path()


def is_delivered(name: str, data: bytes, root: Path | None = None) -> bool:
    """Whether regenerated ``data`` is the selected revision, by SHA-256 and size. That needs neither
    the store nor a file. A tracked revision is also compared byte for byte with its file."""
    sel = selected(name, root)
    if (sha256(data), len(data)) != (sel.sha256, sel.size):
        return False
    return sel.stored or (sel.tracked.is_file() and unwrapped(sel.tracked.read_bytes()) == data)


def require_committed(sel: Selected, files: dict[Path, bytes]) -> str:
    """The commit at HEAD, which must hold this selection and each of ``files`` with these bytes. A
    file that is only in the checkout is nobody's evidence but this checkout's."""
    def git_blob(rel: str) -> bytes:
        try:
            return subprocess.run(["git", "-C", str(sel.root), "cat-file", "blob", f"{commit}:{rel}"],
                                  capture_output=True, check=True).stdout
        except subprocess.CalledProcessError as error:
            raise CustodyError(f"{sel.name}: no custody. {rel} is not in commit {commit[:12]}") from error

    try:
        commit = git(sel.root, "rev-parse", "HEAD").strip()
    except (OSError, subprocess.CalledProcessError) as error:
        raise CustodyError(f"{sel.name}: no custody. There is no commit to check ({error})") from error
    try:
        spec = json.loads(git_blob(SELECTION))["layouts"][sel.name]
    except (ValueError, KeyError, TypeError) as error:
        raise CustodyError(f"{sel.name}: no custody. Commit {commit[:12]} selects no revision ({error!r})") from error
    if spec != sel.spec:
        raise CustodyError(f"{sel.name}: no custody. The selection in {SELECTION} is not the one in commit {commit[:12]}")
    for path, data in files.items():
        rel = path.relative_to(sel.root).as_posix()
        if git_blob(rel) != data:
            raise CustodyError(f"{sel.name}: no custody. {rel} is not the file in commit {commit[:12]}")
    return commit


def custody(name: str, root: Path | None = None, *, klt=None, env=None) -> dict:
    """Whether ``name`` counts as committed: a tracked file that is the selected revision, or a store
    entry for which the broker-backed ``klt artifact verify`` reports ``ok`` for this exact output.
    The selection and the tracked file, or the manifest and its summary, must be those of HEAD.

    Schema validation, ``verify --local``, the summary, a regenerated digest and the public copy are
    not consulted: none of them shows that the store holds the bytes.
    """
    sel = selected(name, root)
    if not sel.stored:
        commit = require_committed(sel, {sel.tracked: delivered(sel).held})
        return {"name": name, "source": "git", "sha256": sel.sha256, "status": "ok", "commit": commit}
    commit = require_committed(sel, {path: path.read_bytes() for path in (sel.manifest, summary_path(sel.manifest))})
    env = broker_env(sel, env, CustodyError)
    argv = [*klt_command(klt, env), "artifact", "verify", str(sel.manifest), "--format", "json"]
    try:
        done = subprocess.run(argv, capture_output=True, text=True, env=env)
    except OSError as error:
        raise CustodyError(f"{name}: klt artifact verify could not run ({error})") from error
    try:
        report = json.loads(done.stdout)
    except ValueError:
        report = {}
    rows = [e for e in report.get("entries", []) if isinstance(e, dict) and e.get("name") == name
            and e.get("sha256") == sel.sha256 and e.get("size") == sel.size] if isinstance(report, dict) else []
    found = rows[0].get("status") if len(rows) == 1 else f"{len(rows)} rows for this output"
    if done.returncode != 0 or report.get("status") != "ok" or "mode" in report or found != "ok":
        raise CustodyError(f"{name}: no custody. Broker-backed verify of {sel.manifest.name} exited "
                           f"{done.returncode} and reported {found!r} for this output. "
                           f"{(done.stderr or '')[-400:].strip()}")
    return {"name": name, "source": "store", "sha256": sel.sha256, "status": "ok", "commit": commit,
            "manifest": sel.manifest.name}


# --- delivering a new revision --------------------------------------------------------------------
def git(root: Path, *args: str) -> str:
    return subprocess.run(["git", "-C", str(root), *args], capture_output=True, text=True, check=True).stdout


def pdk_pin(root: Path) -> dict:
    text = (root / "design/lib-pdk-root.sh").read_text()
    return {"open_pdks": re.search(r'^PINNED_OPEN_PDKS="([0-9a-f]{40})"', text, re.M).group(1)}


@contextlib.contextmanager
def locked(root: Path):
    """One writer of the tree at a time. The lock is on the directory itself and leaves no file."""
    held = os.open((root / SELECTION).parent, os.O_RDONLY)
    try:
        fcntl.flock(held, fcntl.LOCK_EX)
        yield
    finally:
        os.close(held)


def publish(files: dict[Path, bytes]) -> None:
    """Replace every file with its new bytes, or leave all of them as they were, absent ones absent.

    All of it is staged beside the files first, with a copy of each one that may have to be put back.
    If putting one back fails as well, its copy is left there."""
    paths, temporary, staged, before, done = list(files), [], {}, {}, []

    def beside(path: Path) -> str:
        handle, name = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.")
        os.close(handle)
        temporary.append(name)
        return name

    def discard() -> None:
        for name in temporary:
            with contextlib.suppress(OSError):
                os.unlink(name)

    try:
        for path in paths:
            staged[path] = beside(path)
            Path(staged[path]).write_bytes(files[path])
            os.chmod(staged[path], 0o644)
        for path in paths[:-1]:                 # nothing can fail after the last one is replaced
            if path.exists():
                before[path] = beside(path)
                shutil.copy2(path, before[path])
        for path in paths:
            os.replace(staged[path], path)
            done.append(path)
    except BaseException:
        for path in reversed(done):
            if path in before:
                os.replace(before[path], path)
            else:
                path.unlink()
        discard()
        raise
    discard()


def create(files: dict[Path, bytes]) -> None:
    """Create every file, or none of them. A file that exists is never written to."""
    made = []
    try:
        for path, data in files.items():
            with path.open("xb") as out:
                made.append(path)
                out.write(data)
    except BaseException:
        for path in made:
            path.unlink()
        raise


def pin(root: Path, name: str, pick: dict, files: dict[Path, bytes] | None = None) -> None:
    """Select ``pick``, and replace ``files`` with it: all of them or none. The caller holds the lock, so
    no other delivery's selection is lost."""
    doc = load(root)
    doc["layouts"][name]["selected"] = pick
    publish({**(files or {}), root / SELECTION: (json.dumps(doc, indent=1) + "\n").encode()})


def asset_url(stem: str, name: str) -> str:
    """Where the public copy of a stored revision is published: release ``stem``, the GDS gzipped."""
    return f"{RELEASES}{stem}/{Path(name).name}.gz"


def deliver(name: str, data: bytes, *, command: str, tools: dict, root: Path | None = None, klt=None,
            env=None, now=None) -> str:
    """Deliver one produced GDS as the layout's next revision, and select it.

    ``unchanged``: it already is the selected revision, which for a tracked one means that the file is
    there and holds it: a missing or changed file is refused. ``git``: at or under the limit as produced,
    so the tracked file and the selection are replaced together, or neither is. ``store``: over the limit, so the bytes go to the artifact store
    with a new manifest and summary, and the tracked file is left exactly as it was. A store delivery
    that cannot complete writes nothing in the tree. Of two deliveries that would use the same
    manifest name, one completes and the other is refused.
    """
    root = Path(root or ROOT)
    sel = selected(name, root)
    digest = sha256(data)
    if (digest, len(data)) == (sel.sha256, sel.size):
        if not sel.stored:
            delivered(sel)
        return "unchanged"
    if route(len(data)) == "git":
        home = root / sel.spec["tracked"]
        with locked(root):
            pin(root, name, {"source": "git", "sha256": digest, "size": len(data)},
                {home: gzip.compress(data, mtime=0) if home.suffix == ".gz" else data})
        return "git"
    env = broker_env(sel, env, DeliveryError)
    commit = git(root, "rev-parse", "HEAD").strip()
    stamp = (now or datetime.datetime.now(datetime.timezone.utc)).strftime("%Y%m%d-%H%M%S")
    stem = f"{sel.spec['id']}-{stamp}-{commit[:7]}"
    manifest = root / MANIFESTS / f"{stem}.manifest.json"
    summary = summary_path(manifest)
    taken = f"{name}: {manifest.name} or its summary exists. Manifests are append-only, one per revision"
    if manifest.exists() or summary.exists():
        raise DeliveryError(taken)
    with tempfile.TemporaryDirectory(prefix="deliver-") as tmp:
        staged, draft = Path(tmp) / Path(name).name, Path(tmp) / manifest.name
        staged.write_bytes(data)
        argv = [*klt_command(klt, env), "artifact", "put", str(staged), "--manifest", str(draft), "--name", name,
                "--media-type", MEDIA_TYPE, "--commit", commit]
        try:
            done = subprocess.run(argv, capture_output=True, text=True, env=env, cwd=root)
        except OSError as error:
            raise DeliveryError(f"{name}: klt artifact put could not run ({error})") from error
        if done.returncode != 0 or not draft.is_file():
            raise DeliveryError(f"{name}: klt artifact put failed (exit {done.returncode}), nothing was written: "
                                f"{(done.stderr or done.stdout)[-600:].strip()}")
        entry = entry_for(draft, name, digest, len(data))
        record = {
            "schema": "layout-revision/1", "manifest": manifest.name, "name": name, "sha256": digest,
            "size": len(data), "media_type": MEDIA_TYPE, "design_revision": entry["producer"]["commit"],
            "tree_clean": not git(root, "status", "--porcelain", "--untracked-files=no").strip(),
            "tools": tools, "pdk": pdk_pin(root), "command": command,
            "checks": [{"record": item["file"], "field": item["field"]} for item in sel.spec["records"]],
            "public_asset": {"url": asset_url(stem, name), "compression": "gzip", "sha256": digest},
        }
        summary_path(draft).write_text(json.dumps(record, indent=1) + "\n")
        summary_for(draft, entry)
        pair = {summary: summary_path(draft).read_bytes(), manifest: draft.read_bytes()}
    # Only a validated pair reaches the tree. Another delivery may have taken the name during the
    # upload: creating the files is what reserves it, and the one that comes second is refused.
    with locked(root):
        try:
            create(pair)
        except FileExistsError as error:
            raise DeliveryError(taken) from error
        try:
            pin(root, name, {"source": "store", "manifest": f"{MANIFESTS}/{manifest.name}", "sha256": digest,
                             "size": len(data)})
        except BaseException:
            for path in pair:
                path.unlink()
            raise
    return "store"


def write(name: str, data: bytes, dest: Path, *, command: str, tools: dict, root: Path | None = None,
          klt=None, env=None) -> str:
    """Write one produced GDS where a writer was asked to put it.

    Anywhere but the layout's own place in the tree is scratch: the bytes are written (gzipped when
    ``dest`` ends in ``.gz``) and nothing is uploaded. The layout's own place is a delivery, and
    any other delivery's place is refused."""
    if place_of(dest, root) == name:
        return deliver(name, data, command=command, tools=tools, root=root, klt=klt, env=env)
    write_scratch(dest, gzip.compress(data, mtime=0) if Path(dest).suffix == ".gz" else data, root)
    return "scratch"


# --- hosted checks --------------------------------------------------------------------------------
def record_value(sel: Selected, item: dict):
    path = sel.root / item["file"]
    value = json.loads(gzip.decompress(path.read_bytes()) if path.suffix == ".gz" else path.read_bytes())
    for key in item["field"]:
        value = value[key.replace("{stream}", sel.stream)]
    return value


def check_records(name: str, root: Path | None = None) -> list[str]:
    """Every record of ``name`` must cite the selected revision. Needs neither the store nor, for a
    store selection, the delivered file.

    ``gds`` records cite the uncompressed SHA-256. ``as_read`` records cite the input as the check
    read it: for a tracked gzip that is the historical gzip digest, for a stored GDS the entry's own.
    ``size`` records cite the uncompressed size."""
    sel = selected(name, root)
    want = {"gds": sel.sha256, "as_read": sel.sha256, "size": sel.size}
    if not sel.stored:
        if not sel.tracked.is_file():
            return [f"{name}: the selected tracked file {sel.stream} is absent"]
        raw = sel.tracked.read_bytes()
        try:
            sel.require(unwrapped(raw), "the tracked file")
        except Mismatch as error:
            return [str(error)]
        want["as_read"] = sha256(raw)
    problems = []
    for item in sel.spec["records"]:
        where = f"{item['file']} {'/'.join(item['field']).replace('{stream}', sel.stream)}"
        try:
            got = record_value(sel, item)
        except (OSError, ValueError, KeyError, TypeError, EOFError) as error:
            problems.append(f"{name}: {where} cannot be read ({error!r})")
            continue
        expected = want[item["digest"]]
        if item.get("prefix"):
            expected = item["prefix"] + expected
        if got != expected:
            problems.append(f"{name}: {where} is {got}, the selected {sel.source} revision is {expected}")
    return problems


def tracked_files(root: Path) -> list[str]:
    return [p for p in git(root, "ls-files", "-z").split("\0") if p]


def incomplete(data: bytes) -> str | None:
    """Why ``data`` is not one whole GDS or OASIS stream, or None. A part of a stream is not one,
    whatever it is called: the first part has no end, and the others have no beginning."""
    if data.startswith(OASIS_MAGIC):
        whole = len(data) >= len(OASIS_MAGIC) + OASIS_END and data[-OASIS_END] == 2
        return None if whole else "its OASIS END record is missing"
    if not data.startswith(GDS_HEADER):
        return "it begins with neither a GDS HEADER record nor the OASIS magic"
    at, size = 0, len(data)
    while at + 4 <= size:
        length = data[at] << 8 | data[at + 1]
        if length < 4:
            break
        if data[at + 2] == GDS_ENDLIB:
            return "data follows its GDS ENDLIB record" if data[at + length:].strip(b"\0") else None
        at += length
    return "its GDS records do not run to an ENDLIB"


def layout_problem(raw: bytes, pinned: str | None) -> str | None:
    """Why a tracked file named as a layout may not stay, or None."""
    if raw.startswith(LFS_POINTER):
        return "a Git LFS pointer, not a layout"
    try:
        data = unwrapped(raw)
    except Mismatch as error:
        return f"a part of a layout, or a damaged one: {error}"
    if len(data) > LIMIT_BYTES:
        return None if pinned == sha256(data) else (
            f"{len(data)} bytes as produced, over the {LIMIT_BYTES}-byte limit. Deliver it through the "
            "artifact store (compression does not count)")
    why = incomplete(data)
    return f"a part of a layout, or a damaged one: {why}" if why else None


def holds_layout(path: Path) -> bool:
    """Whether a file under some other name begins as a layout, compressed any number of times or not.

    Its size says nothing: it may be the first of many small parts. For the same reason a file that
    ends within what a layout or a compressed file begins with counts as one. Only the first bytes
    are read, through at most ``WRAPPED_MAX`` compressors."""
    openers = []
    with path.open("rb") as file:
        while True:
            file.seek(0)
            layer, head, cut = file, b"", False
            for opener in openers:
                layer = opener(layer)
            try:
                while len(head) < 16 and (more := layer.read1(16 - len(head))):
                    head += more
            except EOFError:                                # the compressed data stop: a part of a file
                cut = True
            except (OSError, zlib.error, lzma.LZMAError):   # not compressed, whatever its first bytes say
                return False
            inner = [opener for magic, opener in WRAPPERS if head.startswith(magic)]
            if not inner:
                starts = (GDS_HEADER, OASIS_MAGIC, *(magic for magic, _ in WRAPPERS))
                return any(head.startswith(magic) or magic.startswith(head) for magic in starts) if head else cut
            if len(openers) == WRAPPED_MAX:
                return True
            openers += inner


def check_policy(root: Path | None = None) -> list[str]:
    """No tracked layout over the limit as produced, whatever wraps it, beyond the pinned bytes of 2027-01-01."""
    root = Path(root or ROOT)
    kept = load(root).get("grandfathered", {})
    problems = []
    for rel in tracked_files(root):
        path = root / rel
        if Path(rel).name in (".gitattributes", ".lfsconfig") and path.is_file():
            if Path(rel).name == ".lfsconfig" or re.search(r"\b(filter|diff|merge)=lfs\b", path.read_text()):
                problems.append(f"{rel}: Git LFS is not a way to keep a layout in this repository")
        problem = None
        if not WHOLE.search(rel) and not CHECKSUM.search(rel) and REPACKED.search(rel):
            problem = "a layout under another wrapper or cut into parts; over the limit it goes to the artifact store whole"
        elif not path.is_file():
            continue
        elif WHOLE.search(rel):
            problem = layout_problem(path.read_bytes(), kept.get(rel))
        elif CHECKSUM.search(rel):
            if not CHECKSUM_LINE.fullmatch(path.read_bytes()):
                problem = "named as a checksum, but it is not one sha256sum line"
        elif holds_layout(path):
            problem = "a layout, or the start of one, under a name that does not say so"
        if problem:
            problems.append(f"{rel}: {problem}")
    return problems


def public_asset(sel: Selected) -> dict:
    asset = sel.summary["public_asset"]
    if (not isinstance(asset, dict) or not str(asset.get("url", "")).startswith(RELEASES)
            or asset.get("sha256") != sel.sha256 or asset.get("compression") not in ("gzip", "none")):
        raise SelectionError(f"{sel.name}: the summary names no release asset of this repository with the "
                             "entry's uncompressed sha256")
    return asset


def check_public(name: str, root: Path | None = None) -> list[str]:
    """A store-held layout's README and previews must point at its release asset and state its SHA-256."""
    sel = selected(name, root)
    if not sel.stored:
        return []
    try:
        asset = public_asset(sel)
    except SelectionError as error:
        return [str(error)]
    problems = []
    for rel in [sel.spec["readme"], *sel.spec.get("previews", [])]:
        text = (sel.root / rel).read_text() if (sel.root / rel).is_file() else ""
        if asset["url"] not in text:
            problems.append(f"{name}: {rel} does not point at the release asset {asset['url']}")
    if sel.sha256 not in (sel.root / sel.spec["readme"]).read_text():
        problems.append(f"{name}: {sel.spec['readme']} does not state the uncompressed sha256 {sel.sha256}")
    return problems


def verify_asset(name: str, data: bytes, root: Path | None = None) -> None:
    """Refuse a public copy (gzipped or not) whose uncompressed bytes are not the selected revision."""
    selected(name, root).require(unwrapped(data), "the public copy")


def download(url: str) -> bytes:
    if not url.startswith(RELEASES):
        raise DeliveryError(f"{url}: not a release asset of this repository")
    with urlopen(url, timeout=120) as response:
        return response.read()


def check(root: Path | None = None) -> list[str]:
    """Everything hosted CI can establish: the policy, each selection, its records and its public pointers."""
    root = Path(root or ROOT)
    problems = check_policy(root)
    for name in names(root):
        try:
            problems += check_records(name, root) + check_public(name, root)
        except DeliveryError as error:
            problems.append(str(error))
    # Revisions that are no longer selected stay on record, and stay well formed.
    layouts = set(names(root))
    for manifest in sorted((root / MANIFESTS).glob("*.manifest.json")):
        try:
            entries = json.loads(manifest.read_text())["entries"]
            for entry in (e for e in entries if e.get("media_type") == MEDIA_TYPE or e.get("name") in layouts):
                summary_for(manifest, entry_for(manifest, entry["name"], entry["sha256"], entry["size"]))
        except DeliveryError as error:
            problems.append(str(error))
        except (ValueError, KeyError, TypeError, AttributeError):
            continue        # scripts/check_artifact_manifests.py reports a malformed manifest
    return problems


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("check", help="hosted: policy, selections, records, public pointers")
    commands.add_parser("status", help="the selected revision of every layout")
    source = commands.add_parser("source", help="print git or store for one layout")
    source.add_argument("name")
    compare = commands.add_parser("compare", help="hosted: a regenerated GDS against the selected revision")
    compare.add_argument("name")
    compare.add_argument("file", type=Path)
    asset = commands.add_parser("verify-asset", help="hosted: the public copy against the selected revision")
    asset.add_argument("name", nargs="?")
    asset.add_argument("file", nargs="?", type=Path)
    held = commands.add_parser("custody", help="broker: klt artifact verify reports ok for each output")
    held.add_argument("names", nargs="*")
    get = commands.add_parser("fetch", help="broker: write the delivered, re-hashed GDS to a file")
    get.add_argument("name")
    get.add_argument("-o", "--output", type=Path, required=True)
    args = parser.parse_args(argv)
    try:
        if args.command == "check":
            problems = check()
            for line in problems:
                print(line, file=sys.stderr)
            print(f"checked {len(names())} layout selection(s): {'FAIL' if problems else 'ok'}")
            return 1 if problems else 0
        if args.command == "status":
            for name in names():
                sel = selected(name)
                print(f"{sel.source:5} {sel.sha256} {sel.size:>10}  {name}")
        elif args.command == "source":
            print(selected(args.name).source)
        elif args.command == "compare":
            selected(args.name).require(args.file.read_bytes())
            print(f"OK: {args.file} is the selected revision of {args.name}")
        elif args.command == "verify-asset":
            todo = [args.name] if args.name else [n for n in names() if selected(n).stored]
            for name in todo:
                data = args.file.read_bytes() if args.file else download(public_asset(selected(name))["url"])
                verify_asset(name, data)
                print(f"OK: the public copy of {name} is the selected revision")
            if not todo:
                print("no layout is held in the artifact store: no public copy to verify")
        elif args.command == "custody":
            for name in args.names or names():
                print(json.dumps(custody(name), sort_keys=True))
        elif args.command == "fetch":
            scratch(args.output)                # before the fetch
            write_scratch(args.output, delivered_bytes(args.name))
            print(f"OK: {args.output} is the selected revision of {args.name}")
    except DeliveryError as error:
        print(f"FAIL: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
