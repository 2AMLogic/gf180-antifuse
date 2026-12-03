"""The nine-bit demo top's placement model and pad table (layout/demo_top), offline.

No klt and no GDS regeneration: the committed pad table's own measured
footprints feed the pure model, which must rebuild the committed table. The
compose itself is checked by ``generate_demo_top.py --check``.
"""

import hashlib
import inspect
import json
import subprocess
import sys
import tomllib
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "layout/demo_top"))
import demo_floorplan  # noqa: E402
import demo_supply  # noqa: E402
import generate_demo_top as demo  # noqa: E402
sys.path.insert(0, str(ROOT / "layout/run3_top"))
import floorplan  # noqa: E402  layout/run3_top's, as tests/test_run3_top_assembly.py imports it

TABLE = json.loads((ROOT / "layout/demo_top/pad_table.json").read_text())
MASTERS = TABLE["measured_gds_bbox_wh_um"]

CI_CHECK_COMMANDS = (
    "uv run --no-project --script layout/demo_top/generate_demo_top.py --check",
    "uv run --no-project --script layout/run3_top/assemble_run3_top.py --check",
)


def pep723_metadata(path: Path) -> dict:
    """A script's PEP-723 ``# /// script`` block, parsed as TOML."""
    lines = Path(path).read_text().splitlines()
    start = lines.index("# /// script")
    end = lines.index("# ///", start + 1)
    return tomllib.loads("\n".join(line[1:] for line in lines[start + 1:end]))


def rebuild(**overrides):
    return demo.build_pad_table({**MASTERS, **overrides}, TABLE["provenance"]["klt_version"])


