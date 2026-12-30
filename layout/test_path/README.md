# test_path/ — the Run 3 demo's bit-line test path

The nine-bit demo needs a way to measure a cell's resistance directly
(issue #781): a switch from the Region I bit-line bus `BLG_I` to a pad, so a
bench source-meter can force a voltage on the bit line and read the current
around the read leg's clamp and mirror. `generate.py` draws the committed
schematic netlist, `design/netlists/test_path.spice`, as one block,
`test_path`, and composes nothing else. The design and its evidence are
`spec/run3-test-path-decision.md` and `sim/run3-test-path/`.

## What is drawn

Seven `nfet_06v0` switches, four calibration rungs and the gate in front of
every switch, every size a committed default:

| Switch | Between | Size | Enable |
|---|---|---|---|
| `MTSW` | `BLG_I` and the force node `BTF` | 10 x 0.7 um, five fingers | `TS_EN` |
| `MNSW` | `BLG_I` and the sense node `BTS` | 2 x 0.7 um | `SN_EN` |
| `MPSW` | `BTF` and the protected pad `BTP` | 10 x 0.7 um, five fingers | `PT_EN` |
| `MSSW` | `BLG_I` and VSS: the calibration short | 10 x 0.7 um, five fingers | `CS_EN` |
| `MASW`, `MBSW`, `MCSW` | `BLG_I` and rung nodes `CAL1` .. `CAL3` | 10 x 0.7 um, five fingers | `C1_EN` .. `C3_EN` |

Each rung node carries a `ppolyf_u_2k_6p0` body to VSS, the committed
ballast's device: 2 x 4, 2 x 10 and 2 x 100 um (L/W over 2000 ohm/sq: 4, 10
and 100 kohm nominal). Every switch gate is `EN & ~PROG_EN` (an inverter and
a NOR in `nfet_03v3` / `pfet_03v3`, 1 x 0.28 and 2 x 0.28 um), so a program
pulse turns the test path off whatever the bench holds on the enables. The
block has 52 devices: the seven switches (31 fingers as drawn), 42 gate
devices and the three resistors.

Generated — do not edit:

- `test_path.gds` — top cell `test_path`, 196.78 x 104.18 um on the 1 nm grid.
- `reference.spice` — the LVS reference: one flat subcircuit in schematic order.
- `outline.json` — the rows, the lanes, the pins and a probe point on every net.

## Rows, channels and lanes

Real PDK devices in four rows, bottom to top: the three resistors, the seven
switches, the control gates of the three rungs and the control gates of the
force, sense, protected-pad and short switches. Each row is routed the way
[`layout/demo_legs`](../demo_legs/README.md) routes a leg: Metal1 to the
contacted terminal, a Metal2 escape per terminal, and one Metal3 channel per
net above the row. A net that crosses rows or leaves the block continues on
its own Metal4 lane in the right margin (24 lanes at 2 um pitch) and, for a
port, ends in the block's pin: a Metal4 pad with its text on 46/10, all
fourteen on one line at the top right (`outline.json`, `pins`).

