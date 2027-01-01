#!/usr/bin/env python3
"""Check signoff/manifest.json pins against the cited files' bytes.

For every `evidence` or `historical_evidence` citation part, three hashes must agree (issue #443):
  1. the manifest's pinned `content_hash`,
  2. the cited envelope's recorded `provenance.input.content_hash`,
  3. the sha256 of the input bytes the envelope names.

For every `supporting_evidence` entry, the pinned `content_hash` must equal
the sha256 of the entry's own `file` bytes (issue #453). `verify_supporting`
is the one implementation of that check: `signoff/verify.sh` imports it, and
`npm run check:ci` runs it here, so a regenerated report drifting from its
pin is caught on hosts where verify.sh cannot run.

The grader's own freshness check only runs for rows it grades on their
envelope, and `klt signoff --check REPORT` compares verdicts, not pins -- a
stale pin on a row that already grades `check_failed` (3.analog after #296
moved the GDS) is invisible to both, and `verify.sh` byte-compares a report
that renders no citation for such a row. This script is the offline guard:
run as part of `npm run check:ci`, it fails before a stale pin can drift a
graded row silently.

The input each envelope names is found the way the klt envelope families
record it: generic attestations put a repo-scoped path object in
`provenance.input.path`, DRC and ERC envelopes use the top-level `file`,
LVS envelopes use the top-level `layout`, and place-and-route envelopes use
the top-level `netlist`. The first present wins; the path
is resolved from the repository root. Functional reports combine Verilog source
digests in path order. Their manifest source_hash_order indexes the recorded
source list because KLT redacts the two external PDK paths. The repo netlist
is rehashed locally. The declared PDK pins come from the actual simulator run.

Two rows are held to more than their input pin. `4.digital` must name the GDS
its LVS report compared: the cited GDS, its sidecar and the report's input
digest have to agree, on paths resolved from the repository root. The
attestation behind the graded `1.digital` pins only its inventory, so the
sha256 it recorded for each listed file is compared with that file here
(RECORDED_FILE_ROWS says why the other attested rows are not).
Stdlib only.

Usage:
    scripts/check_signoff_pins.py [MANIFEST]

MANIFEST defaults to signoff/manifest.json.
"""
from __future__ import annotations

import hashlib
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_MANIFEST = ROOT / "signoff" / "manifest.json"

PIN_RE = re.compile(r"sha256:[0-9a-f]{64}")
# Graded rows whose `klt signoff --attest` envelope must still describe the
# tree, file by file. The attestations of 1.analog, 9.analog and 10.* recorded
# files that have changed since; signoff/README.md ("attested files that have
# moved") lists them, and a row joins this tuple when it is re-attested. The
# files of 9.digital still match; they are not enforced here yet.
RECORDED_FILE_ROWS = ("1.digital",)


def repo_path(root: Path, ref: str) -> str:
    """The repo-relative path of the file `ref` names, with `.`, `..` and symlinks
    resolved, so that two spellings of one file compare equal. A path that
    leaves the repository is an error."""
    base = root.resolve()
    target = (base / ref).resolve()
    if not target.is_relative_to(base):
        raise ValueError(f"{ref} is outside the repository")
    return target.relative_to(base).as_posix()


def _input_ref(envelope: dict) -> str | None:
    """The repo-relative path of the input the envelope hashed, or None."""
    for probe in (
        (envelope.get("provenance") or {}).get("input", {}).get("path"),
        envelope.get("file"),
        envelope.get("layout"),
        envelope.get("netlist"),
    ):
        if isinstance(probe, str):
            return probe
        if isinstance(probe, dict) and isinstance(probe.get("path"), str):
            return probe["path"]
    return None


