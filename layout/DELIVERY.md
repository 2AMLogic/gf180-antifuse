# Delivered layouts: in Git, or in the artifact store

A generated GDS larger than **5 MB as produced** (5,000,000 bytes, the fleet limit effective 2027-01-01) is not committed. Its bytes go to the fleet artifact store and Git keeps a manifest entry that names them by SHA-256. Compressing the file, cutting it into parts or using Git LFS does not change where it goes. This repository sets no lower limit.

Four delivered layouts were already over the limit on that date. They stay in Git, with their history, at exactly the bytes pinned under `grandfathered` in [`delivered.json`](delivered.json). The rule applies to the next revision of each, and to any new layout. No layout is held in the store yet.

| Layout (entry name) | Tracked today | GDS bytes |
|---|---|---:|
| `layout/array_32x32/density/array_32x32.gds` | `array_32x32.gds.gz` | 39,099,792 |
| `layout/compact_macro/compact_macro.gds` | `compact_macro.gds.gz` | 25,134,884 |
| `layout/compact_macro_periphery/compact_periphery.gds` | `compact_periphery.gds.gz` | 9,550,600 |
| `layout/antifuse_macro/antifuse_macro.gds` | `antifuse_macro.gds` | 5,609,140 |

## One selected revision per layout

[`delivered.json`](delivered.json) selects one revision of each layout. [`delivery.py`](delivery.py) is the only reader of that selection, and every writer, record test and replay asks it which bytes are delivered.

- A **`git`** selection pins the size and SHA-256 of the uncompressed GDS of a tracked file.
- A **`store`** selection names one manifest under [`manifests/artifacts/`](../manifests/artifacts/README.md) and the same size and SHA-256. The manifest must hold exactly one entry whose `name` is the layout's path in the first column above, whose `size` and `sha256` are those of the **uncompressed** GDS, and whose `media_type` is `application/x-gdsii`. The three gzipped layouts take the `.gds` path: the gzip was only a way to fit the file in Git.

A store selection is resolved from its manifest and summary alone. If the manifest or the entry is missing, if two entries carry the name, if the bytes are listed under another path, or if the entry's digest is not the selected one, every reader stops with an error. A tracked file of the same layout may still be in the checkout. It is never read for a store selection.

Each stored revision has its own manifest, `<id>-<UTC time>-<commit>.manifest.json`, and a summary beside it, `<id>-<UTC time>-<commit>.summary.json`. Neither is rewritten: a later revision adds a new pair. The summary gives the design revision (the commit the stream was generated at), the tool and PDK pins, the generating command, the records that must cite the revision, and the public copy.

## Delivering a new revision

