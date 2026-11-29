"""Projekteinstellungen laden/speichern — kompatibel zum HTML-Tool V2.0.1.

Formate (siehe Wissensdatenbank 05):
- JSON: schema 'UC-Bauablauf-Projekt', version 4
- CSV:  UTF-8-BOM, ';' getrennt, CRLF, Key;Wert (quoting nur bei " ; \n)
- Annotationen: {"version":1, "exported":..., "annotations":{key:{description,durationDays}}}
- Phasen-Extraktion-CSV: BOM, Kopfzeile "Attributwert";"Anzahl";"Ergebnis";"Manuell", CRLF, immer quoting
"""
from __future__ import annotations

import csv
import io
import json
import os

from .util import log

SCHEMA = "UC-Bauablauf-Projekt"
VERSION = 4

PROJECT_KEYS = ["number", "name", "object", "company", "client", "author", "planNumber", "planIndex", "email"]

# CSV-Key -> (section, json-key) Mapping (JS importProjectFile)
CSV_KEY_MAP = {
    "Projekt-Nr": ("project", "number"), "Projekt-Name": ("project", "name"),
    "Objektname": ("project", "object"), "Firma": ("project", "company"),
    "Plan-Nr": ("project", "planNumber"), "Bauherr": ("project", "client"),
    "Bearbeiter": ("project", "author"), "Index": ("project", "planIndex"),
    "E-Mail": ("project", "email"),
}
BOOL_TRUE_RE = ("ja", "true", "1")


def default_project_data() -> dict:
    return {
        "schema": SCHEMA,
        "version": VERSION,
        "project": {k: "" for k in PROJECT_KEYS},
        "language": "de",
        "exportLevel": 2,
        "phaseSeparator": ",",
        "phaseParse": {"mode": "separator", "separator": ",", "trimStart": 0, "trimEnd": 0,
                       "regexPattern": "", "regexFlags": "g", "regexReplace": ""},
        "phaseManual": {},
        "phaseChainStep": 0,
        "phaseOffsetGlobal": 0,
        "phaseOffsetPer": {},
        "colors": {"current_build": "#ff0000", "current_demolish": "#fff90a",
                   "already_built": "#555555", "bestand": "#999999"},
        "prefix": "UC_Bauablauf",
        "topView": False,
        "filterUnclassified": False,
        "gifUseDurations": True,
        "gridCols": 1,
        "gridRows": 1,
        "standard": True,
        "attribution": {"psets": [], "propsBau": [], "propsRueck": []},
        "status": {"enabled": True,
                   "source": {"type": "pset", "psetName": "CH_Ing_Uebergeordnet", "propertyName": "Status"},
                   "statuses": [
                       {"value": "Baustelleneinrichtung", "label": "Baustelleneinrichtung", "hex": "#9C27B0"},
                       {"value": "Bauhilfsmassnahme", "label": "Bauhilfsmassnahme", "hex": "#4CAF50"},
                       {"value": "Drittprojekt", "label": "Drittprojekt", "hex": "#2196F3"}]},
        "annotations": {},
        "viewpoint": None,
    }


# ── Laden ────────────────────────────────────────────────────────────────
def load_project_file(path: str) -> dict:
    """Laedt Projekt-JSON oder -CSV (Erkennung an Endung / erstem Zeichen)."""
    with open(path, "r", encoding="utf-8-sig", newline="") as fh:
        text = fh.read()
    stripped = text.lstrip()
    if path.lower().endswith(".csv") or (stripped and stripped[0] != "{"):
        return _parse_project_csv(text)
    return json.loads(text)


def _parse_project_csv(text: str) -> dict:
    """CSV-Import kompatibel zum JS-Parser (Key;Wert, quoting mit \"\"-Verdopplung)."""
    data = default_project_data()
    reader = csv.reader(io.StringIO(text), delimiter=";", quotechar='"', doublequote=True)
    for row in reader:
        if not row or len(row) < 2:
            continue
        key, val = row[0], row[1]
        if key == "Schluessel":
            continue
        _apply_csv_key(data, key, val)
    return data


