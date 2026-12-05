#!/usr/bin/env python3
"""sim/run3-pad-source-cell model.py -- the experiment's shared library.

Bench constants with their provenance (the drawn cell geometry is read from
the LVS reference of the committed GDS, PR #640's bench placeholders, the
timing of the shortest SPI pulse), the filament / pin / rise-time ladders, the
limits each finding is graded against, the statistical helpers (Wilson
interval, latch classification, completion time) and the saved-report loaders.
The SPICE deck and `klt sim` request builders live in the sibling benches.py,
the Markdown record renderer in render.py. The CLI entry point is
run_experiment.py, which loads this module (and benches.py, render.py) via
harness.modload and re-exports this surface, so consumers keep loading
run_experiment.py as the library. benches.py and render.py import one-way
from this module; nothing here imports them or the CLI.

stdlib only; sim/cell-breakdown-model is used as a library (the terminal-pair
vocabulary, the access-device rating, the batch request policy).
"""

from __future__ import annotations

import gzip
import json
import math
import re
import sys
from dataclasses import dataclass, field
from pathlib import Path

THIS_DIR = Path(__file__).resolve().parent
SIM_DIR = THIS_DIR.parent
REPO_ROOT = SIM_DIR.parent

sys.path.insert(0, str(SIM_DIR))
from harness import corners as C  # noqa: E402
from harness.modload import load_module  # noqa: E402
from harness import numfmt as NF  # noqa: E402

# The cell-level bench library of sim/cell-breakdown-model is imported, not
# copied: the terminal-pair names, the access-device rating and the batch
# request policy are therefore identical by construction.
BM = load_module(SIM_DIR / "cell-breakdown-model" / "run_experiment.py", "sim_rps_lib")
PAIRS = BM.M.TERMINAL_PAIRS
ACCESS_PAIRS = BM.M.ACCESS_PAIRS

EXPERIMENT = "run3-pad-source-cell"
ISSUE = 770

fmt = NF.fmt
sci = NF.sci

# ---------------------------------------------------------------------------
# Where the DUT comes from
# ---------------------------------------------------------------------------

#: The LVS reference of the committed 3 x 3 GDS: the array's own topology with
#: its two leaves at the geometry actually drawn (layout/array_3x3/README.md,
#: "The nine sites"). Parsed at run time, never hand-copied.
LAYOUT_REFERENCE = REPO_ROOT / "layout" / "array_3x3" / "reference.spice"
SCHEMATIC_CELL = REPO_ROOT / "design" / "netlists" / "cell_candidate1.spice"
LEAVES = {"gmin": "cell_candidate1", "g2x": "cell_candidate1_Amin_G2x"}
GEOMS = tuple(LEAVES)

# The committed blocks the pad-path decks are built from (included as files).
PAD_NETLISTS = ("leg_interlock", "program_leg", "ls_hv06", "pg_n06")


def parse_layout_reference(text: str) -> dict[str, dict[str, float | str]]:
    """Drawn geometry per leaf off an LVS reference netlist.

    ``{leaf: {"access_model", "wacc", "lacc", "cap_model", "wcap", "lcap"}}``
    for every ``.subckt`` that holds a ``cap_*`` capacitor: a leaf is one
    access device and one capacitor, in metres. A subcircuit holding a
    capacitor but no single access device raises ValueError, so a redrawn
    leaf cannot be mistaken for the old one; blocks with no capacitor (the
    selectors, the array) are not leaves and are skipped.
    """
    out: dict[str, dict[str, float | str]] = {}
    name: str | None = None
    for line in NF.logical_lines(text):
        if line.lower().startswith(".subckt"):
            name = line.split()[1]
            out[name] = {}
        elif line.lower().startswith(".ends"):
            name = None
        elif name is not None:
            parts = line.split()
            if len(parts) > 5 and parts[5].startswith("nfet_"):
                kv = dict(p.split("=", 1) for p in parts[6:] if "=" in p)
                out[name].update(access_model=parts[5], wacc=NF.spice_num(kv["W"]), lacc=NF.spice_num(kv["L"]))
            elif len(parts) > 3 and parts[3].startswith("cap_"):
                kv = dict(p.split("=", 1) for p in parts[4:] if "=" in p)
                out[name].update(cap_model=parts[3], wcap=NF.spice_num(kv["c_width"]), lcap=NF.spice_num(kv["c_length"]))
    leaves = {}
    for sub, geo in out.items():
        if "cap_model" not in geo:
            continue
        missing = {"access_model", "wacc", "lacc", "wcap", "lcap"} - set(geo)
        if missing:
            raise ValueError(f"{sub}: a capacitor but no {'/'.join(sorted(missing))} in the LVS reference")
        leaves[sub] = geo
    return leaves


