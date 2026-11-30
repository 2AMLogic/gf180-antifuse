# Requirement Record (PROPOSED): Loaded VPP Envelope and Fallback for the Nine-Bit Demo

**Status**: PROPOSED -- for operator ratification through the normal PR hold
(`ratification-ee` and `ratification-market`). Relaxes and amends no
ratified line. The demo-only amendment it accompanies sits in
`spec/program-voltage-decision.md` under its own `Status: proposed` heading.
The 32 × 32 characterization die keeps its ratified bench supply
(`spec/program-voltage-decision.md`, unchanged for that die).
**Date**: 2026-11-30
**Scope**: Issue #638, part of #637. The electrical contract an on-die
program-voltage generator must meet at the program-leg input of the Run 3
nine-bit demo (Region I only), the pump footprint budget, and the fallback
when the pump misses its voltage. Pump topology and layout belong to the
supplier (`2AMLogic/gf180-charge-pump#147`, public; the only text that may
go there is §6). The connection, sequencer enable and final integration area
are #639. Antifuse program-circuit content only.

**Conditionality.** Every oxide voltage below is CONDITIONAL ON (a) the
sourced `BVox` floor/typical points of `docs/breakdown-vbd-sources.md` S1,
read as V_bd at 1 µs exactly as `spec/vbd-sensitivity-comparison-proposed.md`
reads them -- a labelled sensitivity point, not a silicon programming
threshold -- and (b) the `assumed` kinetics and filament parameters of
`design/breakdown/breakdown_params.spice` (E-model slope, Weibull shape,
completion time, filament resistance and spread). Nothing here is measured.
If a measured V_bd replaces the sensitivity points, re-derive with the
script; do not rescale.

## Reproduce from a clean checkout

Every number in §2–§5 is printed by `scripts/run3_pump_requirement.py` from
inputs embedded in it with their provenance (§1). No fetch of #599, its
branch or any file outside this tree is needed.

```sh
python3 -I scripts/run3_pump_requirement.py --check      # re-verifies the #599 baselines
python3 -I scripts/run3_pump_requirement.py --markdown   # prints the tables below
python3 -I -m unittest discover -s tests -p 'test_run3_pump_requirement.py'
```

## 1. Inputs, with provenance

### 1.1 Demo inputs pinned from #599

Source: `spec/run3-demo-variant.md` and `scripts/size_demo_variant.py` at
#599 commit `5a79b9e77ddc91c6b57421dd0953a81877014070` (open PR; line
numbers at that commit). Copied here so the calculation runs on `main`.

| Input | Value | Line | Note |
|---|---|---|---|
| Sequencer clock | 20 MHz, `T_clk = 50 ns` | 82 | `PULSE_WIDTH` counts `1..255` `clk` cycles (also `spec/spi-register-implementation-decision.md`, on `main`) |
| `READ_SETTLE` | 8 clk = 400 ns | 88–89 | |
| `ARM_TIMEOUT` | 4096 clk = 204.8 µs | 85 | `spi-register-implementation-decision.md:51` on `main` |
| SPI frame at `f_SCLK = f_clk/8` | 128 clk = 6.4 µs | — | `spi-register-implementation-decision.md:58` on `main` |
| Area budget | 0.25 mm² = 250,000 µm² | 17 | |
| BL-driven core | 308 × 304 µm = 93,632 µm² | 17 | 6 V-tier leg, committed components |
| PL-driven core at assumed 8 V | 363 × 304 µm = 110,352 µm² | 171 | 10 V-tier row drivers and column inhibit costed in |
| Full ring site | 104 × 350 µm = 36,400 µm² | 21–22 | host charges one ring position per dedicated pad |
| LEF-footprint site | 75 × 350 µm = 26,250 µm² | 28 | the other #599 convention; which one the host uses is open |
| Dedicated pads (four-pad) | `VPP`, `VDDH_I`, `VCLAMP`, `IREF` | 213–214 | |
| Fifth pad | `GATE_BIAS`, only if the WL compliance bias needs independent control | 157, 213 | |
| Host-shared pads | 6 signal (`SCLK`, `CS_N`, `MOSI`, `MISO`, `clk`, `rst_n`) + 8 power (4 `DVDD`, 4 `DVSS`) | 211–212 | charged 0 to the demo |
| Row PL driver footprint | `ls_hv10` 62 × 27 µm, one per row | 167 | ceil of the committed 61.72 × 26.07 µm GDS |
| Column inhibit footprint | `pg_n10` 9 × 24 µm, one per column | 168 | ceil of the committed 8.75 × 23.18 µm GDS |
| Leg reserve | 200 × 50 µm, unrouted allowance for both legs | 163, script | |
| Physical ballast | 7.84 kΩ typical | 108 | |
| Assumed V_bd behind the PL estimate | 8.0 V | 105 | the `assumed` model value, not the sourced point |

