# sim/demo-pump-integration/

Integration and verification benches connecting one high-voltage supply at a
time to the nine-bit Run 3 demo's routed analog assembly
([`layout/demo_analog`](../../layout/demo_analog/README.md), single `VPP`
Metal5 pin at `(19.64, 472.57)` µm) under issue #639.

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

| Mode | `antifuse_digital_top.pump_en` | `antifuse_digital_top.pump_ready` | `demo_analog.VPP` source | Packaged external programming? |
|---|---|---|---|---|
| On-die pump (`PUMP_WAIT_EN=1`) | `charge_pump_hv.en` | `charge_pump_hv.pgood` | `charge_pump_hv.vout` (isolated from external pad when `EN=0` via 10 V isolation switch if F1/F2 is shared) | Only if F1 bonded pad + isolation switch are present |
| External F1 fallback (`PUMP_WAIT_EN=0`, **selected for #636**) | unconnected / `charge_pump_hv.en = 0` (pump omitted in #636 assembly) | tied high / ignored | Bare bonded `VPP` pad (F1) | **Yes** (and wafer probe) |

## Benches (8 benches × 5 PVT sentinel corners = 40 batch units)

Five sentinel corners match `2AMLogic/gf180-charge-pump` PR #173: `nominal`
(typical/25 °C/3.30 V), `low_line` (ss/mim_ff/125 °C/2.97 V), `release`
(ss/mim_ss/25 °C/2.97 V), `high_cold` (ff/mim_ff/−40 °C/3.63 V), and `high_hot`
(sf/mim_ss/125 °C/3.63 V).

| Bench | Supply | Bias / `V_bd` | Purpose |
|---|---|---|---|
| `pump_vdd_b1m_vbd9` | `charge_pump_hv` (`dfb683c7`) | `VDDH_I = VDD`, `V_bd = 9.0 V` typ | 6 V-safe selector drive with candidate pump; demonstrates `pg_n06` threshold drop + 6 V leg overstress |
| `pump_ride_b1m_vbd9` | `charge_pump_hv` (`dfb683c7`) | `VDDH_I = ride`, `V_bd = 9.0 V` typ | **Voltage-miss case**: candidate pump (~8.2–8.9 V) falls short of 9.50–9.70 V contract and misses breakdown |
| `pump_ride_b1m_vbd8` | `charge_pump_hv` (`dfb683c7`) | `VDDH_I = ride`, `V_bd = 8.0 V` assumed | Full transient through startup, switch-on, breakdown, hold, +400 ns `BL_1` settle, +6.4 µs recovery, and read |
| `ext_vpp9p6_ride_b1m_vbd9` | External F1 `VPP = 9.60 V` | `VDDH_I = ride`, `V_bd = 9.0 V` typ | Working-contract nominal VPP on #634 legs: demonstrates breakdown + read alongside 6 V switch/shifter exceedances |
| `ext_vpp9p6_vdd_b1m_vbd9` | External F1 `VPP = 9.60 V` | `VDDH_I = VDD`, `V_bd = 9.0 V` typ | Working-contract VPP with 6 V-safe selectors: no breakdown yet 6 V program leg still exceeded |
| `backfeed_en_low` | `charge_pump_hv` (`EN = 0`) | External `VPP = 10.0 V`, `6.0 V`, open | Measures backfeed against proposed 50 µA @ 10 V limit and idle `VOUT` against `VPP ≥ VDD` |
| `pump_load_1p8m` | `charge_pump_hv` standalone | **PROVISIONAL** 1.80 mA, 12.75 µs on / 6.4 µs off | Ballast-only hard-short switched load (255 cycles at 20 MHz) |
| `pump_load_pl113u` | `charge_pump_hv` standalone | **45-corner PL-driven C1** 112.7 µA, 12.75 µs on / 6.4 µs off | Access-device-saturated post-breakdown load from `sim/program-bias-scheme` |

## Committed evidence

- [`records/pump-integration.md`](records/pump-integration.md) — full per-corner
  tables separating demonstrated supply delivery, device-limit failures, and
  modeled cell behavior.
- [`records/pump-integration.json`](records/pump-integration.json) — machine-readable
  provenance, sentinel definitions, per-corner measurements, and leg role peaks.
- [`records/spot-load-probe-20261214-224928-e2b033a4.md`](records/spot-load-probe-20261214-224928-e2b033a4.md)
  (and [JSON](records/spot-load-probe-20261214-224928-e2b033a4.json)) — the 2026-12-14
  Spot probe of the eight load decks behind the fleet timeouts (#881): the
  qualified runner configuration, load timeout and job bound, with per-run
  results, fleet jobs, and the workstation, unpinned, and one-corner controls. Raw evidence:
  [`demo-pump-integration-20261214-224928-e2b033a4.manifest.json`](../../manifests/artifacts/demo-pump-integration-20261214-224928-e2b033a4.manifest.json).

## Layout

```
sim/demo-pump-integration/
  model.py              library: bench constants and assumptions, log parsing and analysis
  benches.py            library: SPICE deck and `klt sim` request builders (staging, dispatch, batch matrix)
  render.py             library: Markdown record renderer
  run_experiment.py     CLI driver (probe / render / collect); re-exports the library modules (stdlib only)
  load_probe.py         CLI (build / verify / record): the load-deck probe and its qualification record
  vendor/               pinned supplier candidate `charge_pump_hv.spice`
  records/              committed evidence (append-only)
```

`model.py`, `benches.py` and `render.py` import one-way (model first) and are
loaded by `run_experiment.py` through `harness.modload.facade_hooks` under
fixed `sys.modules` names (`sim_dpi_model`, `sim_dpi_benches`,
`sim_dpi_render`), so loading `run_experiment.py` as a library keeps every
attribute unchanged; tests load it under `sim_dpi_runner`.

## Reproduction

```sh
# Single-corner local probe (records nothing):
python3 sim/demo-pump-integration/run_experiment.py --probe backfeed_en_low

# Full 40-unit matrix on the Spot batch fleet:
python3 sim/demo-pump-integration/run_experiment.py render /tmp/pump-int
klt sim /tmp/pump-int/request.json --backend batch --wait-for-capacity 600 \
  -o /tmp/pump-int/run --report-out /tmp/pump-int/run/report.json
python3 sim/demo-pump-integration/run_experiment.py collect /tmp/pump-int/run
```

### Fleet request sizing

`render` sizes the request for the Spot fleet as measured on 2026-12-14
(#880). With the earlier 900 s budget, 23 of the 40 units timed out, and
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

Wave 1 is the long one: 2006–3152 s measured for the pump decks that
finished, against the 5400 s budget. The external-`VPP` and `backfeed_en_low`
decks finished in 31–41 s.

Keep the blocking `klt sim` command running until it prints its report: it
submits each job as a slot opens, polls it and collects it. `--submit-only` is
rejected for a split deck list, and a job still waiting for capacity prints
nothing ([2AMLogic/klayout-tools#9904](https://github.com/2AMLogic/klayout-tools/issues/9904)).
From the request's own budgets, the run ends about 75 minutes in at the
measured pump-deck times and within about two and a half hours at the bounds,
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

The 900 s load budget is the one the committed local record was collected
with, and it holds once the request pins one ngspice thread per deck. Without
that pin a deck-list job runs each deck on ngspice's default OpenMP team, four
to an instance; that is what made eight of the ten `pump_load_*` decks exceed
5400 s in the replay. With `options.ngspice_init: ["set num_threads=1"]` the
eight decks that had timed out finished in 64–147 s on two four-unit jobs,
against 176 s for the slowest one on a single workstation core, so the 900 s
load budget needs no override. The two pinned `simlong` runs used an 1800 s
per-unit and 2400 s job bound, and the default 900 s load budget with a 6600 s
job bound. Both finished every deck within 148 s. The unpinned control job
reported the profile's 7200 s ceiling
([probe record](records/spot-load-probe-20261214-224928-e2b033a4.md)).

`render` does not write that option yet (#884), so add
`"ngspice_init": ["set num_threads=1"]` to `options` in the rendered
`request.json` before submitting. The 5400 s pump-hookup budget above was
measured on the unpinned fleet; those decks have not been re-timed with the
pin.
