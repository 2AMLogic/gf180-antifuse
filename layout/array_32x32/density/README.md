# Addressed-array density fill

This filled GDS removes the eight chip-area density findings from the 32 × 32 addressed macro. The fill occupies the existing 5.1312 mm² outline. The filled view and the archived unfilled layout have identical device masks, conductors, labels and instance properties. The generator removes the dedicated dummy-fill cell and compares the entire hierarchy at zero database-unit tolerance. It then inserts each dummy polygon in a fixed order using its full geometry. The same 39,099,792 bytes rebuild on Ubuntu and macOS with Python KLayout 0.30.14. [Filled stream](array_32x32.gds.gz) · [Verification results](evidence.json)

The delivered stream is the revision selected in [`layout/delivered.json`](../../delivered.json), today the tracked file linked above. A later revision over 5 MB as produced is held in the artifact store and published as a release asset ([delivery rules](../../DELIVERY.md)).

| Mask | Drawn and dummy coverage |
|---|---:|
| COMP | 51.61% |
| Poly2 | 61.07% |
| Metal1 | 69.35% |
| Metal2 | 69.01% |
| Metal3 | 59.82% |
| Metal4 | 55.97% |
| Metal5 | 66.63% |

The previous native GF180D report listed 266 markers, including one each for DCF.1b, PL.8, M1.4, M2.4, M3.4, M4.4, M5.4 and MT.3. None of these eight remains on the filled stream. The archived native run with an explicit category inventory reports 258 markers on device or cell masters and no antenna marker. The Linux replay returned 244, with all 244 shared markers identical by rule, cell and coordinates. macOS returned 255, 255 and 258 on this exact input. The last run reproduced the full archive, and each 255 run lacks the same three MDP.4b markers. [Per-run comparison](../README.md#same-input-variation-on-macos-arm64) GF180D declares eight density output categories conditionally on detecting those failures. The filled run covers all 763 categories from the deck enumeration; the unfilled run covers those categories plus eight. The curated deck still reports 16,849 markers. Both archived marker reports include coordinates. [Native DRC](native-drc.json.gz) · [Curated DRC](curated-drc.json.gz)

Native LVS matches all 2,944 devices, 1,611 nets and 75 same-named pins. A select open changes a pin name, a row short mismatches four nets and a missing p-well mismatches one device and two nets. [Native LVS cross-reference](native.lvsdb.gz) The physical connectivity probe reaches the expected 459 named nets and rejects its seven open, short, duplicate placement and transform controls. The curated LVS run finds 3,511 devices per side and 86 additional extracted body nets on the asymmetric shifters. [Curated comparison](curated-lvs.json.gz) Programming behavior, coupling to the added dummy masks and any full-die density result require integration and extraction. The fill generator uses the archived unfilled GDS as its default input. [Original floorplan](../baseline/array_32x32.gds) · [Compact array and comparison records](../README.md)

## Replay

Use the parent array's GF180D open_pdks revision, native KLayout executable and Python tools. Pass that executable to klt explicitly and keep its own `-v` output beside the report, since klt's `provenance.klayout_version` is the Python wheel. The generator fetches one SHA-256-pinned fill implementation and also accepts an offline copy via `--fill-script`. Run from the repository root.

```bash
work=$(mktemp -d)
python3 -I layout/delivery.py fetch layout/array_32x32/density/array_32x32.gds -o "$work/delivered.gds"  # the selected revision, re-hashed
uv run --script layout/array_32x32/density/build.py --output "$work/rebuilt.gds"
cmp "$work/rebuilt.gds" "$work/delivered.gds" || exit 1
uv run --script layout/array_32x32/check.py --array-layout "$work/delivered.gds"
uv run --script layout/array_32x32/native_lvs.py --array-layout "$work/delivered.gds" --output "$work/native" --case array --case select_open --case row_short --case missing_pwell

KLAYOUT_BIN=$(command -v klayout)
"$KLAYOUT_BIN" -v > "$work/klayout-version.txt"
klt=(uvx --from klayout-tools==0.9.2 klt)
native=(--engine klayout --pdk gf180mcuD --pdk-root "$PDK_ROOT" --klayout-binary "$KLAYOUT_BIN" --deck-var variant=D --deck-var decks=all --deck-var threads=1)
"${klt[@]}" drc "${native[@]}" --list-rule-categories > "$work/categories.txt" || exit 1
"${klt[@]}" drc "$work/delivered.gds" --top array_32x32 "${native[@]}" --expect-rule-categories-file "$work/categories.txt" --format json > "$work/native-drc.json"
"${klt[@]}" drc "$work/delivered.gds" --top array_32x32 --deck gf180mcu --format json > "$work/curated-drc.json"
jq --arg gds "$work/delivered.gds" --arg cdl "$PWD/layout/array_32x32/reference.spice" ' .layout.file = $gds | .reference.netlist = $cdl ' layout/array_32x32/lvs_request.json | "${klt[@]}" lvs - --format json > "$work/curated-lvs.json"
```

Both DRC commands currently return findings. The recorded Linux run returned 244. Compare each run with the [Linux capture](../replays/linux/density/evidence.json) and [macOS captures](../replays/macos-arm64/evidence.json). The curated LVS run also returns a mismatch. The native DRC archive uses a PDK-relative deck filename. `replay.py` in the parent directory repeats this capture while keeping the raw database and deck log.
