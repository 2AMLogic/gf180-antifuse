# Decision Record: Digital LVS well-pin declaration narrowed to VDD/VSS

**Status**: Ratified by operator ruling 2026-11-30 (option a, PR #484). Narrows
a declaration in the digital LVS request; it relaxes no design requirement and
no ratified spec value.
**Scope**: `options.power_connectivity.expected_nets` in
`rtl/pnr/antifuse_digital_top.lvs.json`.

## Decision

The request declares `VDD` and `VSS` only. The earlier four-pin declaration
(`VNW` -> `VDD`, `VPW` -> `VSS` as well) is withdrawn for now.

## Why

- Abstract-cell extraction (`klt extract --abstract-cells`) discards well
  geometry, so no instance carries a `VNW` / `VPW` pin in the layout netlist.
  `klt lvs` therefore cannot check those two expectations; they were reported
  under `unchecked_expected_pins` and never ran. Declaring them claimed a
  check that did not happen.
- Physical well ties (n-well to VDD, substrate to VSS) are evidenced by the
  well-tie ERC from #537 (`layout/erc/digital_erc_report.json`), which is
  bound to the same routed GDS.
- The LVS tool gap is tracked upstream in klayout-tools#8319. The four-pin
  declaration returns under #631 once LVS can check it.

## Not changed

Routed netlist, GDS, DRC and ERC evidence, and every ratified supply-domain
row in `spec/supply-domains-decision.md`.
