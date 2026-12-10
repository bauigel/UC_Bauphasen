"""IFC-Modell laden und Merkmale extrahieren (ifcopenshell).

Strategie gegen das Speicherproblem des Browser-Tools: IFC-Dateien werden
**nacheinander** geoeffnet; pro Datei werden nur die benoetigten Daten
extrahiert (Elemente mit Bauphase/Rueckbauphase, Status-Map, Rohwert-Statistik,
PSet-Inventar) und das ifcopenshell-Modell danach sofort freigegeben.

Semantik 1:1 aus dem JS-Parser des HTML-Tools (getElementsWithPhases,
getElementStatusMap, extractPropertySets, collectPhaseRawValues /
collectPhaseTypedValues) uebernommen.
"""
from __future__ import annotations

import gc
import math
from dataclasses import dataclass, field

import ifcopenshell

from .util import js_str, log
from .phases import coerce_phase_val

# JS IFCParser._productTypes + Präfix-Match (isProductType)
_PRODUCT_TYPES = {
    "IFCWALL", "IFCWALLSTANDARDCASE", "IFCSLAB", "IFCBEAM", "IFCCOLUMN", "IFCDOOR", "IFCWINDOW",
    "IFCROOF", "IFCSTAIR", "IFCSTAIRFLIGHT", "IFCRAMP", "IFCRAMPFLIGHT", "IFCRAILING", "IFCPLATE",
    "IFCCURTAINWALL", "IFCMEMBER", "IFCFOOTING", "IFCPILE", "IFCBUILDINGELEMENTPROXY", "IFCCOVERING",
    "IFCFURNISHINGELEMENT", "IFCTRANSPORTELEMENT", "IFCFLOWSEGMENT", "IFCFLOWFITTING",
    "IFCFLOWTERMINAL", "IFCFLOWCONTROLLER", "IFCFLOWMOVINGDEVICE", "IFCFLOWSTORAGEDEVICE",
    "IFCFLOWTREATMENTDEVICE", "IFCENERGYCONVERSIONDEVICE", "IFCDISTRIBUTIONCONTROL",
    "IFCDISTRIBUTIONCHAMBER", "IFCELEMENTASSEMBLY", "IFCELEMENTCOMPONENT", "IFCBUILTELEMENT",
    "IFCINFRASTRUCTUREELEMENT", "IFCCIVILELEMENT", "IFCFACILITY", "IFCFACILITYPART",
    "IFCBRIDGE", "IFCROAD", "IFCRAILWAY", "IFCREINFORCINGBAR", "IFCREINFORCINGMESH",
    "IFCTENDON", "IFCTENDONANCHOR", "IFCOPENINGELEMENT", "IFCPROXY", "IFCANNOTATION",
    "IFCDISTRIBUTIONELEMENT", "IFCPIPESEGMENT", "IFCPIPEFITTING", "IFCDUCTSEGMENT",
    "IFCDUCTFITTING", "IFCCABLESEGMENT", "IFCCABLECARRIERSEGMENT", "IFCCHIMNEY", "IFCSHADINGDEVICE",
    "IFCCOURSE", "IFCPAVEMENT", "IFCKERB", "IFCMOORINGDEVICE", "IFCTRACKELEMENT", "IFCSIGNAL",
    "IFCSIGN", "IFCNAVIGATIONELEMENT", "IFCVEHICLE", "IFCEARTHWORKSELEMENT", "IFCEARTHWORKSFILL",
    "IFCEARTHWORKSCUT", "IFCGEOTECHNICALELEMENT", "IFCBOREHOLE", "IFCGEOMODEL", "IFCGEOSLICE",
    "IFCMARINEFACILITY", "IFCLINEARPOSITIONINGELEMENT",
}
_PRODUCT_PREFIXES = ("IFCWALL", "IFCSLAB", "IFCBEAM", "IFCCOLUMN", "IFCDOOR", "IFCWINDOW",
                     "IFCBUILT", "IFCELEMENT", "IFCFLOW", "IFCDISTRIBUTION", "IFCREINFORCING")


