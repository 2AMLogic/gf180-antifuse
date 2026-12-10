"""Physical band boundaries and independent body supplies in array_32x32."""
from dataclasses import dataclass
from pathlib import Path

LAYOUT = Path(__file__).resolve().parents[1]
NETLISTS = LAYOUT.parent / "design/netlists"


def pinned_cell_gds(name):
    """Stream used in the attested arrays before the #448 regeneration."""
    return LAYOUT / "array_core" / "pinned_cells" / (name + ".gds")


@dataclass(frozen=True)
class Region:
    name: str
    candidate: str
    columns: range
    body: str
    access_length: str
    pitch: tuple = (12, 9)
    word_y: float = 1.8
    body_y: float = 6.
    spine_x: float = -3.
    # Row extent and the netlist the cell calls are read from. The defaults
    # are the 32 x 32 array; a smaller window names its own generated netlist
    # and a distinct top-cell name (issue #633).
    rows: range = range(32)
    source: Path = NETLISTS / "array_32x32.spice"
    top_name: str = ""

    @property
    def top(self):
        return self.top_name or f"array_region_{self.name.lower()}"

    @property
    def directory(self):
        return LAYOUT / self.top

    @property
    def last_row(self):
        """Index of the bottom-most row."""
        return max(self.rows)


I = Region("I", "cell_candidate1", range(11), "VSS", "0.70u")
II = Region("II", "cell_candidate2", range(11, 22), "VSS", "0.60u",
            pitch=(28, 32), word_y=5.0, body_y=7.5, spine_x=-4.)
III = Region("III", "cell_candidate3", range(22, 32), "VDDH_III", "0.55u")

# Run 3 nine-bit demo (issue #633): rows 0-2 and columns 0-2 of Region I,
# drawn from the generated array_3x3 window. Its GDS lives only inside the
# addressed array_3x3 stream, so it has no directory of its own.
I3 = Region("I", "cell_candidate1", range(3), "VSS", "0.70u", rows=range(3),
            source=NETLISTS / "array_3x3.spice", top_name="array_region_i_3x3")
