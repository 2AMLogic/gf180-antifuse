"""Where a large layout's delivered revision lives (issue #1033): layout/delivery.py.

Fixtures only: a scratch git tree, synthetic streams and a stand-in for ``klt artifact`` over a
directory (tests/fixtures/layout_delivery/fake_klt.py). They show what the code does with the
answers klt documents. They do not establish custody of anything: only a broker-backed run does.
"""
import bz2
import contextlib
import datetime
import gzip
import importlib.util
import io
import json
import lzma
import os
import random
import sys
import threading
import time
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
from layout_delivery_fixture import FAKE_KLT, MACRO, OLD, PERIPHERY, MixedCheckout, Tree, sha, stream  # noqa: E402


DENSITY = "layout/array_32x32/density/array_32x32.gds"
# The layouts over the limit that were in Git on 2027-01-01, at their uncompressed SHA-256 on that day.
PINNED = {
    "layout/antifuse_macro/antifuse_macro.gds": "67695923e06bd5c1bee34e08e556b36fffbff0451ff8f785ae4776fe484f0278",
    "layout/array_32x32/density/array_32x32.gds.gz": "a264fc6d555dc470fa89b643e83116a61f8fbd443cf2bccb77b233cadfc454ec",
    "layout/compact_macro/compact_macro.gds.gz": "9800a9aa99a68b380634a656eca23f98d6ae64f4771609fbe29b7481814c45e2",
    "layout/compact_macro_periphery/compact_periphery.gds.gz":
        "bd96627ad1fd81ed103c29681f3ec0c87a5a1de75a35abcc4b0244d710ec1d34",
}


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

    def test_every_name_of_an_oversize_layout_is_refused(self):
        """Any usual extension in any case, and ``split`` parts whatever their suffix."""
        data = stream(delivery.LIMIT_BYTES + 1)
        whole = {"new.GDS.gz": gzip.compress(data), "new.gds.GZ": gzip.compress(data), "new.gdsii": data,
                 "new.gds2": data, "new.Gds": data, "new.OASIS": data, "new.oas.gz": gzip.compress(data)}
        parts = ["new.gds.aaa", "new.gds.aab", "new.gds.gz.aaaa", "new.gdsaa", "new.gdsii.gz-00", "new.GDS.part",
                 "new.gds.00001", "new.gds.gz.gz", "new.OAS.ZIP", "parts.gds.d/x"]
        new = self.tree.root / "layout/new"
        for name, held in {**whole, **{part: b"part" for part in parts}}.items():
            (new / name).parent.mkdir(parents=True)
            (new / name).write_bytes(held)
            self.tree.git("add", "-A")
            problems = delivery.check_policy(self.tree.root)
            self.tree.git("rm", "-rfq", "layout/new")
            with self.subTest(name=name):
                self.assertEqual([line.split(": ")[0] for line in problems], [f"layout/new/{name}"])

    def problems_with(self, files):
        """The policy's answer for ``files`` (name: bytes) tracked together under layout/new."""
        new = self.tree.root / "layout/new"
        new.mkdir()
        for name, held in files.items():
            (new / name).write_bytes(held)
        self.tree.git("add", "-A")
        problems = delivery.check_policy(self.tree.root)
        self.tree.git("rm", "-rfq", "layout/new")
        return sorted(line.split(": ")[0].removeprefix("layout/new/") for line in problems)

    def test_a_part_named_as_a_whole_layout_is_refused(self):
        """Numbered before the extension, each part has a layout's name and is under the limit."""
        data, half = stream(delivery.LIMIT_BYTES + 1), delivery.LIMIT_BYTES // 2
        squeezed = gzip.compress(data)
        oasis = delivery.OASIS_MAGIC + b"\x01" + bytes(600) + b"\x02" + bytes(255)
        for name, parts in {"new.part{:03}.gds2": (data[:half], data[half:]),
                            "new{}.gds": (data[:half], data[half:2 * half], data[2 * half:]),
                            "new.part{:03}.gds.gz": (squeezed[:900], squeezed[900:]),
                            "new-{}.gds.gz": (gzip.compress(data[:half]), gzip.compress(data[half:])),
                            "new_{}.oas": (oasis[:400], oasis[400:])}.items():
            files = {name.format(index): part for index, part in enumerate(parts)}
            with self.subTest(name=name):
                self.assertEqual(self.problems_with(files), sorted(files))
        # A stream with something else behind its end, and a whole one.
        self.assertEqual(self.problems_with({"behind.gds": OLD + OLD, "whole.oas": oasis, "whole.gds": OLD,
                                             "padded.gds": OLD + bytes(2048)}), ["behind.gds"])

    def test_a_checksum_s_name_covers_only_a_checksum(self):
        data = stream(delivery.LIMIT_BYTES + 1)
        line = f"{sha(data)}  new.gds\n".encode()
        files = {"new.gds.gz.sha256": gzip.compress(data), "new.gds.sha256": data, "a.gds.sha256": line + b"more",
                 "b.gds.aa.sha256": b"part", "c.gds.sha256": line * 2, "d.gds.sha256": b""}
        self.assertEqual(self.problems_with(files), sorted(files))
        self.assertEqual(self.problems_with({"new.gds.gz.sha256": line, "new.gds.sha256": line[:64]}), [])

    def test_a_layout_under_another_name_is_refused(self):
        data = stream(delivery.LIMIT_BYTES + 1)
        nested = data
        for _ in range(delivery.WRAPPED_MAX + 2):
            nested = gzip.compress(nested)
        files = {"new.bin": data, "new.dat.gz": gzip.compress(data), "twice.bin.gz": gzip.compress(gzip.compress(data)),
                 "deep.bin": nested, "new.bin.bz2": bz2.compress(data), "new.bin.xz": lzma.compress(data),
                 "mixed.bin": gzip.compress(lzma.compress(data)), "small.bin": OLD,
                 "oasis": delivery.OASIS_MAGIC + bytes(600)}
        self.assertEqual(self.problems_with(files), sorted(files))

    def test_the_first_of_many_small_parts_is_refused_whatever_it_is_called(self):
        """However small the parts are: the first one begins as the layout or its compressed file does."""
        noise = random.Random(1033).randbytes(40_000)             # so that the parts hold compressed data
        data = delivery.unwrapped(gzip.compress(stream(delivery.LIMIT_BYTES + 1)[:4] + noise))
        for label, whole in {"raw": data, "gzip": gzip.compress(data), "twice": gzip.compress(gzip.compress(data)),
                             "bzip2": bz2.compress(data), "xz": lzma.compress(data),
                             "oasis": delivery.OASIS_MAGIC + noise}.items():
            for size in (1, 3, 12, 64, 4096):
                parts = {f"part-{index:03}": whole[index * size:][:size] for index in range(5)}
                with self.subTest(whole=label, size=size):
                    self.assertIn("part-000", self.problems_with(parts))

    def test_names_that_are_not_an_oversize_layout_are_accepted(self):
        new = self.tree.root / "layout/new"
        new.mkdir()
        for name in ("small.GDS", "small.gdsii"):
            (new / name).write_bytes(OLD)
        for name in ("gds_helpers.py", "gds.md", "new.cdl", "log.gz"):
            (new / name).write_bytes(b"small" * 2000)
        log = b"a deck's log\n" * 2000
        for name, held in {"real.log.gz": gzip.compress(log), "twice.log.gz": gzip.compress(gzip.compress(log)),
                           "cut.log.gz": gzip.compress(log)[:-9], "damaged.gz": b"\x1f\x8b" + bytes(40),
                           "log.bz2": bz2.compress(log), "log.xz": lzma.compress(log), "BZh": b"BZh is not bzip2",
                           "empty": b"", "empty.gz": gzip.compress(b""), "short": b"ok"}.items():
            (new / name).write_bytes(held)
        (new / "top.gds.lvs.sha256").write_text(f"{sha(OLD)}  top.gds\n")
        self.tree.commit("other files")
        self.assertEqual(delivery.check_policy(self.tree.root), [])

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

    def test_an_unchanged_git_revision_must_be_in_the_checkout(self):
        """Regenerating the selected bytes is no delivery of them: the tracked file must hold them."""
        self.assertEqual(self.tree.deliver(PERIPHERY, OLD), "unchanged")
        for held, error in ((gzip.compress(OLD[:-1] + b"\x01"), delivery.Mismatch),
                            (self.before[:-9], delivery.Mismatch), (None, delivery.FetchError)):
            self.tracked.unlink()
            if held:
                self.tracked.write_bytes(held)
            with self.subTest(held=held), self.assertRaises(error):
                self.tree.deliver(PERIPHERY, OLD)
            self.assertEqual(self.tracked.read_bytes() if held else self.tracked.exists(), held or False)

    def test_a_scratch_output_at_a_place_of_a_delivery_is_refused(self):
        self.tree.stored(MACRO)
        link, hard = self.tree.root.parent / "link.gds", self.tree.root.parent / "hard.gds"
        link.symlink_to(self.tracked)
        os.link(self.tracked, hard)
        manifest = delivery.selected(MACRO, self.tree.root).manifest
        for place, named in ((self.tracked, PERIPHERY), (self.tree.root / PERIPHERY, PERIPHERY),
                             (self.tracked.parent / "../compact_macro_periphery" / self.tracked.name, PERIPHERY),
                             (link, PERIPHERY), (hard, PERIPHERY), (self.tree.root / MACRO, MACRO),
                             (self.tree.root / delivery.SELECTION, "layout/delivered.json"),
                             (manifest, manifest.name), (manifest.with_name("new.summary.json"), "new.summary.json")):
            with self.subTest(place=place), self.assertRaisesRegex(delivery.DeliveryError, f"{named} is delivered"):
                delivery.scratch(place, self.tree.root)
        for free in (self.tree.root.parent / "scratch.gds", self.tracked.with_name("compact_word_driver.gds.gz")):
            self.assertEqual(delivery.scratch(free, self.tree.root), free)

    def test_no_scratch_output_writes_through_a_link(self):
        """A hard link to the selection, a manifest or a summary is refused, and one to any other file is
        replaced: the file it was linked to keeps its bytes."""
        self.tree.stored(MACRO)
        manifest = delivery.selected(MACRO, self.tree.root).manifest
        out = self.tree.root.parent / "out.gds"
        made = dict(command="generate.py", tools={"klayout": "x"}, root=self.tree.root)
        for place in (manifest, delivery.summary_path(manifest), self.tree.root / delivery.SELECTION):
            os.link(place, out)
            before = place.read_bytes()
            with self.subTest(place=place.name), mock.patch.object(delivery, "ROOT", self.tree.root):
                self.assertEqual(cli("fetch", PERIPHERY, "-o", str(out)), 1)
                for write in (lambda: delivery.write(PERIPHERY, OLD, out, **made),
                              lambda: delivery.write_scratch(out, OLD)):
                    with self.assertRaisesRegex(delivery.DeliveryError, f"{place.name} is delivered"):
                        write()
            self.assertEqual((place.read_bytes(), out.read_bytes()), (before, before))
            out.unlink()
        evidence = self.tree.root / "design/lib-pdk-root.sh"
        before = evidence.read_bytes()
        for link in (os.link, os.symlink):
            for write in (lambda: delivery.write(PERIPHERY, OLD, out, **made), lambda: cli("fetch", PERIPHERY, "-o", str(out))):
                link(evidence, out)
                with self.subTest(link=link.__name__), mock.patch.object(delivery, "ROOT", self.tree.root):
                    write()
                self.assertEqual((evidence.read_bytes(), out.read_bytes(), out.is_symlink()), (before, OLD, False))
                out.unlink()
        self.assertEqual([path.name for path in out.parent.iterdir() if path.is_file()], ["log"])

    def test_a_writer_aimed_at_another_layout_s_place_is_refused(self):
        other = self.tree.root / "layout/compact_macro/compact_macro.gds.gz"
        before = other.read_bytes()
        for place in (other, self.tree.root / MACRO):
            with self.assertRaisesRegex(delivery.DeliveryError, "is where layout/compact_macro/"):
                delivery.write(PERIPHERY, b"small", place, command="generate.py", tools={"klayout": "x"},
                               root=self.tree.root, klt=FAKE_KLT, env=self.tree.env)
        self.assertEqual((other.read_bytes(), (self.tree.root / MACRO).exists()), (before, False))

    def together(self, *deliveries):
        """Run the deliveries in threads that all finish their upload before any goes on. What each did."""
        uploaded, entry_for, outcomes = threading.Barrier(len(deliveries), timeout=60), delivery.entry_for, {}

        def wait(*args):
            entry = entry_for(*args)
            uploaded.wait()
            return entry

        def run(name, data):
            try:
                outcomes[data] = self.tree.deliver(name, data, now=datetime.datetime(2027, 6, 1))
            except delivery.DeliveryError as error:
                outcomes[data] = error

        publish = delivery.publish
        slow = lambda files: (time.sleep(0.2), publish(files))  # noqa: E731  (between its read and write)
        with mock.patch.object(delivery, "entry_for", wait), mock.patch.object(delivery, "publish", slow):
            threads = [threading.Thread(target=run, args=each) for each in deliveries]
            for thread in threads:
                thread.start()
            for thread in threads:
                thread.join()
        return [outcomes[data] for _, data in deliveries]

    def test_two_deliveries_of_one_name_leave_one_whole_revision(self):
        streams = [stream(delivery.LIMIT_BYTES + 1, fill) for fill in (b"\x01", b"\x02")]
        outcomes = self.together(*((PERIPHERY, data) for data in streams))
        self.assertEqual(sorted(str(done) == "store" for done in outcomes), [False, True], outcomes)
        refused = next(done for done in outcomes if done != "store")
        self.assertRegex(str(refused), "append-only")
        kept = sha(streams[outcomes.index("store")])
        self.assertEqual(delivery.selected(PERIPHERY, self.tree.root).sha256, kept)
        (manifest,) = self.tree.manifests()                      # the winner's pair, and no part of the other
        self.assertEqual([entry["sha256"] for entry in json.loads(manifest.read_text())["entries"]], [kept])
        self.assertEqual(sorted(path.name for path in manifest.parent.iterdir()),
                         sorted([manifest.name, delivery.summary_path(manifest).name]))

    def test_deliveries_of_two_layouts_keep_both_selections(self):
        streams = {PERIPHERY: stream(delivery.LIMIT_BYTES + 1, b"\x01"), MACRO: stream(delivery.LIMIT_BYTES + 1, b"\x02")}
        self.assertEqual(self.together(*streams.items()), ["store", "store"])
        for name, data in streams.items():
            self.assertEqual(delivery.selected(name, self.tree.root).sha256, sha(data))

    def test_a_selection_that_cannot_be_written_leaves_nothing(self):
        selection = (self.tree.root / delivery.SELECTION).read_bytes()
        with mock.patch.object(delivery.os, "replace", side_effect=OSError("disk full")), self.assertRaises(OSError):
            self.tree.deliver(PERIPHERY, stream(delivery.LIMIT_BYTES + 1))
        self.assertEqual(list((self.tree.root / delivery.MANIFESTS).iterdir()), [])
        self.assertEqual((self.tree.root / delivery.SELECTION).read_bytes(), selection)
        self.assertEqual([path.name for path in (self.tree.root / "layout").iterdir() if path.is_file()],
                         ["delivered.json"])

    def test_a_git_delivery_that_cannot_complete_changes_nothing(self):
        """The tracked file and the selection move together. Each step that can fail does: staging either,
        and replacing either. A file that was there is put back, and one that was absent stays absent."""
        selection, data = self.tree.root / delivery.SELECTION, stream(delivery.LIMIT_BYTES)
        mkstemp, os_replace = delivery.tempfile.mkstemp, os.replace

        def refuse(real, target, where):
            def call(*args, **kwargs):
                if where(*args, **kwargs) == target:
                    raise PermissionError(13, "refused", str(target))
                return real(*args, **kwargs)
            return call

        def files():
            return {path.relative_to(self.tree.root): (path.read_bytes(), path.stat().st_mode)
                    for path in self.tree.root.rglob("*") if path.is_file() and ".git" not in path.parts}

        for present in (True, False):
            if not present:
                self.tracked.unlink()
            before = files()
            for target in (self.tracked, selection):
                staging = refuse(mkstemp, (target.parent, f".{target.name}."), lambda dir, prefix: (dir, prefix))
                replacing = refuse(os_replace, target, lambda source, path: path)
                for step, patch in {"staging": mock.patch.object(delivery.tempfile, "mkstemp", staging),
                                    "replacing": mock.patch.object(delivery.os, "replace", replacing)}.items():
                    with self.subTest(present=present, step=step, target=target.name):
                        with patch, self.assertRaises(PermissionError):
                            self.tree.deliver(PERIPHERY, data)
                        self.assertEqual(files(), before)
                        self.assertEqual(delivery.check_records(PERIPHERY, self.tree.root) == [], present)
        self.assertEqual(self.tree.deliver(PERIPHERY, data), "git")       # and, unhindered, it completes
        self.assertEqual(gzip.decompress(self.tracked.read_bytes()), data)
        self.assertEqual(set(files()), set(before) | {self.tracked.relative_to(self.tree.root)})


