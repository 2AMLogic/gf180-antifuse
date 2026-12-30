# Record: supplier pump netlist `9673ae94`, one nominal-corner probe (#958)

**Evidence class:** pre-silicon SPICE, **one corner** (`nominal`: typical, 25 °C, 3.30 V), local
ngspice, no Monte Carlo. Supply delivery at `demo_analog.VPP` only; no claim that program or read
devices are within rating. The pump is the supplier's schematic netlist (not extracted); the analog
assembly is extracted. Nothing is claimed for the other four sentinel corners.

## Result: no passing configuration is available

A passing configuration needs `vpp_pre` in 9.50–9.70 V and `vpp_peak` ≤ 10.0 V at all five sentinels,
with a transistor-level pump as the source. The band is provisional (PR #640).

| Netlist (commit, sha256) | Simulated here | `vpp_pre` | Band miss | Highest `vpp_peak` | Over 10 V |
|---|---|---:|---:|---:|---:|
| pinned `dfb683c7`, `c3201531…` | five corners, committed record | 8.257–8.847 V | -0.653 to -1.243 V | 10.2252 V | 0.2252 V |
| supplier `fdcd1ce6`, `9673ae94…` | `nominal` only | 0.700 V | -8.800 V | 8.6552 V | 0.0000 V |

One corner outside the band is enough to reject the supplier netlist at this sample time. It is not
enough to say how it behaves elsewhere.

## What the supplier netlist did at `nominal`

| Quantity | Value |
|---|---:|
| `vpp` at 1.0 µs | 0.673 V |
| `vpp_pre` (1.2 µs) | 0.700 V |
| `PGOOD` at 1.2 µs | 0.002 V |
| `vpp` at 9.4 µs (`vpp_rec_6p4`) | 8.569 V |
| `vpp_peak` (0–10.1 µs) | 8.6552 V |

The output had not started up at the sample time. `PROG_EN` is forced at 1.3 µs whatever `PGOOD`
reads, so this run says nothing about programming.

## Configurations considered

- Pinned netlist: `VDDH_I = VDD` and ride drive, `V_bd` 9.0 V and 8.0 V, five corners each
  ([`pump-integration.md`](pump-integration.md)).
- Supplier netlist: ride drive, `V_bd` 9.0 V, `nominal`. The other two pump benches build the same
  circuit and stimulus up to `PROG_EN` at 1.3 µs, so their `vpp_pre` is expected to match; they were
  not run.
- External 9.60 V source: excluded, since an ideal source sets both measures.

## What would have to change

- **Level.** At 9.4 µs the supplier netlist reads 0.931 V under the band floor.
  Its commit states an 8.7 V nominal clamp target, so the target itself would have to move into the band.
- **Start-up.** At 1.2 µs it reads 8.800 V under the floor. It would have to start far
  sooner, or the sample and program timing would have to wait for it. The cause was not isolated.
- **Corner spread (pinned netlist).** Its `vpp_pre` spans 0.590 V,
  wider than the 0.20 V band. Raising the clamp level alone is therefore not expected to fit all five
  corners (an inference; no rescaled netlist was simulated).
- **Peak (pinned netlist).** Three cases exceed 10.0 V at `high_cold`.

Changes to the pump belong to its supplier. Changes to the band or the timing are spec decisions.

## Provenance

- Netlist `2AMLogic/gf180-charge-pump` `fdcd1ce64c617288bee5c49820726963c8f7e9a8`, sha256
  `9673ae94b829d55f087b28a5150f007d75ec7d468575f89c08f1e19685d77c36`.
- Assembly extraction sha256 `23cfc2f278e56955dc5ef64c1c85dbfd9bb37b9f76c2c713c17f70f917b559d0`.
- open_pdks `f6eeac7dad085ffcc829ccfd721f7b4ce39edcf7`; `ngspice-47`.
- Deck sha256 `7747eecde623ffad65c42852b7c0a6fc886dc8c7b12d9ea51ec4db5a44ac1341`; log: [`supplier-9673ae94-nominal-probe.log`](supplier-9673ae94-nominal-probe.log).
- A Spot fleet run was submitted twice on 2026-12-25 and no unit executed. The first was refused for
  capacity (shared instance cap or vCPU budget). The second was stopped after about 100 minutes of
  capacity waits.
