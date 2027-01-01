"""The compact-macro cell array and its records (unittest; also runs under pytest).

Issue #929: the 64 x 176 array of the bias record's cell
(``layout/compact_macro_array/``), netlisted from ``design/compact_macro/``,
drawn by ``generate.py``, and checked on the stock ``open_pdks`` decks. These
tests pin the committed records and re-derive what they claim from the
stream itself:

- ``drc/drc.json``: no marker on geometry this repository draws; every
  PCell-class marker lies inside the access device's cell; the die-level
  markers are the deck's density rules; the input digest is the committed
  GDS.
- ``lvs/result.json``: the native deck's verdict is Match on every pair, the
  layout extracted 11,264 capacitors and 11,264 access devices, the reference
  CDL is what the committed schematic netlists translate to, and the digests
  are the committed ones. Its circuit pairs are what the runner's reader,
  ``native_deck.read_circuit_pairs`` (issue #1018), reads from the committed
  cross-reference database.
- the stream: 512 words of 22 cells; every word's plate net is one Metal1
  island that carries that word's p-well tap, its deep n-well tap and its 22
  capacitor diffusions, touches no other word's plate and does not touch the
  substrate ring; the access device's drain contact sits over the PCell's
  centre stripe and the source contacts over the two outer stripes (drain at
  CN, sources at BL); the drawn outline and the pitch arithmetic.

Offline: the record tests need only the standard library. The stream tests
and the cross-reference replay need the ``klayout`` wheel and skip without
it, so run them under ``uv run --no-project --with klayout==0.30.13 python -m
unittest tests/test_compact_macro_array.py``. Stdlib unittest; also runs under
pytest.
"""
from collections import Counter
import contextlib
import gzip
import hashlib
import importlib.util
import io
import json
import tempfile
import unittest
from unittest import mock
import xml.etree.ElementTree as ET
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DIR = ROOT / "layout" / "compact_macro_array"
GDS = DIR / "compact_array.gds"
NETLISTS = ROOT / "design" / "netlists"
TOP = "compact_array"
ROWS, GROUPS, BITS = 64, 8, 22
WORDS, CELLS = ROWS * GROUPS, ROWS * GROUPS * BITS
DIE_LEVEL = {"DCF.1b", "DCF.1d", "PL.8", "M1.4", "M2.4", "M3.4", "M4.4", "M5.4", "MT30.7", "MT.3"}
PCELL = "nfet_10v0_asym"

try:
    import klayout.db as db
except ImportError:
    db = None


