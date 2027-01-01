# Work Log

Merged PRs and closed issues from the last 30 days at the first Guide snapshot.

## Archives

- [2026-10](work_log/WORK_LOG_2026-10.md)
- [2026-09](work_log/WORK_LOG_2026-09.md)

## Entries

### 2027-01-01

- **PR #1034**: Accept a store-held layout where records and checks read a layout over 5 MB from the checkout
- **PR #1035**: feat(spec): size the demo from the post-A2 N=32 digital macro (#820)
- **PR #1032**: feat(erc): run the supply and well-tie ERC on both post-A2 digital routes
- **PR #1028**: feat(layout): move the antifuse_macro core onto the post-A2 digital macros
- **Issue #1033** (closed): Accept a store-held layout where records and checks read a layout over 5 MB from the checkout

### 2026-12-31

- **PR #1027**: test(rtl): gate-level simulation of both post-A2 builds, zero delay and SDF (#820)
- **PR #1024**: demo_top: trial denser post-A2 N = 3 floorplans against the 0.25 mm2 figure
- **PR #1023**: feat(layout): move run3_standalone onto the post-A2 digital macros
- **PR #1022**: Tie the demo_top macro's bd_detect input low
- **PR #945**: feat(layout): place demo_top on the post-A2 N = 3 digital macro
- **Issue #1019** (closed): demo_top: bring the compact N = 3 array inside the 0.25 mm2 area figure
- **Issue #946** (closed): Tie the demo_top macro's bd_detect input low

### 2026-12-30

- **PR #1015**: refactor(sim): retire the re-export facade on eight runners
- **PR #1013**: refactor(sim): share stored-object footer and corner warning summary across compact macro recorders
- **PR #1014**: refactor(layout): count compact-layout DRC markers through one shared classifier
- **PR #1012**: chore: remove seven unused helpers and constants
- **PR #1011**: refactor(sim): write compact macro run provenance once for all five drivers
- **PR #1004**: feat(layout): breakdown-detect front-end layout with DRC and LVS (#817)
- **Issue #935** (closed): Retire the re-export facade on the simulation runners that only tests import
- **Issue #1005** (closed): Deduplicate stored-object footers and corner warning summaries in compact-macro recorders
- **Issue #1009** (closed): Count compact-layout DRC markers through one shared classifier
- **Issue #998** (closed): Remove seven unused helpers and constants from the compact-macro and breakdown-detect scripts
- **Issue #1010** (closed): Write compact macro run provenance once for all five simulation drivers
- **Issue #817** (closed): Breakdown detect 5/7: layout of the front end with DRC and LVS

### 2026-12-29

- **PR #1006**: feat(breakdown-detect): capture decks for intact pulse, idle pad and breakdown during the pulse (#816)
- **PR #997**: feat(layout): compact-macro periphery layout with DRC and LVS (#933)
- **PR #999**: feat(layout): pitch-match the compact-macro periphery to the array (#933)
- **PR #1001**: feat(layout): compact macro assembly, fill, DRC and views (#934, LVS outstanding)
- **PR #1007**: fix(layout): restore native HRES coverage of the high-sheet poly resistors (#1000)
- **Issue #933** (closed): Compact macro 8b: periphery layout with DRC and LVS
- **Issue #1000** (closed): Restore native HRES coverage for high-sheet poly resistors missing P+ heads
- **Issue #816** (closed): Breakdown detect 4/7: false detects on an intact cell, detection efficiency and blind interval at schematic level
- **Issue #721** (closed): Route and integrate demo_top for Run 3: the 16 inter-block joins, pad ring and host frame, and fill; then die-level DRC, LVS and the precheck
- **Issue #725** (closed): Fill the wired quarter die and record native DRC, curated DRC and wafer.space precheck

### 2026-12-28

- **PR #995**: docs: Guide document maintenance update
- **PR #994**: refactor(sim): share fleet submission and report persistence between the compact macro drivers
- **PR #991**: feat(compact-macro): periphery and pad-free macro top schematic (#932)
- **PR #992**: refactor(sim): share stopped-run finalization between the compact macro yield and disturb recorders
- **PR #986**: sense(compact-macro): on-macro current-threshold sense path, read margin and read time (#928)
- **PR #989**: refactor(sim): share saved-deck report loading across the three deck-runner models
- **Issue #993** (closed): Share compact macro fleet submission and report persistence policy
- **Issue #932** (closed): Compact macro 8a: periphery and macro top-level schematic (decoders, level shifters, limiter, control)
- **Issue #990** (closed): Share stopped-run request finalization between compact macro yield and disturb recorders
- **Issue #928** (closed): Compact macro 6/9: word-parallel on-macro sensing, read margin and retention
- **Issue #964** (closed): Share saved-deck report loading across the three deck-runner models

### 2026-12-27

- **PR #988**: evidence(breakdown-detect): extended-ramp fe_lat timing record at 225 settings (#815)
- **PR #987**: evidence(compact-macro-yield): programming yield against pulse width at 8.09, 8.49 and 8.75 V
- **PR #985**: evidence(compact-macro-disturb): rerun the unmeasured benches with stocks in one run (#984)
- **PR #982**: layout(compact-macro): draw, netlist and verify the 64 x 176 cell array (issue #929)
- **PR #983**: Compact macro 5/9: disturb of unselected cells over a programming session, and soak condition
- **PR #981**: fix(compact-macro-bias): derive well-table headings from their bench columns
- **Issue #815** (closed): Breakdown detect 3/7: schematic and netlist, with threshold, latency and assertion time across PVT
- **Issue #926** (closed): Compact macro 4/9: programming yield against pulse width at 8.09, 8.49 and 8.75 V
- **Issue #984** (closed): Compact macro disturb: run the unmeasured benches from #927
- **Issue #929** (closed): Compact macro 7/9: cell-array schematic and layout with DRC and LVS
- **Issue #927** (closed): Compact macro 5/9: disturb of unselected cells over a programming session, and soak condition
- **Issue #980** (closed): Derive compact bias well-table headings from their bench columns
- **PR #978**: sim(compact-macro-bias): stock card completes the 52 cold corners under the step tolerance
- **PR #975**: Compact macro 4/9: stock card's cold formed-bit fall; 188 measured, 52 still unresolved, held-bench sensitivity
- **PR #977**: chore: remove unused imports and never-read locals from layout, render and model scripts
- **Issue #925** (closed): Compact macro 3/9: program bias scheme within device ratings, limiter and pre-breakdown drop
- **Issue #976** (closed): Remove unused imports and never-read locals from layout, render and model scripts

### 2026-12-26

- **PR #973**: Compact macro 3/9: formed-bit supply loss over the grid; stock card unresolved at 52 corners at -40 C
- **PR #974**: refactor(rtl): share the check and rerun dispatch of the synthesis launchers
- **PR #971**: sim: record the compact macro bias PVT grid and propose the bias decision
- **PR #970**: refactor: share select-channel routing and M5 trunk hookup in gds_helpers
- **PR #969**: refactor: share the metal-stack probe of the two physical verifiers
- **PR #965**: sim: compact macro bias bench and draft circuit note (evidence pending)
- **PR #876**: feat(sim): publish schematic breakdown detector PVT and OI-B record
- **Issue #972** (closed): Share synthesis check and rerun dispatch across the three build launchers
- **Issue #967** (closed): Share the select-channel routing and M5 trunk hookup between the two layout routers
- **Issue #968** (closed): Consolidate physical metal-stack connectivity verification
- **PR #963**: sim: five-corner record for disabled-pump isolation and idle bias (#959)
- **Issue #959** (closed): External VPP fallback: show disabled-pump isolation and idle bias on the assembled rail

### 2026-12-25

- **PR #961**: sim: shared-rail disabled-pump isolation and idle-bias bench (#959)
- **PR #962**: Record: no demo_analog configuration programs within device ratings (#957)
- **PR #960**: Record that no pump configuration meets the VPP band and clamp limit
- **PR #955**: Add templates and format checks for the time-to-breakdown and tddb records
- **PR #952**: chore: remove unused imports and two unreferenced constants
- **Issue #957** (closed): Demo pump: no simulated configuration programs and reads back within device ratings
- **Issue #958** (closed): Demo pump: meet the VPP delivery band and the clamp limit on one configuration
- **Issue #901** (closed): Close the EE and market findings on the demo pump integration record
- **Issue #953** (closed): Add templates and format checks for the time-to-breakdown and tddb records
- **Issue #877** (closed): Route PR #876 timing verification to a batch-enabled Doctor
- **Issue #951** (closed): Remove unused imports and two unreferenced constants

