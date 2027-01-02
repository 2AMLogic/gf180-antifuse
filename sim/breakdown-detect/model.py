#!/usr/bin/env python3
"""sim/breakdown-detect model.py -- the experiment's shared library.

Bench constants with their provenance (the committed program leg, the
committed selectors and the drawn cell; the assumed filament distribution of
design/breakdown/breakdown_params.spice; the pad ladder within the 9.85 V pin
bound; the timing of the shortest SPI pulse), the observables a detector on
the leg could read, the settling and separation rules the record applies, and
the saved-report loaders. The SPICE deck and `klt sim` request builders live
in the sibling benches.py, the Markdown record renderer in render.py. The CLI
entry point is run_experiment.py, which loads this module (and benches.py,
render.py) via harness.modload. benches.py and
render.py import one-way from this module; nothing here imports them or the
CLI.

stdlib only. sim/run3-pad-source-cell is used as a library (the drawn
geometry, its `pad` decks' PVT matrix and timing, the filament quantiles, the
batch request policy), so the PVT points, the cell and the filament draws are
those of the record this experiment extends, identical by construction.
"""

from __future__ import annotations

import math
import re
import sys
from collections import Counter
from dataclasses import dataclass, field
from itertools import combinations, takewhile
from pathlib import Path
from typing import NamedTuple

THIS_DIR = Path(__file__).resolve().parent
SIM_DIR = THIS_DIR.parent
REPO_ROOT = SIM_DIR.parent

sys.path.insert(0, str(SIM_DIR))
from harness.modload import load_module  # noqa: E402
from harness import klt as K  # noqa: E402
from harness import numfmt as NF  # noqa: E402
from harness import report as R  # noqa: E402

# The Run 3 pad-source-cell experiment is imported, not copied: its model is
# the record sim/run3-pad-source-cell/records/20261205-053841-8b5a268.md, the
# one this experiment takes its cell, its PVT points and its filament
# distribution from. Its own library (sim/cell-breakdown-model) comes with it.
RPS = load_module(SIM_DIR / "run3-pad-source-cell" / "run_experiment.py", "sim_bd_rps")
RPSM = RPS.M
BM = RPS.BM

EXPERIMENT = "breakdown-detect"
ISSUE = 813
CAPTURE_ISSUE = 816
PARENT = 783

fmt = NF.fmt

# ---------------------------------------------------------------------------
# Where the DUT comes from
# ---------------------------------------------------------------------------

NETLISTS = REPO_ROOT / "design" / "netlists"
BD_DIR = BM.BD_DIR
#: The breakdown-augmented wrapper of the selected cell (it includes the three
#: committed cell netlists, the element and the parameter file by itself).
WRAPPERS = BM.M.WRAPPERS
#: The committed blocks of the path, included as files: the program leg (which
#: instantiates `leg_interlock`) and the two selector subcircuits.
LEG_NETLISTS = RPSM.PAD_NETLISTS
SCHEMATIC_CELL = RPSM.SCHEMATIC_CELL
#: The breakdown-detect front end of spec/breakdown-detect-decision.md (issue #815):
#: the committed netlist its `fe` decks attach to the path.
FE_NETLIST = NETLISTS / "bd_detect.spice"
FE815_DECKS = ("fe_det", "fe_lat", "fe_stress")        # the front end's characterization (#815)
CAPTURE_DECKS = ("fe_intact", "fe_idle", "fe_mc")      # what the capture needs stated (#816)
FE_DECKS = FE815_DECKS + CAPTURE_DECKS
#: The LVS reference of the committed 3 x 3 GDS: the drawn geometry of both
#: leaves, read at run time (sim/run3-pad-source-cell's `drawn_geometry`).
LAYOUT_REFERENCE = RPSM.LAYOUT_REFERENCE

INPUTS = (SCHEMATIC_CELL, WRAPPERS, BD_DIR / "af_breakdown.spice", BD_DIR / "breakdown_params.spice",
          LAYOUT_REFERENCE, *(NETLISTS / f"{name}.spice" for name in LEG_NETLISTS))

# ---------------------------------------------------------------------------
# Bench definition
# ---------------------------------------------------------------------------

#: The upper bound at the `VPP` pin (spec/run3-bench-plan.md section 12).
PAD_BOUND_V = 9.85
#: Pad voltage at the pin [V]: the reference record's ladder inside the bound.
PAD_V = tuple(v for v in RPSM.PIN_V if v <= PAD_BOUND_V)
VDD_V = tuple(RPSM.VDD_V)
VDD_NOM = RPSM.VDD_NOM
#: (MOS section, moscap section, resistor section) per named process corner:
#: the five bundles of the reference `pad` decks.
PROCESS = tuple(RPSM.PROCESS)
TEMPS = tuple(float(t) for t in RPSM.TEMPS)

#: Filament draws of the formed copies, in sigmas of the assumed log-normal
#: filament distribution: both 3-sigma quantiles, the median, and the rungs
#: between. `rf = bd_rf_med * exp(bd_rf_sig * z)`, about 1.22 .. 81.7 kohm.
Z_SIGMAS = (-3.0, -2.0, -1.0, 0.0, 1.0, 2.0, 3.0)

#: Drive orientations. ``bl`` is the committed path as wired: the leg's output
#: on `BLG_I`, `PLG_I` at 0 V. ``pl`` is the comparison: the bench puts the
#: leg's output on `PLG_I` and holds `BLG_I` at 0 V. Both take the `ride` gate
#: drive (`VDDH_I = VDD + VPP`), the one that reaches the cell.
ORIENTS = ("bl", "pl")
ORIENT_TEXT = {"bl": "BL-driven, as wired", "pl": "PL-driven, bench swap"}

