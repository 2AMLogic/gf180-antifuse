# 10 V level-shifter guard spacing in the filled array

Adding 15 µm to each of the five spaces between neighboring devices in `ls_hv10` clears seven assembly-level findings in the 32 × 32 addressed array. The generator reconnects the same six devices and keeps the existing selector-bank pitch and route lanes. The filled layout occupies the same 2,769.16 × 1,852.99 µm outline as the [original filled array](../density/README.md).

| GF180D native DRC | Original filled array | Spaced array |
|---|---:|---:|
| MDN.5c | 5 | 1 |
| MDP.4b | 3 | 0 |
| All other findings | 250 | 250 |
| Total | 258 | 251 |

The remaining MDN.5c is at the 8 µm asymmetric NMOS access transistor in `cell_candidate2_A2x_Gmin`. The [Region II investigation](../../array_region_ii/README.md) reproduced it on the standalone PDK cell. The native deck evaluated all 763 expected rule categories. The [curated DRC run](curated-drc.json.gz) reports 16,849 markers on both filled views. The new spacing addresses the level shifter's surroundings. Wafer.space treatment of the PCell contact and enclosure findings remains open in [issue #338](https://github.com/2AMLogic/gf180-antifuse/issues/338).

The physical probe identifies 459 distinct nets at the original 75 external pins, 256 selectors and three memory regions. It also compares each imported mask against the corresponding generated master. Native LVS matches all 2,944 devices, 1,611 nets and 75 named pins. A select open changes the pin match, a row short mismatches four nets, and a missing p-well mismatches one device and two nets. Curated LVS finds 3,511 devices per side and 86 extra extracted body nets, with the same 269 reported mismatches as the original array. [Results and content hashes](evidence.json) · [Native marker coordinates](native-drc.json.gz)

## Reproduce

Use the project's pinned GF180 open_pdks installation, native KLayout executable and the Python dependencies declared in each generator. Set `PDK_ROOT` to the installation containing gf180mcuA and gf180mcuD. Run from the repository root.

```bash
set -eu
w=$(mktemp -d)
a=layout/array_32x32
uv run --script layout/array_addressing/generate.py --spaced-hv10-output "$w/cells"
uv run --script "$a/generate.py" --hv10-directory "$w/cells/ls_hv10" --output "$w/array"
cmp "$a/reference.spice" "$w/array/reference.spice"
uv run --script "$a/density/build.py" --input "$w/array/array_32x32.gds" --output "$w/filled.gds"
uv run --script "$a/check.py" --array-layout "$w/filled.gds" --hv10-directory "$w/cells/ls_hv10"
uv run --script "$a/native_lvs.py" --array-layout "$w/filled.gds" --hv10-directory "$w/cells/ls_hv10" \
  --output "$w/native" --case array --case select_open --case row_short --case missing_pwell
klt=(uvx --from klayout-tools==0.9.2 klt)
native=(--engine klayout --pdk gf180mcuD --pdk-root "$PDK_ROOT" --deck-var variant=D --deck-var decks=all --deck-var threads=1)
"${klt[@]}" drc "${native[@]}" --list-rule-categories > "$w/categories.txt"
"${klt[@]}" drc "$w/filled.gds" --top array_32x32 "${native[@]}" \
  --expect-rule-categories-file "$w/categories.txt" --format json > "$w/native-drc.json"
```

The last command reports remaining DRC violations and returns a failing status. Compare its coverage, rule counts and coordinates with the archived report. Programming behavior requires separate characterization.

The [guard-spacing sweep](sweep/README.md) sweeps the gap at 0 / 2.5 / 5 / 10 / 15 µm. On a fresh Linux run both anchors rebuild byte for byte, but the `MDN.10c`, `MDN.5c` and `MDP.4b` markers of the two archived reports do not appear at any spacing, so those runs resolve no minimum spacing and the instrumented rule does not support the suspected tap-merging mechanism there. An independent macOS replay of the same layouts returns markers that vary with the gap and between repeated runs of one input, so neither a portable minimum spacing nor a general refutation is established ([sweep README](sweep/README.md#counterexample-same-input-different-result-on-macos-arm64), [#585](https://github.com/2AMLogic/gf180-antifuse/issues/585)). The parasitics of the revised routes are recorded in [`measurements/guard-spacing-sweep`](../../../measurements/guard-spacing-sweep/README.md).
