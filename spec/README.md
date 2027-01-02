# spec/

Ratified targets, the split-axis plan, and decision records. Spec changes land here with a DR; agents never relax a ratified spec to make results pass.

## Decision records

- [`cell-candidates.md`](cell-candidates.md) — cell candidates
- [`split-axis-plan.md`](split-axis-plan.md) — grid size N and split-axis plan
- [`architecture.md`](architecture.md) — program/read architecture
- [`program-voltage-decision.md`](program-voltage-decision.md) — on-die vs. off-die program voltage (ratified, provisional) plus a proposed demo-only amendment
- [`run3-pump-requirement.md`](run3-pump-requirement.md) — Run 3 demo on-die program-supply requirement: loaded VPP envelope, load by phase, pump footprint budget, fallback and the exact supplier draft (proposed)
- [`supply-domains-decision.md`](supply-domains-decision.md) — supply-domain inventory (supply and return nets, domain-crossing rule, open items)
- [`pdk-pin-decision.md`](pdk-pin-decision.md) — open_pdks pin and fail-visible PDK revision check
- [`candidate3-read-bias-decision.md`](candidate3-read-bias-decision.md) — Candidate 3 (Region III) read bias: n-well tied to the read rail
- [`run3-demo-variant.md`](run3-demo-variant.md) — nine-bit (3 × 3) SPI-addressed demo selected for the Run 3 attempt (floorplan revision proposed for operator ratification)
- [`run3-test-chip-floorplan.md`](run3-test-chip-floorplan.md) — earlier direct-pad quarter-slot proposal and its instance, pad and core-area budgets
- [`run3-bench-plan.md`](run3-bench-plan.md) — Run 3 test chip bench plan: V_bd, resistance and read-margin extraction for direct-pad cells (proposed)
- [`run3-bench-fixture-requirements.md`](run3-bench-fixture-requirements.md) — Run 3 bench fixture needs on the pad ring, delivery form (open) and measurement route (proposed)
- [`run3-c2-fallback-proposed.md`](run3-c2-fallback-proposed.md) — Run 3 fallback variant: bare-capacitor Candidate 2 (`2F`), native-runset census and cost comparison (proposed)
- [`capacitor-geometry-decision.md`](capacitor-geometry-decision.md) — capacitor-geometry split levels: Minimum and 2x-area W/L per moscap device (implements the ratified "process-minimum legal W/L")
- [`pdk-pcell-drc-exception-decision.md`](pdk-pcell-drc-exception-decision.md) — scoped DRC exception for findings inside unmodified PDK PCell geometry only (operator ruling 2026-11-15, #299)
- [`mdn-10d-orientation-exception-decision.md`](mdn-10d-orientation-exception-decision.md) — MDN.10d exception for the rotated Region II access transistors: the deck check is x-only (operator ruling 2026-12-04, #754)
- [`digital-lvs-well-pins-decision.md`](digital-lvs-well-pins-decision.md) — digital LVS checks the supply pins and their well ties on the routed GDS (#484, #631)
- [`work-plan-gate-decision.md`](work-plan-gate-decision.md) — WORK_PLAN plan-body gate: hold suffixes the installed Guide generator emits, by section; hand-added ones stay banned (operator ruling 2026-12-01, #677; supersedes #420/#430)
- [`measurement-matrix.md`](measurement-matrix.md) — measurement matrix and extraction protocol for programming yield, read margin and retention (ratified, with open retention stress points)
- [`leg-design-record.md`](leg-design-record.md) — program-leg and read-leg design choices at transistor level (design-stage record)
- [`spi-register-implementation-decision.md`](spi-register-implementation-decision.md) — SPI register file and sequencer implementation choices, with Amendment A1
- [`hv-pad-protection-decision.md`](hv-pad-protection-decision.md) — program-voltage pad and protection approach for the Run 3 test chip (proposed)
- [`program-bias-scheme-proposed-decision.md`](program-bias-scheme-proposed-decision.md) — program bias scheme against access-device ratings (proposed)
- [`tddb-weibull-plan-proposed.md`](tddb-weibull-plan-proposed.md) — constant-voltage time-to-breakdown and sub-programming soak plan (proposed)
- [`time-to-breakdown-decision.md`](time-to-breakdown-decision.md) — time-to-breakdown capture: the breakdown-detect finding (no on-die signal to time) and the digital capture built against an abstract `bd_detect` input, register-map amendment A2 (proposed; the detect front end is #783)
- [`breakdown-detect-decision.md`](breakdown-detect-decision.md) — breakdown-detect front end: the sensed quantity (the ballast drop), the switched-divider sense element with a dedicated static threshold element, the targets and the port list that parts 3 to 7 of #783 build to (design-stage decision; nothing drawn or simulated yet)
- [`vbd-sensitivity-comparison-proposed.md`](vbd-sensitivity-comparison-proposed.md) — program and read evidence at sourced V_bd sensitivity points (proposed)
- [`path-exception-decision.md`](path-exception-decision.md) — one-time rewrite of machine-path prefixes in 28 committed reports: the bounded exception to append-only evidence, how it was checked, and what it does not cover (#759)
- [`run3-test-path-decision.md`](run3-test-path-decision.md) — bit-line test path for direct resistance measurement on the Run 3 demo: the analog pad cell's leakage, the test switch's stress and rating assumption, the precheck reading, the standalone-frame pad table (proposed)
- [`run3-demo-sizing.json`](run3-demo-sizing.json) — area and pad budget data for the Run 3 demo
- [`klt-0.10.0-mv-marker-decision.md`](klt-0.10.0-mv-marker-decision.md) — the `Dualgate` / `Nwell` marker growth that `klt gen mos_array` draws in klayout-tools 0.10.0 (#6503) on the dbu 0.001 regeneration: per-stream XOR, like-for-like native DRC, LVS and geometry-claim evidence; operator ruling: accept after re-deriving the Candidate 3 padding on 0.10.0, 1.29 um fallback; partial evidence, sweep and final streams stay in #448
- [`klt-0.10.0-mv-marker-xor.json`](klt-0.10.0-mv-marker-xor.json) — raw per-layer XOR record behind the decision above (14 streams; `scripts/xor_layout_streams.py` output)
- [`run3-macro-1k-and-hv10-pullup-decision.md`](run3-macro-1k-and-hv10-pullup-decision.md) — `antifuse_macro` `ppolyf_u_1k_6p0` (`2 × 15 µm`) ballast and `ls_hv10` `pfet_06v0` (`5 × 0.6 µm`) pull-up substitutions for Run-3 shuttle integration, `ngspice` PVT evidence, `1 kΩ/sq` wafer consequences, and `VDDH_II` safe operating envelope (proposed; operator ruling on #866)
- [`compact-macro-decision.md`](compact-macro-decision.md) — compact antifuse macro (512 words × 22 bits, 11,264 Candidate 1 cells, pad-free): 64 × 176 organization with the word line and plate line cut per word, port list, control protocol and timing, `VPP` off and supply sequencing, outline and pin sides (proposed; part 1 of #922)
- [`compact-macro-bias-decision.md`](compact-macro-bias-decision.md) — compact macro programming bias: PL-driven scheme, 10 V access device, 6 V selectors and level shifters, the 108 kΩ limiter, what every device sees over PVT, the loss before breakdown and the pump current (proposed; part 3 of #922)