#: Timing of the shortest SPI pulse: PROG_EN one 20 MHz clock wide. The pad is
#: a DC level and PROG_EN an ideal step (sim/run3-pad-source-cell's pad decks).
T0 = RPSM.T0_PAD               # the step starts 100 ns into every deck (supplies settle under uic)
TRP_PS = RPSM.TRP_PS_PAD       # the PROG_EN rise, 10 ps
TSTEP = RPSM.TSTEP             # 20 ps, the largest step
CLK = RPSM.CLK                 # 50 ns
T_OBS = CLK                    # the observation window: PROG_EN to the deadline
T_EDGE = 10e-9                 # the edge window: the first 10 ns after PROG_EN
T_SET = 40e-9                  # the settled window: 40 .. 50 ns after PROG_EN
T_STOP = T0 + T_OBS + 1e-9
#: Sample instants after PROG_EN [ns]: 0.5 ns at the edge, 1 ns to 6 ns, then
#: 2, 3 and 5 ns to 30 ns and 10 ns to the deadline. This is the time
#: resolution of the settle time and of the first sustained separation.
SAMPLES_NS = (0.5, 1.0, 2.0, 3.0, 4.0, 5.0, 6.0, 8.0, 10.0, 12.0, 15.0, 20.0, 25.0, 30.0, 40.0, 50.0)
DEADLINE_NS = SAMPLES_NS[-1]
#: A current is never a point reading: ngspice's trapezoidal rule rings a
#: source current at the timestep (alternating sign, sim/run3-test-path's
#: finding), so every current reading at an instant is the average over this
#: window ending at the instant, and its settled reading the average over the
#: settled window. A voltage is read at the instant.
AVG_NS = 0.5
#: The measurement suffixes of each side's settled reading: the voltage
#: observables' range over the settled window, the currents' window average.
SETTLED = {"V": ("smn", "smx"), "A": ("sav", "sav")}
#: An intact observable has settled at the earliest sample from which it stays
#: within this fraction of its own edge excursion (the largest distance of the
#: edge window from the deadline value) through the end of the window.
SETTLE_FRACTION = 0.01
#: The switched line's shunt (sim/run3-pad-source-cell's `CP_PAD`, a place-holder, not an extraction).
CP_PAD = RPSM.CP_PAD
#: gmin, the reference `pad` decks' value: the intact floor is the devices' own
#: leakage above 1 pA per node, far below every formed reading.
GMIN = 1e-13
#: At the 9.85 V pin bound this junction conductance contributes at most 9.85 pA
#: per junction across that voltage. The tightest off-current target is 100 nA.
#: One such leakage through a nominal 2 Mohm divider gives about 20 µV against
#: the 150 mV lower trip limit (decision record, sections 5.1 and 6).
FE_GMIN = 1e-12
#: Empirical budgets from the first sharded run: 75 units/job for fe_det (eight
#: full paths/unit), about 110,000 simulated ns/job for latency and stress.
#: A fe_lat unit is 4460 ns, so 225*4460/110000 = 9.1 gives 10 jobs (at most
#: 23 units each). fe_det needs 225/75 = 3 and fe_stress 135*1602/110000 = 2;
#: both use 4. At most 57/23/34 units share a job. With 120 s of overhead,
#: fitting the 3600 s ceiling requires average serial unit times below
#: 61/151/102 s. The per-unit timeout does not guarantee these rates on the
#: Spot fleet. A shard refused by the shared vCPU budget waits for capacity
#: (`capacity_wait_s`); submit one deck at a time so the decks do not compete.
#:
#: The capture decks (issue #816). A fleet job runs its units eight at a time
#: (`worker_max_workers` 8 on a 16-vCPU instance), and every job holds the same
#: 32 vCPU reservation of the shared budget whatever its unit count, so on a
#: full fleet the number of jobs, not their length, is what a campaign waits
#: for. Measured on 2027-01-02 with the decks as committed: an fe_intact unit
#: took 50 to 118 s (mean 66 s, run 20270102-002948-461c815, 225 units in one
#: job of 1927 s) and an fe_idle unit 133 to 191 s (mean 167 s, run
#: 20270101-235009-36f8414, three jobs of 75 units, 1593 to 1708 s). One
#: fe_intact job is more than half the 3600 s ceiling, so it took two, of at
#: most 113 units and about 16 min; fe_idle keeps three. Both then leave the
#: ceiling a factor of 2. fe_intact is now one copy to a unit, 900 units, so it
#: takes eight jobs of at most 113 units: run 20270102-100948-95a875c took 9.2
#: to 17.0 s (mean 11.2 s) a unit and 149 to 209 s a job. fe_mc is 45 settings
#: x MC_N = 900 units a request, 8 jobs of at most 113 units: the same run took
#: 9.3 to 16.3 s (mean 11.5 s) a unit and 146 to 269 s a job. Changing MC_N
#: changes that arithmetic.
FE_HOSTS = {"fe_det": 4, "fe_lat": 10, "fe_stress": 4, "fe_intact": 8, "fe_idle": 3, "fe_mc": 8}
#: Units a fleet job runs at once, and the measured mean seconds a unit above (fe_intact: one copy to a unit).
JOB_WORKERS = 8
CAPTURE_UNIT_S = {"fe_intact": 11.2, "fe_idle": 167.0, "fe_mc": 11.5}
#: The capture decks' shard jobs in flight per request. Launched together, a
#: request's shards share one run-wide `capacity_wait_s` and the refused ones
#: come back `lost_shard`, which is how both campaigns of 2026-12-29 ended
#: (23 jobs at once, 736 vCPU, against a budget with 48 free). Under a cap
#: below the shard count each shard waits on its own budget from the moment it
#: starts launching, and the rest start as earlier ones finish. The cap binds
#: the 8 shards of fe_intact and of each fe_mc request; fe_idle is three jobs. klt lowers
#: the Spot-interruption grace to 300 s under a cap; it is held at the uncapped
#: 1800 s so a relaunched shard is still collected in the same session.
#:
#: Measured on 2027-01-01 with that cap (run 20270101-225759-0d98603, stopped):
#: the fleet admitted 5 of the run's jobs in 29 min, the first of them 16 min
#: after its first launch attempt. The shared budget was the binding bound:
#: 272 vCPU running and 864 vCPU of launch reservations against 1024. klt
#: re-launches a refused shard in three further passes by default, and a shard
#: refused in every pass fails the deck and with it the record. Eight further
#: passes keep each shard asking for up to 90 min.
CAPTURE_BATCH = {"max_concurrent_jobs": 3, "interrupted_grace_s": 1800, "capacity_retries": 8}
#: The first klt release whose client acts on CAPTURE_BATCH: it reads
#: `batch.capacity_retries` from the request, and under a cap it starts each
#: shard's `capacity_wait_s` at that shard's own launch. An earlier client takes
#: the same request without a message and does neither, so a shard whose turn
#: comes after the first 600 s has no wait left and one refusal loses the deck.
CAPTURE_KLT_MIN = (0, 10, 0)
#: What a klt client answers to `--version`; another program's version is not one.
KLT_VERSION = re.compile(r"klt (\d+)\.(\d+)\.(\d+)(\.?(?:dev|a|b|rc)\d+)?")


def capture_client_problem(version: str) -> str | None:
    """Why the client behind this `klt --version` text cannot submit a capture deck; None when it can."""
    need = ".".join(map(str, CAPTURE_KLT_MIN))
    found = KLT_VERSION.match(version)
    if found is None:
        return f"cannot read the klt client's version from {version!r}; the capture decks need klt {need} or later"
    release = tuple(int(x) for x in found.groups()[:3])
    if release < CAPTURE_KLT_MIN or (release == CAPTURE_KLT_MIN and found[4]):   # X.Y.Z.devN precedes X.Y.Z
        return (f"{version} ignores the capture decks' shard retries (`batch.capacity_retries`) and gives a queued "
                f"shard no capacity wait of its own; they need klt {need} or later")
    return None