class Scripts(unittest.TestCase):
    """The layout scripts over a scratch tree, with klayout replaced."""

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
            for other in ("generate", "interface", "fill"):      # another block's, left by another test
                sys.modules.pop(other, None)
            spec.loader.exec_module(module)
        self.assertIs((module if hasattr(module, "delivery") else module.generate).delivery, delivery)
        return module

    def broker(self, on=True, **extra):
        env = dict(self.tree.env, LAYOUT_DELIVERY_KLT=" ".join(FAKE_KLT)) if on else {"PATH": "/usr/bin:/bin"}
        return mock.patch.dict("os.environ", {**env, **extra}, clear=True)


class Writers(Scripts):
    """Each of the four writers, with an oversize stream in place of its layout: aimed at the tree it
    delivers through the store and leaves the tracked stream alone, and aimed at scratch it uploads
    nothing."""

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

    def test_a_missing_tracked_periphery_is_not_reported_as_unchanged(self):
        writer = self.load("layout/compact_macro_periphery/generate.py")
        written = types.SimpleNamespace(write=lambda path, options: Path(path).write_bytes(OLD))
        writer.build = lambda top: (types.SimpleNamespace(layout=written, report={}), {})
        writer.reference = lambda netlists, top: "new reference"
        home = self.tree.root / "layout/compact_macro_periphery"
        with contextlib.redirect_stdout(io.StringIO()) as report:
            self.assertEqual(writer.main(["--output", str(home)]), 0)
        self.assertIn("unchanged", report.getvalue())
        (home / "reference.cdl").unlink()
        (home / "compact_periphery.gds.gz").unlink()
        with self.assertRaisesRegex(SystemExit, "NOT DELIVERED: .*absent"):
            writer.main(["--output", str(home)])
        self.assertFalse((home / "reference.cdl").exists())

    def test_no_scratch_output_writes_over_a_delivery(self):
        """Each other output of these scripts, aimed at a tracked stream: refused before any work."""
        macro, control, interface, periphery = map(self.load, (
            "layout/compact_macro/generate.py", "layout/compact_macro/connectivity.py",
            "layout/compact_macro_periphery/interface.py", "layout/compact_macro_periphery/generate.py"))
        built = types.SimpleNamespace(layout=types.SimpleNamespace(
            write=lambda path, options: Path(path).write_bytes(self.big)))
        macro.assemble = interface.read = control.read = mock.Mock(side_effect=AssertionError("work was done"))
        for name in (MACRO, PERIPHERY):
            tracked = self.tree.root / delivery.selected(name).spec["tracked"]
            before = tracked.read_bytes()
            for label, run in {
                    "unfilled, --check": lambda: macro.main(["--check", "--keep-unfilled", str(tracked)]),
                    "unfilled": lambda: macro.main(["--output", str(self.scratch), "--keep-unfilled", str(tracked)]),
                    "control": lambda: control.main(["--control", "open", "--output", str(tracked)]),
                    "composite": lambda: interface.main(["--check", "--composite", str(tracked)]),
                    "block": lambda: periphery.write(built, tracked, "compact_word_driver")}.items():
                with self.subTest(name=name, output=label), \
                        self.assertRaisesRegex((delivery.DeliveryError, SystemExit), f"{name} is delivered"):
                    run()
                self.assertEqual(tracked.read_bytes(), before)

    def test_no_side_output_writes_through_a_link(self):
        """The views and reports beside a scratch stream, and a control, replace what is at their name."""
        macro, control, periphery = map(self.load, (
            "layout/compact_macro/generate.py", "layout/compact_macro/connectivity.py",
            "layout/compact_macro_periphery/generate.py"))
        macro.build = lambda keep_unfilled=None: {"compact_macro.gds": OLD, "macro_manifest.json": b"{}"}
        layout = types.SimpleNamespace(write=lambda path, options: Path(path).write_bytes(OLD))
        periphery.build = lambda top: (types.SimpleNamespace(layout=layout, report={}), {})
        periphery.reference = lambda netlists, top: "a reference"
        control.read, control.block_labels, control.damage = (mock.Mock() for _ in range(3))
        control.generate.gds_bytes = lambda layout: OLD
        evidence = self.tree.root / "design/lib-pdk-root.sh"
        before = evidence.read_bytes()
        names = ("compact_macro.gds.gz", "macro_manifest.json", "compact_periphery.gds.gz", "reference.cdl",
                 "blocks.json", "open.gds.gz")
        for name in names:
            os.link(evidence, self.scratch / name)
        with contextlib.redirect_stdout(io.StringIO()):
            macro.main(["--output", str(self.scratch)])
            periphery.main(["--output", str(self.scratch)])
            control.main(["--control", "open", "--output", str(self.scratch / "open.gds.gz")])
        self.assertEqual((evidence.read_bytes(), evidence.stat().st_nlink), (before, 1))
        self.assertEqual(sorted(path.name for path in self.scratch.iterdir()), sorted(names))

    def test_the_macro_records_the_periphery_it_was_assembled_from(self):
        """The periphery is delivered anew while the macro is being assembled from the one before."""
        writer, seen = self.load("layout/compact_macro/generate.py"), []
        box = types.SimpleNamespace(left=0, bottom=0, right=1000, top=1000)
        layout = types.SimpleNamespace(cell=lambda name: types.SimpleNamespace(bbox=lambda: box))

        def assemble(delivered):
            seen.append(delivered.data)
            self.assertEqual(self.tree.deliver(PERIPHERY, self.big), "store")
            return layout, (0, 0), {}

        for name, stub in {"assemble": assemble, "gds_bytes": lambda layout: OLD, "read_back": lambda data: data,
                           "remove_fill": lambda *args: sha(OLD), "schematic_ports": list,
                           "fill": types.SimpleNamespace(add_fill=lambda *args: {}),
                           **{f"render_{view}": lambda *args: "" for view in ("lef", "verilog", "liberty", "cdl")}
                           }.items():
            setattr(writer, name, stub)
        inputs = json.loads(writer.build()["macro_manifest.json"])["inputs_sha256"]
        self.assertEqual(seen, [OLD])
        self.assertEqual({key: value for key, value in inputs.items() if key.startswith(PERIPHERY)},
                         {f"{PERIPHERY}.gz": sha(OLD)})
        self.assertTrue(delivery.selected(PERIPHERY).stored)

    def test_density_fill(self):
        writer = self.load("layout/array_32x32/density/build.py")
        writer.publish = lambda source, filled, scratch, output: output.write_bytes(self.big)
        writer.digest = lambda path: writer.FILL_SHA
        source = self.scratch / "unfilled.gds"
        source.write_bytes(b"unfilled")

        def build(*extra, output=self.scratch / "filled.gds"):
            argv = ["build.py", "--input", str(source), "--output", str(output),
                    "--fill-script", str(source), *extra]
            fill = types.SimpleNamespace(run=lambda *args, **kwargs: None)      # the fill generator itself
            with mock.patch.object(sys, "argv", argv), mock.patch.object(writer, "subprocess", fill):
                writer.main()
            return self.scratch / "filled.gds"

        # Aimed at the layout's own place, with --deliver or not, the tracked gzip is never written over.
        home = self.tree.root / "layout/array_32x32/density"
        before = (home / "array_32x32.gds.gz").read_bytes()
        for place in ("array_32x32.gds.gz", "array_32x32.gds"):
            for extra in ((), ("--deliver",)):
                with self.subTest(place=place, extra=extra), self.broker(False), \
                        self.assertRaisesRegex(SystemExit, "NOT DELIVERED"):
                    build(*extra, output=home / place)
                self.assertEqual((home / "array_32x32.gds.gz").read_bytes(), before)
                self.assertFalse((home / "array_32x32.gds").exists())
        self.assert_delivered(DENSITY, lambda: build("--deliver"), build)
        with self.broker(), contextlib.redirect_stdout(io.StringIO()) as report:
            build(output=home / "array_32x32.gds.gz")
        self.assertIn("unchanged", report.getvalue())
        self.assertEqual((home / "array_32x32.gds.gz").read_bytes(), before)

    def test_antifuse_macro(self):
        writer = self.load("layout/antifuse_macro/generate.py")
        writer.write_gds = lambda layout, path: Path(path).write_bytes(self.big)
        name = "layout/antifuse_macro/antifuse_macro.gds"
        self.assert_delivered(name, lambda: writer.write_stream(None, self.tree.root / name),
                              lambda: writer.write_stream(None, self.scratch / "antifuse_macro.gds")
                              or self.scratch / "antifuse_macro.gds")


