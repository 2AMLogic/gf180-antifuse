# manifests/artifacts

One `<bench>-<run-id>.manifest.json` per run whose raw outputs live in the
fleet artifact store (`klt artifact put --manifest ...`). Every entry's `uri`
starts with `artifact:`; entry names keep the `<corner-id>` so per-corner
results stay separable. Manifests name no endpoint, bucket or account.

Check locally: `python3 scripts/check_artifact_manifests.py`
Verify bytes (needs the broker): `klt artifact verify <manifest>`

## Layout revisions

A generated GDS over 5 MB as produced is delivered here and not committed
([`layout/DELIVERY.md`](../../layout/DELIVERY.md)). Each stored revision has
its own pair of files, written once by `layout/delivery.py` and never edited:

- `<id>-<UTC time>-<commit>.manifest.json`: one entry whose `name` is the path
  the GDS would have had in the tree (for example
  `layout/compact_macro/compact_macro.gds`), whose `size` and `sha256` are those
  of the **uncompressed** GDS, and whose `media_type` is `application/x-gdsii`;
- `<id>-<UTC time>-<commit>.summary.json`: the design revision, the tool and
  PDK pins, the generating command, the records that must cite the revision and
  the release asset that is its public copy.

`layout/delivered.json` selects which revision of each layout is delivered.
`python3 -I layout/delivery.py check` validates every pair. A layout entry
counts as a committed GDS only when `python3 -I layout/delivery.py custody`
passes, which needs the broker: a valid manifest, `klt artifact verify --local`
and the summary do not show that the store holds the bytes.
