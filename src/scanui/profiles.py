"""Scan profiles: named presets for output dir, duplex, resolution.

Stored in ~/.config/scansnap-gui/profiles.json. Shared by the GUI and the
daemon: the profile marked `button` is what the scanner's own Scan button
uses.
"""
from __future__ import annotations

import json
from dataclasses import asdict, dataclass, fields
from pathlib import Path

PATH = Path("~/.config/scansnap-gui/profiles.json").expanduser()

# What the scanner accepts over Wi-Fi (panelbeater sets it in the d4 block).
RESOLUTION_CHOICES = [150, 200, 300, 600]


@dataclass
class Profile:
    name: str = "Dokument"
    output_dir: str = "~/Documents/Scans"
    duplex: bool = True
    resolution: int = 300
    button: bool = False  # used by the Scan button on the scanner

    def expand(self) -> Path:
        return Path(self.output_dir).expanduser()


DEFAULT_PROFILES = [
    Profile(name="Dokument", duplex=True, button=True),
    Profile(name="Beleg (einseitig)", output_dir="~/Documents/Scans/Belege", duplex=False),
]


def _clean(profiles: list[Profile]) -> list[Profile]:
    """Exactly one profile drives the panel button; resolutions are valid."""
    if not profiles:
        profiles = [Profile(**asdict(p)) for p in DEFAULT_PROFILES]
    marked = [p for p in profiles if p.button]
    first = marked[0] if marked else profiles[0]
    for p in profiles:
        p.button = p is first
        if p.resolution not in RESOLUTION_CHOICES:
            p.resolution = 300
    return profiles


def load() -> list[Profile]:
    if PATH.is_file():
        try:
            raw = json.loads(PATH.read_text())
            known = {f.name for f in fields(Profile)}
            return _clean([Profile(**{k: v for k, v in p.items() if k in known}) for p in raw])
        except (json.JSONDecodeError, TypeError, AttributeError):
            pass
    return _clean([Profile(**asdict(p)) for p in DEFAULT_PROFILES])


def save(profiles: list[Profile]) -> None:
    PATH.parent.mkdir(parents=True, exist_ok=True)
    tmp = PATH.with_suffix(".tmp")
    tmp.write_text(json.dumps([asdict(p) for p in _clean(profiles)], indent=2, ensure_ascii=False))
    tmp.replace(PATH)  # the daemon reads this file at every button press