class NativeDecks(Scripts):
    """layout/compact_macro_periphery/verify.py: the stream that the DRC and LVS decks are given."""

    class Started(Exception):
        """A deck was started, on the files it carries."""

    def deck(self, *argv):
        """What the deck is given by ``verify.py argv``: {file name: bytes}. Raises what stops it before."""
        verify = self.load("layout/compact_macro_periphery/verify.py")

        def run(command, cwd, **kwargs):
            raise self.Started({path.name: path.read_bytes() for path in Path(cwd).iterdir()
                                if path.suffix in (".gds", ".cdl")})

        verify.subprocess = types.SimpleNamespace(run=run, STDOUT=None)      # this module's alone
        verify.shutil = types.SimpleNamespace(which=lambda name: name)
        with self.assertRaises(self.Started) as started, contextlib.redirect_stderr(io.StringIO()):
            verify.main([*argv, "--output", str(self.scratch / "out"), "--pdk-root", str(self.scratch)])
        return started.exception.args[0]

    TOPS = {"compact_macro": (MACRO, "layout/compact_macro/compact_macro.cdl"),
            "compact_periphery": (PERIPHERY, "layout/compact_macro_periphery/reference.cdl")}

    def test_each_deck_reads_the_selected_revision(self):
        for top, (name, reference) in self.TOPS.items():
            want = {"drc": {}, "lvs": {"reference.cdl": (ROOT / reference).read_bytes()}}
            with self.broker():
                for deck, others in want.items():
                    self.assertEqual(self.deck(deck, "--top", top), {f"{top}.gds": OLD, **others})
                self.tree.stored(name, self.big)                    # the older gzip is still tracked
                for deck, others in want.items():
                    with self.subTest(top=top, deck=deck):
                        before = len(self.tree.calls())
                        self.assertEqual(self.deck(deck, "--top", top), {f"{top}.gds": self.big, **others})
                        self.assertEqual([call[1] for call in self.tree.calls()[before:]], ["get"])

    def test_a_failed_fetch_stops_before_a_deck_starts(self):
        for top, (name, _) in self.TOPS.items():
            self.tree.stored(name, self.big)
            for broker in (self.broker(False), self.broker(FAKE_KLT_FAULT="refuse"),
                           self.broker(FAKE_KLT_FAULT="write-wrong")):
                for deck in ("drc", "lvs"):
                    with broker, self.subTest(top=top, deck=deck), \
                            self.assertRaisesRegex(SystemExit, f"NOT CHECKED: {name}"):
                        self.deck(deck, "--top", top)
        self.assertFalse((self.scratch / "out").exists())

    def test_another_stream_is_given_by_path_but_never_a_delivery_s_place(self):
        control = self.scratch / "open.gds.gz"
        control.write_bytes(gzip.compress(b"a damaged control"))
        self.tree.stored(MACRO, self.big)
        with self.broker():
            self.assertEqual(self.deck("drc", "--top", "compact_macro", "--gds", str(control)),
                             {"compact_macro.gds": b"a damaged control"})
            for stale in (f"{MACRO}.gz", MACRO, f"{PERIPHERY}.gz"):
                with self.subTest(stale=stale), self.assertRaises(SystemExit) as stop:
                    self.deck("drc", "--top", "compact_macro", "--gds", str(self.tree.root / stale))
                self.assertEqual(stop.exception.code, 2)


