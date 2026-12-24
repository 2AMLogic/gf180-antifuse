"""Cost candidate tracks by their overlap with underlying device and wire masks."""

from collections import defaultdict
from itertools import accumulate

import klayout.db as db


class ChannelSpace:
    def __init__(self, layout, top):
        self.unit = layout.dbu
        footprint = top.bbox_per_layer(layout.layer(22, 0))
        occupied = db.Region()
        for idx in layout.layer_indexes():
            occupied += db.Region(top.begin_shapes_rec(idx))
        self.field = db.Region(footprint) - occupied
        self.extent = footprint
        self.horizontal = {}
        self.vertical = {}

    def credit(self, axis, coordinate, start, stop):
        # A µm along the track and the actual 0.5-µm wire width across it.
        # Read the longitudinal prefix sums so testing a whole bus costs O(1).
        hor = axis == "x"
        cache = self.horizontal if hor else self.vertical
        coord = round(coordinate / self.unit)
        if coord not in cache:
            step = round(1 / self.unit)
            half = round(0.25 / self.unit)
            count = int((self.extent.right if hor else self.extent.top) / step) + 3
            if hor:
                values = self.field.rasterize(
                    db.Point(0, coord - half), db.Vector(step, 2 * half), count, 1
                )[0]
            else:
                values = [
                    v[0]
                    for v in self.field.rasterize(
                        db.Point(coord - half, 0), db.Vector(2 * half, step), 1, count
                    )
                ]
            cache[coord] = list(accumulate(values, initial=0.0))
        row = cache[coord]
        a = max(0, min(len(row) - 1, round(start)))
        b = max(0, min(len(row) - 1, round(stop)))
        return (row[b] - row[a]) * self.unit**2