### 2026-12-24

- **PR #949**: refactor: share one channel router between the compact array and the antifuse macro builder
- **PR #947**: refactor: share router geometry emitter and pin escape in gds_helpers
- **Issue #948** (closed): Share one channel router between the compact array and the antifuse macro builder
- **Issue #944** (closed): Share the geometry emitter and array-pin escape between the two layout routers
- **PR #942**: docs(spec): propose the compact macro's organization and protocol
- **PR #940**: feat(rtl): place and check the post-A2 digital builds beside pre-A2
- **Issue #923** (closed): Compact macro 1/9: decision record for organization, interface and control protocol
- **PR #939**: docs(spec): record the one-ramp-rate decision for thin NMOS cells
- **PR #938**: feat(layout): find the smallest clean Candidate 1 cell pitch
- **Issue #937** (closed): Run 3 bench plan: ramp V_bd of the thin NMOS cell at two or more ramp rates
- **Issue #924** (closed): Compact macro 2/9: smallest DRC-clean Candidate 1 cell pitch

### 2026-12-23

- **PR #921**: fix(sim): correct clamp stress class and load hold in pump record
- **PR #903**: fix(sim): publish the demo pump integration record on the 1 nm extraction
- **PR #878**: feat(layout): migrate arrays, demos, and 2.analog to 1 nm cells
- **PR #909**: Bump Repo Skills 0.29.20 -> 0.29.29

### 2026-12-22

- **PR #918**: fix: run schematic generators once before netlist export
- **PR #917**: fix(rtl): refuse empty and blank option values in staged_synth.sh
- **PR #914**: fix(rtl): stage and validate synthesis outputs before installing the pair
- **Issue #915** (closed): Run each schematic generator once from a single list in regen-netlists.sh
- **Issue #916** (closed): Reject explicitly empty validation arguments in staged_synth.sh
- **Issue #913** (closed): Validate N=3 and A2 synthesis outputs before replacing the report and netlist
- **PR #911**: fix: render klt provenance from launched jobs
- **Issue #910** (closed): Reuse shared klt job-record reader in breakdown-detect and integrated-transition renderers

### 2026-12-21

- **PR #907**: docs: correct stale C1 cell bbox and re-budget Run 3 core area
- **PR #906**: docs: record 0.47 um C3 padding minimum beside the adopted 0.5 um
- **Issue #905** (closed): Stale measured C1 cell bbox in spec/run3-test-chip-floorplan.md and spec/capacitor-geometry-decision.md
- **Issue #904** (closed): Candidate 3 access-ring padding: the record adopts 0.50 um but its own sweep makes 0.47 um the smallest qualifying value
- **PR #891**: docs(sim): publish the 40-unit Spot replay of the 1 nm demo pump record
- **Issue #879** (closed): Publish the 1 nm demo pump Spot replay for PR 878

### 2026-12-17

- **PR #898**: Bump Repo Skills 0.27.8 -> 0.29.20
- **PR #899**: refactor: share subcell pin lookup and grid snap in gds_helpers
- **Issue #897** (closed): Share transformed pin-label lookup between the two layout routers

### 2026-12-15

- **PR #895**: refactor: share cell import and placement helpers in gds_helpers
- **PR #892**: spec: record the shared-die precheck and upstream fix for MDN.10d
- **PR #889**: fix: keep shard timings and the replay default in Spot probe records
- **Issue #894** (closed): Share cell import and placement across the Run 3 layout generators
- **Issue #754** (closed): MDN.10d on the rotated Region II access transistors: back the orientation control and settle the orientation question
- **Issue #888** (closed): Preserve shard timings and the replay load default in Spot probe records
- **PR #885**: feat: add load-deck probe and record the qualified fleet runner config
- **PR #887**: fix: pin ngspice to one thread per demo pump fleet deck
- **Issue #881** (closed): Qualify the Spot runner and load timeout for the 1 nm demo pump replay
- **Issue #884** (closed): render_matrix writes no ngspice thread pin, so the rendered fleet request oversubscribes

### 2026-12-14

- **PR #883**: fix: size demo pump fleet request for the simlong slice
- **Issue #880** (closed): Demo pump fleet replay outruns its request budgets and the simlong slice

### 2026-12-11

- **PR #874**: fix(ci): bound KLayout apt install with timeouts and retries
- **PR #872**: refactor(sim): reuse the program-leg path in breakdown signature decks
- **PR #870**: fix(sim): shard detector decks and verify stress solver settings
- **PR #869**: feat: measure schematic breakdown detector performance across PVT
- **PR #868**: fix(sim): build the fe_stress intact path with the stock cell at site (1,1)
- **Issue #873** (closed): ci: harden KLayout apt install step with Acquire timeouts, retries, and step timeout-minutes
- **Issue #871** (closed): Reuse the program-leg path builder in the breakdown signature decks

### 2026-12-10

- **PR #867**: fix(layout): regenerate standalone streams on the 1 nm grid
- **PR #864**: feat(design): add the bd_detect front end netlist and the program_leg RB_TOP tap
- **PR #863**: feat(pnr): digital macro LEF, --n3 DRC/LVS runners, A2 port check and fleet regeneration path
- **PR #862**: feat(rtl): route the post-A2 digital top, time it at 15 corners and re-quote A2 at 52 ns
- **PR #859**: fix(layout): pin array builds and probes to their attested cell streams
- **Issue #857** (closed): Follow-up (A2 / #796): tighten OI-11 TDDB ceiling to binding XMSW (~0.12 s) and close OPEN-D3 post-A2 STA
- **Issue #448** (closed): T1 item 3 (analog): regenerate the generated GDS at dbu 0.001 and re-run the native DRC reports once klayout-tools#5721 lands

### 2026-12-08

- **PR #866**: feat(layout): promote 1024-cell array_32x32 antifuse_macro default with 1k poly and deep LVS
- **PR #865**: fix(signoff): re-attest T1 item 10 over the current pins and restore its citations
- **PR #861**: feat(layout): clear DRC and antenna violations on array_32x32 antifuse_macro
- **PR #860**: docs(spec): record Amendment A3 for the §1.2 read-enable correction
- **Issue #850** (closed): spec/architecture.md §1.2 was amended without an amendment record (A2 side effect)
- **Issue #807** (closed): signoff item-10 attestation asserts pass over stale content hashes, and nothing re-checks them

### 2026-12-07

- **PR #841**: refactor: share the device helpers of the demo_legs and test_path generators
- **PR #840**: docs: add N = 3 to the decoder bench configs in verification README
- **PR #835**: refactor: drop five unread declarations and four unused imports
- **PR #837**: fix: reject a nonzero vvp exit in the decoder and SPI runners
- **PR #836**: refactor: verify.sh calls the shared supporting_evidence pin check
- **PR #823**: docs: exclude extended A2 holds from the Run 3 bench plan
- **PR #828**: docs(rtl): record the 0.10.0 foreign-host --rerun result for the N = 32 P&R report
- **PR #825**: refactor(sim): read job records via harness.klt in three sim benches
- **Issue #806** (closed): Decide the physical exposure limit for longer Run 3 A2 programming holds
- **Issue #832** (closed): signoff: drop verify.sh's inline supporting_evidence pin loop and call the copy check_signoff_pins.py already has
- **Issue #838** (closed): verification/README.md under-reports the decoder bench configurations (N=3 missing)
- **Issue #833** (closed): Use one simulator result check for the decoder and SPI benches
- **Issue #830** (closed): Remove five never-referenced module-level declarations and four unused imports left in run3_standalone, test_path, demo_legs and run3-test-path
- **Issue #824** (closed): Remove the private klt job-record readers in three sim benches: read through harness.klt.remote_jobs
- **Issue #813** (closed): Breakdown detect 1/7: record the program leg's electrical signature at breakdown over the filament distribution and PVT
- **Issue #809** (closed): Reuse the selected row and column counts when emitting XARRAY in the Run 3 CDL
- **Issue #797** (closed): Check a dw2ps diode on the shared-die VPP pad does not disturb programming (before 12-16)
- **Issue #177** (closed): T1 item 11 (Power delivery, digital partition): digital klt erc supply spec, PDN response and LVS power match
- **PR #856**: feat(layout): export pad-free antifuse_macro for shared Run 3 die
- **PR #854**: docs(spec): breakdown-detect decision record: sense the ballast drop
- **PR #853**: refactor(sim): hoist the deck-runner lifecycle into the harness
- **PR #852**: refactor(sim): move read_report/report_paths into harness/report.py
- **PR #851**: feat: sweep the Candidate 3 ring padding on klt 0.10.0 and record it
- **PR #848**: refactor: share Icarus setup and compilation between the decoder and SPI runners
- **PR #847**: refactor: share the pin-label exchange of the three LVS controls
- **PR #843**: refactor: remove unreferenced path_revision and tie_point_to_ring
- **PR #834**: refactor(layout): share the native-deck switches, invocation and summary between the block LVS runners
- **PR #829**: spec: record the klt 0.10.0 mos_array marker decision (option B) with the pre-sweep baseline evidence
- **PR #796**: feat(spi): add time-to-breakdown capture (register-map amendment A2)
- **Issue #849** (closed): Dedupe read_report/report_paths into sim/harness/report.py
- **Issue #846** (closed): Share Icarus bench setup and compilation between the decoder and SPI runners
- **Issue #844** (closed): Share one swap-two-pin-labels helper across the test_path, demo_analog and demo_legs LVS controls
- **Issue #842** (closed): Remove two unreferenced definitions: PDKPaths.path_revision with _resolve_revision, and tie_point_to_ring
- **Issue #839** (closed): Share device generation helpers between demo_legs and test_path
- **Issue #831** (closed): Share the native-deck switches, invocation and summary tail between demo_legs/native_lvs.py and test_path/native_lvs.py before #817 copies them a third time
- **Issue #827** (closed): Remove the per-bench copies of the deck-runner lifecycle in run3-pad-source-cell, run3-test-path and breakdown-detect: the evidence checks of 88ec26f6 landed in one copy only
- **Issue #814** (closed): Breakdown detect 2/7: decision record for the sensed quantity, the circuit and its targets
- **Issue #780** (closed): Time-to-breakdown capture: latch a cycle count at breakdown detect during the program pulse
- **Issue #341** (closed): Re-verify foreign-host run_pnr.sh --rerun with klayout-tools 0.10.0 (#316 AC5 remainder)

