"""The three faults a routed DEF can carry in its SPECIALNETS wildcard bindings (issue #1026).

Each entry of ``DEF_FAULTS`` is ``(mutate, message)``: ``mutate`` rewrites a
committed DEF text into the faulty one, and ``message`` is the fragment of the
``native_deck.def_rail_bindings`` error that tells that fault from the other two.
Every reference generator that reads a routed DEF rejects all three through it,
so the suites for the helper and for each caller run the same table.
"""
import re

VDD_BINDING = "- VDD ( PIN VDD ) ( * VNW ) ( * VDD ) + USE"
VSS_BINDING = "- VSS ( PIN VSS ) ( * VPW ) ( * VSS ) + USE"


def _rewrite(text: str, old: str, new: str) -> str:
    assert text.count(old) == 1, old
    return text.replace(old, new)


def drop_section(text: str) -> str:
    """No SPECIALNETS section at all."""
    faulty, count = re.subn(r"^SPECIALNETS \d+ ;.*?^END SPECIALNETS\n", "", text, flags=re.M | re.S)
    assert count == 1
    return faulty


def drop_vdd_binding(text: str) -> str:
    """VDD is still a special net, but no wildcard pin binds to it."""
    return _rewrite(text, VDD_BINDING, "- VDD ( PIN VDD ) + USE")


def flip_body_pin(text: str) -> str:
    """The n-well pin follows VSS instead of VDD: a conflicting body-pin assignment."""
    text = _rewrite(text, VDD_BINDING, "- VDD ( PIN VDD ) ( * VDD ) + USE")
    return _rewrite(text, VSS_BINDING, "- VSS ( PIN VSS ) ( * VNW ) ( * VPW ) ( * VSS ) + USE")


DEF_FAULTS = (
    (drop_section, "has no SPECIALNETS section"),
    (drop_vdd_binding, "No wildcard pin binding for VDD"),
    (flip_body_pin, "Unexpected pin bindings"),
)
