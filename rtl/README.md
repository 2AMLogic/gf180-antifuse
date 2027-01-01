# rtl/

Synthesizable digital sources (Verilog-2001).

| File | What it is |
|---|---|
| [`antifuse_spi_regs.v`](antifuse_spi_regs.v) | SPI slave, register file and program/read sequencer for the register map in `spec/architecture.md` §5. Design-stage choices: [`spec/spi-register-implementation-decision.md`](../spec/spi-register-implementation-decision.md). After amendment A2 also the time-to-breakdown capture: [`spec/time-to-breakdown-decision.md`](../spec/time-to-breakdown-decision.md) §7. |
| [`antifuse_decode.v`](antifuse_decode.v) | Binary index to one-hot select decoder with enable (see [`antifuse_decode`](#antifuse_decode)). |
| [`antifuse_digital_top.v`](antifuse_digital_top.v) | Digital-partition top: `antifuse_spi_regs` plus one `antifuse_decode` per axis (see [`antifuse_digital_top`](#antifuse_digital_top)). |
| [`synth/`](synth/) | Synthesized gate-level netlists and `klt synthesize` reports for `antifuse_spi_regs` and `antifuse_digital_top` (see [Synthesis](#synthesis)). |

Not captured here: anything on the analog side of the abstract outputs below,
and a gate-level simulation of the synthesized netlist (see Synthesis).

## `antifuse_decode`

Global row/column decoder of `spec/architecture.md` §1.1: `sel[i] = en & (idx == i)`.
Purely combinational.

| Name | Dir | Description |
|---|---|---|
| `N` (parameter, default 32) | | Number of select lines, supported 2..256; unsupported values stop simulation at elaboration (`translate_off` block). |
| `idx[clog2(N)-1:0]` | in | Binary index. |
| `en` | in | Low forces every line to 0. |
| `sel[N-1:0]` | out | One-hot select. For `idx >= N` (non-power-of-two `N`) all zeros. |

"Exactly one line hot" holds only for `en = 1` and `idx < N`; every other
input gives all zeros.

## `antifuse_digital_top`

Instantiates `antifuse_spi_regs` and two `antifuse_decode` (row, column).
Parameters `N`, `ARM_TIMEOUT`, `READ_SETTLE`, `PUMP_WAIT_EN` pass through. Ports are those of
`antifuse_spi_regs` (unchanged, including the binary `row_sel`/`col_sel`, plus `pump_en`, `pump_ready`
and `bd_detect`) plus `row_onehot[N-1:0]` and `col_onehot[N-1:0]`.

Decoder enable: `prog_en | read_en`. No row or column line is selected while
idle; during a program pulse or a read leg the addressed row and column lines
are hot. `prog_en` and `read_en` are already mutually exclusive and
`read_en` is held off for the whole armed state (§1.2), so the enable adds no
new interlock path. This choice is the design's, not the spec's: §1.2 fixes
the legs' interlock and §1.3 requires every other pass-gate OFF during an
operation, and the enable is the narrowest term that satisfies both. The
level shifters and pass gates driven by these lines are the analog partition
and are not captured here.

## `antifuse_spi_regs`

### Parameters

| Parameter | Default | Meaning |
|---|---|---|
| `N` | 32 | Grid size, supported 2..256. Address outputs are `clog2(N)` bits. |
| `ARM_TIMEOUT` | 4096 | `PROG_ARM` lifetime in `clk` cycles (>= 1). |
| `READ_SETTLE` | 8 | `read_en` duration in `clk` cycles (3..255). |
| `PUMP_WAIT_EN` | 0 | 0 = external VPP / 32 × 32 die (FIRE asserts `prog_en` immediately); 1 = demo HV pump mode (FIRE is qualified against synchronized `pump_ready` inside `ARM_TIMEOUT`, #639). |

Unsupported values stop simulation at elaboration (`translate_off` block).

### Ports

| Port | Dir | Description |
|---|---|---|
| `clk` | in | Free-running sequencer clock. All state is in this single domain. |
| `rst_n` | in | Active low. Asserts asynchronously (outputs idle immediately), releases synchronously after 2 `clk` edges. |
| `sclk`, `mosi`, `cs_n` | in | SPI mode 0, MSB first. Asynchronous to `clk`; double-flop synchronized. |
| `miso` | out | 0 whenever `miso_oe` is 0. |
| `miso_oe` | out | High while `cs_n` is (synchronized) low; tri-state the pad with it. |
| `row_sel[clog2(N)-1:0]`, `col_sel[...]` | out | Target cell. Always a valid index (< N); reset 0. Frozen while `busy`. |
| `prog_en` | out | Program pulse. The width registers set its maximum duration. An enabled end-on-detect capture can shorten it. Never high with `read_en`. |
| `read_en` | out | Read leg enable, high for exactly `READ_SETTLE` cycles. Never high while `PROG_ARM` is set, `pump_en` is high, or `prog_en` is high. |
| `sense_in` | in | Sensed cell state, 1 = programmed. Asynchronous; double-flop synchronized and sampled on the last `read_en` cycle. |
| `bd_detect` | in | Breakdown detect from the program leg's front end, 1 = detected (A2, #780). Asynchronous; double-flop synchronized and sampled once per `clk` cycle while a captured pulse runs. No block on the die drives it until #783 lands. |
| `busy` | out | `STATUS.BUSY`: pulse, pump startup wait (`PUMP_WAIT_EN=1`), or read settle in progress. |
| `pump_en` | out | HV pump enable, high from accepted `ARM` through pulse completion (clears on pulse end, disarm, timeout, idle-arm error, or reset; #639). |
| `pump_ready` | in | Asynchronous HV pump settled indicator (`PGOOD`); double-flop synchronized. When `PUMP_WAIT_EN=1`, a committed `FIRE` waits with `busy=1`, `prog_en=0` until `pump_ready` rises inside the remaining `ARM_TIMEOUT` window, or aborts at timeout with `PROTOCOL_ERROR=1` and zero `prog_en` cycles. Ignored when `PUMP_WAIT_EN=0`. |

### Host contract: program sequence (amendment A1)

The program strobe is the `FIRE` command, not a `CTRL` bit. A host programs a
cell with separate CS_N-low frames, in this order:

1. write `ADDR_ROW` (`{0x80, row}`), `ADDR_COL` (`{0x81, col}`), and optionally
   `PULSE_WIDTH` (`{0x83, code}`, code 1..255); after A2 also `PULSE_WIDTH_H`
   (`{0x8B, high}`, first when the low byte is 0) and `TTB_CTRL`
   (`{0x86, bits}`), see [Time-to-breakdown capture](#time-to-breakdown-capture-amendment-a2-780);
2. arm: write `CTRL = 0x01` (`{0x82, 0x01}`);
3. fire: write the `FIRE` command (`{0xF8, 0x00}`) within `ARM_TIMEOUT` `clk`
   cycles of step 2's commit. The data byte is ignored; send `0x00`;
4. poll `STATUS` (`{0x04, x}`) until `BUSY` clears and `PROG_DONE` is set.

`CTRL` writes of `0x02`/`0x03` (the pre-A1 strobe bit) are rejected. `FIRE`
while not armed, while `BUSY`, or in a frame of other than 16 edges is
rejected and sets `PROTOCOL_ERROR`. Fault model, claims and evidence:
[`spec/spi-register-implementation-decision.md`](../spec/spi-register-implementation-decision.md)
§ "Amendment A1".

### Clock and reset contract

- `clk` must be free-running and must not be gated while the block is in use;
  pulse length, read settle and arm timeout are `clk` cycle counts and
  continue when SCLK stops. Physical widths are `cycles x T_clk`.
- `f_clk >= 8 x f_SCLK` (SCLK half period >= 4 `clk` cycles).
- `rst_n` may be asserted at any time without synchronization; hold it low
  for at least one `clk` edge. Reset truncates a pulse in flight (it is not
  resumed) and restores every register to its reset value, including
  `PULSE_WIDTH = 0x01`, `PULSE_WIDTH_H = 0x00` and `TTB_CTRL = 0x00`.
- No SPI traffic for 2 `clk` cycles after `rst_n` rises.

### SPI timing contract

- A transaction is one `cs_n`-low frame of exactly 16 SCLK rising edges:
  command byte `{RW, ADDR[6:0]}` then data byte. It commits when `cs_n`
  rises. Frames of 1..15 or > 16 edges set `PROTOCOL_ERROR` and have no other
  effect; a frame with no edges is ignored.
- `cs_n` must fall >= 4 `clk` cycles before the first SCLK rising edge, rise
  >= 4 `clk` cycles after the last SCLK rising edge, and stay high >= 4 `clk`
  cycles between frames. SCLK is low when `cs_n` is high. MOSI changes on the
  falling edge and is stable around the rising edge (>= 1 `clk` each side).
- MISO is launched on the SCLK falling edge (the first data bit at the
  falling edge after the 8th rising edge) and is stable at the rising edge;
  it is 0 during the command byte and released with `cs_n` high.
- Arming window: the `FIRE` frame must *commit* within `ARM_TIMEOUT` cycles of
  the arm commit, so one frame at the host's SCLK must fit comfortably (about
  `16 x T_SCLK`). Raise `ARM_TIMEOUT` for SCLK slower than ~`clk`/200.
- Register behaviour, `CTRL` decode, error conditions, `BUSY` writes and flag
  lifetimes are specified in the decision record linked above; the A2
  registers in [`spec/time-to-breakdown-decision.md`](../spec/time-to-breakdown-decision.md) §7.

### Analog-side handshake

The block drives abstract enables only and expects no completion handshake:
`prog_en` follows the A2 width rule below. On a read the block asserts
`read_en` for `READ_SETTLE` cycles and takes one `sense_in` sample. The analog sense path must settle within
`READ_SETTLE - 2` `clk` cycles of `read_en` rising (two cycles go to the
`sense_in` synchronizer). The A2 capture takes one more abstract input,
`bd_detect`, with no handshake either (below).

### Time-to-breakdown capture (amendment A2, #780)

A counter from the `prog_en` rise, latched when `bd_detect` is first seen,
with a wider pulse to give it range. Register map and decision:
[`spec/architecture.md`](../spec/architecture.md) §5 (amendment A2) and
[`spec/time-to-breakdown-decision.md`](../spec/time-to-breakdown-decision.md) §7.

| Addr | Name | R/W | Reset | Content |
|---|---|---|---|---|
| `0x06` | `TTB_CTRL` | R/W | `0x00` | `bit0` = `TTB_EN` (capture each pulse), `bit1` = `TTB_END_ON_DETECT` (1 = end the pulse on a captured detect, 0 = hold the full width), `bits[7:2]` reserved (a write with any set is rejected whole) |
| `0x07` | `TTB_STATUS` | RO | `0x00` | `bit0` = `TTB_DET`, `bit1` = `TTB_CENS` (right-censored), `bit2` = `TTB_FIRST` (captured in the first cycle) |
| `0x09`, `0x0A` | `TTB_TIME_L`, `TTB_TIME_H` | RO | `0x00` | `TTB_TIME`, 16 bits |
| `0x0B` | `PULSE_WIDTH_H` | R/W | `0x00` | High byte of the pulse width, `{PULSE_WIDTH_H, PULSE_WIDTH}` = 1..65535 cycles |

- **Default unchanged.** With `TTB_CTRL = 0x00` and `PULSE_WIDTH_H = 0x00`
  (both reset values) `prog_en` is high for exactly `PULSE_WIDTH` cycles and
  `bd_detect` changes nothing. A `PULSE_WIDTH` write of `0x00` is rejected
  while `PULSE_WIDTH_H = 0x00`; under a nonzero high byte either byte may
  be 0, so the 16-bit width is never 0.
- Both `TTB_CTRL` bits persist across ARM, FIRE and pulse completion until
  an accepted `TTB_CTRL` write or reset.
- **What is counted.** With `TTB_EN = 1` at the `FIRE`, `TTB_TIME` counts
  complete `clk` cycles from the `prog_en` rise to the start of the cycle in
  which the first synchronizer flop sampled `bd_detect` high during the pulse. The
  RTL removes the two synchronizer cycles. On a detected pulse, `TTB_FIRST`
  is 1 exactly when `TTB_TIME = 0`. No detect by the end of the pulse gives `TTB_CENS = 1`
  and `TTB_TIME` = the pulse length; a detect in the last pulse cycle still
  counts, a rise after `prog_en` fell does not. `TTB_STATUS` and `TTB_TIME`
  survive disabling capture. The next accepted arm or reset clears both.
- **Pulse width.** For programmed width `W` and any completed end-on-detect
  pulse with captured count `C` (including `FIRST`, where `C = 0` delivers
  `min(W, 3)`), end-on-detect delivers `min(W, C + 3)` cycles. Hold and CENS
  deliver `W` cycles. Samples from before launch cannot truncate the pulse.
- **Writes.** A valid write to `TTB_CTRL`, `PULSE_WIDTH_H` or `PULSE_WIDTH`
  while armed and idle (`BUSY = 0`) takes effect, drops the arm and sets
  `PROTOCOL_ERROR`. Writes to the read-only capture results preserve the result,
  set the error and drop an idle arm. While `BUSY` (including the post-`FIRE`
  pump wait before `PROG_STROBE` rises), every write is rejected with
  `PROTOCOL_ERROR` and cannot cancel a committed `FIRE`: the frozen target,
  width and original deadline still apply, and only `rst_n` or timeout before
  `pump_ready` aborts the wait. Timely synchronized readiness launches
  the pulse, and timeout delivers zero cycles. Address `0x08` is unused
  (its write frame `0x88` is 3 bits from `FIRE`).
- **Detector timing.** Establish a settled low before FIRE and through pump
  wait with an independent detector observation for a valid baseline. SPI
  alone leaves every FIRST ambiguous. To be reliably captured, `bd_detect` must
  meet the first synchronizer flop's setup and hold times on an eligible rising
  `clk` edge (hold for at least 2 `clk` cycles while eligible edges remain;
  holding only until `prog_en` falls gives no setup margin near the final edge,
  and holding after `prog_en` falls creates no additional eligible edge). A
  level already high at launch can give FIRST. Drive the input low for a
  no-detect logic test. The timestamp includes the positive rupture-to-detector
  delay. Converting the ideal detector bin to a physical rupture interval
  requires subtracting the delay bounds from #783. See bench plan §14 for
  sampling uncertainty (including the final eligible edge) and stress onset.

Figures, measured by the bench (`ttb_latency_sweep_every_cycle`: a
`bd_detect` rise in every cycle of a 24-cycle pulse, run once at the 20 MHz
bench clock, the fifth configuration of `verification/run_spi_regs.sh`):

| Quantity | Cycles | ns at 20 MHz |
|---|---|---|
| Resolution | 1 `clk` | 50 |
| `TTB_TIME` | capture cycle `n - 1` | (`n - 1`) x 50 |
| Residual synchronizer offset in the encoded bin | 0 | 0 |
| First flop samples high to `TTB_DET` and `TTB_TIME` valid | 2 | 100 |
| Ideal detector quantization | 0 to 1 `clk` | 0 to 50 |
| End-on-detect response, capped by the programmed end | up to 2 | up to 100 |
| Programmed pulse width | 1..65535 | 50 ns to 3.28 ms |

```sh
verification/run_spi_regs.sh          # the capture's named tests in every configuration
verification/run_spi_mutations.sh     # eight single-line mutants of the capture, each killed
```

**The pre-A2 builds are frozen (#820).** The synthesized netlists, the routed
macro, the STA reports and the gate-level reports of the sections up to
"N = 3" below were produced before #639 and before A2. They are historical
evidence: [`signoff/pre-a2-audit.json`](../signoff/pre-a2-audit.json) lists
each file with its sha256 and every script that still names one, and the
graded signoff rows cite the post-A2 N = 32 build instead. The runners select
a pre-A2 build when `--a2` is absent. For such a selection `--check` (and
`--rerun`, where the runner has one) still verifies the committed files, and a
plain run exits 2 instead of regenerating them. `synth/staged_synth.sh` refuses
a direct run on `rtl/synth` or `rtl/synth/n3` the same way, and the
characterization reports refuse `--write`. The plain commands shown in
those sections record how the artifacts were produced.

The synthesized netlists, the routed macro, the STA reports and the
gate-level reports below were produced before #639 and before A2: they carry
neither `pump_en`/`pump_ready` nor `bd_detect`. The post-A2 RTL is built
apart from them under `synth/a2/`, `pnr/a2/` and `sta/a2/`
([A2: the post-A2 route](#a2-the-post-a2-route-issue-857)), and at N = 3 under
`synth/n3/a2/` and `pnr/n3/a2/`
([#820](#the-macro-lef-the-a2-port-check-and-the-post-a2-builds-820)). Its 15-corner
routed STA closes 52 ns; at 20 MHz 14 of 15 corners pass (all five 3.3 V-class corners) and only `ss_125C_1v62` fails, so the "ns at 20 MHz"
column above is the RTL bench configuration; the conversions at the 52 ns
ideal-clock estimate on that route are 52 ns of resolution and 104 ns of
result-valid latency. Qualifying the routed clock requires propagated-clock
STA. For a 1.8 V-class domain, 53 ns is a planning assumption, not a derived minimum (§7.4 of the
time-to-breakdown decision). The post-A2 routes have their own
[post-A2 gate-level runs](#post-a2-routes-both-builds-zero-delay-and-sdf-820).

### Lint

```sh
verification/run_spi_regs.sh --lint
# = verilator --lint-only -Wall rtl/antifuse_spi_regs.v
#   iverilog -g2005 -Wall -o /dev/null rtl/antifuse_spi_regs.v
```

Both are clean (no warnings).

```sh
verification/run_decode.sh --lint
# = verilator --lint-only -Wall / iverilog -g2005 -Wall on antifuse_decode.v,
#   and on antifuse_digital_top.v with antifuse_spi_regs.v and antifuse_decode.v
```

Clean as well.

### Synthesis

```sh
uvx --from "klayout-tools==0.8.0" klt synthesize rtl/synth/antifuse_spi_regs.synth.json \
    --pdk gf180mcuD --format json > rtl/synth/antifuse_spi_regs.synth.report.json
# the mapped netlist lands in rtl/synth/.klt/synthesize/<run_id>/antifuse_spi_regs_synth.v
# (scratch, gitignored); rtl/synth/antifuse_spi_regs_synth.v is a copy of it.
# Check a checkout without re-synthesizing (exit 0 = unchanged, 3 = drifted):
uvx --from "klayout-tools==0.8.0" klt synthesize rtl/synth/antifuse_spi_regs.synth.json \
    --pdk gf180mcuD --check rtl/synth/antifuse_spi_regs.synth.report.json --rerun
```

Request: Yosys, `gf180mcu_fd_sc_mcu7t5v0`, default parameters (N = 32,
`ARM_TIMEOUT` 4096, `READ_SETTLE` 8). The request names no corner, so the tool
picks the library's nominal one (`tt_025C_1v80`); that affects the ABC delay
estimate, not the cell mapping evidence below. The `--check --rerun` pass above
re-ran the flow and matched the committed report. Result (reports regenerated with klayout-tools 0.8.0; netlists and figures unchanged from 0.6.0,
Yosys 0.67, PDK gf180mcuD):

| Quantity | Value |
|---|---|
| Instances | 423 (96 flip-flops: 92 `dffrnq_1`, 4 `dffsnq_1`); netlist predates #639 and A2 |
| Area | 13820.98 um^2 (sequential 7182.69 um^2) |
| Latches | 0 (`structural.latches`; the netlist also has no latch cells) |
| Combinational loops / multi-driven nets | 0 / 0 (`structural`, from the tool) |
| ABC critical-path estimate | 11269 ps, wire-free, pre-layout; not signoff timing |

The full cell breakdown is `instance_counts_by_type` in the report. The one
Yosys warning is the `translate_off` elaboration guard in the RTL.

### Synthesis: `antifuse_digital_top`

```sh
uvx --from "klayout-tools==0.8.0" klt synthesize rtl/synth/antifuse_digital_top.synth.json \
    --pdk gf180mcuD --format json > rtl/synth/antifuse_digital_top.synth.report.json
# rtl/synth/antifuse_digital_top_synth.v is a copy of the mapped netlist, as above.
uvx --from "klayout-tools==0.8.0" klt synthesize rtl/synth/antifuse_digital_top.synth.json \
    --pdk gf180mcuD --check rtl/synth/antifuse_digital_top.synth.report.json --rerun
```

Same flow and library as above, default parameters (N = 32), top
`antifuse_digital_top`. The `--check --rerun` pass matched the committed
report (exit 0). Result (reports regenerated with klayout-tools 0.8.0; netlists and figures unchanged from 0.6.0, Yosys 0.67, PDK gf180mcuD):

| Quantity | Value |
|---|---|
| Instances | 532 (96 flip-flops, unchanged from `antifuse_spi_regs`: the decoders are combinational) |
| Area | 15893.25 um^2 (sequential 7182.69 um^2) |
| Latches | 0 (`structural.latches`) |
| Combinational loops / multi-driven nets | 0 / 0 (`structural`, from the tool) |
| ABC critical-path estimate | 13621 ps, wire-free, pre-layout; not signoff timing |

The one Yosys warning is the `translate_off` elaboration guard in the RTL.
Decoder function is checked at RTL by `verification/run_decode.sh`; the
routed netlist has the gate-level run below, but these pre-route synthesized
netlists do not. Both `--check --rerun` commands are the freshness checks in
`signoff/inventories/item-1-digital.json`, which records the pre-A2 synthesis provenance.

Not done (for either netlist):

- **Gate-level simulation.** The *routed* netlist has one: the port-only
  cocotb suite through `klt functional-verification` ("Gate-level functional
  verification" below). The Verilog benches still cannot take a netlist as
  `RTL=`: they read RTL-internal signals (`dut.arm`, `dut.commit_ev`,
  `dut.read_valid`) the netlist does not have, and the netlist is fixed at
  N = 32 so the N = 20 configuration cannot apply — they stay RTL-only. (The
  earlier note that iverilog "rejects the PDK cell models" was the timing
  branch: iverilog 13.0 logs `sorry: ifnone with an edge-sensitive path is
  not supported` 120 times over the `gf180mcu_fd_sc_mcu7t5v0` timing models
  but exits 0 — the arcs are skipped, the build succeeds. The zero-delay
  `FUNCTIONAL` branch compiles silently.)
- **Equivalence.** `klt synthesize --verify-equivalence` is combinational-only
  and this block is sequential.
- **Timing.** Nothing beyond the ABC estimate above and the unsigned P&R figures under "Place-and-route".

## Place-and-route

`antifuse_digital_top` at the default **N = 32** (the array size captured in
the RTL; a different ratified N means a re-run, not a redesign), routed from
`synth/antifuse_digital_top_synth.v` with `klt place-and-route` (klayout-tools
0.8.0, OpenROAD `26Q3-1510-g6cb3f2b704`, PDK gf180mcuD, `gf180mcu_fd_sc_mcu7t5v0`).
One local single-unit run, about 4 minutes. The route was re-run once for the
slow corners (issue #446): optimization liberty `pdk.corner:
"ss_125C_1v62"` (was nominal only) plus a zero output delay (below), which is
the request delta that took both failing 1.62 V corners positive — see
"Post-route STA" for the SPEF-annotated result on this geometry.

```sh
rtl/pnr/run_pnr.sh            # how this route was produced; exits 2 since #820 (frozen pre-A2 evidence)
rtl/pnr/run_pnr.sh --check    # cheap provenance check, no OpenROAD
rtl/pnr/run_pnr.sh --rerun    # full re-run diffed against the committed report
```

| File | What it is |
|---|---|
| [`pnr/antifuse_digital_top.pnr.json`](pnr/antifuse_digital_top.pnr.json) | The request: 35 % utilization, 10 um core margin, `power.preset: gf180mcu_7t_6M` (PDN on Metal1/4/5 plus tapcells, endcaps, fill), seed 1, optimization corner `ss_125C_1v62` and `constraints.output_delay_ns: 0` (issue #446; both P&R inputs chosen here, like the clock target — not spec values). |
| `pnr/antifuse_digital_top.pnr.report.json` | The `klt place-and-route` response, with host paths rewritten repo-relative by `scrub_report_paths.py` (shared with `rtl/sta`, issue #285). |
| `pnr/antifuse_digital_top.{gds,def}`, `pnr/antifuse_digital_top_routed.v` | Routed GDS, DEF and the as-built netlist (CTS buffers and fill included): the reference a later LVS run should use. |
| `pnr/antifuse_digital_top.attest.json` | The pre-A2 T1 item 2 attestation, retained under `historical_evidence` in `signoff/manifest.json`; `pnr/attest.py --check rtl/pnr` re-derives it from the P&R report and the GDS. The graded attestation is `pnr/a2/antifuse_digital_top.attest.json`. |

Result: status `ok`, stage `route`, `power.pdn: true`, tapcell master
`gf180mcu_fd_sc_mcu7t5v0__filltie` (220 tapcells, 106 endcaps, per
`power.placed`), 0 antenna and 0 route DRC violations, die 54333 um^2,
40.6 % utilization at route.

Not claimed, and not part of this change:

- **Pin plan.** klt 0.8.0 exposes only the pin layers (`io.layer_h`/`layer_v`);
  OpenROAD places the ports itself. The pins are not placed to match the
  analog interface, so any analog/digital integration needs its own plan.
- **Timing target, not timing signoff.** The 50 ns `clk` target is a P&R input
  chosen here, not a spec value (the open question is `docs/ROADMAP.md`,
  "Digital timing"). Setup at the two slow 1.62 V corners is closed on this
  route (issue #446): OpenROAD's in-flow estimate (`corners[]` in the P&R
  report, `spef_sta: null`, optimized at `ss_125C_1v62`) is non-negative at
  every corner (worst setup +1.864 ns at `ss_125C_1v62`), and the post-route
  SPEF-annotated STA below confirms the same geometry. Timing signoff as a T1
  citation additionally needs a ratified target (the routed zero-delay
  `klt functional-verification` report is now committed below, #445); until
  then the STA report stays `supporting_evidence`.
- **DRC** of the routed GDS is `rtl/pnr/antifuse_digital_top.drc.json`
  (`klt drc`, replayed by `rtl/pnr/run_drc.sh --check` or `--rerun`; coverage in
  `signoff/README.md`). **LVS and power-delivery checks** are separate items.

### The macro LEF, the A2 port check and the post-A2 builds (#820)

The routes under `pnr/` and `pnr/n3/` and the STA under `sta/` and `sta/n3/`
predate register-map amendment A2: their synthesized and routed netlists carry
neither `bd_detect` nor the #639 pump ports, and `signoff/README.md` records
them as historical. They stay as committed, because they are hash-bound
evidence: `signoff/manifest.json` keeps their DRC, LVS and attestation
envelopes under `historical_evidence`, `rtl/sta`, the gate-level and
characterization reports pin their GDS, DEF and netlists. `layout/antifuse_macro`, `layout/demo_top` and
`layout/run3_standalone` embedded them until #820 moved all three onto the
post-A2 builds. The post-A2 builds live beside them, under
`a2/`, where issue #857 placed the first one:

| Build | Synthesis | Route | Committed physical checks |
|---|---|---|---|
| pre-A2, N = 32 | `synth/` | `pnr/` | DRC and LVS under `pnr/`; no LEF |
| pre-A2, N = 3 | `synth/n3/` | `pnr/n3/` | none |
| post-A2, N = 32 | `synth/a2/` | `pnr/a2/` | LEF, DRC and LVS under `pnr/a2/` |
| post-A2, N = 3 | `synth/n3/a2/` | `pnr/n3/a2/` | LEF, DRC and LVS under `pnr/n3/a2/` |

Every runner of a post-A2 build takes `--a2`, after `--n3` at N = 3, and each
has a `--check` that needs no engine:

```sh
rtl/synth/a2/run_synth.sh --check             # N = 32 (issue #857)
rtl/synth/n3/a2/run_synth.sh --check          # N = 3
rtl/pnr/run_pnr.sh [--n3] --a2 --check        # cheap provenance check of the P&R report
rtl/pnr/run_drc.sh [--n3] --a2 --check        # cheap freshness check of the DRC report
rtl/pnr/run_lvs.sh [--n3] --a2 --check        # pin coverage and input freshness
python3 -I rtl/pnr/check_macro_ports.py rtl/pnr [--n3] --a2
```

- `run_pnr.sh` writes `antifuse_digital_top.lef` beside the GDS, DEF and
  Verilog (`pnr/macro_lef.py`): a hard-macro abstract whose PINs come from the
  routed DEF, one PORT per pin rectangle (each supply stripe), with drawn
  metal from the routed GDS and a coarse OBS. The step pins klayout-tools
  0.10.0, the first release that merges same-name pins into one PIN.
- `pnr/check_macro_ports.py` is the acceptance check: `bd_detect`
  is an input in the LEF, the DEF and the routed netlist; every DEF pin
  rectangle is in that pin's LEF PORT on the same layer; and the routed netlist
  carries `bd_detect` into a flip-flop whose Q feeds a second flip-flop, the
  `bd_1 <= bd_detect; bd_2 <= bd_1` synchronizer of `antifuse_spi_regs.v`.
  `tests/test_post_a2_builds.py` re-reads both committed post-A2 builds with
  it, and their DRC, LVS and synthesis reports, in `npm run check:ci`.
- `rtl/regen_digital.sh --a2` (N = 32) writes the LEF and runs DRC, LVS and the
  port check on the committed `pnr/a2` route; it does not route again, because
  `sta/a2` times that geometry. `rtl/regen_digital.sh --n3 --a2` synthesizes,
  routes (LEF included) and checks the N = 3 build under `synth/n3/a2/` and
  `pnr/n3/a2/`. Both are meant for the Spot batch fleet's heavy image, which
  bakes OpenROAD, Yosys and KLayout but no PDK: `scripts/stage_fleet_regen.py`
  cuts `rtl/` at a commit, packs beside it the gf180mcuD deck pruned to what
  the flow reads (45 MB compressed), and prints the `repo-script-submit.py`
  command (one shard per build, `uv` in the job venv,
  `--wait-for-capacity 600`). A host with the tools and the PDK runs the same
  script directly. The script has no mode that writes under `synth/`, `pnr/`,
  `synth/n3/` or `pnr/n3/`: its first version regenerated both builds in
  place (fleet shards `rs-20261223T232829Z-s00` and `rs-20261224T000901Z-s00`,
  both exit 0), and applying that output to a checkout failed 7 citations in
  `scripts/check_signoff_pins.py` and 35 tests in six modules
  (`test_antifuse_macro`, `test_digital_characterization`,
  `test_digital_characterization_n3`, `test_run3_standalone`,
  `test_size_demo_variant`, `test_demo_top`), which a change of route cannot
  refresh in the same commit.
- `synth/staged_synth.sh <dir>` is the synthesis step of all three wrappers:
  `synth/n3/run_synth.sh`, `synth/a2/run_synth.sh` and
  `synth/n3/a2/run_synth.sh` (issue #913). Each wrapper passes it the build
  directory, the build's checks and the selected mode (issue #972), so a
  wrapper's `--check` and `--rerun` are the same step's `klt synthesize
  --check` of the committed report (`--rerun` adds `--rerun`), on klt's exit
  status and before anything is staged. A run stages the new report and a copy
  of the mapped netlist the report names in a scratch directory under `<dir>`,
  runs the build's own checks there (N = 3: `parameters` is `{"N": 3}`; the
  post-A2 builds: the three post-A2 ports; all three:
  `klt env-provenance lint-envelope` on the report), and only then moves both
  over the previous pair. A rejected run exits non-zero and leaves the
  previous report and netlist byte for byte, so the P&R request, which reads
  the netlist by path, never routes half of a rejected run. A run on
  `rtl/synth` or `rtl/synth/n3` exits 2 before klt starts, because those pairs
  are frozen pre-A2 evidence (#820); their `--check` and `--rerun` still work.

#### The fleet run of 2026-12-24

Both post-A2 builds were checked in one job group on the heavy image
(`rs-20261224T010240Z`, `rtl/` staged at `acdc84830cb2`, AMI
`ami-0acb2e711dd62cf72`, two Spot `m6i.4xlarge` shards in `us-east-1c`,
`--wait-for-capacity 1500`, after capacity refusals on two earlier submits).
Each shard exited 0 with `check_macro_ports.py` clean; the run added files
only under `pnr/a2/`, `synth/n3/a2/` and `pnr/n3/a2/` and changed no file
that was committed:

| | N = 32, `--a2` | N = 3, `--n3 --a2` |
|---|---|---|
| Job | `rs-20261224T010240Z-s00`, `i-0218d17bcf7bda056`, 53 s | `rs-20261224T010240Z-s01`, `i-0e859b496449c0e08`, 240 s |
| Synthesis | `synth/a2/` as committed (#857) | klayout-tools 0.8.0, Yosys 0.68+: 777 instances, 149 flip-flops (145 `dffrnq_1`, 4 `dffsnq_1`), area 22630.32 um^2 (sequential 11138.44 um^2), 0 latches, 0 combinational loops, 0 multi-driven nets, ABC critical-path estimate 13656.35 ps (wire-free, pre-layout; not signoff timing) |
| Route | `pnr/a2/` as committed (#857) | klayout-tools `0.9.3.dev6467+ge2e4ae09267b` (the `--n3` pin), OpenROAD `26Q4-1310-g98c6045c72`: status `ok`, stage `route`, PDN built, 330 tapcells, 128 endcaps, 1994 fillers, 0 antenna and 0 route DRC violations, die 75229.5 um^2, 42.25 % utilization at route |
| LEF | 90 PINs, 288.79 um square | 26 PINs, 274.28 um square |

Both DRC reports are `clean` with 0 violations (72 rules checked on 18
layers; 42 deck rules skipped, listed in `coverage.rules_skipped`). Both LVS
reports are `match` with `error_count` 0, power connectivity `match` on
`VDD`, `VSS`, `VNW` and `VPW` with no unchecked pin, and a GDS pin equal to
the committed GDS. Each lists seven comparer notes of severity `warning`:
three device classes extracted on neither side, the nine power-only endcap,
fill and tap circuits pruned, the two buffered outputs `prog_en` and `pump_en` joined
onto their `assign` aliases, and the top-level pins anchored by name (86 at
N = 32, 22 at N = 3); the pre-A2 N = 32 report carries the same notes without
the two alias joins.

`bd_detect` is an input in the LEF, the DEF and the routed netlist of both
builds, on the south edge (Metal2), and feeds the two-flop capture
synchronizer: `\u_regs/_1337_ -> \u_regs/_1338_` at N = 32 and
`\u_regs/_1371_ -> \u_regs/_1372_` at N = 3.

Tool provenance, from the committed envelopes. DRC ran under klayout-tools
0.8.0 on the image's KLayout 0.30.14, which that build was not tested against
(`provenance.klayout_version_mismatch: true`; the committed pre-A2 DRC report
records the same flag at 0.30.13). LVS ran under klayout-tools 0.10.0
(`9152898a2cde84ba0ec2d95b1053ba3274053108`) on KLayout 0.30.13, the
`run_lvs.sh` pin, and the LEF under the `macro_lef.py` pin, klayout-tools
0.10.0. The heavy image's OpenROAD is `26Q4-1310-g98c6045c72`; every route
made on a host, #857's `pnr/a2/` included, used `26Q3-1510-g6cb3f2b704`. A
fleet re-route of the N = 32 netlist did not reproduce `pnr/a2/` (3581
components against 3839 and a different clock tree), which is why the N = 32
shard completes that route instead of replacing it. The N = 3 P&R report
names the deck the job carried as `pdk/gf180mcuD/...`, repo-relative, where a
host run names `~/.ciel/gf180mcuD/...`.

The post-A2 N = 32 build carries the T1 item 2 attestation
(`pnr/a2/antifuse_digital_top.attest.json`, written by `pnr/attest.py`) and is
the build the digital rows of `signoff/manifest.json` cite; the N = 3 build is
not attested. The N = 32 build is placed by
[`layout/antifuse_macro`](../layout/antifuse_macro/README.md) and
[`layout/run3_standalone`](../layout/run3_standalone/README.md). The post-A2 N = 3 build is placed, with
matched LVS and zero DRC, by [`layout/demo_top`](../layout/demo_top/README.md)
(#820), and timed by [its own STA](#post-route-sta-of-the-post-a2-n--3-route).
Gate-level simulation of the post-A2 N = 3 route is in the
[post-A2 gate-level runs](#post-a2-routes-both-builds-zero-delay-and-sdf-820). Its
in-flow estimate under the request's `setup_margin_ns` 6.0 is +4.925 ns of
setup at `ss_125C_1v62`, the worst corner, with 0 setup, hold,
max-transition and max-capacitance violations at the 15 corners; that is
OpenROAD's estimate, not the SPEF-annotated STA.

### Foreign-host re-run and the report-path guard (issue #316)

`run_pnr.sh` and `run_sta.sh` lint the scrubbed report with
`klt env-provenance lint-envelope` (klayout-tools 0.8.0) and fail the run on
its exit 3, so an absolute host path the scrubber has no rule for stops the
run instead of landing silently in the append-only committed report.
`PRESERVE_RAW=<path>` copies the pre-scrub report aside for evidence runs that
must show what `klt` emitted before scrubbing; both scripts otherwise destroy
it. The scrubber (`rtl/scrub_report_paths.py`) collapses `$PDK_ROOT` to
`~/<basename>` — the portable form this report already carries for the
`~/.ciel`/`~/.volare` search roots — because a PDK resolved outside `$HOME`
has no `~`-under-`$HOME` shape for the plain home collapse to catch.
`tests/test_scrub_report_paths.py` pins the rule and its negative control:
without `$PDK_ROOT` set, an outside-`$HOME` PDK root survives the scrub as an
absolute path while every `$HOME`-shaped check reads clean — the lint is what
stops it.

Foreign-host evidence (2026-11-15, klayout-tools 0.8.0, this report's flow):

- **Host form**: a second checkout at `/tmp/fh316/checkout` (recorded repo
  path `/home/ubuntu/GitHub/gf180-antifuse`), `HOME=/tmp/fh316/home` (recorded
  `/home/ubuntu`), `PDK_ROOT=/home/ubuntu/.ciel` — resolving outside that
  `$HOME`, so the `~/` collapse cannot fire. Single-unit local runs; no job or
  parallelism flag raised.
- `rtl/pnr/run_pnr.sh`: **exit 0**. The pre-scrub report carried
  `layer_map.path: /home/ubuntu/.ciel/gf180mcuD/libs.tech/klayout/tech/gf180mcu.map`
  — absolute, outside the synthetic `$HOME`; the scrubbed report carries
  `~/.ciel/gf180mcuD/...`, byte-identical to the committed form.
  `provenance.pdk.source` records the resolution method
  (`PDK_ROOT environment variable`), not a path, and `ambiguous_sources` is
  absent, so neither leaks. Lint: `clean: 0 absolute path(s)`, exit 0. Note
  the raw report contains `/home/ubuntu/...` while `grep -c '/home/'` on the
  scrubbed report is 0 — the grep this issue's parent leaned on passes a
  leaking report; the lint is the guard.
- `rtl/pnr/run_pnr.sh --check` on that host: **exit 0** (`match` on both
  content hashes).
- `rtl/pnr/run_pnr.sh --rerun` on that host: **exit 3**, a deviation from the
  expectation that it verifies cross-host reproduction. The drift list is
  exactly the fresh side being unscrubbed (`gds_path`/`def_path`/`verilog_path`/
  `power.placed.def_path` absolute vs committed repo-relative, `layer_map.path`
  absolute vs `~/`) plus resolution provenance (`provenance.pdk.source` and
  `ambiguous_sources`: `PDK_ROOT` env vs search roots). **No verdict field
  drifted** — status, stage, power and routing all reproduced. Diffing the
  fresh report *after* the same scrub leaves only run-scoped bookkeeping
  (invocation ids and their interpolated paths), `provenance.klayout_version`
  (0.30.12 committed vs 0.30.13 fresh — version drift under the repo pin) and
  the two resolution-provenance fields. Filed upstream as
  [2AMLogic/klayout-tools#5863](https://github.com/2AMLogic/klayout-tools/issues/5863)
  (fixed by klayout-tools PR #6113, released in 0.10.0; re-measured below).
  At 0.8.0, `--check` (hash-level, exit 0 above) plus this drift
  classification was the cross-host verification available for this report.

Foreign-host re-verification (2026-12-07, klayout-tools 0.10.0 through the
script's `KLT_CMD` override, issue #341; the `run_pnr.sh` pin stays 0.8.0).
0.10.0 carries the #5863 fix — output-path fields compare by file name and
`provenance.pdk.source` is excluded — so this is the check #316's AC5 named.

- **Host form**: a second checkout of `origin/main` @ `d65515c6` at
  `.loom/worktrees/issue-341` (recorded repo path
  `/home/ubuntu/GitHub/gf180-antifuse`),
  `HOME=<that checkout>/.loom/fh341.tmp/home`, `PDK_ROOT=/home/ubuntu/.ciel`
  — resolving outside that `$HOME`, as above. Single-unit local OpenROAD run
  (`-threads 1`), about 5.5 minutes wall; no job or parallelism flag raised.
  The committed report is the comparison reference and is byte-identical to
  `d65515c6` after both runs:
  `git diff --exit-code d65515c6 -- rtl/pnr/antifuse_digital_top.pnr.report.json`
  exits 0.
- `rtl/pnr/run_pnr.sh --check`: **exit 0** (`match` on both content hashes),
  as at 0.8.0.
- `rtl/pnr/run_pnr.sh --rerun`: **exit 3**, `status: drifted`, 64 entries.
  The 0.8.0 drift is gone — no output-path field, no `layer_map.path`, no
  `provenance.pdk.source`/`ambiguous_sources` — and **no verdict field
  drifted**: status, stage, power, routing, die, utilization and every corner
  are absent from the list. Every entry is a report key the 0.10.0 flow emits
  that the 0.8.0-produced committed report does not carry, plus two
  consequences of the same version change. The full list:
  - 61 entries read `committed: None`. 36 of them are `None` on both sides —
    the key is absent from the committed report and present-and-null in the
    fresh one: `corners[].library_limit_report_path` (15) and its
    `stages[3].corners[]` mirror (15), the top-level and `stages[3]`
    `library_limit_report_path` (2), and the
    `congestion.global_route.overflow_by_region` / `overflow_regions` pair (2),
    also under `stages[3]` (2). The other 25 carry
    a fresh value: new top-level keys `applied` (density 0.6, signal layers
    `Metal2-Metal5`), `clock_roots` (`clk`, 50 ns, 96 registers), `gds_dbu_um`
    (0.0005), `instance_groups` (`[]`), `m4_grid_repair`, `pin_abutment`
    (`[]`), `pin_conductor`, `power.connects_overridden` (false),
    `power.tapless` (false), `power_basis`, `power_stack_repair`,
    `timing_repair` (no margins set) and `via_pad_trim` (13); `clock_roots`
    again on each of `stages[0..3]` (4); the
    `congestion.completeness.partially_routed_net_count` (0) and
    `congestion.completeness.pin_connectivity` (548 nets checked, none open)
    pair, top level and `stages[3]` (4); and the
    `congestion.null_reasons.global_route.overflow_*` reason strings, top
    level and `stages[3]` (4). The three `*_repair` / `via_pad_trim` keys are
    `status: skipped` no-ops for this PDK family.
  - 3 entries had a committed value. The
    `congestion.null_reasons.completeness.partially_routed_net_count` entry
    (and its `stages[3]` copy) drops its "OpenROAD exposes no per-net
    connectivity check" reason, because 0.10.0 now performs that check (the
    `pin_connectivity` entry above); and `warnings` goes from `[]` to one
    deck advisory new in 0.10.0 (klt #7311): the request's 25 um tapcell
    pitch exceeds the 15 um reach of the `--deck gf180mcu`
    `comp.tap_distance.*` rules, "so the placed design may fail them". That
    check is already on record — `klt drc --deck gf180mcu` on this GDS
    (`pnr/antifuse_digital_top.drc.json`) is `clean` and carries those rules.
  - `schema_version` is not in the list — the committed report carries 1 and
    it did not drift, so 0.10.0 added keys without a bump.
- **Reading**: the drift is schema evolution across the klt pin, not host
  dependence. `--rerun` compares the 0.10.0 flow against a report the pinned
  0.8.0 produced, and a key the committed report lacks reads as drift even
  when the fresh value is `null`. `--rerun` can exit 0 only against a report
  the same version produced, and regenerating the committed report under
  0.10.0 to get there is the regeneration #316 and #341 put out of scope
  (append-only evidence). So the N = 32 pin stays 0.8.0 in
  `rtl/pnr/run_pnr.sh` (the N = 3, DRC and STA pins are separate and
  unchanged), the measurement is filed upstream as
  [2AMLogic/klayout-tools#9217](https://github.com/2AMLogic/klayout-tools/issues/9217)
  (the mirror of #5866's committed-only case), and **#316's AC5 stays
  answered by `--check` plus this drift classification** — the cross-host
  verification available for this report.

### Post-route STA (issue #250)

`rtl/sta/run_sta.sh` runs `klt extract --parasitics` on the routed GDS to write a
SPEF, then one `klt sta` request that times that fixed routed geometry at all 15
corners of the P&R report (`klayout-tools==0.8.0`, PDK `gf180mcuD`, 50 ns `clk`,
`output_delay_ns: 0`). `rtl/sta/run_sta.sh --check` re-hashes the inputs against
`rtl/sta/inputs.sha256` and re-validates the report shape without OpenROAD.
This section is the pre-A2 route; the post-A2 RTL is timed by
`rtl/sta/run_sta.sh --a2` under [A2: the post-A2 route](#a2-the-post-a2-route-issue-857).

| File | What it is |
|---|---|
| `sta/antifuse_digital_top.extract.json`, `sta/antifuse_digital_top.sta.json` | The two requests. |
| `sta/antifuse_digital_top.spef` | The extracted parasitics (`def_net_names`, DEF connections and pins, so OpenSTA can attach every net). |
| `sta/antifuse_digital_top.sta.report.json` | The `klt sta` response, `geometry_source: routed`, host paths rewritten by `scrub_report_paths.py`. |
| `sta/inputs.sha256` | sha256 of GDS, DEF, routed netlist, SPEF and both requests. |

Annotation: 550 of 550 design nets are named by the SPEF at every corner and
`annotation_complete` is true. The DEF carries the connectivity STA reads; the
routed netlist is hashed as the as-built reference but is not read by `klt sta`.
Seven floating `clkload*` cell outputs have no parasitics. The extractor
computed parasitics for 1663 nets but wrote `*D_NET` blocks only for the 550
the DEF names (unlabelled or duplicate-named nets get none).

The baseline STA reported 83 unconstrained endpoints. Setting
`output_delay_ns: 0` constrains all 79 output ports in the routed DEF. This
zero delay is a P&R assumption chosen for issue #446. The request sets no
input delay on the asynchronous SPI inputs `cs_n`, `sclk` and `mosi`, or on
the asynchronous sense-amplifier input `sense_in`. Each feeds a two-flop
synchronizer whose first-stage D pin remains unconstrained. At all 15 corners,
STA reports `timing_status` as `constrained` and `constraint_completeness`
as `incomplete` for those four endpoints.

Setup and hold slack are the worst slack in ns; violations are path counts;
max-tran and max-cap are the `electrical_checks` counts; the last column is the
in-flow estimate from the P&R report.

| Corner | Setup | Hold | Setup viol. | Hold viol. | Max-tran | Max-cap | P&R setup (in-flow) |
|---|---|---|---|---|---|---|---|
| `ff_125C_1v98` | 37.816 | 1.369 | 0 | 0 | 0 | 0 | 38.130 |
| `ff_125C_3v60` | 43.822 | 0.668 | 0 | 0 | 0 | 0 | 43.990 |
| `ff_125C_5v50` | 45.544 | 0.454 | 0 | 0 | 0 | 0 | 45.620 |
| `ff_n40C_1v98` | 41.076 | 1.041 | 0 | 0 | 0 | 0 | 41.334 |
| `ff_n40C_3v60` | 45.810 | 0.471 | 0 | 0 | 0 | 0 | 45.932 |
| `ff_n40C_5v50` | 46.903 | 0.336 | 0 | 0 | 0 | 0 | 46.974 |
| `ss_125C_1v62` | 0.640 | 5.486 | 0 | 0 | 0 | 0 | 1.864 |
| `ss_125C_3v00` | 34.805 | 1.746 | 0 | 0 | 0 | 0 | 35.200 |
| `ss_125C_4v50` | 40.558 | 1.048 | 0 | 0 | 0 | 0 | 40.805 |
| `ss_n40C_1v62` | 4.195 | 5.082 | 0 | 0 | 0 | 0 | 5.240 |
| `ss_n40C_3v00` | 39.616 | 1.231 | 0 | 0 | 0 | 0 | 39.921 |
| `ss_n40C_4v50` | 43.618 | 0.726 | 0 | 0 | 0 | 0 | 43.797 |
| `tt_025C_1v80` | 30.231 | 2.258 | 0 | 0 | 0 | 0 | 30.756 |
| `tt_025C_3v30` | 42.556 | 0.847 | 0 | 0 | 0 | 0 | 42.765 |
| `tt_025C_5v00` | 44.987 | 0.550 | 0 | 0 | 0 | 0 | 45.125 |

All 15 corners ran and all meet setup and hold with zero max-transition and
max-capacitance violations: worst setup +0.640 ns at `ss_125C_1v62`, worst
hold +0.336 ns at `ff_n40C_5v50` (issue #446; the previous route failed
setup at `ss_125C_1v62` (-5.533 ns, 15 paths) and `ss_n40C_1v62` (-2.231 ns,
which also carried 15 max-transition and 1 max-capacitance violations)). The
two 1.62 V corners still lie outside the 3.3 V-class `VDD_LOGIC` assumption
in `spec/supply-domains-decision.md` row 1 (OI-1 still open), and the 50 ns
target is not a ratified spec value; the corner set and the target are
unchanged here. Without a ratified timing target, T1 item 5 (digital) stays
`unmet` even with the routed zero-delay `klt functional-verification` report
below (#445); both reports stay `supporting_evidence` only (`signoff/README.md`).

Foreign-host evidence (issue #316, 2026-11-15; same host form as the P&R run
recorded above — a second checkout at a different repo path,
`HOME=/tmp/fh316/home`, `PDK_ROOT=/home/ubuntu/.ciel` resolving outside it):
`rtl/sta/run_sta.sh` **exit 0**, lint `clean: 0 absolute path(s)`,
`report ok: 15 corners, all SPEF-annotated`. The raw report carries no
absolute PDK path at all: `provenance.pdk.source` is the resolution-method
string, identical before and after the scrub, `ambiguous_sources` is absent,
and this envelope has no `layer_map` field — the only host-dependence is the
repo-root prefix, which the scrubber has always collapsed.
`rtl/sta/run_sta.sh --check` on that host: **exit 0** — all six input hashes
verify, including `sta/antifuse_digital_top.spef`, which the foreign-host
`klt extract` regenerated **byte-identically** (`inputs.sha256` is unchanged
by the run). There is no `klt sta --check --rerun` equivalent
([2AMLogic/klayout-tools#5841](https://github.com/2AMLogic/klayout-tools/issues/5841));
the hash-plus-shape `--check` above is the available cross-host verification
for this report.

## Gate-level functional verification (issue #445)

On the pre-A2 route (frozen since #820: `rtl/run_gate_sim.sh --check`
verifies these reports, and a plain or `--sdf` run without `--a2` exits 2),
`rtl/run_gate_sim.sh` ran one `klt functional-verification` request
(`verification/cocotb/request_digital_top.json`) whose only repo source is
the routed netlist `pnr/antifuse_digital_top_routed.v`, with the
`gf180mcu_fd_sc_mcu7t5v0` behavioural cell models resolved from the
installed PDK by the request's `pdk` block (zero-delay `FUNCTIONAL` branch;
no SDF — see the `--sdf` leg below). Top `antifuse_digital_top`, N = 32,
`ARM_TIMEOUT` 4096 and `READ_SETTLE` 8 baked into the cells, Icarus 13.0,
cocotb. **Result: 21/21 tests pass** (`verification/cocotb/report_digital_top.json`
is committed; the suite is the port-only
`verification/cocotb/test_antifuse_digital_top.py` — SPI registers through
the top-level pins plus row/column decoder coverage through the `*_onehot`
ports, with a per-cycle monitor checking the one-hot lines every test).
`rtl/run_gate_sim.sh --check` re-hashes the inputs
(`verification/cocotb/inputs_digital_top.sha256`) and re-validates the
report shape and the port-only discipline, no simulator needed.

| File | What it is |
|---|---|
| `verification/cocotb/request_digital_top.json` | The zero-delay request: routed netlist + `pdk` block (variant `gf180mcuD`, library `gf180mcu_fd_sc_mcu7t5v0`). |
| `verification/cocotb/test_antifuse_digital_top.py` | Port-only suite (21 tests): the port-applicable `test_spi_regs.py` coverage at the netlist's own constants, plus `decoder_onehot_all_indices` (all 32 rows and columns) and `onehot_idle_while_sel_changes`. |
| `verification/cocotb/report_digital_top.json` | The committed report, host-path-scrubbed by `scrub_report_paths.py` and linted clean (`klt env-provenance lint-envelope`, issue #316's guard). |
| `verification/cocotb/inputs_digital_top.sha256` | Input hashes for the zero-delay run. The separate `inputs_digital_top_sdf.sha256` also binds the SDF run to the DEF, SPEF and STA request. |
| `rtl/run_gate_sim.sh` | The runner: no args runs and refreshes; `--check` verifies; `--sdf` regenerates and checks the annotated report. A leading `--n3` selects the N = 3 route and its `*_n3` reports (below). |
| `rtl/sta/antifuse_digital_top.sdf.json`, `verification/cocotb/request_digital_top_sdf.json` | The `--sdf` leg's two requests (below). |

The flow pins klayout-tools git rev
`6bd18bbc8637f6d767b3c24e77bd5db7a39e4bbe` (0.9.3.dev2575): the request
`pdk` block that keeps host PDK paths out of the committed request is
unreleased ([2AMLogic/klayout-tools#6977](https://github.com/2AMLogic/klayout-tools/issues/6977)),
and that build's report envelope emits checkout-free artifact paths
(`scope: "external", path: null`). `KLT_CMD` overrides the invocation for a
host dev install of the same rev.

### Post-route simulation with SDF timing

`rtl/run_gate_sim.sh --sdf` generated nominal TT/25 °C/1.8 V timing from the
pre-A2 routed DEF and SPEF, then ran the 21 port-level tests on the routed Verilog.
The request sets the testbench clock to the same 50 ns period used by STA.
This is the engineering constraint used for this run. A product clock target
and all-corner functional timing remain open.

All 21 tests pass. Icarus reports partial annotation, with 1,070 conditional
IOPATH entries and 144 IFNONE edge paths dropped, plus 95 TIMINGCHECK
diagnostics. The report records all three classes. The passing scope is the
timing that Icarus actually annotated. The zero-delay control uses a 10 ns
clock. Replaying the same routed inputs with SDF at 10 ns passes 3 of 21.
The earlier counter-capture trace on a previous routed revision is
documented in the [upstream timing diagnosis](https://github.com/2AMLogic/klayout-tools/pull/7160).

The committed result is `verification/cocotb/report_digital_top_sdf.json`.
The runner removes OpenSTA's optional wall-clock DATE header before the run so
the report's SDF SHA-256 can be reproduced. The historical `7.digital` citation in
`signoff/manifest.json` pins this normalized digest independently. Offline checks
compare it with the simulator's reported digest. A live replay also compares
the generated SDF bytes with the pin. In a checkout with two PDK
installations, set `PDK_ROOT` to the pinned Ciel tree to select it explicitly.

### Post-A2 routes: both builds, zero delay and SDF (#820)

`rtl/run_gate_sim.sh [--n3] --a2` simulates the post-A2 routed netlists
(`pnr/a2/`, `pnr/n3/a2/`). The runs above are the pre-A2 routes and stay as
historical evidence: their requests, reports and pins are unchanged.

```sh
export PDK_ROOT=~/.ciel                  # the pinned PDK tree
rtl/run_gate_sim.sh --a2                 # N = 32, zero delay (10 ns bench clock)
rtl/run_gate_sim.sh --a2 --sdf           # N = 32, nominal SDF (50 ns)
rtl/run_gate_sim.sh --n3 --a2            # N = 3, zero delay
rtl/run_gate_sim.sh --n3 --a2 --sdf      # N = 3, nominal SDF
rtl/run_gate_sim.sh [--n3] --a2 --check  # verify both committed reports, no simulator
rtl/run_gate_sim.sh [--n3] --a2 --replay # regenerate the SDF, rerun, compare digests; writes no report
```

All four runs pass 27/27 with no skips (Icarus 13.0, cocotb, seed 1,
klayout-tools `6bd18bbc8637f6d767b3c24e77bd5db7a39e4bbe`). The reports are
`verification/cocotb/report_digital_top[_sdf][_n3]_a2.json`, each with its
`inputs_*.sha256`. A report names the routed netlist by path and digest; the
two other sources it records are the GF180 `gf180mcu_fd_sc_mcu7t5v0` primitive
and library models, by digest.

The suite (`verification/cocotb/test_antifuse_digital_top_a2.py`; `_a2_n3`
for N = 3) is the 21 pre-A2 cases, with the unknown-address case redefined for
the A2 register map, plus six `ttb_*` cases. These use top-level ports only:
`bd_detect` is raised mid-cycle in a chosen `prog_en` cycle and `TTB_STATUS`
and both `TTB_TIME` bytes are read over SPI. Hold mode reports the bin and
keeps the programmed width (12 of 40, 270 of 300); end-on-detect shortens the
pulse to bin + 3 cycles (15, 273); no detect reports censored status and the
programmed width (40, 300).

**Timing scope.** The annotated runs cover **one corner, TT / 25 °C / 1.8 V**
(`typ` entries), with the bench clock at the 50 ns period of the generating
requests `sta/a2/antifuse_digital_top.sdf.json` and
`sta/n3/a2/antifuse_digital_top.sdf.json`. SDF comes from the committed DEF and
SPEF (OpenROAD `26Q3-1510-g6cb3f2b704`). Icarus annotation is partial, and the claim is limited to the arcs it
annotated:

| Dropped or altered by Icarus annotation | N = 32 | N = 3 |
|---|---|---|
| Conditional IOPATH entries (`iopath_cond_expression`) | 2,064 | 1,872 |
| IFNONE edge module paths (`iopath_ifnone_edge_modpath`) | 216 | 216 |
| `TIMINGCHECK` entries (`timingcheck`): no setup/hold checking in simulation | 154 | 149 |
| Zero-delay port interconnects aliased (`zero_delay_alias_port_interconnect`) | 2 | 2 |

Each report lists the affected cell arcs under `environment.sdf.dropped` and
records the normalized SDF digest (`provenance.sdf_sha256`; the DATE header is
removed first). The offline check (`rtl/check_gate_report_a2.py`, also run by
`tests/test_post_a2_gate_reports.py`) rejects an input digest mismatch, a
report bound to another route, a route differing from the A2 STA pins and an
annotated run without SDF annotation. `--replay` compares the digest with a
regenerated SDF. These runs do not cover other corners, the 1.62 V setup
failure at 50 ns recorded above, or analog detector behavior.

## N = 3: the nine-bit demo macro

`antifuse_digital_top` is also built at **N = 3**, the nine-bit (3 × 3) Run 3
demo size, through the same flow and library as N = 32; `N`, the netlist path
and the P&R timing margin differ. Its artifacts live apart from the hash-bound
N = 32 set, which they leave untouched: `synth/n3/`, `pnr/n3/`, `sta/n3/` and
the `*_n3` cocotb files. The measured record, with every figure stated next to
the N = 32 one and at its corner, is
[`characterization/REPORT_N3.md`](characterization/REPORT_N3.md) (generated
by `characterization/report_n3.py`, which now only checks it). The route
meets setup and hold at all 15 corners at the 50 ns clock. The
`ss_125C_1v62` corner, which the route committed by #647 failed by 0.429 ns,
is closed by `setup_margin_ns` 6.0 in the N = 3 P&R request, under the
klayout-tools commit pin that carries `2AMLogic/klayout-tools#8464`, with no
RTL change; both the seed sweep that did not close it and the margin bracket
that did are tabulated in the report.

The commands that produced this pre-A2 set follow. Since #820 each of them
except `prove_decode.sh` exits 2 without `--check` (or `--rerun`), because the
set is frozen; the post-A2 N = 3 build takes the same commands with `--a2`
(`rtl/synth/n3/a2/run_synth.sh` for synthesis).

```sh
rtl/synth/n3/run_synth.sh          # klt synthesize with parameters.N = 3
rtl/synth/n3/prove_decode.sh       # Yosys SAT: decoder index 3 selects nothing
rtl/pnr/run_pnr.sh --n3            # same place-and-route, under pnr/n3
rtl/pnr/run_drc.sh --n3            # klt drc on the N = 3 route, under pnr/n3
rtl/pnr/run_lvs.sh --n3            # digital LVS on it, from n3/antifuse_digital_top.lvs.json
rtl/sta/run_sta.sh --n3            # SPEF extraction + 15-corner STA, under sta/n3
PDK_ROOT=~/.ciel rtl/run_gate_sim.sh --n3 [--sdf]  # 21/21 port-level cases
```

The two `--n3` P&R and STA wrappers pin klayout-tools git rev
`e2e4ae09267bb916c90ea90efd49b91fcf6fc91f` (0.9.3.dev6467, the merge that adds
`constraints.setup_margin_ns`; unreleased as of 2026-12-02, latest tag
v0.9.2): 0.8.0 runs a request carrying that field without error and without
applying it, so the pin is what makes the margin real. N = 32 stays on 0.8.0,
and `KLT_CMD` overrides both.

Each takes `--check` (no OpenROAD, no simulator). The suite is
`verification/cocotb/test_antifuse_digital_top_n3.py`: the N = 32 suite is a
pinned input of the committed N = 32 SDF campaign, so it is imported rather
than parameterized in place; `tests/test_cocotb_suite_parity.py` fails on any
case-name drift between the two. `layout/antifuse_macro`, `layout/demo_top` and
`layout/run3_standalone` placed this pre-A2 macro until #820 moved those tops
onto the post-A2 N = 3 build, `synth/n3/a2/` and `pnr/n3/a2/`, which is built and
checked apart from this pre-A2 set
([#820](#the-macro-lef-the-a2-port-check-and-the-post-a2-builds-820)).

### Post-route STA of the post-A2 N = 3 route

`rtl/sta/run_sta.sh --n3 --a2` extracts `pnr/n3/a2/` and times it at 50 ns at
the 15 corners of its P&R report, into `sta/n3/a2/` (extract and STA requests,
SPEF, report, `inputs.sha256`). It uses the `--n3` klayout-tools pin, local
OpenROAD `26Q3-1510-g6cb3f2b704` (the route was made with
`26Q4-1310-g98c6045c72`), an ideal clock, `output_delay_ns: 0` and no input
delay. 807 of 807 design nets are SPEF-annotated at every corner; 15 floating
`clkload*` outputs have no parasitics, and the drivers of `prog_en` and
`pump_en` are partially unannotated. The five first-stage synchronizer
endpoints stay unconstrained (`constraint_completeness` `incomplete`).

| Corner | Setup | Hold | Setup viol. | Hold viol. | Fmax | P&R setup (in-flow) |
|---|---|---|---|---|---|---|
| `ff_125C_1v98` | 37.797 | 1.374 | 0 | 0 | 81.95 | 38.410 |
| `ff_125C_3v60` | 43.545 | 0.673 | 0 | 0 | 154.91 | 43.865 |
| `ff_125C_5v50` | 45.230 | 0.456 | 0 | 0 | 209.66 | 45.471 |
| `ff_n40C_1v98` | 40.837 | 1.045 | 0 | 0 | 109.14 | 41.337 |
| `ff_n40C_3v60` | 45.463 | 0.473 | 0 | 0 | 220.41 | 45.694 |
| `ff_n40C_5v50` | 46.563 | 0.338 | 0 | 0 | 291.00 | 46.739 |
| `ss_125C_1v62` | 2.430 | 5.505 | 0 | 0 | 21.02 | 4.925 |
| `ss_125C_3v00` | 34.341 | 1.752 | 0 | 0 | 63.86 | 35.067 |
| `ss_125C_4v50` | 39.955 | 1.052 | 0 | 0 | 99.55 | 40.424 |
| `ss_n40C_1v62` | 4.944 | 5.098 | 0 | 0 | 22.19 | 7.478 |
| `ss_n40C_3v00` | 38.991 | 1.236 | 0 | 0 | 90.83 | 39.525 |
| `ss_n40C_4v50` | 42.981 | 0.729 | 0 | 0 | 142.47 | 43.331 |
| `tt_025C_1v80` | 30.321 | 2.266 | 0 | 0 | 50.82 | 31.373 |
| `tt_025C_3v30` | 42.146 | 0.850 | 0 | 0 | 127.33 | 42.525 |
| `tt_025C_5v00` | 44.558 | 0.552 | 0 | 0 | 183.75 | 44.831 |

All 15 corners meet setup and hold at 50 ns, with zero max-transition,
max-capacitance, minimum-pulse-width and minimum-period violations. The
in-flow estimate at `ss_125C_1v62` (+4.925 ns) is 2.495 ns optimistic against
the SPEF-annotated +2.430 ns. Propagated-clock STA of this route has not been
run.

The 70 % density trial of this macro (issue #1019, `pnr/n3/a2_u70/`, placed by
no top) is timed the same way by `rtl/sta/run_sta.sh --n3 --a2_u70`, into
`sta/n3/a2_u70/`; `spec/run3-demo-variant.md` states its result.
Its LVS report and GDS pin are replayed by `rtl/pnr/run_lvs.sh --n3 --a2_u70`.

## A2: the post-A2 route (issue #857)

The route under `pnr/` and the STA under `sta/` above are the pre-#639,
pre-A2 macro. They stay as committed: `signoff/manifest.json` pins those
reports under `historical_evidence`, and its graded digital rows cite the
route built here (#820). The current RTL (after
#639 and amendment A2, #780) is built apart from them through the same flow,
library, klayout-tools 0.8.0 pin and the same P&R and STA requests, at the
default parameters (N = 32, `ARM_TIMEOUT` 4096, `READ_SETTLE` 8,
`PUMP_WAIT_EN` 0):

```sh
rtl/synth/a2/run_synth.sh          # klt synthesize on the current RTL
rtl/pnr/run_pnr.sh --a2            # the rtl/pnr request on that netlist, under pnr/a2 (writes the LEF too)
rtl/pnr/run_drc.sh --a2            # klt drc on that route, under pnr/a2
rtl/pnr/run_lvs.sh --a2            # digital LVS on it, from a2/antifuse_digital_top.lvs.json
rtl/sta/run_sta.sh --a2            # SPEF extraction, then 15-corner STA at 50 ns and at 52 ns
```

Each takes `--check` (no OpenROAD, no Yosys re-run); `run_sta.sh --a2 --check`
verifies both STA reports. The pre-A2 sets under `synth/`, `pnr/`, `sta/`,
`pnr/n3/` and `sta/n3/` are untouched, as are the cocotb reports.

| File | What it is |
|---|---|
| `synth/a2/antifuse_digital_top.synth.json`, `synth/a2/antifuse_digital_top.synth.report.json`, `synth/a2/antifuse_digital_top_synth.v` | Synthesis request (the `synth/` one), report and mapped netlist of the post-A2 RTL. `run_synth.sh` asserts that the mapped top carries `bd_detect`, `pump_en` and `pump_ready` before the report and netlist replace the committed pair. |
| `pnr/a2/antifuse_digital_top.pnr.json`, `pnr/a2/antifuse_digital_top.pnr.report.json` | The `pnr/` request with only the netlist path changed, and its response. |
| `pnr/a2/antifuse_digital_top.gds`, `pnr/a2/antifuse_digital_top.def`, `pnr/a2/antifuse_digital_top_routed.v` | Routed GDS, DEF and as-built netlist. |
| `pnr/a2/antifuse_digital_top.lef` | The macro's LEF abstract (#820). |
| `pnr/a2/antifuse_digital_top.lvs.json`, `pnr/a2/antifuse_digital_top.lvs.report.json`, `pnr/a2/antifuse_digital_top.gds.lvs.sha256` | LVS request (the `pnr/` one), its report and its GDS pin (#820). |
| `pnr/a2/antifuse_digital_top.drc.json` | `klt drc` on that GDS (#820). |
| `sta/a2/antifuse_digital_top.extract.json`, `sta/a2/antifuse_digital_top.spef` | Extraction request (the `sta/` one with the GDS and DEF paths changed) and the extracted parasitics. |
| `sta/a2/antifuse_digital_top.sta.json`, `sta/a2/antifuse_digital_top.sta.report.json` | The 50 ns STA request and report: the A2 clock asked for. |
| `sta/a2/antifuse_digital_top.sta.52ns.json`, `sta/a2/antifuse_digital_top.sta.52ns.report.json` | The same request at 52 ns, and its report. |
| `sta/a2/inputs.sha256` | sha256 of GDS, DEF, routed netlist, SPEF, the extract request and both STA requests. |

**Synthesis** (klayout-tools 0.8.0, Yosys 0.67, PDK gf180mcuD, library
`gf180mcu_fd_sc_mcu7t5v0`): 863 instances, 155 of them flip-flops (151
`dffrnq_1`, 4 `dffsnq_1`), area 25286.51 um^2 (sequential 11586.27 um^2), 0
latches, 0 combinational loops, 0 multi-driven nets, ABC critical-path
estimate 13902.08 ps (wire-free, pre-layout; not signoff timing). The pre-A2
pair has 532 instances and 96 flip-flops. With `PUMP_WAIT_EN = 0` the
`pump_ready` synchronizer is constant-propagated away, so this netlist does
not use that input; `pump_en` is a register output.

**Place-and-route** (same flow and OpenROAD `26Q3-1510-g6cb3f2b704` as
above): status `ok`, stage `route`, PDN built, 350 tapcells, 136 endcaps,
2463 fillers, 0 antenna and 0 route DRC violations, die 83399.7 um^2,
40.19 % utilization at route. `klt drc` and LVS on this GDS are the #820
reports beside it ([the fleet run of
2026-12-24](#the-fleet-run-of-2026-12-24)). Its T1 item 2 attestation is
`pnr/a2/antifuse_digital_top.attest.json` (#820), and the synthesis
freshness check is the one the `1.digital` attestation runs
(`signoff/inventories/item-1-digital-a2.json`).

**Post-route STA** (`klt extract --parasitics`, then two `klt sta` requests;
ideal clock, `output_delay_ns: 0`, no input delay, klayout-tools 0.8.0):
885 of 885 design nets are SPEF-annotated at every corner. OpenSTA reports
15 floating `clkload*` outputs without parasitics (7 on the pre-A2 route)
and 2 partially unannotated drivers, the inserted output buffers
`place29/Z` (`prog_en`) and `place30/Z` (`pump_en`); both nets carry a
`*D_NET` block and neither is on the worst setup path. The first-stage
synchronizer inputs `cs_n`, `sclk`, `mosi`, `sense_in` and `bd_detect` stay
unconstrained: 5 endpoints per corner, `timing_status` `constrained` and
`constraint_completeness` `incomplete`, at both clocks. Setup and hold are
the worst slack in ns; violations are path counts; the last column is the
in-flow estimate from the P&R report.

| Corner | Setup | Hold | Setup viol. | Fmax | Setup at 52 ns | Hold at 52 ns | P&R setup (in-flow) |
|---|---|---|---|---|---|---|---|
| `ff_125C_1v98` | 36.905 | 1.365 | 0 | 76.36 | 38.905 | 1.365 | 37.195 |
| `ff_125C_3v60` | 43.088 | 0.663 | 0 | 144.67 | 45.088 | 0.663 | 43.234 |
| `ff_125C_5v50` | 44.889 | 0.453 | 0 | 195.65 | 46.889 | 0.453 | 44.999 |
| `ff_n40C_1v98` | 40.292 | 1.040 | 0 | 103.01 | 42.292 | 1.040 | 40.532 |
| `ff_n40C_3v60` | 45.289 | 0.471 | 0 | 212.28 | 47.289 | 0.471 | 45.421 |
| `ff_n40C_5v50` | 46.451 | 0.336 | 0 | 281.80 | 48.451 | 0.336 | 46.565 |
| `ss_125C_1v62` | -1.798 | 5.483 | 7 | 19.31 | 0.202 | 5.483 | -0.131 |
| `ss_125C_3v00` | 33.165 | 1.739 | 0 | 59.40 | 35.165 | 1.739 | 33.505 |
| `ss_125C_4v50` | 39.267 | 1.047 | 0 | 93.18 | 41.267 | 1.047 | 39.485 |
| `ss_n40C_1v62` | 1.392 | 5.079 | 0 | 20.57 | 3.392 | 5.079 | 3.130 |
| `ss_n40C_3v00` | 38.470 | 1.227 | 0 | 86.73 | 40.470 | 1.227 | 38.725 |
| `ss_n40C_4v50` | 42.789 | 0.726 | 0 | 138.69 | 44.789 | 0.726 | 42.975 |
| `tt_025C_1v80` | 28.998 | 2.255 | 0 | 47.62 | 30.998 | 2.255 | 29.483 |
| `tt_025C_3v30` | 41.755 | 0.841 | 0 | 121.28 | 43.755 | 0.841 | 41.935 |
| `tt_025C_5v00` | 44.343 | 0.548 | 0 | 176.76 | 46.343 | 0.548 | 44.468 |

**20 MHz closes at 14 of 15 corners on the post-A2 route.** At 50 ns, the five 3.3 V-class corners pass and `ss_125C_1v62`
fails setup by 1.798 ns on 7 paths (total negative slack 7.120 ns). The
committed report records the count and the worst path only, so it does not
identify the individual violating paths. The other
14 corners meet 50 ns; the next tightest is `ss_n40C_1v62` at +1.392 ns.
Hold has zero violations at all 15 corners at both clocks (worst +0.336 ns
at `ff_n40C_5v50`), and so do max-transition and max-capacitance. OpenROAD's
in-flow estimate at `ss_125C_1v62` is -0.131 ns; the SPEF-annotated STA is
the record. Fmax is 19.31 MHz at `ss_125C_1v62` (a 51.80 ns period); every
other corner lies above 20 MHz. The 52 ns request, the first
whole-nanosecond period above that limit, meets setup and hold at all 15
corners with +0.202 ns to spare at `ss_125C_1v62`.

Both STA runs use an ideal clock (`clock_mode` `ideal`,
`clock_propagation` null at all 15 corners), so the clock-tree skew is not
in these slacks. The P&R report records 0.60608 ns of route-stage clock
skew, and that aggregate cannot show the slack on the limiting path in
either direction: the netlist puts that path's launch and capture flops on
different clock-tree branches. So 52 ns is an ideal-clock estimate of the
A2 capture's time base on this route, not a qualified silicon clock. It
becomes one only with setup and hold at all 15 corners from the routed
DEF/SPEF under the pinned tool's `constraints.propagated_clock` option; that
run has not been made. The failing corner, `ss_125C_1v62`, is outside the
3.3 V-class `VDD_LOGIC` of `spec/supply-domains-decision.md` row 1; the in-class
`ss_125C_3v00` closes 50 ns by +33.165 ns (Fmax 59.40 MHz), so 52 ns is the
tested ideal-clock period, not a qualified silicon period. 53 ns stays an optional
planning assumption for a 1.8 V-class domain, which is not ratified, and the
silicon operating period stays open pending propagated-clock setup and hold
and a measured operating clock. The +0.202 ns
margin is below that corner's 0.415 ns STA clock skew, so ns figures here carry
no propagated-clock headroom and the cycle counts are the normative ones. The
worst hold slack (+0.336 ns) is under the route's 0.60608 ns skew too; a slower
clock cannot recover hold, so hold is equally unqualified under a propagated
clock. At
52 ns (19.23 MHz): resolution 52 ns, result-valid latency 104 ns, and a programmed
pulse width of 52 ns to 3.40782 ms. The "ns at 20 MHz" figures under
[Time-to-breakdown capture](#time-to-breakdown-capture-amendment-a2-780) are
the RTL bench configuration. `spec/time-to-breakdown-decision.md` §7.4
carries the re-quote; OPEN-D3 stays open for the routed-clock
qualification. As for the pre-A2 route, the 50 ns target is a P&R input, not a
spec value, and the corner set is unchanged.

Zero-delay and nominal-SDF simulation of the A2 routes is in the
[post-A2 gate-level runs](#post-a2-routes-both-builds-zero-delay-and-sdf-820); other corners and
routes with `PUMP_WAIT_EN = 1` remain open. A propagated-clock
hold violation in the selected supply class requires a timing fix at any
clock rate. A timing-driven re-route to recover setup at `ss_125C_1v62`
would depend on a 20 MHz requirement at that corner and a propagated-clock
setup failure there on the existing route.
