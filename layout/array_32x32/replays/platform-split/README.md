# Platform split: one separation check, two KLayout 0.30.12 builds

This directory is the controlled comparison behind the engine-dependent
`MDN.5c` and `MDP.4b` counts in the [parent README](../../README.md#reference-count-per-claim).
A 464-byte two-layer GDS and a 17-line DRC script, run in fresh
single-threaded processes on byte-identical input, return different marker
counts on the two builds that produced the full-array replays. It reproduces
the platform split in isolation. It does not identify the engine cause and it
establishes no spacing limit.

## Input and expression

`guard-pair.gds` (SHA-256 `c746f754…`, top cell `guard_pair`, dbu 0.001 µm,
no timestamps) holds four polygons and nothing else. Layer 1/0 carries two
6.66 × 9.64 µm rectangles. Layer 2/0 carries two 0.36 µm-wide rings, each
2.5 µm from its rectangle on every side; the two ring-and-rectangle groups are
3.4 µm apart. Each ring is one ten-vertex polygon that closes on itself at a
corner.

`separation.drc` (SHA-256 `b1270dac…`) needs no PDK. It evaluates
`well.drc(separation(guard, euclidian) <= 15.um).polygons(0.001.um)` and
writes the bounding boxes of that exclusion and the central 99 % of the well
edges that do not interact with it and lie inside the guard holes. It declares
one thread and flat mode. The declared report database receives no output; the
JSON file holds the result.

The five files under `controls/` are derived from the pair without changing any
well-to-ring clearance: each rectangle and ring on its own (`left`, `right`),
the pair mirrored about the y axis (`mirrored`), translated by (240, 43) µm
(`translated`), and written in the reverse insertion order (`reverse`).
`evidence.json` records every input hash, the geometry of each input, and the
change that produces each control.

## Builds

| Platform | `-v` | Executable SHA-256 | Host | Same executable as |
| --- | --- | --- | --- | --- |
| `linux` | `KLayout 0.30.12` | `1e67b171…` | x86-64 Linux container; package `klayout 0.30.12-1 amd64` | the [Linux full-array replays](../linux/density/evidence.json) |
| `macos-arm64` | `KLayout 0.30.12` | `227b0d4c…` | Apple Silicon, macOS 27.2.1 | the [macOS full-array captures](../macos-arm64/evidence.json) |

The two builds print the same version string. Only their digests distinguish
them. The Linux package, library and container-image digests are in
`evidence.json` under `executables.linux.package`.

## Results

`runs.json` holds the JSON the deck wrote for every process, 112 runs in
total. `evidence.json` recounts it; the test suite binds the two.

| Input | Linux, 8 runs | macOS, runs | macOS markers |
| --- | --- | ---: | --- |
| `guard-pair` | 0 in 8/8 | 24 | 3 in 24/24 |
| `left`, `right` | 0 in 8/8 each | 8 each | 0 in 8/8 each |
| `mirrored`, `translated`, `reverse` | 0 in 8/8 each | 8 each | 3 in 8/8 each |

Both builds return the same exclusion polygon for the west group: the ring's
inner opening widened by one database unit, `[31.819, 1.859, 43.481, 16.501]`.
For the east group they differ. Linux returns its full opening,
`[47.599, 1.859, 59.261, 16.501]`, and no edge survives. macOS returns a
2.5 µm strip along the east wall only, `[56.759, 1.859, 59.261, 16.501]`, so
the west, north and south edges of the east rectangle survive:

```
[50.1,   4.408, 50.1,   13.952]   west edge
[50.133, 14.0,  56.727, 14.0 ]   north edge
[56.727, 4.36,  50.133, 4.36]    south edge
```

Each rectangle on its own returns the full opening and zero markers on both
builds, so the pair interaction is needed. In every macOS run of every
transformed pair the three markers sit on whichever rectangle lies east,
whatever its insertion order; translation moves them by exactly (240, 43) µm.

## What was replayed

The Linux half was replayed on 2026-11-29 on Ubuntu 24.04 x86-64 whose
`klayout` executable has the recorded digest `1e67b171…`. All six inputs, eight
runs each, 48 processes, gave JSON byte-identical to the archived Linux runs.

The macOS half was **not** replayed by the Builder: no macOS build was
available. Its 24 + 40 runs come from the artifact archive alone. Replaying it
on the recorded macOS executable is the open live check.

## Replay

With an explicit executable and no PDK. The result for a recorded build must
match that build's row above; `tests/test_array_native_replay.py` does the same
for every input when the `klayout` on `PATH` has a recorded digest, and skips
otherwise.

```sh
KLAYOUT_BIN=$(command -v klayout)
"$KLAYOUT_BIN" -v
sha256sum "$KLAYOUT_BIN"
"$KLAYOUT_BIN" -b -r layout/array_32x32/replays/platform-split/separation.drc \
  -rd "input=$PWD/layout/array_32x32/replays/platform-split/guard-pair.gds" \
  -rd "json=$PWD/pair.json"
cat pair.json
```

The complete run sets, with the instrumented deck that first showed the
variation, the Ubuntu `replay.sh`, and both hosts' normalized geometry
signatures, are stored under these digests. Retrieve them with
`klt artifact get`:

| Archive | SHA-256 | Holds |
| --- | --- | --- |
| `antifuse-mdp4b-separation.tar.gz` | `e6da6c28eb19ad814d331d2da4cb9164885272226b64e79ca1006e1ca0baec78` | 88 macOS processes: the instrumented deck in deep and flat mode, the pair, and the controls |
| `antifuse-guard-linux-macos.tar.gz` | `e1cc5de0d0bbe30fcd11074b04337acfd9dbb09e70c6706e11fcdd73df0faba9` | 72 Ubuntu processes, the 88 earlier macOS reports, `replay.sh` and `compare_hosts.py` |

```sh
klt artifact get e6da6c28eb19ad814d331d2da4cb9164885272226b64e79ca1006e1ca0baec78 --repo 2AMLogic/gf180-antifuse -o antifuse-mdp4b-separation.tar.gz
klt artifact get e1cc5de0d0bbe30fcd11074b04337acfd9dbb09e70c6706e11fcdd73df0faba9 --repo 2AMLogic/gf180-antifuse -o antifuse-guard-linux-macos.tar.gz
```

The instrumented deck's larger input also varies between repeated macOS runs:
0 or 3 `MDP.4b` markers in 12 deep and 12 flat runs, with the ten input layers,
the derived guard polygons and the well edge centres identical across repeats
and the separation stage's exclusion polygon the part that changes. Ubuntu
returned 0 in 12/12 in both modes with every intermediate identical.

## Scope

The engine behaviour is reported upstream as
[klayout-tools#8141](https://github.com/2AMLogic/klayout-tools/issues/8141),
filed generically with a self-contained generator for the input. Diagnosing the
KLayout internals, a fix, and any spacing conclusion remain outside this
record. The full signoff deck, not this reduced expression, decides signoff.
