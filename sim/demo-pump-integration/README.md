# sim/demo-pump-integration/

Forced-transaction benches connecting one high-voltage supply at a time to
the nine-bit Run 3 demo's routed analog assembly
([`layout/demo_analog`](../../layout/demo_analog/README.md), single `VPP`
Metal5 pin at `(19.64, 472.65)` µm) under issue #639.

## Working contract and pinned inputs

- **Working contract (provisional, 2026-12-02 operator ruling)**: PR #640 at
  `cf2ff73df7f6a928520c9c4dea6c024d7ac77fec`. Light-load `VPP` at the leg input:
  **9.50–9.70 V** (9.60 V nominal; optional adjustable 9.65–9.85 V; clamp
  ≤ 10.0 V). Recovery inside **6.4 µs** (shortest legal ARM-to-FIRE interval at
  20 MHz, 128 cycles). `READ_SETTLE` = **400 ns** (8 cycles). Disabled-pump
  backfeed ≤ **50 µA at 10.0 V**. The **1.8 mA** post-breakdown switched-load
  current is a disputed ballast-only hard-short bound (`9.85 V / 5476 Ω`,
  ff/125 °C); every figure derived from it is labeled **PROVISIONAL** and
  carried beside the repo's 45-corner PL-driven C1 evidence
  (`sim/program-bias-scheme/records/20261028-024025-84a7179.md`, 112.7 µA max
  at 1.1× typ 9.9 V; `20261015-100043-ff07fee.md`, 102.0 µA max at 1.1× 8.8 V;
  `20261028-024305-84a7179.md`, 105.8 µA max at 1.1× 7.7 V — limited by
  minimum-geometry `nfet_06v0` access-device saturation at `WL = 3.3 V`).
- **Pinned supplier candidate**: `vendor/charge_pump_hv.spice` copied verbatim
  from `2AMLogic/gf180-charge-pump` issue #147, PR #173 at
  `dfb683c7f5c4a82b87b9f593fb4a76e45887e0fa` (`design/charge_pump_hv.spice`,
  sha256 `c320153119bfa88c7d512f51d904fcfa216375b89018f7c050e0ba03f2cfa6d8`).
  Subcircuit: `.subckt charge_pump_hv vdd vss en vout pgood`. Reported
  capability: **8.0–9.0 V at 0.25 mA** with a forward body-junction exceedance
  (1.16–1.23 V vs. 0.30 V bound). Used here to exercise the interface and the
  undervoltage / voltage-miss case; no routed GDS macro exists yet.
- **Extracted analog assembly**: `layout/demo_analog/pex/extracted.spice`
  (BL-driven 6 V-tier `demo_legs` + `array_3x3`, `PLG_I` grounded to `VSS`).
  The driven array node in this routed topology is `BLG_I` / `BL_1` / `CN`.

## Pin mapping (one supply at a time on `demo_analog.VPP`)

