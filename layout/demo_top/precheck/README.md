# Quarter-slot public precheck

**Rejected.** The public precheck found 108 density errors on the S18
quarter-slot frame containing the external-VPP demo. The frame alone produced
62. Both streams and their hashes below identify the inputs before the flow
remaps dummy layers or writes the ID. The standalone DRC and LVS use the
[original demo GDS](../README.md#standalone-findings).

## Inherited implant gap

The composed die below (`demo_quarter.oas`, SHA-256
`6c1ceea53f538fed395a8d4a9930226b37b70778834ab38369d68b29d1903118`) predates
#1000: its one high-sheet ballast has no P+ implant on either contacted head,
so the DRC deck's HRES selector does not see it. The stream and its results are
kept as recorded. The precheck has not been rerun on the corrected demo.

## Checked inputs

| Input | Revision or SHA-256 |
|---|---|
| Standalone demo at `d0c26f82d436e8613dbc3bcf4d6939a192a05a2a` | `d4be5f8bf9b4a6408213c052956e27d336c09befb71913d51c9e16c25f99efbe` |
| [S18 template](https://github.com/wafer-space/gf180mcu-project-template/tree/01a69b1d2581e11bb1fa3cdd433ccd70d85929be), 5 V, `0p5x0p5` | `01a69b1d2581e11bb1fa3cdd433ccd70d85929be` |
| Template [CI artifact 15121984120](https://github.com/wafer-space/gf180mcu-project-template/actions/runs/45828209577/artifacts/15121984120), `0p5x0p5_5v_gds` | ZIP `f124af0f0539ea4d945a0080eea4df74b568a055421b982ac235278ded584fa3`, member `chip_top.gds` `02e8be71bef73b4cd4beb5eeccb375a32bda9332e04c23e1f8fd0fb66c218c4a` |
| [Composed die](demo_quarter.oas), top `demo_quarter` | `6c1ceea53f538fed395a8d4a9930226b37b70778834ab38369d68b29d1903118` |
| [Frame-only control](frame_only.oas), same top | `cb5752e9528a2d300628ce06dcf242bca2f2bb30ff55359fefd31c59276ece60` |
| [Public precheck](https://github.com/wafer-space/gf180mcu-precheck/tree/493be696a6573dc3ff0431f2c5eca061cdbe3733) | `493be696a6573dc3ff0431f2c5eca061cdbe3733` |
| LibreLane / open_pdks / GF180 process-verification deck | `525d3b4ae4c61a4eda5da53f46055296c446418d` / `2fdf40d5736413bb321c31418462aefc17b919b8` / `0df548b2ba5a255b6a914b107d89bd7ed1063a39` |

The template CI stream contains a routed SRAM/counter example. The
[composer](../compose_precheck.py) takes the die outline (0/0), seal ring,
foundry I/O cells including fillers and corners, and wafer.space ID and logo
instances at the template transforms. The example core, its interconnect and
whole-chip fill are omitted so they cannot overlap the demo. This choice
matters for density attribution. The demo uses R0, scale 1, translation
(+756, +1185) µm. Its translated extent (756, 825)–(1179, 1706) µm lies inside
the template core (442, 442)–(1494, 2089) µm. A per-layer polygon XOR
between the placed subcell and the standalone stream, on the original
0.0005 µm grid, had zero differing polygons across all 32 source layers. The composed die spans
(0, 0)–(1936, 2531) µm with 0.001 µm DBU. The control has no frame polygons inside the translated
demo extent, apart from the 0/0 die outline. Host integration and final fill
belong to the eventual die.

## Stage results

| Public flow stage | Composed die | Frame-only control |
|---|---|---|
| KLayout.ReadLayout | Read the pinned OASIS and mapped dummy layers | Same |
| KLayout.CheckTopLevel | One top, `demo_quarter` | Same |
| KLayout.CheckSize | Passed origin, DBU, layer, seal-marker and quarter-slot dimensions | Passed |
| KLayout.CheckPadMask | CoB mask passed, including all 56 required openings | Passed |
| KLayout.GenerateID | Inserted `DEADBEEF` | Same |
| KLayout.Render | Image produced | Image produced |
| KLayout.Density / Checker.KLayoutDensity | 108 markers, checker rejected (deferred) | 62 markers, checker rejected (deferred) |
| KLayout.ZeroAreaPolygons / Checker.KLayoutZeroAreaPolygons | 0, passed | 0, passed |
| KLayout.Antenna / Checker.KLayoutAntenna | 0, passed | 0, passed |
| Magic.DRC / Checker.MagicDRC | 2 reported, non-gating under the public configuration | 0, passed |
| KLayout.DRC / Checker.KLayoutDRC | 0, passed on `all,-antenna,-density,-cup` | 0, passed |
| KLayout.WriteLayout | Wrote the output OASIS | Wrote the output OASIS |

Both processes exited **1** after stage 17. The density checker defers its
error, so every subsequent stage ran and the final output was written. The
[run record](results.json) gives the stage order, final LibreLane metrics,
warnings and errors for each input.

### Attribution

The empty, unfilled S18 frame already fails `PL.8`, `M1.4` and `M2.4`
once each with identical full-die markers. Of the 105 `DCF.1a` active-gap
polygons in the composed die, 58 occur at identical coordinates in the
frame-only control. Placing the demo replaces one empty-core gap in the
control with 47 gap polygons. Those 47 are the demo placement's contribution
on this unfilled frame. The control's 59 `DCF.1a` markers include that original
gap. The [marker table](markers.tsv) lists each geometry and its multiplicity
with and without the demo. These measurements apply to this frame construction and its fill state.

Magic reports two `PRES/LRES/HRES.7` poly-contact spacing markers, both
absent from the control. Their lower-left corners are (924.630, 1191.290)
and (932.600, 1191.290) µm on the die. Both overlay the demo's program-leg
ballast cell, `demo_top/legs__demo_legs/program_leg/ppolyf_u_2k_6p0_w2_l7p5`.
This resistor comes from the [leg generator](../../demo_legs/generate.py).
The public `Checker.MagicDRC` records them with `ERROR_ON_MAGIC_DRC=False`.
Magic also logs CIF import rescaling and grid snapping for both inputs, and
a boundary redefinition in the demo's reservation cell. These are import
diagnostics, distinct from the two reported DRC markers. KLayout DRC
reported zero markers at the same contacts. Whether the ballast needs a
geometry change or a deck-specific disposition remains open.

## Replay

The checked OASIS streams are committed so the public flow can run after the
template CI artifact expires. To rebuild them from that artifact, run from the
design repository root with `work` set to an absolute scratch-directory path.

```bash
gh api repos/wafer-space/gf180mcu-project-template/actions/artifacts/15121984120/zip > "$work/frame.zip"
unzip -q "$work/frame.zip" -d "$work"
uv run --no-project --script layout/demo_top/compose_precheck.py "$work/chip_top.gds" "$work/demo_quarter.oas"
uv run --no-project --script layout/demo_top/compose_precheck.py "$work/chip_top.gds" "$work/frame_only.oas" --frame-only
cmp layout/demo_top/precheck/demo_quarter.oas "$work/demo_quarter.oas"
cmp layout/demo_top/precheck/frame_only.oas "$work/frame_only.oas"
```

The measured environment used Python 3.12.3, LibreLane from the commit above,
KLayout Python 0.30.13, KLayout CLI 0.30.12, and Magic 8.3.706
(`1d42dfcdf6cd91df7a59198477324c2ca78ba439`). The GF180D techfile requires
Magic ≥8.3.693. Its SHA-256 is
`e37cb0e278978960743d98cb6f2008e4d9cb1bcd2ccebbeab22274c210b7d42f`.
Install the pinned PDK into its own directory. The standalone
native DRC uses a different PDK pin. The commands below use the public
precheck's default checking stages plus the CoB pad mask. The ID is a test ID.

```bash
git clone https://github.com/wafer-space/gf180mcu-precheck "$work/precheck"
git -C "$work/precheck" checkout 493be696a6573dc3ff0431f2c5eca061cdbe3733
uv venv --python 3.12 "$work/venv"
uv pip install -p "$work/venv/bin/python" \
  'librelane @ https://github.com/librelane/librelane/archive/525d3b4ae4c61a4eda5da53f46055296c446418d.tar.gz' \
  ciel==3.3.0 klayout==0.30.13 qrcode==8.2 pillow==13.0.0
export PATH="$work/venv/bin:$PATH" QT_QPA_PLATFORM=offscreen
export PDK_ROOT="$work/pdk" PDK=gf180mcuD
ciel enable 2fdf40d5736413bb321c31418462aefc17b919b8 --pdk-root "$PDK_ROOT" --pdk-family "$PDK"
for input in demo_quarter frame_only; do
  mkdir -p "$work/$input"
  python "$work/precheck/precheck.py" --input "$PWD/layout/demo_top/precheck/$input.oas" \
    --output "$work/$input/final.oas" --dir "$work/$input" --top demo_quarter \
    --slot 0p5x0p5 --cob --id DEADBEEF --threads 1 --workers 1 --run-tag oas
done
python3 layout/demo_top/precheck/compare_markers.py "$work/demo_quarter/runs/oas" \
  "$work/frame_only/runs/oas" | diff layout/demo_top/precheck/markers.tsv -
```

The final metrics are in `17-klayout-writelayout/state_out.json` under each
run. Its `flow.log`, `warning.log` and `error.log` give the stage and checker
dispositions.