#: ---- the front end's decks (issue #815) ----
#: The `fe_det` deck's sample instants after PROG_EN [ns]: the blind interval's end and the
#: decision through two clocks of pulse.
FE_SAMPLES_NS = (10.0, 15.0, 20.0, 25.0, 30.0, 35.0, 40.0, 45.0, 50.0, 60.0, 70.0, 80.0, 90.0, 100.0,
                 110.0, 120.0)
FE_DEADLINE_NS = 50.0               # one clock: the decision deadline of the capture
FE_DET_STOP_NS = 120.0                # the pulse's length in fe_det: the decision held through 120 ns
#: The seven step levels (tag, S in V) of the latency instance, by the comment above.
STEP_LEVELS = (("zm3", 4.3693), ("zm2", 4.0713), ("zm1", 3.5914), ("zp0", 2.9159), ("zp1", 2.1200),
               ("zp2", 1.3641), ("zp3", 0.5232))
#: The front end's output: a logic high at or above this fraction of VDD, a low at or below 0.3 V
#: (spec/breakdown-detect-decision.md section 6).
BD_HIGH_FRAC = 0.8
BD_LOW_V = 0.3
# Fixed nominal input load from the pinned TT/25 C/3.30 V Liberty pin capacitances:
# gf180mcu_fd_io__bi_24t/A (0.036972 pF) and gf180mcu_fd_sc_mcu7t5v0__dffq_1/D (0.002361 pF).
FE_LOAD = (0.036972 + 0.002361) * 1e-12
#: The targets of the decision record, section 6.
TRIP_TARGET_V = (0.15, 0.45)        # the trip point's window at every PVT point
TRIP_NOMINAL_V = 0.30
LATENCY_TARGET_NS = 20.0            # from the crossing to BD_DET rising, a crossing after the blind interval
BLIND_TARGET_NS = 30.0              # BD_DET stays low until release, at most 30 ns after PROG_EN
ASSERT_MIN_NS = 100.0               # BD_DET high at least this long once risen, or until PROG_EN falls
IQ_VPP_OFF_MAX = 0.1e-6             # PROG_EN low
IQ_VDD_OFF_MAX = 1.0e-6
IQ_VPP_ON_MAX = 15e-6               # PROG_EN high, intact cell
IQ_VDD_ON_MAX = 50e-6
OFFSET_MAX_V = 0.015                # comparator offset, input-referred
DIVIDER_I_MAX = 6.5e-6              # per chain at the 9.85 V pin
RES_RATING_V = 6.0                  # `ppolyf_u_2k_6p0` area designation, across the body
FET10_RATING_V = 10.0               # `nfet_10v0_asym`
FET6_RATING_V = 6.0                 # `nfet_06v0`
#: The `fe_lat` deck: the front end on ideal sources.
#: The seven step levels of the latency instance
#: are the signature record's formed ballast drops at the 9.85 V pad, typical / 27 C
#: (`20261206-200123-88ec26f`, section 4), the +3-sigma level replaced by the record's
#: binding minimum (fs / 125 C, VDD 2.97 V, VPP 9.5 V), the hardest detection.
FE_T0 = 1e-6                        # PROG_EN rises: the chains have settled from the uic start
FE_SETTLE_NS = 200.0                # after PROG_EN, before the first S step: the taps are at rest
FE_RAMP_K = 0.2e-3                  # V/ns on the trip-point ramp
FE_S_HI = 0.6                       # V: hold and formed-at-enable stimuli
FE_HOLD_OFF_NS = 450.0              # end the hold test by deasserting PROG_EN
FE_LAT_SAMPLE_NS = (tuple(0.5 * i for i in range(1, 41)) + tuple(range(21, 61))
                    + tuple(range(65, 451, 5)))
FE_RAMP_DT_NS = 10
FE_RAMP_SAMPLES_NS = tuple(range(FE_RAMP_DT_NS, 3250 + 1, FE_RAMP_DT_NS))
FE_RAMP_MAX_V = FE_RAMP_K * FE_RAMP_SAMPLES_NS[-1]
# The original 0.52 V bench sampled through 2600 ns. Its saved body identifies
# this grid when re-rendering the published campaign.
FE_RAMP_052_NS = tuple(t for t in FE_RAMP_SAMPLES_NS if t <= 2600)
FE_LAT_STOP_NS = FE_SETTLE_NS + FE_RAMP_SAMPLES_NS[-1] + 10.0
FE_HOLD_SAMPLES_NS = tuple(range(471))
FE_B_SAMPLES_NS = tuple(float(i) for i in range(0, 61)) + tuple(5.0 * i for i in range(13, 41))
#: The `fe_stress` deck: the committed intact path with the front end, two pulses.
FS_T0 = 1e-7                        # first enable
FS_P1_NS = 200.0                    # PROG_EN high
FS_GAP_NS = 1100.0                  # PROG_EN low: the open dividers follow the floating line
FS_P2_NS = 200.0                    # re-enable
FS_OIB_CHG_NS = 1000.0              # end of OI-B precharge (400 ns before re-enable)
FS_OIB_WIN_NS = 1100.0              # start of OI-B stress window (free 9.85 V idle + re-enable)
FS_SAMPLE_NS = tuple(range(0, 201, 2))  # both 200 ns pulses, for time over the poly designation
FS_VPP = ("vdd", 9.5, 9.85)
RES_ELEMENTS = ("rtp1", "rtp2", "rbp", "rtn1", "rtn2", "rbn")
CHAIN_NODES = ("mp", "sdp", "swp", "mn", "sdn", "swn")
FE_EDGE_NS = tuple(range(121))  # first intact pulse: comparator recovery versus blank release