class DemoTopModel(unittest.TestCase):
    def test_committed_table_is_what_the_model_builds(self):
        committed = {k: v for k, v in TABLE.items() if k != "verification"}
        self.assertEqual(rebuild(), committed)

    def test_pad_counts_match_pr599(self):
        pads = TABLE["demo_pads"]
        self.assertEqual([p["pad"] for p in pads["dedicated"]], ["VPP", "VDDH_I", "VCLAMP", "IREF"])
        self.assertEqual([p["pad"] for p in pads["host_signals"]],
                         ["SCLK", "CS_N", "MOSI", "MISO", "clk", "rst_n"])
        self.assertEqual(pads["host_power_pads"], 8)
        self.assertEqual((pads["dedicated_count"], pads["shared_count"], pads["used_physical_pads"]), (4, 14, 18))
        self.assertTrue(pads["counts_match_pr599"]["match"])

    def test_every_pad_states_its_purpose_or_what_the_host_provides(self):
        pads = TABLE["demo_pads"]
        for p in pads["dedicated"]:
            self.assertTrue(p["purpose"] and p["direction"] in ("input", "bidir"), p)
            x0, y0, x1, y1 = p["site_rect_um"]
            self.assertEqual((x1 - x0, y1 - y0), (104.0, 350.0))
            self.assertLessEqual(y1, -10, "a pad site overlaps the core")
        for p in pads["host_signals"]:
            self.assertTrue(p["host_must_provide"], p)
        sites = [tuple(p["site_rect_um"]) for p in pads["dedicated"]]
        self.assertEqual(len(set(sites)), 4, "pad sites must not share a ring position")
        for a, b in zip(sites, sites[1:]):
            self.assertLessEqual(a[2], b[0])

    def test_on_die_program_supply_names_the_pad_it_removes(self):
        s = TABLE["demo_pads"]["on_die_program_supply"]
        self.assertEqual((s["removes_dedicated_pad"], s["issue"], s["dedicated_count_after"]), ("VPP", 637, 3))
        self.assertIn("VPP", s["statement"])

    def test_area_under_both_conventions(self):
        area = TABLE["area"]
        measured = area["measured_with_array_3x3"]
        core = measured["core_area_um2"]
        self.assertEqual(measured["full_ring_pitch"]["pad_area_um2"], 4 * 104 * 350)
        self.assertEqual(measured["lef_cell_footprint"]["pad_area_um2"], 4 * 75 * 350)
        for block in (measured, area["pr599_model_with_n3_macro"]):
            for key in ("full_ring_pitch", "lef_cell_footprint"):
                self.assertEqual(block[key]["total_um2"], block["core_area_um2"] + block[key]["pad_area_um2"])
                self.assertAlmostEqual(block[key]["total_mm2"], block[key]["total_um2"] / 1e6, places=6)
        # the measured core overruns the 0.25 mm^2 budget under both conventions
        self.assertEqual(measured["within_budget"], {"full_ring_pitch": False, "lef_cell_footprint": False})
        self.assertGreater(measured["core_area_um2"], area["budget_um2"] - measured["lef_cell_footprint"]["pad_area_um2"])
        pr = area["pr599_with_n32_macro"]
        self.assertEqual((pr["full_ring_pitch_mm2"], pr["lef_cell_footprint_mm2"]), (0.239232, 0.198632))
        self.assertFalse(pr["on_main"])
        self.assertEqual(pr["commit"], demo.PR599["commit"])

    def test_pr599_model_reproduces_its_core_with_the_n32_macro(self):
        # PR #599 budgeted the N = 32 macro (233.095 um) and a compact selector stack: 308 x 304 um
        model = demo.pr599_model({**MASTERS, "digital_n3": [233.095, 233.095]})
        self.assertEqual((model["core_outline_um"], model["core_area_um2"]), ([308, 304], 93_632))
        self.assertEqual(model["right_column_um"], [54, 242])

    def test_array_macro_is_placed_as_drawn_not_as_the_model_assumed(self):
        pl = TABLE["placement"]
        outline = json.loads((ROOT / demo.ARRAY["outline"]).read_text())
        self.assertEqual(MASTERS["array_3x3"], [outline["width_um"], outline["height_um"]])
        self.assertEqual(pl["array_macro_bbox_target_um"], [232, 5])
        self.assertEqual(pl["right_column_height_um"], 511)
        model = demo.pr599_model(MASTERS)
        self.assertLess(model["right_column_um"][1], MASTERS["array_3x3"][1])
        self.assertIn("cannot be built", TABLE["area"]["pr599_model_with_n3_macro"]["note"])
        self.assertEqual(sorted(TABLE["array_macro"]["pins"]),
                         ["BLG_I", "CSEL_0", "CSEL_1", "CSEL_2", "PLG_I", "RSEL_0", "RSEL_1", "RSEL_2",
                          "VDDH_I", "VDDL", "VSS"])

    def test_core_and_legs(self):
        pl = TABLE["placement"]
        self.assertEqual(pl["core_outline_um"], [423, 521])
        lx0, ly0, lx1, ly1 = TABLE["legs"]["rect_um"]
        self.assertEqual(pl["legs_bbox_target_um"], [lx0, ly0])
        self.assertEqual((round(lx1 - lx0, 3), round(ly1 - ly0, 3)), tuple(MASTERS["legs"]))
        footprint = json.loads((ROOT / TABLE["legs"]["footprint"]).read_text())["block"]
        self.assertEqual(MASTERS["legs"], [footprint["width_um"], footprint["height_um"]])
        self.assertEqual(TABLE["legs"]["path"], demo.LEGS["path"])
        dx, dy = pl["digital_macro_bbox_target_um"]
        self.assertLessEqual(ly1 + 10, dy, "the legs must sit one channel below the macro")
        self.assertTrue(dx <= lx0 and lx1 <= dx + 212, "the legs must lie within the left column")
        ax, ay = pl["array_macro_bbox_target_um"]
        self.assertLessEqual(dx + MASTERS["digital_n3"][0] + 10, ax, "array must clear the digital macro")
        self.assertLessEqual(ax + MASTERS["array_3x3"][0], pl["core_outline_um"][0])
        self.assertLessEqual(ay + MASTERS["array_3x3"][1], pl["core_outline_um"][1])
        self.assertEqual(pl["left_column_height_um"], 291)             # 212 + 10 + 69: the legs replace the 50 um reserve
        self.assertIn("placed as drawn", TABLE["legs"]["status"])
        self.assertNotIn("leg_reserve", TABLE)
        self.assertNotIn("leg_reserve", pl)

    def test_checkerboard_recorded_per_site(self):
        a = TABLE["site_assignment"]
        self.assertEqual(len(a["sites"]), 9)
        self.assertEqual(len({(s["row"], s["col"]) for s in a["sites"]}), 9)
        for s in a["sites"]:
            level = "Gmin" if (s["row"] + s["col"]) % 2 == 0 else "G2x"
            self.assertEqual(s["capacitor"], level)
            self.assertEqual(s["cell_um"], [80 + 12 * s["col"], 20 + 9 * s["row"]])  # array_3x3's placement
            self.assertEqual(s["capacitor_w_l_um"], {"Gmin": ["1.0", "0.28"], "G2x": ["2.0", "0.28"]}[level])
            self.assertEqual((s["access"], s["access_device"], s["access_l_w_um"]), ("Amin", "nfet_06v0", ["0.70", "0.42"]))
        self.assertEqual(a["counts"]["Gmin"], {"total": 5, "intact_controls_min": 1, "programmable_max": 4})
        self.assertEqual(a["counts"]["G2x"], {"total": 4, "intact_controls_min": 1, "programmable_max": 3})

    def test_every_number_group_carries_a_corner_basis(self):
        basis = TABLE["corner_basis"]
        self.assertEqual(set(basis), {"digital_macro_bbox", "array_macro_bbox", "legs_bbox", "bitcell_selector_bbox",
                                      "core_and_pad_area", "site_assignment"})
        self.assertIn("ss_125C_1v62", basis["digital_macro_bbox"])
        self.assertIn("REPORT_N3", basis["digital_macro_bbox"])

    def test_input_hashes_match_the_tree(self):
        for label, digest in TABLE["provenance"]["input_hashes"].items():
            path = ROOT / {**demo.PLACED_GDS, **demo.MODEL_GDS}[label]
            self.assertEqual(digest, "sha256:" + hashlib.sha256(path.read_bytes()).hexdigest(), label)
        self.assertEqual(demo.PLACED_GDS["digital_n3"], "rtl/pnr/n3/antifuse_digital_top.gds")
        self.assertEqual(demo.PLACED_GDS["array_3x3"], "layout/array_3x3/array_3x3.gds")

    def test_gds_present_and_verified(self):
        self.assertGreater((ROOT / "layout/demo_top/demo_top.gds").stat().st_size, 0)
        self.assertEqual(TABLE["verification"], {"instances": 3, "top_bbox_um": [0, -360, 423, 521]})
        self.assertEqual((demo.PR599_LEG_WIDTH, demo.PR599_LEG_HEIGHT), (200, 50))   # the model's input, not a placement

    def test_supply_integration_reconciles_areas_deltas_and_636_handoff(self):
        si = TABLE["supply_integration"]
        core = TABLE["core"]["core_area_um2"]
        full_site = demo.RING_PITCH * demo.PAD_DEPTH
        lef_site = demo.PAD_WIDTH * demo.PAD_DEPTH
        base_full = core + 4 * full_site
        base_lef = core + 4 * lef_site
        iso_lb = si["isolation_lower_bound"]["unrouted_cell_area_um2"]
        self.assertEqual(iso_lb, 9 * 24 + 62 * 27)  # pg_n10 + ls_hv10 ceil footprints
        self.assertEqual(si["physical_comparison_status"], "awaiting_routed_pump_macro")
        self.assertIsNone(si["supplier_candidate"]["routed_macro_gds"])

        by_name = {c["variant"]: c for c in si["configurations"]}
        self.assertEqual(set(by_name), {
            "external_f1", "external_f1_gate_bias", "pump_f1_bonded_fallback",
            "pump_f2_probe_only_charged", "pump_f2_probe_only_free",
            "pump_only_f4", "pump_only_f4_gate_bias",
        })
        # F1 retains bonded VPP and saves zero pads; only variants that omit VPP credit its removal
        self.assertFalse(by_name["pump_f1_bonded_fallback"]["vpp_pad_removed"])
        self.assertEqual(by_name["pump_f1_bonded_fallback"]["charged_pad_delta_vs_external_f1"], 0)
        self.assertTrue(by_name["pump_f1_bonded_fallback"]["packaged_external_programming"])
        self.assertTrue(by_name["pump_only_f4"]["vpp_pad_removed"])
        self.assertEqual(by_name["pump_only_f4"]["charged_pad_delta_vs_external_f1"], -1)
        self.assertFalse(by_name["pump_only_f4"]["packaged_external_programming"])
        self.assertFalse(by_name["pump_f2_probe_only_charged"]["packaged_external_programming"])
        self.assertFalse(by_name["pump_f2_probe_only_free"]["packaged_external_programming"])

        pr173_est = demo.SUPPLIER_CANDIDATE_173["first_order_estimate_um2"]
        for c in si["configurations"]:
            charged = c["dedicated_count"] + (c["probe_only_count"] if c["probe_only_charged"] else 0)
            iso = iso_lb if c["isolation_needed"] else 0
            pump = pr173_est if c["includes_pump"] else 0
            for key, site, base in (("full_ring_pitch", full_site, base_full),
                                    ("lef_cell_footprint", lef_site, base_lef)):
                blk = c[key]
                self.assertEqual(blk["pad_area_um2"], charged * site, (c["variant"], key))
                self.assertEqual(blk["known_physical_total_um2"], core + charged * site, (c["variant"], key))
                self.assertEqual(blk["known_physical_delta_vs_external_f1_um2"], core + charged * site - base)
                self.assertEqual(blk["provisional_total_with_pr173_est_and_iso_lb_um2"],
                                 core + charged * site + pump + iso)
                self.assertEqual(blk["provisional_delta_with_pr173_est_and_iso_lb_um2"],
                                 core + charged * site + pump + iso - base)
                if c["includes_pump"]:
                    self.assertGreater(blk["provisional_delta_with_pr173_est_and_iso_lb_um2"], 0,
                                       "pump variants must report an area increase under PR #173's estimate")

        handoff = si["selected_for_636"]
        self.assertEqual(handoff["configuration"], "external_f1")
        self.assertEqual(handoff["gds_target_date"], "2026-12-16")
        self.assertTrue(handoff["packaged_external_programming"])
        self.assertEqual(handoff["dedicated_pads"], ["VPP", "VDDH_I", "VCLAMP", "IREF"])
        self.assertGreaterEqual(len(handoff["outstanding_pump_measurements"]), 4)
        self.assertGreaterEqual(len(handoff["electrical_limits_on_programming"]), 4)


