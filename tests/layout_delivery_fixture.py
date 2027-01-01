"""A scratch checkout and a stand-in ``klt`` for the layout delivery tests (issue #1033).

Not a test module. ``Tree`` is a git checkout whose four layouts are tracked at ``OLD`` with records
that cite it, beside a directory that fake_klt.py serves as the artifact store. ``MixedCheckout`` is a
copy of this repository's own layouts and tests after one layout has moved to that store.
"""
import gzip
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "layout"))
import delivery  # noqa: E402

FAKE_KLT = [sys.executable, "-I", str(ROOT / "tests/fixtures/layout_delivery/fake_klt.py")]
PERIPHERY = "layout/compact_macro_periphery/compact_periphery.gds"
MACRO = "layout/compact_macro/compact_macro.gds"
HEADER, ENDLIB = b"\x00\x06\x00\x02\x00\x05", b"\x00\x04\x04\x00"
OLD = HEADER + b"\x00\x26\x06\x06the revision still tracked in git." + ENDLIB


def sha(data):
    return hashlib.sha256(data).hexdigest()


def stream(size, fill=b"\x00"):
    """One GDS stream of ``size`` bytes that gzip shrinks to almost nothing: a HEADER, records of
    ``fill``, an ENDLIB and null padding."""
    record = b"\xff\xfe\x10\x03" + fill * 65530
    data = HEADER + record * ((size - 10) // len(record)) + ENDLIB
    return data + b"\x00" * (size - len(data))


class Tree:
    """A scratch checkout whose four layouts are tracked at ``OLD``, with records that cite it."""

    def __init__(self, case):
        holder = tempfile.TemporaryDirectory()
        case.addCleanup(holder.cleanup)
        self.root, self.store, self.log = Path(holder.name) / "tree", Path(holder.name) / "store", Path(holder.name) / "log"
        self.root.mkdir()
        self.store.mkdir()
        self.env = {"KLT_ARTIFACT_BROKER": "http://broker.invalid", "FAKE_KLT_STORE": str(self.store),
                    "FAKE_KLT_LOG": str(self.log), "PATH": "/usr/bin:/bin"}
        doc = json.loads((ROOT / delivery.SELECTION).read_text())
        doc["grandfathered"] = {}
        for name, spec in doc["layouts"].items():
            spec["selected"] = {"source": "git", "sha256": sha(OLD), "size": len(OLD)}
            tracked = self.root / spec["tracked"]
            tracked.parent.mkdir(parents=True, exist_ok=True)
            tracked.write_bytes(gzip.compress(OLD, mtime=0) if tracked.suffix == ".gz" else OLD)
            (self.root / spec["readme"]).write_text(f"[stream]({tracked.name})\n")
        self.write_json(delivery.SELECTION, doc)
        (self.root / "design").mkdir()
        (self.root / "design/lib-pdk-root.sh").write_text(f'PINNED_OPEN_PDKS="{"f6" * 20}"\n')
        (self.root / delivery.MANIFESTS).mkdir(parents=True)
        for name in doc["layouts"]:
            self.cite(name)
        self.git("init", "-q")
        self.commit("tracked layouts")

    def git(self, *args):
        return subprocess.run(["git", "-C", str(self.root), "-c", "user.name=t", "-c", "user.email=t@example.invalid",
                               *args], check=True, capture_output=True, text=True).stdout

    def commit(self, message):
        self.git("add", "-A")
        self.git("commit", "-q", "-m", message)

    def write_json(self, rel, doc):
        path = self.root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        text = (json.dumps(doc, indent=1) + "\n").encode()
        path.write_bytes(gzip.compress(text, mtime=0) if path.suffix == ".gz" else text)

    def read_json(self, rel):
        path = self.root / rel
        return json.loads(gzip.decompress(path.read_bytes()) if path.suffix == ".gz" else path.read_bytes())

    def cite(self, name):
        """Rewrite every record of ``name`` to cite its selected revision, as a re-run check would."""
        sel = delivery.selected(name, self.root)
        as_read = sel.sha256 if sel.stored else sha(sel.tracked.read_bytes())
        for item in sel.spec["records"]:
            doc = self.read_json(item["file"]) if (self.root / item["file"]).is_file() else {}
            at = doc
            *path, last = [key.replace("{stream}", sel.stream) for key in item["field"]]
            for key in path:
                at = at.setdefault(key, {})
            value = {"as_read": as_read, "gds": sel.sha256, "size": sel.size}[item["digest"]]
            at[last] = item["prefix"] + value if item.get("prefix") else value
            self.write_json(item["file"], doc)

    def deliver(self, name, data, **kwargs):
        kwargs.setdefault("env", self.env)
        return delivery.deliver(name, data, command="generate.py --output layout/x", tools={"klayout": "0.30.13"},
                                root=self.root, klt=FAKE_KLT, **kwargs)

    def stored(self, name=PERIPHERY, data=None):
        """Deliver an oversize revision of ``name`` through the store; its records then cite it."""
        data = data if data is not None else stream(delivery.LIMIT_BYTES + 1)
        assert self.deliver(name, data) == "store"
        self.cite(name)
        return data, delivery.selected(name, self.root)

    def calls(self):
        return [json.loads(line) for line in self.log.read_text().splitlines()] if self.log.is_file() else []

    def manifests(self):
        return sorted((self.root / delivery.MANIFESTS).glob("*.manifest.json"))

    def edit_manifest(self, sel, change):
        doc = json.loads(sel.manifest.read_text())
        change(doc["entries"])
        sel.manifest.write_text(json.dumps(doc, indent=1) + "\n")


class MixedCheckout(Tree):
    """This repository as the change that first delivers ``name`` through the store would leave it.

    The layout's own bytes (``data``, uncompressed) are the stored revision, its tracked file is gone,
    its records and README cite the revision, and the other three layouts are still tracked. ``run``
    runs this repository's own tests in it as hosted CI does, with no broker."""

    PARTS = ("layout", "manifests/artifacts", "design", "tests", "scripts")

    def __init__(self, case, name, data):
        holder = tempfile.TemporaryDirectory()
        case.addCleanup(holder.cleanup)
        self.root, self.store, self.log = (Path(holder.name) / part for part in ("tree", "store", "log"))
        self.store.mkdir()
        self.env = {"KLT_ARTIFACT_BROKER": "http://broker.invalid", "FAKE_KLT_STORE": str(self.store),
                    "FAKE_KLT_LOG": str(self.log), "PATH": "/usr/bin:/bin"}
        listed = subprocess.run(["git", "-C", str(ROOT), "ls-files", "-z", "--", *self.PARTS], check=True,
                                capture_output=True, text=True).stdout.split("\0")
        for rel in filter(None, listed):
            if (ROOT / rel).is_file():
                (self.root / rel).parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(ROOT / rel, self.root / rel)
        self.git("init", "-q")
        self.commit("the checkout before the delivery")
        spec = delivery.load(self.root)["layouts"][name]
        if spec["selected"]["source"] == "git":
            stream_before = spec["tracked"]
            delivery.pin(self.root, name, {"source": "git", "sha256": sha(OLD), "size": len(OLD)})
            assert self.deliver(name, data) == "store"
            (self.root / stream_before).unlink()
            self.cite(name)
            for item in spec["records"]:             # a record keyed by the stream's path has a new key
                if "{stream}" in item["field"]:
                    doc = self.read_json(item["file"])
                    at = doc
                    for key in item["field"][:-1]:
                        at = at[key]
                    at.pop(stream_before)
                    (self.root / item["file"]).write_text(json.dumps(doc, indent=1, sort_keys=True) + "\n")
            url = delivery.selected(name, self.root).summary["public_asset"]["url"]
            with (self.root / spec["readme"]).open("a") as readme:
                readme.write(f"\n[GDS]({url}), uncompressed SHA-256 `{sha(data)}`\n")
            self.commit("the first store delivery")

    def run(self, *tests, python=(sys.executable,)):
        """The finished unittest run of ``tests`` (``module.Class[.method]``), and what it printed."""
        env = {key: value for key, value in os.environ.items()
               if key not in (delivery.BROKER_ENV, delivery.KLT_ENV) and not key.startswith("FAKE_KLT")}
        done = subprocess.run([*python, "-m", "unittest", "-v", *(f"tests.{test}" for test in tests)],
                              cwd=self.root, env=env, capture_output=True, text=True)
        return done.returncode, done.stdout + done.stderr
