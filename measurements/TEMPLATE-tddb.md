# Record <record-id>

<!-- Format of spec/tddb-weibull-plan-proposed.md section 2 (PROPOSED). Checking it ratifies nothing. -->
<!-- Copy to measurements/records/<record-id>.md and fill every field. -->
<!-- One record = one candidate, one sub-combination (geometry x sizing), one stress voltage. -->
<!-- Never edit a committed record; supersede it with a new one. -->

- **Record ID**: <record-id>
- **Quantity**: tddb
- **Claim**: spec/tddb-weibull-plan-proposed.md#2
- **Region**: <I | II | III>
- **Candidate**: <1 | 2 | 3, must match the region>
- **Capacitor geometry**: <min | 2x>
- **Access sizing**: <min | 2x>
- **Die**: <die identifier>
- **stress_V**: <one VPP level, number in volts without unit>
- **temp**: <measured, one value with unit>
- **Read threshold**: <comparator threshold used for read-1>
- **N_max**: <pulse limit of the run>
- **Replicate count**: <number of rows below>
- **Counts**: <censor=int, ... for every censor value that occurs>
- **Notes**: <read bias, anomalies>
- **Supersedes**: <earlier record id, or "(none -- first record)">
- **Timestamp / author**: <ISO-8601 UTC, author>

## Per-cell outcomes

<!-- One row per cell; never drop one. region .. sizing, stress_v and temp repeat the header. -->
<!-- censor: exact | right | left_at_first_pulse | settling. A right row carries N_max in pulses_to_bd. -->
<!-- compliance: the on-die limit as a value, or design_fixed. r_post: n/a_onebit in the array. -->

| row | col | region | candidate | geometry | sizing | stress_v | width_code | read_every_k | pulses_to_bd | censor | reads_n | temp | compliance | r_post |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| <row> | <col> | <region> | <candidate> | <geometry> | <sizing> | <stress_v> | <width_code> | <read_every_k> | <pulses_to_bd> | <censor> | <reads_n> | <temp> | <compliance> | <r_post> |
