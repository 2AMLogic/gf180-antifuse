# Addressed 32 × 32 antifuse array

The compact array packs 1,024 antifuse cells and all 128 row and column selector pairs into a 0.170215 mm² macro. **9.3648%** of the device bounding rectangle is open. The three memory regions retain their 11, 11 and 10 logical columns and all four drawn cell variants per region. [Current GDS](array_32x32.gds) · [Measurement and verification record](compact/evidence.json)

| Metric | Original floorplan | Compact floorplan |
| --- | ---: | ---: |
| Device bounding rectangle | 2,497.75 × 1,268.58 µm | 745.52 × 202.76 µm |
| Device rectangle area | 3.168596 mm² | 0.151162 mm² |
| Empty area in that rectangle | 2.517632 mm² | 0.014156 mm² |
| Empty fraction | 79.4558% | **9.3648%** |
| Full macro area, including external routing | 5.131226 mm² | 0.170215 mm² |

The measurement uses the tight bounding box of recursive COMP (22/0). Inside it, the union of all original functional mask layers covers each point once, including regions occupied by metal over field oxide. Dummy-fill layers are excluded. The compact stream contains no dummy fill. Independent macOS and Linux rebuilds produced byte-identical GDS and SPICE files for the pre-migration compact stream (`9be00727…`). The 1 nm stream has an Ubuntu rebuild record, and macOS arm64 recapture is pending under #858. [Measurement code](compact/area.py) · [Original GDS](baseline/array_32x32.gds)

The conventional memory banks share like body taps between adjacent cells. In Region II, horizontal 10 V access transistors sit beside their capacitors. Alternating row spacing preserves their full guard enclosures. The selectors sit beside the array and above the shorter memory banks. Their 6 V pass gates use two parallel 10 µm fingers for the original 20 µm total width. M4 and M5 carry routes across the devices. Supply trunks and the global programming and return buses use 1.6 µm metal.