class ModuleSplitFacadeTests(unittest.TestCase):
    """The module split (issue #714): ``generate_demo_top`` is a facade over
    the ``demo_floorplan`` and ``demo_supply`` siblings. It must hand out the
    siblings' own objects -- an in-memory edit through the facade
    (``mock.patch.dict(demo.PR599, ...)``) has to reach the code that reads
    the name -- and the ``demo_`` names keep the siblings from being
    ``layout/run3_top/floorplan.py`` to ``unittest discover -s tests``."""

    def test_facade_reexports_the_sibling_modules_objects(self):
        floorplan_names = ("ROOT", "TOP", "PR599", "DEDICATED", "RING_PITCH",
                           "PAD_WIDTH", "PAD_DEPTH", "PLACED_GDS", "MODEL_GDS",
                           "PLACED_TARGETS", "PAD_CONVENTIONS", "cell_box",
                           "placement", "pr599_model", "pad_sites",
                           "top_bbox_um", "area")
        supply_names = ("WORKING_CONTRACT_640", "SUPPLIER_CANDIDATE_173",
                        "supply_integration")
        for mod, names in ((demo_floorplan, floorplan_names),
                           (demo_supply, supply_names)):
            for name in names:
                self.assertIs(getattr(demo, name), getattr(mod, name),
                              f"{mod.__name__}.{name}")

    def test_every_sibling_definition_is_on_the_facade(self):
        # The facade promise is the whole public surface, not only the names
        # the tests name: every public name a sibling defines (its constants
        # and functions, not what it imports) is reachable as demo.<name>.
        for mod in (demo_floorplan, demo_supply):
            defined = {name for name, value in vars(mod).items()
                       if not name.startswith("_")
                       and inspect.getmodule(value) in (None, mod)}
            self.assertTrue(defined, mod.__name__)
            self.assertEqual(sorted(defined - set(vars(demo))), [],
                             mod.__name__)

    def test_sibling_names_do_not_collide_with_run3_top_floorplan(self):
        # Discovery loads this suite and tests/test_run3_top_assembly.py in one
        # interpreter: a sibling named floorplan.py would be layout/run3_top's.
        self.assertEqual(Path(demo_floorplan.__file__).resolve(), ROOT / "layout/demo_top/demo_floorplan.py")
        self.assertEqual(Path(demo_supply.__file__).resolve(), ROOT / "layout/demo_top/demo_supply.py")
        self.assertEqual(Path(floorplan.__file__).resolve(), ROOT / "layout/run3_top/floorplan.py")
        self.assertIs(sys.modules["demo_floorplan"], demo_floorplan)
        self.assertIs(sys.modules["demo_supply"], demo_supply)
        self.assertIs(sys.modules["floorplan"], floorplan)

    def test_siblings_import_alone_without_the_facade(self):
        # Each sibling finds layout/run3_top and its demo_ peer itself: no
        # generate_demo_top has run to set sys.path up in a fresh -I interpreter.
        code = ("import sys; sys.path.insert(0, 'layout/demo_top'); "
                "import demo_supply, demo_floorplan, generate_run3_top; "
                "print(demo_floorplan.N, demo_supply.WORKING_CONTRACT_640['pr'], demo_floorplan.run3 is generate_run3_top)")
        r = subprocess.run([sys.executable, "-I", "-c", code], cwd=ROOT, capture_output=True, text=True)
        self.assertEqual((r.returncode, r.stdout.strip()), (0, "3 640 True"), r.stderr)

    def test_top_bbox_um_is_the_committed_extent(self):
        self.assertEqual(demo.top_bbox_um(TABLE["placement"]["core_outline_um"], TABLE["demo_pads"]["dedicated"]),
                         TABLE["verification"]["top_bbox_um"])

    def test_pr599_model_makes_no_site_assignment(self):
        # The split dropped a dead site_assignment() call that pr599_model
        # discarded; its placement depends on the macro footprints only.
        with mock.patch.object(demo_floorplan, "site_assignment",
                               side_effect=AssertionError("pr599_model must not assign sites")):
            model = demo.pr599_model(MASTERS)
        self.assertEqual(model["core_outline_um"], TABLE["area"]["pr599_model_with_n3_macro"]["core_outline_um"])