### 2026-12-06

- **PR #821**: feat(sim): evidence record for the program leg's signature at breakdown over the filament distribution and PVT
- **PR #744**: feat(signoff): cite digital ERC, P&R and LVS as 11.digital
- **PR #811**: refactor(run3_standalone): build the XARRAY selectors from the selected row and column counts
- **PR #805**: feat(sim): pair the shared-die VPP program path with and without a dw2ps pad diode
- **PR #804**: refactor(run3_standalone): replace the private worker CLI with a one-worker spawn pool
- **PR #802**: refactor(layout): reuse cdl_line in the Run 3 standalone CDL
- **PR #801**: docs(array_32x32): repeat the MDN.10d orientation controls on Ubuntu
- **PR #798**: fix(layout): write the test_path fault copy through the timestamp-free writer
- **Issue #803** (closed): Remove the private worker CLI from the Run 3 standalone generator
- **Issue #800** (closed): Reuse the block-level resistor and MOS conversion in Run 3 standalone CDL
- **Issue #795** (closed): Make the test_path lane-cut GDS digest reproducible
- **PR #793**: docs(roadmap): record the sim-bytes drop as closed, not blocked
- **PR #757**: spec: except MDN.10d on the rotated Region II access transistors as a deck artefact
- **PR #794**: docs: record the access-device overstress selection and VPP bound
- **PR #791**: refactor(layout): share cdl_line through native_deck
- **Issue #790** (closed): docs/ROADMAP.md: drop the stale #225 lines (closed as superseded by the #346 grandfather ruling)
- **Issue #789** (closed): Record the Run 3 access-device overstress condition and bench source requirements V1–V4 in spec/run3-bench-plan.md
- **Issue #788** (closed): Share cdl_line between demo_legs and test_path native_lvs runners
- **PR #784**: docs: record the breakdown-detect finding for the time-to-breakdown capture
- **PR #787**: feat: bit-line test path for direct cell resistance measurement
- **PR #785**: feat(layout): add standalone quarter-slot top with swappable array variants
- **Issue #225** (closed): Drop committed sim bytes already stored via klt artifact (cell-breakdown-model, program-bias-scheme)
- **Issue #775** (closed): Run 3 demo cell at the proposed VPP envelope: access-device overstress needs a ruling
- **Issue #781** (closed): Direct resistance measurement: bit-line test path, low-leakage guarded pad and calibration resistors
- **Issue #779** (closed): Run 3 shared full-slot die: antifuse macro with swappable array (32 × 32, Region I, nine-bit fallback)

### 2026-12-05

- **PR #782**: feat(erc): supply and well-tie check on the routed demo_top with negative controls
- **Issue #778** (closed): Run klt erc supply and well-tie checks on the routed nine-bit demo_top and commit the report
- **PR #776**: feat(sim): reproduce the PR #640 cell findings on the drawn Run 3 demo cell, VPP pad as source
- **Issue #770** (closed): Run 3 demo cell: check access-device stress, hold current and VPP rise-time sensitivity with the pad as source
- **PR #774**: docs(array_32x32): record the cause of the KLT 0.9.2 LVS mismatch
- **Issue #762** (closed): Find the cause of the KLT 0.9.2 LVS mismatch on the compact array_32x32
- **PR #773**: chore: replace machine-path prefixes in 28 committed reports
- **Issue #759** (closed): Machine paths in tracked reports and in closed issue #37
- **PR #771**: docs(array_32x32): name Ubuntu x86-64 the native DRC reference on a second matching run
- **Issue #760** (closed): Native DRC marker counts vary between macOS runs (MDP.4b); Ubuntu reference rests on one run
- **PR #769**: docs: restate README and ROADMAP status from a 2026-12-05 re-check
- **PR #768**: chore: remove six unreferenced by-products, name three kept reports
- **PR #767**: fix: run KLayout-dependent layout tests in CI, failing on skips
- **Issue #764** (closed): Root README and roadmap: stale tool-version, count and status statements
- **Issue #763** (closed): Decide on nine tracked files that nothing references
- **Issue #761** (closed): KLayout-dependent layout tests are skipped in CI
- **PR #758**: docs: index unlisted spec records, experiments and directories

### 2026-12-04

- **PR #756**: docs: record that the repo is public by operator decision
- **PR #755**: docs(array_32x32): back the MDN.10d orientation control and record why it fires
- **PR #752**: feat(array_32x32): compact floorplan with 9.39% open area in the device rectangle
- **PR #751**: chore(repo-skills): install Repo Skills v0.27.8
- **PR #747**: fix: verify digital well ties on the routed GDS
- **Issue #631** (closed): Restore VNW and VPW in the digital LVS declaration once klt can check well pins on abstracted cells
- **PR #484**: feat(signoff): cite digital gate-level LVS (match/match) as 4.digital
- **Issue #176** (closed): T1 item 4 (LVS clean, digital partition): klt lvs against the gate-level netlist with power_connectivity

### 2026-12-03

- **Issue #255** (closed): Measurement plan: constant-voltage time-to-breakdown statistics (Weibull slope, voltage acceleration) and a sub-programming soak
- **PR #256**: docs(spec): propose constant-voltage TDDB and sub-programming soak plan
- **Issue #738** (closed): Correct the verified GDS hash and guard description in demo_top standalone findings
- **PR #740**: docs: record verified demo_top GDS hash and substrate guard
- **Issue #723** (closed): Close intended-top LVS on the routed digital and analog demo blocks
- **PR #736**: feat(demo_top): verify intended-top LVS across both domains
- **Issue #731** (closed): Run 3 keep-clear model puts the low-end near pin's first trunk leg at the pin's y; the router draws it one escape stub lower
- **PR #735**: fix: model clearance for every Run 3 bundle leg
- **Issue #717** (closed): Deduplicate shared sim/ smoke, bench-staging, convergence-table, KLT-record, and make_bench --check helpers
- **PR #719**: refactor(sim): deduplicate runner, renderer and make_bench helpers
- **Issue #722** (closed): Route and probe the 16 measured opens on the nine-site demo_top
- **PR #734**: feat(demo_top): route 16 intra-core and dedicated-pad opens on metal
- **Issue #728** (closed): Derive Run 3 low-end clearance segments from the routed pad legs
- **PR #732**: fix: derive Run 3 low-end keep-clear centrelines from the routed pad leg
- **Issue #712** (closed): Split sim/demo-pump-integration/run_experiment.py (800 LOC) into model, benches, and render siblings behind facade_hooks
- **PR #733**: refactor(sim): split demo-pump-integration into model/benches/render
- **Issue #720** (closed): Program-bias --render crashes when a saved KLT error report has no corners
- **PR #727**: fix: reload a saved structured klt error as submit-error instead of crashing
- **Issue #726** (closed): Refresh demo-sizing evidence after the placed pad table changed
- **PR #729**: fix: refresh the placed pad table hash in Run 3 demo sizing
- **Issue #708** (closed): Reuse the post-layout stress probes in the nine-bit pump bench
- **PR #710**: refactor(sim): share post-layout stress probes with the pump bench
- **Issue #595** (closed): Define the minimum demo-size Run 3 variant (about 0.25 mm²)
- **PR #599**: feat: size the nine-bit (3 × 3) SPI demo for a shared Run 3 slot
- **Issue #636** (closed): Run 3 demo: DRC, LVS and wafer.space precheck on the assembled demo top
- **PR #703**: test: record intended-top LVS and quarter-slot precheck for the nine-bit demo
- **Issue #714** (closed): Split layout/demo_top/generate_demo_top.py (682 LOC) into demo_floorplan and demo_supply siblings and remove dead/duplicated code
- **PR #718**: refactor(layout): split demo_top generator into floorplan and supply siblings
- **Issue #696** (closed): README: show the layout, regenerated as it changes (commit and DRC state stated)
- **PR #715**: ci: render the layout preview without text labels
- **Issue #709** (closed): Deduplicate rtl/characterization report validators and CLI plumbing, and drop unused parameters in report_n3.py
- **PR #713**: refactor(rtl): share evidence checks across digital characterization reports
- **Issue #707** (closed): Finish layout/ shared-helper consolidation: share klt lvs, seed/terminal, via, and master-pin helpers, adopt native_deck in sweep/pex.py, and drop unused parameters
- **PR #711**: refactor: share KLT runners and GF180 layout primitives

