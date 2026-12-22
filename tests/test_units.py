"""Unit-Tests: Phasen-Parsing, Datum-Modus, Kategorisierung, Settings, synthetisches IFC.

Aufruf:  python3 -m unittest discover -s tests   (aus dem Projekt-Root)
"""
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src"))

from bauablauf.util import num_from_string, parse_ifc_date, js_str, hex_to_bcf, argb_to_ifc
from bauablauf import phases as ph
from bauablauf import categorize as cat
from bauablauf.ifcmodel import Element, scan_ifc, extract_elements
from bauablauf import settings as st


def reset_phase_state():
    ph.PHASE_PARSE.update({"mode": "separator", "separator": ",", "trimStart": 0, "trimEnd": 0,
                           "regexPattern": "", "regexFlags": "g", "regexReplace": ""})
    ph.PHASE_MANUAL.clear()
    ph.PHASE_DATE = {"active": False, "order": {}, "info": [], "byOrdinal": {}, "ordToRaws": {}}
    ph.PHASE_OFFSET["global"] = 0.0
    ph.PHASE_OFFSET["perPhase"] = {}
    ph.PHASE_CHAIN_STEP = 0.0


class TestNumParsing(unittest.TestCase):
    def test_num_from_string(self):
        self.assertEqual(num_from_string("2,15", ","), 2.15)
        self.assertEqual(num_from_string("Phase 3", ","), 3.0)
        self.assertEqual(num_from_string("1.2.3", ","), 1.23)
        self.assertEqual(num_from_string("Etappe_1,2", ","), 1.2)
        self.assertIsNone(num_from_string("", ","))
        self.assertIsNone(num_from_string("abc", ","))
        self.assertEqual(num_from_string("-4,5", ","), -4.5)

    def test_js_str(self):
        self.assertEqual(js_str(3.0), "3")
        self.assertEqual(js_str(0.5), "0.5")
        self.assertEqual(js_str(11.01), "11.01")
        self.assertEqual(js_str("x"), "x")

    def test_parse_ifc_date(self):
        self.assertIsNotNone(parse_ifc_date("2026-07-06"))
        self.assertIsNotNone(parse_ifc_date("2026-07-27T16:48:00"))
        self.assertIsNotNone(parse_ifc_date("27.07.2026 16:48"))
        self.assertIsNotNone(parse_ifc_date("20260706"))
        self.assertIsNone(parse_ifc_date("kein datum"))
        self.assertIsNone(parse_ifc_date(5))
        self.assertEqual(parse_ifc_date("2026-07-06"), parse_ifc_date("2026-07-06T00:00:00"))


class TestCoerceAndDateMode(unittest.TestCase):
    def setUp(self):
        reset_phase_state()

    def test_coerce_numeric(self):
        self.assertEqual(ph.coerce_phase_val(3.0), 3.0)
        self.assertEqual(ph.coerce_phase_val("7,2"), 7.2)
        self.assertEqual(ph.coerce_phase_val(-1), -1.0)  # <-0-Filter erst in der Extraktion (numVal>=0)
        self.assertIsNone(ph.coerce_phase_val(None))

    def test_coerce_manual_override(self):
        ph.PHASE_MANUAL["2026-07-06"] = 5.0
        self.assertEqual(ph.coerce_phase_val("2026-07-06"), 5.0)

    def test_date_mode_detection(self):
        merged = {
            "2026-01-01T00:00:00": {"count": 10, "type": "IFCDATETIME"},   # min -> Bestand (0)
            "2026-07-06T00:00:00": {"count": 5, "type": "IFCDATETIME"},
            "2026-08-01T00:00:00": {"count": 2, "type": "IFCDATETIME"},
        }
        self.assertTrue(ph.detect_date_mode(merged))
        self.assertTrue(ph.PHASE_DATE["active"])
        self.assertEqual(ph.PHASE_DATE["order"][str(parse_ifc_date("2026-01-01T00:00:00"))], 0)
        self.assertEqual(ph.PHASE_DATE["order"][str(parse_ifc_date("2026-07-06T00:00:00"))], 1)
        self.assertEqual(ph.PHASE_DATE["order"][str(parse_ifc_date("2026-08-01T00:00:00"))], 2)
        self.assertEqual(ph.coerce_phase_val("2026-07-06T00:00:00"), 1.0)
        self.assertEqual(ph.coerce_phase_val("2026-01-01T00:00:00"), 0.0)  # Bestand
        self.assertEqual(len(ph.PHASE_DATE["info"]), 2)

    def test_date_mode_not_triggered_for_numbers(self):
        merged = {"3": {"count": 5, "type": "IFCREAL"}, "0": {"count": 2, "type": "IFCREAL"}}
        self.assertFalse(ph.detect_date_mode(merged))

    def test_date_durations(self):
        merged = {
            "2026-01-01T00:00:00": {"count": 1, "type": "IFCDATETIME"},
            "2026-07-06T00:00:00": {"count": 1, "type": "IFCDATETIME"},
            "2026-07-16T12:00:00": {"count": 1, "type": "IFCDATETIME"},
        }
        ph.detect_date_mode(merged)
        ann = {}
        ph.apply_date_phase_durations(ann)
        # ord 1: 2026-07-06, ord 2: 2026-07-16 12:00 -> Dauer = 10.5 Tage
        self.assertEqual(ann["Phase 1"]["durationDays"], 10.5)
        self.assertEqual(ann["Phase 1"]["description"], "2026-07-06")
        self.assertNotIn("durationDays", ann["Phase 2"])  # letzte Phase ohne Dauer


