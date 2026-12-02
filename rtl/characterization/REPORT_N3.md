# Routed antifuse digital macro at N = 3 (nine-bit demo)

`antifuse_digital_top` rebuilt with `N = 3`, the nine-bit (3 × 3) Run 3 demo size, through the `klt` flow, library and requests of the characterized N = 32 macro; only `N`, the netlist path and the `setup_margin_ns` that closes `ss_125C_1v62` (below) differ. Synthesis used klayout-tools 0.8.0 as at N = 32; place and route and the STA ran on klayout-tools `0.9.3.dev6467+ge2e4ae09267b` (git rev `e2e4ae09267b`, OpenROAD `26Q3-1510-g6cb3f2b704`, PDK `gf180mcuD`, `gf180mcu_fd_sc_mcu7t5v0`). Every figure below is a measurement of that one route, stated with the corner it was measured at. **No scaling claim is made beyond what was run.** The 50 ns `clk` target and the zero output delay are the P&R inputs chosen for N = 32 (issue #446), not ratified spec values, and the 3.3 V-class `VDD_LOGIC` assumption still excludes the two 1.62 V corners (OI-1). The N = 32 figures are read from the committed N = 32 reports and are unchanged by this work.

## Area and implementation: N = 3 next to N = 32

Geometry is PVT-independent; the only corner-dependent implementation inputs are the optimization liberty (`ss_125C_1v62`, both designs) and the interconnect corner of the route checks (`nom`).

| Quantity | N = 3 | N = 32 |
|---|---:|---:|
| Synthesized instances | 405 | 532 |
| Synthesized cell area (µm²) | 12,793.6256 | 15,893.2480 |
| Core area at route (µm²) | 35,931.0 | 44,211.3 |
| Die area at route (µm²) | 44,601.2 | 54,333.3 |
| Utilization at route (%) | 40.71 | 40.62 |
| Routed wirelength (µm) | 16,743 | 24,912 |
| Route DRC / antenna violations | 0 / 0 | 0 / 0 |
| Tapcells / endcaps placed | 175 / 96 | 220 / 106 |

Both routes use 35 % target utilization, a 10 µm core margin and seed 1, so the die shrinks with the cell count rather than with the array: the register file is unchanged and only the address registers and decoders narrow. The N = 3 request additionally sets `setup_margin_ns` 6.0 (below), which leaves the die at the same floorplan minimum.

## Post-route STA at the 15 P&R corners (ideal clock, SPEF-annotated, 50 ns `clk`)

`klt sta` times the fixed routed geometry with the extracted SPEF at every corner of the P&R report. 421 of 421 design nets are annotated at every corner (`annotation_complete` true); 7 floating `clkload*` outputs carry no parasitics, as at N = 32. The four first-stage asynchronous endpoints of the `cs_n`, `sclk`, `mosi` and `sense_in` synchronizers are unconstrained by request at every corner (`u_regs/_682_/D, u_regs/_685_/D, u_regs/_688_/D, u_regs/_690_/D`), so `constraint_completeness` is `incomplete` while `timing_status` is `constrained`.

**Setup is met at every corner.** The tightest setup slack is +3.304 ns at `ss_125C_1v62`, on the register-to-register path `u_regs/_672_/Q` → `u_regs/_648_/D`, with zero violating paths; the in-flow P&R estimate read the same corner at +4.638 ns. Before the re-run below the route committed by #647 read -0.429 ns there on 3 paths, because OpenROAD repairs against its placement-stage RC estimate and the extracted SPEF adds delay to the register-to-register comparator chain; the request now carries `setup_margin_ns` 6.0 and the corner closes with no RTL change. Hold, max-transition and max-capacitance are clean at all 15 corners (worst hold +0.337 ns at `ff_n40C_5v50`).

Slack columns are the worst slack in ns, violation columns are path counts, and the last column is the in-flow estimate from the P&R report (pre-extraction). Power is `klt sta`'s engine-default activity estimate with SPEF parasitics.

| Liberty corner | Setup (ns) | Hold (ns) | Setup viol. | Hold viol. | Fmax (MHz) | Power (mW) | P&R setup (in-flow) |
|---|---:|---:|---:|---:|---:|---:|---:|
| `ff_125C_1v98` | +38.410 | +1.370 | 0 | 0 | 86.2804 | 0.2844 | +38.843 |
| `ff_125C_3v60` | +44.126 | +0.669 | 0 | 0 | 170.255 | 0.98 | +44.295 |
| `ff_125C_5v50` | +45.724 | +0.454 | 0 | 0 | 233.871 | 2.346 | +45.827 |
| `ff_n40C_1v98` | +41.538 | +1.042 | 0 | 0 | 118.177 | 0.2681 | +41.870 |
| `ff_n40C_3v60` | +46.044 | +0.472 | 0 | 0 | 252.769 | 0.9399 | +46.161 |
| `ff_n40C_5v50` | +46.993 | +0.337 | 0 | 0 | 332.548 | 2.2722 | +47.079 |
| `ss_125C_1v62` | +3.304 | +5.491 | 0 | 0 | 21.4153 | 0.177 | +4.638 |
| `ss_125C_3v00` | +35.798 | +1.747 | 0 | 0 | 70.4116 | 0.6666 | +36.313 |
| `ss_125C_4v50` | +41.170 | +1.049 | 0 | 0 | 113.253 | 1.5441 | +41.475 |
| `ss_n40C_1v62` | +5.864 | +5.086 | 0 | 0 | 22.6572 | 0.1754 | +7.748 |
| `ss_n40C_3v00` | +40.329 | +1.233 | 0 | 0 | 103.404 | 0.6418 | +40.659 |
| `ss_n40C_4v50` | +43.904 | +0.727 | 0 | 0 | 164.039 | 1.4994 | +44.071 |
| `tt_025C_1v80` | +31.238 | +2.260 | 0 | 0 | 53.3002 | 0.222 | +31.988 |
| `tt_025C_3v30` | +43.012 | +0.848 | 0 | 0 | 143.109 | 0.7881 | +43.271 |
| `tt_025C_5v00` | +45.264 | +0.551 | 0 | 0 | 211.141 | 1.8696 | +45.394 |

## Closing `ss_125C_1v62` (#646)

The route committed by #647 failed setup at `ss_125C_1v62` by 0.429 ns on 3 paths at the same 50 ns clock. Two rulings on #646 kept that clock and excluded no corner: the first directed a bounded place-and-route sweep, the second, once that sweep was spent, a re-run with the klayout-tools build carrying 2AMLogic/klayout-tools#8464 and, only if that failed, a restructuring of the limiting path. The re-run closed the corner. No synthesis or RTL change was made, so N = 32 is untouched.

### Bounded seed sweep (first ruling, klayout-tools 0.8.0)

A sweep of five attempts of the P&R request at the same 50 ns ideal clock and zero output delay, gated on this SPEF-annotated STA, did not close `ss_125C_1v62`: the budget ran out with best -0.125 ns (attempt 2). The rows are transcribed from the issue's attempt log because their artifacts were not kept. Every trial changed only the seed, except attempt 3, which also asked for 45 % utilization; that changed nothing, because the die is already at the floorplan minimum (211.19 um square at 35 %), so the seed was the only effective delta in every trial.

Slack columns are at `ss_125C_1v62`: the in-flow setup is the P&R report's route-stage estimate, the extracted setup and TNS are the SPEF-annotated figures, and "not recorded" marks a figure whose trial report did not survive.

| Attempt | Request delta | In-flow setup (ns) | Extracted setup (ns) | Setup TNS (ns) | Setup paths | Artifacts |
|---:|---|---:|---:|---:|---:|---|
| 1 | seed 1, 35 % | +0.972 | -0.429 | -0.832 | 3 | route committed by #647 |
| 2 | seed 2, 35 % | not recorded | -0.125 | -0.125 | 1 | issue report, artifacts discarded |
| 3 | seed 3, 45 % | +1.386 | -0.505 | -0.505 | 1 | trial, artifacts not kept |
| 4 | seed 4, 35 % | +1.319 | -0.504 | -0.504 | 1 | trial, artifacts not kept |
| 5 | seed 5, 35 % | +1.359 | -0.508 | -0.508 | 1 | trial, artifacts not kept |

Seeds 3, 4 and 5 land within 0.004 ns of each other, so the limiting path does not move with placement: a per-stage reading of that route at this corner showed nine register-to-register stages with at most 0.05 pF of load on any of them, the two `or4_4` stages at about 8.7 ns each, and the extracted SPEF adding about 4 ns spread over all nine (more capacitance, and slower slews compounding through the chain). klayout-tools 0.8.0 repairs setup only against the placement-stage estimate, carries no setup margin and never repairs against the global-route estimate or the extracted SPEF; that gap is 2AMLogic/klayout-tools#8464.

### Setup-margin re-run (second ruling, klayout-tools 0.9.3.dev6467+ge2e4ae09267b)

`rtl/pnr/run_pnr.sh --n3` and `rtl/sta/run_sta.sh --n3` pin klayout-tools git rev `e2e4ae09267bb916c90ea90efd49b91fcf6fc91f` (0.9.3.dev6467+ge2e4ae09267b, PR #8476, the merge that adds `constraints.setup_margin_ns` to `repair_timing`); no tagged release carried it on 2026-12-02 (latest v0.9.2), and N = 32 stays on 0.8.0. klayout-tools 0.8.0 runs a request carrying that field without error and without applying it (no `timing_repair` block, so the route would fall back to the baseline above), which is why the pin is part of the result and `measure()` requires the echo. With the margin, `repair_timing -setup_margin` treats that much slack at the repair corner as the target instead of zero, still against the placement-stage estimate; the reported slack is measured against the true clock. Three values were run, each changing only `setup_margin_ns` at seed 1 and 35 % utilization. The committed route is the 6.0 ns row, and its figures are checked against the committed P&R and STA reports.

Slack columns are at `ss_125C_1v62`: the place-stage WNS is the P&R report's `place` entry, the basis `repair_timing` decided against; the in-flow setup is its route-stage estimate and the extracted setup and TNS are this report's SPEF-annotated figures.

| `setup_margin_ns` | Place-stage WNS (ns) | In-flow setup (ns) | Extracted setup (ns) | Setup TNS (ns) | Setup paths | Artifacts |
|---:|---:|---:|---:|---:|---:|---|
| 4.0 | +3.935 | +0.972 | -0.392 | -0.425 | 2 | trial, artifacts not kept |
| 5.0 | +3.935 | +2.562 | +0.762 | 0.000 | 0 | trial, artifacts not kept |
| 6.0 | +6.280 | +4.638 | +3.304 | 0.000 | 0 | committed route |

At 4.0 ns the resizer found 3 endpoints below the margin, upsized 5 gates and stopped short of it (`RSZ-0062`, unable to repair all): the original worst path `u_regs/_634_/Q` → `u_regs/_637_/D` was relieved, but a second register-to-register path, `u_regs/_672_/Q → u_regs/_648_/D`, held the corner at -0.392 ns. At 5.0 ns 8 endpoints qualified and the corner met at +0.762 ns. At 6.0 ns 16 qualified, and the resizer's changes to the netlist are all commutative-input swaps or size-ups: 12 instances upsized (7 `dffrnq_1` → `dffrnq_2`, including `u_regs/_634_`, 3 `nor4_1` → `nor4_2`, one `aoi211_1` → `aoi211_2` and one `nor3_1` → `nor3_2`) and 2 pin swaps, which moved the late-arriving input of `or4_4` `u_regs/_529_` from `A4` to `A1` and exchanged the inputs of `xnor2_1` `u_regs/_531_`. That pin swap is the OR-tree rebalance the ruling reserved for the step after this one, done by the resizer: the place-stage WNS rose from 2.873 ns (the route committed by #647) to 6.280 ns and the extracted slack at `ss_125C_1v62` to +3.304 ns, with the instance count unchanged at 420. The endpoint counts are from the OpenROAD place-stage logs of the three runs; the netlist changes are read from the committed routed Verilog against the #647 route.

## Functional verification

The port-only suite passes **21/21** cases zero-delay (bench clock 10 ns) and **21/21** SDF-annotated at the 50 ns clock with the nominal `tt_025C_1v80` delay file, with the same 21 case names as the N = 32 suite. Nine cases that name array indices are re-derived from the DUT's one-hot width and twelve are imported unchanged from the N = 32 module, which is a pinned input of the N = 32 SDF campaign and is left byte-identical (why: the docstring of `verification/cocotb/test_antifuse_digital_top_n3.py`; `tests/test_cocotb_suite_parity.py` fails on any case-name drift). Out-of-range addresses 3..255 are rejected with `PROTOCOL_ERROR` (`out_of_range_row_col_rejected`). Decoder index 3, which fits the two-bit port but is unreachable through the registers, is proven to select nothing on the synthesized netlist by `rtl/synth/n3/prove_decode.sh` (Yosys `sat -prove` over all `en` × `idx`, 5/5) and at RTL by `verification/run_decode.sh` (N = 3 configuration, 8 checks).

The SDF run is partial annotation, the same scope as the N = 32 nominal run: Icarus dropped 821 conditional IOPATH expressions and 120 IFNONE edge paths before annotating and logged 89 TIMINGCHECK diagnostics. The pass covers the arcs Icarus annotated and is a single-corner functional check at the STA clock, not a timing signoff.

## Evidence inputs

| Input | SHA-256 |
|---|---|
| `rtl/synth/n3/antifuse_digital_top.synth.report.json` | `d3338573ccddb52a8ef196ab5378e06fecd0702d0eb57aabb02a8f2733f7e19e` |
| `rtl/synth/n3/antifuse_digital_top.synth.json` | `cdf5a9d3a91972d355617dc6e459e11255d4f7ad04f56b95a7a6d01c736bd934` |
| `rtl/synth/n3/antifuse_digital_top_synth.v` | `51827bd1e6bb88bebb411da68ebce2312e25e18661c88f1adc50cbb3253b491f` |
| `rtl/pnr/n3/antifuse_digital_top.pnr.report.json` | `90f4733b92638b8e408144d91b96ef55e11816962a33f48744a6d15234215480` |
| `rtl/pnr/n3/antifuse_digital_top.pnr.json` | `336e1717fae06d2532de36f48790763b0e931ec3be4ca5e926edee0bc506d7db` |
| `rtl/sta/n3/antifuse_digital_top.sta.report.json` | `e1bdb845bf8e9fbc3126b6f12248c19c5abfa3ca5cc8618804e74cc3ceddb6bf` |
| `rtl/sta/n3/antifuse_digital_top.sta.json` | `0b6fa616549d1e4268a8e3ba17ad236e4a3a80ef925b41e2b3fa0c9eb10180c3` |
| `rtl/sta/n3/antifuse_digital_top.sdf.json` | `6589f7e7ac41cea7581b499a12b974fb834f2e61bbc922ead88e803c5e5663c0` |
| `verification/cocotb/report_digital_top_n3.json` | `aad41dc0c23083929df4771791ffb9d60d17a7c10382c89cec4fc17d72661e03` |
| `verification/cocotb/request_digital_top_n3.json` | `eecd27b3751caa49387de4d352dcb6387c89d8448d4d39a249ba0f9c937db032` |
| `verification/cocotb/report_digital_top_sdf_n3.json` | `76788e45d2fb8984991e72355bd8a5dce29006d16ec24a955c3b8dc953b1c0f3` |
| `verification/cocotb/request_digital_top_sdf_n3.json` | `d049a0de1bbbeeb7d041bac592a0abb491d8b92510ee2b782daf7f50c472b9a7` |
| `verification/cocotb/test_antifuse_digital_top_n3.py` | `49692263ff5803d1f7bb3794f2514a71d1e7eec53542a0cc61d1393a30611e51` |
| `rtl/pnr/n3/antifuse_digital_top.gds` | `d0db62952e34ecc2f4bce8f3ca532d8d8d20a418643eb4f79662348b349c237c` |
| `rtl/pnr/n3/antifuse_digital_top.def` | `bd5451c189659044e4679072328bac9a64fb7662e95a261f3de0428817f7a956` |
| `rtl/pnr/n3/antifuse_digital_top_routed.v` | `2e9f7acd82079765a8f36b22c5f0410db431602531b538a5590f8faed43e6712` |
| `rtl/sta/n3/antifuse_digital_top.spef` | `eb9b2bc7550763fd3c1c4a22f4e6135fcd0e0069233a666b735c005e6d68b0bb` |

## Reproduction

From the repository root. `PDK_ROOT` names the pinned PDK install where two are present.

```sh
rtl/synth/n3/run_synth.sh && rtl/synth/n3/prove_decode.sh
rtl/pnr/run_pnr.sh --n3
rtl/sta/run_sta.sh --n3
PDK_ROOT=~/.ciel rtl/run_gate_sim.sh --n3 && PDK_ROOT=~/.ciel rtl/run_gate_sim.sh --n3 --sdf
python3 rtl/characterization/report_n3.py --write
```

Freshness checks that need no OpenROAD and no simulator: `rtl/synth/n3/run_synth.sh --check`, `rtl/pnr/run_pnr.sh --n3 --check`, `rtl/sta/run_sta.sh --n3 --check`, `rtl/run_gate_sim.sh --n3 --check`, `python3 rtl/characterization/report_n3.py`.
