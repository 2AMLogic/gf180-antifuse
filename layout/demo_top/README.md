# demo_top — the nine-bit Run 3 demo block and its pad table

`demo_top.gds` places and routes the intra-core and dedicated-pad connections
of what the 3 × 3 SPI-addressed antifuse demo needs between its pads, in one
core, with the digital macro re-sized for nine bits. The digital block is the
**post-A2** N = 3 route, `rtl/pnr/n3/a2/antifuse_digital_top.gds`, the one
that carries the `bd_detect` input (issue #820); the pre-A2 route
`rtl/pnr/n3/` is no longer placed here. The 16 previously open
intra-core and dedicated-pad connections are routed on top-level Metal2–Metal5
and Via2–Via4 (issue #722), and the macro's `bd_detect` input is tied to
digital `VSS` (issue #946); host-owned pad wiring (#724) and final density
fill (#725) remain open. The full-block LVS matches the 16-pin intended circuit on this stream.
Two mixed-level requests localize defects to either domain (issue #723).
The sizing it
follows is PR #599 (`feature/issue-595` @ `5a79b9e7`), which was open under a
ratification hold and not on `main` when this was generated: its pad counts
and charging conventions are cited from that branch, not restated as ratified.

**Measured result: with the array as drawn, the demo does not fit the
0.25 mm² budget.** The core is 486 × 521 µm and the four dedicated pads bring
that to 0.398806 mm² at full ring pitch or 0.358206 mm² at LEF cell footprint.
PR #599's 0.239232 / 0.198632 mm² assumed both the N = 32 digital macro and a
compact selector stack that the committed `array_3x3` does not have. The
post-A2 macro is 274.28 µm square against the pre-A2 route's 211.19 µm, which
widens the core from 423 to 486 µm (+32,823 µm²); it still fits the 521 µm
height the array sets.

Generated — do not edit:

- `demo_top.gds` — top cell `demo_top` (klt 0.9.2 stream): core 486 × 521 µm,
  overall extent 486 × 881 µm including the reserved pad strip; three placed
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
| `antifuse_digital_top`, post-A2, N = 3 | x 5, y 84 → 274.28 µm square, placed `mirror_y` | The routed nine-bit macro with the `bd_detect` input, `rtl/pnr/n3/a2/antifuse_digital_top.gds`; its DRC and LVS were run on the Spot batch fleet and are re-read by `tests/test_post_a2_builds.py` ([`rtl/README.md`](../../rtl/README.md), #820). That route brings its 24 Metal2 signal pins out on its south edge, so the block is flipped and they face the corridor above it, where the routes leave. Its SPEF-annotated STA under an ideal clock ([`rtl/sta/n3/a2`](../../rtl/README.md#post-route-sta-of-the-post-a2-n--3-route)) meets setup and hold at all 15 corners at 50 ns: tightest setup +2.430 ns at `ss_125C_1v62`, tightest hold +0.338 ns at `ff_n40C_5v50`. It has no propagated-clock STA; [`REPORT_N3.md`](../../rtl/characterization/REPORT_N3.md) covers the pre-A2 route only. |
| `demo_legs` | x 70, y 5 → 143.92 × 68.80 µm | The program and read legs with their interlocks and join, **placed as drawn** ([`layout/demo_legs`](../demo_legs/README.md), issue #634): the measured block in place of PR #599's 200 × 50 µm allowance, centred under the macro. Connected to `digital_n3`, `array_3x3` and its three dedicated pads (`VPP`, `VCLAMP`, `IREF`) on top-level Metal3–Metal5 (#722). |
| `array_3x3` | x 295, y 5 → 190.71 × 510.44 µm | The nine cells and their six selector pairs, placed **as drawn** by [`layout/array_3x3`](../array_3x3/README.md) (issue #633): Gmin (`cell_candidate1`) on even `row + col`, G2x (`cell_candidate1_Amin_G2x`) on odd, access held at Amin, cells at the Region I pitch of 12 × 9 µm. Each site's split levels are in `site_assignment.sites`; nothing is averaged. |
| Dedicated pad sites | y −360 → −10, x 0–416 | Four bare pads (Metal5, 60 µm opening, label) at the template footprint, one per 104 × 350 µm ring position, routed to `legs.VPP`, `array_3x3.VDDH_I`, `legs.VCLAMP` and `legs.IREF` (#722). |

The composed stream is verified after every run by reading it back with
KLayout: all three blocks lie inside the core without overlapping, each sits
where the table says, the digital instance carries its `mirror_y` placement,
the deep well and guard ring `isolate_digital.py` drew stand in the relation
the pad table records, and the extent is 486 × 881 µm (`verification` in the
pad table). The legs are 18.8 µm taller than the allowance they replace, so
the macro sits 19 µm higher. The left column, 354 µm with the post-A2 macro,
stays shorter than the array's 511 µm: the macro widens the core and leaves
158 µm above it, where every digital route leaves.

**Where the routes run.** The route levels are derived from the placed blocks'
edges (`route_levels` in `generate_demo_top.py`), not typed in: the digital
pins step up Metal2 → Via2 → Metal3 → Via3 → Metal4 in a staircase at y 360 and
361, above the macro's north edge at 358.28; the six row and column selects run
north on Metal4 to their array channel rows (y 492.69 to 507.69) and turn east
on Metal5, the three leg control and sense nets return west on Metal5 at y 365
to 369, and the leg channel (y 76 to 82) and the east channel (x 281.5 to
291.5, between the macro's east edge at 279.28 and the array at 295) carry the
rest. The `bd_detect` tie steps up the same staircase, returns south on Metal4
over the macro at x 154.52 and lands on the macro's Metal5 `VSS` strap at
y 301.72. Re-placing a block moves its routes with it.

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

Area is geometry (PVT-independent). The digital block's one corner-dependent
input is its route's timing corner: the SPEF-annotated STA of the post-A2
route is tightest at `ss_125C_1v62` (`corner_basis`).

| Core | Core (µm²) | Full ring pitch, 4 × 104 × 350 (mm²) | LEF footprint, 4 × 75 × 350 (mm²) | Within 0.25 mm² |
|---|---:|---:|---:|---|
| **Measured: post-A2 N = 3 macro + `array_3x3` as drawn** (486 × 521) | 253,206 | **0.398806** | **0.358206** | no / no |
| PR #599's model with the post-A2 N = 3 macro (349 × 345) | 120,405 | 0.266005 | 0.225405 | no / yes |
| PR #599, N = 32 macro (308 × 304) | 93,632 | 0.239232 | 0.198632 | yes / yes |

The second row is what the sizing model predicts if the six selector pairs
pack into a 54 × 242 µm column at their cell footprints; `array_3x3` as drawn
is 190.71 × 510.44 µm (its selectors sit in six 80 µm strips inherited from
the 32 × 32 generator), so that core cannot be built from the committed macro.
The same model reproduces PR #599's 308 × 304 µm core when fed the N = 32
footprint (`tests/test_demo_top.py`). Closing the 148,806 / 108,206 µm² gap to
the budget is a sizing decision for PR #599 and the array generator
(`layout/array_3x3/README.md`, "Outline against the sizing proposal"), not
something this top can do by placement.

## Supply integration comparison and #636 handoff (#639)

All rows below hold the **same leg topology** (committed BL-driven 6 V-tier
`demo_legs` + `array_3x3` + the post-A2 `digital_n3`, measured core
**253,206 µm²**) fixed
so pad and pump deltas never mix leg topologies. No pinned routed GDS macro
exists yet for the supplier's HV pump (`2AMLogic/gf180-charge-pump#147`, PR
#173 @ `dfb683c7` is a schematic netlist with a non-physical first-order
estimate of `419,164 µm²`), so physical pump-area measurement is
**awaiting a routed macro**. Isolation lower bound when the pump shares `VPP`
with an external fallback pad is `1,890 µm²` (`pg_n10` 9 × 24 µm + `ls_hv10`
62 × 27 µm, unrouted cell footprints from committed GDS).

| Variant (same BL-driven topology) | Dedicated | Probe-only | Shared | `GATE_BIAS` | Full pitch known (µm²) | Δ full known (µm²) | Full w/ PR #173 est. + iso LB (µm² / Δ) | LEF known (µm²) | Δ LEF known (µm²) | LEF w/ PR #173 est. + iso LB (µm² / Δ) | Packaged ext. prog? |
|---|---:|---:|---:|---:|---:|---:|---|---:|---:|---|---|
| **`external_f1` (selected for #636)** | 4 | 0 | 14 | 0 | **398,806** | 0 | 398,806 (`0`) | **358,206** | 0 | 358,206 (`0`) | **yes** |
| `external_f1_gate_bias` | 5 | 0 | 14 | 1 | 435,206 | +36,400 | 435,206 (`+36,400`) | 384,456 | +26,250 | 384,456 (`+26,250`) | **yes** |
| `pump_f1_bonded_fallback` (**0 pads saved**) | 4 | 0 | 14 | 0 | 398,806 + `A_add` | `+A_add` | 819,860 (`+421,054`, **increase**) | 358,206 + `A_add` | `+A_add` | 779,260 (`+421,054`, **increase**) | **yes** (if iso ≤ 50 µA) |
| `pump_f2_probe_only_charged` | 3 | 1 (charged) | 14 | 0 | 398,806 + `A_add` | `+A_add` | 819,860 (`+421,054`, **increase**) | 358,206 + `A_add` | `+A_add` | 779,260 (`+421,054`, **increase**) | **no** |
| `pump_f2_probe_only_free` | 3 | 1 (free?) | 14 | 0 | 362,406 + `A_add` | `+A_add - 36,400` | 783,460 (`+384,654`, **increase**) | 331,956 + `A_add` | `+A_add - 26,250` | 753,010 (`+394,804`, **increase**) | **no** |
| `pump_only_f4` (**`VPP` omitted, −1 pad**) | 3 | 0 | 14 | 0 | 362,406 + `A_add` | `+A_add - 36,400` | 781,570 (`+382,764`, **increase**) | 331,956 + `A_add` | `+A_add - 26,250` | 751,120 (`+392,914`, **increase**) | **no** |
| `pump_only_f4_gate_bias` | 4 | 0 | 14 | 1 | 398,806 + `A_add` | `+A_add` | 817,970 (`+419,164`, **increase**) | 358,206 + `A_add` | `+A_add` | 777,370 (`+419,164`, **increase**) | **no** |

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
  placed here. The post-A2 digital macro has SPEF-annotated STA under an ideal
  clock ([`rtl/sta/n3/a2`](../../rtl/README.md#post-route-sta-of-the-post-a2-n--3-route)):
  at 50 ns it meets setup and hold at all 15 corners, tightest setup +2.430 ns
  at `ss_125C_1v62`. It has no propagated-clock STA and no gate-level
  simulation; [`REPORT_N3.md`](../../rtl/characterization/REPORT_N3.md) covers
  the pre-A2 route only.
  `provenance.input_hashes.digital_n3` in
  `pad_table.json` binds this placement to the post-A2 route's GDS.
- Breakdown detection. This compact demo carries no breakdown front end. The
  macro's `bd_detect` input (the `D` pin of `\u_regs/_1371_`, `dffrnq_1`) is
  tied to digital `VSS` (#946), as
  [`breakdown-detect-decision.md`](../../spec/breakdown-detect-decision.md)
  section 8 records, so the no-detect code it captures gives no lower bound on
  oxide survival. #818 covers the standalone frame only.
- Any connection for `pump_en` or `pump_ready`. The two ports are pins of the
  placed macro and nothing else here: the selected external-VPP configuration
  has no pump for `pump_en` to drive or `pump_ready` to listen to. The route's
  own netlist leaves `pump_ready` unconnected.

## Standalone findings

**Not ready for pre-GDS disclosure review.** Checked routed cell `demo_top`,
standalone GDS SHA-256
`0dd6ce48a148f11e461f2dae30a5d1ed204bb8bd40d2152cd838358b79205bcb`, the
post-A2 N = 3 macro (#820) with the ballast's P+ heads (#1000) and the
`bd_detect` tie (#946). Earlier streams were
`f06744d2ea33121ae06ac913b317d1bb2ed8d97b87e35e9d42f73600d25450e8` (before
the tie),
`cb9a2524c13d016c074e63f5f5419ddac2764deeb760bb622873fd88deb6a7be` (post-A2
macro, before #1000),
`93ce81049412fca060a991bbe9c45b8fe8c0aa2c06554b59f513d3583e960b5b` (pre-A2
macro with #1000),
`3d860f2309edafaf0511541d17fed0b2c74a5f3ce76aeddf5fed06c5acc37dc6` (1 nm cell
migration, #858; the pre-migration routed stream on issue #723 was
`9762e989220ef391592ce3522a9636f554de0e60efebf35e653f42e89db7dc10`, adding
`boundary__boundary` labels, digital DNWELL isolation, and an outer P+
substrate guard ring tied through Metal1–Metal5 to `VSS_ANALOG`, on metal
island 14 of that stream; the historical routed baseline of issue #722 was
`d928fb5e0c20b759a6659e8f575b9ace198a107f0a447c7ae8c2c0d4a5db82d4`, without
boundary labels, well isolation, or that guard ring; the placed baseline from
PR #703 was `d0c26f82d436e8613dbc3bcf4d6939a192a05a2a` /
`d4be5f8bf9b4a6408213c052956e27d336c09befb71913d51c9e16c25f99efbe`).
This revision reserves a bench VPP pad for the program leg and three further
dedicated sites for VDDH_I, VCLAMP and IREF. Changing to an integrated supply
under #637 or #639 requires checking the resulting top. The generator's readback and the
0/0 reservation boxes give a 486 × 521 µm core and four 104 × 350 µm ring sites.
The pinned GF180D `gf180mcu_fd_io__asig_5p0.lef` declares SIZE 75 BY 350 µm.
The resulting totals exceed the 250,000 µm² budget by 148,806 µm² at full
pitch and 108,206 µm² at LEF footprint.
The 486 × 881 µm envelope includes the pad strip.

| Check on this GDS | Result | Attribution |
|---|---|---|
| [Curated GF180 DRC](drc_report.json) | Clean, 0 markers across 84 exercised rules | Unchanged from the pre-A2 stream (0 new markers from top-level routing or the larger macro). The report lists the exercised rules, inapplicable layers and unmodeled rules. |
| [Native GF180D DRC](drc_native_report.json), variant D, all decks | 9 markers, all owned by `demo_top` | Unchanged from the pre-A2 stream (0 new spacing, width, via, enclosure or antenna markers from top-level routing; `VCLAMP` uses a Metal3 pad-channel bridge to stay within `ANT.16_i_ANT.6`). `DBU` ×1 measures the demo writer's 0.0005 µm grid against the deck's 0.001 µm requirement. `DCF.1b`, `PL.8`, `M1.4`, `M2.4`, `M3.4`, `M4.4`, `M5.4`, `MT.3` ×1 each measure insufficient active, poly and metal coverage over the standalone extent. |
| [Full-block LVS](lvs_report.json) | `match`, 0 errors | All 9,412 devices, 4,177 layout nets and 16 anchored boundary pins match in a single fully flattened comparison; the reference names one empty net more, `PUMP_READY`. Both input hashes are recorded. |
| [Supply and well-tie ERC](erc_report.json) | `erc_status: clean`, 0 findings | Seven supplies, one island each; eight ties checked over 103 wells, four guard-ring edges and two block footprints; no supply short through the substrate. The antenna half is not checked (exit 4); the antenna verdict of record is the native DRC row above. Three scratch controls each gain exactly the expected findings. See "Supply and well-tie ERC". |
| [wafer.space precheck of the composed quarter slot](precheck/README.md) | Rejected (placed baseline `d0c26f82`) | Separate die, hash, deck pin, stage results and frame-only control from the earlier placed revision in the linked report; filled-die precheck is tracked in #725. |

The hierarchy contains Candidate 1 and its G2x split. It contains no
`nfet_10v0_asym` cell, and neither standalone deck reports a PCell-internal
finding for [#338](https://github.com/2AMLogic/gf180-antifuse/issues/338).

### Intended connections and extracted metal

The [generated reference](reference.spice) instantiates the post-A2 N=3 digital
macro, legs and array separately in `demo_top`, the complete intended
circuit. Yosys reads the routed Verilog's 815 gate
instances. Their pin order and transistor circuits come from the repository-pinned
7-track library SPICE (SHA-256 `0e126c5e10e45e705a83acfa47f6fd2c4ef0357e99c339dec43cdc16bfb13664`).
The two analog references supply their own device circuits. The
[analog assembly schematic](../demo_analog/reference.spice) supplies the intended
BLG_I and plate/return joins. The digital instance binds its `bd_detect`
terminal to `VSS` (#946). The full LVS request flattens both hierarchies, anchors the boundary pins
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
| [Complete](lvs_request.json) | post-A2 N=3 macro, legs and array | 9,412 | 4,177 / 4,178 | 16 / 16 |
| [Digital diagnostic](lvs_digital_request.json) | post-A2 N=3 macro, with 9-pin legs and 11-pin array boxes | 9,302 | 4,124 / 4,125 | 16 / 16 |
| [Analog diagnostic](lvs_analog_request.json) | Legs and array, with a 26-pin digital box | 110 | 86 / 86 | 14 / 14 |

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
| Cut the Metal4 row-select route at (139.96, 433) | `digital_n3.row_onehot[0]` and `array_3x3.RSEL_0` split into singleton islands | 4 errors, including a split net | 2 errors | 4 errors |
| Bridge digital `VSS` to `VSS_ANALOG` on Metal5 | The two return groups join on one six-label island | 24,017 errors, including a declared pin short and 15 pins against 16 | 5 errors | 3 errors |

The [endpoint probe](probe_endpoints.py) resolves pin islands independently
of LVS: it traverses Metal1–Metal5 and their four via
layers in the standalone GDS. Across the 66 block, pad and boundary labels, the routed GDS
partitions cleanly into **20 intended pairs, five triples, one four-pin
return island (`legs.VSS`, `array_3x3.VSS`, `array_3x3.PLG_I`,
`boundary.VSS_ANALOG`) and seven isolated singletons** — closing all
16 opens (on the placed baseline every block and pad pin was a singleton)
with zero shorts or swapped bits, and placing every
boundary label on the island it names (`tests/test_demo_top.py`). Five of
the singletons are the unused digital outputs; the other two are the
post-A2 ports `pump_en` and `pump_ready`, which nothing joins here (see "Not
claimed"). The third such port, `bd_detect`, is on digital `VSS`.
[Coordinates and layers](endpoints.json)

| Expected endpoints | Observed metal islands | Disposition |
|---|---|---|
| Digital `row_onehot[0,1,2]` → array `RSEL_0,1,2` | 1528→1528, 2671→2671, 2859→2859 | Connected (3 of 3) |
| Digital `col_onehot[0,1,2]` → array `CSEL_0,1,2` | 26→26, 54→54, 309→309 | Connected (3 of 3) |
| Digital `prog_en` / `read_en` → legs `PROG_EN` / `READ_EN` | 294→294, 35→35 | Connected (2 of 2) |
| Legs `RDATA` → digital `sense_in` | 2551→2551 | Connected |
| Legs `BLG_I` → array `BLG_I` | 36→36 | Connected |
| Legs `VSS` → array `VSS` ← array `PLG_I` ← boundary `VSS_ANALOG` | 11→11←11←11 | Connected on metal (4-label return island). Separate from digital `VSS` (53) on metal. |
| Dedicated pads `VPP`, `VDDH_I`, `VCLAMP`, `IREF` → legs `VPP`, array `VDDH_I`, legs `VCLAMP`, legs `IREF` → boundary | 3→3→3, 23→23→23, 2→2→2, 1→1→1 | Connected (4 of 4) |
| Boundary `VDD`, `LEG_VDD`, `VSS`, `VSS_ANALOG`, `VDDL` | 57, 13, 53, 11, 22 | Five labels on five islands: digital `VDD` ≠ `LEG_VDD`, digital `VSS` ≠ the analog return |
| Boundary `SCLK`, `CS_N`, `MOSI`, `MISO`, `MISO_OE`, `CLK`, `RST_N` | 2743, 2856, 2805, 2742, 2663, 1353, 2739 | Each on its macro pin's island; `MISO` (2742) and `MISO_OE` (2663) apart |
| Macro `bd_detect` → digital `VSS` ← boundary `VSS` | 53→53←53 | Tied low (#946), on the digital return and apart from the analog return (11) |
| Macro pins `pump_en`, `pump_ready` | 1381, 2857 | Two isolated singletons: unconnected post-A2 ports, each on its own pin's island |

**Supply pairs.** The routed DEF declares `VDD (PIN VDD) (* VNW) (* VDD)`
and `VSS (PIN VSS) (* VPW) (* VSS)`. On metal, all 3,267 placed library
instances (the route's 815 netlist instances and its 2,452 physical-only tap,
endcap and filler cells) reach the digital macro's own VDD
island 57 and VSS island 53 at their same-name Metal1 rail labels, where the
boundary labels `VDD` and `VSS` sit. Host DVDD/DVSS → digital VDD/VSS await
host routing (#724). VNW and VPW are bound within the reference library
according to the DEF and excluded as independent pin expectations under
[#484](https://github.com/2AMLogic/gf180-antifuse/pull/484) and
[#631](https://github.com/2AMLogic/gf180-antifuse/issues/631).

Legs VDD (island 13) is LEG_VDD. Array VDDL (22) is VDDL. The analog reference
exposes separate supply pins and joins the two analog returns (island 11,
labelled `VSS_ANALOG`). Assignment of each positive rail and the analog
return to a host pad is unresolved. The layout and reference both keep those
three external nodes separate from digital VDD (57) and VSS (53) on metal,
and full LVS confirms the same partition with body connectivity included.
[Supply inventory, OI-2, OI-6 and OI-8](../../spec/supply-domains-decision.md)

**Host boundary.** The host supplies SCLK→sclk (2743), CS_N→cs_n (2856),
MOSI→mosi (2805), clk→clk (1353) and rst_n→rst_n (2739). Digital miso (2742)
and miso_oe (2663) are separate data and output-enable inputs to the host
MISO driver. The host must release the pad when the synchronized select
deasserts. The six physical signal pads and four DVDD/four DVSS pads belong to
the host and their wires are absent from the standalone GDS. Digital busy
(1998), row_sel (2146, 2264) and col_sel (2526, 2383) have no assigned host
pads, and the post-A2 ports `pump_en` (1381) and
`pump_ready` (2857) have neither a pad nor a route on this top.
[Pad table](pad_table.json) · [Output-enable logic](../../rtl/antifuse_spi_regs.v)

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
carry their own `VDD` and `VSS` pin texts on `34/10` (3,267 each), none of
which the spec reads. Each name resolves to exactly one labelled island.

**Ties.** A tap is a Contact 33/0 cut in Comp 22/0 and its implant, wired to
Metal1. Each class below is one `ties[]` entry, and the report records every
body it graded:

| Tie | Region selected | Bodies | Net |
|---|---|---:|---|
| `digital_nwell_vdd` | Nwell 21/0 shapes touching DNWELL 12/0 | 32 rows | `VDD` |
| `digital_lvpwell_vss` | LVPWELL 204/0 shapes touching DNWELL | 33 rows | `VSS` |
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
(`well_requires_boxes`: [70, 5, 213.92, 73.8] and [295, 5, 485.71, 515.44]
µm). The selections are complementary: the five Nwell classes grade all 70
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
report records it `inapplicable`. The other 33 of the 42 LVPWELL shapes are
the digital rows above.

**Result.** `erc_status: clean`, no finding and no skipped tie: 1,968 gate
nets, none floating (a poly-to-conductor geometric check, so it does **not**
show that every gate input is driven); seven supplies, one island each; 103 wells, four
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
same command grades all 1,968 gate nets under that approximation and flags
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
| Open the N+ body contacts of the topmost digital N-well row | 57 contacts | 1 × `erc.missing_tie` on `digital_nwell_vdd` (net `VDD`) at that row |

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
