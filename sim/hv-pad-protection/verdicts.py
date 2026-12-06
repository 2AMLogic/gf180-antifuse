"""Pass/fail rules for the program-voltage pad-path benches (issue #210).

Pure functions of one corner's measurements, so the rules are unit-tested
without a simulator (tests/test_hv_pad_protection.py) and re-applied to saved
reports by ``run_experiment.py --check``. Every limit below is cited to the
file it comes from; none is chosen to make a result pass.

A violation is a short code. ``rating`` codes mean a device in the path was
stressed past a limit; ``function`` codes mean the path did not do its job
(the cell did not see the intended voltage, or its state is wrong).
"""

from __future__ import annotations

# --- limits, with provenance -------------------------------------------------

# Highest supply corner of the standard I/O cell library
# (libs.ref/gf180mcu_fd_io/lib/gf180mcu_fd_io__*_5v50.lib). The library states
# timing/power corners, not an absolute-maximum; this is the top of the
# characterised range, used as the pad cell's limit.
STD_PAD_MAX_V = 5.5

# ppolyf_u_2k_6p0: "(6.0V area)" is a gate-oxide-area designation, not a
# voltage rating (spec/leg-design-record.md section 3, rating question OPEN).
# Exceeding it is reported as a rating-unverified flag, not a proven failure.
BALLAST_AREA_V = 6.0

# Rated oxide voltage of the cell capacitor per candidate
# (spec/cell-candidates.md), the no-disturb limit for an unprogrammed neighbour.
CAP_RATED_V = {1: 3.3, 2: 6.0, 3: 3.3}

TRIP_I = 1e-6          # A; filament current above this means the cell programmed
INJECT_I = 1e-6        # A; current into a shared rail above this is injection
JUNCTION_I = 1e-6      # A; late-hold junction current above this means it conducts
INTENDED_FRAC = 0.98   # cell must reach this fraction of min(level, V_bd)


def _v(vals: dict, name: str) -> float | None:
    x = vals.get(name)
    return None if x is None else float(x)


def check_corner(kind: str, level: float, vbd: float, cand: int, vals: dict, ballast: bool = False) -> list[str]:
    """Violation codes for one corner.

    kind: ``astd`` (standard pad cell), ``c0`` (bare pad, direct), ``c1``
    (bare pad + on-die ballast), ``cx`` (bare pad + off-die series resistor),
    ``jn`` (cx plus a plate-node junction), ``nb`` (cx with an unprogrammed
    neighbour).  ``ballast``: an on-die ballast is in the path.  level: signed
    pad level [V].
    """
    out: list[str] = []
    lv = abs(level)
    vox = _v(vals, "vox_max")
    ifil = _v(vals, "ifil_max")
    if vox is None or ifil is None:
        return ["no-measurement"]
    tripped = ifil > TRIP_I
    want_trip = lv >= vbd
    if vox < INTENDED_FRAC * min(lv, vbd):
        out.append("function:cell-voltage-short")
    if tripped != want_trip:
        out.append("function:program-state")
    if kind == "astd":
        if (_v(vals, "vpad_max") or 0.0) > STD_PAD_MAX_V:
            out.append("rating:pad-over-5.5V")
        # late-hold current into the shared rails; the peak includes start-up charging
        if max(_v(vals, "idvdd_hold") or 0.0, _v(vals, "idvss_hold") or 0.0) > INJECT_I:
            out.append("rating:rail-injection")
    if (kind == "c1" or ballast) and (_v(vals, "vr_max") or 0.0) > BALLAST_AREA_V:
        out.append("rating:ballast-over-6V-area(open)")
    # Steady-state (late-hold) current: the peak includes C dV/dt of the junction
    # capacitance on the 100 ns edge, which is not conduction.
    ij = _v(vals, "ijn_hold")
    if kind == "jn" and ij is not None and ij > JUNCTION_I:
        out.append("rating:junction-conducts")
    if kind == "nb":
        if (_v(vals, "voxj_max") or 0.0) > CAP_RATED_V[cand]:
            out.append("rating:neighbour-over-cap-rating")
        if (_v(vals, "ifilj_max") or 0.0) > TRIP_I:
            out.append("rating:neighbour-programmed")
    return out


# --- shared-die program path (#797) ---------------------------------------------
# sim/hv-pad-protection/model.py SD_DEVICES names each rated device of the
# shared-die deck; its model class maps to a limit here.

