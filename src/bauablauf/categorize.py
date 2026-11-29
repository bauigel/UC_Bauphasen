"""Kategorisierung + Farben/Status (Port aus dem HTML-Tool V2.0.1,
Zeilen 1776-1915, 2930-2984, 6470-6510)."""
from __future__ import annotations

import math
import re

from .util import EPSILON, hex_to_rgb, hex_to_bcf, argb_to_ifc, rgb_to_int_arr
from .phases import t_label

# ── Zentrales Farb-Theme (alle Formate an einer Stelle, wie THEME im HTML) ──
THEME = {
    "bestand":          {"hex": "#999999", "rgb": [0.6, 0.6, 0.6],       "bcf": "FF999999", "ifcT": 0.0, "label": "Bestand"},
    "already_built":    {"hex": "#555555", "rgb": [0.333, 0.333, 0.333], "bcf": "FF555555", "ifcT": 0.0, "label": "Baubestand"},
    "current_build":    {"hex": "#FF0000", "rgb": [1.0, 0.0, 0.0],       "bcf": "FFFF0000", "ifcT": 0.0, "label": "InErstellung"},
    "current_demolish": {"hex": "rgba(255,249,10,0.5)", "rgb": [1.0, 0.976, 0.04], "bcf": "80FFF90A", "ifcT": 0.5, "label": "Abbruch"},
    "hidden":           {"hex": "transparent", "rgb": [0, 0, 0],         "bcf": "00000000", "ifcT": 1.0, "label": "Ausgeblendet"},
    "unclassified":     {"hex": "rgba(100,180,255,0.4)", "rgb": [0.4, 0.7, 1.0], "bcf": "6664B4FF", "ifcT": 0.6, "label": "Ohne Phaseninformation"},
}

DEFAULT_STATUSES = [
    {"value": "Baustelleneinrichtung", "label": "Baustelleneinrichtung", "hex": "#9C27B0"},
    {"value": "Bauhilfsmassnahme",     "label": "Bauhilfsmassnahme",     "hex": "#4CAF50"},
    {"value": "Drittprojekt",          "label": "Drittprojekt",          "hex": "#2196F3"},
]
DEFAULT_STATUS_SOURCE = {"type": "pset", "psetName": "CH_Ing_Uebergeordnet", "propertyName": "Status"}

# statusConfig: {enabled, source, statuses}
status_config = {
    "enabled": True,
    "source": dict(DEFAULT_STATUS_SOURCE),
    "statuses": [dict(s) for s in DEFAULT_STATUSES],
}

# Farb-Overrides (UI): nur diese 4 Kategorien sind aenderbar (Default-Eingabewerte wie im HTML-Tool)
COLOR_DEFAULTS = {
    "current_build": "#ff0000",
    "current_demolish": "#fff90a",   # ohne Alpha; Alpha 0.5 bleibt erhalten
    "already_built": "#555555",
    "bestand": "#999999",
}


def apply_color_override(cat_key: str, hexstr: str) -> None:
    """JS _applyColorOverride: THEME aktualisieren (demolish bleibt halbtransparent)."""
    if cat_key not in THEME:
        return
    if cat_key == "current_demolish":
        rgb = hex_to_rgb(hexstr)
        r, g, b = rgb_to_int_arr(rgb)
        THEME[cat_key]["hex"] = f"rgba({r},{g},{b},0.5)"
        THEME[cat_key]["rgb"] = rgb
        THEME[cat_key]["bcf"] = "80" + f"{r:02X}{g:02X}{b:02X}"
        THEME[cat_key]["ifcT"] = 0.5
    else:
        rgb = hex_to_rgb(hexstr)
        h = str(hexstr).replace("#", "").strip().upper()
        if len(h) == 3:
            h = "".join(c * 2 for c in h)
        THEME[cat_key]["hex"] = "#" + h[:6]
        THEME[cat_key]["rgb"] = rgb
        THEME[cat_key]["bcf"] = "FF" + h.ljust(6, "0")[:6]
        THEME[cat_key]["ifcT"] = 0.0


def status_cat_key(value) -> str:
    return "status_" + str(value or "").strip()


def effective_statuses() -> list[dict]:
    """JS _effectiveStatuses: nur wenn enabled; trim, leere + case-insensitive Duplikate entfernt."""
    if not status_config.get("enabled"):
        return []
    out, seen = [], set()
    for s in status_config.get("statuses", []):
        if not isinstance(s, dict):
            continue
        v = str(s.get("value") or "").strip()
        if not v:
            continue
        k = v.lower()
        if k in seen:
            continue
        seen.add(k)
        out.append({"value": v, "label": str(s.get("label") or v), "hex": s.get("hex") or "#888888"})
    return out


def norm_for_match(v) -> str:
    """JS _normForMatch: Steuerzeichen -> Leerzeichen, Whitespace kollabieren, trim, lowercase."""
    s = "" if v is None else str(v)
    s = re.sub(r"[\u0000-\u001F\u007F-\u009F]", " ", s)
    s = re.sub(r"\s+", " ", s).strip().lower()
    return s


def find_status_for_value(val):
    """JS _findStatusForValue: null/leer -> None; sonst normalisierter Vergleich."""
    if val is None or val == "":
        return None
    sv = norm_for_match(val)
    if not sv:
        return None
    for s in effective_statuses():
        if norm_for_match(s["value"]) == sv:
            return s
    return None