# The capture decks (#816)
#: Their solver options, beside the front end's gmin: the stress deck's itl4 and
#: abstol (record 20261212-044106-664e2b0, 135 of 135 units), rshunt = 1e9 ohm
#: and trtol = 1e5. With rshunt = 1e13 alone, 24 of the 137 units the fleet ran
#: on 2027-01-01 aborted with "timestep too small"; under the stress deck's three
#: options 217 of 225 fe_intact units passed and 8 still aborted (run
#: 20270101-235003-36f8414), 216 of 225 after the VDDH source change (run
#: 20270102-002948-461c815): fewer, never none, and the units moved between runs.
#: The local reproduction of 2027-01-02 (README, "Why the capture decks take the
#: stress deck's solver options") names it: from the PROG_EN edge on, every
#: current that flows only into a capacitance carries the trapezoidal ring, an
#: alternating current that never decays (0.2 to 1 A in the floating cells'
#: `cap_nmos_03v3` branches, 20 uA in the READ_EN source), harmless at a steady
#: step. The first step-size cut the circuit meets, for any reason, changes
#: those currents by their whole amplitude, which is 1000 times their
#: truncation tolerance: every attempt to grow the step fails again and the run
#: ends within a few steps. rshunt = 1e9 alone converged 8 of 8 local units and
#: then lost 5 of 112 on the fleet (run 20270102-042214-5356cfa, stopped): the
#: ring is not damped by a conductance to ground, only the trigger moved.
#: trtol = 1e5 (the default is 7) lifts the truncation tolerance of those
#: currents above their own amplitude; with it the fleet still lost 4 of 225
#: (run 20270102-045807-016003e, mostly -40 C, 22,000 rows to the abort: a
#: Newton iteration that does not converge, on the same currents), and 1 of 113
#: with every copy given its own ideal select, VDDL, READ_EN and PROG_EN sources
#: (run 20270102-052306-eb7751f, on the 1 Mohm copy's own `ecsel1_r1m` branch).
#: One copy to a unit (`fe_mc`) was seen to abort on 0 of 4,500 fleet units of
#: an unpublished run without trtol (20270102-042350-5356cfa). `fe_intact` is
#: one copy to a unit since 2027-01-02 (benches.fe_intact_body, README), the
#: structure that converges; its units join by point when read (rows_of_intact).
#: abstol = 1e-8 A is a convergence tolerance, not a verified error bound: do not
#: read a current of these decks below 10 nA.
CAPTURE_OPTIONS = "rshunt=1e9 itl4=100 abstol=1e-8 trtol=1e5"
FI_PULSE_NS = 500.0                 # fe_intact: PROG_EN high for 10 clk at 20 MHz, past every blank and hold delay
FQ_SETTLED_NS = 50.0                # the uic start (every node at 0 V, supplies at their DC level) has died out
FQ_WATCH_NS = 500.0                 # fe_idle: watched for this long after the pad ramp starts
#: fe_mc's watched pulse: the length of `fe_intact`'s. As first committed it
#: was 200 ns, 4 clk, and the `fe_intact` preview of 2027-01-01 showed the
#: intact cell's `BD_DET` high from 15 to 35 ns until 203 to 379 ns after
#: `PROG_EN` at every converged unit: the whole 200 ns pulse lies inside that
#: window, so a high output in `fe_mc` would not have separated a breakdown
#: from the intact cell's own transient. At 500 ns the intact cell read low at
#: every unit of that preview, which is not on record: `fe_intact` is the
#: control that decides, per point, whether the level at the pulse's end is the
#: filament's.
FM_PULSE_NS = FI_PULSE_NS
MC_N = 20                           # fe_mc: draws per PVT point and pad voltage
MC_SEED = 20261229
#: fe_mc's trip crossing: the ballast drop reaching the nominal trip point of
#: the decision record, section 6 (0.30 V), not the comparator's own, which
#: differs by corner: times read from it are a proxy for that section's latency.
MC_TRIP_V = TRIP_NOMINAL_V
#: fe_intact's copies: the intact cell, and the intact cell beside a resistor across it
#: (the filament median, the +3-sigma filament, and one far above the trip point's range).
FAULTS = (("in", None), ("r10k", 1.0e4), ("r82k", 8.17e4), ("r1m", 1.0e6))
#: One copy to a unit: the shunt is the deck's parameter `rflt` [ohm], which the request sweeps (klt
#: `corners.params`, one row a copy, innermost under process, supplies and temperature: 900 units).
#: The intact copy's value is a teraohm, 10 pA at the pin bound and a thousandth of rshunt: the row cannot
#: remove the element, and at that value the element is not there electrically.
FAULT_AXIS = "rflt"
FAULT_OPEN_OHM = 1e12
FAULT_OHMS = {tag: FAULT_OPEN_OHM if ohms is None else float(ohms) for tag, ohms in FAULTS}
FAULT_TAGS = tuple(FAULT_OHMS)
FAULT_TAG_OF = {ohms: tag for tag, ohms in FAULT_OHMS.items()}
#: fe_idle's copies: the DC pad and the reference record's pin rise times [ps].
IDLE_RAMPS = (("dc", None), *((f"t{ps}", ps) for ps in RPSM.TRP_PS_FIXED))


class TerminalPair(NamedTuple):
    device: str
    model: str
    pins: str
    nodes: tuple[str, str]
    limit: float | None

    @property
    def probe(self) -> str:
        return "_".join(sorted(self.nodes))


def terminal_pairs() -> tuple[TerminalPair, ...]:
    """Read each primitive's pin order from the generated bd_detect subcircuit.
    A None limit marks an unstated rating in the decision record, section 5.4.
    """
    pinouts = {"nfet_10v0_asym": "dgsb", "nfet_06v0": "dgsb", "nfet_03v3": "dgsb",
               "pfet_03v3": "dgsb", "ppolyf_u_2k_6p0": "pns", "cap_mim_2f0_m2m3_noshield": "pn"}
    pairs = []
    for card in FE_NETLIST.read_text().lower().splitlines():
        if not card.startswith("x"):
            continue
        instance, *fields = card.split()
        *nodes, model = takewhile(lambda field: "=" not in field, fields)
        if model not in pinouts:
            raise ValueError(f"{instance}: unknown device model {model}")
        pins = pinouts[model]
        if len(nodes) != len(pins):
            raise ValueError(f"{instance}: unexpected {model} pin count")
        for a, b in combinations(range(len(nodes)), 2):
            if nodes[a] == nodes[b]:  # shorted pins have zero stress
                continue
            pair = pins[a] + pins[b]
            if model == "nfet_10v0_asym":
                # Section 5.4 gives the drain blocking rating. A comparator gate
                # can sit above its drain, outside the switch's blocking case.
                drain_blocking = pair in ("ds", "db") or (pair == "dg" and instance in ("xmxswp", "xmxswn"))
                limit = FET10_RATING_V if drain_blocking else None
            elif model == "ppolyf_u_2k_6p0":
                limit = RES_RATING_V if pair == "pn" else None
            elif model.startswith("cap_mim"):
                limit = None
            else:
                limit = FET6_RATING_V if model == "nfet_06v0" else max(VDD_V)
            pairs.append(TerminalPair(instance[1:], model, pair, (nodes[a], nodes[b]), limit))
    return tuple(pairs)


TERMINALS = terminal_pairs()


class Obs(NamedTuple):
    key: str                # the measurement prefix
    name: str               # the issue's name
    unit: str               # V | A
    where: str              # where it is read
    formed_above: bool      # the side the formed copies are expected on


