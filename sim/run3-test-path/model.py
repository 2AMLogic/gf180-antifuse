#!/usr/bin/env python3
"""sim/run3-test-path model.py -- the experiment's shared library.

Bench constants with their provenance (the three "needs findings first"
questions of issue #781: the analog pad cell's leakage, what the test switch
sees during a program pulse, and the test path's own series resistance and
leakage at schematic and post-layout level), the limits each finding is graded
against, and the saved-report loaders. The SPICE deck and `klt sim` request
builders live in the sibling benches.py, the Markdown record renderer in
render.py. The CLI entry point is run_experiment.py, which loads this module
(and benches.py, render.py) via harness.modload and re-exports this surface.
benches.py and render.py import one-way from this module; nothing here
imports them or the CLI.

stdlib only; sim/cell-breakdown-model is used as a library (the terminal-pair
vocabulary, the access-device rating, the batch request policy).
"""

from __future__ import annotations

import gzip
import json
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
BM = load_module(SIM_DIR / "cell-breakdown-model" / "run_experiment.py", "sim_rtp_lib")
PAIRS = BM.M.TERMINAL_PAIRS

EXPERIMENT = "run3-test-path"
ISSUE = 781

fmt = NF.fmt
sci = NF.sci

# ---------------------------------------------------------------------------
# Where the DUT comes from
# ---------------------------------------------------------------------------

NETLISTS = REPO_ROOT / "design" / "netlists"
SCHEMATIC_NETLIST = NETLISTS / "test_path.spice"
PULSE_NETLISTS = ("leg_interlock", "program_leg", "read_leg")
#: The LVS reference of the committed 3 x 3 GDS: the array and its selectors at
#: the geometry actually drawn (layout/array_3x3/README.md). Included as files.
ARRAY_REFERENCE = REPO_ROOT / "layout" / "array_3x3" / "reference.spice"
#: The standard analog pad cell's two clamp diodes, copied verbatim from the
#: pad library (design/hv-pad/hv_pad_path.spice, `std_pad_asig5v`).
PAD_NETLIST = REPO_ROOT / "design" / "hv-pad" / "hv_pad_path.spice"
#: The pad library file the copy is checked against at run time, and the cell.
PDK_IO_SPICE = "libs.ref/gf180mcu_fd_io/spice/gf180mcu_fd_io.spice"
PAD_CELL = "gf180mcu_fd_io__asig_5p0"
#: The extraction of the routed block (layout/test_path/pex).
EXTRACTED = REPO_ROOT / "layout" / "test_path" / "pex" / "extracted.spice"

INPUTS = (SCHEMATIC_NETLIST, ARRAY_REFERENCE, PAD_NETLIST, EXTRACTED,
          *(NETLISTS / f"{name}.spice" for name in PULSE_NETLISTS))


# ---------------------------------------------------------------------------
# The pad cell copy against the pad library
# ---------------------------------------------------------------------------

def _norm(line: str) -> str:
    return " ".join(line.lower().split())


def _block(text: str, subckt: str) -> list[str]:
    """The device lines of one subcircuit, whitespace-normalized and lower-cased."""
    lines, inside = [], False
    for line in NF.logical_lines(text):
        words = line.split()
        if line.lower().startswith(".subckt") and len(words) > 1 and words[1].lower() == subckt:
            inside = True
        elif inside and line.lower().startswith(".ends"):
            break
        elif inside:
            lines.append(_norm(line))
    if not lines:
        raise ValueError(f"{subckt} not found or empty")
    return lines


def library_pad_diodes(pdk_io_text: str) -> dict[str, str]:
    """The pad library's {D2, D3} clamp lines, the pad node renamed `pad`."""
    return {ln.split()[0]: ln.replace("asig5v", "pad") for ln in _block(pdk_io_text, PAD_CELL)
            if ln.split()[0] in ("d2", "d3")}


def copy_pad_diodes() -> dict[str, str]:
    """The committed copy's {D2, D3} lines (design/hv-pad/hv_pad_path.spice, std_pad_asig5v)."""
    return {ln.split()[0]: ln for ln in _block(PAD_NETLIST.read_text(), "std_pad_asig5v")
            if ln.split()[0] in ("d2", "d3")}


def check_pad_copy(pdk_io_text: str) -> None:
    """Fail unless the committed copy is the pad cell's own two pad clamps.

    The library cell also carries a rail-to-rail decoupling diode and capacitor
    that are not on the pad node; the committed copy holds the pad's D2 and D3.
    """
    library, copy = library_pad_diodes(pdk_io_text), copy_pad_diodes()
    if not library or library != copy:
        raise ValueError("design/hv-pad/hv_pad_path.spice no longer matches the pad library's "
                         f"{PAD_CELL}: {copy} against {library}")


