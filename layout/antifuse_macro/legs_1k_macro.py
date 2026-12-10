"""Build the shuttle-wafer ``poly_res=1k`` ``demo_legs`` macro for ``antifuse_macro``.

Delegates leg placement and routing directly to ``layout/demo_legs/generate.py``'s
``draw_leg`` and ``compose`` with ``RES_1K`` (``ppolyf_u_1k_6p0``,
``W = 2.0 um, L = 15.0 um`` -> ``7.5`` squares = ``7,500 ohm`` nominal on
``poly_res=1k`` GF180MCU-D shuttle silicon, ``>= 5.72 kohm`` at ``res_ff, 125 C``;
see ``spec/run3-macro-1k-and-hv10-pullup-decision.md``), leaving the committed
``2 kohm/sq`` standalone artifacts under ``layout/demo_legs/`` untouched.
"""
from __future__ import annotations

import importlib.util
from pathlib import Path
import sys
import tempfile

HERE = Path(__file__).resolve().parent
LAYOUT = HERE.parent
DEMO_LEGS_DIR = LAYOUT / "demo_legs"
if str(LAYOUT) not in sys.path:
    sys.path.insert(0, str(LAYOUT))

from native_deck import generate_devices  # noqa: E402


def _load_demo_legs_gen():
    spec = importlib.util.spec_from_file_location("_demo_legs_generate", DEMO_LEGS_DIR / "generate.py")
    if spec is None or spec.loader is None:
        raise ImportError(f"Cannot load {DEMO_LEGS_DIR / 'generate.py'}")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


_legs_gen = _load_demo_legs_gen()
LEGS = _legs_gen.LEGS
MOS = _legs_gen.MOS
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


def build_legs_1k_macro(out_dir: Path) -> tuple[Path, Path]:
    """Build ``demo_legs.gds`` and ``reference.spice`` (``poly_res=1k``, ``7.5 kohm``) in ``out_dir``."""
    out_dir.mkdir(parents=True, exist_ok=True)
    klt = Path(sys.executable).with_name("klt")
    # Use the ports and pin lanes of the nine-port shuttle assembly.
    reference = (DEMO_LEGS_DIR / "nine_port/reference.spice").read_text()
    ports = {}
    for line in reference.splitlines():
        if line.startswith(".subckt "):
            _, name, *pins = line.split()
            ports[name] = pins
    with tempfile.TemporaryDirectory() as tmp_str:
        work = Path(tmp_str)
        generate_devices(klt, work, MOS, RES_1K)
        for leg in LEGS:
            _legs_gen.draw_leg(leg, work, out_dir, resistors=RES_1K, rows=_devices_1k(leg),
                               ports=ports[leg], interface=ports[TOP])
        _legs_gen.compose(out_dir, interface=ports[TOP])
    return out_dir / f"{TOP}.gds", out_dir / "reference.spice"