def _apply_csv_key(data: dict, key: str, val: str) -> None:
    if key in CSV_KEY_MAP:
        sec, k = CSV_KEY_MAP[key]
        data[sec][k] = val
        return
    v = val
    low = v.strip().lower()
    is_true = low in BOOL_TRUE_RE
    if key == "Sprache":
        data["language"] = v
    elif key == "Export-Detailstufe":
        try:
            data["exportLevel"] = int(v)
        except ValueError:
            data["exportLevel"] = 2
    elif key == "Trennzeichen":
        data["phaseSeparator"] = (v or ",")[:1] or ","
    elif key == "Auto-Verkettung":
        data["phaseChainStep"] = _float_or(v.replace(",", "."), 0.0)
    elif key == "Phasen-Offset global":
        data["phaseOffsetGlobal"] = _float_or(v.replace(",", "."), 0.0)
    elif key == "Praefix":
        data["prefix"] = v
    elif key == "Raster":
        parts = v.lower().split("x")
        if len(parts) == 2:
            try:
                data["gridCols"] = max(1, min(6, int(parts[0])))
                data["gridRows"] = max(1, min(6, int(parts[1])))
            except ValueError:
                pass
    elif key.startswith("Farbe "):
        data["colors"][key[6:]] = v
    elif key == "Phasen-Modus":
        data["phaseParse"]["mode"] = "regex" if low == "regex" else "separator"
    elif key == "Trim Anfang":
        data["phaseParse"]["trimStart"] = max(0, _int_or(v, 0))
    elif key == "Trim Ende":
        data["phaseParse"]["trimEnd"] = max(0, _int_or(v, 0))
    elif key == "Regex-Muster":
        data["phaseParse"]["regexPattern"] = v
    elif key == "Regex-Flags":
        data["phaseParse"]["regexFlags"] = v or "g"
    elif key == "Regex-Ersetzung":
        data["phaseParse"]["regexReplace"] = v
    elif key == "Standard-Attribuierung":
        data["standard"] = is_true
    elif key == "Filter ohne Phaseninfo":
        data["filterUnclassified"] = is_true
    elif key == "BCF-Draufsicht":
        data["topView"] = is_true
    elif key == "GIF-Dauern":
        data["gifUseDurations"] = is_true
    elif key == "PSets":
        data["attribution"]["psets"] = [x.strip() for x in v.split(",") if x.strip()]
    elif key == "Bauphase-Properties":
        data["attribution"]["propsBau"] = [x.strip() for x in v.split(",") if x.strip()]
    elif key == "Rueckbau-Properties":
        data["attribution"]["propsRueck"] = [x.strip() for x in v.split(",") if x.strip()]
    elif key.startswith("Phasen-Offset "):
        data["phaseOffsetPer"][key[len("Phasen-Offset "):]] = _float_or(v.replace(",", "."), 0.0)
    elif key.startswith("Manueller Wert "):
        data["phaseManual"][key[len("Manueller Wert "):]] = _float_or(v.replace(",", "."), 0.0)
    elif key.startswith("Beschrieb "):
        k = key[len("Beschrieb "):]
        ann = dict(data["annotations"].get(k) or {})
        if v:
            ann["description"] = v
        data["annotations"][k] = ann
    elif key.startswith("Dauer "):
        k = key[len("Dauer "):]
        ann = dict(data["annotations"].get(k) or {})
        ann["durationDays"] = _float_or(v.replace(",", "."), None) if v.strip() else None
        data["annotations"][k] = ann
    elif key == "Status":
        try:
            data["status"] = json.loads(v)
        except json.JSONDecodeError:
            log(f"Status-Spalte in CSV nicht als JSON lesbar — ignoriert", "warn")
    elif key == "Viewpoint":
        try:
            data["viewpoint"] = json.loads(v)
        except json.JSONDecodeError:
            log(f"Viewpoint-Spalte in CSV nicht als JSON lesbar — ignoriert", "warn")


def _float_or(v, default):
    try:
        return float(v)
    except (TypeError, ValueError):
        return default


def _int_or(v, default):
    try:
        return int(v)
    except (TypeError, ValueError):
        return default


