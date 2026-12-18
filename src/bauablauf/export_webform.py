"""WebForm-Export fuer den Thinkproject VDC Manager 4.2 (ab 0.3.0).

Erzeugt ein komplettes, self-contained WebForm-Modul ``bauphasen.module/``:
- ``data.js`` mit den Regeln (Property-Namen im VDC-Format ``Pset:Property``,
  pro Phasen-Gruppe die Rohwerte, THEME-Farben) — **keine GUIDs**, das WebForm
  filtert zur Laufzeit per ``filterByProperty`` und legt ColorSchemes an, damit es bei
  IFC-Aenderungen (neue GUIDs, gleiche Property-Werte) gueltig bleibt.
- statische Templates aus ``webform_template/`` (config.json, index.html, bauphasen.js).

API-Aufrufe im JS basieren auf Live-Probes am VDC 4.2 (siehe Plan 0.3.0).
"""
from __future__ import annotations

import json
import os
import shutil

from . import __version__
from .util import log, js_str, hex_to_rgb, rgb_to_int_arr
from . import phases as _ph
from .phases import coerce_phase_val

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


def build_webform_data(groups: list, bau_props: list, rueck_props: list,
                       combos: list, theme_colors: dict) -> dict:
    """Baut das data.js-Objekt (Regeln only, keine GUIDs).

    combos: [{pset, prop, raws: {raw: ifcType}, raw_types: {raw: [ifcType,...]},
              is_rueck}] (aggregiert ueber alle Dateien).
    """
    bau_names = [f"{pset}:{prop}" for pset, prop in bau_props]
    rueck_names = [f"{pset}:{prop}" for pset, prop in rueck_props]
    rueck_set = set(rueck_names)

    # Datentypen pro Property: "datatype" = erster bekannter IFC-Typ (Back-Kompat.),
    # "datatypes" = ALLE Typen — VDC kann dieselbe Property mit verschiedenen
    # xs-Typen fuehren (z. B. xs:int UND xs:double), dann muss pro dt gefiltert werden.
    first_dt = {}
    all_dts = {}
    for c in combos:
        name = f"{c['pset']}:{c['prop']}"
        if name in all_dts:
            continue
        types = set()
        raw_types = c.get("raw_types") or {}
        for raw, t in c["raws"].items():
            if t:
                if name not in first_dt:
                    first_dt[name] = _xs_type(t)
                types.add(_xs_type(t))
            for t2 in raw_types.get(raw, ()):
                if t2:
                    types.add(_xs_type(t2))
        all_dts[name] = sorted(types) or ["xs:string"]
    properties = {
        "bau": [{"name": n, "datatype": first_dt.get(n, all_dts.get(n, ["xs:string"])[0]),
                 "datatypes": all_dts.get(n, ["xs:string"])} for n in bau_names],
        "rueck": [{"name": n, "datatype": first_dt.get(n, all_dts.get(n, ["xs:string"])[0]),
                   "datatypes": all_dts.get(n, ["xs:string"])} for n in rueck_names],
    }

    # alle Rohwerte mit ihrer Phasenzahl (ph) — global; Zuordnung rechnet das JS.
    # Pro (Property, xs-Datentyp) EIN Eintrag (JS buendelt nach prop|dt zu je einem
    # filterByProperty-Call). Doppelnennung einer Property in Bau- und Rueck-Liste
    # wird dedupliziert — rueck gewinnt (isRueck = Name in rueck-Liste).
    all_raws = []
    seen = set()
    for c in combos:
        name = f"{c['pset']}:{c['prop']}"
        is_rueck = name in rueck_set
        raw_types = c.get("raw_types") or {}
        for raw in c["raws"]:
            ph = _raw_phase(raw)
            if ph is None:
                continue
            dts = {_xs_type(t) for t in raw_types.get(raw, ()) if t}
            if c["raws"].get(raw):
                dts.add(_xs_type(c["raws"][raw]))
            for dt in sorted(dts) or ["xs:string"]:
                key = (name, dt, raw)
                if key in seen:
                    continue
                seen.add(key)
                all_raws.append({"prop": name, "dt": dt, "raw": raw, "ph": ph,
                                 "isRueck": is_rueck})

    js_groups = []
    for g in groups:
        phases_num = [p for p in g.get("phases", []) if isinstance(p, (int, float))]
        js_groups.append({
            "label": g.get("label", ""),
            "isBest": bool(g.get("isBest")),
            "isEnd": bool(g.get("isEnd")),
            "phases": phases_num,
            "bauRaws": [r for r in all_raws if not r["isRueck"]],
            "rueckRaws": [r for r in all_raws if r["isRueck"]],
        })

    return {
        "schema": "UC-Bauablauf-WebForm",
        "version": 2,
        "bauablaufVersion": __version__,
        "prefix": "",
        "dateMode": bool(_ph.PHASE_DATE.get("active")),
        "properties": properties,
        "allRaws": all_raws,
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
