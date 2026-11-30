"""Bind the 3 x 3 demo array's netlist, GDS reports and README to one another.

Stdlib only. The byte-for-byte regeneration, the physical connectivity probe
and the open and short LVS controls need KLayout and klt; they run as
``uv run --no-project --script layout/array_3x3/generate.py --check`` and
``layout/array_3x3/check.py`` in CI.
"""

from hashlib import sha256
import json
from pathlib import Path
import re
import unittest


ROOT = Path(__file__).resolve().parents[1]
ARRAY = ROOT / "layout/array_3x3"
NETLISTS = ROOT / "design/netlists"
PORTS = ["RSEL_0", "RSEL_1", "RSEL_2", "CSEL_0", "CSEL_1", "CSEL_2",
         "BLG_I", "PLG_I", "VDDH_I", "VDDL", "VSS"]


def instances(name):
    """instance name -> (nets, subckt, params) for every X line of a netlist."""
    result = {}
    for line in (NETLISTS / name).read_text().splitlines():
        words = line.split()
        if words and words[0].startswith("X"):
            params = dict(w.split("=", 1) for w in words if "=" in w)
            result[words[0]] = (words[1:-1 - len(params)], words[-1 - len(params)], params)
    return result


def subckt_ports(name, top):
    for line in (NETLISTS / name).read_text().splitlines():
        words = line.split()
        if words[:2] == [".subckt", top]:
            return words[2:]
    raise AssertionError(f"no .subckt {top} in {name}")


class Array3x3NetlistTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.inst = instances("array_3x3.spice")
        cls.full = instances("array_32x32.spice")

    def test_public_interface(self):
        self.assertEqual(subckt_ports("array_3x3.spice", "array_3x3"), PORTS)

    def test_nine_cells_in_a_capacitor_checkerboard_at_minimum_access(self):
        cells = {n: v for n, v in self.inst.items() if n.startswith("Xc_")}
        self.assertEqual(set(cells), {f"Xc_{r}_{c}" for r in range(3) for c in range(3)})
        gmin, g2x = [], []
        for name, (nets, subckt, p) in sorted(cells.items()):
            _, r, c = name.split("_")
            self.assertEqual(nets, [f"BL_{c}", f"WL_{r}_I", f"PL_{r}_I", "VSS"], name)
            self.assertEqual(subckt, "cell_candidate1", name)
            self.assertEqual((p["lcap"], p["wacc"], p["lacc"], p["m"]),
                             ("1e-6", "0.30u", "0.70u", "1"), name)
            level = 1e-6 if (int(r) + int(c)) % 2 == 0 else 2e-6
            self.assertEqual(float(p["wcap"]), level, name)
            (gmin if level == 1e-6 else g2x).append((int(r), int(c)))
        self.assertEqual(sorted(gmin), [(0, 0), (0, 2), (1, 1), (2, 0), (2, 2)])
        self.assertEqual(sorted(g2x), [(0, 1), (1, 0), (1, 2), (2, 1)])

    def test_each_cell_keeps_the_full_array_capacitor_at_the_same_site(self):
        for r in range(3):
            for c in range(3):
                demo = self.inst[f"Xc_{r}_{c}"]
                full = self.full[f"Xc_{r}_{c}"]
                self.assertEqual(demo[0], full[0], (r, c))
                self.assertEqual(demo[1], full[1], (r, c))
                for key in ("wcap", "lcap"):
                    self.assertEqual(demo[2][key], full[2][key], (r, c))

    def test_three_row_and_three_column_selection_pairs(self):
        expected = {f"XLC_{c}" for c in range(3)} | {f"XPC_{c}" for c in range(3)}
        expected |= {f"XLR_{r}_I" for r in range(3)} | {f"XPR_{r}_I" for r in range(3)}
        selectors = {n: v for n, v in self.inst.items() if not n.startswith("Xc_")}
        self.assertEqual(set(selectors), expected)
        self.assertEqual(set(self.inst), expected | {f"Xc_{r}_{c}" for r in range(3) for c in range(3)})
        for name, (nets, subckt, p) in selectors.items():
            self.assertEqual(nets, self.full[name][0], name)
            self.assertEqual(subckt, self.full[name][1], name)
            self.assertEqual(p, self.full[name][2], name)
            self.assertIn(subckt, ("ls_hv06", "pg_n06"), name)


class Array3x3ReportsTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.digest = "sha256:" + sha256((ARRAY / "array_3x3.gds").read_bytes()).hexdigest()

    def report(self, name):
        return json.loads((ARRAY / name).read_text())

    def test_reports_come_from_the_committed_gds(self):
        for name in ("lvs_report.json", "drc_report.json", "drc_native_report.json"):
            with self.subTest(report=name):
                self.assertEqual(self.report(name)["provenance"]["input"]["content_hash"], self.digest)

    def test_lvs_matches_the_3x3_netlist(self):
        report = self.report("lvs_report.json")
        self.assertEqual(report["status"], "match")
        self.assertEqual(report["error_count"], 0)
        self.assertEqual((report["top"], report["reference_top"]), ("array_3x3", "ARRAY_3X3"))
        for category in ("nets", "devices", "pins"):
            counts = report["counts"][category]
            self.assertEqual(set(counts.values()), {counts["reference"]}, category)
        self.assertEqual(report["counts"]["pins"]["reference"], len(PORTS))
        public = {(p["layout"], p["reference"]) for p in report["net_correspondence"] if p["pin"]}
        self.assertEqual(public, {(p, p) for p in PORTS})

    def test_outline_readme_and_gds_agree(self):
        outline = json.loads((ARRAY / "outline.json").read_text())
        readme = (ARRAY / "README.md").read_text()
        self.assertEqual(re.findall(r"[\d.]+ × [\d.]+ µm", readme)[0],
                         f"{outline['width_um']:.2f} × {outline['height_um']:.2f} µm")
        self.assertEqual(outline["cell"], "array_3x3")
        self.assertEqual((outline["cells"], outline["selection_pairs"]), (9, 6))
        self.assertEqual(outline["sizing_core_um"], [308, 304])
        self.assertIn("308 × 304", readme)
        for token in ("Gmin", "G2x", "Amin", "(0,0)", "(0,1)"):
            self.assertIn(token, readme)


if __name__ == "__main__":
    unittest.main()
