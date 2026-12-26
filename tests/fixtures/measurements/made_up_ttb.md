# Record ttb-example

<!-- MADE UP example for the format check. Not a measurement. -->

- **Record ID**: ttb-example
- **Quantity**: time_to_breakdown
- **Claim**: spec/run3-bench-plan.md#14
- **Die**: made-up-die
- **Measurement cell**: Gmin
- **VPP**: 9.6 V
- **VPP source settings**: made up
- **temp**: 25 C
- **f_clk**: 20 MHz
- **ttb_end_on_detect**: 1
- **width_code**: 40
- **detect_source**: made-up detector
- **Detector qualification**: qualified: made-up-qualification
- **Sampling qualification**: qualified: made-up-sampling
- **stress_onset**: made up
- **Pulse count**: 5
- **Instance count**: 4
- **Counts**: right=1, exact=1, first_cycle=1, ambiguous_first=1, no_class=1
- **Excluded from fits**: 3
- **Notes**: MADE UP
- **Supersedes**: (none -- first record)
- **Timestamp / author**: 2026-01-01T00:00:00Z, made up

## Per-pulse rows

| row | col | pulse | cell | vpp | width_code | pulse_status | capture_status | spi_raw | ttb_status | ttb_time | pre_pulse_det | pre_pulse_intact | pre_pulse_evidence | censor | detector_bin | t_bd | t_bd_basis | t_bd_evidence | exclusion_reason | delivered_cycles | delivered_source | read_every_k | rdata_bit | other_reads | reads_n | r_post | row_bias_history | column_bias_history |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 0 | 0 | 1 | Gmin | 9.6 V | 40 | completed | ok | made-up-bytes | 0x02 | 40 | settled_low | unverified_intact | made-up-trace | right | C*T | unavailable | none | none | made-up reason | 40 | derived | 2 | unsampled | 1 | 1 | n/a_onebit | unknown | unknown |
| 0 | 0 | 2 | Gmin | 9.6 V | 40 | completed | ok | made-up-bytes | 0x01 | 10 | settled_low | unverified_intact | made-up-trace | exact | C*T | [0.5, 2.6] us | multi_pulse:1-2 | intact=made-up-read; rupture=made-up-trace | none | 13 | derived | 2 | 1 | 0 | 2 | n/a_onebit | unknown | unknown |
| 1 | 1 | 1 | Gmin | 9.6 V | 40 | completed | ok | made-up-bytes | 0x05 | 0 | settled_low | intact | made-up-trace | first_cycle | C*T | [0, 50] ns | single_pulse | made-up-origin-and-bounds | none | 3 | derived | 1 | 1 | 0 | 1 | n/a_onebit | unknown | unknown |
| 2 | 2 | 1 | Gmin | 9.6 V | 40 | completed | ok | made-up-bytes | 0x05 | 0 | unknown | intact | spi_only | ambiguous_first | C*T | unavailable | none | none | made-up reason | 3 | derived | 1 | 1 | 0 | 1 | n/a_onebit | unknown | unknown |
| 0 | 2 | 1 | Gmin | 9.6 V | 40 | reset | ok | made-up-bytes | 0x00 | 0 | settled_low | intact | made-up-trace | no_class | C*T | unavailable | none | none | made-up reason | indeterminate | none | 1 | unsampled | 0 | 0 | n/a_onebit | unknown | unknown |
