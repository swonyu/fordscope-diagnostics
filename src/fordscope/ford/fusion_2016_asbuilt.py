"""Fictional catalog for offline filtering, lookup and checksum examples.

The module name and exported tuple are retained for compatibility. All demo
addresses exceed the 11-bit address range of the diagnostic profile. They
must never be sent to an adapter or used to configure a vehicle.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import List, Sequence, Tuple

SOURCE = "FordScope synthetic demo fixtures · UNVERIFIED · NO VEHICLE APPLICATION"
_CAVEAT = "Synthetic display example only. Never apply to a vehicle."


@dataclass(frozen=True)
class AsBuiltFeatureRef:
    """One fictional setting presented by the read-only catalog browser."""

    key: str
    name: str
    module: str
    module_addr: int
    block_line: str
    bits: str
    kind: str
    options: Tuple[Tuple[str, str], ...]
    my: str = "none"
    verified: bool = False
    note: str = _CAVEAT
    module_confidence: str = "synthetic"

    def address_bytes(self) -> Tuple[int, int, int, int]:
        """(addr_hi, addr_lo, block, line) parsed from ``block_line`` (all hex)."""
        mod, block, line = self.block_line.split("-")
        a = int(mod, 16)
        return (a >> 8) & 0xFF, a & 0xFF, int(block, 16), int(line, 16)


def additive_checksum(block_line: str, data: bytes) -> int:
    """The Ford As-Built per-line additive checksum = (sum of the four label bytes + the data
    bytes) mod 256.

    The example 901-01-01 has label sum 0x0C. Five data bytes of 0x11
    add 0x55, giving a trailing checksum byte of 0x61.
    """
    mod, block, line = block_line.split("-")
    a = int(mod, 16)
    label = ((a >> 8) & 0xFF, a & 0xFF, int(block, 16), int(line, 16))
    return (sum(label) + sum(data)) & 0xFF


def parse_hex_bytes(text: str) -> bytes:
    """Parse a hex-bytes string flexibly: accepts a bare run of hex digits
    ("0101010101") or space-separated byte pairs ("01 01 01 01 01") -- both forms a
    user might paste from a forum post or FORScan export. Raises ``ValueError`` (never
    crashes with something less clear) on odd-length hex, non-hex characters, or empty
    input; never silently truncates or guesses.
    """
    compact = text.replace(" ", "")
    if not compact:
        raise ValueError("no hex digits given")
    return bytes.fromhex(compact)


@dataclass(frozen=True)
class AsBuiltLineCheck:
    """Result of checking a full As-Built line value's trailing checksum byte."""

    valid: bool               # True if the stored trailing byte matches the recomputed one
    expected_checksum: int    # what the checksum SHOULD be, per additive_checksum()
    actual_checksum: int      # the trailing byte as given in the line value


def verify_full_line(block_line: str, full_line_hex: str) -> AsBuiltLineCheck:
    """Check the additive checksum of a line such as 901-01-01 111111111161.

    This checks arithmetic only. It cannot validate a vehicle configuration.

    Raises ``ValueError`` on a malformed label (no "mod-block-line" dashes) or hex that
    doesn't parse (odd length, non-hex characters, or fewer than one byte total i.e. no
    room for a checksum byte) -- never crashes uninformatively or fabricates a result.
    """
    raw = parse_hex_bytes(full_line_hex)
    if len(raw) < 1:
        raise ValueError("full line value needs at least a trailing checksum byte")
    data, actual = raw[:-1], raw[-1]
    expected = additive_checksum(block_line, data)
    return AsBuiltLineCheck(valid=expected == actual, expected_checksum=expected, actual_checksum=actual)


# These non-vehicle labels exercise name, address, text and checksum matching.
# The legacy export name is part of the Python API.
FUSION_2016_ASBUILT: Tuple[AsBuiltFeatureRef, ...] = (
    AsBuiltFeatureRef(
        "demo_palette", "Demo palette", "DEMO", 0x901, "901-01-01",
        "XXXX XXXX XXxx", "full_line",
        (("111111111161", "blue"), ("00000000000C", "grey")),
    ),
    AsBuiltFeatureRef(
        "chime_preview", "Chime preview", "DEMO", 0x901, "901-02-01",
        "Xxxx xxxx xxxx", "nibble", (("1", "play"), ("0", "mute")),
    ),
    AsBuiltFeatureRef(
        "chime_style", "Chime style", "DEMO", 0x901, "901-03-01",
        "xXxx xxxx xxxx", "nibble", (("2", "light"), ("3", "bright")),
    ),
    AsBuiltFeatureRef(
        "panel_density", "Panel density", "PANEL", 0x902, "902-01-01",
        "XXXX XXXX XXxx", "full_line",
        (("2222222222B7", "compact"), ("00000000000D", "wide")),
    ),
    AsBuiltFeatureRef(
        "panel_clock", "Panel clock", "PANEL", 0x902, "902-02-01",
        "XXXX XXXX XXxx", "full_line",
        (("33333333330D", "digital"), ("00000000000E", "analog")),
    ),
    AsBuiltFeatureRef(
        "panel_shape", "Panel shape", "PANEL", 0x902, "902-03-01",
        "xxXX xxxx xxxx", "byte", (("04", "round"), ("05", "square")),
    ),
    AsBuiltFeatureRef(
        "panel_scale", "Panel scale", "PANEL", 0x902, "902-04-01",
        "xxxx XXxx xxxx", "byte", (("10", "small"), ("20", "large")),
    ),
    AsBuiltFeatureRef(
        "spark_scene", "Spark scene", "AUX", 0x9AF, "9AF-01-01",
        "XXXX XXXX XXxx", "full_line",
        (("44444444440E", "animated"), ("0000000000BA", "static")),
    ),
)


def features_at_block_line(
    block_line: str, catalog: Sequence[AsBuiltFeatureRef] = FUSION_2016_ASBUILT,
) -> List[AsBuiltFeatureRef]:
    """Return matching demo rows regardless of hex letter case or surrounding spaces."""
    needle = block_line.strip().lower()
    if not needle:
        return []
    return [f for f in catalog if f.block_line.lower() == needle]