class Connectivity(Scripts):
    """layout/compact_macro/connectivity.py: which streams it reads. Extraction itself needs klayout and
    is tested in tests/test_compact_macro_assembly.py."""

    def setUp(self):
        super().setUp()
        self.script = self.load("layout/compact_macro/connectivity.py")
        self.seen = []                          # (what was done, with which periphery's bytes)
        # The labels stand for the periphery's bytes they were read from.
        self.script.generate.block_pins = lambda: (None, None, *[
            delivery.delivered_bytes(PERIPHERY)] * 3)
        self.script.read = lambda path: types.SimpleNamespace(data=delivery.unwrapped(Path(path).read_bytes()))
        self.script.external_pins = lambda layout: {}
        self.script.manifest_origin = lambda: (0, 0)
        self.script.generate.gds_bytes = lambda layout: layout.data
        self.script.HERE = self.scratch         # where connectivity.json is

        def check(layout, origin, external, labels):
            self.seen.append(("check", *labels))
            if layout.data.endswith(b"damaged"):
                raise ValueError("refused")
            return {}

        def damage(layout, kind, origin, labels):
            self.seen.append((kind, *labels))
            layout.data += b"damaged"

        self.script.check, self.script.damage = check, damage

    def run_main(self, *argv):
        out = io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
            self.assertEqual(self.script.main(list(argv)), 0)
        return out.getvalue()

    def test_each_operation_reads_the_selected_periphery_itself(self):
        """The labels of one operation serve no later one: not once their object is gone, and not once
        another revision is selected. Within one operation the stream and its controls share them."""
        macro, first = stream(delivery.LIMIT_BYTES + 1, b"\x01"), stream(delivery.LIMIT_BYTES + 1, b"\x02")
        self.tree.stored(MACRO, macro)
        self.tree.stored(PERIPHERY, first)
        control = ["--control", "open", "--output", str(self.scratch / "open.gds.gz")]
        kept = self.tree.store / sha(first)
        with self.broker():
            self.run_main()
            self.assertEqual(self.seen, [(step, first, first) for step in (
                "check", "open", "check", "short", "check", "no-vb-strap", "check")])
            for before in (control, ["--check"]):
                self.run_main(*before)
                held = kept.read_bytes()
                kept.unlink()
                for argv in (["--check"], control, []):
                    with self.subTest(before=before[0], then=argv), \
                            self.assertRaisesRegex(delivery.FetchError, f"{PERIPHERY}: .*404"):
                        self.run_main(*argv)
                kept.write_bytes(held)
            self.tree.deliver(PERIPHERY, OLD + bytes(8))                     # another revision, in Git
            self.seen.clear()
            self.run_main("--check")
            self.assertEqual({labels for _, *labels in map(tuple, self.seen) for labels in labels}, {OLD + bytes(8)})

    def test_a_stream_given_by_path_is_scratch_and_never_a_delivery_s_place(self):
        self.tree.stored(MACRO, self.big)                                    # the older gzip is still tracked
        stale, linked = self.tree.root / f"{MACRO}.gz", self.scratch / "linked.gds.gz"
        os.link(stale, linked)
        out = self.scratch / "open.gds.gz"
        with self.broker():
            for given in (stale, self.tree.root / MACRO, self.tree.root / f"{PERIPHERY}.gz", linked):
                for mode in ([], ["--control", "open", "--output", str(out)]):
                    error = io.StringIO()
                    with self.subTest(given=given.name, mode=mode), contextlib.redirect_stderr(error), \
                            self.assertRaises(SystemExit) as stop:
                        self.script.main(["--gds", str(given), *mode])
                    self.assertEqual(stop.exception.code, 2)
                    self.assertRegex(error.getvalue(), "is delivered, and may be older")
            self.assertEqual((self.seen, out.exists(), self.tree.calls()[1:]), ([], False, []))
            scratch = self.scratch / "other.gds.gz"
            scratch.write_bytes(gzip.compress(OLD))
            report = json.loads(self.run_main("--gds", str(scratch)))
            self.assertEqual(report["gds_sha256"], sha(OLD))
            self.assertRegex(report["inspected"], "^a scratch stream given by --gds, not the delivered revision")
            self.assertFalse((self.scratch / "connectivity.json").exists())
            self.run_main("--gds", str(scratch), "--control", "open", "--output", str(out))
            self.assertEqual(gzip.decompress(out.read_bytes()), OLD + b"damaged")
            self.run_main()
            record = json.loads((self.scratch / "connectivity.json").read_text())
            self.assertEqual((record["gds_sha256"], record["inspected"]), (sha(self.big), self.script.INSPECTED))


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
                    last = item["field"][-1].replace("{stream}", sel.stream)
                    at[last] = sel.size + 1 if item["digest"] == "size" else item.get("prefix", "") + sha(OLD)
                    self.tree.write_json(item["file"], doc)
                    problems = delivery.check_records(name, self.tree.root)
                    self.assertEqual(len(problems), 1, problems)
                    self.assertIn(item["file"], problems[0])
                    (self.tree.root / item["file"]).write_bytes(kept)

    def test_each_citation_in_the_density_evidence_is_bound_alone(self):
        evidence = "layout/array_32x32/density/evidence.json"
        kept = self.tree.read_json(evidence)
        for field, wrong in ((("uncompressed_bytes",), len(self.streams[DENSITY]) + 1),
                             (("delivered_gds_sha256",), "0" * 64),
                             (("native_drc", "provenance", "input", "content_hash"), "sha256:" + "0" * 64),
                             (("native_drc_replay", "input_sha256"), "0" * 64),
                             (("native_lvs", "source_gds_sha256"), "0" * 64),
                             (("native_lvs", "tested_gds_sha256"), "0" * 64)):
            doc = at = json.loads(json.dumps(kept))
            for key in field[:-1]:
                at = at[key]
            self.assertIn(field[-1], at)
            at[field[-1]] = wrong
            self.tree.write_json(evidence, doc)
            problems = delivery.check_records(DENSITY, self.tree.root)
            with self.subTest(field=field):
                self.assertEqual(len(problems), 1, problems)
                self.assertIn(f"{evidence} {'/'.join(field)} is ", problems[0])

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

    def test_every_citation_in_a_record_file_is_checked(self):
        """A record file may cite the revision more than once. Each citation, by digest or size, is
        listed in layout/delivered.json, so that none of them can contradict the selection."""
        def leaves(value, at=()):
            if isinstance(value, (dict, list)):
                for key, inner in value.items() if isinstance(value, dict) else enumerate(value):
                    yield from leaves(inner, (*at, key))
            else:
                yield at, value

        for name in delivery.names():
            sel = delivery.selected(name)
            digests = {sel.sha256} if sel.stored else {sel.sha256, sha(sel.tracked.read_bytes())}
            for file in {item["file"] for item in sel.spec["records"]}:
                raw = (ROOT / file).read_bytes()
                cited = {at for at, value in leaves(json.loads(delivery.unwrapped(raw)))
                         if value == sel.size or str(value).removeprefix("sha256:") in digests}
                listed = {tuple(key.replace("{stream}", sel.stream) for key in item["field"])
                          for item in sel.spec["records"] if item["file"] == file}
                with self.subTest(file=file):
                    self.assertEqual(cited, listed)

    def test_git_revisions_keep_their_gzip_digests(self):
        for name, record, key in ((MACRO, "layout/compact_macro/drc/drc.json", "input_sha256"),
                                  (PERIPHERY, "layout/compact_macro_periphery/drc/drc.json", "input_sha256"),
                                  (PERIPHERY, "layout/compact_macro_periphery/lvs/result.json", "layout_sha256")):
            sel = delivery.selected(name)
            cited = json.loads((ROOT / record).read_text())[key]
            if sel.stored:                                  # no gzip: the deck read the GDS itself
                self.assertEqual(cited, sel.sha256)
                continue
            self.assertEqual(cited, sha(sel.tracked.read_bytes()))
            self.assertNotEqual(cited, sel.sha256)

    def test_only_the_four_layouts_of_2027_01_01_are_kept_over_the_limit(self):
        """Whatever is selected now: the exceptions never grow or change, and each covers only its bytes."""
        kept = json.loads((ROOT / delivery.SELECTION).read_text())["grandfathered"]
        self.assertLessEqual(kept.items(), PINNED.items())
        for rel in kept:
            if (ROOT / rel).is_file():
                data = delivery.unwrapped((ROOT / rel).read_bytes())
                self.assertTrue(len(data) <= delivery.LIMIT_BYTES or sha(data) == PINNED[rel], rel)
        for sel in map(delivery.selected, delivery.names()):
            if not sel.stored and sel.size > delivery.LIMIT_BYTES:
                self.assertEqual(kept[sel.stream], sel.sha256)


