# scansnap-gui

Desktop-GUI für Fujitsu/PFU **ScanSnap iX1300/iX1400/iX1500/iX1600** unter Linux —
scannen über WLAN, ohne ScanSnap Home, ohne Windows-VM.

Baut auf [panelbeater](https://github.com/appositeit/panelbeater) auf (reverse-engineertes
ScanSnap-Home-Netzwerkprotokoll) und liefert das, was ScanSnap Home kann und mehr:

- **Scan-Button** — host-gesteuerter Scan: Duplex, Blanko-Erkennung, PDF in `~/Documents/Scans`
- **Live-Status** — erreichbar / Papier / Schlafzustand des Scanners
- **Automodus** — erkennt eingelegtes Papier und scannt automatisch (Ersatz für den
  beim iX1600 noch defekten Panel-Knopf, vgl. panelbeater Issue #23)
- **Letzte Scans** — Doppelklick öffnet das PDF

## Setup

Voraussetzung: Der Rechner ist als Host im Scanner eingetragen und am Panel
ausgewählt (`panelbeater enrol`, dann am Display antippen). Profil- und User-ID
des Zielprofils gehören in `~/.config/panelbeater/config` (`prof_id`, `user_id`;
Details zum iX1600-Profil-Verhalten: panelbeater#23).

```sh
python3 -m venv .venv
.venv/bin/pip install -e .
.venv/bin/scansnap-gui
```

## Stand der Dinge

- Entwickelt und getestet mit ScanSnap iX1600 (Wi-Fi only, Firmware-UI deutsch)
- `panelbeater`-Abhängigkeit zeigt aktuell auf einen Fork-Branch, bis
  [panelbeater#25](https://github.com/appositeit/panelbeater/pull/25) gemerged ist —
  danach auf das Upstream-Repo umstellen.

## Lizenz

GPL-2.0-or-later (wie panelbeater).
