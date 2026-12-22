"""Vergleichstests gegen die Referenzdateien des Use Case (Original-Repository).

Fuehrt das Tool auf dem Beispiel-IFC aus und vergleicht die Exporte semantisch
(GUIDs/Timestamps normalisiert) mit den Beispiel-Outputs des HTML-Tools.

Die Referenzdateien (Beispiel-IFC, Projekt-Settings, Beispiel-Outputs) stammen
aus dem Original-Repository https://github.com/BuSAG/BSAG_IFC2Bauablauf.
Ablage entweder im Ordner examples/ im Projekt-Root oder ueber die
Umgebungsvariable BAUABLAUF_REF_DIR (Pfad auf den Ordner mit den Dateien).
Sind die Dateien nicht vorhanden, werden die Tests uebersprungen.

Aufruf:  python3 -m unittest discover -s tests   (aus dem Projekt-Root)
"""
import os
import re
import sys
import tempfile
import unittest
import zipfile

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src"))

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
EX = os.environ.get("BAUABLAUF_REF_DIR") or os.path.join(ROOT, "examples")
IFC = os.path.join(EX, "IFC_UC_Modellbasierte_Planung_Bauablauf_Beispielmodell_V2.0.0.ifc")
SETTINGS_JSON = os.path.join(EX, "JSON_UC_Modellbasierte_Planung_Bauablauf_Projekteinstellungen_V2.0.0.json")
SETTINGS_CSV = os.path.join(EX, "CSV_UC_Modellbasierte_Planung_Bauablauf_Projekteinstellungen_V2.0.0.csv")
# Referenzdateien stammen aus dem UCM/GitHub-Repository des Use Case; Tests
# werden uebersprungen, wenn sie lokal nicht vorhanden sind.
HAVE_REFS = all(os.path.isfile(p) for p in (IFC, SETTINGS_JSON, SETTINGS_CSV))


def norm(s):
    s = re.sub(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}", "{GUID}", s)
    s = re.sub(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}", "{DATE}", s)
    return s