# ---------------------------------------------------------------------------
# Bench definition
# ---------------------------------------------------------------------------

#: The seven nfet_06v0 switches of the test path: (tag, instance, pulse-side
#: node, gate node, other node) as the test_path subcircuit names them. The
#: pulse-side node is the bit line BLG_I on every switch but the protected-pad
#: switch, which sits behind the force node BTF.
SWITCHES = (
    ("T", "MTSW", "BLG_I", "G_T", "BTF"),
    ("N", "MNSW", "BLG_I", "G_N", "BTS"),
    ("P", "MPSW", "BTF", "G_P", "BTP"),
    ("S", "MSSW", "BLG_I", "G_S", "VSS"),
    ("A", "MASW", "BLG_I", "G_A", "CAL1"),
    ("B", "MBSW", "BLG_I", "G_B", "CAL2"),
    ("C", "MCSW", "BLG_I", "G_C", "CAL3"),
)
ENABLES = {"T": "TS_EN", "N": "SN_EN", "P": "PT_EN", "S": "CS_EN", "A": "C1_EN", "B": "C2_EN", "C": "C3_EN"}
#: The bit line's own switches in the committed assembly, for comparison:
#: (tag, instance, pulse-side node, gate node, other node).
LINE_SWITCHES = (
    ("RD", "read_leg.XMSW", "blg", "xrd.ron", "xrd.cs"),
    ("PC", "array_3x3.XPC_1", "blg", "xarray.cg_1", "xarray.bl_1"),
)
#: Terminal pairs of a switch, by node role: pulse-side P, gate G, other
#: terminal O, bulk B (VSS). The five an off switch can be overstressed by.
PAIR_NAMES = ("pg", "po", "pb", "og", "ob")
PAIR_TEXT = {"pg": "pulse to gate", "po": "pulse to other terminal", "pb": "pulse to bulk",
             "og": "other terminal to gate", "ob": "other terminal to bulk"}

#: Supply axis of the demo (the repo's +-10 % VDD points).
VDD_V = (2.97, 3.30, 3.63)
#: VPP at the pad: the committed record level (6.0 V, the top of the 6 V
#: device tier) and PR #640's proposed light-load envelope, a stimulus range
#: and not a ratified operating point.
VPP_COMMITTED = 6.0
VPP_ENVELOPE = (9.50, 9.60, 9.85, 10.00)
VPP_V = (VPP_COMMITTED, *VPP_ENVELOPE)
#: Pad-bias axes: the protected analog pad (pad_leak) and the forced read
#: voltage on the force node (path decks).
PAD_V = (0.3, 1.0, 1.8, 2.5, 3.0)
VREAD_V = (0.3, 1.0, 2.0, 3.0, 3.3)
VREAD_REF = 1.0

#: Timing of the shortest SPI pulse: PROG_EN one 20 MHz clock wide.
CLK = 50e-9
T0 = 100e-9            # the pulse starts 100 ns into every deck (supplies settle under uic)
TSTEP = 20e-12
T_SETTLE = 1e-9       # the gate has had this long to fall once PROG_EN rises
T_TAIL = 10e-9
WINDOW = 10e-9        # a pad current is the average over this steady window (benches.mean)
DUMP = 5e-9           # after PROG_EN falls: the charge a held enable lets out (INTEG), then the settled current
T_STOP = T0 + CLK + T_TAIL
RISE_NS = (1.0, 2.0, 5.0, 10.0, 50.0)

#: (MOS section, moscap section, resistor section, diode section) per named
#: process corner. The pad library's diodes carry three sections of their own
#: (typical / ss / ff); fs and sf have none and take the typical one.
DIODE = {"typical": "diode_typical", "ff": "diode_ff", "ss": "diode_ss"}
PROCESS = (("typical", "moscap_typical", "res_typical", "diode_typical"),
           ("ff", "moscap_ff", "res_ff", "diode_ff"),
           ("ss", "moscap_ss", "res_ss", "diode_ss"),
           ("fs", "moscap_ff", "res_ff", "diode_typical"),
           ("sf", "moscap_ss", "res_ss", "diode_typical"))
PAD_PROCESS = tuple(p for p in PROCESS if p[0] in DIODE)
TEMPS = tuple(float(t) for t in C.TEMPS_C)

# ---------------------------------------------------------------------------
# Limits the findings are graded against
# ---------------------------------------------------------------------------

