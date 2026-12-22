# Changelog

Alle nennenswerten Änderungen an diesem Projekt.
Format angelehnt an [Keep a Changelog](https://keepachangelog.com/de/1.1.0/), Versionierung nach [SemVer](https://semver.org/lang/de/). Die aktuelle Projektversion steht in `pyproject.toml`.

## [Unreleased]

### Added
- **WebForm-Footer:** unten rechtsbündig (kleine graue Schrift) wird nur die Programmversion angezeigt — `data.js` trägt die `bauablaufVersion` (aus `__version__`), `index.html` das rechtsbündige `#footer`-Div, `bauphasen.js` rendert per `renderFooter()` die Version. Die verwendeten Bauteileigenschaften (`Pset:Property` mit allen xs-Datentypen, Bau-/Rückbau-Liste gemergt, Datentypen dedupliziert) werden nur noch im **Logging** ausgegeben, sobald die Checkbox „Logging" aktiviert ist (`logProperties()` im logchk-Handler).

### Removed
- **Cleanup:** toten Code entfernt — `load_ifc()`/`merge_file_data()` (ifcmodel.py), `phase_key_label()` (phases.py), `bcf_color()` (categorize.py), `save_annotations_file()` (settings.py) — sowie ungenutzte Imports (`math` in cli.py/export_bimcollab.py, `THEME`/`fmt_phase_label` in export_bimcollab.py, `THEME`/`effective_statuses`/`DEFAULT_STATUSES`/`DEFAULT_STATUS_SOURCE` in cli.py, `js_str` in export_webform.py, `argb_to_ifc` in categorize.py, `os` in settings.py) und den ungenutzten Parameter `status_src` in export_bcf.py. `_raw_phase` (export_webform.py) ohne lokales `import math`/try-except.

### Fixed
- **`python -m bauablauf`:** `__main__.py` ruft jetzt `main()` statt `run()` — damit wird `errors="replace"` auf stdout/stderr gesetzt (Windows-Konsole cp1252, Unicode-Logzeichen), wie beim Launcher `bauablauf.py`.
- **Doku:** Test-Aufruf in README und Test-Docstrings auf `python3 -m unittest` korrigiert (auf macOS existiert nur `python3`).
- **WebForm-Datentypen:** alle IFC-Typen pro Rohwert werden erfasst (`searchset_raw_types` in `ifcmodel.py`) und exportiert — `allRaws` enthält pro (Property, xs-Datentyp) **einen** Eintrag, `properties` zusätzlich `datatypes` (Liste aller Typen). VDC 4.2 kann dieselbe Property mit verschiedenen xs-Typen führen (z. B. `xs:int` und `xs:double`); bisher wurde nur mit dem ersten Typ gefiltert, Objekte mit anderem Typ wären in „unclassified" gefallen. Das JS bündelt bereits nach `prop|dt` und filtert dann je dt einmal. Doppelnennung einer Property in Bau- und Rückbau-Liste wird dedupliziert (Rückbau gewinnt).
- **WebForm-Performance:** der `allRaws`-Filter (teuerster `filterByProperty`-Call) wird in `buildAllSchemes` **einmalig** berechnet und an `computeBuckets` übergeben — nicht mehr pro Phasen-Gruppe. `idsForRaws` dedupliziert die Treffer per Set (derselbe Rohwert kann unter mehreren dt matchen).
- **Cleanup:** ungenutzte Funktion `_group_has_phase` in `export_webform.py` entfernt; veralteter SmartSet-Kommentar im JS-Template korrigiert.

## [0.3.0] - 2026-12-10

### Added
- **WebForm-Export `webform`** (in `--export all`): erzeugt `bauphasen.module/` für den Thinkproject VDC Manager 4.2 — `data.js` mit Regeln only (Property-Namen `Pset:Property`, Rohwerte pro Phasen-Gruppe, THEME-Farben), keine GUIDs; das WebForm filtert zur Laufzeit per `filterByProperty`, legt pro Phase ein persistentes Farbschema an (`addColorScheme`/`addColorItem`), zeigt die Bauteile der Phase isoliert an, zoomt auf die aktiven (Bau/Abbruch) und färbt sie per `setActiveColorScheme`. API-Aufrufe per Live-Probe am VDC 4.2 verifiziert. Bei IFC-Änderungen (neue GUIDs) bleibt das WebForm gültig.
- **WebForm-Logging:** Checkbox „Logging" im WebForm — bei Aktivierung werden Zeitstempel-Logeinträge (`[Bauphasen HH:MM:ss.mmm] …`) inkl. Dauer pro Vorgang (Filter, SmartSet, Sichtbarkeit/Zoom, ColorScheme, Gesamtdauer) in die VDC-Debug-Konsole geschrieben (`console.log`, Konsole via `showConsole(true)` oder Button „Konsole").

