# Record <record-id>

<!-- Run 3 nine-bit demo, direct resistance measurement through the bit-line test path -->
<!-- (spec/run3-bench-plan.md section 13; design spec/run3-test-path-decision.md). -->
<!-- Not checked by scripts/check_measurements.py. -->
<!-- Copy to measurements/run3/records/<record-id>.md and fill every field. -->
<!-- One record = ONE measurement cell of the demo: Gmin or G2x (spec/run3-demo-variant.md). -->
<!-- Never merge programmed and unprogrammed instances in one record; never edit a committed record. -->

- **Record ID**: <record-id>
- **Quantity**: resistance
- **Claim**: <spec section cited, e.g. spec/run3-bench-plan.md#13-...>
- **Measurement cell**: <Gmin | G2x, exactly one>
- **Candidate / access sizing**: <1 / Amin>
- **Sites**: <(row, col) of every instance in the table, (row + col) parity of the cell>
- **Expected state**: <programmed | unprogrammed | partial_conduction>
- **Source vbd_yield or programming record**: <record id of the program run, or "(none -- pre-read)">
- **Die**: <die identifier>
- **Temperature**: <measured, with unit>
- **Path**: <BLT (bare force pad) | BLP (protected pad)>
- **Forced voltage / compliance**: <V_f and the source-meter compliance, with units>
- **Guard potential**: <BGRD setting>
- **Enables asserted**: <e.g. TS_EN, SN_EN; every enable low through any FIRE is the bench rule>
- **Cell selection**: <SPI ADDR_ROW / ADDR_COL and the comparator read condition, if taken>
- **Settle interval**: <time between forcing and reading, with unit>
- **Floor F0 (nothing selected)**: <current at V_f, with unit>
- **Floor F1 (column selected, no row)**: <current at V_f, with unit, per column>
- **Column sneak stage**: <fraction of the column's cells programmed at read time>
- **R_short (MTSW and MSSW in series, plus route)**: <ohm, same session and temperature>
- **R_force (MTSW and route alone)**: <(V_f - V_node) / I_f on the short with SN_EN on, ohm; needed only for 2-wire readings>
- **Calibration rungs**: <R_1, R_2, R_3 in ohm, same session and temperature>
- **Pass-gate and access-device correction**: <interval, source sim record, OPEN-T5 status>
- **I_prog_thr / I_unprog_hi / drift criterion**: <values and the record that set them>
- **Replicate count**: <n, equals the number of rows in the table below>
- **Counts**: <outcome=int, ... for every outcome that occurs>
- **CI method**: <e.g. Clopper-Pearson exact, two-sided, 95%>
- **Exposure**: <reads and exposure time per instance>
- **Notes**: <instance order, anomalies, exclusions>
- **Supersedes**: <earlier record id, or "(none -- first record for this measurement cell)">
- **Timestamp / author**: <ISO-8601 UTC, author>

## Per-instance outcomes

<!-- Outcomes: programmed, not_programmed, partial_conduction, excluded_preread_high, excluded_setup_error. -->
<!-- I_f: current at the force pad, with unit. V_node: bit-line voltage at the sense pad (programmed -->
<!-- readings), with unit, or "n/a" when the sense pad was left off. I_net: I_f minus the floor F1 of -->
<!-- the column at that sneak stage. R_total: V_node / I_f, or V_f / I_f when no sense reading, in ohm. -->
<!-- R_net: V_node / I_net with a sense reading (nothing subtracted); V_f / I_net minus R_force without one, -->
<!-- in ohm; never R_short. Reported as an interval when the correction is not small. -->
<!-- I_trip: comparator trip current from the I_ref sweep, with unit, or "not taken". -->

| site | measurement_cell | expected_state | V_f | I_f | V_node | floor | I_net | R_total | R_net | I_trip | outcome |
|---|---|---|---|---|---|---|---|---|---|---|---|
| <(r, c)> | <Gmin \| G2x> | <state> | <V> | <A> | <V \| n/a> | <F1, A> | <A> | <ohm> | <ohm \| interval> | <A \| not taken> | <outcome> |
