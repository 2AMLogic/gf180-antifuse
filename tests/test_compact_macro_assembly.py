"""The assembled compact macro of issue #934: its committed records, and the stream itself.

The record tests need only the standard library. The stream tests need klayout and skip without it.
Both follow the revision selected in layout/delivered.json: a tracked file, or an artifact-store
entry (issue #1033). Regeneration is compared with the selected revision everywhere. The tests that
replay the delivered macro need its bytes, which a store-held revision yields only on a
broker-connected runner.
"""
import contextlib
import gzip
import hashlib
import importlib
import io
import json
import os
import re
import sys
import unittest
from pathlib import Path
from unittest import mock

try:
    import klayout.db as db
except ImportError:
    db = None

BLOCK = Path(__file__).resolve().parents[1] / "layout" / "compact_macro"
sys.path.insert(0, str(BLOCK.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import delivery  # noqa: E402
from layout_delivery_fixture import FAKE_KLT, MACRO, PERIPHERY, MixedCheckout, Tree  # noqa: E402


def load(name):
    return json.loads((BLOCK / name).read_text())


def sha(data):
    return hashlib.sha256(data).hexdigest()


delivered_macro = unittest.skipUnless(delivery.readable(MACRO), delivery.NEEDS_BROKER)


class Records(unittest.TestCase):
    def setUp(self):
        # A tracked stream is hashed here. A revision held in the artifact store is its manifest
        # entry's SHA-256, and no byte of it is read.
        self.revision = delivery.selected(MACRO)
        self.as_read = self.revision.sha256
        if not self.revision.stored:
            raw = self.revision.tracked.read_bytes()
            self.assertEqual(sha(gzip.decompress(raw)), self.revision.sha256)
            self.as_read = sha(raw)            # the DRC deck read the gzip

    def test_every_record_is_of_the_delivered_stream(self):
        self.assertEqual(load("connectivity.json")["gds_sha256"], self.revision.sha256)
        self.assertEqual(load("views.json")["gds_sha256"], self.revision.sha256)
        self.assertEqual(load("drc/drc.json")["input_sha256"], self.as_read)
        self.assertEqual(delivery.check_records(MACRO), [])

    def test_manifest_digests(self):
        for name, digest in load("macro_manifest.json")["views_sha256"].items():
            found = self.revision.sha256 if name.startswith("compact_macro.gds.gz") else sha((BLOCK / name).read_bytes())
            self.assertEqual(found, digest, name)

    def test_the_periphery_input_is_its_selected_revision(self):
        periphery = delivery.selected(PERIPHERY)
        self.assertEqual(load("macro_manifest.json")["inputs_sha256"][periphery.stream], periphery.sha256)

    def test_drc_leaves_only_pcell_markers(self):
        record = load("drc/drc.json")
        self.assertEqual(record["drawn_rule_counts"], {})
        self.assertEqual(record["die_level_rule_counts"], {})
        # Not clean: these are inside the PDK PCell, and nothing is waived.
        self.assertEqual(record["total_markers"], sum(record["pcell_rule_counts"].values()))
        self.assertEqual(record["total_markers"], 36)

    def test_connectivity(self):
        record = load("connectivity.json")
        self.assertEqual(record["connections"], {"WL": 512, "PL": 512, "BL": 176, "VB_rings_to_VSS": 512})
        self.assertEqual(sorted(record["controls_refused"]), ["no-vb-strap", "open", "short"])


@unittest.skipIf(db is None, "klayout is not installed")
class Stream(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        # Other blocks have modules of the same names, and another test in this process may have
        # loaded one: set those aside while this block's are imported, then put them back.
        names = ("generate", "connectivity", "check", "fill", "interface")
        aside = {name: sys.modules.pop(name) for name in names if name in sys.modules}
        path = list(sys.path)
        sys.path.insert(0, str(BLOCK))
        try:
            cls.generate, cls.connectivity, cls.check = map(importlib.import_module, names[:3])
        finally:
            sys.path[:] = path
            for name in names:
                sys.modules.pop(name, None)
            sys.modules.update(aside)

    def test_regeneration_is_byte_identical(self):
        for name, data in self.generate.build().items():
            self.assertFalse(self.generate.drift(name, data), name)

    def test_a_store_held_periphery_is_the_assembly_input(self):
        """Fixture: the selected periphery's bytes, delivered to a stand-in store and selected from it.

        The assembly then reads them through ``klt artifact get``, and a failed or corrupted fetch
        stops it, although the tracked gzip of the same layout is still in the checkout. With no
        broker it regenerates the periphery, and assembles only from the selected revision."""
        self.assertIs(self.generate.delivery, delivery)
        stream = delivery.delivered_bytes(PERIPHERY, rebuild=self.generate.interface.rebuilt)
        pins = self.generate.block_pins()[2:]
        tree = Tree(self)
        self.assertEqual(tree.deliver(PERIPHERY, stream), "store")
        env = dict(tree.env, LAYOUT_DELIVERY_KLT=" ".join(FAKE_KLT))
        with mock.patch.object(delivery, "ROOT", tree.root), mock.patch.dict(os.environ, env):
            held = delivery.selected(PERIPHERY)
            before = len(tree.calls())
            self.assertEqual(self.generate.block_pins()[2:], pins)
            self.assertEqual([call[:3] for call in tree.calls()[before:]],
                             [["artifact", "get", f"{held.manifest}#{sha(stream)}"]])
            fetched = self.generate.interface.periphery_stream()
            self.assertEqual((fetched.name, fetched.read_bytes()), ("compact_periphery.gds", stream))
            inputs, recorded = self.generate.inputs_sha256(held), load("macro_manifest.json")["inputs_sha256"]
            self.assertEqual(inputs[PERIPHERY], sha(stream))          # recorded under its entry name
            others = lambda digests: {k: v for k, v in digests.items() if not k.startswith(PERIPHERY)}  # noqa: E731
            self.assertEqual((len(inputs), others(inputs)), (len(recorded), others(recorded)))
            for fault in ("refuse", "write-wrong"):
                with self.subTest(fault=fault), mock.patch.dict(os.environ, {"FAKE_KLT_FAULT": fault}), \
                        self.assertRaises(delivery.DeliveryError):
                    self.generate.assemble()
            (tree.store / sha(stream)).unlink()
            with self.assertRaises(delivery.FetchError):
                self.generate.assemble()
            interface, before = self.generate.interface, len(tree.calls())
            with mock.patch.object(interface, "rebuilt", side_effect=AssertionError("a broker is configured")):
                with self.assertRaises(delivery.FetchError):               # never a regenerated fallback
                    self.generate.assemble()
            with mock.patch.dict(os.environ, {"KLT_ARTIFACT_BROKER": ""}):   # hosted CI: no broker
                calls = len(tree.calls())
                self.assertGreater(calls, before)
                rebuilt = interface.periphery_stream()
                self.assertEqual((rebuilt.read_bytes(), len(tree.calls())), (stream, calls))
                self.assertEqual(self.generate.block_pins()[2:], pins)
                with mock.patch.object(interface, "rebuilt", return_value=stream[:-1] + b"\1"), \
                        self.assertRaisesRegex(delivery.Mismatch, "the rebuilt stream"):
                    self.generate.assemble()

    def test_the_assembly_test_holds_once_the_periphery_is_store_held(self):
        """The test above, run without a broker in a checkout where the periphery has left Git."""
        stream = delivery.delivered_bytes(PERIPHERY, rebuild=self.generate.interface.rebuilt)
        mixed = MixedCheckout(self, PERIPHERY, stream)
        code, output = mixed.run("test_compact_macro_assembly.Stream."
                                 "test_a_store_held_periphery_is_the_assembly_input")
        self.assertEqual(code, 0, output)
        self.assertRegex(output, r"Ran 1 test in .*\n\nOK\n")           # run, and not skipped

    def test_check_is_only_of_the_delivered_stream(self):
        """--check with another stream, or a control, would skip the record: it is refused, unmeasured."""
        tracked = str(BLOCK / "compact_macro.gds.gz")
        for extra in (["--gds", tracked], ["--control", "open", "--output", "unwritten.gds.gz"]):
            with self.subTest(extra=extra[0]), mock.patch.object(self.connectivity, "measure") as measure, \
                    mock.patch.object(self.connectivity, "write_control") as control, \
                    contextlib.redirect_stderr(io.StringIO()) as error, self.assertRaises(SystemExit) as stop:
                self.connectivity.main(["--check", *extra])
            self.assertEqual((stop.exception.code, measure.called, control.called), (2, False, False))
            self.assertIn("neither --gds nor --control", error.getvalue())

    @delivered_macro
    def test_delivered_stream_is_connected(self):
        record = load("connectivity.json")
        del record["controls_refused"]
        self.assertEqual(self.connectivity.measure(), record)

    @delivered_macro
    def test_lef_edits_that_open_routing_are_refused(self):
        lef = (BLOCK / "compact_macro.lef").read_text()
        manifest = load("macro_manifest.json")
        layout = self.connectivity.read(self.connectivity.delivered())

        def pin_rect_line(name):
            body = lef.split(f"  PIN {name}\n", 1)[1].split(f"  END {name}\n", 1)[0]
            return next(line for line in body.splitlines(True) if line.lstrip().startswith("RECT "))

        first, second = pin_rect_line("A[0]"), pin_rect_line("A[1]")
        head, obstruction = lef.split("\n  OBS\n", 1)
        start = obstruction.index("    LAYER Metal1 ;")
        end = obstruction.index("    LAYER Metal2 ;")
        edits = {
            "A[0]: the LEF pin is not one port": lef.replace(first, first + second, 1),
            "does not cover all routing layers": f"{head}\n  OBS\n{obstruction[:start]}{obstruction[end:]}",
        }
        for message, edited in edits.items():
            self.assertNotEqual(edited, lef)
            with self.assertRaisesRegex(ValueError, re.escape(message)):
                self.check.check_stream(layout.dup(), edited, manifest)

    @delivered_macro
    def test_views(self):
        self.assertEqual(self.check.measure(), load("views.json"))

    @delivered_macro
    def test_damaged_streams_are_refused(self):
        origin, labels = self.connectivity.manifest_origin(), self.connectivity.block_labels()
        for control, message in load("connectivity.json")["controls_refused"].items():
            layout = self.connectivity.read(self.connectivity.delivered())
            self.connectivity.damage(layout, control, origin, labels)
            with self.assertRaises(ValueError, msg=control) as caught:
                self.connectivity.check(layout, origin, self.connectivity.external_pins(layout), labels)
            self.assertEqual(str(caught.exception), message)


if __name__ == "__main__":
    unittest.main()
