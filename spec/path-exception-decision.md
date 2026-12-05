# Decision Record: One-Time Rewrite of Machine-Path Prefixes in Committed Reports

**Status**: Selected 2026-12-05 on #759: option (a), "narrowed to the files
that really carry a machine path". Per the selection's own record it was
"auto-selected under `--yolo` (confidence 78%), not an operator ruling"
(attended `/fleet:decide` round `20261205-r26`). This is a bounded, one-time
exception to the append-only rule, covering exactly the files and lines
listed here. It relaxes nothing else and sets no precedent for any other
edit to a committed record. To reverse: revert the rewrite commit; the
original bytes remain in git history, because the same selection rules out a
history rewrite.
**Date**: 2026-12-05
**Scope**: 28 committed files under `layout/` and `sim/`, 54 lines. Path
substrings only: no measurement, corner status, diagnostic, count, timestamp
or any other byte changes. The only other bytes that move are the 12 signoff
pins that hash those files (below).
**Base**: `15022164` (`origin/main`, 2026-12-05), the rewrite commit's
parent. Every count below was measured by the Builder at that commit. The
curation's file list (28 files) matches; the curation counted 53
operator-home occurrences, the Builder counts 54.

## Decision

The repository is public. Two machine-specific prefixes were embedded in
committed tool output: the operator's home directory (a `/Users/<name>`
path) and one mounted volume (a `/Volumes/<name>` path). Both are replaced
in place by a placeholder token, as 2AMLogic/gf180-surge#717 did for
path-only fields (`<repo>` / `<home>`):

| Machine prefix | Replaced by | Occurrences | Files |
|---|---|---|---|
| Operator home directory | `<home>` | 54 | the run's `stderr.txt`, two `layout/run3_top` DRC stage logs and the stage RDB, `layout/array_32x32/README.md` |
| Mounted volume | `<volume>` | 12 | `environment.ngspice_binary` in the run's 12 `report.json` |

The literal prefixes are deliberately not written in this record. Both are
readable in the removed lines of the rewrite commit.

| Files | Count | Changed lines | What held the path |
|---|---|---|---|
| `sim/cell-device-characterization/klt/post-layout/runs/20261126-073123-ce107ea/c{1,2,3}_{extracted,schematic}/{ioff,ron}/report.json` | 12 | 1 each | `environment.ngspice_binary` |
| the same 12 report directories, `stderr.txt` | 12 | 2 each | two `klt: warning:` lines naming the PDK search roots and the ambient init file |
| `layout/run3_top/drc_antenna_stage.log` | 1 | 14 | KLayout "Input file" and "Executing deck" lines |
| `layout/run3_top/drc_density_stage.log` | 1 | 2 | the same two kinds of line |
| `layout/run3_top/drc_antenna_stage.lyrdb` | 1 | 1 | the `<generator>` text |
| `layout/array_32x32/README.md` | 1 | 1 | a provenance-table cell quoting the deck path |

In the `.lyrdb` the token is written XML-escaped (`&lt;home&gt;`): a literal
`<home>` is parsed as an element and leaves the XML ill-formed. Parsed, it
reads `<home>` exactly as in the other 27 files.

