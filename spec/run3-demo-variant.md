# Proposed Run 3 floorplan revision — nine SPI-addressed antifuses (3 × 3)

**Status** — Proposed for operator ratification, 2026-11-29. This revision is
ratified only on human merge approval after the two independent key reviews.
The operator selected the small-area SPI demo as the Run 3 placement target
(#595) and ruled on PR #599 (`r21-ws10`) to target a **3 × 3 array, nine
bits**, after reviewing 2 × 2, 3 × 3 and 4 × 4. The earlier 36-cell
direct-pad quarter-slot floorplan (itself proposed, never ratified) stays on
tree as the historical comparison. Holding access width at `Amin` is a
chip-level scope cut for this demo. The ratified 32 × 32 characterization
plan retains both access widths.
This block is a pre-silicon device-physics characterization and addressing test
vehicle, not a qualified commercial OTP macro. Slot or host space remains open
under #203.
[Operator ruling on #595](https://github.com/2AMLogic/gf180-antifuse/issues/595#issuecomment-7260832405) ·
[Operator ruling on PR #599](https://github.com/2AMLogic/gf180-antifuse/pull/599#issuecomment-7262266503)

**Revision 2026-12-02 (#634).** The operator returned this proposal for
engineering corrections. Layout proceeds against the proposed nine-bit target.
The sizing script measures the routed legs at **143.92 × 68.80 µm** from
their GDS and records the stream's SHA-256. Replacing the old 200 × 50 µm
allowance adds 19 µm to the compact model's core height at N = 3.
[Operator ruling](https://github.com/2AMLogic/gf180-antifuse/pull/599#issuecomment-7354805195) ·
[Legs footprint](../layout/demo_legs/footprint.json)

**Host request for the placed BL-driven baseline.** The nine-site core measures
**486 × 521 µm (253,206 µm²)** with the routed post-A2 N=3 digital macro
(`rtl/pnr/n3/a2`, 274.28 µm square), the routed
legs and the 190.71 × 510.44 µm array with its selectors. The top places
these blocks and reserves four pad sites. Chip-level routing and signoff are open.
Issue #595 supplied **about 0.25 mm²** as a starting figure for comparing
design content on a shared host. The host allocation, charging convention
and permission to share pins remain open under #203.
[Placed core and pad charges](../layout/demo_top/pad_table.json) ·
[Sizing request](https://github.com/2AMLogic/gf180-antifuse/issues/595) ·
[Slot and host dependency](https://github.com/2AMLogic/gf180-antifuse/issues/203)

| Basis for four dedicated pads | Pad charge | Host area for placed baseline | Excess over comparison budget |
| --- | ---: | ---: | ---: |
| Full ring pitch (104 × 350 µm/site) | 145,600 µm² | **0.398806 mm²** | 148,806 µm² |
| LEF cell footprint (75 × 350 µm/site) | 105,000 µm² | **0.358206 mm²** | 108,206 µm² |

Full pitch reserves the bond position. LEF charging assumes the host absorbs
the 29 µm inter-pad spacing. Both cases assume six shared digital connections,
eight host power pads and shared WL bias. **Defer the area commitment for a
working program/read path.** The pre-1 nm extracted BL-driven baseline failed
to program at 6 V. At an assumed 8 V, the compact PL-driven estimate with four
full-pitch pads is 0.303604 mm² using the routed post-A2 N=32 digital macro and
0.292656 mm² using the placed post-A2 N=3 macro. Both are over the comparison
figure, by 53,604 and 42,656 µm², before omitted circuitry and routing. A
[denser N=3 trial](#denser-n3-floorplan-trial-1019), not placed in the demo,
models 0.240681 mm² with four full-pitch pads. A commitment requires a verified operating
point and a costed placement for that design.
[Routed program and read results](../sim/demo-legs-post-layout/records/20261201-050946-de604aa.md)

**Why nine sites.** A 2 × 2 array exercises row and column selection. With one
intact control per geometry it leaves just one programming attempt in each
group. The operator-selected 3 × 3 checkerboard is the smallest square that
retains both controls and multiple attempts per geometry (four and three).
The fixed standalone die is 1,936 × 2,531 µm (4.900016 mm²) at any of these
bit counts, so zero standalone bits fit the comparison budget. The sibling
eFuse proposal likewise uses the fixed slot and chooses 2 × 2 to exercise both
selects. The antifuse experiment also needs within-geometry replication.
[eFuse decision 0009](https://github.com/2AMLogic/gf180-efuse-otp/blob/62a27318a97ae7f92f0176b8448486d22d8e2395/spec/decisions/0009-minimum-demo-size.md)

**Compact repacking estimate.** The sweep assumes a 54 × 242 µm selector and
matrix column at N=3 and uses the routed post-A2 N=32 digital footprint
(`rtl/pnr/a2`, 288.79 µm square). Under those assumptions 2 × 2 through 4 × 4
share a 363 × 378 µm core, or 0.282814 mm² at full pitch and 0.242214 mm² at
LEF footprint. No modelled square is within 0.25 mm² at full-pitch charging;
the smallest is 32,814 µm² over. With LEF charging the largest within 0.25 mm²
is 4 × 4, and 5 × 5 is the first over (0.258340 mm², rising to 0.293754 mm²
at 6 × 6). At N=5 the 400 µm selector column first exceeds the 368 µm
digital-plus-legs column. The two pad conventions differ by 40,600 µm².
The 3 × 3 is the only candidate with a committed placement.
[Sizing report](run3-demo-sizing.json)

## What the nine cells measure

Use Candidate 1 (`cap_nmos_03v3` `1.0 × 0.28 µm` for `Gmin`, `2.0 × 0.28 µm`
for `G2x`, paired with `nfet_06v0`), holding access width at `Amin`
(0.42 × 0.70 µm drawn, 0.30 × 0.70 µm in the historical schematic).
Assign capacitor geometry in a checkerboard across
`(row, col) ∈ {0, 1, 2}²` to decouple geometry from linear die gradients:

- **`Gmin` (`cell_candidate1`, 5 sites)** at even `row + col`: `(0,0)`,
  `(0,2)`, `(1,1)`, `(2,0)`, `(2,2)`. Keep **at least 1 intact unprogrammed
  control** and up to **4 programmed replicates**.
- **`G2x` (`cell_candidate1_Amin_G2x`, 4 sites)** at odd `row + col`:
  `(0,1)`, `(1,0)`, `(1,2)`, `(2,1)`. Keep **at least 1 intact unprogrammed
  control** and up to **3 programmed replicates**.

Every row and every column addresses both `Gmin` and `G2x`. The groups share
a centroid, but corners and edge midpoints sample different radial positions.
The seven available programming sites support a functional demo with matched
controls. Per-geometry yield curves require more replicates.
[Drawn and simulated geometries](../layout/array_3x3/README.md)

Dropping the `Amin`
vs `A2x` access-width split is a replication choice, not a cell-footprint
saving: the committed `A2x` leaves (`cell_candidate1_A2x_Gmin` `8.44 ×
4.96 µm`, `cell_candidate1_A2x_G2x` `8.44 × 5.96 µm`) have the exact outer GDS
bboxes of `Amin` and fit the same `12 × 9 µm` Region I pitch, whereas dividing
9 sites across four `{Amin, A2x} × {Gmin, G2x}` groups with one intact control
each (`4` controls) would leave only `5` programmable sites (`1–2` per group)
and forfeit within-geometry replication.
[Capacitor split levels](capacitor-geometry-decision.md) ·
[Checkerboard rationale](split-axis-plan.md#region-layout-contiguous-candidate-bands-interleaved-sub-axes)

Read the initial state over SPI (`1` bit on `RDATA[0]` per handshake). Write
`ADDR_ROW`, `ADDR_COL` (`0..2`; `3..255` rejected with `PROTOCOL_ERROR`) and
`PULSE_WIDTH`, arm via `CTRL` (`0x01`), then commit a separate `FIRE` (`0xF8`)
frame. After `PROG_DONE`, issue `READ_STROBE` (`CTRL = 0x04`), wait for
`READ_VALID` and read `RDATA[0]` on MISO, then re-read the matched intact
controls. In the characterized N=32 digital macro (pre-#639, pre-A2), `clk` passed all 21
port-level checks across all 15 PVT corners at `T_clk = 50 ns` (`20 MHz`;
worst-case STA `Fmax = 20.26 MHz` at `ss_125C_1v62`, `65.81 MHz` at
`ss_125C_3v00`), bounding SPI mode 0 `SCLK` (`f_clk >= 8 × f_SCLK`) to
`≤ 2.5 MHz` at `20 MHz` `clk` (`ARM_TIMEOUT = 4096` `clk` cycles covers one
16-edge frame down to `f_SCLK >= f_clk / 200`). On that macro `PULSE_WIDTH` counts `1..255`
`clk` cycles (`50 ns` to `12.75 µs` at `20 MHz`, reset `0x01`, `0x00`
rejected), and `READ_STROBE` holds `read_en` for `READ_SETTLE = 8` `clk`
cycles (`400 ns` at `20 MHz`) before sampling synchronized `sense_in`. The
routed pre-A2 N=3 macro (`rtl/pnr/n3`, which this top no longer places) meets
50 ns on constrained paths at all 15 STA corners
(tightest setup slack +3.304 ns at `ss_125C_1v62`). Its nominal SDF run
passed 21/21 port-level cases. The placed post-A2 N=3 route
(`rtl/pnr/n3/a2`) meets 50 ns on constrained paths at all 15 corners of its own
SPEF-annotated, ideal-clock STA (`rtl/sta/n3/a2`): tightest setup slack
+2.430 ns at `ss_125C_1v62` (`Fmax = 21.02 MHz`), tightest hold slack +0.338 ns
at `ff_n40C_5v50`, with five first-stage synchronizer endpoints unconstrained.
It has no propagated-clock STA and no gate-level simulation
([`rtl/README.md`](../rtl/README.md#post-route-sta-of-the-post-a2-n--3-route)).
Both pre-A2 routes use ideal-clock STA with four
unconstrained first-stage synchronizer endpoints and partial SDF annotation
with omitted IOPATH arcs and incomplete timing checks. The pulse width and
read strobe are experiment controls. End-to-end program time and end-to-end
SPI read time each remain unmeasured. The pulse recipe, silicon read margin,
programming yield and retention remain open.
[Architecture §5 and amendment A1](architecture.md#5-spi-slave-register-map) ·
[SPI implementation](spi-register-implementation-decision.md) ·
[N=32 characterization](../rtl/characterization/REPORT.md) ·
[N=3 characterization](../rtl/characterization/REPORT_N3.md)

### Program-path overstress and open budget impact

The baseline sizing model counts the committed Region I components: three row
and three column `ls_hv06` / `pg_n06` selector pairs, one `program_leg`
(`pfet_06v0` high-side switch, VPP-referenced cross-coupled `pfet_06v0` shifter
and `2 × 7.5 µm` `ppolyf_u_2k_6p0` ballast) and one interlocked `read_leg`
feeding `sense_in`. The **BL-driven** slice switches `VPP` onto `BL` and
returns `PL` to `VSS`. On the pre-1 nm extraction (`91e923af…`), seven
decks covered 45 PVT corners each at `VPP = 6.0 V` and assumed `V_bd = 8.0 V`.

- With `VDDH_I = VDD` (3.3 V nominal), the NMOS pass gates deliver only
  **1.85–2.95 V** to the selected bit line. Raising `VDDH_I` to `VDD + VPP`
  delivers the pulse, but every selected-row access device sees up to
  **9.63 V gate-to-body** against its 6 V rating. Selected-cell junctions
  reach 6.87 V (`cj`) and 6.93 V (`bj`), and the two neighbours reach
  7.39–7.47 V gate-to-channel. These delivery and rating failures are
  independent of the breakdown model. The NMOS source follower needs a
  gate above the selected BL by its body-biased threshold to deliver 6 V.
- At the assumed 8 V reference breakdown voltage, neither tested drive
  latched the median-quantile breakdown element. Its transition depends on
  accumulated damage during the pulse. Silicon breakdown and safe stress at
  6 V remain unknown. Peak selected current (5.46 µA) is charging current. Post-breakdown
  current compliance is unverified.
- Same-row neighbour capacitor stress stays at or below 2.34 V for `Gmin`
  and 2.32 V for `G2x`, with BL-to-CN below 0.25 V. This bounds disturb for
  the tested BL-driven pulse. Each program deck also flags 42 of 90 leg
  terminal pairs above their device limits. The deck's `pass` status
  excludes these terminal-rating checks.

The separate DC operating-point read bench at site (1,1) returned `RDATA = 0`
for the intact cell and `RDATA = 1` for both prescribed filaments (10 kΩ and
100 kΩ) at all 45 PVT corners. The 400 ns at 20 MHz is the RTL read-strobe
duration. Verifying sampled readback requires a transient showing that the
analog sense output settles before the synchronizer captures it. End-to-end
SPI readback of a state produced by programming remains open.
[Read bench](../sim/demo-legs-post-layout/benches.py) ·
[Extracted 3 × 3 record](../sim/demo-legs-post-layout/records/20261201-050946-de604aa.md#read)

The separate Region I Monte Carlo campaign used an assumed 8 V reference
at 1 µs. At minimum access width its simulated success fraction rose from
1.0% at 7.68 V to 51.3% at 8.00 V and 100% at 8.32 V. All three pulse
voltages exceed the 6 V device tier. The campaign supplies no 6 V yield
point. For a fresh cell (initial damage `D₀ = 0`), the constant-field
model gives a median time to breakdown of 31 s at 6 V across the oxide.
The shortest calculated time to initiation is 3.96 ms at the model's
quantile floor (`ubd = 10⁻⁶`). The smallest recorded Monte Carlo draw was
0.0008. Under these assumptions, a fresh cell held at or below 6 V across
the oxide reaches neither initiation nor latch within the pre-A2 12.75 µs
or the A2 maximum single pulse, 3.27675 ms at 20 MHz (bench plan §12). The
3.40782 ms figure at the provisional 52 ns ideal-clock estimate is for the
post-A2 **N=32** route (time-to-breakdown decision §7.4), not for this
demo. The demo's own post-A2 route closes the 50 ns (20 MHz) period under
ideal-clock STA, so the 3.27675 ms figure is its maximum under that estimate;
its propagated-clock timing is not run. For a 1.8 V-class domain, 53 ns is a
planning assumption, not a derived minimum (time-to-breakdown decision
§7.4). At the same field and quantile, a
partly damaged cell has `(1 − D₀)` times the fresh-cell time left to
initiation. At the quantile floor with `D₀ = 0.5`,
that is about 1.98 ms, within A2's pulse range.
[Region I yield record](../sim/programming-yield/records/20261013-200244-7932822.md) ·
[Breakdown model](../design/breakdown/af_breakdown.spice) ·
[Model parameters](../design/breakdown/breakdown_params.spice)

The historical single-cell benches below used a 1 × 1 µm capacitor, an
ideal 16 kΩ ballast and `open_pdks c6d73a35`. The demo uses a 0.28 µm
capacitor length, a physical ballast estimated at 7.84 kΩ typical and
design pin `f6eeac7d`.

1. **BL-driven single-cell bench.** Driving WL at `3.3 V + VPP(t)`
   overstressed **5 of 6** access-device terminal pairs at `1.0× V_bd` in
   the median-quantile bench (`wc` 9.41 V, `wb` 7.35 V, `cj` and `bj`
   8.00 V each, `gb` 11.30 V). The low-quantile `wb` peak was 7.41 V.
   [BL-driven record](../sim/program-bias-scheme/records/20261015-081141-ece0130.md)
2. **PL-driven single-cell bench.** Applying `VPP` through the ideal ballast
   to `PL` with `BL = 0 V` and static `WL = 3.3 V` eliminated all
   pre-breakdown overstress (`0` pairs `> 6 V` before breakdown) and all
   gate-pair overstress at `1.0× V_bd` (`wc`, `wb`, `gb ≤ 3.31 V`). It left **2
   post-breakdown pairs (`bc`, `cj` at `6.44 V` at `1.0× V_bd`, `7.31 V` at
   `1.1× V_bd`) above `6.0 V`** in the median-quantile case. In the
   low-quantile case both already exceed 6 V at `0.95×` and reach 7.47 V
   at `1.1×`. Reducing the ballast raises post-breakdown current and `CN`
   for a given cell. The wider drawn access device tends to pull `CN` down.
   The historical voltages therefore cannot bound stress in a redesigned demo.
   [PL-driven record](../sim/program-bias-scheme/records/20261015-100043-ff07fee.md)
3. **Components counted for a possible PL-driven path at 8 V**

   - *Row `PL` driver stage.* Moving the single `program_leg` from `BLG` to
     `PLG` at `V_bd = 8.0 V` requires a shared-switch redesign. The `program_leg`
     high-side switch `XMSW` (`pfet_06v0`) has its source at `VPP` and its gate
     on the VPP-referenced shifter output `PG`, which is pulled toward `VSS`
     while programming. That puts about `8 V` across gate-source of a `6 V`
     device, and `spec/leg-design-record.md` limits the leg to the `6 V` tier.
     Moving the leg to `PLG` leaves this connection intact. Its replacement or
     protection (a 10 V-tier switch with a matching shifter, or cascode
     protection) has an unknown footprint. Each of the three `pg_n06` NMOS row
     selectors ties its bulk to VSS. With `PLG_I` at 8 V, the high diffusion
     is already 8 V above bulk, exceeding the study's 6 V diffusion-to-bulk
     limit. To pass 8 V to the selected plate, the gate must exceed the plate
     voltage by the body-biased threshold. That boost also takes gate-to-bulk
     above 6 V. Gate-to-source voltage depends on the source potential during
     the pulse. Turning a selector off isolates its plate. Each deselected
     plate needs a separate pull-down to hold it at 0 V. The estimate allows
     one active high-side/low-side driver per row using a 10 V-tier
     `ls_hv10` footprint.
     [Row selector connections](../layout/array_3x3/reference.spice)
   - *Unselected-column disturb.* The two neighbors on the pulsed row see
     both asserted WL and pulsed PL. Their capacitor stress is
     `|PL − CN|`. Each neighbor's CN depends on its BL bias, the access
     NMOS threshold and body effect, leakage and pulse timing. The 45
     historical `plu_st` cases held WL and BL at 0 V on a single cell.
     The area estimate reserves one inhibit switch per column. Using
     `VDDH_I` for inhibit would also couple the BL precharge level to the
     selected WL drive. The routed BL-driven result above used floating
     neighbouring BLs. The proposed PL-driven inhibit still needs its own
     row transient with WL asserted, selected BL grounded and the other
     BLs inhibited, covering both capacitor geometries and access stresses.
   - *Post-breakdown compliance lever (`R_ballast` / `A2x` / `GATE_BIAS`):*
     At 8 V the leg's assumed 1 V compliance drop and 1 mA current limit
     require at least 7.0 kΩ across PVT. The **hand-calculated** minimum
     for the present ballast is 5.476 kΩ at ff/125 °C, implying 1.28 mA.
     Only the typical value has a netlist cross-check. Verify the lengthened
     ballast across PVT and measure post-breakdown current in the PL transient. Lengthening `ppolyf_u_2k_6p0` (`rb_l > 7.5 µm`, field-oxide rating OI-5
     still open) adds tens of `µm²` to the laid-out legs block. The 144 µm-wide
     block can widen by 145 µm under the N=32 macro or 131 µm under the N=3
     macro before core width grows. Any height increase adds to the left column
     one for one. Substituting `A2x`
     (`wacc = 0.60 µm`) adds **`0 µm²`** to the matrix. If
     `GATE_BIAS` (supply inventory row 9) needs independent bench control,
     include a fifth dedicated pad and a separate WL bias path. The table
     below costs the pad. The bias circuitry remains to be sized.

**Compact PL-driven area estimates.** At the assumed `V_bd = 8.0 V`, each
of the three rows takes an `ls_hv10`-footprint driver (62 × 27 µm) beside its
`ls_hv06`. Each column takes a `pg_n10`-sized inhibit switch (9 × 24 µm).
Holding the legs, 109 µm-wide right column and spacing fixed, the 288.79 µm
square post-A2 N=32 digital macro gives a **418 × 378 µm** core (158,004 µm²).
The placed 274.28 µm square post-A2 N=3 macro gives **404 × 364 µm**
(147,056 µm²).
Four dedicated pads assume shared WL bias. A fifth pad provides separate
`GATE_BIAS`. The table includes the core and gives the margin against 0.25 mm².
[Sizing model](../scripts/size_demo_variant.py) · [Sizing report](run3-demo-sizing.json)

| Routed digital macro | Route measured | Dedicated pads | Full ring pitch (104 × 350 µm/site) | LEF cell footprint (75 × 350 µm/site) |
| --- | --- | ---: | ---: | ---: |
| N=32 | post-A2 | 4 | 0.303604 mm² (53,604 µm² over) | 0.263004 mm² (13,004 µm² over) |
| N=3 | post-A2 | 4 | 0.292656 mm² (42,656 µm² over) | 0.252056 mm² (2,056 µm² over) |
| N=32 | post-A2 | 5 | 0.340004 mm² (90,004 µm² over) | 0.289254 mm² (39,254 µm² over) |
| N=3 | post-A2 | 5 | 0.329056 mm² (79,056 µm² over) | 0.278306 mm² (28,306 µm² over) |

Both macros are post-A2 routes at a 35 % utilization target. On these
footprints the N=32 core is 10,948 µm² larger. The two routes are not at equal
timing closure, so do not read that difference as purely an effect of N. The
N=3 request sets a 6 ns setup-repair margin (`setup_margin_ns`) and the N=32
request sets none. At 50 ns the N=32 route misses setup at `ss_125C_1v62` by
1.798 ns (7 violations), while the N=3 route has no setup violations at any of
its 15 STA corners. The margin did not set either outline: in both reports the
die is fixed at the floorplan stage, before setup repair. No
committed post-A2 N=32 route closes 50 ns at every corner, so the area of one
is not known.
[N=32 request](../rtl/pnr/a2/antifuse_digital_top.pnr.json) ·
[N=3 request](../rtl/pnr/n3/a2/antifuse_digital_top.pnr.json) ·
[N=32 STA](../rtl/sta/a2/antifuse_digital_top.sta.report.json) ·
[N=3 STA](../rtl/sta/n3/a2/antifuse_digital_top.sta.report.json)

At the placed route's density, no N=3 row is within
0.25 mm² under either pad convention, and neither is any N=32 row. At the
placed route's floorplan, no
headroom remains for ballast changes, the shared high-side switch and shifter
redesign, independent bias circuitry if needed, or detailed routing. Both macro
estimates assume selector repacking, the present legs footprint and each
route's own P&R floorplan density. The N=3 macro is placed at 42.253 %
utilization (`rtl/pnr/n3/a2`, 35 % target), and the compact core's width and
height each follow its side µm for µm. The
[denser trial](#denser-n3-floorplan-trial-1019) below changes three of the four
N=3 results; the four-pad LEF row is only 2,056 µm² over as placed. Holding the route's
26,891 µm² cell area and its 11 µm die margin per side, the sizing model puts
each N=3 row within 0.25 mm² only as follows:

| N=3 case | Largest macro side within 0.25 mm² | P&R utilization needed |
| --- | ---: | ---: |
| 4 pads, LEF cell footprint | 272 µm | 43.0 % |
| 4 pads, full ring pitch | 214 µm | 72.9 % |
| 5 pads, LEF cell footprint | 236 µm | 58.7 % |
| 5 pads, full ring pitch | 150 µm | above 100 % (not reachable at this cell area) |

This table is model arithmetic; the routed densities are in the trial below.
Final area,
disturb margin and electrical compliance at 8 V remain open.
[Integrated slice](../sim/integrated-transition/README.md) ·
[Program bias study](program-bias-scheme-proposed-decision.md) ·
[Analog legs](leg-design-record.md)

### Denser N=3 floorplan trial (#1019)

The same nine-bit post-A2 netlist (`rtl/synth/n3/a2`) was placed and routed at
higher utilization targets. The only request changes from the baseline
(`rtl/pnr/n3/a2`: 35 % target, placement density 0.6, the default) are the two
settings in the table. Core margin (10 µm), 50 ns clock, 6 ns setup-repair
margin, power grid, tap pitch and seed are unchanged. All four runs used
OpenROAD `26Q3-1510-g6cb3f2b704`, klayout-tools `e2e4ae09` and `gf180mcuD`
`open_pdks f6eeac7d`. The committed baseline route used OpenROAD
`26Q4-1310-g98c6045c72`, so its request was re-run (`a2_u35`): same die, with
42.470 % final utilization against 42.253 % and 3.919 ns against 4.925 ns of
P&R setup slack. Every run reached the `route` stage.

`rtl/pnr/n3/run_density_trials.sh` records the commands. They were run by
hand, and the script has not been executed end to end.

| Run (`rtl/pnr/n3/`) | Target / placement density | Die side (µm) | Die area (µm²) | Final utilization | P&R setup / hold slack (ns) | Route DRC / antenna |
| --- | --- | ---: | ---: | ---: | --- | --- |
| `a2` (committed baseline) | 35 % / 0.6 | 274.28 | 75,229.5 | 42.253 % | +4.925 / +0.332 | 0 / 0 |
| `a2_u35` (baseline re-run) | 35 % / 0.6 | 274.28 | 75,229.5 | 42.470 % | +3.919 / +0.331 | 0 / 0 |
| `a2_u50` | 50 % / 0.6 | 232.745 | 54,170.2 | 59.222 % | +3.038 / +0.331 | 0 / 0 |
| `a2_u60` | 60 % / 0.75 | 214.21 | 45,885.9 | 69.293 % | +3.163 / +0.335 | 0 / 0 |
| `a2_u70` | 70 % / 0.88 | 199.805 | 39,922.0 | 82.035 % | +1.412 / +0.332 | 0 / 0 |

Each run reports no setup or hold violations over its 15 STA corners. The
table's slacks are the P&R flow's ideal-clock figures on estimated parasitics:
its [corner sweep](https://github.com/2AMLogic/klayout-tools/blob/e2e4ae09267bb916c90ea90efd49b91fcf6fc91f/src/klayout_tools/place_and_route_sta.py#L179-L212)
opens a new timing session, and its
[clock declaration](https://github.com/2AMLogic/klayout-tools/blob/e2e4ae09267bb916c90ea90efd49b91fcf6fc91f/src/klayout_tools/place_and_route_clock.py#L37-L50)
creates the clock without enabling propagation.
The `a2_u70` route, which the area figures below use, also has SPEF-annotated,
ideal-clock STA ([`rtl/sta/n3/a2_u70`](../rtl/sta/n3/a2_u70/antifuse_digital_top.sta.report.json),
`rtl/sta/run_sta.sh --n3 --a2_u70`). It meets setup and hold at all 15 corners
at 50 ns, with all 810 design nets annotated and five first-stage synchronizer
endpoints unconstrained. Tightest setup slack is +1.264 ns at `ss_125C_1v62`
(1.166 ns less than the placed route's +2.430 ns under SPEF, 0.148 ns less
than its own P&R figure); tightest hold slack is +0.336 ns at `ff_n40C_5v50`.
`a2_u50` and `a2_u60` have no SPEF STA. No trial has propagated-clock STA or
gate-level simulation.

The `a2_u70` stream is also clean in `klt drc --deck gf180mcu` and matches in
LVS, power connectivity included
([P&R report](../rtl/pnr/n3/a2_u70/antifuse_digital_top.pnr.report.json) ·
[DRC](../rtl/pnr/n3/a2_u70/antifuse_digital_top.drc.json) ·
[LVS](../rtl/pnr/n3/a2_u70/antifuse_digital_top.lvs.report.json)). The DRC
verdict covers the rules that deck ran, not the full foundry rule set: its
report lists 42 skipped rules, 97 unmodeled rules and seven drawn layers with
no rule (`0/0`, `21/10`, `34/10`, `36/10`, `63/63`, `81/10`, `204/10`). The
other trials keep their request and report only, with no separate DRC or LVS.

With the `a2_u70` GDS bbox as the digital footprint (rounded up to 200 µm), the
compact PL-driven core is **329 × 289 µm (95,081 µm²)**, 51,975 µm² smaller
than with the placed macro. Gaps are against 250,000 µm²:

| Dedicated pads | Pad convention | Total (µm²) | Gap (µm², positive fits) | Result |
| ---: | --- | ---: | ---: | --- |
| 4 | Full ring pitch | 240,681 | +9,319 | fits |
| 4 | LEF footprint | 200,081 | +49,919 | fits |
| 5 | Full ring pitch | 277,081 | −27,081 | **over** |
| 5 | LEF footprint | 226,331 | +23,669 | fits |

The same arithmetic on the other trial dies gives the following gaps, so the
four-pad full-pitch row needs the densest of these runs (`a2_u35` is omitted
because its die, and so its gaps, are the placed macro's):

| Trial die | 4 pads, full pitch | 4 pads, LEF | 5 pads, full pitch | 5 pads, LEF |
| --- | ---: | ---: | ---: | ---: |
| `a2_u50` | −12,164 | +28,436 | −48,564 | +2,186 |
| `a2_u60` | −176 | +40,424 | −36,576 | +14,174 |

These remain **unplaced model estimates**: only the digital macro is routed.
They assume selector repacking and exclude the shared high-side switch and
shifter redesign, ballast changes, independent bias circuitry and detailed
routing (including chip-level routing to the denser macro). The margins above
must also absorb those. The placed BL-driven baseline (`layout/demo_top`,
486 × 521 µm core) still uses the 35 % macro and its totals are unchanged.
[Sizing report](run3-demo-sizing.json) (`N=3 dense trial`)

| Coverage | Earlier quarter-slot proposal | 3 × 3 SPI demo |
| --- | --- | --- |
| C1 / Region I | 16 direct-pad cells, four at each geometry × access combination | 9 addressed cells (`5 Gmin`, `4 G2x`, checkerboard). Keep ≥1 intact control per geometry (`≤4` / `≤3` programmed replicates); hold access width at `Amin`. |
| C2 / Region II | 10 thick-oxide NMOS, asymmetric-access cells | 0. Lose thick vs thin oxide, 10 V vs 6 V access class, and C2 geometry samples. |
| C3 / Region III | 10 thin-oxide PMOS cells | 0. Lose the polarity comparison, C3 geometry samples and independent n-well bias. |
| Program conditions | Per-instance voltage ramp, four or five replicates per measurement group | Up to 4 (`Gmin`) and 3 (`G2x`) programmable sites plus ≥1 intact control per geometry. Bench VPP and SPI `PULSE_WIDTH` remain adjustable; full multi-point sweeps and distributions are cut. |
| Observation and HV | 36 private HV plates, group BL/WL and direct analog probing. The retained GDS places 31 of 36 cells. | One dedicated VPP program terminal. SPI address selection and 1-bit sense readback replace individual plate access and direct resistance extraction. |

The separate 32 × 32 characterization array has 352/352/320 cells in
Regions I/II/III. The nine-bit request changes the wafer.space attempt
only. [Direct-pad floorplan](run3-test-chip-floorplan.md) ·
[Retained assembly](../layout/run3_top/README.md) · [Region map](split-axis-plan.md#region-map)

## Pad allocation and shuttle floor

Use the standard quarter-slot frame as the host reference. Of its 56 physical
pads, the four-pad baseline uses **18**. The host must provide
exclusive SPI access during the measurement, a free-running clock and reset,
and compatible logic power and return.

| Physical sites used | Count | Proposed connection and budget |
| --- | ---: | --- |
| Host signal pads | 6 | Five inputs (SCLK, CS_N, MOSI, sequencer `clk`, `rst_n`) and one bidirectional site for MISO with its output enable. Reuse the host pads in test mode. |
| Host power pads | 8 | Standard frame's four DVDD and four DVSS pads. VDDL and the low-voltage analog supply share compatible host power. The plate and substrate returns reach VSS. |
| Dedicated bias pads | 3 | VDDH_I for the Region I shifters, VCLAMP and IREF for the read leg. The four-pad case assumes the WL compliance bias can follow the shifter supply in both program and read. The pad must tolerate this bias relative to host DVDD. |
| Dedicated program pad | 1 | VPP from the bench. Reserve a bare, isolated bond site. Permission to bypass a standard I/O clamp and the electrical rating remain open. |

The supply inventory distinguishes the shifter high-side rail (row 6) and
the tunable WL compliance bias (row 9, OI-8). Varying `VDDH_I` changes both
row and column select drive in the committed band. Four pads are conditional
on one bias meeting both functions across program and read. If independent
control is needed, budget five pads (19 physical sites with host sharing).
The standard template has only four analog sites. A fifth analog function
needs a host-approved site and a suitable electrical rating.

Without host signal sharing, ten signal/bias/program sites consume 0.364 mm²
at full pitch or 0.262500 mm² at LEF footprint before power or core. For the
BL-driven baseline with five pads (including private CS or `GATE_BIAS`),
the placed 253,206 µm² core plus the pads totals `0.435206 mm²` (185,206 µm² over) at full pitch or
`0.384456 mm²` (134,456 µm² over) at LEF footprint. The host also owns the
corners, seal, existing frame infrastructure and routes to the block.
[Region I shifter connections](../design/netlists/band_i.spice) ·
[Digital ports](../rtl/antifuse_digital_top.v) · [Supply inventory](supply-domains-decision.md) ·
[HV pad dependency](hv-pad-protection-decision.md)

The public precheck at `493be696` (2026-11-26, read 2026-11-29) requires an
exact die bbox from (0,0). Its smallest selector is `0p5x0p5`. Starting
from 3,880 × 5,070 µm, add a 26 µm seal on each edge of the full die, then
subtract one 60 µm saw street and halve each dimension. The result matches
the reference assembly's measured bbox. The slot rule sets the die floor.
[CheckSize dispatch](https://github.com/wafer-space/gf180mcu-precheck/blob/493be696a6573dc3ff0431f2c5eca061cdbe3733/precheck.py#L199-L234) ·
[Dimensions and exact comparison](https://github.com/wafer-space/gf180mcu-precheck/blob/493be696a6573dc3ff0431f2c5eca061cdbe3733/scripts/klayout/check_size.py) ·
[Assembly economy report](../layout/run3_top/economy_report.json)

The template stamped **24 Oct 2026 01:02 UTC** lists a 1,052 × 1,647 µm
core and 48 I/O + 8 power for the standard quarter. The two-side EXACT
option has 14 I/O + 4 power, zero analog sites, and a *larger* 1,966 ×
2,561 µm outline. The public sources give no smaller standalone outline
or terms for sharing a die. [Template](https://mith.ro/gf180mcu-project-template/) ·
[Template dimensions and pad counts](https://mith.ro/gf180mcu-project-template/slots.json)

## Reproduce the area budget

Run from the repo root with Python 3 and `klt`. The script measures the
committed GDS. Its `target` reads the placed baseline from the hashed
demo top pad table. All computed `N = 2..32` candidates appear under
`compact_repacking_estimate`. No modelled square fits within 0.25 mm² at full
pitch, so its `largest_in_budget` is `null` and its `first_over_budget` is the
2 × 2.
`provenance.pdk` records the design's declared `gf180mcuD` variant and
`open_pdks` pin from the simulation harness. When the local models are
available, `provenance.local_pdk` records the variant named by the directory the
resolver actually read (`null` if that name is not `gf180mcu<letter>`) and the
revision it verified from the installation's `SOURCES` file. The `PDK`
setting is not used as evidence of the installed variant.
When the models are unavailable, this field is `null` and GDS sizing still runs.

`--check` compares sizing values, repo-relative paths, declared pins and
SHA-256 input hashes across hosts. It reports whether the local PDK was
verified on this run. A mismatched observed variant or revision fails the
check; a directory whose name does not identify a variant reports the revision
as verified and the variant as unverified. The host stamp from `klt env-provenance emit` and local installation
availability can differ between runs.

The committed report was generated with `klt` 0.9.2 and KLayout 0.30.14:
`uv run --no-project --python 3.12 --with klayout-tools==0.9.2 --with
klayout==0.30.14 python3 scripts/size_demo_variant.py`.

```sh
python3 -I scripts/size_demo_variant.py --check
python3 -I -m unittest discover -s tests -p 'test_size_demo_variant.py'
```

| Compact BL-driven repacking estimate | Core estimate (µm) | Core (µm²) | Four full ring positions (µm²) | Total at full pitch (mm²) | Right-column height fill |
| --- | ---: | ---: | ---: | ---: | ---: |
| 2 × 2 RTL floor (4 bits) | 363 × 378 | 137,214 | 145,600 | 0.282814 | 163 / 368 µm (44.3%) |
| 3 × 3 repacked (9 bits) | 363 × 378 | 137,214 | 145,600 | 0.282814 | 242 / 368 µm (65.8%) |
| 4 × 4 largest fit at LEF footprint (16 bits) | 363 × 378 | 137,214 | 145,600 | 0.282814 | 321 / 368 µm (87.2%) |
| 5 × 5 first over budget at LEF footprint (25 bits) | 374 × 410 | 153,340 | 145,600 | 0.298940 | 400 / 368 µm (108.7%) |

To inspect the repacking assumption, run `klt economy --format json` on each
committed stream. The largest empty region below is the area returned by
`largest_empty_regions[0].area_um2`. Margins are left/right/bottom/top.

| GDS | Utilization | Bbox tightness | Dead margins (µm) | Largest empty region (µm²) |
| --- | ---: | ---: | --- | ---: |
| `layout/array_3x3/array_3x3.gds` | 17.18% | 1.0 | 119.194 / 23.839 / 340.293 / 0 | 47,816.1654 |
| `layout/demo_top/demo_top.gds` | 100% | 1.0 | 0 / 0 / 0 / 0 | none |

The array contains whitespace, but a 54 × 242 µm column offers only
13,068 µm² against 16,727.20 µm² of drawn union area in the existing stream.
Fitting it requires geometry changes. The top measurement includes reservation
geometry and the pad strip (486 × 881 µm extent), so its utilization cannot
establish routing density. [Placement generator](../layout/demo_top/generate_demo_top.py)

- **Measured compact-model inputs.** Both `Amin` and `A2x` Candidate 1 GDS bboxes
  measure 8.44 × 4.96 µm (`Gmin` / `A2x_Gmin`) and 8.44 × 5.96 µm (`G2x` /
  `A2x_G2x`). Use the routed Region I pitch of 12 × 9 µm per bit. The shifter
  measures 41.78 × 23.59 µm and the pass gate 6.96 × 29.84 µm. The post-A2
  N=32 SPI and decoder GDS (`rtl/pnr/a2`) measures 288.79 µm square. The
  BL-driven capacity sweep budgets its full 83,399.7 µm² die at every N
  (internal core 71,502.1 µm²). The
  routed N=3 implementation rejects addresses `3..255` outside the nine sites.
  The PL-driven comparison measures both routed macros. For example,
  `klt stats --format json layout/cell_candidate1/cell_candidate1.gds` gives
  the first bbox.
  [Region I pitch](../layout/array_region_i/README.md) · [Routed digital report](../rtl/pnr/a2/antifuse_digital_top.pnr.report.json)
- **Measured pad inputs.** The quarter-slot CoB mask has 60 µm square openings
  at 104 µm pitch on the horizontal edges and 102 µm on the vertical edges
  (layer 37/0). The 60 µm dimension describes the bond opening. The LEF gives
  the 75 × 350 µm cell footprint. In the sizing report,
  `demo_pads.charged_site_um` and all `charged_area_um2` values use the full
  104 µm ring pitch for a host reservation, including VPP. To reproduce the
  LEF-footprint sensitivity for any square, add four times the area of
  `demo_pads.lef_cell_um` to the candidate's `core_area_um2`. The prior
  assembly's 80 µm metal pad and 85 µm private-plate pitch
  describe that layout. The CoB option additionally checks the public mask.
  [Quarter-slot mask](https://github.com/wafer-space/gf180mcu-precheck/blob/493be696a6573dc3ff0431f2c5eca061cdbe3733/assets/golden_masks/mask_0p5x0p5.gds) ·
  [CoB check](https://github.com/wafer-space/gf180mcu-precheck/blob/493be696a6573dc3ff0431f2c5eca061cdbe3733/precheck.py#L594-L598) ·
  [5LM pad LEF at the design PDK pin](https://github.com/fossi-foundation/globalfoundries-pdk-libs-gf180mcu_fd_io/blob/40cdef6d74ec5c9b7d596c147df94c98366afc5b/cells/asig_5p0/gf180mcu_fd_io__asig_5p0_5lm.lef#L15-L20)
- **Estimated placement.** Round each macro dimension up to whole µm. Stack
  the digital macro and the measured `demo_legs` block on the left. The block
  (`layout/demo_legs/nine_port/demo_legs.gds`, sha256 `aec7ae9d…`) is the
  bounding box of both legs, their interlocks and the Metal4 join between
  them: **143.92 × 68.80 µm, `9,901.696 µm²`**, `56.08 µm` narrower and
  `18.80 µm` taller than the `200 × 50 µm` allowance it replaces; the model
  rounds it to `144 × 69 µm`. Because `144 < 289 µm`
  in the compact model, the block adds `0 µm` to core width and
  `79 µm` (`10 µm` channel + `69 µm` height) to the left column, `19 µm` more
  than the allowance did. The block is counted once, as that one strip: its
  internal routing is inside the `69 µm` and in no other term. The selector
  connections (`layout/demo_analog`, PR #662) are three 0.5 µm Metal5 runs —
  `BLG_I`, `VSS` and the `PLG_I` plate return to `VSS` — that cross the
  `10 µm` channel the model already places between the leg column and the
  array column and continue over the array's own channel region, so they add
  no term. On
  the right, stack one shifter/pass-gate pair per row and column above the
  pitched cell matrix. Allow 5 µm for local spacing, buses and the core border,
  and 10 µm between groups. Count the bounding rectangle once, then add the
  four pad sites at their ring positions. The footprint is conditional on
  routing, pad isolation, the selector-and-matrix placement estimate, and the
  open program-bias disposition above. The as-drawn top exceeds this estimate and
  still needs chip-level routing and signoff. [Calculation](../scripts/size_demo_variant.py) ·
  [Generated report](run3-demo-sizing.json)
