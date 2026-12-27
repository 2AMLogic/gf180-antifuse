"""Compact macro programming yield: the arithmetic between a recorded damage
curve and a per-cell probability. Stdlib only; no simulator, no randomness of
its own beyond the seeded Monte Carlo it is asked for.

The recorded campaign (``run_experiment.py``) holds the #925 bench's pulse for
1 s and reads, at command widths from the accepted edge, the addressed cell's
oxide voltage and the damage its median instance accumulates under the
committed constants. Everything here turns those readings into
yield-against-width curves under the E0 variants and the ``beta`` and ``gamma``
sensitivities #922 names. Every probability is conditional on the assumed
constants of ``design/breakdown/breakdown_params.spice``.
"""

from __future__ import annotations

import math
import random
import sys
from dataclasses import dataclass
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO_ROOT = HERE.parents[1]
sys.path.insert(0, str(REPO_ROOT / "sim"))
from harness.modload import load_module  # noqa: E402

OX = load_module(REPO_ROOT / "scripts" / "breakdown_oxide_model.py", "breakdown_oxide_model")
CANDIDATE = 1
LN2 = math.log(2.0)

#: Quantile of the time to breakdown read as "programmed": #922's 99.99 %.
Q_TAIL = 0.9999
#: E0 cases: the committed median field, 2 MV/cm above it, and variant B
#: (re-anchored so the model median at the assumed 1 V/s ramp equals S1 typ).
E0_CASES = ("nominal", "E0+2", "variant B")
#: gamma in decades per MV/cm: the committed value, #922's 3.27 and its 4.
GAMMA_DEC = (3.0, 3.27, 4.0)
#: Weibull shapes: the committed defect value and the intrinsic value #922 compares.
BETAS = (1.5, 3.2)
#: Widths the curves are read at: the protocol's 1 us to 100 s.
PROTOCOL_WIDTHS_S = (1e-6, 1e-5, 1e-4, 1e-3, 1e-2, 1e-1, 1.0, 10.0, 100.0)
#: Monte Carlo draws per corner and shape.
MC_N = 1000
MC_SEED = 20261227
CONF_Z = 1.959964  # 95 % two-sided
#: A model probability in this band is compared with a Monte Carlo frequency.
RESOLVABLE = (0.02, 0.98)


def gamma_from_decades(decades: float) -> float:
    return decades * math.log(10.0) / OX.MVCM


def committed_decades() -> float:
    return OX.dec(OX.GAMMA)


def model(e0_case: str, beta: float, gamma_dec: float | None = None):
    """The Candidate 1 oxide model of one E0 case, shape and gamma.

    ``gamma_dec`` ``None`` is the committed value. Variant B is re-anchored at
    whatever gamma it is given, as #922's figures are.
    """
    gamma = OX.GAMMA if gamma_dec is None else gamma_from_decades(gamma_dec)
    base = OX.model(CANDIDATE, "ext", gamma=gamma)
    if e0_case == "nominal":
        m = base
    elif e0_case == "E0+2":
        m = OX.replace(base, e0=OX.E0 + 2 * OX.MVCM)
    elif e0_case == "variant B":
        m = OX.variant_b(CANDIDATE)
        m = OX.replace(m, gamma=gamma)
        # The anchor puts the median at the ramp; redo it at this gamma.
        m = reanchor(m)
    else:
        raise ValueError(e0_case)
    return OX.replace(m, beta=beta)


def reanchor(m):
    """Variant B's E0 for ``m``'s gamma: the median breaks at R_S1 on S1 typ."""
    c = OX.CANDS[CANDIDATE]
    e_typ = (c["s1"][0] - m.voff) / m.tox
    k = OX.RAMP_S1 / m.tox
    return OX.replace(m, e0=e_typ - math.log(m.gamma * k * OX.TREF) / m.gamma)


def tq(u: float, beta: float) -> float:
    """The damage at which an instance of uniform draw ``u`` initiates."""
    return (-math.log(1.0 - u) / LN2) ** (1.0 / beta)