### 2026-12-02

- **Issue #701** (closed): Extract Candidate 3 read-bias study (#75) out of sim/cell-breakdown-model/model.py and render.py into read_bias.py
- **PR #706**: refactor: consolidate the Candidate 3 read-bias study
- **PR #704**: ci: publish a rolling preview of the 32×32 antifuse array
- **Issue #639** (closed): Connect and verify the HV pump and sequencer enable on the nine-bit demo
- **PR #705**: feat(demo): add HV pump handshake, sim benches and area handoff
- **Issue #634** (closed): Run 3 demo: lay out and route the program and read legs
- **PR #698**: docs: cite the sizing commit that applies the measured legs footprint
- **Issue #646** (closed): N = 3 digital macro fails post-route setup at ss_125C_1v62 by 0.43 ns (N = 32 closes it)
- **PR #695**: fix(rtl): close the N = 3 ss_125C_1v62 setup corner via setup_margin_ns
- **Issue #693** (closed): Finish sim/ facade and helper cleanup: share check_environment in programming-yield, drop the last eager facade aliases and unused parameters across sim/
- **PR #694**: refactor(sim): share check_environment in programming-yield, drop the last eager facade aliases and unused parameters
- **Issue #677** (closed): WORK_PLAN plan-body gate and the installed Guide generator disagree on *(held)* annotations (third recurrence after #420/#430)
- **PR #692**: test(work-plan): accept generator-emitted hold suffixes by section
- **PR #675**: rtl: record the five-attempt P&R sweep that left the N = 3 hot-corner setup open
- **Issue #690** (closed): Deduplicate sim/array-slice-bench/make_bench.py and drop eager facade aliases and unused parameters in array-slice-bench and integrated-transition
- **PR #691**: refactor(sim): share slice-bench deck builders, drop eager facade aliases

### 2026-12-01

- **Issue #688** (closed): Deduplicate report loaders, transient probes, level stats, and eager aliases across sim/cell-breakdown-model and sim/program-bias-scheme
- **PR #689**: refactor: route program-bias-scheme's report decoding, one-cell probes, bench submission and level stats through cell-breakdown-model
- **Issue #683** (closed): Deduplicate the KLayout GDS drawing, diffing, and metal-stack probe helpers copied across eight layout/ scripts
- **PR #687**: refactor(layout): share the KLayout GDS drawing, diffing, write and metal-stack probe helpers through layout/gds_helpers.py
- **Issue #685** (closed): program-read-legs record labels its fleet job ids as environment.remote.job_id, which is a klt 0.7-only path
- **PR #686**: fix: fleet-job-ids label in MC record covers both klt remote shapes
- **Issue #682** (closed): program-read-legs failure diagnostics read environment.remote with the pre-klt-0.9 shape (job_id / runner_klt_version / client_klt_version)
- **PR #684**: fix(sim): read klt 0.9 fleet job records in program-read-legs
- **Issue #679** (closed): Split sim/demo-legs-post-layout/run_experiment.py (1,215 LOC) into model/benches/render siblings behind facade_hooks and remove dead code
- **PR #680**: refactor(sim): split demo-legs-post-layout runner into model/benches/render siblings
- **Issue #678** (closed): Deduplicate sim/program-read-legs/run_experiment.py MC/corner paths, drop redundant eager aliases and unused parameters
- **PR #681**: refactor(sim): dedupe program-read-legs runner orchestration, drop eager aliases and unused params
- **PR #662**: feat: route the demo legs to the 3 x 3 array and record the 45-corner post-layout run on the assembly
- **Issue #632** (closed): Ratification-key review comments are truncated to 4438 characters when posted, losing 13-19 KB of findings
- **PR #673**: test: import-smoke the two sweep scripts loaded only in-process
- **PR #672**: test: replace ten copied facade-parity tests with two shared tests
- **PR #670**: docs(sim): publish 90-pair fleet record 20261201-050946-de604aa and store record 015920
- **PR #669**: test: import-smoke the four native_deck scripts no test loaded
- **Issue #671** (closed): sweep/check.py and sweep/mechanism.py native_deck path coverage is masked by in-process loading
- **Issue #667** (closed): The native-deck shared-import path is untested in CI for four of six scripts, and the new read_xref verdict tests skip there
- **Issue #665** (closed): Deduplicate the facade-parity tests copied across ten runner test suites into one facade_hooks test and one parametrized binding test
- **Issue #664** (closed): Publish fleet evidence for the 90 terminal pairs on PR 662
- **Issue #658** (closed): Fold rtl/run_gate_sim_n3.sh into rtl/run_gate_sim.sh --n3
- **Issue #663** (closed): Deduplicate the native-deck helpers copied across layout/array_32x32 and layout/demo_legs (scrub x3, read_xref x2, digest x5, run x2)
- **PR #660**: refactor: fold the N = 3 gate-sim runner into rtl/run_gate_sim.sh --n3
- **PR #666**: refactor(layout): share the native-deck helpers through layout/native_deck.py
- **Issue #654** (closed): Pin the post-layout demo-leg measurement definitions with tests (selected-cell ammeter, exclusion threshold)
- **Issue #657** (closed): layout/demo_legs/generate.py: tag() has no production caller after leaf_name's removal
- **PR #656**: test(sim): pin the selected-cell ammeter in every program-bench deck
- **PR #659**: refactor: drop unused tag() leaf-name formatter from demo_legs

### 2026-11-30

- **Issue #633** (closed): Run 3 demo: draw the 3 x 3 array with its row and column selectors
- **Issue #635** (closed): Run 3 demo: re-size the SPI digital macro for nine bits and assemble the demo top with its pads
- **Issue #643** (closed): 3 x 3 demo record: pin-interface table does not render, plus two test/naming nits
- **Issue #645** (closed): Two recorded-evidence tables do not render: unescaped pipes in the header row
- **Issue #651** (closed): CI check: fail on Markdown tables whose header and delimiter rows disagree in cell count
- **Issue #652** (closed): CI does not rebuild-and-check layout/demo_top (and layout/run3_top) committed streams
- **PR #641**: feat: generate the 3 x 3 demo array via the shared array generators
- **PR #644**: fix: make array_3x3 pin table render, pass assert msg, rename PAIRS
- **PR #647**: feat: build the N=3 digital macro and assemble the nine-bit demo top with its pad table
- **PR #649**: fix: escape the |avg| pipes in the integrated-transition pulse table header
- **PR #650**: feat(layout): lay out the Run 3 demo program and read legs with DRC, LVS and extraction
- **PR #653**: feat: check Markdown table header widths in CI
- **PR #655**: ci: rebuild and check demo_top and run3_top streams via PEP-723-pinned scripts
- **Issue #118** (closed): Attest T1 item 10 repo hygiene for the analog and digital partitions
- **PR #630**: feat(signoff): attest T1 item 10 repo hygiene for both partitions
- **Issue #313** (closed): sim/program-read-legs: capacity_wait_s spends the same per-submit subprocess budget as the run, and a subprocess timeout is not retried
- **Issue #625** (closed): Split sim/cell-device-characterization/klt/post-layout/run_post_layout_campaign.py (385 LOC) into model, render, and CLI modules and deduplicate helpers
- **PR #628**: refactor(sim): split the post-layout campaign runner into model, render, and CLI facade
- **Issue #623** (closed): Split layout/run3_top/assemble_run3_top.py (1,168 LOC) into floorplan, routing, postprocess, and CLI modules and remove dead code
- **PR #626**: refactor: split assemble_run3_top.py into sibling modules
- **Issue #622** (closed): Split sim/characterization-report/build_report.py (1,027 LOC) into model, loaders, render, and CLI modules and deduplicate loaders
- **PR #627**: refactor: split characterization-report into model/loaders/render
- **PR #613**: docs: read the Run 3 precheck against the nine-bit Candidate 1 demo
- **Issue #600** (closed): Three simulation runners still carry their own facade __getattr__/__dir__ copies after modload.facade_hooks landed
- **PR #602**: refactor: bind the remaining facade runners to modload.facade_hooks
- **PR #610**: feat(sim): program-read-legs margin1 record 20261129-212237-1f18403 (first sharded fleet run, remote.hosts=5)
- **Issue #618** (closed): Collapse duplicated check:ci / check:all / test command chains in package.json
- **PR #620**: build: collapse check:ci/check:all chains to delegate to npm run test

