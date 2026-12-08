v {xschem version=3.4.7 file_version=1.2

* gf180-antifuse: netlist driver for the program-leg / read-leg library.
*
* Same purpose as cell_library.sch (see its header): xschem emits parameter
* defaults on a .subckt line only when the block is netlisted as a
* sub-schematic, so this driver instantiates one of each block and, with
* split_files on (design/xschemrc), writes one parameterized netlist per
* block - leg_interlock.spice, program_leg.spice, read_leg.spice, the
* bit-line test path of issue #781 (test_path.spice) and the breakdown-detect
* front end of issue #815 (bd_detect.spice). This driver's own top-level
* netlist is discarded.
*
* Regenerate with design/regen-netlists.sh; verify with --check.
}
G {}
K {}
V {}
S {}
E {}
C {leg_interlock.sym} 220 -300 0 0 {name=X1}
C {program_leg.sym} 480 -300 0 0 {name=X2}
C {read_leg.sym} 740 -300 0 0 {name=X3}
C {test_path.sym} 1000 -300 0 0 {name=X4}
C {bd_detect.sym} 1280 -300 0 0 {name=X5}
T {Netlist driver - not a circuit. See the header comment in this file.} 160 -420 0 0 0.5 0.5 {}
