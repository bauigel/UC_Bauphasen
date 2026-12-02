# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller-Spec fuer bauablauf als optimierte Onefile-Konsolenanwendung.

Build (z.B. auf Windows):
    pip install -r requirements-build.txt
    pyinstaller bauablauf.spec --clean --noconfirm
    -> dist\bauablauf.exe

Groessen-Optimierung (das Tool liest nur Properties, keine Geometrie):
- OpenCASCADE-/OpenCOLLADA-/CGAL-Geometriebibliotheken (libTK*, *geometry_kernel*,
  *geometry_svgfill*, *geometry_glb*, *geometry_mapping*) werden NICHT gepackt.
  Sie werden von ifcopenshell nur per dlopen bei Geometrie-Verarbeitung geladen;
  der Parser (libifcopenshell.parse, Wrapper, parse_schema_*) bleibt erhalten.
- ifcopenshell-Datendateien, die nur ifcopenshell.util.schema bedienen
  (*.ifc-Beispiele, util/schema/*, express/*), werden nicht gepackt.
- numpy und lark MUESSEN gepackt werden: ifcopenshell 0.9 importiert beide hart
  in der Importkette des reinen Lesens (util/placement.py, util/selector.py,
  ifcopenshell.sql) — ein Stub wuerde beim Import von ifcopenshell scheitern.
  shapely/yaml/xml bleiben ausgeschlossen (nur Geometrie-/mvd-/draw-Module,
  die beim Property-Lesen nicht importiert werden).
- unbenutzte Stdlib-Module (tkinter, unittest, ...) werden ausgeschlossen.
- optimize=2 entfernt Docstrings/Asserts aus den gepackten .pyc.
"""
import os

from PyInstaller.utils.hooks import collect_all

# ── ifcopenshell komplett einsammeln, dann Geometrie-Anteil herausfiltern ──
datas, binaries, hiddenimports = collect_all("ifcopenshell")

GEO_BIN_PATTERNS = (
    "libtk", "opencollada", "cgal", "shapely",
    "geometry_kernel", "geometry_svgfill", "geometry_glb", "geometry_mapping",
)


def _is_geo_binary(path: str) -> bool:
    n = os.path.basename(path).lower()
    return any(p in n for p in GEO_BIN_PATTERNS)


binaries = [b for b in binaries if not _is_geo_binary(b[0])]


def _drop_data(src, _dest):
    n = src.lower()
    if n.endswith((".ifc", ".pyc", ".mvdxml")):
        return True
    if "util/schema/" in n.replace("\\", "/") or "/express/" in n.replace("\\", "/"):
        return True
    return False


datas = [d for d in datas if not _drop_data(d[0], d[1])]

# ── unbenutzte Module ausschliessen ──────────────────────────────────────
EXCLUDES = [
    # shapely/yaml: nur in Geometrie-Modulen (util/shape.py, draw.py), die beim
    # reinen Property-Lesen nicht importiert werden. numpy/lark/typing_extensions
    # dagegen liegen in der Importkette (util/placement.py, util/selector.py, sql.py)
    # und duerfen NICHT ausgeschlossen werden.
    "shapely", "yaml",
    # Stdlib, die das Tool nicht braucht (xml nur in ifcopenshell.mvd/draw)
    "tkinter", "pydoc", "doctest", "unittest", "test", "ensurepip", "venv",
    "distutils", "lib2to3", "curses", "xml", "email", "http", "urllib",
    "xmlrpc", "wsgiref", "pdb", "profile", "cProfile",
    # NICHT ausschliessen: locale/sqlite3/multiprocessing werden von den
    # PyInstaller-Runtime-Hooks bzw. ifcopenshell (sql-Modul) zur Laufzeit gebraucht.
]

a = Analysis(
    [os.path.join(SPECPATH, "pyinstaller", "entry.py")],
    pathex=[os.path.join(SPECPATH, "src")],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=EXCLUDES,
    noarchive=False,
    optimize=2,
)

# WICHTIG: Nach der Analyse filtern — der ifcopenshell-Hook bzw. die
# Binaer-Abhaengigkeitsanalyse legen die Geometrie-Bibliotheken sonst
# zusaetzlich in a.binaries/a.datas ab (diese bleiben dann im Archiv).
a.binaries = [b for b in a.binaries if not _is_geo_binary(b[0])]
a.datas = [d for d in a.datas if not _drop_data(d[0], d[1])]

pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name="bauablauf",
    debug=False,
    bootloader_ignore_signals=False,
    strip=True,
    upx=False,          # UPX kann die ifcopenshell-Bibliotheken zerstoeren -> auslassen
    console=True,       # Konsolenanwendung (kein Fenster)
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
)