def sha256(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def drc_record():
    return json.loads((DIR / "drc" / "drc.json").read_text())


def lvs_record():
    return json.loads((DIR / "lvs" / "result.json").read_text())


def lyrdb_markers(path):
    items = ET.fromstring(gzip.decompress(path.read_bytes())).find("items")
    return Counter((item.findtext("category").strip("'"), item.findtext("cell"))
                   for item in items.findall("item"))


class TestNativeDrcRecord(unittest.TestCase):
    def test_clean_on_repository_geometry(self):
        record = drc_record()
        self.assertEqual(record["drawn_rule_counts"], {})
        self.assertEqual(record["drawn_markers"], sum(record["drawn_rule_counts"].values()))
        fired = set(record["die_level_rule_counts"])
        self.assertLessEqual(fired, DIE_LEVEL)
        self.assertEqual(fired, {"DCF.1b", "M1.4", "M2.4", "M3.4", "M4.4", "M5.4", "MT.3", "PL.8"})
        self.assertEqual(record["die_level_markers"], 8)
        self.assertEqual(record["pcell_class_markers_per_placement"], 225280)

    def test_pcell_class_markers_are_the_access_devices_own(self):
        record = drc_record()
        markers = lyrdb_markers(DIR / "drc" / "native.lyrdb.gz")
        self.assertEqual(sum(markers.values()), record["total_markers"])
        drawn = {(rule, cell): n for (rule, cell), n in markers.items()
                 if rule not in DIE_LEVEL and not cell.split(":")[0] == PCELL}
        self.assertEqual(drawn, {})
        self.assertEqual(record["pcell_class_rule_counts"],
                         {"CO.4 nfet_10v0_asym": 16, "DF.6_MV nfet_10v0_asym": 2, "PL.4_MV nfet_10v0_asym": 2})
        self.assertEqual(record["pcell_class_markers"], 20)
        self.assertEqual(record["pcell_class_markers"] * CELLS, 225280)   # per placement, for the record

    def test_record_is_bound_to_the_committed_stream_and_the_pinned_deck(self):
        record = drc_record()
        self.assertEqual(record["input_sha256"], sha256(GDS))
        self.assertEqual(record["open_pdks"], "f6eeac7dad085ffcc829ccfd721f7b4ce39edcf7")
        self.assertEqual(record["deck"], "gf180mcuD/libs.tech/klayout/tech/drc/gf180mcu.drc")
        self.assertEqual(record["deck_vars"], {"variant": "D", "decks": "all", "threads": "1"})
        self.assertEqual(record["klayout_cli"], "0.30.12")
        self.assertEqual(record["declared_categories"], 771)


class TestNativeLvsRecord(unittest.TestCase):
    def test_match_on_every_pair(self):
        record = lvs_record()
        self.assertTrue(record["match"])
        pairs = record["circuit_pairs"]
        self.assertEqual(len(pairs), 1)
        top = pairs[0]
        self.assertEqual((top["layout"], top["schematic"]), (TOP, TOP.upper()))
        self.assertEqual(top["status"], "Match")
        self.assertEqual(top["pin_name_differences"], [])
        self.assertEqual(top["pairs"], {"device": {"Match": 2 * CELLS}, "net": {"Match": WORDS * 2 + 176 + 1 + CELLS},
                                        "pin": {"Match": WORDS * 2 + 176 + 1}})
        self.assertEqual(top["layout_devices"], {"cap_nmos_03v3": CELLS, "nfet_10v0_asym": CELLS})
        self.assertEqual(record["run_mode"], "flat")
        self.assertEqual(record["open_pdks"], "f6eeac7dad085ffcc829ccfd721f7b4ce39edcf7")
        self.assertEqual(record["klayout_cli"], "0.30.12")

    def test_bound_to_the_committed_stream_netlists_and_deck(self):
        record = lvs_record()
        self.assertEqual(record["layout_sha256"], sha256(GDS))
        for name, digest in record["netlists"].items():
            self.assertEqual(digest, sha256(NETLISTS / f"{name}.spice"), name)
        self.assertEqual(record["deck_sha256"], "09a4f1f1a6fe1fc1e4e193ae5ae1c2b1c49ba190f9e135ffd72d45c14637fde9")

    @unittest.skipIf(db is None, "needs the klayout wheel")
    def test_circuit_pairs_are_read_from_the_committed_cross_reference(self):
        native_lvs = load("compact_native_lvs_replay", DIR / "native_lvs.py")
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "compact_array.lvsdb"
            path.write_bytes(gzip.decompress((DIR / "lvs" / "compact_array.lvsdb.gz").read_bytes()))
            self.assertEqual(native_lvs.read_circuit_pairs(path), lvs_record()["circuit_pairs"])

    def test_reference_cdl_is_the_committed_netlists_translated(self):
        native_lvs = load("compact_native_lvs", DIR / "native_lvs.py")
        self.assertEqual(native_lvs.reference(), (DIR / "lvs" / "reference.cdl").read_text())
        self.assertEqual(sha256(DIR / "lvs" / "reference.cdl"), lvs_record()["reference_cdl_sha256"])
        cdl = native_lvs.reference()
        self.assertIn("M1 CN WL BL VB nfet_10v0_asym L=0.60u W=8u\n", cdl)
        self.assertIn("C1 CN PL cap_nmos_03v3 w=1.0u l=0.28u m=1\n", cdl)
        self.assertEqual(cdl.count("cap_nmos_03v3 w="), 1)
        self.assertEqual(cdl.count("nfet_10v0_asym L="), 1)


class TestNativeLvsRun(unittest.TestCase):
    """The wrapper reads only the database its own deck run wrote, whatever an earlier run left."""

    def setUp(self):
        self.lvs = load("compact_native_lvs_run", DIR / "native_lvs.py")
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)

    def run_main(self, out, layout):
        return self.lvs.main(["--output", str(out), "--layout", str(layout), "--pdk-root", str(self.tmp)])

    def test_a_directory_with_an_interrupted_runs_database_is_refused(self):
        out = self.tmp / "out"
        out.mkdir()
        (out / "compact_array.lvsdb").write_text("stale")
        with mock.patch.object(self.lvs.subprocess, "run") as run, self.assertRaises(SystemExit) as stop, \
                contextlib.redirect_stderr(io.StringIO()):
            self.run_main(out, GDS)
        self.assertEqual(stop.exception.code, 2)
        run.assert_not_called()

    def test_a_second_run_that_also_saw_an_empty_directory_is_refused(self):
        out = self.tmp / "out"
        layout = self.tmp / "partial.gds"
        layout.write_bytes(b"x")
        calls = []

        class Stop(Exception):
            pass

        def deck(argv, **kwargs):
            calls.append(argv)
            # A second caller that passed the emptiness check before this one wrote anything.
            with mock.patch.object(Path, "iterdir", lambda self: iter(())), \
                    contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit) as stop:
                self.run_main(out, layout)
            self.assertEqual(stop.exception.code, 2)
            raise Stop

        with mock.patch.object(self.lvs.subprocess, "run", deck), self.assertRaises(Stop):
            self.run_main(out, layout)
        self.assertEqual(len(calls), 1)

    def test_the_database_is_named_after_the_input(self):
        partial = self.tmp / "partial.gds"
        partial.write_bytes(b"x")

        def deck(argv, cwd, **kwargs):
            (Path(cwd) / "partial.lvsdb").write_text("fresh")

        class Read(Exception):
            pass

        with mock.patch.object(self.lvs.subprocess, "run", deck), \
                mock.patch.object(self.lvs, "read_circuit_pairs", side_effect=Read) as read, self.assertRaises(Read):
            self.run_main(self.tmp / "out", partial)
        self.assertEqual(read.call_args[0][0].name, "partial.lvsdb")

    def test_the_record_names_the_inputs_the_deck_read(self):
        layout = self.tmp / "array.gds"
        layout.write_bytes(b"checked layout")
        netlists = self.tmp / "netlists"
        netlists.mkdir()
        for name in self.lvs.NETLIST_FILES:
            (netlists / f"{name}.spice").write_text(f"* checked {name}\n")
        native = self.tmp / "gf180mcuD/libs.tech/klayout/tech/lvs"
        native.mkdir(parents=True)
        (native / "gf180mcu.lvs").write_text("deck")
        (self.tmp / "gf180mcuD" / "SOURCES").write_text("open_pdks 0\n")
        seen = {}

        def deck(argv, **kwargs):
            if argv[0] == "klayout":
                return mock.Mock(stdout="KLayout 0")
            args = dict(a.split("=", 1) for a in argv if "=" in a)
            # Both sources are regenerated while the deck is running.
            layout.write_bytes(b"replacement")
            for name in self.lvs.NETLIST_FILES:
                (netlists / f"{name}.spice").write_text("* replacement\n")
            seen["layout"] = sha256(args["--layout"])
            seen["cdl"] = sha256(args["--netlist"])
            (Path(kwargs["cwd"]) / "array.lvsdb").write_text("fresh")

        with mock.patch.object(self.lvs.subprocess, "run", deck), \
                mock.patch.object(self.lvs, "NETLISTS", netlists), \
                mock.patch.object(self.lvs, "read_circuit_pairs", return_value=[]), \
                contextlib.redirect_stdout(io.StringIO()):
            self.run_main(self.tmp / "out", layout)
        record = json.loads((self.tmp / "out" / "result.json").read_text())
        checked = hashlib.sha256(b"checked layout").hexdigest()
        self.assertEqual((record["layout_sha256"], seen["layout"]), (checked, checked))
        self.assertEqual(record["reference_cdl_sha256"], seen["cdl"])
        for name, digest in record["netlists"].items():
            self.assertEqual(digest, hashlib.sha256(f"* checked {name}\n".encode()).hexdigest(), name)