Why a placeholder and not the repo's own portable forms: the flows that
commit a new report already scrub it on first commit. `rtl/scrub_report_paths.py`
(#285) collapses `$HOME` to `~` and the repo root to a repo-relative path;
`layout/native_deck.py` drops the host's PDK root from deck paths. Both
produce JSON that reads as portable tool output. This is a rewrite of
already-committed evidence in four formats (JSON, plain-text logs, an XML
database, Markdown prose), so it uses one visible token per prefix instead:
the token marks the exception in the artifact itself (a search for the two
tokens, escaped or not, finds exactly the 54 rewritten lines and nothing else
under `layout/` or `sim/`), it covers the mounted volume, which has no `~`
form, and it follows the precedent named on #759.

## Why this is an exception, and what it does not change

`sim/README.md` ("Append-only rule") and `CLAUDE.md` make `sim/` results
append-only evidence: "once a record is written, it is never edited or
deleted ... This applies even to typo fixes." Rewriting committed reports
therefore needed a decision, and #759 is that decision.

What the rule protects is unchanged. Every value a reader can quote from
these reports is byte-identical; the only bytes that moved named where a
tool lived on one machine. Left untouched, deliberately:

- **`report.json.sha256` beside each report.** It is the sha256 of klt's
  full, coverage-unelided report (`klt_report_payload` in
  `sim/harness/report.py`), not of the committed elided `report.json`, so it
  never matched its sibling before the rewrite and does not now. It is left
  as the tool wrote it. One consequence to know: re-fetching a report and
  eliding it used to reproduce the committed file byte for byte; that
  comparison now differs on exactly the one rewritten line.
- **`summary.json` and `sim/cell-device-characterization/klt/post-layout/README.md`.**
  Both are re-derived from the reports and byte-pinned by
  `tests/test_post_layout_campaign.py`; the rewrite touches no field they
  read.
- **Git history.**

## How it was checked

All checks are mechanical and run against the base.

1. **Path-only.** For each of the 28 files, the base bytes with the two
   prefixes replaced by the two tokens equal the rewritten bytes exactly:
   same line count, all 54 changed lines held a prefix, no other byte
   differs.
2. **Still parses; nothing else moved inside.** The 12 `report.json` parse
   and differ from the base in no JSON value except the one string that held
   a path. The `.lyrdb` parses, and its element sequence (tag, text,
   attributes) equals the base's once the prefix is normalized.
3. **Negative controls.** The same check rejects each of: one replacement
   undone, one changed measurement digit, one added newline, a timestamp
   edited on a path-free log line, the `.lyrdb` token left unescaped.
4. **Signoff pins.** The 12 `report.json` are cited in
   `signoff/manifest.json` under `supporting_evidence` with pinned
   `content_hash`es (`scripts/check_signoff_pins.py`, `signoff/verify.sh`),
   so those 12 pins moved to the rewritten bytes. Nothing else in the
   manifest changed, no graded `evidence` row cites a rewritten file, and
   the committed `signoff/report.json` is unchanged.
5. **Criterion.** The grep from the acceptance criteria,
   `git grep -lE '<operator home prefix>|<mounted-volume prefix>' -- layout sim`,
   prints nothing.

Checks 1 and 2 can be re-run at any time. `AFTER` resolves to the commit
that added this record, which is the rewrite commit, and `BASE` to its
parent, so the recipe still holds if the branch is rebased before it
merges. Set both variables to the real prefixes first; the values below are
placeholders.

```bash
AFTER=$(git log --diff-filter=A --format=%H -- spec/path-exception-decision.md)
BASE=$(git rev-parse "$AFTER^")
OP_PREFIX='/Users/<name>' VOL_PREFIX='/Volumes/<name>' python3 - "$BASE" "$AFTER" <<'PY'
import json, os, subprocess, sys, xml.etree.ElementTree as ET
base, after = sys.argv[1:3]
op, vol = os.environ["OP_PREFIX"].encode(), os.environ["VOL_PREFIX"].encode()
git = lambda *a: subprocess.run(["git", *a], check=True, capture_output=True).stdout
norm = lambda b: b.replace(op, b"<home>").replace(vol, b"<volume>")
files = git("diff", "--name-only", base, after, "--", "layout", "sim").decode().split()
assert len(files) == 28, files
for rel in files:
    old, raw = git("show", f"{base}:{rel}"), git("show", f"{after}:{rel}")
    unescaped = raw.replace(b"&lt;home&gt;", b"<home>").replace(b"&lt;volume&gt;", b"<volume>")
    assert norm(old) == unescaped, rel  # nothing moved except the two prefixes
    if rel.endswith(".json"):
        json.loads(raw)
    if rel.endswith(".lyrdb"):
        ET.fromstring(raw)  # the committed bytes must still be well-formed
print(len(files), "files: path-only")  # expected: 28 files: path-only
PY
```

## Not covered

- **Three gzip-compressed reports still carry the operator-home prefix in
  their decompressed content** (4 occurrences at `15022164`):
  `layout/array_32x32/drc_native_report.json.gz` (2),
  `layout/array_32x32/compact/native.lyrdb.gz` (1) and
  `layout/array_32x32/compact/orientation-control.lyrdb.gz` (1). `git grep`
  does not look inside compressed files, so neither the count behind #759
  nor check 5 reaches them. Rewriting them means re-compressing evidence and
  needs its own decision. The `layout/array_32x32/README.md` cell rewritten
  here describes the first of the three.
- **440 other tracked files carry a fleet-worker home path** (`/home/<user>`
  prefix; 432 under `sim/`, six under `layout/`, `rtl/README.md`,
  `spec/cell-candidates.md`, at `15022164`). None of them is one of the 28.
  Out of scope on #759, pending a separate ruling.
- **Loom-managed files** under `.loom/` and `.claude/` that mention paths;
  three tracked `.loom/` files name the volume.
- **Future reports.** The existing scrubbers cover the RTL and native-deck
  flows only. How the `klt sim` runner or an ingest-time step keeps machine
  paths out of new reports and `stderr.txt` captures is not decided here; the
  runner side belongs to `2AMLogic/klayout-tools`. No CI check for these
  prefixes was added: one would have to name them, and the fleet-path class
  above would fail it immediately.
