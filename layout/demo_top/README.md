# demo_top — the nine-bit Run 3 demo block and its pad table

`demo_top.gds` places what the 3 × 3 SPI-addressed antifuse demo needs between
its pads, in one core, with the digital macro re-sized for nine bits. It is a
**placement, not a routed chip**: nothing here is connected, the analog legs are
reserved space, and no DRC or LVS of this top is on record. The sizing it
follows is PR #599 (`feature/issue-595` @ `5a79b9e7`), which was open under a
ratification hold and not on `main` when this was generated: its pad counts
and charging conventions are cited from that branch, not restated as ratified.

Generated — do not edit:

- `demo_top.gds` — top cell `demo_top` (klt 0.9.2 stream): core 286 × 282 µm,
  overall extent 416 × 642 µm including the reserved pad strip.
- `pad_table.json` — the machine-readable pad table, placement, per-site split
  axes and area under both pad-charging conventions.

```sh
python3 -I layout/demo_top/generate_demo_top.py          # regenerate both
python3 -I layout/demo_top/generate_demo_top.py --check  # byte-compare, write nothing
```

Both need `klt` 0.9.2 on PATH (the committed stream's release; `--klt` names a
launcher, e.g. `uvx --from klayout-tools==0.9.2 klt`) and the `klayout` binary
for the post-compose check. Like `layout/run3_top/`, `--check` stops under any
other release before composing. `tests/test_demo_top.py` checks the placement
model and the table offline.

## What is in the core

Coordinates are µm in the top cell, origin at the core's lower-left corner.

| Block | Where | What |
|---|---|---|
| `antifuse_digital_top` at N = 3 | x 5, y 65 → 211.19 µm square | The routed nine-bit macro, `rtl/pnr/n3/antifuse_digital_top.gds`; measured and characterized in [`rtl/characterization/REPORT_N3.md`](../../rtl/characterization/REPORT_N3.md). |
| Leg reserve | x 11–211, y 5–55 (200 × 50 µm) | Reserved, **unrouted** space for the program leg, the read leg, their interlock and the local interface. No leg GDS exists (schematics and netlists only); this is PR #599's allowance, drawn as an outline. |
| Bit-cell matrix | x 232–264, y 5–32 | Nine cells at the Region I pitch of 12 × 9 µm: `cell_candidate1` (Gmin) on even `row + col`, `cell_candidate1_Amin_G2x` (G2x) on odd; access width held at Amin. Each site's split levels are recorded in `site_assignment.sites`; nothing is averaged. |
| Selectors | x 232–286, y 32–237 | One `ls_hv06` / `pg_n06` pair per row (indices 0–2) and per column (0–2), stacked at 35 µm pitch above the matrix. |
| Dedicated pad sites | y −360 → −10, x 0–416 | Four bare pads (Metal5, 60 µm opening, label) at the template footprint, one per 104 × 350 µm ring position, unconnected. |

The composed stream is verified after every run by reading it back with
KLayout: every placed cell lies inside the core, no two overlap, the macro and
the nine sites sit where the table says, and the extent is 416 × 642 µm
(`verification` in the pad table).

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
digital route's optimization corner, `ss_125C_1v62`. The digital footprint is
the measured N = 3 route; PR #599 budgeted the N = 32 macro (234 µm) at every
N and took no credit for a smaller route.

| | Core (µm²) | Per dedicated pad (µm²) | Total (mm²) | PR #599, N = 32 macro (mm²) |
|---|---:|---:|---:|---:|
| Full ring pitch, 104 × 350 | 80,652 (286 × 282) | 36,400 | **0.226252** | 0.239232 |
| LEF cell footprint, 75 × 350 | 80,652 | 26,250 | **0.185652** | 0.198632 |

Both are inside the 0.25 mm² budget. The 12,980 µm² difference from PR #599 is
the smaller digital macro; nothing else in the placement model changed, and the
same model reproduces PR #599's 308 × 304 µm core when fed the N = 32 footprint
(`tests/test_demo_top.py`).

## Not claimed

- No routing, no pad cell, clamp or ESD structure; the dedicated sites are bare
  pads at the template footprint.
- The program and read legs are an allowance, not a layout.
- No chip-level DRC or LVS of this top (follow-up issue), and no antenna or
  density check.
- Programming yield, read margin, and the electrical behavior of anything
  placed here. The digital macro's own timing at every corner is in
  `REPORT_N3.md`, including the `ss_125C_1v62` setup failure recorded there.
