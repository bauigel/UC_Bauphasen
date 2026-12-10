"""Kommandozeile fuer das Python-Tool 'bauablauf'.

Verarbeitet IFC-Dateien **nacheinander** in der Konsole (statt alle im Browser
zu laden), extrahiert die Merkmale (Bauphase/Rueckbauphase/Status) und erzeugt
die Datenexporte des HTML-Tools: SmartViews (.bcsv), Clash Rules (.bcr),
BCF (.bcf), Navisworks Searchsets (.xml) + TimeLiner (.csv).

Beispiel:
    python -m bauablauf modell1.ifc modell2.ifc --out ausgabe/ --export all
    python -m bauablauf "*.ifc" --glob --settings projekt.json --save-settings neu.csv
"""
from __future__ import annotations

import argparse
import glob as globmod
import math
import os
import sys

from . import util
from .util import log, js_str
from . import phases as ph
from .phases import (PHASE_PARSE, PHASE_MANUAL, PHASE_OFFSET, PHASE_CHAIN_STEP,
                     build_phase_config, get_export_phase_groups, fallback_phase_groups,
                     detect_date_mode, apply_date_phase_durations, coerce_phase_val, phase_key)
from . import categorize as cat
from .categorize import (THEME, status_config, effective_statuses, apply_color_override,
                         DEFAULT_STATUSES, DEFAULT_STATUS_SOURCE)
