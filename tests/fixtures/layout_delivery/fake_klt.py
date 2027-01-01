#!/usr/bin/env python3
"""A stand-in for ``klt artifact put|get|verify`` over a directory, for tests/test_layout_delivery.py.

It follows the documented exit codes and ``--format json`` reports of klayout-tools'
``docs/cli/artifact.md``: ``verify`` exits 0 when every entry is ``ok`` and 3 when one is
``missing`` or ``hash_mismatch``; ``get`` writes the object only when it re-hashes to the entry;
a broker refusal, or no broker, exits 1 with the error on stderr. ``$FAKE_KLT_STORE`` is the
directory of objects named by SHA-256, ``$FAKE_KLT_LOG`` receives one argv per line, and
``$FAKE_KLT_FAULT`` turns on one fault:

    refuse         the broker refuses every call (HTTP 403)
    write-wrong    ``get`` exits 0 having written other bytes (a broken client)
    local-report   ``verify`` answers with a ``--local`` style report, never having read the store
    drop-row       ``verify`` reports ok but leaves this output's row out
    ok-then-fail   ``verify`` prints an ok report and exits 1 (it did not finish cleanly)

It proves nothing about the real store: only a broker-backed run does.
"""
import hashlib
import json
import os
import sys
from pathlib import Path


def fail(code, message, status=1):
    print(json.dumps({"schema_version": 1, "error": {"command": "artifact", "code": code, "message": message}}),
          file=sys.stderr)
    sys.exit(status)


def option(argv, flag, default=None):
    return argv[argv.index(flag) + 1] if flag in argv else default


def main(argv):
    if os.environ.get("FAKE_KLT_LOG"):
        with open(os.environ["FAKE_KLT_LOG"], "a") as log:
            log.write(json.dumps(argv) + "\n")
    if argv[:1] != ["artifact"] or len(argv) < 3:
        fail("usage", "fake klt: artifact put|get|verify only", 2)
    verb, fault = argv[1], os.environ.get("FAKE_KLT_FAULT", "")
    if "--local" not in argv:
        if not os.environ.get("KLT_ARTIFACT_BROKER"):
            fail("broker_unconfigured", "no artifact broker configured: pass --broker or set $KLT_ARTIFACT_BROKER")
        if fault == "refuse":
            fail("broker_refused", f"artifact broker refused {verb} (HTTP 403): not_granted")
    store = Path(os.environ["FAKE_KLT_STORE"])
    if verb == "put":
        source, manifest = Path(argv[2]), Path(option(argv, "--manifest"))
        data = source.read_bytes()
        digest = hashlib.sha256(data).hexdigest()
        (store / digest).write_bytes(data)
        entry = {"sha256": digest, "size": len(data), "kind": "evidence",
                 "producer": {"tool": "klt", "version": "0.0.0-fake", "loom.repo": "2AMLogic/gf180-antifuse",
                              "commit": option(argv, "--commit")},
                 "uri": f"artifact:evidence/2AMLogic__gf180-antifuse/{digest[:2]}/{digest}",
                 "name": option(argv, "--name"), "media_type": option(argv, "--media-type")}
        manifest.write_text(json.dumps({"schema_version": 1, "entries": [entry]}, indent=1) + "\n")
        return 0
    path, _, selector = argv[2].partition("#")
    entries = json.loads(Path(path).read_text())["entries"]
    if verb == "get":
        found = [e for e in entries if selector in (e["sha256"], e.get("name"))]
        if len(found) != 1:
            fail("entry_not_found", f"{selector}: {len(found)} entries")
        held, out = store / found[0]["sha256"], Path(option(argv, "-o"))
        if not held.is_file():
            fail("broker_refused", "artifact broker refused get (HTTP 404): not_found: no such object")
        data = held.read_bytes()
        if fault == "write-wrong":
            data = data[:-1] + bytes([data[-1] ^ 1])
        elif hashlib.sha256(data).hexdigest() != found[0]["sha256"]:
            fail("hash_mismatch", "the fetched bytes do not re-hash to the entry")
        out.write_bytes(data)
        print(json.dumps({"schema_version": 1, "status": "verified", "sha256": found[0]["sha256"]}))
        return 0
    if verb == "verify":
        rows = []
        for entry in entries:
            held = store / entry["sha256"]
            status = ("missing" if not held.is_file() else
                      "ok" if hashlib.sha256(held.read_bytes()).hexdigest() == entry["sha256"] else "hash_mismatch")
            rows.append({"sha256": entry["sha256"], "name": entry.get("name"), "size": entry["size"],
                         "status": status})
        if fault == "local-report":
            rows = [dict(row, status="ok") for row in rows]
        if fault == "drop-row":
            rows = [row for row in rows if row["status"] != "ok" or not str(row["name"]).endswith(".gds")]
        failed = sum(row["status"] != "ok" for row in rows)
        report = {"schema_version": 1, "manifest": path, "status": "failed" if failed else "ok",
                  "entry_count": len(rows), "failed_count": failed, "entries": rows}
        if fault == "local-report" or "--local" in argv:
            report["mode"] = "local"
        print(json.dumps(report))
        return 1 if fault == "ok-then-fail" else 3 if failed else 0
    fail("usage", f"fake klt: unknown verb {verb}", 2)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
