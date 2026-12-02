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