from . import settings as st
from .ifcmodel import scan_ifc, extract_elements, merge_typed_values, collect_valid_demolish_values
from .export_bimcollab import export_bcsv, export_bcr
from .export_navisworks import export_searchsets, export_timeliner
from .export_bcf import export_bcf
from .export_errors import export_errors_csv
from .export_webform import build_webform_data, export_webform


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="bauablauf",
        description="Modellbasierte Planung Bauablauf — IFC-Merkmale (Bauphase/Rueckbauphase/Status) "
                    "sequentiell auslesen und BIMcollab/Navisworks/BCF-Exporte erzeugen "
                    "(Konsolen-Nachbildung des HTML-Tools BSAG_IFC2Bauablauf).")
    p.add_argument("ifc", nargs="*", help="IFC-Dateien (IFC2x3/IFC4/IFC4.3)")
    p.add_argument("--glob", dest="glob_pattern", metavar="MUSTER",
                   help="Zusaetzlich alle Dateien zu diesem Glob-Muster laden (z.B. \"*.ifc\")")
    p.add_argument("--out", default=".", help="Ausgabeverzeichnis (Default: aktuelles Verzeichnis)")
    p.add_argument("--settings", metavar="DATEI",
                   help="Projekteinstellungen laden (JSON oder CSV, kompatibel zum HTML-Tool v4)")
    p.add_argument("--save-settings", metavar="DATEI",
                   help="Projekteinstellungen speichern (JSON oder CSV, an der Endung)")
    p.add_argument("--export", default="all",
                   help="Kommagetrennte Liste: all,bcsv,bcr,bcf,xml,timeliner,errors,webform (Default: all)")
    p.add_argument("--prefix", help="Export-Praefix (Default: UC_Bauablauf bzw. aus Settings)")
    p.add_argument("--email", help="Autor fuer BCF/BCSV (Default: Projekt-E-Mail oder 'WebApp')")

    g = p.add_argument_group("Attribuierung (Merkmale)")
    g.add_argument("--no-standard", action="store_true",
                   help="Standard-Attribuierung (CH_Ing_Uebergeordnet) deaktivieren")
    g.add_argument("--psets", help="Komma-Liste der PropertySets (nur bei --no-standard)")
    g.add_argument("--props-bau", help="Komma-Liste der Bauphase-Properties")
    g.add_argument("--props-rueck", help="Komma-Liste der Rueckbauphase-Properties")
    g.add_argument("--filter-unclassified", action="store_true",
                   help="Bauteile ohne Phaseninfo ausblenden (statt 'Ohne Phaseninformation')")

    g = p.add_argument_group("Phasen-Erkennung (Text -> Zahl)")
    g.add_argument("--phase-separator", help="Dezimaltrennzeichen in Textwerten (Default: ',')")
    g.add_argument("--phase-mode", choices=["separator", "trim", "regex"], help="Extraktionsmodus")
    g.add_argument("--trim-start", type=int, help="Zeichen vorne abschneiden (Modus trim)")
    g.add_argument("--trim-end", type=int, help="Zeichen hinten abschneiden (Modus trim)")
    g.add_argument("--regex-pattern", help="Regex-Muster (Modus regex)")
    g.add_argument("--regex-flags", help="Regex-Flags (Default: g)")
    g.add_argument("--regex-replace", help="Regex-Ersetzung (Default: leer)")
    g.add_argument("--phase-manual", action="append", default=[], metavar="ROH=ZAHL",
                   help="Manuelle Ueberschreibung Rohwert->Phasennummer (mehrfach moeglich)")
    g.add_argument("--extract-csv", metavar="DATEI",
                   help="Phasen-Extraktion als CSV schreiben (Attributwert;Anzahl;Ergebnis;Manuell)")

    g = p.add_argument_group("Phasen-Gruppierung")
    g.add_argument("--chain-step", type=float, help="Auto-Verkettung (Schrittweite, 0=aus)")
    g.add_argument("--offset-global", type=float, help="Globaler Phasen-Offset")
    g.add_argument("--offset-per", action="append", default=[], metavar="ROH=OFFSET",
                   help="Phasen-Offset pro Phase (mehrfach moeglich)")
    g.add_argument("--include-phase", action="append", default=[], metavar="P",
                   help="Nur diese Phasen exportieren (mehrfach; Default: alle)")
    g.add_argument("--exclude-phase", action="append", default=[], metavar="P",
                   help="Phase von Export/Kategorisierung ausschliessen (mehrfach)")
    g.add_argument("--link", nargs=2, action="append", default=[], metavar=("P1", "P2"),
                   help="Zwei Phasen zu einer Gruppe verketten (P1 -> P2, mehrfach)")

    g = p.add_argument_group("Status-Einfärbung")
    g.add_argument("--no-status", action="store_true", help="Status-Einfärbung deaktivieren")
    g.add_argument("--status-source", metavar="QUELLE",
                   help="pset:PSETNAME:PROPNAME | name | ifcClass (Default: pset:CH_Ing_Uebergeordnet:Status)")
    g.add_argument("--status", action="append", default=[], metavar="WERT=LABEL:#HEX",
                   help="Status definieren (mehrfach; ersetzt die Standardliste)")

    g = p.add_argument_group("Farben")
    for ck in ("current_build", "current_demolish", "already_built", "bestand"):
        g.add_argument(f"--color-{ck.replace('_', '-')}", dest=f"color_{ck}", metavar="#HEX",
                       help=f"Farbe fuer {ck}")

    g = p.add_argument_group("Sonstiges")
    g.add_argument("--init-config", metavar="DATEI",
                   help="Default-Konfiguration als Vorlage schreiben (JSON oder CSV, an der Endung) und beenden")
    g.add_argument("--annotations", metavar="DATEI",
                   help="Phasen-Beschriebe/Dauern als JSON laden (Format des HTML-Tools)")
    g.add_argument("--top-view", action="store_true", help="BCF: Draufsicht erzwingen")
    g.add_argument("--report-csv", metavar="DATEI",
                   help="Zusaetzlich alle extrahierten Elemente als CSV reporten")
    return p


def _split_csv(s):
    return [x.strip() for x in (s or "").split(",") if x.strip()]


def _parse_float(s):
    try:
        return float(str(s).replace(",", "."))
    except (TypeError, ValueError):
        return None


def apply_settings_to_state(data: dict, args) -> None:
    """Uebernimmt die Projekteinstellungen in die globalen Zustandsobjekte (wie restoreSettings)."""
    ph.APP_LANG = data.get("language") if data.get("language") in ("de", "en", "fr", "it") else "de"
    ph.PHASE_PARSE.update({
        "mode": (data.get("phaseParse") or {}).get("mode", "separator"),
        "separator": (data.get("phaseSeparator") or (data.get("phaseParse") or {}).get("separator") or ",")[:1] or ",",
        "trimStart": (data.get("phaseParse") or {}).get("trimStart", 0),
        "trimEnd": (data.get("phaseParse") or {}).get("trimEnd", 0),
        "regexPattern": (data.get("phaseParse") or {}).get("regexPattern", ""),
        "regexFlags": (data.get("phaseParse") or {}).get("regexFlags", "g"),
        "regexReplace": (data.get("phaseParse") or {}).get("regexReplace", ""),
    })
    ph.PHASE_MANUAL.clear()
    ph.PHASE_MANUAL.update({str(k): float(v) for k, v in (data.get("phaseManual") or {}).items()})
    ph.PHASE_CHAIN_STEP = float(data.get("phaseChainStep") or 0)
    ph.PHASE_OFFSET["global"] = float(data.get("phaseOffsetGlobal") or 0)
    ph.PHASE_OFFSET["perPhase"] = {str(k): float(v) for k, v in (data.get("phaseOffsetPer") or {}).items()}
    sc = data.get("status") or {}
    status_config["enabled"] = bool(sc.get("enabled", True))
    if sc.get("source"):
        status_config["source"] = dict(sc["source"])
    if sc.get("statuses"):
        status_config["statuses"] = [dict(s) for s in sc["statuses"]]
    for ck, hexv in (data.get("colors") or {}).items():
        if hexv:
            apply_color_override(ck, hexv)