def drawn_geometry() -> dict[str, dict[str, float | str]]:
    """The two leaves of the committed 3 x 3 array at their drawn geometry."""
    parsed = parse_layout_reference(LAYOUT_REFERENCE.read_text())
    missing = [leaf for leaf in LEAVES.values() if leaf not in parsed]
    if missing:
        raise ValueError(f"{LAYOUT_REFERENCE} has no subcircuit {missing}")
    return {tag: parsed[leaf] for tag, leaf in LEAVES.items()}


def schematic_access_w() -> float:
    """The access width the schematic netlist instantiates (its placeholder default)."""
    return BM.CHAR.parse_defaults(SCHEMATIC_CELL)["wacc"]


def breakdown_params() -> dict:
    """breakdown_params.spice, parsed with its provenance labels ({} on a failed check)."""
    params, err = BM.CHECK.parse_params((BM.BD_DIR / "breakdown_params.spice").read_text())
    if err:
        raise RuntimeError(f"breakdown_params.spice fails its provenance checks: {err}")
    return params


def filament_z(rf_ohm: float, params: dict) -> float:
    """Filament draw ``zrf`` at which the element's filament is ``rf_ohm``."""
    return math.log(rf_ohm / params["bd_rf_med"]["value"]) / params["bd_rf_sig"]["value"]


def filament_ohms(z: float, params: dict) -> float:
    return params["bd_rf_med"]["value"] * math.exp(params["bd_rf_sig"]["value"] * z)


# ---------------------------------------------------------------------------
# Bench definition
# ---------------------------------------------------------------------------

#: Access-width sets. ``drawn`` is the committed GDS (read at run time);
#: ``bench030`` is PR #640's endpoint bench, whose ``wacc=0.30u`` is the
#: schematic netlist's own placeholder default.
ACCESS_SETS = ("bench030", "drawn")


def access_widths() -> dict[str, float]:
    return {"bench030": schematic_access_w(), "drawn": float(drawn_geometry()["gmin"]["wacc"])}


#: Drive orientations of the one cell. ``pl`` is PR #640's endpoint bench (the
#: pad drives PL through the ballast, BL = 0, WL a static bias); ``bl`` is the
#: committed BL-driven demo (the pad drives BL, PL = 0) under the ``ride`` gate
#: drive, the one that reaches the cell (WL = VDD + VPP).
ORIENTS = ("pl", "bl")
VDD_NOM = 3.3

#: Pin ladder at the ballast input [V]: PR #640's proposed loaded-VPP envelope
#: (9.50 .. 9.85 V) with its 10.0 V clamp. The envelope is PROPOSED and parked;
#: the ladder is a stimulus range, not a ratified operating point.
PIN_V = (9.50, 9.60, 9.65, 9.75, 9.85, 10.00)
PIN_HOLD_REF = 9.85      # PR #640's hold case (top of its range)
PIN_END_REF = 9.65       # PR #640's 50 ns upper endpoint (bottom of the 99.9 % range)
PIN_END_CONTROL = 9.50   # PR #640's negative control at quantile 0.999
PIN_PAD_END = (9.50, 9.60, 9.65)   # the pad-path endpoint decks: the proposed envelope's lower half
WL_V = (3.3, 5.0)        # static WL in the pl orientation: the bench bias and the 5.0 V VDDH_I question
VDD_V = (2.97, 3.30, 3.63)   # the pad-path decks' supply axis (the repo's +-10 % VDD points)

#: PR #640 bench placeholders (spec text of PR #640 @ 610dbbcd, sections 1.4, 2.3, 3.4):
#: the ballast model's extreme values as ideal resistors, the shunt and the
#: intact-cell leakage allowance. None is an extraction.
RB_MIN = 5476.0          # ohm, ff / 125 C: the hold cases (maximum current)
RB_MAX = 10610.0         # ohm, ss / -40 C: the endpoint cases (slowest rise)
CP_QUAL = 100e-15        # F, supplier qualification shunt (hold cases)
CP_ENDPOINT = 75e-15     # F, the selected-plate allocation (endpoint cases)
ILEAK = 10e-6            # A, intact-cell DC load place-holder
CP_PAD = 100e-15         # F, the same qualification shunt on the switched line of the pad-path decks

