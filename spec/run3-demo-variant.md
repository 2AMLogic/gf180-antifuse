# Proposed Run 3 floorplan revision — four SPI-addressed antifuses

**Status** — Proposed for operator ratification, 2026-11-29. This revision is
ratified only on human merge approval after the two independent key reviews.
The operator selected the minimum demo as the Run 3 placement target. This
record proposes its size and interface. The earlier 36-cell direct-pad
floorplan is the historical comparison. Slot or host space is still open
under #203. [Operator ruling on #595](https://github.com/2AMLogic/gf180-antifuse/issues/595#issuecomment-7260832405)

**Request a 2 × 2 Region I array, four bits.** It is the smallest grid the SPI
RTL supports and exercises both address dimensions. Allow **308 × 304 µm of
core** and **four dedicated pad sites**, totaling **0.239232 mm²** if the
host supplies the six digital connections and the power pads below. With
the same budget and packing assumptions, **4 × 4 (16 bits)** fits. A
standalone die fitting 0.25 mm² carries **zero bits** under the published
slot rule. The physical submission outline would be at least **1,936 ×
2,531 µm (4.900016 mm²)**. [Sizing report](run3-demo-sizing.json)

## What the four cells measure

Use Candidate 1 (`cap_nmos_03v3` and `nfet_06v0`), with access width held
at `Amin`. Put `Gmin` on the two diagonal sites and `G2x` on the other two.
Each capacitor geometry has two instances so a programmed cell can be
compared with an intact cell at the same geometry.