class TestCategorize(unittest.TestCase):
    def _el(self, gid, bp, rp, has=True, status=None):
        return Element(global_id=gid, ifc_type="IFCWALL", bauphase=bp, rueckbauphase=rp,
                       has_phase_info=has, status=status)

    def setUp(self):
        reset_phase_state()
        cat.status_config["enabled"] = True
        cat.status_config["statuses"] = [dict(s) for s in cat.DEFAULT_STATUSES]

    def test_single_phase(self):
        els = [self._el("a", 0, 0), self._el("b", 1, 0), self._el("c", 2, 0),
               self._el("d", 1, 2), self._el("e", 5, 0), self._el("f", 0, 3),
               self._el("g", 2, 0, status="Drittprojekt"), self._el("h", 9, 0, has=False)]
        c = cat.categorize_elements(els, 2, False, False)
        gids = {k: sorted(e["global_id"] for e in v) for k, v in c.items()}
        self.assertEqual(gids["bestand"], ["a", "f"])  # f: bp=0, rp=3 > phase -> "Noch Bestand"
        self.assertEqual(gids["already_built"], ["b"])
        self.assertEqual(gids["current_build"], ["c"])
        self.assertEqual(gids["current_demolish"], ["d"])
        self.assertEqual(gids["hidden"], ["e"])
        self.assertEqual(gids["unclassified"], ["h"])
        self.assertEqual(gids["status_Drittprojekt"], ["g"])  # Status ueberlagert

    def test_endzustand_und_bestand(self):
        els = [self._el("a", 0, 0), self._el("b", 2, 0), self._el("c", 2, 3)]
        c = cat.categorize_elements(els, 999999, False, True)
        self.assertEqual([e["global_id"] for e in c["hidden"]], ["c"])
        self.assertEqual(sorted(e["global_id"] for e in c["already_built"]), ["b"])
        self.assertEqual([e["global_id"] for e in c["bestand"]], ["a"])
        c = cat.categorize_elements(els, 0, True, False)
        self.assertEqual([e["global_id"] for e in c["bestand"]], ["a"])
        self.assertEqual(sorted(e["global_id"] for e in c["hidden"]), ["b", "c"])

    def test_group_range(self):
        els = [self._el("a", 7.1, 0), self._el("b", 7.2, 0), self._el("c", 7.15, 0),
               self._el("d", 6, 0), self._el("e", 8, 0), self._el("f", 0, 7.15)]
        group = {"label": "Phase 7.1+7.2", "phases": [7.1, 7.2], "isEnd": False, "isBest": False}
        c = cat.categorize_for_phase_group(els, group)
        gids = {k: sorted(e["global_id"] for e in v) for k, v in c.items()}
        self.assertEqual(gids["current_build"], ["a", "b"])
        self.assertEqual(gids["already_built"], ["c", "d"])  # bp=7.15 < phaseMax=7.2, rp=0 -> bereits gebaut
        self.assertEqual(gids["hidden"], ["e", "f"])  # e: bp>max; f: rp in Luecke zwischen Sub-Phasen

    def test_colors(self):
        self.assertEqual(hex_to_bcf("#fff90a"), "FFFFF90A")
        self.assertAlmostEqual(argb_to_ifc("80FFF90A")["t"], 1 - 128 / 255)  # wie JS: 1-a/255
        self.assertEqual(cat.sv_color("current_build"), [255, 0, 0, 255])
        self.assertEqual(cat.sv_color("current_demolish"), [255, 249, 10, 128])


