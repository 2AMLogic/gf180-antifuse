"""Bind the addressed array's native DRC replays to their raw databases, logs and archives."""

from collections import Counter
from hashlib import sha256
import gzip
import json
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
import unittest
import xml.etree.ElementTree as ET


ARRAY = Path(__file__).resolve().parents[1] / "layout/array_32x32"
REPLAY = ARRAY / "replays/linux"
SPLIT = ARRAY / "replays/platform-split"
DISPUTED = ("MDN.10c", "MDN.5c", "MDP.4b")
DENSITY = ("DCF.1b", "PL.8", "M1.4", "M2.4", "M3.4", "M4.4", "M5.4", "MT.3")
COMMON = ["CO.4", "DF.13_MV", "DF.6_MV", "MDN.17", "PL.4_MV"]
TARGETS = {
    "unfilled": ("drc_native_report.json.gz", 266, 771, {"MDN.10c": -6, "MDN.5c": -5, "MDP.4b": -3}),
    "density": ("density/native-drc.json.gz", 258, 763, {"MDN.10c": -6, "MDN.5c": -5, "MDP.4b": -3}),
    "guard-spacing": ("guard-spacing/native-drc.json.gz", 251, 763, {"MDN.10c": -6, "MDN.5c": -1}),
}
MDN10C = {"cell_candidate2": 1, "cell_candidate2_A2x_G2x": 1, "cell_candidate2_A2x_Gmin": 1,
          "cell_candidate2_Amin_G2x": 1, "ldn20": 1, "ldn25": 1}
SURVIVOR = "cell_candidate2_A2x_Gmin"
COORD = re.compile(r"(-?\d+(?:\.\d+)?)\s*,\s*(-?\d+(?:\.\d+)?)")


def load(path):
    with gzip.open(path, "rt") as stream:
        return json.load(stream)


def markers(report, rules=None):
    return Counter((v["rule"], v["cell"], v["bbox"]["left"], v["bbox"]["bottom"], v["bbox"]["right"],
                    v["bbox"]["top"]) for v in report["violations"]
                   if rules is None or v["rule"] in rules)


def by_cell(report, rule):
    return dict(Counter(v["cell"] for v in report["violations"] if v["rule"] == rule))


def rdb_markers(path):
    with gzip.open(path, "rb") as stream:
        root = ET.parse(stream).getroot()
    found = Counter()
    for item in root.find("items").findall("item"):
        points = [(float(x), float(y)) for value in item.findall("values/value")
                  for x, y in COORD.findall(value.text or "")]
        xs, ys = [round(x / 0.001) for x, _ in points], [round(y / 0.001) for _, y in points]
        rule = item.findtext("category").strip("'")
        found[(rule, item.findtext("cell"), min(xs), min(ys), max(xs), max(ys))] += 1
    return found, root


class ArrayNativeReplayTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.archive, cls.report, cls.evidence = {}, {}, {}
        for name, (path, *_) in TARGETS.items():
            cls.archive[name] = load(ARRAY / path)
            cls.report[name] = load(REPLAY / name / "klt.json.gz")
            cls.evidence[name] = json.loads((REPLAY / name / "evidence.json").read_text())
        cls.package = (REPLAY / "package.txt").read_text()

    def test_raw_database_matches_the_json_report(self):
        for name in TARGETS:
            with self.subTest(target=name):
                report = self.report[name]
                raw, root = rdb_markers(REPLAY / name / "native.lyrdb.gz")
                self.assertEqual(raw, markers(report))
                self.assertEqual(sum(raw.values()), report["violation_count"])
                self.assertEqual(len(root.find("categories").findall("category")),
                                 len(report["coverage_assertion"]["observed_names"]))
                self.assertTrue(self.evidence[name]["replay"]["raw_report_matches_json"])

    def test_replay_shares_the_archive_input_deck_and_coverage(self):
        for name, (path, total, categories, _) in TARGETS.items():
            with self.subTest(target=name):
                archive, report, evidence = self.archive[name], self.report[name], self.evidence[name]
                archived_hash = archive["provenance"]["input"]["content_hash"]
                self.assertEqual(archived_hash, "sha256:" + evidence["archive"]["input_sha256"])
                self.assertEqual(archived_hash, report["provenance"]["input"]["content_hash"])
                self.assertEqual(archived_hash, "sha256:" + evidence["replay"]["input_sha256"])
                for run in (archive, report):
                    self.assertTrue(run["coverage_assertion"]["satisfied"])
                    self.assertEqual(len(run["coverage_assertion"]["observed_names"]), categories)
                    self.assertEqual(run["provenance"]["deck"]["options"],
                                     {"variant": "D", "decks": "all", "threads": "1"})
                    self.assertEqual(run["provenance"]["klt_version"], "0.9.2")
                self.assertEqual(archive["coverage_assertion"]["expected_names"],
                                 report["coverage_assertion"]["expected_names"])
                for key in ("content_hash",):
                    self.assertEqual(archive["provenance"]["deck"][key], report["provenance"]["deck"][key])
                for key in ("file_count", "content_hash"):
                    self.assertEqual(archive["provenance"]["deck"]["tree"][key],
                                     report["provenance"]["deck"]["tree"][key])
                self.assertEqual(archive["rule_counts"], evidence["archive"]["rule_counts"])
                self.assertEqual(report["rule_counts"], evidence["replay"]["rule_counts"])
                self.assertEqual(archive["violation_count"], total)
                self.assertEqual(archive["violation_count"], evidence["archive"]["total"])
                self.assertEqual(report["violation_count"], evidence["replay"]["total"])
                self.assertEqual(report["engine"], "klayout")

    def test_disputed_rules_vanish_and_common_rules_are_identical(self):
        for name, (path, total, _, delta) in TARGETS.items():
            with self.subTest(target=name):
                archive, report, comparison = self.archive[name], self.report[name], self.evidence[name]["comparison"]
                self.assertTrue(comparison["layout_reproduces"])
                self.assertEqual(comparison["rule_delta_replay_minus_archive"], delta)
                self.assertFalse(comparison["counts_reproduce"])
                self.assertFalse(comparison["disputed_markers_reproduce"])
                self.assertEqual(markers(report, DISPUTED), Counter())
                common = sorted(set(archive["rule_counts"]) - set(DISPUTED))
                self.assertEqual(comparison["unchanged_rules"], common)
                self.assertEqual(common, sorted(COMMON + list(DENSITY) if name == "unfilled" else COMMON))
                self.assertEqual(comparison["common_markers"], total + sum(delta.values()))
                self.assertTrue(comparison["common_markers_identical"])
                self.assertEqual(markers(archive, common), markers(report, common))
                self.assertEqual(list(report["rule_counts"]), common)
                self.assertEqual(self.evidence[name]["replay"]["disputed_by_cell"], {rule: {} for rule in DISPUTED})

    def test_disputed_rules_are_compared_by_cell(self):
        expected = {
            "unfilled": {"MDN.10c": MDN10C, "MDN.5c": {SURVIVOR: 1, "ldn20": 1, "ls_hv10": 3},
                         "MDP.4b": {"ls_hv10": 3}},
            "density": {"MDN.10c": MDN10C, "MDN.5c": {SURVIVOR: 1, "ldn20": 1, "ls_hv10": 3},
                        "MDP.4b": {"ls_hv10": 3}},
            "guard-spacing": {"MDN.10c": MDN10C, "MDN.5c": {SURVIVOR: 1}, "MDP.4b": {}},
        }
        for name in TARGETS:
            self.assertEqual(self.evidence[name]["archive"]["disputed_by_cell"], expected[name])
            for rule in DISPUTED:
                self.assertEqual(by_cell(self.archive[name], rule), expected[name][rule])
                self.assertEqual(by_cell(self.report[name], rule), {})
        for name in ("unfilled", "density", "guard-spacing"):
            self.assertEqual(by_cell(self.archive[name], "MDN.5c").get(SURVIVOR), 1)
            self.assertEqual(by_cell(self.archive[name], "MDN.10c").get(SURVIVOR), 1)

    def test_unfilled_replay_stays_separate_from_the_filled_anchors(self):
        unfilled = self.evidence["unfilled"]["replay"]
        self.assertEqual(unfilled["total"], 252)
        self.assertEqual(unfilled["category_count"], 771)
        for rule in DENSITY:
            self.assertEqual(unfilled["rule_counts"][rule], 1)
        self.assertEqual(self.evidence["density"]["replay"]["total"], 244)
        self.assertEqual(self.evidence["guard-spacing"]["replay"]["total"], 244)
        for name in ("density", "guard-spacing"):
            self.assertTrue(set(DENSITY).isdisjoint(self.report[name]["rule_counts"]))
            self.assertTrue(set(DENSITY).isdisjoint(self.report[name]["coverage_assertion"]["expected_names"]))
            self.assertEqual(self.report[name]["coverage_assertion"]["expected_names"],
                             self.archive[name]["coverage_assertion"]["expected_names"])
            linked = json.loads((ARRAY / name / "evidence.json").read_text())["native_drc_replay"]["record"]
            self.assertEqual(linked, f"../replays/linux/{name}/evidence.json")

    def test_executable_is_recorded_beside_each_report(self):
        for name in TARGETS:
            with self.subTest(target=name):
                report, evidence = self.report[name], self.evidence[name]
                binary = evidence["klayout_binary"]
                self.assertEqual(binary["path"], report["environment"]["klayout_binary"])
                self.assertTrue(Path(binary["path"]).is_absolute())
                self.assertRegex(binary["version"], r"^KLayout \d+\.\d+\.\d+")
                self.assertTrue(binary["passed_to_klt"])
                self.assertEqual(binary["wheel_version"], report["provenance"]["klayout_version"])
                self.assertEqual(evidence["provenance"]["klayout_version"], binary["wheel_version"])
                self.assertNotEqual(binary["version"].removeprefix("KLayout "), binary["wheel_version"])
                self.assertIn(f"{binary['sha256']}  {binary['path']}\n", self.package)
                self.assertIn("\n" + binary["version"] + "\n", self.package)
                self.assertEqual(binary, self.evidence["unfilled"]["klayout_binary"])

    def test_logs_record_the_disputed_rules_running_to_completion(self):
        for name in TARGETS:
            with self.subTest(target=name):
                replay = self.evidence[name]["replay"]
                with gzip.open(REPLAY / name / "native.log.gz", "rt") as stream:
                    log = stream.read()
                self.assertEqual(replay["deck_exit_status"], 0)
                self.assertEqual(replay["klt_exit_status"], 3)
                for rule in DISPUTED:
                    self.assertIn(f"Executing rule {rule}", log)
                self.assertIn("Starting running GF180MCU Klayout DRC runset on array_32x32.gds", log)
                self.assertIn("DRC Total Run time", log)
                self.assertNotRegex(log, r"(?m)^ERROR")
                self.assertEqual(sha256((REPLAY / name / replay["report"]).read_bytes()).hexdigest(),
                                 replay["report_sha256"])
                self.assertEqual(sha256((REPLAY / name / replay["raw_report"]).read_bytes()).hexdigest(),
                                 replay["raw_report_sha256"])
                self.assertEqual(sha256((REPLAY / name / replay["log"]).read_bytes()).hexdigest(),
                                 replay["log_sha256"])

    def test_package_fingerprint_pins_the_deck_and_rule_decks(self):
        for name in TARGETS:
            evidence = self.evidence[name]
            self.assertEqual(evidence["package"], "../package.txt")
            self.assertEqual(evidence["rule_decks"], self.evidence["unfilled"]["rule_decks"])
        decks = self.evidence["unfilled"]["rule_decks"]
        self.assertEqual(sorted(decks["files"]), ["ldnmos.rb", "ldpmos.rb"])
        self.assertEqual(decks["files"]["ldnmos.rb"],
                         "f026a12c91807f846a0ad0da2966c2f7a4da8c1188fd58f5136aaf884ad19ca4")
        for deck, digest in decks["files"].items():
            self.assertIn(f"{digest}  gf180mcuD/libs.tech/klayout/tech/drc/rule_decks/{deck}\n", self.package)
        self.assertEqual(self.package.count("  gf180mcuD/libs.tech/klayout/tech/drc/rule_decks/"), decks["file_count"])
        self.assertIn("open_pdks f6eeac7dad085ffcc829ccfd721f7b4ce39edcf7\n", self.package)
        self.assertIn(f"Ruby {self.evidence['unfilled']['replay']['ruby_version']} (deck log)\n", self.package)
        self.assertIn("e7c7d2597890cfcb4cf0e5312f5652051a119fb3e1cc1772a6e5c04594bc65d8", self.package)
        self.assertNotIn("/home/", self.package + json.dumps(self.evidence))
        self.assertNotIn("/Users/", self.package + json.dumps(self.evidence))

    def test_archive_evidence_links_the_replay_as_the_current_reference(self):
        for name, key, archived in (("density", "delivered_gds_sha256", "after_markers"),
                                    ("guard-spacing", "filled_sha256", "after")):
            with self.subTest(target=name):
                evidence = json.loads((ARRAY / name / "evidence.json").read_text())
                replay = evidence["native_drc_replay"]
                record = ARRAY / name / replay["record"]
                self.assertTrue(record.is_file())
                recorded = json.loads(record.read_text())
                self.assertEqual(recorded["target"], name)
                self.assertEqual(recorded["replay"]["input_sha256"], evidence[key])
                self.assertEqual(replay["input_sha256"], evidence[key])
                self.assertEqual(replay["total"], recorded["replay"]["total"])
                self.assertEqual(replay["rule_counts"], recorded["replay"]["rule_counts"])
                self.assertEqual((ARRAY / name / replay["report"]).resolve(),
                                 (record.parent / recorded["replay"]["report"]).resolve())
                self.assertEqual(replay["klayout_binary"], recorded["klayout_binary"])
                self.assertEqual(replay["archive_total"], evidence["native_drc"][archived])
                self.assertEqual(replay["archive_total"], recorded["archive"]["total"])
                self.assertEqual(replay["status"], "linux_capture")
                self.assertEqual(replay["retained_capture_count"], 1)
                self.assertTrue((ARRAY / name / replay["macos_captures"]).is_file())

    def test_full_macos_repeats_match_archive_or_lose_three_identical_shifter_markers(self):
        folder = ARRAY / "replays/macos-arm64"
        evidence = json.loads((folder / "evidence.json").read_text())
        observed = {"density": [], "guard-spacing": []}
        missing_sets = []
        for run in evidence["captures"]:
            target = run["target"]
            archive = self.archive[target]
            report = load(folder / run["report"])
            with self.subTest(target=target, report=run["report"]):
                self.assertEqual(report["provenance"]["input"]["content_hash"], run["input_sha256"])
                self.assertEqual(run["input_sha256"], archive["provenance"]["input"]["content_hash"])
                self.assertEqual(report["coverage_assertion"]["observed_names"],
                                 archive["coverage_assertion"]["observed_names"])
                self.assertEqual(report["violation_count"], run["total"])
                observed[target].append(report["violation_count"])
                captured, original = markers(report), markers(archive)
                self.assertEqual(sum(captured.values()), run["total"])
                self.assertEqual(captured - original, {})
                self.assertEqual(run["extra_vs_archive"], 0)
                missing = original - captured
                self.assertEqual(sum(missing.values()), run["missing_vs_archive"])
                if run["total"] == 255:
                    self.assertEqual(sum(missing.values()), 3)
                    self.assertEqual({m[:2] for m in missing}, {("MDP.4b", "ls_hv10")})
                    missing_sets.append(missing)
                else:
                    self.assertEqual(missing, {})
        self.assertEqual(observed, {"density": [255, 255, 258], "guard-spacing": [251]})
        self.assertEqual(missing_sets[0], missing_sets[1])