def run(argv=None) -> int:
    args = build_parser().parse_args(argv)

    # 0) Nur Default-Konfiguration als Vorlage schreiben?
    if args.init_config:
        data = st.default_project_data()
        data["prefix"] = "UC_Bauablauf"
        st.save_project_file(data, args.init_config)
        log(f"Default-Konfiguration geschrieben: {args.init_config} "
            f"(anpassen und mit --settings {args.init_config} laden)", "ok")
        return 0

    # 1) Settings laden und in den Zustand uebernehmen
    settings_data = None
    if args.settings:
        settings_data = st.load_project_file(args.settings)
        log(f"Projekt geladen: {args.settings}")
        apply_settings_to_state(settings_data, args)

    # 2) CLI-Argumente ueberschreiben Settings
    if args.phase_separator is not None:
        ph.PHASE_PARSE["separator"] = args.phase_separator[:1] or ","
    if args.phase_mode is not None:
        ph.PHASE_PARSE["mode"] = args.phase_mode
    if args.trim_start is not None:
        ph.PHASE_PARSE["trimStart"] = max(0, args.trim_start)
    if args.trim_end is not None:
        ph.PHASE_PARSE["trimEnd"] = max(0, args.trim_end)
    if args.regex_pattern is not None:
        ph.PHASE_PARSE["regexPattern"] = args.regex_pattern
    if args.regex_flags is not None:
        ph.PHASE_PARSE["regexFlags"] = args.regex_flags
    if args.regex_replace is not None:
        ph.PHASE_PARSE["regexReplace"] = args.regex_replace
    for m in args.phase_manual:
        if "=" in m:
            k, v = m.split("=", 1)
            f = _parse_float(v)
            if f is not None:
                ph.PHASE_MANUAL[k.strip()] = f
    if args.chain_step is not None:
        ph.PHASE_CHAIN_STEP = args.chain_step
    if args.offset_global is not None:
        ph.PHASE_OFFSET["global"] = args.offset_global
    for m in args.offset_per:
        if "=" in m:
            k, v = m.split("=", 1)
            f = _parse_float(v)
            if f is not None:
                ph.PHASE_OFFSET["perPhase"][k.strip()] = f
    # Roh-Farbwerte fuer das Speichern (wie die Input-Werte im HTML-Tool)
    color_inputs = dict(cat.COLOR_DEFAULTS)
    if settings_data and settings_data.get("colors"):
        color_inputs.update({k: v for k, v in settings_data["colors"].items() if v})
    if args.no_status:
        status_config["enabled"] = False
    if args.status_source:
        s = args.status_source
        if s == "name" or s == "ifcClass":
            status_config["source"] = {"type": s}
        elif s.startswith("pset:"):
            parts = s.split(":")
            status_config["source"] = {"type": "pset",
                                       "psetName": parts[1] if len(parts) > 1 else "CH_Ing_Uebergeordnet",
                                       "propertyName": parts[2] if len(parts) > 2 else "Status"}
    if args.status:
        statuses = []
        for s in args.status:
            parts = s.split("=", 2) if s.count("=") >= 2 else s.split("=", 1)
            if len(parts) == 3:
                statuses.append({"value": parts[0], "label": parts[1], "hex": parts[2]})
            elif len(parts) == 2:
                statuses.append({"value": parts[0], "label": parts[0], "hex": parts[1]})
        status_config["statuses"] = statuses
    for ck in ("current_build", "current_demolish", "already_built", "bestand"):
        hexv = getattr(args, f"color_{ck}")
        if hexv:
            color_inputs[ck] = hexv
            apply_color_override(ck, hexv)

    # 3) Attribuierung (Merkmale)
    standard = True
    if settings_data is not None:
        standard = bool(settings_data.get("standard", True))
    if args.no_standard:
        standard = False
    if standard:
        psets, props_bau, props_rueck = ["CH_Ing_Uebergeordnet"], ["Bauphase"], ["Rueckbauphase"]
    else:
        attr = (settings_data or {}).get("attribution") or {}
        psets = _split_csv(args.psets) if args.psets else attr.get("psets", [])
        props_bau = _split_csv(args.props_bau) if args.props_bau else attr.get("propsBau", [])
        props_rueck = _split_csv(args.props_rueck) if args.props_rueck else attr.get("propsRueck", [])
    if not psets or not props_bau:
        log("Bitte PropertySets und Bauphase-Properties waehlen (--no-standard --psets ... --props-bau ... --props-rueck ...)", "error")
        return 2
    cfg = {"psets": psets, "propsBau": props_bau, "propsRueck": props_rueck}
    skip_uncl = bool(args.filter_unclassified or (settings_data or {}).get("filterUnclassified", False))

    # 4) IFC-Dateien einsammeln
    ifc_files = list(args.ifc)
    if args.glob_pattern:
        ifc_files.extend(sorted(globmod.glob(args.glob_pattern)))
    ifc_files = [f for f in ifc_files if f.lower().endswith(".ifc")]
    if not ifc_files:
        log("Keine IFC-Dateien angegeben. Aufruf: python -m bauablauf DATEI.ifc [WEITERE.ifc ...] [--glob '*.ifc']", "error")
        return 2
    log(f"{len(ifc_files)} IFC-Datei(en) werden sequentiell verarbeitet ...")

    # 5) Pass 1: alle Dateien sequentiell scannen (Rohwerte, PSet-Inventar, BBox),
    #    Modell jeweils sofort freigeben — nie alle IFCs gleichzeitig im RAM.
    file_datas = []
    for path in ifc_files:
        if not os.path.isfile(path):
            log(f"Datei nicht gefunden: {path}", "error")
            continue
        file_datas.append(scan_ifc(path, cfg["psets"], cfg["propsBau"], cfg["propsRueck"]))
    if not file_datas:
        log("Keine IFC-Datei konnte geladen werden.", "error")
        return 2
    merged_typed = merge_typed_values(file_datas)

    # 6) Datumsmodus erkennen — MUSS vor der Element-Extraktion laufen, da
    #    coerce_phase_val den Datum-Modus verwendet (wie im HTML-Tool).
    date_active = detect_date_mode(merged_typed)
    if date_active:
        log(f"IfcDateTime-Modus AKTIV: {len(ph.PHASE_DATE['info'])} Termine chronologisch geordnet, "
            f"Dauern aus Datumsabstaenden (Tage, dezimal)", "ok")
    else:
        log("numerischer Modus (keine Datumserkennung)")

    # 7) Pass 2: Elemente + Status + Error-Log sequentiell extrahieren (je Datei wieder oeffnen + freigeben)
    elements = []
    status_map = {}
    all_errors = []
    for path in ifc_files:
        if not os.path.isfile(path):
            continue
        els, smap, errs = extract_elements(path, cfg["psets"], cfg["propsBau"], cfg["propsRueck"],
                                           status_source=status_config["source"],
                                           status_enabled=status_config["enabled"])
        elements.extend(els)
        status_map.update(smap)   # spaetere Datei ueberschreibt (wie im HTML-Tool)
        all_errors.extend(errs)
    for e in elements:
        e.status = status_map.get(e.global_id)
    if not elements:
        log("Keine Elemente mit Phaseninformationen gefunden", "warn")
        return 1

    # 8) Phasen-Menge + Diagnose
    phase_set = set()
    for e in elements:
        if e.bauphase > 0:
            phase_set.add(e.bauphase)
        if e.rueckbauphase > 0:
            phase_set.add(e.rueckbauphase)
    detected = sorted(phase_set)
    nb = len({e.bauphase for e in elements if e.bauphase > 0})
    nr = len({e.rueckbauphase for e in elements if e.rueckbauphase > 0})
    bestand_cnt = len([e for e in elements if not (e.bauphase > 0) and e.has_phase_info])
    log(f"Phasen-Diagnose: {len(elements)} Bauteile · {nb} versch. Bauphasen-Werte · "
        f"{nr} versch. Rueckbauphasen-Werte · {bestand_cnt} als Bestand"
        + (" · IfcDateTime-Modus AKTIV" if date_active else " · numerischer Modus"), "ok")

    # 9) Phasen-Konfiguration + Gruppen
    phase_cfg = build_phase_config(detected)
    if args.include_phase:
        inc = {_parse_float(x) for x in args.include_phase}
        inc.discard(None)
        for c in phase_cfg:
            c.checked = c.value in inc
    for x in args.exclude_phase:
        v = _parse_float(x)
        if v is not None:
            for c in phase_cfg:
                if c.value == v:
                    c.checked = False
    for a, b in args.link:
        va, vb = _parse_float(a), _parse_float(b)
        if va is None or vb is None:
            continue
        for c in phase_cfg:
            if c.value == va:
                c.linkedToNext = True
    groups = get_export_phase_groups(phase_cfg)
    if not groups:
        groups = fallback_phase_groups(detected)
    log("Phasen-Gruppen: " + ", ".join(g["label"] for g in groups))

    # 10) Annotationen
    annotations = {}
    if settings_data is not None:
        annotations.update(settings_data.get("annotations") or {})
    if args.annotations:
        annotations.update(st.load_annotations_file(args.annotations))
        log(f"Phasen-Annotationen geladen: {args.annotations}")
    if date_active:
        apply_date_phase_durations(annotations)

    # 11) Ausgabeverzeichnis + Prefix/Autor
    os.makedirs(args.out, exist_ok=True)
    pfx = args.prefix or (settings_data or {}).get("prefix") or "UC_Bauablauf"
    email = args.email or (settings_data or {}).get("project", {}).get("email") or "WebApp"
    top_view = bool(args.top_view or (settings_data or {}).get("topView", False))

    bau_props = [(pset, prop) for pset in psets for prop in props_bau]
    rueck_props = [(pset, prop) for pset in psets for prop in props_rueck]
    # echte Rueckbau-Werte (rp>0 nach Korrektur): filtert Platzhalter (z.B. 0) bei Searchsets
    valid_demo_all = collect_valid_demolish_values(elements)
    # im Datum-Modus zusaetzlich fuer bcsv/bcr relevant (sonst None, wie im HTML-Tool)
    valid_demo = valid_demo_all if ph.PHASE_DATE.get("active") else None
    allowed = {0} | {p for g in groups for p in g["phases"] if isinstance(p, (int, float))}

    # Searchset-Rohwerte ueber alle Dateien aggregieren (xml/timeliner/webform)
    agg = {}
    agg_types = {}
    for fd in file_datas:
        for key, raws in fd.searchset_raws.items():
            agg.setdefault(key, {}).update(raws)
        for key, raws in getattr(fd, "searchset_raw_types", {}).items():
            tgt = agg_types.setdefault(key, {})
            for raw, types in raws.items():
                tgt.setdefault(raw, set()).update(types)
    combos = []
    for pset in psets:
        for prop in props_bau:
            if (pset, prop) in agg:
                combos.append({"pset": pset, "prop": prop, "raws": agg[(pset, prop)],
                               "raw_types": {r: sorted(t) for r, t in agg_types.get((pset, prop), {}).items()},
                               "is_rueck": False})
        for prop in props_rueck:
            if (pset, prop) in agg:
                combos.append({"pset": pset, "prop": prop, "raws": agg[(pset, prop)],
                               "raw_types": {r: sorted(t) for r, t in agg_types.get((pset, prop), {}).items()},
                               "is_rueck": True})

    # 12) Exporte
    exports = {"bcsv", "bcr", "bcf", "xml", "timeliner", "errors", "webform"} if args.export == "all" else set(_split_csv(args.export))
    if "bcsv" in exports:
        export_bcsv(os.path.join(args.out, f"{pfx}_Smartviews.bcsv"), groups, bau_props, rueck_props,
                    user=email, valid_demo=valid_demo, status_src=status_config["source"])
    if "bcr" in exports:
        export_bcr(os.path.join(args.out, f"{pfx}_ClashRules.bcr"), groups, bau_props, rueck_props,
                   valid_demo=valid_demo, status_src=status_config["source"])
    if "bcf" in exports:
        bbox = None
        for fd in file_datas:
            if fd.bbox:
                if bbox is None:
                    bbox = {"min": list(fd.bbox["min"]), "max": list(fd.bbox["max"])}
                else:
                    bbox["min"] = [min(a, b) for a, b in zip(bbox["min"], fd.bbox["min"])]
                    bbox["max"] = [max(a, b) for a, b in zip(bbox["max"], fd.bbox["max"])]
        vp = (settings_data or {}).get("viewpoint") if settings_data else None
        export_bcf(os.path.join(args.out, f"{pfx}.bcf"), groups, elements, annotations,
                   author=email, viewpoint=vp, top_view=top_view, bbox=bbox, skip_uncl=skip_uncl)
    if "xml" in exports or "timeliner" in exports:
        if "xml" in exports:
            export_searchsets(os.path.join(args.out, f"{pfx}_Searchsets.xml"), combos, pfx, allowed, valid_demo_all)
        if "timeliner" in exports:
            bau_vals = {e.bauphase for e in elements}
            rueck_vals = {e.rueckbauphase for e in elements}
            export_timeliner(os.path.join(args.out, f"{pfx}_Timeliner.csv"), bau_vals, rueck_vals, allowed)
    if "errors" in exports:
        export_errors_csv(os.path.join(args.out, f"{pfx}_Errors.csv"), all_errors)
        if all_errors:
            log(f"{len(all_errors)} Objekt(e) mit nicht konvertierbaren Phasen-Werten — siehe {pfx}_Errors.csv", "warn")
    if "webform" in exports:
        theme_colors = {k: cat.THEME[k] for k in
                        ("bestand", "already_built", "current_build", "current_demolish", "unclassified")}
        wf_data = build_webform_data(groups, bau_props, rueck_props, combos, theme_colors)
        export_webform(args.out, pfx, wf_data)

    # 13) Optionale Zusatz-Ausgaben
    if args.extract_csv:
        rows = []
        for raw, rec in merged_typed.items():
            res = coerce_phase_val(raw)
            rows.append({"raw": raw, "count": rec["count"], "res": res,
                         "manual": ph.PHASE_MANUAL.get(raw)})
        rows.sort(key=lambda r: -r["count"])
        st.write_extraction_csv(rows, args.extract_csv)
    if args.report_csv:
        lines = ["﻿GlobalId;IfcType;Bauphase;Rueckbauphase;HasPhaseInfo;Status"]
        for e in elements:
            lines.append(";".join([e.global_id, e.ifc_type, js_str(e.bauphase), js_str(e.rueckbauphase),
                                   "ja" if e.has_phase_info else "nein", e.status or ""]))
        with open(args.report_csv, "w", encoding="utf-8", newline="") as fh:
            fh.write("\r\n".join(lines) + "\r\n")
        log(f"Element-Report: {args.report_csv} ({len(elements)} Elemente)", "ok")
    if args.save_settings:
        data = st.default_project_data()
        if settings_data:
            data.update(settings_data)
        data["prefix"] = pfx
        data["standard"] = standard
        if not standard:
            data["attribution"] = {"psets": psets, "propsBau": props_bau, "propsRueck": props_rueck}
        data["phaseSeparator"] = ph.PHASE_PARSE["separator"]
        data["phaseParse"] = dict(ph.PHASE_PARSE)
        data["phaseManual"] = dict(ph.PHASE_MANUAL)
        data["phaseChainStep"] = ph.PHASE_CHAIN_STEP
        data["phaseOffsetGlobal"] = ph.PHASE_OFFSET["global"]
        data["phaseOffsetPer"] = dict(ph.PHASE_OFFSET["perPhase"])
        data["colors"] = dict(color_inputs)
        data["filterUnclassified"] = skip_uncl
        data["topView"] = top_view
        data["status"] = {"enabled": status_config["enabled"], "source": dict(status_config["source"]),
                          "statuses": [dict(s) for s in status_config["statuses"]]}
        data["annotations"] = annotations
        data["language"] = ph.APP_LANG
        st.save_project_file(data, args.save_settings)

    log("Fertig.", "ok")
    return 0


def main() -> None:
    # Windows-Konsole (cp1252/cp850) kann nicht alle Unicode-Zeichen der
    # Log-Meldungen darstellen — Ausgabe nie abstuerzen lassen.
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(errors="replace")
        except (AttributeError, ValueError):
            pass
    sys.exit(run())


if __name__ == "__main__":
    main()
