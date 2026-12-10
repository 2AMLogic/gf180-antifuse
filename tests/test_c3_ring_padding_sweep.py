"""The Candidate 3 access-ring padding sweep and its record (unittest; also
runs under pytest).

Operator ruling on issue #448 (option B): the 1.29 um access-ring padding
was bisected on the klt 0.9.2 generator and is re-derived on klayout-tools
0.10.0 by a sweep, never by interpolation. These tests pin the committed
record (layout/cell_candidate3/ring-padding-sweep-klt-0.10.0.json): every
split point on the whole grid, every ruling rule read at every padding, the
measured clean and dirty windows, and the constant the record replaces --
so a record that stops covering any of that is a failure rather than a
silent gap. Offline: nothing here runs klt.
"""
import hashlib
import importlib.util
import json
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
RECORD = ROOT / "layout" / "cell_candidate3" / "ring-padding-sweep-klt-0.10.0.json"
SCRIPT = ROOT / "layout" / "cell_candidate3" / "sweep_ring_padding.py"

_spec = importlib.util.spec_from_file_location("c3_sweep_ring_padding", SCRIPT)
sweep = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(sweep)
pts = sweep.pts
DEFAULT_PAD = 0.5

RULING_RULES = ("DF.4d_MV", "DV.3", "DV.6", "DV.7")
DIE_LEVEL_RULES = {"DCF.1b", "M1.4", "M2.4", "M3.4", "MT30.7", "PL.8"}
GRID = [round(i / 1000.0, 3) for i in range(0, 1401, 10)]
SMALLEST_CLEAN = {"Amin_Gmin": 0.43, "Amin_G2x": 0.43, "A2x_G2x": 0.40, "A2x_Gmin": 0.47}
CLEAN_WINDOWS = {"Amin_Gmin": [(0.43, 1.40)], "Amin_G2x": [(0.43, 1.40)],
                 "A2x_Gmin": [(0.47, 1.40)], "A2x_G2x": [(0.40, 1.01), (1.24, 1.40)]}


def expected_cell_level(point: str, pad: float) -> set[str]:
    """The cell-level native rules the sweep measured at (point, pad)."""
    poly = {"PL.5a_MV", "PL.5b_MV"}
    if point == "A2x_G2x":
        if pad <= 0.26:
            return poly | {"NP.12"}
        if pad <= 0.39:
            return poly
        if 1.02 <= pad <= 1.23:
            return {"M1.2a"}
    if point == "A2x_Gmin":
        if pad <= 0.39:
            return poly | ({"M1.1"} if pad != 0.24 else set()) \
                | ({"NP.12"} if pad <= 0.26 else set()) | ({"NW.2b_MV"} if pad == 0.24 else set())
        if pad <= 0.46:
            return {"M1.1"}
    return set()


def windows(pads: list[float]) -> list[tuple[float, float]]:
    out = []
    for pad in pads:
        if out and abs(pad - out[-1][1] - 0.01) < 1e-9:
            out[-1][1] = pad
        else:
            out.append([pad, pad])
    return [tuple(w) for w in out]


def load_record() -> dict:
    return json.loads(RECORD.read_text())


def drawn(point: dict) -> list[dict]:
    return [r for r in point["records"] if not r.get("refused_by_generator")]


def row_at(point: dict, pad_um: float) -> dict:
    matches = [r for r in point["records"] if r["ring_padding_acc_um"] == pad_um]
    assert len(matches) == 1, (point["cell"], pad_um, len(matches))
    return matches[0]