class PinnedReleaseTests(unittest.TestCase):
    """The generator's PEP-723 header (issue #652) is what lets ``uv run
    --no-project --script ... --check`` pin its own klt release whatever the
    host has on PATH, and CI relies on that form to rebuild the stream."""

    def test_header_pins_the_recorded_klt_release(self):
        deps = pep723_metadata(demo.__file__)["dependencies"]
        self.assertIn(f"klayout-tools=={demo.KLT_RELEASE}", deps)
        self.assertIn("klayout==0.30.13", deps)  # the PyPI wheel, as every sibling header pins it

    def test_ci_rebuilds_and_checks_both_composed_tops(self):
        ci = (ROOT / ".github/workflows/ci.yml").read_text()
        for command in CI_CHECK_COMMANDS:
            self.assertIn(command, ci)


EXPECTED_ENDPOINT_GROUPS = frozenset({
    # 6 row/col select routes (digital -> array)
    frozenset({"digital_n3.row_onehot[0]", "array_3x3.RSEL_0"}),
    frozenset({"digital_n3.row_onehot[1]", "array_3x3.RSEL_1"}),
    frozenset({"digital_n3.row_onehot[2]", "array_3x3.RSEL_2"}),
    frozenset({"digital_n3.col_onehot[0]", "array_3x3.CSEL_0"}),
    frozenset({"digital_n3.col_onehot[1]", "array_3x3.CSEL_1"}),
    frozenset({"digital_n3.col_onehot[2]", "array_3x3.CSEL_2"}),
    # 3 digital <-> legs control/sense routes
    frozenset({"digital_n3.prog_en", "legs.PROG_EN"}),
    frozenset({"digital_n3.read_en", "legs.READ_EN"}),
    frozenset({"digital_n3.sense_in", "legs.RDATA"}),
    # 1 shared bit-line join (legs -> array)
    frozenset({"legs.BLG_I", "array_3x3.BLG_I"}),
    # the analog return island: the two block returns, the plate return and its boundary label
    frozenset({"legs.VSS", "array_3x3.VSS", "array_3x3.PLG_I", "boundary.VSS_ANALOG"}),
    # 4 dedicated pad routes, each closed by its boundary label at the pad centre
    frozenset({"pads.VPP", "legs.VPP", "boundary.VPP"}),
    frozenset({"pads.VDDH_I", "array_3x3.VDDH_I", "boundary.VDDH_I"}),
    frozenset({"pads.VCLAMP", "legs.VCLAMP", "boundary.VCLAMP"}),
    frozenset({"pads.IREF", "legs.IREF", "boundary.IREF"}),
    # separate supplies, each named by its boundary label
    frozenset({"array_3x3.VDDL", "boundary.VDDL"}),
    frozenset({"digital_n3.VDD", "boundary.VDD"}),
    frozenset({"digital_n3.VSS", "boundary.VSS"}),
    frozenset({"legs.VDD", "boundary.LEG_VDD"}),
    # the 7 host signals on the macro pins the host routes to
    frozenset({"digital_n3.sclk", "boundary.SCLK"}),
    frozenset({"digital_n3.cs_n", "boundary.CS_N"}),
    frozenset({"digital_n3.mosi", "boundary.MOSI"}),
    frozenset({"digital_n3.miso", "boundary.MISO"}),
    frozenset({"digital_n3.miso_oe", "boundary.MISO_OE"}),
    frozenset({"digital_n3.clk", "boundary.CLK"}),
    frozenset({"digital_n3.rst_n", "boundary.RST_N"}),
    # 5 isolated singletons: unused digital outputs
    frozenset({"digital_n3.busy"}),
    frozenset({"digital_n3.col_sel[0]"}),
    frozenset({"digital_n3.col_sel[1]"}),
    frozenset({"digital_n3.row_sel[0]"}),
    frozenset({"digital_n3.row_sel[1]"}),
})
BOUNDARY_PINS = tuple(pin for pin, _, _ in demo_floorplan.BOUNDARY)


def partition_by_island(pins: dict) -> frozenset[frozenset[str]]:
    """Group qualified pin names by their measured metal-stack island id."""
    by_island: dict[int, set[str]] = {}
    for pin, entry in pins.items():
        by_island.setdefault(entry["island"], set()).add(pin)
    return frozenset(frozenset(group) for group in by_island.values())