SYNTH_IFC = """ISO-10303-21;
HEADER;
FILE_DESCRIPTION((''),'2;1');
FILE_NAME('test.ifc','2026-01-01T00:00:00',('a'),('b'),'x','y','z');
FILE_SCHEMA(('IFC4'));
ENDSEC;
DATA;
#1=IFCPROJECT('projGID',$,'P',$,$,$,$,$,$);
#2=IFCPROPERTYSINGLEVALUE('Bauphase',$,IFCDATETIME('2026-07-06T00:00:00'),$);
#3=IFCPROPERTYSINGLEVALUE('Rueckbauphase',$,IFCDATETIME('2026-01-01T00:00:00'),$);
#4=IFCPROPERTYSINGLEVALUE('Status',$,IFCLABEL('Baustelleneinrichtung'),$);
#5=IFCPROPERTYSET('psetCH',$,'CH_Ing_Uebergeordnet',$,(#2,#3,#4));
#6=IFCRELDEFINESBYPROPERTIES('rel1',$,$,$,(#10),#5);
#10=IFCWALL('wallGID1',$,'W1',$,$,$,$,$);
#20=IFCPROPERTYSINGLEVALUE('Bauphase',$,IFCLABEL('Etappe 2,5'),$);
#21=IFCPROPERTYSINGLEVALUE('Rueckbauphase',$,IFCREAL(0.),$);
#22=IFCPROPERTYSET('psetTX',$,'CH_Ing_Uebergeordnet',$,(#20,#21));
#23=IFCRELDEFINESBYPROPERTIES('rel2',$,$,$,(#11),#22);
#11=IFCSLAB('slabGID1',$,'S1',$,$,$,$,$);
#12=IFCWALL('wallErrGID',$,'W-Error',$,$,$,$,$);
#30=IFCPROPERTYSINGLEVALUE('Bauphase',$,IFCLABEL('kein Wert'),$);
#31=IFCPROPERTYSINGLEVALUE('Rueckbauphase',$,IFCLABEL('auch nicht'),$);
#32=IFCPROPERTYSET('psetErr',$,'CH_Ing_Uebergeordnet',$,(#30,#31));
#33=IFCRELDEFINESBYPROPERTIES('rel3',$,$,$,(#12),#32);
ENDSEC;
END-ISO-10303-21;
"""


