# Routed antifuse digital macro at N = 3 (nine-bit demo)

`antifuse_digital_top` rebuilt with `N = 3`, the nine-bit (3 × 3) Run 3 demo size, through the same `klt` flow, library and requests as the characterized N = 32 macro (klayout-tools 0.8.0, OpenROAD, PDK `gf180mcuD`, `gf180mcu_fd_sc_mcu7t5v0`); only `N` and the netlist path differ. Every figure below is a measurement of that one route, stated with the corner it was measured at. **No scaling claim is made beyond what was run.** The 50 ns `clk` target and the zero output delay are the P&R inputs chosen for N = 32 (issue #446), not ratified spec values, and the 3.3 V-class `VDD_LOGIC` assumption still excludes the two 1.62 V corners (OI-1). The N = 32 figures are read from the committed N = 32 reports and are unchanged by this work.

## Area and implementation: N = 3 next to N = 32

Geometry is PVT-independent; the only corner-dependent implementation inputs are the optimization liberty (`ss_125C_1v62`, both designs) and the interconnect corner of the route checks (`nom`).

| Quantity | N = 3 | N = 32 |
|---|---:|---:|
| Synthesized instances | 405 | 532 |
| Synthesized cell area (µm²) | 12,793.6256 | 15,893.2480 |
| Core area at route (µm²) | 35,931.0 | 44,211.3 |
| Die area at route (µm²) | 44,601.2 | 54,333.3 |
| Utilization at route (%) | 40.40 | 40.62 |
| Routed wirelength (µm) | 16,740 | 24,912 |
| Route DRC / antenna violations | 0 / 0 | 0 / 0 |
| Tapcells / endcaps placed | 175 / 96 | 220 / 106 |

Both routes use 35 % target utilization, a 10 µm core margin and seed 1, so the die shrinks with the cell count rather than with the array: the register file is unchanged and only the address registers and decoders narrow.

## Post-route STA at the 15 P&R corners (ideal clock, SPEF-annotated, 50 ns `clk`)

`klt sta` times the fixed routed geometry with the extracted SPEF at every corner of the P&R report. 421 of 421 design nets are annotated at every corner (`annotation_complete` true); 7 floating `clkload*` outputs carry no parasitics, as at N = 32. The four first-stage asynchronous endpoints of the `cs_n`, `sclk`, `mosi` and `sense_in` synchronizers are unconstrained by request at every corner (`u_regs/_682_/D, u_regs/_685_/D, u_regs/_688_/D, u_regs/_690_/D`), so `constraint_completeness` is `incomplete` while `timing_status` is `constrained`.

**Setup is not met at every corner.** `ss_125C_1v62` fails setup: worst slack -0.429 ns on 3 paths (TNS -0.832 ns), worst path `u_regs/_634_/Q` → `u_regs/_637_/D`. A 50.43 ns period or slower meets that corner (Fmax 19.83 MHz); the in-flow P&R estimate read the same corner at +0.972 ns, because OpenROAD repairs against its pre-extraction RC estimate and the extracted SPEF adds delay to the register-to-register comparator chain. The other 14 corners meet setup and hold. This is recorded as measured, not closed: the N = 3 route is not timing-clean at a corner the N = 32 route closes, and the bounded sweep of #646 below did not close it. Hold, max-transition and max-capacitance are clean at all 15 corners (worst hold +0.337 ns at `ff_n40C_5v50`).

Slack columns are the worst slack in ns, violation columns are path counts, and the last column is the in-flow estimate from the P&R report (pre-extraction). Power is `klt sta`'s engine-default activity estimate with SPEF parasitics.

| Liberty corner | Setup (ns) | Hold (ns) | Setup viol. | Hold viol. | Fmax (MHz) | Power (mW) | P&R setup (in-flow) |
|---|---:|---:|---:|---:|---:|---:|---:|
| `ff_125C_1v98` | +37.483 | +1.370 | 0 | 0 | 79.8914 | 0.2823 | +37.730 |
| `ff_125C_3v60` | +43.611 | +0.669 | 0 | 0 | 156.521 | 0.9728 | +43.738 |
| `ff_125C_5v50` | +45.369 | +0.454 | 0 | 0 | 215.922 | 2.3282 | +45.467 |
| `ff_n40C_1v98` | +40.878 | +1.042 | 0 | 0 | 109.624 | 0.2663 | +41.075 |
| `ff_n40C_3v60` | +45.759 | +0.472 | 0 | 0 | 235.781 | 0.933 | +45.847 |
| `ff_n40C_5v50` | +46.891 | +0.337 | 0 | 0 | 321.668 | 2.2547 | +46.959 |
| `ss_125C_1v62` | -0.429 | +5.491 | 3 | 0 | 19.83 | 0.1761 | +0.972 |
| `ss_125C_3v00` | +34.745 | +1.747 | 0 | 0 | 65.553 | 0.6618 | +35.047 |
| `ss_125C_4v50` | +40.522 | +1.049 | 0 | 0 | 105.505 | 1.5328 | +40.703 |
| `ss_n40C_1v62` | +1.940 | +5.086 | 0 | 0 | 20.8074 | 0.1744 | +3.813 |
| `ss_n40C_3v00` | +39.669 | +1.233 | 0 | 0 | 96.7963 | 0.6373 | +39.899 |
| `ss_n40C_4v50` | +43.710 | +0.727 | 0 | 0 | 158.977 | 1.4884 | +43.856 |
| `tt_025C_1v80` | +29.813 | +2.260 | 0 | 0 | 49.5371 | 0.2205 | +30.282 |
| `tt_025C_3v30` | +42.496 | +0.848 | 0 | 0 | 133.267 | 0.7824 | +42.649 |
| `tt_025C_5v00` | +44.961 | +0.551 | 0 | 0 | 198.463 | 1.8557 | +45.065 |

## Bounded place-and-route sweep (#646)

A sweep of five attempts of the P&R request at the same 50 ns ideal clock and zero output delay, gated on this SPEF-annotated STA, did not close `ss_125C_1v62`: the budget for the first decision block ran out with best -0.125 ns (attempt 2), so the committed route is kept; the 2026-12-01 operator ruling in #646 keeps the 50 ns target (no corner excluded) and directs a re-run against the klayout-tools release carrying 2AMLogic/klayout-tools#8464 followed, if `ss_125C_1v62` still fails, by restructuring the two `or4_4` stages on the limiting path. The committed route counts as attempt 1 and is read from the committed reports; the other rows are transcribed from the issue's attempt log because their artifacts were not kept. Every trial changed only the seed, except attempt 3, which also asked for 45 % utilization; that changed nothing, because the die is already at the floorplan minimum (211.19 um square at 35 %), so the seed was the only effective delta in every trial.

Slack columns are at `ss_125C_1v62`: the in-flow setup is the P&R report's route-stage estimate, the extracted setup and TNS are this report's SPEF-annotated figures, and "not recorded" marks a figure whose trial report did not survive. Every attempt failed on the same path, `u_regs/_634_/Q` → `u_regs/_637_/D`, and was otherwise clean: hold, max-transition and max-capacitance at all 15 corners, every design net SPEF-annotated, zero route DRC and antenna violations.

| Attempt | Request delta | In-flow setup (ns) | Extracted setup (ns) | Setup TNS (ns) | Setup paths | Artifacts |
|---:|---|---:|---:|---:|---:|---|
| 1 | seed 1, 35 % | +0.972 | -0.429 | -0.832 | 3 | committed route |
| 2 | seed 2, 35 % | not recorded | -0.125 | -0.125 | 1 | issue report, artifacts discarded |
| 3 | seed 3, 45 % | +1.386 | -0.505 | -0.505 | 1 | trial, artifacts not kept |
| 4 | seed 4, 35 % | +1.319 | -0.504 | -0.504 | 1 | trial, artifacts not kept |
| 5 | seed 5, 35 % | +1.359 | -0.508 | -0.508 | 1 | trial, artifacts not kept |

Seeds 3, 4 and 5 land within 0.004 ns of each other, so the limiting path does not move with placement: a per-stage reading of the committed route at this corner shows nine register-to-register stages with at most 0.05 pF of load on any of them, the two `or4_4` stages at about 8.7 ns each, and the extracted SPEF adding about 4 ns spread over all nine (more capacitance, and slower slews compounding through the chain). The pinned flow (klayout-tools 0.8.0) repairs setup only against the placement-stage estimate, carries no setup margin and never repairs against the global-route estimate or the extracted SPEF; that gap is fixed upstream in 2AMLogic/klayout-tools#8464 and the pin in this repo has not yet been bumped.

## Functional verification

The port-only suite passes **21/21** cases zero-delay (bench clock 10 ns) and **21/21** SDF-annotated at the 50 ns clock with the nominal `tt_025C_1v80` delay file, with the same 21 case names as the N = 32 suite. Nine cases that name array indices are re-derived from the DUT's one-hot width and twelve are imported unchanged from the N = 32 module, which is a pinned input of the N = 32 SDF campaign and is left byte-identical (why: the docstring of `verification/cocotb/test_antifuse_digital_top_n3.py`; `tests/test_cocotb_suite_parity.py` fails on any case-name drift). Out-of-range addresses 3..255 are rejected with `PROTOCOL_ERROR` (`out_of_range_row_col_rejected`). Decoder index 3, which fits the two-bit port but is unreachable through the registers, is proven to select nothing on the synthesized netlist by `rtl/synth/n3/prove_decode.sh` (Yosys `sat -prove` over all `en` × `idx`, 5/5) and at RTL by `verification/run_decode.sh` (N = 3 configuration, 8 checks).

The SDF run is partial annotation, the same scope as the N = 32 nominal run: Icarus dropped 821 conditional IOPATH expressions and 120 IFNONE edge paths before annotating and logged 89 TIMINGCHECK diagnostics. The pass covers the arcs Icarus annotated and is a single-corner functional check at the STA clock, not a timing signoff.

## Evidence inputs

| Input | SHA-256 |
|---|---|
| `rtl/synth/n3/antifuse_digital_top.synth.report.json` | `d3338573ccddb52a8ef196ab5378e06fecd0702d0eb57aabb02a8f2733f7e19e` |
| `rtl/synth/n3/antifuse_digital_top.synth.json` | `cdf5a9d3a91972d355617dc6e459e11255d4f7ad04f56b95a7a6d01c736bd934` |
| `rtl/synth/n3/antifuse_digital_top_synth.v` | `51827bd1e6bb88bebb411da68ebce2312e25e18661c88f1adc50cbb3253b491f` |
| `rtl/pnr/n3/antifuse_digital_top.pnr.report.json` | `c21bdf4e25ccc6911cd06727da5968b035caa75c11b30409423ff17d21fe10e0` |
| `rtl/pnr/n3/antifuse_digital_top.pnr.json` | `d8795409b0833fc22c485a48ee1d8cb2ff41b6a83eb7bc5207097753e81bde12` |
| `rtl/sta/n3/antifuse_digital_top.sta.report.json` | `ed1dd03870b1cbbe14f91ceb0fe4ca91c1c58f80eff6c45cd8a6eccb345c8a78` |
| `rtl/sta/n3/antifuse_digital_top.sta.json` | `0b6fa616549d1e4268a8e3ba17ad236e4a3a80ef925b41e2b3fa0c9eb10180c3` |
| `rtl/sta/n3/antifuse_digital_top.sdf.json` | `6589f7e7ac41cea7581b499a12b974fb834f2e61bbc922ead88e803c5e5663c0` |
| `verification/cocotb/report_digital_top_n3.json` | `e8e1874f694ddf53c60bfe4549bcacae2b4f6c457349afc813dc7e53acf01fe8` |
| `verification/cocotb/request_digital_top_n3.json` | `eecd27b3751caa49387de4d352dcb6387c89d8448d4d39a249ba0f9c937db032` |
| `verification/cocotb/report_digital_top_sdf_n3.json` | `10766afe8bc3462151fed9cc592c9d3dc617a21ba8b88b68fb2767d96cf2d92b` |
| `verification/cocotb/request_digital_top_sdf_n3.json` | `d049a0de1bbbeeb7d041bac592a0abb491d8b92510ee2b782daf7f50c472b9a7` |
| `verification/cocotb/test_antifuse_digital_top_n3.py` | `49692263ff5803d1f7bb3794f2514a71d1e7eec53542a0cc61d1393a30611e51` |
| `rtl/pnr/n3/antifuse_digital_top.gds` | `c4d8273b225ce94bfb194e9e2439249e539af2892e5c14af8d6cd93fffb17714` |
| `rtl/pnr/n3/antifuse_digital_top.def` | `187a0544c206be661a2f319082c6791c0e7d6f85a9ee4323156e99eae8f62a75` |
| `rtl/pnr/n3/antifuse_digital_top_routed.v` | `6f040fa6cf4639ff9a25763384586912fe1fd490c9cc5dc5c736cbc1d07e2164` |
| `rtl/sta/n3/antifuse_digital_top.spef` | `0cfe0e2d0deba72fca087c32c7b0ae534732e3e8896aeb8da9b2e398d8a4f974` |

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