class TestSchematicCheck(unittest.TestCase):
    """design/compact_macro/check_array.py accounts for every card of the three netlists."""

    def run_check(self, name=None, extra=None):
        check = load("compact_check_array", ROOT / "design" / "compact_macro" / "check_array.py")
        original = check.read

        def read(which):
            text = original(which)
            if which != name:
                return text
            head, ends, tail = text.rpartition(".ends")
            return head + extra + "\n" + ends + tail

        check.read = read
        out = io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
            return check.main(), out.getvalue()

    def test_committed_netlists_pass(self):
        code, out = self.run_check()
        self.assertEqual(code, 0, out)
        self.assertIn("11264 capacitors", out)

    def test_an_added_card_fails_at_every_level(self):
        for name, extra in (
            ("compact_array", "xspare BL_0 WL_0_0 PL_0_0 VB compact_cell"),
            ("compact_array", "Rbridge PL_0_0 PL_0_1 0.01"),
            ("compact_word", "xspare B0 WL PL VB compact_cell"),
            ("compact_word", "r1 PL VB 1"),
            ("compact_cell", "xspare CN PL cap_nmos_03v3 c_width=1.0u c_length=0.28u m=1"),
            ("compact_cell", "C9 CN PL 1f"),
        ):
            with self.subTest(name=name, extra=extra):
                code, out = self.run_check(name, extra)
                self.assertEqual(code, 1, out)