# ── Speichern ────────────────────────────────────────────────────────────
def save_project_file(data: dict, path: str) -> None:
    """Speichert Projekt als JSON oder CSV (an Endung)."""
    if path.lower().endswith(".csv"):
        text = "﻿" + _project_to_csv(data)
        with open(path, "w", encoding="utf-8", newline="") as fh:
            fh.write(text)
    else:
        with open(path, "w", encoding="utf-8") as fh:
            json.dump(data, fh, ensure_ascii=False, indent=2)
            fh.write("\n")
    log(f"Projekt gespeichert: {path}", "ok")


def _csv_cell(v) -> str:
    s = "" if v is None else str(v)
    if any(c in s for c in ('"', ";", "\n", "\r")):
        return '"' + s.replace('"', '""') + '"'
    return s


def _js_num(v):
    """Zahl wie JS String(v): 2.0 -> '2', 0.5 -> '0.5'."""
    from .util import js_str
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, (int, float)):
        return js_str(v)
    return v


def _project_to_csv(d: dict) -> str:
    """JS _projectToCSV — exakte Key-Reihenfolge, ';' getrennt, CRLF."""
    proj = d.get("project") or {}
    pp = d.get("phaseParse") or {}
    colors = d.get("colors") or {}
    attr = d.get("attribution") or {}
    rows = [("Schluessel", "Wert")]
    for key, pk in [("Projekt-Nr", "number"), ("Projekt-Name", "name"), ("Objektname", "object"),
                    ("Firma", "company"), ("Plan-Nr", "planNumber"), ("Bauherr", "client"),
                    ("Bearbeiter", "author"), ("Index", "planIndex"), ("E-Mail", "email")]:
        rows.append((key, proj.get(pk, "")))
    rows.append(("Sprache", d.get("language", "de")))
    rows.append(("Export-Detailstufe", _js_num(d.get("exportLevel", 2))))
    rows.append(("Trennzeichen", d.get("phaseSeparator", ",")))
    rows.append(("Auto-Verkettung", _js_num(d.get("phaseChainStep", 0))))
    rows.append(("Phasen-Offset global", _js_num(d.get("phaseOffsetGlobal", 0))))
    rows.append(("Praefix", d.get("prefix", "UC_Bauablauf")))
    rows.append(("Raster", f"{_js_num(d.get('gridCols', 1))}x{_js_num(d.get('gridRows', 1))}"))
    for ck in ("current_build", "current_demolish", "already_built", "bestand"):
        rows.append((f"Farbe {ck}", colors.get(ck, "")))
    rows.append(("Phasen-Modus", pp.get("mode", "separator")))
    rows.append(("Trim Anfang", _js_num(pp.get("trimStart", 0))))
    rows.append(("Trim Ende", _js_num(pp.get("trimEnd", 0))))
    rows.append(("Regex-Muster", pp.get("regexPattern", "")))
    rows.append(("Regex-Flags", pp.get("regexFlags", "g")))
    rows.append(("Regex-Ersetzung", pp.get("regexReplace", "")))
    rows.append(("Standard-Attribuierung", "ja" if d.get("standard", True) else "nein"))
    rows.append(("Filter ohne Phaseninfo", "ja" if d.get("filterUnclassified") else "nein"))
    rows.append(("BCF-Draufsicht", "ja" if d.get("topView") else "nein"))
    rows.append(("GIF-Dauern", "nein" if d.get("gifUseDurations") is False else "ja"))
    rows.append(("PSets", ", ".join(attr.get("psets", []))))
    rows.append(("Bauphase-Properties", ", ".join(attr.get("propsBau", []))))
    rows.append(("Rueckbau-Properties", ", ".join(attr.get("propsRueck", []))))
    for k, v in (d.get("phaseOffsetPer") or {}).items():
        rows.append((f"Phasen-Offset {k}", _js_num(v)))
    for k, v in (d.get("phaseManual") or {}).items():
        rows.append((f"Manueller Wert {k}", _js_num(v)))
    for k, ann in (d.get("annotations") or {}).items():
        if isinstance(ann, dict):
            rows.append((f"Beschrieb {k}", ann.get("description") or ""))
            dd = ann.get("durationDays")
            rows.append((f"Dauer {k}", "" if dd is None else _js_num(dd)))
        else:
            rows.append((f"Beschrieb {k}", ann))
            rows.append((f"Dauer {k}", ""))
    rows.append(("Status", json.dumps(d.get("status"), ensure_ascii=False, separators=(",", ":"))))
    if d.get("viewpoint") is not None:
        rows.append(("Viewpoint", json.dumps(d.get("viewpoint"), ensure_ascii=False, separators=(",", ":"))))
    return "\r\n".join(_csv_cell(k) + ";" + _csv_cell(v) for k, v in rows) + "\r\n"