### 2026-11-29

- **Issue #616** (closed): Wire sim/array-slice-bench into the CI test gate once its discovery stdout is quieted
- **PR #619**: test: silence array-slice-bench stdout and wire its suite into CI
- **Issue #615** (closed): mk_klt_requests.py's module docstring still reports 24 requests and omits the C-V files; the generator writes 48
- **PR #617**: docs: correct mk_klt_requests.py docstring: 6 files, 48 requests
- **Issue #97** (closed): Re-pin open_pdks to f6eeac7 (ciel) — fleet retires volare c6d73a3
- **Issue #454** (closed): Remove the unused Run 3 pad helper that puts L37–L48 on the wrong edge
- **PR #605**: refactor(run3_top): drop the unused slot_edge_index pad-edge helper
- **Issue #607** (closed): CI does not run sim/characterization-report/tests, so a stale characterization bundle can land unnoticed
- **PR #614**: ci: discover the sim/ unit suites in check:ci, check:all and test
- **Issue #609** (closed): Two small cleanups in the #603 klt_run_report loader: unbound dp guard, and a test assertion dropped without reason
- **PR #612**: fix(characterization-report): initialise the klt design-netlist path before its None guard
- **Issue #601** (closed): Reconcile the check_run3_pad_table docstring once PRs #594 and #598 are both on main
- **PR #604**: docs: reconcile the capacitor-half docstring in check_run3_pad_table
- **Issue #608** (closed): mk_klt_requests.py rewrites the committed, report-pinned requests/design.ngspice, so the generator is not idempotent
- **PR #611**: fix(cell-device-characterization): stage design.ngspice if absent
- **Issue #316** (closed): Follow-on: establish the foreign-host re-run byte-identity evidence for the shared report scrubber (PR #309 / #285 step 5)
- **Issue #603** (closed): characterization-report: klt run-report input and C-V klt request set for new bundle (split from #99)
- **PR #606**: feat: migrate the capacitor C-V bench to klt sim and rebuild the characterization bundle from klt run reports
- **Issue #99** (closed): Re-qualify reference sim records under open_pdks f6eeac7 as new records
- **Issue #558** (closed): run3_top README geometry basis still says the netlist disagrees with the drawn cells until #296 lands
- **PR #594**: docs(run3_top): bring the geometry basis up to date now that #296 has landed
- **Issue #597** (closed): Nothing compares run3_top.spice XC1 against the drawn cells' XC1, so the README's new equality claim is unenforced
- **PR #598**: feat(run3_top): check the netlist XC1 against the drawn lvs_reference literals
- **Issue #526** (closed): Share module attribute lookup and dir() across five simulation runners
- **PR #596**: refactor(sim): share module attribute lookup and dir() across five simulation runners
- **Issue #592** (closed): Live check: replay the guard pair on the recorded macOS KLayout 0.30.12 build and confirm 3 markers per run
- **Issue #590** (closed): Two native-replay test names state claims the suite no longer asserts
- **PR #591**: test: rename native-replay tests to state their Linux scope
- **Issue #585** (closed): Addressed-array native DRC: the archived MDN.10c / MDN.5c / MDP.4b markers do not reproduce in fresh runs
- **PR #593**: test: commit the two-build DRC separation reproducer and bind its runs
- **PR #587**: docs(layout): record native DRC replays for the addressed array and scope the filled totals to their captures
- **Issue #588** (closed): Split sim/cell-device-characterization/klt/run_klt_campaign.py (443 LOC) into model, render, and CLI modules and deduplicate campaign helpers
- **PR #589**: refactor(sim): split the klt campaign into model, render, and CLI facade
- **Issue #584** (closed): Characterize the 10 V shifter guard-spacing axis: minimum clearing spacing and the route-parasitic cost
- **PR #586**: feat: sweep the ls_hv10 guard spacing with per-point native DRC, rule instrumentation and route parasitics
- **PR #583**: Clear seven native 10 V guard findings within the existing 32 × 32 array

### 2026-11-28

- **PR #581**: chore: resync installed Loom surfaces

### 2026-11-27

- **Issue #577** (closed): HV pad --smoke exits successfully when ngspice reports a corner error
- **PR #579**: fix: return nonzero exit status from HV pad smoke on failed corners
- **Issue #575** (closed): Split sim/hv-pad-protection/run_experiment.py (385 LOC) into model, render, and CLI modules and remove dead code
- **PR #576**: refactor(sim): extract the HV pad model and record renderer
- **Issue #568** (closed): Name the klt release that reproduces the committed Run 3 GDS in the assembler's --check
- **PR #571**: fix: stop run3_top --check under the wrong klt release

### 2026-11-26

- **Issue #566** (closed): Use the routed bundle pin to set its escape direction in the Run 3 assembler
- **PR #569**: refactor: derive the Run 3 near-pin facing from the bundle pad leg
- **PR #567**: Clear the full-array GF180D density findings on the addressed macro
- **PR #565**: Clear the addressed antifuse array’s 948 gate antenna findings
- **Issue #563** (closed): Derive Run 3 bundle landing patches from the drawn pad coordinates
- **PR #564**: refactor: read the Run 3 bundle pad x from the drawn pad records
- **PR #554**: Cite reproducible full-array GDS for analog layout item 2
- **PR #553**: Assemble and verify the addressed 1,024-cell GF180 analog array
- **PR #559**: docs: point the Run 3 layout READMEs at the drawn C2-Amin-G2x master
- **Issue #556** (closed): Reconcile Region II MDN.10c and MDN.5c native DRC markers across replays
- **PR #557**: docs: record native Region II DRC replays on Linux and macOS
- **Issue #555** (closed): Update Run 3 layout documentation for the available C2-Amin-G2x master
- **PR #551**: Complete the 352-cell asymmetric Region II matrix
- **PR #550**: Route and verify the 320-cell Region III PMOS array
- **PR #549**: Route the 352-cell Region I antifuse array core
- **PR #548**: Require real contacts in analog substrate and well tie ERC
- **Issue #547** (closed): Require physical contacts in analog substrate and well tie ERC
- **PR #546**: refactor(cell-breakdown): move convergence-record renderer into render_conv.py
- **Issue #544** (closed): Move the cell-breakdown convergence report into its own renderer
- **PR #545**: fix: declare Run 3 pad ports on their own strips
- **Issue #543** (closed): Remove 120 unused pad-port declarations from the Run 3 assembly request
- **PR #542**: feat(signoff): characterize the routed digital macro across 15 corners
- **Issue #541** (closed): Characterize the routed digital macro across all 15 PVT corners and SPI contract rows for T1 item 8
- **PR #540**: Correct signed MOS capacitor routing and verify the Run 3 assembly
- **Issue #539** (closed): Correct signed MOS-capacitor gate/body connectivity in the three drawn antifuse cells
- **PR #538**: feat(signoff): verify routed logic with SDF at the 50 ns constraint
- **PR #537**: feat(erc): verify digital supply islands and well contact polarity
- **PR #535**: refactor: share SPICE instance formatter across Run 3 netlists
- **Issue #533** (closed): Share Run 3 SPICE instance formatting between the full and drawn references
- **PR #530**: refactor: compute Run 3 route clearance from interval gaps
- **Issue #527** (closed): Simplify the Run 3 route clearance calculation using interval gaps
- **PR #529**: refactor: reuse shared open_pdks pin and reader in C3 diagnosis runner
- **Issue #528** (closed): Reuse the shared open_pdks pin and SOURCES reader in C3 diagnosis
- **PR #347**: docs: sourced wafer.space Run 3 precheck reading (would-reject verdict)
- **PR #15**: ci: run reproducible design netlist and signoff checks on Ubuntu
- **Issue #14** (closed): CI: bootstrap a PR-blocking workflow, routed to the self-hosted runner (2am#525 AC4)

