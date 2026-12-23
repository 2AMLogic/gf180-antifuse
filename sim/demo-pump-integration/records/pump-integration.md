# Record: HV Pump and External-Fallback Integration on Extracted `demo_analog` (#639)

## Provenance and Working Contract

- **Working contract**: PR #640 at `cf2ff73d` (operator ruling 2026-12-02, round `20261201-r23`, option 1). Light-load `VPP` at leg input: **9.50–9.70 V** (9.60 V nominal; optional adjustable 9.65–9.85 V; clamp ≤ 10.0 V). The **1.8 mA** switched-load current is a disputed ballast-only hard-short bound: every figure sized from it is **PROVISIONAL**.
- **Pinned supplier candidate**: `2AMLogic/gf180-charge-pump` issue #147, PR #173 at `dfb683c7f5c4a82b87b9f593fb4a76e45887e0fa` (`design/charge_pump_hv.spice`, sha256 `c320153119bfa88c7d512f51d904fcfa216375b89018f7c050e0ba03f2cfa6d8`). Subcircuit: `.subckt charge_pump_hv vdd vss en vout pgood`.
- **Extracted #634 analog assembly**: `layout/demo_analog/pex/extracted.spice` (sha256 `23cfc2f278e56955dc5ef64c1c85dbfd9bb37b9f76c2c713c17f70f917b559d0`). Topology: **BL-driven** (`VPP -> XMSW (pfet_06v0) -> XRB -> BLG_I -> pg_n06 -> BL_1 -> M_acc (nfet_06v0) -> CN -> XC1 -> PL_1 -> pg_n06 -> PLG_I = VSS`). The **driven array node** in this routed topology is `BLG_I` / `BL_1` / `CN` (not `PL_r`).
- **Intended pin mapping** (one supply connected at a time to #634's single `VPP` terminal).
  - Pump mode: `antifuse_digital_top.pump_en -> charge_pump_hv.en`, `charge_pump_hv.pgood -> antifuse_digital_top.pump_ready`, `charge_pump_hv.vout -> demo_analog.VPP` ([Metal5 pin](../../../layout/demo_analog/README.md#interface)).
  - External F1 fallback transient: bare bonded `VPP` pad -> `demo_analog.VPP`, with the pump omitted as in the #636 assembly. The separate backfeed bench connects the disabled pump to the fixture and fails the 50 µA limit.
- **Forced transactions**. The hookup decks drive `EN`, `PROG_EN` and `READ_EN` independently and hold the selected row and column active. They monitor `PGOOD`. Ready-gated programming still needs verification with the controller in the bench.
- **Execution**: 40/40 units passed across 5 PVT sentinel corners (backend `batch`, engine `ngspice` 47, klt `0.10.0`, job `klt-sim-d592c533e58e, klt-sim-e1471d9e6db1, klt-sim-1814ca9a4051, klt-sim-09c4f3ec0cb0, klt-sim-85bc49d8c0a8, klt-sim-21564e1d049e, klt-sim-6210e8df8d8c, klt-sim-3da796025ec3, klt-sim-847c5dffc442, klt-sim-3d8baada3698`, `gf180mcuD` open_pdks `f6eeac7dad085ffcc829ccfd721f7b4ce39edcf7`).

## Separation of Evidence Classes

1. **Demonstrated supply delivery**: `VPP` at #634's leg input (`vpp_pre`, `vpp_hold_min`, `vpp_rec_6p4`), `PGOOD`, backfeed current into disabled `charge_pump_hv`, and switched-load droop/recovery.
2. **Device-limit failures**: 6.0 V terminal-pair exceedances on `demo_legs`'s switch (`XMSW`), shifter (`XMLSP1/2`, `XMLSN1/2`), read switch (`rsw`), plus the candidate pump's own reported forward body-junction exceedance.
3. **Screening-threshold exceedance, not a device-limit failure**: the read clamp (`XMCL`, `nfet_03v3`) exceeds the campaign's 3.3 V comparison limit on `db` (drain-to-bulk) in 11 of 25 hookup cases; its worst peak is **4.0334 V** drain-to-bulk (`pump_ride_b1m_vbd9`, `high_hot`). For a junction pair that 3.3 V figure is a screening threshold: OI-11 (`spec/supply-domains-decision.md#oi-11`) leaves the clamp's reverse drain-junction rating open, so this record cites no junction limit and claims no device-limit failure for `XMCL`.
4. **Modeled cell behavior (CONDITIONAL on `assumed` / sensitivity breakdown parameters)**: `af_breakdown` state (`st_end`), selected-cell current `isel`, and readback `RDATA`. Nothing here is measured silicon.

## 1. Loaded Transient on Extracted `demo_analog` (Startup -> Switch-On -> Breakdown -> Hold -> Recovery -> Settle -> Read)

Timeline: `EN` rises at 0.1 µs; light-load `VPP` sampled once at 1.2 µs (an endpoint sample inside the 6.4 µs earliest ARM-to-FIRE interval; the ≤ 0.34 µs startup figure belongs to the pump's own source characterization conditions and is not measured by this single sample); `PROG_EN` high 1.30–3.00 µs (1.5 µs flat = 30 clk at 20 MHz, 100 ns C-infinity edges); driven array node (`BLG_I`, `BL_1`, `CN`) sampled once at +400 ns (`READ_SETTLE`, 3.40 µs; an endpoint voltage, not a settling time); recovery `VPP` checked at +6.4 µs (9.40 µs); `READ_EN` asserted 9.50–9.90 µs and `RDATA` sampled at 9.80 µs.

| Bench | Corner | `VPP` pre (1.2 µs) | `VPP` hold min | `VPP` rec (+6.4 µs) | `BL_1` mid | `BL_1` +400 ns | `I_sel` peak | `st_end` | `RDATA` | Worst 6 V leg pair | `XMCL` peak (3.3 V screening) |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---|---:|
| `pump_vdd_b1m_vbd9` | `nominal` | 8.543 V | 8.451 V | 8.509 V | 2.467 V | 2.441 V | 43.43 µA | 0.00 | -0.00 V | **lsp1.gb 9.69 V** | 2.92 V |
| `pump_vdd_b1m_vbd9` | `low_line` | 8.708 V | 8.488 V | 8.701 V | 2.170 V | 2.152 V | 42.21 µA | 0.00 | -0.00 V | **lsp1.gb 8.85 V** | 2.64 V |
| `pump_vdd_b1m_vbd9` | `release` | 8.846 V | 8.680 V | 8.860 V | 2.082 V | 2.065 V | 38.55 µA | 0.00 | -0.00 V | **lsp1.gb 9.21 V** | 2.47 V |
| `pump_vdd_b1m_vbd9` | `high_cold` | 8.261 V | 8.123 V | 8.323 V | 2.770 V | 2.739 V | 45.09 µA | 0.00 | -0.00 V | **lsp1.gs 10.22 V** | 3.25 V |
| `pump_vdd_b1m_vbd9` | `high_hot` | 8.529 V | 8.332 V | 8.507 V | 2.702 V | 2.680 V | 51.57 µA | 0.00 | -0.00 V | **lsp1.gb 9.91 V** | 3.51 V |
| `pump_ride_b1m_vbd9` | `nominal` | 8.541 V | 8.448 V | 8.535 V | 8.617 V | 6.970 V | 43.43 µA | 0.00 | -0.00 V | **lsp1.gb 9.70 V** | 3.49 V |
| `pump_ride_b1m_vbd9` | `low_line` | 8.710 V | 8.487 V | 8.700 V | 8.648 V | 6.916 V | 42.21 µA | 0.00 | -0.00 V | **lsp1.gb 8.85 V** | 3.21 V |
| `pump_ride_b1m_vbd9` | `release` | 8.847 V | 8.672 V | 8.864 V | 8.818 V | 7.030 V | 38.55 µA | 0.00 | -0.00 V | **lsp1.gb 9.21 V** | 3.07 V |
| `pump_ride_b1m_vbd9` | `high_cold` | 8.257 V | 8.139 V | 8.324 V | 8.291 V | 6.849 V | 45.09 µA | 0.00 | -0.00 V | **lsp1.gb 10.22 V** | 3.82 V |
| `pump_ride_b1m_vbd9` | `high_hot` | 8.529 V | 8.346 V | 8.514 V | 8.509 V | 6.892 V | 51.57 µA | 0.00 | -0.00 V | **lsp1.gb 9.91 V** | 4.03 V |
| `pump_ride_b1m_vbd8` | `nominal` | 8.541 V | 8.236 V | 8.599 V | 5.670 V | 0.000 V | 325.45 µA | 1.00 | 3.30 V | **lsp1.gb 9.70 V** | 3.44 V |
| `pump_ride_b1m_vbd8` | `low_line` | 8.710 V | 8.231 V | 8.692 V | 6.146 V | -0.002 V | 245.84 µA | 1.00 | 2.97 V | **lsp1.gb 8.85 V** | 3.17 V |
| `pump_ride_b1m_vbd8` | `release` | 8.847 V | 8.459 V | 8.840 V | 5.785 V | -0.001 V | 277.64 µA | 1.00 | 2.97 V | **lsp1.gb 9.21 V** | 3.01 V |
| `pump_ride_b1m_vbd8` | `high_cold` | 8.257 V | 7.976 V | 8.314 V | 5.299 V | -0.000 V | 425.05 µA | 1.00 | 3.63 V | **lsp1.gb 10.22 V** | 3.81 V |
| `pump_ride_b1m_vbd8` | `high_hot` | 8.529 V | 8.168 V | 8.447 V | 6.279 V | 0.000 V | 276.46 µA | 1.00 | 3.63 V | **lsp1.gb 9.91 V** | 4.03 V |
| `ext_vpp9p6_ride_b1m_vbd9` | `nominal` | 9.600 V | 9.600 V | 9.600 V | 6.545 V | -0.001 V | 368.27 µA | 1.00 | 3.31 V | **lsp2.gd 10.41 V** | 3.48 V |
| `ext_vpp9p6_ride_b1m_vbd9` | `low_line` | 9.600 V | 9.600 V | 9.600 V | 7.132 V | -0.000 V | 275.89 µA | 1.00 | 2.98 V | **rsw.gs 10.36 V** | 3.20 V |
| `ext_vpp9p6_ride_b1m_vbd9` | `release` | 9.600 V | 9.600 V | 9.600 V | 6.535 V | -0.003 V | 302.98 µA | 1.00 | 2.98 V | **lsp2.gd 10.45 V** | 3.01 V |
| `ext_vpp9p6_ride_b1m_vbd9` | `high_cold` | 9.600 V | 9.600 V | 9.600 V | 6.313 V | -0.000 V | 454.84 µA | 1.00 | 3.63 V | **sw.gd 10.65 V** | 3.80 V |
| `ext_vpp9p6_ride_b1m_vbd9` | `high_hot` | 9.600 V | 9.600 V | 9.600 V | 7.325 V | 0.000 V | 308.59 µA | 1.00 | 3.62 V | **lsp2.gd 10.32 V** | 4.03 V |
| `ext_vpp9p6_vdd_b1m_vbd9` | `nominal` | 9.600 V | 9.600 V | 9.600 V | 2.556 V | 2.501 V | 4.79 µA | 0.00 | -0.00 V | **rsw.gs 10.42 V** | 2.89 V |
| `ext_vpp9p6_vdd_b1m_vbd9` | `low_line` | 9.600 V | 9.600 V | 9.600 V | 2.281 V | 2.238 V | 4.85 µA | 0.00 | -0.00 V | **rsw.gs 10.41 V** | 2.62 V |
| `ext_vpp9p6_vdd_b1m_vbd9` | `release` | 9.600 V | 9.600 V | 9.600 V | 2.163 V | 2.115 V | 4.40 µA | 0.00 | 0.00 V | **rsw.gs 10.44 V** | 2.44 V |
| `ext_vpp9p6_vdd_b1m_vbd9` | `high_cold` | 9.600 V | 9.600 V | 9.600 V | 2.879 V | 2.822 V | 4.86 µA | 0.00 | -0.00 V | **rsw.gs 10.41 V** | 3.23 V |
| `ext_vpp9p6_vdd_b1m_vbd9` | `high_hot` | 9.600 V | 9.600 V | 9.600 V | 2.853 V | 2.810 V | 5.68 µA | 0.00 | -0.00 V | **rsw.gs 10.38 V** | 3.50 V |

### Leg and Cell Terminal-Pair Peaks (Worst Sentinel Corner per Bench)

| Bench | `XMSW` (6 V) | `XMLSP1/2` (6 V) | `XMLSN1/2` (6 V) | `rsw` (6 V) | `XMCL` (3.3 V screening) | Cell `ox` peak | Cell `bc`/`cj` peak | Cell `gb` peak |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| `pump_vdd_b1m_vbd9` | **8.92 V** | **10.22 V** | **10.19 V** | **8.93 V** | **3.51 V** | 2.69 V | 2.69 V | 3.74 V |
| `pump_ride_b1m_vbd9` | **8.92 V** | **10.22 V** | **10.19 V** | **8.89 V** | **4.03 V** | 8.89 V | 8.89 V | 12.16 V |
| `pump_ride_b1m_vbd8` | **8.91 V** | **10.22 V** | **10.19 V** | **8.81 V** | **4.03 V** | 8.78 V | 8.78 V | 12.07 V |
| `ext_vpp9p6_ride_b1m_vbd9` | **10.65 V** | **10.45 V** | **10.44 V** | **10.36 V** | **4.03 V** | 9.67 V | 9.67 V | 13.23 V |
| `ext_vpp9p6_vdd_b1m_vbd9` | **9.91 V** | **10.44 V** | **10.42 V** | **10.44 V** | **3.50 V** | 2.74 V | 2.74 V | 3.67 V |

Key findings from the loaded transients:
- **Leg-input `VPP` transient maximum**. Transient peaks exceeded the 10.0 V clamp in 3 of 25 hookup cases.
  - `pump_vdd_b1m_vbd9` at `high_cold` peaked at **10.2252 V**. The 1.2 µs sample was 8.26081 V.
  - `pump_ride_b1m_vbd9` at `high_cold` peaked at **10.2222 V**. The 1.2 µs sample was 8.25710 V.
  - `pump_ride_b1m_vbd8` at `high_cold` peaked at **10.2222 V**. The 1.2 µs sample was 8.25710 V.
- **Voltage-miss case (`pump_ride_b1m_vbd9`)**. The 1.2 µs light-load `VPP` samples measured **8.257–8.847 V** against the 9.50–9.70 V supply band. At `high_cold`, the rail peaked at 10.2222 V and the selected-cell oxide peaked at 8.3560 V. Across the five corners the oxide peaks were **8.356–8.893 V**. In 5 of 5 corners the oxide stayed below the modeled 9.0 V breakdown threshold and the cell remained intact under `ride` drive. The largest absolute `RDATA` readback was 7.6 µV.
- **Candidate pump through breakdown (`pump_ride_b1m_vbd8`)**: against the assumed 8.0 V model (`bd_ebd = 1.0e9 V/m`), the candidate pump breaks down the cell (`st_end = 1.00`, `RDATA = VDD`), reads `|BL_1|` below 2 mV at the single +400 ns sample (an endpoint; no in-band entry or stay time is measured, so no settling time is claimed), and its single `VPP` sample at +6.4 µs reads 8.314–8.840 V, below the 9.50 V contract floor (one endpoint, no timed crossing, so recovery time is not established); however, 6 V leg devices (`XMSW`, `XMLSP1/2`, `XMLSN1/2`, `rsw`) reach **8.35–10.22 V** (well over 6.0 V, with transient shifter peaks over 10 V at `high_cold`) and the read clamp `XMCL` reaches 4.03 V on drain-to-bulk, over the 3.3 V screening threshold in 3 of 5 corners, a screening hit and not a device-limit failure.
- **External F1 fallback at 9.60 V**. The forced `ride` bench (`ext_vpp9p6_ride_b1m_vbd9`) breaks down the modeled 9.0 V cell (`st_end = 1.00`, `RDATA = VDD`, `I_sel` peak 276–455 µA). An ideal source forces `VDDH_I = VDD + VPP` during the program plateau (13.23 V at `high_cold`), where selected-cell gate-to-bulk peaks at 13.2315 V. A realizable fallback still needs a driver that delivers the selector bias within device limits. With `VDDH_I = VDD` (`ext_vpp9p6_vdd_b1m_vbd9`), the `pg_n06` pass gate drops `BL_1` to 2.16–2.88 V and the cell stays intact (`st_end = 0.00`). Both benches exceed the 6.0 V device limit. `ext_vpp9p6_ride_b1m_vbd9` peaks at **10.6472 V** on `sw` (gd) at `high_cold`, 4.6472 V over the limit. `ext_vpp9p6_vdd_b1m_vbd9` peaks at **10.4367 V** on `rsw` (gs) at `release`, 4.4367 V over the limit. In the `VDDH_I = VDD` bench, all three column-selector drains (`X$68`, `X$71`, `X$74`) are at 9.60 V on `BLG_I` and exceed the 6 V drain-to-body limit. At 2.15 µs in the nominal corner, the estimated drain-to-gate differences are 9.60 V, 6.30 V and 9.60 V respectively, using the sampled `BLG_I` and nominal gate levels. The ideal external source fixes the pre-pulse, hold and +6.4 µs `VPP` at 9.60 V by construction. These benches characterize the downstream leg and cell response at that applied bias.
- **Driven array node at +400 ns**. The routed `BLG_I` and `BL_1` have no active pull-down between `PROG_EN` falling and `READ_EN` rising. Programmed cells had a maximum `|BL_1|` of 3.12 mV. Intact cells retained 2.07–7.03 V on `BL_1`.

## 2. Disabled-Pump Backfeed (`EN = 0`) and Idle Constraint

Working contract §6 requires backfeed **≤ 50 µA at 10.0 V** with `EN = 0`, and `spec/leg-design-record.md` §1 item 1 requires idle `VPP ≥ VDD` whenever the program leg is OFF.

| Corner | `I_backfeed` @ 10.0 V (9.5 µs) | `I_backfeed` @ 10.0 V (peak, 1–10 µs) | 9.5 µs sample vs. 50 µA | `I_backfeed` @ 6.0 V (9.5 µs) | Open `VOUT` (9.5 µs) | Open-output `I_DD` (9.5 µs) |
|---|---:|---:|---|---:|---:|---:|
| `nominal` | **26079.4 µA** | 26218.3 µA | **FAIL** | 196.2 µA | 0.1943 V | 0.610 mA |
| `low_line` | **14489.4 µA** | 14511.4 µA | **FAIL** | 175.1 µA | 0.2456 V | 0.467 mA |
| `release` | **18940.9 µA** | 19125.8 µA | **FAIL** | 140.8 µA | 0.2970 V | 0.397 mA |
| `high_cold` | **37638.7 µA** | 38107.1 µA | **FAIL** | 229.3 µA | 0.1033 V | 0.861 mA |
| `high_hot` | **16410.1 µA** | 17707.2 µA | **FAIL** | 218.7 µA | 0.2071 V | 0.719 mA |

At 9.5 µs the 10.0 V F1 pad supplied **14.49–37.64 mA** to the disabled pump, exceeding the 50 µA limit at every sentinel corner. At 6.0 V the same sample gives **140.8–229.3 µA**. `VAM10` and `VAM6` measure total port current. The nominal 80 kΩ and 620 kΩ dividers account for about 85 µA at 6 V by Ohm's law. The biased output shunt (`xsh2`) may also contribute. The bench does not measure individual branch currents.

At 9.5 µs, the pump alone with `EN = 0` and an open output draws `I_DD` of 0.40–0.86 mA. Its `VOUT` is **0.1033–0.2970 V**, below `VDD` in every corner. A 10 V series isolation switch could block backfeed. The leg-side `VPP` would then depend on its idle bias path while F1 is undriven. Compliance with `VPP ≥ VDD` (`spec/leg-design-record.md` §1 item 1) remains open for an assembled shared-rail circuit.

## 3. Switched-Load Comparison: PROVISIONAL 1.8 mA Hard-Short Bound vs. 45-Corner PL-Driven C1 Evidence

Per the 2026-12-02 operator ruling, every figure derived from the **1.8 mA** ballast-only hard-short bound (`9.85 V / 5476 Ω`, ff/125 °C) is **PROVISIONAL** and carried alongside the repo's 45-corner PL-driven C1 evidence (`sim/program-bias-scheme/records/20261028-024025-84a7179.md`, 112.7 µA max at 1.1× typ 9.9 V; `20261015-100043-ff07fee.md`, 102.0 µA max at 1.1× 8.8 V; `20261028-024305-84a7179.md`, 105.8 µA max at 1.1× 7.7 V — limited by minimum-geometry `nfet_06v0` access-device saturation at `WL = 3.3 V` in series with the ideal ballast, post-breakdown hold phase).

Load waveform (both load benches): the current rises from 1.500 µs to full current at 1.510 µs (10 ns edge), holds full current for **12.740 µs** (to 14.250 µs; 254.8 cycles at 20 MHz) and is back at zero at 14.260 µs (10 ns edge). Its half-current points are 12.750 µs apart (255 cycles at 20 MHz); the full-current plateau is one edge shorter. `vout_hold_min` and `pgood_min` span 1.500–14.260 µs, both edges included, and `vout_rec_6p4` is sampled at 20.66 µs, 6.4 µs after the current reaches zero. The minima in this section apply to this waveform.

| Corner | Pre-load `VOUT` | **PROVISIONAL 1.8 mA** hold min | **PROVISIONAL 1.8 mA** +6.4 µs rec | **PROVISIONAL 1.8 mA** `PGOOD` min | **PL-driven C1 112.7 µA** hold min | **PL-driven C1 112.7 µA** +6.4 µs rec | **PL-driven C1 112.7 µA** `PGOOD` min |
|---|---:|---:|---:|---:|---:|---:|---:|
| `nominal` | 8.669 V | **6.775 V** | 8.632 V | -0.002 V | 8.397 V | 8.587 V | 2.779 V |
| `low_line` | 8.680 V | **4.386 V** | 8.642 V | -0.001 V | 8.404 V | 8.665 V | 2.855 V |
| `release` | 8.763 V | **5.636 V** | 8.823 V | -0.001 V | 8.613 V | 8.860 V | 2.840 V |
| `high_cold` | 8.303 V | **7.051 V** | 8.325 V | -0.002 V | 8.115 V | 8.282 V | 2.722 V |
| `high_hot` | 8.443 V | **6.238 V** | 8.484 V | -0.002 V | 8.295 V | 8.521 V | 2.796 V |

At the **PROVISIONAL** 1.8 mA ballast-only hard-short load, the candidate pump collapses well below its 8 V floor (`vout_hold_min` = **4.386–7.051 V**, `PGOOD` drops to ≈ 0 V across every sentinel), whereas at the 45-corner PL-driven C1 access-limited current (112.7 µA) `vout_hold_min` holds **8.115–8.613 V** with `PGOOD ≥ 2.722 V` and its single `VPP` sample at +6.4 µs reads **8.282–8.860 V**, below the 9.50 V contract floor at every sentinel. One endpoint sample does not establish a recovery time; an earlier-recovery claim needs a defined voltage band and a timed crossing. Rerun these switched-load checks when #638 ratifies the final load current.
