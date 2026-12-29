# demo_top — the nine-bit Run 3 demo block and its pad table

`demo_top.gds` places and routes the intra-core and dedicated-pad connections
of what the 3 × 3 SPI-addressed antifuse demo needs between its pads, in one
core, with the digital macro re-sized for nine bits. The 16 previously open
intra-core and dedicated-pad connections are routed on top-level Metal2–Metal5
and Via2–Via4 (issue #722); host-owned pad wiring (#724) and final density
fill (#725) remain open. The full-block LVS matches the 16-pin intended circuit on this stream.
Two mixed-level requests localize defects to either domain (issue #723).
The sizing it
follows is PR #599 (`feature/issue-595` @ `5a79b9e7`), which was open under a
ratification hold and not on `main` when this was generated: its pad counts
and charging conventions are cited from that branch, not restated as ratified.

**Measured result: with the array as drawn, the demo does not fit the
0.25 mm² budget.** The core is 423 × 521 µm and the four dedicated pads bring
that to 0.365983 mm² at full ring pitch or 0.325383 mm² at LEF cell footprint.
PR #599's 0.239232 / 0.198632 mm² assumed both the N = 32 digital macro and a
compact selector stack that the committed `array_3x3` does not have.

Generated — do not edit:

- `demo_top.gds` — top cell `demo_top` (klt 0.9.2 stream): core 423 × 521 µm,
  overall extent 423 × 881 µm including the reserved pad strip; three placed
  blocks, `digital_n3`, `legs` and `array_3x3`.
- `pad_table.json` — the machine-readable pad table, placement, per-site split
  axes and area under both pad-charging conventions.

The GDS cell `boundary__boundary` contains a 0/0 annotation box and the
sixteen pin names from `BOUNDARY` in `demo_floorplan.py`. Each name is a
TEXT on both the drawing and label purposes of its metal. The pins are the seven host signals on the macro's Metal2 pins, digital `VDD`/`VSS`
on the macro's Metal5 straps, `LEG_VDD` and `VSS_ANALOG` on the legs' own
`VDD` and `VSS` pins, `VDDL` on the array's channel and the four dedicated
supplies at their pad centres. The labels add no metal; they name the
interface so intended-top LVS promotes exactly it.

```sh
python3 -I layout/demo_top/generate_demo_top.py          # regenerate both
python3 -I layout/demo_top/generate_demo_top.py --check  # byte-compare, write nothing
```

Both need `klt` 0.9.2 on PATH (the committed stream's release; `--klt` names a
launcher, e.g. `uvx --from klayout-tools==0.9.2 klt`) and the `klayout` binary
for the post-compose check of all three blocks. Like `layout/run3_top/`, `--check` stops under any
other release before composing. The script's PEP-723 header pins that release
(`KLT_RELEASE`), so the form `.github/workflows/ci.yml` runs needs only the
`klayout` binary, whatever `klt` the host has on PATH:

```sh
uv run --no-project --script layout/demo_top/generate_demo_top.py --check
```

`tests/test_demo_top.py` checks the placement model and the table offline,
that the header's pin and the CI step name this release, and that the
committed ERC report, its spec and its controls belong to this stream.

`generate_demo_top.py` is the compose driver and CLI. The model it builds the
pad table from lives in two sibling modules it imports and re-exports, so
`import generate_demo_top as demo` keeps every model name:

- `demo_floorplan.py` — PR #599's cited proposal, the placement, the reserved
  pad sites and the area under both pad-charging conventions (pure geometry,
  on `layout/run3_top/generate_run3_top.py` for the ratified device geometry).
- `demo_supply.py` — the external-vs-pump supply comparison and the #636
  handoff (#639), on top of `demo_floorplan`.

The `demo_` prefixes keep the siblings from being `layout/run3_top/floorplan.py`
to `unittest discover -s tests`, which loads both layout suites in one
interpreter.

## What is in the core

Coordinates are µm in the top cell, origin at the core's lower-left corner.

| Block | Where | What |
|---|---|---|
| `antifuse_digital_top` at N = 3 | x 5, y 84 → 211.19 µm square | The routed nine-bit macro, `rtl/pnr/n3/antifuse_digital_top.gds`; measured and characterized in [`rtl/characterization/REPORT_N3.md`](../../rtl/characterization/REPORT_N3.md). |
| `demo_legs` | x 39, y 5 → 143.92 × 68.80 µm | The program and read legs with their interlocks and join, **placed as drawn** ([`layout/demo_legs`](../demo_legs/README.md), issue #634): the measured block in place of PR #599's 200 × 50 µm allowance. Connected to `digital_n3`, `array_3x3` and its three dedicated pads (`VPP`, `VCLAMP`, `IREF`) on top-level Metal3–Metal5 (#722). |
| `array_3x3` | x 232, y 5 → 190.71 × 510.44 µm | The nine cells and their six selector pairs, placed **as drawn** by [`layout/array_3x3`](../array_3x3/README.md) (issue #633): Gmin (`cell_candidate1`) on even `row + col`, G2x (`cell_candidate1_Amin_G2x`) on odd, access held at Amin, cells at the Region I pitch of 12 × 9 µm. Each site's split levels are in `site_assignment.sites`; nothing is averaged. |
| Dedicated pad sites | y −360 → −10, x 0–416 | Four bare pads (Metal5, 60 µm opening, label) at the template footprint, one per 104 × 350 µm ring position, routed to `legs.VPP`, `array_3x3.VDDH_I`, `legs.VCLAMP` and `legs.IREF` (#722). |

The composed stream is verified after every run by reading it back with
KLayout: all three blocks lie inside the core without overlapping, each sits
where the table says, and the extent is 423 × 881 µm (`verification` in the
pad table). The legs are 18.8 µm taller than the allowance they replace, so
the macro sits 19 µm higher; the left column stays shorter than the array
and the core is unchanged at 423 × 521 µm.

## Pad table

**4 dedicated and 14 host-shared pads, 18 physical positions of the standard
quarter-slot frame's 56, as in PR #599.** The host owns the frame: corners,
seal, power pads and the routes to this block.

| Dedicated pad | Purpose |
|---|---|
| `VPP` | Program supply from the bench for the program leg's high-side switch; a bare, isolated bond site. Clamp bypass and electrical rating are open. |
| `VDDH_I` | Region I level-shifters' high-side rail (supply inventory row 6). |
| `VCLAMP` | Read-leg clamp bias. |
| `IREF` | Read-leg reference current. |

| Host-shared | What the host must provide |
|---|---|
| `SCLK`, `CS_N`, `MOSI`, `MISO` | Exclusive SPI mode 0 access during the measurement; `MISO` is tri-stated by a host pad driver controlled by the macro's `miso_oe`. |
| `clk`, `rst_n` | A free-running sequencer clock (50 ns period at the characterized corner) and an asynchronous active-low reset. |
| 4 × DVDD, 4 × DVSS | The frame's logic power and return. |

**On-die program supply.** If the on-die program supply lands (issue #637,
`gf180-charge-pump`), the dedicated **`VPP`** pad is removed and the dedicated
count drops to 3; the 14 host-shared pads are unchanged.

## Area under both conventions

Area is geometry (PVT-independent); the one corner-dependent input is the
digital route's optimization corner, `ss_125C_1v62`.

| Core | Core (µm²) | Full ring pitch, 4 × 104 × 350 (mm²) | LEF footprint, 4 × 75 × 350 (mm²) | Within 0.25 mm² |
|---|---:|---:|---:|---|
| **Measured: N = 3 macro + `array_3x3` as drawn** (423 × 521) | 220,383 | **0.365983** | **0.325383** | no / no |
| PR #599's model with the N = 3 macro (286 × 282) | 80,652 | 0.226252 | 0.185652 | yes / yes |
| PR #599, N = 32 macro (308 × 304) | 93,632 | 0.239232 | 0.198632 | yes / yes |

The second row is what the sizing model predicts if the six selector pairs
pack into a 54 × 242 µm column at their cell footprints; `array_3x3` as drawn
is 190.71 × 510.44 µm (its selectors sit in six 80 µm strips inherited from
the 32 × 32 generator), so that core cannot be built from the committed macro.
The same model reproduces PR #599's 308 × 304 µm core when fed the N = 32
footprint (`tests/test_demo_top.py`). Closing the 115,983 / 75,383 µm² gap to
the budget is a sizing decision for PR #599 and the array generator
(`layout/array_3x3/README.md`, "Outline against the sizing proposal"), not
something this top can do by placement.

## Supply integration comparison and #636 handoff (#639)

All rows below hold the **same leg topology** (committed BL-driven 6 V-tier
`demo_legs` + `array_3x3` + `digital_n3`, measured core **220,383 µm²**) fixed
so pad and pump deltas never mix leg topologies. No pinned routed GDS macro
exists yet for the supplier's HV pump (`2AMLogic/gf180-charge-pump#147`, PR
#173 @ `dfb683c7` is a schematic netlist with a non-physical first-order
estimate of `419,164 µm²`), so physical pump-area measurement is
**awaiting a routed macro**. Isolation lower bound when the pump shares `VPP`
with an external fallback pad is `1,890 µm²` (`pg_n10` 9 × 24 µm + `ls_hv10`
62 × 27 µm, unrouted cell footprints from committed GDS).

| Variant (same BL-driven topology) | Dedicated | Probe-only | Shared | `GATE_BIAS` | Full pitch known (µm²) | Δ full known (µm²) | Full w/ PR #173 est. + iso LB (µm² / Δ) | LEF known (µm²) | Δ LEF known (µm²) | LEF w/ PR #173 est. + iso LB (µm² / Δ) | Packaged ext. prog? |
|---|---:|---:|---:|---:|---:|---:|---|---:|---:|---|---|
| **`external_f1` (selected for #636)** | 4 | 0 | 14 | 0 | **365,983** | 0 | 365,983 (`0`) | **325,383** | 0 | 325,383 (`0`) | **yes** |
| `external_f1_gate_bias` | 5 | 0 | 14 | 1 | 402,383 | +36,400 | 402,383 (`+36,400`) | 351,633 | +26,250 | 351,633 (`+26,250`) | **yes** |
| `pump_f1_bonded_fallback` (**0 pads saved**) | 4 | 0 | 14 | 0 | 365,983 + `A_add` | `+A_add` | 787,037 (`+421,054`, **increase**) | 325,383 + `A_add` | `+A_add` | 746,437 (`+421,054`, **increase**) | **yes** (if iso ≤ 50 µA) |
| `pump_f2_probe_only_charged` | 3 | 1 (charged) | 14 | 0 | 365,983 + `A_add` | `+A_add` | 787,037 (`+421,054`, **increase**) | 325,383 + `A_add` | `+A_add` | 746,437 (`+421,054`, **increase**) | **no** |
| `pump_f2_probe_only_free` | 3 | 1 (free?) | 14 | 0 | 329,583 + `A_add` | `+A_add - 36,400` | 750,637 (`+384,654`, **increase**) | 299,133 + `A_add` | `+A_add - 26,250` | 720,187 (`+394,804`, **increase**) | **no** |
| `pump_only_f4` (**`VPP` omitted, −1 pad**) | 3 | 0 | 14 | 0 | 329,583 + `A_add` | `+A_add - 36,400` | 748,747 (`+382,764`, **increase**) | 299,133 + `A_add` | `+A_add - 26,250` | 718,297 (`+392,914`, **increase**) | **no** |
| `pump_only_f4_gate_bias` | 4 | 0 | 14 | 1 | 365,983 + `A_add` | `+A_add` | 785,147 (`+419,164`, **increase**) | 325,383 + `A_add` | `+A_add` | 744,547 (`+419,164`, **increase**) | **no** |

**Selected configuration for #636 (2026-12-16 GDS target): `external_f1`**
(`demo_top.gds`, 4 dedicated pads `VPP`/`VDDH_I`/`VCLAMP`/`IREF` + 14
host-shared pads = 18 physical pads; packaged external programming accessible).
The machine-readable `supply_integration.selected_for_636` block in
`pad_table.json` carries the pinned revisions, the four outstanding pump
measurements (routed macro GDS, upstream pump meeting 9.50–9.70 V and ≤ 50 µA
backfeed, re-run after #638 ratifies load current, N = 3 digital re-P&R if
`pump_en`/`pump_ready` ports are adopted), and the four electrical limits on
programming (6 V-tier `demo_legs` vs. 9.50–9.70 V working contract,
`VDDH_I = VDD` pass-gate drop, open OI-5 ballast rating, un-ESD'd F1 bare
pad). Electrical evidence lives in
[`sim/demo-pump-integration/`](../../sim/demo-pump-integration/README.md).

## Not claimed

- No pad cell, clamp or ESD structure; the dedicated sites are bare pads at
  the template footprint.
- No host-owned pad wiring: the 14 host-shared pads (`SCLK`, `CS_N`, `MOSI`,
  `MISO`, `clk`, `rst_n`, `DVDD` ×4, `DVSS` ×4), the routes from them to the
  `boundary__boundary` labels, and host assignment of the analog return
  remain open (#724).
- Final density fill (#725) and electrical signoff remain open. The
  full-block LVS verifies separate `VSS` and `VSS_ANALOG` on this block.
  Their eventual connection at the host remains OI-6.
- Programming yield, read margin, and the electrical behavior of anything
  placed here. The digital macro's own timing at every corner is in
  `REPORT_N3.md`; its `ss_125C_1v62` setup result is closed there, and
  `provenance.input_hashes.digital_n3` in `pad_table.json` binds this
  placement to that route.

## Standalone findings

**Not ready for pre-GDS disclosure review.** Checked routed cell `demo_top`,
standalone GDS SHA-256
`93ce81049412fca060a991bbe9c45b8fe8c0aa2c06554b59f513d3583e960b5b` (the
ballast's P+ heads, #1000; the 1 nm cell migration stream of #858 was
`3d860f2309edafaf0511541d17fed0b2c74a5f3ce76aeddf5fed06c5acc37dc6`; previous pre-migration routed stream on issue #723 was
`9762e989220ef391592ce3522a9636f554de0e60efebf35e653f42e89db7dc10`, adding
`boundary__boundary` labels, digital DNWELL isolation, and an outer P+
substrate guard ring tied through Metal1–Metal5 to `VSS_ANALOG` on metal
island 14; the historical routed baseline of issue #722 was
`d928fb5e0c20b759a6659e8f575b9ace198a107f0a447c7ae8c2c0d4a5db82d4`, without
boundary labels, well isolation, or that guard ring; the placed baseline from
PR #703 was `d0c26f82d436e8613dbc3bcf4d6939a192a05a2a` /
`d4be5f8bf9b4a6408213c052956e27d336c09befb71913d51c9e16c25f99efbe`).
This revision reserves a bench VPP pad for the program leg and three further
dedicated sites for VDDH_I, VCLAMP and IREF. Changing to an integrated supply
under #637 or #639 requires checking the resulting top. The generator's readback and the
0/0 reservation boxes give a 423 × 521 µm core and four 104 × 350 µm ring sites.
The pinned GF180D `gf180mcu_fd_io__asig_5p0.lef` declares SIZE 75 BY 350 µm.
The resulting totals exceed the 250,000 µm² budget by 115,983 µm² at full
pitch and 75,383 µm² at LEF footprint.
The 423 × 881 µm envelope includes the pad strip.

| Check on this GDS | Result | Attribution |
|---|---|---|
| [Curated GF180 DRC](drc_report.json) | Clean, 0 markers across 84 exercised rules | Unchanged from the placed baseline (0 new markers from top-level routing). The report lists the exercised rules, inapplicable layers and unmodeled rules. |
| [Native GF180D DRC](drc_native_report.json), variant D, all decks | 9 markers, all owned by `demo_top` | Unchanged from the placed baseline (0 new spacing, width, via, enclosure or antenna markers from top-level routing; `VCLAMP` uses a Metal3 pad-channel bridge to stay within `ANT.16_i_ANT.6`). `DBU` ×1 measures the demo writer's 0.0005 µm grid against the deck's 0.001 µm requirement. `DCF.1b`, `PL.8`, `M1.4`, `M2.4`, `M3.4`, `M4.4`, `M5.4`, `MT.3` ×1 each measure insufficient active, poly and metal coverage over the standalone extent. |
| [Full-block LVS](lvs_report.json) | `match`, 0 errors | All 5,132 devices, 2,364 nets and 16 anchored boundary pins match in a single fully flattened comparison. Both input hashes are recorded. |
| [Supply and well-tie ERC](erc_report.json) | `erc_status: clean`, 0 findings | Seven supplies, one island each; eight ties checked over 87 wells, four guard-ring edges and two block footprints; no supply short through the substrate. The antenna half is not checked (exit 4); the antenna verdict of record is the native DRC row above. Three scratch controls each gain exactly the expected findings. See "Supply and well-tie ERC". |
| [wafer.space precheck of the composed quarter slot](precheck/README.md) | Rejected (placed baseline `d0c26f82`) | Separate die, hash, deck pin, stage results and frame-only control from the earlier placed revision in the linked report; filled-die precheck is tracked in #725. |

The hierarchy contains Candidate 1 and its G2x split. It contains no
`nfet_10v0_asym` cell, and neither standalone deck reports a PCell-internal
finding for [#338](https://github.com/2AMLogic/gf180-antifuse/issues/338).

### Intended connections and extracted metal

The [generated reference](reference.spice) instantiates the N=3 digital
macro, legs and array separately in `demo_top`, the complete intended
circuit. Yosys reads the routed Verilog's 420 gate
instances. Their pin order and transistor circuits come from the repository-pinned
7-track library SPICE (SHA-256 `0e126c5e10e45e705a83acfa47f6fd2c4ef0357e99c339dec43cdc16bfb13664`).
The two analog references supply their own device circuits. The
[analog assembly schematic](../demo_analog/reference.spice) supplies the intended
BLG_I and plate/return joins. The full LVS request flattens both hierarchies, anchors the boundary pins
by name and checks their count. The requests map the library's
5 V MOS model names to KLT's extracted NFET/PFET classes for topology.
Oxide-flavour equivalence, resistor value and capacitor geometry are outside this comparison.

#### Intended-top LVS

The complete request compares the routed `demo_top` against the same-named
SPICE circuit with all three blocks at transistor level. It reads the sixteen
metal drawing-purpose texts in `boundary__boundary`. This selects names at
the host interface even where a child uses the same local name for a different
supply, as `legs.VDD` does for `LEG_VDD`. The two diagnostic requests use
ordinary label-purpose texts for the boundary and the boxed child pins.
All three requests anchor the declared pins and enforce their count.

| Request | Transistor-level scope | Matching devices | Layout / reference nets | Anchored pins |
|---|---|---:|---:|---:|
| [Complete](lvs_request.json) | N=3 macro, legs and array | 5,132 | 2,364 / 2,364 | 16 / 16 |
| [Digital diagnostic](lvs_digital_request.json) | N=3 macro, with 9-pin legs and 11-pin array boxes | 5,022 | 2,311 / 2,311 | 16 / 16 |
| [Analog diagnostic](lvs_analog_request.json) | Legs and array, with a 23-pin digital box | 110 | 84 / 84 | 14 / 14 |

**Return connectivity.** The prior routed stream had no deep N-well.
The metal returns were separate, but both domains contacted the p-substrate.
Full extraction merged the returns and counted 15 layout pins against 16 in
the intended circuit. The new stream surrounds the 5 V digital rows with one
DNWELL enclosed by Dualgate. The DEF binds all digital N-well taps to
`VDD`, biasing the deep well. The digital LVPWELL taps connect to `VSS`.
The outer P+ guard ring contacts the surrounding substrate and reaches
`VSS_ANALOG` through Metal1–Metal5. The metal probe also locates that
guard on the analog return island. The external pin list and the analog
rail assignments follow the original reference. Host grounding remains OI-6.
[Foundry DNWELL rules](https://gf180mcu-pdk.readthedocs.io/en/latest/physical_verification/design_manual/drm_07_03.html) ·
[Foundry N-well rules](https://gf180mcu-pdk.readthedocs.io/en/latest/physical_verification/design_manual/drm_07_05.html)

During composition, `isolate_digital.py` extends LVPWELL into five existing
N-well notches to give digital NCOMP the 0.60 µm enclosure required by
DF.8_MV. Two local physical-only cell variants, `endcap_demo_iso` and
`filltie_demo_iso`, shrink the digital P+ tap diffusion by 0.08 µm per edge
to give it 0.16 µm implant margins. Their two contacts stay on the rail.
Moving the southern contact 0.03 µm preserves the CO.4 enclosure and CO.2a
contact spacing. The three checks use a pinned KLT revision that extracts
the bodies of thick-oxide NMOS devices inside DNWELL onto the isolated net.
[KLT isolation fix](https://github.com/2AMLogic/klayout-tools/pull/8343)

The full result and the diagnostic results all return `match` with zero
errors. The analog diagnostic declares fourteen pins because the boxed
digital rails are internal to that diagnostic. The complete run verifies
both returns, separate `VDD`, `LEG_VDD` and `VDDL`, the other four analog
supplies, and separate `MISO` and `MISO_OE` at the full boundary.
[Full report](lvs_report.json) · [Digital report](lvs_digital_report.json) · [Analog report](lvs_analog_report.json)

**Fault controls.** Each fault modifies only a scratch copy of the GDS.
The generator records the endpoint probe's changed groups separately from
the three LVS results. It requires every request to report `mismatch` with
at least one error before writing or accepting the summary.
[Control generator](lvs_controls.py) · [Control results](lvs_controls.json)

| Scratch fault | Metal probe | Full LVS | Digital diagnostic | Analog diagnostic |
|---|---|---|---|---|
| Cut the Metal4 row-select route at (119.8, 400) | `digital_n3.row_onehot[0]` and `array_3x3.RSEL_0` split into singleton islands | 4 errors, including a split net | 2 errors | 4 errors |
| Bridge digital `VSS` to `VSS_ANALOG` on Metal5 | The two return groups join on one six-label island | 12,829 errors, including a declared pin short and 15 pins against 16 | 5 errors | 3 errors |

The [endpoint probe](probe_endpoints.py) resolves pin islands independently
of LVS: it traverses Metal1–Metal5 and their four via
layers in the standalone GDS. Across the 63 block, pad and boundary labels, the routed GDS
partitions cleanly into **21 intended pairs, four triples, one four-pin
return island (`legs.VSS`, `array_3x3.VSS`, `array_3x3.PLG_I`,
`boundary.VSS_ANALOG`) and five isolated singletons** — closing all
16 opens measured on the placed baseline (where all 47 block and pad pins
were singletons) with zero shorts or swapped bits, and placing every
boundary label on the island it names (`tests/test_demo_top.py`).
[Coordinates and layers](endpoints.json)

| Expected endpoints | Observed metal islands | Disposition |
|---|---|---|
| Digital `row_onehot[0,1,2]` → array `RSEL_0,1,2` | 1304→1304, 1632→1632, 1634→1634 | Connected (3 of 3) |
| Digital `col_onehot[0,1,2]` → array `CSEL_0,1,2` | 26→26, 53→53, 424→424 | Connected (3 of 3) |
| Digital `prog_en` / `read_en` → legs `PROG_EN` / `READ_EN` | 432→432, 1238→1238 | Connected (2 of 2) |
| Legs `RDATA` → digital `sense_in` | 1530→1530 | Connected |
| Legs `BLG_I` → array `BLG_I` | 35→35 | Connected |
| Legs `VSS` → array `VSS` ← array `PLG_I` ← boundary `VSS_ANALOG` | 14→14←14←14 | Connected on metal (4-label return island). Separate from digital `VSS` (52) on metal. |
| Dedicated pads `VPP`, `VDDH_I`, `VCLAMP`, `IREF` → legs `VPP`, array `VDDH_I`, legs `VCLAMP`, legs `IREF` → boundary | 3→3→3, 23→23→23, 2→2→2, 1→1→1 | Connected (4 of 4) |
| Boundary `VDD`, `LEG_VDD`, `VSS`, `VSS_ANALOG`, `VDDL` | 56, 15, 52, 14, 22 | Five labels on five islands: digital `VDD` ≠ `LEG_VDD`, digital `VSS` ≠ the analog return |
| Boundary `SCLK`, `CS_N`, `MOSI`, `MISO`, `MISO_OE`, `CLK`, `RST_N` | 1282, 1629, 1630, 1628, 1150, 591, 1585 | Each on its macro pin's island; `MISO` (1628) and `MISO_OE` (1150) apart |

**Supply pairs.** The routed DEF declares `VDD (PIN VDD) (* VNW) (* VDD)`
and `VSS (PIN VSS) (* VPW) (* VSS)`. On metal, all 1,867 placed library
instances (including physical-only cells) reach the digital macro's own VDD
island 56 and VSS island 52 at their same-name Metal1 rail labels, where the
boundary labels `VDD` and `VSS` sit. Host DVDD/DVSS → digital VDD/VSS await
host routing (#724). VNW and VPW are bound within the reference library
according to the DEF and excluded as independent pin expectations under
[#484](https://github.com/2AMLogic/gf180-antifuse/pull/484) and
[#631](https://github.com/2AMLogic/gf180-antifuse/issues/631).

Legs VDD (island 15) is LEG_VDD. Array VDDL (22) is VDDL. The analog reference
exposes separate supply pins and joins the two analog returns (island 14,
labelled `VSS_ANALOG`). Assignment of each positive rail and the analog
return to a host pad is unresolved. The layout and reference both keep those
three external nodes separate from digital VDD (56) and VSS (52) on metal,
and full LVS confirms the same partition with body connectivity included.
[Supply inventory, OI-2, OI-6 and OI-8](../../spec/supply-domains-decision.md)

**Host boundary.** The host supplies SCLK→sclk (1282), CS_N→cs_n (1629),
MOSI→mosi (1630), clk→clk (591) and rst_n→rst_n (1585). Digital miso (1628)
and miso_oe (1150) are separate data and output-enable inputs to the host
MISO driver. The host must release the pad when the synchronized select
deasserts. The six physical signal pads and four DVDD/four DVSS pads belong to
the host and their wires are absent from the standalone GDS. Digital busy
(1541), row_sel (1335, 1389) and col_sel (1203, 1455) have no assigned host
pads. [Pad table](pad_table.json) · [Output-enable logic](../../rtl/antifuse_spi_regs.v)

### Supply and well-tie ERC

[supplies.json](supplies.json) is the `klt erc` spec and
[erc_report.json](erc_report.json) its report on this stream (klt 0.9.2,
KLayout 0.30.13; issue #778), on the `layout/erc/` convention: Poly as the
gate role, Metal1 to Metal5 and their vias, and each supply declared with the
island count it must form. The report's input hash is the standalone GDS
SHA-256 above and its spec hash is `supplies.json`; `klt erc --check --rerun`
replays both. Replay commands are in the next section.

**Nets.** The seven supply pins of `BOUNDARY` are declared `kind: supply`
with one island each: `VDD`, `VSS`, `LEG_VDD`, `VSS_ANALOG`, `VDDL`, `VPP`
and `VDDH_I`. `VCLAMP` is a bias and `IREF` a reference current, so neither is
declared. The spec reads net names from the boundary block's
drawing-purpose texts (`label_layer` `36/0`, `42/0` and `81/0`), the same
sixteen texts the complete LVS request reads. That is what keeps a child's
local pin name from splitting a boundary name: the legs' own `VDD` and `VSS`
pin texts sit on the `LEG_VDD` and `VSS_ANALOG` islands and the digital cells
carry their own `VDD` and `VSS` pin texts on `34/10` (1,867 each), none of
which the spec reads. Each name resolves to exactly one labelled island.

**Ties.** A tap is a Contact 33/0 cut in Comp 22/0 and its implant, wired to
Metal1. Each class below is one `ties[]` entry, and the report records every
body it graded:

| Tie | Region selected | Bodies | Net |
|---|---|---:|---|
| `digital_nwell_vdd` | Nwell 21/0 shapes touching DNWELL 12/0 | 24 rows | `VDD` |
| `digital_lvpwell_vss` | LVPWELL 204/0 shapes touching DNWELL | 25 rows | `VSS` |
| `legs_nwell_leg_vdd` | Nwell outside DNWELL, touching no Dualgate 55/0, inside the legs footprint | 17 wells | `LEG_VDD` |
| `legs_nwell_vpp` | Nwell outside DNWELL, touching Dualgate, inside the legs footprint | 3 wells | `VPP` |
| `array_nwell_vddl` | as `legs_nwell_leg_vdd`, inside the array footprint | 6 wells | `VDDL` |
| `array_nwell_vddh_i` | as `legs_nwell_vpp`, inside the array footprint | 12 wells | `VDDH_I` |
| `psub_guard_ring_vss_analog` | the guard ring's four COMP stripes, asserted as four disjoint `well_boxes` | 4 edges | `VSS_ANALOG` |
| `psub_analog_blocks_vss_analog` | the legs and array footprints, asserted as two `well_boxes` | 2 regions | `VSS_ANALOG` |

Marker layers separate the classes where the stream draws one. DNWELL
splits the digital rows from the analog wells, and Dualgate, the 5 V/6 V
thick-oxide marker, splits the 6 V PMOS bodies (`pfet_06v0`) from the 3.3 V
ones (`pfet_03v3`). No layer separates the legs from the array, so the four
analog classes also select by the block's measured footprint
(`well_requires_boxes`: [39, 5, 182.92, 73.8] and [232, 5, 422.63, 515.36]
µm). The selections are complementary: the five Nwell classes grade all 62
merged Nwell shapes exactly once. The nets follow [the generated
reference](reference.spice): `demo_legs` ties its 3.3 V PMOS bodies to the
pin `demo_top` names `LEG_VDD`, the program leg ties its 6 V PMOS bodies to
`VPP`, and each `ls_hv06` ties its 3.3 V bodies to `VDDL` and its 6 V bodies
to `VDDH`.

The p-substrate has no drawn layer, so the spec asserts the two regions
`isolate_digital.py` designed as its tie. The outer P+ guard ring is asserted
as its four stripes, so each edge must carry a tap that reaches
`VSS_ANALOG` on its own. The legs and array footprints sit outside the ring
and hold the NMOS body taps of `demo_legs` and `array_3x3`. A substrate tap
is Comp ∩ Pplus ∩ Contact outside Nwell and DNWELL (`tap_excludes`); without
that exclusion the PMOS source and drain contacts inside the footprints
count as substrate taps, and the klt 0.9.2 substrate-continuity pass reports
ten supply shorts between `VSS_ANALOG`, `LEG_VDD`, `VPP`, `VDDL` and
`VDDH_I` that the layout does not have (`0.10.1.dev488` does not). The well
side of these six verdicts rests on
the caller's coordinates (`erc_coverage.checked_by_well_assertion`); the two
DNWELL classes are derived from the stream. The reserved pad strip draws no
tap and lies outside both asserted regions.

**Disclosed, not checked.** The nine LVPWELL shapes in `array_3x3` are
`cap_nmos` device-recognition markers drawn on the bitcell capacitor's active
island (the [array generator's
convention](../array_32x32/README.md)), not a biased tub: their N+ contacts
are the capacitor's plate terminal. The spec names the class
`capacitor_lvpwell_marker` in `ties_disclosure.undeclared_classes` and the
report records it `inapplicable`. The other 25 of the 34 LVPWELL shapes are
the digital rows above.

**Result.** `erc_status: clean`, no finding and no skipped tie: 1,133 gate
nets, none floating; seven supplies, one island each; 87 wells, four
guard-ring edges and two block footprints, each with a tap on its declared
net. The deck's DNWELL isolation is derived, and the substrate-continuity
pass finds no supply short through the substrate: the digital `VSS` taps sit
on their LVPWELL bodies inside the deep well, and only the analog return's
taps reach the shared substrate.

**Antenna half.** `status: not_checked`, exit 4. `klt erc`'s gf180mcu table
grades cumulative metal area over gate area, an approximation of
`ANT.16_i_ANT.*` and not the deck's own measure, so the spec's role names
keep the lowercase spelling of `layout/run3_top/supplies.json` and no level
is graded (`missing_antenna_limit`). With the table's `Metal1` spelling the
same command grades all 1,133 gate nets under that approximation and flags
six the native deck passes, `VCLAMP` and `IREF` among them. The native DRC
row above is the antenna verdict of record.

**Negative controls.** Each fault modifies only a scratch copy of the stream
and replays the committed command. A control passes when the report gains
exactly the expected findings and nothing else; in all three the seven
supplies keep one island and no tie is skipped.
[Control generator](erc_controls.py) · [Control results](erc_controls.json)

| Scratch fault | Removed | Findings gained |
|---|---|---|
| Cut the guard ring's Metal1 to Metal5 strap at (105, 88.5) | 9 shapes | 4 × `erc.missing_tie` on `psub_guard_ring_vss_analog`, one per asserted ring edge: tap not connected to `VSS_ANALOG` |
| Open the N+ body contacts of the three `legs_nwell_vpp` wells | 22 contacts | 3 × `erc.missing_tie` on `legs_nwell_vpp` (net `VPP`), one per well |
| Open the N+ body contacts of the topmost digital N-well row | 45 contacts | 1 × `erc.missing_tie` on `digital_nwell_vdd` (net `VDD`) at that row |

**Open items, not settled here.** The spec records what this routed stream
draws. Its names and island counts do not settle OI-2 (whether the logic
rail and ground are bench-supplied pads), OI-6 (whether `VSS` and
`VSS_ANALOG` are one net, and which array rail `PL` ties to) or OI-8 (the
value and source of the analog bias nets). The plate return
`array_3x3.PLG_I` riding the analog return island is a property of this
route (endpoint table above), not a decision on OI-6. A different host or
supply decision changes the spec and needs a new run.
[Supply-domain inventory](../../spec/supply-domains-decision.md)

### Replay the standalone checks

Run from the repository root with `PDK_ROOT` pointing to open_pdks
`f6eeac7dad085ffcc829ccfd721f7b4ce39edcf7`, including GF180D and
`gf180mcu_fd_sc_mcu7t5v0`. The checked run used Yosys 0.67+post
(`b8e7da6f40ae8f552c116bf6c359b07c6533e159`) and native KLayout 0.30.12.
Composition, DRC and ERC use KLT 0.9.2
(`046ba74652fc096bd97071fc3237f7159dd40183`), ERC with KLayout 0.30.13. LVS uses
commit `52ae123a1674887e854358d8125cb000828705b4` with KLayout 0.30.13.

```bash
uv run --no-project --script layout/demo_top/generate_demo_top.py --check
python3 layout/demo_top/generate_reference.py --check
uv run --no-project --script layout/demo_top/probe_endpoints.py | diff layout/demo_top/endpoints.json -
klt=(uvx --from klayout-tools==0.9.2 --with klayout==0.30.13 klt)
"${klt[@]}" erc layout/demo_top/demo_top.gds layout/demo_top/supplies.json --top demo_top \
  --pdk gf180mcu --deck gf180mcu --format json > /tmp/demo-erc.json
"${klt[@]}" erc --check layout/demo_top/erc_report.json --rerun
cd layout/demo_top
"${klt[@]}" drc demo_top.gds --deck gf180mcu --top demo_top --format json > /tmp/demo-curated.json
"${klt[@]}" drc demo_top.gds --engine klayout --pdk gf180mcuD --top demo_top \
  --klayout-binary "$(command -v klayout)" --deck-var variant=D --deck-var decks=all \
  --deck-var threads=1 --format json > /tmp/demo-native.json
lvs=(uvx --from git+https://github.com/2AMLogic/klayout-tools.git@52ae123a1674887e854358d8125cb000828705b4 --with klayout==0.30.13 klt)
for mode in '' _digital _analog; do
  "${lvs[@]}" lvs "lvs${mode}_request.json" --format json > "/tmp/demo-lvs${mode}.json"
done
cd ../.. && uv run --no-project --script layout/demo_top/lvs_controls.py --check
uv run --no-project --script layout/demo_top/erc_controls.py --check
```

The expected return codes in order for DRC, native DRC, the three LVS requests
and the LVS controls are 0, 3, 0, 0, 0 and 0. The ERC run returns 4, its
`--check --rerun` replay and the ERC controls 0. The ERC report echoes its
inputs relative to the repository root, so both of its commands run before
the `cd`. Omit `--check` on the reference
generator to regenerate its SPICE output, on `lvs_controls.py` to
rewrite `lvs_controls.json` (six LVS runs), and on `erc_controls.py` to
rewrite `erc_controls.json` (three ERC runs). Use `--check --only open_route` or
`--check --only short_returns` to replay one LVS control, and
`--check --only cut_guard_strap` to replay one ERC control. To refresh
the committed reports, write them in place of the `/tmp` targets and scrub
host paths from the repository root:
`for f in lvs_report lvs_digital_report lvs_analog_report drc_report drc_native_report; do python3 -I rtl/scrub_report_paths.py layout/demo_top/$f.json; done`

For a quick input/deck freshness check, run the following in the same
`layout/demo_top` shell. The native report records its deck path in the
repository's portable `~/.ciel` form. KLT 0.9.2 requires the resolved
path in the envelope to verify the two native deck hashes.

```bash
for mode in '' _digital _analog; do "${lvs[@]}" lvs --check "lvs${mode}_report.json"; done
"${klt[@]}" drc --check drc_report.json
jq --arg deck "$PDK_ROOT/gf180mcuD/libs.tech/klayout/tech/drc/gf180mcu.drc" \
  '.deck = $deck' drc_native_report.json > /tmp/demo-native-local.json
"${klt[@]}" drc --check /tmp/demo-native-local.json demo_top.gds
```