# ── Kategorisierung ──────────────────────────────────────────────────────
def _eq(a, b): return abs(a - b) < EPSILON
def _lt(a, b): return a < b - EPSILON
def _gt(a, b): return a > b + EPSILON


def _init_cat_with_status() -> dict:
    cat = {"bestand": [], "already_built": [], "current_build": [],
           "current_demolish": [], "hidden": [], "unclassified": []}
    for s in effective_statuses():
        cat[status_cat_key(s["value"])] = []
    return cat


def _push_with_status_override(cat: dict, bucket: str, elem, info: dict) -> None:
    """hidden bleibt hidden; sonst ueberlagert ein passender Status die Phasenfarbe."""
    if bucket == "hidden":
        cat["hidden"].append(info)
        return
    sm = find_status_for_value(getattr(elem, "status", None))
    if sm:
        key = status_cat_key(sm["value"])
        cat.setdefault(key, []).append(info)
        return
    cat[bucket].append(info)


def categorize_elements(data, phase, is_bestand, is_endzustand, skip_uncl=False) -> dict:
    """JS categorizeElements — Einzelphase (is_endzustand wird mit phase=999999 aufgerufen)."""
    cat = _init_cat_with_status()
    for elem in data:
        bp, rp = elem.bauphase, elem.rueckbauphase
        info = {"global_id": elem.global_id, "ifc_type": elem.ifc_type}
        bucket = None
        if not elem.has_phase_info:
            bucket = "hidden" if skip_uncl else "unclassified"
        elif is_bestand:
            bucket = "bestand" if _eq(bp, 0) else "hidden"
        elif is_endzustand:
            if _gt(rp, 0):
                bucket = "hidden"
            elif _gt(bp, 0):
                bucket = "already_built"
            else:
                bucket = "bestand"
        else:
            if _gt(bp, phase):
                bucket = "hidden"
            elif _gt(rp, 0) and _lt(rp, phase):
                bucket = "hidden"
            elif _gt(bp, 0) and _eq(bp, phase):
                bucket = "current_build"
            elif _gt(rp, 0) and _eq(rp, phase):
                bucket = "current_demolish"
            elif _gt(bp, 0) and _lt(bp, phase) and (_eq(rp, 0) or _gt(rp, phase)):
                bucket = "already_built"
            elif _eq(bp, 0) and (_eq(rp, 0) or _gt(rp, phase)):
                bucket = "bestand"
        if bucket:
            _push_with_status_override(cat, bucket, elem, info)
    return cat


def categorize_for_phase_group(elements, group: dict, skip_uncl=False) -> dict:
    """JS categorizeForPhaseGroup — inkl. verketteter Gruppen (Range-Logik)."""
    phases = group["phases"]
    if len(phases) == 1:
        p = phases[0]
        is_end = p == "Endzustand"
        is_best = (not is_end) and isinstance(p, (int, float)) and abs(p) < EPSILON
        return categorize_elements(elements, 999999 if is_end else p, is_best, is_end, skip_uncl)
    num_phases = [p for p in phases if isinstance(p, (int, float))]
    phase_max = max(num_phases)
    phase_min = min(num_phases)

    def in_set(v):
        return any(abs(v - p) < EPSILON for p in num_phases)

    cat = _init_cat_with_status()
    for elem in elements:
        bp, rp = elem.bauphase, elem.rueckbauphase
        info = {"global_id": elem.global_id, "ifc_type": elem.ifc_type}
        bucket = None
        if not elem.has_phase_info:
            bucket = "hidden" if skip_uncl else "unclassified"
        elif _gt(bp, phase_max):
            bucket = "hidden"
        elif _gt(rp, 0) and _lt(rp, phase_min):
            bucket = "hidden"
        elif _gt(rp, 0) and not _gt(rp, phase_max) and not in_set(rp):
            bucket = "hidden"
        elif _gt(bp, 0) and in_set(bp):
            bucket = "current_build"
        elif _gt(rp, 0) and in_set(rp):
            bucket = "current_demolish"
        elif _gt(bp, 0) and _lt(bp, phase_max) and (_eq(rp, 0) or _gt(rp, phase_max)):
            bucket = "already_built"
        elif _eq(bp, 0) and (_eq(rp, 0) or _gt(rp, phase_max)):
            bucket = "bestand"
        if bucket:
            _push_with_status_override(cat, bucket, elem, info)
    return cat


# ── SmartView-Farben (R,G,B,A int) aus THEME ─────────────────────────────
def sv_color(cat_key: str) -> list[int]:
    """[R,G,B,255] wie im SmartView-Export (grau 153 / dunkelgrau 85 / rot 255,0,0 / gelb 255,249,10)."""
    theme = THEME[cat_key]
    rgb = theme["rgb"]
    alpha = 0x80 if cat_key == "current_demolish" else 0xFF
    return [round(rgb[0] * 255), round(rgb[1] * 255), round(rgb[2] * 255), alpha]


def bcf_color(cat_key: str) -> str:
    return THEME[cat_key]["bcf"]


def status_sv_color(s: dict) -> list[int]:
    return rgb_to_int_arr(hex_to_rgb(s["hex"])) + [255]


def status_bcf_color(s: dict) -> str:
    return hex_to_bcf(s["hex"])
