v {xschem version=3.4.7 file_version=1.2

* gf180-antifuse: BREAKDOWN-DETECT FRONT END (spec/breakdown-detect-decision.md 5).
*
*   BD_DET = PROG_EN AND (comparator decision after the blind interval OR the hold)
*
* The sensed quantity is the ballast drop S = V(RB_TOP) - V(BL) of the program
* leg. Two switched chains tap it: the RB_TOP chain's tap sits at one fifth of
* its node, the BL chain's at a fraction 3.16 % larger, so the comparator's
* input is 0.2 x (S - 0.0316 x V(BL)) and the comparator trips when S exceeds
* 0.0316 x V(BL): a ratio of two bodies of one kind, no reference voltage.
*
* The switches and the input pair are nfet_10v0_asym: with PROG_EN low the
* chains are open and every node of a chain floats to its leg node's voltage,
* the pin voltage included, so no 3.3 V device connects to a tap. The switches
* open outside the pulse: the chains are no path from RB_TOP or BL to VSS then.
*
* Comparator: a static differential pair into a current-mirror load, a
* common-source gain stage over a current-source load, and an inverter. Its
* bias is its own: a resistor from VDD into an NMOS diode, switched by
* PROG_EN at its VDD end, sets the tail and the load (the tail is the 6 V
* device on that bias). No clock, no bias port, and no current when PROG_EN
* is low.
*
* Blanking and hold (RC delays on VDD on MIM capacitors, referenced to
* PROG_EN, reset by PROG_EN low): the output gate holds BD_DET low while
* PROG_EN is low and for the blind interval after its rise, then passes the
* comparator, and keeps BD_DET high for the hold time once it has risen or
* until PROG_EN falls.
}
G {}
K {}
V {}
S {}
E {}
C {devices/ipin.sym} -100 -340 0 0 {name=p1 lab=PROG_EN}
C {devices/ipin.sym} -100 -300 0 0 {name=p2 lab=RB_TOP}
C {devices/ipin.sym} -100 -260 0 0 {name=p3 lab=BL}
C {devices/iopin.sym} -100 -220 0 0 {name=p4 lab=VDD}
C {devices/iopin.sym} -100 -180 0 0 {name=p5 lab=VSS}
C {devices/opin.sym} 1400 -340 0 0 {name=p6 lab=BD_DET}
C {symbols/ppolyf_u_2k_6p0.sym} 160 0 0 0 {name=RTP1
W=rw
L=rt_l
model=ppolyf_u_2k_6p0
spiceprefix=X
m=1}
C {devices/lab_pin.sym} 160 -30 0 0 {name=l7 sig_type=std_logic lab=RB_TOP}
C {devices/lab_pin.sym} 160 30 0 0 {name=l8 sig_type=std_logic lab=mp}
C {devices/lab_pin.sym} 140 0 0 0 {name=l9 sig_type=std_logic lab=VSS}
C {symbols/ppolyf_u_2k_6p0.sym} 320 0 0 0 {name=RTP2
W=rw
L=rt_l
model=ppolyf_u_2k_6p0
spiceprefix=X
m=1}
C {devices/lab_pin.sym} 320 -30 0 0 {name=l10 sig_type=std_logic lab=mp}
C {devices/lab_pin.sym} 320 30 0 0 {name=l11 sig_type=std_logic lab=sdp}
C {devices/lab_pin.sym} 300 0 0 0 {name=l12 sig_type=std_logic lab=VSS}
C {symbols/ppolyf_u_2k_6p0.sym} 480 0 0 0 {name=RBP
W=rw
L=rbp_l
model=ppolyf_u_2k_6p0
spiceprefix=X
m=1}
C {devices/lab_pin.sym} 480 -30 0 0 {name=l13 sig_type=std_logic lab=sdp}
C {devices/lab_pin.sym} 480 30 0 0 {name=l14 sig_type=std_logic lab=swp}
C {devices/lab_pin.sym} 460 0 0 0 {name=l15 sig_type=std_logic lab=VSS}
C {symbols/nfet_10v0_asym.sym} 480 180 0 0 {name=MXSWP
L=lsw
W=wsw
nf=1
m=1
ad="'wsw * 1.48u'"
pd="'2 * (wsw + 1.48u)'"
as="'wsw * 0.48u'"
ps="'2 * (wsw + 0.48u)'"
nrd=0 nrs=0
sa=0 sb=0 sd=0
model=nfet_10v0_asym
spiceprefix=X}
C {devices/lab_pin.sym} 500 150 0 1 {name=l16 sig_type=std_logic lab=swp}
C {devices/lab_pin.sym} 460 180 0 0 {name=l17 sig_type=std_logic lab=PROG_EN}
C {devices/lab_pin.sym} 500 210 0 1 {name=l18 sig_type=std_logic lab=VSS}
C {devices/lab_pin.sym} 500 180 0 1 {name=l19 sig_type=std_logic lab=VSS}
C {symbols/ppolyf_u_2k_6p0.sym} 160 420 0 0 {name=RTN1
W=rw
L=rt_l
model=ppolyf_u_2k_6p0
spiceprefix=X
m=1}
C {devices/lab_pin.sym} 160 390 0 0 {name=l20 sig_type=std_logic lab=BL}
C {devices/lab_pin.sym} 160 450 0 0 {name=l21 sig_type=std_logic lab=mn}
C {devices/lab_pin.sym} 140 420 0 0 {name=l22 sig_type=std_logic lab=VSS}
C {symbols/ppolyf_u_2k_6p0.sym} 320 420 0 0 {name=RTN2
W=rw
L=rt_l
model=ppolyf_u_2k_6p0
spiceprefix=X
m=1}
C {devices/lab_pin.sym} 320 390 0 0 {name=l23 sig_type=std_logic lab=mn}
C {devices/lab_pin.sym} 320 450 0 0 {name=l24 sig_type=std_logic lab=sdn}
C {devices/lab_pin.sym} 300 420 0 0 {name=l25 sig_type=std_logic lab=VSS}
C {symbols/ppolyf_u_2k_6p0.sym} 480 420 0 0 {name=RBN
W=rw
L=rbn_l
model=ppolyf_u_2k_6p0
spiceprefix=X
m=1}
C {devices/lab_pin.sym} 480 390 0 0 {name=l26 sig_type=std_logic lab=sdn}
C {devices/lab_pin.sym} 480 450 0 0 {name=l27 sig_type=std_logic lab=swn}
C {devices/lab_pin.sym} 460 420 0 0 {name=l28 sig_type=std_logic lab=VSS}
C {symbols/nfet_10v0_asym.sym} 480 600 0 0 {name=MXSWN
L=lsw
W=wsw
nf=1
m=1
ad="'wsw * 1.48u'"
pd="'2 * (wsw + 1.48u)'"
as="'wsw * 0.48u'"
ps="'2 * (wsw + 0.48u)'"
nrd=0 nrs=0
sa=0 sb=0 sd=0
model=nfet_10v0_asym
spiceprefix=X}
C {devices/lab_pin.sym} 500 570 0 1 {name=l29 sig_type=std_logic lab=swn}
C {devices/lab_pin.sym} 460 600 0 0 {name=l30 sig_type=std_logic lab=PROG_EN}
C {devices/lab_pin.sym} 500 630 0 1 {name=l31 sig_type=std_logic lab=VSS}
C {devices/lab_pin.sym} 500 600 0 1 {name=l32 sig_type=std_logic lab=VSS}
C {symbols/nfet_10v0_asym.sym} 760 60 0 0 {name=MINP
L=li
W=wi
nf=1
m=1
ad="'wi * 1.48u'"
pd="'2 * (wi + 1.48u)'"
as="'wi * 0.48u'"
ps="'2 * (wi + 0.48u)'"
nrd=0 nrs=0
sa=0 sb=0 sd=0
model=nfet_10v0_asym
spiceprefix=X}
C {devices/lab_pin.sym} 780 30 0 1 {name=l33 sig_type=std_logic lab=s1}
C {devices/lab_pin.sym} 740 60 0 0 {name=l34 sig_type=std_logic lab=sdp}
C {devices/lab_pin.sym} 780 90 0 1 {name=l35 sig_type=std_logic lab=tail}
C {devices/lab_pin.sym} 780 60 0 1 {name=l36 sig_type=std_logic lab=VSS}
C {symbols/nfet_10v0_asym.sym} 920 60 0 0 {name=MINN
L=li
W=wi
nf=1
m=1
ad="'wi * 1.48u'"
pd="'2 * (wi + 1.48u)'"
as="'wi * 0.48u'"
ps="'2 * (wi + 0.48u)'"
nrd=0 nrs=0
sa=0 sb=0 sd=0
model=nfet_10v0_asym
spiceprefix=X}
C {devices/lab_pin.sym} 940 30 0 1 {name=l37 sig_type=std_logic lab=s2}
C {devices/lab_pin.sym} 900 60 0 0 {name=l38 sig_type=std_logic lab=sdn}
C {devices/lab_pin.sym} 940 90 0 1 {name=l39 sig_type=std_logic lab=tail}
C {devices/lab_pin.sym} 940 60 0 1 {name=l40 sig_type=std_logic lab=VSS}
C {symbols/nfet_06v0.sym} 840 200 0 0 {name=MTAIL
L=lt
W=wt
nf=1
m=1
ad="'int((nf+1)/2) * wt/nf * 0.18u'"
pd="'2*int((nf+1)/2) * (wt/nf + 0.18u)'"
as="'int((nf+2)/2) * wt/nf * 0.18u'"
ps="'2*int((nf+2)/2) * (wt/nf + 0.18u)'"
nrd="'0.18u / wt'" nrs="'0.18u / wt'"
sa=0 sb=0 sd=0
model=nfet_06v0
spiceprefix=X}
C {devices/lab_pin.sym} 860 170 0 1 {name=l41 sig_type=std_logic lab=tail}
C {devices/lab_pin.sym} 820 200 0 0 {name=l42 sig_type=std_logic lab=vb}
C {devices/lab_pin.sym} 860 230 0 1 {name=l43 sig_type=std_logic lab=VSS}
C {devices/lab_pin.sym} 860 200 0 1 {name=l44 sig_type=std_logic lab=VSS}
C {symbols/pfet_03v3.sym} 760 -120 0 0 {name=MPM1
L=lm
W=wm
nf=1
m=1
ad="'int((nf+1)/2) * wm/nf * 0.18u'"
pd="'2*int((nf+1)/2) * (wm/nf + 0.18u)'"
as="'int((nf+2)/2) * wm/nf * 0.18u'"
ps="'2*int((nf+2)/2) * (wm/nf + 0.18u)'"
nrd="'0.18u / wm'" nrs="'0.18u / wm'"
sa=0 sb=0 sd=0
model=pfet_03v3
spiceprefix=X}
C {devices/lab_pin.sym} 780 -90 0 1 {name=l45 sig_type=std_logic lab=s1}
C {devices/lab_pin.sym} 740 -120 0 0 {name=l46 sig_type=std_logic lab=s1}
C {devices/lab_pin.sym} 780 -150 0 1 {name=l47 sig_type=std_logic lab=VDD}
C {devices/lab_pin.sym} 780 -120 0 1 {name=l48 sig_type=std_logic lab=VDD}
C {symbols/pfet_03v3.sym} 920 -120 0 0 {name=MPM2
L=lm
W=wm
nf=1
m=1
ad="'int((nf+1)/2) * wm/nf * 0.18u'"
pd="'2*int((nf+1)/2) * (wm/nf + 0.18u)'"
as="'int((nf+2)/2) * wm/nf * 0.18u'"
ps="'2*int((nf+2)/2) * (wm/nf + 0.18u)'"
nrd="'0.18u / wm'" nrs="'0.18u / wm'"
sa=0 sb=0 sd=0
model=pfet_03v3
spiceprefix=X}
C {devices/lab_pin.sym} 940 -90 0 1 {name=l49 sig_type=std_logic lab=s2}
C {devices/lab_pin.sym} 900 -120 0 0 {name=l50 sig_type=std_logic lab=s1}
C {devices/lab_pin.sym} 940 -150 0 1 {name=l51 sig_type=std_logic lab=VDD}
C {devices/lab_pin.sym} 940 -120 0 1 {name=l52 sig_type=std_logic lab=VDD}
C {symbols/pfet_03v3.sym} 1100 -120 0 0 {name=MPG
L=lgp
W=wg
nf=1
m=1
ad="'int((nf+1)/2) * wg/nf * 0.18u'"
pd="'2*int((nf+1)/2) * (wg/nf + 0.18u)'"
as="'int((nf+2)/2) * wg/nf * 0.18u'"
ps="'2*int((nf+2)/2) * (wg/nf + 0.18u)'"
nrd="'0.18u / wg'" nrs="'0.18u / wg'"
sa=0 sb=0 sd=0
model=pfet_03v3
spiceprefix=X}
C {devices/lab_pin.sym} 1120 -90 0 1 {name=l53 sig_type=std_logic lab=s3}
C {devices/lab_pin.sym} 1080 -120 0 0 {name=l54 sig_type=std_logic lab=s2}
C {devices/lab_pin.sym} 1120 -150 0 1 {name=l55 sig_type=std_logic lab=VDD}
C {devices/lab_pin.sym} 1120 -120 0 1 {name=l56 sig_type=std_logic lab=VDD}
C {symbols/nfet_03v3.sym} 1100 20 0 0 {name=MNL
L=lnl
W=wnl
nf=1
m=1
ad="'int((nf+1)/2) * wnl/nf * 0.18u'"
pd="'2*int((nf+1)/2) * (wnl/nf + 0.18u)'"
as="'int((nf+2)/2) * wnl/nf * 0.18u'"
ps="'2*int((nf+2)/2) * (wnl/nf + 0.18u)'"
nrd="'0.18u / wnl'" nrs="'0.18u / wnl'"
sa=0 sb=0 sd=0
model=nfet_03v3
spiceprefix=X}
C {devices/lab_pin.sym} 1120 -10 0 1 {name=l57 sig_type=std_logic lab=s3}
C {devices/lab_pin.sym} 1080 20 0 0 {name=l58 sig_type=std_logic lab=vb}
C {devices/lab_pin.sym} 1120 50 0 1 {name=l59 sig_type=std_logic lab=VSS}
C {devices/lab_pin.sym} 1120 20 0 1 {name=l60 sig_type=std_logic lab=VSS}
C {symbols/nfet_03v3.sym} 1260 -50 0 0 {name=MNC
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
C {devices/lab_pin.sym} 1280 -80 0 1 {name=l61 sig_type=std_logic lab=cmp}
C {devices/lab_pin.sym} 1240 -50 0 0 {name=l62 sig_type=std_logic lab=s3}
C {devices/lab_pin.sym} 1280 -20 0 1 {name=l63 sig_type=std_logic lab=VSS}
C {devices/lab_pin.sym} 1280 -50 0 1 {name=l64 sig_type=std_logic lab=VSS}
C {symbols/pfet_03v3.sym} 1260 -190 0 0 {name=MPC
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
C {devices/lab_pin.sym} 1280 -160 0 1 {name=l65 sig_type=std_logic lab=cmp}
C {devices/lab_pin.sym} 1240 -190 0 0 {name=l66 sig_type=std_logic lab=s3}
C {devices/lab_pin.sym} 1280 -220 0 1 {name=l67 sig_type=std_logic lab=VDD}
C {devices/lab_pin.sym} 1280 -190 0 1 {name=l68 sig_type=std_logic lab=VDD}
C {symbols/pfet_03v3.sym} 1420 -440 0 0 {name=MPS
L=lg
W=2u
nf=1
m=1
ad="'int((nf+1)/2) * 2u/nf * 0.18u'"
pd="'2*int((nf+1)/2) * (2u/nf + 0.18u)'"
as="'int((nf+2)/2) * 2u/nf * 0.18u'"
ps="'2*int((nf+2)/2) * (2u/nf + 0.18u)'"
nrd="'0.18u / 2u'" nrs="'0.18u / 2u'"
sa=0 sb=0 sd=0
model=pfet_03v3
spiceprefix=X}
C {devices/lab_pin.sym} 1440 -410 0 1 {name=l69 sig_type=std_logic lab=vbias}
C {devices/lab_pin.sym} 1400 -440 0 0 {name=l70 sig_type=std_logic lab=penb}
C {devices/lab_pin.sym} 1440 -470 0 1 {name=l71 sig_type=std_logic lab=VDD}
C {devices/lab_pin.sym} 1440 -440 0 1 {name=l72 sig_type=std_logic lab=VDD}
C {symbols/ppolyf_u_2k_6p0.sym} 1420 -300 0 0 {name=RBIAS
W=rw
L=rbias_l
model=ppolyf_u_2k_6p0
spiceprefix=X
m=1}
C {devices/lab_pin.sym} 1420 -330 0 0 {name=l73 sig_type=std_logic lab=vbias}
C {devices/lab_pin.sym} 1420 -270 0 0 {name=l74 sig_type=std_logic lab=vb}
C {devices/lab_pin.sym} 1400 -300 0 0 {name=l75 sig_type=std_logic lab=VSS}
C {symbols/nfet_03v3.sym} 1420 -100 0 0 {name=MNB
L=lnb
W=wnb
nf=1
m=1
ad="'int((nf+1)/2) * wnb/nf * 0.18u'"
pd="'2*int((nf+1)/2) * (wnb/nf + 0.18u)'"
as="'int((nf+2)/2) * wnb/nf * 0.18u'"
ps="'2*int((nf+2)/2) * (wnb/nf + 0.18u)'"
nrd="'0.18u / wnb'" nrs="'0.18u / wnb'"
sa=0 sb=0 sd=0
model=nfet_03v3
spiceprefix=X}
C {devices/lab_pin.sym} 1440 -130 0 1 {name=l76 sig_type=std_logic lab=vb}
C {devices/lab_pin.sym} 1400 -100 0 0 {name=l77 sig_type=std_logic lab=vb}
C {devices/lab_pin.sym} 1440 -70 0 1 {name=l78 sig_type=std_logic lab=VSS}
C {devices/lab_pin.sym} 1440 -100 0 1 {name=l79 sig_type=std_logic lab=VSS}
C {symbols/nfet_03v3.sym} 160 -170 0 0 {name=MNI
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
C {devices/lab_pin.sym} 180 -200 0 1 {name=l80 sig_type=std_logic lab=penb}
C {devices/lab_pin.sym} 140 -170 0 0 {name=l81 sig_type=std_logic lab=PROG_EN}
C {devices/lab_pin.sym} 180 -140 0 1 {name=l82 sig_type=std_logic lab=VSS}
C {devices/lab_pin.sym} 180 -170 0 1 {name=l83 sig_type=std_logic lab=VSS}
C {symbols/pfet_03v3.sym} 160 -310 0 0 {name=MPI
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
C {devices/lab_pin.sym} 180 -280 0 1 {name=l84 sig_type=std_logic lab=penb}
C {devices/lab_pin.sym} 140 -310 0 0 {name=l85 sig_type=std_logic lab=PROG_EN}
C {devices/lab_pin.sym} 180 -340 0 1 {name=l86 sig_type=std_logic lab=VDD}
C {devices/lab_pin.sym} 180 -310 0 1 {name=l87 sig_type=std_logic lab=VDD}
C {symbols/ppolyf_u_2k_6p0.sym} 420 -260 0 0 {name=RBL
W=rw
L=rbl_l
model=ppolyf_u_2k_6p0
spiceprefix=X
m=1}
C {devices/lab_pin.sym} 420 -290 0 0 {name=l88 sig_type=std_logic lab=PROG_EN}
C {devices/lab_pin.sym} 420 -230 0 0 {name=l89 sig_type=std_logic lab=blkc}
C {devices/lab_pin.sym} 400 -260 0 0 {name=l90 sig_type=std_logic lab=VSS}
C {symbols/cap_mim_2f0fF.sym} 600 -260 0 0 {name=CBL
W=cbl_w
L=cbl_l
model=cap_mim_2f0_m2m3_noshield
spiceprefix=X
m=1}
C {devices/lab_pin.sym} 600 -290 0 0 {name=l91 sig_type=std_logic lab=blkc}
C {devices/lab_pin.sym} 600 -230 0 0 {name=l92 sig_type=std_logic lab=VDD}
C {symbols/nfet_03v3.sym} 600 -120 0 0 {name=MBR
L=lg
W=2u
nf=1
m=1
ad="'int((nf+1)/2) * 2u/nf * 0.18u'"
pd="'2*int((nf+1)/2) * (2u/nf + 0.18u)'"
as="'int((nf+2)/2) * 2u/nf * 0.18u'"
ps="'2*int((nf+2)/2) * (2u/nf + 0.18u)'"
nrd="'0.18u / 2u'" nrs="'0.18u / 2u'"
sa=0 sb=0 sd=0
model=nfet_03v3
spiceprefix=X}
C {devices/lab_pin.sym} 620 -150 0 1 {name=l93 sig_type=std_logic lab=blkc}
C {devices/lab_pin.sym} 580 -120 0 0 {name=l94 sig_type=std_logic lab=penb}
C {devices/lab_pin.sym} 620 -90 0 1 {name=l95 sig_type=std_logic lab=VSS}
C {devices/lab_pin.sym} 620 -120 0 1 {name=l96 sig_type=std_logic lab=VSS}
C {symbols/nfet_03v3.sym} 1600 -260 0 0 {name=MNR
L=lg
W=2u
nf=1
m=1
ad="'int((nf+1)/2) * 2u/nf * 0.18u'"
pd="'2*int((nf+1)/2) * (2u/nf + 0.18u)'"
as="'int((nf+2)/2) * 2u/nf * 0.18u'"
ps="'2*int((nf+2)/2) * (2u/nf + 0.18u)'"
nrd="'0.18u / 2u'" nrs="'0.18u / 2u'"
sa=0 sb=0 sd=0
model=nfet_03v3
spiceprefix=X}
C {devices/lab_pin.sym} 1620 -290 0 1 {name=l97 sig_type=std_logic lab=vb}
C {devices/lab_pin.sym} 1580 -260 0 0 {name=l98 sig_type=std_logic lab=penb}
C {devices/lab_pin.sym} 1620 -230 0 1 {name=l99 sig_type=std_logic lab=VSS}
C {devices/lab_pin.sym} 1620 -260 0 1 {name=l100 sig_type=std_logic lab=VSS}
C {symbols/nfet_03v3.sym} 760 -170 0 0 {name=MNB1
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
C {devices/lab_pin.sym} 780 -200 0 1 {name=l101 sig_type=std_logic lab=blk1}
C {devices/lab_pin.sym} 740 -170 0 0 {name=l102 sig_type=std_logic lab=blkc}
C {devices/lab_pin.sym} 780 -140 0 1 {name=l103 sig_type=std_logic lab=VSS}
C {devices/lab_pin.sym} 780 -170 0 1 {name=l104 sig_type=std_logic lab=VSS}
C {symbols/pfet_03v3.sym} 760 -310 0 0 {name=MPB1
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
C {devices/lab_pin.sym} 780 -280 0 1 {name=l105 sig_type=std_logic lab=blk1}
C {devices/lab_pin.sym} 740 -310 0 0 {name=l106 sig_type=std_logic lab=blkc}
C {devices/lab_pin.sym} 780 -340 0 1 {name=l107 sig_type=std_logic lab=VDD}
C {devices/lab_pin.sym} 780 -310 0 1 {name=l108 sig_type=std_logic lab=VDD}
C {symbols/nfet_03v3.sym} 920 -170 0 0 {name=MNB2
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
C {devices/lab_pin.sym} 940 -200 0 1 {name=l109 sig_type=std_logic lab=blk}
C {devices/lab_pin.sym} 900 -170 0 0 {name=l110 sig_type=std_logic lab=blk1}
C {devices/lab_pin.sym} 940 -140 0 1 {name=l111 sig_type=std_logic lab=VSS}
C {devices/lab_pin.sym} 940 -170 0 1 {name=l112 sig_type=std_logic lab=VSS}
C {symbols/pfet_03v3.sym} 920 -310 0 0 {name=MPB2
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
C {devices/lab_pin.sym} 940 -280 0 1 {name=l113 sig_type=std_logic lab=blk}
C {devices/lab_pin.sym} 900 -310 0 0 {name=l114 sig_type=std_logic lab=blk1}
C {devices/lab_pin.sym} 940 -340 0 1 {name=l115 sig_type=std_logic lab=VDD}
C {devices/lab_pin.sym} 940 -310 0 1 {name=l116 sig_type=std_logic lab=VDD}
C {symbols/pfet_03v3.sym} 1120 -660 0 0 {name=MPD1a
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
C {devices/lab_pin.sym} 1140 -630 0 1 {name=l117 sig_type=std_logic lab=nand3}
C {devices/lab_pin.sym} 1100 -660 0 0 {name=l118 sig_type=std_logic lab=cmp}
C {devices/lab_pin.sym} 1140 -690 0 1 {name=l119 sig_type=std_logic lab=VDD}
C {devices/lab_pin.sym} 1140 -660 0 1 {name=l120 sig_type=std_logic lab=VDD}
C {symbols/pfet_03v3.sym} 1240 -660 0 0 {name=MPD1b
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
C {devices/lab_pin.sym} 1260 -630 0 1 {name=l121 sig_type=std_logic lab=nand3}
C {devices/lab_pin.sym} 1220 -660 0 0 {name=l122 sig_type=std_logic lab=blk}
C {devices/lab_pin.sym} 1260 -690 0 1 {name=l123 sig_type=std_logic lab=VDD}
C {devices/lab_pin.sym} 1260 -660 0 1 {name=l124 sig_type=std_logic lab=VDD}
C {symbols/pfet_03v3.sym} 1360 -660 0 0 {name=MPD1c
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
C {devices/lab_pin.sym} 1380 -630 0 1 {name=l125 sig_type=std_logic lab=nand3}
C {devices/lab_pin.sym} 1340 -660 0 0 {name=l126 sig_type=std_logic lab=PROG_EN}
C {devices/lab_pin.sym} 1380 -690 0 1 {name=l127 sig_type=std_logic lab=VDD}
C {devices/lab_pin.sym} 1380 -660 0 1 {name=l128 sig_type=std_logic lab=VDD}
C {symbols/nfet_03v3.sym} 1120 -490 0 0 {name=MND1a
L=lg
W=3u
nf=1
m=1
ad="'int((nf+1)/2) * 3u/nf * 0.18u'"
pd="'2*int((nf+1)/2) * (3u/nf + 0.18u)'"
as="'int((nf+2)/2) * 3u/nf * 0.18u'"
ps="'2*int((nf+2)/2) * (3u/nf + 0.18u)'"
nrd="'0.18u / 3u'" nrs="'0.18u / 3u'"
sa=0 sb=0 sd=0
model=nfet_03v3
spiceprefix=X}
C {devices/lab_pin.sym} 1140 -520 0 1 {name=l129 sig_type=std_logic lab=nand3}
C {devices/lab_pin.sym} 1100 -490 0 0 {name=l130 sig_type=std_logic lab=cmp}
C {devices/lab_pin.sym} 1140 -460 0 1 {name=l131 sig_type=std_logic lab=D1_m1}
C {devices/lab_pin.sym} 1140 -490 0 1 {name=l132 sig_type=std_logic lab=VSS}
C {symbols/nfet_03v3.sym} 1120 -390 0 0 {name=MND1b
L=lg
W=3u
nf=1
m=1
ad="'int((nf+1)/2) * 3u/nf * 0.18u'"
pd="'2*int((nf+1)/2) * (3u/nf + 0.18u)'"
as="'int((nf+2)/2) * 3u/nf * 0.18u'"
ps="'2*int((nf+2)/2) * (3u/nf + 0.18u)'"
nrd="'0.18u / 3u'" nrs="'0.18u / 3u'"
sa=0 sb=0 sd=0
model=nfet_03v3
spiceprefix=X}
C {devices/lab_pin.sym} 1140 -420 0 1 {name=l133 sig_type=std_logic lab=D1_m1}
C {devices/lab_pin.sym} 1100 -390 0 0 {name=l134 sig_type=std_logic lab=blk}
C {devices/lab_pin.sym} 1140 -360 0 1 {name=l135 sig_type=std_logic lab=D1_m2}
C {devices/lab_pin.sym} 1140 -390 0 1 {name=l136 sig_type=std_logic lab=VSS}
C {symbols/nfet_03v3.sym} 1120 -290 0 0 {name=MND1c
L=lg
W=3u
nf=1
m=1
ad="'int((nf+1)/2) * 3u/nf * 0.18u'"
pd="'2*int((nf+1)/2) * (3u/nf + 0.18u)'"
as="'int((nf+2)/2) * 3u/nf * 0.18u'"
ps="'2*int((nf+2)/2) * (3u/nf + 0.18u)'"
nrd="'0.18u / 3u'" nrs="'0.18u / 3u'"
sa=0 sb=0 sd=0
model=nfet_03v3
spiceprefix=X}
C {devices/lab_pin.sym} 1140 -320 0 1 {name=l137 sig_type=std_logic lab=D1_m2}
C {devices/lab_pin.sym} 1100 -290 0 0 {name=l138 sig_type=std_logic lab=PROG_EN}
C {devices/lab_pin.sym} 1140 -260 0 1 {name=l139 sig_type=std_logic lab=VSS}
C {devices/lab_pin.sym} 1140 -290 0 1 {name=l140 sig_type=std_logic lab=VSS}
C {symbols/nfet_03v3.sym} 1560 -490 0 0 {name=MND2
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
C {devices/lab_pin.sym} 1580 -520 0 1 {name=l141 sig_type=std_logic lab=dec}
C {devices/lab_pin.sym} 1540 -490 0 0 {name=l142 sig_type=std_logic lab=nand3}
C {devices/lab_pin.sym} 1580 -460 0 1 {name=l143 sig_type=std_logic lab=VSS}
C {devices/lab_pin.sym} 1580 -490 0 1 {name=l144 sig_type=std_logic lab=VSS}
C {symbols/pfet_03v3.sym} 1560 -630 0 0 {name=MPD2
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
C {devices/lab_pin.sym} 1580 -600 0 1 {name=l145 sig_type=std_logic lab=dec}
C {devices/lab_pin.sym} 1540 -630 0 0 {name=l146 sig_type=std_logic lab=nand3}
C {devices/lab_pin.sym} 1580 -660 0 1 {name=l147 sig_type=std_logic lab=VDD}
C {devices/lab_pin.sym} 1580 -630 0 1 {name=l148 sig_type=std_logic lab=VDD}
C {symbols/pfet_03v3.sym} 1120 -860 0 0 {name=MHS
L=lg
W=whs
nf=1
m=1
ad="'int((nf+1)/2) * whs/nf * 0.18u'"
pd="'2*int((nf+1)/2) * (whs/nf + 0.18u)'"
as="'int((nf+2)/2) * whs/nf * 0.18u'"
ps="'2*int((nf+2)/2) * (whs/nf + 0.18u)'"
nrd="'0.18u / whs'" nrs="'0.18u / whs'"
sa=0 sb=0 sd=0
model=pfet_03v3
spiceprefix=X}
C {devices/lab_pin.sym} 1140 -830 0 1 {name=l149 sig_type=std_logic lab=hld}
C {devices/lab_pin.sym} 1100 -860 0 0 {name=l150 sig_type=std_logic lab=nand3}
C {devices/lab_pin.sym} 1140 -890 0 1 {name=l151 sig_type=std_logic lab=VDD}
C {devices/lab_pin.sym} 1140 -860 0 1 {name=l152 sig_type=std_logic lab=VDD}
C {symbols/ppolyf_u_2k_6p0.sym} 1300 -880 0 0 {name=RHL
W=rw
L=rhl_l
model=ppolyf_u_2k_6p0
spiceprefix=X
m=1}
C {devices/lab_pin.sym} 1300 -910 0 0 {name=l153 sig_type=std_logic lab=hld}
C {devices/lab_pin.sym} 1300 -850 0 0 {name=l154 sig_type=std_logic lab=VSS}
C {devices/lab_pin.sym} 1280 -880 0 0 {name=l155 sig_type=std_logic lab=VSS}
C {symbols/cap_mim_2f0fF.sym} 1480 -880 0 0 {name=CHL
W=chl_w
L=chl_l
model=cap_mim_2f0_m2m3_noshield
spiceprefix=X
m=1}
C {devices/lab_pin.sym} 1480 -910 0 0 {name=l156 sig_type=std_logic lab=hld}
C {devices/lab_pin.sym} 1480 -850 0 0 {name=l157 sig_type=std_logic lab=VSS}
C {symbols/nfet_03v3.sym} 1480 -740 0 0 {name=MHR
L=lg
W=2u
nf=1
m=1
ad="'int((nf+1)/2) * 2u/nf * 0.18u'"
pd="'2*int((nf+1)/2) * (2u/nf + 0.18u)'"
as="'int((nf+2)/2) * 2u/nf * 0.18u'"
ps="'2*int((nf+2)/2) * (2u/nf + 0.18u)'"
nrd="'0.18u / 2u'" nrs="'0.18u / 2u'"
sa=0 sb=0 sd=0
model=nfet_03v3
spiceprefix=X}
C {devices/lab_pin.sym} 1500 -770 0 1 {name=l158 sig_type=std_logic lab=hld}
C {devices/lab_pin.sym} 1460 -740 0 0 {name=l159 sig_type=std_logic lab=penb}
C {devices/lab_pin.sym} 1500 -710 0 1 {name=l160 sig_type=std_logic lab=VSS}
C {devices/lab_pin.sym} 1500 -740 0 1 {name=l161 sig_type=std_logic lab=VSS}
C {symbols/nfet_03v3.sym} 1640 -790 0 0 {name=MNH1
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
C {devices/lab_pin.sym} 1660 -820 0 1 {name=l162 sig_type=std_logic lab=hld1}
C {devices/lab_pin.sym} 1620 -790 0 0 {name=l163 sig_type=std_logic lab=hld}
C {devices/lab_pin.sym} 1660 -760 0 1 {name=l164 sig_type=std_logic lab=VSS}
C {devices/lab_pin.sym} 1660 -790 0 1 {name=l165 sig_type=std_logic lab=VSS}
C {symbols/pfet_03v3.sym} 1640 -930 0 0 {name=MPH1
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
C {devices/lab_pin.sym} 1660 -900 0 1 {name=l166 sig_type=std_logic lab=hld1}
C {devices/lab_pin.sym} 1620 -930 0 0 {name=l167 sig_type=std_logic lab=hld}
C {devices/lab_pin.sym} 1660 -960 0 1 {name=l168 sig_type=std_logic lab=VDD}
C {devices/lab_pin.sym} 1660 -930 0 1 {name=l169 sig_type=std_logic lab=VDD}
C {symbols/nfet_03v3.sym} 1800 -790 0 0 {name=MNH2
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
C {devices/lab_pin.sym} 1820 -820 0 1 {name=l170 sig_type=std_logic lab=hold}
C {devices/lab_pin.sym} 1780 -790 0 0 {name=l171 sig_type=std_logic lab=hld1}
C {devices/lab_pin.sym} 1820 -760 0 1 {name=l172 sig_type=std_logic lab=VSS}
C {devices/lab_pin.sym} 1820 -790 0 1 {name=l173 sig_type=std_logic lab=VSS}
C {symbols/pfet_03v3.sym} 1800 -930 0 0 {name=MPH2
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
C {devices/lab_pin.sym} 1820 -900 0 1 {name=l174 sig_type=std_logic lab=hold}
C {devices/lab_pin.sym} 1780 -930 0 0 {name=l175 sig_type=std_logic lab=hld1}
C {devices/lab_pin.sym} 1820 -960 0 1 {name=l176 sig_type=std_logic lab=VDD}
C {devices/lab_pin.sym} 1820 -930 0 1 {name=l177 sig_type=std_logic lab=VDD}
C {symbols/pfet_03v3.sym} 1120 -1300 0 0 {name=MPG1a
L=lg
W=4u
nf=1
m=1
ad="'int((nf+1)/2) * 4u/nf * 0.18u'"
pd="'2*int((nf+1)/2) * (4u/nf + 0.18u)'"
as="'int((nf+2)/2) * 4u/nf * 0.18u'"
ps="'2*int((nf+2)/2) * (4u/nf + 0.18u)'"
nrd="'0.18u / 4u'" nrs="'0.18u / 4u'"
sa=0 sb=0 sd=0
model=pfet_03v3
spiceprefix=X}
C {devices/lab_pin.sym} 1140 -1270 0 1 {name=l178 sig_type=std_logic lab=G1_pm}
C {devices/lab_pin.sym} 1100 -1300 0 0 {name=l179 sig_type=std_logic lab=dec}
C {devices/lab_pin.sym} 1140 -1330 0 1 {name=l180 sig_type=std_logic lab=VDD}
C {devices/lab_pin.sym} 1140 -1300 0 1 {name=l181 sig_type=std_logic lab=VDD}
C {symbols/pfet_03v3.sym} 1120 -1200 0 0 {name=MPG1b
L=lg
W=4u
nf=1
m=1
ad="'int((nf+1)/2) * 4u/nf * 0.18u'"
pd="'2*int((nf+1)/2) * (4u/nf + 0.18u)'"
as="'int((nf+2)/2) * 4u/nf * 0.18u'"
ps="'2*int((nf+2)/2) * (4u/nf + 0.18u)'"
nrd="'0.18u / 4u'" nrs="'0.18u / 4u'"
sa=0 sb=0 sd=0
model=pfet_03v3
spiceprefix=X}
C {devices/lab_pin.sym} 1140 -1170 0 1 {name=l182 sig_type=std_logic lab=n1}
C {devices/lab_pin.sym} 1100 -1200 0 0 {name=l183 sig_type=std_logic lab=hold}
C {devices/lab_pin.sym} 1140 -1230 0 1 {name=l184 sig_type=std_logic lab=G1_pm}
C {devices/lab_pin.sym} 1140 -1200 0 1 {name=l185 sig_type=std_logic lab=VDD}
C {symbols/nfet_03v3.sym} 1240 -1130 0 0 {name=MNG1a
L=lg
W=2u
nf=1
m=1
ad="'int((nf+1)/2) * 2u/nf * 0.18u'"
pd="'2*int((nf+1)/2) * (2u/nf + 0.18u)'"
as="'int((nf+2)/2) * 2u/nf * 0.18u'"
ps="'2*int((nf+2)/2) * (2u/nf + 0.18u)'"
nrd="'0.18u / 2u'" nrs="'0.18u / 2u'"
sa=0 sb=0 sd=0
model=nfet_03v3
spiceprefix=X}
C {devices/lab_pin.sym} 1260 -1160 0 1 {name=l186 sig_type=std_logic lab=n1}
C {devices/lab_pin.sym} 1220 -1130 0 0 {name=l187 sig_type=std_logic lab=dec}
C {devices/lab_pin.sym} 1260 -1100 0 1 {name=l188 sig_type=std_logic lab=VSS}
C {devices/lab_pin.sym} 1260 -1130 0 1 {name=l189 sig_type=std_logic lab=VSS}
C {symbols/nfet_03v3.sym} 1360 -1130 0 0 {name=MNG1b
L=lg
W=2u
nf=1
m=1
ad="'int((nf+1)/2) * 2u/nf * 0.18u'"
pd="'2*int((nf+1)/2) * (2u/nf + 0.18u)'"
as="'int((nf+2)/2) * 2u/nf * 0.18u'"
ps="'2*int((nf+2)/2) * (2u/nf + 0.18u)'"
nrd="'0.18u / 2u'" nrs="'0.18u / 2u'"
sa=0 sb=0 sd=0
model=nfet_03v3
spiceprefix=X}
C {devices/lab_pin.sym} 1380 -1160 0 1 {name=l190 sig_type=std_logic lab=n1}
C {devices/lab_pin.sym} 1340 -1130 0 0 {name=l191 sig_type=std_logic lab=hold}
C {devices/lab_pin.sym} 1380 -1100 0 1 {name=l192 sig_type=std_logic lab=VSS}
C {devices/lab_pin.sym} 1380 -1130 0 1 {name=l193 sig_type=std_logic lab=VSS}
C {symbols/pfet_03v3.sym} 1480 -1300 0 0 {name=MPG2a
L=lg
W=8u
nf=1
m=1
ad="'int((nf+1)/2) * 8u/nf * 0.18u'"
pd="'2*int((nf+1)/2) * (8u/nf + 0.18u)'"
as="'int((nf+2)/2) * 8u/nf * 0.18u'"
ps="'2*int((nf+2)/2) * (8u/nf + 0.18u)'"
nrd="'0.18u / 8u'" nrs="'0.18u / 8u'"
sa=0 sb=0 sd=0
model=pfet_03v3
spiceprefix=X}
C {devices/lab_pin.sym} 1500 -1270 0 1 {name=l194 sig_type=std_logic lab=G2_pm}
C {devices/lab_pin.sym} 1460 -1300 0 0 {name=l195 sig_type=std_logic lab=n1}
C {devices/lab_pin.sym} 1500 -1330 0 1 {name=l196 sig_type=std_logic lab=VDD}
C {devices/lab_pin.sym} 1500 -1300 0 1 {name=l197 sig_type=std_logic lab=VDD}
C {symbols/pfet_03v3.sym} 1480 -1200 0 0 {name=MPG2b
L=lg
W=8u
nf=1
m=1
ad="'int((nf+1)/2) * 8u/nf * 0.18u'"
pd="'2*int((nf+1)/2) * (8u/nf + 0.18u)'"
as="'int((nf+2)/2) * 8u/nf * 0.18u'"
ps="'2*int((nf+2)/2) * (8u/nf + 0.18u)'"
nrd="'0.18u / 8u'" nrs="'0.18u / 8u'"
sa=0 sb=0 sd=0
model=pfet_03v3
spiceprefix=X}
C {devices/lab_pin.sym} 1500 -1170 0 1 {name=l198 sig_type=std_logic lab=BD_DET}
C {devices/lab_pin.sym} 1460 -1200 0 0 {name=l199 sig_type=std_logic lab=penb}
C {devices/lab_pin.sym} 1500 -1230 0 1 {name=l200 sig_type=std_logic lab=G2_pm}
C {devices/lab_pin.sym} 1500 -1200 0 1 {name=l201 sig_type=std_logic lab=VDD}
C {symbols/nfet_03v3.sym} 1600 -1130 0 0 {name=MNG2a
L=lg
W=4u
nf=1
m=1
ad="'int((nf+1)/2) * 4u/nf * 0.18u'"
pd="'2*int((nf+1)/2) * (4u/nf + 0.18u)'"
as="'int((nf+2)/2) * 4u/nf * 0.18u'"
ps="'2*int((nf+2)/2) * (4u/nf + 0.18u)'"
nrd="'0.18u / 4u'" nrs="'0.18u / 4u'"
sa=0 sb=0 sd=0
model=nfet_03v3
spiceprefix=X}
C {devices/lab_pin.sym} 1620 -1160 0 1 {name=l202 sig_type=std_logic lab=BD_DET}
C {devices/lab_pin.sym} 1580 -1130 0 0 {name=l203 sig_type=std_logic lab=n1}
C {devices/lab_pin.sym} 1620 -1100 0 1 {name=l204 sig_type=std_logic lab=VSS}
C {devices/lab_pin.sym} 1620 -1130 0 1 {name=l205 sig_type=std_logic lab=VSS}
C {symbols/nfet_03v3.sym} 1720 -1130 0 0 {name=MNG2b
L=lg
W=4u
nf=1
m=1
ad="'int((nf+1)/2) * 4u/nf * 0.18u'"
pd="'2*int((nf+1)/2) * (4u/nf + 0.18u)'"
as="'int((nf+2)/2) * 4u/nf * 0.18u'"
ps="'2*int((nf+2)/2) * (4u/nf + 0.18u)'"
nrd="'0.18u / 4u'" nrs="'0.18u / 4u'"
sa=0 sb=0 sd=0
model=nfet_03v3
spiceprefix=X}
C {devices/lab_pin.sym} 1740 -1160 0 1 {name=l206 sig_type=std_logic lab=BD_DET}
C {devices/lab_pin.sym} 1700 -1130 0 0 {name=l207 sig_type=std_logic lab=penb}
C {devices/lab_pin.sym} 1740 -1100 0 1 {name=l208 sig_type=std_logic lab=VSS}
C {devices/lab_pin.sym} 1740 -1130 0 1 {name=l209 sig_type=std_logic lab=VSS}
T {BD_DETECT: S = V(RB_TOP) - V(BL) through two switched chains -> comparator -> gated by the blind interval, held for the hold time} -100 -1420 0 0 0.3 0.3 {}
