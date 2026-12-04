# Guard-spacing sweep of the 10 V level shifter

The `ls_hv10` inter-device gap swept at 0 / 2.5 / 5 / 10 / 15 µm ([issue
#584](https://github.com/2AMLogic/gf180-antifuse/issues/584)). Each point
regenerates the shifter with the gap, assembles the addressed array, applies
the density fill and runs the full GF180D native deck (`decks=all`, deep mode,
763 rule categories) on the filled layout. One record per point under
`records/<point>/`; there is no aggregate. The 15 µm point is the candidate
committed by #583; the 0 µm point is the original shifter.

## Per-point records

| Gap (µm) | Shifter SHA-256 (first 12) | Filled GDS SHA-256 (first 12) | Extent (µm) | Total | `MDN.5c` | `MDP.4b` | Other five rules | Coverage | Record |
|---:|---|---|---|---:|---:|---:|---|---|---|
| 0 | `e0aae485c866` | `a264fc6d555d` | 2769.16 × 1852.99 | 244 | 0 | 0 | `CO.4` 210, `DF.13_MV` 3, `DF.6_MV` 14, `MDN.17` 3, `PL.4_MV` 14 | 763 of 763, satisfied | [evidence](records/0um/evidence.json) · [report](records/0um/native-drc.json.gz) |
| 2.5 | `45d317078b86` | `df3df20fc920` | 2769.16 × 1852.99 | 244 | 0 | 0 | same | 763 of 763, satisfied | [evidence](records/2.5um/evidence.json) · [report](records/2.5um/native-drc.json.gz) |
| 5 | `b4ced4c1f65f` | `6b31002d5cf3` | 2769.16 × 1852.99 | 244 | 0 | 0 | same | 763 of 763, satisfied | [evidence](records/5um/evidence.json) · [report](records/5um/native-drc.json.gz) |
| 10 | `e01866553bbe` | `d216246507b9` | 2769.16 × 1852.99 | 244 | 0 | 0 | same | 763 of 763, satisfied | [evidence](records/10um/evidence.json) · [report](records/10um/native-drc.json.gz) |
| 15 | `1dfa1c3f4220` | `a46d5775db2e` | 2769.16 × 1852.99 | 244 | 0 | 0 | same | 763 of 763, satisfied | [evidence](records/15um/evidence.json) · [report](records/15um/native-drc.json.gz) |

Every record's `provenance.input.content_hash` equals its `filled_sha256`, and
`coverage_assertion.satisfied` is true in every report. `python3
layout/array_32x32/guard-spacing/sweep/check.py` verifies both, the marker
lists, the extent and the anchor comparison; `tests/test_guard_spacing_sweep.py`
runs it in CI. The array extent does not change with the gap: the added
shifter width is absorbed by the selector-bank pitch, so no point has an area
cost.

Toolchain for every point: klt 0.9.2 (`uvx --from klayout-tools==0.9.2`),
deck tree `sha256:8af3b487…` (`gf180mcu.drc`, open_pdks `f6eeac7d`, variant
D), standalone KLayout 0.30.12 (`/usr/bin/klayout`, recorded per record under
`klayout_binary`). The report's own `provenance.klayout_version` of 0.30.14 is
the Python wheel, not the executable that ran the deck
([klayout-tools#8133](https://github.com/2AMLogic/klayout-tools/issues/8133)).

## Minimum clearing spacing: not resolved

On a fresh run `MDN.5c` and `MDP.4b` are both 0 at every swept point,
including 0 µm. The first swept point where both counts are 0 is therefore
0 µm, but that is not a clearing: the seven `ls_hv10` markers that the gap
supposedly removes do not appear in any fresh Linux run at any spacing, so
those runs cannot measure the spacing that removes them. The macOS replay
below does see markers that vary with the gap, so this is a statement about
the Linux runs, not about the deck. The grid resolution
(2.5 µm below 5 µm) is not the limiting uncertainty; the limiting fact is
that the markers themselves do not reproduce.

The surviving `MDN.5c` marker in `cell_candidate2_A2x_Gmin` (the 8 µm
asymmetric NMOS access device, not a `ls_hv10` result) is checked at every
point and recorded separately as `surviving_mdn5c_marker`: false at all five.
The archived reports carry it at both anchors.

## The anchors

| Point | Archived report | Archived total | Fresh total | Filled GDS | Rule delta, fresh minus archived |
|---|---|---:|---:|---|---|
| 0 µm | [`density/native-drc.json.gz`](../../density/native-drc.json.gz) | 258 | 244 | identical (`a264fc6d…`) | `MDN.10c` −6, `MDN.5c` −5, `MDP.4b` −3 |
| 15 µm | [`native-drc.json.gz`](../native-drc.json.gz) | 251 | 244 | identical (`a46d5775…`) | `MDN.10c` −6, `MDN.5c` −1 |

The harness reproduces both anchor layouts byte for byte: the 0 µm filled
GDS is the committed density baseline, its shifter is the committed
`ls_hv10.gds` and its unfilled array is the archived `baseline/array_32x32.gds`; the
15 µm shifter, unfilled array and filled GDS match the #583 hashes. Five rule
counts (`CO.4`, `DF.13_MV`, `DF.6_MV`, `MDN.17`, `PL.4_MV`) equal the archives
at both anchors. The entire difference is the three rules `MDN.10c`,
`MDN.5c` and `MDP.4b`: every marker of those rules in the archived runs is
missing here, at both anchors and at the three interior points.

This is the same gap the repository already records for
[`array_region_ii`](../../../array_region_ii/README.md#native-mdn-replay): its
original macOS capture lists `MDN.10c` and `MDN.5c` markers that fresh Linux
and macOS replays both return without, and the cause of the original
capture's extra markers remains open. The archived `ls_hv10` delta
(`MDN.5c` 5 → 1, `MDP.4b` 3 → 0 between the two anchors) is therefore a
difference between the two archived captures, not something a fresh run
reproduces; it cannot be attributed to the geometry change on this evidence.
The standalone KLayout version is not the cause: 0.30.13 and 0.30.14 binaries
give the same 252-marker unfilled 0 µm result as 0.30.12.

## Mechanism: not supported by the Linux replay

Scope: everything in this section comes from the published Linux runs (standalone
KLayout 0.30.12, `/usr/bin/klayout`). It is not a portable refutation of the
DRC mechanism; see [Counterexample](#counterexample-same-input-different-result-on-macos-arm64)
below.

The suspected mechanism was that closely abutted 10 V devices merge
guard/tap geometry so that some NCOMP edges have no substrate tab within
15 µm, and that separating the devices lets each device's own P+ guard serve
its own NCOMP. `instrument.drc` runs the deck's own layer derivations and the
`MDN.5c` / `MDP.4b` statements verbatim on the standalone shifter, writing
every intermediate region; `mechanism.py` runs it at each spacing in flat and
deep mode, runs the deck's LDNMOS and LDPMOS rule decks on the same cell
through klt, and tabulates the nearest P+ edge for every edge the rule
examines. Raw output is under `mechanism/<point>/`.

`MDN.5c` takes the bounding box of each N+ cluster that touches MVSD, keeps
the middle 99 % of each box edge, discards the parts within 15 µm of any
PCOMP, and flags what remains inside NCOMP and inside a PCOMP enclosure.
`MDP.4b` does the same for the DNWELL edges against the LDPMOS's own P+.

| Quantity | 0 µm | 15 µm |
|---|---|---|
| NCOMP cluster boxes (the two `ldn20` devices) | `[14.74, 3.36, 18.56, 13.36]`, `[23.48, 3.36, 27.30, 13.36]` | `[44.74, 3.36, 48.56, 13.36]`, `[68.48, 3.36, 72.30, 13.36]` |
| NCOMP edges examined | 8 | 8 |
| NCOMP edges with no P+ within 15 µm | 0 | 0 |
| Nearest P+ edge of an NCOMP edge: side / top / bottom | 0.40 µm / 1.50 µm / 1.50 µm, the device's own closed P+ ring | 0.40 µm / 1.50 µm / 1.50 µm, the device's own closed P+ ring |
| `MDN.5c` error edges, flat / deep | none / none | none / none |
| DNWELL edges with no P+ within 15 µm | 0 (nearest 2.50 µm, the `ldp8`'s own P+) | 0 (nearest 2.50 µm) |
| `MDP.4b` error edges, flat / deep | none / none | none / none |
| Deck on the standalone cell (klt, deep) | `MDN.17` ×3 only | `MDN.17` ×3 only |

In the Linux replay no NCOMP edge lacks a substrate tap within 15 µm at 0 µm,
and nothing clears at 15 µm. Each 10 V device carries its own closed P+ ring 0.40 µm from its
N+ regions; the leaf cells are identical at every spacing and the gap only
moves the devices apart, so the rule's intermediate geometry is the same at
every point up to translation. The `MDN.17` ×3 in `ldp8` is the pre-existing
recommendation marker, unchanged by the gap and out of scope here.

The archived `ls_hv10` `MDN.5c` markers are the top-edge pieces of the second
`ldn20`'s source, strip and drain N+ at y = 13.36 µm; the `ldn20` marker is
the left edge of the first `ldn20`'s source; the `MDP.4b` markers are the
left, top and bottom DNWELL edges of the second `ldp8`. In the rule replica
each of these edges lies 0.40 µm, 1.50 µm or 2.50 µm from the device's own
P+ and is excluded. [0 µm](mechanism/0um/summary.json) ·
[15 µm](mechanism/15um/summary.json)

## Counterexample: same input, different result on macOS arm64

An independent replay of the submitted generators, the full native deck at all
five points and the instrument (macOS arm64, KLayout 0.30.12, binary SHA-256
`227b0d4c1d9e92d31e0882f1f0f0f840163eccc3615b8a5a28dd43b8450ee2cf`, klt
0.9.2, open_pdks `f6eeac7d`) reproduced all five GDS hashes and all 35 rows of
numeric parasitics. The marker counts differ from the Linux runs, which give
244 at every spacing. The values below are the reviewer's observations from
that replay, kept alongside the Linux measurements and not merged with them:

| Gap (µm) | Filled-array total | Array MDN.5c / MDP.4b | Isolated shifter MDN.5c / MDP.4b | NCOMP edge distances returned as null |
|---:|---:|---:|---:|---:|
| 0 | 255 | 5 / 0 | 4 / 3 | 4 |
| 2.5 | 253 | 3 / 0 | 2 / 0 | 2 |
| 5 | 255 | 2 / 3 | 1 / 3 | 1 |
| 10 | 252 | 2 / 0 | 1 / 0 | 1 |
| 15 | 251 | 1 / 0 | 0 / 0 | 0 |

The native check is not repeatable on that machine. Three runs on the exact
0 µm stream (one thread, same executable and options, all 763 categories)
gave 255, 255 and 258 markers with equal provenance; the third adds three
`MDP.4b` markers inside `ls_hv10`. Eight fresh processes on the 0 µm shifter
alone alternated between 8 and 11 findings on the LDNMOS/LDPMOS subset. The
engine investigation is tracked in
[#585](https://github.com/2AMLogic/gf180-antifuse/issues/585).

What this does and does not establish:

- The placement and parasitic costs of the gap are established; they do not
  depend on the DRC engine.
- A portable minimum clearing gap is not established, and the mechanism
  conclusion above is not a general refutation. It holds for the Linux runs.
- Null edge distances (an NCOMP edge with no facing P+ pair) occur in the
  macOS runs. `mechanism.py` keeps them as `null` with the edge coordinates,
  counts them in its progress line and still completes all five points.
  When validating a fresh capture, check the summary against its raw output
  even when an edge has no pair or the native deck reported a finding; a
  summary row with a null distance is not evidence that the edge is clear.

## Route parasitics

The parasitic cost of the longer shifter interconnect is recorded per point in
[`measurements/guard-spacing-sweep`](../../../../measurements/guard-spacing-sweep/README.md).

## Reproduce

Set `PDK_ROOT` to the open_pdks installation holding `gf180mcuD`. The points
run one at a time; each takes about two minutes on an otherwise loaded
8-vCPU host.

```bash
export PDK_ROOT=/path/to/pdks
python3 -m unittest discover -s tests -p 'test_guard_spacing_sweep.py'
uv run --script layout/array_32x32/guard-spacing/sweep/sweep.py --records "$RUNNER_TEMP/records"
uv run --script layout/array_32x32/guard-spacing/sweep/sweep.py --annotate --records "$RUNNER_TEMP/records"
uv run --script layout/array_32x32/guard-spacing/sweep/mechanism.py --output "$RUNNER_TEMP/mechanism"
uv run --script layout/array_32x32/guard-spacing/sweep/pex.py --output "$RUNNER_TEMP/pex"
python3 layout/array_32x32/guard-spacing/sweep/check.py --records "$RUNNER_TEMP/records" \
  --mechanism "$RUNNER_TEMP/mechanism" --pex "$RUNNER_TEMP/pex"
```

`--klayout-binary` on `sweep.py` and `--klayout` on `mechanism.py` select the
standalone KLayout; the default is `klayout` on `PATH`. `--fill-script` takes
an offline copy of the pinned GF180 fill generator.
