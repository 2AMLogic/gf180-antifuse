# Decision record for digital LVS supply and well pins

The digital LVS request declares the following connections on the routed block.
The physical net names `VDD` and `VSS` correspond to the logic supply and
return in [the supply-domain decision](supply-domains-decision.md).

| Standard-cell pin | Routed net | How klt checks it |
| --- | --- | --- |
| VDD | VDD | Supply pin on the abstracted cell instance |
| VSS | VSS | Ground pin on the abstracted cell instance |
| VNW | VDD | N-well conductor connected to the instance |
| VPW | VSS | NMOS bulk nets from flat extraction of the same GDS |

The 2026-11-30 operator ruling (#484) limited the declaration to the two
supply pins until LVS could check the wells. Issue #631 restores the well
pins using klt v0.10.0 and the GF180 standard-cell LEF.
`rtl/pnr/run_lvs.sh --fault-controls` tests the declaration by moving each
well tap to the opposite rail on a temporary copy of the routed GDS. The
well-tie ERC from #537 remains independent physical evidence.
