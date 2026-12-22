# AGENTS.md — bauablauf

## Commit / Push
- **Commit und Push auf GitHub nur nach expliziter Aufforderung durch den Benutzer.** Niemals von selbst committen oder pushen — auch nicht "zur Sicherheit" am Ende einer Aufgabe.

## Projekt
- Python-Konsolen-Tool `bauablauf` (Use Case UCM 3509 «Modellbasierte Planung Bauablauf»), src-Layout: `src/bauablauf/`.
- Einstieg: `./bauablauf.py DATEI.ifc ...`, `python3 -m bauablauf ...` oder nach `pip install .` der Befehl `bauablauf`.
- Einzige Laufzeit-Abhängigkeit: `ifcopenshell>=0.9` (`requirements.txt`).

## Tests
- `python3 -m unittest discover -s tests` aus dem Ordner `python/` (auf macOS steht nur `python3` zur Verfügung, nicht `python`).
- Die Vergleichstests in `tests/test_example.py` benötigen die Referenzdateien des Original-Repos (https://github.com/BuSAG/BSAG_IFC2Bauablauf) im Ordner `examples/` oder über `BAUABLAUF_REF_DIR`; ohne sie werden sie übersprungen.

## WebForm-Template (`src/bauablauf/webform_template/`)
- `index.html`, `bauphasen.js`, `config.json` werden von `export_webform.py` 1:1 in jedes exportierte `bauphasen.module/` kopiert — Änderungen wirken sich auf alle künftigen Exporte aus.
- VDC-API-Konventionen (per Live-Probe verifiziert): Farben als Floats 0..1 senden (VDC 4.2 clampt Werte >1 auf 1), `filterByProperty` mit `checkInherited=false`, OR-Bündelung von Rohwerten per Leerzeichen, `addColorItem` mit `{color:{r,g,b,a}, name, outline:true}`.
- `tests/test_units.py` prüft literal Strings aus dem Template (z. B. `test_cli_webform_export`) — bei Template-Änderungen die Tests mit anpassen.

## Export-Formate (nicht brechen)
- `.bcsv` LF; `.bcr` CRLF; CSV-Exporte UTF-8-BOM + `;` + CRLF; TimeLiner BOM + LF; BCF 2.1 als ZIP (stored) mit ARGB-Farben.
- Die fachliche Logik ist ein 1:1-Port des HTML-Tools BSAG_IFC2Bauablauf: gleiche Toleranzen (EPSILON=0.0001), gleiche Regelreihenfolgen, gleiche Formate. Toleranzen und Reihenfolgen nicht ändern.

## Changelog
- Jede nennenswerte Änderung unter `## [Unreleased]` in `CHANGELOG.md` dokumentieren (Keep a Changelog, auf Deutsch).