def verify_routed_sdf(citation: dict, report: dict, sdf: Path | None = None) -> None:
    """Bind the simulator's normalized SDF to the reviewed STA output digest."""
    expected = citation.get("sdf_sha256")
    if not isinstance(expected, str) or not re.fullmatch(r"[0-9a-f]{64}", expected):
        raise ValueError("missing or malformed SDF pin in signoff/manifest.json")
    reported = report.get("provenance", {}).get("sdf_sha256")
    if reported != expected:
        raise ValueError(f"reported SDF digest {reported} differs from the pin {expected}")
    if sdf is not None:
        actual = hashlib.sha256(sdf.read_bytes()).hexdigest()
        if actual != expected:
            raise ValueError(f"normalized SDF {sdf} hashes to {actual}, expected {expected}")


def verify_lvs_gds_pin(root: Path, citation: dict) -> None:
    """Bind the 4.digital LVS citation to the routed GDS it was extracted from.

    rtl/pnr/run_lvs.sh records the routed GDS digest in a sidecar as well
    as in the LVS report. Check the sidecar against the current GDS bytes, and
    both against the layout and input digest the cited report records: a GDS
    and sidecar of another route agree with each other and not with the report.
    """
    gds_ref, pin_ref = citation.get("gds"), citation.get("gds_pin")
    if not isinstance(gds_ref, str) or not isinstance(pin_ref, str):
        raise ValueError("4.digital must name the routed 'gds' and its 'gds_pin' file")
    gds_path = repo_path(root, gds_ref)
    repo_path(root, pin_ref)
    try:
        recorded = (root / pin_ref).read_text().split()[0]
    except (OSError, IndexError) as exc:
        raise ValueError(f"routed-GDS pin {pin_ref} unreadable or empty ({exc})")
    if not re.fullmatch(r"[0-9a-f]{64}", recorded):
        raise ValueError(f"routed-GDS pin {pin_ref} does not start with a sha256 digest")
    try:
        actual = hashlib.sha256((root / gds_ref).read_bytes()).hexdigest()
    except OSError as exc:
        raise ValueError(f"routed GDS {gds_ref} unreadable ({exc})")
    if actual != recorded:
        raise ValueError(f"routed GDS {gds_ref} hashes to {actual} but the LVS pin {pin_ref} "
                         f"records {recorded}; re-run rtl/pnr/run_lvs.sh")
    report_ref = citation["file"]
    try:
        report = json.loads((root / report_ref).read_text())
    except OSError as exc:
        raise ValueError(f"LVS report {report_ref} unreadable ({exc})")
    layout = _input_ref(report)
    if layout is None or repo_path(root, layout) != gds_path:
        raise ValueError(f"routed GDS {gds_ref} is not the layout {report_ref} compared ({layout})")
    compared = (report.get("provenance") or {}).get("input", {}).get("content_hash")
    if compared != f"sha256:{actual}":
        raise ValueError(f"routed GDS {gds_ref} hashes to {actual} but {report_ref} compared {compared}")


def verify_recorded_files(root: Path, envelope: dict) -> list[str]:
    """One message per file whose bytes differ from the sha256 an attestation recorded.

    Re-running the attestation also replays its commands; this compares the
    recorded files alone, so an edited source is caught without the tools.
    """
    recorded = [c for c in (envelope.get("attestation") or {}).get("checks", []) if "content_hash" in c]
    if not recorded:
        return ["the attestation records no file digest"]
    errs = []
    for check in recorded:
        try:
            path = repo_path(root, check["path"])
            digest = "sha256:" + hashlib.sha256((root / path).read_bytes()).hexdigest()
        except (OSError, ValueError) as exc:
            errs.append(f"attested file {check['path']} unreadable ({exc})")
            continue
        if digest != check["content_hash"]:
            errs.append(f"attested file {check['path']} now hashes to {digest}, the attestation "
                        f"recorded {check['content_hash']} -- re-attest")
    return errs