### 1.2 Program-leg inputs (`spec/leg-design-record.md`, on `main`)

| Input | Value | Source | Status |
|---|---|---|---|
| High-side switch `XMSW` | `pfet_06v0`, source at `VPP`, gate on the `VPP`-referenced shifter output `PG` | §1 | implemented, 6 V tier (§1 item 3) |
| Shifter | cross-coupled `pfet_06v0`/`nfet_06v0`, referenced to `VPP` | §1 | implemented, 6 V tier |
| Ballast `RB` | `ppolyf_u_2k_6p0`, `rb_w = 2 µm`, `rb_l = 7.5 µm` | §2 | implemented; **5476 Ω** ff/125 °C, **7838 Ω** typ/27 °C, **10610 Ω** ss/−40 °C |
| Sizing inequality | `R_ballast ≥ (VPP − V_compliance) / I_target_max` with 6.0 V / 1.0 V / **1 mA** | §2 | the 1 mA is an **assumption for the 6 V example** |
| Ballast voltage rating | `_6p0` is an area designation; rating **OPEN** | §3, OI-5 | |
| Idle constraint | `VPP` must idle at or above `VDD` whenever the leg is OFF | §1 item 1 | the switch's drain-well junction would otherwise be forward biased |

### 1.3 Oxide and breakdown-model inputs

| Input | Value | Source | Status |
|---|---|---|---|
| C1 oxide thickness | 8.0 nm | `breakdown_params.spice` `c1_bd_tox` | literature |
| C2 / C3 oxide thickness | 15.2 nm / 7.9 nm | `c2_bd_tox` / `c3_bd_tox` | literature |
| Sourced V_bd(1 µs), floor / typical | C1 **7 / 9 V**, C2 12 / 16 V, C3 7 / 8.8 V | `docs/breakdown-vbd-sources.md` S1 `BVox` | sensitivity point |
| E-model slope `bd_gam` | 6.9e-8 m/V (3 decades per MV/cm) | `breakdown_params.spice` | assumed |
| Reference time `bd_tref` | 1 µs | same | assumed |
| Weibull shape `bd_beta` | 1.5 | same | assumed |
| Completion time `bd_tcomp` | 10 ns | same | assumed, numerical |
| Filament median `bd_rf_med` | 10 kΩ | same | assumed |
| Filament spread `bd_rf_sig` | 0.7 ln-units | same | assumed |
| C1 capacitor | `cap_nmos_03v3`, `Gmin` 1.0 × 0.28 µm, `G2x` 2.0 × 0.28 µm; access `nfet_06v0` 0.30 / 0.70 µm | #599 line 53–54 | demo geometry |

### 1.4 Device limits and placeholders

| Input | Value | Source |
|---|---|---|
| 6 V tier (`nfet_06v0` / `pfet_06v0`) | 6.0 V | `spec/cell-candidates.md` |
| 10 V tier (`nfet_10v0_asym` / `pfet_10v0_asym`) | 10 V | `spec/cell-candidates.md` |
| Stock `cap_nmos_03v3` C(V) | `c = corner · l · w · (0.002003 + 0.00198 · tanh(6.25 · v − 3.9375))` F, l and w in m; corner 0.9 / 1.0 / 1.1 | `sm141064.ngspice`, moscap lib, at the `spec/cell-candidates.md` pin |
| MIM usable at the output voltage | `cap_mim_1f0fF`, 1.0 fF/µm², ≤ 20 V (the 2.0 fF/µm² variant is ≤ 6 V) | `sm141064.ngspice` lines 89–91 |
| Standard pad cell `gf180mcu_fd_io__asig_5p0` | rail clamps hold the pad near `DVDD` + 1 V; characterised to 5.50 V | `spec/hv-pad-protection-decision.md` |
| VPP / PL net capacitance | **100 fF place-holder** | `sim/program-bias-scheme/README.md` `C_PL_SHUNT`, a numerical place-holder, not an extraction |
| Bench pulse edge | 100 ns | record `20261015-100043-ff07fee` |
| Intact-cell DC load | **10 µA place-holder** | not modelled by the stock macro or the breakdown element; replaced by the #639 bench |
| Tight regulation band | **0.1 V place-holder** | pre-breakdown, leakage-only load |
| Loose regulation band | **1.0 V place-holder** (10.6 % of target) | post-breakdown; a droop lowers the compliance current, which the ballast bound already covers |

## 2. Loaded VPP envelope at the program-leg input

### 2.1 Topology the envelope is derived for