class TestSyntheticIfc(unittest.TestCase):
    """Synthetisches IFC: Datum-Modus + Text-Extraktion + Status via ifcopenshell."""

    @classmethod
    def setUpClass(cls):
        reset_phase_state()
        cls.tmp = tempfile.mkdtemp(prefix="bauablauf_synth_")
        cls.path = os.path.join(cls.tmp, "synth.ifc")
        with open(cls.path, "w", encoding="utf-8") as fh:
            fh.write(SYNTH_IFC)
        psets, bau, rueck = ["CH_Ing_Uebergeordnet"], ["Bauphase"], ["Rueckbauphase"]
        cls.scan = scan_ifc(cls.path, psets, bau, rueck)
        from bauablauf.ifcmodel import merge_typed_values
        merged = merge_typed_values([cls.scan])
        cls.date_active = ph.detect_date_mode(merged)
        cls.elements, cls.status_map, cls.errors = extract_elements(
            cls.path, psets, bau, rueck,
            status_source={"type": "pset", "psetName": "CH_Ing_Uebergeordnet", "propertyName": "Status"})

    def setUp(self):
        reset_phase_state()

    def test_scan_typed_values(self):
        # Rohwerte enthalten IfcDateTime-Strings und den Text 'Etappe 2,5'
        raws = set(self.scan.typed_values)
        self.assertIn("2026-07-06T00:00:00", raws)
        self.assertIn("Etappe 2,5", raws)
        self.assertEqual(self.scan.typed_values["2026-07-06T00:00:00"]["type"], "IFCDATETIME")

    def test_date_mode_and_elements(self):
        self.assertTrue(self.date_active)
        by_gid = {e.global_id: e for e in self.elements}
        wall = by_gid["wallGID1"]
        # 2026-07-06 -> Ordnungszahl 1 (2026-01-01 ist min -> Bestand 0)
        self.assertEqual(wall.bauphase, 1.0)
        self.assertEqual(wall.rueckbauphase, 0.0)
        self.assertTrue(wall.has_phase_info)
        self.assertEqual(self.status_map.get("wallGID1"), "Baustelleneinrichtung")

    def test_ifc2x3_datetime_tuple(self):
        """IFC2X3: ifcopenshell liefert IfcDateTime als 1-Tupel -> muss wie JS-String aufgeloest werden."""
        ifc2x3 = SYNTH_IFC.replace("FILE_SCHEMA(('IFC4'))", "FILE_SCHEMA(('IFC2X3'))")
        p = os.path.join(tempfile.mkdtemp(prefix="bauablauf_2x3_"), "synth2x3.ifc")
        with open(p, "w", encoding="utf-8") as fh:
            fh.write(ifc2x3)
        reset_phase_state()
        scan = scan_ifc(p, ["CH_Ing_Uebergeordnet"], ["Bauphase"], ["Rueckbauphase"])
        self.assertIn("2026-07-06T00:00:00", scan.typed_values)   # Tupel aufgeloest, nicht "('...',)"
        self.assertEqual(scan.typed_values["2026-07-06T00:00:00"]["type"], "IFCDATETIME")
        merged = {k: v for k, v in scan.typed_values.items()}
        self.assertTrue(ph.detect_date_mode(merged))
        els, smap, errs = extract_elements(p, ["CH_Ing_Uebergeordnet"], ["Bauphase"], ["Rueckbauphase"])
        wall = next(e for e in els if e.global_id == "wallGID1")
        self.assertEqual(wall.bauphase, 1.0)   # 2026-07-06 -> Ordnungszahl 1 (2026-01-01 = Bestand)
        self.assertEqual(wall.rueckbauphase, 0.0)
        self.assertIn("wallErrGID", {e.global_id for e in errs})

    def test_error_log(self):
        """Nicht konvertierbare Rohwerte landen im Error-Log mit Rohwerten + Objektname."""
        errs = {e.global_id: e for e in self.errors}
        self.assertIn("wallErrGID", errs)
        e = errs["wallErrGID"]
        self.assertEqual(e.file, "synth.ifc")
        self.assertEqual(e.name, "W-Error")
        self.assertEqual(e.bau_raw, "kein Wert")
        self.assertEqual(e.rueck_raw, "auch nicht")
        # slabGID1: 'Etappe 2,5' ist im aktiven Datum-Modus nicht konvertierbar -> Fehler
        self.assertEqual(errs["slabGID1"].bau_raw, "Etappe 2,5")
        self.assertEqual(errs["slabGID1"].rueck_raw, "0")   # 0 ist gueltig, nur Bauphase fehlschlaegt
        # rein datumsbasiertes Objekt darf nicht im Error-Log stehen
        self.assertNotIn("wallGID1", errs)

    def test_cli_errors_export(self):
        """--export errors schreibt <prefix>_Errors.csv mit Kopfzeile + BOM + CRLF."""
        from bauablauf.cli import run
        out = tempfile.mkdtemp(prefix="bauablauf_err_")
        rc = run([self.path, "--out", out, "--export", "errors"])
        self.assertEqual(rc, 0)
        p = os.path.join(out, "UC_Bauablauf_Errors.csv")
        self.assertTrue(os.path.isfile(p))
        raw = open(p, "rb").read()
        self.assertTrue(raw.startswith(b"\xef\xbb\xbf"))
        self.assertIn(b"\r\n", raw)
        t = raw.decode("utf-8-sig")
        lines = t.split("\r\n")
        self.assertEqual(lines[0], "Dateiname;GUID;Objektname;Bauphase;Rueckbauphase")
        self.assertIn("wallErrGID", t)
        self.assertIn("kein Wert", t)
        self.assertIn("auch nicht", t)

    def test_cli_webform_export(self):
        """--export webform schreibt bauphasen.module/ mit data.js (Regeln, keine GUIDs)."""
        from bauablauf.cli import run
        out = tempfile.mkdtemp(prefix="bauablauf_wf_")
        rc = run([self.path, "--out", out, "--export", "webform"])
        self.assertEqual(rc, 0)
        mod = os.path.join(out, "bauphasen.module")
        for f in ("config.json", "index.html", "bauphasen.js", "data.js"):
            self.assertTrue(os.path.isfile(os.path.join(mod, f)), f)
        txt = open(os.path.join(mod, "data.js"), encoding="utf-8").read()
        self.assertTrue(txt.startswith("window.BAUPHASEN_DATA = "))
        self.assertIn("CH_Ing_Uebergeordnet:Bauphase", txt)   # Pset:Property
        self.assertIn("2026-07-06T00:00:00", txt)              # Rohwert der Phase
        self.assertIn('"bauablaufVersion"', txt)               # Programmversion im data.js (Footer)
        self.assertNotIn("wallGID1", txt)                      # keine GUIDs im Export
        self.assertNotIn("wallErrGID", txt)
        # Logging-Checkbox + log()-Aufrufe im Template
        html = open(os.path.join(mod, "index.html"), encoding="utf-8").read()
        js = open(os.path.join(mod, "bauphasen.js"), encoding="utf-8").read()
        self.assertIn('id="logchk"', html)
        self.assertIn('id="unclchk"', html)                   # Checkbox unclassified
        self.assertIn('id="footer"', html)                     # Footer: nur Version, rechtsbuendig
        self.assertIn("text-align: right", html)
        self.assertIn("function renderFooter(", js)
        self.assertIn("function logProperties(", js)           # Properties nur noch im Logging
        self.assertIn("if (LOG_ENABLED) logProperties()", js)
        self.assertIn("#all, #build", html)                   # beide Buttons gleich hoch (gleiches padding)
        self.assertIn("#all, #legend", html)                  # gleicher Abstand ueber/unter den Buttons
        self.assertNotIn('id="unclchk" checked', html)        # Default: nicht angehakt
        self.assertIn("let SHOW_UNCLASSIFIED = false", js)
        self.assertIn("minus(B_0, R_pos)", js)                # Endzustand: rp>0 nicht als Bestand
        self.assertIn("bestand: B_0, unclassified: uncl", js) # Bestand: unclassified eigener Bucket
        self.assertIn("clearSelection()", js)                 # nach Phasenwahl keine Selektion
        self.assertIn("removeColorItem(iid)", js)             # stale a:0-Items werden entfernt, nicht nur setColorItemData
        self.assertIn("colorObj.r / 255", js)                 # VDC clamped Farbkanäle >1 auf 1 -> Floats 0..1 senden
        self.assertIn("computeBuckets(api, g, all, allPh)", js)  # allRaws-Filter wird einmalig vorbelegt
        self.assertIn("[...new Set(ids)]", js)                # idsForRaws dedupliziert Treffer
        self.assertNotIn("SmartSet", js)                      # kein veraltetes SmartSet-Design mehr
        self.assertNotIn("setElementsSelected(true", js)
        self.assertIn("isBest", js)                           # Bestand: nur bp==0 sichtbar
        self.assertIn("function log(", js)
        self.assertIn("toISOString()", js)                     # Zeitstempel
        # Farbschema-Vorausaufbau: eigener Button, Klick nur noch setActiveColorScheme
        self.assertIn("buildAllSchemes", html)
        self.assertIn("function buildAllSchemes(", js)
        self.assertIn("setActiveColorScheme(sid)", js)
        self.assertIn("getElementsFromColorItem", js)          # aktive Objekte aus dem Scheme
        self.assertIn('join(" ")', js)                         # OR-Bündelung (Leerzeichen = OR)
        self.assertIn("checkInherited=false", js) or self.assertIn(", false, \"geometry\")", js)

    def test_text_extraction(self):
        reset_phase_state()
        # ohne Datum-Modus: 'Etappe 2,5' -> 2.5
        self.assertEqual(ph.coerce_phase_val("Etappe 2,5"), 2.5)
        ph.PHASE_PARSE["mode"] = "regex"
        ph.PHASE_PARSE["regexPattern"] = r"^Etappe "
        ph.PHASE_PARSE["regexReplace"] = ""
        self.assertEqual(ph.coerce_phase_val("Etappe 2,5"), 2.5)
        ph.PHASE_PARSE["mode"] = "trim"
        ph.PHASE_PARSE["trimStart"] = 7
        self.assertEqual(ph.coerce_phase_val("Etappe 2,5"), 2.5)


