# Changelog

Alle nennenswerten Änderungen an diesem Projekt.
Format angelehnt an [Keep a Changelog](https://keepachangelog.com/de/1.1.0/), Versionierung nach [SemVer](https://semver.org/lang/de/). Die aktuelle Projektversion steht in `pyproject.toml`.

## [Unreleased]

### Added
- **WebForm-Export `webform`** (in `--export all`): erzeugt `bauphasen.module/` für den Thinkproject VDC Manager 4.2 — `data.js` mit Regeln only (Property-Namen `Pset:Property`, Rohwerte pro Phasen-Gruppe, THEME-Farben), keine GUIDs; das WebForm filtert zur Laufzeit per `filterByProperty`, legt pro Phase ein persistentes SmartSet an (`addPropertyTypeBookmark`), zeigt Bauteile isoliert/selektiert/gezoomt an und färbt sie per `addColorScheme`/`addColorItem`/`setActiveColorScheme`. API-Aufrufe per Live-Probe am VDC 4.2 verifiziert. Bei IFC-Änderungen (neue GUIDs) bleibt das WebForm gültig.

## [0.2.0] - 2026-12-02

### Added
- **Error-Log `<prefix>_Errors.csv`**: Objekte, deren Bauphase-/Rueckbauphase-Rohwert nicht in eine gültige Phase konvertiert werden konnte (kein/ungültiger/negativer Wert nach `coerce_phase_val`, inkl. Nicht-Datums-Texte im IfcDateTime-Modus), mit Spalten `Dateiname;GUID;Objektname;Bauphase;Rueckbauphase` (Rohwerte; UTF-8-BOM, `;`, CRLF). Neuer Export-Typ `errors`, in `--export all` enthalten; Warn-Log mit Anzahl im Laufbericht.

### Fixed
- **PyInstaller-Onefile (`bauablauf.spec`)**: `numpy` und `lark` werden von ifcopenshell 0.9 hart in der Importkette des reinen Property-Lesens importiert (`util/placement.py`, `util/selector.py`, `ifcopenshell/sql.py`) und dürfen nicht ausgeschlossen/stubbed werden — sonst `ImportError` im gefreezten Binary. Spec entsprechend korrigiert (Stub-Runtime-Hook `pyinstaller/runtime_hook_numpy_stub.py` entfernt), shapely/yaml/xml bleiben ausgeschlossen. Verifiziert per komplettem Build + Lauf auf dem Referenzmodell: 28 MB Onefile, Exporte identisch zum ungefreezten Lauf.

## [0.1.0] - 2026-11-29

### Added
- Initiales Python-Konsolen-Tool `bauablauf` (Konsolen-Nachbildung des HTML-Tools BSAG_IFC2Bauablauf, Use Case UCM 3509):
  - Sequentielles Lesen mehrerer IFC-Dateien (ifcopenshell): pro Datei werden nur die benötigten Merkmale extrahiert, das Modell wird sofort freigegeben (kein Tab-Absturz wie im Browser-Tool)
  - Standard-Attribuierung `CH_Ing_Uebergeordnet` (Bauphase/Rueckbauphase/Status) oder eigene PSet-/Property-Wahl (`--no-standard --psets ... --props-bau ... --props-rueck ...`)
  - Exporte: `<prefix>_Smartviews.bcsv`, `<prefix>_ClashRules.bcr`, `<prefix>.bcf` (BCF 2.1), `<prefix>_Searchsets.xml`, `<prefix>_Timeliner.csv`
  - Automatischer IfcDateTime-Modus (Datumswerte → chronologische Ordnungszahlen, Bestand-Erkennung, Dauern aus Datumsabständen) und numerischer Modus mit Text→Zahl-Extraktion (`--phase-separator`, `--phase-mode separator|trim|regex`, `--phase-manual ROH=ZAHL`, `--extract-csv`)
  - Phasen-Gruppierung/Verkettung/Offsets (`--chain-step`, `--link`, `--include-phase`, `--exclude-phase`, `--offset-global`, `--offset-per`), Status-Einfärbung, Farb-Overrides
  - Projekteinstellungen als JSON/CSV kompatibel zum HTML-Tool v4 (`--settings`, `--save-settings`, `--init-config`), Phasen-Annotationen (`--annotations`)
  - Unit-Tests und Vergleichstests gegen die Referenz-Outputs des Use Case (`tests/`)
