"""Offline unit tests for layout/antifuse_macro/."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
import re
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
MACRO_DIR = ROOT / "layout/antifuse_macro"
STANDALONE = ROOT / "layout/run3_standalone"
for _p in (str(ROOT / "layout"), str(STANDALONE), str(MACRO_DIR)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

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
        self.assertEqual(self.manifest["variant"], "region_i")
        self.assertEqual(self.manifest["total_measurement_cells"], 352)

    def test_committed_text_views_regenerate_byte_for_byte(self) -> None:
        self.assertEqual(self.lef_text, mviews.render_lef("region_i"))
        self.assertEqual(self.v_text, mviews.render_verilog())
        self.assertEqual(self.lib_text, mviews.render_liberty())
        self.assertEqual(self.manifest["views"]["lef_sha256"], _sha256(MACRO_DIR / "antifuse_macro.lef"))
        self.assertEqual(self.manifest["views"]["verilog_sha256"], _sha256(MACRO_DIR / "antifuse_macro.v"))
        self.assertEqual(self.manifest["views"]["liberty_sha256"], _sha256(MACRO_DIR / "antifuse_macro.lib"))
        self.assertEqual(self.manifest["views"]["cdl_sha256"], _sha256(MACRO_DIR / "antifuse_macro.cdl"))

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
        gds_path = MACRO_DIR / "antifuse_macro.gds"
        self.assertTrue(gds_path.exists())
        ly = db.Layout()
        ly.read(str(gds_path))
        self.assertAlmostEqual(ly.dbu, 0.001, places=9)
        top = ly.cell("antifuse_macro")
        self.assertIsNotNone(top)
        self.assertEqual(top.dbbox(), db.DBox(0.0, 0.0, 896.0, 1274.0))
        pad_shapes = db.Region(top.begin_shapes_rec(ly.layer(37, 0)))
        self.assertTrue(pad_shapes.is_empty())


if __name__ == "__main__":
    unittest.main()
