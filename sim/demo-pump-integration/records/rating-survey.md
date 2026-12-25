# Record: no program-and-read configuration within device ratings (#957)

## Verdict

**No passing configuration is available** on the extracted `demo_analog` assembly within the #639 pulse schedule (1.5 µs flat program pulse). Breakdown results are conditional on the assumed model (`design/breakdown/breakdown_params.spice`), not measured silicon. No rating or spec limit is relaxed.

## Evidence and its limits

- **Extraction**: `layout/demo_analog/pex/extracted.spice`, sha256 `23cfc2f278e56955dc5ef64c1c85dbfd9bb37b9f76c2c713c17f70f917b559d0`; `gf180mcuD`.
- **Fleet runs (five sentinel corners)**: the committed [`pump-integration.json`](pump-integration.json), job IDs in its Markdown record. It probes the selected cell and the legs only.
- **Local probes (one corner each)**: `rating_survey.py`, which probes all six terminal pairs of all 100 MOS instances (53 6 V, 47 3.3 V). They are debug-level evidence, **not a PVT result**.
- **Not obtained**: the five-corner every-MOS matrix. The batch fleet refused every launch (`batch_no_capacity` / `batch_concurrency_cap`) through three capacity waits (2400 s, 3600 s, 1500 s) on 2026-12-25. It was not run locally instead.

## Simulated: committed five-corner fleet cases

Largest peak over five corners. `sel_*` is the selected cell's access device. Misses are against 6.0 V.

| Bench | `V_bd` | Programs | Reads `VDD` | Worst leg pair (miss) | Worst access pair (miss) | `XMCL` (3.3 V screening; OI-11 open) |
|---|---:|---:|---:|---|---|---:|
| `pump_vdd_b1m_vbd9` | 9 V | 0/5 | 0/5 | 10.225 V `lsp2` (+4.225) | 3.736 V `gb` (none) | 3.506 V |
| `pump_ride_b1m_vbd9` | 9 V | 0/5 | 0/5 | 10.222 V `lsp2` (+4.222) | 12.158 V `gb` (+6.158) | 4.033 V |
| `pump_ride_b1m_vbd8` | 8 V | 5/5 | 5/5 | 10.222 V `lsp2` (+4.222) | 12.067 V `gb` (+6.067) | 4.027 V |
| `ext_vpp9p6_ride_b1m_vbd9` | 9 V | 5/5 | 5/5 | 10.647 V `sw` (+4.647) | 13.232 V `gb` (+7.232) | 4.027 V |
| `ext_vpp9p6_vdd_b1m_vbd9` | 9 V | 0/5 | 0/5 | 10.437 V `rsw` (+4.437) | 3.671 V `gb` (none) | 3.497 V |