### 2026-11-25

- **Issue #524** (closed): Split sim/integrated-transition/run_bench.py (520 LOC) into render and CLI modules and remove dead code
- **PR #525**: refactor: split integrated-transition renderers into render.py and drop dead code
- **Issue #531** (closed): Split sim/cell-breakdown-model/model.py (1,076 LOC) into benches.py and model.py
- **PR #532**: refactor: split cell-breakdown deck builders into benches.py
- **Issue #521** (closed): Re-check #338's nfet_10v0_asym DF.6_MV / PL.4_MV findings against the upstream deck fix (fd_pv#42, merged 2026-11-02)
- **PR #523**: docs: record native DRC on fd_pv#42 deck for nfet_10v0_asym findings
- **PR #518**: Restore Apache-2.0 licence ahead of going public
- **PR #519**: refactor: split array-slice-bench runner into model, render, and CLI modules
- **Issue #517** (closed): Split sim/array-slice-bench/run_bench.py (590 LOC) into model, render, and CLI modules

### 2026-11-24

- **PR #515**: docs(sim): add Layout section to program-bias-scheme README
- **Issue #512** (closed): sim/program-bias-scheme/README.md has no Layout section documenting the new model.py / render.py siblings
- **PR #509**: docs: disclose uncited generated benches in the 9.analog signoff row
- **Issue #505** (closed): 9.analog coverage: disclose that the five run_experiment.py-driven sim experiments' benches are not cited
- **PR #511**: refactor(sim): split program-bias-scheme runner into model, render, and CLI facade
- **Issue #503** (closed): Split sim/program-bias-scheme/run_experiment.py (658 LOC) into model, render, and CLI modules
- **PR #508**: docs: record check:ci green on main and unwired CI in ROADMAP repo-checks passages
- **Issue #510** (closed): docs/ROADMAP.md relays #99's `CommittedBundleTests fails on main` claim, but no such test exists in the tree
- **Issue #504** (closed): docs/ROADMAP.md 'Repo checks' paragraph is stale: check:ci now passes end to end
- **PR #502**: signoff: attest T1 items 1 and 9 (analog) via klt signoff --attest
- **Issue #117** (closed): T1 items 1 and 9 (analog partition): attest the cell sources and testbenches with klt signoff --attest
- **PR #500**: build(design): export netlists through klt netlist instead of raw xschem
- **Issue #444** (closed): design/regen-netlists.sh: export through klt netlist instead of raw xschem so the item-1 freshness check can run on a worker (unblocks #117)
- **PR #495**: fix: honour $PDK_ROOT and record run provenance in C3 diagnosis harness
- **Issue #491** (closed): C3 diagnosis harness: honour $PDK_ROOT and record run provenance in results JSON
- **PR #478**: sim: add __dir__ to the programming-yield and program-read-legs facades
- **Issue #476** (closed): sim: the programming-yield and program-read-legs CLI facades have the same dir() blindness #465 fixed for cell-breakdown-model
- **PR #493**: docs: replace Apache-2.0 licence with proprietary notice
- **Issue #488** (closed): Licence: replace this repo's current licence with the canonical proprietary text (2am#8353)
- **PR #486**: docs(sim): diagnose C3 R_on extracted-vs-schematic gap as S/D junction geometry
- **Issue #481** (closed): Post-layout probe: C3 R_on reads ~17x lower on the extracted leg, cause unexplained (from #447)
- **PR #489**: refactor(sim): route post-layout klt submits through shared harness helper
- **Issue #487** (closed): Route post-layout klt campaign through harness.klt and share run_klt_campaign persistence

### 2026-11-23

- **PR #458**: layout(sim): probe klt pex on the three drawn bitcells and re-run the access-device bench post-layout
- **Issue #447** (closed): T1 item 7 (analog) probe: klt pex on the drawn bitcells and a post-layout re-run of the access-device bench
- **PR #479**: docs(sim): remove run_corners.py dispatcher, document direct driver commands
- **Issue #267** (closed): Remove sim/run_corners.py: dispatcher registers 4 of 8 experiments and only forwards to drivers that run directly
- **PR #459**: signoff: hash supporting_evidence pins in the offline CI guard
- **Issue #453** (closed): Offline pin guard covers evidence only; supporting_evidence hashes stay klt-gated
- **PR #477**: refactor(sim): route cell-device klt campaign submissions through harness.klt
- **PR #475**: docs(sim): name model.py/render.py in the cell-breakdown-model README; add facade __dir__
- **Issue #465** (closed): cell-breakdown-model README does not point at the new model.py / render.py siblings
- **Issue #301** (closed): Route cell-device KLT campaign submissions through harness.klt and preserve --resume

### 2026-11-22

- **PR #474**: refactor(sim): split program-read-legs run_experiment.py into model and render modules
- **PR #473**: fix(signoff): pin verify.sh grader to klayout-tools 0.8.0
- **PR #472**: test: pin full rendered records for programming-yield and cell-breakdown
- **Issue #471** (closed): Split program-read-legs run_experiment.py into model, render, and CLI modules
- **Issue #470** (closed): Add record-rendering regression tests for programming yield and cell breakdown
- **Issue #469** (closed): signoff/verify.sh fails on hosts with klt newer than 0.8.0: the committed report.json grader is not pinned
- **PR #468**: test(verification): assert monitor per test, cover d alias in guard
- **PR #467**: refactor(sim): split programming-yield run_experiment.py into model, render, and CLI modules
- **Issue #466** (closed): Split sim/programming-yield/run_experiment.py (880 LOC) into model, render, and CLI modules
- **PR #464**: refactor(sim): split cell-breakdown-model run_experiment into model and render siblings
- **Issue #463** (closed): Gate-level cocotb suite: close two self-check gaps in test_antifuse_digital_top.py and run_gate_sim.sh --check
- **PR #462**: refactor(layout): route cell_candidate1 generator through candidate1_points POINTS
- **Issue #461** (closed): Split sim/cell-breakdown-model/run_experiment.py (2,194 LOC) into model, render, and CLI modules
- **Issue #460** (closed): Route layout/cell_candidate1/generate.py through candidate1_points.POINTS
- **PR #456**: fix(rtl): close setup at both 1.62 V corners by re-routing with slow-corner optimization liberty
- **PR #455**: verification(rtl): zero-delay gate-level functional-verification of the routed digital top (21/21)
- **Issue #446** (closed): Digital timing: close setup at ss_125C_1v62 and ss_n40C_1v62 on the routed antifuse_digital_top (bounded design iteration; 5.digital stays uncited)
- **Issue #445** (closed): Digital: klt functional-verification of the routed antifuse_digital_top netlist (item 5 digital's missing report; groundwork for item 7 digital)

### 2026-11-21

- **PR #451**: fix: re-pin analog signoff evidence to post-#296 GDS hash and guard pins in check:ci
- **Issue #443** (closed): signoff: manifest still pins the pre-#296 GDS hash, so 4.analog and 11.analog grade stale_evidence and verify.sh fails on main
- **Issue #449** (closed): Use the breakdown parameter checker in the oxide model and HV pad bench
- **PR #450**: fix: validate oxide model and pad bench parameters with the design parser

### 2026-11-18