class TestKltTileRecords(unittest.TestCase):
    def test_controls_isolate_the_capacitor_card(self):
        def summary(name):
            record = json.loads((DIR / "lvs" / "klt-tile" / f"{name}.summary.json").read_text())
            self.assertEqual(record["reference_sha256"],
                             sha256(DIR / "lvs" / "klt-tile" / json.loads(
                                 (DIR / "lvs" / "klt-tile" / f"{name}.request.json").read_text())["reference"]["netlist"]))
            return record["status"], record["error_count"], record["counts"]["devices"]["matched"]

        self.assertEqual(summary("released"), ("mismatch", 94, 44))
        self.assertEqual(summary("control-class-only"), ("mismatch", 92, 44))
        self.assertEqual(summary("control-class-and-value"), ("match", 0, 88))


class TestKltFullArrayRecord(unittest.TestCase):
    def test_flat_report_is_of_the_committed_stream_and_reference(self):
        lvs = DIR / "lvs"
        report = json.loads(gzip.decompress((lvs / "klt-0.10.0-flat.json.gz").read_bytes()))
        summary = json.loads((lvs / "klt-0.10.0-flat.summary.json").read_text())
        for record in (report["environment"], summary["tool"]):
            self.assertEqual(record["layout_sha256"], sha256(GDS))
            self.assertEqual(record["reference_sha256"], sha256(lvs / "klt-reference.spice"))
        for key in ("status", "error_count", "counts"):
            self.assertEqual(summary[key], report[key])