def initiate(damage: float, beta: float) -> float:
    """P(initiate by the time the median instance's damage reaches ``damage``)."""
    if damage <= 0:
        return 0.0
    return 1.0 - math.exp(-LN2 * damage**beta)


def tail_time(v_ox: float, m, q: float = Q_TAIL) -> float:
    """Seconds of ``v_ox`` across the oxide after which fraction ``q`` have initiated."""
    return m.lifetime(v_ox, q, OX.A0)


def rate(v_ox: float, m) -> float:
    """The deck's E-model rate of the median instance at ``v_ox``."""
    e = (v_ox - m.voff) / m.tox
    return math.exp(min(m.gamma * (e - m.e0), 50.0)) / OX.TREF


def wilson(k: int, n: int, z: float = CONF_Z) -> tuple[float, float]:
    if n == 0:
        return (float("nan"), float("nan"))
    p = k / n
    d = 1 + z * z / n
    c = (p + z * z / (2 * n)) / d
    h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return (max(0.0, c - h), min(1.0, c + h))


def zero_failure_n(p: float, z: float = CONF_Z) -> float:
    """Trials whose Wald half-width at ``p`` reaches ``1 - p``: #922's 38,400."""
    return z * z * p / (1 - p)


def loglinear_integral(t1: float, r1: float, t2: float, r2: float) -> float:
    """Damage over [t1, t2] with ln rate linear in time (exact for an exponential)."""
    if t2 <= t1:
        return 0.0
    if r1 <= 0 or r2 <= 0:
        return 0.5 * (r1 + r2) * (t2 - t1)
    if r1 == r2:
        return r1 * (t2 - t1)
    return (r2 - r1) * (t2 - t1) / math.log(r2 / r1)


def reconstruct(times, voltages, m) -> list[float]:
    """Damage of the median instance from oxide voltage samples, by log-linear
    interpolation of the rate between them. The integral before the first
    sample is left out: the plate is clamped low until the edge."""
    out, acc = [], 0.0
    prev_t, prev_r = None, None
    for t, v in zip(times, voltages):
        r = rate(v, m)
        if prev_t is not None:
            acc += loglinear_integral(prev_t, prev_r, t, r)
        out.append(acc)
        prev_t, prev_r = t, r
    return out


def extend(damage_1s: float, v_ss: float, width_s: float, m, t_1s: float = 1.0) -> float:
    """Damage at a width beyond the recorded pulse: the settled rate from 1 s on."""
    if width_s <= t_1s:
        raise ValueError("extend() is for widths beyond the recorded pulse")
    return damage_1s + (width_s - t_1s) * rate(v_ss, m)


def scale_e0(damage: float, m_from, m_to) -> float:
    """The same stress history under another E0 at the same gamma: a scale."""
    if m_from.gamma != m_to.gamma:
        raise ValueError("E0 scaling holds at one gamma")
    return damage * math.exp(-m_from.gamma * (m_to.e0 - m_from.e0))


@dataclass(frozen=True)
class Corner:
    process: str
    temp: int
    vdd: float
    vpp: float

    @property
    def name(self):
        return f"{self.process} {self.temp:g} {self.vdd:g} {self.vpp:g}"


def corner_seed(corner: Corner) -> str:
    """A distinct Monte Carlo seed per corner, so corners are independent samples.

    A string of the base seed and every corner field: no two corners can give
    the same one, and ``random.Random`` seeds from a string deterministically.
    """
    return f"{MC_SEED}/{corner.process}/{corner.temp:g}/{corner.vdd:g}/{corner.vpp:g}"


def draws(corner: Corner, beta: float, n: int = MC_N) -> list[float]:
    """``n`` initiation damages ``tq`` for the corner's seed."""
    rng = random.Random(corner_seed(corner))
    return [tq(rng.random(), beta) for _ in range(n)]


def mc_frequency(tqs: list[float], damage: float | None) -> tuple[int, int]:
    """``(successes, trials)`` of one corner at one damage; ``None`` damage is no trial."""
    if damage is None:
        return (0, 0)
    return (sum(t <= damage for t in tqs), len(tqs))
