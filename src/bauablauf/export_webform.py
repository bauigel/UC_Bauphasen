"""WebForm-Export fuer den Thinkproject VDC Manager 4.2 (ab 0.3.0).

Erzeugt ein komplettes, self-contained WebForm-Modul ``bauphasen.module/``:
- ``data.js`` mit den Regeln (Property-Namen im VDC-Format ``Pset:Property``,
  pro Phasen-Gruppe die Rohwerte, THEME-Farben) — **keine GUIDs**, das WebForm
  filtert zur Laufzeit per ``filterByProperty``/SmartSets, damit es bei
  IFC-Aenderungen (neue GUIDs, gleiche Property-Werte) gueltig bleibt.
- statische Templates aus ``webform_template/`` (config.json, index.html, bauphasen.js).

API-Aufrufe im JS basieren auf Live-Probes am VDC 4.2 (siehe Plan 0.3.0).
"""
from __future__ import annotations

import json
import os
import shutil

from .util import log, js_str, hex_to_rgb, rgb_to_int_arr
from . import phases as _ph
from .phases import coerce_phase_val, EPSILON

_TEMPLATE_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "webform_template")

# IFC-Typ -> VDC/xs-Datentyp (Rohwert bleibt String, z. B. "04" oder "LF 10")
_XS_TYPE = {
    "IFCINTEGER": "xs:int",
    "IFCREAL": "xs:double", "IFCDOUBLE": "xs:double", "IFCNUMBER": "xs:double",
    "IFCBOOLEAN": "xs:boolean", "IFCLOGICAL": "xs:boolean",
}


def _xs_type(ifc_type: str) -> str:
    return _XS_TYPE.get((ifc_type or "").upper(), "xs:string")


def _color_obj(entry: dict) -> dict:
    """THEME-Eintrag -> VDC-ColorItem-Farbe {r,g,b,a} 0..255.

    Alpha aus der Konfiguration (ifcT = Transparenz 0..1): a = (1-ifcT)*255,
    also a=255 deckend, Abbruch (ifcT 0.5) a=128. Hex-Farbwert fuer die Legende.
    """
    rgb = entry.get("rgb") or hex_to_rgb(entry.get("hex", "#888888"))
    r, g, b = rgb_to_int_arr(rgb)
    t = entry.get("ifcT") or 0.0
    a = int(round((1.0 - min(1.0, max(0.0, float(t)))) * 255))
    return {"r": r, "g": g, "b": b, "a": a, "hex": f"#{r:02X}{g:02X}{b:02X}"}


def _raw_phase(raw: str):
    """Phase (Zahl) eines Rohwerts im aktuellen Modus (numerisch/Datum), sonst None."""
    v = coerce_phase_val(raw)
    if v is None:
        return None
    try:
        import math
        if not math.isfinite(v):
            return None
    except (TypeError, ValueError):
        return None
    return float(v)


def _group_has_phase(group: dict, phase: float) -> bool:
    for p in group.get("phases", []):
        if isinstance(p, (int, float)) and abs(p - phase) < EPSILON:
            return True
    return False


def build_webform_data(groups: list, bau_props: list, rueck_props: list,
                       combos: list, theme_colors: dict) -> dict:
    """Baut das data.js-Objekt (Regeln only, keine GUIDs).

    combos: [{pset, prop, raws: {raw: ifcType}, is_rueck}] (aggregiert ueber alle Dateien).
    """
    bau_names = [f"{pset}:{prop}" for pset, prop in bau_props]
    rueck_names = [f"{pset}:{prop}" for pset, prop in rueck_props]
    dt_by_prop = {}
    for c in combos:
        name = f"{c['pset']}:{c['prop']}"
        # Datentyp: erster bekannter IFC-Typ des Props
        for raw, t in c["raws"].items():
            if t and name not in dt_by_prop:
                dt_by_prop[name] = _xs_type(t)
    properties = {
        "bau": [{"name": n, "datatype": dt_by_prop.get(n, "xs:string")} for n in bau_names],
        "rueck": [{"name": n, "datatype": dt_by_prop.get(n, "xs:string")} for n in rueck_names],
    }

    # alle Rohwerte global (fuer "unclassified" = ohne Phaseninfo)
    all_bau_raws, all_rueck_raws = [], []
    for c in combos:
        name = f"{c['pset']}:{c['prop']}"
        dt = dt_by_prop.get(name, "xs:string")
        for raw in c["raws"]:
            entry = {"prop": name, "dt": dt, "raw": raw}
            if c.get("is_rueck"):
                all_rueck_raws.append(entry)
            elif name in bau_names:
                all_bau_raws.append(entry)

    js_groups = []
    for g in groups:
        bau_raws, rueck_raws, bau_before, bestand = [], [], [], []
        phases_num = [p for p in g.get("phases", []) if isinstance(p, (int, float))]
        p_min = min(phases_num) if phases_num else None
        for c in combos:
            name = f"{c['pset']}:{c['prop']}"
            dt = dt_by_prop.get(name, "xs:string")
            for raw in c["raws"]:
                ph = _raw_phase(raw)
                if ph is None:
                    continue
                entry = {"prop": name, "dt": dt, "raw": raw}
                is_rueck = bool(c.get("is_rueck")) and name in rueck_names
                if g.get("isEnd"):
                    continue                                   # Endzustand: keine Rohwerte noetig
                if g.get("isBest"):
                    if abs(ph) < EPSILON:
                        (rueck_raws if is_rueck else bau_raws).append(entry)
                elif abs(ph) < EPSILON:
                    bestand.append(entry)                      # Phase 0 -> Bestand
                elif _group_has_phase(g, ph):
                    (rueck_raws if is_rueck else bau_raws).append(entry)
                elif not is_rueck and p_min is not None and 0 < ph < p_min:
                    bau_before.append(entry)                   # bereits gebaut (bp < Phase)
                # rueck < Phase -> hidden (wie HTML-Tool), bestand nur ueber phase==0
        js_groups.append({
            "label": g.get("label", ""),
            "isBest": bool(g.get("isBest")),
            "isEnd": bool(g.get("isEnd")),
            "bauRaws": bau_raws,
            "rueckRaws": rueck_raws,
            "bauBeforeRaws": bau_before,
            "bestandRaws": bestand,
        })

    return {
        "schema": "UC-Bauablauf-WebForm",
        "version": 2,
        "prefix": "",
        "dateMode": bool(_ph.PHASE_DATE.get("active")),
        "properties": properties,
        "allBauRaws": all_bau_raws,
        "allRueckRaws": all_rueck_raws,
        "groups": js_groups,
        "colors": {k: _color_obj(v) for k, v in theme_colors.items()},
    }


def export_webform(out_dir: str, pfx: str, data: dict) -> str:
    """Schreibt <out_dir>/bauphasen.module/ (data.js + Templates). Liefert Modul-Pfad."""
    module_dir = os.path.join(out_dir, "bauphasen.module")
    os.makedirs(module_dir, exist_ok=True)
    data = dict(data)
    data["prefix"] = pfx
    with open(os.path.join(module_dir, "data.js"), "w", encoding="utf-8") as fh:
        fh.write("window.BAUPHASEN_DATA = ")
        fh.write(json.dumps(data, ensure_ascii=False, indent=1))
        fh.write(";\n")
    for fn in os.listdir(_TEMPLATE_DIR):
        shutil.copyfile(os.path.join(_TEMPLATE_DIR, fn), os.path.join(module_dir, fn))
    log(f"WebForm-Modul geschrieben: {module_dir} ({len(data['groups'])} Phasen-Gruppen)", "ok")
    return module_dir