A writer aimed at the layout's own place in the tree delivers. A writer aimed anywhere else writes scratch and uploads nothing, whatever the size. Another layout's place, the selection and the manifest directory are refused, by a writer and by every other output of these scripts (`--keep-unfilled`, `--composite`, a control's `--output`, `delivery.py fetch -o`), before anything is written. That holds for a hard link or a symlink to one of those files too. A scratch output replaces the file at its name and is never written into it, so a file it was linked to keeps its bytes. The density fill also takes `--deliver`, which delivers the stream it wrote to scratch.

| Layout | Delivers | Scratch |
|---|---|---|
| Density fill | `density/build.py --output "$work/filled.gds" --deliver` | `density/build.py --output "$work/filled.gds"` |
| Compact macro | `compact_macro/generate.py` | `compact_macro/generate.py --output "$work"` |
| Compact periphery | `compact_macro_periphery/generate.py --output layout/compact_macro_periphery` | `... --output "$work"` |
| Antifuse macro | `antifuse_macro/generate.py` | `antifuse_macro/generate.py --output "$work"` |

A delivery has three outcomes:

- `unchanged`: the stream is the selected revision already. For a tracked revision the file must be there and hold it. A missing or changed file is an error: restore it from Git.
- `git`: the stream is at most 5,000,000 bytes, so the tracked file is written and the selection pins it. Both are staged first and replaced together: if either cannot be, the tracked file (or its absence) and the selection stay as they were.
- `store`: the stream is one byte or more over. `klt artifact put` stores the uncompressed GDS, the manifest and summary are written, and the selection moves to them. The tracked file is left exactly as it was. Without a broker, or if the broker refuses, nothing in the tree changes. If two deliveries would use the same manifest name, one completes and the other is refused; run the refused one again.

The compact macro reads the periphery as an input through the same selection, so either can move to the store without the other. `macro_manifest.json` records the periphery input under its tracked path or its entry name, with the uncompressed SHA-256 in both cases.

## Two sets of checks

**Hosted CI** has no access to the store. It runs everything that needs only Git and the manifests:

```bash
python3 -I layout/delivery.py check          # limit, selections, manifests, summaries, records, public pointers
python3 -I layout/delivery.py verify-asset   # downloads each store-held layout's public copy and compares it
python3 -I scripts/check_artifact_manifests.py
python3 -I -m unittest discover -s tests -p 'test_layout_delivery.py'
```

`check` fails on a tracked layout over the limit (measured uncompressed), a layout under another wrapper or in parts, a Git LFS filter or pointer, and any record that does not cite the selected revision. A layout is any file named `.gds`, `.gds2`, `.gdsii`, `.oas` or `.oasis`, in any case, gzipped or not. Each must be one whole stream, from its first record to its end record, so a part is refused whatever its name. A name that goes on after the extension is taken as a wrapper or a part, except a `.sha256` file that holds one `sha256sum` line. A file of any size that begins as a layout under any other name is refused too, compressed with gzip, bzip2 or xz up to eight times or not at all, so the first of many small parts is enough. A compressed file that stops before its first byte of content counts as such a part. `check` does not open archives (tar, zip) or other compressors, and it does not recognise parts whose first bytes were changed or left out. Every place where a record file cites the revision is listed under the layout's `records`. Records cite the uncompressed SHA-256, and the size where they give one. The DRC and LVS records of a tracked gzip cite the gzip they read, and those historical digests stay as they are. For a store-held GDS the same records cite the entry's own SHA-256.

Each generator's `--check` compares a regenerated stream with the selection. A tracked revision is compared as before: byte for byte, with `cmp` for the density fill and the hierarchy comparison for the antifuse macro. A store-held revision is compared by SHA-256 and size with its manifest entry, which needs neither the store nor the file:

```bash
python3 -I layout/delivery.py compare layout/array_32x32/density/array_32x32.gds "$work/rebuilt.gds"
```

The compact macro is assembled from the periphery, so regenerating it needs the periphery's stream. Where that is store-held and no broker is configured, the assembly regenerates the periphery and uses it only if its SHA-256 and size are the selected entry's. The bytes are then the delivered revision, and a regenerated periphery that differs stops the assembly. Where a broker is configured the periphery is always fetched.

**A broker-connected runner** (a fleet worker with `KLT_ARTIFACT_BROKER` set) runs the checks that need the delivered bytes. Each one obtains them from `delivery.py`, which calls `klt artifact get` for the selected entry and re-hashes the result before a check sees it. A refused, missing, short or mismatched fetch stops the check. No tracked or regenerated stream is used instead. A check makes one selection and keeps the bytes verified against it, in memory or in a private file, so a delivery made while it runs cannot mix two revisions. Nothing read for one check is kept for the next.

```bash
python3 -I layout/delivery.py custody                       # see Custody
python3 -I layout/delivery.py fetch layout/compact_macro/compact_macro.gds -o "$work/delivered.gds"
uv run --no-project --script layout/compact_macro/connectivity.py --check     # also refuses its three controls; takes no --gds
uv run --no-project --script layout/compact_macro/check.py --check
uv run --no-project --script layout/compact_macro_periphery/measure.py --check
uv run --no-project --script layout/compact_macro_periphery/interface.py --check
uv run --no-project --script layout/compact_macro_periphery/verify.py drc --output layout/compact_macro_periphery/drc
uv run --no-project --script layout/compact_macro_periphery/verify.py lvs --output layout/compact_macro_periphery/lvs
uv run --no-project --script layout/compact_macro_periphery/verify.py drc --top compact_macro --output layout/compact_macro/drc
uv run --no-project --script layout/compact_macro_periphery/verify.py lvs --top compact_macro --output layout/compact_macro/lvs
uv run --no-project --script layout/antifuse_macro/verify.py --variant array_32x32 --controls
uv run --script layout/array_32x32/replay.py --target density --klayout-binary "$KLAYOUT_BIN" --output "$work/replay"
uv run --no-project --script scripts/check_hres_coverage.py --check --delivered
uv run --no-project --with klayout==0.30.13 --with klayout-tools==0.9.2 python -m unittest -v \
  tests/test_compact_macro_assembly.py tests/test_compact_macro_periphery_interface.py tests/test_antifuse_macro.py
```

`verify.py --gds` gives a deck another stream, such as a damaged control, and `connectivity.py --gds` measures one or makes a control from it. Both refuse the place where a layout is delivered, because an older file may still be there. The connectivity report of such a stream says that it is a scratch stream and not the delivered revision.

Set `LAYOUT_DELIVERY_KLT` to run another `klt`, for example `uvx --from klayout-tools==X.Y.Z klt`.

In hosted CI the tests that replay a store-held macro are skipped with the reason "the delivered stream is held in the artifact store: runs on a broker-connected runner". That is the only skip the KLayout test step accepts. On the runner above they run on the fetched bytes. The regeneration comparisons are not skipped. The HRES census keeps a row per store-held layout with the SHA-256 it was counted on. Hosted CI accepts the row only for the selected revision, and `--delivered` recounts it from the fetched bytes.

## Custody

Where a spec, a T1 item or an acceptance criterion asks for a committed GDS, a tracked file that is the selected revision satisfies it. A manifest entry satisfies it only when the broker-backed verify reports `ok` for that exact output:

```bash
python3 -I layout/delivery.py custody layout/compact_macro/compact_macro.gds
```

The selection, and the tracked file or the manifest and its summary, must be the ones in the commit at `HEAD`. A file that is only in the checkout is refused, and the report names the commit.

For a store-held layout this also runs [`klt artifact verify MANIFEST`](https://github.com/2AMLogic/klayout-tools/blob/69d5e82eeaf118fced56639314d5504e82a68699/docs/cli/artifact.md#verify) against the broker and requires exit 0, an `ok` report that is not a `--local` one, and an `ok` row with the selected name, size and SHA-256. It fails if no broker is configured, if the broker refuses, if the bytes are missing or do not match, or if the report is `ok` only for another entry.

Schema validation, `klt artifact verify --local`, the summary, a matching regenerated digest and the public copy do not establish custody. None of them shows that the store holds the bytes. The tests in `tests/test_layout_delivery.py` run against a stand-in for `klt` over a directory. They show how each answer is handled, and they establish custody of nothing.

## Public copy at first use

The store is private. The change that first delivers a layout through it also does the following, in the same pull request:

1. Publishes the GDS as a GitHub release asset. The summary fixes its address: release tag `<id>-<UTC time>-<commit>` (the manifest's file name without `.manifest.json`), asset `<file>.gds.gz`. The asset may be gzipped.
2. States the uncompressed SHA-256 in the release notes and in the layout's README. It equals the manifest entry's.
3. Verifies the download: `python3 -I layout/delivery.py verify-asset NAME FILE` for a local file, or with no arguments to download every store-held layout's asset. A copy whose uncompressed bytes differ fails. Hosted CI runs the second form on every push.
4. Points the layout's README link at the asset, and gives any workflow that renders the layout the asset as its input. List such a workflow under the layout's `previews` in `delivered.json`. `check` fails until the README and each listed workflow contain the asset's address and the README states the SHA-256.

The root README and `.github/workflows/layout-preview.yml` show `layout/array_32x32/array_32x32.gds`, a separate 3,599,758-byte tracked file, and are not affected. The public copy is not the custody record: custody is established only as above.

## Consumers that pin a revision

Nothing in history moves, so a consumer that pins a commit of this repository and the SHA-256 of a tracked GDS keeps resolving. The Run 3 staging script of `2AMLogic/gf180-ws-run3` pins commit `83414428` and the digest of `layout/antifuse_macro/antifuse_macro.gds` at that commit in this way.

To move to a store-held revision, a consumer pins the commit that selects it and reads `layout/delivered.json` there for the size and uncompressed SHA-256. It then downloads the release asset named in the revision's summary and verifies it with `delivery.py verify-asset`, or with `gzip -dc FILE | sha256sum`. A fleet worker can instead run `delivery.py fetch`, which reads the store.
