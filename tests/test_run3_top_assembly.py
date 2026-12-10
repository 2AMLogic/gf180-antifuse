"""Offline checks for the run3 chip assembly (issue #211).

Runs without `klt` and without regenerating the GDS: validates the assembler's
derived tables against the committed sources they must agree with.

  1. the placement table: 36 rows, 31 placed, the five excluded rows are
     exactly the undrawn cell's instances; every placed instance's plate pin
     sits at its pad's y (the straight HV-route invariant);
  2. every placed cell names a committed cell GDS, and every excluded cell is
     the assembler's pending C2-Amin-G2x split;
  3. the pad ring: 48 signal pads + 8 power pads, the 40 connected pads
     labelled with their pad-table signals, the 16 unconnected ones
     unlabelled, and no two pads of one edge overlapping;
  4. the connectivity net list: 31 straight plate routes + the nine bundle
     nets + the substrate strap, every pin reference naming a declared block
     port, and the pairwise keep-clear assertion passing (the same assertion
     the assembler hard-fails on before writing a request);
  5. the routing planes: no two bundle nets share a plane where their
     bounding boxes overlap (BL metal4 / WL metal3 / VB metal2 / PL metal5);
  6. every bundle leg's checked centrelines match its PATH in the committed
     run3_top.gds. The low-end pad legs follow a moved pad record, and two
     same-plane legs driven onto one pad port are refused;
  7. --check's release guard (issue #568): the check stops before composing
     under any klt release but the recorded one, and still byte-compares
     under it;
  8. the module split (issue #623): the `assemble_run3_top` facade hands out
     the `floorplan` / `routing` / `postprocess` siblings' own objects, and
     the dead symbols the split removed stay gone.
"""
import ast
import contextlib
import hashlib
import inspect
import io
import json
import re
import struct
import sys
import tempfile
import tomllib
import unittest
import xml.etree.ElementTree as ET
from collections import Counter
from itertools import pairwise
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(ROOT / "layout" / "run3_top"))

import assemble_run3_top as asm  # noqa: E402
import floorplan  # noqa: E402
import postprocess  # noqa: E402
import routing  # noqa: E402


def pep723_metadata(path):
    """A script's PEP-723 ``# /// script`` block, parsed as TOML."""
    lines = Path(path).read_text().splitlines()
    start = lines.index("# /// script")
    end = lines.index("# ///", start + 1)
    return tomllib.loads("\n".join(line[1:] for line in lines[start + 1:end]))


# The left-driven bundle nets whose pad leg leaves the group's lowest pin
# (BUNDLE_NETS "low").
LOW_END_PAD_NETS = tuple(sorted(
    net for net, (_role, _trunk_x, connect_at) in asm.BUNDLE_NETS.items()
    if connect_at == "low"))
GF180_METAL_LAYER = {"metal2": (36, 0), "metal3": (42, 0), "metal4": (46, 0)}

# GDS II record types: the stream's units, a structure's bounds and name, and
# the records of a PATH element.
GDS_UNITS, GDS_BGNSTR, GDS_STRNAME, GDS_ENDSTR = 0x03, 0x05, 0x06, 0x07
GDS_PATH, GDS_LAYER, GDS_DATATYPE, GDS_WIDTH, GDS_XY, GDS_ENDEL = (
    0x09, 0x0D, 0x0E, 0x0F, 0x10, 0x11)


def gds_records(data):
    """(record type, payload) of each GDS II record: a four-byte header
    (length, type, data type), then the payload."""
    offset = 0
    while offset < len(data):
        length, kind, _datatype = struct.unpack_from(">HBB", data, offset)
        yield kind, data[offset + 4:offset + length]
        offset += length


def gds_paths(path, cell_name):
    """Return µm per database unit and the PATHs drawn directly in `cell_name`.
    Widths and points retain the stream's integer database units."""
    um_per_dbu = None
    in_structure = current = False
    element = None
    out = []
    for kind, payload in gds_records(path.read_bytes()):
        if kind == GDS_UNITS:
            # an 8-byte GDS real: sign, excess-64 base-16 exponent, 56-bit
            # mantissa fraction; the second one is metres per database unit
            exponent = (payload[8] & 0x7F) - 64
            um_per_dbu = int.from_bytes(payload[9:], "big") / 2 ** 56 \
                * 16.0 ** exponent * 1e6
        elif kind == GDS_BGNSTR:
            in_structure, current, element = True, False, None
        elif kind == GDS_STRNAME:
            current = (in_structure
                       and payload.rstrip(b"\x00") == cell_name.encode())
        elif kind == GDS_ENDSTR:
            in_structure = current = False
        elif not current:
            continue
        elif kind == GDS_PATH:
            element = {}
        elif kind == GDS_ENDEL:
            if element is not None:
                out.append(element)
            element = None
        elif element is not None:
            if kind == GDS_LAYER:
                element["layer"] = struct.unpack(">h", payload)[0]
            elif kind == GDS_DATATYPE:
                element["datatype"] = struct.unpack(">h", payload)[0]
            elif kind == GDS_WIDTH:
                element["width"] = struct.unpack(">i", payload)[0]
            elif kind == GDS_XY:
                element["points"] = list(struct.iter_unpack(">ii", payload))
    return um_per_dbu, out