def route_channels(
    layout,
    top,
    public,
    endpoints,
    banks,
    shelves,
    trace,
    contact,
    y_limit=1200,
    bus_credit=5,
    bank_margin=0.0,
):
    """Connect the band and selector terminals on shared M4 tracks and M5 buses.

    ``y_limit`` bounds the M5 bus search as a track index in 0.2 um steps,
    ``bus_credit`` weights the free-field credit in the M5 bus cost, and
    ``bank_margin`` is the clearance kept inside each M4 bank edge.
    """

    # Use the GF180D 1.6 µm PDN width for supplies and the global
    # programming/return buses. Signal tracks and programming branches are 0.5 µm.
    def bus_width(net):
        return 1.6 if net.startswith(("VSS", "VDD", "BLG_", "PLG_")) else 0.5

    horizontal = db.Region(top.begin_shapes_rec(layout.layer(81, 0))).merged()
    bynet = defaultdict(list)
    for net, trunks in endpoints.items():
        for x, ys in trunks.items():
            bynet[net].append((x, x, ys))
    for start, width, stops in banks:
        for net, points in stops.items():
            bynet[net].append((start, start + width, [y for x, y in points]))

    def span(x, ex, y, w):
        h = w / 2
        return db.DBox(x - h, y - h, ex + h, y + h).to_itype(layout.dbu)

    shelf_x = {x for x, _ in shelves}
    space = ChannelSpace(layout, top)
    occupied = defaultdict(list)
    levels = {}
    for net, groups in sorted(bynet.items(), key=lambda item: (-len(item[1]), item[0])):
        if len(groups) == 1 and net not in public:
            continue
        left = min(x for x, ex, ys in groups)
        right = max(ex for x, ex, ys in groups) + 0.75
        lo = 184 if any(x in shelf_x for x, ex, stops in groups if ex > x) else 0

        def cost(i):
            # Penalize excursions from the shortest vertical connection; use
            # field tracks to avoid stacking parallel drawings when distances tie.
            length = sum(
                max(max(stops), i) - min(min(stops), i) for _, _, stops in groups
            )
            return length - bus_credit * space.credit("x", i, left, right)

        w = bus_width(net)
        for index in sorted(range(lo * 5, y_limit), key=lambda idx: cost(idx / 5)):
            y = index / 5
            if any(
                abs(y - j / 5) < (w + ow) / 2 + 0.4599
                and x <= right + (w + ow) / 2 + 0.46
                and ex >= left - (w + ow) / 2 - 0.46
                for j in range(index - 10, index + 11)
                for x, ex, ow in occupied[j]
            ):
                continue
            if horizontal.interacting(
                db.Region(span(left, right, y, w)).sized(480)
            ).is_empty():
                levels[net] = y
                occupied[index].append((left, right, w))
                break
        else:
            raise ValueError(f"No M5 bus for {net}")
    # Interval-color M4: unrelated nets can reuse the same track in a bank
    # once both the previous net's terminal span and its M5 tap have ended.
    trunk_width = {}
    obstacles4 = db.Region(top.begin_shapes_rec(layout.layer(46, 0))).merged()
    for net, trunks in endpoints.items():
        for x, stops in trunks.items():
            ys = stops + ([levels[net]] if net in levels else [])
            obstacles4.insert(
                db.DBox(x - 0.25, min(ys) - 0.25, x + 0.25, max(ys) + 0.25).to_itype(
                    layout.dbu
                )
            )
    obstacles4.merge()
    for start, width, stops in banks:
        spans = []
        for net, points in stops.items():
            ys = [y for x, y in points]
            if net in levels:
                ys.append(levels[net])
            spans.append((min(ys), max(ys), net, points))
        tracks = [
            round(start + 0.5 + i * 0.1, 3) for i in range(int((width - 1) / 0.1) + 1)
        ]
        used = []
        for low, high, net, points in sorted(spans):
            w = 1.6 if net.startswith(("VSS", "VDD")) else 0.5

            def fits(x):
                if x - w / 2 < start + bank_margin or x + w / 2 > start + width - bank_margin:
                    return False
                return all(
                    abs(tx - x) >= (w + ow) / 2 + 0.2799
                    or end + (w + ow) / 2 + 0.2799 <= low
                    for tx, end, ow in used
                )

            available = [x for x in tracks if fits(x)]
            if start in shelf_x:
                available = [
                    x
                    for x in available
                    if obstacles4.interacting(
                        db.Region(
                            db.DBox(
                                x - w / 2 - 0.28,
                                low - w / 2 - 0.28,
                                x + w / 2 + 0.28,
                                high + w / 2 + 0.28,
                            ).to_itype(layout.dbu)
                        )
                    ).is_empty()
                ]
            if not available:
                raise ValueError(
                    f"No M4 track at {start} for {net} ({low}, {high}); width={width}"
                )
            # Prefer the accessible pin column that consumes least M3.
            x = min(
                available,
                key=lambda x: sum(abs(px - x) for px, y in points)
                - 5 * space.credit("y", x, low, high),
            )
            used.append((x, high, w))
            trunk_width[net, x] = w
            for px, y in points:
                trace(42, px, y, x, y)
                contact(42, x, y)
                endpoints[net][x].append(y)
    for net, trunks in endpoints.items():
        level = levels.get(net)
        for x, ys in trunks.items():
            if level is not None:
                ys.append(level)
                if trunk_width.get((net, x), 0.5) > 1:
                    for dx in (-0.3, 0.3):
                        for dy in (-0.3, 0.3):
                            trace(41, x + dx, level + dy, x + dx, level + dy, 0.26)
                    trace(46, x, level, x, level, 1.6)
                else:
                    contact(81, x, level)
            if max(ys) != min(ys):
                trace(46, x, min(ys), x, max(ys), trunk_width.get((net, x), 0.5))
        if level is not None:
            x, ex = min(trunks), max(trunks)
            trace(81, x, level, max(ex, x + 0.75), level, bus_width(net))
            if net in public:
                top.shapes(layout.layer(81, 10)).insert(db.DText(net, x, level))