#: What a detector on the leg could read, as the issue lists it. The current
#: through the leg is read in its two branches: the VPP feed (the pad feed to
#: the whole leg) and the BL branch (the leg's own output).
OBS = (
    Obs("vrbt", "V(RB_TOP)", "V", "the drain of the switch `MSW`, the top of the ballast (`xleg.rb_top`)", False),
    Obs("vbl", "V(BL)", "V", "the leg's BL output, the switched line (`blg`)", False),
    Obs("dsw", "V(VPP) - V(RB_TOP)", "V", "the switch drop, across `MSW`", True),
    Obs("dbal", "V(RB_TOP) - V(BL)", "V", "the ballast drop, across `RB`", True),
    Obs("ivpp", "leg current, VPP feed", "A", "`i(vamm)`: the pad feed to the whole leg, positive into the leg", True),
    Obs("ibl", "leg current, BL branch", "A", "`i(vleg)`: the leg's BL branch, positive out of the leg into the line", True),
)
OBS_UNITS = {o.key: o.unit for o in OBS}
FORMED_ABOVE = {o.key: o.formed_above for o in OBS}

INTACT = "in"


def ztag(z: float) -> str:
    """Stable copy tag for one filament draw: zm3 .. zp3."""
    return f"z{'p' if z >= 0 else 'm'}{abs(int(z))}"


Z_TAGS = tuple(ztag(z) for z in Z_SIGMAS)


def formed_ohms(params: dict) -> dict[str, float]:
    """{copy tag: filament resistance in ohm} of the formed copies."""
    return {ztag(z): RPSM.filament_ohms(z, params) for z in Z_SIGMAS}


def copies() -> tuple[tuple[str, bool, float | None], ...]:
    """(tag, formed, z) of every copy of the path a unit holds: the intact copy, then one formed copy per draw."""
    return ((INTACT, False, None), *((ztag(z), True, z) for z in Z_SIGMAS))


def state(formed: bool, z: float | None = None) -> str:
    """The breakdown wrapper's state of one copy.

    Neither state integrates damage (``dyn=0``): the intact copy holds its
    element inert (``prog=0``) and every formed copy is forced formed
    (``prog=1``) at its filament draw. The breakdown event itself, and its
    timing, are sim/run3-pad-source-cell's; this experiment is the signature
    of the two states.
    """
    if not formed:
        return "bden=1 prog=0 dyn=0"
    return f"bden=1 prog=1 dyn=0 zrf={z:.6f}"


def ttag(ns: float) -> str:
    """Measurement suffix of one sample instant: 0.5 ns -> p0p5, 12 ns -> p12."""
    return "p" + ("%g" % ns).replace(".", "p")


SAMPLE_TAGS = tuple(ttag(s) for s in SAMPLES_NS)
DEADLINE_TAG = SAMPLE_TAGS[-1]


@dataclass(frozen=True)
class Deck:
    """One circuit body and its `klt sim` request: a `sig` deck (an orientation) or an `fe` deck."""

    orient: str = ""             # bl | pl for a sig deck
    fe: str = ""                 # fe_det | fe_lat | fe_stress for a front-end deck

    @property
    def kind(self) -> str:
        return "fe" if self.fe else "sig"

    @property
    def name(self) -> str:
        return self.fe if self.fe else f"sig_{self.orient}"

    @property
    def mc(self) -> bool:
        """A Monte Carlo deck: one request per process bundle, its reports gzipped."""
        return self.fe == "fe_mc"

    @property
    def request_suffixes(self) -> tuple[str, ...]:
        return tuple(f"_{p[0]}" for p in PROCESS) if self.mc else ("",)


def plan() -> tuple[Deck, ...]:
    """The two signature decks followed by the schematic front-end decks."""
    return tuple(Deck(o) for o in ORIENTS) + tuple(Deck(fe=name) for name in FE_DECKS)


def fe_deck(name: str) -> Deck:
    """Look up a planned deck by name."""
    for d in plan():
        if d.name == name:
            return d
    raise KeyError(f"unknown deck {name!r}; choose from {', '.join(d.name for d in plan())}")


def points(deck: Deck | None = None) -> list[dict[str, float]]:
    """The supply settings of one unit list, in submission order.

    The `sig` decks and `fe_det` / `fe_lat` cross VDD with the pad ladder. `fe_stress`
    idles the pad at three voltages: VDD (the leg's own idle floor, the lowest legal pad
    with the leg off), the ladder's low end and the pin bound.
    """
    if deck is not None and deck.name == "fe_stress":
        return [{"vdd": vdd, "vpp": (vdd if vpp == "vdd" else vpp)} for vdd in VDD_V for vpp in FS_VPP]
    return [{"vdd": vdd, "vpp": vpp} for vdd in VDD_V for vpp in PAD_V]


def mc_seed(process: str) -> int:
    """A distinct `monte_carlo.seed` per process bundle: independent sample sets."""
    return MC_SEED + 1000 * [p[0] for p in PROCESS].index(process)


def unit_keys(deck: str | Deck) -> frozenset:
    """The (process, temperature, VDD, VPP) coordinates one deck is expected to report."""
    deck = deck.name if isinstance(deck, Deck) else deck
    keys = ((p[0], temp, s["vdd"], s["vpp"]) for p in PROCESS for temp in TEMPS for s in points(fe_deck(deck)))
    if fe_deck(deck).mc:                                   # one unit per draw
        return frozenset((*key, n) for key in keys for n in range(MC_N))
    return frozenset(keys)


# ---------------------------------------------------------------------------
# Labels
# ---------------------------------------------------------------------------

def corner_label(process: str, temp_c: float) -> str:
    return f"{process}/{int(round(temp_c))}C"


def setting(row) -> str:
    """A unit's setting: its PVT point and its pad voltage."""
    return (f"{row.corner}, VDD {row.supply.get('vdd', 0.0):g} V, VPP {row.supply.get('vpp', 0.0):g} V")


def where(row, tag: str | None = None) -> str:
    """A reading's provenance: the unit's setting and, for a formed copy, its draw."""
    text = setting(row)
    if tag is not None and tag != INTACT:
        text += f", z = {Z_SIGMAS[Z_TAGS.index(tag)]:+g}"
    return text


# ---------------------------------------------------------------------------
# The rules the record applies
# ---------------------------------------------------------------------------

def reading(row, tag: str, o: str, suffix: str) -> float | None:
    """One saved reading of copy ``tag``, observable ``o`` at ``suffix`` (a sample tag, pre, emn, emx, smn, smx, sav)."""
    return row.get(f"{tag}_{o}_{suffix}")


