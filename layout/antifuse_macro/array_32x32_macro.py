"""Build the shuttle-clean 1,024-cell ``array_32x32`` macro for ``antifuse_macro``.

Preserves the exact 75-pin schematic interface and all 1,024 measurement cells
(12 distinct split masters across Regions I, II, and III) + 256 addressing
selectors of ``design/netlists/array_32x32.spice`` while clearing the shuttle
DRC, antenna, and released-KLT LVS blockers without modifying committed
characterization streams under ``layout/array_32x32/`` or ``layout/cell_candidate2*/``:

1. **Region II at 0° (R0) orientation (``MDN.10d``: 8 -> 0):** Places all 352
   Region II ``nfet_10v0_asym`` access devices unrotated (``R0``) on a compact
   ``12.25 x 13.25 um`` grid instead of ``R90``.
2. **Foundry-aligned 0.36 um 10 V drain COMP enclosure (``CO.4``: 210 -> 0):**
   Widens the centre drain ``COMP`` stripe of ``nfet_10v0_asym`` and
   ``pfet_10v0_asym`` from ``0.22 um`` to ``0.36 um`` (``0.07 um`` contact
   enclosure, matching the PDK's ``testing/unit/fet_10v0_asym.gds``) with a
   symmetric ``+/-0.07 um`` outward x-offset so channel ``L = 0.60 um``, finger
   ``W``, ``drain2ply = 0.16 um``, ``ply_fld = 0.20 um``, and
   ``mvsd_ov_cmp = 0.40 um`` remain exact.
3. **``pfet_10v0_asym`` DNWELL N-well tap O-ring (``DF.13_MV``: 3 -> 0 and
   100% ``klt lvs`` body resolution):** Adds an ``Nwell`` (``21/0``) O-ring
   inside ``ldp8``'s ``DNWELL`` (``0.51 um`` inset for ``NW.5_MV``) covering the
   contacted N+ tap ring while staying completely clear of the active LDMOS
   gates (``mos_derivations.lvs`` ``ldpmos_exclude``).
4. **Bank-guarded minimum-wirelength channel routing (0 ``M4``/``M5`` DRC, paired
   with ``macro_routing.py`` ``Metal3`` select trunks for ``ANT.* = 0``):**
   Routes internal selector/band channels at ``734.080 x 423.560 um`` with
   ``0.150 um`` per-bank ``Metal4`` boundary margins (``>= 0.300 um`` inter-bank
   spacing) and minimum-wirelength vertical spans.
"""
from __future__ import annotations

from collections import defaultdict
from dataclasses import replace
import importlib.util
from pathlib import Path
import sys
import tempfile

import klayout.db as db

HERE = Path(__file__).resolve().parent
LAYOUT = HERE.parent
ARRAY32 = LAYOUT / "array_32x32"
for _p in (str(ARRAY32), str(LAYOUT / "array_core"), str(LAYOUT)):
    if _p not in sys.path:
        sys.path.insert(0, _p)


def _load_array32_generate():
    spec = importlib.util.spec_from_file_location("_array32_generate", ARRAY32 / "generate.py")
    if spec is None or spec.loader is None:
        raise ImportError(f"Cannot load {ARRAY32 / 'generate.py'}")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


_arr32_gen = _load_array32_generate()
CONTROLS = _arr32_gen.CONTROLS
SOURCE = _arr32_gen.SOURCE
TOP = _arr32_gen.TOP
add_capacitor_wells = _arr32_gen.add_capacitor_wells
import_master = _arr32_gen.import_master
master_path = _arr32_gen.master_path
selectors = _arr32_gen.selectors
spice_interface = _arr32_gen.spice_interface
from regions import I, II, III  # noqa: E402
from route_matrix import cell_calls  # noqa: E402
from compact.channels import ChannelSpace  # noqa: E402
from compact.compact_selectors import draw as draw_selector, folded_pass_gate  # noqa: E402
from compact.low_voltage import build as draw_low_voltage_matrix  # noqa: E402
from gds_helpers import METALS, VIAS, via, wire, write_gds  # noqa: E402

