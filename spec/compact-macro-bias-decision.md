# Draft: compact macro programming bias (evidence pending)

**Status** DRAFT, 2026-12-26. **Not submitted for ratification.** Work toward
part 3 of #922 (#925, still open). It concerns only the
[512 × 22 compact macro](compact-macro-decision.md). The characterization
array, splits, Run 3 and the ratified candidate definitions stay unchanged.
No exception for 6 V overstress is taken.

**No PVT evidence exists for the circuit below.** Nothing here is an input to
#929 or #932, and no dimension, limit or edge rate is handed to them. Voltages
quoted in section 1 are local single-corner probes used to choose the circuit.
The only [checked-in record](../sim/compact-macro-bias/records/20261226-053139-e7c79a2.md)
is of an earlier circuit (2 kΩ/sq resistors, a 10 V PMOS switch) and supports
no statement here.

Before this can be proposed:

- the six-bench, 1440-point batch grid on the current circuit, recorded;
- terminal-pair tables, the 8.5 V / 85 °C intact-cell loss and the pump
  budget written from that record;
- the formed-bit supply loss (`lossb`) established at −40 °C. With the stock
  well diode some corners abort with a timestep error, so their terminal
  stresses are **not established**. `lossbs` raises one capacitance parameter
  as a sensitivity measurement and can read well forward voltage low
  ([method](../sim/compact-macro-bias/README.md#the-formed-bit-supply-loss-at-40-c)).
  It needs the full grid beside `lossb`, compared corner by corner.

**Candidate approach.** Drive the selected word's PL high through a segmented
ballast. Sink the addressed BL. Use a 10 V drain-extended NMOS for access,
with its **drain at CN**. Keep the thin-oxide Candidate 1 storage element.
An already formed bit on that PL can put 8.75 V on CN while the addressed
bit is still intact. Limiting current in the addressed bit alone cannot
protect a 6 V neighbour.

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

### Cell and pitch implications (not yet a handoff)

Use `cap_nmos_03v3` W/L = 1/0.28 µm, gate CN. The access
`nfet_10v0_asym` is 8/0.6 µm total, two 4 µm fingers, gate WL, sources BL,
bulk VB. Route the centre drift drain to CN. The [two-finger PCell
precedent](../layout/README.md#sourcedrain-assignment-deliberate) faces
the opposite way in Candidate 2. Do not exchange D and S on this device.

The [#924 pitch](../layout/compact_cell_pitch/README.md) of
7.315 × 3.905 µm and its 0.322 mm² estimate would **no longer apply** if this circuit is adopted.
Besides the access change, the original cell straps the capacitor
diffusions to PL but its tap to VB. For positive PL, isolate the capacitor
p-well in a deep n-well per word, tie both wells and both diffusions to
PL, and keep the access bulk at VSS. This avoids putting the programming
voltage across a 3.3 V diffusion-to-substrate junction. The deep-well
junction to substrate now sees PL. No shared tap across words or to VB.
Re-establish the pitch, area, well isolation, native DRC and LVS.
An isolated plate that cannot be built and verified this way reopens this
decision. No size or design-rule exception is assumed.

### Driver circuit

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
3.852 V reverse gate–drain. While the follower drives the word line, the
section carries no DC load current. During read the WL pull-up drives a DC
path through the section and the 120-square bleeder, which is a VDD load: a
settled probe at SS, −40 °C, VDD 3.6 V, VPP 8.75 V gave WL 3.57036 V, FS
2.14141 V and 13.4408 µA from WL to FS. A heavier WL bleed or a shorter feed also cleared the screen,
but cost programming current or raised the pulse peak above 250 µA.

**Word-select edge assumed by the benches.** The final word-select node, which
drives the `shift` path and the `follow` gate, does not cross 0 to VDD (or back) in
less than **200 ns** in any bench. That is at most
18 V/µs at VDD = 3.6 V for a linear edge. A faster rise
couples through the follower's gate–drain capacitance and lifts the last feed
resistor further above its well. At SS, −40 °C, VDD 3.0 V, VPP 8.75 V that
resistor end-to-well voltage is 6.47 V with a 20 ns rise, 6.05 V with 80 ns,
5.96 V with 120 ns and 5.88 V with 200 ns, against the 6 V screen. The margin
at 200 ns is 0.12 V at that one corner. Whether 200 ns is a sufficient limit
over PVT is not established. A limit, if adopted, would belong in the
pre-driver: the pad-side controller cannot be relied on to provide it.

Drive every logic-controlled gate to VDD or VSS. PG always has a resistive
drive. With VDD valid, release the read path before releasing the PL clamp,
then assert bit inhibit and word select. On release turn select off, clear
WL, then clamp PL and restore BL idle levels. Keep BUSY high until these
settle. Keep PL clamped throughout read, even when VPP is at zero. This
avoids tying a VDD-driven read switch drain directly to a VPP well.
The [test timings](../sim/compact-macro-bias/README.md) exercise this
order. A driver would also have to implement non-overlap and be checked for
actual slew and recovery.
#928 owns the read circuit beyond the isolation switches.

## 2. Limiter and intact cell loss

The [parent supply figures](compact-macro-decision.md#5-vpp) give
8.09–8.75 V at **250 µA**. The 10 µA observation covers just one corner.
The design target is 110 µA from the ballast into a short, reserving current
for the drivers and leakage. This needs at least 8.75 V / 110 µA = 79.55 kΩ.
Three 36-square sections of 1 kΩ/sq poly give 108 kΩ by nominal sheet
resistance. The modelled range over PVT, and so whether the target is met at
every corner, is **not recorded**. Segmentation reduces the drop per section.
Both ends relative to the well are tested separately.

The loss is **VPP − (PL − CN) = Iball × (Rswitch + Rlim) + CN**. The bench
measures both drops directly before dividing by current. Its value at 8.5 V
and 85 °C for this circuit is **not recorded**.

Model limits that will apply to it: the intact oxide is a capacitor only,
with no DC tunnelling law; the LDMOS models disable gate tunnelling; the DC
solver has 0.1 pA absolute tolerance and `gmin` = 10⁻¹³ S. No measured
high-field capacitor leakage, layout leakage or pump source resistance is
available here. A short pulse also loses charging time (#926).

## 3. Supply budget and open questions

The macro estimate is the selected driver's pin current plus 511 times
the idle driver's pin current plus the single rail bleeder. This counts
all 512 PL switches and WL feeds, including the off-state devices.
It uses the same off-driver load for all words. The [reduced array
model](../sim/compact-macro-bias/README.md#counting-devices) documents
that approximation. #931 must repeat with extraction. **No budget is recorded
for this circuit.**

- The ballast limits the VPP path only. After PL collapses, inhibited
  columns can feed it from VDD through formed peers, and stored charge
  bypasses the DC limit during formation. Keep these currents separate in
  any compliance or filament study.
- A forced fast rail edge is a voltage stress test. It does not show that
  the pump maintains the imposed rail under that load.
- The oxide voltage is time dependent after select (#926).
- Shared-PL dose on intact peers and disturb over 21 pulses or retries are
  for #927. A disturb failure reopens inhibition and segmentation.

**Higher set point.** A rail above 8.75 V, including any higher setting
from [gf180-charge-pump#369](https://github.com/2AMLogic/gf180-charge-pump/issues/369),
is **not covered**. At minimum VDD even 9 V on a resistor end would
already use its entire 6 V screen to the well.

## 4. Device limits and supply transitions

Treat all readings as terminal voltages. The [device inventory](cell-candidates.md)
establishes voltage classes. [OI-A](breakdown-detect-decision.md) notes
the 13.98 nm gate oxide in the 10 V NMOS model. Extending the drain to
block 10 V does nothing to establish a 10 V gate rating. These are the
screens the bench grades, not results.

| Devices | Pairs | Screen used | Basis and remaining checks |
|---|---|---|---|
| `nfet_10v0_asym` | DS, DG, DB | 10 V | Drain blocking class. Treat the DB junction separately for forward conduction. |
| Same | Reverse DS and DG, GS, GB, SB | 4 V | Provisional design ceiling near the logic swing. Confirm reverse operation, source junction and both gate limits before signoff. |
| `nfet_06v0`, `pfet_06v0` | DS, DG, DB, GS, GB, SB | 6 V | Nameplate for all six magnitudes. Includes both BL networks and the WL read path. |
| `ppolyf_u_1k_6p0` | AB, AC, BC | 6 V | A and B are ends, C is the underlying well or substrate. Area designation only, including to C by assumption. Confirm construction and lifetime limits per [OI-5](supply-domains-decision.md). |
| Plate, VPP and MID wells | Deep n-well or n-well to substrate | 10 V reverse | Provisional. Forward voltage is probed and has no qualified limit. Check isolation in layout. |

The only intended oxide breakdown is at the addressed storage capacitor.
Its two diffusions and p-well are shorted, as are the p-well and deep
n-well. Their differential is zero. The voltage across the intact storage
oxide is a programming or disturb stimulus. It is excluded from the
surviving-device screens, including for the peers whose dose #927 owns.

**Injection remains open.** Forward excursions of the access, pass and clamp
junctions need pulsed current, duration, well resistance and latch-up checks.
The blocking-voltage class cannot qualify them.

Use VDD first and remove it last. With VDD on, the off drivers stay
defined throughout a VPP ramp. The clamp holds PL near VSS during read.
The benches start the floating pin from a discharged state and do not measure
the decay of a fully charged disconnected supply. They drive the sense ports
through 100 kΩ from 1 V; read margin and timing are for #928. The voltage
screens do not qualify arbitrary edge rates, local wiring overshoot or
operation with VDD absent.
