# demo_top — the nine-bit Run 3 demo block and its pad table

`demo_top.gds` places and routes the intra-core and dedicated-pad connections
of what the 3 × 3 SPI-addressed antifuse demo needs between its pads, in one
core, with the digital macro re-sized for nine bits. The 16 previously open
intra-core and dedicated-pad connections are routed on top-level Metal2–Metal5
and Via2–Via4 (issue #722), while host-owned pad wiring (#724), final density
fill (#725), and intended-top LVS closure (#723) remain open. The sizing it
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

`tests/test_demo_top.py` checks the placement model and the table offline, and
that the header's pin and the CI step name this release.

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
| `array_3x3` | x 232, y 5 → 190.63 × 510.36 µm | The nine cells and their six selector pairs, placed **as drawn** by [`layout/array_3x3`](../array_3x3/README.md) (issue #633): Gmin (`cell_candidate1`) on even `row + col`, G2x (`cell_candidate1_Amin_G2x`) on odd, access held at Amin, cells at the Region I pitch of 12 × 9 µm. Each site's split levels are in `site_assignment.sites`; nothing is averaged. |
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
is 190.63 × 510.36 µm (its selectors sit in six 80 µm strips inherited from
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
  `MISO`, `clk`, `rst_n`, `DVDD` ×4, `DVSS` ×4), digital `VDD`/`VSS`, `legs.VDD`,
  `array_3x3.VDDL`, and host assignment of the analog return remain open (#724).
- Final density fill (#725), closure of the full intended-top LVS comparison
  (#723), and electrical signoff remain open.
- Programming yield, read margin, and the electrical behavior of anything
  placed here. The digital macro's own timing at every corner is in
  `REPORT_N3.md`; its `ss_125C_1v62` setup result is closed there, and
  `provenance.input_hashes.digital_n3` in `pad_table.json` binds this
  placement to that route.

## Standalone findings

**Not ready for pre-GDS disclosure review.** Checked routed cell `demo_top`,
standalone GDS SHA-256
`d928fb5e0c20b759a6659e8f575b9ace198a107f0a447c7ae8c2c0d4a5db82d4` (issue #722;
previous placed baseline from PR #703 was `d0c26f82d436e8613dbc3bcf4d6939a192a05a2a` /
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
| [Curated GF180 DRC](drc_report.json) | Clean, 0 markers across 83 exercised rules | Unchanged from the placed baseline (0 new markers from top-level routing). The report lists the exercised rules, inapplicable layers and unmodeled rules. |
| [Native GF180D DRC](drc_native_report.json), variant D, all decks | 9 markers, all owned by `demo_top` | Unchanged from the placed baseline (0 new spacing, width, via, enclosure or antenna markers from top-level routing; `VCLAMP` uses a Metal3 pad-channel bridge to stay within `ANT.16_i_ANT.6`). `DBU` ×1 measures the demo writer's 0.0005 µm grid against the deck's 0.001 µm requirement. `DCF.1b`, `PL.8`, `M1.4`, `M2.4`, `M3.4`, `M4.4`, `M5.4`, `MT.3` ×1 each measure insufficient active, poly and metal coverage over the standalone extent. |
| [Intended-top LVS](lvs_report.json) | Mismatch, 12,830 errors | 2,363 layout nets versus 2,364 intended (down from 2,378 on the placed baseline as the 16 routed opens collapsed 15 previously separate net pairs/triple; 475 paired). Both have 5,132 devices (521 paired). KLT reports 1,884 split and 1,885 merged nets, 9,060 unmatched device records, and one pin-count error (435 layout pins versus 16 reference pins); full LVS closure is tracked in #723. |
| [wafer.space precheck of the composed quarter slot](precheck/README.md) | Rejected (placed baseline `d0c26f82`) | Separate die, hash, deck pin, stage results and frame-only control from the earlier placed revision in the linked report; filled-die precheck is tracked in #725. |

The hierarchy contains Candidate 1 and its G2x split. It contains no
`nfet_10v0_asym` cell, and neither standalone deck reports a PCell-internal
finding for [#338](https://github.com/2AMLogic/gf180-antifuse/issues/338).

### Intended connections and extracted metal

The [generated reference](reference.spice) instantiates the N=3 digital
macro, legs and array separately. Yosys reads the routed Verilog's 420 gate
instances. Their pin order and transistor circuits come from the repository-pinned
7-track library SPICE (SHA-256 `0e126c5e10e45e705a83acfa47f6fd2c4ef0357e99c339dec43cdc16bfb13664`).
The two analog references supply their own device circuits. The
[analog assembly schematic](../demo_analog/reference.spice) supplies the intended
BLG_I and plate/return joins. The [LVS request](lvs_request.json) flattens both sides,
anchors same-name boundary pins and checks the pin count. It maps the library's
5 V MOS model names to KLT's extracted NFET/PFET classes for topology.
Oxide-flavour equivalence, resistor value and capacitor geometry are outside this comparison.

KLT promoted internal layout labels to pins and reports 435 layout pins versus
16 reference pins (anchoring `IREF`, `VCLAMP`, `VDDH_I`, `VDDL` and `VPP`).
To resolve ambiguously named pins independently of LVS pin promotion, the
[endpoint probe](probe_endpoints.py) traverses Metal1–Metal5 and their four via
layers in the standalone GDS. Across the 47 block and pad labels, the routed GDS
partitions cleanly into **14 intended pairs, one triple (`legs.VSS`,
`array_3x3.VSS`, `array_3x3.PLG_I`) and 16 isolated singletons** — closing all
16 opens measured on the placed baseline (where all 47 pins were singletons)
with zero shorts or swapped bits (`tests/test_demo_top.py`). Full intended-top
LVS closure remains open under #723. [Coordinates and layers](endpoints.json)

| Expected endpoints | Observed metal islands | Disposition |
|---|---|---|
| Digital `row_onehot[0,1,2]` → array `RSEL_0,1,2` | 1304→1304, 1632→1632, 1634→1634 | Connected (3 of 3) |
| Digital `col_onehot[0,1,2]` → array `CSEL_0,1,2` | 26→26, 53→53, 424→424 | Connected (3 of 3) |
| Digital `prog_en` / `read_en` → legs `PROG_EN` / `READ_EN` | 432→432, 1238→1238 | Connected (2 of 2) |
| Legs `RDATA` → digital `sense_in` | 1553→1553 | Connected |
| Legs `BLG_I` → array `BLG_I` | 35→35 | Connected |
| Legs `VSS` → array `VSS` ← array `PLG_I` | 14→14←14 | Connected on metal (3-pin return island). Separate from digital `VSS` (52) on metal. |
| Dedicated pads `VPP`, `VDDH_I`, `VCLAMP`, `IREF` → legs `VPP`, array `VDDH_I`, legs `VCLAMP`, legs `IREF` | 3→3, 23→23, 2→2, 1→1 | Connected (4 of 4) |

**Supply pairs.** The routed DEF declares `VDD (PIN VDD) (* VNW) (* VDD)`
and `VSS (PIN VSS) (* VPW) (* VSS)`. On metal, all 1,867 placed library
instances (including physical-only cells) reach the digital macro's own VDD
island 56 and VSS island 52 at their same-name Metal1 rail labels.
The intended-top LVS lists layout VDD → reference VDD and a second layout
VDD → LEG_VDD, and warns of two disconnected VDD nets. Its dedicated gate-level
power checker reads `unchecked` for this SPICE reference. Host DVDD/DVSS →
digital VDD/VSS await host routing (#724). VNW and VPW are bound within the
reference library according to the DEF and excluded as independent pin
expectations under [#484](https://github.com/2AMLogic/gf180-antifuse/pull/484)
and [#631](https://github.com/2AMLogic/gf180-antifuse/issues/631).

Legs VDD (island 15) is LEG_VDD. Array VDDL (22) is VDDL. The analog reference
exposes separate supply pins and joins the two analog returns (island 14).
Assignment of each positive rail and the analog return to a host pad is
unresolved. The layout and reference both keep those three external nodes
separate from digital VDD (56) and VSS (52) on metal.
[Supply inventory, OI-2, OI-6 and OI-8](../../spec/supply-domains-decision.md)

**Host boundary.** The host supplies SCLK→sclk (1282), CS_N→cs_n (1630),
MOSI→mosi (1629), clk→clk (591) and rst_n→rst_n (1585). Digital miso (1618)
and miso_oe (1150) are separate data and output-enable inputs to the host
MISO driver. The host must release the pad when the synchronized select
deasserts. The six physical signal pads and four DVDD/four DVSS pads belong to
the host and their wires are absent from the standalone GDS. Digital busy
(1561), row_sel (1335, 1389) and col_sel (1203, 1455) have no assigned host
pads. [Pad table](pad_table.json) · [Output-enable logic](../../rtl/antifuse_spi_regs.v)

### Replay the standalone checks

Run from the repository root with `PDK_ROOT` pointing to open_pdks
`f6eeac7dad085ffcc829ccfd721f7b4ce39edcf7`, including GF180D and
`gf180mcu_fd_sc_mcu7t5v0`. The checked run used Yosys 0.67+post
(`b8e7da6f40ae8f552c116bf6c359b07c6533e159`), KLT 0.9.2
(`046ba74652fc096bd97071fc3237f7159dd40183`), KLayout Python 0.30.13
and native CLI 0.30.12. The DRC envelopes carry the deck hashes.

```bash
uv run --no-project --script layout/demo_top/generate_demo_top.py --check
python3 layout/demo_top/generate_reference.py --check
uv run --no-project --script layout/demo_top/probe_endpoints.py | diff layout/demo_top/endpoints.json -
cd layout/demo_top
klt=(uvx --from klayout-tools==0.9.2 --with klayout==0.30.13 klt)
"${klt[@]}" drc demo_top.gds --deck gf180mcu --top demo_top --format json > /tmp/demo-curated.json
"${klt[@]}" drc demo_top.gds --engine klayout --pdk gf180mcuD --top demo_top \
  --klayout-binary "$(command -v klayout)" --deck-var variant=D --deck-var decks=all \
  --deck-var threads=1 --format json > /tmp/demo-native.json
"${klt[@]}" lvs lvs_request.json --format json > /tmp/demo-lvs.json
```

The expected return codes in order for DRC, native DRC and LVS are 0, 3 and 3.
Omit `--check` on the reference generator to regenerate its SPICE output.

For a quick input/deck freshness check, run the following in the same
`layout/demo_top` shell. The native report records its deck path in the
repository's portable `~/.ciel` form. KLT 0.9.2 requires the resolved
path in the envelope to verify the two native deck hashes.

```bash
"${klt[@]}" lvs --check lvs_report.json
"${klt[@]}" drc --check drc_report.json
jq --arg deck "$PDK_ROOT/gf180mcuD/libs.tech/klayout/tech/drc/gf180mcu.drc" \
  '.deck = $deck' drc_native_report.json > /tmp/demo-native-local.json
"${klt[@]}" drc --check /tmp/demo-native-local.json demo_top.gds
```
