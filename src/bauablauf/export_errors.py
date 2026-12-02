"""Error-Log-Export: Objekte, deren Bauphase-/Rueckbauphase-Rohwert nicht in eine
gueltige Phase konvertiert werden konnte (PhaseError aus ifcmodel).

CSV-Konvention wie die uebrigen Exporte: UTF-8-BOM, ';' getrennt, CRLF,
Quoting nur bei " ; \\n \\r in Zellen.
"""
from __future__ import annotations

from .util import log

HEADER = ["Dateiname", "GUID", "Objektname", "Bauphase", "Rueckbauphase"]


def _csv_cell(v) -> str:
    s = "" if v is None else str(v)
    if any(c in s for c in ('"', ";", "\n", "\r")):
        return '"' + s.replace('"', '""') + '"'
    return s


def export_errors_csv(path: str, errors: list) -> None:
    """Schreibt das Error-Log als CSV (auch leer, dann nur Kopfzeile)."""
    lines = ["﻿" + ";".join(_csv_cell(h) for h in HEADER)]
    for e in errors:
        lines.append(";".join([
            _csv_cell(getattr(e, "file", "")),
            _csv_cell(getattr(e, "global_id", "")),
            _csv_cell(getattr(e, "name", "")),
            _csv_cell(getattr(e, "bau_raw", "")),
            _csv_cell(getattr(e, "rueck_raw", "")),
        ]))
    with open(path, "w", encoding="utf-8", newline="") as fh:
        fh.write("\r\n".join(lines) + "\r\n")
    log(f"Error-Log gespeichert: {path} ({len(errors)} Eintraege)", "ok" if not errors else "warn")