Read the starting state over SPI. Write `ADDR_ROW`, `ADDR_COL` and
`PULSE_WIDTH`, arm via `CTRL`, then commit a separate `FIRE` frame.
After `PROG_DONE`, issue `READ_STROBE`, wait for `READ_VALID` and read
`RDATA[0]` on MISO. Repeat the read at the intact address. The intended
observation is a change on the selected cell while the control retains its
initial reading. A completed pulse alone only demonstrates the sequencer.
[Architecture §5 and amendment A1](architecture.md#5-spi-slave-register-map) ·
[SPI implementation, including supported N](spi-register-implementation-decision.md)

The budget covers one Region I shifter and pass gate per selected row or
column line, one program switch with ballast, and one interlocked read leg
feeding `sense_in`. The sizing reference is the integrated slice with VPP
switched onto BL, the plate return at VSS, and an external clamp bias and
sense reference. A viable programming voltage/compliance window and sense
threshold still need demonstration. In particular the C1 bias study found
access-device overstress at the assumed breakdown voltage, including
residual post-breakdown stress in the proposed plate-driven scheme. A
change to that scheme needs a new switch, isolation and area check. This
revision establishes no programming yield, read margin or retention result.
[Integrated slice](../sim/integrated-transition/README.md) ·
[Program bias study](program-bias-scheme-proposed-decision.md) · [Analog legs](leg-design-record.md)

| Coverage | Earlier quarter-slot proposal | Minimum demo |
| --- | --- | --- |
| C1 / Region I | 16 direct-pad cells, four at each geometry × access combination | 4 addressed cells. Keep capacitor W/L variation, drop the `Amin` vs `A2x` split. |
| C2 / Region II | 10 thick-oxide NMOS, asymmetric-access cells | 0. Lose thick vs thin oxide, 10 V vs 6 V access class, and C2 geometry samples. |
| C3 / Region III | 10 thin-oxide PMOS cells | 0. Lose the polarity comparison, C3 geometry samples and independent n-well bias. |
| Program conditions | Per-instance voltage ramp, four or five replicates per measurement group | One selected operating condition and an intact control per geometry. Bench VPP and SPI pulse width remain adjustable. Voltage/width sweeps and per-condition distributions are cut. |
| Observation and HV | 36 private HV plates, group BL/WL and direct analog probing. The retained GDS places 31 of 36 cells. | One dedicated VPP program terminal. SPI address selection and sense readback replace individual plate access and direct resistance extraction. |

The separate 32 × 32 characterization array has 352/352/320 cells in
Regions I/II/III. The four-bit request changes the wafer.space attempt
only. [Direct-pad floorplan](run3-test-chip-floorplan.md) ·
[Retained assembly](../layout/run3_top/README.md) · [Region map](split-axis-plan.md#region-map)

## Pad allocation and shuttle floor

Use the standard quarter-slot frame as the host reference. Of its 56 physical
pads, the demo uses **18** under this proposal. The host must provide
exclusive SPI access during the measurement, a free-running clock and reset,
and compatible logic power and return.

| Physical sites used | Count | Proposed connection and budget |
| --- | ---: | --- |
| Host signal pads | 6 | Five inputs (SCLK, CS_N, MOSI, sequencer `clk`, `rst_n`) and one bidirectional site for MISO with its output enable. Reuse the host pads in test mode. |
| Host power pads | 8 | Standard frame's four DVDD and four DVSS pads. VDDL and the low-voltage analog supply share compatible host power. The plate and substrate returns reach VSS. |
| Dedicated bias pads | 3 | VDDH_I for the Region I shifters, VCLAMP and IREF for the read leg. Keep VDDH_I independent of VPP. Its pad must tolerate the bias relative to host DVDD. |
| Dedicated program pad | 1 | VPP from the bench. Reserve a bare, isolated bond site. Permission to bypass a standard I/O clamp and the electrical rating remain open. |

Sharing is a condition of the placement request. Without it, charging ten
signal/bias/program sites at 104 × 350 µm already takes 0.364 mm² before
power or core. An additional private CS site alone would cost 0.036400 mm²
and exhaust the four-bit request's 0.010768 mm² headroom. The host also owns
the corners, seal, existing frame infrastructure and routes to the block.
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

Run from the repo root with Python 3 and `klt stats` (measured with
`0.9.2.dev111+g978f7464fae1`). The script reads the committed GDS,
routed area report and reference frame offline.

```sh
python3 -I scripts/size_demo_variant.py | diff -u spec/run3-demo-sizing.json -
python3 -I -m unittest discover -s tests -p 'test_size_demo_variant.py'
```

| Square array | Core estimate (µm) | Core (µm²) | Four pad sites (µm²) | Charged area (mm²) |
| --- | ---: | ---: | ---: | ---: |
| 2 × 2 target | 308 × 304 | 93,632 | 145,600 | 0.239232 |
| 4 × 4 largest fit in this model | 308 × 331 | 101,948 | 145,600 | 0.247548 |
| 5 × 5 first over budget | 319 × 410 | 130,790 | 145,600 | 0.276390 |

- **Measured core inputs.** The C1 `Amin` GDS bboxes are 8.36 × 4.88 µm
  (`Gmin`) and 8.36 × 5.88 µm (`G2x`). Use the routed Region I pitch of
  12 × 9 µm per bit. The shifter measures 41.78 × 23.59 µm and the pass
  gate 6.96 × 29.84 µm. The N=32 SPI and decoder GDS measures 233.095 µm
  square. Budget its full 54,333.3 µm² die at every N. Its internal core
  occupies 44,211.3 µm². The proposed implementation sets the RTL parameter
  to N=2 so addresses outside the four sites are rejected. The estimate
  takes no area credit for a smaller digital route. For example, `klt stats --format json
  layout/cell_candidate1/cell_candidate1.gds` gives the first bbox.
  [Region I pitch](../layout/array_region_i/README.md) · [Routed digital report](../rtl/characterization/REPORT.md)
- **Measured pad inputs.** The quarter-slot CoB mask has 60 µm square openings
  at 104 µm pitch on the horizontal edges and 102 µm on the vertical edges
  (layer 37/0). Charge the larger pitch times the 350 µm depth of the 75 µm
  wide GF180 analog pad LEF to each of the four dedicated sites, including
  VPP. The prior assembly's 80 µm metal pad and 85 µm private-plate pitch
  describe that layout. The CoB option additionally checks the public mask.
  [Quarter-slot mask](https://github.com/wafer-space/gf180mcu-precheck/blob/493be696a6573dc3ff0431f2c5eca061cdbe3733/assets/golden_masks/mask_0p5x0p5.gds) ·
  [CoB check](https://github.com/wafer-space/gf180mcu-precheck/blob/493be696a6573dc3ff0431f2c5eca061cdbe3733/precheck.py#L594-L598) ·
  [5LM pad LEF at the design PDK pin](https://github.com/fossi-foundation/globalfoundries-pdk-libs-gf180mcu_fd_io/blob/40cdef6d74ec5c9b7d596c147df94c98366afc5b/cells/asig_5p0/gf180mcu_fd_io__asig_5p0_5lm.lef#L15-L20)
- **Estimated placement.** Round each macro dimension up to whole µm. Stack
  the digital macro and a 200 × 50 µm allowance for both analog legs,
  interlock and local interface on the left. On the right, stack one
  shifter/pass-gate pair per row and column above the pitched cell matrix.
  Allow 5 µm for local spacing, buses and the core border, and 10 µm between
  groups. Count the bounding rectangle once, then add the four pad sites at
  their ring positions. The footprint is conditional on routing, pad
  isolation and the unrouted leg allowance. Physical integration and
  electrical verification are pending. [Calculation](../scripts/size_demo_variant.py) ·
  [Generated report](run3-demo-sizing.json)
