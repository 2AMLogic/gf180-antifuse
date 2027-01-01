"""Offline unit tests for layout/antifuse_macro/."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
import re
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
MACRO_DIR = ROOT / "layout/antifuse_macro"
STANDALONE = ROOT / "layout/run3_standalone"
for _p in (str(ROOT / "layout"), str(STANDALONE), str(MACRO_DIR)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import delivery  # noqa: E402
import macro_config as mcfg  # noqa: E402
import macro_views as mviews  # noqa: E402


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _parse_lef_pins_and_obs(lef_text: str) -> tuple[tuple[float, float], dict[str, dict], dict[str, list[tuple[float, float, float, float]]]]:
    m_size = re.search(r"^\s*SIZE\s+([0-9.]+)\s+BY\s+([0-9.]+)\s*;", lef_text, re.M)
    if not m_size:
        raise AssertionError("Missing SIZE in LEF")
    size = (float(m_size.group(1)), float(m_size.group(2)))

    pins: dict[str, dict] = {}
    for pm in re.finditer(r"^\s*PIN\s+(\S+)\n([\s\S]*?)^\s*END\s+\1\b", lef_text, re.M):
        pname, body = pm.group(1), pm.group(2)
        d_m = re.search(r"^\s*DIRECTION\s+(\S+)\s*;", body, re.M)
        u_m = re.search(r"^\s*USE\s+(\S+)\s*;", body, re.M)
        ga_m = re.search(r"^\s*ANTENNAGATEAREA\s+([0-9.]+)\s*;", body, re.M)
        da_m = re.search(r"^\s*ANTENNADIFFAREA\s+([0-9.]+)\s*;", body, re.M)
        ports = []
        for port_m in re.finditer(r"^\s*PORT\n([\s\S]*?)^\s*END\b", body, re.M):
            cur_l = None
            for line in port_m.group(1).splitlines():
                s = line.strip()
                if s.startswith("LAYER "):
                    cur_l = s.split()[1]
                elif s.startswith("RECT "):
                    vals = tuple(float(x) for x in s.rstrip(";").split()[1:5])
                    ports.append((cur_l, vals))
        pins[pname] = {
            "direction": d_m.group(1) if d_m else None,
            "use": u_m.group(1) if u_m else None,
            "gate_area": float(ga_m.group(1)) if ga_m else None,
            "diff_area": float(da_m.group(1)) if da_m else None,
            "ports": ports,
        }

    obs: dict[str, list[tuple[float, float, float, float]]] = {}
    obs_m = re.search(r"^\s*OBS\n([\s\S]*?)^\s*END\b", lef_text, re.M)
    if not obs_m:
        raise AssertionError("Missing OBS in LEF")
    cur_l = None
    for line in obs_m.group(1).splitlines():
        s = line.strip()
        if s.startswith("LAYER "):
            cur_l = s.split()[1]
            obs.setdefault(cur_l, [])
        elif s.startswith("RECT ") and cur_l:
            obs[cur_l].append(tuple(float(x) for x in s.rstrip(";").split()[1:5]))
    return size, pins, obs


class TestAntifuseMacro(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.manifest = json.loads((MACRO_DIR / "macro_manifest.json").read_text())
        cls.lef_text = (MACRO_DIR / "antifuse_macro.lef").read_text()
        cls.v_text = (MACRO_DIR / "antifuse_macro.v").read_text()
        cls.lib_text = (MACRO_DIR / "antifuse_macro.lib").read_text()
        cls.cdl_text = (MACRO_DIR / "antifuse_macro.cdl").read_text()

    def test_outline_fits_se_core_and_snaps_to_stdcell_site(self) -> None:
        self.assertEqual(mcfg.MACRO_WIDTH_UM, 896.0)
        self.assertEqual(mcfg.MACRO_HEIGHT_UM, 1274.0)
        # Strictly inside 1300 x 1400 um core allocation
        self.assertLess(mcfg.MACRO_WIDTH_UM, 1300.0)
        self.assertLess(mcfg.MACRO_HEIGHT_UM, 1400.0)
        # Exact integer multiple of GF018hv5v_mcu_sc7 (0.56 x 3.92 um)
        self.assertAlmostEqual(
            round(mcfg.MACRO_WIDTH_UM / mcfg.SITE_WIDTH_UM) * mcfg.SITE_WIDTH_UM,
            mcfg.MACRO_WIDTH_UM,
            places=9,
        )
        self.assertAlmostEqual(
            round(mcfg.MACRO_HEIGHT_UM / mcfg.SITE_HEIGHT_UM) * mcfg.SITE_HEIGHT_UM,
            mcfg.MACRO_HEIGHT_UM,
            places=9,
        )
        self.assertEqual(self.manifest["pad_openings_37_0_count"], 0)
        self.assertEqual(self.manifest["variant"], "array_32x32")
        self.assertEqual(self.manifest["total_measurement_cells"], 1024)
        self.assertEqual(len(self.manifest["measurement_cells_by_master"]), 12)

    def test_committed_text_views_regenerate_byte_for_byte(self) -> None:
        self.assertEqual(self.lef_text, mviews.render_lef("array_32x32"))
        self.assertEqual(self.v_text, mviews.render_verilog())
        self.assertEqual(self.lib_text, mviews.render_liberty())
        self.assertEqual(
            self.cdl_text,
            mviews.render_cdl(
                "array_32x32",
                mviews.default_array_32x32_spice(),
                legs_ref_text=mviews.default_legs_1k_spice(),
            ),
        )
        self.assertIn("RRB BL RB_TOP VSS ppolyf_u_1k_6p0 W=2u L=15u R=7500", self.cdl_text)
        self.assertNotIn("ppolyf_u_2k", self.cdl_text)
        self.assertNotIn("pfet_10v0_asym", self.cdl_text)
        self.assertEqual(self.manifest["views"]["lef_sha256"], _sha256(MACRO_DIR / "antifuse_macro.lef"))
        self.assertEqual(self.manifest["views"]["verilog_sha256"], _sha256(MACRO_DIR / "antifuse_macro.v"))
        self.assertEqual(self.manifest["views"]["liberty_sha256"], _sha256(MACRO_DIR / "antifuse_macro.lib"))
        self.assertEqual(self.manifest["views"]["cdl_sha256"], _sha256(MACRO_DIR / "antifuse_macro.cdl"))

    def test_every_variant_reads_the_post_a2_digital_build(self) -> None:
        entries = self.manifest["variant_digital_macros"]
        self.assertEqual(sorted(entries), sorted(mcfg.VARIANTS))
        for variant, entry in entries.items():
            build = "rtl/pnr/n3/a2" if variant == "demo_top" else "rtl/pnr/a2"
            self.assertEqual(entry["gds"], f"{build}/antifuse_digital_top.gds")
            self.assertEqual(entry["routed_verilog"], f"{build}/antifuse_digital_top_routed.v")
            self.assertEqual(entry["gds_sha256"], _sha256(ROOT / entry["gds"]))
            self.assertEqual(entry["routed_verilog_sha256"], _sha256(ROOT / entry["routed_verilog"]))
        self.assertEqual(self.manifest["digital_macro"], entries["array_32x32"]["gds"])

    def test_reference_ties_the_unsourced_digital_inputs_to_vss(self) -> None:
        lines = self.cdl_text.splitlines()
        ports = next(l for l in lines if l.startswith(".SUBCKT antifuse_digital_top ")).split()[2:]
        call = next(l for l in lines if l.startswith("XDIGITAL ")).split()[1:-1]
        nets = dict(zip(ports, call, strict=True))
        self.assertEqual((nets["bd_detect"], nets["pump_ready"]), ("VSS", "VSS"))
        self.assertNotIn("bd_detect", [p.name for p in mcfg.BOUNDARY_PINS])

    def test_committed_lvs_evidence_matches_the_current_inputs(self) -> None:
        for variant in mcfg.VARIANTS:
            record = json.loads((MACRO_DIR / "lvs_evidence" / f"{variant}.json").read_text())
            entry = self.manifest["variant_digital_macros"][variant]
            self.assertEqual(record["variant"], variant)
            self.assertEqual(record["digital_gds"], entry["gds"])
            self.assertEqual(record["digital_gds_sha256"], entry["gds_sha256"])
            self.assertEqual(record["digital_routed_verilog_sha256"], entry["routed_verilog_sha256"])
            self.assertEqual((record["klt_lvs"]["status"], record["klt_lvs"]["errors"]), ("match", 0))
            self.assertEqual(
                sorted(record["negative_controls"]),
                ["pre_a2_reference_lvs", "tie_removed_lvs", "tie_removed_probe"],
            )
            if variant == mcfg.DEFAULT_VARIANT:
                # The selected revision: a tracked stream is hashed, a store entry is its own SHA-256.
                revision = delivery.selected("layout/antifuse_macro/antifuse_macro.gds")
                if not revision.stored:
                    self.assertEqual(_sha256(revision.tracked), revision.sha256)
                self.assertEqual(record["macro_gds_sha256"], revision.sha256)
                self.assertEqual(delivery.check_records(revision.name), [])
                self.assertEqual(record["macro_cdl_sha256"], _sha256(MACRO_DIR / "antifuse_macro.cdl"))

    def test_all_variants_share_identical_outline_and_pin_geometries(self) -> None:
        lefs = {v: _parse_lef_pins_and_obs(mviews.render_lef(v)) for v in mcfg.VARIANTS}
        base_size, base_pins, base_obs = lefs["region_i"]
        self.assertEqual(base_size, (896.0, 1274.0))
        self.assertEqual(len(base_pins), 25)
        for v in ("array_32x32", "demo_top"):
            size_v, pins_v, obs_v = lefs[v]
            self.assertEqual(size_v, base_size)
            self.assertEqual(obs_v, base_obs)
            self.assertEqual(list(pins_v.keys()), list(base_pins.keys()))
            for pname in base_pins:
                self.assertEqual(pins_v[pname]["direction"], base_pins[pname]["direction"])
                self.assertEqual(pins_v[pname]["use"], base_pins[pname]["use"])
                self.assertEqual(pins_v[pname]["ports"], base_pins[pname]["ports"])

    def test_port_parity_across_lef_verilog_liberty_cdl_and_manifest(self) -> None:
        expected = [p.name for p in mcfg.BOUNDARY_PINS]
        _, lef_pins, obs = _parse_lef_pins_and_obs(self.lef_text)
        self.assertEqual(list(lef_pins.keys()), expected)
        self.assertEqual([p["name"] for p in self.manifest["pins"]], expected)

        # Verilog with USE_POWER_PINS vs without USE_POWER_PINS
        v_ports = re.findall(r"^\s*(?:input|output|inout)\s+wire\s+(\w+)", self.v_text, re.M)
        self.assertEqual(v_ports, expected)
        self.assertIn("`ifdef USE_POWER_PINS", self.v_text)
        self.assertIn("(* blackbox *)", self.v_text)

        # CDL .SUBCKT header
        m_cdl = re.search(r"^\.SUBCKT\s+antifuse_macro\s+(.+)$", self.cdl_text, re.M)
        self.assertIsNotNone(m_cdl)
        self.assertEqual(m_cdl.group(1).split(), expected)

        # Liberty pg_pin + pin declarations
        lib_ports = re.findall(r"^\s*(?:pg_pin|pin)\s*\(\s*(\w+)\s*\)", self.lib_text, re.M)
        self.assertEqual(lib_ports, expected)

        # Every INPUT pin carries positive ANTENNAGATEAREA; OBS never overlaps any PIN PORT
        for pname, pmeta in lef_pins.items():
            if pmeta["direction"] == "INPUT":
                self.assertIsNotNone(pmeta["gate_area"], pname)
                self.assertGreater(pmeta["gate_area"], 0.0, pname)
            for lname, (px0, py0, px1, py1) in pmeta["ports"]:
                for ox0, oy0, ox1, oy1 in obs[lname]:
                    overlaps = px0 < ox1 and ox0 < px1 and py0 < oy1 and oy0 < py1
                    self.assertFalse(overlaps, f"OBS on {lname} overlaps PIN {pname}")

    def test_routing_track_alignment_of_perimeter_pins(self) -> None:
        for pin in mcfg.BOUNDARY_PINS:
            lx, ly = pin.label_um
            if pin.layer == "Metal4":
                # Metal4 vertical track grid: OFFSET 0.0, PITCH 0.56 um
                self.assertAlmostEqual(round(lx / 0.56) * 0.56, lx, places=6, msg=pin.name)
            elif pin.layer == "Metal5":
                # Metal5 horizontal track grid: OFFSET 0.0, PITCH 0.90 um
                self.assertAlmostEqual(round(ly / 0.90) * 0.90, ly, places=6, msg=pin.name)

    def test_gds_stream_invariants_when_klayout_present(self) -> None:
        try:
            import klayout.db as db
        except ImportError:
            return
        if not hasattr(db, "Layout"):
            return
        gds_path = self.delivered_gds()
        self.assertTrue(gds_path.exists())
        ly = db.Layout()
        ly.read(str(gds_path))
        self.assertAlmostEqual(ly.dbu, 0.001, places=9)
        top = ly.cell("antifuse_macro")
        self.assertIsNotNone(top)
        self.assertEqual(top.dbbox(), db.DBox(0.0, 0.0, 896.0, 1274.0))
        pad_shapes = db.Region(top.begin_shapes_rec(ly.layer(37, 0)))
        self.assertTrue(pad_shapes.is_empty())

        # Hierarchical deep-LVS invariants: LVPWELL (204/0) lives inside each
        # NMOS capacitor bitcell (not on the parent array cell), and every
        # bitcell's MOS_CAP_MK (166/5) island stays disjoint across all 1,024
        # array placements (1,024 raw shapes == 1,024 merged islands).
        arr_cell = ly.cell("array_32x32")
        self.assertIsNotNone(arr_cell)
        self.assertEqual(arr_cell.shapes(ly.layer(204, 0)).size(), 0)
        for cname in ("cell_candidate1", "cell_candidate2"):
            c = ly.cell(cname)
            self.assertIsNotNone(c, cname)
            self.assertGreater(c.shapes(ly.layer(204, 0)).size(), 0, cname)
        raw_mk = db.Region(top.begin_shapes_rec(ly.layer(166, 5)))
        self.assertEqual(raw_mk.count(), 1024)
        self.assertEqual(raw_mk.merged().count(), 1024)

    def test_array_32x32_cdl_and_placement_origin_fit_fixed_macro_box(self) -> None:
        ox, oy = mcfg.VARIANT_ARRAY_ORIGIN_UM["array_32x32"]
        self.assertEqual((ox, oy), (76.0, 688.0))
        cdl_32 = mviews.render_cdl("array_32x32", mviews.default_array_32x32_spice())
        expected = [p.name for p in mcfg.BOUNDARY_PINS]
        m_cdl = re.search(r"^\.SUBCKT\s+antifuse_macro\s+(.+)$", cdl_32, re.M)
        self.assertIsNotNone(m_cdl)
        self.assertEqual(m_cdl.group(1).split(), expected)
        with self.assertRaisesRegex(ValueError, "Expected exactly 2 ls_hv10 pull-up cards"):
            mviews.default_array_32x32_spice(".subckt ls_hv10\n.ends\n")

    def test_committed_substitution_characterization_record_meets_ballast_and_shifter_invariants(self) -> None:
        rec_path = ROOT / "sim/antifuse-macro-substitutions/records/20261208-034500-67a6ade.json"
        self.assertTrue(rec_path.is_file())
        rec = json.loads(rec_path.read_text())
        self.assertGreaterEqual(rec["summary"]["macro_1k_min_r_total_ohm"], 5000.0)
        self.assertGreaterEqual(rec["summary"]["macro_1k_min_r_body_ohm"], 5000.0)
        self.assertTrue(rec["summary"]["shifter_all_switched"])
        self.assertEqual(rec["summary"]["shifter_total_runs"], 108)
        self.assertEqual(rec["summary"]["recommended_dc_vddh_ii_max_v"], 6.0)

    def delivered_gds(self) -> Path:
        """The delivered stream, re-hashed against its selection: the tracked file, or the store entry
        fetched with ``klt artifact get``. Where a store-held stream cannot be read, the test is skipped."""
        name = "layout/antifuse_macro/antifuse_macro.gds"
        if not delivery.readable(name):
            self.skipTest(delivery.NEEDS_BROKER)
        return delivery.delivered_path(name)

    def _load_tools(self):
        """Load ``generate.py`` and ``verify.py``; skip without the pinned wheels."""
        try:
            import klayout.db as db
            import klayout_tools
        except ImportError:
            self.skipTest("klayout / klayout-tools not installed")
        if not hasattr(db, "Layout") or getattr(klayout_tools, "__version__", None) != "0.9.2":
            self.skipTest("needs klayout-tools 0.9.2")
        import importlib.util

        def _load(mod_name: str, path: Path):
            spec = importlib.util.spec_from_file_location(mod_name, path)
            assert spec is not None and spec.loader is not None
            mod = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(mod)
            return mod

        saved_path = list(sys.path)
        saved_mods = dict(sys.modules)

        def _restore() -> None:
            sys.path[:] = saved_path
            for k in list(sys.modules):
                if k not in saved_mods:
                    sys.modules.pop(k, None)
            sys.modules.update(saved_mods)

        self.addCleanup(_restore)
        # Other layout tests leave same-named modules (``generate``) cached.
        layout_dir = str(ROOT / "layout")
        for name, mod in saved_mods.items():
            if str(getattr(mod, "__file__", None) or "").startswith(layout_dir):
                del sys.modules[name]
        sys.path[:0] = [str(MACRO_DIR), layout_dir, str(STANDALONE)]
        gen = _load("_antifuse_macro_generate", MACRO_DIR / "generate.py")
        ver = _load("_antifuse_macro_verify", MACRO_DIR / "verify.py")
        return gen, ver

    def test_array_32x32_macro_builds_and_passes_physical_probe_when_klt_present(self) -> None:
        gen, ver = self._load_tools()
        with tempfile.TemporaryDirectory() as tmp:
            vdir = Path(tmp) / "array_32x32"
            manifest = gen.generate_macro("array_32x32", vdir)
            self.assertEqual(manifest["size_um"], [896.0, 1274.0])
            self.assertEqual(manifest["pad_openings_37_0_count"], 0)
            self.assertEqual(manifest["total_measurement_cells"], 1024)
            self.assertEqual(len(manifest["measurement_cells_by_master"]), 12)
            views_res = ver.check_views_and_obs(vdir, "array_32x32")
            self.assertEqual(views_res["pad_37_0_shapes"], 0)
            self.assertEqual(views_res["obs_pin_overlap"], 0)
            probe_res = ver.physical_connectivity_probe(vdir, "array_32x32")
            self.assertTrue(probe_res["pass"])
            self.assertEqual(probe_res["checked_nets"], 92)

    def test_committed_lvs_evidence_matches_every_generated_variant(self) -> None:
        gen, _ = self._load_tools()
        for variant in mcfg.VARIANTS:
            record = json.loads((MACRO_DIR / "lvs_evidence" / f"{variant}.json").read_text())
            with tempfile.TemporaryDirectory() as tmp:
                gen.generate_macro(variant, Path(tmp))
                for view in ("gds", "cdl"):
                    self.assertEqual(
                        record[f"macro_{view}_sha256"],
                        _sha256(Path(tmp) / f"antifuse_macro.{view}"),
                        f"{variant} {view}",
                    )

    def test_a_failing_lvs_process_does_not_satisfy_a_negative_control(self) -> None:
        _, ver = self._load_tools()
        for exe, code in (("/bin/false", 1), ("/bin/true", 0)):
            ver.KLT = Path(exe)
            with tempfile.TemporaryDirectory() as tmp:
                with self.assertRaisesRegex(RuntimeError, f"did not complete.*rc={code}"):
                    ver._must_fail(
                        "crash",
                        lambda: ver._exec_klt_lvs_req(Path(tmp), "req.json", {}, "demo_top"),
                        lambda exc: True,
                    )

    def test_negative_control_rejects_a_failure_at_the_wrong_place(self) -> None:
        _, ver = self._load_tools()

        def fail(exc: Exception):
            def check() -> None:
                raise exc

            return check

        for exc in (
            ver.ConnectivityFailure("x", [{"net": "VDD"}], []),
            ver.ConnectivityFailure("x", [{"net": "VSS"}], [("a", "b")]),
        ):
            with self.assertRaises(ver.ConnectivityFailure):
                ver._must_fail("probe", fail(exc), ver._is_vss_open)
        with self.assertRaises(ValueError):
            ver._must_fail("unrelated", fail(ValueError("x")), lambda exc: True)

    def test_klt_reference_is_built_from_the_exported_cdl_bodies(self) -> None:
        _, ver = self._load_tools()
        fingers = ver._finger_counts(
            "array_32x32", mviews.default_legs_1k_spice(), mviews.default_array_32x32_spice()
        )

        def reference(text: str) -> str:
            return ver._build_klt_lvs_spice(text, mcfg.MACRO_NAME, fingers)

        base = reference(self.cdl_text)
        # Program and read enables swapped inside demo_legs: pins and views are unchanged.
        good, bad = "XPG PROG_EN READ_EN ", "XPG READ_EN PROG_EN "
        self.assertIn(good, self.cdl_text)
        swapped = reference(self.cdl_text.replace(good, bad))
        self.assertIn(bad, swapped)
        self.assertNotEqual(swapped, base)
        # A device value inside a body reaches the reference too.
        width = "nfet_06v0 L=0.7u W=10u"
        self.assertIn(width, self.cdl_text)
        self.assertIn("W=11u", reference(self.cdl_text.replace(width, width[:-3] + "11u")))
        # A value the reference cannot express is refused, not dropped.
        with self.assertRaisesRegex(ValueError, "Cannot express CDL card"):
            reference(self.cdl_text.replace(" R=7500 ", " R=750 "))

    def test_lvs_rejects_an_enable_swap_inside_the_exported_legs(self) -> None:
        """``klt lvs`` of the committed stream's legs block: seconds, not the full macro's minutes."""
        _, ver = self._load_tools()
        fingers = ver._finger_counts(
            "array_32x32", mviews.default_legs_1k_spice(), mviews.default_array_32x32_spice()
        )
        pins = ver._cdl_subckts(self.cdl_text)["demo_legs"][0]

        def legs_lvs(cdl_text: str) -> dict:
            with tempfile.TemporaryDirectory() as tmp:
                ref = Path(tmp) / "legs.spice"
                ref.write_text(ver._build_klt_lvs_spice(cdl_text, "demo_legs", fingers))
                request = {
                    "layout": {
                        "file": str(self.delivered_gds()),
                        "deck": "gf180mcu",
                        "top": "demo_legs",
                        "deck_options": {"poly_res": "1k"},
                        "pin_source_cells": ["demo_legs"],
                        "declared_pins": pins,
                        "label_layers": {"metal2": [42, 10]},
                    },
                    "reference": {
                        "netlist": str(ref),
                        "top": "demo_legs",
                        "form": "subckt-call",
                        "deck": "gf180mcu",
                        "device_map": {"ppolyf_u_1k_6p0": {"kind": "resistor", "class": "ppolyf_u_1k"}},
                    },
                    "options": {
                        "flatten_layout": True,
                        "flatten_reference": True,
                        "combine_devices": False,
                        "anchor_top_level_pins": True,
                        "strict_top_level_pin_count": True,
                    },
                }
                return ver._exec_klt_lvs_req(Path(tmp), "legs.json", request, "demo_legs")

        self.assertEqual(legs_lvs(self.cdl_text)["status"], "match")
        good, bad = "XPG PROG_EN READ_EN ", "XPG READ_EN PROG_EN "
        self.assertIn(good, self.cdl_text)
        with self.assertRaises(ver.LvsMismatch):
            legs_lvs(self.cdl_text.replace(good, bad))

    def check_pass_gate_fingers(self, gds: Path, drawn: int, *variants: str) -> None:
        """``pg_n06`` has ``drawn`` gate fingers in ``gds``, and in the reference of each variant."""
        _, ver = self._load_tools()
        import klayout.db as db

        ly = db.Layout()
        ly.read(str(gds))
        poly, comp = (db.Region(ly.cell("pg_n06").begin_shapes_rec(ly.layer(n, 0))) for n in (30, 22))
        self.assertEqual((poly & comp).merged().count(), drawn)
        for variant in variants:
            counts = ver._finger_counts(variant, mviews.default_legs_1k_spice())
            self.assertEqual(counts.get(("pg_n06", "MM1"), 1), drawn, variant)

    def test_reference_finger_counts_match_the_delivered_pass_gate(self) -> None:
        """The compact selectors fold ``pg_n06``. ``region_i`` has the same one (region_i_macro.py)."""
        self.check_pass_gate_fingers(self.delivered_gds(), 2, "array_32x32", "region_i")

    def test_reference_finger_counts_match_the_demo_pass_gate(self) -> None:
        """``demo_top`` places the unfolded cell. Its stream is always tracked, so this never waits for
        a broker."""
        self.check_pass_gate_fingers(ROOT / "layout/array_3x3/array_3x3.gds", 1, "demo_top")


if __name__ == "__main__":
    unittest.main()
