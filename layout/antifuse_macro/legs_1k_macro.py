"""Build the shuttle-wafer ``poly_res=1k`` ``demo_legs`` macro for ``antifuse_macro``.

GF180MCU-D MPW shuttle wafers fabricate unsalicided P+ poly field resistors at
the ``1 kohm/sq`` sheet-resistance option (``poly_res=1k``, ``ppolyf_u_1k_6p0``).
To preserve the ``7.5 kohm`` nominal program-leg ballast target (``>= 5.0 kohm``
at ``ff, 125 C`` per ``spec/leg-design-record.md`` §2) while matching whole-die
Foundry ``gf180mcu.lvs`` under ``poly_res=1k``, ``program_leg``'s ``RB`` body is
drawn at ``W = 2.0 um, L = 15.0 um`` (``7.5`` squares -> ``7,500 ohm`` nominal)
using ``ppolyf_u_1k_6p0``, leaving the committed ``2 kohm/sq`` characterization
artifacts under ``layout/demo_legs/`` untouched.
"""
from __future__ import annotations

import importlib.util
from pathlib import Path
import sys
import tempfile

import klayout.db as db

HERE = Path(__file__).resolve().parent
LAYOUT = HERE.parent
DEMO_LEGS_DIR = LAYOUT / "demo_legs"
if str(LAYOUT) not in sys.path:
    sys.path.insert(0, str(LAYOUT))

from gds_helpers import add_leaf, via, wire, write_gds  # noqa: E402
from native_deck import (  # noqa: E402
    device_terminals,
    generate_devices,
    leaf_of,
    reference_line,
    subckt,
)


def _load_demo_legs_gen():
    spec = importlib.util.spec_from_file_location("_demo_legs_generate", DEMO_LEGS_DIR / "generate.py")
    if spec is None or spec.loader is None:
        raise ImportError(f"Cannot load {DEMO_LEGS_DIR / 'generate.py'}")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


_legs_gen = _load_demo_legs_gen()
INTERFACE = _legs_gen.INTERFACE
LEGS = _legs_gen.LEGS
LEG_GAP = _legs_gen.LEG_GAP
MOS = _legs_gen.MOS
PIN_PITCH = _legs_gen.PIN_PITCH
TOP = _legs_gen.TOP

# 1 kohm/sq 6.0 V-area unsalicided P+ poly ballast: W = 2.0 um, L = 15.0 um -> 7.5 squares = 7.5 kohm.
RES_1K = {"ppolyf_u_1k_6p0_w2_l15": ("ppolyf_u_1k_6p0", 15.0, 2.0)}


def _devices_1k(leg: str):
    out = []
    for instance, nets_of_device, model, length, width in _legs_gen.devices(leg):
        if model == "ppolyf_u_2k_6p0":
            out.append((instance, nets_of_device, "ppolyf_u_1k_6p0", 15.0, width))
        else:
            out.append((instance, nets_of_device, model, length, width))
    return out


def _draw_leg_1k(leg: str, work: Path, destination: Path) -> None:
    ports, _, _ = subckt(leg)
    rows = _devices_1k(leg)
    layout = db.Layout()
    layout.dbu = 0.0005
    top = layout.create_cell(leg)
    reference = [".subckt " + leg + " " + " ".join(ports)]
    right = 0.0
    first_x = None
    endpoints = []
    nets = list(ports)
    pin_of = {"BL": "BLG_I"}

    for instance, nets_of_device, model, length, width in rows:
        if model.startswith("ppolyf"):
            kind, fingers = next(n for n, v in RES_1K.items() if v == (model, length, width)), 1
        else:
            kind, fingers = leaf_of(model, length, width, MOS)
        cell = layout.cell(kind) or add_leaf(layout, work / (kind + ".gds"), resistors=RES_1K)
        bounds = cell.dbbox()
        x, y = right - bounds.left + 1.2, 1.0 - bounds.bottom
        first_x = first_x if first_x is not None else x
        right = x + bounds.right + 1.2
        placement = top.insert(db.DCellInstArray(cell.cell_index(), db.DTrans(db.DVector(x, y))))
        placement.set_property(1, instance)
        for net, px, py, lane in device_terminals(kind, work, nets_of_device, RES_1K):
            via(layout, top, 36, 35, px + x, py + y)
            wire(layout, top, 36, px + x, py + y, lane + x, py + y)
            endpoints.append((net, lane + x, py + y))
            if net not in nets:
                nets.append(net)
        reference.append(reference_line(instance, nets_of_device, model, length, width, fingers))

    buses = {net: round(top.dbbox().top + 2 + 1.25 * i, 3) for i, net in enumerate(nets)}
    for net, x, y in endpoints:
        wire(layout, top, 36, x, y, x, buses[net])
        via(layout, top, 42, 38, x, buses[net])
    for net, y in buses.items():
        public = net in ports and pin_of.get(net, net) in INTERFACE
        left = 1.0 if public else min(x for n, x, _ in endpoints if n == net)
        wire(layout, top, 42, left, y, right + 1, y)
        if net in ports:
            x = first_x + PIN_PITCH * (1 + INTERFACE.index(pin_of.get(net, net))) if public else right + 1
            top.shapes(layout.layer(42, 10)).insert(db.DText(net, x, y))
    reference.append(".ends")
    dest = destination / leg
    dest.mkdir(parents=True, exist_ok=True)
    (dest / "reference.spice").write_text("\n".join(reference) + "\n")
    write_gds(layout, dest / (leg + ".gds"), dbu=0.001)


def build_legs_1k_macro(out_dir: Path) -> tuple[Path, Path]:
    """Build ``demo_legs.gds`` and ``reference.spice`` (``poly_res=1k``, ``7.5 kohm``) in ``out_dir``."""
    out_dir.mkdir(parents=True, exist_ok=True)
    klt = Path(sys.executable).with_name("klt")
    with tempfile.TemporaryDirectory() as tmp_str:
        work = Path(tmp_str)
        generate_devices(klt, work, MOS, RES_1K)
        for leg in LEGS:
            _draw_leg_1k(leg, work, out_dir)
        _legs_gen.compose(out_dir)
    return out_dir / f"{TOP}.gds", out_dir / "reference.spice"
