# Guard-spacing route parasitics of the 10 V level shifter

Layout extraction record for the `ls_hv10` inter-device gap sweep of
[issue #584](https://github.com/2AMLogic/gf180-antifuse/issues/584): the
parasitic resistance and capacitance of the longer shifter interconnect at
each swept spacing. This is a layout extraction, not a silicon record. The
DRC sweep itself is in
[`layout/array_32x32/guard-spacing/sweep`](../../layout/array_32x32/guard-spacing/sweep/README.md).

One extraction record per spacing under `pex/<point>/` (`evidence.json`,
the klt report and the extracted netlist); `pex/rc.csv` holds the same rows.
No row pools spacings. The Linux replay did not resolve a minimum
clearing spacing, and that is not a portable result (see the counterexample in
the sweep README), so every point is listed.

## Extractor and rule deck

- `klt pex --extract-only` from klayout-tools 0.9.2 (`uvx --from
  klayout-tools==0.9.2`), extraction deck `gf180mcu`
  (`sha256:c3f2cce4…`, deck options defaulted: 9K top metal, five metal
  levels), PDK `gf180mcuD` open_pdks `f6eeac7d`. Python KLayout wheel 0.30.14.
- Model: lumped, quasi-static. One star of series resistors per net from the
  net's hub to each device terminal, one net-to-ground capacitor per net from
  its own area and perimeter, and one capacitor per pair of nets that overlap
  vertically on adjacent metal levels. No lateral coupling without
  `--critical-net`, no distributed RC, no frequency dependence.
- **One corner only.** The deck's sheet-resistance and capacitance law is a
  single nominal table; the extractor has no PVT variant (`--parasitic-variant`
  only drops elements). The values below are the nominal-corner values and the
  same R and C apply at every corner the shifter's other results use; a
  per-corner extraction is not available
  ([klayout-tools#8134](https://github.com/2AMLogic/klayout-tools/issues/8134)).
- Each record's `layout_sha256` equals the `shifter_sha256` of the same
  spacing point in the DRC sweep, so the extraction is of the checked
  geometry. The 0 µm layout is the committed `ls_hv10.gds`; the 15 µm layout
  is the #583 candidate.
- Each extraction finds the ten device fingers, nine nets and no parasitic
  integrity finding on the seven wired nets. `body_bias` reports the four
  asymmetric-PMOS fingers as unbiased on the two DNWELL-body nets `$8` and
  `$9`: the deck does not resolve that body tie, the same result at every
  spacing and the same limitation the #583 LVS record notes.

## Per-net R and C at each spacing

`$3` is the internal node the schematic calls INB. Legs are the per-terminal
series resistors of the net's star; Σ leg R is their sum, and the largest leg
is the worst terminal-to-hub resistance.

| Net | Spacing (µm) | Legs | Σ leg R (Ω) | Largest leg R (Ω) | Smallest leg R (Ω) | C to ground (fF) | Coupling C (fF) |
|---|---:|---:|---:|---:|---:|---:|---:|
| `IN` | 0 | 4 | 384.443 | 145.919 | 47.164 | 12.0415 | 0.3302 |
| `IN` | 2.5 | 4 | 387.121 | 151.410 | 42.956 | 12.8450 | 0.3302 |
| `IN` | 5 | 4 | 389.800 | 154.987 | 40.563 | 13.6485 | 0.3302 |
| `IN` | 10 | 4 | 395.157 | 159.788 | 38.203 | 15.2555 | 0.3302 |
| `IN` | 15 | 4 | 400.514 | 163.302 | 37.233 | 16.8626 | 0.3302 |
| `$3` | 0 | 4 | 331.480 | 108.815 | 56.918 | 14.5330 | 0.1844 |
| `$3` | 2.5 | 4 | 334.158 | 111.510 | 55.580 | 15.3365 | 0.1844 |
| `$3` | 5 | 4 | 336.837 | 113.515 | 54.916 | 16.1400 | 0.1844 |
| `$3` | 10 | 4 | 342.194 | 116.613 | 54.495 | 17.7471 | 0.1844 |
| `$3` | 15 | 4 | 347.551 | 119.164 | 54.619 | 19.3541 | 0.1844 |
| `OUT` | 0 | 6 | 177.340 | 47.638 | 0.825 | 10.3784 | 0.2915 |
| `OUT` | 2.5 | 6 | 178.411 | 47.444 | 0.710 | 10.6998 | 0.2915 |
| `OUT` | 5 | 6 | 179.483 | 47.368 | 0.623 | 11.0212 | 0.2915 |
| `OUT` | 10 | 6 | 181.626 | 47.423 | 0.503 | 11.6640 | 0.2915 |
| `OUT` | 15 | 6 | 183.769 | 47.639 | 0.423 | 12.3068 | 0.2915 |
| `OUTB` | 0 | 6 | 180.284 | 47.767 | 1.477 | 11.3003 | 0.3020 |
| `OUTB` | 2.5 | 6 | 181.892 | 47.729 | 2.774 | 11.7824 | 0.3020 |
| `OUTB` | 5 | 6 | 183.499 | 47.812 | 3.745 | 12.2645 | 0.3020 |
| `OUTB` | 10 | 6 | 186.713 | 48.195 | 5.083 | 13.2288 | 0.3020 |
| `OUTB` | 15 | 6 | 189.927 | 48.735 | 5.982 | 14.1930 | 0.3020 |
| `VDDL` | 0 | 2 | 24.129 | 12.064 | 12.064 | 8.2487 | 0.3020 |
| `VDDL` | 2.5 | 2 | 26.271 | 13.136 | 13.136 | 8.8916 | 0.3020 |
| `VDDL` | 5 | 2 | 28.414 | 14.207 | 14.207 | 9.5344 | 0.3020 |
| `VDDL` | 10 | 2 | 32.700 | 16.350 | 16.350 | 10.8200 | 0.3020 |
| `VDDL` | 15 | 2 | 36.986 | 18.493 | 18.493 | 12.1056 | 0.3020 |
| `VDDH` | 0 | 4 | 43.776 | 12.567 | 9.321 | 15.3716 | 0.4195 |
| `VDDH` | 2.5 | 4 | 44.312 | 12.496 | 9.660 | 15.5323 | 0.4195 |
| `VDDH` | 5 | 4 | 44.848 | 12.474 | 9.949 | 15.6930 | 0.4195 |
| `VDDH` | 10 | 4 | 45.919 | 12.522 | 10.438 | 16.0144 | 0.4195 |
| `VDDH` | 15 | 4 | 46.990 | 12.641 | 10.855 | 16.3358 | 0.4195 |
| `VSS` | 0 | 10 | 102.745 | 22.375 | 1.644 | 36.5377 | 0.5355 |
| `VSS` | 2.5 | 10 | 105.424 | 23.648 | 1.312 | 37.3412 | 0.5355 |
| `VSS` | 5 | 10 | 108.102 | 24.724 | 1.099 | 38.1448 | 0.5355 |
| `VSS` | 10 | 10 | 113.459 | 26.570 | 0.843 | 39.7518 | 0.5355 |
| `VSS` | 15 | 10 | 118.816 | 28.210 | 0.695 | 41.3588 | 0.5355 |

## Cost of the 15 µm candidate against the original shifter

| Net | Δ Σ leg R, 15 − 0 µm (Ω) | Δ largest leg R (Ω) | Δ C to ground (fF) | Δ coupling C (fF) |
|---|---:|---:|---:|---:|
| `IN` | +16.071 | +17.383 | +4.8211 | 0 |
| `$3` | +16.071 | +10.349 | +4.8211 | 0 |
| `OUT` | +6.429 | +0.001 | +1.9284 | 0 |
| `OUTB` | +9.643 | +0.968 | +2.8927 | 0 |
| `VDDL` | +12.857 | +6.429 | +3.8569 | 0 |
| `VDDH` | +3.214 | +0.074 | +0.9642 | 0 |
| `VSS` | +16.071 | +5.835 | +4.8211 | 0 |

The gap widens the device row by 12.5 / 25 / 50 / 75 µm at the four non-zero
points. Each Metal3 bus runs from its leftmost terminal to the right end of
the row, so it lengthens by the shift of the right end minus the shift of
that terminal: 75 µm at 15 µm spacing for `IN`, `$3` and `VSS`, whose
leftmost terminal is on the 3.3 V NMOS that does not move; 60 µm for `VDDL`,
45 µm for `OUTB`, 30 µm for `OUT` and 15 µm for `VDDH`. Ground capacitance
grows by 0.064 fF per µm of bus on every net (0.80 fF at 2.5 µm to 4.82 fF at
15 µm on the three full-row nets). Resistance changes only on the legs that
run a bus to its far terminal: the `IN` leg to the 3.3 V NMOS gate gains
17.4 Ω, `VDDL` 6.4 Ω and the largest `VSS` leg 5.8 Ω, while the `OUT` legs
are unchanged within 1 mΩ. The Metal1 contacts, the Metal2 stubs and the bus
heights do not change, so the coupling capacitance of every net is identical
at all five points. The largest terminal-to-hub resistance of the shifter is
the `IN` leg at 163.3 Ω with 16.9 fF to ground at 15 µm, against 145.9 Ω and
12.0 fF at 0 µm.

## Reproduce

```bash
export PDK_ROOT=/path/to/pdks
uv run --script layout/array_32x32/guard-spacing/sweep/pex.py --output "$RUNNER_TEMP/pex"
```

`python3 -m unittest discover -s tests -p 'test_guard_spacing_sweep.py'`
checks every record against its report and this page's first table against
`pex/rc.csv`.