#: Timing of the shortest SPI pulse: PULSE_WIDTH = 1 clk at 20 MHz.
CLK = 50e-9
T0 = 1e-9                # the edge starts 1 ns into every cell deck (PR #640)
T0_PAD = 100e-9          # the pad-path decks: 100 ns for the supplies to settle under uic
TSTEP = 20e-12
T_SOFT = 0.5e-9         # the hold decks bring their sources up from zero over this time (see benches.py)
T_TAIL = 9e-9            # simulated past the deadline, to time late completions
T_DEADLINE = CLK         # after the edge onset (51 ns absolute in the cell decks: PR #640's read instant)
ST_SAMPLES_NS = (44.0, 46.0, 48.0, 49.0, 49.5, 50.0, 50.5, 51.0, 52.0, 53.0, 54.0, 55.0, 58.0)
ST_EARLY_NS = (20.0, 25.0, 30.0, 35.0, 40.0)   # added on the pad-path decks (no leakage drop)
RISE_SAMPLES_NS = (1.0, 2.0, 3.0, 5.0, 8.0, 12.0, 20.0, 30.0)

#: Rise time of the voltage at the ballast input [ps]: PR #640's 10 ps edge,
#: the 3 ns of its review finding, and the rungs between.
TRP_PS_FIXED = (10, 100, 300, 1000, 2000, 3000, 5000)
TRP_PS_MC = (10, 1000, 3000)
TRP_PS_PAD = 10          # the PROG_EN edge of the pad-path decks
TRP_PS_HOLD = 10

#: Fixed Weibull quantile of the endpoint decks: the 99.9 % cell of PR #640.
Q_HI = 0.999
VBD_EBD = 1.125e9        # PR #640's sensitivity point: 9.0 V at 1 us over the 8.0 nm oxide

#: Filament ladder of the hold decks, in sigmas of the assumed filament
#: distribution (``z_of_1ohm`` is the 1 ohm forced short of PR #640's hold case).
Z_SIGMAS = (-10.0, -8.0, -6.0, -5.0, -4.0, -3.0, -2.0, -1.0, 0.0)


def z_grid(params: dict) -> tuple[float, ...]:
    return (filament_z(1.0, params),) + Z_SIGMAS


def ztag(z: float) -> str:
    """Stable instance tag for one filament draw."""
    return f"z{z:+.4f}".replace("+", "p").replace("-", "m").replace(".", "")


@dataclass(frozen=True)
class Deck:
    """One circuit body and its `klt sim` request(s)."""

    kind: str                  # hold | end | pad
    orient: str = ""           # pl | bl (cell decks)
    access: str = ""           # bench030 | drawn
    geom: str = ""             # gmin | g2x
    pin: float | None = None   # V at the ballast input (endpoint decks)
    mc: bool = False           # Monte Carlo over the breakdown quantile
    formed: bool = False       # pad decks: forced-formed filament

    @property
    def t0(self) -> float:
        return T0_PAD if self.kind == "pad" else T0

    @property
    def artifacts(self) -> bool:
        """Whether the runner returns each unit's deck and ngspice log.

        Kept for the deterministic hold and pad-path decks (675 units); not
        for the endpoint decks and the Monte Carlo decks, whose 1,260
        corners and 13,500 samples are evidenced by their reports (every
        measurement of every unit) -- the per-unit logs would be tens of
        thousands of stored objects, as in sim/programming-yield.
        """
        return self.kind in ("hold", "pad") and not self.mc

    @property
    def name(self) -> str:
        vpin = f"_v{('%g' % self.pin).replace('.', 'p')}" if self.pin is not None else ""
        parts = [self.kind, self.orient, self.access, self.geom, vpin.lstrip("_")]
        if self.mc:
            parts.insert(1, "mc")
        if self.kind == "pad":
            parts = ["pad", "mc" if self.mc else "", "hold" if self.formed else "end"]
        return "_".join(p for p in parts if p)


def plan() -> tuple[Deck, ...]:
    """Every deck of one record, in submission order.

    The 0.30 um ``bench030`` width is PR #640's own: it is run only where it
    replicates a published number (the PL-driven hold and endpoint). The
    Monte Carlo decks run the drawn ``Gmin`` leaf: ``af_breakdown`` has no area
    dependence (sim/programming-yield/README.md), and the fixed-quantile
    decks carry both leaves, so ``G2x`` would repeat ``Gmin`` sample for sample.
    """
    out = [Deck("hold", orient=o) for o in ORIENTS]
    out.append(Deck("end", orient="pl", access="drawn", geom="gmin", pin=PIN_END_REF, mc=True))
    out.append(Deck("pad", formed=False, mc=True))
    for o in ORIENTS:
        for a in (ACCESS_SETS if o == "pl" else ("drawn",)):
            for g in GEOMS:
                for pin in (PIN_END_CONTROL, PIN_END_REF):
                    out.append(Deck("end", orient=o, access=a, geom=g, pin=pin))
    out += [Deck("pad", formed=False), Deck("pad", formed=True)]
    return tuple(out)