class TestInitConfig(unittest.TestCase):
    def test_init_config_template(self):
        """--init-config schreibt eine ladbare Default-Vorlage (JSON + CSV)."""
        import json as jsonmod
        from bauablauf.cli import run
        tmp = tempfile.mkdtemp(prefix="bauablauf_cfg_")
        pj, pc = os.path.join(tmp, "default.json"), os.path.join(tmp, "default.csv")
        self.assertEqual(run(["--init-config", pj]), 0)
        self.assertEqual(run(["--init-config", pc]), 0)
        d = jsonmod.load(open(pj, encoding="utf-8"))
        self.assertEqual(d["schema"], "UC-Bauablauf-Projekt")
        self.assertEqual(d["version"], 4)
        self.assertEqual(d["phaseSeparator"], ",")
        self.assertTrue(d["standard"])
        self.assertEqual(d["status"]["statuses"][0]["value"], "Baustelleneinrichtung")
        # CSV-Vorlage muss wieder ladbar sein und gleiche Werte liefern
        d2 = st.load_project_file(pc)
        self.assertEqual(d2["phaseSeparator"], ",")
        self.assertTrue(d2["standard"])
        self.assertEqual(d2["status"]["enabled"], True)


class TestSettings(unittest.TestCase):
    def test_csv_roundtrip_keys(self):
        d = st.default_project_data()
        d["project"]["number"] = "1234.56"
        d["phaseManual"] = {"roh": 2.5}
        d["annotations"] = {"Phase 2": {"description": "Test", "durationDays": 10}}
        import tempfile, os
        p = os.path.join(tempfile.mkdtemp(), "p.csv")
        st.save_project_file(d, p)
        raw = open(p, "rb").read()
        self.assertTrue(raw.startswith(b"\xef\xbb\xbf"))  # BOM
        self.assertIn(b"\r\n", raw)                       # CRLF
        d2 = st.load_project_file(p)
        self.assertEqual(d2["project"]["number"], "1234.56")
        self.assertEqual(d2["phaseManual"]["roh"], 2.5)
        self.assertEqual(d2["annotations"]["Phase 2"]["description"], "Test")
        self.assertEqual(d2["annotations"]["Phase 2"]["durationDays"], 10.0)

    def test_extraction_csv(self):
        import tempfile, os
        p = os.path.join(tempfile.mkdtemp(), "ex.csv")
        st.write_extraction_csv([{"raw": "Etappe 2,5", "count": 3, "res": 2.5, "manual": None},
                                 {"raw": "x", "count": 1, "res": None, "manual": 7.0}], p)
        t = open(p, encoding="utf-8-sig", newline="").read()
        lines = t.split("\r\n")
        self.assertEqual(lines[0], '"Attributwert";"Anzahl";"Ergebnis";"Manuell"')
        self.assertIn('"Etappe 2,5";"3";"2.5";""', lines[1])
        m = st.parse_extraction_csv(p)
        self.assertEqual(m, {"x": 7.0})

    def test_error_log_csv(self):
        import tempfile, os
        from bauablauf.export_errors import export_errors_csv
        from bauablauf.ifcmodel import PhaseError
        p = os.path.join(tempfile.mkdtemp(), "errors.csv")
        export_errors_csv(p, [PhaseError(file="a.ifc", global_id="G1", name='W "x";1',
                                         bau_raw="kein Wert", rueck_raw=""),
                              PhaseError(file="b.ifc", global_id="G2", name="S", bau_raw="", rueck_raw="?")])
        raw = open(p, "rb").read()
        self.assertTrue(raw.startswith(b"\xef\xbb\xbf"))   # BOM
        self.assertIn(b"\r\n", raw)                        # CRLF
        lines = raw.decode("utf-8-sig").split("\r\n")
        self.assertEqual(lines[0], "Dateiname;GUID;Objektname;Bauphase;Rueckbauphase")
        self.assertEqual(lines[1], 'a.ifc;G1;"W ""x"";1";kein Wert;')
        self.assertEqual(lines[2], "b.ifc;G2;S;;?")
        # leere Liste -> nur Kopfzeile
        p2 = os.path.join(tempfile.mkdtemp(), "empty.csv")
        export_errors_csv(p2, [])
        self.assertEqual(open(p2, encoding="utf-8-sig", newline="").read().split("\r\n")[0],
                         "Dateiname;GUID;Objektname;Bauphase;Rueckbauphase")


