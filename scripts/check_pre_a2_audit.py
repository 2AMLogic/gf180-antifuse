#!/usr/bin/env python3
"""Check signoff/pre-a2-audit.json, the audit of the pre-A2 digital evidence.

The digital macro was re-synthesized and re-routed for amendment A2 (issue
#820) beside the pre-A2 builds, never over them. The audit file records what
is left of the pre-A2 builds and everything that still names them, and this
script keeps that record true:

  1. Frozen bytes. Every pre-A2 artifact is listed with its sha256, and every
     non-script file directly in a pre-A2 build directory is listed. A pre-A2
     artifact that changes, disappears or appears unlisted fails.
  2. Every reader accounted for. Each non-Markdown file of the checkout that names a
     pre-A2 artifact or a pre-A2 build directory is listed with a role, and
     each listed reader still names one. A new reader fails until it is
     classified.
  3. No active input. No `evidence` citation of signoff/manifest.json (the
     graded rows) cites a pre-A2 artifact or an envelope whose input is one,
     and every file a `historical_evidence` citation names is a listed
     artifact, so the bytes behind a historical pin are the ones frozen by 1.
     Paths are compared resolved from the repository root, so the spelling of
     a citation does not matter, and a path outside the repository fails.

The scan in 2 is textual: a literal artifact path, a pre-A2 build directory
(`rtl/pnr`, `rtl/synth`, `rtl/sta`, with or without `/n3`, not followed by an
`a2` directory or a script name), a quoted `"rtl" / "pnr"` path join, or the
basename of a pre-A2 gate-level report. It finds the files to classify; the
classification in the audit file is reviewed by hand. Stdlib only.

Usage:
    scripts/check_pre_a2_audit.py [ROOT]
"""
from __future__ import annotations

import hashlib
import json
import re
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from check_signoff_pins import _input_ref, repo_path  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
AUDIT = "signoff/pre-a2-audit.json"
MANIFEST = "signoff/manifest.json"
# Directories whose own files (not their a2* subdirectories) are pre-A2 builds.
PRE_A2_DIRS = ("rtl/synth", "rtl/synth/n3", "rtl/pnr", "rtl/pnr/n3", "rtl/sta", "rtl/sta/n3")
SCRIPT_SUFFIXES = (".sh", ".py", ".md")
ROLES = {
    "replay-only runner": "selects a build; on a pre-A2 selection it checks or replays and refuses to regenerate",
    "historical replay": "re-derives or re-checks pre-A2 evidence from the frozen artifacts, writing nothing new from a run",
    "pin": "names pre-A2 artifacts to pin them as historical evidence",
    "post-a2": "names a build root but selects only post-A2 builds",
    "mention": "prose in a comment, usage string or note; reads nothing",
    "test": "a test of one of the above, on fixtures or on the frozen artifacts",
    "audit": "this audit: the record, its check or the check's test",
}
BUILD_DIR = re.compile(
    r"rtl/(?:pnr|synth|sta)(?:/n3)?(?![A-Za-z0-9_.-])"
    r"(?!/(?:n3|a2)|/[A-Za-z0-9_.-]+\.(?:sh|py|md)\b)")
PATH_JOIN = re.compile(r"""["']rtl["']\s*[/,]\s*["'](?:pnr|synth|sta)["']""")
GATE_REPORT = re.compile(r"(?:report|request|inputs)_digital_top(?:_sdf)?(?:_n3)?\.(?:json|sha256)\b")


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


# Every match of the scan below contains one of these or a listed artifact path.
COARSE_TOKENS = ("rtl/pnr", "rtl/synth", "rtl/sta", '"rtl"', "'rtl'", "_digital_top")


def candidate_files(root: Path, listed: dict[str, str]) -> list[str]:
    """Text files that can name a pre-A2 artifact. In a checkout `git grep` finds
    them, tracked or not yet added, among some 28,000 files (most of them the
    append-only logs and decks under sim/); elsewhere, every file outside
    dot-directories."""
    if (root / ".git").exists():
        argv = ["git", "-C", str(root), "grep", "--untracked", "-l", "-I", "-z", "-F"]
        for token in (*COARSE_TOKENS, *sorted(listed)):
            argv += ["-e", token]
        try:
            found = subprocess.run(argv, capture_output=True)
        except OSError:
            found = None
        if found is not None and found.returncode in (0, 1):  # 1: no file matches
            return sorted(f for f in found.stdout.decode().split("\0") if f)
    return sorted(str(p.relative_to(root)) for p in root.rglob("*")
                  if p.is_file() and not any(part.startswith(".") for part in p.relative_to(root).parts[:-1]))


def artifacts(audit: dict) -> dict[str, str]:
    """path -> sha256 over every group; a path listed twice is an error reported by check()."""
    out: dict[str, str] = {}
    for group in audit.get("artifact_groups", []):
        out.update(group.get("files", {}))
    return out


def names_pre_a2(text: str, listed: dict[str, str]) -> bool:
    return bool(BUILD_DIR.search(text) or PATH_JOIN.search(text) or GATE_REPORT.search(text)
                or any(path in text for path in listed))