# ---------------------------------------------------------------------------
# Limits the findings are graded against
# ---------------------------------------------------------------------------

#: spec/cell-candidates.md device table: the 6 V tier of the access nfet_06v0,
#: applied to every terminal pair (sim/cell-breakdown-model's convention).
ACCESS_LIMIT_V = BM.M.ACCESS_RATING_V[1]
#: PR #640 @ 610dbbcd, section 3.4 "Proposed mandatory switched load". PROPOSED,
#: in a parked PR: not on main and not a limit of the pad-fed die.
HOLD_BUDGET_A = 270e-6
#: spec/leg-design-record.md section 2: the ballast-sizing target, assumed.
I_TARGET_MAX_A = 1e-3

#: PR #640 @ 610dbbcd and its Judge review of 2026-12-02: the numbers this
#: experiment reproduces or refutes, at the bench's own 0.30 um access width.
PR640 = {
    "hold_supply_a": 263.897e-6,     # record 20261202-194750-cf2ff73, WL = 3.3 V, ff/ff, -40 C
    "hold_cn_v": 8.40465,            # Judge review, item 3: CN of the same case
    "drawn_hold_supply_a": 307.583e-6,   # Judge review, item 1: wacc = 0.42 um, ff/ff, -40 C
    "endpoint_10ps": "30/30",        # record 20261202-194750-cf2ff73: 9.65 V / 0.999 / 75 fF
    "endpoint_3ns": "0/30",          # Judge review, item 2: the same, pin rise 3 ns
}

# ---------------------------------------------------------------------------
# Corners and Monte Carlo
# ---------------------------------------------------------------------------

#: (MOS section, moscap section, resistor section) per named process corner:
#: PR #640's five MOS/moscap pairs, with the ballast's resistor section paired
#: the same way for the pad-path decks.
PROCESS = (("typical", "moscap_typical", "res_typical"), ("ff", "moscap_ff", "res_ff"),
           ("ss", "moscap_ss", "res_ss"), ("fs", "moscap_ff", "res_ff"), ("sf", "moscap_ss", "res_ss"))
TEMPS = tuple(float(t) for t in C.TEMPS_C)

MC_N = 100
MC_SEED = 20261205
MC_VARY = "mismatch"     # klt's seed mechanism; the gf180 device mismatch switch stays 0
UB_FLOOR = 1e-6
LATCHED, INTACT = 0.99, 0.01
CONF_Z = 1.959964        # 95 % two-sided


def proc_seed(proc: str) -> int:
    """A distinct monte_carlo.seed per process corner (independent sample sets)."""
    return MC_SEED + 1000 * [p[0] for p in PROCESS].index(proc)


def corner_label(process: str, temp_c: float) -> str:
    return f"{process}/{int(round(temp_c))}C"


# ---------------------------------------------------------------------------
# Statistical helpers
# ---------------------------------------------------------------------------


def wilson(k: int, n: int, z: float = CONF_Z) -> tuple[float, float]:
    """Two-sided Wilson score interval for k / n."""
    if n == 0:
        return (float("nan"), float("nan"))
    p = k / n
    d = 1 + z * z / n
    c = (p + z * z / (2 * n)) / d
    h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return (max(0.0, c - h), min(1.0, c + h))


def classify(st: float | None) -> str:
    """'ok' (latched), 'fail' (intact) or 'inconclusive' for one state reading."""
    if st is None:
        return "inconclusive"
    if st >= LATCHED:
        return "ok"
    if st <= INTACT:
        return "fail"
    return "inconclusive"


def latch_time(samples: list[tuple[float, float | None]]) -> float | None:
    """First time the state reaches LATCHED, linearly interpolated between the
    bracketing samples; None when it never does. ``samples`` are (time, st) in
    time order."""
    prev_t, prev_st = None, None
    for t, st in samples:
        if st is None:
            continue
        if prev_t is not None and prev_st < LATCHED <= st:
            return prev_t + (LATCHED - prev_st) / (st - prev_st) * (t - prev_t)
        if prev_t is None and st >= LATCHED:
            return t
        prev_t, prev_st = t, st
    return None