def is_product_type(t: str) -> bool:
    t = (t or "").upper()
    return t in _PRODUCT_TYPES or t.startswith(_PRODUCT_PREFIXES)


@dataclass
class Element:
    global_id: str
    ifc_type: str
    bauphase: float
    rueckbauphase: float
    has_phase_info: bool
    status: str | None = None


@dataclass
class PhaseError:
    """Objekt, dessen Bauphase-/Rueckbauphase-Rohwert nicht in eine Phase konvertiert werden konnte."""
    file: str
    global_id: str
    name: str
    bau_raw: str
    rueck_raw: str


@dataclass
class FileData:
    """Pro IFC-Datei extrahierte, speicherschonende Daten (Modell wird danach freigegeben)."""
    name: str
    schema: str
    elements: list[Element] = field(default_factory=list)
    status_map: dict = field(default_factory=dict)          # globalId -> status
    errors: list[PhaseError] = field(default_factory=list)  # nicht konvertierbare Phasen-Werte
    pset_props: dict = field(default_factory=dict)           # psetName -> set(propName)
    typed_values: dict = field(default_factory=dict)          # raw -> {"count":int, "type":str} (alle Ziel-PSets/Props)
    searchset_raws: dict = field(default_factory=dict)        # (pset, prop) -> {raw: type}
    searchset_raw_types: dict = field(default_factory=dict)   # (pset, prop) -> {raw: {type,...}} ALLE IFC-Typen pro Rohwert
    bbox: dict | None = None                                  # {"min":[x,y,z],"max":[x,y,z]} aus Placements (IFC-Koord., Z-up)


def _value_node(prop):
    """Wert-Node einer Property (JS: SINGLEVALUE attrs[2]; ENUM/LIST erstes Element)."""
    if prop is None:
        return None
    if prop.is_a() == "IfcPropertySingleValue":
        return prop.NominalValue
    if prop.is_a() in ("IfcPropertyEnumeratedValue", "IfcPropertyListValue"):
        vals = getattr(prop, "Values", None)
        if vals:
            return vals[0]
    return None


def _resolve(node):
    """JS resolveValue: typed-Wrapper abstreifen -> Python-Wert.

    ifcopenshell liefert manche Select-Werte (z.B. IfcDateTime unter IFC2X3)
    als 1-Tupel ('2026-07-06T00:00:00',) — wie JS String([x]) wird das zu 'x'
    aufgeloest; laengere Listen wie JS String([a,b]) = 'a,b'.
    """
    if node is None:
        return None
    if isinstance(node, (tuple, list)):
        vals = [_resolve(x) for x in node]
        if len(vals) == 1:
            return vals[0]
        return ",".join("" if v is None else str(v) for v in vals)
    if hasattr(node, "wrappedValue"):
        return node.wrappedValue
    return node


def _node_type(node) -> str:
    if node is not None and hasattr(node, "is_a"):
        return node.is_a().upper()
    # Select-Werte als Tupel (z.B. IfcDateTime in IFC2X3): anhand des Inhalts erkennen
    if isinstance(node, (tuple, list)) and node:
        first = node[0]
        if isinstance(first, str):
            from .util import parse_ifc_date
            if parse_ifc_date(first) is not None:
                return "IFCDATETIME"
    return ""


def _prop_str(prop):
    """JS getPropStr: String-Wert getrimmt oder None."""
    v = _resolve(_value_node(prop))
    if v is None:
        return None
    s = str(v).strip()
    return s or None


def _prop_num(prop):
    """JS getPropNum: _coercePhaseVal(resolveValue(...))."""
    return coerce_phase_val(_resolve(_value_node(prop)))


