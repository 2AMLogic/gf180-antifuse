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
render.py) via harness.modload and re-exports this surface. benches.py and
render.py import one-way from this module; nothing here imports them or the
CLI.

stdlib only. sim/run3-pad-source-cell is used as a library (the drawn
geometry, its `pad` decks' PVT matrix and timing, the filament quantiles, the
batch request policy), so the PVT points, the cell and the filament draws are
those of the record this experiment extends, identical by construction.
"""

from __future__ import annotations

import gzip
import json
import math
import re
import sys
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path
from typing import NamedTuple

THIS_DIR = Path(__file__).resolve().parent
SIM_DIR = THIS_DIR.parent
REPO_ROOT = SIM_DIR.parent

sys.path.insert(0, str(SIM_DIR))
from harness.modload import load_module  # noqa: E402
from harness import numfmt as NF  # noqa: E402

# The Run 3 pad-source-cell experiment is imported, not copied: its model is
# the record sim/run3-pad-source-cell/records/20261205-053841-8b5a268.md, the
# one this experiment takes its cell, its PVT points and its filament
# distribution from. Its own library (sim/cell-breakdown-model) comes with it.
RPS = load_module(SIM_DIR / "run3-pad-source-cell" / "run_experiment.py", "sim_bd_rps")
RPSM = RPS.M
BM = RPS.BM

EXPERIMENT = "breakdown-detect"
ISSUE = 813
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
    """One circuit body and its `klt sim` request."""

    orient: str                  # bl | pl

    @property
    def kind(self) -> str:
        return "sig"

    @property
    def name(self) -> str:
        return f"sig_{self.orient}"


def plan() -> tuple[Deck, ...]:
    """Every deck of one record, in submission order: the as-wired orientation, then the comparison."""
    return tuple(Deck(o) for o in ORIENTS)


def points(deck: Deck | None = None) -> list[dict[str, float]]:
    """The supply settings of one unit list, in submission order."""
    return [{"vdd": vdd, "vpp": vpp} for vdd in VDD_V for vpp in PAD_V]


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

# One expected coordinate per unit. Corner IDs are display labels in some reports.
UNIT_KEYS = frozenset((p[0], temp, vdd, vpp) for p in PROCESS for temp in TEMPS for vdd in VDD_V for vpp in PAD_V)
MEASUREMENT_NAMES = frozenset(
    f"{tag}_{o.key}_{suffix}"
    for tag, _, _ in copies() for o in OBS
    for suffix in ("pre", *SAMPLE_TAGS, "emn", "emx", "smn", "smx", *(("sav",) if o.unit == "A" else ()))
) | {f"{tag}_{node}" for tag, _, _ in copies() for node in ("vcn", "vcell")}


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

    @property
    def corner(self) -> str:
        return corner_label(self.process, self.temp_c)

    def get(self, name: str) -> float | None:
        value = self.values.get(name)
        return value if value is not None and math.isfinite(value) else None

    @property
    def unit_key(self) -> tuple:
        return self.process, self.temp_c, self.supply.get("vdd"), self.supply.get("vpp")

    @property
    def has_readings(self) -> bool:
        return all(self.get(name) is not None for name in MEASUREMENT_NAMES)


@dataclass
class DeckResult:
    """Every saved report of one deck."""

    name: str
    status: str = "missing"
    jobs: list[dict] = field(default_factory=list)     # [{status, remote, error, file, engine, diagnostics}]
    rows: list[Row] = field(default_factory=list)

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
        counts = Counter(row.unit_key for row in self.rows)
        missing = UNIT_KEYS.difference(counts)
        unexpected = counts.keys() - UNIT_KEYS
        repeated = sum(n - 1 for n in counts.values())
        failed = sum(row.status != "pass" for row in self.rows)
        if missing or unexpected or repeated or failed or not self.ok:
            return (f"{self.name}: {len(self.rows)} reported units of {len(UNIT_KEYS)} expected, "
                    f"{len(missing)} missing, {len(unexpected)} unexpected, {repeated} repeated, "
                    f"{failed} non-passing (deck status {self.status})")
        return None

    @property
    def ok(self) -> bool:
        return bool(self.rows) and self.status in ("pass", "pass_partial") and not self.unconverged


def read_report(path: Path) -> dict:
    if path.suffix == ".gz":
        with gzip.open(path, "rt") as fh:
            return json.load(fh)
    return json.loads(path.read_text())


def report_paths(bdir: Path) -> list[Path]:
    """A deck's saved klt reports; [] when none."""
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
        flags = tuple(sorted(f"{d.get('severity')}:{d.get('code')}" for d in c.get("diagnostics") or [] if d.get("code")))
        out.append(Row(deck, c.get("corner_id", ""), c.get("process", ""), float(c.get("temperature_c", 0.0)),
                       {k.lower(): float(v) for k, v in (c.get("supply_v") or {}).items()},
                       c.get("status", ""), vals, flags))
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
        res.jobs.append({"status": report.get("status", "?"), "remote": env.get("remote"), "error": None,
                         "file": path.name, "engine": env.get("engine_version"),
                         "diagnostics": sorted(f"{d.get('severity')}:{d.get('code')}" for d in report.get("diagnostics") or []
                                               if d.get("code"))})
        res.rows.extend(rows_of(deck, report))
        if report.get("status") not in ("pass", "pass_partial"):
            res.status = report.get("status", "error")
        elif res.status == "missing":
            res.status = report.get("status", "pass")
    err = bdir / "submit-error.txt"
    if err.is_file() and not res.jobs:
        res.jobs.append({"status": "submit-error", "remote": None, "error": err.read_text(), "file": err.name,
                         "engine": None, "diagnostics": []})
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
