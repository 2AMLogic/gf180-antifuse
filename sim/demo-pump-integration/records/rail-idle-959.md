# Record: Disabled-Pump Isolation and Idle Bias on the Shared `VPP` Rail (#959)

**Result: source current ≤ 50 µA in 5 of 5 sentinel corners; `VPP ≥ VDD` (F1 undriven) in 0 of 5.** Simulation only.

## Status of the limit

The 50 µA figure is `WORKING_CONTRACT["backfeed_max_ua"]`, from the **provisional** working contract (2026-12-02 operator ruling, PR #640 at `cf2ff73d`, still open). It is not a ratified spec limit. `VPP ≥ VDD` is `spec/leg-design-record.md` §1 item 1. Neither is relaxed here. The candidate on-die pump is not in Run 3 (2026-12-03 ruling on #637).

## Circuit

One `shared_rail` subcircuit, instantiated twice in one deck: the pinned `vendor/charge_pump_hv.spice` with `EN = 0`, the extracted `layout/demo_analog/pex/extracted.spice` with `PROG_EN`, `READ_EN` and all selects low, and the proposed guard circuit (PDK device models only):

- **Isolation:** `xiso` (`pfet_10v0_asym`, source and well on the rail) in series with the pump output. Its gate is pulled to the rail; `xnen` would pull it down through a divider when `EN = 1`.
- **Idle bias:** `xkp` (`pfet_10v0_asym`, well on the rail) from `VDD` to the rail. `xndet` watches a 0.14 divider on the rail and `xngk` holds the keeper on until the rail is driven high.
- Resistors are `ppolyf_u_1k_6p0`, two series elements each.

Copy `xd` has the external source on its rail (`VDD` up in 1 µs, source ramped 0 → 10.0 V over 2–12 µs). Copy `xu` has **no source attached**. Both start from zero and are read at 99.9 µs.

## Condition 1: external 10.0 V, program leg off

| Corner | Source current | vs. 50 µA | into leg `VPP` | into isolation switch | into keeper | rest (dividers, pull-ups) | pump `vout` |
|---|---:|---|---:|---:|---:|---:|---:|
| `nominal` | **4.8504 µA** | PASS | 0.0000 µA | 0.0000 µA | 0.0000 µA | 4.8503 µA | 0.0374 V |
| `low_line` | **4.3432 µA** | PASS | 0.0000 µA | 0.0006 µA | 0.0005 µA | 4.3421 µA | 0.0419 V |
| `release` | **4.0422 µA** | PASS | 0.0000 µA | 0.0000 µA | 0.0000 µA | 4.0422 µA | 0.0371 V |
| `high_cold` | **5.6558 µA** | PASS | 0.0000 µA | 0.0000 µA | 0.0000 µA | 5.6557 µA | 0.0371 V |
| `high_hot` | **5.2126 µA** | PASS | 0.0001 µA | 0.0013 µA | 0.0010 µA | 5.2102 µA | 0.0405 V |

## Condition 2: external source disconnected, program leg off

| Corner | Leg-side `VPP` | `VDD` | `VPP − VDD` | vs. `VPP ≥ VDD` | keeper current |
|---|---:|---:|---:|---|---:|
| `nominal` | 3.299590 V | 3.300000 V | **-0.4091 mV** | FAIL | -2.4008 µA |
| `low_line` | 2.969460 V | 2.970000 V | **-0.5432 mV** | FAIL | -1.9342 µA |
| `release` | 2.969630 V | 2.970000 V | **-0.3730 mV** | FAIL | -1.8007 µA |
| `high_cold` | 3.629630 V | 3.630000 V | **-0.3747 mV** | FAIL | -3.0797 µA |
| `high_hot` | 3.629420 V | 3.630000 V | **-0.5832 mV** | FAIL | -2.8372 µA |

In the failing corners the rail settles below `VDD` with F1 undriven: `nominal` by 0.4091 mV at -2.4008 µA keeper current, `low_line` by 0.5432 mV at -1.9342 µA keeper current, `release` by 0.3730 mV at -1.8007 µA keeper current, `high_cold` by 0.3747 mV at -3.0797 µA keeper current, `high_hot` by 0.5832 mV at -2.8372 µA keeper current. Each counts as FAIL against the inequality as written. No other keeper or resistor sizing was simulated.

Settling: between 70 µs and 99.9 µs the largest change across corners is 2.00e-05 µA in source current and 4.00e-06 mV in `VPP − VDD`.

Numeric resolution: the decks run with `reltol=1e-4`, `vntol=1e-6` V, `abstol=1e-12` A, `method=gear` and a 100ns print step. The smallest `|VPP − VDD|` across corners is 373.0 µV. `vntol` is a solver convergence tolerance, not an error bound on the result; no tolerance-tightening run was made.

## Added-device terminal voltages (peak over both copies and the whole transient)

| Device | Model | `ds` | `gs` | `gd` | `gb` | `db` | `sb` | Over screening limit |
|---|---|---:|---:|---:|---:|---:|---:|---|
| `xiso` | `pfet_10v0_asym` | 9.969 / 10 | 0.824 / 6 | 9.969 / 10 | 0.824 / 6 | 9.969 / 10 | 0.000 / 6 | none |
| `xnen` | `nfet_10v0_asym` | 10.000 / 10 | 0.000 / 6 | 10.000 / 10 | 0.000 / 6 | 10.000 / 10 | 0.000 / 6 | none |
| `xkp` | `pfet_10v0_asym` | 7.030 / 10 | 6.266 / 6 | 7.030 / 10 | 6.266 / 6 | 7.030 / 10 | 0.000 / 6 | gb, gs |
| `xndet` | `nfet_06v0` | 3.630 / 6 | 1.403 / 6 | 3.572 / 6 | 1.403 / 6 | 3.630 / 6 | 0.000 / 6 | none |
| `xngk` | `nfet_10v0_asym` | 10.000 / 10 | 3.630 / 6 | 9.997 / 10 | 3.630 / 6 | 10.000 / 10 | 0.000 / 6 | none |

Each cell is `worst peak over corners / screening limit applied to that pair`, in volts. The 10 V limit is the drain-extension rating, applied to `ds`, `gd` and `db` of the `_10v0_asym` devices. **Their gate pairs (`gs`, `gb`) are screened against a substitute 6.0 V figure** (the 3.3 V / 6 V tiers' value), because no gate-oxide rating of the 10 V devices is established; passing that screen does not show they are within rating. Ratings:

- The 10 V devices' largest drain-side peak, 10.000 V (`xnen`, `xngk`), is **at** the 10 V drain-side rating, with no margin (the screen counts a pair as over only above the limit plus 1 mV), at a 10.0 V source.
- The 10 V devices' **gate-oxide rating is open** (`spec/breakdown-detect-decision.md` OI-A). Their largest gate-to-source or gate-to-bulk peak is 6.266 V (`xkp` `gs`, corner `release`, where `VDD` is 2.970 V).
- Resistor elements: at most 4.326 V across one element. The **resistor body-to-substrate rating is open**; the peak is 10.000 V.

## Added-device body junctions, by polarity

The table above takes the larger magnitude of the two polarities. The 10 V drain-extension figure is a blocking (reverse) rating and **cannot qualify a forward-biased junction**, so the signed extrema are split here. Forward is drain or source above the n-well (`pfet`), or below the body (`nfet`).

| Device | Pair | Forward peak | Where (forward) | Reverse peak |
|---|---|---:|---|---:|
| `xiso` | `db` | 0.784 V | `release`, source attached | 9.969 V |
| `xiso` | `sb` | 0.000 V | – | 0.000 V |
| `xnen` | `db` | 0.019 V | `high_cold`, source attached | 10.000 V |
| `xnen` | `sb` | 0.000 V | – | 0.000 V |
| `xkp` | `db` | 3.630 V | `high_cold`, source attached | 7.030 V |
| `xkp` | `sb` | 0.000 V | – | 0.000 V |
| `xndet` | `db` | 0.000 V | – | 3.630 V |
| `xndet` | `sb` | 0.000 V | – | 0.000 V |
| `xngk` | `db` | 0.002 V | `release`, no source | 10.000 V |
| `xngk` | `sb` | 0.000 V | – | 0.000 V |

**The forward-junction limit of these devices is open**: this repo establishes no forward voltage, injection current or duration limit for them, and no forward peak above is qualified. Junction current was not measured separately from channel current. These are voltage extrema over a transient; they establish neither damage nor safety.

## Not demonstrated

- **The leg's own devices are not made compliant.** The extracted assembly's 6 V-tier devices still see the 10.0 V rail ([`pump-integration.md`](pump-integration.md)). This circuit only isolates the pump and biases the rail.
- **Source current below 10.0 V.** Largest **transient** source current during the 2-20 µs window, while the source ramps and the circuit is still switching (source → rail positive): `nominal` -17.67 / +17.00 mA, `low_line` -10.68 / +14.62 mA, `release` -13.43 / +17.92 mA, `high_cold` -25.54 / +17.49 mA, `high_hot` -16.95 / +16.12 mA. These are not currents at a held bias, and this record has no settled measurement below 10.0 V, so it makes no statement about continuous conduction there. The 50 µA limit is stated at 10.0 V, so these extrema do not enter the verdict.
- The isolation switch's **on state** (`EN = 1`, pump delivering) is not simulated, nor is supply sequencing with `VDD` absent.
- No layout, extraction, mismatch or Monte Carlo of the guard circuit. Nothing here is measured silicon.

## Provenance

- Extracted assembly sha256 `23cfc2f278e56955dc5ef64c1c85dbfd9bb37b9f76c2c713c17f70f917b559d0`; vendored pump sha256 `c320153119bfa88c7d512f51d904fcfa216375b89018f7c050e0ba03f2cfa6d8`.
- `gf180mcuD`, open_pdks `f6eeac7dad085ffcc829ccfd721f7b4ce39edcf7`.
- Backend `batch`, ngspice 47, klt `0.10.0`, job(s) `klt-sim-017e0b9c8a5e`.
- Per-corner measurements and deck hashes: [`rail-idle-959.json`](rail-idle-959.json). Raw simulator logs: [`rail-idle-959-logs/`](rail-idle-959-logs/).
- Reproduce: `rail_idle.py render`, `klt sim`, `rail_idle.py collect --records-dir` (see the script's docstring).
