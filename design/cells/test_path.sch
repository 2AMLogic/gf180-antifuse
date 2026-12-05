v {xschem version=3.4.7 file_version=1.2

* gf180-antifuse: BIT-LINE TEST PATH for direct resistance measurement (issue #781).
*
*   BLG_I --MTSW--> BTF         force switch: BLG_I to the low-leakage test pad
*   BLG_I --MNSW--> BTS         sense switch: BLG_I to the node-voltage pad
*   BTF  --MPSW--> BTP          selectable normally-protected analog pad
*   BLG_I --MSSW--> VSS         calibration short (no resistor)
*   BLG_I --M?SW--> CALn --R?--> VSS   calibration resistors, like a cell
*
* Each switch gate is EN & ~PROG_EN (inverter + NOR), so a program pulse turns
* every test-path switch OFF on-die whatever the bench holds on the enables.
* READ_EN is NOT in the gate: the comparator read and the direct measurement
* are never taken together; that is a bench rule (spec/run3-test-path-decision.md).
* Switches: nfet_06v0, the read leg's isolation-switch family, 6 V tier.
}
G {}
K {}
V {}
S {}
E {}
C {devices/ipin.sym} -100 -560 0 0 {name=p1 lab=PROG_EN}
C {devices/ipin.sym} -100 -520 0 0 {name=p2 lab=TS_EN}
C {devices/ipin.sym} -100 -480 0 0 {name=p3 lab=SN_EN}
C {devices/ipin.sym} -100 -440 0 0 {name=p4 lab=PT_EN}
C {devices/ipin.sym} -100 -400 0 0 {name=p5 lab=CS_EN}
C {devices/ipin.sym} -100 -360 0 0 {name=p6 lab=C1_EN}
C {devices/ipin.sym} -100 -320 0 0 {name=p7 lab=C2_EN}
C {devices/ipin.sym} -100 -280 0 0 {name=p8 lab=C3_EN}
C {devices/iopin.sym} -100 -240 0 0 {name=p9 lab=VDD}
C {devices/iopin.sym} -100 -200 0 0 {name=p10 lab=VSS}
C {devices/iopin.sym} 2400 -560 0 0 {name=p11 lab=BLG_I}
C {devices/iopin.sym} 2400 -520 0 0 {name=p12 lab=BTF}
C {devices/iopin.sym} 2400 -480 0 0 {name=p13 lab=BTP}
C {devices/iopin.sym} 2400 -440 0 0 {name=p14 lab=BTS}
T {TEST PATH: every gate = EN & ~PROG_EN (inverter + NOR2); switches nfet_06v0 on the bit line} -100 -660 0 0 0.3 0.3 {}
C {symbols/nfet_03v3.sym} 200 70 0 0 {name=MNTI
L=lg
W=wn
nf=1
m=1
ad="'int((nf+1)/2) * wn/nf * 0.18u'"
pd="'2*int((nf+1)/2) * (wn/nf + 0.18u)'"
as="'int((nf+2)/2) * wn/nf * 0.18u'"
ps="'2*int((nf+2)/2) * (wn/nf + 0.18u)'"
nrd="'0.18u / wn'" nrs="'0.18u / wn'"
sa=0 sb=0 sd=0
model=nfet_03v3
spiceprefix=X}
C {devices/lab_pin.sym} 220 40 0 1 {name=l15 sig_type=std_logic lab=ETB}
C {devices/lab_pin.sym} 180 70 0 0 {name=l16 sig_type=std_logic lab=TS_EN}
C {devices/lab_pin.sym} 220 100 0 1 {name=l17 sig_type=std_logic lab=VSS}
C {devices/lab_pin.sym} 220 70 0 1 {name=l18 sig_type=std_logic lab=VSS}
C {symbols/pfet_03v3.sym} 200 -70 0 0 {name=MPTI
L=lg
W=wp
nf=1
m=1
ad="'int((nf+1)/2) * wp/nf * 0.18u'"
pd="'2*int((nf+1)/2) * (wp/nf + 0.18u)'"
as="'int((nf+2)/2) * wp/nf * 0.18u'"
ps="'2*int((nf+2)/2) * (wp/nf + 0.18u)'"
nrd="'0.18u / wp'" nrs="'0.18u / wp'"
sa=0 sb=0 sd=0
model=pfet_03v3
spiceprefix=X}
C {devices/lab_pin.sym} 220 -40 0 1 {name=l19 sig_type=std_logic lab=ETB}
C {devices/lab_pin.sym} 180 -70 0 0 {name=l20 sig_type=std_logic lab=TS_EN}
C {devices/lab_pin.sym} 220 -100 0 1 {name=l21 sig_type=std_logic lab=VDD}
C {devices/lab_pin.sym} 220 -70 0 1 {name=l22 sig_type=std_logic lab=VDD}
C {symbols/pfet_03v3.sym} 320 -100 0 0 {name=MPT1
L=lg
W=wp
nf=1
m=1
ad="'int((nf+1)/2) * wp/nf * 0.18u'"
pd="'2*int((nf+1)/2) * (wp/nf + 0.18u)'"
as="'int((nf+2)/2) * wp/nf * 0.18u'"
ps="'2*int((nf+2)/2) * (wp/nf + 0.18u)'"
nrd="'0.18u / wp'" nrs="'0.18u / wp'"
sa=0 sb=0 sd=0
model=pfet_03v3
spiceprefix=X}
C {devices/lab_pin.sym} 340 -70 0 1 {name=l23 sig_type=std_logic lab=G_T}
C {devices/lab_pin.sym} 300 -100 0 0 {name=l24 sig_type=std_logic lab=PROG_EN}
C {devices/lab_pin.sym} 340 -130 0 1 {name=l25 sig_type=std_logic lab=PT_MID}
C {devices/lab_pin.sym} 340 -100 0 1 {name=l26 sig_type=std_logic lab=VDD}
C {symbols/pfet_03v3.sym} 320 0 0 0 {name=MPT2
L=lg
W=wp
nf=1
m=1
ad="'int((nf+1)/2) * wp/nf * 0.18u'"
pd="'2*int((nf+1)/2) * (wp/nf + 0.18u)'"
as="'int((nf+2)/2) * wp/nf * 0.18u'"
ps="'2*int((nf+2)/2) * (wp/nf + 0.18u)'"
nrd="'0.18u / wp'" nrs="'0.18u / wp'"
sa=0 sb=0 sd=0
model=pfet_03v3
spiceprefix=X}
C {devices/lab_pin.sym} 340 30 0 1 {name=l27 sig_type=std_logic lab=PT_MID}
C {devices/lab_pin.sym} 300 0 0 0 {name=l28 sig_type=std_logic lab=ETB}
C {devices/lab_pin.sym} 340 -30 0 1 {name=l29 sig_type=std_logic lab=VDD}
C {devices/lab_pin.sym} 340 0 0 1 {name=l30 sig_type=std_logic lab=VDD}
C {symbols/nfet_03v3.sym} 440 70 0 0 {name=MNT1
L=lg
W=wn
nf=1
m=1
ad="'int((nf+1)/2) * wn/nf * 0.18u'"
pd="'2*int((nf+1)/2) * (wn/nf + 0.18u)'"
as="'int((nf+2)/2) * wn/nf * 0.18u'"
ps="'2*int((nf+2)/2) * (wn/nf + 0.18u)'"
nrd="'0.18u / wn'" nrs="'0.18u / wn'"
sa=0 sb=0 sd=0
model=nfet_03v3
spiceprefix=X}
C {devices/lab_pin.sym} 460 40 0 1 {name=l31 sig_type=std_logic lab=G_T}
C {devices/lab_pin.sym} 420 70 0 0 {name=l32 sig_type=std_logic lab=PROG_EN}
C {devices/lab_pin.sym} 460 100 0 1 {name=l33 sig_type=std_logic lab=VSS}
C {devices/lab_pin.sym} 460 70 0 1 {name=l34 sig_type=std_logic lab=VSS}
C {symbols/nfet_03v3.sym} 560 70 0 0 {name=MNT2
L=lg
W=wn
nf=1
m=1
ad="'int((nf+1)/2) * wn/nf * 0.18u'"
pd="'2*int((nf+1)/2) * (wn/nf + 0.18u)'"
as="'int((nf+2)/2) * wn/nf * 0.18u'"
ps="'2*int((nf+2)/2) * (wn/nf + 0.18u)'"
nrd="'0.18u / wn'" nrs="'0.18u / wn'"
sa=0 sb=0 sd=0
model=nfet_03v3
spiceprefix=X}
C {devices/lab_pin.sym} 580 40 0 1 {name=l35 sig_type=std_logic lab=G_T}
C {devices/lab_pin.sym} 540 70 0 0 {name=l36 sig_type=std_logic lab=ETB}
C {devices/lab_pin.sym} 580 100 0 1 {name=l37 sig_type=std_logic lab=VSS}
C {devices/lab_pin.sym} 580 70 0 1 {name=l38 sig_type=std_logic lab=VSS}
C {symbols/nfet_03v3.sym} 760 70 0 0 {name=MNNI
L=lg
W=wn
nf=1
m=1
ad="'int((nf+1)/2) * wn/nf * 0.18u'"
pd="'2*int((nf+1)/2) * (wn/nf + 0.18u)'"
as="'int((nf+2)/2) * wn/nf * 0.18u'"
ps="'2*int((nf+2)/2) * (wn/nf + 0.18u)'"
nrd="'0.18u / wn'" nrs="'0.18u / wn'"
sa=0 sb=0 sd=0
model=nfet_03v3
spiceprefix=X}
C {devices/lab_pin.sym} 780 40 0 1 {name=l39 sig_type=std_logic lab=ENB}
C {devices/lab_pin.sym} 740 70 0 0 {name=l40 sig_type=std_logic lab=SN_EN}
C {devices/lab_pin.sym} 780 100 0 1 {name=l41 sig_type=std_logic lab=VSS}
C {devices/lab_pin.sym} 780 70 0 1 {name=l42 sig_type=std_logic lab=VSS}
C {symbols/pfet_03v3.sym} 760 -70 0 0 {name=MPNI
L=lg
W=wp
nf=1
m=1
ad="'int((nf+1)/2) * wp/nf * 0.18u'"
pd="'2*int((nf+1)/2) * (wp/nf + 0.18u)'"
as="'int((nf+2)/2) * wp/nf * 0.18u'"
ps="'2*int((nf+2)/2) * (wp/nf + 0.18u)'"
nrd="'0.18u / wp'" nrs="'0.18u / wp'"
sa=0 sb=0 sd=0
model=pfet_03v3
spiceprefix=X}
C {devices/lab_pin.sym} 780 -40 0 1 {name=l43 sig_type=std_logic lab=ENB}
C {devices/lab_pin.sym} 740 -70 0 0 {name=l44 sig_type=std_logic lab=SN_EN}
C {devices/lab_pin.sym} 780 -100 0 1 {name=l45 sig_type=std_logic lab=VDD}
C {devices/lab_pin.sym} 780 -70 0 1 {name=l46 sig_type=std_logic lab=VDD}
C {symbols/pfet_03v3.sym} 880 -100 0 0 {name=MPN1
L=lg
W=wp
nf=1
m=1
ad="'int((nf+1)/2) * wp/nf * 0.18u'"
pd="'2*int((nf+1)/2) * (wp/nf + 0.18u)'"
as="'int((nf+2)/2) * wp/nf * 0.18u'"
ps="'2*int((nf+2)/2) * (wp/nf + 0.18u)'"
nrd="'0.18u / wp'" nrs="'0.18u / wp'"
sa=0 sb=0 sd=0
model=pfet_03v3
spiceprefix=X}
C {devices/lab_pin.sym} 900 -70 0 1 {name=l47 sig_type=std_logic lab=G_N}
C {devices/lab_pin.sym} 860 -100 0 0 {name=l48 sig_type=std_logic lab=PROG_EN}
C {devices/lab_pin.sym} 900 -130 0 1 {name=l49 sig_type=std_logic lab=PN_MID}
C {devices/lab_pin.sym} 900 -100 0 1 {name=l50 sig_type=std_logic lab=VDD}
C {symbols/pfet_03v3.sym} 880 0 0 0 {name=MPN2
L=lg
W=wp
nf=1
m=1
ad="'int((nf+1)/2) * wp/nf * 0.18u'"
pd="'2*int((nf+1)/2) * (wp/nf + 0.18u)'"
as="'int((nf+2)/2) * wp/nf * 0.18u'"
ps="'2*int((nf+2)/2) * (wp/nf + 0.18u)'"
nrd="'0.18u / wp'" nrs="'0.18u / wp'"
sa=0 sb=0 sd=0
model=pfet_03v3
spiceprefix=X}
C {devices/lab_pin.sym} 900 30 0 1 {name=l51 sig_type=std_logic lab=PN_MID}
C {devices/lab_pin.sym} 860 0 0 0 {name=l52 sig_type=std_logic lab=ENB}
C {devices/lab_pin.sym} 900 -30 0 1 {name=l53 sig_type=std_logic lab=VDD}
C {devices/lab_pin.sym} 900 0 0 1 {name=l54 sig_type=std_logic lab=VDD}
C {symbols/nfet_03v3.sym} 1000 70 0 0 {name=MNN1
L=lg
W=wn
nf=1
m=1
ad="'int((nf+1)/2) * wn/nf * 0.18u'"
pd="'2*int((nf+1)/2) * (wn/nf + 0.18u)'"
as="'int((nf+2)/2) * wn/nf * 0.18u'"
ps="'2*int((nf+2)/2) * (wn/nf + 0.18u)'"
nrd="'0.18u / wn'" nrs="'0.18u / wn'"
sa=0 sb=0 sd=0
model=nfet_03v3
spiceprefix=X}
C {devices/lab_pin.sym} 1020 40 0 1 {name=l55 sig_type=std_logic lab=G_N}
C {devices/lab_pin.sym} 980 70 0 0 {name=l56 sig_type=std_logic lab=PROG_EN}
C {devices/lab_pin.sym} 1020 100 0 1 {name=l57 sig_type=std_logic lab=VSS}
C {devices/lab_pin.sym} 1020 70 0 1 {name=l58 sig_type=std_logic lab=VSS}
C {symbols/nfet_03v3.sym} 1120 70 0 0 {name=MNN2
L=lg
W=wn
nf=1
m=1
ad="'int((nf+1)/2) * wn/nf * 0.18u'"
pd="'2*int((nf+1)/2) * (wn/nf + 0.18u)'"
as="'int((nf+2)/2) * wn/nf * 0.18u'"
ps="'2*int((nf+2)/2) * (wn/nf + 0.18u)'"
nrd="'0.18u / wn'" nrs="'0.18u / wn'"
sa=0 sb=0 sd=0
model=nfet_03v3
spiceprefix=X}
C {devices/lab_pin.sym} 1140 40 0 1 {name=l59 sig_type=std_logic lab=G_N}
C {devices/lab_pin.sym} 1100 70 0 0 {name=l60 sig_type=std_logic lab=ENB}
C {devices/lab_pin.sym} 1140 100 0 1 {name=l61 sig_type=std_logic lab=VSS}
C {devices/lab_pin.sym} 1140 70 0 1 {name=l62 sig_type=std_logic lab=VSS}
C {symbols/nfet_03v3.sym} 1320 70 0 0 {name=MNPI
L=lg
W=wn
nf=1
m=1
ad="'int((nf+1)/2) * wn/nf * 0.18u'"
pd="'2*int((nf+1)/2) * (wn/nf + 0.18u)'"
as="'int((nf+2)/2) * wn/nf * 0.18u'"
ps="'2*int((nf+2)/2) * (wn/nf + 0.18u)'"
nrd="'0.18u / wn'" nrs="'0.18u / wn'"
sa=0 sb=0 sd=0
model=nfet_03v3
spiceprefix=X}
C {devices/lab_pin.sym} 1340 40 0 1 {name=l63 sig_type=std_logic lab=EPB}
C {devices/lab_pin.sym} 1300 70 0 0 {name=l64 sig_type=std_logic lab=PT_EN}
C {devices/lab_pin.sym} 1340 100 0 1 {name=l65 sig_type=std_logic lab=VSS}
C {devices/lab_pin.sym} 1340 70 0 1 {name=l66 sig_type=std_logic lab=VSS}
C {symbols/pfet_03v3.sym} 1320 -70 0 0 {name=MPPI
L=lg
W=wp
nf=1
m=1
ad="'int((nf+1)/2) * wp/nf * 0.18u'"
pd="'2*int((nf+1)/2) * (wp/nf + 0.18u)'"
as="'int((nf+2)/2) * wp/nf * 0.18u'"
ps="'2*int((nf+2)/2) * (wp/nf + 0.18u)'"
nrd="'0.18u / wp'" nrs="'0.18u / wp'"
sa=0 sb=0 sd=0
model=pfet_03v3
spiceprefix=X}
C {devices/lab_pin.sym} 1340 -40 0 1 {name=l67 sig_type=std_logic lab=EPB}
C {devices/lab_pin.sym} 1300 -70 0 0 {name=l68 sig_type=std_logic lab=PT_EN}
C {devices/lab_pin.sym} 1340 -100 0 1 {name=l69 sig_type=std_logic lab=VDD}
C {devices/lab_pin.sym} 1340 -70 0 1 {name=l70 sig_type=std_logic lab=VDD}
C {symbols/pfet_03v3.sym} 1440 -100 0 0 {name=MPP1
L=lg
W=wp
nf=1
m=1
ad="'int((nf+1)/2) * wp/nf * 0.18u'"
pd="'2*int((nf+1)/2) * (wp/nf + 0.18u)'"
as="'int((nf+2)/2) * wp/nf * 0.18u'"
ps="'2*int((nf+2)/2) * (wp/nf + 0.18u)'"
nrd="'0.18u / wp'" nrs="'0.18u / wp'"
sa=0 sb=0 sd=0
model=pfet_03v3
spiceprefix=X}
C {devices/lab_pin.sym} 1460 -70 0 1 {name=l71 sig_type=std_logic lab=G_P}
C {devices/lab_pin.sym} 1420 -100 0 0 {name=l72 sig_type=std_logic lab=PROG_EN}
C {devices/lab_pin.sym} 1460 -130 0 1 {name=l73 sig_type=std_logic lab=PP_MID}
C {devices/lab_pin.sym} 1460 -100 0 1 {name=l74 sig_type=std_logic lab=VDD}
C {symbols/pfet_03v3.sym} 1440 0 0 0 {name=MPP2
L=lg
W=wp
nf=1
m=1
ad="'int((nf+1)/2) * wp/nf * 0.18u'"
pd="'2*int((nf+1)/2) * (wp/nf + 0.18u)'"
as="'int((nf+2)/2) * wp/nf * 0.18u'"
ps="'2*int((nf+2)/2) * (wp/nf + 0.18u)'"
nrd="'0.18u / wp'" nrs="'0.18u / wp'"
sa=0 sb=0 sd=0
model=pfet_03v3
spiceprefix=X}
C {devices/lab_pin.sym} 1460 30 0 1 {name=l75 sig_type=std_logic lab=PP_MID}
C {devices/lab_pin.sym} 1420 0 0 0 {name=l76 sig_type=std_logic lab=EPB}
C {devices/lab_pin.sym} 1460 -30 0 1 {name=l77 sig_type=std_logic lab=VDD}
C {devices/lab_pin.sym} 1460 0 0 1 {name=l78 sig_type=std_logic lab=VDD}
C {symbols/nfet_03v3.sym} 1560 70 0 0 {name=MNP1
L=lg
W=wn
nf=1
m=1
ad="'int((nf+1)/2) * wn/nf * 0.18u'"
pd="'2*int((nf+1)/2) * (wn/nf + 0.18u)'"
as="'int((nf+2)/2) * wn/nf * 0.18u'"
ps="'2*int((nf+2)/2) * (wn/nf + 0.18u)'"
nrd="'0.18u / wn'" nrs="'0.18u / wn'"
sa=0 sb=0 sd=0
model=nfet_03v3
spiceprefix=X}
C {devices/lab_pin.sym} 1580 40 0 1 {name=l79 sig_type=std_logic lab=G_P}
C {devices/lab_pin.sym} 1540 70 0 0 {name=l80 sig_type=std_logic lab=PROG_EN}
C {devices/lab_pin.sym} 1580 100 0 1 {name=l81 sig_type=std_logic lab=VSS}
C {devices/lab_pin.sym} 1580 70 0 1 {name=l82 sig_type=std_logic lab=VSS}
C {symbols/nfet_03v3.sym} 1680 70 0 0 {name=MNP2
L=lg
W=wn
nf=1
m=1
ad="'int((nf+1)/2) * wn/nf * 0.18u'"
pd="'2*int((nf+1)/2) * (wn/nf + 0.18u)'"
as="'int((nf+2)/2) * wn/nf * 0.18u'"
ps="'2*int((nf+2)/2) * (wn/nf + 0.18u)'"
nrd="'0.18u / wn'" nrs="'0.18u / wn'"
sa=0 sb=0 sd=0
model=nfet_03v3
spiceprefix=X}
C {devices/lab_pin.sym} 1700 40 0 1 {name=l83 sig_type=std_logic lab=G_P}
C {devices/lab_pin.sym} 1660 70 0 0 {name=l84 sig_type=std_logic lab=EPB}
C {devices/lab_pin.sym} 1700 100 0 1 {name=l85 sig_type=std_logic lab=VSS}
C {devices/lab_pin.sym} 1700 70 0 1 {name=l86 sig_type=std_logic lab=VSS}
C {symbols/nfet_03v3.sym} 1880 70 0 0 {name=MNSI
L=lg
W=wn
nf=1
m=1
ad="'int((nf+1)/2) * wn/nf * 0.18u'"
pd="'2*int((nf+1)/2) * (wn/nf + 0.18u)'"
as="'int((nf+2)/2) * wn/nf * 0.18u'"
ps="'2*int((nf+2)/2) * (wn/nf + 0.18u)'"
nrd="'0.18u / wn'" nrs="'0.18u / wn'"
sa=0 sb=0 sd=0
model=nfet_03v3
spiceprefix=X}
C {devices/lab_pin.sym} 1900 40 0 1 {name=l87 sig_type=std_logic lab=ESB}
C {devices/lab_pin.sym} 1860 70 0 0 {name=l88 sig_type=std_logic lab=CS_EN}
C {devices/lab_pin.sym} 1900 100 0 1 {name=l89 sig_type=std_logic lab=VSS}
C {devices/lab_pin.sym} 1900 70 0 1 {name=l90 sig_type=std_logic lab=VSS}
C {symbols/pfet_03v3.sym} 1880 -70 0 0 {name=MPSI
L=lg
W=wp
nf=1
m=1
ad="'int((nf+1)/2) * wp/nf * 0.18u'"
pd="'2*int((nf+1)/2) * (wp/nf + 0.18u)'"
as="'int((nf+2)/2) * wp/nf * 0.18u'"
ps="'2*int((nf+2)/2) * (wp/nf + 0.18u)'"
nrd="'0.18u / wp'" nrs="'0.18u / wp'"
sa=0 sb=0 sd=0
model=pfet_03v3
spiceprefix=X}
C {devices/lab_pin.sym} 1900 -40 0 1 {name=l91 sig_type=std_logic lab=ESB}
C {devices/lab_pin.sym} 1860 -70 0 0 {name=l92 sig_type=std_logic lab=CS_EN}
C {devices/lab_pin.sym} 1900 -100 0 1 {name=l93 sig_type=std_logic lab=VDD}
C {devices/lab_pin.sym} 1900 -70 0 1 {name=l94 sig_type=std_logic lab=VDD}
C {symbols/pfet_03v3.sym} 2000 -100 0 0 {name=MPS1
L=lg
W=wp
nf=1
m=1
ad="'int((nf+1)/2) * wp/nf * 0.18u'"
pd="'2*int((nf+1)/2) * (wp/nf + 0.18u)'"
as="'int((nf+2)/2) * wp/nf * 0.18u'"
ps="'2*int((nf+2)/2) * (wp/nf + 0.18u)'"
nrd="'0.18u / wp'" nrs="'0.18u / wp'"
sa=0 sb=0 sd=0
model=pfet_03v3
spiceprefix=X}
C {devices/lab_pin.sym} 2020 -70 0 1 {name=l95 sig_type=std_logic lab=G_S}
C {devices/lab_pin.sym} 1980 -100 0 0 {name=l96 sig_type=std_logic lab=PROG_EN}
C {devices/lab_pin.sym} 2020 -130 0 1 {name=l97 sig_type=std_logic lab=PS_MID}
C {devices/lab_pin.sym} 2020 -100 0 1 {name=l98 sig_type=std_logic lab=VDD}
C {symbols/pfet_03v3.sym} 2000 0 0 0 {name=MPS2
L=lg
W=wp
nf=1
m=1
ad="'int((nf+1)/2) * wp/nf * 0.18u'"
pd="'2*int((nf+1)/2) * (wp/nf + 0.18u)'"
as="'int((nf+2)/2) * wp/nf * 0.18u'"
ps="'2*int((nf+2)/2) * (wp/nf + 0.18u)'"
nrd="'0.18u / wp'" nrs="'0.18u / wp'"
sa=0 sb=0 sd=0
model=pfet_03v3
spiceprefix=X}
C {devices/lab_pin.sym} 2020 30 0 1 {name=l99 sig_type=std_logic lab=PS_MID}
C {devices/lab_pin.sym} 1980 0 0 0 {name=l100 sig_type=std_logic lab=ESB}
C {devices/lab_pin.sym} 2020 -30 0 1 {name=l101 sig_type=std_logic lab=VDD}
C {devices/lab_pin.sym} 2020 0 0 1 {name=l102 sig_type=std_logic lab=VDD}
C {symbols/nfet_03v3.sym} 2120 70 0 0 {name=MNS1
L=lg
W=wn
nf=1
m=1
ad="'int((nf+1)/2) * wn/nf * 0.18u'"
pd="'2*int((nf+1)/2) * (wn/nf + 0.18u)'"
as="'int((nf+2)/2) * wn/nf * 0.18u'"
ps="'2*int((nf+2)/2) * (wn/nf + 0.18u)'"
nrd="'0.18u / wn'" nrs="'0.18u / wn'"
sa=0 sb=0 sd=0
model=nfet_03v3
spiceprefix=X}
C {devices/lab_pin.sym} 2140 40 0 1 {name=l103 sig_type=std_logic lab=G_S}
C {devices/lab_pin.sym} 2100 70 0 0 {name=l104 sig_type=std_logic lab=PROG_EN}
C {devices/lab_pin.sym} 2140 100 0 1 {name=l105 sig_type=std_logic lab=VSS}
C {devices/lab_pin.sym} 2140 70 0 1 {name=l106 sig_type=std_logic lab=VSS}
C {symbols/nfet_03v3.sym} 2240 70 0 0 {name=MNS2
L=lg
W=wn
nf=1
m=1
ad="'int((nf+1)/2) * wn/nf * 0.18u'"
pd="'2*int((nf+1)/2) * (wn/nf + 0.18u)'"
as="'int((nf+2)/2) * wn/nf * 0.18u'"
ps="'2*int((nf+2)/2) * (wn/nf + 0.18u)'"
nrd="'0.18u / wn'" nrs="'0.18u / wn'"
sa=0 sb=0 sd=0
model=nfet_03v3
spiceprefix=X}
C {devices/lab_pin.sym} 2260 40 0 1 {name=l107 sig_type=std_logic lab=G_S}
C {devices/lab_pin.sym} 2220 70 0 0 {name=l108 sig_type=std_logic lab=ESB}
C {devices/lab_pin.sym} 2260 100 0 1 {name=l109 sig_type=std_logic lab=VSS}
C {devices/lab_pin.sym} 2260 70 0 1 {name=l110 sig_type=std_logic lab=VSS}
C {symbols/nfet_03v3.sym} 200 770 0 0 {name=MNAI
L=lg
W=wn
nf=1
m=1
ad="'int((nf+1)/2) * wn/nf * 0.18u'"
pd="'2*int((nf+1)/2) * (wn/nf + 0.18u)'"
as="'int((nf+2)/2) * wn/nf * 0.18u'"
ps="'2*int((nf+2)/2) * (wn/nf + 0.18u)'"
nrd="'0.18u / wn'" nrs="'0.18u / wn'"
sa=0 sb=0 sd=0
model=nfet_03v3
spiceprefix=X}
C {devices/lab_pin.sym} 220 740 0 1 {name=l111 sig_type=std_logic lab=EAB}
C {devices/lab_pin.sym} 180 770 0 0 {name=l112 sig_type=std_logic lab=C1_EN}
C {devices/lab_pin.sym} 220 800 0 1 {name=l113 sig_type=std_logic lab=VSS}
C {devices/lab_pin.sym} 220 770 0 1 {name=l114 sig_type=std_logic lab=VSS}
C {symbols/pfet_03v3.sym} 200 630 0 0 {name=MPAI
L=lg
W=wp
nf=1
m=1
ad="'int((nf+1)/2) * wp/nf * 0.18u'"
pd="'2*int((nf+1)/2) * (wp/nf + 0.18u)'"
as="'int((nf+2)/2) * wp/nf * 0.18u'"
ps="'2*int((nf+2)/2) * (wp/nf + 0.18u)'"
nrd="'0.18u / wp'" nrs="'0.18u / wp'"
sa=0 sb=0 sd=0
model=pfet_03v3
spiceprefix=X}
C {devices/lab_pin.sym} 220 660 0 1 {name=l115 sig_type=std_logic lab=EAB}
C {devices/lab_pin.sym} 180 630 0 0 {name=l116 sig_type=std_logic lab=C1_EN}
C {devices/lab_pin.sym} 220 600 0 1 {name=l117 sig_type=std_logic lab=VDD}
C {devices/lab_pin.sym} 220 630 0 1 {name=l118 sig_type=std_logic lab=VDD}
C {symbols/pfet_03v3.sym} 320 600 0 0 {name=MPA1
L=lg
W=wp
nf=1
m=1
ad="'int((nf+1)/2) * wp/nf * 0.18u'"
pd="'2*int((nf+1)/2) * (wp/nf + 0.18u)'"
as="'int((nf+2)/2) * wp/nf * 0.18u'"
ps="'2*int((nf+2)/2) * (wp/nf + 0.18u)'"
nrd="'0.18u / wp'" nrs="'0.18u / wp'"
sa=0 sb=0 sd=0
model=pfet_03v3
spiceprefix=X}
C {devices/lab_pin.sym} 340 630 0 1 {name=l119 sig_type=std_logic lab=G_A}
C {devices/lab_pin.sym} 300 600 0 0 {name=l120 sig_type=std_logic lab=PROG_EN}
C {devices/lab_pin.sym} 340 570 0 1 {name=l121 sig_type=std_logic lab=PA_MID}
C {devices/lab_pin.sym} 340 600 0 1 {name=l122 sig_type=std_logic lab=VDD}
C {symbols/pfet_03v3.sym} 320 700 0 0 {name=MPA2
L=lg
W=wp
nf=1
m=1
ad="'int((nf+1)/2) * wp/nf * 0.18u'"
pd="'2*int((nf+1)/2) * (wp/nf + 0.18u)'"
as="'int((nf+2)/2) * wp/nf * 0.18u'"
ps="'2*int((nf+2)/2) * (wp/nf + 0.18u)'"
nrd="'0.18u / wp'" nrs="'0.18u / wp'"
sa=0 sb=0 sd=0
model=pfet_03v3
spiceprefix=X}
C {devices/lab_pin.sym} 340 730 0 1 {name=l123 sig_type=std_logic lab=PA_MID}
C {devices/lab_pin.sym} 300 700 0 0 {name=l124 sig_type=std_logic lab=EAB}
C {devices/lab_pin.sym} 340 670 0 1 {name=l125 sig_type=std_logic lab=VDD}
C {devices/lab_pin.sym} 340 700 0 1 {name=l126 sig_type=std_logic lab=VDD}
C {symbols/nfet_03v3.sym} 440 770 0 0 {name=MNA1
L=lg
W=wn
nf=1
m=1
ad="'int((nf+1)/2) * wn/nf * 0.18u'"
pd="'2*int((nf+1)/2) * (wn/nf + 0.18u)'"
as="'int((nf+2)/2) * wn/nf * 0.18u'"
ps="'2*int((nf+2)/2) * (wn/nf + 0.18u)'"
nrd="'0.18u / wn'" nrs="'0.18u / wn'"
sa=0 sb=0 sd=0
model=nfet_03v3
spiceprefix=X}
C {devices/lab_pin.sym} 460 740 0 1 {name=l127 sig_type=std_logic lab=G_A}
C {devices/lab_pin.sym} 420 770 0 0 {name=l128 sig_type=std_logic lab=PROG_EN}
C {devices/lab_pin.sym} 460 800 0 1 {name=l129 sig_type=std_logic lab=VSS}
C {devices/lab_pin.sym} 460 770 0 1 {name=l130 sig_type=std_logic lab=VSS}
C {symbols/nfet_03v3.sym} 560 770 0 0 {name=MNA2
L=lg
W=wn
nf=1
m=1
ad="'int((nf+1)/2) * wn/nf * 0.18u'"
pd="'2*int((nf+1)/2) * (wn/nf + 0.18u)'"
as="'int((nf+2)/2) * wn/nf * 0.18u'"
ps="'2*int((nf+2)/2) * (wn/nf + 0.18u)'"
nrd="'0.18u / wn'" nrs="'0.18u / wn'"
sa=0 sb=0 sd=0
model=nfet_03v3
spiceprefix=X}
C {devices/lab_pin.sym} 580 740 0 1 {name=l131 sig_type=std_logic lab=G_A}
C {devices/lab_pin.sym} 540 770 0 0 {name=l132 sig_type=std_logic lab=EAB}
C {devices/lab_pin.sym} 580 800 0 1 {name=l133 sig_type=std_logic lab=VSS}
C {devices/lab_pin.sym} 580 770 0 1 {name=l134 sig_type=std_logic lab=VSS}
C {symbols/nfet_03v3.sym} 760 770 0 0 {name=MNBI
L=lg
W=wn
nf=1
m=1
ad="'int((nf+1)/2) * wn/nf * 0.18u'"
pd="'2*int((nf+1)/2) * (wn/nf + 0.18u)'"
as="'int((nf+2)/2) * wn/nf * 0.18u'"
ps="'2*int((nf+2)/2) * (wn/nf + 0.18u)'"
nrd="'0.18u / wn'" nrs="'0.18u / wn'"
sa=0 sb=0 sd=0
model=nfet_03v3
spiceprefix=X}
C {devices/lab_pin.sym} 780 740 0 1 {name=l135 sig_type=std_logic lab=EBB}
C {devices/lab_pin.sym} 740 770 0 0 {name=l136 sig_type=std_logic lab=C2_EN}
C {devices/lab_pin.sym} 780 800 0 1 {name=l137 sig_type=std_logic lab=VSS}
C {devices/lab_pin.sym} 780 770 0 1 {name=l138 sig_type=std_logic lab=VSS}
C {symbols/pfet_03v3.sym} 760 630 0 0 {name=MPBI
L=lg
W=wp
nf=1
m=1
ad="'int((nf+1)/2) * wp/nf * 0.18u'"
pd="'2*int((nf+1)/2) * (wp/nf + 0.18u)'"
as="'int((nf+2)/2) * wp/nf * 0.18u'"
ps="'2*int((nf+2)/2) * (wp/nf + 0.18u)'"
nrd="'0.18u / wp'" nrs="'0.18u / wp'"
sa=0 sb=0 sd=0
model=pfet_03v3
spiceprefix=X}
C {devices/lab_pin.sym} 780 660 0 1 {name=l139 sig_type=std_logic lab=EBB}
C {devices/lab_pin.sym} 740 630 0 0 {name=l140 sig_type=std_logic lab=C2_EN}
C {devices/lab_pin.sym} 780 600 0 1 {name=l141 sig_type=std_logic lab=VDD}
C {devices/lab_pin.sym} 780 630 0 1 {name=l142 sig_type=std_logic lab=VDD}
C {symbols/pfet_03v3.sym} 880 600 0 0 {name=MPB1
L=lg
W=wp
nf=1
m=1
ad="'int((nf+1)/2) * wp/nf * 0.18u'"
pd="'2*int((nf+1)/2) * (wp/nf + 0.18u)'"
as="'int((nf+2)/2) * wp/nf * 0.18u'"
ps="'2*int((nf+2)/2) * (wp/nf + 0.18u)'"
nrd="'0.18u / wp'" nrs="'0.18u / wp'"
sa=0 sb=0 sd=0
model=pfet_03v3
spiceprefix=X}
C {devices/lab_pin.sym} 900 630 0 1 {name=l143 sig_type=std_logic lab=G_B}
C {devices/lab_pin.sym} 860 600 0 0 {name=l144 sig_type=std_logic lab=PROG_EN}
C {devices/lab_pin.sym} 900 570 0 1 {name=l145 sig_type=std_logic lab=PB_MID}
C {devices/lab_pin.sym} 900 600 0 1 {name=l146 sig_type=std_logic lab=VDD}
C {symbols/pfet_03v3.sym} 880 700 0 0 {name=MPB2
L=lg
W=wp
nf=1
m=1
ad="'int((nf+1)/2) * wp/nf * 0.18u'"
pd="'2*int((nf+1)/2) * (wp/nf + 0.18u)'"
as="'int((nf+2)/2) * wp/nf * 0.18u'"
ps="'2*int((nf+2)/2) * (wp/nf + 0.18u)'"
nrd="'0.18u / wp'" nrs="'0.18u / wp'"
sa=0 sb=0 sd=0
model=pfet_03v3
spiceprefix=X}
C {devices/lab_pin.sym} 900 730 0 1 {name=l147 sig_type=std_logic lab=PB_MID}
C {devices/lab_pin.sym} 860 700 0 0 {name=l148 sig_type=std_logic lab=EBB}
C {devices/lab_pin.sym} 900 670 0 1 {name=l149 sig_type=std_logic lab=VDD}
C {devices/lab_pin.sym} 900 700 0 1 {name=l150 sig_type=std_logic lab=VDD}
C {symbols/nfet_03v3.sym} 1000 770 0 0 {name=MNB1
L=lg
W=wn
nf=1
m=1
ad="'int((nf+1)/2) * wn/nf * 0.18u'"
pd="'2*int((nf+1)/2) * (wn/nf + 0.18u)'"
as="'int((nf+2)/2) * wn/nf * 0.18u'"
ps="'2*int((nf+2)/2) * (wn/nf + 0.18u)'"
nrd="'0.18u / wn'" nrs="'0.18u / wn'"
sa=0 sb=0 sd=0
model=nfet_03v3
spiceprefix=X}
C {devices/lab_pin.sym} 1020 740 0 1 {name=l151 sig_type=std_logic lab=G_B}
C {devices/lab_pin.sym} 980 770 0 0 {name=l152 sig_type=std_logic lab=PROG_EN}
C {devices/lab_pin.sym} 1020 800 0 1 {name=l153 sig_type=std_logic lab=VSS}
C {devices/lab_pin.sym} 1020 770 0 1 {name=l154 sig_type=std_logic lab=VSS}
C {symbols/nfet_03v3.sym} 1120 770 0 0 {name=MNB2
L=lg
W=wn
nf=1
m=1
ad="'int((nf+1)/2) * wn/nf * 0.18u'"
pd="'2*int((nf+1)/2) * (wn/nf + 0.18u)'"
as="'int((nf+2)/2) * wn/nf * 0.18u'"
ps="'2*int((nf+2)/2) * (wn/nf + 0.18u)'"
nrd="'0.18u / wn'" nrs="'0.18u / wn'"
sa=0 sb=0 sd=0
model=nfet_03v3
spiceprefix=X}
C {devices/lab_pin.sym} 1140 740 0 1 {name=l155 sig_type=std_logic lab=G_B}
C {devices/lab_pin.sym} 1100 770 0 0 {name=l156 sig_type=std_logic lab=EBB}
C {devices/lab_pin.sym} 1140 800 0 1 {name=l157 sig_type=std_logic lab=VSS}
C {devices/lab_pin.sym} 1140 770 0 1 {name=l158 sig_type=std_logic lab=VSS}
C {symbols/nfet_03v3.sym} 1320 770 0 0 {name=MNCI
L=lg
W=wn
nf=1
m=1
ad="'int((nf+1)/2) * wn/nf * 0.18u'"
pd="'2*int((nf+1)/2) * (wn/nf + 0.18u)'"
as="'int((nf+2)/2) * wn/nf * 0.18u'"
ps="'2*int((nf+2)/2) * (wn/nf + 0.18u)'"
nrd="'0.18u / wn'" nrs="'0.18u / wn'"
sa=0 sb=0 sd=0
model=nfet_03v3
spiceprefix=X}
C {devices/lab_pin.sym} 1340 740 0 1 {name=l159 sig_type=std_logic lab=ECB}
C {devices/lab_pin.sym} 1300 770 0 0 {name=l160 sig_type=std_logic lab=C3_EN}
C {devices/lab_pin.sym} 1340 800 0 1 {name=l161 sig_type=std_logic lab=VSS}
C {devices/lab_pin.sym} 1340 770 0 1 {name=l162 sig_type=std_logic lab=VSS}
C {symbols/pfet_03v3.sym} 1320 630 0 0 {name=MPCI
L=lg
W=wp
nf=1
m=1
ad="'int((nf+1)/2) * wp/nf * 0.18u'"
pd="'2*int((nf+1)/2) * (wp/nf + 0.18u)'"
as="'int((nf+2)/2) * wp/nf * 0.18u'"
ps="'2*int((nf+2)/2) * (wp/nf + 0.18u)'"
nrd="'0.18u / wp'" nrs="'0.18u / wp'"
sa=0 sb=0 sd=0
model=pfet_03v3
spiceprefix=X}
C {devices/lab_pin.sym} 1340 660 0 1 {name=l163 sig_type=std_logic lab=ECB}
C {devices/lab_pin.sym} 1300 630 0 0 {name=l164 sig_type=std_logic lab=C3_EN}
C {devices/lab_pin.sym} 1340 600 0 1 {name=l165 sig_type=std_logic lab=VDD}
C {devices/lab_pin.sym} 1340 630 0 1 {name=l166 sig_type=std_logic lab=VDD}
C {symbols/pfet_03v3.sym} 1440 600 0 0 {name=MPC1
L=lg
W=wp
nf=1
m=1
ad="'int((nf+1)/2) * wp/nf * 0.18u'"
pd="'2*int((nf+1)/2) * (wp/nf + 0.18u)'"
as="'int((nf+2)/2) * wp/nf * 0.18u'"
ps="'2*int((nf+2)/2) * (wp/nf + 0.18u)'"
nrd="'0.18u / wp'" nrs="'0.18u / wp'"
sa=0 sb=0 sd=0
model=pfet_03v3
spiceprefix=X}
C {devices/lab_pin.sym} 1460 630 0 1 {name=l167 sig_type=std_logic lab=G_C}
C {devices/lab_pin.sym} 1420 600 0 0 {name=l168 sig_type=std_logic lab=PROG_EN}
C {devices/lab_pin.sym} 1460 570 0 1 {name=l169 sig_type=std_logic lab=PC_MID}
C {devices/lab_pin.sym} 1460 600 0 1 {name=l170 sig_type=std_logic lab=VDD}
C {symbols/pfet_03v3.sym} 1440 700 0 0 {name=MPC2
L=lg
W=wp
nf=1
m=1
ad="'int((nf+1)/2) * wp/nf * 0.18u'"
pd="'2*int((nf+1)/2) * (wp/nf + 0.18u)'"
as="'int((nf+2)/2) * wp/nf * 0.18u'"
ps="'2*int((nf+2)/2) * (wp/nf + 0.18u)'"
nrd="'0.18u / wp'" nrs="'0.18u / wp'"
sa=0 sb=0 sd=0
model=pfet_03v3
spiceprefix=X}
C {devices/lab_pin.sym} 1460 730 0 1 {name=l171 sig_type=std_logic lab=PC_MID}
C {devices/lab_pin.sym} 1420 700 0 0 {name=l172 sig_type=std_logic lab=ECB}
C {devices/lab_pin.sym} 1460 670 0 1 {name=l173 sig_type=std_logic lab=VDD}
C {devices/lab_pin.sym} 1460 700 0 1 {name=l174 sig_type=std_logic lab=VDD}
C {symbols/nfet_03v3.sym} 1560 770 0 0 {name=MNC1
L=lg
W=wn
nf=1
m=1
ad="'int((nf+1)/2) * wn/nf * 0.18u'"
pd="'2*int((nf+1)/2) * (wn/nf + 0.18u)'"
as="'int((nf+2)/2) * wn/nf * 0.18u'"
ps="'2*int((nf+2)/2) * (wn/nf + 0.18u)'"
nrd="'0.18u / wn'" nrs="'0.18u / wn'"
sa=0 sb=0 sd=0
model=nfet_03v3
spiceprefix=X}
C {devices/lab_pin.sym} 1580 740 0 1 {name=l175 sig_type=std_logic lab=G_C}
C {devices/lab_pin.sym} 1540 770 0 0 {name=l176 sig_type=std_logic lab=PROG_EN}
C {devices/lab_pin.sym} 1580 800 0 1 {name=l177 sig_type=std_logic lab=VSS}
C {devices/lab_pin.sym} 1580 770 0 1 {name=l178 sig_type=std_logic lab=VSS}
C {symbols/nfet_03v3.sym} 1680 770 0 0 {name=MNC2
L=lg
W=wn
nf=1
m=1
ad="'int((nf+1)/2) * wn/nf * 0.18u'"
pd="'2*int((nf+1)/2) * (wn/nf + 0.18u)'"
as="'int((nf+2)/2) * wn/nf * 0.18u'"
ps="'2*int((nf+2)/2) * (wn/nf + 0.18u)'"
nrd="'0.18u / wn'" nrs="'0.18u / wn'"
sa=0 sb=0 sd=0
model=nfet_03v3
spiceprefix=X}
C {devices/lab_pin.sym} 1700 740 0 1 {name=l179 sig_type=std_logic lab=G_C}
C {devices/lab_pin.sym} 1660 770 0 0 {name=l180 sig_type=std_logic lab=ECB}
C {devices/lab_pin.sym} 1700 800 0 1 {name=l181 sig_type=std_logic lab=VSS}
C {devices/lab_pin.sym} 1700 770 0 1 {name=l182 sig_type=std_logic lab=VSS}
T {control gates: G = ~(~EN | PROG_EN) = EN & ~PROG_EN} 180 -240 0 0 0.25 0.25 {}
C {symbols/nfet_06v0.sym} 200 -1700 0 0 {name=MTSW
L=lsw
W=wts
nf=1
m=1
ad="'int((nf+1)/2) * wts/nf * 0.18u'"
pd="'2*int((nf+1)/2) * (wts/nf + 0.18u)'"
as="'int((nf+2)/2) * wts/nf * 0.18u'"
ps="'2*int((nf+2)/2) * (wts/nf + 0.18u)'"
nrd="'0.18u / wts'" nrs="'0.18u / wts'"
sa=0 sb=0 sd=0
model=nfet_06v0
spiceprefix=X}
C {devices/lab_pin.sym} 220 -1730 0 1 {name=l183 sig_type=std_logic lab=BLG_I}
C {devices/lab_pin.sym} 180 -1700 0 0 {name=l184 sig_type=std_logic lab=G_T}
C {devices/lab_pin.sym} 220 -1670 0 1 {name=l185 sig_type=std_logic lab=BTF}
C {devices/lab_pin.sym} 220 -1700 0 1 {name=l186 sig_type=std_logic lab=VSS}
C {symbols/nfet_06v0.sym} 360 -1700 0 0 {name=MNSW
L=lsw
W=wsn
nf=1
m=1
ad="'int((nf+1)/2) * wsn/nf * 0.18u'"
pd="'2*int((nf+1)/2) * (wsn/nf + 0.18u)'"
as="'int((nf+2)/2) * wsn/nf * 0.18u'"
ps="'2*int((nf+2)/2) * (wsn/nf + 0.18u)'"
nrd="'0.18u / wsn'" nrs="'0.18u / wsn'"
sa=0 sb=0 sd=0
model=nfet_06v0
spiceprefix=X}
C {devices/lab_pin.sym} 380 -1730 0 1 {name=l187 sig_type=std_logic lab=BLG_I}
C {devices/lab_pin.sym} 340 -1700 0 0 {name=l188 sig_type=std_logic lab=G_N}
C {devices/lab_pin.sym} 380 -1670 0 1 {name=l189 sig_type=std_logic lab=BTS}
C {devices/lab_pin.sym} 380 -1700 0 1 {name=l190 sig_type=std_logic lab=VSS}
C {symbols/nfet_06v0.sym} 520 -1700 0 0 {name=MPSW
L=lsw
W=wts
nf=1
m=1
ad="'int((nf+1)/2) * wts/nf * 0.18u'"
pd="'2*int((nf+1)/2) * (wts/nf + 0.18u)'"
as="'int((nf+2)/2) * wts/nf * 0.18u'"
ps="'2*int((nf+2)/2) * (wts/nf + 0.18u)'"
nrd="'0.18u / wts'" nrs="'0.18u / wts'"
sa=0 sb=0 sd=0
model=nfet_06v0
spiceprefix=X}
C {devices/lab_pin.sym} 540 -1730 0 1 {name=l191 sig_type=std_logic lab=BTF}
C {devices/lab_pin.sym} 500 -1700 0 0 {name=l192 sig_type=std_logic lab=G_P}
C {devices/lab_pin.sym} 540 -1670 0 1 {name=l193 sig_type=std_logic lab=BTP}
C {devices/lab_pin.sym} 540 -1700 0 1 {name=l194 sig_type=std_logic lab=VSS}
C {symbols/nfet_06v0.sym} 680 -1700 0 0 {name=MSSW
L=lsw
W=wcal
nf=1
m=1
ad="'int((nf+1)/2) * wcal/nf * 0.18u'"
pd="'2*int((nf+1)/2) * (wcal/nf + 0.18u)'"
as="'int((nf+2)/2) * wcal/nf * 0.18u'"
ps="'2*int((nf+2)/2) * (wcal/nf + 0.18u)'"
nrd="'0.18u / wcal'" nrs="'0.18u / wcal'"
sa=0 sb=0 sd=0
model=nfet_06v0
spiceprefix=X}
C {devices/lab_pin.sym} 700 -1730 0 1 {name=l195 sig_type=std_logic lab=BLG_I}
C {devices/lab_pin.sym} 660 -1700 0 0 {name=l196 sig_type=std_logic lab=G_S}
C {devices/lab_pin.sym} 700 -1670 0 1 {name=l197 sig_type=std_logic lab=VSS}
C {devices/lab_pin.sym} 700 -1700 0 1 {name=l198 sig_type=std_logic lab=VSS}
C {symbols/nfet_06v0.sym} 840 -1700 0 0 {name=MASW
L=lsw
W=wcal
nf=1
m=1
ad="'int((nf+1)/2) * wcal/nf * 0.18u'"
pd="'2*int((nf+1)/2) * (wcal/nf + 0.18u)'"
as="'int((nf+2)/2) * wcal/nf * 0.18u'"
ps="'2*int((nf+2)/2) * (wcal/nf + 0.18u)'"
nrd="'0.18u / wcal'" nrs="'0.18u / wcal'"
sa=0 sb=0 sd=0
model=nfet_06v0
spiceprefix=X}
C {devices/lab_pin.sym} 860 -1730 0 1 {name=l199 sig_type=std_logic lab=BLG_I}
C {devices/lab_pin.sym} 820 -1700 0 0 {name=l200 sig_type=std_logic lab=G_A}
C {devices/lab_pin.sym} 860 -1670 0 1 {name=l201 sig_type=std_logic lab=CAL1}
C {devices/lab_pin.sym} 860 -1700 0 1 {name=l202 sig_type=std_logic lab=VSS}
C {symbols/nfet_06v0.sym} 1000 -1700 0 0 {name=MBSW
L=lsw
W=wcal
nf=1
m=1
ad="'int((nf+1)/2) * wcal/nf * 0.18u'"
pd="'2*int((nf+1)/2) * (wcal/nf + 0.18u)'"
as="'int((nf+2)/2) * wcal/nf * 0.18u'"
ps="'2*int((nf+2)/2) * (wcal/nf + 0.18u)'"
nrd="'0.18u / wcal'" nrs="'0.18u / wcal'"
sa=0 sb=0 sd=0
model=nfet_06v0
spiceprefix=X}
C {devices/lab_pin.sym} 1020 -1730 0 1 {name=l203 sig_type=std_logic lab=BLG_I}
C {devices/lab_pin.sym} 980 -1700 0 0 {name=l204 sig_type=std_logic lab=G_B}
C {devices/lab_pin.sym} 1020 -1670 0 1 {name=l205 sig_type=std_logic lab=CAL2}
C {devices/lab_pin.sym} 1020 -1700 0 1 {name=l206 sig_type=std_logic lab=VSS}
C {symbols/nfet_06v0.sym} 1160 -1700 0 0 {name=MCSW
L=lsw
W=wcal
nf=1
m=1
ad="'int((nf+1)/2) * wcal/nf * 0.18u'"
pd="'2*int((nf+1)/2) * (wcal/nf + 0.18u)'"
as="'int((nf+2)/2) * wcal/nf * 0.18u'"
ps="'2*int((nf+2)/2) * (wcal/nf + 0.18u)'"
nrd="'0.18u / wcal'" nrs="'0.18u / wcal'"
sa=0 sb=0 sd=0
model=nfet_06v0
spiceprefix=X}
C {devices/lab_pin.sym} 1180 -1730 0 1 {name=l207 sig_type=std_logic lab=BLG_I}
C {devices/lab_pin.sym} 1140 -1700 0 0 {name=l208 sig_type=std_logic lab=G_C}
C {devices/lab_pin.sym} 1180 -1670 0 1 {name=l209 sig_type=std_logic lab=CAL3}
C {devices/lab_pin.sym} 1180 -1700 0 1 {name=l210 sig_type=std_logic lab=VSS}
T {switches: drain on the bit line (force node for MPSW), source on the pad / calibration side} 180 -1520 0 0 0.25 0.25 {}
C {symbols/ppolyf_u_2k_6p0.sym} 900 -2200 0 0 {name=RA
W=rc1_w
L=rc1_l
model=ppolyf_u_2k_6p0
spiceprefix=X
m=1}
C {devices/lab_pin.sym} 900 -2230 0 0 {name=l211 sig_type=std_logic lab=VSS}
C {devices/lab_pin.sym} 900 -2170 0 0 {name=l212 sig_type=std_logic lab=CAL1}
C {devices/lab_pin.sym} 880 -2200 0 0 {name=l213 sig_type=std_logic lab=VSS}
C {symbols/ppolyf_u_2k_6p0.sym} 1060 -2200 0 0 {name=RB
W=rc2_w
L=rc2_l
model=ppolyf_u_2k_6p0
spiceprefix=X
m=1}
C {devices/lab_pin.sym} 1060 -2230 0 0 {name=l214 sig_type=std_logic lab=VSS}
C {devices/lab_pin.sym} 1060 -2170 0 0 {name=l215 sig_type=std_logic lab=CAL2}
C {devices/lab_pin.sym} 1040 -2200 0 0 {name=l216 sig_type=std_logic lab=VSS}
C {symbols/ppolyf_u_2k_6p0.sym} 1220 -2200 0 0 {name=RC
W=rc3_w
L=rc3_l
model=ppolyf_u_2k_6p0
spiceprefix=X
m=1}
C {devices/lab_pin.sym} 1220 -2230 0 0 {name=l217 sig_type=std_logic lab=VSS}
C {devices/lab_pin.sym} 1220 -2170 0 0 {name=l218 sig_type=std_logic lab=CAL3}
C {devices/lab_pin.sym} 1200 -2200 0 0 {name=l219 sig_type=std_logic lab=VSS}
T {calibration: ppolyf_u_2k_6p0 (the committed ballast body), each behind its own switch} 180 -2320 0 0 0.25 0.25 {}
