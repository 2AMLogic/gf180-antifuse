# Record <record-id>

<!-- Format of spec/run3-bench-plan.md section 14 (PROPOSED). Checking it ratifies nothing. -->
<!-- Copy to measurements/records/<record-id>.md and fill every field. -->
<!-- One record = ONE demo measurement cell (Gmin or G2x) at one stress setting. -->
<!-- Never edit a committed record; supersede it with a new one. -->

- **Record ID**: <record-id>
- **Quantity**: time_to_breakdown
- **Claim**: spec/run3-bench-plan.md#14
- **Die**: <die identifier>
- **Measurement cell**: <Gmin | G2x>
- **VPP**: <pad set point as measured at the pad, one value in V>
- **VPP source settings**: <section 12 V1 to V4 as set>
- **temp**: <measured, one value with unit>
- **f_clk**: <measured or from its source, with unit>
- **ttb_end_on_detect**: <0 | 1>
- **width_code**: <PULSE_WIDTH_H:PULSE_WIDTH as one decimal integer, 1..65535>
- **detect_source**: <detector, threshold and #783 qualification record for this corner and clock, or what is pending>
- **Detector qualification**: <unqualified | qualified: citation>
- **Sampling qualification**: <unqualified | qualified: citation>
- **stress_onset**: <cell-stress reference and offset from the PROG_EN rise, or unknown>
- **Pulse count**: <number of rows below>
- **Instance count**: <number of distinct sites below>
- **Counts**: <censor=int, ... for every censor value that occurs>
- **Excluded from fits**: <number of rows with t_bd unavailable>
- **Notes**: <controls, anomalies, exclusions>
- **Supersedes**: <earlier record id, or "(none -- first record)">
- **Timestamp / author**: <ISO-8601 UTC, author>

## Per-pulse rows

<!-- One row per attempted pulse per instance; never drop one. No "|" inside a cell. -->
<!-- row, col: demo site 0..2. pulse: 1, 2, ... per site. cell, vpp, width_code: repeat the header. -->
<!-- pulse_status: completed | reset | abort. capture_status: ok | incomplete | detector_fault. -->
<!-- spi_raw: the raw SPI bytes. ttb_status: 0x07 byte as read, or n/a. ttb_time: decimal count, or n/a. -->
<!-- pre_pulse_det + pre_pulse_intact + pre_pulse_evidence: the two parts of section 14 pre_pulse_valid. -->
<!--   pre_pulse_det: settled_low | high | unknown (settled_low needs a cited observation; SPI alone is unknown). -->
<!--   pre_pulse_intact: intact | unverified_intact. -->
<!-- censor: exact | first_cycle | ambiguous_first | right, or no_class for a reset, incomplete capture or fault. -->
<!-- detector_bin: C and T = 1/f_clk (sampled bin, or last eligible edge). -->
<!-- t_bd: unavailable | [lo, hi] unit | >= x unit. t_bd_basis: none | single_pulse | multi_pulse:a-b. -->
<!-- t_bd_evidence: origin, intact basis and delay/sampling bounds; for multi_pulse: -->
<!--   "intact=<last qualified intact observation>; rupture=<first qualified evidence>" plus time reference. -->
<!-- exclusion_reason: none when t_bd is reported, else why it is unavailable. -->
<!-- delivered_cycles: count or indeterminate. delivered_source: derived | prog_en_trace | none. -->
<!-- rdata_bit: 0 | 1 | unsampled. other_reads: reads on this site outside rdata_bit since the previous row -->
<!--   (for example a pre-stress read on pulse 1). reads_n: cumulative reads actually made on the site. -->
<!-- r_post: independent measurement, or n/a_onebit. Bias histories: section 12, or unknown. -->

| row | col | pulse | cell | vpp | width_code | pulse_status | capture_status | spi_raw | ttb_status | ttb_time | pre_pulse_det | pre_pulse_intact | pre_pulse_evidence | censor | detector_bin | t_bd | t_bd_basis | t_bd_evidence | exclusion_reason | delivered_cycles | delivered_source | read_every_k | rdata_bit | other_reads | reads_n | r_post | row_bias_history | column_bias_history |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| <row> | <col> | <pulse> | <cell> | <vpp> | <width_code> | <pulse_status> | <capture_status> | <spi_raw> | <ttb_status> | <ttb_time> | <pre_pulse_det> | <pre_pulse_intact> | <pre_pulse_evidence> | <censor> | <detector_bin> | <t_bd> | <t_bd_basis> | <t_bd_evidence> | <exclusion_reason> | <delivered_cycles> | <delivered_source> | <read_every_k> | <rdata_bit> | <other_reads> | <reads_n> | <r_post> | <row_bias_history> | <column_bias_history> |
