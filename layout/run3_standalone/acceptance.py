"""Pass/fail limits for the full-die verification records (no KLayout needed).

``verify.py`` writes every record first, so a failing run keeps its diagnostics,
and then exits non-zero on anything listed by :func:`gate_failures`.
"""
from __future__ import annotations

# Per-rule marker ceilings by variant and suite; a rule not listed allows none.
# The array_32x32 geometry markers are inherited from the compact Region II
# 10 V masters (#754). Density is recorded only: the dies are unfilled.
DRC_LIMITS: dict[str, dict[str, dict[str, int]]] = {
    "array_32x32": {
        "geometry": {"CO.4": 210, "DF.13_MV": 3, "DF.6_MV": 14, "MDN.10d": 8, "MDN.17": 3, "PL.4_MV": 14},
        "antenna": {"ANT.16_i_ANT.6": 35},
    },
    "region_i": {"geometry": {}, "antenna": {}},
    "demo_top": {"geometry": {}, "antenna": {}},
}


def gate_failures(variant: str, record: dict) -> list[str]:
    """Why ``record`` fails ``variant``; a suite that was skipped is not judged."""
    failures = []
    lvs = record.get("native_lvs")
    if lvs is not None and lvs["verdict"] != "match":
        failures.append(f"{variant}: LVS verdict is {lvs['verdict']}")
    if "native_drc" in record:
        for suite, limits in DRC_LIMITS[variant].items():
            for rule, count in record["native_drc"]["suites"][suite]["by_rule"].items():
                if count > limits.get(rule, 0):
                    failures.append(f"{variant}: {suite} {rule} has {count} markers, limit {limits.get(rule, 0)}")
    return failures
