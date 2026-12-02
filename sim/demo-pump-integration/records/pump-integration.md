# Record: HV Pump and External-Fallback Integration on Extracted `demo_analog` (#639)

## Provenance and Working Contract

- **Working contract**: PR #640 at `cf2ff73d` (operator ruling 2026-12-02, round `20261201-r23`, option 1). Light-load `VPP` at leg input: **9.50–9.70 V** (9.60 V nominal; optional adjustable 9.65–9.85 V; clamp ≤ 10.0 V). The **1.8 mA** switched-load current is a disputed ballast-only hard-short bound: every figure sized from it is **PROVISIONAL**.
- **Pinned supplier candidate**: `2AMLogic/gf180-charge-pump` issue #147, PR #173 at `dfb683c7f5c4a82b87b9f593fb4a76e45887e0fa` (`design/charge_pump_hv.spice`, sha256 `c320153119bfa88c7d512f51d904fcfa216375b89018f7c050e0ba03f2cfa6d8`). Subcircuit: `.subckt charge_pump_hv vdd vss en vout pgood`.
- **Extracted #634 analog assembly**: `layout/demo_analog/pex/extracted.spice` (sha256 `91e923aff4d9cbd0cbc23e3b8184d55eeb1d9959d653afe07abd271239bae872`). Topology: **BL-driven** (`VPP -> XMSW (pfet_06v0) -> XRB -> BLG_I -> pg_n06 -> BL_1 -> M_acc (nfet_06v0) -> CN -> XC1 -> PL_1 -> pg_n06 -> PLG_I = VSS`). The **driven array node** in this routed topology is `BLG_I` / `BL_1` / `CN` (not `PL_r`).
- **Pin mapping (one supply connected at a time to #634's single `VPP` terminal)**:
  - Pump mode: `antifuse_digital_top.pump_en -> charge_pump_hv.en`, `charge_pump_hv.pgood -> antifuse_digital_top.pump_ready`, `charge_pump_hv.vout -> demo_analog.VPP` (Metal5 pin at `(19.64, 472.57)` µm).
  - External F1 fallback mode: `charge_pump_hv.en = 0` (or pump omitted in the #636 handoff assembly), bare bonded `VPP` pad -> `demo_analog.VPP`.
- **Execution**: 40/40 units passed across 5 PVT sentinel corners (backend `batch`, engine `ngspice` 47, klt `0.9.0`, job `klt-sim-684b967a10e6, klt-sim-2d5294445263`).

## Separation of Evidence Classes

1. **Demonstrated supply delivery**: `VPP` at #634's leg input (`vpp_pre`, `vpp_hold_min`, `vpp_rec_6p4`), `PGOOD`, backfeed current into disabled `charge_pump_hv`, and switched-load droop/recovery.
2. **Device-limit failures**: 6.0 V terminal-pair exceedances on `demo_legs`'s switch (`XMSW`), shifter (`XMLSP1/2`, `XMLSN1/2`), read switch (`rsw`), and 3.3 V exceedances on read clamp (`XMCL`), plus the candidate pump's own reported forward body-junction exceedance.
3. **Modeled cell behavior (CONDITIONAL on `assumed` / sensitivity breakdown parameters)**: `af_breakdown` state (`st_end`), selected-cell current `isel`, and readback `RDATA`. Nothing here is measured silicon.

## 1. Loaded Transient on Extracted `demo_analog` (Startup -> Switch-On -> Breakdown -> Hold -> Recovery -> Settle -> Read)

Timeline: `EN` rises at 0.1 µs; light-load `VPP` sampled at 1.2 µs (after pump settle ≤ 0.34 µs, inside the 6.4 µs earliest ARM-to-FIRE interval); `PROG_EN` high 1.30–3.00 µs (1.5 µs flat = 30 clk at 20 MHz, 100 ns C-infinity edges); driven array node (`BLG_I`, `BL_1`, `CN`) checked at +400 ns (`READ_SETTLE`, 3.40 µs); recovery `VPP` checked at +6.4 µs (9.40 µs); `READ_EN` asserted 9.50–9.90 µs and `RDATA` sampled at 9.80 µs.

| Bench | Corner | `VPP` pre (1.2 µs) | `VPP` hold min | `VPP` rec (+6.4 µs) | `BL_1` mid | `BL_1` +400 ns | `I_sel` peak | `st_end` | `RDATA` | Worst 6 V leg pair | `XMCL` peak (3.3 V) |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---|---:|
| `pump_vdd_b1m_vbd9` | `nominal` | 8.549 V | 8.451 V | 8.613 V | 2.469 V | 2.443 V | 43.43 µA | 0.00 | -0.00 V | **lsp1.gb 9.70 V** | 2.92 V |
| `pump_vdd_b1m_vbd9` | `low_line` | 8.704 V | 8.493 V | 8.704 V | 2.170 V | 2.152 V | 42.21 µA | 0.00 | -0.00 V | **lsp1.gb 8.85 V** | 2.64 V |
| `pump_vdd_b1m_vbd9` | `release` | 8.840 V | 8.678 V | 8.859 V | 2.080 V | 2.062 V | 38.55 µA | 0.00 | -0.00 V | **lsp1.gb 9.21 V** | 2.47 V |
| `pump_vdd_b1m_vbd9` | `high_cold` | 8.253 V | 8.129 V | 8.322 V | 2.770 V | 2.739 V | 45.09 µA | 0.00 | -0.00 V | **lsp2.ds 10.23 V** | 3.25 V |
| `pump_vdd_b1m_vbd9` | `high_hot` | 8.544 V | 8.343 V | 8.510 V | 2.703 V | 2.681 V | 51.57 µA | 0.00 | -0.00 V | **lsp1.gb 9.91 V** | 3.51 V |
| `pump_ride_b1m_vbd9` | `nominal` | 8.547 V | 8.448 V | 8.639 V | 8.617 V | 6.970 V | 43.43 µA | 0.00 | -0.00 V | **lsp1.gb 9.71 V** | 3.49 V |
| `pump_ride_b1m_vbd9` | `low_line` | 8.712 V | 8.492 V | 8.706 V | 8.654 V | 6.918 V | 42.21 µA | 0.00 | -0.00 V | **lsp1.gb 8.85 V** | 3.21 V |
| `pump_ride_b1m_vbd9` | `release` | 8.842 V | 8.669 V | 8.860 V | 8.822 V | 7.029 V | 38.55 µA | 0.00 | -0.00 V | **lsp1.gb 9.21 V** | 3.07 V |
| `pump_ride_b1m_vbd9` | `high_cold` | 8.265 V | 8.125 V | 8.325 V | 8.297 V | 6.850 V | 45.09 µA | 0.00 | -0.00 V | **lsp1.gs 10.23 V** | 3.82 V |
| `pump_ride_b1m_vbd9` | `high_hot` | 8.542 V | 8.334 V | 8.511 V | 8.509 V | 6.896 V | 51.57 µA | 0.00 | -0.00 V | **lsp1.gb 9.90 V** | 4.03 V |
| `pump_ride_b1m_vbd8` | `nominal` | 8.547 V | 8.240 V | 8.608 V | 5.665 V | 0.000 V | 325.06 µA | 1.00 | 3.30 V | **lsp1.gb 9.71 V** | 3.44 V |
| `pump_ride_b1m_vbd8` | `low_line` | 8.712 V | 8.226 V | 8.705 V | 6.150 V | -0.001 V | 246.06 µA | 1.00 | 2.97 V | **lsp1.gb 8.85 V** | 3.17 V |
| `pump_ride_b1m_vbd8` | `release` | 8.842 V | 8.462 V | 8.838 V | 5.790 V | -0.001 V | 277.44 µA | 1.00 | 2.97 V | **lsp1.gb 9.21 V** | 3.01 V |
| `pump_ride_b1m_vbd8` | `high_cold` | 8.265 V | 7.974 V | 8.325 V | 5.295 V | -0.002 V | 423.29 µA | 1.00 | 3.63 V | **lsp1.gs 10.23 V** | 3.82 V |
| `pump_ride_b1m_vbd8` | `high_hot` | 8.542 V | 8.167 V | 8.454 V | 6.276 V | 0.000 V | 274.40 µA | 1.00 | 3.63 V | **lsp1.gb 9.90 V** | 4.03 V |
| `ext_vpp9p6_ride_b1m_vbd9` | `nominal` | 9.600 V | 9.600 V | 9.600 V | 6.545 V | -0.001 V | 368.27 µA | 1.00 | 3.31 V | **lsp2.gd 10.41 V** | 3.48 V |
| `ext_vpp9p6_ride_b1m_vbd9` | `low_line` | 9.600 V | 9.600 V | 9.600 V | 7.132 V | -0.000 V | 275.89 µA | 1.00 | 2.98 V | **rsw.gs 10.36 V** | 3.20 V |
| `ext_vpp9p6_ride_b1m_vbd9` | `release` | 9.600 V | 9.600 V | 9.600 V | 6.535 V | -0.003 V | 302.97 µA | 1.00 | 2.98 V | **lsp2.gd 10.45 V** | 3.01 V |
| `ext_vpp9p6_ride_b1m_vbd9` | `high_cold` | 9.600 V | 9.600 V | 9.600 V | 6.313 V | -0.000 V | 454.74 µA | 1.00 | 3.63 V | **sw.gd 10.65 V** | 3.80 V |
| `ext_vpp9p6_ride_b1m_vbd9` | `high_hot` | 9.600 V | 9.600 V | 9.600 V | 7.325 V | 0.000 V | 308.59 µA | 1.00 | 3.62 V | **lsp2.gd 10.32 V** | 4.03 V |
| `ext_vpp9p6_vdd_b1m_vbd9` | `nominal` | 9.600 V | 9.600 V | 9.600 V | 2.556 V | 2.501 V | 4.79 µA | 0.00 | -0.00 V | **rsw.gs 10.42 V** | 2.89 V |
| `ext_vpp9p6_vdd_b1m_vbd9` | `low_line` | 9.600 V | 9.600 V | 9.600 V | 2.281 V | 2.238 V | 4.85 µA | 0.00 | -0.00 V | **rsw.gs 10.41 V** | 2.62 V |
| `ext_vpp9p6_vdd_b1m_vbd9` | `release` | 9.600 V | 9.600 V | 9.600 V | 2.163 V | 2.115 V | 4.40 µA | 0.00 | 0.00 V | **rsw.gs 10.44 V** | 2.44 V |
| `ext_vpp9p6_vdd_b1m_vbd9` | `high_cold` | 9.600 V | 9.600 V | 9.600 V | 2.879 V | 2.822 V | 4.86 µA | 0.00 | -0.00 V | **rsw.gs 10.41 V** | 3.23 V |
| `ext_vpp9p6_vdd_b1m_vbd9` | `high_hot` | 9.600 V | 9.600 V | 9.600 V | 2.853 V | 2.810 V | 5.68 µA | 0.00 | -0.00 V | **rsw.gs 10.38 V** | 3.50 V |

### Leg and Cell Terminal-Pair Peaks (Worst Sentinel Corner per Bench)

| Bench | `XMSW` (6 V) | `XMLSP1/2` (6 V) | `XMLSN1/2` (6 V) | `rsw` (6 V) | `XMCL` (3.3 V) | Cell `ox` peak | Cell `bc`/`cj` peak | Cell `gb` peak |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| `pump_vdd_b1m_vbd9` | **8.92 V** | **10.23 V** | **10.19 V** | **8.92 V** | **3.51 V** | 2.69 V | 2.69 V | 3.74 V |
| `pump_ride_b1m_vbd9` | **8.92 V** | **10.23 V** | **10.19 V** | **8.89 V** | **4.03 V** | 8.89 V | 8.89 V | 12.16 V |
| `pump_ride_b1m_vbd8` | **8.92 V** | **10.23 V** | **10.19 V** | **8.80 V** | **4.03 V** | 8.78 V | 8.78 V | 12.07 V |
| `ext_vpp9p6_ride_b1m_vbd9` | **10.65 V** | **10.45 V** | **10.44 V** | **10.36 V** | **4.03 V** | 9.67 V | 9.68 V | 13.23 V |
| `ext_vpp9p6_vdd_b1m_vbd9` | **9.91 V** | **10.44 V** | **10.42 V** | **10.44 V** | **3.50 V** | 2.74 V | 2.74 V | 3.67 V |

Key findings from the loaded transients:
- **Voltage-miss case (`pump_ride_b1m_vbd9`)**: across all 5 sentinel corners the candidate pump delivers light-load `VPP` of **8.265–8.842 V** (below the working contract's 9.50–9.70 V band), so against sourced typ `V_bd = 9.0 V` breakdown never occurs (`st_end = 0.00`, `RDATA = 0`) even under `ride` selector drive.
- **Candidate pump through breakdown (`pump_ride_b1m_vbd8`)**: against the assumed 8.0 V model (`bd_ebd = 1.0e9 V/m`), the candidate pump breaks down the cell (`st_end = 1.00`, `RDATA = VDD`), settles `BL_1` below 2 mV within 400 ns, and recovers within 6.4 µs; however, 6 V leg devices (`XMSW`, `XMLSP1/2`, `XMLSN1/2`, `rsw`) reach **8.36–10.23 V** (well over 6.0 V, with transient shifter peaks over 10 V at `high_cold`) and `XMCL` reaches 4.03 V (> 3.3 V).
- **External F1 fallback at working contract (`ext_vpp9p6_ride_b1m_vbd9` vs `ext_vpp9p6_vdd_b1m_vbd9`)**: external 9.60 V breaks down the 9.0 V typ cell under `ride` drive (`st_end = 1.00`, `RDATA = VDD`, `I_sel` peak 276–455 µA), whereas under 6 V-safe `VDDH_I = VDD` the `pg_n06` pass gate threshold-drops `BL_1` to 2.16–2.88 V (`st_end = 0.00`). In **both** cases the 6 V switch, shifter, and read switch experience up to **10.65 V** (> 6.0 V limit by > 4.6 V): **the proposed 10 V clamp alone cannot establish device compliance**.
- **Driven array node (`BLG_I`/`BL_1`/`CN`) settling inside `READ_SETTLE` (400 ns)**: in the routed BL-driven topology, `BLG_I` and `BL_1` have no active pull-down between `PROG_EN` falling and `READ_EN` rising — when the cell breaks down (`st_end = 1`), the filament discharges `BL_1` to ≤ 3 mV inside 400 ns; when the cell remains intact (`st_end = 0`), `BL_1` remains charged at 2.06–7.03 V at +400 ns until `READ_EN` closes `read_leg` `XMSW`.

## 2. Disabled-Pump Backfeed (`EN = 0`) and Idle Constraint

Working contract §6 requires backfeed **≤ 50 µA at 10.0 V** with `EN = 0`, and `spec/leg-design-record.md` §1 item 1 requires idle `VPP ≥ VDD` whenever the program leg is OFF.

| Corner | `I_backfeed` @ 10.0 V (SS) | `I_backfeed` @ 10.0 V (peak) | vs. 50 µA limit | `I_backfeed` @ 6.0 V (SS) | Open `VOUT` (`EN=0`) | `I_DD` (`EN=0`) |
|---|---:|---:|---|---:|---:|---:|
| `nominal` | **26079.4 µA** | 26218.3 µA | **FAIL** | 196.2 µA | 0.1943 V | 0.610 mA |
| `low_line` | **14489.4 µA** | 14511.4 µA | **FAIL** | 175.1 µA | 0.2456 V | 0.467 mA |
| `release` | **18940.9 µA** | 19125.8 µA | **FAIL** | 140.8 µA | 0.2970 V | 0.397 mA |
| `high_cold` | **37638.7 µA** | 38107.1 µA | **FAIL** | 229.3 µA | 0.1033 V | 0.861 mA |
| `high_hot` | **16410.1 µA** | 17707.2 µA | **FAIL** | 218.7 µA | 0.2071 V | 0.719 mA |

Direct connection of `charge_pump_hv` (`dfb683c7`) to the F1 external `VPP` pad **fails** the 50 µA @ 10 V backfeed limit at every sentinel corner: because the bandgap and output shunt (`xsh2`) remain biased when `EN = 0` (`I_DD` = 0.40–0.86 mA), the active shunt clamp sinks **14.49–37.64 mA** at 10.0 V (290×–753× the 50 µA limit). Even at 6.0 V (below the 8.5 V clamp threshold), the shunt and PGOOD resistor dividers draw **140.8–229.3 µA** (2.8×–4.6× the 50 µA limit). Its open-circuit `EN = 0` idle `VOUT` (**0.1033–0.2970 V**) also violates `spec/leg-design-record.md` §1 item 1 (`VPP ≥ VDD`). Sharing the `VPP` rail between the pump and F1 therefore requires either an on-die 10 V series isolation switch (`pg_n10` + `ls_hv10`) or an upstream pump revision with high-Z EN-low output that settles ≥ VDD.

## 3. Switched-Load Comparison: PROVISIONAL 1.8 mA Hard-Short Bound vs. 45-Corner PL-Driven C1 Evidence

Per the 2026-12-02 operator ruling, every figure derived from the **1.8 mA** ballast-only hard-short bound (`9.85 V / 5476 Ω`, ff/125 °C) is **PROVISIONAL** and carried alongside the repo's 45-corner PL-driven C1 evidence (`sim/program-bias-scheme/records/20261028-024025-84a7179.md`, 112.7 µA max at 1.1× typ 9.9 V; `20261015-100043-ff07fee.md`, 102.0 µA max at 1.1× 8.8 V; `20261028-024305-84a7179.md`, 105.8 µA max at 1.1× 7.7 V — limited by minimum-geometry `nfet_06v0` access-device saturation at `WL = 3.3 V` in series with the ideal ballast, post-breakdown hold phase).

| Corner | Pre-load `VOUT` | **PROVISIONAL 1.8 mA** hold min | **PROVISIONAL 1.8 mA** +6.4 µs rec | **PROVISIONAL 1.8 mA** `PGOOD` min | **PL-driven C1 112.7 µA** hold min | **PL-driven C1 112.7 µA** +6.4 µs rec | **PL-driven C1 112.7 µA** `PGOOD` min |
|---|---:|---:|---:|---:|---:|---:|---:|
| `nominal` | 8.669 V | **6.775 V** | 8.632 V | -0.002 V | 8.397 V | 8.587 V | 2.779 V |
| `low_line` | 8.680 V | **4.386 V** | 8.642 V | -0.001 V | 8.404 V | 8.665 V | 2.855 V |
| `release` | 8.763 V | **5.636 V** | 8.823 V | -0.001 V | 8.613 V | 8.860 V | 2.840 V |
| `high_cold` | 8.303 V | **7.051 V** | 8.325 V | -0.002 V | 8.115 V | 8.282 V | 2.722 V |
| `high_hot` | 8.443 V | **6.238 V** | 8.484 V | -0.002 V | 8.295 V | 8.521 V | 2.796 V |

At the **PROVISIONAL** 1.8 mA ballast-only hard-short load, the candidate pump collapses well below its 8 V floor (`vout_hold_min` = **4.386–7.051 V**, `PGOOD` drops to ≈ 0 V across every sentinel), whereas at the 45-corner PL-driven C1 access-limited current (112.7 µA) `vout_hold_min` holds **8.115–8.613 V** with `PGOOD ≥ 2.722 V` and recovers to **8.282–8.860 V** well inside 6.4 µs. Rerun these switched-load checks when #638 ratifies the final load current.
