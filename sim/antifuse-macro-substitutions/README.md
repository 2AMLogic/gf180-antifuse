# `sim/antifuse-macro-substitutions/`

PVT `ngspice` characterization for the two shuttle-specific device
substitutions in [`layout/antifuse_macro/`](../../layout/antifuse_macro/README.md)
(part of #203, PR #866), supporting the **proposed** decision record
[`spec/run3-macro-1k-and-hv10-pullup-decision.md`](../../spec/run3-macro-1k-and-hv10-pullup-decision.md).

## What is simulated

1. **Program-leg ballast `RRB` (`sm141064.ngspice`, 12 corner points × 3 cases):**
   - `macro_1k_w2_l15`: `ppolyf_u_1k_6p0` (`W = 2.0 µm`, `L = 15.0 µm`), the
     `antifuse_macro` realization for `poly_res=1k` GF180MCU-D shuttle wafers.
   - `ratified_2k_w2_l7p5`: `ppolyf_u_2k_6p0` (`W = 2.0 µm`, `L = 7.5 µm`), the
     `spec/leg-design-record.md` §2 baseline.
   - `standalone_legs_on_1k_w2_l7p5`: `ppolyf_u_1k_6p0` (`W = 2.0 µm`,
     `L = 7.5 µm`), measuring what standalone `layout/demo_legs/` realizes if
     fabricated on a `poly_res=1k` wafer without resizing.
   - Corners: `(res_ff, res_typical, res_ss) × (-40, 25, 27, 125 °C)`.
2. **Region II level shifter `ls_hv10` (`sm141064.ngspice` + `smbb000149.ngspice`, 54 corner points × 2 pull-up variants):**
   - `pfet_06v0_macro`: `ls_hv10` with thick-oxide `Dualgate` `pfet_06v0`
     (`L = 0.60 µm`, `W = 5.0 µm`, `nf = 1`) pull-ups `XM5`/`XM6` and 10 V
     `nfet_10v0_asym` (`L = 0.60 µm`, `W = 20.0 µm`) pull-downs `XM3`/`XM4`.
   - `pfet_10v0_asym_ref`: `design/netlists/ls_hv10.spice` baseline (`wpup = 5u`,
     `lpup = 0.60u`).
   - Swept across `VDDH_II ∈ {5.0, 6.0, 6.6, 7.5, 8.4, 9.0 V}` at
     `VDDL = 3.3 V`, `C_load = 100 fF` on `OUT` and `OUTB`, over
     `(typical, ff, ss) × (-40, 25, 125 °C)`.

## Reproduction

```sh
source design/lib-pdk-root.sh
export PDK_ROOT="$(resolve_pdk_root gf180mcuD)"
python3 sim/antifuse-macro-substitutions/run_bench.py --record-id <YYYYMMDD-HHMMSS-sha>
```

Records under [`records/`](records/) are append-only evidence per
[`sim/README.md`](../README.md).
