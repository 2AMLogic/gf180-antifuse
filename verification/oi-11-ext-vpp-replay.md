# OI-11 pinned 9.60 V stress replay

Run `python3 scripts/replay_oi11_stress.py` from the repository root
with klayout-tools, ngspice 47 and the pinned PDK installed. One
`klt sim --backend local` deck-list request runs ten units serially,
with one OpenMP thread and a 120 s timeout per unit. The local backend
uses the model files from the PDK installation verified by the script.

- klayout-tools `0.9.2.dev111+g978f7464fae1`, ngspice 47
- PDK `gf180mcuD`, open_pdks `f6eeac7dad085ffcc829ccfd721f7b4ce39edcf7` verified from `SOURCES`
- Extracted analog SHA-256 `91e923aff4d9cbd0cbc23e3b8184d55eeb1d9959d653afe07abd271239bae872` from commit `d1ed1105a2837b90ccb2e48c238b02ca787f4c94`
- Archived [batch record](../sim/demo-pump-integration/records/pre-1nm-91e923af.json)
  SHA-256 `15374d550036545ab6a4b37d3a2d2b04bf54b6be5748353950a955afba8fc0c8`

- `ride` replays `ext_vpp9p6_ride_b1m_vbd9`.
- `vdd` replays `ext_vpp9p6_vdd_b1m_vbd9`.

Each row compares all signed leg terminal minima and maxima at
ngspice's recorded precision. Values are in volts.

| Case | Sentinel | Extrema compared | Different | Largest difference (V) |
|---|---|---:|---:|---:|
| ride | nominal | 180 | 0 | 0 |
| ride | low_line | 180 | 0 | 0 |
| ride | release | 180 | 0 | 0 |
| ride | high_cold | 180 | 0 | 0 |
| ride | high_hot | 180 | 0 | 0 |
| vdd | nominal | 180 | 0 | 0 |
| vdd | low_line | 180 | 0 | 0 |
| vdd | release | 180 | 0 | 0 |
| vdd | high_cold | 180 | 0 | 0 |
| vdd | high_hot | 180 | 0 | 0 |

Per-device peaks in OI-11, selected by magnitude across both cases
and all fingers. Each replay value uses the same case, corner and
measurement as its archived counterpart.

| Device | Terminal pair | Archive (V) | Replay (V) | Case / sentinel |
|---|---|---:|---:|---|
| XMSW (pfet_06v0, program switch) | gd | 10.6518 | 10.6518 | ride/high_cold |
| XMSW (pfet_06v0, program switch) | db | -10.0102 | -10.0102 | ride/high_cold |
| XMSW (pfet_06v0, program switch) | ds | -10.0102 | -10.0102 | ride/high_cold |
| XMLSP1 (pfet_06v0, shifter pull-up 1) | gd | -10.4468 | -10.4468 | ride/release |
| XMLSP1 (pfet_06v0, shifter pull-up 1) | db | -9.8498 | -9.8498 | vdd/low_line |
| XMLSP1 (pfet_06v0, shifter pull-up 1) | ds | -9.84979 | -9.84979 | vdd/low_line |
| XMLSP2 (pfet_06v0, shifter pull-up 2) | gd | 10.4526 | 10.4526 | ride/release |
| XMLSP2 (pfet_06v0, shifter pull-up 2) | db | -9.67396 | -9.67396 | ride/low_line |
| XMLSP2 (pfet_06v0, shifter pull-up 2) | ds | -9.67395 | -9.67395 | ride/low_line |
| XMLSN1 (nfet_06v0, shifter pull-down 1) | gd | -10.4352 | -10.4352 | ride/release |
| XMLSN1 (nfet_06v0, shifter pull-down 1) | db | 10.3978 | 10.3978 | ride/release |
| XMLSN1 (nfet_06v0, shifter pull-down 1) | ds | 10.3977 | 10.3977 | ride/release |
| XMLSN2 (nfet_06v0, shifter pull-down 2) | gd | -10.0373 | -10.0373 | ride/low_line |
| XMLSN2 (nfet_06v0, shifter pull-down 2) | db | 10.0087 | 10.0087 | ride/low_line |
| XMLSN2 (nfet_06v0, shifter pull-down 2) | ds | 10.0086 | 10.0086 | ride/low_line |
| read_leg XMSW (nfet_06v0, read switch) | gs | -10.4367 | -10.4367 | vdd/release |
| read_leg XMSW (nfet_06v0, read switch) | gb | 3.76501 | 3.76501 | ride/high_hot |
| read_leg XMSW (nfet_06v0, read switch) | sb | 10.4354 | 10.4354 | vdd/release |
| read_leg XMSW (nfet_06v0, read switch) | ds | -9.17962 | -9.17962 | vdd/release |
| read_leg XMCL (nfet_03v3, read clamp) | db | 4.02673 | 4.02673 | ride/high_hot |
| read_leg XMCL (nfet_03v3, read clamp) | ds | 1.74673 | 1.74673 | ride/high_hot |

Peak forward junction biases. The forward polarity is positive
terminal-to-bulk voltage for PFETs and negative for NFETs.

| Device | Terminal pair | Archive (V) | Replay (V) | Case / sentinel |
|---|---|---:|---:|---|
| XMSW (pfet_06v0, program switch) | db | +0.131386 | +0.131386 | vdd/high_cold |
| XMSW (pfet_06v0, program switch) | sb | +0.000212449 | +0.000212449 | vdd/high_cold |
| XMLSP1 (pfet_06v0, shifter pull-up 1) | db | +0.791784 | +0.791784 | ride/release |
| XMLSP1 (pfet_06v0, shifter pull-up 1) | sb | +0.00100417 | +0.00100417 | ride/high_cold |
| XMLSP2 (pfet_06v0, shifter pull-up 2) | db | +0.408345 | +0.408345 | ride/low_line |
| XMLSP2 (pfet_06v0, shifter pull-up 2) | sb | +0.000212193 | +0.000212193 | vdd/high_cold |
| XMLSN1 (nfet_06v0, shifter pull-down 1) | db | -0.247106 | -0.247106 | vdd/low_line |
| XMLSN1 (nfet_06v0, shifter pull-down 1) | sb | -0.00130317 | -0.00130317 | vdd/high_cold |
| XMLSN2 (nfet_06v0, shifter pull-down 2) | db | -0.0730768 | -0.0730768 | ride/low_line |
| XMLSN2 (nfet_06v0, shifter pull-down 2) | sb | -0.000394182 | -0.000394182 | vdd/high_hot |
| read_leg XMSW (nfet_06v0, read switch) | sb | -0.177569 | -0.177569 | ride/high_cold |

Selected access-device maxima at `ride/high_cold` at the recorded precision.

| Measurement | Terminal pair | Archive (V) | Replay (V) |
|---|---|---:|---:|
| `sel_mx_gb` | WL-to-bulk | 13.2316 | 13.2316 |
| `sel_mx_wb` | WL-to-BL | 7.23235 | 7.23235 |
| `sel_mx_wc` | WL-to-CN | 8.97469 | 8.97469 |