def scan_readers(root: Path, listed: dict[str, str]) -> set[str]:
    found = set()
    for name in candidate_files(root, listed):
        if name in listed or name.endswith(".md"):
            continue
        try:
            text = (root / name).read_text()
        except (OSError, UnicodeDecodeError):
            continue  # binary streams and unreadable files name nothing
        if names_pre_a2(text, listed):
            found.add(name)
    return found


def _named_paths(part: dict) -> list[str]:
    """The files one citation part names itself."""
    return [part[key] for key in ("file", "gds", "gds_pin") if isinstance(part.get(key), str)]


def _cited_paths(root: Path, part: dict) -> list[str]:
    """Every path one citation part rests on, as written: its files and its envelope's inputs."""
    paths = _named_paths(part)
    try:
        envelope = json.loads((root / part["file"]).read_text())
    except (KeyError, OSError, json.JSONDecodeError):
        return paths
    ref = _input_ref(envelope)
    if ref:
        paths.append(ref)
    for key in ("source", "reference"):
        value = envelope.get(key)
        if isinstance(value, dict):
            value = value.get("path")
        if isinstance(value, str):
            paths.append(value)
    for source in (envelope.get("environment") or {}).get("sources") or []:
        if isinstance(source, dict) and isinstance(source.get("path"), str):
            paths.append(source["path"])
    return paths


def check(root: Path) -> list[str]:
    try:
        audit = json.loads((root / AUDIT).read_text())
    except (OSError, json.JSONDecodeError) as exc:
        return [f"{AUDIT}: unreadable ({exc})"]
    errs: list[str] = []
    listed = artifacts(audit)
    count = sum(len(g.get("files", {})) for g in audit.get("artifact_groups", []))
    if count != len(listed):
        errs.append(f"{AUDIT}: an artifact is listed in more than one group")

    # 1. frozen bytes, and no unlisted file in a pre-A2 build directory
    for path, digest in sorted(listed.items()):
        try:
            actual = sha256(root / path)
        except OSError as exc:
            errs.append(f"pre-A2 artifact {path} is unreadable ({exc})")
            continue
        if actual != digest:
            errs.append(f"pre-A2 artifact {path} changed: sha256 {actual}, the audit records {digest}")
    for directory in PRE_A2_DIRS:
        if not (root / directory).is_dir():
            continue
        for entry in sorted((root / directory).iterdir()):
            name = f"{directory}/{entry.name}"
            if (entry.is_file() and not entry.name.startswith(".")
                    and not entry.name.endswith(SCRIPT_SUFFIXES) and name not in listed):
                errs.append(f"{name} is in a pre-A2 build directory and is not listed in {AUDIT}")
    for group in audit.get("artifact_groups", []):
        if not group.get("verify"):
            errs.append(f"{AUDIT}: group {group.get('name')!r} records no way to verify it")

    # 2. every reader accounted for, none stale
    readers = audit.get("readers", {})
    found = scan_readers(root, listed)
    for name in sorted(found - set(readers)):
        errs.append(f"{name} names a pre-A2 digital artifact or build directory and is not "
                    f"classified under 'readers' in {AUDIT}")
    for name in sorted(set(readers) - found):
        errs.append(f"{AUDIT}: reader {name} no longer names a pre-A2 artifact; remove the entry")
    for name, entry in sorted(readers.items()):
        if not isinstance(entry, dict) or entry.get("role") not in ROLES or not entry.get("note"):
            errs.append(f"{AUDIT}: reader {name} needs a role ({', '.join(ROLES)}) and a note")

    # 3. no graded row rests on a pre-A2 artifact; historical pins rest on frozen ones
    try:
        manifest = json.loads((root / MANIFEST).read_text())
    except (OSError, json.JSONDecodeError) as exc:
        return errs + [f"{MANIFEST}: unreadable ({exc})"]
    for section, want_listed in (("evidence", False), ("historical_evidence", True)):
        for row, cited in (manifest.get(section) or {}).items():
            for n, part in enumerate(cited if isinstance(cited, list) else [cited]):
                if not isinstance(part, dict) or "file" not in part:
                    continue
                where = f"{section}[{row!r}]" + (f"[{n}]" if isinstance(cited, list) else "")
                for ref in _named_paths(part) if want_listed else _cited_paths(root, part):
                    try:
                        path = repo_path(root, ref)
                    except ValueError as exc:
                        errs.append(f"{where}: {exc}")
                        continue
                    if want_listed and path not in listed:
                        errs.append(f"{where} cites {path}, which {AUDIT} does not freeze")
                    elif not want_listed and path in listed:
                        errs.append(f"{where} is a graded row resting on the pre-A2 artifact {path}")
    return errs


def main(argv: list[str]) -> int:
    root = Path(argv[0]).resolve() if argv else ROOT
    errs = check(root)
    for err in errs:
        print(f"check_pre_a2_audit: {err}", file=sys.stderr)
    try:
        audit = json.loads((root / AUDIT).read_text())
        summary = (f"{len(artifacts(audit))} pre-A2 artifact(s) and "
                   f"{len(audit.get('readers', {}))} reader(s)")
    except (OSError, json.JSONDecodeError):
        summary = "no readable audit"
    print(f"checked {summary} in {root / AUDIT}: {'FAIL' if errs else 'ok'}")
    return 1 if errs else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
