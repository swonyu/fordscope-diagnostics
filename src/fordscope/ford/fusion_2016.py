"""2016 Ford Fusion S diagnostic profile with no live-validated module maps.

Scope assumption for the simulator profile: pre-facelift 2016 Fusion 2.5L I4,
no secure gateway. Other variants, including 2017+ models, are out of scope.
The catalog browser uses a separate set of fictional labels.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import List

from .addressing import AddressPair, eleven_bit_module

SCOPE = "2016 Ford Fusion S (pre-facelift, 2.5L I4, no secure gateway)"

# Confidence tags:
#   confirmed          - well-established (ISO 15765-4 + Ford address, corroborated)
#   confirm-on-vehicle - address known but presence on THIS build unverified
#   plausible          - address plausible, presence unverified
_CONFIDENCE = {"confirmed", "confirm-on-vehicle", "plausible"}


@dataclass(frozen=True)
class ModuleEntry:
    name: str
    address: int          # 11-bit diagnostic request id (response = +8)
    confidence: str
    note: str = ""


FUSION_2016_MODULES: List[ModuleEntry] = [
    ModuleEntry("PCM", 0x7E0, "confirmed", "Powertrain (2.5L I4)"),
    ModuleEntry("ABS", 0x760, "confirmed"),
    ModuleEntry("RCM", 0x737, "confirmed", "Restraints"),
    ModuleEntry("APIM", 0x7D0, "confirmed", "SYNC / infotainment"),
    ModuleEntry("IPC", 0x720, "confirmed", "Instrument cluster"),
    ModuleEntry("BCM", 0x726, "confirmed", "Body Control / Smart Junction Box"),
    ModuleEntry("TCM", 0x7E1, "confirm-on-vehicle", "6F35 is PCM-controlled; may have no separate live node"),
    ModuleEntry("HVAC", 0x733, "confirm-on-vehicle", "base S manual A/C may be BCM-handled"),
    ModuleEntry("PAM", 0x736, "plausible", "presence unverified"),
    ModuleEntry("OCS", 0x765, "plausible", "presence unverified"),
    ModuleEntry("SCCM", 0x724, "plausible", "address confirmed, presence unverified"),
    ModuleEntry("PSCM", 0x730, "plausible", "address confirmed, presence unverified"),
]


def confirmed_modules() -> List[AddressPair]:
    """Address pairs for the confirmed tier of the simulator profile."""
    return [
        eleven_bit_module(m.address, name=m.name)
        for m in FUSION_2016_MODULES
        if m.confidence == "confirmed"
    ]


def all_modules() -> List[AddressPair]:
    """Address pairs for every listed module (includes lower-confidence entries)."""
    return [eleven_bit_module(m.address, name=m.name) for m in FUSION_2016_MODULES]


@dataclass(frozen=True)
class AsBuiltNote:
    feature: str
    module: str
    block: str
    confidence: str
    note: str = ""


# Retain this import for older clients without shipping configuration pointers.
FUSION_2016_ASBUILT_NOTES: List[AsBuiltNote] = []