def centreline_chain(segments, start, end):
    """The ordered points of the connected run of segments from `start` to
    `end` (the one with fewest segments where more than one exists), or
    None when no run reaches `end`."""
    neighbours = {}
    for x1, y1, x2, y2 in segments:
        neighbours.setdefault((x1, y1), set()).add((x2, y2))
        neighbours.setdefault((x2, y2), set()).add((x1, y1))
    came_from = {start: None}
    queue = [start]
    while queue and end not in came_from:
        point = queue.pop(0)
        for other in neighbours.get(point, ()):
            if other not in came_from:
                came_from[other] = point
                queue.append(other)
    if end not in came_from:
        return None
    chain = []
    point = end
    while point is not None:
        chain.append(point)
        point = came_from[point]
    return chain[::-1]


class Run3TopAssemblyTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.pads = asm.build_pads(
            json.loads((ROOT / "layout" / "run3_top" / "pad_table.json").read_text())
        )
        cls.rows = asm.build_placement()
        _, cls.paths, _ = asm.build_connectivity(cls.rows, cls.pads)
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(
                asm.subprocess, "run", return_value=mock.Mock(returncode=0)):
            request, _ = asm.compose_request(cls.rows, cls.pads, Path(tmp))
        cls.request = request
        cls.nets = request["connectivity"]
        cls.block_ports = {
            block["id"]: [port["name"] for port in block["cell"]["ports"]]
            for block in request["blocks"]
        }

    def test_placement_shape(self):
        self.assertEqual(len(self.rows), 36)
        placed = [r for r in self.rows if r["placed"]]
        excluded = [r for r in self.rows if not r["placed"]]
        self.assertEqual(len(placed), 31)
        self.assertEqual(
            {r["cell"] for r in excluded}, asm.PENDING_ASSEMBLY
        )
        self.assertEqual({r["cell"] for r in placed} - asm.PENDING_ASSEMBLY,
                         set(asm.PIN_OFFSET_UM))

    def test_plate_pins_are_pad_aligned(self):
        for row in self.rows:
            if not row["placed"]:
                continue
            px, py = pad_centre = asm.pad_centre(row["pad"])
            self.assertEqual(row["pin_um"][1], py, row["name"])
            self.assertTrue(170.0 < row["pin_um"][0] < 1806.0, row["name"])

    def test_placed_cells_exist_as_committed_gds(self):
        for row in self.rows:
            if not row["placed"]:
                continue
            gds = ROOT / "layout" / row["cell"] / f"{row['cell']}.gds"
            self.assertTrue(gds.is_file(), gds)

    def test_pad_ring(self):
        signal = [p for p in self.pads if p["pad"].startswith("L")]
        power = [p for p in self.pads if p["pad"].startswith("PWR")]
        self.assertEqual(len(signal), 48)
        self.assertEqual(len(power), 8)
        self.assertEqual(sum(1 for p in self.pads if p["label"]), 40)
        placed_ids = {r["pad"] for r in self.rows if r["placed"]}
        for p in signal:
            if p["pad"] in placed_ids or p["signal"] in asm.BUNDLE_NETS:
                self.assertEqual(p["label"], p["signal"], p["pad"])
            else:
                self.assertIsNone(p["label"], p["pad"])

    def test_pad_ring_edges_do_not_overlap(self):
        by_edge = {}
        for p in self.pads:
            by_edge.setdefault(round(p["y"], 3), []).append(p)
        for y, group in by_edge.items():
            group.sort(key=lambda p: p["x"])
            for a, b in zip(group, group[1:]):
                self.assertGreaterEqual(b["x"] - a["x"], asm.PAD_SIDE_UM,
                                        f"pads overlap at y={y}")

    def test_l37_to_l48_have_one_edge_answer(self):
        # Issue #454: slot_edge_index was a second, unused answer for where
        # L37-L48 sit (right edge, bottom-up) that contradicted the bottom-
        # edge mapping README.md records and pad_centre draws from. It is
        # gone; the pad ring places all twelve on the bottom edge, at
        # BOTTOM_PAD_X.
        self.assertFalse(hasattr(asm, "slot_edge_index"))
        placed = {p["pad"]: (p["x"], p["y"]) for p in self.pads}
        for pad_id, x in asm.BOTTOM_PAD_X.items():
            self.assertEqual(placed[pad_id], (x, asm.BUNDLE_PAD_Y), pad_id)

    def test_pad_ports_match_labelled_pads_on_each_strip(self):
        for strip_id, keep in asm.PADRING_STRIPS.items():
            with self.subTest(strip=strip_id):
                labels = [pad["label"] for pad in self.pads
                          if keep(pad) and pad["label"]]
                self.assertCountEqual(self.block_ports[strip_id], labels)

    def _bundle_patch_centres(self, pads):
        # x centre of each bundle landing rect in the fixup script's rect
        # list, by net: the 31 plate-pin rects come first, then one per
        # BUNDLE_NETS entry in its iteration order.
        rows = asm.build_placement()
        script = asm.mt1_fixup_script(Path("unused.gds"), rows, pads)
        loop = next(line for line in script.splitlines()
                    if line.startswith("for x0, y0, x1, y1 in "))
        rects = ast.literal_eval(loop[len("for x0, y0, x1, y1 in "):-1])
        placed = sum(1 for r in rows if r["placed"])
        self.assertEqual(len(rects), placed + len(asm.BUNDLE_NETS))
        return {net: (x0 + x1) / 2.0 for net, (x0, _y0, x1, _y1)
                in zip(asm.BUNDLE_NETS, rects[placed:])}

    def test_bundle_landing_patches_are_centred_on_their_pads(self):
        # Each bundle landing patch takes its x from the pad record its net
        # is labelled on (BOTTOM_PAD_X through build_pads); BUNDLE_NETS holds
        # no pad coordinate of its own.
        by_label = {p["label"]: p for p in self.pads if p["label"]}
        for net, centre in self._bundle_patch_centres(self.pads).items():
            self.assertEqual(centre, by_label[net]["x"], net)

    def test_moved_bottom_pad_carries_its_landing_patch(self):
        # Issue #563: a bottom-edge floorplan edit is one change to
        # BOTTOM_PAD_X. Moving L37 (BL_C1_Amin) in memory moves its drawn
        # pad and its landing patch together; the other eight stay put.
        pad_table = json.loads(
            (ROOT / "layout" / "run3_top" / "pad_table.json").read_text())
        before = self._bundle_patch_centres(self.pads)
        moved_x = asm.BOTTOM_PAD_X["L37"] + 5.0
        with mock.patch.dict(asm.BOTTOM_PAD_X, {"L37": moved_x}):
            moved = asm.build_pads(pad_table)
            after = self._bundle_patch_centres(moved)
        self.assertEqual([p["x"] for p in moved if p["pad"] == "L37"],
                         [moved_x])
        self.assertEqual(after["BL_C1_Amin"], moved_x)
        del after["BL_C1_Amin"], before["BL_C1_Amin"]
        self.assertEqual(after, before)

    def test_connectivity_net_list(self):
        pl = [n for n in self.nets if n["net"].startswith("PL_")]
        bundles = [n for n in self.nets if n["net"] in asm.BUNDLE_NETS]
        substrate = [n for n in self.nets if n["net"] == asm.SUBSTRATE_NET]
        self.assertEqual(len(pl), 31)
        self.assertEqual(len(bundles), 9)
        self.assertEqual(len(substrate), 1)
        for net in self.nets:
            for pin in net["pins"]:
                self.assertIn(pin["block"], self.block_ports, net["net"])
                self.assertIn(pin["port"], self.block_ports[pin["block"]], net["net"])
            for leg in net.get("legs", []):
                self.assertIn(leg["from_pin"], net["pins"], net["net"])
                self.assertIn(leg["to_pin"], net["pins"], net["net"])

    def test_low_end_pad_leg_source_faces_down_its_climb(self):
        directions = {(block["id"], port["name"]): port["direction_deg"]
                      for block in self.request["blocks"]
                      for port in block["cell"]["ports"]}
        low = sorted(net for net, (_role, _tx, connect_at)
                     in asm.BUNDLE_NETS.items() if connect_at == "low")
        self.assertEqual(low, ["BL_C1_A2x", "BL_C1_Amin", "BL_C2_Amin",
                               "WL_C1_A2x", "WL_C1_Amin", "WL_C2_Amin"])
        by_net = {n["net"]: n for n in self.nets}
        for net in low:
            with self.subTest(net=net):
                pad_refs = [pin for pin in by_net[net]["pins"]
                            if pin["block"] in asm.PADRING_STRIPS]
                self.assertEqual(len(pad_refs), 1)
                pad_legs = [leg for leg in by_net[net]["legs"]
                            if leg["to_pin"] == pad_refs[0]]
                self.assertEqual(len(pad_legs), 1)
                source = pad_legs[0]["from_pin"]
                self.assertEqual(
                    directions[(source["block"], source["port"])],
                    asm.NEAR_PIN_FACING, source)

    def _pad_ports(self, pads):
        """name -> (x, y) of the padring ports a request built from `pads`
        names (floorplan.padring_ports)."""
        return {port["name"]: (port["x_um"], port["y_um"])
                for port in asm.padring_ports(pads)}

    def _low_end_pad_leg(self, net, nets, paths, ports):
        """One low-end bundle net's pad leg: (its source pin point, the
        request's waypoints, the ordered points of the checked centrelines
        from that pin to the pad port, the pad port point)."""
        role = asm.BUNDLE_NETS[net][0]
        entry = next(n for n in nets if n["net"] == net)
        leg = next(leg for leg in entry["legs"]
                   if leg["to_pin"] == {"block": "pads_bottom", "port": net})
        row = next(r for r in self.rows if r["name"] == leg["from_pin"]["block"])
        ox, oy = row["origin"]
        px, py = asm.PIN_OFFSET_UM[row["cell"]][leg["from_pin"]["port"]]
        start, end = (round(ox + px, 4), round(oy + py, 4)), ports[net]
        return (start, leg["waypoints_um"],
                centreline_chain(paths[net][role], start, end), end)

    def test_low_end_pad_legs_reach_their_pad_ports(self):
        # Issue #728: the centrelines the keep-clear check compares are read
        # off the chain the compose request describes -- source pin, escape
        # stub, elbows, pad approach -- so every low-end leg ends at the
        # padring port its request names. The hand-written list they replace
        # looped back to the instance pin and never left the cell column, so
        # nothing the check compared ever reached a pad.
        ports = self._pad_ports(self.pads)
        for net in LOW_END_PAD_NETS:
            with self.subTest(net=net):
                start, waypoints, points, end = self._low_end_pad_leg(
                    net, self.nets, self.paths, ports)
                self.assertIsNotNone(points, net)
                self.assertEqual(points[0], start)
                self.assertEqual(points[-1], end)
                for (x1, y1), (x2, y2) in zip(points, points[1:]):
                    self.assertTrue(x1 == x2 or y1 == y2, (net, points))
                # the committed request is retained: the climb x and the
                # trunk x, both at the join y
                _role, trunk_x, _connect_at = asm.BUNDLE_NETS[net]
                y_join = start[1] - asm.PIN_LADDER_CLEAR_UM
                self.assertEqual(waypoints,
                                 [[start[0] - asm.PIN_X_JOIN_OFFSET_UM, y_join],
                                  [trunk_x, y_join]])

    def test_low_end_pad_leg_follows_its_pad_record(self):
        # The pad end is the port padring_ports places at its pad's inner
        # edge, never a transcribed coordinate: moving L37 (BL_C1_Amin) in
        # memory moves that leg's approach with it and leaves the other five
        # low-end legs exactly where they were.
        pad_table = json.loads(
            (ROOT / "layout" / "run3_top" / "pad_table.json").read_text())
        moved_x = asm.BOTTOM_PAD_X["L37"] + 5.0
        with mock.patch.dict(asm.BOTTOM_PAD_X, {"L37": moved_x}):
            moved = asm.build_pads(pad_table)
            nets, paths, _facing = asm.build_connectivity(self.rows, moved)
            ports = self._pad_ports(moved)
        _start, _waypoints, points, end = self._low_end_pad_leg(
            "BL_C1_Amin", nets, paths, ports)
        self.assertIsNotNone(points)
        self.assertEqual(end, (moved_x, asm.BUNDLE_PAD_Y + asm.PAD_SIDE_UM / 2.0))
        self.assertEqual(points[-1], end)
        self.assertEqual(points[-2], (moved_x, points[0][1] - asm.PIN_LADDER_CLEAR_UM))
        for net in LOW_END_PAD_NETS:
            if net != "BL_C1_Amin":
                self.assertEqual(paths[net], self.paths[net], net)

    def test_coincident_same_plane_pad_ports_fail_keep_clear(self):
        # Issue #728's finding: with BL_C1_Amin's pad set to BL_C1_A2x's x,
        # both Metal4 pad legs come down x = 450 onto one coincident port
        # and touch. The hand-written centrelines never reached either port,
        # so build_connectivity passed its 3 um assertion on that input.
        pad_table = json.loads(
            (ROOT / "layout" / "run3_top" / "pad_table.json").read_text())
        shared_x = asm.BOTTOM_PAD_X["L38"]
        with mock.patch.dict(asm.BOTTOM_PAD_X, {"L37": shared_x}):
            moved = asm.build_pads(pad_table)
            ports = self._pad_ports(moved)
            self.assertEqual(ports["BL_C1_Amin"], ports["BL_C1_A2x"])
            self.assertEqual(ports["BL_C1_Amin"], (shared_x, 170.0))
            with self.assertRaises(SystemExit) as raised:
                asm.build_connectivity(self.rows, moved)
        message = str(raised.exception)
        self.assertIn("keep-clear failure on metal4", message)
        for net in ("BL_C1_Amin", "BL_C1_A2x"):
            self.assertIn(net, message)
        self.assertIn("(margin 3.0)", message)
        self.assertIn(f"({shared_x}, ", message)

    def test_bundle_legs_match_the_routed_geometry(self):
        um_per_dbu, drawn = gds_paths(ROOT / "layout/run3_top/run3_top.gds", "run3_top")

        def dbu(*coords):
            return tuple(round(c / um_per_dbu) for c in coords)

        by_endpoints = {}
        for path in drawn:
            points = path["points"]
            key = (path["layer"], path["datatype"], points[0], points[-1])
            by_endpoints.setdefault(key, []).append(path)

        # Resolve each requested endpoint from the placed block's port.
        ports = {}
        for block in self.request["blocks"]:
            origin = self.request["placement"]["origins_um"][block["id"]]
            for port in block["cell"]["ports"]:
                ports[block["id"], port["name"]] = dbu(
                    origin["x"] + port["x_um"], origin["y"] + port["y_um"])

        bundles = [n for n in self.nets if n["net"] in asm.BUNDLE_NETS]
        self.assertEqual(sum(len(n["legs"]) for n in bundles), 72)
        for entry in bundles:
            net, role = entry["net"], entry["layer_role"]
            with self.subTest(net=net):
                self.assertEqual(entry["width_um"], asm.BUNDLE_WIDTH_UM)
                width_dbu = round(entry["width_um"] / um_per_dbu)
                expected = []
                for leg in entry["legs"]:
                    a, b = leg["from_pin"], leg["to_pin"]
                    key = (*GF180_METAL_LAYER[role], ports[a["block"], a["port"]],
                           ports[b["block"], b["port"]])
                    matches = by_endpoints.pop(key, [])
                    self.assertEqual(len(matches), 1, (a, b))
                    path = matches[0]
                    self.assertEqual(path["width"], width_dbu)
                    expected.extend(start + end for start, end in pairwise(path["points"]))
                # Compare in leg order so shared escape stubs must occur twice.
                checked = [dbu(*segment) for segment in self.paths[net][role]]
                self.assertEqual(checked, expected)

    def test_wl_clamps_deferred_substrate_tap_drawn(self):
        # The WL antenna remedy is evaluated but NOT drawn (deferred to the
        # operator with the private-plate group, issue #404): no net carries
        # a diode pin. The C3 substrate tap -- the C3 column's only
        # p-substrate tie -- hangs off the substrate net, never off a
        # signal net (a substrate tap on a signal net extracts as an ohmic
        # tie), east of the C3 WL trunk and above the group's top pin.
        for net in self.nets:
            for pin in net["pins"]:
                self.assertFalse(pin["block"].startswith("diode_"),
                                 (net["net"], pin))
                if net["net"] != asm.SUBSTRATE_NET:
                    self.assertNotEqual(pin["block"], "substrate_tap_c3",
                                        net["net"])
        by_net = {n["net"]: n for n in self.nets}
        substrate = by_net[asm.SUBSTRATE_NET]
        taps = [p for p in substrate["pins"] if p["block"] == "substrate_tap_c3"]
        self.assertEqual(len(taps), 1)
        branch = asm.c3_tap_branch(self.rows)
        _role, trunk_x, _ca = asm.BUNDLE_NETS["WL_C3_Amin"]
        c3_top = max(p[1] for r, p in asm.instance_ports(self.rows, "WL")
                     if r["origin"][0] == asm.COL_X_RIGHT)
        self.assertGreater(branch["tap_x"], trunk_x)
        self.assertGreater(branch["tap_y"], c3_top)

    def test_keep_clear_assertion_passes(self):
        # Re-runs the assembler's own pairwise keep-clear check; it hard-exits
        # on any violation, so reaching the end means clean.
        asm.check_keep_clear(self.paths, asm.BUNDLE_WIDTH_UM, margin_um=3.0)

    def test_bundle_planes_do_not_share_crossing_paths(self):
        planes = {}
        for net, (role, _tx, _ca) in asm.BUNDLE_NETS.items():
            planes.setdefault(role, set()).add(net)
        self.assertEqual(planes.get("metal4"),
                         {"BL_C1_Amin", "BL_C1_A2x", "BL_C2_Amin", "BL_C3_Amin"})
        self.assertEqual(planes.get("metal3"),
                         {"WL_C1_Amin", "WL_C1_A2x", "WL_C2_Amin", "WL_C3_Amin"})
        self.assertEqual(planes.get("metal2"), {"VBW_C3"})
        # the substrate strap shares metal2 with VBW_C3: its strap stays left
        # of the VBW trunk, and its only VBW-x-range geometry is the C3 tap
        # branch, whose segments are each either above every VBW segment or
        # left of the VBW trunk (issue #404).
        vss = self.paths[asm.SUBSTRATE_NET]["metal2"]
        vbw = self.paths["VBW_C3"]["metal2"]
        strap, tap_branch = vss[:-3], vss[-3:]
        strap_x = [x for seg in strap for x in (seg[0], seg[2])]
        vbw_x = [x for seg in vbw for x in (seg[0], seg[2])]
        vbw_y = [y for seg in vbw for y in (seg[1], seg[3])]
        self.assertLess(max(strap_x), min(vbw_x))
        for seg in tap_branch:
            seg_y = [seg[1], seg[3]]
            seg_x = [seg[0], seg[2]]
            self.assertTrue(max(seg_y) > max(vbw_y) + 3.0
                            or max(seg_x) < min(vbw_x), seg)

    def test_substrate_strap_has_no_pad(self):
        substrate = [n for n in self.nets if n["net"] == asm.SUBSTRATE_NET][0]
        for pin in substrate["pins"]:
            self.assertNotEqual(pin["block"], "padring")
        self.assertEqual(len(substrate["pins"]), 22)

    def test_post_fix_stage_reports(self):
        # Only shared WL gates have antenna findings on the signed layout.
        # The 1 nm stage retains only the C2 PCell findings.
        stage = json.loads(
            (ROOT / "layout/run3_top/drc_stage_report.json").read_text())
        self.assertEqual(stage["dbu_um"], 0.001)
        self.assertEqual(stage["rule_counts"],
                         {"CO.4": 80, "DF.6_MV": 10, "PL.4_MV": 10})
        antenna = json.loads(
            (ROOT / "layout/run3_top/drc_antenna_report.json").read_text())
        self.assertEqual(antenna["rule_counts"],
                         {"ANT.16_ii_ANT.4": 29})
        density = json.loads(
            (ROOT / "layout/run3_top/drc_density_report.json").read_text())
        self.assertEqual(density["rule_counts"], {})

    def test_stage_reports_pin_committed_layout(self):
        # Issue #427: every committed *_report.json is pinned by NAME, not
        # by a glob -- the #424 drc_* glob never reached the erc/lvs/
        # economy sign-off reports, and its non-empty guard let a single
        # renamed report silently shrink the pin set while the suite stayed
        # green. Table: report -> the input its provenance must record.
        #   the committed GDS hash: every sign-off report that describes
        #     the committed layout (5 DRC stage reports, ERC, LVS, economy)
        #   the historical diode-drawn GDS: the after-round antenna sweep
        #     ran on the drawn-clamp layout, deliberately not re-run on the
        #     committed one (sha also asserted in test_antenna_ratio_evidence)
        #   None: compose_report.json aggregates the other reports'
        #     verdicts and carries no provenance.input at all
        gds_hash = "sha256:" + hashlib.sha256(
            (ROOT / "layout/run3_top/run3_top.gds").read_bytes()).hexdigest()
        historical_hash = ("sha256:79bc84145a1baf87116b42d7aedee9bd9c69c29b7"
                           "2ce4d46a5a7ab1fa0c679f8")
        expected_inputs = {
            "drc_report.json": gds_hash,
            "drc_stage_report.json": gds_hash,
            "drc_density_report.json": gds_hash,
            "drc_antenna_report.json": gds_hash,
            "erc_report.json": gds_hash,
            "lvs_report.json": gds_hash,
            "economy_report.json": gds_hash,
            "drc_antenna_after_wl_diode_clamp_report.json": historical_hash,
            "compose_report.json": None,
        }
        reports = sorted((ROOT / "layout/run3_top").glob("*_report.json"))
        self.assertEqual({r.name for r in reports}, set(expected_inputs))
        for report in reports:
            recorded = json.loads(report.read_text())["provenance"].get("input")
            recorded_hash = None if recorded is None \
                else recorded["content_hash"]
            self.assertEqual(
                recorded_hash, expected_inputs[report.name], report.name)
        # The native result database and JSON envelope must count the same findings.
        rdb_counts = Counter(
            item.find("category").text.strip("'")
            for item in ET.parse(
                ROOT / "layout/run3_top/drc_antenna_stage.lyrdb").iter("item"))
        antenna = json.loads(
            (ROOT / "layout/run3_top/drc_antenna_report.json").read_text())
        self.assertEqual(dict(rdb_counts), antenna["rule_counts"])
        for filename, artifact in (("drc_antenna_stage.log", "deck-stdout.log"),
                                   ("drc_antenna_stage.lyrdb", "report.lyrdb")):
            data = (ROOT / "layout/run3_top" / filename).read_bytes()
            self.assertEqual("sha256:" + hashlib.sha256(data).hexdigest(),
                             antenna["deck_artifacts"]["files"][artifact]["sha256"])

    def test_antenna_ratio_evidence(self):
        # Issue #422: the README's quoted antenna ratios must trace to a
        # committed artifact. klt's JSON envelope keeps only each finding's
        # category/description/polygon and drops the per-item values the deck
        # attaches (the measured ratio lands in the RDB as a #RATIO tag), so
        # the antenna stage's RDB is committed beside the report, captured
        # like the density stage log by the direct klayout -b invocation its
        # companion .log records.
        ratios = {}
        for item in ET.parse(
                ROOT / "layout/run3_top/drc_antenna_stage.lyrdb").iter("item"):
            cat = item.find("category").text.strip("'")
            for value in item.find("values"):
                text = "".join(value.itertext())
                if text.startswith("[#RATIO]"):
                    ratios.setdefault(cat, []).append(
                        float(text.split("float:")[1]))
        self.assertEqual({c: len(v) for c, v in ratios.items()},
                         {"ANT.16_ii_ANT.4": 29})
        wl = ratios["ANT.16_ii_ANT.4"]
        self.assertAlmostEqual(min(wl), 428.958, places=3)
        self.assertAlmostEqual(max(wl), 1035.402, places=3)
        log = (ROOT / "layout/run3_top/drc_antenna_stage.log").read_text()
        self.assertRegex(log, r"'ANT\.16_ii_ANT\.4'\s*:\s+29 violation")
        # the WL remedy's "after" round -- the drawn-clamp layout whose
        # ANT.16_ii_ANT.4 count is 0 -- re-committed from 9f5dc932, where
        # that layout lived; its input is the diode-drawn GDS (sha pinned),
        # not the committed one.
        after = json.loads(
            (ROOT / "layout/run3_top/"
             "drc_antenna_after_wl_diode_clamp_report.json").read_text())
        self.assertEqual(after["rule_counts"],
                         {"ANT.16_i_ANT.6": 26, "ANT.16_ii_ANT.6": 5})
        self.assertEqual(after["provenance"]["input"]["content_hash"],
                         "sha256:79bc84145a1baf87116b42d7aedee9bd9c69c29b7"
                         "2ce4d46a5a7ab1fa0c679f8")

    def test_lvs_reference_matches_committed_bytes(self):
        committed = (ROOT / "layout/run3_top/lvs_reference_drawn.spice").read_bytes()
        self.assertEqual(asm.emit_lvs_reference(self.rows).encode("utf-8"),
                         committed)

    def test_shared_instance_formatter(self):
        full_lines = asm.gen.format_instance_lines(asm.gen.build_instances())
        placed = [r for r in self.rows if r["placed"]]
        unplaced_names = {r["name"] for r in self.rows if not r["placed"]}
        placed_lines = asm.gen.format_instance_lines(placed)
        self.assertEqual(len(full_lines), 4 + 36)
        self.assertEqual(len(placed_lines), 4 + 31)
        self.assertEqual(
            [ln for ln in full_lines if ln.split()[0] not in unplaced_names],
            placed_lines,
        )
        with mock.patch.object(asm.gen, "format_instance_lines",
                               wraps=asm.gen.format_instance_lines) as fmt:
            text = asm.emit_lvs_reference(self.rows)
        fmt.assert_called_once_with(placed)
        self.assertEqual(
            text.encode("utf-8"),
            (ROOT / "layout/run3_top/lvs_reference_drawn.spice").read_bytes(),
        )