def settled(row, tag: str, o: Obs) -> tuple[float | None, float | None]:
    """(minimum, maximum) of one copy's settled reading of observable ``o`` at one unit: its range over the
    settled window for a voltage, the window average for a current (then both ends are the same)."""
    lo, hi = SETTLED[o.unit]
    return reading(row, tag, o.key, lo), reading(row, tag, o.key, hi)


def ring(row, tag: str, o: Obs) -> float | None:
    """How far one current's extremes over the settled window reach from its window average: the trapezoidal ring."""
    if o.unit != "A":
        return None
    avg, lo, hi = (reading(row, tag, o.key, k) for k in ("sav", "smn", "smx"))
    if avg is None or lo is None or hi is None:
        return None
    return max(abs(lo - avg), abs(hi - avg))


def settled_gap(rows, o: str, above: bool, tags: tuple[str, ...] = Z_TAGS) -> Sep:
    """The separation between the formed and the intact settled readings (see `gap`)."""
    lo, hi = SETTLED[OBS_UNITS[o]]
    return gap(rows, o, lo, hi, above, tags)


def settle_ns(row, o: str) -> float | None:
    """When the intact copy's observable has settled, in ns after PROG_EN.

    The earliest sampled instant from which every later sample lies within
    ``SETTLE_FRACTION`` of the observable's edge excursion from its deadline
    value; the excursion is the largest distance the edge window (its minimum,
    its maximum and the pre-pulse reading) reaches from that value. None when
    a reading the rule needs is missing or the observable never settles inside
    the window.
    """
    dead = reading(row, INTACT, o, DEADLINE_TAG)
    far = [reading(row, INTACT, o, k) for k in ("pre", "emn", "emx")]
    if dead is None or any(v is None for v in far):
        return None
    band = SETTLE_FRACTION * max(abs(v - dead) for v in far)
    out = None
    for s in reversed(SAMPLES_NS):
        v = reading(row, INTACT, o, ttag(s))
        if v is None:
            return None
        if abs(v - dead) > band:
            break
        out = s
    return out


class Edge(NamedTuple):
    value: float | None      # the reading that binds its side
    at: str                  # the unit setting (and the draw, for a formed copy) it was read at


class Sep(NamedTuple):
    """The signed separation between two sides of one observable."""

    value: float | None      # positive when a threshold exists between the sides for every reading compared
    intact: Edge
    formed: Edge


def _side(rows, tags, o: str, suffix: str, pick) -> Edge:
    """The extreme reading of one side over ``rows`` x ``tags`` and where it was read.

    A side with one missing reading has no edge: the extreme of the readings
    that remain would be a verdict on evidence nobody measured.
    """
    best: tuple[float, str] | None = None
    for row in rows:
        for tag in tags:
            v = reading(row, tag, o, suffix)
            if v is None:
                return Edge(None, "-")
            if best is None or pick(v, best[0]):
                best = (v, where(row, tag))
    return Edge(*best) if best is not None else Edge(None, "-")


def gap(rows, o: str, lo: str, hi: str, above: bool, tags: tuple[str, ...] = Z_TAGS) -> Sep:
    """The signed separation between the formed and the intact readings, over ``rows``.

    ``lo`` and ``hi`` name the reading of each side's edge: a sample tag for
    both (the separation at that instant), or ``smn`` / ``smx`` for the settled
    window. A formed-above observable separates by its formed minimum over the
    intact maximum, a formed-below one by its intact minimum over the formed
    maximum; ``value`` is positive when a threshold exists between the two
    sides for every unit and every draw of ``rows``, and the two edges name
    the readings that bind. A missing reading gives a None value.
    """
    if above:
        formed = _side(rows, tags, o, lo, lambda v, b: v < b)
        intact = _side(rows, (INTACT,), o, hi, lambda v, b: v > b)
    else:
        intact = _side(rows, (INTACT,), o, lo, lambda v, b: v < b)
        formed = _side(rows, tags, o, hi, lambda v, b: v > b)
    value = None if formed.value is None or intact.value is None else (
        formed.value - intact.value if above else intact.value - formed.value)
    return Sep(value, intact, formed)


def corner_separates(row, o: str, tags: tuple[str, ...] = Z_TAGS) -> bool | None:
    """Whether one unit's intact settled reading and its formed settled readings are disjoint.

    None when a reading the rule needs is missing (no verdict, never a pass).
    """
    sep = settled_gap([row], o, FORMED_ABOVE[o], tags)
    return None if sep.value is None else sep.value > 0


def sustained(gaps: list[float | None]) -> int | None:
    """The first index of ``gaps`` from which every later gap is positive; None when there is none or a gap is missing."""
    if any(g is None for g in gaps):
        return None
    return next((k for k in range(len(gaps)) if all(g > 0 for g in gaps[k:])), None)


class Timing(NamedTuple):
    settled: Sep
    threshold: float | None
    first: float | None
    gaps: list[float | None]  # pointwise gaps, independent of the fixed threshold


def fixed_timing(rows, o: str, tags: tuple[str, ...] = Z_TAGS) -> Timing:
    """Test the reported settled midpoint against both edges at every remaining sample."""
    above = FORMED_ABOVE[o]
    sep = settled_gap(rows, o, above, tags)
    samples = [gap(rows, o, t, t, above, tags) for t in SAMPLE_TAGS]
    gaps = [s.value for s in samples]
    if sep.value is None or sep.value <= 0:
        return Timing(sep, None, None, gaps)
    lo, hi = sorted((sep.intact.value, sep.formed.value))
    midpoint = (lo + hi) / 2
    # Use the same numeric setting for the printed threshold and its timing test.
    threshold = float(f"{midpoint:.7g}")
    if not lo < threshold < hi:
        threshold = midpoint
    if not lo < threshold < hi:
        return Timing(sep, None, None, gaps)
    margins = []
    for sample in samples:
        if sample.value is None:
            margins.append(None)
            continue
        lower, upper = (sample.intact, sample.formed) if above else (sample.formed, sample.intact)
        margins.append(min(threshold - lower.value, upper.value - threshold))
    k = sustained(margins)
    return Timing(sep, threshold, SAMPLES_NS[k] if k is not None else None, gaps)


def earliest_sustained(rows, o: str, tags: tuple[str, ...] = Z_TAGS) -> tuple[float | None, list[float | None]]:
    """First sample of fixed-threshold validity and the separate pointwise gap series."""
    timing = fixed_timing(rows, o, tags)
    return timing.first, timing.gaps


# ---------------------------------------------------------------------------
# Saved reports
# ---------------------------------------------------------------------------