class SweepRecordTests(unittest.TestCase):
    def test_record_sweeps_every_split_point_on_the_whole_nanometre_grid(self):
        record = load_record()
        self.assertEqual(record["schema"], "gf180-antifuse.c3-ring-padding-sweep/1")
        self.assertEqual(sorted(record["points"]), sorted(pts.POINTS))
        env = record["environment"]
        self.assertEqual(env["grid"], {"min_um": 0.0, "max_um": 1.40, "step_um": 0.01})
        self.assertEqual(env["ruling_rules"], list(RULING_RULES))
        self.assertEqual(sorted(env["die_level_rules"]), sorted(DIE_LEVEL_RULES))
        self.assertEqual(env["replaced_ring_pad_acc_um"], 1.29)
        for name, point in record["points"].items():
            with self.subTest(point=name):
                cell, w_cap, w_acc = pts.POINTS[name]
                self.assertEqual((point["cell"], point["w_cap_um"], point["w_acc_um"]),
                                 (cell, w_cap, w_acc))
                self.assertEqual(point["tested"], len(GRID))
                self.assertEqual([r["ring_padding_acc_um"] for r in point["records"]], GRID)
                self.assertEqual(point["tested"],
                                 point["generated"] + len(point["refused_by_generator_um"]))
                self.assertEqual(point["refused_by_generator_um"],
                                 [r["ring_padding_acc_um"] for r in point["records"]
                                  if r.get("refused_by_generator")])

    def test_record_was_measured_on_the_pinned_release(self):
        env = load_record()["environment"]
        self.assertEqual(env["klt_version"], "0.10.0")
        self.assertEqual(env["klayout_version"], "0.30.13")
        self.assertEqual(env["klayout_binary_version"], "0.30.13")
        self.assertEqual(env["dbu_um"], 0.001)
        self.assertEqual(env["pdk"], "gf180mcuA")
        self.assertEqual(env["deck_var"], "decks=all,-mslot")
        native = json.loads((ROOT / "layout" / "cell_candidate1" / "drc_native_report.json")
                            .read_text())["provenance"]["deck"]
        self.assertEqual(env["deck_content_hash"], native["content_hash"])
        self.assertEqual(env["deck_options"], native["options"])

    def test_every_drawn_padding_is_clean_on_the_ruling_rules_and_matches_lvs(self):
        for name, point in load_record()["points"].items():
            rows = drawn(point)
            self.assertEqual(len(rows), point["generated"])
            for r in rows:
                with self.subTest(point=name, pad=r["ring_padding_acc_um"]):
                    self.assertEqual(set(r["ruling_rules"]), set(RULING_RULES))
                    self.assertEqual(sum(r["ruling_rules"].values()), 0)
                    self.assertEqual(r["lvs_status"], "match")
                    self.assertEqual(r["lvs_error_count"], 0)
                    self.assertEqual(r["cell_level_rules"],
                                     sorted(set(r["native_rule_counts"]) - DIE_LEVEL_RULES))

    def test_sub_default_paddings_add_cell_level_findings_or_are_refused(self):
        record = load_record()
        for name, point in record["points"].items():
            with self.subTest(point=name):
                self.assertEqual(point["smallest_clean_um"], SMALLEST_CLEAN[name])
                self.assertTrue(point["refused_by_generator_um"])
                self.assertIn("does not fit", point["refusal_reason"])
                self.assertLess(max(point["refused_by_generator_um"]),
                                point["smallest_clean_um"])
                dirty = [r["ring_padding_acc_um"] for r in drawn(point)
                         if r["cell_level_rules"] and r["ring_padding_acc_um"] < 0.5]
                self.assertLess(max(dirty, default=0.0), 0.5)
                self.assertTrue(dirty or point["smallest_clean_um"] < 0.5)
                self.assertEqual(point["clean_um"][0], point["smallest_clean_um"])
                self.assertEqual(point["clean_um"], sorted(point["clean_um"]))
                for r in drawn(point):
                    self.assertEqual(r["qualifies"], not r["cell_level_rules"])

    def test_cell_level_findings_match_the_measured_windows(self):
        for name, point in load_record()["points"].items():
            rows = drawn(point)
            with self.subTest(point=name):
                for r in rows:
                    self.assertEqual(set(r["cell_level_rules"]),
                                     expected_cell_level(name, r["ring_padding_acc_um"]),
                                     (name, r["ring_padding_acc_um"]))
                self.assertEqual(windows([r["ring_padding_acc_um"] for r in rows
                                          if not r["cell_level_rules"]]),
                                 CLEAN_WINDOWS[name])

    def test_default_and_previous_paddings_are_clean_at_every_point(self):
        record = load_record()
        env = record["environment"]
        self.assertEqual(env["generator_default_ring_pad_um"], DEFAULT_PAD)
        self.assertEqual(pts.RING_PAD_ACC, DEFAULT_PAD)
        for name, point in record["points"].items():
            for pad in (env["replaced_ring_pad_acc_um"], DEFAULT_PAD):
                with self.subTest(point=name, pad=pad):
                    self.assertIn(pad, point["clean_um"])
                    self.assertTrue(row_at(point, pad)["qualifies"])

    def test_previous_and_current_streams_match_their_measured_rows(self):
        recorded = {r["stream"]: r["new_sha256"]
                    for r in json.loads((ROOT / "spec" / "klt-0.10.0-mv-marker-xor.json").read_text())}
        record = load_record()
        previous = record["environment"]["replaced_ring_pad_acc_um"]
        for name, point in record["points"].items():
            with self.subTest(point=name):
                stream = f"{point['cell']}/{point['cell']}.gds"
                self.assertEqual(row_at(point, previous)["gds_sha256"], recorded[stream])
                current = hashlib.sha256((ROOT / "layout" / stream).read_bytes()).hexdigest()
                self.assertEqual(row_at(point, pts.RING_PAD_ACC)["gds_sha256"], current)


class QualifyingRuleTests(unittest.TestCase):
    def row(self, **override):
        base = {"clean_on_ruling_rules": True, "cell_level_rules": [],
                "lvs_status": "match", "lvs_error_count": 0, "lvs_like_committed": True}
        return dict(base, **override)

    def test_clean_on_four_rules_with_a_like_committed_match_qualifies(self):
        self.assertTrue(sweep.qualifying(self.row()))

    def test_a_ruling_rule_finding_disqualifies(self):
        self.assertFalse(sweep.qualifying(self.row(clean_on_ruling_rules=False)))

    def test_any_cell_level_finding_disqualifies(self):
        self.assertFalse(sweep.qualifying(self.row(cell_level_rules=["M1.1"])))
        self.assertEqual(sweep.cell_level_rules({"M1.1": 1, "M2.4": 1, "PL.8": 1}), ["M1.1"])
        self.assertEqual(sweep.cell_level_rules(dict.fromkeys(DIE_LEVEL_RULES, 1)), [])

    def test_lvs_mismatch_or_error_or_other_categories_disqualify(self):
        for override in ({"lvs_status": "mismatch"}, {"lvs_error_count": 1},
                         {"lvs_like_committed": False}, {"lvs_status": None},
                         {"lvs_error_count": None}):
            with self.subTest(override=override):
                self.assertFalse(sweep.qualifying(self.row(**override)))


if __name__ == "__main__":
    unittest.main()