def _elem_to_psets(f):
    """IfcRelDefinesByProperties / IfcRelDefinesByType -> elemId -> [PropertySet-Entities]."""
    elem_psets: dict[int, list] = {}
    for rel in f.by_type("IfcRelDefinesByProperties"):
        rpd = rel.RelatingPropertyDefinition
        if rpd is None or rpd.is_a() != "IfcPropertySet":
            continue
        for o in rel.RelatedObjects or []:
            elem_psets.setdefault(o.id(), []).append(rpd)
    elem_type_psets: dict[int, list] = {}
    for rel in f.by_type("IfcRelDefinesByType"):
        t = rel.RelatingType
        if t is None:
            continue
        tp = getattr(t, "HasPropertySets", None) or []
        for o in rel.RelatedObjects or []:
            elem_type_psets.setdefault(o.id(), []).extend(tp)
    return elem_psets, elem_type_psets


def _open(path: str):
    log(f"Lade {path} ...")
    f = ifcopenshell.open(path)
    return f, str(f.schema)


def _free(f) -> None:
    """Modell freigeben — entscheidend gegen das Speicherproblem des Browsers."""
    del f
    gc.collect()


def _collect_pset_props(f, elem_type_psets) -> dict[str, set]:
    """extractPropertySets (inkl. Type-PSets)."""
    pset_props: dict[str, set] = {}
    for ps in f.by_type("IfcPropertySet"):
        nm = ps.Name
        if not nm:
            continue
        props = pset_props.setdefault(str(nm), set())
        for p in ps.HasProperties or []:
            if p.Name:
                props.add(str(p.Name))
    for tpsets in elem_type_psets.values():
        for ps in tpsets:
            if ps.is_a() != "IfcPropertySet" or not ps.Name:
                continue
            props = pset_props.setdefault(str(ps.Name), set())
            for p in ps.HasProperties or []:
                if p.Name:
                    props.add(str(p.Name))
    return pset_props


def _collect_typed_values(f, target_psets, all_props, data: FileData) -> None:
    """collectPhaseTypedValues: Rohwerte + IFC-Typ je Ziel-PSet/Property (Datumserkennung + Searchsets)."""
    for ps in f.by_type("IfcPropertySet"):
        nm = ps.Name
        if not nm or str(nm) not in target_psets:
            continue
        for p in ps.HasProperties or []:
            pn = p.Name
            if not pn or str(pn) not in all_props:
                continue
            node = _value_node(p)
            v = _resolve(node)
            if v is None:
                continue
            raw = js_str(v)
            if raw == "":
                continue
            typ = _node_type(node)
            rec = data.typed_values.get(raw) or {"count": 0, "type": ""}
            rec["count"] += 1
            if not rec["type"] and typ:
                rec["type"] = typ
            data.typed_values[raw] = rec
            sr = data.searchset_raws.setdefault((str(nm), str(pn)), {})
            if raw not in sr:
                sr[raw] = typ
            if typ:
                data.searchset_raw_types.setdefault((str(nm), str(pn)), {}).setdefault(raw, set()).add(typ)


def _collect_bbox(f, data: FileData) -> None:
    """Grobe Bounding-Box aus den Placements (ohne Geometrie, billig) fuer die BCF-Kamera."""
    xs, ys, zs = [], [], []
    for prod in f.by_type("IfcProduct"):
        pl = getattr(prod, "ObjectPlacement", None)
        while pl is not None and pl.is_a() == "IfcLocalPlacement":
            loc = getattr(pl, "RelativePlacement", None)
            coords = getattr(loc, "Location", None) if loc is not None else None
            c = getattr(coords, "Coordinates", None) if coords is not None else None
            if c and len(c) >= 3:
                xs.append(float(c[0])); ys.append(float(c[1])); zs.append(float(c[2]))
            pl = getattr(pl, "PlacementRelTo", None)
    if xs:
        data.bbox = {"min": [min(xs), min(ys), min(zs)], "max": [max(xs), max(ys), max(zs)]}