def _functional_source_hash(root: Path, envelope: dict, order: list) -> str:
    """Replay the producer's path-sorted multi-source hash, including PDK model pins."""
    sources = envelope.get("environment", {}).get("sources", [])
    if (not isinstance(sources, list) or not sources or not isinstance(order, list)
            or any(type(i) is not int for i in order)
            or sorted(order) != list(range(len(sources)))):
        raise ValueError("source_hash_order must name every source exactly once")
    digests = []
    repo_sources = 0
    for i in order:
        source = sources[i]
        if not isinstance(source, dict):
            raise ValueError(f"source {i} is not an object")
        digest = source.get("sha256")
        if not isinstance(digest, str) or not re.fullmatch(r"[0-9a-f]{64}", digest):
            raise ValueError(f"source {i} has no sha256")
        if source.get("scope") == "repo" and isinstance(source.get("path"), str):
            repo_sources += 1
            actual = hashlib.sha256((root / source["path"]).read_bytes()).hexdigest()
            if actual != digest:
                raise ValueError(f"{source['path']} differs from its recorded source sha256")
        elif source.get("scope") != "external" or source.get("path") is not None:
            raise ValueError(f"source {i} has an invalid scope or path")
        digests.append(digest)
    if not repo_sources:
        raise ValueError("functional report names no repo source")
    return "sha256:" + hashlib.sha256("".join(digests).encode("ascii")).hexdigest()


def citation_parts(evidence: dict, section: str = "evidence") -> list[tuple[str, str, dict]]:
    """Expand compound (list) citations into (row, where, part) triples."""
    out = []
    for item, cited in evidence.items():
        if isinstance(cited, list):
            out.extend((item, f"{section}[{item!r}][{n}]", part)
                       for n, part in enumerate(cited))
        else:
            out.append((item, f"{section}[{item!r}]", cited))
    return out


def _load_manifest(manifest_path: Path) -> tuple[dict | None, list[str]]:
    """(manifest, []) on success, or (None, [one clean diagnostic])."""
    try:
        manifest = json.loads(manifest_path.read_text())
    except OSError as exc:
        return None, [f"{manifest_path}: unreadable ({exc})"]
    except json.JSONDecodeError as exc:
        return None, [f"{manifest_path}: invalid JSON ({exc})"]
    if not isinstance(manifest, dict):
        return None, [f"{manifest_path}: manifest is not a JSON object"]
    return manifest, []


def _check_evidence(root: Path, manifest: dict,
                    manifest_path: Path, section: str) -> tuple[list[str], int]:
    """Check the input pins of one block of row-keyed citations."""
    evidence = manifest.get(section)
    if not isinstance(evidence, dict):
        return [f"{manifest_path}: no {section!r} object to check"], 0

    errs: list[str] = []
    rows = 0
    for row, where, part in citation_parts(evidence, section):
        rows += 1
        if not isinstance(part, dict) or "file" not in part:
            continue  # command-backed citation; verify.sh governs hygiene
        pin = part.get("content_hash")
        envelope_path = root / part["file"]
        try:
            envelope = json.loads(envelope_path.read_text())
        except OSError as exc:
            errs.append(f"{where}: cited envelope {part['file']} unreadable ({exc})")
            continue
        except json.JSONDecodeError as exc:
            errs.append(f"{where}: cited envelope {part['file']} is invalid JSON ({exc})")
            continue
        recorded = (envelope.get("provenance") or {}).get("input", {}).get("content_hash")
        if not isinstance(recorded, str):
            errs.append(f"{where}: {part['file']} records no provenance.input.content_hash")
            continue
        if row == "7.digital":
            try:
                verify_routed_sdf(part, envelope)
            except ValueError as exc:
                errs.append(f"{where}: {exc}")
        if row == "4.digital":
            try:
                verify_lvs_gds_pin(root, part)
            except ValueError as exc:
                errs.append(f"{where}: {exc}")
        if section == "evidence" and row in RECORDED_FILE_ROWS:
            errs.extend(f"{where}: {err}" for err in verify_recorded_files(root, envelope))
        if "source_hash_order" in part:
            if envelope.get("engine") != "icarus" or not envelope.get("testbench"):
                errs.append(f"{where}: source_hash_order requires a functional report")
                continue
            try:
                digest = _functional_source_hash(root, envelope, part["source_hash_order"])
            except (OSError, ValueError) as exc:
                errs.append(f"{where}: {exc}")
                continue
            if not pin == recorded == digest:
                errs.append(f"{where}: pin {pin}, recorded {recorded}, combined sources {digest}")
            continue
        ref = _input_ref(envelope)
        if ref is None:
            errs.append(f"{where}: {part['file']} names no input path "
                        "(provenance.input.path / file / layout / netlist)")
            continue
        input_path = root / ref
        try:
            digest = "sha256:" + hashlib.sha256(input_path.read_bytes()).hexdigest()
        except OSError as exc:
            errs.append(f"{where}: input {ref} named by {part['file']} unreadable ({exc})")
            continue
        if len({pin, recorded, digest}) != 1:
            errs.append(
                f"{where}: pin {pin} != envelope {part['file']} recorded {recorded} "
                f"!= input {ref} bytes (now {digest}) -- re-pin or regenerate"
            )
    if rows == 0:
        errs.append(f"{manifest_path}: {section!r} has no citation parts")
    return errs, rows


