# measurements/

Silicon results, recorded per grid region — never averaged across splits.

Definitions of the three recorded quantities (programming yield, read margin,
retention), their pass/fail criteria, SPI sequences and required fields live in
`spec/measurement-matrix.md`. This directory holds the evidence.

## Layout

- `TEMPLATE.md` — record template. Copy it; do not fill it in place.
- `records/<record-id>.md` — one file per record (create the file; the
  directory is kept by `records/.gitkeep`). This includes time-to-breakdown and
  `tddb` records.
- `TEMPLATE-time-to-breakdown.md` — template for a time-to-breakdown record of
  the nine-bit demo (`Quantity: time_to_breakdown`), following the **Proposed**
  `spec/run3-bench-plan.md` §14.
- `TEMPLATE-tddb.md` — template for a constant-voltage `tddb` record, following
  the **Proposed** `spec/tddb-weibull-plan-proposed.md` §2.
- `TEMPLATE-run3.md` — template for the Run 3 direct-pad chip (no SPI path).
- `TEMPLATE-run3-demo-direct.md` — template for a direct resistance record of the Run 3
  nine-bit demo through the bit-line test path (`spec/run3-bench-plan.md` §13); one record
  per measurement cell, `Gmin` or `G2x`.
- `guard-spacing-sweep/` — layout extraction record of the 10 V level shifter's
  route parasitics across the `ls_hv10` guard-spacing sweep (issue #584). Not
  silicon: one `klt pex` record per spacing point, no pooled row.
- `array-slice-bench/` — records from the array slice bench in `sim/array-slice-bench/`. Not silicon.
- `integrated-transition/` — record from the integrated-transition bench in `sim/integrated-transition/`. Not silicon.
- `run3/records/<record-id>.md` — one file per Run 3 record, one record per
  measurement cell M1..M8 and quantity (V_bd yield, resistance, read margin),
  keyed by PL pad name. Defined in `spec/run3-bench-plan.md`; the format check
  below does **not** cover this directory (it is SPI-specific). Results stay
  per measurement cell; no record or table pools cells.

## One record = one measurement cell

A record covers exactly one (region x capacitor geometry x access sizing x
pulse condition) combination, plus one read condition (read margin) or one
stress point (retention) and one expected state (programmed or unprogrammed)
where those apply. It states the replicate count `n`, lists every replicate's
raw outcome (excluded ones too), and names the confidence-interval method.
Every per-cell row repeats its own region, candidate, geometry, sizing and
condition tags, so a row pooled in from another split is detectable.
Cross-split comparisons are reports built from several records, never a
record. An aggregate across splits is a bug, not a result.

Retention stress points are OPEN (`spec/measurement-matrix.md`, OPEN-R1 to
OPEN-R5); no retention record can be written until they are set by a
follow-up decision record.

## Format check

```
python3 scripts/check_measurements.py                 # checks measurements/records
python3 scripts/check_measurements.py --base origin/main
python3 -m unittest tests.test_check_measurements     # the check's own tests
```

It fails on: a header field holding more than one value or a pooled word
(`all`, `pooled`, a list), a candidate not matching its region, any table row
whose tags differ from the record header, duplicate or out-of-range cells
(row/col 0..31, N=32 per `spec/split-axis-plan.md`), a replicate count or
declared counts or fraction not matching the table, unfilled template
placeholders, and (with `--base`) any modification, rename or deletion of a
record that exists at the base ref.

### Breakdown records

`time_to_breakdown` and `tddb` records live in `records/` and are read by the
same command, including `--base`. They have one row per pulse or per instance,
not a success fraction. Both formats are Proposed; checking them ratifies
nothing. The two sections define different `censor` values, and each quantity
is checked against its own section.

- `time_to_breakdown` fails on: more than one measurement cell, `VPP` or width
  in a record; `censor` contradicting `ttb_status`; `first_cycle` without a
  cited settled-low pre-pulse observation; a wrong `delivered_cycles`; a `t_bd`
  value with an unqualified detector or sampling; a single-pulse `t_bd` without
  intact-at-launch (a cross-pulse bound citing both ends is accepted);
  `reads_n` not matching the reads listed; a gap in a site's pulse numbers;
  declared counts not matching the rows.
- `tddb` fails on: a missing §2 field; a `censor` value outside §2; a row whose
  split tags, `stress_V` or `temp` differ from the header; a right-censored row
  not at `N_max`; declared counts not matching the rows.

The check reads what the rows say. It does not verify a cited qualification or
observation.

## Append-only

Same discipline as `sim/`: records are never edited or deleted once committed.
A re-measurement or correction is a new record whose `Supersedes` names the
earlier one.