MEASUREMENT_NAMES = frozenset(
    f"{tag}_{o.key}_{suffix}"
    for tag, _, _ in copies() for o in OBS
    for suffix in ("pre", *SAMPLE_TAGS, "emn", "emx", "smn", "smx", *(("sav",) if o.unit == "A" else ()))
) | {f"{tag}_{node}" for tag, _, _ in copies() for node in ("vcn", "vcell")}
#: The measurements each front-end deck expects of every unit (benches.py writes them).
FE_DET_NAMES = frozenset(
    f"{tag}_{n}" for tag, _, _ in copies()
    for n in ("bd_pre", *(f"bd_{ttag(s)}" for s in FE_SAMPLES_NS), "bd_mn30", "bd_mx30", "bd_mn100", "bd_mx100",
             "dbal_50", "ivpp_pre", "ivpp_sav", "ivdd_pre", "ivdd_sav"))
FE_DET_NAMES |= frozenset(f"in_{node}_{ttag(t)}" for node in ("cmp", "blk", "edge") for t in FE_EDGE_NS)
FE_DET_NAMES |= {"in_chp", "in_chn", "in_chp_off", "in_chn_off"}
FE_LAT_NAMES = frozenset(
    {"r_vdd", "r_vpp", "r_bl", "h_seen_pre", "h_seen_end",
     *(f"r_{q}_{ttag(s)}" for s in (0, *FE_RAMP_SAMPLES_NS) for q in ("cmp", "d"))}
    | {f"l_{z}_bd_{ttag(s)}" for z, _ in STEP_LEVELS for s in (0, *FE_LAT_SAMPLE_NS)}
    | {f"h_bd_{ttag(s)}" for s in FE_HOLD_SAMPLES_NS}
    | {f"b_{q}_{ttag(s)}" for q in ("bd", "blk") for s in FE_B_SAMPLES_NS}
    | {"b_bd_off"})
FE_LAT_052_NAMES = FE_LAT_NAMES.difference(
    f"r_{q}_{ttag(t)}" for t in FE_RAMP_SAMPLES_NS if t > FE_RAMP_052_NS[-1] for q in ("cmp", "d"))
FE_STRESS_NAMES = frozenset(
    ("iq_vpp", "iq_vdd", "ion_vpp", "ion_vdd", "bd_pre_mx", "bd_p1_mx", "bd_p2_mx", "bd_off_mx", "vdd_mx",
     *(f"{op}_{p.probe}" for p in TERMINALS for op in ("min", "max")),
     *(f"{k}_p{w}_{op}" for k in RES_ELEMENTS for w in (1, 2) for op in ("min", "max")),
     *(f"{k}_s{w}_{ttag(t)}" for k in RES_ELEMENTS for w in (1, 2) for t in FS_SAMPLE_NS),
     *(f"{k}_idle" for k in RES_ELEMENTS),
     *(f"in_pre_{n}" for n in ("rb_top", "bl", *CHAIN_NODES)),
     "oib_pre_vpp", *(f"oib_pre_{n}" for n in CHAIN_NODES),
     *(f"oib_{op}_{p.probe}" for p in TERMINALS for op in ("min", "max")),
     *(f"oib_{k}_{op}" for k in RES_ELEMENTS for op in ("min", "max")),
     *(f"oib_{k}_s_{ttag(t)}" for k in RES_ELEMENTS for t in FS_SAMPLE_NS),
     "vddf_max", "pen_max"))
STAMPS = ("last", "first")
#: fe_mc's stamps: `bd` the model's state crossing 0.5 (the rupture), `hi` the output high, `hd` the output
#: high after the rupture, `tr` the ballast drop at the nominal trip point, `ht` the output high after it.
MC_STAMPS = ("bd", "hi", "hd", "tr", "ht")
#: fe_intact reads one copy a unit, under the copy tag `in` (benches.fe_intact_body): the readings of the
#: unit's own copy, the intact cell with or without its shunt. A point's four units are joined under the
#: copy prefixes of model.FAULTS by rows_of_intact, the shape the record reads.
FE_INTACT_READINGS = ("pre_mx", "mx_after", "mx_end", "mn_end", "det_end", "dbal_end", *(f"hi_{s}" for s in STAMPS))
FE_INTACT_UNIT_NAMES = frozenset(f"in_{n}" for n in FE_INTACT_READINGS)
FE_INTACT_NAMES = frozenset(f"{tag}_{n}" for tag, _ in FAULTS for n in FE_INTACT_READINGS)
FE_IDLE_NAMES = frozenset(
    f"{tag}_{n}" for tag, _ in IDLE_RAMPS for n in ("mx", "vpp_end", "rbt_end", *(f"hi_{s}" for s in STAMPS)))
FE_MC_NAMES = frozenset(
    ("pre_mx", "det_end", "cmp_end", "dbal_end", "st_end", "ubd", "zrf",
     *(f"{k}_{s}" for k in MC_STAMPS for s in STAMPS)))
EXPECTED_NAMES = {"fe_intact": FE_INTACT_NAMES, "fe_idle": FE_IDLE_NAMES, "fe_mc": FE_MC_NAMES,
                  "sig": MEASUREMENT_NAMES, "fe_det": FE_DET_NAMES, "fe_lat": FE_LAT_NAMES, "fe_stress": FE_STRESS_NAMES}


def expected_names(deck: str | Deck) -> frozenset:
    """The measurement names every unit of a deck must carry."""
    deck = deck.name if isinstance(deck, Deck) else deck
    return EXPECTED_NAMES["sig"] if deck.startswith("sig_") else EXPECTED_NAMES[deck]


@dataclass
class Row:
    """One simulated unit: a PVT point at one supply setting, holding every copy."""

    deck: str
    corner_id: str
    process: str
    temp_c: float
    supply: dict[str, float]
    status: str
    values: dict[str, float | None]
    flags: tuple[str, ...] = ()      # klt diagnostics of the unit, as `<severity>:<code>`
    ramp_samples_ns: tuple = FE_RAMP_SAMPLES_NS
    sample: int | None = None        # the draw's index in a Monte Carlo deck
    units: int = 1                   # simulated units this row joins: a fe_intact line joins one a copy

    @property
    def corner(self) -> str:
        return corner_label(self.process, self.temp_c)

    def get(self, name: str) -> float | None:
        value = self.values.get(name)
        return value if value is not None and math.isfinite(value) else None

    @property
    def unit_key(self) -> tuple:
        key = self.process, self.temp_c, self.supply.get("vdd"), self.supply.get("vpp")
        return key if self.sample is None else (*key, self.sample)

    @property
    def required_names(self) -> frozenset:
        if self.deck == "fe_lat" and self.ramp_samples_ns == FE_RAMP_052_NS:
            return FE_LAT_052_NAMES
        return expected_names(self.deck)

    @property
    def has_readings(self) -> bool:
        return all(self.get(name) is not None for name in self.required_names)