@unittest.skipUnless(HAVE_REFS, "Referenzdateien des Use Case (UCM/GitHub) lokal nicht vorhanden")
class TestExampleExports(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from bauablauf.cli import run
        cls.out = tempfile.mkdtemp(prefix="bauablauf_test_")
        rc = run([IFC, "--out", cls.out, "--export", "all", "--report-csv",
                  os.path.join(cls.out, "elemente.csv")])
        assert rc == 0, "Tool-Lauf fehlgeschlagen"

    def test_timeliner_csv_byte_identisch(self):
        a = open(os.path.join(self.out, "UC_Bauablauf_Timeliner.csv"), encoding="utf-8-sig").read()
        b = open(os.path.join(EX, "CSV_UC_Modellbasierte_Planung_Bauablauf_Beispieloutput_V2.0.0.csv"),
                 encoding="utf-8-sig").read()
        self.assertEqual(a, b)

    def test_searchsets_xml_identisch(self):
        a = norm(open(os.path.join(self.out, "UC_Bauablauf_Searchsets.xml"), encoding="utf-8").read())
        b = norm(open(os.path.join(EX, "XML_UC_Modellbasierte_Planung_Bauablauf_Beispieloutput_V2.0.0.xml"),
                      encoding="utf-8").read())
        self.assertEqual(a, b)

    def test_bcsv_regeln_identisch(self):
        a = norm(open(os.path.join(self.out, "UC_Bauablauf_Smartviews.bcsv"), encoding="utf-8").read())
        b = norm(open(os.path.join(EX, "BCSV_UC_Modellbasierte_Planung_Bauablauf_Beispieloutput_V2.0.1.bcsv"),
                      encoding="utf-8").read())
        self.assertEqual(re.findall(r"<TITLE>(Bauablauf [^<]*)</TITLE>", a),
                         re.findall(r"<TITLE>(Bauablauf [^<]*)</TITLE>", b))
        self.assertEqual(re.findall(r"<RULE>.*?</RULE>", a), re.findall(r"<RULE>.*?</RULE>", b))

    def test_bcr_regeln_identisch(self):
        a = norm(open(os.path.join(self.out, "UC_Bauablauf_ClashRules.bcr"), encoding="utf-8").read().replace("\r\n", "\n"))
        b = norm(open(os.path.join(EX, "BCR_UC_Modellbasierte_Planung_Bauablauf_Beispieloutput_V2.0.0.bcr"),
                      encoding="utf-8").read().replace("\r\n", "\n"))
        self.assertEqual(re.findall(r"<CLASHRULE>\s*<TITLE>([^<]*)</TITLE>", a),
                         re.findall(r"<CLASHRULE>\s*<TITLE>([^<]*)</TITLE>", b))
        self.assertEqual(re.findall(r"<RULE>.*?</RULE>", a, re.S),
                         re.findall(r"<RULE>.*?</RULE>", b, re.S))
        # CRLF-Pflicht
        raw = open(os.path.join(self.out, "UC_Bauablauf_ClashRules.bcr"), "rb").read()
        self.assertIn(b"\r\n", raw)

    def test_bcf_topics_identisch(self):
        def topics(path):
            z = zipfile.ZipFile(path)
            out = {}
            for n in z.namelist():
                if "/" not in n:
                    continue
                g = n.split("/")[0]
                out.setdefault(g, {})
                if n.endswith("/markup.bcf"):
                    t = norm(z.read(n).decode())
                    out[g]["title"] = re.search(r"<Title>([^<]*)</Title>", t).group(1)
                    out[g]["index"] = re.search(r"<Index>(\d+)</Index>", t).group(1)
                elif n.endswith("/viewpoint.bcfv"):
                    v = norm(z.read(n).decode())
                    out[g]["vis"] = len(re.findall(r"<Component IfcGuid=", v))
                    out[g]["cols"] = re.findall(r'<Color Color="([0-9A-F]{8})">', v)
            return {v["title"]: v for v in out.values() if "title" in v}
        a = topics(os.path.join(self.out, "UC_Bauablauf.bcf"))
        b = topics(os.path.join(EX, "BCF_UC_Modellbasierte_Planung_Bauablauf_Beispieloutput_V2.0.0.bcf"))
        self.assertEqual(sorted(a), sorted(b))
        for t in a:
            self.assertEqual(a[t]["index"], b[t]["index"], t)
            self.assertEqual(a[t]["vis"], b[t]["vis"], t)
            self.assertEqual(a[t]["cols"], b[t]["cols"], t)
        # ZIP stored + Pflicht-Dateien
        z = zipfile.ZipFile(os.path.join(self.out, "UC_Bauablauf.bcf"))
        self.assertIn("bcf.version", z.namelist())
        self.assertIn("project.bcfp", z.namelist())
        for info in z.infolist():
            self.assertEqual(info.compress_type, zipfile.ZIP_STORED)

    def test_settings_roundtrip(self):
        import json
        from bauablauf.cli import run
        out2 = tempfile.mkdtemp(prefix="bauablauf_rt_")
        rc = run([IFC, "--settings", SETTINGS_JSON, "--out", out2, "--export", "timeliner",
                  "--save-settings", os.path.join(out2, "rt.json")])
        self.assertEqual(rc, 0)
        mine = json.load(open(os.path.join(out2, "rt.json")))
        ex = json.load(open(SETTINGS_JSON))
        for k in ex:
            if k == "viewpoint":
                continue
            self.assertEqual(mine.get(k), ex[k], f"Settings-Key {k}")
        # CSV-Roundtrip
        out3 = tempfile.mkdtemp(prefix="bauablauf_rtcsv_")
        rc = run([IFC, "--settings", SETTINGS_CSV, "--out", out3, "--export", "timeliner",
                  "--save-settings", os.path.join(out3, "rt.csv")])
        self.assertEqual(rc, 0)
        import csv as csvmod
        import io
        def read_kv(p):
            t = open(p, encoding="utf-8-sig").read()
            return {r[0]: (r[1] if len(r) > 1 else "") for r in csvmod.reader(io.StringIO(t), delimiter=";") if r}
        a = read_kv(os.path.join(out3, "rt.csv"))
        b = read_kv(SETTINGS_CSV)
        for k in b:
            self.assertEqual(a.get(k), b[k], f"CSV-Key {k}")


if __name__ == "__main__":
    unittest.main()
