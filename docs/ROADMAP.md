# Roadmap

An antifuse characterization vehicle on gf180mcu: three cell candidates whose
breakdown, programmed resistance and read margin are to be measured per split,
on the 32x32 array and on a shuttle placement. The placement now targets the
nine-bit (3 x 3) SPI-addressed demo; the earlier 36-cell direct-pad chip stays
on tree as its historical comparison.

Status as of 2026-12-05, `main` @ `d6a5fa7a`; issue and PR states as read that
day. `signoff/report.json` stays the T1 verdict of record.

## Where it stands

Two tracks: the Run 3 attempt (epic #203, the operator's checklist; no space
secured, GDS 2026-12-16 only if obtained) sets the order of work; the T1
ladder (tracker #10) is graded for the whole mixed-signal block and moves
when array-level evidence exists.

**Run 3 attempt (#203).** No Run 3 space is secured (operator, 2026-11-29).
The operator selected the small-area SPI demo as the placement target (#595)
and ruled on PR #599 for a 3 x 3 array, nine bits; the starting figure for its
area is about 0.25 mm². `spec/run3-demo-variant.md` is Proposed for operator
ratification.

| Piece | State | Evidence |
|---|---|---|
| Demo variant and sizing (#595) | closed; PR #599 merged 2026-12-03 | `spec/run3-demo-variant.md`, `spec/run3-demo-sizing.json` |
| 3 x 3 array with its selectors (#633) | closed | `layout/array_3x3/` |
| Program and read legs (#634) | closed | `layout/demo_legs/`, `sim/demo-legs-post-layout/` |
| Demo top checks (#636), routing (#722), intended-top LVS (#723) | closed; standalone LVS matches all 9,412 devices, 4,178 nets and 16 pins on the post-A2 macro (#820) | `layout/demo_top/README.md`, PRs #703, #734 and #736 |
| Host pad and supply wiring (#724) | open, `loom:blocked` | waits on the host handoff under #203 |
| Fill and final die checks (#725) | open, `loom:blocked` | waits on #724 and #448 |

With four dedicated pads the demo measures 0.398806 mm² at full ring pitch or
0.358206 mm² by LEF footprint, both over the 0.25 mm² figure. Host pad and
supply wiring, fill and the final die checks are pending before pre-GDS
disclosure review.

**Earlier direct-pad chip (historical comparison)**

| Piece | State | Evidence |
|---|---|---|
| Floorplan, counts, pad budget (#206) | merged, status Proposed | `spec/run3-test-chip-floorplan.md`: 36 instances, 48 slots, private PL, shared BL/WL |
| HV pad and protection (#210) | merged, status PROPOSED | `spec/hv-pad-protection-decision.md`, `sim/hv-pad-protection/`, `design/hv-pad/` |
| Bench plan (#212), fixture needs (#260) | merged, status Proposed | `spec/run3-bench-plan.md`, `spec/run3-bench-fixture-requirements.md` |
| Breakdown models (#204, #205, #208, #209) | merged; 12 of 15 parameters `assumed`, the three oxide thicknesses `literature` (PDK `toxe`) | `docs/breakdown-*.md`, `design/breakdown/breakdown_params.spice` |
| Candidate 1 bitcell | four points drawn: curated deck clean, native runset 5 findings each (`DBU` and die-level density); LVS match | `layout/cell_candidate1/` and its three split points |
| Candidate 3 bitcell | four points drawn: curated deck clean; native runset 6 findings on the Minimum point and 5 on `Amin_G2x` (`DBU` and die-level density), none committed for the two `A2x` points; LVS match | `layout/cell_candidate3/`, `layout/array_region_iii/` |
| Candidate 2 bitcell (#207) | closed 2026-11-17; four points drawn, LVS match on all; curated deck 17 findings on the two `Amin` points and 35 on the two `A2x` points, every one inside the unmodified `nfet_10v0_asym` PCell; native runset 26 to 47 | `layout/cell_candidate2/` and its three split points |
| Candidate 2 fallback (#372) | drawn as bare capacitors: curated deck clean, native runset 5 die-level findings; LVS match | `layout/cell_candidate2_fallback/` |
| Full-chip assembly (#211) | closed 2026-11-18; 31 of 36 instances placed, LVS `match`; not DRC clean: 85 curated findings, all inside the unmodified PCell, 106 native-stage findings and 29 antenna findings, with a clean density stage | `layout/run3_top/`, PR #402 |

The floorplan's eight measurement cells are all drawn. Its area table still
carries estimates: 360 µm² per Candidate 2 instance, marked "not drawn", and
72 µm² for the twelve Candidate 1 `G2x`/`A2x` instances. The two Candidate 3
rows are measured.

**T1 ladder (#10).** `signoff/report.json` (klt 0.8.0): `tier: null`, 14 of 22
rows met. Analog meets items 1, 2, 4, 9, 10 and 11. Digital meets items 1 to
4, 7 and 9 to 11, the first six on the post-A2 N = 32 build since 2027-01-01
(#820); `5.digital`, `6.digital` and `8.digital` are unmet.
`3.analog` grades `unmet` / `check_failed`: its DRC
evidence is graded on the native runset, which reports 5 findings on the
Candidate 1 bitcell, superseding the curated-deck `clean` the row once rested
on. `2.analog` has been `met` since 2026-11-26 on the addressed array's
layout attestation. The other layout-backed analog met rows (`4.analog`,
`11.analog`) still rest on the Candidate 1 bitcell only. Both hygiene rows
are `met` again on the item 10 re-attestation (#807), which repins the
README, CI workflow and architecture. Apart from analog DRC,
each unmet row grades `no_evidence`.

**Digital block.** The pre-#639, pre-A2 `antifuse_digital_top` is routed (`rtl/pnr/`), `klt drc`
clean, and its post-route SPEF-annotated STA meets setup and hold at all 15
corners (issue #446). The signoff manifest retains the historical synthesis, layout,
DRC, LVS, SDF, power-delivery and characterization evidence. Digital items 1–4, 7, 8 and 11
await evidence for the pump interface and A2 capture logic.
`5.digital` is uncited: the 50 ns clock target is a P&R input, not a ratified
spec value. The A2 50 ns timestamp bin and zero residual synchronizer
offset come from RTL simulation. The post-A2 route's 15-corner routed STA
closes 52 ns and not 20 MHz under an ideal clock, with the sole failing corner `ss_125C_1v62` outside
row 1's 3.3 V-class `VDD_LOGIC` (`rtl/sta/a2`, issue #857); a
propagated-clock qualification, a ratified clock and detector-path qualification are open. The same historical macro is built at N = 3 for
the nine-bit demo.

**Repo checks.** CI has run on pull requests and pushes to `main` since PR
#15 merged on 2026-11-26 (#14 closed): `npm run check:ci`,
`./signoff/verify.sh`, the layout regenerations and
`./design/check-netlists.sh`. It is green on `main` at `d6a5fa7a` (run
47452267743, 2026-12-05): 944 unittest cases, all passing or skipped (22
skipped); the six `check_*` scripts exit 0
(`check_artifact_manifests.py` reports "checked 46 manifest(s): ok"); the
committed signoff verdict matches a fresh grade and all seven design checks
pass. #225 is closed as not planned (2026-12-06), superseded by the
[#346 ruling](https://github.com/2AMLogic/gf180-antifuse/issues/346#issuecomment-6922748832):
`3ae1a8e8` grandfathered the 34 ruling-era manifests into
`manifests/artifacts/grandfathered.txt`, and the committed `sim/` bytes, the
stored objects and the manifests stay as they are.

## Now

The list is empty. Its one entry, the CI bootstrap (#14), landed on
2026-11-26 with PR #15. Of the open issues this page names, three were in
progress as read that day: #177 (`11.digital`), #638 (the demo's loaded `VPP`
envelope and fallback) and #762 (the KLT LVS mismatch). The rest are parked
below or with the operator.

## Next

- **Demo integration.** #724 connects the routed demo to the Run 3 host pads
  and supplies; #725 then fills the wired die and records native DRC, curated
  DRC and the wafer.space precheck. #724 is parked on the host handoff under
  #203 (the agreed frame revision, allocated pad sites and supply bindings);
  #725 is parked on #724 and on #448.
- **Bench record tooling.** Done by #953 for the two breakdown records:
  [`measurements/TEMPLATE-tddb.md`](../measurements/TEMPLATE-tddb.md) (OPEN-T5)
  and
  [`measurements/TEMPLATE-time-to-breakdown.md`](../measurements/TEMPLATE-time-to-breakdown.md)
  (OPEN-D5), both checked by `scripts/check_measurements.py`. The formats follow
  Proposed specs; no record has been taken.
- **Floorplan area table from drawn footprints.** An edit to a Proposed
  record that is now the historical comparison; it rides that record's
  ratification.

## Later

- **Array layout and analog T1 rows 2, 3, 4, 7, 11.** The N = 32 array is
  drawn: `layout/array_32x32/` holds the compact 0.172185 mm² floorplan,
  native GF180D LVS matches all 2,944 devices, 1,611 nets and 75 pins, and
  `2.analog` is `met` on its layout attestation. N = 32 stays a working
  target (`spec/split-axis-plan.md`). Open on the array: MDN.10d on all 352
  rotated Region II access transistors (#754) and the released KLT 0.9.2 LVS
  mismatch (#762); native DRC reports 259 markers on Ubuntu. No array-level
  DRC-clean, LVS or post-layout report is cited, so `3.analog` and `7.analog`
  stay `unmet` and `4.analog` and `11.analog` rest on the Candidate 1
  bitcell. Which candidate leads waits on measured V_bd.
- **Analog items 5, 6, 8.** First: which read-margin, `I_ref` and yield rows
  get ratified limits? Item 6 needs measured breakdown data.
- **Digital timing (`5.digital`).** On the pre-A2 route the suite
  passes 21/21 with partial SDF annotation at the 50 ns clock, and setup and
  hold close at all 15 corners (issue #446). `5.digital` stays uncited while
  the 50 ns target is a P&R input (`rtl/README.md`). First: is it a
  requirement?
- **On-die program voltage for the demo (#637).** Operator direction of
  2026-11-30 reopens `spec/program-voltage-decision.md` for the nine-bit
  demo, to save the dedicated pad. Parked on #638.
- **Silicon measurements** in `measurements/run3/records/` (none today),
  replacing `assumed` breakdown parameters. First: is a slot secured?

## Blocked and waiting

Operator decisions:

- **Slot and offering (#203).** No Run 3 space is secured; the operator will
  attempt a small placement. Slot purchase (deadline 2026-12-09) and GDS
  (2026-12-16) apply only if space is obtained. The demo's host frame, pad
  sites and supply bindings ride on the same handoff.
- **MDN.10d at 90° (#754).** Whether the process permits the Region II access
  transistor at 90° is undecided. Until it is, the finding stays an open
  violation on all 352 rotated copies in the compact array.
- **Bare PL bond pad on the slot template**
  (`hv-pad-protection-decision.md` "Principal dependency", fixture note R1).
  The direct-pad chip's dependency: if every pad must go through a ring pad
  cell, no program voltage above about 6.5 V reaches a cell. The nine-bit
  demo replaces the 36 private plates with one dedicated `VPP` terminal.
- **Ratifications.** The direct-pad floorplan, HV pad, bench plan, fixture
  note, `program-bias-scheme-proposed-decision.md` (PL-driven or BL-driven
  programming), the nine-bit `spec/run3-demo-variant.md` and
  `spec/tddb-weibull-plan-proposed.md` (PR #256, merged 2026-12-03) are all
  merged as Proposed. Layout proceeds against the proposed nine-bit target.
- **Pre-GDS invention-firewall check**, named in #203; it has no issue of its
  own until a slot exists.

Upstream or infrastructure: **#341** is parked on klayout-tools#5863 (closed
upstream 2026-11-17); **#448** on the v0.10.0 PyPI release that carries the
DBU fix (klayout-tools#6897, open); **#338**, the foundry conversation on the
unmodified `nfet_10v0_asym` PCell, until after Run 3 (operator, 2026-11-29);
**#12** is parked. #118 closed 2026-11-30 with both `10.*` rows `met`, and
#267 closed 2026-11-23 with `sim/run_corners.py` gone from the tree.

## Not planned

- A 32x32 array on the Run 3 attempt (#203); it targets the nine-bit (3 x 3)
  SPI-addressed demo instead. The nine-bit request changes the attempt only.
- Waivers, hand-edited PCell geometry or device swaps for Candidate 2 (#207).
- Application or use-case content (`CLAUDE.md`). The repo is public under
  Apache-2.0 (PR #518); any further visibility change is the operator's.