class ModuleSplitFacadeTests(unittest.TestCase):
    """The module split (issue #623): ``assemble_run3_top`` is a facade over
    the ``floorplan``, ``routing`` and ``postprocess`` siblings. It must hand
    out the siblings' own objects -- an in-memory edit through the facade
    (``mock.patch.dict(asm.BOTTOM_PAD_X, ...)``) has to reach the code that
    reads the name -- and the dead symbols the split removed must stay gone
    from every module."""

    def test_facade_reexports_the_sibling_modules_objects(self):
        floorplan_names = ("BOTTOM_PAD_X", "PIN_OFFSET_UM", "BUNDLE_NETS",
                           "PADRING_STRIPS", "build_pads", "build_placement",
                           "pad_centre", "c3_tap_branch", "cell_block")
        routing_names = ("build_connectivity", "check_keep_clear",
                         "NEAR_PIN_FACING")
        postprocess_names = ("mt1_fixup_script", "apply_mt1_fixup",
                             "fill_density")
        for mod, names in ((floorplan, floorplan_names),
                           (routing, routing_names),
                           (postprocess, postprocess_names)):
            for name in names:
                self.assertIs(getattr(asm, name), getattr(mod, name),
                              f"{mod.__name__}.{name}")

    def test_every_sibling_definition_is_on_the_facade(self):
        # The facade promise is the whole public surface, not only the names
        # the tests mock: every public name a sibling defines (its constants
        # and functions, not what it imports) is reachable as asm.<name>.
        for mod in (floorplan, routing, postprocess):
            defined = {name for name, value in vars(mod).items()
                       if not name.startswith("_")
                       and inspect.getmodule(value) in (None, mod)}
            self.assertTrue(defined, mod.__name__)
            self.assertEqual(sorted(defined - set(vars(asm))), [],
                             mod.__name__)

    def test_removed_dead_symbols_stay_gone(self):
        # Five constants that appeared nowhere but at their definition, the
        # PADS module global build_connectivity used to stash its pads
        # argument in, and the _seg tuple wrapper.
        dead = ("CORE_W_UM", "CORE_H_UM", "UNUSED_PAD_XS", "PLANE_OF_PIN",
                "NET_OF_PIN", "PADS", "_seg")
        for mod in (asm, floorplan, routing, postprocess):
            present = [name for name in dead if hasattr(mod, name)]
            self.assertEqual(present, [], mod.__name__)