The stated program-leg topology is `VPP → XMSW → RB → leg output`. Two
placements of that leg are on the table (#599 line 99–140):

```
BL-driven (committed, 6 V tier):
  VPP --XMSW(pfet_06v0)--RB(ppolyf_u_2k_6p0 2x7.5um)--BLG--column pg_n06--BL_c--M_acc--CN--|C_cell|--PL_r = 0 V

PL-driven (the 8 V estimate, 10 V-tier additions in brackets):
  VPP --XMSW--RB--PLG--[row PL driver, ls_hv10 footprint]--PL_r--|C_cell|--CN--M_acc--BL_c--[pg_n10 inhibit]--0 V
```

In both, before breakdown the cell is a capacitor and the DC path current is
leakage only. In the PL-driven placement the oxide sits between `PL_r` and
`CN`, with `CN` held at the BL level through the access device, so the oxide
sees the leg output directly; the access device sees only the post-breakdown
current times its own resistance (`spec/program-bias-scheme-proposed-decision.md`,
C1 table). The pump replaces the bench on the `VPP` rail and nothing else
changes in the leg.

### 2.2 Cell stress after path drops

| Phase | Cell stress | Path drop |
|---|---|---|
| Pre-breakdown, DC | `V_cell = V_VPP − I_leak · R_B` | `10 µA · 5476 Ω = 55 mV` at the lowest `R_B` (place-holder leak) |
| Pre-breakdown, edge | `V_cell(t) = V_VPP · (1 − e^(−t/τ))`, `τ = R_B · C_PL` | 0.55 ns (ff) to 1.09 ns (ss) at 100 fF + 2.45 fF cell |
| Post-breakdown | `V_PL = V_VPP − I_prog · R_B` | hard short 9.40 V (PL falls to 0 V); −3σ filament 7.68 V (PL 1.72 V); median 4.13 V (PL 5.27 V); +3σ 1.08 V (PL 8.32 V) |

So the drop that matters for breakdown is the leakage drop, under 0.1 V at
the place-holder, and **the loaded voltage the pump must hold at the leg
input equals the oxide voltage the cell needs**. Post-breakdown drops are
across the ballast and are the compliance mechanism, not a loss.

### 2.3 Oxide endpoints: demo and wider candidate set

`V_bd(t) = V_bd(1 µs) + (tox / γ) · ln(t / 1 µs)` with `tox / γ = 0.116 V`
per e-fold for C1 (from `bd_gam`, `c1_bd_tox`; a +0.347 V shift at 50 ns
and −0.295 V at 12.75 µs), Weibull quantile
`tq = (ln(1/(1−u)) / ln 2)^(1/β)`: `+0.18 V` at u = 0.999, `−0.51 V` at
u = 0.001.

| Point (V at the cell) | 1 µs | 50 ns (1 cycle) | 12.75 µs (255 cycles) | Relevance |
|---|---:|---:|---:|---|
| C1 floor, median | 7.00 | **7.35** | 6.71 | **demo lower endpoint** |
| C1 typ, median | 9.00 | **9.35** | 8.71 | **demo upper endpoint** |
| C1 typ, u = 0.999 | — | **9.53** | — | demo, if the assumed spread is covered |
| C1 floor, u = 0.001 | — | 6.84 | — | demo, easiest cell |
| C3 floor / typ, median | 7.00 / 8.80 | 7.34 / 9.14 | 6.71 / 8.51 | wider set only (not in the demo) |
| C2 floor / typ, median | 12.00 / 16.00 | 12.66 / 16.66 | 11.44 / 15.44 | wider set only; above the 10 V tier |

**Evidence per endpoint.** Lower: the PDK `BVox` floor for the 3.3 V gate
oxide (7 V), read at 1 µs, shifted by the E-model to the shortest legal
pulse -- the hardest case, because a shorter pulse needs a higher field for
the same damage. Upper: the `BVox` typical (9 V) shifted the same way, plus
the assumed Weibull 99.9 % quantile (9.53 V) if the operator wants the
spread inside the pump's range. The 32 × 32 die's C2 and C3 points are
listed for completeness; the demo populates C1 only, and C2's 12.7–16.7 V
is beyond every device in the leg.

What the endpoints buy, from the same model at the nominal 9.4 V:

| Cell | Time to breakdown at 9.4 V | Cycles at 20 MHz |
|---|---:|---:|
| C1 floor, median | < 1 ps (model saturates) | 0 |
| C1 typ, median | 31.7 ns | 0.6 |
| C1 typ, u = 0.999 | 147 ns | 2.9 |
| C1 typ at the 7.35 V floor voltage | 1.56 s | never inside 255 cycles |

So a pump that reaches only the floor voltage programs floor cells but not
typical ones; 9.4 V programs the typical cell inside the 1-cycle pulse and
the 99.9 % quantile in 3 cycles. This is the model speaking, not a
programming-yield claim.

**Demo envelope at the program-leg input: 7.35 V to 9.35 V loaded, nominal
9.4 V, with 9.53 V as the upper set point if the spread is covered.**

### 2.4 What the implemented switch, shifter and ballast tolerate

| Element | Device | Limiting pair | Maximum `VPP` | Evidence |
|---|---|---|---|---|
| Switch `XMSW` | `pfet_06v0` | gate-source when ON = `VPP` (`PG` pulled to `VSS`); drain-source when OFF | **6.0 V** | `spec/leg-design-record.md` §1 item 3; #599 line 127–131 ("about 8 V across gate-source of a 6 V device") |
| Shifter | `pfet_06v0` / `nfet_06v0` | pull-down drain-source = `VPP` when `PG` is low | **6.0 V** | `spec/leg-design-record.md` §1 |
| Ballast `RB` | `ppolyf_u_2k_6p0` | voltage across the body: `I_prog · R_B`, up to `VPP` for a dead-short filament | **OPEN**; "6.0V area" designation | `spec/leg-design-record.md` §3, OI-5; `spec/hv-pad-protection-decision.md` table |
| Row PL drivers / column inhibit (PL-driven estimate) | `ls_hv10` / `pg_n10` class, 10 V tier | — | 10 V | #599 line 165–168; `spec/cell-candidates.md` |

The implemented leg therefore tolerates **`VPP ≤ 6.0 V`**, and the ballast's
rating above its area designation is open. A pump at the demo envelope puts
1.35 V to 3.35 V more than 6.0 V on the switch and shifter, and up to the
full output across the ballast after breakdown.

### 2.5 The intervals do not overlap

`[6.0 V]` (implemented switch and shifter) ∩ `[7.35 V, 9.35 V]` (demo) is
**empty; the gap at the floor end is 1.35 V.** Limitation, stated plainly:

- A pump that meets the demo envelope **cannot** drive the committed
  `program_leg`. The PL-driven path the #599 8 V estimate costs is the
  redesign it forces: three 10 V-tier row `PL` drivers (`ls_hv10`
  footprint), three `pg_n10` column inhibit switches, and -- **not in the
  110,352 µm²** -- a 10 V-tier or cascode-protected shared `XMSW` with a
  matching shifter, whose footprint is unknown (#599 line 126–140,
  179–184).
- The ballast is above its area designation after breakdown at any `VPP`
  > 6 V unless an off-die or additional series element takes the rest of the
  drop (OI-5 open). Its rating must be closed before it is relied on.
- The 1 mA compliance assumption is a **6 V example**. At 9.4 V the chosen
  7.5 µm ballast allows `(9.4 − 1.0) / 5476 Ω = 1.53 mA` at ff/125 °C;
  holding 1 mA there needs `8.4 kΩ`, about `rb_l = 11.5 µm` by the record's
  own scaling (tens of µm² inside the leg reserve).

## 3. Load by phase

### 3.1 Legal pulse widths at the declared clock; startup kept separate

| `PULSE_WIDTH` | 1 | 2 | 5 | 10 | 20 | 50 | 100 | 255 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| Width | 50 ns | 100 ns | 250 ns | 500 ns | 1.00 µs | 2.50 µs | 5.00 µs | 12.75 µs |

`PULSE_WIDTH` counts from the `FIRE` commit; the pump's own start-up is
before the `ARM` (§3.5) and never inside the counted width. Each `FIRE`
needs a preceding `CTRL` arm frame, so the shortest repetition is two
frames = 256 clk = 12.8 µs between pulses at the fastest `SCLK`.

### 3.2 Ramp load on an intact cell

| Quantity | Value | Derivation |
|---|---|---|---|
| Cell capacitance, accumulation | 1.12 fF (`Gmin`), 2.23 fF (`G2x`); 1.23 / 2.45 fF at the ff corner | `1.0e-6 · 0.28e-6 · 0.003983` F from the stock C(V) at ≥ 7 V |
| Net capacitance on the pumped node | 100 fF place-holder | `C_PL_SHUNT`; extraction pending |
| Start-up current into the net | 0.94 µA over a 1 µs rise, 9.4 µA over 100 ns | `C · dV/dt` at 9.4 V |
| Switch-on inrush through `R_B` | peak `V_VPP / R_B,min = 1.72 mA`, charge `0.96 pC`, `τ = 0.56` ns (ff) to 1.09 ns (ss) | `C_PL · V_VPP`, `R_B · C_PL` on 102.45 fF |
| Intact hold | leakage only, 10 µA place-holder | not modelled; ballast drop 55 mV |

The bounding corner for the inrush is the **lowest ballast resistance,
ff/125 °C**, because the intact cell is a capacitor until breakdown; the
cell capacitance itself is 2 % of the net and never bounds.

PL settle against the pulse: time above 90 % of `V_VPP` is `t_pw − 2.303 τ`.

| `C_PL` | τ ff / ss | 1 cycle, ff / ss | cycles for ≥ 90 % over half the pulse (ss) |
|---|---:|---:|---:|
| 100 fF | 0.55 / 1.06 ns | 48.7 / 47.6 ns | 0.1 |
| 1 pF | 5.5 / 10.6 ns | 37.4 / 25.6 ns | 1.0 |
| 10 pF | 54.8 / 106.1 ns | never (−76 / −194 ns) | 9.8 |

The 1-cycle pulse is only meaningful if the extracted PL net stays well
under 10 pF; the pump does not change this, the row-driver and routing
capacitance do (#634, #639).

### 3.3 Transient at breakdown

The filament completes in `bd_tcomp = 10 ns`, so the load steps from
leakage to `I_prog` in 10 ns: `dI/dt` up to `1.72 mA / 10 ns = 0.17 mA/ns`.
At the same moment `PL` falls by `I_prog · R_B` (§2.2) and the pump's
output sees the full step; nothing between the pump and the ballast limits
it.

### 3.4 Post-breakdown current and duration

`I_prog = V_VPP / (R_B + R_f)` with the access device taken as a short (it
can only lower the result; at `WL = 3.3 V` the single-cell bench measured
78–97 µA saturation current, at `VDDH_I = 5.0 V` not simulated).

| Case | `R_B` | `R_f` | `I_prog` at 9.4 V | Charge over 255 cycles |
|---|---:|---:|---:|---:|
| **Hard short (bound)** | 5476 Ω ff/125 °C | 0 | **1.72 mA** | 21.9 nC |
| Filament −3σ | 5476 Ω ff/125 °C | 1.22 kΩ | 1.40 mA | 17.9 nC |
| Filament median | 7838 Ω typ | 10 kΩ | 0.53 mA | 6.7 nC |
| Filament +3σ | 10610 Ω ss/−40 °C | 81.7 kΩ | 0.10 mA | 1.3 nC |

Bounding corner: **lowest `R_B` (ff, 125 °C) with the lowest filament
resistance**, duration **12.75 µs** (255 cycles) less the breakdown time,
which is at most 147 ns for the covered cells. The hard short is the number
to design the pump against; the −3σ filament is the number the assumed
distribution supports. **Specification: 1.8 mA DC (9.53 V set point gives
1.74 mA), 12.75 µs, ≤ 23 nC per pulse.** A resized ballast that holds
1 mA (§2.5) lowers this to 1 mA plus margin.

### 3.5 Enable-to-settle, loaded voltage during the pulse, discharge before read

**Enable-to-settle.** If the sequencer enables the pump at the `ARM`
commit, the earliest legal `FIRE` is one frame later, **6.4 µs**, so the
pump must settle inside the pre-breakdown window within 6.4 µs; otherwise
the sequencer must hold the pulse until a settled flag, inside
`ARM_TIMEOUT` = **204.8 µs**. Enabling at reset release avoids the
constraint entirely. #639 owns the choice; both bounds are in §6.

**Loaded voltage during the pulse.** Pre-breakdown the load is leakage
only, so the output must sit within **±0.1 V** of the set point (the
place-holder tight band) for the whole 12.75 µs so the cell sees §2.3.
Post-breakdown the load is `I_prog`; a droop only lowers the compliance
current, so the band relaxes to **1.0 V**. The pump must keep regulating
through the pulse -- §3.6 shows why a passive reservoir cannot carry it.

**Discharge before read.** The leg opens at pulse end and isolates the
array from `VPP`, so the pump has **no discharge-before-read requirement**;
its output may stay at the set point through `READ_SETTLE` (400 ns) and the
next read. What must discharge is the PL node, through the row driver's
active pull-down, inside `READ_SETTLE`: `R_pd · C_PL · ln(V_PL / V_read) ≤
400 ns` gives `R_pd ≤ 1.0 MΩ` at 100 fF from 5.27 V to 0.1 V (#634, #639).
The one idle constraint on the pump is from the leg: with EN low the output
settles to **at least the logic rail**, never to 0 V (§1.2).

### 3.6 Output capacitance the hold current implies

`C = I · T / ΔV` on the output, area at 1.0 fF/µm² (the 20 V MIM variant;
the 2.0 fF/µm² variant is limited to 6 V across the plate):

| Case | `I` | T = 50 ns, ΔV 0.1 V | T = 50 ns, ΔV 1 V | T = 5 ns, ΔV 0.1 V | T = 5 ns, ΔV 1 V |
|---|---:|---:|---:|---:|---:|
| Hard short | 1.72 mA | 858 pF / 858,000 µm² | 86 pF / 86,000 µm² | 86 pF / 86,000 µm² | 9 pF / 9,000 µm² |
| Filament −3σ | 1.40 mA | 701 pF / 701,000 µm² | 70 pF / 70,000 µm² | 70 pF / 70,000 µm² | 7 pF / 7,000 µm² |
| Filament median | 0.53 mA | 263 pF / 263,000 µm² | 26 pF / 26,000 µm² | 26 pF / 26,000 µm² | 3 pF / 3,000 µm² |
| Filament +3σ | 0.10 mA | 51 pF / 51,000 µm² | 5 pF / 5,000 µm² | 5 pF / 5,000 µm² | 1 pF / 1,000 µm² |

A reservoir that carried the whole 12.75 µs pulse without recharge would be
`21.9 nC / 0.5 V = 43.8 nF` (43.8 mm²), and the 20 MHz ripple bound at the
hard-short current is **858 pF = 0.86 mm²**: both are far outside §4. Read
against the 30,448 µm² budget, the pump fits at the hard-short current only
in the 5 ns / 1 V corner (9 pF); at a 50 ns period it fits nowhere at the
hard-short or −3σ current in either band, and fits the median current only
with the 1.0 V band (26 pF). So the pump must keep regulating through the
pulse at a period well under 50 ns or be allowed the 1.0 V post-breakdown
band, and in the latter case the post-breakdown current has to be held
near the median (resized ballast or access-device saturation).

## 4. Pump footprint

### 4.1 Accounting

Same program-leg topology per row; the pump's own area `A_pump` is added to
the core and is the unknown. Three pad classes:

- **Dedicated**: ring sites the host charges to the demo at one site each
  (#599 line 18–22). The pump removes the `VPP` site from this class.
- **Host-shared**: 6 signal + 8 power sites the host supplies; charged 0
  to the demo (#599 line 24–25, 211–212).
- **Probe-only**: a bare pad contacted by probe instead of wired. #599
  states the charge rule for *dedicated* sites only; **assumed here to be
  charged like a dedicated site** until the host says otherwise. If unbonded
  sites are free, read the probe-only column as 0.

Both #599 conventions are shown: full ring pitch (104 × 350 µm/site) and
LEF footprint (75 × 350 µm/site). "Margin" is against 250,000 µm² **before**
`A_pump`; the break-even budget for the pump is that margin.

### 4.2 Table (µm²; #599 baselines reproduced by `--check`)

| Topology and supply | Dedicated | Probe-only | Host-shared | Full pitch | LEF | Margin full | Margin LEF |
|---|---:|---:|---:|---:|---:|---:|---:|
| BL-driven, bench `VPP`, 4 pads (#599) | 4 | 0 | 14 | **0.239232 mm²** | **0.198632 mm²** | +10,768 | +51,368 |
| BL-driven, 5 pads with `GATE_BIAS` (#599) | 5 | 0 | 14 | 0.275632 mm² | 0.224882 mm² | −25,632 | +25,118 |
| PL-driven 8 V, bench `VPP`, 4 pads (#599) | 4 | 0 | 14 | **0.255952 mm²** | **0.215352 mm²** | −5,952 | +34,648 |
| PL-driven 8 V, 5 pads with `GATE_BIAS` (#599) | 5 | 0 | 14 | 0.292352 mm² | 0.241602 mm² | −42,352 | +8,398 |
| BL-driven, **pump**, 3 pads | 3 | 0 | 14 | 0.202832 mm² + A | 0.172382 mm² + A | **+47,168** | **+77,618** |
| PL-driven 8 V, **pump**, 3 pads | 3 | 0 | 14 | 0.219552 mm² + A | 0.189102 mm² + A | **+30,448** | **+60,898** |
| BL-driven, pump, 3 pads + probe-only `VPP` | 3 | 1 | 14 | 0.239232 mm² + A | 0.198632 mm² + A | +10,768 | +51,368 |
| PL-driven 8 V, pump, 3 pads + probe-only `VPP` | 3 | 1 | 14 | 0.255952 mm² + A | 0.215352 mm² + A | −5,952 | +34,648 |
| PL-driven 8 V, pump, 4 pads with `GATE_BIAS` | 4 | 0 | 14 | 0.255952 mm² + A | 0.215352 mm² + A | −5,952 | +34,648 |
| No host sharing, 10 signal/bias/program sites, before power or core (#599) | 10 | 0 | 0 | 0.364 mm² | 0.262500 mm² | | |

Pad saving from the pump: **one site, 36,400 µm² (full pitch) or 26,250 µm²
(LEF)**, in every row. Input revisions: all core and site figures from
`5a79b9e` (§1.1); `ls_hv10` and `pg_n10` footprints confirmed against the
committed GDS on `main` (61.72 × 26.07 µm, 8.75 × 23.18 µm).

### 4.3 Break-even budget and estimate

No physical pump measurement exists (the supplier's issue ends at a
simulated netlist; layout follows under its own issues). The budget is
therefore the margin:

| Case | Pump must fit in (full pitch / LEF) | Note |
|---|---|---|
| PL-driven, pump, `VPP` pad dropped | **30,448 µm² / 60,898 µm²** | the case the pump exists for; 0.030 mm² is the number in §6 |
| PL-driven, pump, fallback pad kept | −5,952 / 34,648 µm² | at full pitch the 4-pad PL design is over budget before the pump |
| BL-driven, pump, pad dropped | 47,168 / 77,618 µm² | not reachable: the 6 V leg cannot take the envelope (§2.5) |

The budget is shared with the `XMSW`/shifter redesign, the integration
interface and routing, none of which is in the core figures, so the pump's
own ceiling should sit under 30,448 µm². The only component this record can
estimate is the output capacitance (§3.6): at the 5 ns / 1 V corner it is
9,000 µm² for the hard short; at 50 ns / 0.1 V it is 858,000 µm² and the
pump does not fit at any current in the table. Order of magnitude: the
supplier's 1 mA, 5 V demo core is 0.147 mm² (`2AMLogic/gf180-charge-pump`,
`spec/run3-demo-variant.md`, read 2026-11-30), five times this budget, so
**a pump designed for the hard-short current will not fit**; one designed
for the median-class current with a sub-50 ns period may.

## 5. Fallback

### 5.1 Options

| | Where external voltage enters | Dormant pump isolation | Tolerated voltage | Reaches | Cost (full pitch / LEF) | Packaged demo programs if the pump misses? |
|---|---|---|---|---|---|---|
| **F1 bond-option bare `VPP` pad** | a bare bond pad straight to the `VPP` rail, no pad cell (the #599 dedicated program pad, "a bare, isolated bond site") | the pump output sits on the same rail: with EN low it must **withstand** the external voltage and draw little (§6 standby row), or a series 10 V-tier switch is added (~one `pg_n10` footprint, 216 µm², plus its shifter) | ≤ 10.0 V (10 V-tier leg after §2.5; the bare pad has no device; no ESD structure) | packaged and probe | 36,400 / 26,250 µm² -- the whole pad; **zero pad saving** | **yes** |
| **F2 probe-only bare `VPP` pad** | same, contacted by probe | same as F1 | same | probe only | 36,400 / 26,250 µm² under the §4.1 assumption; 0 if unbonded sites are free (not established) | **no** |
| F3 standard I/O pad | `gf180mcu_fd_io__asig_5p0` | — | clamps the pad to about `DVDD` + 1 V and dumps the current into `DVDD`; no cell programs | — | not viable | no, and never |
| F4 none | — | — | — | — | 0 | **no** |

An ordinary rail-clamped I/O cannot be assumed to accept `VPP`: the standard
pad cell is characterised to 5.50 V and its `D2`/`D3` clamps hold the cell
at 6.44–6.57 V with 14–112 mA into the shared rail (`spec/hv-pad-protection-decision.md`,
Rejected A). The external route also inherits that record's open items: a
series resistor at the source (10 kΩ place-holder), the source's compliance,
and a package or probe setup rated for the voltage (`spec/run3-bench-fixture-requirements.md`
OPEN-B1, R1, R4).

### 5.2 Recommendation and cost

**Recommend F1**: design the bare `VPP` pad in and decide the wire at
assembly. It is the cheapest fallback that keeps the **packaged** demo able
to program, and it needs no on-die change beyond the pad the #599 baseline
already carries. Its cost is exactly the pad the pump was meant to remove,
so with F1 the pump **adds** `A_pump` and saves nothing in area; its value
is then the second reason in #637 (a host ring that offers no pad above its
rails), not area.

If the host ring cannot offer a bare bonded pad (R1 is OPEN), F2 is the
only external route and the pad saving becomes real only if unbonded sites
are not charged.

### 5.3 Under-voltage consequence

**With F2 or F4, an under-voltage pump leaves the packaged demo unable to
program.** There is no other path for a program voltage above the rails
into a packaged part; only an on-wafer probe can still program it through
the F2 pad. With F1 the packaged demo programs from the external source
through the same leg, and the pump is dormant. F3 is excluded.

## 6. Supplier draft -- exact proposed public text

Self-contained and generic: loaded output range, load by phase, settling,
hold and discharge requirements, footprint budget. No candidate, geometry,
addressing, yield, pad-ring or floorplan detail, no private link or issue
number. Posting it to `2AMLogic/gf180-charge-pump#147` happens only after
explicit operator ratification of this exact wording (§7).

<!-- loom:supplier-block-begin -->
### High-voltage variant: loaded output requirement (proposed text)

**Scope.** A high-voltage variant of the pump whose output feeds a switched,
current-limited resistive load. Every value below is the requirement at the
variant's output pin, loaded. Currents are what the load draws from the
output; voltages are at the output.

| Item | Requirement |
|---|---|
| Input | Logic rail, 3.3 V class |
| **Loaded output** | Nominal **9.4 V**. Must reach ≥ **7.35 V**; settable over 7.35 V to **9.53 V** if adjustment exists. Clamp **≤ 10.0 V** including start-up, load-step and overshoot transients (the load path's device rating). |
| Regulation, light load (≤ 10 µA) | Within ±0.1 V of the set point |
| Regulation, switched load (0 to 1.8 mA step) | Within 1.0 V of the set point for up to 12.75 µs; back to ±0.1 V within 12.8 µs of load release |
| Standby (EN low) | Output settles to ≥ VIN, never to 0 V; standby current stated per corner. With EN low the output **withstands an external 10.0 V source** and draws ≤ 50 µA from it. |
| Enable to settled | ≤ **6.4 µs** from EN high to inside the light-load window; or ≤ **204.8 µs** if a settled flag is provided |
| Load by phase | Standby: leakage (stated). Start-up: ≈ 0.1 pF of load capacitance, 0.94 µA over a 1 µs rise. Switch-on inrush: ≤ 1.8 mA for ≈ 1 ns, 0.96 pC. Light-load hold: ≤ 10 µA for up to 204.8 µs. Switched hold: 0 → 1.8 mA in ≤ 10 ns, held up to **12.75 µs**, charge ≤ 23 nC. |
| Repetition | Switched hold at up to 50 % duty (12.75 µs on, 12.8 µs off) for the length of a test |
| Output capacitance seen by the pump | ≈ 0.1 pF (place-holder; extracted value to follow) |
| Footprint | **≤ 0.030 mm²** including reservoir, switches and any output isolation; state the reservoir share |
| Clock | A 20 MHz clock is available; the variant may use its own |
| Not required | Discharge to 0 V on disable; any particular topology |

**Reading the footprint.** A reservoir sized to carry the 1.8 mA hold
without recharging is tens of nF and does not fit; the variant is expected
to keep regulating through the hold at a period well under 50 ns, and is
allowed the 1.0 V band while the switched load is on.
<!-- loom:supplier-block-end -->

## 7. Review and publication record

Recorded here as they happen; nothing below is filled in by the Builder.

| Step | Owner | Disposition / outcome | Date |
|---|---|---|---|
| `ratification-ee` review of this PR | independent review | pending | |
| `ratification-market` review of this PR | independent review | pending | |
| Operator decision on the amendment and on the exact §6 text | operator | pending | |
| Posting of the ratified §6 text to `2AMLogic/gf180-charge-pump#147` | operator or designated follow-up, only after ratification | not posted | |
| Permalink and approved revision of the posted text, compared verbatim with §6 | as above | none | |

If ratification is withheld, the draft stays local and nothing is posted.

## 8. Open items and limitations

- **Non-overlap (§2.5)**: the committed 6 V leg cannot take the demo
  envelope; the 10 V-tier switch and shifter redesign has no footprint yet.
- **Ballast rating (OI-5)** and its resize for 1 mA at 9.4 V (`rb_l` ≈
  11.5 µm) are open; the hard-short current is specified until then.
- **Pump area**: no measurement; §4.3 gives the budget and the order of
  magnitude. The pump may cost more than the pad it removes.
- **Net capacitance, intact-cell leakage, regulation bands**: place-holders
  (§1.4), replaced by extraction and the #639 bench.
- **Host accounting convention** (full pitch vs LEF) and the charge for a
  probe-only site are open (#599 line 30).
- **Post-breakdown access-device stress** (`bc`, `cj` pairs at 6.3–7.3 V on
  the 6 V access device) is the PL-driven scheme's own open item, unchanged
  by the supply choice (`spec/program-bias-scheme-proposed-decision.md`).
- No Monte Carlo, no yield claim: every t_bd is the assumed model.

## References

- `spec/program-voltage-decision.md` -- ratified decision and the proposed
  demo-only amendment.
- `spec/leg-design-record.md` §§1–3; `spec/program-bias-scheme-proposed-decision.md`;
  `spec/architecture.md` §§1–2, §5; `spec/supply-domains-decision.md` (rows 3,
  6, 9; OI-5, OI-8, OI-10); `spec/cell-candidates.md`;
  `spec/vbd-sensitivity-comparison-proposed.md`;
  `spec/hv-pad-protection-decision.md`; `spec/run3-bench-fixture-requirements.md`;
  `spec/spi-register-implementation-decision.md`.
- `docs/breakdown-vbd-sources.md` (S1 `BVox`); `design/breakdown/breakdown_params.spice`;
  `sim/program-bias-scheme/README.md` and record `20261015-100043-ff07fee`.
- #599 at `5a79b9e77ddc91c6b57421dd0953a81877014070`:
  `spec/run3-demo-variant.md`, `scripts/size_demo_variant.py`.
- `scripts/run3_pump_requirement.py`; `tests/test_run3_pump_requirement.py`.