DELTA_10V_DBU = 70  # 0.070 um at 0.001 um DBU
CUT_LAYERS = {(33, 0), (35, 0), (38, 0), (40, 0), (41, 0)}

C2_CLEAN_LANDINGS = {
    "cell_candidate2": {"BL": (0.00, 0.00), "WL": (0.00, 2.91), "PL": (5.78, 1.00), "VB": (3.72, 2.99)},
    "cell_candidate2_Amin_G2x": {"BL": (0.00, 0.00), "WL": (0.00, 2.91), "PL": (5.78, 1.00), "VB": (3.72, 2.99)},
    "cell_candidate2_A2x_Gmin": {"BL": (0.00, 0.00), "WL": (0.00, 4.91), "PL": (5.78, 1.00), "VB": (3.72, 2.99)},
    "cell_candidate2_A2x_G2x": {"BL": (0.00, 0.00), "WL": (0.00, 4.91), "PL": (5.78, 1.00), "VB": (3.72, 2.99)},
}


def clean_10v_cell(
    src_cell: db.Cell,
    dst_layout: db.Layout,
    dst_name: str,
    *,
    is_pmos: bool = False,
    keep_texts: bool = False,
) -> db.Cell:
    """Copy ``src_cell`` onto ``dst_layout`` (0.001 um DBU) with 0.07 um drain COMP enclosure."""
    if abs(dst_layout.dbu - 0.001) > 1e-9:
        raise ValueError(f"Expected dst_layout.dbu == 0.001, got {dst_layout.dbu}")
    tmp = db.Layout()
    tmp.dbu = 0.001
    tc = tmp.create_cell("tmp")
    tc.copy_tree(src_cell)
    tc.flatten(-1, True)

    dst = dst_layout.create_cell(dst_name)
    delta = DELTA_10V_DBU

    for li in tmp.layer_indices():
        info = tmp.get_info(li)
        if info.datatype == 10 and not keep_texts:
            continue
        dli = dst_layout.layer(info)
        if (info.layer, info.datatype) in CUT_LAYERS:
            for s in tc.shapes(li).each():
                b = s.bbox()
                cx = (b.left + b.right) // 2
                dx = 0 if abs(cx) <= 40 else (-delta if cx < 0 else delta)
                dst.shapes(dli).insert(b.moved(dx, 0))
        elif info.datatype == 10:
            for s in tc.shapes(li).each():
                if s.is_text():
                    t = s.text
                    dx = 0 if abs(t.x) <= 40 else (-delta if t.x < 0 else delta)
                    dst.shapes(dli).insert(db.Text(t.string, db.Trans(t.x + dx, t.y)))
        else:
            reg = db.Region(tc.shapes(li)).merged()
            for poly in reg.each():
                hull = [
                    db.Point(
                        p.x + (0 if p.x == 0 else (-delta if p.x < 0 else delta)),
                        p.y,
                    )
                    for p in poly.each_point_hull()
                ]
                sp = db.Polygon(hull)
                for h in range(poly.holes()):
                    hole_pts = [
                        db.Point(
                            p.x + (0 if p.x == 0 else (-delta if p.x < 0 else delta)),
                            p.y,
                        )
                        for p in poly.each_point_hole(h)
                    ]
                    sp.insert_hole(hole_pts)
                dst.shapes(dli).insert(sp)

    if is_pmos:
        dnw = db.Region(dst.shapes(dst_layout.layer(12, 0))).bbox()
        poly_b = db.Region(dst.shapes(dst_layout.layer(30, 0))).bbox()
        pcomp_in = (
            db.Region(dst.shapes(dst_layout.layer(22, 0)))
            & db.Region(dst.shapes(dst_layout.layer(12, 0)))
            & db.Region(dst.shapes(dst_layout.layer(31, 0)))
        ).bbox()
        outer = dnw.enlarged(-510, -510)
        inner = db.Box(poly_b.left - 130, pcomp_in.bottom, poly_b.right + 130, pcomp_in.top)
        dst.shapes(dst_layout.layer(21, 0)).insert(db.Region(outer) - db.Region(inner))

    return dst


