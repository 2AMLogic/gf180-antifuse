#!/usr/bin/env python3
"""Stage the source tarball a fleet regeneration of the digital macro runs from.

rtl/regen_digital.sh runs on the Spot batch fleet's heavy image, where openroad,
yosys and klayout are baked (2am infra/aws/repo-script-batch.md, "OpenROAD /
klt place-and-route"). That image bakes no PDK, so the job carries one: this
resolves the host's own gf180mcuD install with `klt pdk find` (nothing is
fetched) and prunes it to what the flow reads -- the standard-cell library's
LEF, tech LEF, GDS, Verilog, CDL and SPICE views, every one of its liberty
corners (the P&R report's corner sweep), and the KLayout tech files the
DEF->GDS merge maps layers with. The PDK-native drc/ and lvs/ decks (170 MB;
the curated flow does not run them) stay out. rtl/ at the commit travels
beside the deck as pdk/gf180mcuD, with SOURCE_COMMIT and
pdk/gf180mcuD/PRUNED.json as provenance.

    scripts/stage_fleet_regen.py --out /tmp/digital-regen [--source-dir <checkout>]
        [--commit <sha>] [--shard "<args>"]... [--issue <n>]

writes <out>/source.tar.gz (the directory must be absent or empty) and prints
the repo-script-submit.py command for it: the heavy image, uv installed into
the job venv (the runners launch klt through uvx), both post-A2 builds as two
shards unless --shard is given (N = 32, then N = 3), and the capacity wait.
"""
from __future__ import annotations

import argparse
import io
import json
import os
import shlex
import shutil
import subprocess
import sys
import tarfile
from pathlib import Path

VARIANT = "gf180mcuD"
LIBRARY = "gf180mcu_fd_sc_mcu7t5v0"
VIEWS = ("lef", "techlef", "gds", "verilog", "cdl", "spice", "lib")
TECH = ("gf180mcu.lyt", "gf180mcu.lyp", "gf180mcu.map", "macros", "scripts", "pymacros")
SKIPPED = (f"libs.ref/{LIBRARY}/mag", f"libs.ref/{LIBRARY}/maglef",
           "libs.tech/klayout/tech/drc", "libs.tech/klayout/tech/lvs")
SUBMIT = Path.home() / "GitHub/2am/infra/aws/repo-script-submit.py"


def resolve_pdk(klt: list[str]) -> tuple[Path, str]:
    run = subprocess.run([*klt, "pdk", "find", "--pdk", VARIANT, "--format", "json"],
                         capture_output=True, text=True)
    if run.returncode != 0:
        sys.exit(f"stage_fleet_regen.py: klt pdk find --pdk {VARIANT} failed: no {VARIANT} "
                 f"install on this host\n{run.stderr}")
    found = json.loads(run.stdout)
    variant = Path(found["root"]) / found["variant"]
    for view in VIEWS:
        if not (variant / "libs.ref" / LIBRARY / view).is_dir():
            sys.exit(f"stage_fleet_regen.py: {variant} ships no libs.ref/{LIBRARY}/{view}")
    return variant, found.get("version") or "unknown"


def prune(variant: Path, dest: Path, version: str) -> None:
    dest.mkdir(parents=True)
    for name in ("SOURCES", ".config"):
        if (variant / name).is_dir():
            shutil.copytree(variant / name, dest / name)
        elif (variant / name).exists():
            shutil.copy2(variant / name, dest / name)
    for view in VIEWS:
        shutil.copytree(variant / "libs.ref" / LIBRARY / view, dest / "libs.ref" / LIBRARY / view)
    tech = dest / "libs.tech/klayout/tech"
    tech.mkdir(parents=True)
    for name in TECH:
        if (variant / "libs.tech/klayout/tech" / name).is_dir():
            shutil.copytree(variant / "libs.tech/klayout/tech" / name, tech / name)
        else:
            shutil.copy2(variant / "libs.tech/klayout/tech" / name, tech / name)
    record = {
        "variant": VARIANT,
        "open_pdks": version.split()[-1],
        "resolved_via": "klt pdk find --pdk gf180mcuD",
        "kept": [f"libs.ref/{LIBRARY}/{view}" for view in VIEWS]
                + [f"libs.tech/klayout/tech/{n}" for n in TECH] + ["SOURCES", ".config"],
        "excluded": [s for s in SKIPPED if (variant / s).exists()]
                    + sorted(f"libs.ref/{p.name}" for p in (variant / "libs.ref").iterdir()
                             if p.name != LIBRARY)
                    + sorted(f"libs.tech/{p.name}" for p in (variant / "libs.tech").iterdir()
                             if p.name != "klayout"),
    }
    (dest / "PRUNED.json").write_text(json.dumps(record, indent=2) + "\n")


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--out", required=True, help="staging directory (absent or empty)")
    ap.add_argument("--source-dir", default=str(Path(__file__).resolve().parent.parent),
                    help="checkout to cut rtl/ from (default: this repository)")
    ap.add_argument("--commit", default="HEAD", help="commit to cut (default HEAD)")
    ap.add_argument("--shard", action="append", default=[], metavar='"<args>"',
                    help='one shard per build; default: two shards, "--a2" (N = 32) and "--n3 --a2"')
    ap.add_argument("--issue", default="820")
    args = ap.parse_args(argv)
    out = Path(args.out)
    if out.exists() and (not out.is_dir() or any(out.iterdir())):
        sys.exit(f"stage_fleet_regen.py: {out} exists and is not an empty directory")

    commit = subprocess.run(["git", "-C", args.source_dir, "rev-parse", "--verify",
                             f"{args.commit}^{{commit}}"], capture_output=True, text=True)
    if commit.returncode != 0:
        sys.exit(f"stage_fleet_regen.py: cannot resolve commit {args.commit!r} in {args.source_dir}")
    sha = commit.stdout.strip()
    archive = subprocess.run(["git", "-C", args.source_dir, "archive", "--format=tar", sha, "rtl"],
                             capture_output=True)
    if archive.returncode != 0:
        sys.exit("stage_fleet_regen.py: git archive failed")
    klt = shlex.split(os.environ.get("KLT_CMD", "klt"))
    variant, version = resolve_pdk(klt)

    src = out / "src"
    src.mkdir(parents=True)
    with tarfile.open(fileobj=io.BytesIO(archive.stdout)) as tar:
        tar.extractall(src, filter="data")
    (src / "SOURCE_COMMIT").write_text(sha + "\n")
    prune(variant, src / "pdk" / VARIANT, version)
    tarball = out / "source.tar.gz"
    with tarfile.open(tarball, "w:gz") as tar:
        tar.add(src, arcname=".")
    shutil.rmtree(src)
    print(f"source.tar.gz: {tarball.stat().st_size / 1e6:.1f} MB, rtl/ at {sha[:12]}, "
          f"{VARIANT} {version}")

    shards = args.shard or ["--a2", "--n3 --a2"]
    shard_args = " ".join(f"--shard={shlex.quote(s)}" for s in shards)
    print(f"""
Submit it (the heavy image is the default profile; one job per shard, each
collecting rtl/synth and rtl/pnr under <out>/run/sNN/files):

  {SUBMIT} --tarball {tarball} \\
      --script rtl/regen_digital.sh {shard_args} \\
      --output rtl/synth --output rtl/pnr \\
      --repo 2AMLogic/gf180-antifuse --issue {args.issue} --pip uv \\
      --image-profile heavy --out {out}/run --wait-for-capacity 600

A capacity refusal names the bound that bit and launches nothing; collect a
group later with --collect <group-id> --out {out}/run.
""")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
