# demo_legs/ -- Run 3 demo program and read legs

The Run 3 nine-bit demo needs one shared program leg and one shared read leg
for its 3 x 3 Region I sites (issue #634). `generate.py` draws both from the
committed schematics -- `design/netlists/program_leg.spice` and
`read_leg.spice`, each with `leg_interlock.spice` instantiated flat -- and
composes them into one block, `demo_legs`. Its tenth port, `RB_TOP`, exposes
the node between the program switch and the ballast for the breakdown detector.
`BLG_I` is the Region I global bit/plate bus the legs connect to; the plate
return through the selected row is the selector's job (#633).

## What is drawn

| Stream | Cell | Pins | Size (um) |
|---|---|---|---:|
| `program_leg/program_leg.gds` | `program_leg` | `PROG_EN READ_EN VDD VSS BL VPP RB_TOP` | 141.46 x 31.46 |
| `read_leg/read_leg.gds` | `read_leg` | `PROG_EN READ_EN VCLAMP IREF VDD VSS BL SENSE RDATA` | 143.92 x 31.34 |
| `demo_legs.gds` | `demo_legs` | `PROG_EN READ_EN VDD VSS BLG_I VPP VCLAMP IREF RDATA RB_TOP` | 143.92 x 68.80 |

The verified Run 3 assemblies and their sizing model take the nine-port
GDS and SPICE reference from [`nine_port/`](nine_port/). These are the
inputs `demo_analog/outline.json` records by hash.
The footprint there describes the composed nine-port stream. `generate.py`
writes them from the port lists of `nine_port/reference.spice`.

Each leg is one row of real PDK devices in netlist order: the twelve
interlock transistors, then the leg's own devices. Every drawn size equals
the committed schematic default. Metal1 reaches the contacted terminals,
Metal2 escapes each terminal to a vertical lane, and Metal3 carries one
horizontal channel per net (`layout/array_addressing/generate.py`'s routing
pattern). The wide 6 V switches are folded -- `XMSW` of the program leg as
five 4 um fingers, the read leg's isolation switch as five 2 um fingers --
so the row stays about 31 um tall; the native deck combines the fingers back
to W = 20 um and W = 10 um.

The ballast is the `ppolyf_u_2k` body `res_array` draws, with the Dualgate
marker (55/0) enclosing the whole resistor so the LVS decks derive it as
`ppolyf_u_2k_6p0` (`res_derivations.lvs`: `poly2 & sab & res_mk & resistor &
dualgate`, DV.8 enclosure). Both contacted heads are under P+, which the DRC
deck's `HRES.*` selector needs ([coverage census](../README.md#hres-selector-coverage)).
The resistor seed alone comes from klayout-tools 0.10.14, launched through
`uvx` (`native_deck.RES_KLT`); the MOS seeds stay on 0.9.2. The deck's own default is `poly_res = 1k`; every
run here passes `2k`.

Every interface net has its pin on a fixed x lane shared by both legs, so
`demo_legs` stacks the legs (program below, read above, 6 um apart) and
joins `PROG_EN`, `READ_EN`, `VDD`, `VSS` and both `BL` pins with straight
Metal4 runs. `VPP`, `VCLAMP`, `IREF`, `RDATA` and `RB_TOP` are single-leg pins promoted
to the block; `SENSE` stays internal (`RDATA` is what the digital macro's
`sense_in` reads). Each leg keeps its own enable interlock.

**The VPP pin.** One pin, `VPP`, on the composed block and on `program_leg`.
Operating: the program rail, up to the top of the 6 V device tier (6.0 V in
every record here), present while `PROG_EN` is asserted. Idle: whenever the
program leg is off, `VPP` must sit at or above `VDD`, because the switch's
drain-to-well junction is otherwise forward biased by the bit-line read
level (`spec/leg-design-record.md` section 1, constraint 1). The read and
exclusion records hold the worst case, `VPP` idling at 6.0 V. The pad
(#635) or the pump output (#637) connect to this same pin; switching the
source needs no redraw.

## Measured footprint

`footprint.json` is written by the generator from the routed GDS:

| | Width (um) | Height (um) | Area (um^2) | Revision |
|---|---:|---:|---:|---|
| `demo_legs.gds` | 143.92 | 68.80 | 9,901.7 | `sha256` in `footprint.json` |
| Allowance on PR #599 (`LEG_WIDTH, LEG_HEIGHT = 200, 50` at `5a79b9e7`) | 200 | 50 | 10,000 | -- |
| Delta | -56.08 | +18.80 | -98.3 | -- |

The block fits the 200 x 50 um allowance in area and width but is 18.8 um
taller than the estimate. In the sizing model the leg strip sets the left
column's height under the digital macro, so the measured block charges
18.8 um more height at the 308 um core width (about 5,800 um^2) than the
reserve does; that is inside the 35 um (+10,768 um^2) the 3 x 3 plan holds
against 0.25 mm^2, and the 143.92 um width stays under the 234 um digital
macro, so it adds no core width. [`demo_top`](../demo_top/README.md) places
the nine-port revision, which has the same dimensions. `scripts/size_demo_variant.py`
and `spec/run3-demo-sizing.json` live on PR #599 and are not changed here;
the measured numbers above are applied there at `0c7bc7e1`. The 6 um between
the legs and the block's own outline are counted once, as the bounding box
of both legs and their join. The selector connections add no block area:
they are three Metal5 runs in [`demo_analog`](../demo_analog/README.md)'s
10 um gap and over the array's own channel region.

## Verification

| Check | Result |
| --- | --- |
| Curated deck (`klt drc --deck gf180mcu`) | `clean`, 0 violations on `program_leg`, `read_leg` and `demo_legs` (`drc_report.json` in each directory). |
| Native GF180D deck, variant D, all decks, 771 rule categories | 8 markers on each stream, all die-level density minimums: `DCF.1b`, `PL.8`, `M1.4`, `M2.4`, `M3.4`, `M4.4`, `M5.4`, `MT.3` (`drc_native_report.json`). A standalone block cannot meet whole-die density; the top-level fill answers these (#636). No geometry rule fires, with the ballast inside the deck's HRES selector. No waiver is applied. |
| KLT 0.9.2 LVS | `match` on every cell with 0 errors. `program_leg`'s request maps `ppolyf_u_2k_6p0` to the deck's `ppolyf_u_2k` class and sets `poly_res = 2k`; the deck reads the ballast at 7500 ohm. Its warnings say the resistor geometry is compared by the native deck, not this one. |
| Native GF180D LVS | Strict match for all three cells. In device/net/pin order, `demo_legs` matched 42/29/10, `program_leg` 20/16/7 and `read_leg` 22/18/9 (`native_results.json`, cross-reference databases under `native/`). Devices by class: `nfet_03v3` 18, `pfet_03v3` 17, `nfet_06v0` 3, `pfet_06v0` 3, `ppolyf_u_2k_6p0` 1 at L = 7.5 um, W = 2 um, R = 7500 ohm, A = 15 um^2, P = 19 um. |
| Control: one ballast end opened | Every contact under the west end pad removed. The native comparer rejects it (1 device, 5 nets). |
| Control: enable labels swapped | `PROG_EN` and `READ_EN` pin texts exchanged on `demo_legs`. The circuit summary still reads Match -- the interlock is symmetric to a swap -- and the same-name pin check rejects it. |

`native_lvs.py` invokes the pinned deck directly because the PDK's
`run_lvs.py` pins `poly_res` to `1k` for every variant. The deck's 13 `-rd`
switches and the four variant-D ones are `SWITCHES` and `VARIANT_D` in
`layout/native_deck.py`, shared with `layout/test_path/native_lvs.py` and
pinned token for token by `tests/test_native_deck.py`; the record cites the
variant and `poly_res`, not each switch. The native reference
is translated from the generator's `reference.spice`: transistors lose their
`nf`/`m` (the deck combines fingers), the ballast states the deck's own
sheet-rho law (2000 ohm/square x L/W) with its A and P, and the composed
reference is flattened with each leg's internal nets kept local to it.

## Extraction

`pex/extracted.spice` is `klt extract` (deck `gf180mcu`, `poly_res = 2k`,
PDK `gf180mcuD`) of the committed `demo_legs.gds`: 50 devices (fingers
separate), 29 nets, 200 series-resistance and 284 capacitance cards
(lumped series R per net terminal, net-to-substrate C and vertical-overlap
coupling C), `body_bias: biased`. The deck names the ballast after its base
class, `ppolyf_u_2k`; `sim/demo-legs-post-layout/` binds it to the
6.0 V-area model `ppolyf_u_2k_6p0` in its deck copy. The post-layout record
is [`sim/demo-legs-post-layout/`](../../sim/demo-legs-post-layout/README.md).

## Not in this directory

The legs are routed to the 3 x 3 array and its selectors in
[`demo_analog`](../demo_analog/README.md), which composes the nine-port block with
`array_3x3` and joins `BLG_I`, `VSS` and the `PLG_I` plate return on
Metal5; the pin lanes above are the interface it routes to. Die-level
density, the pad ring and the assembled top are #635 and #636.

## Reproduction

`uv` resolves each script's pinned tools from its `# /// script` header;
no host tool is changed. Set `PDK_ROOT` to the pinned open_pdks
`f6eeac7dad085ffcc829ccfd721f7b4ce39edcf7`.

```sh
uv run --no-project --script layout/demo_legs/generate.py --check
cd layout/demo_legs
uvx --from klayout-tools==0.9.2 --with klayout==0.30.13 klt lvs lvs_request.json --format json > lvs_report.json
uvx --from klayout-tools==0.9.2 --with klayout==0.30.13 klt lvs program_leg/lvs_request.json --format json   # from program_leg/
uvx --from klayout-tools==0.9.2 --with klayout==0.30.13 klt lvs read_leg/lvs_request.json --format json       # from read_leg/
uvx --from klayout-tools==0.9.2 --with klayout==0.30.13 klt drc demo_legs.gds --deck gf180mcu --top demo_legs --format json
KLAYOUT_BIN=$(command -v klayout)
uvx --from klayout-tools==0.9.2 --with klayout==0.30.13 klt drc demo_legs.gds --engine klayout --pdk gf180mcuD \
  --top demo_legs --klayout-binary "$KLAYOUT_BIN" --deck-var variant=D --deck-var decks=all --deck-var threads=1 --format json
KLAYOUT_BINARY="$KLAYOUT_BIN" uv run --no-project --script native_lvs.py --output "$(mktemp -d)"
uvx --from klayout-tools==0.9.2 --with klayout==0.30.13 klt pex demo_legs.gds --deck gf180mcu --pdk gf180mcuD \
  --extract-only --deck-option poly_res=2k --reference-netlist reference.spice --outdir pex/.klt \
  -o pex/extracted.spice --format json
```

Toolchain for every committed artifact: klayout-tools 0.9.2, Python
KLayout 0.30.13, KLayout CLI 0.30.12 (`/usr/bin/klayout`) for the native
deck, open_pdks `f6eeac7d`, Ubuntu 24.04 x86-64.