def _build_clean_hv10_source(name: str, orig_dir: Path, out_dir: Path) -> None:
    """Build a 0-CO.4 / 0-DF.13_MV source GDS for ``ls_hv10`` or ``pg_n10``."""
    out_dir.mkdir(parents=True, exist_ok=True)
    src = db.Layout()
    src.read(str(orig_dir / f"{name}.gds"))
    orig_top = src.top_cell()

    # Map each subcell in ls_hv10 / pg_n10: clean 10V leaves, copy 3.3V leaves unchanged.
    layout = db.Layout()
    layout.dbu = 0.001
    top = layout.create_cell(name)

    insts = sorted(orig_top.each_inst(), key=lambda i: i.dtrans.disp.x)
    leaves: dict[str, db.Cell] = {}
    for inst in insts:
        kind = inst.cell.name
        if kind not in leaves:
            if kind in ("ldn20", "ldn25", "ldp8"):
                leaves[kind] = clean_10v_cell(
                    inst.cell, layout, kind, is_pmos=(kind == "ldp8"), keep_texts=False
                )
            else:
                c = layout.create_cell(kind)
                c.copy_tree(inst.cell)
                leaves[kind] = c

    # Re-read the schematic to wire device terminals at their shifted x coordinates,
    # mirroring layout/array_addressing/generate.py so compact_selectors.draw can
    # repack them seamlessly.
    spice_path = LAYOUT.parent / "design/netlists" / f"{name}.spice"
    lines = spice_path.read_text().splitlines()
    interface = next(l for l in lines if l.startswith(".subckt")).split()[2:]
    ports = [tok for tok in interface if "=" not in tok]
    calls = [l.split() for l in lines if l.startswith("XM")]
    nets = ports + (["INB"] if name.startswith("ls_") else [])

    # Read 3.3V contact offsets directly from the original ls_hv10 GDS for n33/p33.
    from compact.compact_selectors import transistor_contacts  # noqa: E402

    orig_contacts = transistor_contacts(src, orig_top)
    asym_widths = {"ldn20": 20.0, "ldn25": 25.0, "ldp8": 8.0}

    right = 0.0
    endpoints: list[tuple[str, float, float]] = []
    for inst, call in zip(insts, calls, strict=True):
        kind = inst.cell.name
        cell = leaves[kind]
        bounds = cell.dbbox()
        x = round(right - bounds.left + 1.2, 3)
        y = round(1.0 - bounds.bottom, 3)
        right = round(x + bounds.right + 1.2, 3)
        top.insert(db.DCellInstArray(cell.cell_index(), db.DTrans(db.DVector(x, y))))

        if kind in asym_widths:
            drain, gate, source_net, body = call[1:5]
            w_tot = asym_widths[kind]
            gate_y = w_tot / 4.0 + (1.21 if kind == "ldp8" else 0.91)
            pts = [
                (source_net, -1.79, 0.0),
                (source_net, 1.79, 0.0),
                (drain, 0.0, 0.0),
                (gate, -0.94, gate_y),
                (gate, 0.94, gate_y),
                (body, 2.55, 0.0),
            ]
            if kind == "ldp8":
                pts.append(("VSS", 6.07, 0.0))
            for net, px, py in pts:
                via(layout, top, 36, 35, round(px + x, 3), round(py + y, 3))
                wire(layout, top, 36, round(px + x, 3), round(py + y, 3), round(px + x, 3), round(py + y, 3))
                endpoints.append((net, round(px + x, 3), round(py + y, 3)))
        else:
            old_disp = inst.dtrans.disp
            for pt, lift, net in orig_contacts.values():
                if inst.bbox().contains(pt):
                    px = round(x + src.dbu * pt.x - old_disp.x, 3)
                    py = round(y + src.dbu * pt.y - old_disp.y, 3)
                    lx = round(x + src.dbu * lift - old_disp.x, 3)
                    via(layout, top, 36, 35, px, py)
                    wire(layout, top, 36, px, py, lx, py)
                    endpoints.append((net, lx, py))

    buses = {net: round(top.dbbox().top + 2.0 + 1.25 * i, 3) for i, net in enumerate(nets)}
    for net, ex, ey in endpoints:
        wire(layout, top, 36, ex, ey, ex, buses[net])
        via(layout, top, 42, 38, ex, buses[net])
    for net, by in buses.items():
        left_x = min(ex for n, ex, _ in endpoints if n == net)
        wire(layout, top, 42, left_x, by, round(right + 1.0, 3), by)
        if net in ports:
            top.shapes(layout.layer(42, 10)).insert(db.DText(net, round(right + 1.0, 3), by))

    write_gds(layout, out_dir / f"{name}.gds")
    (out_dir / "reference.spice").write_bytes((orig_dir / "reference.spice").read_bytes())