def rel_dev(x: float, ref: float) -> float:
    return abs(x - ref) / abs(ref) if ref else float("inf")


# ---------------------------------------------------------------------------
# Saved reports
# ---------------------------------------------------------------------------

_MC_RE = re.compile(r"/mc(\d+)(/|$)")


@dataclass
class Row:
    """One simulated unit: a PVT point, or one Monte Carlo sample of one."""

    deck: str
    corner_id: str
    process: str
    temp_c: float
    supply: dict[str, float]
    status: str
    values: dict[str, float | None]
    mc: int | None = None

    @property
    def corner(self) -> str:
        return corner_label(self.process, self.temp_c)

    def get(self, name: str) -> float | None:
        return self.values.get(name)


@dataclass
class DeckResult:
    """Every saved report of one deck (one for a plain deck, one per process
    corner for a Monte Carlo deck)."""

    name: str
    status: str = "missing"
    jobs: list[dict] = field(default_factory=list)     # [{status, remote, error, file}]
    rows: list[Row] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return bool(self.rows) and self.status in ("pass", "pass_partial")


def read_report(path: Path) -> dict:
    if path.suffix == ".gz":
        with gzip.open(path, "rt") as fh:
            return json.load(fh)
    return json.loads(path.read_text())


def report_paths(bdir: Path) -> list[Path]:
    """A deck's saved klt reports (plain, or gzipped for a Monte Carlo deck); [] when none."""
    if not bdir.is_dir():
        return []
    return sorted(p for p in bdir.iterdir() if re.fullmatch(r"report.*\.json(\.gz)?", p.name))


def rows_of(deck: str, report: dict) -> list[Row]:
    out = []
    for c in report.get("corners") or []:
        vals: dict[str, float | None] = {}
        for m in c.get("measurements") or []:
            v = m.get("value")
            vals[m["name"].lower()] = None if v is None else float(v)
        mc = _MC_RE.search(c.get("corner_id") or "")
        out.append(Row(deck, c.get("corner_id", ""), c.get("process", ""), float(c.get("temperature_c", 0.0)),
                       {k.lower(): float(v) for k, v in (c.get("supply_v") or {}).items()},
                       c.get("status", ""), vals, int(mc.group(1)) if mc else None))
    return out


def load_deck(deck: str, bdir: Path) -> DeckResult:
    """Collect a deck's saved reports; a submit error is carried, not raised."""
    res = DeckResult(deck)
    for path in report_paths(bdir):
        try:
            report = read_report(path)
        except (OSError, ValueError) as exc:
            res.jobs.append({"status": "unreadable", "remote": None, "error": str(exc), "file": path.name})
            res.status = "error"
            continue
        env = report.get("environment") or {}
        res.jobs.append({"status": report.get("status", "?"), "remote": env.get("remote"),
                         "error": None, "file": path.name, "engine": env.get("engine_version")})
        res.rows.extend(rows_of(deck, report))
        if report.get("status") not in ("pass", "pass_partial"):
            res.status = report.get("status", "error")
        elif res.status == "missing":
            res.status = report.get("status", "pass")
    err = bdir / "submit-error.txt"
    if err.is_file() and not res.jobs:
        res.jobs.append({"status": "submit-error", "remote": None, "error": err.read_text(), "file": err.name})
        res.status = "submit-error"
    return res


def job_ids(res: DeckResult) -> list[str]:
    out = []
    for j in res.jobs:
        remote = j.get("remote") or {}
        jid = remote.get("job_id") or remote.get("batch_job_id")
        fleet = remote.get("fleet") if isinstance(remote, dict) else None
        if isinstance(fleet, list):
            for shard in fleet:
                if isinstance(shard, dict) and shard.get("job_id") and shard["job_id"] not in out:
                    out.append(shard["job_id"])
        if jid and jid not in out:
            out.append(jid)
    return out


def runner_versions(res: DeckResult) -> list[str]:
    out = []
    for j in res.jobs:
        remote = j.get("remote") or {}
        fleet = remote.get("fleet") if isinstance(remote, dict) else None
        shards = [s for s in (fleet or []) if isinstance(s, dict)] if isinstance(fleet, list) else [remote]
        for shard in shards:
            v = shard.get("runner_klt_version") if isinstance(shard, dict) else None
            if v and v not in out:
                out.append(v)
    return out
