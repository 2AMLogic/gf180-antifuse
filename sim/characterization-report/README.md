# sim/characterization-report/

Reproducible per-split **device characterization** report. Pure
post-processing of committed `sim/cell-device-characterization/` evidence: no
simulation, no PDK, no ngspice, stdlib Python only.

**Scope.** This report covers cell *device* characterization only
(access-device OFF leakage and ON resistance, pre-breakdown capacitance, the
stock-model leakage floor). It is not a whole-block report. **Programming
yield, full sense margin and retention are `unmeasured`** and are emitted as
such in every bundle until a supported input type exists (#63 and #66 would
supply native corner envelopes and yield curves; neither is required here).

## Files

| Path | Role |
|---|---|
| `inputs.json` | The explicit input manifest: selected record ids with an `input_type` per record (`legacy_log` or `klt_run_report`), per-record sha256 pins (legacy: record file, netlist snapshot, digest over every raw log; klt: the access and capacitor record files and every selected klt run report), the expected PVT/sub-configuration grid, stimulus levels, and the pinned PDK revision. |
| `build_report.py` | The CLI driver and library facade: `build`, `main` and a module `__getattr__` / `__dir__` re-exporting the three siblings below, so `import build_report as B` keeps every attribute unchanged. |
| `model.py` | Schema and policies with no sibling imports: the constants every bundle carries, hashing and record-text helpers, `record_pins`, the `Supersedes` scanner, record / run-report compatibility and design-netlist staleness checks, and the grid reduction and record-headline verdict both loaders share. |
| `loaders.py` | The `legacy_log` (`load_record`) and `klt_run_report` (`load_klt_record`) evidence loaders -- the latter decoding each sub-configuration's run reports once through the campaign's own `klt/model.py` -- and `assemble_report`. Imports `model.py` one-way. |
| `render.py` | `render_md` (the bundle's `report.md`) and the T1 item-8 `envelope_for`. Imports `model.py` one-way. |
| `bundles/<bundle-id>/report.json`, `report.md` | The emitted bundle. `bundle-id` is the first 12 hex digits of the sha256 of `inputs.json`; content is deterministic (no timestamps). |
| `tests/test_build_report.py` | Unit tests on synthetic trees (two regions with different values, missing/failed/stale/superseded/incompatible/hash-mismatch inputs) for both input types, the facade `dir()` / `getattr()` parity over the three siblings, plus a byte-for-byte check of the committed bundle. |

## Use

```sh
python3 sim/characterization-report/build_report.py --check      # clean checkout reproduces the bundle
python3 sim/characterization-report/build_report.py              # write a bundle (refuses to overwrite a differing one)
python3 sim/characterization-report/build_report.py --print-pins # current hashes, for editing inputs.json
python3 -m unittest discover -s sim/characterization-report/tests
```

Bundles are append-only. Changing any selection or pin in `inputs.json` mints
a new bundle id; old bundles stay. Changing generator output for an existing
`inputs.json` requires bumping `generator_version` in both places.

## Input types

Each `records[]` entry in `inputs.json` names its type; the types may be mixed
in one manifest.

- **`legacy_log`** -- the retired local-ngspice harness's September evidence:
  `records/<rid>.md`, `netlist-snapshots/<rid>.spice` and the raw
  `corners/<rid>/*.log` files, read with the harness's own log-scalar parser.
- **`klt_run_report`** (#603) -- the `klt sim` campaign: an `access` block
  (the re-qualified `ioff` / `ron` reports, `records/<run-id>-c<N>.md`) and a
  `capacitor` block (the C-V `ilk` / `cval` reports,
  `records/<run-id>-c<N>-cv.md`), each with its run directory, its record
  file and the sha256 of every selected `report.json`. Per-corner decoding is
  the campaign's own library (`sim/cell-device-characterization/klt/model.py`:
  `ioff_points`, `ron_points`, `cv_leak_points`, `cv_cap_points`), so the
  bundle cannot interpret a report differently from the record that summarises
  it. Every corner keeps its klt status; a value's locator is
  `<report.json>#corners[<corner_id>].<measurements>` (e.g.
  `...#corners[ff/vbl=1.100_vwl=0.300V/125C].ibl`, and for a derived value the
  measurements it is computed from: `...ire,iim,vre,vim` for `R_on`,
  `...ire,iim` for `C`). The batch job id, backend, runner/client klt
  versions and engine version of every report are carried under
  `provenance.run_reports`.

## Policies

- **Input selection.** Explicit only: a record is consumed solely because
  `inputs.json` lists it, pinned by hash. No globbing, no "latest wins".
- **Supersession.** A selected record is stale if another committed record's
  `Supersedes` field names it, or if its netlist snapshot (legacy) or the
  design-netlist sha256 its run reports recorded in `netlist_closure` (klt) no
  longer equals the current `design/netlists/cell_candidateN.spice`. A stale,
  missing, hash-mismatched or incompatible (PDK revision -- the record's and,
  for klt, the worker's executed stamp -- record id, region claim) record is
  excluded from the values and disclosed; a corner whose log is missing or has
  unparsed measurements (legacy), or whose klt point is absent or not `pass`
  (klt), is disclosed as `missing_corner` / `failed_corner` with its klt
  status. Any such disclosure, and any unmeasured quantity, keeps `status` at
  `incomplete`.
- **No pooling.** Values are keyed region x access-sizing x capacitor-geometry
  x corner, each with a source locator. The only reductions are worst-case
  selections *within* one sub-configuration, which name the corner and source
  of the extreme. The record headlines (the legacy record's worst case across
  the four sub-configurations; the klt record's per-sub-configuration fast/hot
  and slow/cold lines) are recomputed from the raw evidence as a consistency
  check only.
- **Caveats carried through.** I_off is a gmin-floor upper bound; capacitor
  "leakage" is the stock model's structural value (exactly 0 under the legacy
  ngspice-46 harness; `1e-15 S x |V(PL)|` under ngspice 47), not oxide
  leakage; sizing and geometry levels are netlist defaults and doubling, not
  the ratified split-axis levels; the legacy source runs recorded a dirty
  working tree.

## Bundles

- `b96b46d29e4f` -- the first bundle (generator v1), built from the September
  `legacy_log` records under PDK `c6d73a35`. Those records are superseded by
  the PDK re-pin (`f6eeac7d`) and the bundle no longer matches its inputs
  hash; it is left in place as append-only evidence, not re-checked.
- `8916c17eb657` -- generator v2, `klt_run_report` inputs only: the access
  bench from the re-qualified runs `20261106-{041630,042521,042145}-f3fc70a`
  and the capacitor C-V bench from `20261129-205033-429d0c3` (#603). Status
  `incomplete` solely because programming yield, full sense margin and
  retention stay `unmeasured`; every region carries 45 access corners and 9
  capacitor corners in each of its four sub-configurations (180 and 36 per
  region), all with klt status `pass`.

## T1 item 8

The generator can print a generic item-8 envelope (`--emit-envelope`) but
refuses unless the report is `complete` and its item-8 contract is met. Neither
holds (programming yield, sense margin and retention are unmeasured, and there
is no digital-partition content), so no envelope exists and `signoff/` is
unchanged: item 8 stays `unmet`.
