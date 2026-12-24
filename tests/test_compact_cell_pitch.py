"""The Candidate 1 cell-pitch sweep and its record (unittest; also runs under pytest).

Issue #924: the smallest pitch at which the drawn Candidate 1 cell
(``cell_candidate1``, grid point ``C1_Amin_Gmin``) tiles clean on the stock
``open_pdks`` native deck. ``layout/compact_cell_pitch/sweep.py`` drew 40
test arrays, ran the deck on each and committed every stream, raw report and
log under ``layout/compact_cell_pitch/``. These tests pin that record
(``pitch-sweep.json``): every verdict is re-derived here from the committed
raw database, the classes are re-counted with the deck's own density rules,
the minimum is shown to have a failing pitch one manufacturing-grid step
below it on each axis, and the toolchain identity is tied to the compact
array's reference run. Offline: nothing here runs KLayout or the deck; the
regeneration tests need the ``klayout`` wheel and skip without it, so run
them under `uv run --no-project --with klayout==0.30.13 python -m unittest
tests/test_compact_cell_pitch.py`. Stdlib unittest; also runs under pytest.
"""
from collections import Counter
import gzip
import hashlib
import importlib.util
import json
import re
import tempfile
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DIR = ROOT / "layout" / "compact_cell_pitch"
RECORD = DIR / "pitch-sweep.json"
ARRAY_EVIDENCE = ROOT / "layout" / "array_32x32" / "compact" / "evidence.json"
PDK_ROOT_SH = ROOT / "design" / "lib-pdk-root.sh"
TILE_CELLS = ("c1_pitch_tile", "cell_candidate1")

try:
    import klayout.db as db
except ImportError:
    db = None

MACRO_BITS = 512 * 22
MINIMUM = {"none": "min-none-7.315-3.905", "region_i": "min-wired-7.315-3.905"}
DENSITY = ("M2.4", "M3.4", "M4.4", "M5.4", "MT.3", "PL.8")
MINIMUM_AREA = 28.565075  # um2, 7.315 x 3.905
MINIMUM_MACRO_UM2 = 321757.005  # MINIMUM_AREA x 11,264
REGION_I_MACRO_UM2 = 489240.576  # 43.434 um2 x 11,264


def tile_record():
    return json.loads(RECORD.read_text())


