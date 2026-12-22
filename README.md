# bauablauf — Python-Konsolen-Tool

Use Case **«Modellbasierte Planung Bauablauf»** (buildingSMART UCM:
https://ucm.buildingsmart.org/de/use-cases/3509/de)

Konsolen-Nachbildung des browserbasierten HTML-Tools **BSAG_IFC2Bauablauf**
(Original-Quellcode und Beispieldateien: https://github.com/BuSAG/BSAG_IFC2Bauablauf).

**Warum:** Das HTML-Tool lädt alle IFCs gleichzeitig in den Browser
(Rohpuffer + Text + Parser + Geometrie ≈ 5–8× Dateigröße) und stürzt bei
grossen Modellen ab (Tab-Absturz). Dieses Python-Tool verarbeitet die IFCs
**sequentiell in der Konsole**: pro Datei wird das Modell mit ifcopenshell
geöffnet, nur die benötigten Merkmale werden extrahiert
(`CH_Ing_Uebergeordnet.Bauphase` / `.Rueckbauphase`, optional `.Status`),
das Modell wird sofort wieder freigegeben. Im RAM bleibt nur die aggregierte
Elementliste.

## Installation

Variante A — nur Abhängigkeit installieren, Launcher direkt ausführen (ohne Installation):

```
pip install -r requirements.txt     # ifcopenshell
./bauablauf.py DATEI1.ifc ...         # ausführbare Datei im Projekt-Root
```

Variante B — als Paket installieren (dann steht der Befehl `bauablauf` überall zur Verfügung):

```
pip install .                        # installiert ifcopenshell und den Konsolen-Befehl "bauablauf"
bauablauf DATEI1.ifc ...
```

## Aufruf

```
./bauablauf.py DATEI1.ifc [DATEI2.ifc ...] [--glob "*.ifc"] --out AUSGABE/ [--export all]
# nach pip install .:  bauablauf DATEI1.ifc ...
# als Modul:           python -m bauablauf DATEI1.ifc ...
```

Beispiele:

```
# Alle Exporte aus einem Modell
./bauablauf.py modell.ifc --out ausgabe/ --export all

# Mit Projekteinstellungen aus dem HTML-Tool (JSON oder CSV, kompatibel v4)
./bauablauf.py modell.ifc --settings projekt.json \
    --out ausgabe/ --export bcsv,bcr,bcf,xml,timeliner --save-settings projekt_neu.csv

# Mehrere Teilmodelle (werden nacheinander verarbeitet und aggregiert)
./bauablauf.py --glob "modelle/*.ifc" --out ausgabe/
```

## Exporte (Auswahl über `--export all|bcsv,bcr,bcf,xml,timeliner,errors,webform`)

| Datei | Inhalt |
|---|---|
| `<prefix>_Smartviews.bcsv` | BIMcollab ZOOM SmartView-Set, je Phase ein SmartView (LF) |
| `<prefix>_ClashRules.bcr` | BIMcollab Clash Rules, je Phase eine CLASHRULE, nur gleichzeitig vorhandene Bauteile (CRLF) |
| `<prefix>.bcf` | BCF 2.1 (ZIP, stored): je Phase ein Topic mit markup/viewpoint + 1×1-Platzhalter-Snapshot (kein WebGL in der Konsole) |
| `<prefix>_Searchsets.xml` | Navisworks Selectionsets je Bau-/Rueckbauphasen-Rohwert |
| `<prefix>_Timeliner.csv` | Navisworks TimeLiner: `SyncID,Name` mit `BP_<p>` / `RB_<p>` (BOM+LF) |
| `<prefix>_Errors.csv` | Error-Log: Objekte, deren Bauphase/Rueckbauphase **nicht konvertiert** werden konnte — Spalten `Dateiname;GUID;Objektname;Bauphase;Rueckbauphase` (Rohwerte, BOM+CRLF) |
| `bauphasen.module/` | WebForm-Modul für den Thinkproject **VDC Manager 4.2**: Button „Farbschemas für Bauphasen erzeugen" filtert einmalig per `filterByProperty` und legt pro Phase ein persistentes ColorScheme mit ColorItems an (THEME-Farben); der Phasen-Klick schaltet nur das aktive Schema um, blendet Nicht-Phase-Objekte aus und zoomt auf die aktiven (Bau/Abbruch). Enthält nur Regeln (`data.js`: `Pset:Property`, Rohwerte pro Phase, Farben) — **keine GUIDs**, damit es bei IFC-Änderungen gültig bleibt. Installation: Ordner nach `<VDC-Projekt>/desite.modules/` kopieren, Kachel „Bauphasen" öffnen |

Bild-Exporte (PNG/JPEG/PDF/GIF) und der gefärbte IFC-Export sind **nicht**
Bestandteil (erfordern 3D-Rendering; bewusst weggelassen).

## Default-Konfiguration als Vorlage

Im Ordner `config/` liegen einsatzbereite Vorlagen (Format kompatibel zum HTML-Tool, Schema `UC-Bauablauf-Projekt` v4):

```
config/projekt_default.json     # alle Einstellungen als JSON (kommentierbar/versionsverwaltbar)
config/projekt_default.csv      # gleiches als CSV (Key;Wert, BOM, CRLF — Excel-kompatibel)
```

Anpassen und laden:

```
./bauablauf.py modell.ifc --settings config/projekt_default.json --out ausgabe/ --export all
```

Neue Vorlage jederzeit neu erzeugen (immer synchron zum Code):

```
./bauablauf.py --init-config meine_vorlage.json    # oder .csv
```

## Wichtige Optionen

- `--settings DATEI` / `--save-settings DATEI` — Projekt-JSON (`UC-Bauablauf-Projekt` v4) oder CSV lesen/schreiben, kompatibel zum HTML-Tool
- `--no-standard --psets ... --props-bau ... --props-rueck ...` — eigene Merkmals-Zuordnung (statt Standard `CH_Ing_Uebergeordnet` / `Bauphase` / `Rueckbauphase`)
- `--filter-unclassified` — Bauteile ohne Phaseninfo ausblenden
- `--phase-separator ,` `--phase-mode separator|trim|regex` (+ `--trim-start/--trim-end`, `--regex-pattern/--regex-flags/--regex-replace`), `--phase-manual ROH=ZAHL` — Text→Zahl-Extraktion; `--extract-csv DATEI` schreibt die Extraktions-Vorschau
- `--chain-step S`, `--link P1 P2`, `--include-phase P`, `--exclude-phase P`, `--offset-global G`, `--offset-per ROH=OFF` — Phasen-Gruppierung/Verkettung/Offsets
- `--no-status`, `--status-source pset:PSET:PROP|name|ifcClass`, `--status "WERT=LABEL:#HEX"` — Status-Einfärbung
- `--color-current-build #HEX` etc. — Farb-Overrides (current_build, current_demolish, already_built, bestand)
- `--annotations DATEI.json` — Phasen-Beschriebe/Dauern (erscheinen in BCF-Descriptions)
- `--top-view` — BCF-Draufsicht; `--email` — Autor; `--prefix` — Datei-Präfix; `--report-csv DATEI` — Element-Report

Der **IfcDateTime-Modus** wird automatisch erkannt (Bauphase/Rueckbauphase als
Datumswerte): Termine werden chronologisch in Ordnungszahlen überführt
(kleinstes Datum/< 1950 = Bestand), Exporte verwenden dann StringEquals-Regeln
auf die rohen Datumswerte, Dauern werden aus Datumsabständen berechnet.

## Onefile-Kompilierung mit PyInstaller (z.B. Windows .exe)

Das Tool kann zu einer einzigen Datei kompiliert werden (ifcopenshell inkl. nativer
Wrapper-Bibliothek wird ueber `collect_all` mitgepackt):

```
# Windows (cmd/PowerShell):
build_windows.bat
REM oder einzeln:
pip install -r requirements-build.txt
pyinstaller bauablauf.spec --clean --noconfirm
REM Ergebnis: dist\bauablauf.exe   (Aufruf: dist\bauablauf.exe modell.ifc --out ausgabe\ --export all)
```

Auf macOS/Linux analog: `pip install -r requirements-build.txt && pyinstaller bauablauf.spec --clean --noconfirm` → `dist/bauablauf`.

Hinweise:
- `bauablauf.spec` setzt `pathex=src` (Paket liegt im src-Layout) und `console=True`.
- UPX ist deaktiviert (`upx=False`), da es die ifcopenshell-Bibliothek beschaedigen kann.
- Die Konsolenausgabe wird mit `errors="replace"` gerendert, damit die Windows-Konsole (cp1252) bei Unicode-Logzeichen nicht abstürzt.

### Dateigrösse der Onefile

Das Tool liest nur Properties, keine Geometrie — deshalb werden die schweren
Geometrie-Bibliotheken **nicht** in die Onefile gepackt (sie werden von
ifcopenshell nur per `dlopen` bei Geometrie-Verarbeitung geladen):

| Massnahme in `bauablauf.spec` | Ersparnis ( unkomprimiertes Archiv) |
|---|---|
| OpenCASCADE `libTK*`, OpenCOLLADA, CGAL-/SVG-/GLB-Geometrie-Plugins entfernen (Filter auf `a.binaries` **nach** der Analyse — der ifcopenshell-Hook fügt sie sonst wieder hinzu) | ca. 88 MB |
| ifcopenshell-Datendateien entfernen (`*.ifc`-Beispiele, `util/schema/*`, `express/*`, `*.pyc`, `*.mvdxml`) | ca. 6 MB |
| `numpy` und `lark` **müssen gepackt werden** — ifcopenshell 0.9 importiert beide hart in der Importkette des reinen Property-Lesens (`util/placement.py`, `util/selector.py`, `ifcopenshell/sql.py`); ein Stub/exclude führt zu `ImportError` im gefreezten Binary | — |
| `shapely`, `yaml`, `xml` + unbenutzte Stdlib (`tkinter`, `unittest`, `email`, …) ausschliessen (nur Geometrie-/mvd-/draw-Module bzw. unbenutzt); `optimize=2` (Docstrings/Asserts entfernen); `strip=True` | ca. 5 MB |

Ergebnis (gemessen, macOS arm64, ifcopenshell 0.9, PyInstaller 6.22): **ca. 28 MB** Onefile.
Übrig bleiben unvermeidlich der ifcopenshell-Parser-Kern (Wrapper + `libifcopenshell.parse`
+ Schema-Parser), numpy/lark und die Python-Laufzeit.
Verifiziert: Die gefrorene Onefile erzeugt auf dem Referenzmodell exakt dieselben
Exporte wie das Referenz-Tool (Timeliner byte-identisch, bcsv/bcr/Searchsets
regel-identisch, BCF-Topics identisch), inkl. IfcDateTime-Modus (IFC2X3/IFC4).

Wer die Datei noch kleiner haben moechte (unter ~15 MB), muesste statt ifcopenshell
einen reinen Python-STEP-Parser verwenden (nur Property-Parsing, keine Geometrie) —
das waere ein bewusster Architekturwechsel.

## Tests

```
python3 -m unittest discover -s tests
```

Unit-Tests (Phasen-Parsing, Datum-Modus, Kategorisierung, Settings, synthetisches
IFC) plus Vergleichstests, die die Exporte semantisch mit den Referenz-Outputs
des Original-Tools vergleichen (GUIDs/Zeitstempel normalisiert).

Die Vergleichstests benötigen die Beispieldateien aus dem Original-Repository
(https://github.com/BuSAG/BSAG_IFC2Bauablauf): entweder in einen Ordner
`examples/` im Projekt-Root legen oder den Pfad über die Umgebungsvariable
`BAUABLAUF_REF_DIR` auf den Ordner mit den Dateien setzen, z.B.:

```
BAUABLAUF_REF_DIR=~/Downloads/BSAG_IFC2Bauablauf-main/Example/Examples python -m unittest discover -s tests
```

Ohne diese Dateien werden die Vergleichstests übersprungen (die Unit-Tests laufen immer).

## Aufbau

```
├── bauablauf.py          ausführbarer Launcher (./bauablauf.py ...) ohne Installation
├── pyproject.toml        Paket-Metadaten + Konsolen-Einstiegspunkt "bauablauf"
├── bauablauf.spec        PyInstaller-Spec für die Onefile-Kompilierung
├── pyinstaller/entry.py  PyInstaller-Einstiegspunkt (eigenes Unterverzeichnis, damit
│                         bauablauf.py das Paket bei der Analyse nicht ueberschattet)
├── build_windows.bat     Build-Skript Windows: pyinstaller -> dist\bauablauf.exe
├── requirements.txt      Laufzeit-Abhängigkeit (ifcopenshell)
├── requirements-build.txt  Build-Abhängigkeiten (ifcopenshell + pyinstaller)
├── config/               Default-Konfiguration als Vorlage (projekt_default.json/.csv)
├── src/bauablauf/
│   ├── cli.py            argparse + Ablauf (sequentielles Laden, Exporte)
│   ├── ifcmodel.py       ifcopenshell: scan_ifc (Pass 1) + extract_elements (Pass 2), Speicher-Freigabe
│   ├── phases.py         Phasen-Coercion, IfcDateTime-Modus, Offsets, Verkettung, Gruppen
│   ├── categorize.py     THEME/Farben, Status, Bucket-Logik (EPSILON=0.0001)
│   ├── export_bimcollab.py   .bcsv (LF) + .bcr (CRLF)
│   ├── export_navisworks.py  Searchsets .xml + TimeLiner .csv
│   ├── export_bcf.py     .bcf (ZIP)
│   ├── settings.py       Projekt-JSON v4 / CSV / Annotationen / Extraktions-CSV
│   └── util.py           uuid4, escXml, Farb-Helper, Zahlen-/Datum-Parsing, log
└── tests/                Unit-Tests + Vergleichstests gegen die Referenz-Outputs
```

Die fachliche Logik ist 1:1 aus dem HTML-Tool des Use Case portiert: gleiche
Toleranzen (EPSILON=0.0001), gleiche Regelreihenfolgen, gleiche Formate
(bcsv LF, bcr CRLF, CSV BOM, BCF ARGB-Farben, ZIP stored).

## Entstehung (Vibe-Coding)

Dieses Projekt ist ein reines **Vibe-Coding-Projekt**: Es wurde vollständig mit dem
KI-Coding-Agenten **Mistral Vibe** (Mistral AI) entwickelt — der Code entstand in
interaktiven Agent-Sessions aus fachlichen Vorgaben, Reviews und Iterationen, nicht
aus handgeschriebenem Code. Verwendetes Sprachmodell: **Mistral** (Modellfamilie von
Mistral AI, über die Mistral-API angebunden). Fachliche Entscheidungen (Funktionsumfang,
Exporte, Formate, Lizenz) und das Review der Ergebnisse lagen beim Autor.

## Lizenz / Herkunft

Dieses Projekt steht unter der **MIT-Lizenz** (siehe `LICENSE`) — gleiche Lizenz
wie das Original-Tool. Copyright: Bernd Distler (Python-Tool), BuSAG
(Original-Tool, dessen Lizenz- und Copyright-Vermerk erhalten bleibt). Es ist eine
eigenständige Weiterentwicklung im Sinne des Use Case «Modellbasierte Planung
Bauablauf» (UCM 3509, buildingSMART Switzerland).
Das Original-Tool und die Beispieldateien liegen unter
https://github.com/BuSAG/BSAG_IFC2Bauablauf, der Use Case unter
https://ucm.buildingsmart.org/de/use-cases/3509/de.