@unittest.skipIf(db is None, "needs the klayout wheel")
class TestStream(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.layout = db.Layout()
        cls.layout.read(str(GDS))
        cls.top = cls.layout.top_cell()
        cls.words = [i for i in cls.top.each_inst() if i.cell.name == "compact_word"]

    def layer(self, number, datatype=0):
        return db.Region(self.top.begin_shapes_rec(self.layout.layer(number, datatype)))

    def labels(self, number):
        return {s.string: (s.x, s.y) for s in db.Texts(self.top.shapes(self.layout.layer(number, 10))).each()}

    def test_hierarchy_and_counts(self):
        self.assertEqual(self.top.name, TOP)
        self.assertEqual(len(self.words), WORDS)
        word = self.layout.cell("compact_word")
        leaves = Counter(i.cell.name for i in word.each_inst())
        self.assertEqual(leaves, {"nfet_10v0_asym": BITS, "cell_wire": BITS, "cell_cap": BITS})
        self.assertEqual({c.name for c in self.layout.each_cell()},
                         {TOP, "compact_word", "cell_wire", "cell_cap", PCELL})

    def test_ports_are_labelled_once_per_line(self):
        wl, metal34, bl = self.labels(42), self.labels(34), self.labels(36)
        pl = {k for k in metal34 if k.startswith("PL_")}
        vb = [k for k in metal34 if k == "VB"]
        self.assertEqual(len(wl), WORDS)
        self.assertEqual(len(pl), WORDS)
        self.assertEqual(set(metal34) - pl, {"VB"})
        self.assertEqual(len(bl), 176)
        self.assertEqual({f"BL_{c}" for c in range(176)}, set(bl))
        self.assertEqual({(r, g) for r in range(ROWS) for g in range(GROUPS)},
                         {(int(k.split("_")[1]), int(k.split("_")[2])) for k in wl})
        self.assertEqual({k[3:] for k in wl}, {k[3:] for k in pl})
        self.assertEqual(len(vb), 1)

    def test_each_words_plate_is_its_own_metal_island_with_both_taps(self):
        """Every word's PL label sits on one Metal1 island that carries that word's deep n-well
        tap, its p-well tap and its capacitor diffusions, touches no other word's plate and
        does not reach any substrate ring: one plate net per word, none shared, none on VB."""
        metal1 = self.layer(34).merged()
        texts34 = list(db.Texts(self.top.shapes(self.layout.layer(34, 10))).each())
        pl = {t.string: (t.x, t.y) for t in texts34 if t.string.startswith("PL_")}
        vb = [(t.x, t.y) for t in texts34 if t.string == "VB"]

        def probe(x, y):
            return db.Region(db.Box(x - 10, y - 10, x + 10, y + 10))

        islands = {name: metal1.interacting(probe(x, y)) for name, (x, y) in pl.items()}
        self.assertEqual(len(islands), WORDS)
        for name, (x, y) in pl.items():
            island = islands[name]
            self.assertEqual(island.count(), 1, name)
            box = island.bbox()
            self.assertLessEqual(box.width(), 145000, name)            # one word's strap, not two
            self.assertEqual([o for o, other in islands.items() if o != name and (island & other).count()], [], name)
            self.assertFalse(any(island.covering(probe(*pt)).count() for pt in vb), name)
            word_x, word_y = x + 1500, y - 970                        # the PL label sits at (-1.5, 0.97) of its word
            for tap_y in (970, 2930, 4500):                            # n-well tap, p-well tap, diffusion strap
                self.assertEqual(island.covering(probe(word_x + 67000, word_y + tap_y)).count(), 1, (name, tap_y))

    def test_every_substrate_ring_reaches_the_vb_port_on_metal(self):
        """Every guard ring and every access device's ring is tied to the VB return through
        Metal1, Via1, Metal2, Via2 and Metal3, none left to conduction through the substrate.
        The conductor is grown from the labelled return through the via cuts, layer by layer."""
        m1, m2, m3 = (self.layer(n).merged() for n in (34, 36, 42))
        v1, v2 = self.layer(35).merged(), self.layer(38).merged()
        probe = db.Region(db.Box(-8000 - 10, -2900 - 10, -8000 + 10, -2900 + 10))
        vb2 = m2.interacting(probe)
        self.assertEqual(vb2.count(), 1)
        vb1 = db.Region()
        vb3 = db.Region()
        for _ in range(6):
            vb1 += m1.interacting(v1.interacting(vb2))
            vb3 += m3.interacting(v2.interacting(vb2))
            vb2 += m2.interacting(v1.interacting(vb1))
            vb2 += m2.interacting(v2.interacting(vb3))
        rings = m1.interacting(self.layer(22).merged() & self.layer(31).merged() - self.layer(12).merged())
        # each word's guard ring and 22 device rings are one Metal1 polygon once strapped: 512 of them
        self.assertEqual(rings.count(), WORDS)
        self.assertTrue((rings - vb1).is_empty(), (rings - vb1).count())
        # and each P+ ring outside a deep n-well has its own cuts up into that conductor
        taps = (self.layer(22).merged() & self.layer(31).merged()) - self.layer(12).merged()
        self.assertEqual(taps.count(), WORDS * (1 + BITS))
        untied = taps - taps.interacting(self.layer(33).merged() & vb1)
        self.assertTrue(untied.is_empty(), untied.count())

    def plate_report(self, layout):
        """PL traced through Metal1 and CONTACT on the word master. Per capacitor diffusion region
        (both sides of each gate) and per well tap: the contact cuts that land on it from the word's
        PL island; and whether every diffusion and tap sits in the well it is meant to."""
        word = layout.cell("compact_word")

        def layer(number, datatype=0):
            return db.Region(word.begin_shapes_rec(layout.layer(number, datatype))).merged()

        comp, poly, nplus, pplus = (layer(n) for n in (22, 30, 32, 31))
        dnwell, lvpwell, contact, metal1 = layer(12), layer(204), layer(33), layer(34)
        # the PL label sits at (-1.5, 0.97) um of its word (generate.py)
        island = metal1.interacting(db.Region(db.Box(-1510, 960, -1490, 980)))
        cuts = contact & island
        caps = (comp - poly).interacting(layer(166, 5))
        ntap = ((comp & nplus) & dnwell) - lvpwell - caps.sized(1)
        ntap = ntap.not_interacting(layer(166, 5))
        ptap = (comp & pplus).interacting(dnwell)

        def landed(regions):
            return [(cuts & db.Region(p)).count() for p in regions.each()]

        return {
            "island": island.count(),
            "cap_regions": caps.count(),
            "cap_contacts": Counter(landed(caps)),
            "cap_outside_n_plus_in_p_well": (caps - (nplus & lvpwell & dnwell)).count() + (caps & pplus).count(),
            "p_well_not_in_deep_n_well": (lvpwell - dnwell).count(),
            "wells": (dnwell.count(), lvpwell.count()),
            "ntap_contacts": landed(ntap),
            "ptap_contacts": landed(ptap),
            "ptap_outside_p_well": (ptap - lvpwell).count(),
        }

    PLATE = {"island": 1, "cap_regions": 2 * BITS, "cap_contacts": Counter({2: 2 * BITS}),
             "cap_outside_n_plus_in_p_well": 0, "p_well_not_in_deep_n_well": 0, "wells": (1, 1),
             "ntap_contacts": [274], "ptap_contacts": [274], "ptap_outside_p_well": 0}

    def scratch(self):
        layout = db.Layout()
        layout.read(str(GDS))
        return layout

    def cut_away(self, layout, cell, number, window):
        shapes = layout.cell(cell).shapes(layout.layer(number, 0))
        left = db.Region(shapes) - db.Region(db.DBox(*window).to_itype(0.001))
        shapes.clear()
        shapes.insert(left)

    def test_pl_reaches_both_capacitor_diffusions_and_both_well_taps(self):
        self.assertEqual(self.plate_report(self.layout), self.PLATE)
        # nothing above the word master draws on the layers the trace reads
        for number in (12, 22, 30, 31, 32, 33, 34, 204):
            self.assertTrue(db.Region(self.top.shapes(self.layout.layer(number, 0))).is_empty(), number)

    def test_an_open_plate_contact_or_a_misplaced_well_is_seen(self):
        layout = self.scratch()                                   # one side of every capacitor opened
        self.cut_away(layout, "cell_cap", 33, (0.3, -0.6, 0.7, 0.6))
        self.assertEqual(self.plate_report(layout)["cap_contacts"], Counter({2: BITS, 0: BITS}))
        layout = self.scratch()                                   # the deep n-well tap opened
        self.cut_away(layout, "compact_word", 33, (-3.0, 0.6, 140.0, 1.3))
        self.assertEqual(self.plate_report(layout)["ntap_contacts"], [0])
        layout = self.scratch()                                   # the p-well moved off its P+ tap
        self.cut_away(layout, "compact_word", 204, (-3.0, 2.0, 140.0, 3.5))
        self.assertGreater(self.plate_report(layout)["ptap_outside_p_well"], 0)

    def test_drc_placement_count_expands_array_references(self):
        drc = load("compact_drc", DIR / "drc.py")
        layout = db.Layout()
        top, word, leaf = (layout.create_cell(n) for n in ("top", "word", PCELL))
        word.insert(db.CellInstArray(leaf.cell_index(), db.Trans(), db.Vector(6300, 0), db.Vector(0, 25300), 22, 1))
        for x in (0, 200000):
            top.insert(db.CellInstArray(word.cell_index(), db.Trans(x, 0)))
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "array.gds"
            layout.write(str(path))
            self.assertEqual(drc.placements(path, PCELL), 44)

    def test_drc_runs_aimed_at_one_directory_do_not_overwrite_each_other(self):
        drc = load("compact_drc_claim", DIR / "drc.py")
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "out"
            argv = ["--gds", str(GDS), "--output", str(out), "--pdk-root", tmp, "--klayout-binary", "klayout"]

            def measure(gds, binary, deck_file, work):
                with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit) as stop:
                    drc.main(argv)
                self.assertEqual(stop.exception.code, 2)
                for name in ("native.lyrdb.gz", "native.log.gz"):
                    (work / name).write_bytes(b"first")
                return dict.fromkeys(("total_markers", "elapsed_deck_s", "drawn_rule_counts",
                                      "pcell_class_rule_counts", "die_level_rule_counts"), 0)

            with mock.patch.object(drc, "measure", side_effect=measure) as run, \
                    contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(drc.main(argv), 0)
                with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
                    drc.main(argv)
            self.assertEqual(run.call_count, 1)
            self.assertEqual((out / "native.log.gz").read_bytes(), b"first")
            self.assertFalse((out / ".claim").exists())

    def test_drc_record_names_the_copy_the_deck_read(self):
        drc = load("compact_drc_record", DIR / "drc.py")

        def stream(path, count):
            layout = db.Layout()
            top, leaf = layout.create_cell("top"), layout.create_cell(PCELL)
            for i in range(count):
                top.insert(db.CellInstArray(leaf.cell_index(), db.Trans(i * 10000, 0)))
            layout.write(str(path))

        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            source, work = tmp / "array.gds", tmp / "work"
            work.mkdir()
            stream(source, 2)
            checked = sha256(source)
            deck_file = tmp / "tech" / "drc" / "gf180mcu.drc"
            deck_file.parent.mkdir(parents=True)
            deck_file.write_text("deck")

            def deck(argv, **kwargs):
                if "-v" in argv:
                    return mock.Mock(stdout="KLayout 0")
                stream(source, 5)   # regenerated while the deck is running
                (work / "native.log").write_text("")
                (work / "native.lyrdb").write_text("")
                return mock.Mock(returncode=0)

            report = {"generator": "g", "categories": [], "markers": Counter()}
            with mock.patch.object(drc.subprocess, "run", deck), mock.patch.object(drc, "read", return_value=report), \
                    mock.patch.object(drc, "open_pdks_pin", return_value="0"), \
                    mock.patch.object(drc, "host", return_value={}):
                record = drc.measure(source, deck_file, deck_file, work)
        self.assertEqual((record["input_sha256"], record["access_device_placements"]), (checked, 2))

    def test_drain_and_sources_sit_on_the_right_stripes(self):
        """The CN via is over the PCell's drift drain (its centre COMP stripe under MVSD); the BL
        vias are over COMP outside MVSD, the two outer stripes. The native deck extracts the
        MVSD-covered diffusion as the drain, so this is the geometry its verdict rested on."""
        word = self.layout.cell("compact_word")
        acc = next(i for i in word.each_inst() if i.cell.name == PCELL)
        wire = next(i for i in word.each_inst() if i.cell.name == "cell_wire")
        self.assertEqual(acc.trans, wire.trans)
        comp = db.Region(acc.cell.begin_shapes_rec(self.layout.layer(22, 0)))
        mvsd = db.Region(acc.cell.begin_shapes_rec(self.layout.layer(210, 0)))
        drain, source = comp & mvsd, comp - mvsd
        vias = db.Region(wire.cell.begin_shapes_rec(self.layout.layer(35, 0)))
        points = sorted((p.bbox().center().x, p.bbox().center().y) for p in vias.each())
        self.assertEqual(len(points), 5)
        cn = [pt for pt in points if abs(pt[0]) < 50]
        bl = [pt for pt in points if abs(pt[1] - 705) < 50]
        self.assertEqual(len(cn), 1)
        self.assertEqual(len(bl), 2)
        def probe(pt):
            return db.Region(db.Box(pt[0] - 10, pt[1] - 10, pt[0] + 10, pt[1] + 10))

        self.assertEqual(drain.covering(probe(cn[0])).count(), 1)
        self.assertEqual(source.covering(probe(cn[0])).count(), 0)
        for pt in bl:
            self.assertEqual(source.covering(probe(pt)).count(), 1, pt)
            self.assertEqual(drain.covering(probe(pt)).count(), 0, pt)
        # the centre stripe is the drain the deck sees: the only COMP the MVSD marker shares a
        # contact column with at x = 0
        self.assertTrue(drain.bbox().left <= -110 and drain.bbox().right >= 110)

    def test_outline_and_pitch(self):
        box = db.Box()
        for index in self.layout.layer_indexes():
            if self.layout.get_info(index).datatype == 10:
                continue
            region = db.Region(self.top.begin_shapes_rec(index))
            if not region.is_empty():
                box += region.bbox()
        width, height = box.width() / 1000, box.height() / 1000
        self.assertEqual((round(width, 2), round(height, 2)), (1203.87, 1622.81))
        self.assertAlmostEqual(width * height / 1e6, 1.9537, places=4)
        self.assertAlmostEqual(width * height / CELLS, 173.44, places=1)
        # the cell rectangle at the measured pitch against #924's
        self.assertAlmostEqual(6.3 * 25.3, 159.39, places=2)
        self.assertGreater(6.3 * 25.3, 7.315 * 3.905)


if __name__ == "__main__":
    unittest.main()
