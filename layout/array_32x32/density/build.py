# /// script
# requires-python = ">=3.10"
# dependencies = ["klayout==0.30.14"]
# ///
"""Apply GF180 density fill to the addressed array and verify the original masks.

``--output`` is scratch and uploads nothing, unless it is the layout's own place in the tree: that is
a delivery, as ``--deliver`` is for any output. A delivery makes the stream the layout's next revision
(layout/DELIVERY.md): over the limit it goes to the artifact store, never into the tree.
"""

import argparse
from pathlib import Path
import subprocess
import sys
import tempfile
from urllib.request import urlopen

import klayout.db as db

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]))
import delivery
from gds_helpers import write_gds
from native_deck import digest

NAME = "layout/array_32x32/density/array_32x32.gds"    # its selected revision: layout/delivered.json
FILL = "https://raw.githubusercontent.com/2AMLogic/gf180-efuse-otp/a8e9d4b05a0c3e42896e36e69d1335263221e02d/layout/fill_partitions.py"
FILL_SHA = "945cf0d3ebac6e2342eb029c3e293320e28dea642fa928d18b65f8c1916c8c17"
MASKS = {(layer, 4) for layer in (22, 30, 34, 36, 42, 46, 81)}


def publish(source, filled, scratch, output):
    layout = db.Layout()
    layout.read(str(filled))
    top = layout.top_cell()
    fill = layout.cell("density_fill")
    if top.name != "array_32x32" or fill is None:
        raise ValueError("Expected one array top and its generated density_fill cell")
    placed = [ref for ref in top.each_inst() if ref.cell == fill]
    if (
        len(placed) != 1
        or placed[0].is_regular_array()
        or placed[0].cplx_trans != db.ICplxTrans()
        or list(fill.each_inst())
    ):
        raise ValueError("Expected one untransformed, flat fill placement")
    layers = [i for i in layout.layer_indices() if fill.shapes(i).size()]
    if {
        (layout.get_info(i).layer, layout.get_info(i).datatype) for i in layers
    } != MASKS:
        raise ValueError("Fill includes unexpected masks or a required mask is empty")
    added = [(i, db.Region(fill.shapes(i))) for i in layers]
    placed[0].delete()
    layout.delete_cell(fill.cell_index())
    # Reload the stripped stream to discard unused GDS layer-table entries.
    stripped = scratch / "stripped.gds"
    write_gds(layout, stripped)
    restored = db.Layout()
    restored.read(str(stripped))
    original = db.Layout()
    original.read(str(source))
    if not db.LayoutDiff().compare(original, restored, 0):
        raise ValueError("Removing the fill did not recover the exact original layout")
    # Keep the addressing hierarchy and every instance property intact: the
    # top-level probe identifies each selector and memory band by its property.
    for index, region in added:
        shapes = top.shapes(index)
        # A Region can enumerate identical geometry in a different order across
        # KLayout builds. The complete polygon key also covers nonrectangular fill.
        for polygon in sorted(region.each(), key=lambda item: item.to_s()):
            shapes.insert(polygon)
    write_gds(layout, output)


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--input", type=Path, default=HERE.parent / "baseline/array_32x32.gds")
    parser.add_argument("--deliver", action="store_true",
                        help="deliver the stream as this layout's next revision")
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument(
        "--fill-script",
        type=Path,
        help="offline copy of the pinned GF180 fill generator",
    )
    args = parser.parse_args()
    source, output = args.input.resolve(), args.output.resolve()
    if output == source:
        parser.error("Write the filled view to a separate GDS path")
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as td:
        scratch = Path(td)
        script = args.fill_script
        if script is None:
            script = scratch / "fill_partitions.py"
            with urlopen(FILL, timeout=30) as response:
                script.write_bytes(response.read())
        if digest(script) != FILL_SHA:
            raise ValueError("Unexpected GF180 fill generator")
        filled = scratch / "hierarchical.gds"
        subprocess.run(
            [
                sys.executable,
                script,
                "--input",
                source,
                "--top",
                "array_32x32",
                "--output",
                filled,
                "--report",
                scratch / "fill.json",
            ],
            check=True,
        )
        staged = scratch / "verified.gds"
        publish(source, filled, scratch, staged)
        data = staged.read_bytes()
    made = {"command": " ".join(["layout/array_32x32/density/build.py", *sys.argv[1:]]),
            "tools": {"klayout": db.__version__}}
    # Nothing outside the private directory is written until the shared writer has routed the stream.
    try:
        done = delivery.write(NAME, data, output, **made)
        if args.deliver and done == "scratch":
            done = delivery.deliver(NAME, data, **made)
    except delivery.DeliveryError as error:
        sys.exit(f"NOT DELIVERED: {error}")
    print(f"{NAME}: {done}")


if __name__ == "__main__":
    main()
