"""Single source of truth for the pad-free ``antifuse_macro`` core block.

Defines:
  * the fixed ``896.000 x 1274.000 um`` ``(0, 0)``-origin macro outline
    (``1600 x 0.56 um`` by ``325 x 3.92 um`` — exact integer micrometres and
    exact multiples of the ``GF018hv5v_mcu_sc7`` standard-cell site),
  * the fixed sub-block floorplan for ``antifuse_digital_top``, ``demo_legs``,
    and the swappable array bay across ``region_i`` (default 0-DRC anchor,
    352 cells), ``array_32x32`` (1,024-cell hot-swap), and ``demo_top``
    (9-cell fallback),
  * the fixed 25-pin M4/M5 perimeter pin table (identical pin names, layers,
    directions, and ``RECT`` coordinates across all three variants so top-level
    RTL and die routing stay unchanged across hot-swaps).
"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

HERE = Path(__file__).resolve().parent
LAYOUT_DIR = HERE.parent
ROOT = LAYOUT_DIR.parent

MACRO_NAME = "antifuse_macro"
DBU_UM = 0.001

# Exact integer micrometres AND exact multiples of GF018hv5v_mcu_sc7 (0.56 x 3.92 um):
#   896.000 = 1600 * 0.56
#   1274.000 = 325 * 3.92
# Fits inside a 1300 x 1400 um core region with >400 um horizontal and 126 um vertical margin.
SITE_NAME = "GF018hv5v_mcu_sc7"
SITE_WIDTH_UM = 0.560
SITE_HEIGHT_UM = 3.920
MACRO_WIDTH_UM = 896.000
MACRO_HEIGHT_UM = 1274.000
MACRO_BBOX_UM = (0.000, 0.000, MACRO_WIDTH_UM, MACRO_HEIGHT_UM)

DEFAULT_VARIANT = "array_32x32"
VARIANTS = ("array_32x32", "region_i", "demo_top")

# Placed sub-block lower-left origins (um) inside (0, 0)-(896, 1274).
DIGITAL_ORIGIN_UM = (56.000, 56.000)
LEGS_ORIGIN_UM = (276.000, 380.000)
VARIANT_ARRAY_ORIGIN_UM = {
    "region_i": (76.000, 860.000),
    "array_32x32": (76.000, 688.000),
    "demo_top": (76.000, 576.000),
}

# Routed digital macro build per variant (post-A2, with the ``bd_detect`` capture
# input). The placed GDS, the reference CDL and the klt LVS reference all read
# this one table, so layout and reference cannot name different builds.
DIGITAL_DIR = {
    "array_32x32": "rtl/pnr/a2",
    "region_i": "rtl/pnr/a2",
    "demo_top": "rtl/pnr/n3/a2",
}
# Digital inputs with no source inside this macro (the breakdown front end, #818,
# and the on-die pump are absent), tied to digital VSS so no gate floats. They
# add no boundary pin.
DIGITAL_TIED_LOW = ("bd_detect", "pump_ready")


def digital_gds(variant: str) -> Path:
    return ROOT / DIGITAL_DIR[variant] / "antifuse_digital_top.gds"


# GDS layer numbers (GF180MCU 5LM)
PR_BNDRY = (0, 0)
PAD_OPENING_LAYER = (37, 0)
GDS_LAYER_OF_METAL = {
    "Metal1": 34,
    "Metal2": 36,
    "Metal3": 42,
    "Metal4": 46,
    "Metal5": 81,
}

ALL = VARIANTS
ONLY_32 = ("array_32x32",)


@dataclass(frozen=True)
class BoundaryPin:
    name: str
    lef_dir: str          # INPUT, OUTPUT, INOUT
    verilog_dir: str      # input, output, inout
    lef_use: str          # SIGNAL, POWER, GROUND
    side: str             # SOUTH, EAST, NORTH
    layer: str            # Metal4 or Metal5
    rect_um: tuple[float, float, float, float]
    label_um: tuple[float, float]
    active_variants: tuple[str, ...]
    domain: str           # power, ground, digital, analog, hv_analog
    purpose: str
    extra_ports: tuple[tuple[str, tuple[float, float, float, float]], ...] = ()

    @property
    def gds_layer(self) -> int:
        return GDS_LAYER_OF_METAL[self.layer]

    @property
    def all_ports(self) -> tuple[tuple[str, tuple[float, float, float, float]], ...]:
        return ((self.layer, self.rect_um), *self.extra_ports)


# Clear PDN windows where top-level OpenROAD pdngen is allowed to cross into the
# macro supply bars on the orthogonal PDN layer (zero internal signal metal inside):
#   * West M4 supply bars (x = 1.92..14.32, y = 56..288) accept horizontal Metal5 PDN straps
#   * South-East M5 supply bars (x = 336..896, y = 34..74) accept vertical Metal4 PDN straps
WEST_PDN_M5_WINDOW_UM = (0.000, 54.000, 16.320, 290.000)
SE_PDN_M4_WINDOW_UM = (336.000, 32.000, MACRO_WIDTH_UM, 76.000)

# Canonical 25-pin boundary table (fixed across all three array variants).
#   * South Metal4 pins sit on exact 0.56 um vertical routing tracks (14.0 um = 25 * 0.56 um grid).
#   * East Metal5 pins sit on exact 0.90 um horizontal routing tracks (36.0 um = 40 * 0.90 um grid).
#   * North Metal4 pins sit on exact 0.56 um vertical routing tracks (28.0 um = 50 * 0.56 um grid).
BOUNDARY_PINS: tuple[BoundaryPin, ...] = (
    # --- Power and ground (2 pins; dual East M5 + West M4 ports for top-level PDN & ring access) ---
    BoundaryPin(
        name="VDD",
        lef_dir="INOUT",
        verilog_dir="inout",
        lef_use="POWER",
        side="EAST",
        layer="Metal5",
        rect_um=(336.000, 70.000, 896.000, 74.000),
        label_um=(892.000, 72.000),
        active_variants=ALL,
        domain="power",
        purpose="Digital 5 V supply connected to all digital M5 VDD straps (East M5 bar + West M4 PDN bar).",
        extra_ports=(("Metal4", (1.920 + 8.400, 56.000, 5.920 + 8.400, 288.000)),),  # (10.320..14.320, cx=12.320=22*0.56)
    ),
    BoundaryPin(
        name="VSS",
        lef_dir="INOUT",
        verilog_dir="inout",
        lef_use="GROUND",
        side="EAST",
        layer="Metal5",
        rect_um=(336.000, 34.000, 896.000, 38.000),
        label_um=(892.000, 36.000),
        active_variants=ALL,
        domain="ground",
        purpose="Digital ground return connected to all digital M5 VSS straps (East M5 bar + West M4 PDN bar).",
        extra_ports=(("Metal4", (1.920, 56.000, 5.920, 288.000)),),  # cx=3.920=7*0.56
    ),

    # --- Digital clock, reset, and SPI control (8 pins on SOUTH perimeter, Metal4 vertical) ---
    BoundaryPin(
        name="clk",
        lef_dir="INPUT",
        verilog_dir="input",
        lef_use="SIGNAL",
        side="SOUTH",
        layer="Metal4",
        rect_um=(83.440, 0.000, 84.560, 8.000),
        label_um=(84.000, 4.000),
        active_variants=ALL,
        domain="digital",
        purpose="Digital sequencer clock input (50 ns characterized period).",
    ),
    BoundaryPin(
        name="rst_n",
        lef_dir="INPUT",
        verilog_dir="input",
        lef_use="SIGNAL",
        side="SOUTH",
        layer="Metal4",
        rect_um=(111.440, 0.000, 112.560, 8.000),
        label_um=(112.000, 4.000),
        active_variants=ALL,
        domain="digital",
        purpose="Active-low asynchronous digital reset.",
    ),
    BoundaryPin(
        name="sclk",
        lef_dir="INPUT",
        verilog_dir="input",
        lef_use="SIGNAL",
        side="SOUTH",
        layer="Metal4",
        rect_um=(139.440, 0.000, 140.560, 8.000),
        label_um=(140.000, 4.000),
        active_variants=ALL,
        domain="digital",
        purpose="SPI mode 0 serial clock input.",
    ),
    BoundaryPin(
        name="mosi",
        lef_dir="INPUT",
        verilog_dir="input",
        lef_use="SIGNAL",
        side="SOUTH",
        layer="Metal4",
        rect_um=(167.440, 0.000, 168.560, 8.000),
        label_um=(168.000, 4.000),
        active_variants=ALL,
        domain="digital",
        purpose="SPI mode 0 serial data input (MSB first).",
    ),
    BoundaryPin(
        name="miso",
        lef_dir="OUTPUT",
        verilog_dir="output",
        lef_use="SIGNAL",
        side="SOUTH",
        layer="Metal4",
        rect_um=(195.440, 0.000, 196.560, 8.000),
        label_um=(196.000, 4.000),
        active_variants=ALL,
        domain="digital",
        purpose="SPI mode 0 serial data output.",
    ),
    BoundaryPin(
        name="miso_oe",
        lef_dir="OUTPUT",
        verilog_dir="output",
        lef_use="SIGNAL",
        side="SOUTH",
        layer="Metal4",
        rect_um=(223.440, 0.000, 224.560, 8.000),
        label_um=(224.000, 4.000),
        active_variants=ALL,
        domain="digital",
        purpose="Active-high output enable for tri-stating shared MISO when cs_n is high.",
    ),
    BoundaryPin(
        name="cs_n",
        lef_dir="INPUT",
        verilog_dir="input",
        lef_use="SIGNAL",
        side="SOUTH",
        layer="Metal4",
        rect_um=(251.440, 0.000, 252.560, 8.000),
        label_um=(252.000, 4.000),
        active_variants=ALL,
        domain="digital",
        purpose="Active-low SPI chip select input.",
    ),
    BoundaryPin(
        name="busy",
        lef_dir="OUTPUT",
        verilog_dir="output",
        lef_use="SIGNAL",
        side="SOUTH",
        layer="Metal4",
        rect_um=(279.440, 0.000, 280.560, 8.000),
        label_um=(280.000, 4.000),
        active_variants=ALL,
        domain="digital",
        purpose="Sequencer busy status output during program or read operations.",
    ),

    # --- Analog / HV supplies and biases (9 pins on EAST perimeter, Metal5 horizontal) ---
    BoundaryPin(
        name="VPP",
        lef_dir="INOUT",
        verilog_dir="inout",
        lef_use="SIGNAL",
        side="EAST",
        layer="Metal5",
        rect_um=(888.000, 142.400, 896.000, 145.600),
        label_um=(892.000, 144.000),
        active_variants=ALL,
        domain="hv_analog",
        purpose="High-voltage programming supply routed directly to demo_legs.VPP (3.2 um wide feed).",
    ),
    BoundaryPin(
        name="VDDH_I",
        lef_dir="INOUT",
        verilog_dir="inout",
        lef_use="SIGNAL",
        side="EAST",
        layer="Metal5",
        rect_um=(888.000, 179.100, 896.000, 180.900),
        label_um=(892.000, 180.000),
        active_variants=ALL,
        domain="hv_analog",
        purpose="Region I level-shifter high-side supply routed to array.VDDH_I.",
    ),
    BoundaryPin(
        name="VDDH_II",
        lef_dir="INOUT",
        verilog_dir="inout",
        lef_use="SIGNAL",
        side="EAST",
        layer="Metal5",
        rect_um=(888.000, 215.100, 896.000, 216.900),
        label_um=(892.000, 216.000),
        active_variants=ONLY_32,
        domain="hv_analog",
        purpose="Region II level-shifter high-side supply (active in array_32x32; isolated landing pin in region_i/demo_top).",
    ),
    BoundaryPin(
        name="VDDH_III",
        lef_dir="INOUT",
        verilog_dir="inout",
        lef_use="SIGNAL",
        side="EAST",
        layer="Metal5",
        rect_um=(888.000, 251.100, 896.000, 252.900),
        label_um=(892.000, 252.000),
        active_variants=ONLY_32,
        domain="hv_analog",
        purpose="Region III level-shifter high-side supply (active in array_32x32; isolated landing pin in region_i/demo_top).",
    ),
    BoundaryPin(
        name="VCLAMP",
        lef_dir="INOUT",
        verilog_dir="inout",
        lef_use="SIGNAL",
        side="EAST",
        layer="Metal5",
        rect_um=(888.000, 287.100, 896.000, 288.900),
        label_um=(892.000, 288.000),
        active_variants=ALL,
        domain="analog",
        purpose="Read-leg cascode clamp gate bias routed to demo_legs.VCLAMP.",
    ),
    BoundaryPin(
        name="IREF",
        lef_dir="INOUT",
        verilog_dir="inout",
        lef_use="SIGNAL",
        side="EAST",
        layer="Metal5",
        rect_um=(888.000, 323.100, 896.000, 324.900),
        label_um=(892.000, 324.000),
        active_variants=ALL,
        domain="analog",
        purpose="Read-leg reference bias current input routed to demo_legs.IREF.",
    ),
    BoundaryPin(
        name="LEG_VDD",
        lef_dir="INOUT",
        verilog_dir="inout",
        lef_use="SIGNAL",
        side="EAST",
        layer="Metal5",
        rect_um=(888.000, 359.100, 896.000, 360.900),
        label_um=(892.000, 360.000),
        active_variants=ALL,
        domain="analog",
        purpose="Program/read leg logic-side supply routed to demo_legs.VDD.",
    ),
    BoundaryPin(
        name="VDDL",
        lef_dir="INOUT",
        verilog_dir="inout",
        lef_use="SIGNAL",
        side="EAST",
        layer="Metal5",
        rect_um=(888.000, 395.100, 896.000, 396.900),
        label_um=(892.000, 396.000),
        active_variants=ALL,
        domain="analog",
        purpose="Array level-shifter logic-side supply routed to array.VDDL.",
    ),
    BoundaryPin(
        name="VSS_ANALOG",
        lef_dir="INOUT",
        verilog_dir="inout",
        lef_use="SIGNAL",
        side="EAST",
        layer="Metal5",
        rect_um=(888.000, 431.100, 896.000, 432.900),
        label_um=(892.000, 432.000),
        active_variants=ALL,
        domain="analog",
        purpose="Kelvin analog return routed to demo_legs.VSS and array.VSS (shares p-substrate with VSS).",
    ),

    # --- Array plate-line and bit-line sense buses (6 pins on NORTH perimeter, Metal4 vertical) ---
    BoundaryPin(
        name="PLG_I",
        lef_dir="INOUT",
        verilog_dir="inout",
        lef_use="SIGNAL",
        side="NORTH",
        layer="Metal4",
        rect_um=(671.160, 1266.000, 672.840, 1274.000),
        label_um=(672.000, 1270.000),
        active_variants=ALL,
        domain="analog",
        purpose="Region I shared plate-line return/sense bus routed to array.PLG_I.",
    ),
    BoundaryPin(
        name="BLG_I_MON",
        lef_dir="INOUT",
        verilog_dir="inout",
        lef_use="SIGNAL",
        side="NORTH",
        layer="Metal4",
        rect_um=(699.160, 1266.000, 700.840, 1274.000),
        label_um=(700.000, 1270.000),
        active_variants=ALL,
        domain="hv_analog",
        purpose="Region I shared bit-line monitor/sense bus joining demo_legs.BLG_I and array.BLG_I.",
    ),
    BoundaryPin(
        name="PLG_II",
        lef_dir="INOUT",
        verilog_dir="inout",
        lef_use="SIGNAL",
        side="NORTH",
        layer="Metal4",
        rect_um=(727.160, 1266.000, 728.840, 1274.000),
        label_um=(728.000, 1270.000),
        active_variants=ONLY_32,
        domain="hv_analog",
        purpose="Region II shared plate-line bus (active in array_32x32; isolated landing pin in region_i/demo_top).",
    ),
    BoundaryPin(
        name="BLG_II",
        lef_dir="INOUT",
        verilog_dir="inout",
        lef_use="SIGNAL",
        side="NORTH",
        layer="Metal4",
        rect_um=(755.160, 1266.000, 756.840, 1274.000),
        label_um=(756.000, 1270.000),
        active_variants=ONLY_32,
        domain="hv_analog",
        purpose="Region II shared bit-line bus (active in array_32x32; isolated landing pin in region_i/demo_top).",
    ),
    BoundaryPin(
        name="PLG_III",
        lef_dir="INOUT",
        verilog_dir="inout",
        lef_use="SIGNAL",
        side="NORTH",
        layer="Metal4",
        rect_um=(783.160, 1266.000, 784.840, 1274.000),
        label_um=(784.000, 1270.000),
        active_variants=ONLY_32,
        domain="hv_analog",
        purpose="Region III shared plate-line bus (active in array_32x32; isolated landing pin in region_i/demo_top).",
    ),
    BoundaryPin(
        name="BLG_III",
        lef_dir="INOUT",
        verilog_dir="inout",
        lef_use="SIGNAL",
        side="NORTH",
        layer="Metal4",
        rect_um=(811.160, 1266.000, 812.840, 1274.000),
        label_um=(812.000, 1270.000),
        active_variants=ONLY_32,
        domain="hv_analog",
        purpose="Region III shared bit-line bus (active in array_32x32; isolated landing pin in region_i/demo_top).",
    ),
)

PINS_BY_NAME: dict[str, BoundaryPin] = {p.name: p for p in BOUNDARY_PINS}

# Exact LEF antenna gate / diffusion areas (um^2) for every non-power pin.
# Digital port values are summed directly from the connected cell pins in
# rtl/pnr/a2/antifuse_digital_top_routed.v (and n3/a2/) against foundry
# gf180mcu_fd_sc_mcu7t5v0.lef; analog port values come from the connected
# devices in layout/demo_legs/reference.spice and the array bitcells/selectors.
DIGITAL_ANTENNA_N32: dict[str, tuple[float, float]] = {
    # pin: (gate_area_um2, diff_area_um2)
    "clk": (2.204000, 0.000000),
    "rst_n": (2.751500, 0.000000),
    "sclk": (0.606000, 0.000000),
    "mosi": (0.606000, 0.000000),
    "miso": (0.000000, 0.893200),
    "miso_oe": (5.198500, 1.006000),
    "cs_n": (0.468500, 0.000000),
    "busy": (1.096500, 0.748000),
}
DIGITAL_ANTENNA_N3: dict[str, tuple[float, float]] = {
    **DIGITAL_ANTENNA_N32,
    "rst_n": (2.644000, 0.000000),
    "miso_oe": (2.560500, 1.366000),
    "busy": (1.033500, 0.748000),
}


def pin_antenna_areas(pin_name: str, variant: str) -> tuple[float, float]:
    """Return ``(gate_area_um2, diff_area_um2)`` for ``pin_name`` in ``variant``."""
    dig = DIGITAL_ANTENNA_N3 if variant == "demo_top" else DIGITAL_ANTENNA_N32
    if pin_name in dig:
        return dig[pin_name]
    if pin_name in ("VDD", "VSS"):
        return (0.0, 0.0)
    # VCLAMP drives only the 4.0 x 0.28 um nfet_03v3 cascode gate XMCL in demo_legs.
    if pin_name == "VCLAMP":
        return (1.120000, 0.000000)
    # IREF drives the diode-connected mirror XMNI (2.0x1.0 um) + XMNO (2.0x1.0 um) + XMNI drain diff.
    if pin_name == "IREF":
        return (4.000000, 1.080000)
    if pin_name == "VPP":
        return (0.000000, 12.600000)
    if pin_name == "LEG_VDD":
        return (0.000000, 28.800000)
    if pin_name == "VSS_ANALOG":
        return (0.000000, 48.000000)
    if pin_name == "VDDL":
        n_sel = {"array_32x32": 64, "region_i": 43, "demo_top": 6}[variant]
        return (0.000000, round(n_sel * 1.44, 6))
    if pin_name == "VDDH_I":
        n_sel = {"array_32x32": 43, "region_i": 43, "demo_top": 6}[variant]
        return (0.000000, round(n_sel * 2.16, 6))
    if pin_name == "BLG_I_MON":
        n_cells = {"array_32x32": 352, "region_i": 352, "demo_top": 9}[variant]
        return (0.000000, round(6.0 + n_cells * 0.30, 6))
    if pin_name == "PLG_I":
        n_cells = {"array_32x32": 352, "region_i": 352, "demo_top": 9}[variant]
        return (0.000000, round(n_cells * 0.42, 6))
    # Region II / III pins (active in array_32x32; isolated boundary landing pins in region_i / demo_top)
    if variant == "array_32x32":
        return {
            "VDDH_II": (0.000000, 92.880000),
            "VDDH_III": (0.000000, 90.720000),
            "BLG_II": (0.000000, 140.800000),
            "PLG_II": (0.000000, 147.840000),
            "BLG_III": (0.000000, 96.000000),
            "PLG_III": (0.000000, 134.400000),
        }[pin_name]
    return (0.000000, 0.000000)
