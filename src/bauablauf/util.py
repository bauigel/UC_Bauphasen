"""Gemeinsame Hilfsfunktionen (Port aus dem HTML-Tool V2.0.1).

Entspricht: uuid4(), escXml(), _hexToRgb(), _hexToBcf(), _argbToIfc(),
_numFromString(), js_str() (JS-String-Konvertierung), log().
"""
from __future__ import annotations

import math
import re
import sys
import uuid
from datetime import datetime, timezone

EPSILON = 0.0001

# ── Logging (ersetzt log()/toast() des HTML-Tools) ──────────────────────
_LOG_LEVELS = {"info": "INFO", "ok": "OK", "warn": "WARN", "error": "ERROR"}


def log(msg: str, type: str = "info", stream=None) -> None:
    """Schreibt eine Log-Zeile auf die Konsole (Prefix wie im HTML-Tool)."""
    stream = stream or (sys.stderr if type == "error" else sys.stdout)
    ts = datetime.now().strftime("%H:%M:%S")
    print(f"[{ts}] [{_LOG_LEVELS.get(type, 'INFO')}] [UC-Bauablauf] {msg}", file=stream)


def uuid4() -> str:
    return str(uuid.uuid4())


def esc_xml(s) -> str:
    return (str(s).replace("&", "&amp;").replace("<", "&lt;")
            .replace(">", "&gt;").replace('"', "&quot;"))


def bcf_num(v) -> str:
    """BCF-Zahlenformat: Number(v).toFixed(10)."""
    return f"{float(v):.10f}"


def js_str(v) -> str:
    """JS String(v) fuer Zahlen: 3.0 -> '3', 0.5 -> '0.5' (IFC-Rohwerte)."""
    if v is None:
        return ""
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, float):
        if math.isfinite(v) and v.is_integer() and abs(v) < 1e21:
            return str(int(v))
        return repr(v)
    if isinstance(v, int):
        return str(v)
    return str(v)


# ── Farben ───────────────────────────────────────────────────────────────
def hex_to_rgb(hexstr: str) -> list[float]:
    """_hexToRgb: '#RRGGBB' -> [r,g,b] 0..1 (3-stellig expandiert)."""
    h = str(hexstr or "").replace("#", "").strip()
    if h.startswith("rgba") or h.startswith("rgb"):
        inner = h[h.index("(") + 1:h.rindex(")")]
        parts = [p.strip() for p in inner.split(",")]
        vals = [float(parts[0]), float(parts[1]), float(parts[2])]
        return [c / 255.0 if c > 1 else c for c in vals]
    if len(h) == 3:
        h = "".join(c * 2 for c in h)
    h = h.ljust(6, "0")[:6]
    try:
        return [int(h[0:2], 16) / 255, int(h[2:4], 16) / 255, int(h[4:6], 16) / 255]
    except ValueError:
        return [0.5, 0.5, 0.5]


def hex_to_bcf(hexstr: str) -> str:
    """_hexToBcf: '#RRGGBB' -> 'FFRRGGBB' (ARGB, deckend)."""
    h = str(hexstr or "").replace("#", "").strip().upper()
    if h.startswith("RGBA") or h.startswith("RGB"):
        inner = h[h.index("(") + 1:h.rindex(")")]
        parts = [p.strip() for p in inner.split(",")]
        h = "".join(f"{min(255, max(0, int(float(p)))):02X}" for p in parts[:3])
    if len(h) == 3:
        h = "".join(c * 2 for c in h)
    return "FF" + h.ljust(6, "0")[:6]


def argb_to_ifc(argb: str) -> dict:
    """_argbToIfc: 8-stelliger ARGB -> {r,g,b 0..1, t=Transparenz 0..1}."""
    h = str(argb or "").replace("#", "").strip().upper()
    if len(h) == 6:
        h = "FF" + h
    h = h.ljust(8, "F")[:8]
    a = int(h[0:2], 16)
    r = int(h[2:4], 16) / 255
    g = int(h[4:6], 16) / 255
    b = int(h[6:8], 16) / 255
    return {"r": r, "g": g, "b": b, "t": 1 - a / 255}


