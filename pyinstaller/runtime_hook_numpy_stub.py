"""PyInstaller-Runtime-Hook: installiert einen Minimal-Stub fuer 'numpy'.

ifcopenshell importiert numpy in der Importkette (ifcopenshell.sql) nur fuer
Typ-Annotationen — zur Laufzeit wird keine numpy-Funktion ausgefuehrt
(unser Tool liest nur Properties, keine Geometrie). Ohne Stub muesste das
gesamte numpy (~30 MB) in die Onefile gepackt werden. 'numpy' und
'numpy.typing' stehen deshalb in der Spec als excludes; dieser Hook stellt
sie als sys.modules-Stubs bereit, BEVOR ifcopenshell importiert wird.
"""
import sys
import types

if "numpy" not in sys.modules:
    np = types.ModuleType("numpy")
    np.__version__ = "0.0.0-stub"
    npt = types.ModuleType("numpy.typing")
    np.typing = npt
    sys.modules["numpy"] = np
    sys.modules["numpy.typing"] = npt