def scan_ifc(path: str, psets: list[str], props_bau: list[str], props_rueck: list[str]) -> FileData:
    """Pass 1: Datei oeffnen, PSet-Inventar + Rohwerte + BBox sammeln, Modell freigeben.

    Die Rohwerte dienen der Datumserkennung (detect_date_mode), die VOR der
    Element-Extraktion laufen muss (wie im HTML-Tool: _detectDateMode vor
    getElementsWithPhases).
    """
    f, schema = _open(path)
    data = FileData(name=path.split("/")[-1], schema=schema)
    target_psets = set(psets)
    all_props = set(props_bau) | set(props_rueck)
    _, elem_type_psets = _elem_to_psets(f)
    data.pset_props = _collect_pset_props(f, elem_type_psets)
    _collect_typed_values(f, target_psets, all_props, data)
    _collect_bbox(f, data)
    log(f"Geladen: {data.name} ({schema}, PropertySets: {len(data.pset_props)}, "
        f"Properties: {sum(len(v) for v in data.pset_props.values())})", "ok")
    _free(f)
    return data


def _prop_raw(prop) -> str:
    """Rohwert als String (JS String(resolveValue(...))), leer = kein Wert."""
    v = _resolve(_value_node(prop))
    if v is None:
        return ""
    return js_str(v)


def extract_elements(path: str, psets: list[str], props_bau: list[str], props_rueck: list[str],
                     status_source: dict | None = None, status_enabled: bool = True
                     ) -> tuple[list[Element], dict, list[PhaseError]]:
    """Pass 2: Elemente mit Bauphase/Rueckbauphase + Status-Map + Error-Log extrahieren, Modell freigeben.

    Muss nach detect_date_mode laufen, damit coerce_phase_val den Datum-Modus kennt.
    Entspricht getElementsWithPhases + getElementStatusMap des HTML-Tools.

    Rueckgabe: (elements, status_map, errors) — errors enthaelt pro Objekt, dessen
    Bauphase-/Rueckbauphase-Rohwert nicht in eine gueltige Phase konvertiert werden
    konnte (kein/ungueltiger/negativer Wert), einen PhaseError mit den Rohwerten.
    """
    f, schema = _open(path)
    file_name = path.split("/")[-1]
    target_psets = set(psets)
    all_props = set(props_bau) | set(props_rueck)
    elem_psets, elem_type_psets = _elem_to_psets(f)

    processed: set[str] = set()
    elements: list[Element] = []
    errors: list[PhaseError] = []
    candidate_ids = set(elem_psets.keys()) | set(elem_type_psets.keys())
    for eid in candidate_ids:
        ent = f[eid]
        gid = getattr(ent, "GlobalId", None)
        if not gid or not isinstance(gid, str):
            continue
        if gid in processed:
            continue
        processed.add(gid)
        bauphase = None
        rueckbauphase = None
        has_phase_info = False
        raw_bau = ""
        raw_rueck = ""
        err_bau = False
        err_rueck = False
        for pset in list(elem_psets.get(eid, [])) + list(elem_type_psets.get(eid, [])):
            if pset.is_a() != "IfcPropertySet":
                continue
            if not pset.Name or str(pset.Name) not in target_psets:
                continue
            for prop in pset.HasProperties or []:
                pn = prop.Name
                if not pn or str(pn) not in all_props:
                    continue
                raw = _prop_raw(prop)
                num = _prop_num(prop)
                valid = num is not None and math.isfinite(num) and num >= 0
                if str(pn) in props_bau:
                    if raw:
                        raw_bau = raw
                    if raw and not valid:
                        err_bau = True
                if str(pn) in props_rueck:
                    if raw:
                        raw_rueck = raw
                    if raw and not valid:
                        err_rueck = True
                if valid:
                    has_phase_info = True
                    if str(pn) in props_bau:
                        bauphase = num
                    if str(pn) in props_rueck:
                        rueckbauphase = num
        if err_bau or err_rueck:
            nm = getattr(ent, "Name", None)
            errors.append(PhaseError(file=file_name, global_id=gid,
                                     name=nm if isinstance(nm, str) else "",
                                     bau_raw=raw_bau, rueck_raw=raw_rueck))
        bp = bauphase if bauphase is not None else 0.0
        rp = rueckbauphase if rueckbauphase is not None else 0.0
        # Plausibilitaetsregel: Rueckbau am/vor dem Bau -> 0
        if rp > 0 and rp <= bp:
            rp = 0.0
        elements.append(Element(global_id=gid, ifc_type=ent.is_a().upper(),
                                bauphase=bp, rueckbauphase=rp,
                                has_phase_info=has_phase_info))

    # Status-Map (getElementStatusMap)
    status_map: dict[str, str] = {}
    if status_enabled and status_source:
        src = status_source.get("type", "pset")
        if src in ("name", "ifcClass"):
            for ent in f.by_type("IfcRoot"):
                if not is_product_type(ent.is_a()):
                    continue
                gid = getattr(ent, "GlobalId", None)
                if not gid or not isinstance(gid, str):
                    continue
                if src == "ifcClass":
                    val = ent.is_a()
                else:
                    val = getattr(ent, "Name", None)
                    if not isinstance(val, str):
                        val = None
                if val and gid not in status_map:
                    status_map[gid] = str(val)
        else:
            target_pset = status_source.get("psetName") or "CH_Ing_Uebergeordnet"
            target_prop = status_source.get("propertyName") or "Status"
            for eid in candidate_ids:
                ent = f[eid]
                gid = getattr(ent, "GlobalId", None)
                if not gid or not isinstance(gid, str) or gid in status_map:
                    continue
                for pset in list(elem_psets.get(eid, [])) + list(elem_type_psets.get(eid, [])):
                    if pset.is_a() != "IfcPropertySet" or str(pset.Name or "") != target_pset:
                        continue
                    for prop in pset.HasProperties or []:
                        if str(prop.Name or "") == target_prop:
                            sv = _prop_str(prop)
                            if sv:
                                status_map[gid] = sv
                                break
                    if gid in status_map:
                        break
    log(f"Extrahiert: {file_name} — {len(elements)} Elemente mit Property-Bezug, "
        f"{len(status_map)} Status-Werte, {len(errors)} nicht konvertierbare Werte", "ok")
    _free(f)
    return elements, status_map, errors