def rgb_to_int_arr(rgb01) -> list[int]:
    """[r,g,b] 0..1 -> [R,G,B] 0..255 int (SmartView-Farben)."""
    return [round(c * 255) for c in rgb01]


# ── Zahlen-Parsing (Port aus _numFromString) ────────────────────────────
def num_from_string(s, sep: str = ","):
    """Zahl aus einem Text extrahieren (JS _numFromString).

    Ziffern bleiben, sep ODER '.' wird zum Dezimalpunkt, fuehrendes '-' erlaubt;
    erstes '.' bleibt, weitere werden entfernt. None bei leer/ungueltig.
    """
    if s is None:
        return None
    s = str(s)
    cleaned = ""
    started = False
    for ch in s:
        if ch.isdigit():
            cleaned += ch
            started = True
        elif ch == sep or ch == ".":
            cleaned += "."
        elif ch == "-" and not started and cleaned == "":
            cleaned += "-"
    if cleaned in ("", "-", ".", "-."):
        return None
    # erstes '.' bleibt, weitere entfernen
    first = cleaned.find(".")
    if first != -1:
        rest = cleaned[first + 1:].replace(".", "")
        cleaned = cleaned[:first + 1] + rest
    try:
        return float(cleaned)
    except ValueError:
        return None


# ── Datumserkennung (Port aus _parseIfcDate, alles UTC-ms) ──────────────
PHASE_DATE_BESTAND_BEFORE = int(datetime(1950, 1, 1, tzinfo=timezone.utc).timestamp() * 1000)

_ISO_RE = re.compile(r"^(\d{4})[-/.](\d{1,2})[-/.](\d{1,2})(?:[T ](\d{1,2}):(\d{2})(?::(\d{2}))?)?")
_EU_RE = re.compile(r"^(\d{1,2})[./\-](\d{1,2})[./\-](\d{4})(?:[T ](\d{1,2}):(\d{2})(?::(\d{2}))?)?")
_COMPACT_RE = re.compile(r"^(\d{4})(\d{2})(\d{2})$")


def parse_ifc_date(v):
    """JS _parseIfcDate: Datum/Zahl -> UTC-ms oder None (Zeitzone wird ignoriert)."""
    if isinstance(v, bool):
        return None
    if isinstance(v, (int, float)):
        if math.isfinite(v) and v > 1e9:
            ms = v if v > 1e11 else v * 1000
            return int(ms)
        return None
    if not isinstance(v, str):
        return None
    s = v.strip()
    m = _ISO_RE.match(s)
    if m:
        y, mo, d = int(m.group(1)), int(m.group(2)), int(m.group(3))
        hh = int(m.group(4) or 0); mi = int(m.group(5) or 0); ss = int(m.group(6) or 0)
        return _utc_ms(y, mo, d, hh, mi, ss)
    m = _EU_RE.match(s)
    if m:
        d, mo, y = int(m.group(1)), int(m.group(2)), int(m.group(3))
        hh = int(m.group(4) or 0); mi = int(m.group(5) or 0); ss = int(m.group(6) or 0)
        return _utc_ms(y, mo, d, hh, mi, ss)
    m = _COMPACT_RE.match(s)
    if m:
        return _utc_ms(int(m.group(1)), int(m.group(2)), int(m.group(3)), 0, 0, 0)
    return None


def _utc_ms(y, mo, d, hh, mi, ss):
    try:
        dt = datetime(y, mo, d, hh, mi, ss, tzinfo=timezone.utc)
    except ValueError:
        return None
    return int(dt.timestamp() * 1000)


def norm_date_key(v):
    t = parse_ifc_date(v)
    return None if t is None else str(t)


def fmt_date_short(ts_ms) -> str:
    """JS _fmtDateShort: UTC 'YYYY-MM-DD' (+ ' HH:MM' wenn Zeitanteile)."""
    d = datetime.fromtimestamp(ts_ms / 1000, tz=timezone.utc)
    s = f"{d.year:04d}-{d.month:02d}-{d.day:02d}"
    if d.hour or d.minute:
        s += f" {d.hour:02d}:{d.minute:02d}"
    return s