def verify_supporting(root: Path, manifest: dict) -> list[str]:
    """Errors for the 'supporting_evidence' block (#453).

    Each entry pins its own file's bytes -- a single sha256 per entry, no
    envelope parsing. An absent or empty list passes; a present non-list
    value is malformed and fails closed.
    """
    supporting = manifest.get("supporting_evidence")
    if supporting is None:
        return []
    if not isinstance(supporting, list):
        return ["'supporting_evidence' is not a list"]
    errs: list[str] = []
    for i, entry in enumerate(supporting):
        where = f"supporting_evidence[{i}]"
        if not isinstance(entry, dict) or not isinstance(entry.get("file"), str):
            errs.append(f"{where}: missing 'file'")
            continue
        ref = entry["file"]
        pin = entry.get("content_hash")
        if not isinstance(pin, str) or not PIN_RE.fullmatch(pin):
            errs.append(f"{where}: pin {pin!r} is not 'sha256:' + 64 hex")
            continue
        try:
            digest = "sha256:" + hashlib.sha256((root / ref).read_bytes()).hexdigest()
        except OSError as exc:
            errs.append(f"{where}: {ref} unreadable ({exc})")
            continue
        if pin != digest:
            errs.append(f"{where}: pin {pin} != {ref} bytes (now {digest}) "
                        "-- re-pin or regenerate")
    return errs


def _audit(root: Path, manifest_path: Path) -> tuple[list[str], int, int]:
    """(errors, evidence-part count, supporting-entry count); one manifest load."""
    manifest, errs = _load_manifest(manifest_path)
    if errs:
        return errs, 0, 0
    ev_errs, n_evidence = _check_evidence(root, manifest, manifest_path, "evidence")
    if "historical_evidence" in manifest:
        history_errs, n_history = _check_evidence(root, manifest, manifest_path, "historical_evidence")
        ev_errs.extend(history_errs)
        n_evidence += n_history
    supporting = manifest.get("supporting_evidence")
    n_supporting = len(supporting) if isinstance(supporting, list) else 0
    return ev_errs + verify_supporting(root, manifest), n_evidence, n_supporting


def check_pins(root: Path, manifest_path: Path | None = None) -> list[str]:
    """One error string per evidence part or supporting_evidence entry that
    fails its pin check."""
    return _audit(root, manifest_path or root / "signoff" / "manifest.json")[0]


def main(argv: list[str]) -> int:
    manifest_arg = Path(argv[0]) if argv else DEFAULT_MANIFEST
    root = manifest_arg.resolve().parent.parent
    errs, n_evidence, n_supporting = _audit(root, manifest_arg)
    for e in errs:
        print(f"check_signoff_pins: {e}", file=sys.stderr)
    print(f"checked {n_evidence} evidence part(s) and {n_supporting} "
          f"supporting_evidence part(s) in {manifest_arg}: "
          f"{'FAIL' if errs else 'ok'}")
    return 1 if errs else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