# nfet_06v0 / pfet_06v0: 6.0 V, nfet_10v0_asym / pfet_10v0_asym: 10 V
# (spec/supply-domains-decision.md rows 3-5, "access and pass-gate").
SD_RATING_V = {"nfet_06v0": 6.0, "pfet_06v0": 6.0, "nfet_10v0_asym": 10.0, "pfet_10v0_asym": 10.0}
# Junction deep n-well/p-substrate, diode_dw2ps: `bv` = 30.48 V, a model figure
# with no area scaling behind it (spec/hv-pad-protection-decision.md table).
DW2PS_BV = 30.48
SD_PAIRS = (("ds", 0, 2), ("gs", 1, 2), ("gd", 1, 0), ("gb", 1, 3), ("db", 0, 3), ("sb", 2, 3))
SD_DIODE_CODES = ("rating:junction-conducts", "rating:pad-diode-over-bv")   # the diode's own codes
SD_SHIFT = 0.01        # relative move of a shared measurement that is reported as a shift
SD_SHIFT_FLOOR = 1e-9  # ... once the larger of the two readings exceeds this (solver noise on leakage stays below)
SD_NO_SHIFT = ("ifil_max", "ipad_max", "ijn_max")   # inrush and edge-charging peaks: set by the solver's own time
                                                   # steps, so not compared between the two circuits


def sd_pairs(nodes: tuple) -> list[str]:
    """The distinct terminal pairs of one rated device ``(d, g, s, b)``; a 2-terminal
    device (``g`` None) has one, and a pair whose two terminals are one net carries 0 V."""
    seen, out = set(), []
    for pname, i, j in SD_PAIRS:
        if nodes[1] is None and (i, j) != (0, 2):
            continue
        pair = frozenset((nodes[i], nodes[j]))
        if len(pair) == 2 and pair not in seen:
            seen.add(pair)
            out.append(pname)
    return out


def sd_limit(model: str) -> tuple[float | None, bool]:
    """(limit [V], open?) of a device model: a rated class, the ballast's open area
    designation, or (None, False) for a device this file states no limit for."""
    if model in SD_RATING_V:
        return SD_RATING_V[model], False
    if model == "ppolyf_u_2k_6p0":
        return BALLAST_AREA_V, True
    return None, False


def _tripped(vals: dict) -> bool:
    return (_v(vals, "ifil_max") or 0.0) > TRIP_I


def check_sd_corner(bd: dict, level: float, vbd: float, cand: int, vals: dict, devices: dict) -> list[str]:
    """Violation codes for one corner of a shared-die deck (``sd_*``).

    ``bd``: the bench definition; ``bd["diode"]`` names the pad-diode size or is None.
    ``devices``: ``{tag: (model, terminal nodes)}`` of the rated devices.  The cell's
    two ``function:`` codes and the late-hold junction rule are the per-plate benches'
    own (``check_corner``, as ``cx`` without the diode and ``jn`` with it); the rest
    rate the leg, selector and access devices the shared-die path adds.
    """
    out = check_corner("jn" if bd.get("diode") else "cx", level, vbd, cand, vals)
    if "no-measurement" in out:
        return out
    if bd.get("diode") and (_v(vals, "ddio_max") or 0.0) > DW2PS_BV:
        out.append("rating:pad-diode-over-bv")
    for name in ("voxn_max", "voxc_max"):
        if (_v(vals, name) or 0.0) > CAP_RATED_V[cand]:
            out.append(f"rating:{name[:4]}-over-cap-rating")
    for tag, (model, nodes) in devices.items():
        limit, open_rating = sd_limit(model)
        if limit is None:
            continue
        for pname in sd_pairs(nodes):
            if (_v(vals, f"{tag}_{pname}") or 0.0) > limit:
                out.append("rating:ballast-over-6V-area(open)" if open_rating
                           else f"rating:{tag}_{pname}-over-{limit:g}V")
    return out


def sd_moves(base: dict, diode: dict) -> list[tuple[float, str, float, float]]:
    """``(relative move, name, bare reading, diode reading)`` of every measurement both paired
    decks take that moved at all, largest first.  The peaks of ``SD_NO_SHIFT`` and readings
    under ``SD_SHIFT_FLOOR`` are left out.  A corner that did not converge in either deck has none."""
    if base["status"] != "pass" or diode["status"] != "pass":
        return []
    out = []
    for k, x in base["vals"].items():
        y = diode["vals"].get(k)
        if x is None or y is None or x == y or k in SD_NO_SHIFT:
            continue
        scale = max(abs(x), abs(y))
        if scale > SD_SHIFT_FLOOR:
            out.append((abs(y - x) / scale, k, x, y))
    return sorted(out, reverse=True)


