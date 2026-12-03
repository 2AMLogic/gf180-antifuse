# demo_top — the nine-bit Run 3 demo block and its pad table

`demo_top.gds` places what the 3 × 3 SPI-addressed antifuse demo needs between
its pads, in one core, with the digital macro re-sized for nine bits. It is a
**placement, not a routed chip**: nothing here is connected, the analog legs are
the measured block placed as drawn, and no DRC or LVS of this top is on record. The sizing it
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
| `demo_legs` | x 39, y 5 → 143.92 × 68.80 µm | The program and read legs with their interlocks and join, **placed as drawn** ([`layout/demo_legs`](../demo_legs/README.md), issue #634): the measured block in place of PR #599's 200 × 50 µm allowance. The legs reach the array's selectors in [`layout/demo_analog`](../demo_analog/README.md); the chip-level routes between this block and `array_3x3` are not drawn here (#636). |
| `array_3x3` | x 232, y 5 → 190.63 × 510.36 µm | The nine cells and their six selector pairs, placed **as drawn** by [`layout/array_3x3`](../array_3x3/README.md) (issue #633): Gmin (`cell_candidate1`) on even `row + col`, G2x (`cell_candidate1_Amin_G2x`) on odd, access held at Amin, cells at the Region I pitch of 12 × 9 µm. Each site's split levels are in `site_assignment.sites`; nothing is averaged. |
| Dedicated pad sites | y −360 → −10, x 0–416 | Four bare pads (Metal5, 60 µm opening, label) at the template footprint, one per 104 × 350 µm ring position, unconnected. |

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
| `SCLK`, `CS_N`, `MOSI`, `MISO` | Exclusive SPI mode 0 access during the measurement; `MISO` is tri-stated by the macro's `miso_oe`. |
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

- No routing, no pad cell, clamp or ESD structure; the dedicated sites are bare
  pads at the template footprint.
- No routing between the legs and the array at this level: the legs are placed
  as drawn, and their routed assembly with the array is `layout/demo_analog`.
- No chip-level DRC or LVS of this top (follow-up issue), and no antenna or
  density check.
- Programming yield, read margin, and the electrical behavior of anything
  placed here. The digital macro's own timing at every corner is in
  `REPORT_N3.md`; its `ss_125C_1v62` setup result is closed there, and
  `provenance.input_hashes.digital_n3` in `pad_table.json` binds this
  placement to that route.