@dataclass
class DeckResult:
    """Every saved report of one deck."""

    name: str
    status: str = "missing"
    jobs: list[dict] = field(default_factory=list)     # [{status, remote, error, file, engine, diagnostics}]
    rows: list[Row] = field(default_factory=list)
    solver_options: str = ""            # .options from the saved front-end body at render time

    @property
    def flagged(self) -> list[Row]:
        """The units that carry an engine diagnostic, with its code."""
        return [row for row in self.rows if row.flags]

    @property
    def unconverged(self) -> list[str]:
        """Corner ids whose operating point ngspice did not converge.

        klt passes such a unit with a `nonconvergence` diagnostic and the
        engine's transient-assisted operating point in place of the DC one:
        its readings are not evidence.
        """
        return sorted({row.corner_id for row in self.rows if any(code.endswith(":nonconvergence") for code in row.flags)})

    def matrix_problem(self) -> str | None:
        """Identify a missing, repeated, unexpected or unsuccessful unit before pooling rows."""
        keys = unit_keys(self.name)
        counts = Counter(row.unit_key for row in self.rows)
        missing = keys.difference(counts)
        unexpected = counts.keys() - keys
        repeated = sum(n - 1 for n in counts.values())
        failed = sum(row.status != "pass" for row in self.rows)
        if missing or unexpected or repeated or failed or not self.ok:
            return (f"{self.name}: {len(self.rows)} reported units of {len(keys)} expected, "
                    f"{len(missing)} missing, {len(unexpected)} unexpected, {repeated} repeated, "
                    f"{failed} non-passing (deck status {self.status})")
        return None

    @property
    def ok(self) -> bool:
        return bool(self.rows) and self.status in ("pass", "pass_partial") and not self.unconverged


read_report = R.read_report
report_paths = R.report_paths


MC_ID = re.compile(r"/mc(\d+)(/|$)")


def _corner_row(deck: str, c: dict, settings: dict | None = None) -> Row:
    """One reported corner as a row; ``settings`` adds to its supply settings (a swept parameter's value)."""
    vals: dict[str, float | None] = {}
    for m in c.get("measurements") or []:
        v = m.get("value")
        vals[m["name"].lower()] = None if v is None else float(v)
    flags = tuple(sorted(f"{d.get('severity')}:{d.get('code')}" for d in c.get("diagnostics") or [] if d.get("code")))
    supply = {k.lower(): float(v) for k, v in (c.get("supply_v") or {}).items()}
    supply.update(settings or {})
    return Row(deck, c.get("corner_id", ""), c.get("process", ""), float(c.get("temperature_c", 0.0)),
               supply, c.get("status", ""), vals, flags,
               sample=int(mc.group(1)) if (mc := MC_ID.search(c.get("corner_id") or "")) else None)


def rows_of(deck: str, report: dict) -> list[Row]:
    return [_corner_row(deck, c) for c in report.get("corners") or []]


def rows_of_intact(deck: str, report: dict) -> list[Row]:
    """fe_intact's units joined by PVT point and pad voltage: one row a point, holding every copy's readings.

    One copy to a unit: a unit's copy is the one whose shunt the request gave
    it, the value klt echoes in the corner's ``params`` under FAULT_AXIS. The
    four units of a point are the copies of FAULTS; their readings, read
    under the copy tag ``in``, are joined under each copy's own prefix, the
    shape the record reads. A row passes when its four units do: a unit that
    did not pass leaves its status in the row, a missing one leaves the row
    ``incomplete`` and without its copy's readings, and each is refused before
    a record is written. A unit whose shunt names no copy is kept as it read,
    under the copy tag, and fails the matrix check as a repeated point.
    """
    joined: dict[tuple, Row] = {}
    ids: dict[tuple, dict[str, str]] = {}
    out: list[Row] = []
    for c in report.get("corners") or []:
        params = {k.lower(): float(v) for k, v in (c.get("params") or {}).items()}
        ohms = params.get(FAULT_AXIS)
        unit = _corner_row(deck, c, {FAULT_AXIS: ohms} if ohms is not None else None)
        tag = FAULT_TAG_OF.get(ohms)
        key = unit.process, unit.temp_c, unit.supply.get("vdd"), unit.supply.get("vpp")
        if tag is None:
            out.append(unit)
            continue
        prefix = f"{FAULT_TAGS[0]}_"
        readings = {f"{tag}_{n.removeprefix(prefix)}" if n.startswith(prefix) else n: v for n, v in unit.values.items()}
        if key not in joined:
            joined[key] = Row(deck, "", unit.process, unit.temp_c,
                              {k: v for k, v in unit.supply.items() if k != FAULT_AXIS}, "pass", readings,
                              unit.flags, units=1)
            ids[key] = {tag: unit.corner_id}
            out.append(joined[key])
            if unit.status != "pass":
                joined[key].status = unit.status
            continue
        row = joined[key]
        if tag in ids[key]:
            row.status = row.status if row.status != "pass" else "repeated"
        row.values.update(readings)
        row.flags = tuple(sorted(set(row.flags) | set(unit.flags)))
        row.units += 1
        ids[key][tag] = unit.corner_id
        if unit.status != "pass":
            row.status = unit.status
    for key, row in joined.items():
        row.corner_id = ", ".join(ids[key][tag] for tag in FAULT_TAGS if tag in ids[key])
        if row.units != len(FAULT_TAGS) and row.status == "pass":
            row.status = "incomplete"
    return out


def job_metadata(report: dict | None) -> dict:
    """A detector job's fields beyond the common ones: the report-level diagnostic codes and the simulated
    netlist's hash (``saved_results`` checks it against ``body.spice`` before a render); for a submit error,
    no engine and no diagnostics."""
    if report is None:
        return {"engine": None, "diagnostics": []}
    return {"netlist_sha256": (report.get("environment") or {}).get("netlist_sha256"),
            "diagnostics": sorted(f"{d.get('severity')}:{d.get('code')}" for d in report.get("diagnostics") or []
                                  if d.get("code"))}


def load_deck(deck: str, bdir: Path) -> DeckResult:
    """Collect a deck's saved reports; a submit error is carried, not raised. fe_intact's units are joined by point."""
    suffixes = fe_deck(deck).request_suffixes
    decoder = rows_of_intact if deck == "fe_intact" else rows_of
    return R.load_deck_reports(DeckResult(deck), bdir, decoder, suffixes=suffixes, job_metadata=job_metadata)


def job_ids(res: DeckResult) -> list[str]:
    return K.remote_job_ids(j.get("remote") for j in res.jobs)


def runner_versions(res: DeckResult) -> list[str]:
    return K.remote_runner_versions(j.get("remote") for j in res.jobs)