class TestWebformData(unittest.TestCase):
    """build_webform_data: Gruppen/Rohwerte/Properties/Farben, keine GUIDs."""

    def setUp(self):
        reset_phase_state()

    def _combos(self):
        return [
            {"pset": "CH_Ing_Uebergeordnet", "prop": "Bauphase",
             "raws": {"2026-07-06T00:00:00": "IFCDATETIME", "2026-01-01T00:00:00": "IFCDATETIME"},
             "is_rueck": False},
            {"pset": "CH_Ing_Uebergeordnet", "prop": "Rueckbauphase",
             "raws": {"2026-01-01T00:00:00": "IFCDATETIME"}, "is_rueck": True},
        ]

    def test_datum_modus_gruppen(self):
        from bauablauf.export_webform import build_webform_data, export_webform
        merged = {"2026-07-06T00:00:00": {"count": 5, "type": "IFCDATETIME"},
                  "2026-01-01T00:00:00": {"count": 5, "type": "IFCDATETIME"}}
        self.assertTrue(ph.detect_date_mode(merged))
        groups = ph.get_export_phase_groups(ph.build_phase_config([1.0]))
        colors = {k: cat.THEME[k] for k in
                  ("bestand", "already_built", "current_build", "current_demolish", "unclassified")}
        data = build_webform_data(groups, [("CH_Ing_Uebergeordnet", "Bauphase")],
                                  [("CH_Ing_Uebergeordnet", "Rueckbauphase")],
                                  self._combos(), colors)
        # Property-Name im VDC-Format Pset:Property
        self.assertEqual(data["properties"]["bau"][0]["name"], "CH_Ing_Uebergeordnet:Bauphase")
        self.assertEqual(data["properties"]["bau"][0]["datatype"], "xs:string")  # IfcDateTime -> xs:string
        self.assertTrue(data["dateMode"])
        labels = [g["label"] for g in data["groups"]]
        self.assertIn("Bestand", labels)
        self.assertIn("Endzustand", labels)
        g_phase = next(g for g in data["groups"] if g["label"] == "2026-07-06")
        self.assertEqual(g_phase["phases"], [1.0])
        self.assertTrue(any(r["raw"] == "2026-07-06T00:00:00" and r["ph"] == 1.0
                            and r["prop"] == "CH_Ing_Uebergeordnet:Bauphase"
                            for r in g_phase["bauRaws"]))
        # globale Rohwertliste mit Phasenzahl (unclassified + JS-seitige Zuordnung)
        self.assertTrue(any(r["raw"] == "2026-07-06T00:00:00" and r["ph"] == 1.0 and not r["isRueck"]
                            for r in data["allRaws"]))
        self.assertTrue(any(r["isRueck"] and r["ph"] == 0.0 for r in data["allRaws"]))
        for g in data["groups"]:
            self.assertIn("phases", g)
            for r in g["bauRaws"] + g["rueckRaws"]:
                self.assertIn("ph", r)
        # THEME-Farben als {r,g,b,a,hex}; Alpha aus ifcT: deckend a=255, Abbruch (0.5) a=128
        self.assertEqual(data["colors"]["current_build"],
                         {"r": 255, "g": 0, "b": 0, "a": 255, "hex": "#FF0000"})
        self.assertEqual(data["colors"]["current_demolish"]["a"], 128)
        self.assertTrue(data["colors"]["current_demolish"]["hex"].startswith("#"))
        # keine GUIDs/Elementdaten im Export
        import json as jsonmod
        s = jsonmod.dumps(data)
        self.assertNotIn("wallGID1", s)
        self.assertNotIn("elements", data)

    def test_export_schreibt_modul(self):
        import json as jsonmod
        from bauablauf.export_webform import build_webform_data, export_webform
        groups = [{"label": "Phase 3", "phases": [3.0], "isBest": False, "isEnd": False}]
        combos = [{"pset": "P", "prop": "Bauphase",
                   "raws": {"LF 3": "IFCLABEL", "3": "IFCINTEGER", "1": "IFCINTEGER", "0": "IFCINTEGER"},
                   "is_rueck": False}]
        colors = {"current_build": cat.THEME["current_build"]}
        data = build_webform_data(groups, [("P", "Bauphase")], [], combos, colors)
        # numerischer Modus: jeder Rohwert mit Phasenzahl ph
        g = data["groups"][0]
        self.assertEqual(g["phases"], [3.0])
        byRaw = {r["raw"]: r["ph"] for r in g["bauRaws"]}
        self.assertEqual(byRaw, {"LF 3": 3.0, "3": 3.0, "1": 1.0, "0": 0.0})
        self.assertEqual({r["raw"]: r["ph"] for r in data["allRaws"]}, byRaw)
        self.assertEqual(data["properties"]["bau"][0]["datatype"], "xs:string")  # erster Typ IFCLABEL
        tmp = tempfile.mkdtemp(prefix="bauablauf_wfmod_")
        mod = export_webform(tmp, "UC_Bauablauf", data)
        self.assertTrue(mod.endswith("bauphasen.module"))
        for f in ("config.json", "index.html", "bauphasen.js", "data.js"):
            self.assertTrue(os.path.isfile(os.path.join(mod, f)), f)
        txt = open(os.path.join(mod, "data.js"), encoding="utf-8").read()
        parsed = jsonmod.loads(txt[len("window.BAUPHASEN_DATA = "):].rstrip().rstrip(";"))
        self.assertEqual(parsed["prefix"], "UC_Bauablauf")
        self.assertEqual(parsed["groups"][0]["label"], "Phase 3")
        from bauablauf import __version__
        self.assertEqual(parsed["bauablaufVersion"], __version__)

    def test_mehrere_datentypen_pro_raw(self):
        """raw_types: pro (Property, xs-Datentyp) ein allRaws-Eintrag; Doppelnennung bau+rueck dedupliziert."""
        from bauablauf.export_webform import build_webform_data
        groups = [{"label": "Phase 4", "phases": [4.0], "isBest": False, "isEnd": False}]
        combos = [
            # dieselbe Property in Bau- UND Rueck-Liste -> rueck gewinnt, kein Duplikat;
            # Rohwert "4" mit zwei IFC-Typen -> zwei allRaws-Eintraege (xs:int + xs:double)
            {"pset": "P", "prop": "Bauphase", "raws": {"4": "IFCINTEGER"},
             "raw_types": {"4": ["IFCINTEGER", "IFCREAL"]}, "is_rueck": False},
            {"pset": "P", "prop": "Bauphase", "raws": {"4": "IFCINTEGER"},
             "raw_types": {"4": ["IFCINTEGER", "IFCREAL"]}, "is_rueck": True},
        ]
        colors = {"current_build": cat.THEME["current_build"]}
        data = build_webform_data(groups, [("P", "Bauphase")], [("P", "Bauphase")], combos, colors)
        entries = [(r["raw"], r["dt"], r["isRueck"]) for r in data["allRaws"]]
        self.assertEqual(entries, [("4", "xs:double", True), ("4", "xs:int", True)])
        self.assertEqual(data["properties"]["bau"][0]["datatype"], "xs:int")        # erster Typ (Back-Kompat.)
        self.assertEqual(data["properties"]["bau"][0]["datatypes"], ["xs:double", "xs:int"])
        self.assertEqual(data["properties"]["rueck"][0]["datatypes"], ["xs:double", "xs:int"])

    def test_kein_toter_code_im_export(self):
        import bauablauf.export_webform as ew
        src = open(ew.__file__, encoding="utf-8").read()
        self.assertNotIn("_group_has_phase", src)             # ungenutzte Funktion entfernt


if __name__ == "__main__":
    unittest.main()
