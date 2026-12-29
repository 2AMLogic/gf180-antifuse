# demo_analog/ -- the Run 3 demo's program and read legs routed to the 3 x 3 array

The Run 3 nine-bit demo's analog assembly (issue #634): the committed
[`demo_legs`](../demo_legs/README.md) block and the committed
[`array_3x3`](../array_3x3/README.md) block, placed and connected on Metal5
after the array's public pin map, so the legs reach the array's row and
column selectors. `generate.py` composes the two streams and draws only the
connections; nothing inside either block is redrawn.

## What is connected

| Net | From | To | How |
|---|---|---|---|
| `BLG_I` | the legs' shared bit-line pin | the array's `BLG_I` channel, west end (x = 204.21 in the array) | one Metal5 riser from the leg pin and one run east |
| `VSS` | the legs' `VSS` pin | the array's `VSS` channel, west end (the body spine, x = 77.00 in the array) | one riser and one run east |
| `PLG_I` | the array's `PLG_I` channel (the selected row's plate return) | the array's `VSS` channel | one riser at the channel's east end (x = 256.21), clear of every other channel |

`BLG_I` stays a pin of the assembly so the shared line can be observed and
held; `PLG_I` does not, it is VSS inside the assembly. The interlocks, the
single `VPP` input and `RDATA` are the legs' own. The array's six level
shifters take `RSEL_*` and `CSEL_*` at the `VDDL` logic level, as the digital
macro drives them (#635); nothing here drives them.

## Placement

The legs sit west of the array, 10 um clear of it, with their top flush with
the array's device top (the top of its Metal2, 4.8 um below its lowest routing
channel), so every leg pin rises on Metal5 only and nothing crosses. Each leg
pin's own Metal4 pad is extended 1 um up before its Via4, so no Via4 stacks on
the pin's Via3.

| Block | Offset (um) | Bounding box (um) | Size (um) | Area (um^2) |
|---|---|---:|---|---:|
| `demo_legs` | (-0.79, 401.35) | 0 .. 143.92, 401.35 .. 470.15 | 143.92 x 68.80 | 9,901.7 |
| `array_3x3` | (87.17, -18.69) | 153.92 .. 344.63, 0 .. 510.44 | 190.71 x 510.44 | 97,346.0 |
| `demo_analog` | -- | 0 .. 344.63, 0 .. 510.44 | 344.63 x 510.44 | 175,912.9 |

The array's coordinates in its own README map to this frame as
(x + 87.17, y - 18.69). The three connections are 0.5 um Metal5 (81/0) runs
in the gap and over the array's own channel region; they add no block area of
their own. The 68,665.2 um^2 between the blocks' areas and the assembly's box
is the empty space above and below the legs beside the array, a consequence of
placing the legs beside the array rather than under the digital macro where
[`demo_top`](../demo_top/README.md) puts them; it is not routing area.

## Interface

Public pins are Metal5 (81/10) text at these coordinates in um. The legs' pins
sit at the top of their stubs; the array's pins keep their coordinates
relative to the array.

| Pin | x | y | Pin | x | y |
|---|---:|---:|---|---:|---:|
| `PROG_EN` | 4.64 | 472.65 | `VPP` | 19.64 | 472.65 |
| `READ_EN` | 7.64 | 472.65 | `VCLAMP` | 22.64 | 472.65 |
| `VDD` | 10.64 | 472.65 | `IREF` | 25.64 | 472.65 |
| `VSS` | 164.17 | 506.44 | `RDATA` | 28.64 | 472.65 |
| `BLG_I` | 291.38 | 475.19 | `VDDL` | 286.38 | 505.19 |
| `CSEL_0` | 285.38 | 487.69 | `VDDH_I` | 290.38 | 503.94 |
| `CSEL_1` | 295.38 | 488.94 | `RSEL_0` | 315.38 | 500.19 |
| `CSEL_2` | 305.38 | 490.19 | `RSEL_1` | 325.38 | 501.44 |
| | | | `RSEL_2` | 335.38 | 502.69 |

`outline.json` carries the same numbers with the routing segments and the
input hashes.

## Verification