#: spec/cell-candidates.md device table: the 6 V tier of nfet_06v0, applied to
#: every terminal pair (sim/cell-breakdown-model's convention). This is the
#: test switch's RATING ASSUMPTION: it sits on the bit line with the same
#: off-state gate drive as the read leg's isolation switch and the column pass
#: gates, so it carries their tier and nothing wider.
SWITCH_LIMIT_V = BM.M.ACCESS_RATING_V[1]
#: A control gate the on-die interlock has forced off (sw_held).
GATE_LOW_V = 0.30
#: The largest current a held-on force path may carry for the switch to count
#: as off: 0.01 % of the tens of mA a 10 um switch passes at these voltages.
HELD_CURRENT_A = 1e-6
#: Readings at or below this are at the solver's double-precision floor for
#: the pad model's reverse current and are reported as `< 1e-15 A`.
RESOLUTION_A = 1e-15
#: sim/demo-legs-post-layout record 20261201-050946-de604aa: the largest
#: intact-site read current over its 45 corners. The pad's leakage is set
#: against it: a pad that leaks more than the cell cannot read the cell.
INTACT_READ_A = 0.87e-12

# ---------------------------------------------------------------------------
# The path decks' copies
# ---------------------------------------------------------------------------

#: (tag, enabled switches, where the current is read, what the copy measures).
#: Every copy drives its force node at the swept read voltage with PROG_EN low.
PATH_COPIES = (
    ("ts", "T", "blg", "force switch alone (BLG_I returned through an ammeter)"),
    ("sh", "TS", "btf", "calibration short: force switch and short switch in series"),
    ("c1", "TA", "btf", "rung 1: 2 x 4 um, nominal 4 kohm"),
    ("c2", "TB", "btf", "rung 2: 2 x 10 um, nominal 10 kohm"),
    ("c3", "TC", "btf", "rung 3: 2 x 100 um, nominal 100 kohm"),
    ("sn", "TN", "bts", "sense switch behind the force switch (sense node returned through an ammeter)"),
    ("pt", "TP", "blg", "protected-pad switch behind the force switch (force node driven at BTP)"),
    ("fl", "T", "btf", "floor: force switch on, sense and protected pads held at 0 V"),
)
#: Nominal resistance of a rung's body at the typical sheet resistance
#: (2000 ohm/sq, rsh_ppolyf_u_2k_6p0), the schematic's drawn size.
CAL_NOMINAL_OHM = {"c1": 2000.0 * 4.0 / 2.0, "c2": 2000.0 * 10.0 / 2.0, "c3": 2000.0 * 100.0 / 2.0,
                   "sh": 0.0}


@dataclass(frozen=True)
class Deck:
    """One circuit body and its `klt sim` request."""

    kind: str                  # pad | pulse | path
    held: bool = False         # pulse: every enable held high through the pulse
    extracted: bool = False    # path: the post-layout copy of the extraction

    @property
    def name(self) -> str:
        return {"pad": "pad_leak", "path": "path_pex" if self.extracted else "path_sch",
                "pulse": "sw_held" if self.held else "sw_off"}[self.kind]


def plan() -> tuple[Deck, ...]:
    """Every deck of one record, in submission order."""
    return (Deck("pad"), Deck("pulse"), Deck("pulse", held=True), Deck("path"), Deck("path", extracted=True))


# ---------------------------------------------------------------------------
# Statistics
# ---------------------------------------------------------------------------

def rng(values: list[float | None]) -> tuple[float | None, float | None]:
    """(min, max) over the readings that exist; (None, None) when none does."""
    vals = [v for v in values if v is not None]
    return (min(vals), max(vals)) if vals else (None, None)


def argmax(rows, key):
    """The row whose key reading has the largest magnitude (None when no row has one).

    Ties keep the first row, so a synthetic set reads its peak at a known corner.
    """
    best = None
    for row in rows:
        v = row.get(key)
        if v is not None and (best is None or abs(v) > abs(best.get(key))):
            best = row
    return best


def corner_label(process: str, temp_c: float) -> str:
    return f"{process}/{int(round(temp_c))}C"


# ---------------------------------------------------------------------------
# Saved reports
# ---------------------------------------------------------------------------

@dataclass
class Row:
    """One simulated unit: a PVT point at one supply setting."""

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
        return self.values.get(name)


@dataclass
class DeckResult:
    """Every saved report of one deck."""

    name: str
    status: str = "missing"
    jobs: list[dict] = field(default_factory=list)     # [{status, remote, error, file}]
    rows: list[Row] = field(default_factory=list)

    @property
    def unconverged(self) -> list[str]:
        """Corner ids whose operating point ngspice did not converge.

        klt passes such a unit with a `nonconvergence` diagnostic and the
        engine's transient-assisted operating point in place of the DC
        solution: its readings are not evidence.
        """
        return sorted({row.corner_id for row in self.rows if any(code.endswith(":nonconvergence") for code in row.flags)})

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
