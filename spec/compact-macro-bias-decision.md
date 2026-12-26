# Proposed decision on compact macro programming bias

**Status** PROPOSED for operator ratification, 2026-12-26. Part 3 of #922
(#925). This decision applies only to the [512 × 22 compact macro](compact-macro-decision.md).
The characterization array, splits, Run 3 and the ratified candidate
definitions stay unchanged. No exception for 6 V overstress is taken.

> **Numbers below are stale. Do not ratify or hand them to #929 or #932.**
> The circuit in section 1 now uses 1 kΩ/sq resistors, a 6 V PMOS cascode and
> capacitors on its CAS tap.
> Sections 2–4, including every voltage, loss, current and corner count, and
> the linked record still describe the earlier 2 kΩ/sq, 10 V PMOS circuit.
> The revised circuit's fleet grid, now 1440 points in six benches, has not
> been recorded.
>
> Local single-corner spot checks passed every screen for the pulse with the
> 200 ns select edge at SS −40 °C 3/8.75 V and at FF 125 °C and FS −40 °C
> 3.6/8.75 V. They are not a PVT result.
>
> **Supply loss after the addressed bit has formed** (`lossb`). With the
> stock well diode some −40 °C corners abort with a timestep error, and have
> no reference result, so their terminal stresses are **not established**. A
> second bench, `lossbs`, keeps the diode and raises one capacitance parameter
> as a sensitivity measurement. SS −40 °C 3.3 and 3.6/8.75 V and FS −40 °C 3 and
> 3.6/8.75 V finish there and pass every screen. It can read well forward
> voltage low, by 24 mV where compared
> ([method](../sim/compact-macro-bias/README.md#the-formed-bit-supply-loss-at-40-c)).
> The full grid of neither bench has been recorded.

**Decision.** Drive the selected word's PL high through a segmented
ballast. Sink the addressed BL. Use a 10 V drain-extended NMOS for access,
with its **drain at CN**. Keep the thin-oxide Candidate 1 storage element.
An already formed bit on that PL can put 8.75 V on CN while the addressed
bit is still intact. Limiting current in the addressed bit alone cannot
protect a 6 V neighbour.

**Scope of the evidence.** The [circuit record](../sim/compact-macro-bias/records/20261226-053139-e7c79a2.md)
covers the voltage screens below. It uses assumed filament and capacitance
values. Foundry qualification of the asymmetric gates, junctions and
isolated passives remains open. This is a schematic proposal for the
next experiments, with no claim of programming yield or lifetime.

## 1. Array and drive

Keep the 64 × 176 organization, two blocks of 88, each with 64 local row
pre-drivers. Each row selects one of four independent final WL/PL drivers
per block. There are 512 final drivers. Never connect two words' plates.
Use 176 BL returns, inhibit networks and isolated read taps. Decode and
latch the address in VDD logic per [the protocol](compact-macro-decision.md#4-control-protocol).

| Operation | PL | WL | BL | VB |
|---|---|---|---|---|
| Addressed bit | Ballasted VPP | Source follower enabled | Pulled to VSS | VSS |
| Other 21 in word | Same | Same | Switched divider from VDD | VSS |
| Other 63 on addressed BL | Clamped low | Low | Same return | VSS |
| Other rows on inhibited columns | Clamped low | Low | Same divider | VSS |
| Other seven column groups | Clamped low | Low | Low | VSS |
| Read | Clamped low | Selected word pulled up from VDD | Its 22 BLs connected to separate sense inputs | VSS |
| Idle | Clamped low | Low | Low | VSS |

### Cell and pitch handoff to #929

Use `cap_nmos_03v3` W/L = 1/0.28 µm, gate CN. The access
`nfet_10v0_asym` is 8/0.6 µm total, two 4 µm fingers, gate WL, sources BL,
bulk VB. Route the centre drift drain to CN. The [two-finger PCell
precedent](../layout/README.md#sourcedrain-assignment-deliberate) faces
the opposite way in Candidate 2. Do not exchange D and S on this device.

The [#924 pitch](../layout/compact_cell_pitch/README.md) of
7.315 × 3.905 µm and its 0.322 mm² estimate **no longer apply**.
Besides the access change, the original cell straps the capacitor
diffusions to PL but its tap to VB. For positive PL, isolate the capacitor
p-well in a deep n-well per word, tie both wells and both diffusions to
PL, and keep the access bulk at VSS. This avoids putting the programming
voltage across a 3.3 V diffusion-to-substrate junction. The deep-well
junction to substrate now sees PL. No shared tap across words or to VB.
Re-establish the pitch, area, well isolation, native DRC and LVS.
An isolated plate that cannot be built and verified this way reopens this
decision. No size or design-rule exception is assumed.

### Drivers for #932

The names match the [bench generator](../sim/compact-macro-bias/run_experiment.py).
Access instances `bit` and `peer` share the active word. `col` and
`other` share the return and inhibit BLs respectively, with a different
word. `far` shares neither. Prefix `u` denotes a deselected word driver.
All 10 V devices use
two fingers at L = 0.6 µm and W = 8 µm total except `clamp` at 24 µm.
The 6 V devices use L = 0.7 µm N or 0.55 µm P, W = 4 µm unless stated.
All resistor sections are `ppolyf_u_1k_6p0`, W = 1 µm, matching the
[`poly_res=1k` wafer option](run3-macro-1k-and-hv10-pullup-decision.md).
Lengths below are in µm. Use the isolated high-Rs poly option with the well
at VDD for the high-side strings. The low-side strings use VSS. The pinned KLayout
PCell `ppolyf_u_high_Rs_resistor` in `klayout_api_cells/res.py` provides
the 5/6 V and deep n-well options. Verify terminal C in extraction.

| Function | Connection and sizing |
|---|---|
| PL level shift | Three equal 80 sections from VPP to the extended drain of `shift` (10 V N, gate VDD). Its source goes through `switch` (6 V N, gate select) to ground. The first tap PG drives `pass`. Select sinks the chain, giving about VPP/3 of P overdrive. Deselect pulls PG back to its source through the first section. |
| PL select | Two series 6 V P, W = 8 µm each. `pass` (source and well VPP, gate PG, drain MID), then `casc` (source and own n-well MID, gate CAS, drain TOP). Three 36 sections from TOP to PL, `clamp` (10 V N, drain PL) to VSS. |
| WL | VPP through three 40 sections to the drain of `follow` (10 V N, gate select). The source has a 120 section to VSS and an 80 section to WL (well at VDD). The series feed limits charging current when the plate collapses. The source section and bleed keep a negative WL excursion off the follower gate. `read` (6 V P) pulls up from VDD during read. `clear` (24 µm 6 V N) resets WL. |
| BL | `bllow` or `inhlow` (12 µm 6 V N) returns the line. For inhibit, a 12 µm 6 V P above a 16 section and a 4 µm 6 V N below a 64 section drive the junction of the two resistors. This leaves headroom for negative CN coupling on release. The 6 V N read switch is off during the pulse. |
| Disconnected VPP and CAS | One global string of four 300 sections to VSS discharges the pin. Its middle tap CAS, VPP/2, biases all 512 `casc` gates and draws no DC gate current. One global capacitive divider, 30 pF from VPP to CAS and 10 pF from CAS to VSS, lets CAS follow the rail edges. The off gate PG has a DC path to its own source even with the pin disconnected. |

**Why a 6 V cascode.** The stock shuttle deck cannot pass a `pfet_10v0_asym`
(MDN.17 against MDN.10e and MDP.9d, [documented
here](run3-macro-1k-and-hv10-pullup-decision.md#1-premise-and-operator-ruling)),
and one 6 V P cannot block VPP. With the driver off, MID rests near CAS plus
a PMOS threshold and the two devices share the rail. With it on, `casc` has
about VPP/2 of gate overdrive. `hold`, a diode-connected 6 V P (W = 4 µm)
in the MID well, charges MID from CAS.

**Why the CAS capacitors.** The resistor string alone cannot charge 512
cascode gates and MID wells during a rail ramp. CAS then lags, and at SS,
−40 °C the deselected pass device saw 7.57 V on a 6 µs ramp before select.
The upper capacitor is larger because the driver load sits in parallel with
the lower one. Single-corner probes at SS, −40 °C, 3/8.75 V also stayed
inside every screen at 20/5 pF and 40/20 pF. Both are ideal capacitors in the
bench, with a 6 V screen each. Their construction (for example stock MIM),
rating, area and extracted value are open for #932.

Each `casc` n-well is tied to MID, so it is
separate from the VPP well of `pass`. The cascode has not been drawn or
run through DRC and LVS.

**Why the follower source resistor.** When VPP falls during a request with
formed peers on the plate, coupling pulls WL below ground. With the follower
source on WL, SS, −40 °C, 3.6/8.75 V put 4.085 V on its gate against the 4 V
screen. With the 80 section the same probe gives 3.853 V gate–source and
3.852 V reverse gate–drain. No DC current flows in the section while the word
line is driven. A heavier WL bleed or a shorter feed also cleared the screen,
but cost programming current or raised the pulse peak above 250 µA.

**Word-select slew limit for #932.** The final word-select node, which drives
the `shift` path and the `follow` gate, must not cross 0 to VDD (or back) in
less than **200 ns**, over all process, temperature and supply corners. That
is at most 18 V/µs at VDD = 3.6 V for a linear edge; a driver with a
nonlinear edge must keep its peak slope under the same figure. A faster rise
couples through the follower's gate–drain capacitance and lifts the last feed
resistor further above its well. At SS, −40 °C, VDD 3.0 V, VPP 8.75 V that
resistor end-to-well voltage is 6.47 V with a 20 ns rise, 6.05 V with 80 ns,
5.96 V with 120 ns and 5.88 V with 200 ns, against the 6 V screen. The margin
at the limit is 0.12 V. The benches drive the 200 ns edge. The limit belongs
in the pre-driver: the pad-side controller cannot be relied on to provide it.

Drive every logic-controlled gate to VDD or VSS. PG always has a resistive
drive. With VDD valid, release the read path before releasing the PL clamp,
then assert bit inhibit and word select. On release turn select off, clear
WL, then clamp PL and restore BL idle levels. Keep BUSY high until these
settle. Keep PL clamped throughout read, even when VPP is at zero. This
avoids tying a VDD-driven read switch drain directly to a VPP well.
The [test timings](../sim/compact-macro-bias/README.md) exercise this
order. #932 must implement non-overlap and verify actual slew and recovery.
#928 owns the read circuit beyond the isolation switches.

## 2. Limiter and intact cell loss

The [parent supply figures](compact-macro-decision.md#5-vpp) give
8.09–8.75 V at **250 µA**. The 10 µA observation covers just one corner.
Use a design target of 110 µA from the ballast into a short, reserving
current for the drivers and leakage. This needs at least 8.75 V / 110 µA
= 79.55 kΩ. Three 18-square sections give 108 kΩ by nominal sheet
resistance. The model, including geometry and contacts, gives
79.73–154.46 kΩ over the grid. The lowest value bounds the DC contribution
from VPP through the ballast at 109.8 µA even before switch resistance.
Segmentation also reduces the drop per section. Both ends relative to
the well are tested separately.

Use **VPP − (PL − CN) = Iball × (Rswitch + Rlim) + CN**. The bench
measures both drops directly before dividing by current. Subtracting two
rounded 8.5 V readings would lose the result. At **8.5 V and 85 °C**,
the worst modeled loss is **20.21 µV** (SS, VDD = 3.0 V, 21 formed peers).
With all peers intact the sweep gives 3.26–7.03 µV. With 21 formed
it gives 17.30–20.21 µV. The [full breakdown by process and VDD](../sim/compact-macro-bias/records/20261226-053139-e7c79a2.md#before-breakdown-at-85-v-85-c)
retains both loads.

| Contribution at the worst loss point | Current | Model or measurement |
|---|---:|---|
| Addressed intact oxide | 0 modeled | Capacitor only, no DC tunnelling law. Same for an intact peer. |
| 21 formed peers | 21 × 6.246 pA | One measured `peerpl` current through 10 kΩ and inhibited LDNMOS, multiplied at PL |
| Isolated well | 8.464 pA | `diode_dw2ps` with assumed geometry |
| Off PL clamp | 17.19 pA | Residual of the PL node current balance, including numerical leakage |
| Ballast total | 156.82 pA | `Vball` ammeter |
| Other 63 cells on BL | Outside PL sum | `colbl` and `otherbl` currents are replicated at their own return or inhibit driver. BL and access loss enter through CN. |
| Idle word drivers, gate divider, WL feed, global bleed | Outside PL sum | Parallel pump loads in section 3 |

Here the switch contributes 0.546 µV (3.48 kΩ), the limiter 19.667 µV
(125.41 kΩ) and CN about 0.00052 µV. Model precision is limited. The DC
solver has 0.1 pA absolute tolerance and `gmin` = 10⁻¹³ S. For instance,
at 27 °C some switch drops are slightly negative at sub-µV scale.
Neither these small differences nor the apparent zero gate leakage are
physical bounds. The LDMOS models disable gate tunnelling. No measured
high-field capacitor leakage, layout leakage or pump source resistance is
available here. At the worst drop point **another 0.776 µA** through
128.9 kΩ would cost about 0.1 V. This is the sensitivity to carry into
#926 pending measurement. A short pulse also loses charging time.

## 3. Supply budget and handoffs

The macro estimate is the selected driver's pin current plus 511 times
the idle driver's pin current plus the single rail bleeder. This counts
all 512 PL switches and WL feeds, including the off-state devices.
It uses the same off-driver load for all words. The [reduced array
model](../sim/compact-macro-bias/README.md#counting-devices) documents
that approximation. #931 must repeat with extraction.

- DC before formation peaks at 84.78 µA. At FF, 125 °C, VDD 3.6 V and
  VPP 8.75 V, the active branch takes 74.44 µA (49.31 µA in the gate
  divider), the idle drivers 511 × 0.689 nA, the global bleed 9.98 µA.
- DC after formation peaks at 188.28 µA at the same corner. The largest
  ballast current is 103.50 µA. The [load table](../sim/compact-macro-bias/records/20261226-053139-e7c79a2.md#steady-loads)
  separates the three assumed filament values.
- The ballast limits the VPP path only. After PL collapses, inhibited
  columns can feed it from VDD through formed peers. At FF, −40 °C,
  3.6/8.75 V and −3σ the selected filament carries **371.07 µA**,
  including 21 × 14.02 µA from peers in addition to 76.75 µA from VPP.
  Stored charge also bypasses the DC limit during formation. Use these
  separate currents in any compliance or filament study.
- With a 6 µs rail rise before select, the idle sample reaches 10.54 µA.
  The peak is **238.88 µA** during programming (FF, 125 °C, 3.6/8.75 V).
  That leaves only 11.12 µA to 250 µA. With a forced 0.5 µs rail rise
  during the request, the peak reaches **2.18 mA** (SS, 125 °C,
  3.6/8.75 V). This voltage-source stress test exceeds the quoted load.
  Do not infer the pump maintains the imposed rail in this test. Include
  its impedance and slew in #932.
- At 1 µs into select, **24 of the 60** pulse points at 8.09 V are
  below the assumed 8 V breakdown reference. The minimum is **7.718 V**
  at SS, −40 °C, VDD 3 V. Use the time-dependent oxide voltage in #926.
  That count is a charging observation, with no statistical yield meaning.
- #927 must examine the shared-PL dose. Before formation the inhibited
  BL is 2.34–2.86 V and the intact peer CN is 0.58–1.64 V in DC.
  Its oxide can still see **8.17 V** (SS, −40 °C, 3/8.75 V). These
  operating points do not demonstrate disturb immunity over 21 pulses
  or retries. A disturb failure reopens inhibition and segmentation.

**Higher set point.** A rail above 8.75 V, including any higher setting
from [gf180-charge-pump#369](https://github.com/2AMLogic/gf180-charge-pump/issues/369),
is **not covered**. At minimum VDD even 9 V on a resistor end would
already use its entire 6 V screen to the well. Recheck overshoot, power
transitions, current and all pairs before changing the range.

## 4. Device limits and supply transitions

Treat all readings as terminal voltages. The [device inventory](cell-candidates.md)
establishes voltage classes. [OI-A](breakdown-detect-decision.md) notes
the 13.98 nm gate oxide in the 10 V NMOS model. Extending the drain to
block 10 V does nothing to establish a 10 V gate rating.

| Devices | Pairs | Screen used | Basis and remaining checks |
|---|---|---|---|
| `nfet_10v0_asym`, `pfet_10v0_asym` | DS, DG, DB | 10 V | Drain blocking class, positive drain for N and negative for P relative to the other terminal. Treat the DB junction separately for forward conduction. |
| Same | Reverse DS and DG, GS, GB, SB | 4 V | Provisional design ceiling near the logic swing. Confirm reverse operation, source junction and both gate limits before signoff. |
| `nfet_06v0`, `pfet_06v0` | DS, DG, DB, GS, GB, SB | 6 V | Nameplate for all six magnitudes. Includes both BL networks and the WL read path. |
| `ppolyf_u_2k_6p0` | AB, AC, BC | 6 V | A and B are ends, C is the underlying well or substrate. Area designation only, including to C by assumption. Confirm construction and lifetime limits per [OI-5](supply-domains-decision.md). |
| Plate and VPP wells | Deep n-well or n-well to substrate | 10 V | Provisional reverse screen. PL has an explicit junction. The P pass well is strapped to VPP, bounded by the imposed 8.75 V. Other wells are at VDD (≤3.6 V) or VSS. Check isolation in layout. |

The only intended oxide breakdown is at the addressed storage capacitor.
Its two diffusions and p-well are shorted, as are the p-well and deep
n-well. Their differential is zero. The voltage across the intact storage
oxide is a programming or disturb stimulus. It is excluded from the
surviving-device screens, including for the peers whose dose #927 owns.

### Voltage evidence

The [terminal tables](../sim/compact-macro-bias/records/20261226-053139-e7c79a2.md#terminal-peaks)
are the pair-by-pair appendix to this decision. They cover 248 magnitudes,
including the two representative well junctions. The DC columns separate
the intact addressed bit from three formed states. Both include intact
and formed peer loads. The transient columns cover a pulse with forced
formation and a supply interruption with intact cells. The [direction
table](../sim/compact-macro-bias/records/20261226-053139-e7c79a2.md#direction-and-supply-transitions)
checks reverse excursions separately. All three benches returned **240/240**
complete points within the numerical screens.

| Quantity | Peak V | Limiting case |
|---|---:|---|
| Addressed access DB | 3.416 DC after, 8.265 transient | CN rises abruptly at formation, SS −40 °C, 3/8.75 V for the transient |
| Inhibited access DB | 8.750 | A formed peer follows PL while the selected cell remains intact |
| High-side pass DS and DB | 9.373 | SS −40 °C, 3.6/8.75 V, during the pulse sequence. The falling drain can go below ground. |
| High-side pass GS and GB | 2.917 | FS −40 °C, 3.6/8.75 V |
| Level shift GS | 3.659 | FS −40 °C, 3.6/8.75 V, rail interruption |
| Reverse DS and DG | 3.602 and 3.729 | WL follower during rail interruption and clamp during normal sequencing, respectively |
| Any 6 V transistor | 3.799 | WL read switch DS, FS −40 °C, 3.6/8.09 V, rail interruption |
| Resistor end to end | 3.707 | Bottom section of PG divider, SF −40 °C, 3.6/8.75 V |
| Resistor end to well | 5.976 | `feedr2`, SS −40 °C, 3/8.75 V. Only 24 mV of headroom to the assumed screen. Recheck extracted wiring and pump ripple. |

**Injection remains open.** In the normal sequence the addressed access
junction reaches 0.676 V forward (SS, −40 °C, 3.6/8.75 V). When the rail
falls during the request the pass drain-to-well junction reaches **0.765 V**
forward (SS, −40 °C, 3/8.75 V). The PL junction shares the clamp DB
nodes. Its forward excursion is included in `clampfwd`. Require pulsed
current, duration, well resistance and latch-up checks before accepting
these transitions. The blocking-voltage class cannot qualify them.

Use VDD first and remove it last. With VDD on, the off drivers stay
defined throughout a VPP ramp. The clamp holds PL near VSS during read.
In the pulse bench PL reaches at most 65.6 mV at the grounded-pin
sample and 68.8 mV at the disconnected sample after the fall. The
floating pin itself is then at most 2.33 mV. These tests start the float
from a discharged pin. They do not measure the decay time of a fully
charged disconnected supply. The bench drives the sense ports through
100 kΩ from 1 V. Check actual read margin and timing in #928. The voltage
screens do not qualify arbitrary edge rates, local wiring overshoot or
operation with VDD absent.