**Candidate 1 cell pitch (issue #924).** The same `cell_candidate1` that Region I places at 7.62 × 5.7 µm tiles clean on the native deck down to **7.315 × 3.905 µm = 28.565 µm² per cell**, with and without the BL, WL, PL and body wiring. At that pitch the 11,264 cells of the compact macro are 0.322 mm², against 0.489 mm² at the Region I pitch and the 1.663 mm² this array's device rectangle would scale to (148 µm² per bit, selectors and all three regions included, which is a different scope from a cell array). The sweep, its 40 tiled test arrays and their native reports are in [`compact_cell_pitch/`](../compact_cell_pitch/README.md). Nothing in this array changes.

## Verification

Native GF180D LVS matched **2,944 devices, 1,611 nets and 75 same-named external pins** against the original as-drawn reference. An independent metal-and-via probe reached all 459 interface nets across 256 selector instances and the three memory banks. The probe detected opens at either end of CSEL_7 and a short between RSEL_2 and RSEL_3. [Native cross-reference](compact/native.lvsdb.gz) · [Physical checker](check.py)

Native GF180D DRC on the regenerated 1 nm stream (`c6e832b3…`) reported **259 unwaived markers on Ubuntu x86-64** (KLayout 0.30.12, variant D, all decks, one thread): seven density markers, eight MDN.10d markers, and the 244 PCell-class markers. Compared with the original 252-marker Ubuntu run, the compact array clears the COMP density finding and adds those eight MDN.10d markers. Re-capturing the macOS arm64 native-deck replay on `c6e832b3…` is pending a macOS arm64 host (#858); the pre-migration frozen stream (`9be00727…`) reported 400 / 353 / 323 markers across three macOS arm64 runs with unstable MDN.10c (6), MDN.5c (45) and MDP.4b (90 / 43 / 13).

**MDN.10d is reported on every Region II access device and is excepted as a deck artefact.** The native report counts markers per cell master: two on each of the four Region II access-cell masters. Each master is placed 88 times at 90°, so all 352 Region II 10 V access transistors carry the finding. The archived floorplan places the same transistor at 0° and does not report it. The rotation is this floorplan's own placement, so the [PDK PCell exception](../../spec/pdk-pcell-drc-exception-decision.md) does not cover it. The operator ruled on 2026-12-04 to except these markers under a [separate record](../../spec/mdn-10d-orientation-exception-decision.md); they stay in every report and count. An isolated control places the unmodified 1 nm transistor at 0° and at 90°: native DRC clears the prior DBU finding and reports two MDN.10d markers on the rotated copy and none on the other. [Control script](compact/orientation_control.py) · [Ubuntu control DRC markers](compact/orientation-repeats/linux-x86_64/orientation-control.lyrdb.gz)

The pinned deck's MDN.10d check is direction-specific. It takes the poly over the transistor's N-type COMP (`ncomp.and(poly2_drawn)`), grows that region along x only (`sized(1.um, 0)`) and clips the result to poly (`rule_decks/ldnmos.rb` line 240), so the same unmodified geometry passes at 0° and fails at 90°. The design rule manual states the rule relative to the device and has no orientation restriction. Turning the whole regenerated array by 90° moves the markers off the Region II masters and onto `ldn20` and `ldn25`, which pass as committed. [Array as committed, Ubuntu](compact/orientation-repeats/linux-x86_64/rotation-control-r0.lyrdb.gz) · [Array rotated 90°, Ubuntu](compact/orientation-repeats/linux-x86_64/rotation-control-r90.lyrdb.gz) This does not show that the foundry characterised the transistor at 90°, or that a shuttle precheck will accept the markers.

On the pre-migration stream (`9be00727…`), the macOS run added MDN.10c (6 markers), MDN.5c (45) and MDP.4b (90), which the Ubuntu run does not report. [Ubuntu DRC markers](compact/native-linux.lyrdb.gz) · [Archived pre-migration macOS DRC markers](compact/native.lyrdb.gz) · [Rule counts](compact/evidence.json) Those macOS-only counts were not stable across runs (400, 353 and 323 markers, with MDP.4b at 90, 43 and 13). Every rule the Ubuntu run reports had the same count in all three runs.

**Ubuntu x86-64 is the reference platform for the native DRC counts of this stream.** A second Ubuntu run on 2026-12-13, with the same executable (SHA-256 `1e67b171…`), the same deck and the regenerated GDS (`c6e832b3…`), returned the same 259 markers. The two databases agree marker by marker on rule, cell and shape and differ only in the deck path each generator records. [Second Ubuntu run](compact/repeats/linux-x86_64/evidence.json) · [Its raw database](compact/repeats/linux-x86_64/native.lyrdb.gz) · [Its run log](compact/repeats/linux-x86_64/native.log.gz) That evidence covers this one executable: no other Ubuntu build has run the stream, and macOS arm64 re-capture on `c6e832b3…` remains open under #858. MDN.10c, MDN.5c and MDP.4b therefore stay open for signoff, as they do for the archived floorplan below. The PDK decks call `pmap`, which macOS lacks; macOS runs need a stand-in on `PATH`.

**Both orientation controls re-ran on Ubuntu x86-64 on 2026-12-13 against the regenerated 1 nm streams (`c6e832b3…`) and confirmed all MDN.10d limits.** They used the reference executable and the same deck. The isolated 1 nm transistor clears the prior DBU finding (50 markers across 771 categories) and has 0 MDN.10d markers at 0° and 2 at 90°. The array as committed has 2 on each of the four Region II masters and none on any other cell, the same eight markers as the production run. Turned by 90°, the array has none on those masters and 2 each on `ldn20` and `ldn25`, which then sit at 90° and 270°. MDN.17 is 3 in both orientations, and Ubuntu reports none of the macOS-only MDN.10c and MDN.5c markers. [Record](compact/orientation-repeats/linux-x86_64/evidence.json) · [Isolated transistor, Ubuntu](compact/orientation-repeats/linux-x86_64/orientation-control.lyrdb.gz) · [Array as committed, Ubuntu](compact/orientation-repeats/linux-x86_64/rotation-control-r0.lyrdb.gz) · [Array rotated 90°, Ubuntu](compact/orientation-repeats/linux-x86_64/rotation-control-r90.lyrdb.gz)

**The released KLT 0.9.2 LVS comparison is a mismatch for two reasons, and neither is a defect in the compact floorplan.** The recorded run kept parallel fingers separate (`combine_devices: false`). The compact selectors draw each of the 85 6 V pass gates as two parallel 10 µm fingers, where the reference lists one 20 µm device, so the deck extracts 3,596 devices against 3,511. That run matches 1,910 reference devices and 677 reference nets and reports 3,287 unmatched-device, 762 merged-net and 848 split-net findings. Its merged nets are the 89 nets on the 85 folded gates' own terminals (21 bit lines, 64 program lines, two bit-line groups and two program-line groups), 672 memory-cell nodes and `VDDH_II`. Further runs of the same stream separate the two causes:

| Run | Devices: layout, reference, matched | Nets matched | Unmatched devices | Merged nets | Split nets |
| --- | --- | ---: | ---: | ---: | ---: |
| 0.9.2, fingers separate (recorded) | 3,596, 3,511, 1,910 | 677 | 3,287 | 762 | 848 |
| 0.9.2, fingers separate, reference pass gate drawn as two fingers | 3,596, 3,596, 3,424 | 1,524 | 172 | 1 | 87 |
| 0.9.2, fingers combined | 2,944, 2,944, 2,858 | 1,524 | 86 | 1 | 87 |
| Commit `08a0865f`, fingers combined | 2,944, 2,944, 2,944 | 1,611 | 0 | 0 | 0 |
| 0.10.0, fingers combined | 2,944, 2,944, 2,858 | 1,524 | 86 | 1 | 87 |

**The finger count sets the size of the recorded mismatch.** With the reference's pass gate drawn as two fingers, the same fingers-separate request leaves 172 unmatched devices, 1 merged net and 87 split nets. Combining fingers against the committed reference leaves 86, 1 and 87. Both leave the same 86 devices that the archived floorplan recorded as 172 finger-level devices, with the same merged and split nets ([report](lvs_report.json)). The 0.9.2 report never names the folded fingers, so nothing in it points at the request option ([klayout-tools#8970](https://github.com/2AMLogic/klayout-tools/issues/8970)).

**The remaining findings come from the 43 asymmetric 10 V level shifters and are a deck gap.** The 86 unmatched devices are the two 10 V PMOS pull-ups of each `ls_hv10`. Each sits in a deep N-well with a contacted N+ ring and no N-well shape, and 0.9.2 leaves each of their bodies on an anonymous net. That gives 86 layout nets more than the reference has and reports `VDDH_II` as both split and merged. The native GF180D deck resolves those bodies, which is why it matches. A build of klayout-tools at commit `08a0865f`, which connects such a body through its native tap ([klayout-tools#8896](https://github.com/2AMLogic/klayout-tools/issues/8896)), matches all 2,944 devices, 1,611 nets and 75 pins with fingers combined and verifies all 1,920 bodies. Neither the 0.9.2 nor the 0.10.0 release contains that fix as of 2026-12-05, and 0.10.0 leaves the same 86 devices, so the released verdict stays `mismatch` until a release carries it.

KLT 0.10.0 combined fingers in three of four plain `.json` runs on the 1 nm stream (`c6e832b3…`). One run stopped with `device.combine_incomplete` and reported the fingers-separate counts with status `inconclusive`. On the pre-migration stream (`9be00727…`), six of nine plain `.json` runs stopped this way. On that earlier stream, all 25 runs writing `.json.gz` and all six runs with `combine_devices_max_attempts: 25` completed device combination. KLT tracks the order-dependent behavior in [klayout-tools#1185](https://github.com/2AMLogic/klayout-tools/issues/1185).

The KLT curated DRC reports 16,849 markers. [Counts](compact/evidence.json) · [Combined report](compact/curated-lvs.json.gz) · [Two-finger control report](compact/curated-lvs-two-finger-control.json.gz) · [Fix-commit report](compact/curated-lvs-fix-08a0865f.json.gz) · [0.10.0 combined report](compact/curated-lvs-0.10.0.json.gz) · [0.10.0 incomplete report](compact/curated-lvs-0.10.0-combine-incomplete.json.gz)

Run from the repository root with the pinned GF180D PDK installed, `PDK_ROOT` set and its native KLayout executable on PATH.

```sh
uv run --script layout/array_32x32/compact/area.py
uv run --script layout/array_32x32/generate.py --check
uv run --script layout/array_32x32/check.py
uv run --script layout/array_32x32/native_lvs.py --output /tmp/compact-lvs
uv run --script layout/array_32x32/compact/repeat.py --output "$(mktemp -d)/linux"
uv run --script layout/array_32x32/compact/orientation_repeat.py --output "$(mktemp -d)/linux"
uv run --script layout/array_32x32/compact/klt_lvs.py --case combined --case two_finger_control --case release_0_10_0 --case fix_commit
```

`klt_lvs.py` needs no PDK. The `combined` and `two_finger_control` cases use the released 0.9.2 deck, `release_0_10_0` the 0.10.0 release, and `fix_commit` builds klayout-tools at that commit. `--case separate --output DIR` repeats the recorded fingers-separate run. Each 0.9.2 case takes about five minutes.

## Archived floorplan

The following records describe the original floorplan, including the historical reports in this directory, its density-filled variant and its guard-spacing sweep. [Original unfilled GDS](baseline/array_32x32.gds) `lvs_report.json` is that floorplan's KLT LVS report and is bound to the baseline GDS hash, so `klt lvs --check` reports it as drifted against the compact stream. `lvs_request.json` keeps fingers separate and reproduces the recorded 3,287-finding mismatch when run in place. [compact/lvs_request.json](compact/lvs_request.json) is the same request with fingers combined.

The 2,769.16 × 1,852.99 µm macro implements the 75-pin analog array in
`design/netlists/array_32x32.spice`. Its three routed regions contain 352
C1, 352 C2 and 320 C3 cells. Each of the 32 column paths and 96 band-specific
row paths has a physical level shifter and pass gate. The generator follows
the original terminal order, including the complementary Region III word
lines and the drain/source orientation of the asymmetric devices.

The four addressing masters use native asymmetric PCells and KLT GF180
conventional MOS devices. Metal1 reaches the contacted terminals, Metal2
escapes the devices, and Metal3 carries separate local nets. The complete
macro breaks long gate-connected Metal4 runs near their source with a short
Metal5 jumper. Row- and column-select, word-line and internal gate channels
run on Metal3. Public selects retain a separate Metal5 landing. Bit-line,
program and supply channels stay on Metal5. Each region's original
masks are compared on import. For all 704 NMOS capacitors, the assembly
adds LVPWELL (204/0) matching the capacitor active island. This follows the
outside-DNWELL `cap_nmos` PCell in the pinned GF180 PDK
(`draw_cap_mos.py:cap_mos_inst`). Without that layer, the native LVS deck
recognizes only the 320 PMOS capacitors.

### Archived verification

| Check | Result |
| --- | --- |
| Native GF180D LVS, 5LM, flat, combined fingers | All 2,944 devices, 1,611 nets and 75 same-named external pins match the as-drawn reference. The full cross-reference is in `native.lvsdb.gz`. |
| KLayout physical probe | All 459 interface nets reach their intended endpoints across 256 control macros, three regions and 75 public pins. Instance masks are XOR-compared to their source masters. |
| Duplicate physical placements | Two separate GDS controls use a two-copy array reference for column pass gate XPC_11 or memory region Xregion_III. The probe rejects each extra placement under its original instance ID. |
| Transformed physical placements | A half-scale row shifter and a non-orthogonal Region III are independently written and reread. Each is rejected before the terminal probe. Unit-scale orthogonal transforms retain their physical pin positions. |
| Row-select short | A Metal5 bridge physically shorts RSEL_0/RSEL_1. Both the probe and native deck reject it. |
| Column-select open | A Metal4 cut disconnects the CSEL_7 pin. The probe finds the open. The native circuit summary still says Match because the isolated pin is purged. The native cross-reference pairs reference CSEL_7 with no layout pin. The same-name check rejects it. A separate physical control cuts the near-source Metal5 jumper on CSEL_7. The conductor probe detects the open. |
| One missing NMOS capacitor well | Removing one LVPWELL shape loses one native capacitor. The deck rejects the comparison after matching the other 2,943 devices. |
| 10 V shifter body | In native LVS both LDPMOS bodies and sources reach VDDH. Removing the 52 CONTACTs from one inner N+ ring leaves just its body anonymous. The outer guard and original labels remain. Native LVS rejects it. |
| 10 V shifter size | The official LDPMOS PCell draws two 4 µm fingers at minimum. Native LVS matches 8 µm total and rejects the original 5 µm source width. |
| KLT 0.9.2 LVS | The released deck finds 3,511 devices on each side with fingers separate. It leaves 86 additional body nets on the 43 asymmetric shifters. Its LVS remains mismatched. [Report](lvs_report.json). The body nets are the deep N-well deck gap described under Verification. |
| Curated DRC | 16,849 markers ([report](drc_report.json.gz)). The report assigns every marker to an asymmetric device or cell master. |
| Native GF180D DRC | All 771 expected categories were checked. The parent reports 948 antenna markers. The regenerated macro reports zero in two runs. There are 263–266 other markers on both layouts; three MDP.4b markers in the imported ls_hv10 master vary between repeats. The archived report contains 266. A Linux replay of the same stream returns 252: none of the 14 archived MDN.10c, MDN.5c and MDP.4b markers reproduces. No waiver is applied. |

The native comparison uses the twelve as-drawn bitcell geometries. Twenty-four
drawn-versus-simulated bitcell dimensions still differ. The shifter's 5/8 µm
pull-up discrepancy is an additional periphery design decision. The standalone
addressed macro has no pad frame, SPI decoder, sense amplifier or programming
source integrated. The representative Run 3 die and the signoff manifest
continue to describe their existing inputs.
[Bitcell geometry record](../../design/geometry-basis.json)

The [standalone filled view](density/README.md) eliminates all eight full-array density findings while preserving the extracted devices, nets and pins. The [guard-spacing candidate](guard-spacing/README.md) keeps the same outline. The archived run and one macOS comparison show seven fewer native markers at 15 µm, all in rules that depend on the KLayout build; the Linux replays return the same count at both spacings, so the difference is not credited to the geometry. The 0 µm total also varied between runs on that host; see [reference count per claim](#reference-count-per-claim).

## Level-shifter measurements

At 27 °C, typical process, 3.3/5.5 V supplies and 100 fF on each output, the
original 5 µm schematic has 2.074 ns rising and 1.259 ns falling delay.
Changing only the schematic pull-up to 8 µm gives 1.899/1.329 ns. The native
extracted 8 µm shifter gives 1.907/1.339 ns. Each variant switched both
outputs at all 90 combinations of five process corners, three temperatures,
three supply multipliers and two loads. Worst-case native rise/fall were
5.549/2.512 ns. The bench uses lumped 100/500 fF test loads and native
device diffusion geometry. Full array interconnect parasitics, read/program
margin, and oxide-antifuse behavior require separate measurements.
[Corner measurements](../array_addressing/shifter_corners.csv)

### Reproducing the archived floorplan

Set `PDK_ROOT` to open_pdks revision
`f6eeac7dad085ffcc829ccfd721f7b4ce39edcf7`. The unfilled archive committed at
`cd3d66dd` was captured on macOS with KLayout CLI 0.30.14, and its comparison
database was read with Python KLayout 0.30.13. The native deck uses Linux
`pmap` for its memory-usage log. That macOS run supplied process RSS from
`ps` for this log field. The sentence covers that capture alone: the two
filled archives record neither a host nor an executable. The shifter bench
used the repository's ngspice 47p1 build.

```sh
uv run --no-project --script layout/array_addressing/generate.py --check
uv run --no-project --script layout/array_32x32/generate.py --hv10-directory layout/array_addressing/ls_hv10 --output /tmp/array-baseline
cmp /tmp/array-baseline/array_32x32.gds layout/array_32x32/baseline/array_32x32.gds
uv run --no-project --script layout/array_32x32/check.py --array-layout /tmp/array-baseline/array_32x32.gds
uv run --no-project --script layout/array_32x32/native_lvs.py --array-layout /tmp/array-baseline/array_32x32.gds --output /tmp/array-native
python3 layout/array_addressing/check_shifter.py \
  --native-cir /tmp/array-native/shifter/ls_hv10.cir --output /tmp/shifter.csv
cp layout/array_32x32/{lvs_request.json,native_drc_categories.txt} /tmp/array-baseline/
cd /tmp/array-baseline
uvx --from klayout-tools==0.9.2 klt lvs lvs_request.json --format json
uvx --from klayout-tools==0.9.2 klt drc array_32x32.gds --deck gf180mcu --top array_32x32 --format json
klayout -v > klayout-version.txt
uvx --from klayout-tools==0.9.2 klt drc array_32x32.gds --engine klayout --pdk gf180mcuD --top array_32x32 \
  --klayout-binary "$(command -v klayout)" --deck-var variant=D --deck-var decks=all --deck-var threads=1 \
  --expect-rule-categories-file native_drc_categories.txt --format json
```

`native_results.json` records strict pin matching and the native verdict
separately for each control. The native inventory contains the 763 base categories and eight data-dependent
density categories observed on both versions of this macro. Both DRC reports on the original floorplan
(GDS SHA-256 `7aca0710…`, now `baseline/array_32x32.gds`) retain their complete marker
coordinates in gzip-compressed JSON: [`drc_report.json.gz`](drc_report.json.gz) is the curated
deck's (`klt drc --deck gf180mcu`, KLT 0.9.2, the `--deck gf180mcu` command above) and
`drc_native_report.json.gz` the native deck's. Neither covers the compact floorplan, whose
curated-deck counts are in `compact/evidence.json`. A new native report names the executable that ran the deck beside it;
`replay.py` below does this for all three streams and keeps the raw database and log.

### Native MDN and MDP replay

The archived full-array reports and the new Linux and macOS runs use the same input digests. Linux returned 244 markers on both filled layouts. On macOS one run at each spacing reproduced the corresponding archive by rule, cell and bounding box. Two additional macOS runs on the identical 0 µm input each returned 255. MDN.10c, MDN.5c and MDP.4b remain open for signoff.

| Archive | Commit | Host and executable | Raw RDB, run log | Package fingerprint | `ldnmos.rb` / `ldpmos.rb` hashes |
| --- | --- | --- | --- | --- | --- |
| Unfilled, `drc_native_report.json.gz` | `cd3d66dd`, after `9589b35e` and `9668cf58` | macOS with CLI 0.30.14, per the reproduction note above, which entered in the same commit; the report embeds a `<home>` deck path | Not kept | None | Unknown |
| Density-filled, `density/native-drc.json.gz` | `96e7fd2d`, after `f3c71c25` | Unknown; deck path already scrubbed | Not kept | None | Unknown |
| Guard-spaced, `guard-spacing/native-drc.json.gz` | `0af17736` | Unknown; deck path already scrubbed | Not kept | None | Unknown |

Sources checked: none of the six trees carries a `.lyrdb`, deck log or
package record for this macro; the only such files in them belong to the
Region II replays and `run3_top/`. Each report's own `provenance` block
records klt 0.9.2, Python KLayout 0.30.14, deck entry `e7c7d259…`, six-file
tree `8af3b487…`, and no executable, because klt stamps the wheel version
([klayout-tools#8133](https://github.com/2AMLogic/klayout-tools/issues/8133)).
The tree hash pins `gf180mcu.drc` and the five framework files it requires;
the deck loads the 41 `rule_decks/*.rb` files through a glob that no archive
pins. The disputed 14 markers are the same by cell in all three captures of
the unfilled report, including its two earlier captures on wheel 0.30.13, and
in both captures of the density-filled report.

| Target | Input SHA-256 | Archived | Linux replay | MDN.10c | MDN.5c | MDP.4b | Evidence |
| --- | --- | ---: | ---: | ---: | ---: | ---: | --- |
| Unfilled | `7aca0710…` | 266 over 771 categories | 252 over 771 | 6 → 0 | 5 → 0 | 3 → 0 | [Record](replays/linux/unfilled/evidence.json) · [Raw RDB](replays/linux/unfilled/native.lyrdb.gz) · [Log](replays/linux/unfilled/native.log.gz) · [KLT JSON](replays/linux/unfilled/klt.json.gz) |
| Density-filled, 0 µm | `a264fc6d…` | 258 over 763 categories | 244 over 763 | 6 → 0 | 5 → 0 | 3 → 0 | [Record](replays/linux/density/evidence.json) · [Raw RDB](replays/linux/density/native.lyrdb.gz) · [Log](replays/linux/density/native.log.gz) · [KLT JSON](replays/linux/density/klt.json.gz) |
| Guard-spaced, 15 µm | `a46d5775…` | 251 over 763 categories | 244 over 763 | 6 → 0 | 1 → 0 | 0 → 0 | [Record](replays/linux/guard-spacing/evidence.json) · [Raw RDB](replays/linux/guard-spacing/native.lyrdb.gz) · [Log](replays/linux/guard-spacing/native.log.gz) · [KLT JSON](replays/linux/guard-spacing/klt.json.gz) |

| Rule | Cell | Unfilled archive | Density archive | Guard-spaced archive | Every Linux replay | macOS 0 µm (runs 1 / 2 / 3) | macOS 15 µm |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| MDN.10c | `cell_candidate2`, `cell_candidate2_A2x_G2x`, `cell_candidate2_A2x_Gmin`, `cell_candidate2_Amin_G2x`, `ldn20`, `ldn25` | 1 each | 1 each | 1 each | 0 | 1 / 1 / 1 each | 1 each |
| MDN.5c | `ls_hv10` | 3 | 3 | 0 | 0 | 3 / 3 / 3 | 0 |
| MDN.5c | `ldn20` | 1 | 1 | 0 | 0 | 1 / 1 / 1 | 0 |
| MDN.5c | `cell_candidate2_A2x_Gmin` | 1 | 1 | 1 | 0 | 1 / 1 / 1 | 1 |
| MDP.4b | `ls_hv10` | 3 | 3 | 0 | 0 | 0 / 0 / 3 | 0 |

The five common rules account for the other 244 markers of each filled
layout: CO.4 210, DF.13_MV 3, DF.6_MV 14, MDN.17 3 and PL.4_MV 14. They match
the archives by rule, cell and bounding box, and so do the unfilled array's
eight density markers. The unfilled replay is kept apart from the filled
anchors: its archive carries 771 categories because the eight density
categories are declared only when their failures are detected.

The replay host ran Ubuntu 24.04.5 on x86-64 with `/usr/bin/klayout`, KLayout
0.30.12 from package `klayout 0.30.12-1 amd64` (SHA-256 `1e67b171…`, Ruby
3.2.3 in the deck log), klt 0.9.2 on the Python KLayout 0.30.14 wheel and
open_pdks `f6eeac7d` with `rule_decks/ldnmos.rb` `f026a12c…` and
`rule_decks/ldpmos.rb` `fb7da818…`. [Package fingerprint](replays/linux/package.txt)
The executable was passed to klt explicitly and its own `-v` output is
recorded beside each report, separate from the wheel version, which equals
the archives'. Each target ran the archive's own input stream; the
guard-spaced stream was rebuilt from the generators and matched byte for
byte. Each run declared the archive's category set, each raw database equals
its KLT JSON marker for marker, and each log records MDN.10c, MDN.5c and
MDP.4b executing to completion. The Linux spacing sweep also observed 244 at 0 µm and 15 µm. The original package hashes and raw logs remain unknown.

#### Same-input variation on macOS arm64

The standalone KLayout 0.30.12 executable (`227b0d4c…`) returned 255, 255 and 258 findings in three full-deck invocations on the identical 0 µm GDS (`a264fc6d…`) with the same PDK, arguments and host. The 258 run matches the full archive marker for marker. Each 255 run lacks exactly three MDP.4b markers in `ls_hv10`. At 15 µm, one run matched all 251 archived markers on `a46d5775…`. The KLT records retain the complete rule, cell and coordinate data for all four captures. [Individual runs and source hashes](replays/macos-arm64/evidence.json) · [Five-spacing sweep and isolated shifter repeats](guard-spacing/sweep/README.md#counterexample-same-input-different-result-on-macos-arm64)

With the 0 µm capture at 258, changing the layout to 15 µm coincided with the archived seven-marker drop. Using either 255 capture gives a four-marker drop against the same 15 µm capture. Linux saw no difference at those endpoints. The runs leave the source of the three-marker variation and a portable minimum spacing unresolved. [Tool investigation](https://github.com/2AMLogic/gf180-antifuse/issues/585)

#### Reference count per claim

The two builds that produced the captures disagree only on `MDN.10c`, `MDN.5c` and `MDP.4b`. A 464-byte two-layer input and a 17-line expression with no PDK reproduce that split in isolation: on the recorded macOS executable the separation check returns three markers in 24 of 24 single-threaded runs, on the recorded Ubuntu executable zero in 8 of 8, with the input bytes identical. Each rectangle on its own returns zero on both. The Linux half was replayed again on Ubuntu with the byte-identical executable; the macOS half has not been replayed since capture. [Reduced reproducer, per-build digests and run records](replays/platform-split/README.md)

Each count below is the reference for its own claim. No array-level total is a baseline.

| Claim | Reference | Why |
| --- | --- | --- |
| `CO.4` 210, `DF.13_MV` 3, `DF.6_MV` 14, `MDN.17` 3, `PL.4_MV` 14 at both filled anchors, and the eight density findings cleared by the fill | 244 at 0 µm and at 15 µm | Portable: identical by rule, cell and bounding box in the archives, every Linux replay and every macOS capture. |
| Linux total at either filled anchor | 244 | A reproducible-capture figure, not a spacing effect. The three disputed rules return zero at every swept spacing, so 244 carries no spacing information. |
| `MDN.10c`, `MDN.5c`, `MDP.4b` | No reference count. Open for signoff. | Engine-dependent: present in every archive and macOS capture, absent in every Linux replay, and variable between repeated macOS runs of one input. |
| Seven fewer markers at 15 µm, and the archived `MDN.5c` 5 → 1 and `MDP.4b` 3 → 0 | Not credited to the geometry. | The whole delta sits in the three engine-dependent rules. Crediting it needs a replay that demonstrates it on one build; none does. Linux returns the same 244 at both anchors. |

The per-platform ranges of the three rules, from the committed captures:

| Rule | Archived 0 µm / 15 µm | Linux replays | macOS captures, 0 µm | macOS captures, 15 µm |
| --- | --- | --- | --- | --- |
| `MDN.10c` | 6 / 6 | 0 | 6, 6, 6 | 6 |
| `MDN.5c` | 5 / 1 | 0 | 5, 5, 5 | 1 |
| `MDP.4b` | 3 / 0 | 0 | 0, 0, 3 | 0 |

On the isolated shifter the same two rules vary further between repeated macOS runs of the instrumented deck: `MDP.4b` 0 or 3 in both deep and flat mode, `MDN.5c` 5 in every deep run and 1 to 9 flat, while Ubuntu returned zero in every mode. Those runs are kept in the artifact archives cited from the reproducer README. The engine behaviour is reported as [klayout-tools#8141](https://github.com/2AMLogic/klayout-tools/issues/8141).

**Repeat the capture.** From the repository root with `PDK_ROOT` set and the
pinned PDK installed. The script runs the deck standalone through one explicit
executable, keeping the raw database and log, then runs klt with the same
executable and the archive's category assertion. It refuses to overwrite an
existing record.

```sh
KLAYOUT_BIN=$(command -v klayout)
"$KLAYOUT_BIN" -v
uv run --script layout/array_32x32/replay.py --klayout-binary "$KLAYOUT_BIN" --output "$(mktemp -d)/linux"
python3 -m unittest discover -s tests -p 'test_array_native_replay.py'
```