- **Issue #438** (closed): #176 is parked on #436, whose resolution moves the real blocker to klayout-tools#6742
- **PR #440**: docs: state geometry-claims checker scope and mark rtl/pnr note as unpinned
- **Issue #439** (closed): Geometry-claims checker does not cover design-record docs outside layout/README.md
- **PR #437**: docs(rtl): localize col_sel[2] LVS split to an abstract-cell multi-pad pin artifact
- **Issue #436** (closed): Routed digital GDS: col_sel[2] extracts as two nets, gate-level LVS mismatch
- **PR #433**: checker: fail claims whose quote spells an interval but omit quote_values
- **Issue #419** (closed): geometry-claims checker: deleting quote_values re-opens the #414 coordinated-edit bypass
- **PR #431**: test: guard WORK_PLAN.md plan-body block against generator-foreign annotations
- **Issue #430** (closed): Guide plan-body block carries hand-applied annotations the generator never emits (recurrence of #420)
- **PR #428**: test: pin erc/lvs/economy sign-off reports to the committed layout by name
- **Issue #427** (closed): Pin the ERC/LVS/economy sign-off reports to the committed layout, and name the expected report set
- **PR #426**: test: pin run3_top stage report hashes to the committed GDS
- **Issue #424** (closed): run3_top stage evidence: no test pins a report's recorded input hash to the committed GDS
- **PR #423**: layout: record the run3 antenna stage's measured ratios and after-round report
- **Issue #422** (closed): run3_top README: the antenna groups' measured ratios and the deferred remedy's "after: 0" round have no committed source
- **PR #421**: docs: drop hand-applied *(held)* markers from WORK_PLAN.md rows
- **Issue #420** (closed): WORK_PLAN.md *(held)* annotation is hand-applied post-generation and drifts between Guide runs
- **PR #417**: checker: pin readme_quote numerals to bbox_um via per-claim quote_values
- **Issue #414** (closed): Geometry-claims checker does not tie readme_quote's numbers to bbox_um — a coordinated prose+sidecar edit still passes
- **PR #416**: layout: fix the run3 chip-level findings the precheck's own stages enforce
- **Issue #404** (closed): Chip-level native DRC findings in repo-drawn geometry (antenna, die-level density, CUP.2) have no tracking work
- **PR #413**: check: pin README-quoted VB-strap and gate-pad intervals to the committed GDS
- **Issue #407** (closed): No check ties layout/README.md's quoted geometry intervals to the committed GDS (three hand-found drifts: #378, #391, #401)
- **PR #411**: docs(sim): correct stale klt concurrency-cap retry comment in cell-breakdown-model
- **Issue #300** (closed): Decide whether sim/program-read-legs requests should carry a klt-side batch.capacity_wait_s
- **PR #410**: docs(spec): repoint CN ring-gap citations at the shared point modules
- **Issue #409** (closed): spec/capacitor-geometry-decision.md cites the candidate-1/3 generate.py shims for CN gap-span measurements that now live in the points modules
- **PR #403**: refactor(layout): share candidate-3 geometry via a candidate3_points table
- **Issue #397** (closed): Consolidate the two candidate-3 generators onto a shared point table (as #315 did for candidate 1)
- **PR #405**: docs: correct candidate-1 VB-strap metal band bottoms in layout README
- **Issue #401** (closed): layout: candidate-1 family VB-strap bullet quotes access north-band bottoms 0.04 um low (README:426-437)
- **PR #402**: layout: assemble the Run 3 test chip (run3_top.gds) with DRC/LVS/ERC evidence
- **Issue #211** (closed): Run 3 test chip: full-chip assembly with DRC/LVS through klt
- **PR #400**: docs(layout): correct Amin_G2x VB-strap rationale to the measured spacing constraint
- **Issue #391** (closed): layout: cell_candidate3_Amin_G2x's VB-strap rationale says the cap gate pad sits BETWEEN the two ring north bands; measured, it now sits below both
- **PR #398**: docs: sync signoff README 3.analog row with the committed 5-finding DRC report
- **Issue #396** (closed): signoff/README.md's 3.analog rationale is stale: it cites candidate 1's DF.1c and "6 findings", but the committed drc_native_report.json has 5 and no DF.1c (#287 is closed)
- **PR #386**: docs: refresh candidate-1/3 native DRC finding counts in ROADMAP and PCell-exception record
- **Issue #383** (closed): docs/spec: the native-finding count tables in docs/ROADMAP.md and spec/pdk-pcell-drc-exception-decision.md are stale for candidates 1 and 3 (DF.1c cleared by #296, DF.4d_MV/DV.6 by #297)
- **Issue #287** (closed): Native PDK runset finds real DRC violations in all three bitcells that the curated deck misses: MOSCAP COMP width (all 3), 6 V gate length (cand 2), Nwell overlap and Dualgate enclose (cand 3)
- **PR #394**: refactor(layout): one drift-check driver — candidate-2 generators reuse bitcell_gen drive/helpers
- **PR #392**: docs(spec): anchor the generate.py PCell citation to the acc bg.run call, not line numbers
- **Issue #390** (closed): spec: pdk-pcell-drc-exception-decision.md cites generate.py "lines 96-99", now lines 110-112
- **Issue #280** (closed): Remove the second copy of the GDS drift-check driver in layout/cell_candidate2/generate.py (reuse bitcell_gen)
- **PR #389**: layout: clear candidate3_Amin_G2x's generator-owned DF.4d_MV/DV.6 via acc-block ring padding (1.29 um), re-fit DX, Y_TAP_ACC and the strap x-extents
- **PR #388**: docs(spec): re-record candidate 2's DRC census (27 -> 25) after #296 cleared the cap__core findings
- **PR #387**: docs: qualify Run 3 slot-booking and GDS-date claims in spec/ and ROADMAP
- **PR #384**: docs: replace stale inline ERC coverage figures with per-cell table pointer
- **PR #381**: layout: clear candidate 3's generator-owned DF.4d_MV/DV.6 via acc-block ring padding (1.29 um), re-fit DX and VB strap
- **Issue #385** (closed): docs/spec: candidate 2's native DRC finding count is stale in pdk-pcell-drc-exception-decision.md (27 quoted, committed report says 25)
- **Issue #382** (closed): layout: cell_candidate3_Amin_G2x still carries the generator-owned DF.4d_MV x5 + DV.6 x1 that #297 cleared on cell_candidate3; apply ring_padding_acc_um to the 2x-area pfet variant
- **Issue #379** (closed): Correct the remaining unqualified "Run 3 quarter slot" / "GDS due 2026-12-16" wording in spec/ and docs/ROADMAP.md
- **Issue #378** (closed): layout/erc/README.md: candidate-1 coverage figures (11.79 um2, extent_uncovered_fraction 0.055) are stale against the committed report (13.0148, 0.114166)
- **Issue #297** (closed): layout: clear candidate 3's generator-owned DF.4d_MV x5 and DV.6 via ring_padding_um, and file the klayout-tools well-overlap defect upstream

### 2026-11-17

- **PR #377**: layout: draw the Run 3 bare-cap C2 fallback (2F), measure its native runset, propose the decision record
- **PR #375**: fix: give cell_candidate2 its own fitted ERC supply spec (supplies_c2.json)
- **Issue #373** (closed): layout/erc: cell_candidate2 shares candidate 1's supplies.json, so its Region-I missing_tie 'clean' covers only ~45% of its drawn tap area
- **Issue #372** (closed): Run 3 fallback: a variant that passes the native runset without candidate 2's nfet_10v0_asym findings (decide by 2026-12-01)
- **Issue #207** (closed): Run 3 test chip: Candidate 2 and Candidate 3 bitcell layouts
- **PR #371**: layout: draw the ratified capacitor geometry (1.0/2.0 um) in all seven cells; re-fit marker, CN and VB
- **Issue #296** (closed): layout: draw the ratified legal capacitor geometry in all seven cells (clears DF.1c on all seven and PL.2_MV on candidate 2; re-fit the three base cells hardcoded MOSCAP marker and CN/VB straps)
- **PR #367**: test: pin numfmt.close tolerance and numfmt.logical_lines continuation rules
- **PR #366**: docs: note candidate-1 split-point exception in layout README
- **Issue #344** (closed): layout/README.md still says per-candidate geometry stays in each generate.py
- **Issue #340** (closed): sim/harness/tests/test_numfmt.py: no direct coverage for numfmt.close and numfmt.logical_lines
- **PR #363**: fix(sim): state the stored contract on post-manifest cleanup failure; refuse empty retab records
- **PR #361**: fix: remove stored run-dir copies once the evidence manifest lands
- **Issue #362** (closed): Evidence store: two diagnostics gaps left after the run-dir-consuming store (#356)
- **Issue #356** (closed): Runs since the 10-23 store-only rule commit raw sim bytes as well as storing them: find and fix the cause
- **PR #359**: fix(check): grandfather ruling-era manifests out of tracked-bytes rule
- **Issue #346** (closed): check:ci fails on main: check_artifact_manifests.py reports committed-and-stored bytes for sim/ artifacts

### 2026-11-16

