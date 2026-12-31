"""Single source of truth for the Run 3 standalone quarter-slot top (issue #779).

Defines:
  * the 56-pad wafer.space ``0p5x0p5`` pad assignment table (fixed across all
    three array variants, with every retyped pad recorded explicitly),
  * the fixed core floorplan (digital bay, legs bay, reserved
    ``gf180-current-adc`` site, and swappable array bay),
  * the three array variants (``array_32x32``, ``region_i``, ``demo_top``) and
    their per-measurement-cell sizing model (never averaged across splits).

Pure data and geometry (stdlib only, besides importing the ratified capacitor /
drawn access table from ``layout/run3_top/generate_run3_top.py``).
"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
import re

ROOT = Path(__file__).resolve().parents[2]
HERE = Path(__file__).resolve().parent

TOP_PREFIX = "run3_standalone"
SLOT_NAME = "0p5x0p5"
DIE_AREA_UM = (0.0, 0.0, 1936.0, 2531.0)
CORE_AREA_UM = (442.0, 442.0, 1494.0, 2089.0)
VARIANTS = ("array_32x32", "region_i", "demo_top")

# Pinned upstream wafer.space template metadata used to generate the padring.
TEMPLATE_REPO = "https://github.com/wafer-space/gf180mcu-project-template"
TEMPLATE_SLOT_FILE = "librelane/slots/slot_0p5x0p5.yaml"
TEMPLATE_COMMIT = "64eb55cdb1455d970d25f417206f8b1a102a71e8"
TEMPLATE_DEFAULT_COUNTS = {
    "total": 56,
    "power_ground_pairs": 4,
    "power_pads": 8,
    "clock": 1,
    "reset": 1,
    "input": 4,
    "analog": 4,
    "bidir": 38,
    "note": (
        "slot_0p5x0p5.yaml and src/slot_defines.svh define 38 bidir + 4 input + "
        "4 analog + 1 clk + 1 rst_n + 8 power/ground = 56 pads (issue #779 prose "
        "stated 39 bidir, which would sum to 57)."
    ),
}

# Routed digital macro builds (post-A2, with the ``bd_detect`` capture input).
# The GDS placed on the die and the netlist in the reference CDL both come from here.
DIGITAL_N32_DIR = "rtl/pnr/a2"
DIGITAL_N3_DIR = "rtl/pnr/n3/a2"
# Macro inputs with no on-die source on this frame, tied to digital VSS so no
# gate floats: the breakdown front end (#818) and the on-die pump are absent.
DIGITAL_TIED_LOW = ("bd_detect", "pump_ready")

# Fixed core placement coordinates (um) shared across all three variants.
DIGITAL_ORIGIN_UM = (540.0, 620.0)
LEGS_ORIGIN_UM = (760.0, 960.0)
CURRENT_ADC_SITE_UM = (1040.0, 520.0, 1440.0, 820.0)  # 400 x 300 um reserved empty site
ARRAY_BAY_UM = (540.0, 1380.0, 1340.0, 1950.0)        # 800 x 570 um swappable array bay

# Placement origin (left, bottom of array bounding box) per variant inside ARRAY_BAY_UM.
VARIANT_ARRAY_ORIGIN_UM = {
    "array_32x32": (560.0, 1660.0),
    "region_i": (560.0, 1660.0),
    "demo_top": (560.0, 1400.0),
}

# Pinned boundary pins on the reserved empty gf180-current-adc site (um, local to
# CURRENT_ADC_SITE_UM lower-left corner (1040, 520)). All sit on Metal4/Metal5
# stubs inside the site perimeter so dropping in gf180-current-adc later requires
# no padring or top-level floorplan change.
CURRENT_ADC_PINS_LOCAL = (
    # (pin_name, side, local_x, local_y, pad_or_net, domain, purpose)
    ("I_IN", "E", 395.0, 270.0, "CADC_IIN", "analog", "Current-ADC primary current input / calibration shunt"),
    ("VREF", "E", 395.0, 220.0, "CADC_VREF", "analog", "Current-ADC reference voltage"),
    ("IBIAS", "E", 395.0, 170.0, "CADC_IBIAS", "analog", "Current-ADC bias current"),
    ("AVDD", "E", 395.0, 120.0, "CADC_AVDD", "analog", "Current-ADC analog supply"),
    ("AVSS", "E", 395.0, 70.0, "CADC_AVSS", "analog", "Current-ADC analog return"),
    ("EN", "E", 395.0, 25.0, "CADC_EN", "digital", "Current-ADC enable"),
    ("VALID", "S", 40.0, 5.0, "CADC_VALID", "digital", "Current-ADC conversion-complete flag"),
    ("DOUT", "S", 110.0, 5.0, "CADC_DOUT", "digital", "Current-ADC serial data output"),
    ("CS_N", "S", 180.0, 5.0, "CADC_CS_N", "digital", "Current-ADC chip select"),
    ("SCLK", "S", 250.0, 5.0, "CADC_SCLK", "digital", "Current-ADC serial readout clock"),
    ("CLK", "S", 320.0, 5.0, "CADC_CLK", "digital", "Current-ADC conversion clock"),
    ("BLG_SENSE", "N", 200.0, 295.0, "BLG_I_MON", "analog", "Tap to shared Region I bit-line bus BLG_I for cell-resistance sensing"),
)

# Cell-type shorthand -> GF180 foundry IO cell name.
IO_CELL = {
    "in_s": "gf180mcu_fd_io__in_s",
    "in_c": "gf180mcu_fd_io__in_c",
    "bi_24t": "gf180mcu_fd_io__bi_24t",
    "asig_5p0": "gf180mcu_fd_io__asig_5p0",
    "dvdd": "gf180mcu_fd_io__dvdd",
    "dvss": "gf180mcu_fd_io__dvss",
}


@dataclass(frozen=True)
class PadSpec:
    slot_id: str          # e.g. S0..S10, E0..E16, N0..N10, W0..W16
    side: str             # SOUTH, EAST, NORTH, WEST
    index: int            # 0-based order matching slot_0p5x0p5.yaml
    template_inst: str    # instance name in slot_0p5x0p5.yaml (without backslash escapes)
    template_type: str    # in_s, in_c, bi_24t, asig_5p0, dvdd, dvss
    standalone_type: str  # final type in standalone frame
    signal: str           # fixed top-level pad signal name across all 3 variants
    direction: str        # power, ground, input, output, bidir, analog, hv_analog, spare
    domain: str           # power, digital, analog, hv_analog, reserved_cadc, reserved_pump, spare
    variants: tuple[str, ...]  # which variants actively connect this pad
    purpose: str
    hv_note: str = ""

    @property
    def retyped(self) -> bool:
        return self.template_type != self.standalone_type

    @property
    def template_cell(self) -> str:
        return IO_CELL[self.template_type]

    @property
    def standalone_cell(self) -> str:
        return IO_CELL[self.standalone_type]

    @property
    def inst_name(self) -> str:
        """Clean Verilog/OpenROAD instance name for librelane-padring."""
        return f"pad_{self.slot_id}_{self.signal.lower()}"


ALL = VARIANTS
ONLY_32 = ("array_32x32",)
NONE: tuple[str, ...] = ()

HV_CLAMP_NOTE = (
    "Standard gf180mcu_fd_io__asig_5p0 carries D2/D3 ESD diodes clamping to "
    "DVSS/DVDD (~5.5-6.5 V). VPP set point (OPEN-B9), access overstress (#775), "
    "and bare-pad / clamp-bypass ruling (#210) remain open; no voltage set point "
    "is baked into this frame."
)

# Exact 56 pads in slot_0p5x0p5.yaml order (SOUTH 0..10, EAST 0..16, NORTH 0..10, WEST 0..16).
PADS: tuple[PadSpec, ...] = (
    # --- SOUTH (left to right, 11 pads) ---
    PadSpec("S0", "SOUTH", 0, "clk_pad", "in_s", "in_s", "CLK", "input", "digital", ALL,
            "Digital sequencer clock (Schmitt trigger input, 50 ns characterized period)."),
    PadSpec("S1", "SOUTH", 1, "rst_n_pad", "in_c", "in_c", "RST_N", "input", "digital", ALL,
            "Active-low asynchronous digital reset."),
    PadSpec("S2", "SOUTH", 2, "dvss_pads[0].pad", "dvss", "dvss", "DVSS_0", "ground", "power", ALL,
            "Template power/ground ring pad (unchanged)."),
    PadSpec("S3", "SOUTH", 3, "dvdd_pads[0].pad", "dvdd", "dvdd", "DVDD_0", "power", "power", ALL,
            "Template power/ground ring pad (unchanged)."),
    PadSpec("S4", "SOUTH", 4, "bidir[0].pad", "bi_24t", "bi_24t", "MISO", "bidir", "digital", ALL,
            "SPI mode 0 data out; tri-stated by digital miso_oe (A=miso, OE=miso_oe, IE=0)."),
    PadSpec("S5", "SOUTH", 5, "bidir[1].pad", "bi_24t", "bi_24t", "BUSY", "output", "digital", ALL,
            "Sequencer busy status output (A=busy, OE=1, IE=0)."),
    PadSpec("S6", "SOUTH", 6, "bidir[2].pad", "bi_24t", "bi_24t", "CADC_VALID", "bidir", "reserved_cadc", ALL,
            "Reserved gf180-current-adc conversion-valid flag; tied idle until block is populated."),
    PadSpec("S7", "SOUTH", 7, "bidir[3].pad", "bi_24t", "bi_24t", "CADC_DOUT", "bidir", "reserved_cadc", ALL,
            "Reserved gf180-current-adc serial data output; tied idle until block is populated."),
    PadSpec("S8", "SOUTH", 8, "bidir[4].pad", "bi_24t", "bi_24t", "CADC_CS_N", "bidir", "reserved_cadc", ALL,
            "Reserved gf180-current-adc chip select; tied idle until block is populated."),
    PadSpec("S9", "SOUTH", 9, "bidir[5].pad", "bi_24t", "bi_24t", "CADC_SCLK", "bidir", "reserved_cadc", ALL,
            "Reserved gf180-current-adc serial clock; tied idle until block is populated."),
    PadSpec("S10", "SOUTH", 10, "bidir[6].pad", "bi_24t", "bi_24t", "CADC_CLK", "bidir", "reserved_cadc", ALL,
            "Reserved gf180-current-adc conversion clock; tied idle until block is populated."),

    # --- EAST (bottom to top, 17 pads) ---
    PadSpec("E0", "EAST", 0, "bidir[7].pad", "bi_24t", "bi_24t", "CADC_EN", "bidir", "reserved_cadc", ALL,
            "Reserved gf180-current-adc enable; tied idle until block is populated."),
    PadSpec("E1", "EAST", 1, "bidir[8].pad", "bi_24t", "asig_5p0", "CADC_AVSS", "analog", "reserved_cadc", ALL,
            "Reserved gf180-current-adc analog return routed to reserved site AVSS pin."),
    PadSpec("E2", "EAST", 2, "bidir[9].pad", "bi_24t", "asig_5p0", "CADC_AVDD", "analog", "reserved_cadc", ALL,
            "Reserved gf180-current-adc analog supply routed to reserved site AVDD pin."),
    PadSpec("E3", "EAST", 3, "bidir[10].pad", "bi_24t", "asig_5p0", "CADC_IBIAS", "analog", "reserved_cadc", ALL,
            "Reserved gf180-current-adc bias current routed to reserved site IBIAS pin."),
    PadSpec("E4", "EAST", 4, "bidir[11].pad", "bi_24t", "asig_5p0", "CADC_VREF", "analog", "reserved_cadc", ALL,
            "Reserved gf180-current-adc reference voltage routed to reserved site VREF pin."),
    PadSpec("E5", "EAST", 5, "bidir[12].pad", "bi_24t", "asig_5p0", "CADC_IIN", "analog", "reserved_cadc", ALL,
            "Reserved gf180-current-adc primary current input routed to reserved site I_IN pin."),
    PadSpec("E6", "EAST", 6, "bidir[13].pad", "bi_24t", "bi_24t", "PUMP_CLK_RSVD", "bidir", "reserved_pump", NONE,
            "Reserved on-die charge-pump clock/control pad (joined at board if pump is present); tied idle."),
    PadSpec("E7", "EAST", 7, "bidir[14].pad", "bi_24t", "bi_24t", "PUMP_EN_RSVD", "bidir", "reserved_pump", NONE,
            "Reserved on-die charge-pump enable pad (joined at board if pump is present); tied idle."),
    PadSpec("E8", "EAST", 8, "dvss_pads[1].pad", "dvss", "dvss", "DVSS_1", "ground", "power", ALL,
            "Template power/ground ring pad (unchanged)."),
    PadSpec("E9", "EAST", 9, "dvdd_pads[1].pad", "dvdd", "dvdd", "DVDD_1", "power", "power", ALL,
            "Template power/ground ring pad (unchanged)."),
    PadSpec("E10", "EAST", 10, "bidir[15].pad", "bi_24t", "asig_5p0", "PUMP_OUT_RSVD", "hv_analog", "reserved_pump", NONE,
            "Reserved on-die charge-pump HV output pad; joined externally to VPP at the board if populated.",
            HV_CLAMP_NOTE),
    PadSpec("E11", "EAST", 11, "bidir[16].pad", "bi_24t", "asig_5p0", "PLG_I", "analog", "analog", ALL,
            "Region I shared plate-line return bus (bench ties to ground or forces/senses plate current)."),
    PadSpec("E12", "EAST", 12, "bidir[17].pad", "bi_24t", "asig_5p0", "PLG_III", "hv_analog", "hv_analog", ONLY_32,
            "Region III shared plate-line bus (active in array_32x32; unconnected on-die in region_i and demo_top).",
            HV_CLAMP_NOTE),
    PadSpec("E13", "EAST", 13, "bidir[18].pad", "bi_24t", "asig_5p0", "BLG_III", "hv_analog", "hv_analog", ONLY_32,
            "Region III shared bit-line bus (active in array_32x32; unconnected on-die in region_i and demo_top).",
            HV_CLAMP_NOTE),
    PadSpec("E14", "EAST", 14, "bidir[19].pad", "bi_24t", "asig_5p0", "PLG_II", "hv_analog", "hv_analog", ONLY_32,
            "Region II shared plate-line bus (active in array_32x32; unconnected on-die in region_i and demo_top).",
            HV_CLAMP_NOTE),
    PadSpec("E15", "EAST", 15, "bidir[20].pad", "bi_24t", "asig_5p0", "BLG_II", "hv_analog", "hv_analog", ONLY_32,
            "Region II shared bit-line bus (active in array_32x32; unconnected on-die in region_i and demo_top).",
            HV_CLAMP_NOTE),
    PadSpec("E16", "EAST", 16, "bidir[21].pad", "bi_24t", "asig_5p0", "BLG_I_MON", "hv_analog", "hv_analog", ALL,
            "Region I shared bit-line bus joined to demo_legs.BLG_I, array.BLG_I, and current_adc_site.BLG_SENSE.",
            HV_CLAMP_NOTE),

    # --- NORTH (left to right, 11 pads) ---
    PadSpec("N0", "NORTH", 0, "analog[3].pad", "asig_5p0", "asig_5p0", "VPP", "hv_analog", "hv_analog", ALL,
            "Dedicated bench program-voltage pad routed to demo_legs.VPP in every variant; bench sweeps VPP.",
            HV_CLAMP_NOTE),
    PadSpec("N1", "NORTH", 1, "analog[2].pad", "asig_5p0", "asig_5p0", "VCLAMP", "analog", "analog", ALL,
            "Read-leg clamp bias routed to demo_legs.VCLAMP in every variant."),
    PadSpec("N2", "NORTH", 2, "dvss_pads[2].pad", "dvss", "dvss", "DVSS_2", "ground", "power", ALL,
            "Template power/ground ring pad (unchanged)."),
    PadSpec("N3", "NORTH", 3, "dvdd_pads[2].pad", "dvdd", "dvdd", "DVDD_2", "power", "power", ALL,
            "Template power/ground ring pad (unchanged)."),
    PadSpec("N4", "NORTH", 4, "analog[1].pad", "asig_5p0", "asig_5p0", "IREF", "analog", "analog", ALL,
            "Read-leg reference current routed to demo_legs.IREF in every variant."),
    PadSpec("N5", "NORTH", 5, "analog[0].pad", "asig_5p0", "asig_5p0", "VSS_ANALOG", "analog", "analog", ALL,
            "Dedicated Kelvin analog return pad routed to demo_legs.VSS and array.VSS (shares common p-substrate with DVSS/VSS, OI-6)."),
    PadSpec("N6", "NORTH", 6, "bidir[26].pad", "bi_24t", "asig_5p0", "VDDL", "analog", "analog", ALL,
            "Array level-shifter logic-side supply routed to array.VDDL in every variant."),
    PadSpec("N7", "NORTH", 7, "bidir[25].pad", "bi_24t", "asig_5p0", "LEG_VDD", "analog", "analog", ALL,
            "Program/read leg logic supply routed to demo_legs.VDD in every variant."),
    PadSpec("N8", "NORTH", 8, "bidir[24].pad", "bi_24t", "asig_5p0", "VDDH_I", "hv_analog", "hv_analog", ALL,
            "Region I level-shifter high-side rail routed to array.VDDH_I in every variant.",
            HV_CLAMP_NOTE),
    PadSpec("N9", "NORTH", 9, "bidir[23].pad", "bi_24t", "asig_5p0", "VDDH_II", "hv_analog", "hv_analog", ONLY_32,
            "Region II level-shifter high-side rail (active in array_32x32; unconnected on-die in region_i and demo_top).",
            HV_CLAMP_NOTE),
    PadSpec("N10", "NORTH", 10, "bidir[22].pad", "bi_24t", "asig_5p0", "VDDH_III", "hv_analog", "hv_analog", ONLY_32,
            "Region III level-shifter high-side rail (active in array_32x32; unconnected on-die in region_i and demo_top).",
            HV_CLAMP_NOTE),

    # --- WEST (bottom to top, 17 pads) ---
    PadSpec("W0", "WEST", 0, "bidir[37].pad", "bi_24t", "bi_24t", "SPARE_W0", "spare", "spare", NONE,
            "Unused template bidirectional pad kept for default CoB bonding; control pins tied idle to VSS."),
    PadSpec("W1", "WEST", 1, "bidir[36].pad", "bi_24t", "bi_24t", "SPARE_W1", "spare", "spare", NONE,
            "Unused template bidirectional pad kept for default CoB bonding; control pins tied idle to VSS."),
    PadSpec("W2", "WEST", 2, "bidir[35].pad", "bi_24t", "bi_24t", "SPARE_W2", "spare", "spare", NONE,
            "Unused template bidirectional pad kept for default CoB bonding; control pins tied idle to VSS."),
    PadSpec("W3", "WEST", 3, "bidir[34].pad", "bi_24t", "bi_24t", "SPARE_W3", "spare", "spare", NONE,
            "Unused template bidirectional pad kept for default CoB bonding; control pins tied idle to VSS."),
    PadSpec("W4", "WEST", 4, "bidir[33].pad", "bi_24t", "bi_24t", "SPARE_W4", "spare", "spare", NONE,
            "Unused template bidirectional pad kept for default CoB bonding; control pins tied idle to VSS."),
    PadSpec("W5", "WEST", 5, "bidir[32].pad", "bi_24t", "bi_24t", "SPARE_W5", "spare", "spare", NONE,
            "Unused template bidirectional pad kept for default CoB bonding; control pins tied idle to VSS."),
    PadSpec("W6", "WEST", 6, "bidir[31].pad", "bi_24t", "bi_24t", "SPARE_W6", "spare", "spare", NONE,
            "Unused template bidirectional pad kept for default CoB bonding; control pins tied idle to VSS."),
    PadSpec("W7", "WEST", 7, "bidir[30].pad", "bi_24t", "bi_24t", "SPARE_W7", "spare", "spare", NONE,
            "Unused template bidirectional pad kept for default CoB bonding; control pins tied idle to VSS."),
    PadSpec("W8", "WEST", 8, "bidir[29].pad", "bi_24t", "bi_24t", "SPARE_W8", "spare", "spare", NONE,
            "Unused template bidirectional pad kept for default CoB bonding; control pins tied idle to VSS."),
    PadSpec("W9", "WEST", 9, "bidir[28].pad", "bi_24t", "bi_24t", "SPARE_W9", "spare", "spare", NONE,
            "Unused template bidirectional pad kept for default CoB bonding; control pins tied idle to VSS."),
    PadSpec("W10", "WEST", 10, "bidir[27].pad", "bi_24t", "bi_24t", "SPARE_W10", "spare", "spare", NONE,
            "Unused template bidirectional pad kept for default CoB bonding; control pins tied idle to VSS."),
    PadSpec("W11", "WEST", 11, "inputs[3].pad", "in_c", "in_c", "PUMP_READY_RSVD", "input", "reserved_pump", NONE,
            "Reserved on-die charge-pump ready input (the pad is not connected to the digital macro, whose pump_ready is tied low on die); PU/PD tied to VSS."),
    PadSpec("W12", "WEST", 12, "inputs[2].pad", "in_c", "in_c", "MOSI", "input", "digital", ALL,
            "SPI mode 0 data in, MSB first, routed to digital.mosi."),
    PadSpec("W13", "WEST", 13, "vss_pads[0].pad", "dvss", "dvss", "VSS_0", "ground", "power", ALL,
            "Template core/IO ground ring pad (gf180mcu_fd_io__dvss, unchanged)."),
    PadSpec("W14", "WEST", 14, "vdd_pads[0].pad", "dvdd", "dvdd", "VDD_0", "power", "power", ALL,
            "Template core/IO power ring pad (gf180mcu_fd_io__dvdd, unchanged)."),
    PadSpec("W15", "WEST", 15, "inputs[1].pad", "in_c", "in_c", "CS_N", "input", "digital", ALL,
            "SPI active-low chip select routed to digital.cs_n."),
    PadSpec("W16", "WEST", 16, "inputs[0].pad", "in_c", "in_c", "SCLK", "input", "digital", ALL,
            "SPI mode 0 serial clock routed to digital.sclk."),
)

PADS_BY_SIGNAL = {p.signal: p for p in PADS}

# Measurement-cell catalog: all 12 (candidate x access x capacitor) cell masters.
MEASUREMENT_CELLS = (
    # (subckt_name, candidate, region, access_level, cap_level)
    ("cell_candidate1", "C1", "I", "Amin", "Gmin"),
    ("cell_candidate1_Amin_G2x", "C1", "I", "Amin", "G2x"),
    ("cell_candidate1_A2x_Gmin", "C1", "I", "A2x", "Gmin"),
    ("cell_candidate1_A2x_G2x", "C1", "I", "A2x", "G2x"),
    ("cell_candidate2", "C2", "II", "Amin", "Gmin"),
    ("cell_candidate2_Amin_G2x", "C2", "II", "Amin", "G2x"),
    ("cell_candidate2_A2x_Gmin", "C2", "II", "A2x", "Gmin"),
    ("cell_candidate2_A2x_G2x", "C2", "II", "A2x", "G2x"),
    ("cell_candidate3", "C3", "III", "Amin", "Gmin"),
    ("cell_candidate3_Amin_G2x", "C3", "III", "Amin", "G2x"),
    ("cell_candidate3_A2x_Gmin", "C3", "III", "A2x", "Gmin"),
    ("cell_candidate3_A2x_G2x", "C3", "III", "A2x", "G2x"),
)


def cell_geometry(subckt: str) -> dict:
    """Read exact drawn access (XM1) and capacitor (XC1) geometry from ``layout/<subckt>/lvs_reference.spice``."""
    text = (ROOT / "layout" / subckt / "lvs_reference.spice").read_text()
    xm = re.search(r"^XM1\s+\S+\s+\S+\s+\S+\s+\S+\s+(\S+)\s+L=([0-9.]+)u\s+W=([0-9.]+)u\s+nf=(\d+)", text, re.M)
    xc = re.search(r"^XC1\s+\S+\s+\S+\s+(\S+)\s+c_width=([0-9.]+)u\s+c_length=([0-9.]+)u", text, re.M)
    if not xm or not xc:
        raise ValueError(f"Could not parse XM1/XC1 in layout/{subckt}/lvs_reference.spice")
    return {
        "capacitor_device": xc.group(1),
        "capacitor_w_um": float(xc.group(2)),
        "capacitor_l_um": float(xc.group(3)),
        "access_device": xm.group(1),
        "access_l_um": float(xm.group(2)),
        "access_w_um": float(xm.group(3)),
        "access_nf": int(xm.group(4)),
    }


def build_pad_table(pad_coords: dict[str, dict] | None = None) -> dict:
    """Build the machine-readable 56-pad standalone frame table."""
    retyped = [p for p in PADS if p.retyped]
    type_counts: dict[str, int] = {}
    for p in PADS:
        type_counts[p.standalone_type] = type_counts.get(p.standalone_type, 0) + 1

    entries = []
    for p in PADS:
        entry = {
            "slot_id": p.slot_id,
            "side": p.side,
            "index": p.index,
            "inst_name": p.inst_name,
            "template_inst": p.template_inst,
            "template_type": p.template_type,
            "template_cell": p.template_cell,
            "standalone_type": p.standalone_type,
            "standalone_cell": p.standalone_cell,
            "retyped": p.retyped,
            "signal": p.signal,
            "direction": p.direction,
            "domain": p.domain,
            "active_variants": list(p.variants),
            "purpose": p.purpose,
        }
        if p.hv_note:
            entry["hv_note"] = p.hv_note
        if pad_coords and p.slot_id in pad_coords:
            entry.update(pad_coords[p.slot_id])
        entries.append(entry)

    return {
        "schema": "run3-standalone-pad-table/1",
        "slot": SLOT_NAME,
        "die_area_um": list(DIE_AREA_UM),
        "core_area_um": list(CORE_AREA_UM),
        "padring_builder": {
            "flow": "wafer-space/gf180mcu-project-template librelane-padring",
            "template_repo": TEMPLATE_REPO,
            "template_commit": TEMPLATE_COMMIT,
            "slot_file": TEMPLATE_SLOT_FILE,
        },
        "template_default_counts": TEMPLATE_DEFAULT_COUNTS,
        "standalone_counts": {
            "total": len(PADS),
            "power_ground_pairs": 4,
            "power_pads": type_counts.get("dvdd", 0) + type_counts.get("dvss", 0),
            "by_type": dict(sorted(type_counts.items())),
            "retyped_count": len(retyped),
            "power_ground_unchanged": all(
                not p.retyped for p in PADS if p.domain == "power"
            ),
        },
        "invariants": {
            "pad_positions_fixed_across_variants": True,
            "vpp_dedicated_in_every_variant": all(
                v in PADS_BY_SIGNAL["VPP"].variants for v in VARIANTS
            ),
            "vpp_set_point_baked_in": False,
            "on_die_pump_board_joined": True,
            "reserved_current_adc_site_um": list(CURRENT_ADC_SITE_UM),
        },
        "retyped_pads": [
            {
                "slot_id": p.slot_id,
                "side": p.side,
                "template_inst": p.template_inst,
                "from_cell": p.template_cell,
                "to_cell": p.standalone_cell,
                "signal": p.signal,
                "domain": p.domain,
                "active_variants": list(p.variants),
            }
            for p in retyped
        ],
        "reserved_current_adc_site": {
            "block": "gf180-current-adc",
            "status": "placed, pinned empty site; die is complete without it",
            "rect_um": list(CURRENT_ADC_SITE_UM),
            "size_um": [
                round(CURRENT_ADC_SITE_UM[2] - CURRENT_ADC_SITE_UM[0], 3),
                round(CURRENT_ADC_SITE_UM[3] - CURRENT_ADC_SITE_UM[1], 3),
            ],
            "pins": [
                {
                    "pin": name,
                    "side": side,
                    "local_um": [lx, ly],
                    "die_um": [
                        round(CURRENT_ADC_SITE_UM[0] + lx, 3),
                        round(CURRENT_ADC_SITE_UM[1] + ly, 3),
                    ],
                    "connected_pad": pad,
                    "domain": dom,
                    "purpose": purp,
                }
                for name, side, lx, ly, pad, dom, purp in CURRENT_ADC_PINS_LOCAL
            ],
        },
        "pads": entries,
        "open_items_not_decided": [
            "Slot availability and size (#203).",
            "Access-device overstress ruling (#775) and VPP set point (OPEN-B9 in spec/run3-bench-plan.md).",
            "HV pad ESD clamp bypass / bare-pad allowance above ~5.5-6.5 V (spec/hv-pad-protection-decision.md, #210).",
            "259 unwaived native DRC markers on the compact array_32x32 macro (layout/array_32x32/README.md).",
        ],
    }