| Row | Devices | Width (um) | Channels |
|---|---:|---:|---:|
| `resistor` | 3 | 129.76 | 4 |
| `switch` | 7 | 77.64 | 15 |
| `logic_b` (the rungs' gates) | 18 | 111.52 | 15 |
| `logic_a` (the other four gates) | 24 | 148.36 | 19 |

```sh
uv run --no-project --script layout/test_path/generate.py            # write the stream and records
uv run --no-project --script layout/test_path/generate.py --check    # byte-compare, write nothing
```

The script's PEP-723 header pins `klayout==0.30.13` and
`klayout-tools==0.9.2`; `--check` regenerates into a scratch directory and
compares the stream (`gds_helpers.check_stream`) and the two records. The
resistor seeds come from klayout-tools 0.10.14, which the generator launches
through `uvx` (`native_deck.RES_KLT`, for the P+ heads). The
seeds come from `klt gen mos_array` and `res_array` through the shared
helpers of `layout/native_deck.py` and `layout/gds_helpers.py` (issue #839),
the ones [`layout/demo_legs`](../demo_legs/README.md) draws through, so both
blocks parse the netlists, seed their leaves and copy them the same way.

## Verification

| Check | Result |
|---|---|
| Physical probe (`check.py`, KLayout `LayoutToNetlist` over Metal1-Metal5) | 38 nets each on one island, 14 pins each on their net |
| KLT 0.9.2 LVS (`lvs_report.json`) | `match`, 0 errors: 76/76 devices, 38/38 nets, 14/14 pins, every pin paired with its own name |
| Control: the force switch's gate lane cut | The probe fails on exactly `G_T` (two islands); LVS extracts 39 nets against 38 and returns mismatch |
| Control: the `BTF` and `BLG_I` pin pads bridged | The probe fails on exactly those two pins (one island); LVS 37 against 38, mismatch |
| Curated deck (`klt drc --deck gf180mcu`) | `clean`, 0 violations (`drc_report.json`) |
| Native GF180D deck, variant D, all decks, 771 rule categories | 8 markers, all die-level density minimums: `DCF.1b`, `PL.8`, `M1.4`, `M2.4`, `M3.4`, `M4.4`, `M5.4`, `MT.3` (`drc_native_report.json`). A standalone block cannot meet whole-die density; the top-level fill answers them. No geometry rule fires, with all three rungs inside the deck's HRES selector ([coverage census](../README.md#hres-selector-coverage)). No waiver is applied. |
| Native GF180D LVS (`native_lvs.py`) | Strict match for `test_path`: 52 devices (`nfet_03v3` 21, `pfet_03v3` 21, `nfet_06v0` 7, `ppolyf_u_2k_6p0` 3), 38 nets, 14 pins (`native_results.json`) |
| Control: the gate lane cut, native deck | `NoMatch`: 49 devices match and 3 do not, 36 nets match and 3 do not |
| Control: `TS_EN` / `SN_EN` pin texts exchanged, native deck | The circuit still reads `Match` and the same-name pin check rejects it (`TS_EN <-> SN_EN`) |

`native_lvs.py` invokes the pinned deck directly because the PDK's
`run_lvs.py` pins `poly_res` to 1k for every variant; the rungs are the 2k
body in the 6.0 V area (`poly_res = 2k`). The deck's 13 `-rd` switches and
the four variant-D ones are `SWITCHES` and `VARIANT_D` in
`layout/native_deck.py`, shared with `layout/demo_legs/native_lvs.py` and
pinned token for token by `tests/test_native_deck.py`; the record cites the
variant and `poly_res`, not each switch. The cross-reference databases and
the CDL references are kept under `native/`.

```sh
uv run --no-project --script layout/test_path/check.py        # PDK_ROOT set: the probe and the two controls
KLAYOUT_BINARY=klayout uv run --no-project --script layout/test_path/native_lvs.py --output DIR
python3 -I layout/test_path/pad_table.py --check
```

## Extraction

`pex/extracted.spice` is `klt extract` (deck `gf180mcu`, `poly_res = 2k`,
PDK `gf180mcuD`) of the committed `test_path.gds`: 76 devices (fingers
separate), 38 nets, 302 series-resistance and 376 capacitance cards (lumped
series R per net terminal, net-to-substrate C and vertical-overlap coupling
C), `body_bias: biased` (`pex/pex_report.json`). The deck names the rungs'
bodies after their base class, `ppolyf_u_2k`; `sim/run3-test-path/` binds
them to the 6.0 V-area model `ppolyf_u_2k_6p0` in its deck copy. The
post-layout record is [`sim/run3-test-path/`](../../sim/run3-test-path/README.md).

## Pad table

`pad_table.py` holds the eleven frame positions the path needs for the
standalone quarter-slot frame and writes `pad_table.json` (`--check`
compares): the bare force pad `BLT` and its guard `BGRD`, the sense pad `BLS`
and the protected force pad `BLP` on analog sites, and one static enable per
switch. With the demo's 18-position baseline that is 29 of 56. The table is
reproduced in `spec/run3-test-path-decision.md`.

## Not in this directory

The block is verified alone. It is not placed in `demo_top`, not routed to
`BLG_I` and `PROG_EN` there, and the pad ring is not drawn. Its outline fits
the 274 x 147 um band in `demo_top`'s left column above the routes just over
the post-A2 digital macro. Pad routes on Metal4 and Metal5 cross that band, and
the block uses Metal4, so placing it needs those routes moved.

Toolchain for every committed artifact: klayout-tools 0.9.2, Python
KLayout 0.30.13, KLayout CLI 0.30.12 (`/usr/bin/klayout`) for the native
deck, open_pdks `f6eeac7d`, Ubuntu 24.04 x86-64.

## Reproduction

`uv` resolves each script's pinned tools from its `# /// script` header; no
host tool is changed. Set `PDK_ROOT` to the pinned open_pdks
`f6eeac7dad085ffcc829ccfd721f7b4ce39edcf7`.

```sh
uv run --no-project --script layout/test_path/generate.py --check
uv run --no-project --script layout/test_path/check.py
cd layout/test_path
uvx --from klayout-tools==0.9.2 --with klayout==0.30.13 klt lvs lvs_request.json --format json > lvs_report.json
uvx --from klayout-tools==0.9.2 --with klayout==0.30.13 klt drc test_path.gds --deck gf180mcu --top test_path --format json > drc_report.json
KLAYOUT_BIN=$(command -v klayout)
uvx --from klayout-tools==0.9.2 --with klayout==0.30.13 klt drc test_path.gds --engine klayout --pdk gf180mcuD \
  --top test_path --klayout-binary "$KLAYOUT_BIN" --deck-var variant=D --deck-var decks=all --deck-var threads=1 --format json > drc_native_report.json
mkdir -p pex
uvx --from klayout-tools==0.9.2 --with klayout==0.30.13 klt pex test_path.gds --deck gf180mcu --pdk gf180mcuD \
  --extract-only --deck-option poly_res=2k --reference-netlist reference.spice --outdir pex/.klt \
  -o pex/extracted.spice --format json > pex/pex_report.json
rmdir pex/.klt
cd ../.. && for f in lvs_report drc_report drc_native_report pex/pex_report; do python3 -I rtl/scrub_report_paths.py layout/test_path/$f.json; done
KLAYOUT_BINARY="$KLAYOUT_BIN" uv run --no-project --script layout/test_path/native_lvs.py --output "$(mktemp -d)"
```