| Check | Result |
|---|---|
| Physical probe (`check.py`, KLayout `LayoutToNetlist` over Metal1-Metal5) | 13 checks pass: the legs' `BLG_I` pad sits on the array's `BLG_I` channel, the legs' `VSS` pad on the array's `VSS` channel, the array's `PLG_I` channel on that `VSS`, each of the nine leg pads on its own pin text, and the 17 public pins on 17 distinct nets. |
| KLT 0.9.2 LVS (`lvs_report.json`) | `match`, 0 errors: 70/70 nets, 110/110 devices, 17/17 pins, every pin paired with its own name. The six warnings are the informational categories both blocks carry (capacitor secondary parameters and the ballast geometry compared by the native deck, flattened reference). |
| Control: `BLG_I` riser cut | The probe fails on the legs' `BLG_I` connection and holds the other two; LVS extracts 71 nets against 70 and returns mismatch. |
| Control: `PLG_I` riser cut | The probe fails on the plate return; LVS 71 against 70, mismatch. |
| Control: `BLG_I` bridged to the `VSS` riser | The probe finds the two pins on one net; LVS 69 against 70, mismatch. |
| Control: `PROG_EN` / `READ_EN` pin texts exchanged | The probe fails on exactly the two enable pads' pin texts; LVS still reads match (the interlock is symmetric to a swap) and the same-name pin pairing shows `PROG_EN <-> READ_EN`. |
| Control: `VSS` riser cut | The probe fails on the legs' `VSS` connection. **LVS still reads 70 nets**: this deck ties every NMOS body and substrate tie to one `connect_global` substrate node, so the p-substrate joins the two blocks' VSS whatever the metal does. The probe is the oracle for this run. |
| Curated deck (`klt drc --deck gf180mcu`) | `clean`, 0 violations (`drc_report.json`). |
| Native GF180D deck, variant D, all decks, 771 rule categories | 8 markers, all die-level density minimums: `DCF.1b`, `PL.8`, `M1.4`, `M2.4`, `M3.4`, `M4.4`, `M5.4`, `MT.3` (`drc_native_report.json`), the same eight both blocks report on their own. A standalone block cannot meet whole-die density; the top-level fill answers these (#636). No geometry rule fires, with the ballast inside the deck's HRES selector ([coverage census](../README.md#hres-selector-coverage)). No waiver is applied. |

## Extraction

`pex/extracted.spice` is `klt extract` (deck `gf180mcu`, `poly_res = 2k`,
PDK `gf180mcuD`) of the committed `demo_analog.gds`: 110 devices (the legs'
fifty cards and the array's sixty, fingers separate), 70 nets, 422 series-R
and 753 C cards (lumped series R per net terminal, net-to-substrate and
vertical-overlap coupling C), `body_bias: biased`. The nine MOS capacitors
come out as linear `C` cards (4.4 fF/um^2 x W x L); the post-layout decks
re-bind them to the PDK model. The 45-corner, 6 V program and read study used
the pre-1 nm extraction (`91e923af…`). The committed extraction also
postdates the resistor's P+ heads (#1000); the post-layout and pump records
were not re-simulated on it.
[`sim/demo-legs-post-layout/`](../../sim/demo-legs-post-layout/README.md)

## VPP device-limit gap against the #640 working contract (#639)

`demo_analog` drives the shared bit line (`BLG_I`) and ties the selected row's
plate return (`PLG_I`) to `VSS` inside the assembly. Its program switch
(`XMSW`, `pfet_06v0`), level shifter (`XMLSP1/2` `pfet_06v0`, `XMLSN1/2`
`nfet_06v0`), read switch (`nfet_06v0`), and array selectors (`ls_hv06`,
`pg_n06`) are **6.0 V-tier devices**, and its read clamp (`XMCL`, `nfet_03v3`)
is a **3.3 V-tier device**; the ballast (`ppolyf_u_2k_6p0`) rating above 6.0 V
is open (OI-5).

Under the working contract (PR #640 @ `cf2ff73d`, 2026-12-02 operator ruling),
the proposed light-load `VPP` envelope at this block's single `VPP` Metal5 pin
(`(19.64, 472.65)` µm) is **9.50–9.70 V** (9.60 V nominal, clamp ≤ 10.0 V).
Across all five sentinel corners, the forced hookup runs at external
9.60 V and with the candidate pump each recorded terminal-pair peaks above
6.0 V on `XMSW`, `XMLSP1/2`, `XMLSN1/2` and `read_leg.XMSW`. The six
devices' worst-pair peaks span 9.63–10.65 V in the external runs and
8.35–10.22 V in the pump runs. The onset voltage for each device remains
unmeasured. `XMCL` drain-to-body
(`leg_mx_cl_db`) exceeds the 3.3 V comparison threshold only at some biases and
corners: with `ride` drive it does so at nominal (3.48 V at external 9.60 V),
`high_cold` and `high_hot` (up to 4.03 V) but not at `low_line` or `release`; with
`VDDH_I = VDD` drive it does so only at `high_hot` (3.50 V external; 3.51 V pump),
and nominal reaches 2.89 V. The reverse-junction rating of `XMCL` remains open. A
10 V clamp on `VPP` does not establish device compliance. With external
`VPP = 9.60 V` and `VDDH_I = VDD`, the selected `pg_n06` passes less than 3 V
to `BL_1` in all five corners. At 2.15 µs in `high_cold`, its common drain
node `BLG_I` measures 9.60 V relative to `VSS`, above the 6 V drain-to-body
limit. Using nominal gate levels at this corner gives an estimated 5.97 V
drain-to-gate on selected column 1 (`X$71`, gate at 3.63 V) and 9.60 V on
unselected columns 0 and 2 (`X$68` and `X$74`, gates at 0 V). The bench
samples only `BLG_I` for these estimates. Device-compliant programming at the working
contract voltage requires a 10 V-tier leg/selector redesign (out of scope for
#639); per-corner terminal-pair evidence for both supplies is recorded in
[`sim/demo-pump-integration/`](../../sim/demo-pump-integration/README.md).

## Not in this directory

Die-level density, the pad ring, the digital macro and the assembled top are
#635 and #636; this assembly is not placed against the pad frame.

## Reproduction

`uv` resolves each script's pinned tools from its `# /// script` header; no
host tool is changed. Set `PDK_ROOT` to the pinned open_pdks
`f6eeac7dad085ffcc829ccfd721f7b4ce39edcf7`.

```sh
uv run --no-project --script layout/demo_analog/generate.py --check
uv run --no-project --script layout/demo_analog/check.py
cd layout/demo_analog
uvx --from klayout-tools==0.9.2 --with klayout==0.30.13 klt lvs lvs_request.json --format json > lvs_report.json
uvx --from klayout-tools==0.9.2 --with klayout==0.30.13 klt drc demo_analog.gds --deck gf180mcu --top demo_analog --format json > drc_report.json
KLAYOUT_BIN=$(command -v klayout)
uvx --from klayout-tools==0.9.2 --with klayout==0.30.13 klt drc demo_analog.gds --engine klayout --pdk gf180mcuD \
  --top demo_analog --klayout-binary "$KLAYOUT_BIN" --deck-var variant=D --deck-var decks=all --deck-var threads=1 --format json > drc_native_report.json
uvx --from klayout-tools==0.9.2 --with klayout==0.30.13 klt pex demo_analog.gds --deck gf180mcu --pdk gf180mcuD \
  --extract-only --deck-option poly_res=2k --reference-netlist reference.spice --outdir pex/.klt \
  -o pex/extracted.spice --format json > pex/pex_report.json
cd ../.. && for f in lvs_report drc_report drc_native_report pex/pex_report; do python3 -I rtl/scrub_report_paths.py layout/demo_analog/$f.json; done
```

Omit `--check` on the first command to regenerate `demo_analog.gds`,
`reference.spice` and `outline.json`. Toolchain for every committed artifact:
klayout-tools 0.9.2, Python KLayout 0.30.13, KLayout CLI 0.30.12
(`/usr/bin/klayout`) for the native deck, open_pdks `f6eeac7d`, Ubuntu 24.04
x86-64.