The candidate pump also misses the 9.50–9.70 V delivery band and the 50 µA backfeed limit, and reports a forward body-junction exceedance (#958, #959).

## Simulated: local every-MOS probes (`nominal` corner unless stated)

Ideal sources in all of them: `VPP` (external pad, no series impedance or ramp), `VDD`, `VDDL`, `VCLAMP`, `IREF`, `VDDH_I`, row/column selects, `PROG_EN`, `READ_EN`. The pump is not in these decks. A `ride` case needs an ideal boosted `VDD + VPP` rail and does not demonstrate a realizable driver.

| Case (corner) | `VPP` / `VDDH_I` | `V_bd` | Function: `st_end`, `RDATA` | `CN` at mid-pulse | 6 V devices over, worst pair | 3.3 V devices over, worst pair |
|---|---|---:|---|---:|---|---|
| `flat5p0_vbd7` (`nominal`) | 5.0 / 5.0 V DC | 7 V | 0, 0 V: **does not program** | 4.993 V | **0 of 53**; 5.582 V `X$81` gd | 43 of 47; 4.458 V `X$40` gd |
| `flat5p0_vbd7` (`high_cold`) | 5.0 / 5.0 V DC | 7 V | 0, 0 V: does not program | 5.225 V | **0 of 53**; 5.446 V `X$81` gd | 43 of 47; 4.746 V `X$40` gd |
| `flat5p9_vbd7` (`nominal`) | 5.9 / 5.9 V DC | 7 V | 0, 0 V: does not program | 6.211 V | 20 of 53; 6.546 V `X$81` gd (+0.546 V) | 43 of 47; 4.335 V `X$40` gd |
| `ext7p6_ride_vbd7` (`nominal`) | 7.6 V / `ride` | 7 V | 1, 3.294 V: programs, reads | 2.927 V (broken down) | 41 of 53; 10.916 V `X$71` gb (+4.916 V) | 45 of 47; 4.375 V `X$32` gd |
| `ext9p6_ride_vbd9` (`nominal`) | 9.6 V / `ride` | 9 V | 1, 3.311 V: programs, reads | 3.644 V (broken down) | 12.902 V `X$71` gb (+6.902 V) | 45 of 47; 5.103 V `X$32` gd |

Device names are extraction instance names. `X$71` is a column selector (it is not on the legs or the selected cell's access device), and `X$32`/`X$40` are 3.3 V control pFETs.

Findings:

- **The devices the #639 benches do not probe are also over rating.** At 9.6 V `ride`, column selector `X$71` reaches 12.902 V gate-to-bulk (+6.902 V). At 7.6 V `ride` and the 7 V floor threshold, the cell still programs and reads, with 41 of 53 6 V devices over rating on at least one pair (peak 10.916 V, +4.916 V).
- **3.3 V devices exceed 3.3 V even at low rail bias** (up to 4.458 V at `nominal` and 4.746 V at `high_cold` in `flat5p0`, and up to 5.103 V on `X$32` at 9.6 V `ride`, the largest 3.3 V peak in these probes; the largest are control pFETs such as `X$32` and `X$40`). The device counts include marginal overshoots of the 3.3 V supply, and junction pairs for which 3.3 V is only a screening threshold. The cause was not investigated, and it is not established whether edge rates or start-up conditions drive the large excursions. This is a separate miss against "every device within rating" that lowering `VPP` did not remove. `XMCL`'s reverse drain junction rating stays open (OI-11).
- **5.9 V DC is not inside the 6 V rating.** 20 of 53 6 V devices are over rating on at least one pair. The worst, program shifter pull-down `X$81`, reaches 6.546 V gate-to-drain (+0.546 V) as `PROG_EN` falls, because the program switch gate node overshoots the rail.

## Arguments (not simulated)

1. **The access device cannot stay within 6 V while the cell breaks down in this pulse.** Its source is `CN` and its bulk is the grounded substrate, so `cj = V(CN) = V_ox + V(PL)`. `PL` returns to `VSS` through an NMOS pass gate and no source in this topology drives it negative. Within a 1.5 µs pulse the median instance breaks down only near `V_ox = V_bd`, so `cj` is about 7 V at the sourced floor, 8 V at the assumed threshold and 9 V at typical. A 1 % Weibull-tail instance (`ubd = 0.01`) breaks down about 0.33 V lower, still above 6 V. No gate drive, `VPP` level or driver on this topology changes that.
2. **A rating-respecting bias needs a far longer pulse.** Taking a constant 5.0 V across the oxide (the `flat5p0` `CN` level at `nominal`), the assumed E-model median time-to-breakdown `tref * exp(-bd_gam * (V/tox - V_bd/tox))` is about 30 s at 7 V, 2×10⁵ s at 8 V and 1×10⁹ s at 9 V. This extrapolates an `assumed` acceleration factor over several volts: it shows the size of the gap and is not a programming time.

## What would have to change

None of these is simulated or selected here.

- Higher-rated devices wherever `VPP` or `CN` appears (access, column and row pass gates, program switch and shifter, read switch), for example the PDK's 10 V asymmetric devices: a new cell and layout; or
- a plate line driven below ground during programming, with isolated wells for the devices on that node and the pad and switches still within rating: a topology and layout change; or
- a measured breakdown voltage and acceleration factor that allow programming at 6 V or less in an acceptable pulse, with the pulse width and its driver changed to match.

In each case the 3.3 V control pFET excursions above also need to be explained or removed.

The Run 3 acceptance of the access-device overstress (#775) records a condition; it does not put the device within its rating, and this record does not change that selection.

## Reproduction

```sh
python3 sim/demo-pump-integration/rating_survey.py flat5p0_vbd7                     # one corner
python3 sim/demo-pump-integration/rating_survey.py flat5p0_vbd7 --corner high_cold
```