def build_region_ii_r0(region, dest: Path) -> None:
    """Build Region II with all 352 10 V access devices at 0° (R0) and 0 CO.4."""
    dest.mkdir(parents=True, exist_ok=True)
    pitch_x, pitch_y = 12.25, 13.25
    word_y, body_y, spine_x = 5.45, 5.85, -4.00

    layout = db.Layout()
    layout.dbu = 0.001
    top = layout.create_cell(region.top)
    calls = cell_calls(region)

    leaves: dict[str, db.Cell] = {}
    for name in sorted({n for n, _ in calls.values()}):
        cell_dir = LAYOUT / name
        src = db.Layout()
        src.read(str(cell_dir / f"{name}.gds"))
        leaves[name] = clean_10v_cell(
            src.top_cell(), layout, name, is_pmos=False, keep_texts=False
        )

    def tr_wire(layer: int, x1: float, y1: float, x2: float, y2: float, width: float = 0.50) -> None:
        wire(layout, top, layer, x1, y1, x2, y2, width)

    def ladder(x: float, y: float, lower: int, upper: int) -> None:
        for i in range(lower - 1, upper - 1):
            via(layout, top, METALS[i + 1], VIAS[i], x, y, width=0.50)

    def label(name: str, metal: int, x: float, y: float) -> None:
        top.shapes(layout.layer(metal, 10)).insert(db.DText(name, x, y))

    for (row, col), (name, _fields) in sorted(calls.items()):
        x = round((col - region.columns.start) * pitch_x, 3)
        y = round(row * pitch_y, 3)
        top.insert(db.DCellInstArray(leaves[name].cell_index(), db.DTrans(db.DVector(x, y))))
        for pin, end_layer in (("BL", 4), ("WL", 3), ("PL", 5), ("VB", 2)):
            px, py = C2_CLEAN_LANDINGS[name][pin]
            tx, ty = round(x + px, 3), round(y + py, 3)
            ladder(tx, ty, 1, end_layer)
            if pin == "WL":
                tr_wire(42, tx, ty, tx, round(y + word_y, 3))
            elif pin == "VB":
                tr_wire(34, tx, ty, tx, ty)
                tr_wire(36, tx, ty, tx, round(y + body_y, 3))

    last_x = round((len(region.columns) - 1) * pitch_x, 3)
    last_y = round(region.last_row * pitch_y, 3)
    common = C2_CLEAN_LANDINGS[region.candidate]
    body_x = max(C2_CLEAN_LANDINGS[name]["VB"][0] for name in leaves)
    for row in region.rows:
        y = round(row * pitch_y, 3)
        for pin, metal, dy in (("WL", 42, word_y), ("PL", 81, common["PL"][1])):
            x0 = common[pin][0]
            tr_wire(metal, x0, round(y + dy, 3), round(last_x + x0, 3), round(y + dy, 3))
            label(f"{pin}_{row}_{region.name}", metal, x0, round(y + dy, 3))
        tr_wire(36, spine_x, round(y + body_y, 3), round(last_x + body_x, 3), round(y + body_y, 3))
        ladder(spine_x, round(y + body_y, 3), 2, 4)
    for col in region.columns:
        x = round((col - region.columns.start) * pitch_x + common["BL"][0], 3)
        tr_wire(46, x, common["BL"][1], x, round(last_y + 0.42, 3))
        label(f"BL_{col}", 46, x, common["BL"][1])
    tr_wire(46, spine_x, body_y, spine_x, round(last_y + body_y, 3))
    label(region.body, 46, spine_x, body_y)

    write_gds(layout, dest / f"{region.top}.gds")
    (dest / "reference.spice").write_bytes((region.directory / "reference.spice").read_bytes())