def load_ifc(path: str, psets: list[str], props_bau: list[str], props_rueck: list[str],
             status_source: dict | None = None, status_enabled: bool = True) -> FileData:
    """Komfortfunktion (scan + extract in einem Durchlauf, nur wenn Datum-Modus inaktiv)."""
    data = scan_ifc(path, psets, props_bau, props_rueck)
    elements, status_map, errors = extract_elements(path, psets, props_bau, props_rueck, status_source, status_enabled)
    data.elements = elements
    data.status_map = status_map
    data.errors = errors
    return data


def merge_file_data(all_elements: list[Element], file_datas: list[FileData]) -> tuple[list[Element], dict]:
    """Konkateniert Elemente aller Dateien und baut die gemergte Status-Map (spaetere Datei gewinnt)."""
    status_map: dict[str, str] = {}
    for fd in file_datas:
        for gid, val in fd.status_map.items():
            status_map[gid] = val
    elements: list[Element] = []
    for fd in file_datas:
        for e in fd.elements:
            e.status = status_map.get(e.global_id)
            elements.append(e)
    errors: list[PhaseError] = []
    for fd in file_datas:
        errors.extend(fd.errors)
    return elements, status_map, errors


def merge_typed_values(file_datas: list[FileData]) -> dict:
    """Merged die typed-Rohwerte aller Dateien (JS: counts summieren, erster Typ gewinnt)."""
    merged: dict = {}
    for fd in file_datas:
        for raw, rec in fd.typed_values.items():
            m = merged.get(raw) or {"count": 0, "type": ""}
            m["count"] += rec["count"]
            if not m["type"] and rec.get("type"):
                m["type"] = rec["type"]
            merged[raw] = m
    return merged


def collect_valid_demolish_values(elements: list[Element]) -> set[float]:
    """JS _collectValidDemolishOrds: Menge aller rueckbauphase>0 (nach rp<=bp-Korrektur)."""
    return {e.rueckbauphase for e in elements if e.rueckbauphase > 0}