class EndpointConnectivityTests(unittest.TestCase):
    """Physical pin-island membership on demo_top.gds (issue #722)."""

    def setUp(self):
        self.endpoints = json.loads((ROOT / "layout/demo_top/endpoints.json").read_text())
        self.gds_sha256 = hashlib.sha256((ROOT / "layout/demo_top/demo_top.gds").read_bytes()).hexdigest()

    def test_expected_partition_shape(self):
        sizes = sorted(len(g) for g in EXPECTED_ENDPOINT_GROUPS)
        self.assertEqual(sizes.count(1), 5)
        self.assertEqual(sizes.count(2), 21)
        self.assertEqual(sizes.count(3), 4)
        self.assertEqual(sizes.count(4), 1)
        self.assertEqual(sum(sizes), 63)
        self.assertEqual(len(BOUNDARY_PINS), 16)

    def test_routed_endpoints_match_expected_pin_groups(self):
        self.assertEqual(self.endpoints["top"], "demo_top")
        self.assertEqual(self.endpoints["sha256"], self.gds_sha256)
        pins = self.endpoints["pins"]
        expected_pins = frozenset().union(*EXPECTED_ENDPOINT_GROUPS)
        self.assertEqual(set(pins), expected_pins)
        self.assertEqual(partition_by_island(pins), EXPECTED_ENDPOINT_GROUPS)

    def test_digital_stdcell_rails_remain_on_digital_supply_islands(self):
        pins = self.endpoints["pins"]
        rails = self.endpoints["digital_library_rail_islands"]
        total = self.endpoints["digital_library_instances"]
        self.assertEqual(total, 1867)
        for supply in ("VDD", "VSS"):
            pin_island = str(pins[f"digital_n3.{supply}"]["island"])
            self.assertEqual(rails[supply], {pin_island: total})
        self.assertNotEqual(pins["digital_n3.VSS"]["island"], pins["array_3x3.VSS"]["island"])
        self.assertNotEqual(pins["digital_n3.VDD"]["island"], pins["legs.VDD"]["island"])
        self.assertNotEqual(pins["digital_n3.VDD"]["island"], pins["array_3x3.VDDL"]["island"])

    def test_boundary_labels_name_separate_supplies_and_the_host_signals(self):
        pins = self.endpoints["pins"]
        islands = {pin: pins[f"boundary.{pin}"]["island"] for pin in BOUNDARY_PINS}
        self.assertEqual(len(set(islands.values())), 16, "two boundary pins share a metal island")
        # the digital return and the analog return, the digital rail and the legs' rail, are apart on metal
        self.assertEqual(islands["VSS"], pins["digital_n3.VSS"]["island"])
        self.assertEqual(islands["VSS_ANALOG"], pins["legs.VSS"]["island"])
        self.assertEqual(self.endpoints["substrate_guard_metal1_island"], islands["VSS_ANALOG"])
        self.assertNotEqual(islands["VSS"], islands["VSS_ANALOG"])
        self.assertEqual(islands["VDD"], pins["digital_n3.VDD"]["island"])
        self.assertEqual(islands["LEG_VDD"], pins["legs.VDD"]["island"])
        self.assertNotEqual(islands["VDD"], islands["LEG_VDD"])
        self.assertEqual(islands["VDDL"], pins["array_3x3.VDDL"]["island"])
        # every boundary label sits on the metal of the block pin or pad that carries its net
        for pin, block, source in demo_floorplan.BOUNDARY:
            owner = "pads" if block == "pads" else block
            self.assertEqual(pins[f"boundary.{pin}"]["island"], pins[f"{owner}.{source}"]["island"], pin)
            self.assertEqual(pins[f"boundary.{pin}"]["layer"], pins[f"{owner}.{source}"]["layer"], pin)
        self.assertNotEqual(islands["MISO"], islands["MISO_OE"])

    def test_negative_controls_detect_opens_swapped_bits_and_shorts(self):
        all_pins = sorted(frozenset().union(*EXPECTED_ENDPOINT_GROUPS))
        # Placed baseline control: every pin on a distinct island
        placed_baseline = {pin: {"island": idx} for idx, pin in enumerate(all_pins)}
        self.assertNotEqual(partition_by_island(placed_baseline), EXPECTED_ENDPOINT_GROUPS)

        # Build a valid synthetic mapping with arbitrary island IDs
        valid = {}
        for idx, group in enumerate(sorted(EXPECTED_ENDPOINT_GROUPS, key=sorted), start=100):
            for pin in group:
                valid[pin] = {"island": idx}
        self.assertEqual(partition_by_island(valid), EXPECTED_ENDPOINT_GROUPS)
        # Without the boundary labels the 47 block and pad pins still form 14 pairs, one triple and 16 singletons
        block_and_pad = {pin: entry for pin, entry in valid.items() if not pin.startswith("boundary.")}
        sizes = sorted(len(g) for g in partition_by_island(block_and_pad))
        self.assertEqual((sizes.count(1), sizes.count(2), sizes.count(3), sum(sizes)), (16, 14, 1, 47))
        # A boundary label that lands on the wrong return: VSS_ANALOG on the digital VSS island
        wrong = {pin: dict(entry) for pin, entry in valid.items()}
        wrong["boundary.VSS_ANALOG"]["island"] = wrong["boundary.VSS"]["island"]
        self.assertNotEqual(partition_by_island(wrong), EXPECTED_ENDPOINT_GROUPS)

        # Swapping two RSEL destinations preserves all group sizes (14 pairs, 1 triple, 16 singletons)
        swapped = {pin: dict(entry) for pin, entry in valid.items()}
        swapped["array_3x3.RSEL_0"]["island"], swapped["array_3x3.RSEL_1"]["island"] = (
            swapped["array_3x3.RSEL_1"]["island"],
            swapped["array_3x3.RSEL_0"]["island"],
        )
        swapped_partition = partition_by_island(swapped)
        self.assertEqual(sorted(len(g) for g in swapped_partition), sorted(len(g) for g in EXPECTED_ENDPOINT_GROUPS))
        self.assertNotEqual(swapped_partition, EXPECTED_ENDPOINT_GROUPS)

        # Shorting two distinct nets together fails
        shorted = {pin: dict(entry) for pin, entry in valid.items()}
        shorted["legs.VPP"]["island"] = shorted["array_3x3.VDDH_I"]["island"]
        shorted["pads.VPP"]["island"] = shorted["array_3x3.VDDH_I"]["island"]
        self.assertNotEqual(partition_by_island(shorted), EXPECTED_ENDPOINT_GROUPS)

    def test_refreshed_reports_bind_to_committed_gds_hash(self):
        expected = f"sha256:{self.gds_sha256}"
        for name in ("drc_report.json", "drc_native_report.json", "lvs_report.json", "lvs_digital_report.json", "lvs_analog_report.json"):
            report = json.loads((ROOT / "layout/demo_top" / name).read_text())
            actual = report.get("provenance", {}).get("input", {}).get("content_hash")
            self.assertEqual(actual, expected, f"{name} is not bound to current demo_top.gds")