def sha256(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def lyrdb(path):
    """Markers of one gzipped raw database: {(rule, cell): count}."""
    items = ET.fromstring(gzip.decompress(path.read_bytes())).find("items")
    return Counter((item.findtext("category").strip("'"), item.findtext("cell"))
                   for item in items.findall("item"))


def recount(markers, die_rules):
    """(die-level, repo-drawn, other-cell) marker counts, each {key: count}, by a second tally."""
    classes = {"die": Counter(), "drawn": Counter(), "other": Counter()}
    for (rule, cell), count in markers.items():
        if rule in die_rules:
            classes["die"][rule] += count
        elif cell.split(":")[0] in TILE_CELLS:
            classes["drawn"][f"{rule} {cell}"] += count
        else:
            classes["other"][f"{rule} {cell}"] += count
    return {name: dict(counts) for name, counts in classes.items()}


class PitchSweepRecord(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.record = tile_record()
        cls.tiles = cls.record["tiles"]
        cls.die_rules = set(cls.record["environment"]["die_level_rules"])

    def test_every_candidate_is_recorded_with_its_files(self):
        self.assertEqual(len(self.tiles), 40)
        for name, row in self.tiles.items():
            with self.subTest(tile=name):
                self.assertRegex(name, r"^[a-z0-9.-]+$")
                drc = row["native_drc"]
                self.assertEqual((row["name"], row["gds"]), (name, f"tiles/{name}.gds"))
                self.assertEqual((drc["report"]["file"], drc["log"]["file"]),
                                 (f"drc/{name}.lyrdb.gz", f"drc/{name}.log.gz"))
                self.assertEqual(sha256(DIR / row["gds"]), row["gds_sha256"])
                for kept in (drc["report"], drc["log"]):
                    self.assertEqual(sha256(DIR / kept["file"]), kept["sha256"])

    def test_verdicts_are_the_committed_raw_databases(self):
        for name, row in self.tiles.items():
            with self.subTest(tile=name):
                drc = row["native_drc"]
                markers = lyrdb(DIR / drc["report"]["file"])
                classes = recount(markers, self.die_rules)
                self.assertEqual(sum(markers.values()), drc["total_markers"])
                rules = Counter()
                for (rule, _), count in markers.items():
                    rules[rule] += count
                self.assertEqual(dict(sorted(rules.items())), drc["rule_counts"])
                self.assertEqual(classes["die"], drc["die_level_rule_counts"])
                self.assertEqual(classes["drawn"], drc["drawn_rule_counts"])
                self.assertEqual(classes["other"], drc["pcell_class_rule_counts"])
                self.assertEqual(drc["drawn_markers"], sum(classes["drawn"].values()))
                self.assertEqual(drc["pcell_class_markers"], 0)
                self.assertEqual(row["clean"], not classes["drawn"] and not classes["other"])
                self.assertEqual(drc["exit_status"], 0)

    def test_die_level_markers_are_density_rules_only(self):
        for row in self.tiles.values():
            with self.subTest(tile=row["name"]):
                die = row["native_drc"]["die_level_rule_counts"]
                self.assertTrue(set(die) <= self.die_rules)
                self.assertEqual({rule: die.get(rule) for rule in DENSITY},
                                 {rule: 1 for rule in DENSITY})
                self.assertTrue(set(die) <= set(DENSITY + ("DCF.1b", "M1.4")))

    def test_region_i_arrangement_is_clean(self):
        for name in ("control-none", "control-region-i", "control-wired"):
            row = self.tiles[name]
            self.assertTrue(row["clean"], name)
            self.assertEqual((row["pitch_x_um"], row["pitch_y_um"]), (7.62, 5.7))
        self.assertEqual(self.tiles["control-region-i"]["body_y_um"], 4.55)

    def test_minimum_is_clean_and_one_grid_step_below_fails(self):
        for wiring, name in MINIMUM.items():
            best = self.tiles[name]
            with self.subTest(wiring=wiring):
                self.assertEqual(best["wiring"], wiring)
                self.assertTrue(best["clean"])
                self.assertEqual((best["pitch_x_um"], best["pitch_y_um"]), (7.315, 3.905))
                self.assertEqual((best["interlock_acc_um"], best["interlock_cap_um"]), (0.29, 0.32))
                self.assertEqual(best["cell_area_um2"], 28.565075)
                below_x = self.tiles[name.replace("7.315", "7.31")]
                below_y = self.tiles[name.replace("3.905", "3.90")]
                self.assertEqual(below_x["native_drc"]["drawn_rule_counts"],
                                 {"NP.3cii c1_pitch_tile": 24})
                self.assertEqual(below_y["native_drc"]["drawn_rule_counts"],
                                 {"PP.12 c1_pitch_tile": 4})
                for other in self.tiles.values():
                    if other["wiring"] == wiring and other["clean"]:
                        self.assertGreaterEqual(other["cell_area_um2"], best["cell_area_um2"],
                                                other["name"])

    def test_each_seam_was_found_on_its_own(self):
        for wiring in ("none", "wired"):
            acc = lambda lock: self.tiles[f"x-acc-{wiring}-{lock}"]  # noqa: E731
            self.assertTrue(acc("7.48")["clean"])
            self.assertEqual((acc("7.48")["interlock_acc_um"], acc("7.48")["interlock_cap_um"]),
                             (0.28, 0.0))
            self.assertEqual(acc("7.46")["native_drc"]["drawn_rule_counts"],
                             {"DF.3a_MV c1_pitch_tile": 36,
                              "DF.3a_MV cell_candidate1:m90": 1,
                              "DF.3a_MV cell_candidate1:r0": 1})
            cap = lambda lock: self.tiles[f"x-cap-{wiring}-{lock}"]  # noqa: E731
            self.assertTrue(cap("7.46")["clean"])
            self.assertEqual((cap("7.46")["interlock_acc_um"], cap("7.46")["interlock_cap_um"]),
                             (0.0, 0.32))
            self.assertEqual(cap("7.44")["native_drc"]["drawn_rule_counts"],
                             {"NP.3cii c1_pitch_tile": 24, "PP.3a c1_pitch_tile": 48})

    def test_both_seams_together_and_why_7_31_fails(self):
        # 7.315 um leaves 0.61 um of interlock for the two seams: 0.29 on the
        # access side (DF.3a_MV above it) and 0.32 on the capacitor side
        # (NP.3cii above it), so 7.31 um has too little for any split.
        for wiring in ("none", "wired"):
            split = {self.tiles[f"x-split-{wiring}-7.315-a{lock}"]["interlock_acc_um"]:
                     self.tiles[f"x-split-{wiring}-7.315-a{lock}"] for lock in
                     ("0.285", "0.290", "0.295")}
            self.assertEqual(sorted(split), [0.285, 0.29, 0.295])
            self.assertEqual([split[lock]["clean"] for lock in sorted(split)],
                             [False, True, False])
            self.assertEqual(split[0.285]["native_drc"]["drawn_rule_counts"],
                             {"NP.3cii c1_pitch_tile": 24})
            self.assertEqual(split[0.29]["interlock_cap_um"], 0.32)
            for lock in ("0.290", "0.300"):
                self.assertFalse(self.tiles[f"x-split-{wiring}-7.31-a{lock}"]["clean"])
            self.assertTrue(self.tiles[f"x-split-{wiring}-7.32-a0.285"]["clean"])

    def test_row_pitch_limit_and_the_dirty_band_with_wiring(self):
        for wiring in ("none", "wired"):
            self.assertTrue(self.tiles[f"y-{wiring}-3.905"]["clean"])
            self.assertEqual(self.tiles[f"y-{wiring}-3.90"]["native_drc"]["drawn_rule_counts"],
                             {"PP.12 c1_pitch_tile": 4})
        self.assertTrue(self.tiles["y-none-4.90"]["clean"])
        for name in ("y-wired-4.80", "y-wired-4.90"):
            self.assertEqual(self.tiles[name]["native_drc"]["drawn_rule_counts"],
                             {"M1.2a c1_pitch_tile": 50})
        for name in ("y-wired-4.70", "y-wired-5.00"):
            self.assertTrue(self.tiles[name]["clean"])

    def test_region_i_body_track_needs_a_taller_row(self):
        high = self.tiles["body-wired-5.20"]
        self.assertEqual((high["body_y_um"], high["clean"]), (4.55, True))
        self.assertEqual(self.tiles["body-wired-5.10"]["native_drc"]["drawn_rule_counts"],
                         {"M2.2a c1_pitch_tile": 90})
        self.assertEqual(self.tiles["y-wired-4.90"]["body_y_um"], 3.05)

    def test_series_summary_matches_the_tiles(self):
        self.assertEqual(sorted(self.record["series"]),
                         sorted({row["series"] for row in self.tiles.values()}))
        for series, summary in self.record["series"].items():
            members = [row for row in self.tiles.values() if row["series"] == series]
            self.assertTrue(members, series)
            self.assertEqual(sorted(summary["clean"]),
                             sorted(r["name"] for r in members if r["clean"]))
            self.assertEqual(sorted(summary["failed"]),
                             sorted(r["name"] for r in members if not r["clean"]))

    def test_cell_area_is_the_pitch_product_and_scales_to_the_macro(self):
        for row in self.tiles.values():
            self.assertEqual(row["cell_area_um2"], round(row["pitch_x_um"] * row["pitch_y_um"], 6),
                             row["name"])
            self.assertEqual((row["columns"], row["rows"]), (6, 6))
        self.assertEqual(round(MINIMUM_AREA * MACRO_BITS, 3), MINIMUM_MACRO_UM2)
        region_i = self.tiles["control-region-i"]["cell_area_um2"]
        self.assertEqual((region_i, round(region_i * MACRO_BITS, 3)),
                         (43.434, REGION_I_MACRO_UM2))

    def test_toolchain_is_the_compact_array_reference(self):
        env = self.record["environment"]
        native = json.loads(ARRAY_EVIDENCE.read_text())["native_drc"]
        self.assertEqual(env["deck_sha256"], native["deck_sha256"])
        for key in ("klayout_binary_sha256", "klayout_cli"):
            self.assertEqual(env[key], native["ubuntu_x86_64"][key], key)
        self.assertEqual(env["open_pdks"], re.search(r'PINNED_OPEN_PDKS="([0-9a-f]+)"',
                                                     PDK_ROOT_SH.read_text()).group(1))
        self.assertEqual((env["variant"], env["deck_vars"]), ("D", {"decks": "all", "threads": "1"}))
        self.assertEqual(env["cell_gds"], "layout/cell_candidate1/cell_candidate1.gds")
        self.assertEqual(env["cell_gds_sha256"], sha256(ROOT / env["cell_gds"]))
        self.assertEqual(env["die_level_rules"], [
            "DCF.1b", "DCF.1d", "PL.8", "M1.4", "M2.4", "M3.4", "M4.4", "M5.4", "MT30.7", "MT.3"])
        self.assertEqual(set(env["die_level_rules"]), self.die_rules)
        self.assertNotIn("/home/", json.dumps(self.tiles))


@unittest.skipIf(db is None, "the klayout.db wheel is not installed")
class TileRegeneration(unittest.TestCase):
    """Committed streams regenerate byte for byte from tile.py, as ``sweep.py --check`` does."""

    @classmethod
    def setUpClass(cls):
        spec = importlib.util.spec_from_file_location("c1_pitch_tile", DIR / "tile.py")
        cls.tile = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(cls.tile)
        cls.tiles = tile_record()["tiles"]

    def regenerate(self, name):
        row = tile_record()["tiles"][name]
        layout = self.tile.build(row["pitch_x_um"], row["pitch_y_um"],
                                 interlock_acc=row["interlock_acc_um"], wiring=row["wiring"],
                                 body_y=row["body_y_um"], columns=row["columns"], rows=row["rows"])
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "tile.gds"
            self.tile.write(layout, path)
            return sha256(path), layout

    def test_minimum_and_controls_regenerate(self):
        for name in ("min-none-7.315-3.905", "min-wired-7.315-3.905", "control-region-i",
                     "x-split-none-7.315-a0.295", "y-wired-4.80"):
            with self.subTest(tile=name):
                regenerated, _ = self.regenerate(name)
                self.assertEqual(regenerated, self.tiles[name]["gds_sha256"])

    def test_tile_shape(self):
        regenerated, layout = self.regenerate("min-wired-7.315-3.905")
        top = layout.cell("c1_pitch_tile")
        self.assertEqual(top.child_instances(), 36)
        self.assertEqual(sorted(cell.name for cell in layout.each_cell()),
                         ["c1_pitch_tile", "cell_candidate1"])
        committed = db.Layout()
        committed.read(str(DIR / self.tiles["min-wired-7.315-3.905"]["gds"]))
        self.assertEqual(regenerated, sha256(DIR / self.tiles["min-wired-7.315-3.905"]["gds"]))
        self.assertEqual((layout.dbu, top.bbox()), (committed.dbu, committed.top_cell().bbox()))
        self.assertEqual(drawn_layers(layout), drawn_layers(committed))
        self.assertIn((204, 0), drawn_layers(layout))

    def test_impossible_tiles_are_refused(self):
        with self.assertRaises(ValueError):  # body track inside the next row's landing
            self.tile.build(7.62, 3.0, wiring="region_i", body_y=4.55)
        with self.assertRaises(ValueError):  # capacitor seam pulled negative
            self.tile.build(7.62, 5.7, interlock_acc=1.0)
        with self.assertRaises(ValueError):
            self.tile.build(7.62, 5.7, columns=5)
        with self.assertRaises(ValueError):
            self.tile.build(7.62, 5.7, wiring="both")


def drawn_layers(a_layout):
    """The (layer, datatype) pairs that carry a shape anywhere in the hierarchy."""
    used = set()
    for cell in a_layout.each_cell():
        for index in a_layout.layer_indexes():
            if cell.shapes(index).size():
                used.add((a_layout.get_info(index).layer, a_layout.get_info(index).datatype))
    return sorted(used)


if __name__ == "__main__":
    unittest.main()
