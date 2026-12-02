# sim/demo-legs-post-layout/

Post-layout record of the Run 3 demo's routed analog assembly (issue #634): the
extracted `demo_analog` block ([`layout/demo_analog/pex`](../../layout/demo_analog/README.md#extraction))
-- the program and read legs, the 3 x 3 array, its six level shifters and pass
gates, and the Metal5 connections between them -- driven at the demo bias PR
#599 sizes, on the 45-corner grid every `sim/` record uses (process typical /
ff / ss / fs / sf, -40 / 27 / 125 C, `VDD` 2.97 / 3.30 / 3.63 V with `VCLAMP`
tracking at 1.62 / 1.80 / 1.98 V). `VPP` is fixed at the demo bias, 6.0 V.

## Fleet evidence and coverage

The latest completed fleet record is
[`20261201-050946-de604aa`](records/20261201-050946-de604aa.md), run from
`de604aa` on the batch fleet (issue #664). All seven decks completed 45
corners (315 simulations). Its program decks measure all six terminal pairs
on each of 15 physical switch, shifter and clamp devices (90 pairs per
program deck) and flag 42 of them over the 6.0 V or 3.3 V design limit while
every corner still passes. Its raw evidence -- the 315 rendered corner
decks with their ngspice logs, the deck inputs, the reports and the batch
receipts -- is in the evidence store under
[`demo-legs-post-layout-20261201-050946-de604aa.manifest.json`](../../manifests/artifacts/demo-legs-post-layout-20261201-050946-de604aa.manifest.json)
(722 objects). It supersedes `20261201-015920-be2fefb` for leg terminal
stresses.

Record `20261201-015920-be2fefb` ([summary](records/20261201-015920-be2fefb.md))
measured 21 terminal-pair groups with the earlier probe bindings. Its store
publication had timed out, so its inputs and reports stayed in Git. They are
now stored under
[`demo-legs-post-layout-20261201-015920-be2fefb.manifest.json`](../../manifests/artifacts/demo-legs-post-layout-20261201-015920-be2fefb.manifest.json)
(715 objects): the 36 inputs and reports -- eleven of them the same objects the
002430 manifest lists, re-listed under this run's names -- and the original
per-corner decks and logs, recovered from the run host's git-ignored `.work/`
tree after checking every deck's `klt-sim-*` directory against the job ids in
its committed report. The 36 inputs and reports were fetched back and
digest-verified before their tracked copies under `corners/` were retired;
the summaries and the 002430 manifest are unchanged.

Record `20261201-002430-c36e350` used an earlier set of oxide, bulk and leg
probe bindings. Record `20261130-221823-69d10df` documents a fleet refusal
on the standalone legs. Their original summaries remain available under `records/`.

**Sizing record (#634):** the measured legs outline lives in `demo_top`. The
sizing records (`scripts/size_demo_variant.py`, `spec/run3-demo-sizing.json`)
belong to PR #599 and reach main with that PR. At `0c7bc7e1` (2026-12-01)
they carry the measured footprint: `LEG_WIDTH, LEG_HEIGHT` are the
`demo_legs.gds` bounding box, 143.92 x 68.80 um, in place of the 200 x 50 um
reserve, placed at 144 x 69 um, and the regenerated record makes the N = 3
core 308 x 323 um. #599 is not ratified; the operator ruling of 2026-12-02 on
#634 is that the legs do not wait for it. A number that #599's correction
moves is to be noted on #634.

What the record says, against the limits of `spec/leg-design-record.md` and
the program-bias study (per deck, worst over its 45 corners):

| Deck | Selected-cell peak current | Pulse at the cell | Selected oxide stress | Selected access pairs over 6.0 V | Same-row neighbours' oxide stress | Breakdown state |
|---|---:|---|---:|---|---|---|
| `prog_a11_vdd.b1m` | 5.34 uA | BL 1.85 .. 2.95 V (threshold drop) | 2.89 V | none (max 3.67 V) | 1.35 .. 1.39 V (both `G2x`) | 0 |
| `prog_a11_ride.st` / `.b1m` | 5.34 uA | BL 6.000 V, PL 0 V, WL 8.97 .. 9.63 V | 6.87 V | `cj` 6.87 V, `bj` 6.93 V (+ the `(ride)` gate pairs) | 2.26 .. 2.32 V (both `G2x`) | 0 |
| `prog_a10_ride.st` / `.b1m` | 5.46 uA | as above | 6.72 V | `cj` 6.72 V, `bj` 6.90 V (+ the `(ride)` gate pairs) | 2.34 V (`Gmin`), 2.28 V (`G2x`) | 0 |

- **Compliance** holds at every corner with a factor of at least 183 (1 mA / 5.46 uA) to
  spare (`I_target_max` = 1 mA assumed), for the reason the breakdown column
  states: at `VPP` = 6.0 V against the assumed 8.0 V oxide nothing breaks
  down, so the current is the capacitor's charging transient. "After modelled
  breakdown" is a recorded negative at the demo bias, not a programmed state.
- **The `vdd` drive cannot program**: with `VDDH_I = VDD`, the only bias a
  6 V-class shifter can hold, the NMOS pass gates drop the 6 V line to
  1.85 .. 2.95 V at the cell.
- **The `ride` drive reaches the cell and over-stresses the row**: the
  selected capacitor sees 6.7 .. 6.9 V (under the assumed 8.0 V), its
  BL-to-body and CN-to-body junctions see 6.7 .. 6.9 V against the 6.0 V
  rating, and the 9.63 V word line puts 9.63 V gate-to-body on every access
  device in the row; gate-to-channel is 3.94 V on the selected device and
  7.39 .. 7.47 V on its two neighbours. The gate overstress is the one PR #599 records; the
  junction overstress on the selected cell is recorded here.
- **Same-row disturb by geometry** is small at the demo bias: both
  unselected neighbours' bit lines float to 1.98 .. 2.34 V and their
  capacitors see at most 2.34 V (`Gmin`) and 2.32 V (`G2x`), against 6.7 ..
  6.9 V on the selected cell; their BL-to-CN pairs stay under 0.25 V. The two
  addresses cover both checkerboard geometries.
- **Leg stresses** (record `20261201-050946-de604aa`, all 90 pairs per
  program deck). Every program deck flags 42 of its 90 pairs over their
  design limit. On the 6.0 V tier the worst pair of every deck is a shifter
  NMOS gate–drain: `lsn1_gd` 6.580 V (`vdd`, sf, 3.63 V, 27 °C), 6.563 V
  (`prog_a11_ride`, sf, 3.30 V, 27 °C) and 6.577 V (`prog_a10_ride`, sf,
  3.30 V, -40 °C), with the shifter PMOS gate–drain at 6.55 .. 6.57 V. The
  program switch's gate–drain, gate–source and gate–body pairs peak at
  6.149 .. 6.207 V and the read switch's gate–source and source–body at
  6.297 .. 6.415 V. The 3.3 V clamp's drain–body peak is over its class
  limit at the ff, 3.63 V, 125 °C corner of every deck: 3.491 V under `vdd`,
  3.832 V under `prog_a11_ride` and 3.837 V under `prog_a10_ride`. These
  are design findings, not failed corners: a corner passes while its pairs
  exceed a limit, and the record flags every exceedance.
- **Read**: `RDATA` is 0 on the intact site and 1 on both programmed sites at
  all 45 corners. Read current: intact at most 0.87 pA; 10 kohm (ASSUMED)
  22 .. 62 uA, margin `I_read / I_ref` at least 22.5; 100 kohm (ASSUMED)
  6.0 .. 11.6 uA, margin at least 6.0 (worst `ss`, 2.97 V). The bit line sits
  at 1.38 .. 3.02 V on the intact site and 0.57 .. 1.30 V on a programmed
  one. The program leg leaks at most 28 pA into the line during a read.
- **Interlock**: at all 45 corners and in all 8 state / bit-line cases the
  exclusive-drive pattern holds; the largest current a leg that should be
  OFF puts on the line is 0.81 nA, and (PROG_EN, READ_EN) = (1, 1) leaves
  both legs OFF at 0 V and at 6 V on the line.

The current program-deck tables report the maximum absolute voltage and corner for each terminal pair on each finger.

## What the decks hold

- **Assembly**: the extracted netlist (110 devices, 70 nets, lumped series R
  per net terminal, net-to-substrate and overlap coupling C, every body
  biased). The deck copy of the extraction renames the anonymous nets (`$`
  does not survive klt's print block), binds the ballast to the 6.0 V-area
  model `ppolyf_u_2k_6p0` (klt's deck names the base class), re-binds the nine
  extracted linear capacitor cards (4.4 fF/um^2 x W x L) to the PDK
  `cap_nmos_03v3` model at the drawn geometry -- the committed cell model --
  and carries the observed internal nets under schematic names. The nine
  internal legs' currents are read across the star resistors at each switch's
  `BLG_I` terminals (Ohm's law; the read switch has one terminal per finger,
  so its current is the sum over five).
- **Selected-cell ammeter**: a 0 V source in series with the selected cell's
  bit-line star resistor, in every variant. Positive current is current into
  the cell.
- **Breakdown element**: `af_breakdown` across the selected capacitor's own
  two extracted terminals, as the schematic wrapper attaches it (`st` decks
  have none, `b1m` decks have it enabled at the median quantile).
- **Selectors**: the six `ls_hv06` shifters and six `pg_n06` pass gates are
  the extracted devices. Their inputs are ideal VDDL-level sources standing
  for the digital macro, which is not extracted; `VDDL` tracks `VDD`.
- **Supplies**: `VDD`, `VDDH_I`, `VPP`, `VCLAMP` and `I_ref` are bench rails.
  Under the `ride` drive `VDDH_I` itself rises to `VDD + VPP` over the pulse,
  so the extracted shifters carry the word line up with it.

## Benches

| Bench | Stimulus | Measures |
|---|---|---|
| `prog_a11_vdd.b1m` | one 10 us VPP pulse (1 us start, 100 ns C-infinity edges: the program-bias study's stress definition, = SPI `PULSE_WIDTH` 200 at 20 MHz) through the extracted program leg and array, selected site (1,1) `Gmin` with the breakdown element at the median quantile, `VDDH_I = VDD` held through the pulse | VPP, VDDH_I, BLG_I, BL, PL, WL, CN at mid-pulse; the selected-cell current through its branch ammeter (peak, minimum, mid); the program and read legs' currents into the line; the seven terminal pairs (capacitor oxide and the six access pairs) on the selected cell and both unselected same-row neighbours (peak over the window); the neighbours' BL and CN; all six D/G/S/B terminal pairs on every finger of the program and read switches, the four shifter devices, and the clamp; the breakdown state after the pulse. |
| `prog_a11_ride.st`, `prog_a11_ride.b1m` | the same pulse with `VDDH_I` riding on VPP (`VDD + VPP`: the study's convention -- every NMOS gate keeps its read-time Vgs while its source is at VPP), so the extracted shifters lift the selected WL and column gate with it | as above. `st` is the stock cell (before breakdown), `b1m` the element enabled (after). |
| `prog_a10_ride.st`, `prog_a10_ride.b1m` | as `prog_a11_ride`, selected site (1,0) `G2x`, whose same-row neighbours are one `Gmin` (1,1) and one `G2x` (1,2) | as above. |
| `read` | `READ_EN` alone, `VPP` idling at 6.0 V (the worst case), three copies: intact selected site (1,1), and assumed filaments of 10 kohm and 100 kohm across its capacitor | read current through the branch ammeter, BL, CN, SENSE, RDATA, VCLAMP, I_ref, and each leg's current into the line. |
| `excl` | both enables in every state with the bit line held at 0 V and at 6.0 V, selects at 0 | the current each leg puts on the line, the line, RDATA. |

Two gate drives are recorded because the committed baseline needs both
readings. With `VDDH_I = VDD` -- the only bias a 6 V-class level shifter can
hold -- the NMOS pass gates pass a threshold drop of the 6 V line and the pulse
does not reach the cell. The ride convention reaches the cell and is what the
program-bias study's stress numbers were taken under; its 9.3 V selector and
word-line gates are over the 6 V access-device rating, the overstress PR #599
already records. The record marks those pairs `(ride)` and does not count them
as new failures; every other over-rating pair is listed.

## Assumptions (repeated in every record)

- Demo bias: BL-driven, `VPP` = 6.0 V (top of the 6 V device tier), selected
  row plate returned to VSS through `PLG_I`, unselected columns floating.
- Compliance: `I_target_max` = 1 mA (`spec/leg-design-record.md` section 2,
  assumed). Access-device rating 6.0 V applied to every 6 V device terminal
  pair, cells and legs alike; 3.3 V to all six pairs of the read clamp. The clamp uses
  `nfet_03v3` (leg design record §1), identified as the 3.3 V NMOS in the
  pinned `sm141064.ngspice` model header. The project uses device voltage
  classes as its design limits. The supply sweep includes a 3.63 V point.
- Breakdown parameters from `design/breakdown/breakdown_params.spice`
  (`V_bd` = 8.0 V for Candidate 1): assumed, not gf180 numbers.
- Programmed state: assumed filament of 10 kohm or 100 kohm. No breakdown
  model gives `I_prog_min`.
- `I_ref` = 1 uA, `VCLAMP` = 1.8 V, bench-supplied; no on-die reference.
- Process corners only; no Monte Carlo.

## Limits of these decks

- The breakdown element is a simulation assumption. At 6.0 V against an
  assumed 8.0 V oxide the selected cell does not break down, so "after
  modelled breakdown" is a recorded negative at the demo bias, not a
  programmed state.
- The capacitors are the PDK's `cap_nmos_03v3` model at the drawn geometry in
  place of the extractor's linear cards; the extraction's wiring resistance
  and capacitance around them is the real one, so the unselected columns'
  bit lines now carry their extracted parasitic capacitance (the earlier
  standalone-legs decks had none).
- Neighbour capacitor stress is only as good as the stock cell model's
  floating-node behaviour under `uic`.
- The pulse edges are the study's 100 ns C-infinity shape; the SPI
  sequencer's actual `PROG_EN` edge and the shifters' delay are not driven
  here beyond what the extracted shifters do with an ideal select.
- The deck's substrate is one `connect_global` node with a 1e12 ohm tie: the
  parasitic capacitances reference it and the bodies follow their tie rings.

## Running

```
python3 sim/demo-legs-post-layout/run_experiment.py --probe read          # ONE typical corner locally, records nothing
python3 sim/demo-legs-post-layout/run_experiment.py                       # batch fleet, 7 decks x 45 corners
python3 sim/demo-legs-post-layout/run_experiment.py --resume RECORD_ID    # finish an interrupted run
```

Default mode submits to the Spot fleet (`backend: batch`, `capacity_wait_s`
1800 s, i.e. the `--wait-for-capacity 600` form or longer on every submit). A
failed submit writes `submit-error.txt` and no local grid runs. `--resume`
checks the rendered bodies, extraction copies, requests, included model files,
PDK revision and saved report receipts before reusing results. A partial
submission with no report can be retried. A saved failing report or a
committed record requires a fresh ID. Each run
writes `corners/<id>/<bench>/` (`body.spice`, the deck's extraction copy,
`request.json`, `report.json` with its sha256, the per-corner decks and logs
under `.work/`) and `records/<id>.md`, then publishes the run to the evidence
store: `manifests/artifacts/demo-legs-post-layout-<id>.manifest.json` is the
committed index, and the store moves the published files out of `corners/`
into its scratch directory. `--render-only RECORD_ID` re-renders a record
from the decks' saved reports under either location.

The publication is all-or-nothing: a presigned PUT that stalls (klt gives up
after 600 s) fails the whole store step, writes no manifest and leaves
`corners/<id>/` and `records/<id>.md` in place, as happened to `015920` and
to the first attempt on `050946`. The record is then already complete and
the fleet need not run again: re-publish the saved run directory through
`harness.evidence_store.publish_run` with a `klt_cmd` that bounds and retries
each `klt artifact put`. Objects the failed attempt already stored are not
re-sent. Both manifests above were completed that way.

```
sim/demo-legs-post-layout/
  model.py            library: bench constants, extraction resolver, corner grading and analysis
  benches.py          library: SPICE deck and `klt sim` request builders
  render.py           library: Markdown record and table renderers
  run_experiment.py   CLI driver (probe, run, resume, render-only); library facade re-exporting
                      model.py + benches.py + render.py; stdlib only
  records/, corners/  written by each run (append-only)
  .work/              git-ignored local probe debris with host paths
```