def sd_delta(base: dict, diode: dict) -> list[str]:
    """What the pad diode changed in one paired corner (the same corner with and
    without it).

    ``delta:program-state``: the cell's programmed state differs.  ``delta:new:<code>``:
    a rating or function code the diode circuit has and the bare one lacks (the
    diode's own two codes excepted).  ``delta:shift:<name>``: a measurement both
    decks take that moved by more than ``SD_SHIFT`` -- reported, not by itself a
    failure.
    """
    out = []
    if _tripped(base["vals"]) != _tripped(diode["vals"]):
        out.append("delta:program-state")
    out += [f"delta:new:{c}" for c in diode["codes"] if c not in base["codes"] and c not in SD_DIODE_CODES]
    out += [f"delta:shift:{name}" for rel, name, _x, _y in sd_moves(base, diode) if rel > SD_SHIFT]
    return out


def check_sd_dc(vals: dict, levels: tuple[float, ...]) -> list[str]:
    """Codes for one corner of the DC deck: the pad diode conducting (over ``JUNCTION_I``) at a
    pad level, at either size.  The model's DC reverse current is ``gmin`` x V at every size up to
    ``bv``; the read points past ``bv`` show its breakdown branch and are not graded."""
    return ["rating:pad-diode-conducts-dc"] * bool(
        any((vals.get(f"i_{size}_{vtag(v)}") or 0.0) > JUNCTION_I for size in ("a1", "a1k") for v in levels))


def vtag(v: float) -> str:
    """A voltage as a measurement-name suffix: 7.6 -> ``7p6``."""
    return f"{v:g}".replace(".", "p")


def sd_verdict(paired: list[tuple[dict, dict, list[str]]], dc_conducting: dict[str, set[float]] | None = None
               ) -> tuple[str, list[str], list[str]]:
    """``('compatible' | 'incompatible', reasons, notes)`` over the paired corners of one pad diode.

    Compatible: in every paired corner the programmed state is the bare circuit's and the
    diode circuit adds no rating or function code.  The diode's own late-hold current over
    ``JUNCTION_I`` (``junction-conducts``) or a reverse voltage past its modelled ``bv`` fails the
    verdict.  ``dc_conducting`` (``model.sd_dc_conducting``; None without the DC deck) is the
    sweep's own reading: a late-hold current counts as conduction only where the DC sweep
    conducts at that level, because the transient current also carries the junction's own
    charging tail; such a corner is a note instead.  An empty pairing is not a verdict.
    """
    if not paired:
        return "incompatible", ["no converged corner pairs the two circuits"], []
    reasons, notes = [], []
    changed = [b["cid"] for b, _d, codes in paired if "delta:program-state" in codes]
    if changed:
        reasons.append(f"programmed state differs from the bare circuit in {len(changed)} corner(s): "
                       + ", ".join(changed[:9]) + (" ..." if len(changed) > 9 else ""))
    hold = [d for _b, d, _codes in paired if "rating:junction-conducts" in d["codes"]]
    if dc_conducting is None:
        conducting = hold
    else:
        conducting = [d for d in hold if any(d["level"] in levs for levs in dc_conducting.values())]
    if conducting:
        reasons.append(f"rating:junction-conducts with the diode in {len(conducting)} of {len(paired)} corner(s)")
    if len(hold) - len(conducting):
        notes.append(f"{len(hold) - len(conducting)} corner(s) read a late-hold diode current over "
                     f"{JUNCTION_I:g} A that the DC sweep does not confirm at that level: the junction's "
                     "charging tail, not conduction.")
    n = sum("rating:pad-diode-over-bv" in d["codes"] for _b, d, _codes in paired)
    if n:
        reasons.append(f"rating:pad-diode-over-bv with the diode in {n} of {len(paired)} corner(s)")
    new = sorted({c for _b, _d, codes in paired for c in codes if c.startswith("delta:new:")})
    if new:
        reasons.append("codes the diode circuit adds: " + ", ".join(new))
    if reasons:
        return "incompatible", reasons, notes
    return "compatible", [], notes
