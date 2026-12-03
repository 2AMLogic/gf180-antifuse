"""Connectivity and keep-clear verification for the run3 chip assembly
(issue #211, part of #203).

The full net list -- one straight Metal5 plate route per placed instance, the
shared/tie bundles with explicitly waypointed legs, and the substrate strap
with the C3 tap branch -- plus the pairwise keep-clear assertion the assembler
runs over every leg before a request is written. Imports ``floorplan``
one-way; composed by ``assemble_run3_top.py``.
"""
from __future__ import annotations

import sys

from floorplan import (BUNDLE_NETS, BUNDLE_WIDTH_UM, COL_X_LEFT, COL_X_RIGHT,
                       GROUP_OF_NET, PIN_DIRECTION, PIN_LADDER_CLEAR_UM,
                       SUBSTRATE_NET, SUBSTRATE_TRUNK_X, bundle_pad,
                       c3_tap_branch, instance_ports, pad_block, pad_centre,
                       padring_ports)

# --- routing ----------------------------------------------------------------
NEAR_PIN_FACING = 270  # each group's connection-end pin faces down its climb
PIN_X_JOIN_OFFSET_UM = 0.75  # climb x: west of the pin, clear of its neighbours

# --- what the router draws for a waypointed leg ------------------------------
# klt gen-compose's backbone (manhattan_backbone): a stub of one route width
# out of each port along its direction_deg, then the leg's waypoints in
# order, one right-angle elbow (x first, then y) between consecutive points
# that share neither an x nor a y, and a cleanup that drops every interior
# point collinear with its kept neighbours -- which also erases a waypoint
# the path reaches only to turn back from. The keep-clear check uses this
# chain for every bundle leg in the request. The assembly tests compare its
# centrelines with the PATH records in the committed run3_top.gds.
_DIRECTION_VECTORS = {0: (1, 0), 90: (0, 1), 180: (-1, 0), 270: (0, -1)}
_EPS_UM = 1e-9


def _cleanup_points(points: list) -> list:
    """The router's backbone cleanup: consecutive duplicates dropped, then
    every interior point collinear in x or in y with its kept neighbours."""
    deduped = []
    for p in points:
        if not deduped or (abs(p[0] - deduped[-1][0]) > _EPS_UM
                           or abs(p[1] - deduped[-1][1]) > _EPS_UM):
            deduped.append(p)
    if len(deduped) <= 2:
        return deduped
    cleaned = [deduped[0]]
    for i in range(1, len(deduped) - 1):
        prev, cur, nxt = cleaned[-1], deduped[i], deduped[i + 1]
        if ((abs(prev[0] - cur[0]) < _EPS_UM and abs(cur[0] - nxt[0]) < _EPS_UM)
                or (abs(prev[1] - cur[1]) < _EPS_UM
                    and abs(cur[1] - nxt[1]) < _EPS_UM)):
            continue
        cleaned.append(cur)
    cleaned.append(deduped[-1])
    return cleaned


def _routed_leg(start, start_dir: int, waypoints: list, end, end_dir: int,
                stub_um: float) -> list:
    """The centrelines the router draws for one waypointed leg: its ordered
    corner points from `start` to `end` (um)."""
    va, vb = _DIRECTION_VECTORS[start_dir], _DIRECTION_VECTORS[end_dir]
    chain = [(start[0] + va[0] * stub_um, start[1] + va[1] * stub_um),
             *waypoints,
             (end[0] + vb[0] * stub_um, end[1] + vb[1] * stub_um)]
    points = [start, chain[0]]
    for p, q in zip(chain, chain[1:]):
        if abs(p[0] - q[0]) > _EPS_UM and abs(p[1] - q[1]) > _EPS_UM:
            points.append((q[0], p[1]))  # the router's elbow: x first, then y
        points.append(q)
    points.append(end)
    return _cleanup_points(points)


def _segments(points: list) -> list:
    """One axis-aligned (x1, y1, x2, y2) centreline per consecutive pair."""
    return [(p[0], p[1], q[0], q[1]) for p, q in zip(points, points[1:])]


