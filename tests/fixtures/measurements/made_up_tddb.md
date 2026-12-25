# Record tddb-example

<!-- MADE UP example for the format check. Not a measurement. -->

- **Record ID**: tddb-example
- **Quantity**: tddb
- **Claim**: spec/tddb-weibull-plan-proposed.md#2
- **Region**: I
- **Candidate**: 1
- **Capacitor geometry**: min
- **Access sizing**: min
- **Die**: made-up-die
- **stress_V**: 9.5
- **temp**: 25 C
- **Read threshold**: made up
- **N_max**: 1000
- **Replicate count**: 4
- **Counts**: exact=1, right=1, left_at_first_pulse=1, settling=1
- **Notes**: MADE UP
- **Supersedes**: (none -- first record)
- **Timestamp / author**: 2026-01-01T00:00:00Z, made up

## Per-cell outcomes

| row | col | region | candidate | geometry | sizing | stress_v | width_code | read_every_k | pulses_to_bd | censor | reads_n | temp | compliance | r_post |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 0 | 0 | I | 1 | min | min | 9.5 | 20 | 1 | 37 | exact | 37 | 25 C | design_fixed | n/a_onebit |
| 0 | 1 | I | 1 | min | min | 9.5 | 40 | 1 | 1000 | right | 1000 | 25 C | design_fixed | n/a_onebit |
| 0 | 2 | I | 1 | min | min | 9.5 | 20 | 1 | 1 | left_at_first_pulse | 1 | 25 C | design_fixed | n/a_onebit |
| 0 | 3 | I | 1 | min | min | 9.5 | 20 | 1 | 0 | settling | 0 | 25 C | design_fixed | n/a_onebit |
