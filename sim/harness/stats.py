"""Shared statistics for the sim experiments' Monte Carlo records.

One binomial Wilson score interval and the one confidence multiplier behind
it, so a change to the endpoint clipping, the empty-sample answer, or the
default level is a single edit for every record that presents the interval.
Each experiment's ``model.py`` imports both names and exposes them as its own
(``M.wilson``, ``M.CONF_Z``), which is where its renderer and its runner's
facade look them up.  Committed ``records/`` text is write-once evidence and
must re-render byte-identically, so the order of the floating-point
operations below is part of the contract, not a style choice.
"""

from __future__ import annotations

import math

#: Normal quantile of the 95 % two-sided interval (sim/README.md, "Statistical convention").
CONF_Z = 1.959964


def wilson(k: int, n: int, z: float = CONF_Z) -> tuple[float, float]:
    """Two-sided Wilson score interval for ``k`` successes in ``n`` trials.

    Clipped to [0, 1]; an empty sample (``n == 0``) has no interval and
    returns two NaNs.
    """
    if n == 0:
        return (float("nan"), float("nan"))
    p = k / n
    d = 1 + z * z / n
    c = (p + z * z / (2 * n)) / d
    h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return (max(0.0, c - h), min(1.0, c + h))