def _seg_dist(a, b) -> float:
    """Exact minimum distance between two axis-aligned closed segments:
    the Euclidean length of the x-interval gap and the y-interval gap
    (zero on an axis where the intervals overlap or touch)."""
    for x1, y1, x2, y2 in (a, b):
        assert x1 == x2 or y1 == y2, (x1, y1, x2, y2)
    gx = max(min(a[0], a[2]), min(b[0], b[2])) - min(max(a[0], a[2]), max(b[0], b[2]))
    gy = max(min(a[1], a[3]), min(b[1], b[3])) - min(max(a[1], a[3]), max(b[1], b[3]))
    return (max(gx, 0) ** 2 + max(gy, 0) ** 2) ** 0.5


def check_keep_clear(paths: dict[str, list], width_um: float, margin_um: float) -> None:
    """Assert every pair of different-net paths on one plane keeps
    `margin_um` between their centrelines; abort the assembly otherwise.
    `paths` maps net -> {plane: [((x1,y1),(x2,y2)), ...]}."""
    planes: dict[str, dict[str, list]] = {}
    for net, by_plane in paths.items():
        for plane, segs in by_plane.items():
            planes.setdefault(plane, {})[net] = segs
    for plane, nets in sorted(planes.items()):
        names = sorted(nets)
        for i, n1 in enumerate(names):
            for n2 in names[i + 1:]:
                for s1 in nets[n1]:
                    for s2 in nets[n2]:
                        d = _seg_dist(s1, s2)
                        if d < margin_um:
                            sys.exit(
                                f"keep-clear failure on {plane}: {n1} and {n2} "
                                f"approach {d:.3f} um (margin {margin_um}): {s1} vs {s2}")
    assert width_um > 0  # widths are floored by the deck at compose time