DEMO = ROOT / "layout/demo_top"
DIGITAL_REPORT, ANALOG_REPORT = "lvs_digital_report.json", "lvs_analog_report.json"
BOXES = {"digital_n3": "digital_n3__antifuse_digital_top", "legs": "legs__demo_legs", "array_3x3": "array_3x3__array_3x3"}


def request(name):
    return json.loads((DEMO / name).read_text())


def subckt(text, name):
    """The pin list of ``.subckt <name> ...`` in a SPICE reference."""
    line = next(l for l in text.splitlines() if l.split()[:2] == [".subckt", name])
    return line.split()[2:]


class IntendedTopLvsTests(unittest.TestCase):
    """Whole-block LVS and its two mixed-level diagnostics (issue #723).

    The requests themselves need the PDK and about three minutes; what is
    checked here is that the committed requests, the generated reference
    and the committed reports agree with one another and with the stream.
    """

    @classmethod
    def setUpClass(cls):
        cls.reference = (DEMO / "reference.spice").read_text()
        cls.digital, cls.analog = request("lvs_digital_request.json"), request("lvs_analog_request.json")
        cls.digital_report, cls.analog_report = json.loads((DEMO / DIGITAL_REPORT).read_text()), json.loads((DEMO / ANALOG_REPORT).read_text())
        cls.gds_sha256 = hashlib.sha256((DEMO / "demo_top.gds").read_bytes()).hexdigest()
        cls.reference_sha256 = hashlib.sha256((DEMO / "reference.spice").read_bytes()).hexdigest()

    def test_boundary_is_the_reference_interface_and_the_blocks_keep_their_own_pins(self):
        self.assertEqual(subckt(self.reference, "demo_top"), list(BOUNDARY_PINS))
        self.assertEqual(subckt(self.reference, "demo_top_digital"), list(BOUNDARY_PINS))
        # the analog request cannot declare the digital rails: the legs' own VDD pin text would match
        self.assertEqual(subckt(self.reference, "demo_top_analog"), [p for p in BOUNDARY_PINS if p not in ("VDD", "VSS")])
        self.assertEqual(demo_floorplan.LEGS["pins"], subckt(self.reference, "demo_legs"))
        self.assertEqual(demo_floorplan.ARRAY["pins"], subckt(self.reference, "array_3x3"))
        for pin in ("VPP", "VDDH_I", "VCLAMP", "IREF"):
            self.assertIn(pin, BOUNDARY_PINS)
        self.assertIn("MISO", BOUNDARY_PINS)
        self.assertIn("MISO_OE", BOUNDARY_PINS)
        # separate data and enable reach the boundary through the macro's own pins
        digital = " ".join(subckt(self.reference, "antifuse_digital_top"))
        for name, block, source in demo_floorplan.BOUNDARY:
            self.assertEqual(block, "pads" if block == "pads" else block)
            if block == "digital_n3":
                self.assertIn(source, digital.split())

    def test_boxes_are_named_as_the_top_instantiates_their_blocks(self):
        for block, rel in demo_floorplan.PLACED_GDS.items():
            self.assertEqual(BOXES[block], f"{block}__{Path(rel).stem}")
        # a box restates its block's interface; the digital one the macro's
        self.assertEqual(subckt(self.reference, BOXES["legs"]), subckt(self.reference, "demo_legs"))
        self.assertEqual(subckt(self.reference, BOXES["array_3x3"]), subckt(self.reference, "array_3x3"))
        self.assertEqual(subckt(self.reference, BOXES["digital_n3"]), subckt(self.reference, "antifuse_digital_top"))
        for line in self.reference.splitlines():
            if line.startswith(".subckt") and line.split()[1] in BOXES.values():
                box = line.split()[1]
                body = self.reference.split(line + "\n", 1)[1].split("\n", 1)[0]
                self.assertEqual(body, ".ends", f"{box} must be pin-only")

    def test_each_domain_top_instantiates_the_other_domains_boxes(self):
        lines = self.reference.splitlines()
        for top, boxed in (("demo_top_digital", ("legs__demo_legs", "array_3x3__array_3x3")),
                           ("demo_top_analog", ("digital_n3__antifuse_digital_top",))):
            start = lines.index(next(l for l in lines if l.startswith(f".subckt {top} ")))
            body = lines[start + 1:lines.index(".ends", start)]
            self.assertEqual([l.split()[0] for l in body], ["XDIGITAL", "XLEGS", "XARRAY"])
            self.assertEqual(sorted(l.split()[-1] for l in body if l.split()[-1] in boxed), sorted(boxed))
            # the same three instance lines as the complete circuit, each with its own callee
            full = lines[lines.index(next(l for l in lines if l.startswith(".subckt demo_top "))):]
            for line, complete in zip(body, full[1:4]):
                self.assertEqual(line.rsplit(" ", 1)[0], complete.rsplit(" ", 1)[0])

    def test_each_request_boxes_the_other_domain_and_anchors_the_boundary(self):
        d, a = self.digital, self.analog
        for spec in (d, a):
            self.assertEqual(spec["layout"]["file"], "demo_top.gds")
            self.assertEqual(spec["layout"]["pin_source_cells"], [demo_floorplan.BOUNDARY_CELL])
            self.assertTrue(spec["layout"]["rename_declared_pins"])
            self.assertEqual(spec["reference"]["netlist"], "reference.spice")
            self.assertFalse(spec["options"]["flatten_layout"], "the boxes must stay circuits to pair with their stubs")
            self.assertTrue(spec["options"]["anchor_top_level_pins"])
            self.assertTrue(spec["options"]["strict_top_level_pin_count"])
            self.assertEqual(spec["options"]["flatten_reference"], spec["layout"]["abstract_cells"], "exactly the boxed cells stay un-flattened on the reference")
        self.assertEqual(d["layout"]["abstract_cells"], [BOXES["legs"], BOXES["array_3x3"]])
        self.assertEqual(a["layout"]["abstract_cells"], [BOXES["digital_n3"]])
        self.assertEqual(d["reference"]["top"], "demo_top_digital")
        self.assertEqual(a["reference"]["top"], "demo_top_analog")
        self.assertEqual(d["layout"]["declared_pins"], list(BOUNDARY_PINS))
        self.assertEqual(a["layout"]["declared_pins"], subckt(self.reference, "demo_top_analog"))
        self.assertEqual(d["reference"]["device_map"], a["reference"]["device_map"])
        self.assertEqual(d["reference"]["device_map"]["nfet_05v0"], "nfet")

    def test_complete_routed_block_matches_the_intended_sixteen_pin_circuit(self):
        spec = request("lvs_request.json")
        self.assertNotIn("abstract_cells", spec["layout"])
        self.assertEqual(spec["layout"]["file"], "demo_top.gds")
        self.assertEqual(spec["reference"]["netlist"], "reference.spice")
        self.assertEqual(spec["layout"]["top"], spec["reference"]["top"])
        self.assertEqual(spec["reference"]["top"], "demo_top")
        self.assertEqual(spec["layout"]["declared_pins"], list(BOUNDARY_PINS))
        for key in ("flatten_layout", "flatten_reference", "anchor_top_level_pins", "strict_top_level_pin_count"):
            self.assertIs(spec["options"][key], True)
        report = request("lvs_report.json")
        self.assertEqual((report["status"], report["error_count"]), ("match", 0))
        self.assertFalse(report.get("abstracted_cells"))
        self.assertEqual(report["reference_top"], "DEMO_TOP")
        self.assertEqual(report["environment"]["layout_sha256"], self.gds_sha256)
        self.assertEqual(report["environment"]["reference_sha256"], self.reference_sha256)
        for kind, total in (("devices", 5132), ("nets", 2364), ("pins", 16)):
            self.assertEqual(report["counts"][kind], dict(layout=total, reference=total, matched=total))
        anchors = next(m for m in report["mismatches"] if m["category"] == "topology.top_level_pins_anchored")
        self.assertCountEqual(anchors["details"]["pins"], BOUNDARY_PINS)
        self.assertFalse(report["options"]["ignore_mos_bulk"])
        self.assertEqual(report["body_verification"]["status"], "verified")

    def test_committed_reports_match_on_this_stream_and_reference(self):
        d, a = self.digital_report, self.analog_report
        for report, spec, top, devices, nets, pins, boxes in (
            (d, self.digital, "DEMO_TOP_DIGITAL", 5022, 2311, 16, {"legs__demo_legs": 9, "array_3x3__array_3x3": 11}),
            (a, self.analog, "DEMO_TOP_ANALOG", 110, 84, 14, {"digital_n3__antifuse_digital_top": 23}),
        ):
            self.assertEqual((report["status"], report["error_count"], report["mismatch_count"] > 0), ("match", 0, True), top)
            self.assertEqual(report["reference_top"], top)
            self.assertEqual(report["environment"]["layout_sha256"], self.gds_sha256)
            self.assertEqual(report["environment"]["reference_sha256"], self.reference_sha256)
            self.assertEqual(report["provenance"]["input"]["content_hash"], f"sha256:{self.gds_sha256}")
            self.assertEqual(report["counts"]["devices"], {"layout": devices, "reference": devices, "matched": devices})
            self.assertEqual(report["counts"]["nets"], {"layout": nets, "reference": nets, "matched": nets + sum(boxes.values())})
            self.assertEqual(report["counts"]["pins"], {"layout": pins, "reference": pins, "matched": pins + sum(boxes.values())})
            self.assertEqual({c["cell"]: c["pin_count"] for c in report["abstracted_cells"]}, boxes)
            self.assertEqual(report["body_verification"]["status"], "verified")
            anchored = next(m for m in report["mismatches"] if m["category"] == "topology.top_level_pins_anchored")
            self.assertEqual(sorted(anchored["details"]["pins"]), sorted(spec["layout"]["declared_pins"]))
            self.assertFalse([m for m in report["mismatches"] if m["severity"] == "error"])
        # 5,132 devices in all: the macro's 5,022 MOS, the legs' 50 and the array's 60 cards
        self.assertEqual(d["counts"]["devices"]["layout"] + a["counts"]["devices"]["layout"], 5132)
        pairs = {(e["layout"], e["reference"]) for e in d["net_correspondence"] if e.get("pin")}
        for pin in ("VSS", "VSS_ANALOG", "VDD", "LEG_VDD", "MISO", "MISO_OE"):
            self.assertIn((pin, pin), pairs)

    def test_controls_fail_all_requests_on_a_cut_route_and_a_return_short(self):
        controls = json.loads((DEMO / "lvs_controls.json").read_text())
        self.assertEqual(controls["source_gds_sha256"], self.gds_sha256)
        self.assertEqual(controls["reference_sha256"], self.reference_sha256)
        expected = {
            "open_route": {"digital": {"net.split", "topology"}, "analog": {"net.split", "device.unmatched"}},
            "short_returns": {"digital": {"net.merged", "pin.count", "pin.declared_short", "topology"},
                              "analog": {"hints.rejected", "net.unmatched", "topology"}},
        }
        self.assertEqual(set(controls["controls"]), set(expected))
        for name, control in controls["controls"].items():
            self.assertNotEqual(control["scratch_gds_sha256"], self.gds_sha256)
            self.assertEqual(set(control["requests"]), {"full", "digital", "analog"})
            for key, verdict in control["requests"].items():
                self.assertEqual((verdict["status"], verdict["error_count"] > 0), ("mismatch", True), (name, key))
                if key == "full":
                    self.assertIn("net.split" if name == "open_route" else "pin.count", verdict["category_error_counts"])
                else:
                    self.assertEqual(set(verdict["category_error_counts"]), expected[name][key], (name, key))
                self.assertEqual(verdict["layout_sha256"], control["scratch_gds_sha256"])
                self.assertEqual(verdict["reference_sha256"], self.reference_sha256)
        cut = controls["controls"]["open_route"]["requests"]["analog"]["findings"][0]
        self.assertEqual((cut["category"], cut["net"]["layout"]), ("net.split", "RSEL_0"))
        short = controls["controls"]["short_returns"]["requests"]["analog"]["findings"][0]
        self.assertEqual((short["category"], short["net"]["layout"]), ("hints.rejected", "VSS_ANALOG"))

    def test_controls_record_disconnected_and_shorted_endpoints_separately_from_lvs_mismatch(self):
        controls = json.loads((DEMO / "lvs_controls.json").read_text())["controls"]
        self.assertEqual(
            controls["open_route"]["endpoint_changes"],
            {
                "removed_groups": [["array_3x3.RSEL_0", "digital_n3.row_onehot[0]"]],
                "added_groups": [["array_3x3.RSEL_0"], ["digital_n3.row_onehot[0]"]],
            },
        )
        self.assertEqual(
            controls["short_returns"]["endpoint_changes"],
            {
                "removed_groups": [
                    ["array_3x3.PLG_I", "array_3x3.VSS", "boundary.VSS_ANALOG", "legs.VSS"],
                    ["boundary.VSS", "digital_n3.VSS"],
                ],
                "added_groups": [
                    [
                        "array_3x3.PLG_I",
                        "array_3x3.VSS",
                        "boundary.VSS",
                        "boundary.VSS_ANALOG",
                        "digital_n3.VSS",
                        "legs.VSS",
                    ]
                ],
            },
        )

    def test_lvs_controls_check_compares_committed_verdicts_and_detects_drift(self):
        import copy

        import lvs_controls

        committed = json.loads((DEMO / "lvs_controls.json").read_text())
        with mock.patch.object(lvs_controls, "run", return_value=copy.deepcopy(committed)):
            self.assertEqual(lvs_controls.main(["--check"]), 0)

        drifted_status = copy.deepcopy(committed)
        drifted_status["controls"]["open_route"]["requests"]["digital"]["status"] = "match"
        with mock.patch.object(lvs_controls, "run", return_value=drifted_status):
            self.assertEqual(lvs_controls.main(["--check"]), 1)

        drifted_scratch = copy.deepcopy(committed)
        drifted_scratch["controls"]["open_route"]["scratch_gds_sha256"] = "0" * 64
        with mock.patch.object(lvs_controls, "run", return_value=drifted_scratch):
            self.assertEqual(lvs_controls.main(["--check"]), 1)

        drifted_endpoints = copy.deepcopy(committed)
        drifted_endpoints["controls"]["open_route"]["endpoint_changes"] = {"removed_groups": [], "added_groups": []}
        with mock.patch.object(lvs_controls, "run", return_value=drifted_endpoints):
            self.assertEqual(lvs_controls.main(["--check"]), 1)

        drifted_source = copy.deepcopy(committed)
        drifted_source["source_gds_sha256"] = "0" * 64
        with mock.patch.object(lvs_controls, "run", return_value=drifted_source):
            self.assertEqual(lvs_controls.main(["--check"]), 1)

    def test_control_rejects_undetected_fault_even_when_summary_agrees(self):
        import tempfile

        import lvs_controls

        summary = json.loads((DEMO / "lvs_controls.json").read_text())
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(lvs_controls, "HERE", Path(tmp)):
            output = Path(tmp) / "lvs_controls.json"
            for control in lvs_controls.CONTROLS:
                for request in lvs_controls.REQUESTS:
                    verdict = summary["controls"][control]["requests"][request]
                    original = verdict.copy()
                    for status, count in (("match", 0), ("mismatch", 0), ("match", 1)):
                        with self.subTest(control=control, request=request, status=status, count=count):
                            verdict.update(status=status, error_count=count)
                            output.write_text(json.dumps(summary))
                            before = output.read_bytes()
                            with mock.patch.object(lvs_controls, "run", return_value=summary):
                                self.assertEqual(lvs_controls.main([]), 1)
                                self.assertEqual(output.read_bytes(), before)
                                self.assertEqual(lvs_controls.main(["--check", "--only", control]), 1)
                    verdict.update(original)

    def test_single_control_requires_check_and_preserves_summary(self):
        import tempfile

        import lvs_controls

        committed = (DEMO / "lvs_controls.json").read_bytes()
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(lvs_controls, "HERE", Path(tmp)):
            output = Path(tmp) / "lvs_controls.json"
            output.write_bytes(committed)
            for name in lvs_controls.CONTROLS:
                with self.subTest(control=name), mock.patch.object(lvs_controls, "run", return_value=json.loads(committed)) as run:
                    with self.assertRaises(SystemExit) as error:
                        lvs_controls.main(["--only", name])
                    self.assertEqual(error.exception.code, 2)
                    run.assert_not_called()
                    self.assertEqual(lvs_controls.main(["--check", "--only", name]), 0)
                    self.assertEqual(output.read_bytes(), committed)


if __name__ == "__main__":
    unittest.main()
