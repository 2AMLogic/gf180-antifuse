"""A scratch checkout and a stand-in ``klt`` for the layout delivery tests (issue #1033).

Not a test module. ``Tree`` is a git checkout whose four layouts are tracked at ``OLD`` with records
that cite it, beside a directory that fake_klt.py serves as the artifact store.
"""
import gzip
import hashlib
import json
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
OLD = b"\x00\x06\x00\x02 the revision still tracked in git"


def sha(data):
    return hashlib.sha256(data).hexdigest()


def stream(size, fill=b"\x00"):
    """``size`` bytes that gzip shrinks to almost nothing."""
    return fill * size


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
            at[last] = item.get("prefix", "") + (as_read if item["digest"] == "as_read" else sel.sha256)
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