class CheckKltReleaseTests(unittest.TestCase):
    """--check's release guard (issue #568), offline: ``klt --version`` is
    stubbed and every geometry step is mocked, so no klt is installed and
    nothing is composed."""

    @classmethod
    def setUpClass(cls):
        provenance = json.loads(
            (ROOT / "layout/run3_top/compose_report.json").read_text()
        )["provenance"]
        cls.release = provenance["klt_version"]
        cls.command = asm.PINNED_CHECK_COMMAND.format(
            klt_reinstall_spec=provenance["klt_reinstall_spec"])
        cls.provenance = provenance

    def run_check(self, klt_on_path, drift=("", "")):
        """Run ``main(['--check'])`` with ``klt --version`` answering
        `klt_on_path` (the version it prints, or an exception it raises) and
        every geometry step mocked: the chip and the LVS reference regenerate
        to the committed bytes with `drift[0]` / `drift[1]` appended. Returns
        (SystemExit's code, or None where main() returns; stdout; the
        subprocess.run replacement; the compose_request replacement)."""
        run = (mock.Mock(side_effect=klt_on_path)
               if isinstance(klt_on_path, Exception)
               else mock.Mock(return_value=mock.Mock(
                   returncode=0, stdout=f"klt {klt_on_path}\n", stderr="")))
        compose = mock.Mock()
        out = io.StringIO()
        reference = (ROOT / "layout/run3_top"
                     / "lvs_reference_drawn.spice").read_text()
        with tempfile.TemporaryDirectory() as tmp:
            composed = Path(tmp) / "run3_top.gds"
            composed.write_bytes(
                (ROOT / "layout/run3_top/run3_top.gds").read_bytes()
                + drift[0].encode())
            compose.return_value = ({}, composed)
            with mock.patch.object(sys, "argv",
                                   ["assemble_run3_top.py", "--check"]), \
                    mock.patch.object(asm.subprocess, "run", run), \
                    mock.patch.multiple(
                        asm,
                        compose_request=compose,
                        run_klt_compose=mock.Mock(return_value="{}"),
                        assert_composed=mock.Mock(return_value={"blocks": []}),
                        apply_mt1_fixup=mock.Mock(),
                        fill_density=mock.Mock(return_value=composed),
                        emit_lvs_reference=mock.Mock(
                            return_value=reference + drift[1])), \
                    contextlib.redirect_stdout(out):
                try:
                    asm.main()
                except SystemExit as e:
                    code = e.code
                else:
                    code = None
        return code, out.getvalue(), run, compose

    def assert_stopped_before_composing(self, reported, *diagnostic):
        """The check exited nonzero naming the recorded release, `reported`
        and the pinned command, composed nothing (the version probe is the
        only subprocess it launched), and gave no drift report."""
        code, out, run, compose = self.run_check(reported)
        self.assertNotIn(code, (None, 0))
        for text in ("wrong klt release", f"`klt {self.release}`", self.command,
                     *diagnostic):
            self.assertIn(text, code)
        self.assertNotIn("drift", code.lower())
        self.assertNotIn("rewrite", code.lower())
        self.assertEqual([c.args[0] for c in run.call_args_list],
                         [["klt", "--version"]])
        compose.assert_not_called()
        self.assertNotIn("DRIFT", out)
        return code

    def test_check_stops_before_composing_on_a_development_build(self):
        """The regression case: a development build that shares the recorded
        release's number is still a different release."""
        code = self.assert_stopped_before_composing(
            f"{self.release}.dev111+g978f7464fae1",
            f"`klt {self.release}.dev111+g978f7464fae1`")
        self.assertIn("development suffix", code)

    def test_check_stops_on_every_release_but_the_recorded_one(self):
        """The full reported version is compared -- not a prefix, not the
        number before a suffix -- and a klt that reports nothing at all
        (none on PATH here) stops the check the same way."""
        self.assert_stopped_before_composing("0.9.3.dev5725",
                                             "`klt 0.9.3.dev5725`")
        self.assert_stopped_before_composing("0.9.20", "`klt 0.9.20`")
        self.assert_stopped_before_composing(
            FileNotFoundError(2, "No such file or directory: 'klt'"),
            "no klt on PATH")

    def test_check_needs_the_recorded_release_to_compare_against(self):
        """Without both provenance fields there is no release to verify
        against: the check stops and says what it could not read, rather
        than compose or compare under an unverified klt."""
        valid = {"klt_version": self.release,
                 "klt_reinstall_spec": f"klayout-tools=={self.release}"}
        reports = [None, {"klt_version": self.release}]
        for field in valid:
            for value in ("", " \t", None, 42):
                reports.append({**valid, field: value})
        for provenance in reports:
            with self.subTest(provenance=provenance):
                with tempfile.TemporaryDirectory() as tmp:
                    if provenance is not None:
                        (Path(tmp) / "compose_report.json").write_text(
                            json.dumps({"provenance": provenance}))
                    with mock.patch.object(asm, "HERE", Path(tmp)):
                        code, out, run, compose = self.run_check(
                            FileNotFoundError("klt"))
                    self.assertNotIn(code, (None, 0))
                    self.assertIn("cannot name the recorded klt release", code)
                    self.assertIn("klt_reinstall_spec", code)
                    self.assertNotIn("drift", code.lower())
                    run.assert_not_called()
                    compose.assert_not_called()
                    self.assertEqual(out, "")

    def test_check_compares_the_committed_bytes_under_the_recorded_release(self):
        """Under the recorded release the guard stands aside: the version
        probe is the only subprocess, the geometry runs, and both committed
        artifacts come back OK."""
        code, out, run, compose = self.run_check(self.release)
        self.assertIsNone(code)
        compose.assert_called_once()
        self.assertEqual([c.args[0] for c in run.call_args_list],
                         [["klt", "--version"]])
        self.assertEqual([line.split()[:2] for line in out.splitlines()],
                         [["OK:", name] for name in asm.ARTIFACTS])

    def test_check_still_fails_on_drifted_content_under_the_recorded_release(self):
        """A real content difference in either artifact still fails the check
        with its drift report and rewrite advice -- the path a wrong release
        is kept from reaching."""
        for which, name in enumerate(asm.ARTIFACTS):
            with self.subTest(artifact=name):
                drift = ["", ""]
                drift[which] = "\n* drifted"
                code, out, _run, compose = self.run_check(self.release, drift)
                compose.assert_called_once()
                self.assertNotIn(code, (None, 0))
                self.assertIn(f"DRIFT: {name}: regenerated sha256 ", out)
                self.assertEqual(
                    code, "regeneration drifted; run without --check to rewrite")

    def test_pinned_check_command_is_documented(self):
        """The README's chip assembly section and the module docstring both
        carry the runnable command the guard names, built from the recorded
        reinstall spec: a pin bump that misses one fails here."""
        self.assertIn(self.command,
                      (ROOT / "layout/run3_top/README.md").read_text())
        self.assertIn(self.command, asm.__doc__)

    def test_pep723_header_pins_the_recorded_release(self):
        """The script's PEP-723 header (issue #652) is what lets ``uv run
        --no-project --script ... --check`` pin its own klt and KLayout
        whatever the host has on PATH; CI's rebuild relies on it, so it must
        name the recorded release and nothing else."""
        deps = pep723_metadata(asm.__file__)["dependencies"]
        self.assertEqual(deps, [f"klayout=={self.provenance['klayout_version']}",
                                self.provenance["klt_reinstall_spec"]])


if __name__ == "__main__":
    unittest.main()