class MixedCheckoutTests(unittest.TestCase):
    """The change that first moves a layout to the store: the periphery's own bytes are the stored
    revision, its tracked file is gone, and the other three are tracked. This repository's record
    tests then run as they are, with no broker and no store."""

    def test_the_record_tests_hold_once_a_layout_is_store_held(self):
        if delivery.selected(PERIPHERY).stored:
            self.skipTest("this checkout is a mixed one: its own run is the test")
        mixed = MixedCheckout(self, PERIPHERY, delivery.delivered_bytes(PERIPHERY))
        self.assertEqual({delivery.selected(name, mixed.root).source for name in delivery.names()}, {"git", "store"})
        self.assertFalse((mixed.root / "layout/compact_macro_periphery/compact_periphery.gds.gz").exists())
        code, output = mixed.run("test_layout_delivery.TodaysTree", "test_compact_macro_assembly.Records",
                                 "test_compact_macro_periphery_layout.PeripheryLayoutRecords",
                                 "test_array_density.ArrayDensityTest")
        self.assertEqual(code, 0, output)
        self.assertIn("test_every_selection_policy_and_record_holds", output)
        self.assertNotIn("skipped", output)


class Custody(unittest.TestCase):
    def setUp(self):
        self.tree = Tree(self)
        self.data, self.sel = self.tree.stored()
        self.tree.commit("the stored revision")

    def custody(self, **env):
        return delivery.custody(PERIPHERY, self.tree.root, klt=FAKE_KLT, env=dict(self.tree.env, **env))

    def test_broker_backed_verify_reports_ok_for_this_output(self):
        self.assertEqual(self.custody()["status"], "ok")
        verify = self.tree.calls()[-1]
        self.assertEqual(verify[:3], ["artifact", "verify", str(self.sel.manifest)])
        self.assertNotIn("--local", verify)

    def test_a_git_revision_is_the_tracked_file(self):
        report = delivery.custody(MACRO, self.tree.root, klt=FAKE_KLT, env={})
        self.assertEqual((report["source"], report["commit"]), ("git", self.tree.git("rev-parse", "HEAD").strip()))

    def uncommitted(self, name, message):
        """Custody of ``name`` is refused, without asking the broker about a revision nobody can review."""
        before = self.tree.calls()
        with self.assertRaisesRegex(delivery.CustodyError, message):
            delivery.custody(name, self.tree.root, klt=FAKE_KLT, env=self.tree.env)
        self.assertEqual(self.tree.calls(), before)

    def test_a_file_that_is_only_in_the_checkout_is_not_committed(self):
        summary = delivery.summary_path(self.sel.manifest)
        for name, path in ((MACRO, self.tree.root / f"{MACRO}.gz"), (PERIPHERY, self.sel.manifest),
                           (PERIPHERY, summary)):
            rel = path.relative_to(self.tree.root).as_posix()
            self.tree.git("rm", "-q", "--cached", rel)
            self.tree.git("commit", "-q", "-m", "removed from Git, left on disk")
            self.assertTrue(path.is_file())
            with self.subTest(rel=rel):
                self.uncommitted(name, f"{path.name} is not in commit")
            self.tree.commit("tracked again")
            self.assertEqual(delivery.custody(name, self.tree.root, klt=FAKE_KLT, env=self.tree.env)["status"], "ok")

    def test_a_file_that_differs_from_the_commit_is_not_committed(self):
        tracked, summary = self.tree.root / f"{MACRO}.gz", delivery.summary_path(self.sel.manifest)
        tracked.write_bytes(gzip.compress(OLD, 1, mtime=1))                # the same stream in another gzip
        self.uncommitted(MACRO, "is not the file in commit")
        for path in (self.sel.manifest, summary):
            kept = path.read_bytes()
            path.write_bytes(kept + b"\n")
            self.uncommitted(PERIPHERY, f"{path.name} is not the file in commit")
            path.write_bytes(kept)
        self.assertEqual(self.custody()["status"], "ok")

    def test_a_selection_that_is_not_committed(self):
        self.tree.stored(MACRO)                                             # delivered, and not yet committed
        self.uncommitted(MACRO, "is not the one in commit")
        self.assertEqual(self.custody()["status"], "ok")                    # the other layout's is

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
        self.tree.commit("a second entry")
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

    def test_a_fetched_file_changed_since_is_not_handed_out_again(self):
        first = self.read(delivery.delivered_path)
        first.write_bytes(self.data[:-1] + b"\x01")
        again = self.read(delivery.delivered_path)
        self.assertNotEqual(again, first)
        self.assertEqual(again.read_bytes(), self.data)
        rebuilt = delivery.delivered_path(PERIPHERY, self.tree.root, env={"PATH": "/usr/bin:/bin"},
                                          rebuild=lambda: self.data)
        self.assertEqual(rebuilt.read_bytes(), self.data)

    def delivered_meanwhile(self, change):
        """``delivery.selected`` that runs ``change``, another delivery, right after its first answer."""
        selected, pending = delivery.selected, [change]

        def then_change(*args):
            sel = selected(*args)
            while pending:
                pending.pop()()
            return sel

        return mock.patch.object(delivery, "selected", then_change)

    def test_a_delivery_during_a_read_never_mixes_two_revisions(self):
        """One selection serves the whole read: its own bytes come back, or none."""
        tracked, newer = self.tree.root / f"{MACRO}.gz", stream(delivery.LIMIT_BYTES + 2, b"\x01")
        gets = lambda: [call for call in self.tree.calls() if call[1] == "get"]  # noqa: E731
        with self.delivered_meanwhile(lambda: self.tree.deliver(MACRO, newer)):
            path = self.read_macro(delivery.delivered_path)
        self.assertEqual((gzip.decompress(path.read_bytes()), gets()), (OLD, []))
        self.assertEqual(delivery.selected(MACRO, self.tree.root).sha256, sha(newer))

        delivery.pin(self.tree.root, MACRO, {"source": "git", "sha256": sha(OLD), "size": len(OLD)})
        tracked.write_bytes(gzip.compress(OLD[:-1] + b"\x01"))
        later = datetime.datetime(2027, 6, 1, tzinfo=datetime.timezone.utc)
        with self.delivered_meanwhile(lambda: self.tree.deliver(MACRO, newer, now=later)), \
                self.assertRaisesRegex(delivery.Mismatch, "the tracked file"):
            self.read_macro(delivery.delivered_path)
        self.assertEqual(gets(), [])

    def read_macro(self, reader):
        return reader(MACRO, self.tree.root, klt=FAKE_KLT, env=self.tree.env)

    def test_a_file_handed_out_does_not_follow_the_tree(self):
        path = self.read_macro(delivery.delivered_path)
        smaller = OLD + OLD[-4:]
        self.assertEqual(self.tree.deliver(MACRO, smaller), "git")
        self.assertEqual(gzip.decompress(path.read_bytes()), OLD)
        self.assertEqual(self.read_macro(delivery.delivered_bytes), smaller)

    def test_regeneration_is_compared_with_the_tracked_file_too(self):
        tracked = self.tree.root / f"{MACRO}.gz"
        self.assertTrue(delivery.is_delivered(MACRO, OLD, self.tree.root))
        self.assertFalse(delivery.is_delivered(MACRO, OLD + b"\x00", self.tree.root))
        tracked.write_bytes(gzip.compress(OLD + b"\x00"))
        self.assertFalse(delivery.is_delivered(MACRO, OLD, self.tree.root))
        tracked.unlink()
        self.assertFalse(delivery.is_delivered(MACRO, OLD, self.tree.root))

    def test_a_git_revision_is_read_from_its_tracked_file_and_re_hashed(self):
        tracked = self.tree.root / "layout/compact_macro/compact_macro.gds.gz"
        path = delivery.delivered_path(MACRO, self.tree.root, env={})
        self.assertEqual((path.name, path.read_bytes()), (tracked.name, tracked.read_bytes()))    # the gzip as held
        self.assertNotEqual(path, tracked)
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
            self.assertEqual(cli("custody", PERIPHERY), 1)                # not committed yet
            self.tree.commit("the stored revision")
            self.assertEqual(cli("custody", PERIPHERY), 0)
            out.unlink()
            with mock.patch.dict("os.environ", {"FAKE_KLT_FAULT": "write-wrong"}):
                self.assertEqual(cli("fetch", PERIPHERY, "-o", str(out)), 1)
            self.assertFalse(out.exists())
            # Nor is the tracked gzip of this or another layout replaced by the raw GDS.
            fetched = len(self.tree.calls())
            for name in (PERIPHERY, MACRO):
                place = self.tree.root / f"{name}.gz"
                before = place.read_bytes()
                self.assertEqual((cli("fetch", PERIPHERY, "-o", str(place)), place.read_bytes()), (1, before))
            self.assertEqual(len(self.tree.calls()), fetched)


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

    def test_a_tracked_stream_is_read_beside_the_committed_views(self):
        views = self.verify.delivered_views(self.work)
        self.assertEqual((views / "antifuse_macro.gds").read_bytes(), OLD)
        self.assertEqual(len(list(views.iterdir())), 6)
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
