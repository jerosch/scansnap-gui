# scansnap-gui

Ersatz für **ScanSnap Home** unter Linux, über WLAN, ohne Windows-VM.
Entwickelt und getestet mit einem **ScanSnap iX1600**. Weitere Modelle der
iX-Reihe sprechen dasselbe Protokoll, sind aber ungetestet.

Baut auf [panelbeater](https://github.com/appositeit/panelbeater) auf
(reverse-engineertes ScanSnap-Home-Netzwerkprotokoll) und besteht aus zwei
Teilen:

- **`scansnap-daemon`** ist der Host des Scanners, so wie es sonst ScanSnap
  Home wäre. Er läuft als systemd-User-Dienst im Hintergrund:
  - **Scan-Taste am Gerät:** Taste drücken, und das PDF landet im Zielordner.
  - **Folgt dem Panel:** Ist am Gerät ein anderer Rechner gewählt (z. B.
    ScanSnap Home in einer VM), hält er still und ignoriert die Taste. Wählt
    man diesen Rechner wieder, verbindet er sich neu.
  - **Repariert sich selbst:** Er legt sein Scan-Profil neu an, wenn
    ScanSnap Home es gelöscht hat, und trägt den Rechner wieder in die
    Host-Liste ein, falls er dort fehlt.
- **`scansnap-gui`** ist die Oberfläche:
  - Status von Dienst und Panel, z. B. „zeigt auf WIN-…“.
  - Scan-Knopf am Rechner.
  - Profile mit Zielordner, Duplex und Auflösung (150/200/300/600 dpi). Ein
    Profil wird als das der Scan-Taste am Gerät markiert.
  - Protokoll und die letzten Scans.

Was mit jedem Scan passiert:

- **Wie bei ScanSnap Home:**
  - geraderichten (an der Papierkante),
  - bündig aufs Blatt zuschneiden (auch Kassenbelege),
  - leere Rückseiten entfernen, auch mit Knick vom Falten,
  - Helligkeit angleichen: weißes Papier wird reinweiß, Thermopapier
    bleibt grau.
- **Zusätzlich:**
  - durchsuchbares PDF (OCR),
  - Dateiname `JJJJ-MM-TT_<erste Textzeile>.pdf`.

## Voraussetzungen

- Python ≥ 3.10.
- Für OCR und die Dateinamen: `tesseract` mit Sprachdaten und `poppler`,
  z. B. auf Arch:
  `sudo pacman -S tesseract tesseract-data-deu tesseract-data-eng tesseract-data-osd poppler`
- `~/.config/panelbeater/config`, Beispiel:

  ```ini
  [panelbeater]
  transport = network
  scanner = 192.168.0.7          # IP des Scanners
  output_dir = ~/Documents/Scans
  prof_id = <32 Hex-Zeichen>     # Id des eigenen Scan-Profils (frei wählbar)
  user_id = <32 Hex-Zeichen>     # Besitzer des Profils (frei wählbar)
  autocrop = yes
  tone = yes
  ocr_lang = deu+eng
  name_from_text = yes
  ```

  `prof_id` und `user_id` sind frei wählbare 32-stellige Hex-Werte, z. B.
  aus `python -c "import uuid; print(uuid.uuid4().hex)"`. Der Daemon legt
  das Profil damit selbst an.

## Installation

```sh
python3 -m venv ~/.local/share/scansnap-gui/venv
~/.local/share/scansnap-gui/venv/bin/pip install ".[ocr]"
cp contrib/scansnap-daemon.service ~/.config/systemd/user/
systemctl --user daemon-reload && systemctl --user enable --now scansnap-daemon
~/.local/share/scansnap-gui/venv/bin/scansnap-gui
```

Einmalig muss der Rechner in die Host-Liste des Scanners. Das macht der
Daemon beim Start selbst, alternativ `panelbeater enrol`. Danach am Display
des Scanners oben auf den Host-Namen tippen und diesen Rechner wählen. Die
Auswahl trifft nur das Panel; ein Rechner kann sie nicht setzen.

## Wie es funktioniert (iX1600)

Das Panel verbindet sich nur mit einem Rechner, wenn alle drei Bedingungen
erfüllt sind (Details:
[panelbeater#27](https://github.com/appositeit/panelbeater/issues/27)):

1. Der Rechner steht in der Host-Liste des Scanners.
2. Er ist am Panel ausgewählt.
3. Er besitzt mindestens ein Scan-Profil auf dem Scanner.

Profile sind tückisch. Gelesen werden nur die Profile des gerade gewählten
Rechners, aber jedes Schreiben ersetzt die Profile **aller** Rechner.
ScanSnap Home und dieser Daemon löschen sich deshalb gegenseitig die
Profile. Der Daemon legt seines bei Bedarf neu an. Parallelbetrieb mit
ScanSnap Home funktioniert also, aber Home muss sein Profil dann ebenfalls
selbst neu schreiben.

Der Daemon liest aus jeder Statusantwort, welcher Rechner am Panel gewählt
ist, und reagiert nur, wenn es dieser ist. Die GUI spricht nie selbst mit
dem Scanner, sondern nur über `$XDG_RUNTIME_DIR/scansnap-gui/daemon.sock`
mit dem Daemon.

## Stand

- panelbeater wird aus dem Fork-Branch
  [`jerosch/panelbeater@integration`](https://github.com/jerosch/panelbeater/tree/integration)
  installiert: aktuelles upstream-main plus die iX1600-Arbeit
  ([#25](https://github.com/appositeit/panelbeater/pull/25),
  [#27](https://github.com/appositeit/panelbeater/issues/27),
  [#28](https://github.com/appositeit/panelbeater/issues/28)).
- Getestet: ScanSnap iX1600, nur WLAN, Firmware-Oberfläche deutsch.

## Lizenz

GPL-2.0-or-later (wie panelbeater).