- **PR #352**: fix: reject --analyze-report with --mode full-band; run its tests in a tmp checkout
- **Issue #351** (closed): array-slice-bench: test_analyze_report writes into the live evidence tree on regression; --analyze-report note is false under --mode full-band
- **PR #350**: sim: --analyze-report grades only, implying --no-write
- **Issue #349** (closed): sim: --analyze-report writes a record claiming the full 5-process PVT matrix while grading one process
- **PR #348**: fix(bench): write the report sha256 sidecar only when the full text was held
- **Issue #330** (closed): array-slice-bench --analyze-report writes a sidecar that attests only the elided text
- **PR #345**: spec: record scoped DRC exception for unmodified PDK PCell geometry
- **Issue #299** (closed): Operator ruling: candidate 2's unmodified PDK nfet_10v0_asym PCell trips 20 native sign-off rules that cannot be waived, hand-edited or substituted away
- **PR #343**: Consolidate the three candidate-1 split-grid generators into one point table
- **Issue #315** (closed): Consolidate three near-identical candidate-1 split-grid generators into a point table
- **PR #339**: fix(tests): expect the post-#326 remote sharding key in request shape assertions
- **Issue #333** (closed): check:ci red: RequestBatchOpts shape assertions reject the remote sharding key (PR #326)
- **Issue #337** (closed): main red: program-read-legs request tests not updated for the remote sharding key
- **PR #336**: docs: narrow the stale process-minimum caveats to the access axis and fix the check-header numbering
- **Issue #307** (closed): design/check-netlists.sh comment asserts no ratified record fixes the process-minimum geometry — stale once the capacitor-geometry record lands
- **PR #335**: refactor: consolidate the design checkers' duplicated SPICE helpers into numfmt
- **Issue #331** (closed): Consolidate duplicated SPICE helpers in design checkers into numfmt
- **PR #332**: fix(rtl): lint scrubbed flow reports for absolute host paths; collapse a $PDK_ROOT outside $HOME
- **PR #325**: fix(design): derive geometry-basis owner/status per entry from ratified capacitor levels
- **Issue #314** (closed): geometry-basis record cites closed #294 as a live owner for the capacitor divergences
- **PR #322**: Remove three test-only symbols: object_table, summarise, BIAS_BY_NAME
- **Issue #290** (closed): Remove three shipped symbols whose only consumer is a test: object_table, summarise, BIAS_BY_NAME

### 2026-11-15

- **PR #334**: docs: re-derive the ROADMAP snapshot from committed evidence
- **Issue #324** (closed): docs/ROADMAP.md T1-ladder paragraph will be stale after #323: 7 rows met incl. 3.analog, now 6 with 3.analog unmet
- **PR #329**: feat: generate run3_top chip-level reference netlist and pad table, checked against the spec sources
- **Issue #275** (closed): Run 3 test chip: chip-level reference netlist and machine-readable pad table, checked against the floorplan record
- **PR #327**: sim: commit klt reports with per-report sha256 sidecars at the last two raw write sites
- **Issue #283** (closed): Finish the klt coverage-elision policy: two write sites #271 left re-deriving the raw write
- **PR #326**: feat(sim): shard program-read-legs requests under the fleet's 3600s job ceiling
- **PR #323**: layout/signoff: commit native-deck DRC reports for all seven cells; grade 3.analog on the native verdict
- **Issue #295** (closed): layout/signoff: commit a native-deck DRC report for all seven cells and stop recording curated-only 'clean' as DRC clean
- **PR #319**: test: assert exactly one B-element card names each measured HV pad node
- **Issue #302** (closed): HV pad deck test: the `"B" in text` half of the measured-node assertion is vacuous
- **PR #311**: feat(sim): emit batch.capacity_wait_s from program-read-legs requests
- **Issue #317** (closed): check_artifact_manifests.py fails on main: 2026-11-06 re-qualification manifests store bytes that are also committed
- **PR #320**: docs: move WORK_LOG '## Archives' index to EOF so live entries stop nesting under it
- **Issue #304** (closed): WORK_LOG rotation: the '## Archives' index nests the whole live log under it
- **PR #318**: refactor: remove dead declarations left by numfmt and gen_blocks consolidations
- **PR #309**: refactor(rtl): dedupe the committed-report host-path scrubber
- **PR #308**: design: add drawn-vs-simulated geometry-basis gate with a recorded divergence set
- **PR #305**: spec: decision record pinning capacitor-geometry split levels to the process-minimum legal W/L
- **Issue #294** (closed): spec: decision record pinning the capacitor-geometry split levels to the process-minimum LEGAL W/L
- **Issue #292** (closed): Drawn bitcell geometry and the geometry the committed SPICE evidence was run at differ, and nothing compares them
- **Issue #285** (closed): Remove the duplicated host-path scrubber embedded in rtl/pnr/run_pnr.sh and rtl/sta/run_sta.sh
- **Issue #282** (closed): Remove dead module-level declarations left behind by the numfmt and gen_blocks consolidations
- **PR #291**: test: port test_hv_pad_protection.py from pytest to unittest
- **PR #298**: layout: draw the Candidate 3 G2x-capacitor bitcell (cell_candidate3_Amin_G2x)
- **Issue #310** (closed): check_artifact_manifests.py fails on main: 15,713 entries flagged 'bytes are committed AND stored'
- **Issue #306** (closed): check_artifact_manifests.py is red on main: 15.7k 'bytes are committed AND stored' findings across the 202610/202611 sim manifest families
- **Issue #276** (closed): tests/test_hv_pad_protection.py needs pytest, so check:ci cannot run it
- **PR #289**: docs: state the breakdown params' 12/3 provenance split in the roadmap
- **PR #286**: refactor(sim): delegate program-read-legs klt retry to the harness policy
- **PR #284**: fix: skip disposable .work/ scratch when publishing run evidence
- **Issue #278** (closed): docs/ROADMAP.md: breakdown-model row says "every parameter assumed"; 3 of 15 are provenance=literature
- **Issue #277** (closed): Remove the hand-rolled klt retry loop in sim/program-read-legs: harness/klt.py owns fleet-refusal retry and this driver opts out of it
- **Issue #274** (closed): Run 3 test chip: draw the Candidate 3 G2x-capacitor bitcell
- **Issue #270** (closed): Stop publishing the git-ignored .work/ scratch tree as evidence: 42% of tracked manifest bytes index disposable files

### 2026-11-14

- **PR #288**: layout: reach LVS match on candidate 2 at klt 0.9.2 and cross-check DRC against the PDK runset
- **PR #281**: feat(sim): elide klt coverage id lists from committed reports in four runners
- **PR #279**: feat: draw the three remaining Candidate 1 split-grid bitcells
- **PR #272**: docs: roadmap as of 2026-11-13
- **Issue #273** (closed): Run 3 test chip: draw the Candidate 1 split-variant bitcells (G2x capacitor, A2x access)
- **Issue #271** (closed): Elide klt coverage id lists before committing report.json: 101 MiB (33% of tracked bytes) of uniform 'characterization_without_limits' bookkeeping, already solved in array-slice-bench

### 2026-11-13

- **PR #261**: docs: add Run 3 bench fixture requirements note
- **Issue #260** (closed): Run 3 test chip: bench test board and fixture for breakdown and programming measurements

### 2026-11-10

- **PR #258**: feat(layout): draw candidate-2 bitcell on klt 0.9.1, record DRC/LVS gaps

### 2026-11-06

- **PR #253**: sim: re-qualify breakdown-model #130 V_bd sensitivity points under open_pdks f6eeac7d
- **PR #251**: rtl: add post-route SPEF-annotated 15-corner klt sta for the routed digital block
- **Issue #250** (closed): Post-route SPEF-annotated multi-corner klt sta for routed antifuse_digital_top
- **PR #249**: sim: re-qualify the cell-breakdown-model #74 opstart campaign under open_pdks f6eeac7d
- **PR #248**: sim: re-qualify breakdown-model C-infinity edge convergence campaign under open_pdks f6eeac7d
- **PR #247**: sim: re-qualify breakdown-model #74 convergence campaign under open_pdks f6eeac7d
- **PR #246**: sim: re-qualify breakdown-model static, trigger and read-bias benches under open_pdks f6eeac7d
- **PR #243**: sim: re-qualify device characterization under open_pdks f6eeac7d

### 2026-11-05

- **PR #241**: refactor(sim): share one .measure scalar parser via harness.numfmt
- **PR #240**: refactor(layout): share bitcell generator flow across candidates
- **Issue #239** (closed): Consolidate three duplicated .measure scalar parsers onto sim/harness/numfmt.py
- **Issue #238** (closed): Consolidate duplicated bitcell generate.py plumbing across candidate layouts
- **PR #236**: feat(design): add xschem-free analog cold start and --skip-regen
- **Issue #235** (closed): Add a worker-safe, single-corner analog cold-start entry point for the item-9 inventory