def _route_channels_clean(
    layout: db.Layout,
    top: db.Cell,
    public: set[str],
    endpoints: dict[str, dict[float, list[float]]],
    banks: list[tuple[float, float, dict[str, list[tuple[float, float]]]]],
    shelves: list[tuple[float, float]],
    trace,
    contact,
) -> None:
    """Connect band and selector terminals on shared M4 tracks and M5 buses across full height."""

    def bus_width(net: str) -> float:
        return 1.6 if net.startswith(("VSS", "VDD", "BLG_", "PLG_")) else 0.5

    horizontal = db.Region(top.begin_shapes_rec(layout.layer(81, 0))).merged()
    bynet = defaultdict(list)
    for net, trunks in endpoints.items():
        for x, ys in trunks.items():
            bynet[net].append((x, x, ys))
    for start, width, stops in banks:
        for net, points in stops.items():
            bynet[net].append((start, start + width, [y for _x, y in points]))

    def span(x: float, ex: float, y: float, w: float) -> db.Box:
        h = w / 2.0
        return db.DBox(x - h, y - h, ex + h, y + h).to_itype(layout.dbu)

    shelf_x = {x for x, _ in shelves}
    space = ChannelSpace(layout, top)
    occupied = defaultdict(list)
    levels: dict[str, float] = {}
    y_search_limit = max(1200, int((top.dbbox().top + 25.0) * 5))

    for net, groups in sorted(bynet.items(), key=lambda item: (-len(item[1]), item[0])):
        if len(groups) == 1 and net not in public:
            continue
        left = min(x for x, _ex, _ys in groups)
        right = max(ex for _x, ex, _ys in groups) + 0.75
        lo = 184 if any(x in shelf_x for x, ex, _stops in groups if ex > x) else 0

        def cost(i: float) -> float:
            length = sum(
                max(max(stops), i) - min(min(stops), i) for _, _, stops in groups
            )
            return length - 0.001 * space.credit("x", i, left, right)

        w = bus_width(net)
        for index in sorted(range(lo * 5, y_search_limit), key=lambda idx: cost(idx / 5)):
            y = index / 5.0
            if any(
                abs(y - j / 5.0) < (w + ow) / 2.0 + 0.4599
                and x <= right + (w + ow) / 2.0 + 0.46
                and ex >= left - (w + ow) / 2.0 - 0.46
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

    trunk_width: dict[tuple[str, float], float] = {}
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
            ys = [y for _x, y in points]
            if net in levels:
                ys.append(levels[net])
            spans.append((min(ys), max(ys), net, points))
        tracks = [
            round(start + 0.5 + i * 0.1, 3) for i in range(int((width - 1) / 0.1) + 1)
        ]
        used: list[tuple[float, float, float]] = []
        for low, high, net, points in sorted(spans):
            w = 1.6 if net.startswith(("VSS", "VDD")) else 0.5

            def fits(x: float) -> bool:
                if x - w / 2.0 < start + 0.15 or x + w / 2.0 > start + width - 0.15:
                    return False
                return all(
                    abs(tx - x) >= (w + ow) / 2.0 + 0.2799
                    or end + (w + ow) / 2.0 + 0.2799 <= low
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
                                x - w / 2.0 - 0.28,
                                low - w / 2.0 - 0.28,
                                x + w / 2.0 + 0.28,
                                high + w / 2.0 + 0.28,
                            ).to_itype(layout.dbu)
                        )
                    ).is_empty()
                ]
            if not available:
                raise ValueError(
                    f"No M4 track at {start} for {net} ({low}, {high}); width={width}"
                )
            x = min(
                available,
                key=lambda x: sum(abs(px - x) for px, _y in points)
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


def build_array_32x32_macro(out_dir: Path) -> tuple[Path, Path]:
    """Generate shuttle-clean ``array_32x32.gds`` and ``reference.spice`` in ``out_dir``."""
    out_dir.mkdir(parents=True, exist_ok=True)
    regions_cfg = (
        replace(I, pitch=(7.62, 5.7), body_y=4.55),
        II,
        replace(III, pitch=(9.38, 5.7), body_y=4.55),
    )

    with tempfile.TemporaryDirectory() as tmp_str:
        work = Path(tmp_str)
        dirs: dict[str, Path] = {}
        for name in CONTROLS:
            dirs[name] = work / name
            if name == "pg_n06":
                folded_pass_gate(name, master_path(name), dirs[name])
            elif name in ("ls_hv10", "pg_n10"):
                clean_src = work / f"src_{name}"
                _build_clean_hv10_source(name, master_path(name), clean_src)
                draw_selector(name, clean_src, dirs[name])
            else:
                draw_selector(name, master_path(name), dirs[name])

        for region in regions_cfg:
            folder = work / region.top
            folder.mkdir(exist_ok=True)
            if region.name == "II":
                build_region_ii_r0(region, folder)
            else:
                draw_low_voltage_matrix(region, folder)
            dirs[region.top] = folder

        layout = db.Layout()
        layout.dbu = 0.001
        top = layout.create_cell(TOP)
        source = SOURCE.read_text()
        public = set(spice_interface(source, TOP))
        calls = selectors(source)

        masters, pins, interfaces = {}, {}, {}
        for name, directory in dirs.items():
            masters[name], pins[name] = import_master(layout, name, directory)
            interfaces[name] = spice_interface(
                (directory / "reference.spice").read_text(), name
            )

        names = [region.top for region in regions_cfg] + list(CONTROLS)
        reference = [(dirs[name] / "reference.spice").read_text().strip() for name in names]
        reference.append(".subckt " + TOP + " " + " ".join(spice_interface(source, TOP)))
        for region in regions_cfg:
            reference.append(
                " ".join(["Xregion_" + region.name, *interfaces[region.top], region.top])
            )
        reference.extend(" ".join([ident, *nets, name]) for ident, name, nets in calls)
        reference.append(".ends")
        ref_path = out_dir / "reference.spice"
        ref_path.write_text("\n".join(reference) + "\n")

        def place(name: str, ident: str, x: float, y: float, rotated: bool = False) -> db.DTrans:
            trans = db.DTrans(2 if rotated else 0, False, x, y)
            inst = top.insert(db.DCellInstArray(masters[name].cell_index(), trans))
            inst.set_property(1, ident)
            return trans

        def trace(layer: int, x: float, y: float, ex: float, ey: float, width: float = 0.5) -> None:
            wire(layout, top, layer, x, y, ex, ey, width)

        def contact(layer: int, x: float, y: float) -> None:
            trace({42: 40, 81: 41}[layer], x, y, x, y, 0.26)
            trace(46, x, y, x, y)

        endpoints: dict[str, dict[float, list[float]]] = defaultdict(lambda: defaultdict(list))
        banks = []
        pairs = list(zip(calls[::2], calls[1::2], strict=True))
        low_w, high_w = 30.0, 58.5
        shelves: list[tuple[float, float]] = []
        left = 3 * low_w + 2 * high_w
        for region in regions_cfg:
            name, band = region.top, region.name
            origin = round(left - masters[name].dbbox().left + 0.65, 3)
            bottom = 7.0 if band == "II" else 3.5
            place(name, "Xregion_" + band, origin, bottom)
            if band in ("I", "II"):
                add_capacitor_wells(
                    layout,
                    top,
                    masters[name],
                    origin,
                    bottom,
                    len(region.rows) * len(region.columns),
                )
            obstacles = [
                p.bbox().to_dtype(layout.dbu)
                for p in db.Region(masters[name].begin_shapes_rec(layout.layer(46, 0)))
                .merged()
                .each()
            ]
            lane = 0.0
            for pin in interfaces[name]:
                metal, px, py = pins[name][pin]
                x, y = round(origin + px, 3), round(bottom + py, 3)
                if metal != 46:
                    for obstacle in sorted(obstacles, key=lambda b: b.left):
                        if obstacle.left - 0.535 < lane < obstacle.right + 0.535:
                            lane = round(obstacle.right + 0.535, 3)
                    trace(metal, x, y, round(origin + lane, 3), y)
                    x = round(origin + lane, 3)
                    contact(metal, x, y)
                    lane = round(lane + 0.80, 3)
                endpoints[pin][x].append(y)
            left = round(
                origin
                + max(masters[name].dbbox().right, lane)
                + (2.1 if region.name == "III" else 1.2),
                3,
            )

        def order(pair):
            ident = pair[0][0].split("_")
            return (pair[0][2][-1], int(ident[1]), ident[0])

        low = sorted((p for p in pairs if p[0][1] == "ls_hv06"), key=order)
        high = sorted((p for p in pairs if p[0][1] == "ls_hv10"), key=order)
        # 85 low-voltage pairs across 6 columns (<= 15 pairs/col, height 231 um << 430 um)
        # and 43 high-voltage pairs across 4 columns (<= 11 pairs/col, height 197 um << 430 um).
        columns = [low[j : j + 15] for j in range(0, 90, 15)]
        columns += [high[j : j + 11] for j in range(0, 44, 11)]
        right = left
        left = 0.0
        placements = []
        for idx in (0, 1, 2, 6, 7, 8, 9, 3, 4, 5):
            if idx == 8:
                left = right
            column = columns[idx]
            width = high_w if column[0][0][1] == "ls_hv10" else low_w
            placements.append((left, 1.0, width, column))
            left = round(left + width, 3)

        for col_left, base, width, column in placements:
            stops = defaultdict(list)
            for row, (shifter, switch) in enumerate(column):
                hv = shifter[1] == "ls_hv10"
                for slot, (ident, cname, args) in enumerate((shifter, switch)):
                    if slot and hv:
                        tr = place(cname, ident, round(col_left + 55.4, 3), round(base + 17.5, 3), True)
                    elif slot:
                        tr = place(cname, ident, round(col_left + 20.65, 3), base)
                    else:
                        tr = place(cname, ident, round(col_left + 0.45, 3), base)
                    for formal, net in zip(interfaces[cname], args, strict=True):
                        _metal, px, py = pins[cname][formal]
                        site = tr * db.DPoint(px, py)
                        stops[net].append((round(site.x, 3), round(site.y, 3)))
                base = round(base + (17.85 if hv else 15.4), 3)
                if hv and row + 1 < len(column) and column[row + 1][0][1] != shifter[1]:
                    base = round(base + 0.65, 3)
            banks.append((col_left, width, stops))

        _route_channels_clean(layout, top, public, endpoints, banks, shelves, trace, contact)
        gds_path = out_dir / f"{TOP}.gds"
        write_gds(layout, gds_path)
        return gds_path, ref_path


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as d:
        gds, ref = build_array_32x32_macro(Path(d))
        ly = db.Layout()
        ly.read(str(gds))
        b = ly.top_cell().dbbox()
        print(f"Built {TOP}: bbox=({b.left:.3f},{b.bottom:.3f})-({b.right:.3f},{b.top:.3f}) wh=({b.width():.3f}x{b.height():.3f})")