def build_connectivity(rows: list[dict],
                       pads: list[dict]) -> tuple[list[dict], dict[str, dict], dict]:
    """The full net list: 31 straight plate routes + the shared/tie bundles
    with explicitly waypointed legs. Returns (connectivity entries, paths for
    the keep-clear assertion, the escape-direction overrides for the pins the
    low-end pad legs leave from). The bundle paths' centrelines are what the
    router draws for the legs' waypoints, ended on the padring ports the
    request names (floorplan.padring_ports)."""
    nets: list[dict] = []
    paths: dict[str, dict[str, list]] = {}
    facing: dict[tuple[str, str], int] = {}

    # -- private plates: one straight Metal5 run per instance, pad-y aligned --
    for row in rows:
        if not row["placed"]:
            continue
        net = row["signal"]
        px, py = row["pin_um"]
        pad_x, pad_y = pad_centre(row["pad"])
        assert pad_y == py
        nets.append({
            "net": net,
            "pins": [{"block": pad_block(net, pads), "port": net},
                     {"block": row["name"], "port": "PL"}],
            "waypoints_um": [[px, pad_y]],
        })
        paths[net] = {"top_metal": [(pad_x, pad_y, px, pad_y)]}

    # -- shared/tie bundles ---------------------------------------------------
    def emit(net, port, trunk_x, pad_signal, connect_at, col_x=None):
        pins = instance_ports(rows, port)
        if net in GROUP_OF_NET:
            pins = [(r, p) for r, p in pins if r["group"] == GROUP_OF_NET[net]]
        if col_x is not None:
            pins = [(r, p) for r, p in pins if r["origin"][0] == col_x]
        assert pins, net
        pins.sort(key=lambda p: p[1][1], reverse=connect_at == "high")
        near_row, near = pins[0]
        if connect_at == "low":
            # Both the first trunk leg and the pad leg leave this pin.
            facing[(near_row["name"], port)] = NEAR_PIN_FACING
        legs = []
        for (row_a, p_a), (row_b, p_b) in zip(pins, pins[1:]):
            legs.append({
                "from_pin": {"block": row_a["name"], "port": port},
                "to_pin": {"block": row_b["name"], "port": port},
                "waypoints_um": [[trunk_x, p_a[1]], [trunk_x, p_b[1]]],
            })
        # C3 approaches its pad vertical from the highest pin. Left-driven
        # groups turn below the lowest pin's ladder pads.
        pad_ref = {"block": pad_block(pad_signal, pads), "port": pad_signal}
        if connect_at == "high":
            waypoints = [[trunk_x, near[1]]]
        else:
            y_join = near[1] - PIN_LADDER_CLEAR_UM
            waypoints = [[near[0] - PIN_X_JOIN_OFFSET_UM, y_join],
                         [trunk_x, y_join]]
        legs.append({"from_pin": {"block": near_row["name"], "port": port},
                     "to_pin": pad_ref, "waypoints_um": waypoints})

        # Each block contributes one port to this bundle.
        endpoints = {}
        for row, xy in pins:
            direction = facing.get((row["name"], port), PIN_DIRECTION[row["cell"]][port])
            endpoints[row["name"]] = (xy, direction)
        pad_port, = padring_ports([bundle_pad(pad_signal, pads)])
        endpoints[pad_ref["block"]] = ((pad_port["x_um"], pad_port["y_um"]),
                                       pad_port["direction_deg"])
        segs = []
        for leg in legs:
            start, start_dir = endpoints[leg["from_pin"]["block"]]
            end, end_dir = endpoints[leg["to_pin"]["block"]]
            points = _routed_leg(start, start_dir, leg["waypoints_um"],
                                 end, end_dir, BUNDLE_WIDTH_UM)
            segs.extend(_segments(points))
        refs = [{"block": r["name"], "port": port} for r, _ in pins]
        refs.append(pad_ref)
        role = BUNDLE_NETS[net][0]
        nets.append({"net": net, "pins": refs, "legs": legs,
                     "layer_role": role, "width_um": BUNDLE_WIDTH_UM})
        paths[net] = {role: segs}

    for net, (role, trunk_x, connect_at) in BUNDLE_NETS.items():
        port = "VB" if net == "VBW_C3" else ("BL" if net.startswith("BL_") else "WL")
        col_x = COL_X_RIGHT if net.split("_")[1] == "C3" else COL_X_LEFT
        emit(net, port, trunk_x, net, connect_at, col_x)

    # -- substrate tie: the C1/C2 body taps, no pad (internal net) -----------
    vb_pins = instance_ports(rows, "VB")
    left = [(r, p) for r, p in vb_pins if r["origin"][0] == COL_X_LEFT]
    left.sort(key=lambda p: p[1][1])
    legs = []
    segs = []
    lift = 8.0
    for (row_a, p_a), (row_b, p_b) in zip(left, left[1:]):
        legs.append({
            "from_pin": {"block": row_a["name"], "port": "VB"},
            "to_pin": {"block": row_b["name"], "port": "VB"},
            "waypoints_um": [[p_a[0], p_a[1] + lift], [SUBSTRATE_TRUNK_X, p_a[1] + lift],
                             [SUBSTRATE_TRUNK_X, p_b[1] + lift], [p_b[0], p_b[1] + lift]],
        })
        segs += [(p_a[0], p_a[1], p_a[0], p_a[1] + lift),
                 (p_a[0], p_a[1] + lift, SUBSTRATE_TRUNK_X, p_a[1] + lift),
                 (SUBSTRATE_TRUNK_X, p_a[1] + lift, SUBSTRATE_TRUNK_X, p_b[1] + lift),
                 (SUBSTRATE_TRUNK_X, p_b[1] + lift, p_b[0], p_b[1] + lift),
                 (p_b[0], p_b[1] + lift, p_b[0], p_b[1])]
    nets.append({"net": SUBSTRATE_NET,
                 "pins": [{"block": r["name"], "port": "VB"} for r, _ in left],
                 "legs": legs, "layer_role": "metal2",
                 "width_um": BUNDLE_WIDTH_UM})
    paths[SUBSTRATE_NET] = {"metal2": segs}

    # -- C3 substrate tap (the column's only p-substrate tie) ----------------
    # One branch on the substrate net: from the tap's own port up to the
    # branch y, west over the die interior at that y, then down onto the
    # landing pin (c3_tap_branch picks it and asserts the corridor).
    br = c3_tap_branch(rows)
    vss = {n["net"]: n for n in nets}[SUBSTRATE_NET]
    vss["pins"].append({"block": "substrate_tap_c3", "port": "B"})
    vss["legs"].append({
        "from_pin": {"block": "substrate_tap_c3", "port": "B"},
        "to_pin": {"block": br["block"], "port": "VB"},
        "waypoints_um": [[br["tap_x"], br["branch_y"]],
                         [round(br["pin"][0], 4), br["branch_y"]]],
    })
    paths.setdefault(SUBSTRATE_NET, {}).setdefault("metal2", []).extend([
        (br["tap_x"], br["tap_y"], br["tap_x"], br["branch_y"]),
        (br["tap_x"], br["branch_y"], br["pin"][0], br["branch_y"]),
        (br["pin"][0], br["branch_y"], br["pin"][0], br["pin"][1]),
    ])

    check_keep_clear(paths, BUNDLE_WIDTH_UM, margin_um=3.0)
    return nets, paths, facing
