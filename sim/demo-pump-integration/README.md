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
case measures the disconnected pump alone. A shared-rail design still needs
to establish the leg-side idle bias (`VPP ≥ VDD`) with the pump isolated and
F1 undriven.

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
| `pump_load_1p8m` | `charge_pump_hv` standalone | **PROVISIONAL** 1.80 mA, 12.75 µs on / 6.4 µs off | Ballast-only hard-short switched load (255 cycles at 20 MHz) |
| `pump_load_pl113u` | `charge_pump_hv` standalone | **45-corner PL-driven C1** 112.7 µA, 12.75 µs on / 6.4 µs off | Access-device-saturated post-breakdown load from `sim/program-bias-scheme` |

The successful external F1 bench uses an ideal source for `ride` drive.
It forces `VDDH_I = VDD + VPP` during the program plateau (13.23 V at
`high_cold`), with a modeled 13.2315 V selected-cell gate-to-bulk peak.
A realizable fallback still needs a driver that provides the selector bias
within device limits.

## Committed evidence

- [`records/pump-integration.md`](records/pump-integration.md) — full per-corner
  tables separating demonstrated supply delivery, device-limit failures, and
  modeled cell behavior.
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

## Layout

```
sim/demo-pump-integration/
  model.py              library: bench constants and assumptions, log parsing and analysis
  benches.py            library: SPICE deck and `klt sim` request builders (staging, dispatch, batch matrix)
  render.py             library: Markdown record renderer
  run_experiment.py     CLI driver (probe / render / collect); re-exports the library modules (stdlib only)
  vendor/               pinned supplier candidate `charge_pump_hv.spice`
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
thread pin in #887. This branch's renderer predates both changes.
[Unpinned run breakdown](https://github.com/2AMLogic/gf180-antifuse/issues/880)