| Mode | `antifuse_digital_top.pump_en` | `antifuse_digital_top.pump_ready` | `demo_analog.VPP` source | External VPP connection |
|---|---|---|---|---|
| On-die pump (`PUMP_WAIT_EN=1`) | `charge_pump_hv.en` | `charge_pump_hv.pgood` | `charge_pump_hv.vout` (isolated from external pad when `EN=0` via 10 V isolation switch if F1/F2 is shared) | Only if F1 bonded pad + isolation switch are present |
| External F1 fallback (`PUMP_WAIT_EN=0`, **selected for #636**) | unconnected (pump omitted) | tied high / ignored | Bare bonded `VPP` pad (F1) | **Yes** (and wafer probe) |

The table describes the intended controller wiring. The hookup decks drive
`EN`, `PROG_EN` and `READ_EN` independently and hold the selected row and
column active. They monitor `PGOOD`. A controller-coupled bench is still
needed to verify ready-gated programming.

Both 9.60 V fallback transients omit the pump. The separate
`backfeed_en_low` bench connects the disabled pump to the external source
and exceeds the 50 µA limit at 10 V in every sentinel corner. Its open-output
case measures the disconnected pump alone. The assembled shared rail, with a
proposed isolation and idle-bias circuit, is simulated separately (below).

## Shared-rail isolation and idle bias (#959)

`rail_idle.py` puts the disabled pump, the extracted assembly with its program
leg off, and a PDK-device isolation and idle-bias circuit on one rail, once
with the 10.0 V source and once with no source attached. The five-sentinel
record is [`records/rail-idle-959.md`](records/rail-idle-959.md)
([JSON](records/rail-idle-959.json)): one fleet job of five units,
`klt-sim-017e0b9c8a5e`. To replay it without touching the committed evidence
(which `collect` refuses to replace), write the replay to a scratch directory:

```sh
python3 sim/demo-pump-integration/rail_idle.py render DEST
klt sim DEST/request.json --backend batch --wait-for-capacity 600 -o DEST/run --report-out DEST/run/report.json
python3 sim/demo-pump-integration/rail_idle.py collect DEST/run --records-dir DEST/records
```

- **External 10.0 V, program leg off: PASS in 5 of 5 corners.** The source
  supplies 4.04–5.66 µA against the provisional 50 µA limit, almost entirely
  into the rail-voltage detector divider. The isolation switch passes under
  0.01 µA and the pump output stays at 0.037–0.042 V.
- **Source disconnected, program leg off: FAIL in 5 of 5 corners.** Leg-side
  `VPP` settles 0.37–0.58 mV **below** `VDD`, against `VPP ≥ VDD`. The keeper
  is a p-channel switch from `VDD`, and the rail's static current (1.8–3.1 µA)
  crosses its on-resistance. No other keeper sizing was simulated.
- **Added-device terminals.** The drain-side peaks of `xnen` and `xngk` reach
  10.000 V: at the 10 V rating, with no margin. The keeper `xkp` sees 6.266 V
  gate-to-source in `release`, over the 6.0 V substitute figure its gate
  pairs are screened against. The 10 V devices' gate-oxide rating and the
  resistor body-to-substrate rating are open.
- **Added PFET junctions are forward biased during the transient.** The
  keeper `xkp` reaches +3.630 V drain-to-well (`high_cold` / `high_hot`, `VDD`
  up while the attached source is still at 0 V) and +0.518 V with no source
  attached (`release`). The isolation switch `xiso` reaches +0.784 V
  (`release`). The 10 V blocking rating cannot qualify this polarity, and the
  **forward-junction limit is open**. The record lists both polarities.
- **Source current during the ramp is transient** (−25.5 to +17.9 mA extrema,
  2–20 µs). No settled measurement below 10.0 V was made, so nothing is
  claimed about continuous conduction there. The limit is stated at 10.0 V,
  so this does not enter the verdict.
- **Not addressed here:** the extracted assembly's own 6 V-tier devices still
  see the 10.0 V rail ([`pump-integration.md`](records/pump-integration.md),
  [`rating-survey.md`](records/rating-survey.md)).

## Benches (8 benches × 5 PVT sentinel corners = 40 batch units)

Five sentinel corners match `2AMLogic/gf180-charge-pump` PR #173: `nominal`
(typical/25 °C/3.30 V), `low_line` (ss/mim_ff/125 °C/2.97 V), `release`
(ss/mim_ss/25 °C/2.97 V), `high_cold` (ff/mim_ff/−40 °C/3.63 V), and `high_hot`
(sf/mim_ss/125 °C/3.63 V).

| Bench | Supply | Bias / `V_bd` | Purpose |
|---|---|---|---|
| `pump_vdd_b1m_vbd9` | `charge_pump_hv` (`dfb683c7`) | `VDDH_I = VDD`, `V_bd = 9.0 V` typ | `VDDH_I = VDD` selector gate bias with candidate pump; demonstrates `pg_n06` threshold drop + 6 V leg overstress |
| `pump_ride_b1m_vbd9` | `charge_pump_hv` (`dfb683c7`) | `VDDH_I = ride`, `V_bd = 9.0 V` typ | Compare the 1.2 µs rail sample with the 9.50–9.70 V supply band and the selected-cell oxide peak with the 9.0 V breakdown threshold. |
| `pump_ride_b1m_vbd8` | `charge_pump_hv` (`dfb683c7`) | `VDDH_I = ride`, `V_bd = 8.0 V` assumed | Full transient through startup, switch-on, breakdown, hold, +400 ns `BL_1` settle, +6.4 µs recovery, and read |
| `ext_vpp9p6_ride_b1m_vbd9` | External F1 `VPP = 9.60 V` | `VDDH_I = ride`, `V_bd = 9.0 V` typ | Working-contract nominal VPP on #634 legs: demonstrates breakdown + read alongside 6 V switch/shifter exceedances |
| `ext_vpp9p6_vdd_b1m_vbd9` | External F1 `VPP = 9.60 V` | `VDDH_I = VDD`, `V_bd = 9.0 V` typ | Working-contract VPP with `VDDH_I = VDD` selector gate bias (selector drains still see VPP): no breakdown yet 6 V program leg still exceeded |
| `backfeed_en_low` | `charge_pump_hv` (`EN = 0`) | External `VPP = 10.0 V`, `6.0 V`, open | Measures backfeed against proposed 50 µA @ 10 V limit and idle `VOUT` against `VPP ≥ VDD` |
| `pump_load_1p8m` | `charge_pump_hv` standalone | **PROVISIONAL** 1.80 mA, 12.740 µs at full current (10 ns edges) / 6.4 µs recovery | Ballast-only hard-short switched load (255 cycles at 20 MHz between its half-current points) |
| `pump_load_pl113u` | `charge_pump_hv` standalone | **45-corner PL-driven C1** 112.7 µA, 12.740 µs at full current (10 ns edges) / 6.4 µs recovery | Access-device-saturated post-breakdown load from `sim/program-bias-scheme` |

Both load decks draw the same trapezoidal current. It rises from 1.500 µs
to full current at 1.510 µs, holds full current for 12.740 µs (to
14.250 µs; 254.8 cycles at 20 MHz) and is back at zero at 14.260 µs. Its
half-current points are 12.750 µs apart (255 cycles at 20 MHz); the
full-current plateau is one 10 ns edge shorter than that. `vout_hold_min`
and `pgood_min` cover 1.500–14.260 µs, both edges included, and the
recovery sample is taken at 20.66 µs, 6.4 µs after the current reaches
zero. The recorded minima apply to this waveform. The schedule is
`T_LOAD_*` in `model.py`, shared by the deck builder and the renderer.

The successful external F1 bench uses an ideal source for `ride` drive.
It forces `VDDH_I = VDD + VPP` during the program plateau (13.23 V at
`high_cold`), with a modeled 13.2315 V selected-cell gate-to-bulk peak.
A realizable fallback still needs a driver that provides the selector bias
within device limits.

## Committed evidence

- [`records/pump-integration.md`](records/pump-integration.md) — full per-corner
  tables separating demonstrated supply delivery, device-limit failures, the
  read clamp's screening-threshold exceedance, and modeled cell behavior.
  The record does not list the read clamp (`XMCL`, `nfet_03v3`) as a
  device-limit failure although it crosses its 3.3 V comparison limit: only
  its drain-to-bulk pair crosses, and OI-11 leaves that reverse-junction
  rating open, so the 3.3 V figure is a screening threshold for it.
- [`records/pump-integration.json`](records/pump-integration.json) — machine-readable
  provenance, sentinel definitions, per-corner measurements, and leg role peaks.
- The current report is a 40-unit Spot batch run on the 1 nm extraction
  (`23cfc2f2…`), ten fleet jobs of four units each. Its render, request, report,
  completion records and logs are in the evidence store under
  `manifests/artifacts/demo-pump-integration-20261215-010341-e2b033a4.manifest.json`.
- The 40 local measurements on the same extraction are archived in
  [JSON](records/local-1nm-23cfc2f2.json) and
  [Markdown](records/local-1nm-23cfc2f2.md). Every fleet measurement equals its
  local value at the logs' printed precision.
- The pre-migration batch on extraction `91e923af…` is archived byte-for-byte
  in [JSON](records/pre-1nm-91e923af.json) and [Markdown](records/pre-1nm-91e923af.md).
  OI-11 uses that batch and the netlist from commit `d1ed1105`.
- [`records/spot-load-probe-20261214-224928-e2b033a4.md`](records/spot-load-probe-20261214-224928-e2b033a4.md)
  (and [JSON](records/spot-load-probe-20261214-224928-e2b033a4.json)) — the 2026-12-14
  Spot probe of the eight load decks behind the fleet timeouts (#881): the
  qualified runner configuration, load timeout and job bound, with per-run
  results, fleet jobs, and the workstation, unpinned, and one-corner controls. Raw evidence:
  [`demo-pump-integration-20261214-224928-e2b033a4.manifest.json`](../../manifests/artifacts/demo-pump-integration-20261214-224928-e2b033a4.manifest.json).

- [`records/supplier-9673ae94-nominal-probe.md`](records/supplier-9673ae94-nominal-probe.md)
  (with [JSON](records/supplier-9673ae94-nominal-probe.json) and
  [log](records/supplier-9673ae94-nominal-probe.log)) — the supplier's later netlist
  (`fdcd1ce6`, sha256 `9673ae94…`) at the `nominal` corner only, and the #958 finding
  that no configuration meets both the delivery band and the 10.0 V limit. It is
  produced by `supplier_netlist.py` from
  `vendor/charge_pump_hv_9673ae94.spice`; the pinned candidate above is unchanged.

## Every-MOS rating survey (#957)

[`records/rating-survey.md`](records/rating-survey.md) records that **no
configuration of the extracted assembly programs and reads back within device
ratings** at the #639 pulse width. It separates the committed five-corner fleet
cases, single-corner local probes and arguments, and lists what would have to
change. Results are conditional on the assumed breakdown model.

`rating_survey.py` reuses the external-`VPP` hookup deck, changes only the rail
bias and the assumed `V_bd`, and probes all six terminal pairs of all 100 MOS
instances. It runs one corner and writes no record:

```sh
python3 sim/demo-pump-integration/rating_survey.py flat5p0_vbd7
```

## Layout

```
sim/demo-pump-integration/
  model.py              library: bench constants and assumptions, log parsing and analysis
  benches.py            library: SPICE deck and `klt sim` request builders (staging, dispatch, batch matrix)
  render.py             library: Markdown record renderer
  run_experiment.py     CLI driver (probe / render / collect); re-exports the library modules (stdlib only)
  rail_idle.py          CLI (probe / render / collect): the shared-rail isolation and idle-bias bench (#959)
  rating_survey.py      CLI: one-corner every-MOS rating probe
  supplier_netlist.py   CLI (render / record): the supplier's later netlist on the pump hookup decks (#958)
  load_probe.py         CLI (build / verify / record): the load-deck probe and its qualification record
  vendor/               pinned supplier candidate `charge_pump_hv.spice`, later netlist `..._9673ae94.spice`
  records/              committed evidence (append-only)
```

`model.py`, `benches.py` and `render.py` import one-way (model first) and are
loaded by `run_experiment.py` through `harness.modload.facade_hooks` under
fixed `sys.modules` names (`sim_dpi_model`, `sim_dpi_benches`,
`sim_dpi_render`), so loading `run_experiment.py` as a library keeps every
attribute unchanged; tests load it under `sim_dpi_runner`.

## Reproduction

Run from the repository root with the pinned `gf180mcuD` PDK installed
(open_pdks `f6eeac7dad085ffcc829ccfd721f7b4ce39edcf7`). The full matrix
requires a Spot submit host with the AWS CLI, the fleet submit profile,
`KLT_BATCH_PROVISION_SCRIPT` pointing to the fleet provisioner, and
`KLT_ARTIFACT_BROKER` set to the broker that serves the published replay request.

```sh
# Single-corner local probe (records nothing):
python3 sim/demo-pump-integration/run_experiment.py --probe backfeed_en_low

# Full 40-unit matrix on the Spot batch fleet:
python3 sim/demo-pump-integration/run_experiment.py render /tmp/pump-int
manifest=manifests/artifacts/demo-pump-integration-20261215-010341-e2b033a4.manifest.json
klt artifact get "${manifest}#render/replay.request.json" -o /tmp/pump-int/replay.request.json
klt sim /tmp/pump-int/replay.request.json --backend batch --wait-for-capacity 600 \
  -o /tmp/pump-int/run --report-out /tmp/pump-int/run/report.json
python3 sim/demo-pump-integration/run_experiment.py collect /tmp/pump-int/run
```

Rendering checks the installed `SOURCES` revision and stages the model files.
Keep the fleet's `report.json`, per-unit completion records and logs with the
render's `inputs.json`. Collection checks the deck and input hashes for each
completed unit and records the fleet job IDs. If the render directory is
elsewhere, pass its path to `collect --render-dir`. Use a fresh output
directory for the matrix. Collection rejects reports containing resumed units
because the new job ID only covers the cases submitted in that run.

The published record uses the archived replay request from the `e2b033a4`
render. Fetch it into the fresh render directory alongside `request.json` so
its relative `decks/` paths resolve. The replay request uses the `simlong`
image, a 6600 s job limit, four concurrent jobs, and
`options.ngspice_init` set to `["set num_threads=1"]`. It gives the 15
pump-driven hookup decks 5400 s each and the ten pump-load decks 900 s each.

In the unpinned runs, eight pump-load cases timed out at 5400 s. Seven
pump-driven hookup cases finished in 2006–3152 s, and the other eight timed out
in a second wave with a 3300 s limit. The request sizing landed in #883 and the
thread pin in #887. The renderer now includes both. The `e2b033a4` render
behind the published record predates them, so that run used the archived
replay request.
[Unpinned run breakdown](https://github.com/2AMLogic/gf180-antifuse/issues/880)

### Eight-deck Spot probe

Render the probe inputs with PR #878 at `e2b033a4` using `gf180mcuD` at open_pdks
`f6eeac7dad085ffcc829ccfd721f7b4ce39edcf7`. That renderer writes both
`request.json` and `inputs.json`. From the checkout containing `load_probe.py`,
build the probe request against that render directory.

```sh
probe_dir=$(mktemp -d)
git worktree add --detach "$probe_dir/source" e2b033a462c6c8d3f93cbe317dc517d8ff4689bf
python3 "$probe_dir/source/sim/demo-pump-integration/run_experiment.py" render "$probe_dir/render"
python3 sim/demo-pump-integration/load_probe.py build "$probe_dir/render" \
  --timeout-s 900 --job-timeout-s 6600 --name load-probe-default.request.json
```

### Fleet request sizing

The 5400 s pump-hookup budget and 6600 s job timeout come from Spot runs
on 2026-12-14 that used ngspice's default thread count (#880).
With the earlier 900 s budget, 23 of the 40 units timed out, and
`pump_vdd_b1m_vbd9__nominal` needed 3107 s on the fleet against 157 s on one
workstation core.

| Field | Value | Applies to |
|---|---|---|
| `batch.image_profile` | `simlong` | Whole-job ceiling of 7200 s instead of 3600 s |
| `batch.job_timeout_s` | 6600 | Every job: the age it is killed at |
| `decks[].timeout_s` | 5400 | 15 pump-driven hookup decks: `pump_vdd_b1m_vbd9`, `pump_ride_b1m_vbd9`, `pump_ride_b1m_vbd8` |
| `decks[].timeout_s` | 900 | 10 `pump_load_*` decks |
| `decks[].timeout_s` | 300 | 10 external-`VPP` hookup decks |
| `decks[].timeout_s` | 180 | 5 `backfeed_en_low` decks |
| `options.max_workers` | 4 | Units run concurrently inside one job |
| `options.ngspice_init` | `["set num_threads=1"]` | Each deck runs ngspice with one thread |
| `batch.max_units_per_job` | 4 | Units per job, so 40 units are ten jobs |
| `batch.max_concurrent_jobs` | 4 | Jobs in flight at once |
| `batch.capacity_wait_s` | 600 | Wait for fleet capacity before a refused launch fails |

Each job is one 16-vCPU instance and the `simlong` slice is 64 vCPUs, so four
jobs in flight take the whole slice. `klt sim` splits the deck list into
contiguous four-unit jobs in request order and starts the next job each time
one is collected, which gives roughly three waves:

| Wave | Jobs | Units | Longest unit budget |
|---|---|---|---|
| 1 | 1–4 | the 15 pump-driven hookup decks and `ext_vpp9p6_ride_b1m_vbd9__nominal` | 5400 s |
| 2 | 5–8 | the other 9 external-`VPP` decks, the 5 `backfeed_en_low` decks and 2 `pump_load_1p8m` decks | 900 s |
| 3 | 9–10 | the other 8 `pump_load_*` decks | 900 s |

In the unpinned runs, the wave 1 pump decks that finished took 2006–3152 s
against the 5400 s budget. The external-`VPP` and `backfeed_en_low`
decks finished in 31–41 s.

Keep the blocking `klt sim` command running until it prints its report: it
submits each job as a slot opens, polls it and collects it. `--submit-only` is
rejected for a split deck list, and a job still waiting for capacity prints
nothing ([2AMLogic/klayout-tools#9904](https://github.com/2AMLogic/klayout-tools/issues/9904)).
Allow about 75 minutes at the measured unpinned pump-deck times
and about two and a half hours at the request's timeout bounds,
plus any capacity wait. A job this long can be Spot-reclaimed and relaunched
by the fleet, which lengthens the run further.

Count the occupied `simlong` slots before submitting on a shared fleet.

```sh
klt sim --list-jobs --format json \
  | jq -e '[.jobs[].instances[] | select(.image_profile == "simlong")] | length'
```

Each counted instance holds one of the four slots. If all four slots are
occupied, wait for one to open. Otherwise, set `--max-concurrent-jobs N` at
or below the number of free slots. With two slots free, `--max-concurrent-jobs 2`
runs the same ten jobs in about five waves. Keep `--wait-for-capacity 600` so
a launch refused for capacity waits instead of failing.

The pinned Spot probe covered the eight `pump_load_*` decks that timed out
at 5400 s in the unpinned replay. The two `simlong` runs both finished every
deck within 148 s with one ngspice thread per deck. One run used an 1800 s
per-unit timeout and a 2400 s job bound. The qualification run used the 900 s
load timeout from the committed local record and a 6600 s job bound. The
unpinned control job reported the profile's 7200 s ceiling. The 5400 s
pump-hookup budget still comes from measurements on the unpinned fleet.
See the [probe record](records/spot-load-probe-20261214-224928-e2b033a4.md).
