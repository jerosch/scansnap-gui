"""Scan profiles: named presets for output dir, duplex, resolution.

Stored in ~/.config/scansnap-gui/profiles.json.
"""
from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field
from pathlib import Path

PATH = Path("~/.config/scansnap-gui/profiles.json").expanduser()

# Over the network the scanner always delivers 300 dpi colour: panelbeater's
# d4 parameter block is captured verbatim and not fully decoded, so other
# values make d4 fail. See panelbeater/scanning.py.
NETWORK_FIXED_RESOLUTION = 300
RESOLUTION_CHOICES = [150, 300, 600]


@dataclass
class Profile:
    name: str = "Dokument"
    output_dir: str = "~/Documents/Scans"
    duplex: bool = True
    resolution: int = NETWORK_FIXED_RESOLUTION

    def expand(self) -> Path:
        return Path(self.output_dir).expanduser()


DEFAULT_PROFILES = [
    Profile(name="Dokument", duplex=True),
    Profile(name="Beleg (einseitig)", output_dir="~/Documents/Scans/Belege",
            duplex=False),
]


def load() -> list[Profile]:
    if PATH.is_file():
        try:
            raw = json.loads(PATH.read_text())
            return [Profile(**p) for p in raw]
        except (json.JSONDecodeError, TypeError):
            pass
    return [Profile(**asdict(p)) for p in DEFAULT_PROFILES]


def save(profiles: list[Profile]) -> None:
    PATH.parent.mkdir(parents=True, exist_ok=True)
    PATH.write_text(json.dumps([asdict(p) for p in profiles],
                               indent=2, ensure_ascii=False))