PAIR = "guard-pair"
SINGLETONS = ("left", "right")
TRANSFORMS = ("mirrored", "translated", "reverse")
CONTROLS = SINGLETONS + TRANSFORMS
CASES = (PAIR,) + CONTROLS
PLATFORMS = ("linux", "macos-arm64")
KLAYOUT = shutil.which("klayout")
UPSTREAM = re.compile(r"https://github\.com/2AMLogic/klayout-tools/issues/\d+")


def digest(path):
    return sha256(Path(path).read_bytes()).hexdigest()


def nm(values):
    return tuple(round(v, 3) for v in values)


def edge(edge):
    return tuple(sorted((nm(edge[:2]), nm(edge[2:]))))


def uncovered_edges(well):
    """The central 99% of a well's west, north and south edges, as `edges.centers(0, 0.99)` keeps them."""
    left, bottom, right, top = well
    cut_y, cut_x = round(0.005 * (top - bottom), 3), round(0.005 * (right - left), 3)
    return {edge([left, bottom + cut_y, left, top - cut_y]), edge([left + cut_x, top, right - cut_x, top]),
            edge([right - cut_x, bottom, left + cut_x, bottom])}


class PlatformSplitReproducerTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.evidence = json.loads((SPLIT / "evidence.json").read_text())
        cls.runs = json.loads((SPLIT / cls.evidence["runs"]["file"]).read_text())

    def case(self, name, platform):
        return self.evidence["results"][name][platform]

    def test_inputs_match_the_recorded_bytes(self):
        inputs = self.evidence["inputs"]
        self.assertEqual(sorted(inputs), sorted(CASES))
        self.assertEqual(len({v["sha256"] for v in inputs.values()}), len(CASES))
        for name, record in inputs.items():
            with self.subTest(case=name):
                path = SPLIT / record["file"]
                self.assertEqual(digest(path), record["sha256"])
                self.assertEqual(path.stat().st_size, record["bytes"])
                self.assertEqual((record["top_cell"], record["dbu_um"], record["layers"]),
                                 ("guard_pair", 0.001, ["1/0", "2/0"]))
                if name == PAIR:
                    self.assertEqual(record["relation"], "pair")
                self.assertEqual(len(record["wells_um"]), len(record["ring_outer_um"]))
                self.assertEqual(len(record["wells_um"]), 1 if name in SINGLETONS else 2)
        self.assertEqual(inputs[PAIR]["bytes"], 464)

    def test_every_well_sits_2_5_um_inside_its_ring(self):
        for name, record in self.evidence["inputs"].items():
            for well, outer, inner in zip(record["wells_um"], record["ring_outer_um"], record["ring_inner_um"]):
                with self.subTest(case=name, well=well):
                    self.assertEqual(nm((well[0] - inner[0], well[1] - inner[1], inner[2] - well[2], inner[3] - well[3])),
                                     (2.5, 2.5, 2.5, 2.5))
                    self.assertEqual(nm((inner[0] - outer[0], inner[1] - outer[1], outer[2] - inner[2], outer[3] - inner[3])),
                                     (0.36, 0.36, 0.36, 0.36))

    def test_controls_derive_from_the_pair_by_the_recorded_transform(self):
        pair = self.evidence["inputs"][PAIR]
        for name in CONTROLS:
            with self.subTest(control=name):
                control, change = self.evidence["inputs"][name], self.evidence["inputs"][name]["change"]
                if change["op"] == "keep":
                    indexes, shift, flip = change["indexes"], (0, 0), False
                else:
                    self.assertIn(change["op"], ("translate", "mirror-x", "reverse-insertion-order"))
                    indexes = [1, 0] if change["op"] == "reverse-insertion-order" else [0, 1]
                    shift = (change.get("dx_um", 0), change.get("dy_um", 0))
                    flip = change["op"] == "mirror-x"

                def moved(box):
                    left, bottom, right, top = box
                    left, right = (-right, -left) if flip else (left, right)
                    return nm((left + shift[0], bottom + shift[1], right + shift[0], top + shift[1]))
                for key in ("wells_um", "ring_outer_um", "ring_inner_um"):
                    self.assertEqual([nm(box) for box in control[key]], [moved(pair[key][i]) for i in indexes])

    def test_reduced_expression_is_self_contained_and_single_threaded(self):
        deck = self.evidence["expression"]
        path = SPLIT / deck["file"]
        self.assertEqual(digest(path), deck["sha256"])
        text = path.read_text()
        self.assertEqual(re.findall(r"^\s*require\s+'([^']+)'", text, re.M), ["json"])
        for statement in ("threads(1)", "flat", "source($input, 'guard_pair')", "well = input(1, 0)", "guard = input(2, 0)",
                          "well.edges.centers(0, 0.99)", "separation(guard, euclidian) <= 15.um",
                          "mid.not_interacting(exc).and(guard.holes)", ".polygons(0.001.um)"):
            self.assertIn(statement, text)
        self.assertFalse(deck["needs_pdk"])
        for pdk_hook in ("deck_dir", "$PDK", "#{", "rule_decks"):
            self.assertNotIn(pdk_hook, text)

    def test_runs_file_is_bound_and_complete(self):
        runs = self.evidence["runs"]
        self.assertEqual(digest(SPLIT / runs["file"]), runs["sha256"])
        self.assertEqual(sorted(self.runs), sorted(CASES))
        self.assertEqual(sorted(runs["count"]), sorted(CASES))
        for name in CASES:
            self.assertEqual(sorted(self.runs[name]), sorted(PLATFORMS))
            for platform in PLATFORMS:
                with self.subTest(case=name, platform=platform):
                    self.assertEqual(len(self.runs[name][platform]), runs["count"][name][platform])
        self.assertEqual(runs["count"][PAIR], {"linux": 8, "macos-arm64": 24})
        for name in CONTROLS:
            self.assertEqual(runs["count"][name], {"linux": 8, "macos-arm64": 8})

    def test_recorded_results_are_recounted_from_the_runs(self):
        for name in CASES:
            for platform in PLATFORMS:
                with self.subTest(case=name, platform=platform):
                    observed, recorded = self.runs[name][platform], self.case(name, platform)
                    self.assertEqual({int(k): v for k, v in recorded["markers_per_run"].items()},
                                     Counter(len(r["markers"]) for r in observed))
                    self.assertEqual(sum(recorded["markers_per_run"].values()), len(observed))
                    self.assertEqual({json.dumps(r["markers"], sort_keys=True) for r in observed},
                                     {json.dumps(recorded["markers"], sort_keys=True)})
                    self.assertEqual({json.dumps(r["exclusion_bounds"], sort_keys=True) for r in observed},
                                     {json.dumps(recorded["exclusion_bounds"], sort_keys=True)})

    def test_pair_splits_the_two_builds_on_identical_input(self):
        linux, macos = self.case(PAIR, "linux"), self.case(PAIR, "macos-arm64")
        self.assertEqual(linux["markers_per_run"], {"0": 8})
        self.assertEqual(macos["markers_per_run"], {"3": 24})
        self.assertEqual(linux["markers"], [])
        self.assertEqual(len(macos["markers"]), 3)
        west, east = linux["exclusion_bounds"], macos["exclusion_bounds"]
        self.assertEqual(west[0], east[0])
        self.assertEqual(west[1][1:], east[1][1:])
        wells, inner = self.evidence["inputs"][PAIR]["wells_um"], self.evidence["inputs"][PAIR]["ring_inner_um"]
        clearance = round(wells[1][0] - inner[1][0], 3)
        self.assertEqual(clearance, 2.5)
        def opened(box):
            return nm((box[0] - 0.001, box[1] - 0.001, box[2] + 0.001, box[3] + 0.001))
        self.assertEqual(nm(west[0]), opened(inner[0]))
        self.assertEqual(nm(west[1]), opened(inner[1]))
        self.assertEqual(nm(east[1]), nm((inner[1][2] + 0.001 - clearance - 0.002, *east[1][1:])))

    def test_build_markers_are_the_uncovered_edges_of_the_east_well(self):
        inputs = self.evidence["inputs"]
        for name in CASES:
            for platform in PLATFORMS:
                with self.subTest(case=name, platform=platform):
                    recorded = self.case(name, platform)
                    expected = set()
                    if len(inputs[name]["wells_um"]) == 2 and platform == "macos-arm64":
                        expected = uncovered_edges(max(inputs[name]["wells_um"]))
                    self.assertEqual({edge(e) for e in recorded["markers"]}, expected)
        self.assertEqual(self.case(PAIR, "macos-arm64")["markers_per_run"], {"3": 24})
        self.assertEqual(self.case("mirrored", "macos-arm64")["markers_per_run"], {"3": 8})
        self.assertEqual(self.case("translated", "macos-arm64")["markers_per_run"], {"3": 8})
        self.assertEqual(self.case("reverse", "macos-arm64")["markers_per_run"], {"3": 8})
        for name in SINGLETONS:
            self.assertEqual(self.case(name, "linux")["markers_per_run"], {"0": 8})
            self.assertEqual(self.case(name, "macos-arm64")["markers_per_run"], {"0": 8})

    def test_transform_invariants_hold_on_both_builds(self):
        pair = {edge(e) for e in self.case(PAIR, "macos-arm64")["markers"]}
        change = self.evidence["inputs"]["translated"]["change"]
        dx, dy = change["dx_um"], change["dy_um"]
        self.assertEqual({edge([p[0] + dx, p[1] + dy, q[0] + dx, q[1] + dy]) for p, q in pair},
                         {edge(e) for e in self.case("translated", "macos-arm64")["markers"]})
        self.assertEqual(self.case("reverse", "macos-arm64")["markers"], self.case(PAIR, "macos-arm64")["markers"])
        self.assertEqual(self.case("reverse", "linux")["exclusion_bounds"], self.case(PAIR, "linux")["exclusion_bounds"])
        self.assertEqual(self.case("reverse", "macos-arm64")["exclusion_bounds"],
                         self.case(PAIR, "macos-arm64")["exclusion_bounds"])
        for name in (PAIR, "mirrored", "translated", "reverse"):
            strip = self.case(name, "macos-arm64")["exclusion_bounds"][-1]
            self.assertEqual(round(strip[2] - strip[0], 3), 2.502, f"{name} east strip width")
        for name, index in (("left", 0), ("right", 1)):
            for platform in PLATFORMS:
                with self.subTest(singleton=name, platform=platform):
                    self.assertEqual(nm(self.case(name, platform)["exclusion_bounds"][0]),
                                     nm(self.case(PAIR, "linux")["exclusion_bounds"][index]))

    def test_executables_are_the_full_array_replay_executables(self):
        executables = self.evidence["executables"]
        linux = json.loads((REPLAY / "density/evidence.json").read_text())["klayout_binary"]
        macos = json.loads((ARRAY / "replays/macos-arm64/evidence.json").read_text())
        self.assertEqual(executables["linux"]["sha256"], linux["sha256"])
        self.assertEqual(executables["linux"]["version"], linux["version"])
        self.assertEqual(executables["macos-arm64"]["sha256"], macos["executable_sha256"])
        self.assertEqual(executables["macos-arm64"]["version"], macos["version"])
        for platform in PLATFORMS:
            self.assertRegex(executables[platform]["sha256"], r"^[0-9a-f]{64}$")
            self.assertRegex(executables[platform]["version"], r"^KLayout \d+\.\d+\.\d+$")
            self.assertEqual(executables[platform]["threads"], 1)
        self.assertNotEqual(executables["linux"]["sha256"], executables["macos-arm64"]["sha256"])
        package = executables["linux"]["package"]
        self.assertEqual(package["native_libraries"]["pkg/usr/bin/klayout"], executables["linux"]["sha256"])
        self.assertEqual(sorted(package["native_libraries"]), [
            "pkg/usr/bin/klayout", "pkg/usr/lib/klayout/libklayout_db.so.0.30.12",
            "pkg/usr/lib/klayout/libklayout_drc.so.0.30.12", "pkg/usr/lib/klayout/libklayout_rdb.so.0.30.12"])
        self.assertEqual(package["fingerprint"], "".join(f"{v}  {k}\n" for k, v in package["native_libraries"].items()))
        self.assertEqual(package["deb_fingerprint"], f"{package['sha256']}  klayout.deb\n")
        self.assertIn("klayout 0.30.12-1", package["name"])
        self.assertEqual(package["image"], "sha256:" + package["container_image_sha256"])

    def test_artifacts_and_upstream_issue_are_recorded(self):
        artifacts = self.evidence["artifacts"]
        self.assertEqual(sorted(artifacts), ["linux-macos", "macos-reduction"])
        for name, artifact in artifacts.items():
            with self.subTest(artifact=name):
                self.assertRegex(artifact["sha256"], r"^[0-9a-f]{64}$")
                self.assertRegex(artifact["filename"], r"\.tar\.gz$")
                self.assertIn(f"{artifact['sha256']} --repo 2AMLogic/gf180-antifuse -o {artifact['filename']}",
                              artifact["retrieve"])
                self.assertGreater(artifact["bytes"], 0)
        self.assertNotEqual(artifacts["linux-macos"]["sha256"], artifacts["macos-reduction"]["sha256"])
        self.assertRegex(self.evidence["upstream_issue"], UPSTREAM)
        for banned in ("antifuse", "gf180-antifuse", "shifter", "ls_hv10", "DNWELL", "array"):
            self.assertNotIn(banned, self.evidence["upstream_title"].lower())

    def test_readme_states_the_reference_per_claim(self):
        readme = (ARRAY / "README.md").read_text()
        split = (SPLIT / "README.md").read_text()
        for text in (readme, split):
            self.assertRegex(text, UPSTREAM)
        self.assertIn("replays/platform-split/", readme)
        self.assertIn(self.evidence["upstream_issue"], split)
        for claim in ("244", "open for signoff", "not a spacing effect", "portable"):
            self.assertIn(claim, readme)
        self.assertIn(self.evidence["live_replay"]["host_class"], split)

    @unittest.skipIf(KLAYOUT is None, "klayout binary not on PATH; live pair replay cannot run")
    def test_live_pair_replay_matches_the_recorded_build(self):
        recorded = {v["sha256"]: (p, v) for p, v in self.evidence["executables"].items()}
        found = digest(KLAYOUT)
        if found not in recorded:
            self.skipTest(f"klayout {found[:12]} is not a recorded build; nothing to assert against")
        platform, build = recorded[found]
        version = subprocess.run([KLAYOUT, "-v"], capture_output=True, text=True, check=True).stdout.strip()
        self.assertEqual(version, build["version"])
        out = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, out)
        for name in CASES:
            with self.subTest(case=name):
                subprocess.run([KLAYOUT, "-b", "-r", str(SPLIT / self.evidence["expression"]["file"]), "-rd",
                                f"input={SPLIT / self.evidence['inputs'][name]['file']}", "-rd", f"json={out / name}.json"],
                               check=True, capture_output=True)
                result = json.loads((out / f"{name}.json").read_text())
                self.assertEqual(sorted(map(nm, result["markers"])), sorted(map(nm, self.case(name, platform)["markers"])))
                self.assertEqual(sorted(map(nm, result["exclusion_bounds"])),
                                 sorted(map(nm, self.case(name, platform)["exclusion_bounds"])))


if __name__ == "__main__":
    unittest.main()
