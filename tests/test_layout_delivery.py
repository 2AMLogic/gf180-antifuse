"""Where a large layout's delivered revision lives (issue #1033): layout/delivery.py.

Fixtures only: a scratch git tree, synthetic streams and a stand-in for ``klt artifact`` over a
directory (tests/fixtures/layout_delivery/fake_klt.py). They show what the code does with the
answers klt documents. They do not establish custody of anything: only a broker-backed run does.
"""
import contextlib
import datetime
import gzip
import importlib.util
import io
import json
import sys
import types
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "layout"))
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT / "tests"))
import check_artifact_manifests as cam  # noqa: E402
import delivery  # noqa: E402
from layout_delivery_fixture import FAKE_KLT, MACRO, OLD, PERIPHERY, Tree, sha, stream  # noqa: E402


def cli(*argv):
    """The command line's exit status, its report kept off the test output."""
    with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
        return delivery.main(list(argv))


class NewDeliveries(unittest.TestCase):
    def setUp(self):
        self.tree = Tree(self)
        self.tracked = self.tree.root / "layout/compact_macro_periphery/compact_periphery.gds.gz"
        self.before = self.tracked.read_bytes()

    def test_the_limit_is_the_fleet_limit_as_produced(self):
        self.assertEqual(delivery.LIMIT_BYTES, 5_000_000)
        self.assertEqual(delivery.route(delivery.LIMIT_BYTES), "git")
        self.assertEqual(delivery.route(delivery.LIMIT_BYTES + 1), "store")

    def test_a_stream_at_the_limit_stays_in_git(self):
        data = stream(delivery.LIMIT_BYTES)
        self.assertEqual(self.tree.deliver(PERIPHERY, data), "git")
        self.assertEqual(gzip.decompress(self.tracked.read_bytes()), data)
        sel = delivery.selected(PERIPHERY, self.tree.root)
        self.assertEqual((sel.source, sel.sha256, sel.size), ("git", sha(data), delivery.LIMIT_BYTES))
        self.assertEqual(self.tree.calls(), [])
        self.assertEqual(self.tree.manifests(), [])
        self.tree.commit("a revision at the limit")
        self.assertEqual(delivery.check_policy(self.tree.root), [])

    def test_one_byte_over_goes_to_the_store_though_gzip_would_fit(self):
        data = stream(delivery.LIMIT_BYTES + 1)
        self.assertLess(len(gzip.compress(data)), delivery.LIMIT_BYTES // 100)
        self.assertEqual(self.tree.deliver(PERIPHERY, data), "store")
        self.assertEqual(self.tracked.read_bytes(), self.before)           # the tracked layout is untouched
        self.assertEqual((self.tree.store / sha(data)).read_bytes(), data)
        sel = delivery.selected(PERIPHERY, self.tree.root)
        self.assertEqual((sel.source, sel.sha256, sel.size), ("store", sha(data), len(data)))

    def test_committing_the_oversize_stream_gzipped_split_or_through_lfs_is_refused(self):
        data = stream(delivery.LIMIT_BYTES + 1)
        new = self.tree.root / "layout/new"
        new.mkdir()
        (new / "at_limit.gds").write_bytes(stream(delivery.LIMIT_BYTES))
        self.tree.commit("a stream at the limit")
        self.assertEqual(delivery.check_policy(self.tree.root), [])
        self.tracked.write_bytes(gzip.compress(data, mtime=0))             # the old workaround
        (new / "twice.gds.gz").write_bytes(gzip.compress(gzip.compress(data)))
        (new / "big.gds.gz.aa").write_bytes(b"part")
        (new / "big.gds.part01").write_bytes(b"part")
        (new / "big.gds.xz").write_bytes(b"other wrapper")
        (new / "pointer.gds").write_bytes(delivery.LFS_POINTER + b"v1\noid sha256:" + b"0" * 64 + b"\n")
        (new / ".gitattributes").write_text("*.gds filter=lfs diff=lfs merge=lfs -text\n")
        self.tree.commit("ways around the limit")
        problems = delivery.check_policy(self.tree.root)
        for rel in ("compact_periphery.gds.gz", "twice.gds.gz", "big.gds.gz.aa", "big.gds.part01", "big.gds.xz",
                    "pointer.gds", ".gitattributes"):
            self.assertEqual(len([line for line in problems if f"/{rel}:" in line]), 1, (rel, problems))
        self.assertEqual(len(problems), 7)

    def test_only_the_pinned_bytes_of_an_existing_layout_are_kept(self):
        data = stream(delivery.LIMIT_BYTES + 1)
        rel = "layout/compact_macro_periphery/compact_periphery.gds.gz"
        self.tracked.write_bytes(gzip.compress(data, mtime=0))
        doc = self.tree.read_json(delivery.SELECTION)
        doc["grandfathered"] = {rel: sha(data)}
        self.tree.write_json(delivery.SELECTION, doc)
        self.tree.commit("pinned")
        self.assertEqual(delivery.check_policy(self.tree.root), [])
        self.tracked.write_bytes(gzip.compress(data[:-1] + b"\x01", mtime=0))
        self.assertEqual(len(delivery.check_policy(self.tree.root)), 1)

    def test_an_oversize_delivery_without_a_broker_writes_nothing(self):
        selection = (self.tree.root / delivery.SELECTION).read_bytes()
        for env in ({"PATH": "/usr/bin:/bin"}, dict(self.tree.env, FAKE_KLT_FAULT="refuse")):
            with self.subTest(env=sorted(env)), self.assertRaises(delivery.DeliveryError):
                self.tree.deliver(PERIPHERY, stream(delivery.LIMIT_BYTES + 1), env=env)
            self.assertEqual(self.tracked.read_bytes(), self.before)
            self.assertEqual((self.tree.root / delivery.SELECTION).read_bytes(), selection)
            self.assertEqual(self.tree.manifests(), [])
            self.assertEqual(list(self.tree.store.iterdir()), [])

    def test_scratch_regeneration_uploads_nothing(self):
        data = stream(delivery.LIMIT_BYTES + 1)
        for name in ("compact_periphery.gds.gz", "compact_periphery.gds"):
            out = self.tree.root.parent / name
            done = delivery.write(PERIPHERY, data, out, command="generate.py", tools={"klayout": "x"},
                                  root=self.tree.root, klt=FAKE_KLT, env={"PATH": "/usr/bin:/bin"})
            self.assertEqual(done, "scratch")
            self.assertEqual(delivery.unwrapped(out.read_bytes()), data)
        self.assertEqual((self.tree.calls(), self.tracked.read_bytes()), ([], self.before))

    def test_a_writer_aimed_at_the_tree_delivers(self):
        data = stream(delivery.LIMIT_BYTES + 1)
        done = delivery.write(PERIPHERY, data, self.tracked, command="generate.py", tools={"klayout": "x"},
                              root=self.tree.root, klt=FAKE_KLT, env=self.tree.env)
        self.assertEqual((done, self.tracked.read_bytes()), ("store", self.before))
        again = delivery.write(PERIPHERY, data, self.tracked, command="generate.py", tools={"klayout": "x"},
                               root=self.tree.root, klt=FAKE_KLT, env={"PATH": "/usr/bin:/bin"})
        self.assertEqual((again, len(self.tree.manifests())), ("unchanged", 1))


class Writers(unittest.TestCase):
    """Each of the four writers, with klayout replaced and an oversize stream in place of its layout:
    aimed at the tree it delivers through the store and leaves the tracked stream alone, and aimed
    at scratch it uploads nothing."""

    def setUp(self):
        self.tree = Tree(self)
        self.big = stream(delivery.LIMIT_BYTES + 1)
        self.scratch = self.tree.root.parent / "scratch"
        self.scratch.mkdir()
        selection = mock.patch.object(delivery, "ROOT", self.tree.root)
        selection.start()
        self.addCleanup(selection.stop)

    def load(self, rel):
        spec = importlib.util.spec_from_file_location("writer_under_test", ROOT / rel)
        module = importlib.util.module_from_spec(spec)
        stub = types.ModuleType("klayout")
        stub.db = types.ModuleType("klayout.db")
        stub.db.__version__ = "0.30.13"
        stub.db.SaveLayoutOptions = types.SimpleNamespace
        with mock.patch.dict(sys.modules, {"klayout": stub, "klayout.db": stub.db}), \
                mock.patch.object(sys, "path", list(sys.path)):
            spec.loader.exec_module(module)
        self.assertIs(module.delivery, delivery)
        return module

    def broker(self, on=True):
        env = dict(self.tree.env, LAYOUT_DELIVERY_KLT=" ".join(FAKE_KLT)) if on else {"PATH": "/usr/bin:/bin"}
        return mock.patch.dict("os.environ", env, clear=True)

    def assert_delivered(self, name, write_to_tree, write_to_scratch):
        tracked = self.tree.root / delivery.selected(name).spec["tracked"]
        before = tracked.read_bytes()
        with self.broker(False), contextlib.redirect_stdout(io.StringIO()):
            out = write_to_scratch()
            self.assertEqual(delivery.unwrapped(out.read_bytes()), self.big)
            with self.assertRaises((delivery.DeliveryError, SystemExit)):
                write_to_tree()                                   # over the limit and no broker: refused
        self.assertEqual((self.tree.calls(), self.tree.manifests(), tracked.read_bytes()), ([], [], before))
        with self.broker(), contextlib.redirect_stdout(io.StringIO()):
            write_to_tree()
        held = delivery.selected(name)
        self.assertEqual((held.source, held.sha256, tracked.read_bytes()), ("store", sha(self.big), before))
        self.assertEqual((self.tree.store / sha(self.big)).read_bytes(), self.big)

    def test_compact_macro(self):
        writer = self.load("layout/compact_macro/generate.py")
        writer.build = lambda keep_unfilled=None: {"compact_macro.gds": self.big, "compact_macro.lef": b"new lef",
                                                   "macro_manifest.json": b"{}"}
        home = self.tree.root / "layout/compact_macro"
        self.assert_delivered(MACRO, lambda: writer.main(["--output", str(home)]),
                              lambda: writer.main(["--output", str(self.scratch)]) or self.scratch / "compact_macro.gds.gz")
        self.assertEqual((home / "compact_macro.lef").read_bytes(), b"new lef")

    def test_compact_macro_refused_delivery_leaves_the_other_views(self):
        writer = self.load("layout/compact_macro/generate.py")
        writer.build = lambda keep_unfilled=None: {"compact_macro.gds": self.big, "compact_macro.lef": b"new lef",
                                                   "macro_manifest.json": b"{}"}
        with self.broker(False), self.assertRaisesRegex(SystemExit, "NOT DELIVERED"):
            writer.main(["--output", str(self.tree.root / "layout/compact_macro")])
        self.assertFalse((self.tree.root / "layout/compact_macro/compact_macro.lef").exists())

    def test_compact_periphery(self):
        writer = self.load("layout/compact_macro_periphery/generate.py")
        builder = types.SimpleNamespace(layout=types.SimpleNamespace(
            write=lambda path, options: Path(path).write_bytes(self.big)))
        home = self.tree.root / "layout/compact_macro_periphery"

        def scratch():
            writer.write(builder, self.scratch / "compact_periphery.gds.gz")
            writer.write(builder, home / "compact_word_driver.gds.gz", "compact_word_driver")   # a block, not the layout
            return self.scratch / "compact_periphery.gds.gz"

        self.assert_delivered(PERIPHERY, lambda: writer.write(builder, home / "compact_periphery.gds.gz"), scratch)

    def test_density_fill(self):
        writer = self.load("layout/array_32x32/density/build.py")
        writer.publish = lambda source, filled, scratch, output: output.write_bytes(self.big)
        writer.digest = lambda path: writer.FILL_SHA
        source = self.scratch / "unfilled.gds"
        source.write_bytes(b"unfilled")

        def build(*extra):
            argv = ["build.py", "--input", str(source), "--output", str(self.scratch / "filled.gds"),
                    "--fill-script", str(source), *extra]
            fill = types.SimpleNamespace(run=lambda *args, **kwargs: None)      # the fill generator itself
            with mock.patch.object(sys, "argv", argv), mock.patch.object(writer, "subprocess", fill):
                writer.main()
            return self.scratch / "filled.gds"

        self.assert_delivered("layout/array_32x32/density/array_32x32.gds", lambda: build("--deliver"), build)

    def test_antifuse_macro(self):
        writer = self.load("layout/antifuse_macro/generate.py")
        writer.write_gds = lambda layout, path: Path(path).write_bytes(self.big)
        name = "layout/antifuse_macro/antifuse_macro.gds"
        self.assert_delivered(name, lambda: writer.write_stream(None, self.tree.root / name),
                              lambda: writer.write_stream(None, self.scratch / "antifuse_macro.gds")
                              or self.scratch / "antifuse_macro.gds")


class RevisionAndIdentity(unittest.TestCase):
    def setUp(self):
        self.tree = Tree(self)
        self.data, self.sel = self.tree.stored()

    def test_the_entry_is_the_uncompressed_stream_at_its_tree_path(self):
        entries = json.loads(self.sel.manifest.read_text())["entries"]
        self.assertEqual(len(entries), 1)
        self.assertEqual((entries[0]["name"], entries[0]["media_type"], entries[0]["size"], entries[0]["sha256"]),
                         (PERIPHERY, "application/x-gdsii", len(self.data), sha(self.data)))
        self.assertEqual(cam.check_text(self.sel.manifest.read_text()), [])     # the existing manifest check
        self.tree.commit("stored revision")
        texts = {path: path.read_text() for path in self.tree.manifests()}
        self.assertEqual(cam.check_no_tracked_bytes(texts, self.tree.root), [])

    def test_the_summary_gives_revision_pins_command_and_checks(self):
        summary = json.loads(delivery.summary_path(self.sel.manifest).read_text())
        head = self.tree.git("rev-parse", "HEAD").strip()
        self.assertEqual(summary["design_revision"], head)
        self.assertEqual(summary["tools"], {"klayout": "0.30.13"})
        self.assertEqual(summary["pdk"], {"open_pdks": "f6" * 20})
        self.assertEqual(summary["command"], "generate.py --output layout/x")
        self.assertEqual([row["record"] for row in summary["checks"]],
                         [item["file"] for item in self.sel.spec["records"]])
        self.assertEqual((summary["name"], summary["sha256"], summary["size"]), (PERIPHERY, sha(self.data), len(self.data)))

    def test_each_revision_gets_its_own_manifest_and_none_is_rewritten(self):
        first = {path: path.read_bytes() for path in (self.sel.manifest, delivery.summary_path(self.sel.manifest))}
        later = datetime.datetime(2027, 6, 1, tzinfo=datetime.timezone.utc)
        newer = stream(delivery.LIMIT_BYTES + 2, b"\x01")
        self.assertEqual(self.tree.deliver(PERIPHERY, newer, now=later), "store")
        self.assertEqual(len(self.tree.manifests()), 2)
        for path, data in first.items():
            self.assertEqual(path.read_bytes(), data)
        with self.assertRaisesRegex(delivery.DeliveryError, "append-only"):
            self.tree.deliver(PERIPHERY, stream(delivery.LIMIT_BYTES + 3, b"\x02"), now=later)
        self.assertEqual(delivery.selected(PERIPHERY, self.tree.root).sha256, sha(newer))
        self.tree.cite(PERIPHERY)
        self.assertEqual([p for p in delivery.check(self.tree.root) if "README" not in p], [])

    def refused(self, message):
        """No reading of the selection yields bytes, though an older file is still tracked."""
        tracked = self.tree.root / self.sel.spec["tracked"]
        self.assertEqual(gzip.decompress(tracked.read_bytes()), OLD)
        calls = self.tree.calls()
        for read in (delivery.selected, delivery.delivered_bytes, delivery.delivered_path, delivery.custody,
                     delivery.check_records):
            with self.subTest(read=read.__name__), self.assertRaisesRegex(delivery.SelectionError, message):
                read(PERIPHERY, self.tree.root)
        self.assertTrue(any(PERIPHERY in line for line in delivery.check(self.tree.root)))
        self.assertEqual(self.tree.calls(), calls)                   # no fetch or verify was even tried

    def test_a_missing_manifest_or_entry(self):
        self.tree.edit_manifest(self.sel, lambda entries: entries.clear())
        self.refused("no entry for this layout")
        self.sel.manifest.unlink()
        self.refused("is missing")

    def test_an_ambiguous_entry(self):
        self.tree.edit_manifest(self.sel, lambda entries: entries.append(dict(entries[0])))
        self.refused("ambiguous")

    def test_a_wrong_path_entry(self):
        for name in (PERIPHERY + ".gz", "compact_periphery.gds", MACRO):
            self.tree.edit_manifest(self.sel, lambda entries: entries[0].update(name=name))
            self.refused("not under the layout's path")

    def test_a_stale_entry(self):
        older = self.sel.manifest
        newer = stream(delivery.LIMIT_BYTES + 2, b"\x01")
        self.tree.deliver(PERIPHERY, newer, now=datetime.datetime(2027, 6, 1, tzinfo=datetime.timezone.utc))
        doc = self.tree.read_json(delivery.SELECTION)
        doc["layouts"][PERIPHERY]["selected"]["manifest"] = f"{delivery.MANIFESTS}/{older.name}"
        self.tree.write_json(delivery.SELECTION, doc)
        self.refused("is stale")

    def test_a_missing_or_disagreeing_summary(self):
        path = delivery.summary_path(self.sel.manifest)
        summary = json.loads(path.read_text())
        for key, value in (("sha256", sha(OLD)), ("name", MACRO), ("design_revision", "0" * 40), ("command", ""),
                           ("checks", []), ("tools", {}), ("pdk", {})):
            path.write_text(json.dumps(dict(summary, **{key: value})))
            with self.subTest(key=key), self.assertRaises(delivery.SelectionError):
                delivery.selected(PERIPHERY, self.tree.root)
        path.unlink()
        self.refused("no readable summary")


class ReproducibilityAndRecords(unittest.TestCase):
    """Hosted CI: no broker, no store, no delivered file."""

    def setUp(self):
        self.tree = Tree(self)
        self.streams = {}
        for index, name in enumerate(delivery.names(self.tree.root)):
            self.streams[name], _ = self.tree.stored(name, stream(delivery.LIMIT_BYTES + 1 + index, bytes([index])))
        for held in self.tree.store.iterdir():
            held.unlink()
        self.hosted = mock.patch.dict("os.environ", {"PATH": "/usr/bin:/bin"}, clear=True)
        self.hosted.start()
        self.addCleanup(self.hosted.stop)

    def test_all_four_outputs(self):
        self.assertEqual(len(self.streams), 4)
        for name, data in self.streams.items():
            with self.subTest(name=name):
                sel = delivery.selected(name, self.tree.root)
                sel.require(data)                                          # the regenerated GDS
                self.assertEqual(delivery.check_records(name, self.tree.root), [])
                for changed in (data[:-1] + bytes([data[-1] ^ 1]), data + b"\x00", data[:-1]):
                    with self.assertRaises(delivery.Mismatch):
                        sel.require(changed)
                for item in sel.spec["records"]:
                    kept = (self.tree.root / item["file"]).read_bytes()
                    doc, at = self.tree.read_json(item["file"]), None
                    at = doc
                    for key in item["field"][:-1]:
                        at = at[key.replace("{stream}", sel.stream)]
                    at[item["field"][-1].replace("{stream}", sel.stream)] = item.get("prefix", "") + sha(OLD)
                    self.tree.write_json(item["file"], doc)
                    problems = delivery.check_records(name, self.tree.root)
                    self.assertEqual(len(problems), 1, problems)
                    self.assertIn(item["file"], problems[0])
                    (self.tree.root / item["file"]).write_bytes(kept)

    def test_the_command_line_compares_a_regenerated_file(self):
        rebuilt = self.tree.root.parent / "rebuilt.gds"
        with mock.patch.object(delivery, "ROOT", self.tree.root):
            rebuilt.write_bytes(self.streams[MACRO])
            self.assertEqual(cli("compare", MACRO, str(rebuilt)), 0)
            rebuilt.write_bytes(self.streams[MACRO][:-1] + b"\x7f")
            self.assertEqual(cli("compare", MACRO, str(rebuilt)), 1)
            self.assertEqual(cli("source", MACRO), 0)

    def test_a_stored_periphery_is_recorded_under_its_entry_name(self):
        manifest = self.tree.read_json("layout/compact_macro/macro_manifest.json")
        self.assertEqual(manifest["inputs_sha256"][PERIPHERY], sha(self.streams[PERIPHERY]))

    def test_a_record_of_the_older_tracked_file_fails(self):
        doc = self.tree.read_json("layout/compact_macro_periphery/measurements.json")
        doc["gds_sha256"] = sha(OLD)
        self.tree.write_json("layout/compact_macro_periphery/measurements.json", doc)
        self.assertEqual(len(delivery.check_records(PERIPHERY, self.tree.root)), 1)


class TodaysTree(unittest.TestCase):
    def test_every_selection_policy_and_record_holds(self):
        self.assertEqual(delivery.check(), [])
        self.assertEqual({delivery.selected(name).source for name in delivery.names()}, {"git"})

    def test_git_revisions_keep_their_gzip_digests(self):
        for name, record, key in ((MACRO, "layout/compact_macro/drc/drc.json", "input_sha256"),
                                  (PERIPHERY, "layout/compact_macro_periphery/drc/drc.json", "input_sha256"),
                                  (PERIPHERY, "layout/compact_macro_periphery/lvs/result.json", "layout_sha256")):
            sel = delivery.selected(name)
            cited = json.loads((ROOT / record).read_text())[key]
            self.assertEqual(cited, sha(sel.tracked.read_bytes()))
            self.assertNotEqual(cited, sel.sha256)

    def test_the_four_layouts_over_the_limit_are_the_pinned_ones(self):
        kept = json.loads((ROOT / delivery.SELECTION).read_text())["grandfathered"]
        self.assertEqual(sorted(kept), sorted(delivery.selected(name).stream for name in delivery.names()))
        for name in delivery.names():
            sel = delivery.selected(name)
            self.assertGreater(sel.size, delivery.LIMIT_BYTES)
            self.assertEqual(kept[sel.stream], sel.sha256)


class Custody(unittest.TestCase):
    def setUp(self):
        self.tree = Tree(self)
        self.data, self.sel = self.tree.stored()

    def custody(self, **env):
        return delivery.custody(PERIPHERY, self.tree.root, klt=FAKE_KLT, env=dict(self.tree.env, **env))

    def test_broker_backed_verify_reports_ok_for_this_output(self):
        self.assertEqual(self.custody()["status"], "ok")
        verify = self.tree.calls()[-1]
        self.assertEqual(verify[:3], ["artifact", "verify", str(self.sel.manifest)])
        self.assertNotIn("--local", verify)

    def test_a_git_revision_is_the_tracked_file(self):
        self.assertEqual(delivery.custody(MACRO, self.tree.root, klt=FAKE_KLT, env={})["source"], "git")

    def test_the_broker_refuses(self):
        with self.assertRaisesRegex(delivery.CustodyError, "exited 1"):
            self.custody(FAKE_KLT_FAULT="refuse")

    def test_a_verify_that_did_not_exit_cleanly(self):
        with self.assertRaisesRegex(delivery.CustodyError, "exited 1 and reported 'ok'"):
            self.custody(FAKE_KLT_FAULT="ok-then-fail")

    def test_no_broker(self):
        with self.assertRaisesRegex(delivery.CustodyError, "KLT_ARTIFACT_BROKER is unset"):
            delivery.custody(PERIPHERY, self.tree.root, klt=FAKE_KLT, env={"PATH": "/usr/bin:/bin"})

    def test_missing_bytes(self):
        (self.tree.store / self.sel.sha256).unlink()
        with self.assertRaisesRegex(delivery.CustodyError, "exited 3 and reported 'missing'"):
            self.custody()

    def test_mismatched_bytes(self):
        (self.tree.store / self.sel.sha256).write_bytes(self.data[:-1] + b"\x01")
        with self.assertRaisesRegex(delivery.CustodyError, "reported 'hash_mismatch'"):
            self.custody()

    def test_only_another_entry_is_ok(self):
        other = b"some other stored object"
        (self.tree.store / sha(other)).write_bytes(other)
        self.tree.edit_manifest(self.sel, lambda entries: entries.append(
            dict(entries[0], name="report.json", sha256=sha(other), size=len(other),
                 uri=entries[0]["uri"][:-64] + sha(other))))
        self.assertEqual(self.custody()["status"], "ok")
        (self.tree.store / self.sel.sha256).unlink()
        with self.assertRaisesRegex(delivery.CustodyError, "reported 'missing'"):
            self.custody()
        (self.tree.store / self.sel.sha256).write_bytes(self.data)
        with self.assertRaisesRegex(delivery.CustodyError, "0 rows for this output"):
            self.custody(FAKE_KLT_FAULT="drop-row")

    def test_nothing_short_of_the_broker_counts(self):
        """Schema, summary, regenerated digest, records and public copy all hold; custody still fails."""
        (self.tree.store / self.sel.sha256).unlink()
        self.assertEqual(cam.check_text(self.sel.manifest.read_text()), [])
        self.sel.require(self.data)
        self.assertEqual(delivery.check_records(PERIPHERY, self.tree.root), [])
        delivery.verify_asset(PERIPHERY, gzip.compress(self.data), self.tree.root)
        with self.assertRaises(delivery.CustodyError):
            self.custody()
        with self.assertRaisesRegex(delivery.CustodyError, "exited 0"):
            self.custody(FAKE_KLT_FAULT="local-report")                   # a --local style answer


class DeliveredBytes(unittest.TestCase):
    def setUp(self):
        self.tree = Tree(self)
        self.data, self.sel = self.tree.stored()

    def read(self, reader=None, **env):
        return (reader or delivery.delivered_bytes)(PERIPHERY, self.tree.root, klt=FAKE_KLT,
                                                    env=dict(self.tree.env, **env))

    def test_the_selected_entry_is_fetched_with_klt_artifact_get(self):
        self.assertEqual(self.read(), self.data)
        get = self.tree.calls()[-1]
        self.assertEqual(get[:3], ["artifact", "get", f"{self.sel.manifest}#{self.sel.sha256}"])
        path = self.read(delivery.delivered_path)
        self.assertEqual((path.name, path.read_bytes()), ("compact_periphery.gds", self.data))
        self.assertNotEqual(path, self.tree.root / self.sel.spec["tracked"])

    def test_a_git_revision_is_read_from_its_tracked_file_and_re_hashed(self):
        tracked = self.tree.root / "layout/compact_macro/compact_macro.gds.gz"
        self.assertEqual(delivery.delivered_path(MACRO, self.tree.root, env={}), tracked)
        self.assertEqual(delivery.delivered_bytes(MACRO, self.tree.root, env={}), OLD)
        tracked.write_bytes(gzip.compress(OLD + b"\x00", mtime=0))
        with self.assertRaises(delivery.Mismatch):
            delivery.delivered_bytes(MACRO, self.tree.root, env={})
        tracked.unlink()
        with self.assertRaises(delivery.FetchError):
            delivery.delivered_path(MACRO, self.tree.root, env={})

    def stops(self, error, **env):
        """Each reader raises, and never hands back the older tracked stream."""
        for reader in (delivery.delivered_bytes, delivery.delivered_path):
            with self.subTest(reader=reader.__name__), self.assertRaises(error):
                self.read(reader, **env)

    def test_a_failed_fetch_stops_the_check(self):
        self.stops(delivery.FetchError, FAKE_KLT_FAULT="refuse")
        self.stops(delivery.FetchError, KLT_ARTIFACT_BROKER="")
        (self.tree.store / self.sel.sha256).unlink()
        self.stops(delivery.FetchError)

    def test_an_integrity_failure_stops_the_check(self):
        self.stops(delivery.Mismatch, FAKE_KLT_FAULT="write-wrong")      # klt says verified; the bytes are not
        (self.tree.store / self.sel.sha256).write_bytes(self.data[:-1] + b"\x01")
        self.stops(delivery.FetchError)                                   # klt refuses to write them

    def test_without_a_broker_a_rebuilt_stream_counts_only_as_the_selected_revision(self):
        hosted, before = {"PATH": "/usr/bin:/bin"}, len(self.tree.calls())
        for reader in (delivery.delivered_bytes, lambda *a, **k: delivery.delivered_path(*a, **k).read_bytes()):
            read = lambda rebuild: reader(PERIPHERY, self.tree.root, klt=FAKE_KLT, env=hosted, rebuild=rebuild)  # noqa: E731
            self.assertEqual(read(lambda: self.data), self.data)
            for other in (self.data[:-1] + b"\1", self.data + b"\0", gzip.compress(self.data)):
                with self.assertRaisesRegex(delivery.Mismatch, "the rebuilt stream"):
                    read(lambda: other)
            with self.assertRaises(delivery.FetchError):
                read(None)
        self.assertEqual(len(self.tree.calls()), before)                 # nothing asked of the store

    def test_with_a_broker_the_stream_is_fetched_and_never_rebuilt(self):
        def rebuild():
            raise AssertionError("a broker is configured: the delivered bytes are fetched")
        read = lambda **env: delivery.delivered_bytes(PERIPHERY, self.tree.root, klt=FAKE_KLT,  # noqa: E731
                                                      env=dict(self.tree.env, **env), rebuild=rebuild)
        self.assertEqual(read(), self.data)
        self.assertEqual(self.tree.calls()[-1][:2], ["artifact", "get"])
        for fault in ("refuse", "write-wrong"):
            with self.subTest(fault=fault), self.assertRaises(delivery.DeliveryError):
                read(FAKE_KLT_FAULT=fault)

    def test_a_tracked_revision_is_never_rebuilt(self):
        def rebuild():
            raise AssertionError("the tracked file is the delivered revision")
        for env in ({"PATH": "/usr/bin:/bin"}, self.tree.env):
            self.assertEqual(delivery.delivered_bytes(MACRO, self.tree.root, env=env, rebuild=rebuild), OLD)

    def test_what_a_run_can_read(self):
        hosted = {"PATH": "/usr/bin:/bin"}
        self.assertTrue(delivery.readable(MACRO, self.tree.root, hosted))          # a tracked revision
        self.assertFalse(delivery.readable(PERIPHERY, self.tree.root, hosted))     # store-held, no broker
        self.assertTrue(delivery.readable(PERIPHERY, self.tree.root, self.tree.env))

    def test_the_command_line_fetch_fails_closed(self):
        out = self.tree.root.parent / "fetched.gds"
        with mock.patch.object(delivery, "ROOT", self.tree.root), \
                mock.patch.dict("os.environ", dict(self.tree.env, LAYOUT_DELIVERY_KLT=" ".join(FAKE_KLT))):
            self.assertEqual(cli("fetch", PERIPHERY, "-o", str(out)), 0)
            self.assertEqual(out.read_bytes(), self.data)
            self.assertEqual(cli("custody", PERIPHERY), 0)
            out.unlink()
            with mock.patch.dict("os.environ", {"FAKE_KLT_FAULT": "write-wrong"}):
                self.assertEqual(cli("fetch", PERIPHERY, "-o", str(out)), 1)
            self.assertFalse(out.exists())


class AntifuseMacroVerify(unittest.TestCase):
    """layout/antifuse_macro/verify.py checks the delivered default variant, never a regenerated one."""

    def setUp(self):
        self.tree = Tree(self)
        self.name = "layout/antifuse_macro/antifuse_macro.gds"
        spec = importlib.util.spec_from_file_location("antifuse_verify_under_test", ROOT / "layout/antifuse_macro/verify.py")
        self.verify = importlib.util.module_from_spec(spec)
        stub = types.ModuleType("klayout")
        stub.db = types.ModuleType("klayout.db")
        with mock.patch.dict(sys.modules, {"klayout": stub, "klayout.db": stub.db}), \
                mock.patch.object(sys, "path", list(sys.path)):
            spec.loader.exec_module(self.verify)
        self.assertIs(self.verify.gen.delivery, delivery)
        self.verify.gen.generate_macro = mock.Mock(side_effect=AssertionError("regenerated"))
        for patch in (mock.patch.object(delivery, "ROOT", self.tree.root),
                      mock.patch.dict("os.environ", dict(self.tree.env, LAYOUT_DELIVERY_KLT=" ".join(FAKE_KLT)))):
            patch.start()
            self.addCleanup(patch.stop)
        self.work = self.tree.root.parent / "work"
        self.work.mkdir()

    def test_a_tracked_stream_is_checked_where_it_is(self):
        self.assertEqual(self.verify.delivered_views(self.work), self.tree.root / "layout/antifuse_macro")
        self.assertEqual(self.tree.calls(), [])

    def test_a_store_held_stream_is_fetched_beside_the_committed_views(self):
        data, _ = self.tree.stored(self.name)
        views = self.verify.delivered_views(self.work)
        self.assertEqual((views / "antifuse_macro.gds").read_bytes(), data)
        self.assertEqual((views / "antifuse_macro.cdl").read_bytes(),
                         (ROOT / "layout/antifuse_macro/antifuse_macro.cdl").read_bytes())
        self.assertEqual(self.tree.calls()[-1][:2], ["artifact", "get"])

    def test_a_failed_fetch_stops_the_run_without_regenerating(self):
        _, held = self.tree.stored(self.name)
        (self.tree.store / held.sha256).unlink()
        with self.assertRaises(delivery.FetchError):
            self.verify.verify_variant("array_32x32", skip_lvs=True)
        (self.tree.root / held.spec["tracked"]).unlink()              # nor when no tracked stream is left
        pin = dict(held.spec["selected"], source="git")
        pin.pop("manifest")
        doc = self.tree.read_json(delivery.SELECTION)
        doc["layouts"][self.name]["selected"] = pin
        self.tree.write_json(delivery.SELECTION, doc)
        with self.assertRaises(delivery.FetchError):
            self.verify.verify_variant("array_32x32", skip_lvs=True)
        self.verify.gen.generate_macro.assert_not_called()


class HostedStreamTests(unittest.TestCase):
    """The tests that replay a store-held macro: skipped by name where there is no broker, so hosted CI
    neither fails on them nor reads an older tracked stream, and run wherever the bytes can be fetched.
    The regeneration comparison, and the tests whose only stored stream is the periphery input (which
    a run without a broker regenerates and verifies), are never skipped for it."""

    def load(self, test_file):
        spec = importlib.util.spec_from_file_location("stream_tests_under_test", ROOT / "tests" / test_file)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        return module

    REPLAYS = {"test_delivered_stream_is_connected", "test_lef_edits_that_open_routing_are_refused",
               "test_views", "test_damaged_streams_are_refused"}

    def skipped(self, test_file, case, env):
        """The tests of ``case`` that a run with ``env`` skips for want of a broker."""
        with mock.patch.dict("os.environ", env, clear=True):
            cls = getattr(self.load(test_file), case)
        if getattr(cls, "__unittest_skip_why__", None) == delivery.NEEDS_BROKER:
            return {name for name in dir(cls) if name.startswith("test_")}
        return {name for name in dir(cls) if name.startswith("test_")
                and getattr(getattr(cls, name), "__unittest_skip_why__", None) == delivery.NEEDS_BROKER}

    def test_skipped_without_a_broker_and_not_with_one(self):
        tree = Tree(self)
        hosted = {"PATH": "/usr/bin:/bin"}
        interface = ("test_compact_macro_periphery_interface.py", "DamagedInterface")
        assembly = ("test_compact_macro_assembly.py", "Stream")
        with mock.patch.object(delivery, "ROOT", tree.root):
            for env in (hosted, tree.env):                        # every layout tracked: never this skip
                self.assertEqual((self.skipped(*interface, env), self.skipped(*assembly, env)), (set(), set()))
            tree.stored(PERIPHERY)                                # the macro's input moves to the store
            for env in (hosted, tree.env):
                self.assertEqual((self.skipped(*interface, env), self.skipped(*assembly, env)), (set(), set()))
            tree.stored(MACRO)                                    # and then the macro itself
            self.assertEqual(self.skipped(*assembly, hosted), self.REPLAYS)
            self.assertEqual(self.skipped(*assembly, tree.env), set())
            self.assertEqual(self.skipped(*interface, hosted), set())

    def test_hosted_ci_accepts_exactly_this_skip(self):
        workflow = (ROOT / ".github/workflows/ci.yml").read_text()
        self.assertIn("grep -v 'held in the artifact store'", workflow)
        self.assertIn("held in the artifact store", delivery.NEEDS_BROKER)


class HresCoverage(unittest.TestCase):
    """scripts/check_hres_coverage.py for a store-held layout. klayout is replaced: what is tested is
    which bytes are counted, not the counting."""

    def setUp(self):
        self.tree = Tree(self)
        self.data, self.sel = self.tree.stored()
        stub = types.ModuleType("klayout")
        stub.db = types.ModuleType("klayout.db")
        spec = importlib.util.spec_from_file_location("hres_coverage_under_test", ROOT / "scripts/check_hres_coverage.py")
        self.hres = importlib.util.module_from_spec(spec)
        with mock.patch.dict(sys.modules, {"klayout": stub, "klayout.db": stub.db}):
            spec.loader.exec_module(self.hres)
        self.assertIs(self.hres.delivery, delivery)
        selection = mock.patch.object(delivery, "ROOT", self.tree.root)
        selection.start()
        self.addCleanup(selection.stop)
        self.counts = {"bodies": 3, "selected": 3, "bare": 0}
        self.row = {PERIPHERY: {"sha256": self.sel.sha256, **self.counts}}

    def test_hosted_a_row_stands_only_for_the_revision_it_was_counted_on(self):
        with mock.patch.dict("os.environ", {"PATH": "/usr/bin:/bin"}, clear=True):
            for recorded in ({}, {PERIPHERY: {"sha256": sha(OLD), **self.counts}}):
                rows, failures = self.hres.held_in_store(recorded, False)
                self.assertEqual((rows, len(failures)), ({}, 1))
            self.assertEqual(self.hres.held_in_store(self.row, False), (self.row, []))
        self.assertEqual([call[1] for call in self.tree.calls()], ["put"])          # nothing was fetched

    def test_a_broker_runner_counts_the_fetched_bytes(self):
        seen = []

        def count(path):
            seen.append(path.read_bytes())
            return dict(self.counts)

        with mock.patch.dict("os.environ", dict(self.tree.env, LAYOUT_DELIVERY_KLT=" ".join(FAKE_KLT))):
            self.assertEqual(self.hres.held_in_store({}, True, count), (self.row, []))
            self.assertEqual(seen, [self.data])
            (self.tree.store / self.sel.sha256).unlink()
            with self.assertRaises(delivery.FetchError):                            # the recorded row does not stand in
                self.hres.held_in_store(self.row, True, count)


class PublicAccess(unittest.TestCase):
    def setUp(self):
        self.tree = Tree(self)
        self.data, self.sel = self.tree.stored()
        self.asset = self.sel.summary["public_asset"]
        self.readme = self.tree.root / self.sel.spec["readme"]

    def test_the_summary_names_a_release_asset_with_the_entry_digest(self):
        self.assertEqual(self.asset, {"url": f"{delivery.RELEASES}{self.sel.manifest.name[:-14]}/compact_periphery.gds.gz",
                                      "compression": "gzip", "sha256": sha(self.data)})

    def test_the_download_is_verified_uncompressed(self):
        delivery.verify_asset(PERIPHERY, gzip.compress(self.data), self.tree.root)
        delivery.verify_asset(PERIPHERY, self.data, self.tree.root)
        for wrong in (gzip.compress(self.data[:-1] + b"\x01"), gzip.compress(OLD), self.data + b"\x00"):
            with self.assertRaises(delivery.Mismatch):
                delivery.verify_asset(PERIPHERY, wrong, self.tree.root)

    def test_the_readme_and_previews_must_point_at_the_asset(self):
        problems = delivery.check_public(PERIPHERY, self.tree.root)
        self.assertEqual(len(problems), 2, problems)                      # no link, no digest
        self.assertTrue(any(PERIPHERY in line for line in delivery.check(self.tree.root)))
        self.readme.write_text(f"[GDS]({self.asset['url']}), uncompressed SHA-256 `{sha(self.data)}`\n")
        self.assertEqual(delivery.check_public(PERIPHERY, self.tree.root), [])
        self.assertEqual(delivery.check(self.tree.root), [])
        doc = self.tree.read_json(delivery.SELECTION)
        doc["layouts"][PERIPHERY]["previews"] = [".github/workflows/layout-preview.yml"]
        self.tree.write_json(delivery.SELECTION, doc)
        preview = self.tree.root / ".github/workflows/layout-preview.yml"
        preview.parent.mkdir(parents=True)
        preview.write_text("run: render layout/compact_macro_periphery/compact_periphery.gds.gz\n")
        self.assertEqual(len(delivery.check_public(PERIPHERY, self.tree.root)), 1)
        preview.write_text(f"run: curl -fsSLO {self.asset['url']}\n")
        self.assertEqual(delivery.check_public(PERIPHERY, self.tree.root), [])
        self.assertEqual(delivery.check_public(MACRO, self.tree.root), [])         # a git revision links its file

    def test_the_command_line_downloads_and_verifies_every_stored_layout(self):
        with mock.patch.object(delivery, "ROOT", self.tree.root), \
                mock.patch.object(delivery, "urlopen") as urlopen:
            urlopen.return_value.__enter__.return_value.read.return_value = gzip.compress(self.data)
            self.assertEqual(cli("verify-asset"), 0)
            urlopen.assert_called_once_with(self.asset["url"], timeout=120)
            urlopen.return_value.__enter__.return_value.read.return_value = gzip.compress(OLD)
            self.assertEqual(cli("verify-asset"), 1)
        with self.assertRaises(delivery.DeliveryError):
            delivery.download("https://example.invalid/compact_periphery.gds.gz")

    def test_a_summary_without_this_repository_s_asset_fails(self):
        path = delivery.summary_path(self.sel.manifest)
        summary = json.loads(path.read_text())
        for asset in (None, dict(self.asset, url="https://example.invalid/x.gds.gz"), dict(self.asset, sha256=sha(OLD))):
            path.write_text(json.dumps(dict(summary, public_asset=asset)))
            self.assertEqual(len(delivery.check_public(PERIPHERY, self.tree.root)), 1)


if __name__ == "__main__":
    unittest.main()