# ── Annotationen (JSON) ─────────────────────────────────────────────────
def load_annotations_file(path: str) -> dict:
    """Laedt Phasen-Annotations-JSON ({version, exported, annotations} oder direktes Dict)."""
    with open(path, "r", encoding="utf-8") as fh:
        data = json.load(fh)
    ann = data.get("annotations") if isinstance(data, dict) and "annotations" in data else data
    out = {}
    for k, v in (ann or {}).items():
        if not isinstance(v, dict):
            continue
        entry = {}
        if str(v.get("description") or "").strip():
            entry["description"] = str(v["description"])
        dd = v.get("durationDays")
        if dd is not None:
            try:
                entry["durationDays"] = float(dd)
            except (TypeError, ValueError):
                pass
        if entry:
            out[k] = entry
    return out


def save_annotations_file(annotations: dict, path: str) -> None:
    from datetime import datetime
    data = {"version": 1, "exported": datetime.now().isoformat(), "annotations": annotations}
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(data, fh, ensure_ascii=False, indent=2)
        fh.write("\n")


# ── Phasen-Extraktion-CSV (JS _peExportCSV) ─────────────────────────────
def write_extraction_csv(rows: list[dict], path: str) -> None:
    """rows: [{raw, count, res, manual}] — BOM, Kopfzeile, CRLF, immer quoting."""
    def esc(s):
        return '"' + str("" if s is None else s).replace('"', '""') + '"'
    lines = ["﻿" + ";".join([esc("Attributwert"), esc("Anzahl"), esc("Ergebnis"), esc("Manuell")])]
    for r in rows:
        res = r.get("res")
        man = r.get("manual")
        lines.append(";".join([
            esc(r.get("raw", "")),
            esc(r.get("count", "")),
            esc("" if res is None or not math_isfinite(res) else res),
            esc("" if man is None else man),
        ]))
    with open(path, "w", encoding="utf-8", newline="") as fh:
        fh.write("\r\n".join(lines) + "\r\n")
    log(f"Phasen-Extraktion gespeichert: {path}", "ok")


def math_isfinite(v) -> bool:
    try:
        import math
        return math.isfinite(float(v))
    except (TypeError, ValueError):
        return False


def parse_extraction_csv(path: str) -> dict:
    """Import der Extraktions-CSV: liefert {raw: manuelle Nummer} (Spalte 'Manuell')."""
    with open(path, "r", encoding="utf-8-sig", newline="") as fh:
        text = fh.read()
    rows = list(csv.reader(io.StringIO(text), delimiter=";", quotechar='"', doublequote=True))
    rows = [r for r in rows if r and any(c.strip() for c in r)]
    if not rows:
        return {}
    header = [c.strip().lower() for c in rows[0]]
    sep = ";"
    idx_raw = next((i for i, h in enumerate(header) if "attribut" in h), 0)
    idx_man = next((i for i, h in enumerate(header) if "manuell" in h), None)
    if idx_man is None:
        raise ValueError('Spalte "Manuell" nicht gefunden')
    out = {}
    for r in rows[1:]:
        if len(r) <= max(idx_raw, idx_man):
            continue
        raw = r[idx_raw]
        man = r[idx_man].strip()
        if not man:
            out.pop(raw, None)
        else:
            f = _float_or(man.replace(",", "."), None)
            if f is not None:
                out[raw] = f
    return out