- **WebForm:** Buttons „Alle anzeigen / Reset“ und „Farbschemas für Bauphasen erzeugen“ teilen sich eine CSS-Regel (`#all, #build`) — gleiche Höhe/Padding; über und unter den Buttons (zur Legende) derselbe Abstand (`#all, #legend { margin-top: 8px }`).
- **WebForm:** Checkbox **„Ohne Phaseninfo anzeigen“** — blendet `unclassified`-Objekte (ohne Bauphase/Rückbauphase) aus dem Modell aus (Umschalten ohne Rebuild der Schemes). **Default: deaktiviert** (unclassified ausgeblendet).
- **WebForm-Performance:** eigener Button **„Farbschemas für Bauphasen erzeugen“** — `filterByProperty` läuft nur noch einmalig beim (Neu-)Aufbauen aller Schemes; die Element-Zuordnung ist persistent im Projekt. Phasen-Klick schaltet nur noch `setActiveColorScheme(sid)` um und liest die aktiven Objekte aus den ColorItems. Bei Modelländerung (neue GUIDs) genügt erneutes „Erzeugen“. Zusätzlich `checkInherited=false` bei `filterByProperty` (probe v7: 674 ms statt 2463 ms pro Call bei 47 000 Objekten) und OR-Bündelung der Rohwerte pro Property (Leerzeichen = OR im DESITE-Filter) — ein Call pro Gruppe/Property statt pro Rohwert; Rohwerte mit Leerzeichen/`*`/`?` werden einzeln gefiltert.

### Fixed
- **WebForm-Farben:** `addColorItem` erwartet die Farbe als Objekt `{r,g,b,a}` (0–255) — ein `#hex`-String wurde als `{a:0,r:0,g:0,b:0}` übernommen (schwarz/transparent). Alpha kommt jetzt aus der THEME-Konfiguration (`ifcT`): `a = (1-ifcT)*255` (deckend 255, Abbruch 128).
- **WebForm-Duplikate:** ColorScheme und ColorItems werden per Name über `getColorSchemeList`/`getColorSchemeData` bzw. `getColorItemsFromColorScheme`/`getColorItemData` wiederverwendet statt neu angelegt; Element-Zuordnungen werden vor dem Neuaufbau per `removeAllElementsFromColorScheme` geleert.
- **WebForm-Sichtbarkeit/Zuordnung:** Kategorisierung jetzt wie im HTML-Tool (`categorize_for_phase_group`): `hidden` = bp > Phase (noch nicht gebaut) oder 0 < rp < Phase (bereits abgerissen) — diese Objekte werden **nicht angezeigt**; buckets current_build/current_demolish/already_built/bestand/unclassified. `data.js` trägt dafür pro Rohwert die Phasenzahl `ph` und pro Gruppe `phases`; sichtbare Objekte sind die Elemente des aktiven Schemes. ColorItems werden beim Neuaufbau **entfernt und frisch angelegt** (`removeColorItem` + `addColorItem`). Farbe wird als Objekt `{r,g,b,a}` in **Floats 0..1** gesendet (Kanäle durch 255 geteilt) — VDC 4.2 clampt Kanalwerte >1 auf 1, daher wurden bisher alle Farben außer reinem Rot weiß gerendert. **Bestand (Phase 0)** zeigt nur bp==0, **Endzustand** blendet alle Objekte mit rp>0 aus (abgerissen). Ohne Phaseninfo („unclassified“) landet in jeder Gruppe — auch Bestand — in einem eigenen Bucket mit eigener Farbe, nicht in „bestand“. Nach Auswahl einer Bauphase (und bei „Alle anzeigen“) ist **keine Selektion** mehr gesetzt (`clearSelection`); der Zoom auf die aktiven Objekte (Bau/Abbruch) bleibt bestehen.
- **WebForm-Farbformat:** `addColorItem` übernimmt die Farbe als verschachteltes Objekt `{color:{r,g,b,a}, name}` — flache `{r,g,b}`- oder `#hex`-Eingaben landen als `a:0` (weiß/transparent). Beim Wiederverwenden bestehender ColorItems wird zusätzlich `setColorItemData` aufgerufen (mit `outline:true` = Außenkanten), damit alte Items mit `a:0` aus früheren Läufen aktualisiert werden.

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
