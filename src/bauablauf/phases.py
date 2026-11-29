"""Phasen-Logik (Port aus dem HTML-Tool V2.0.1, Zeilen 7111-7262, 6270-6520, 4339-4400).

Enthaelt: PHASE_PARSE / PHASE_MANUAL / PHASE_DATE / PHASE_OFFSET / PHASE_CHAIN_STEP,
_coercePhaseVal, _parsePhaseString, _detectDateMode, _applyDatePhaseDurations,
buildPhaseConfig, getExportPhaseGroups, Phasen-Keys/Labels.
"""
from __future__ import annotations

import math
import re
from dataclasses import dataclass, field

from .util import (EPSILON, num_from_string, parse_ifc_date, norm_date_key,
                   fmt_date_short, PHASE_DATE_BESTAND_BEFORE, js_str)

# ── Globale Konfiguration (entspricht den JS-Globals) ───────────────────
PHASE_PARSE = {"mode": "separator", "separator": ",", "trimStart": 0, "trimEnd": 0,
               "regexPattern": "", "regexFlags": "g", "regexReplace": ""}
PHASE_MANUAL: dict[str, float] = {}          # rohwert(String) -> Phasen-Nummer
PHASE_DATE = {"active": False, "order": {}, "info": [], "byOrdinal": {}, "ordToRaws": {}}
PHASE_OFFSET = {"global": 0.0, "perPhase": {}}   # perPhase: {"<rohwert>": offset}
PHASE_CHAIN_STEP = 0.0                        # 0 = aus

# Mini-I18N fuer Phasen-/Kategorie-Bezeichnungen (wie I18N-Kurzschluessel im HTML)
I18N_LABELS = {
    "de": {"phase.phase": "Phase", "phase.bestand": "Bestand", "phase.endzustand": "Endzustand",
           "cat.bestand": "Bestand", "cat.already_built": "Baubestand", "cat.current_build": "In Erstellung",
           "cat.current_demolish": "Abbruch", "cat.hidden": "Ausgeblendet",
           "cat.unclassified": "Ohne Phaseninformation"},
    "en": {"phase.phase": "Phase", "phase.bestand": "Existing", "phase.endzustand": "Final state",
           "cat.bestand": "Existing", "cat.already_built": "Already built", "cat.current_build": "Under construction",
           "cat.current_demolish": "Demolition", "cat.hidden": "Hidden", "cat.unclassified": "No phase info"},
    "fr": {"phase.phase": "Phase", "phase.bestand": "Existant", "phase.endzustand": "État final",
           "cat.bestand": "Existant", "cat.already_built": "Déjà construit", "cat.current_build": "En construction",
           "cat.current_demolish": "Démolition", "cat.hidden": "Masqué", "cat.unclassified": "Sans info de phase"},
    "it": {"phase.phase": "Fase", "phase.bestand": "Esistente", "phase.endzustand": "Stato finale",
           "cat.bestand": "Esistente", "cat.already_built": "Già costruito", "cat.current_build": "In costruzione",
           "cat.current_demolish": "Demolizione", "cat.hidden": "Nascosto", "cat.unclassified": "Senza info fase"},
}
APP_LANG = "de"


def t_label(key: str) -> str:
    return I18N_LABELS.get(APP_LANG, I18N_LABELS["de"]).get(key, key)


# ── Phasen-Wert konvertieren ─────────────────────────────────────────────
def parse_phase_string(s) -> float | None:
    """JS _parsePhaseString: trim/regex-Praefix je nach PHASE_PARSE.mode, dann Zahl extrahieren."""
    if s is None:
        return None
    s = str(s)
    mode = PHASE_PARSE.get("mode", "separator")
    sep = PHASE_PARSE.get("separator") or ","
    work = s
    if mode == "trim":
        a = max(0, int(PHASE_PARSE.get("trimStart") or 0))
        b = max(0, int(PHASE_PARSE.get("trimEnd") or 0))
        end = max(a, len(s) - b) if b > 0 else len(s)
        work = s[a:end]
    elif mode == "regex":
        pattern = PHASE_PARSE.get("regexPattern") or ""
        if pattern:
            try:
                flags = 0
                fl = PHASE_PARSE.get("regexFlags") or "g"
                if "i" in fl:
                    flags |= re.IGNORECASE
                if "m" in fl:
                    flags |= re.MULTILINE
                if "s" in fl:
                    flags |= re.DOTALL
                repl = PHASE_PARSE.get("regexReplace")
                work = re.sub(pattern, repl if repl is not None else "", s, flags=flags)
            except re.error:
                work = s
    return num_from_string(work, sep)


def coerce_phase_val(v):
    """JS _coercePhaseVal — Prioritaet: 1) manuell, 2) Datumsmodus, 3) Zahl, 4) String-Parsing."""
    if v is None:
        return None
    # 1) manuelle Ueberschreibung (Key = Rohwert als String)
    mn = PHASE_MANUAL.get(str(v))
    if isinstance(mn, (int, float)) and not isinstance(mn, bool) and math.isfinite(mn):
        return float(mn)
    # 2) Datumsmodus
    if PHASE_DATE.get("active"):
        dk = norm_date_key(v)
        if dk is not None and dk in PHASE_DATE["order"]:
            return float(PHASE_DATE["order"][dk])
        ts = parse_ifc_date(v)
        if ts is not None:
            return 0.0 if ts < PHASE_DATE_BESTAND_BEFORE else None
        if not isinstance(v, (int, float)) and not re.match(r"^-?\d", str(v).strip()):
            return None
    # 3) Zahl
    if isinstance(v, bool):
        return None
    if isinstance(v, (int, float)):
        return float(v) if math.isfinite(v) else None
    # 4) String
    return parse_phase_string(v)


# ── Datumserkennung (JS _detectDateMode) ─────────────────────────────────
def detect_date_mode(merged_typed: dict) -> bool:
    """merged_typed: {raw: {"count": int, "type": str}} ueber alle Dateien.

    Aktiv wenn: Typ IFC(DATETIME|DATE) vorhanden UND mind. 1 parsebar ODER
    mind. 2 parsebar UND parsebar >= 60% aller Rohwerte. Fuellt PHASE_DATE.
    """
    global PHASE_DATE
    PHASE_DATE = {"active": False, "order": {}, "info": [], "byOrdinal": {}, "ordToRaws": {}}
    if not merged_typed:
        return False
    any_typed_date = any((i.get("type") or "").upper() in ("IFCDATETIME", "IFCDATE") or
                         re.match(r"^IFC(DATETIME|DATE)$", (i.get("type") or "").upper())
                         for i in merged_typed.values())
    dated = []
    for raw in merged_typed:
        ts = parse_ifc_date(raw)
        if ts is not None:
            dated.append((raw, ts))
    total = len(merged_typed)
    date_like = len(dated)
    if not ((any_typed_date and date_like > 0) or (date_like >= 2 and date_like >= total * 0.6)):
        return False
    dated.sort(key=lambda x: x[1])
    min_ts = dated[0][1]

    def is_bestand(raw, ts):
        if PHASE_MANUAL.get(raw) == 0:
            return True
        if ts == min_ts:
            return True
        return ts < PHASE_DATE_BESTAND_BEFORE

    order, by_ordinal, ord_to_raws, info = {}, {}, {}, []

    def add_raw(o, raw):
        ord_to_raws.setdefault(o, []).append(raw)

    ord_nr = 0
    last_ts = None
    for raw, ts in dated:
        if is_bestand(raw, ts):
            order[str(ts)] = 0
            add_raw(0, raw)
            if 0 not in by_ordinal:
                by_ordinal[0] = {"ts": ts, "dateStr": fmt_date_short(ts)}
        else:
            if last_ts is None or ts != last_ts:
                ord_nr += 1
                last_ts = ts
                by_ordinal[ord_nr] = {"ts": ts, "dateStr": fmt_date_short(ts)}
                info.append({"ord": ord_nr, "ts": ts, "label": fmt_date_short(ts)})
            order[str(ts)] = ord_nr
            add_raw(ord_nr, raw)
    PHASE_DATE = {"active": True, "order": order, "info": info,
                  "byOrdinal": by_ordinal, "ordToRaws": ord_to_raws}
    return True


def apply_date_phase_durations(annotations: dict) -> None:
    """JS _applyDatePhaseDurations: Dauern (Tage, 2 Dez.) aus Datumsabstaenden in annotations."""
    if not PHASE_DATE.get("active") or not PHASE_DATE["info"]:
        return
    info = sorted(PHASE_DATE["info"], key=lambda x: x["ord"])
    for i, cur in enumerate(info):
        nxt = info[i + 1] if i + 1 < len(info) else None
        key = phase_key(cur["ord"])
        ann = dict(annotations.get(key) or {})
        if nxt is not None:
            ann["durationDays"] = max(0.0, round((nxt["ts"] - cur["ts"]) / 86400000 * 100) / 100)
        if not ann.get("description"):
            ann["description"] = cur["label"]
        annotations[key] = ann


# ── Phasen-Keys / Labels ─────────────────────────────────────────────────
def phase_key(phase_value) -> str:
    """JS _phaseKey: 'Bestand' | 'Phase <n>' | 'Endzustand'."""
    if phase_value == "Endzustand":
        return "Endzustand"
    if isinstance(phase_value, (int, float)) and abs(phase_value) < EPSILON:
        return "Bestand"
    return f"Phase {js_str(phase_value) if isinstance(phase_value, (int, float)) else phase_value}"


def phase_display_num(p) -> float:
    """JS _phaseDisplayNum: Wert + globaler + pro-Phase-Offset."""
    v = float(p) + PHASE_OFFSET["global"] + (PHASE_OFFSET["perPhase"].get(str(p)) or 0.0)
    if abs(v - round(v)) < 1e-9:
        return float(round(v))
    return v


def phase_date_label(p):
    if PHASE_DATE.get("active"):
        o = PHASE_DATE["byOrdinal"].get(p)
        if o:
            return o["dateStr"]
    return None


def phase_key_label(key: str):
    if PHASE_DATE.get("active"):
        m = re.match(r"^Phase (.+)$", str(key))
        if m:
            o = PHASE_DATE["byOrdinal"].get(m.group(1))
            if o and o.get("dateStr"):
                return o["dateStr"]
    return None


def fmt_phase_label(p) -> str:
    """JS _fmtPhaseLabel (lokalisiert)."""
    if p == "Endzustand":
        return t_label("phase.endzustand")
    if isinstance(p, (int, float)) and abs(p) < EPSILON:
        return t_label("phase.bestand")
    dl = phase_date_label(p)
    if dl:
        return dl
    return f"{t_label('phase.phase')} {js_str(phase_display_num(p))}"


# ── Phasen-Konfiguration / Gruppen (JS buildPhaseConfig, getExportPhaseGroups) ──
@dataclass
class PhaseCfg:
    value: float
    label: str
    checked: bool = True
    linkedToNext: bool = False


def build_phase_config(phases: list) -> list[PhaseCfg]:
    """JS buildPhaseConfig: 0 und 'Endzustand' werden ausgeschlossen."""
    cfg = []
    for p in phases:
        if p == "Endzustand":
            continue
        if isinstance(p, (int, float)) and abs(p) < EPSILON:
            continue
        cfg.append(PhaseCfg(value=float(p), label=js_str(phase_display_num(p))))
    recompute_chain_links(cfg)
    return cfg


def recompute_chain_links(cfg: list[PhaseCfg]) -> None:
    """JS _recomputeChainLinks: Auto-Verkettung ueber Bucket floor(v/step+1e-9)."""
    s = PHASE_CHAIN_STEP
    if s > 0 and not (PHASE_DATE.get("active")):
        bk = lambda v: math.floor(v / s + 1e-9)
        for i in range(len(cfg) - 1):
            cfg[i].linkedToNext = bk(cfg[i].value) == bk(cfg[i + 1].value)
        if cfg:
            cfg[-1].linkedToNext = False
    else:
        for c in cfg:
            c.linkedToNext = False


def get_export_phase_groups(cfg: list[PhaseCfg]) -> list[dict]:
    """JS getExportPhaseGroups: immer zuerst Bestand, dann Ketten, immer zuletzt Endzustand."""
    if not cfg:
        return []
    groups = [{"label": t_label("phase.bestand"), "phases": [0], "isEnd": False, "isBest": True}]
    i = 0
    while i < len(cfg):
        end = i
        while end < len(cfg) - 1 and cfg[end].linkedToNext:
            end += 1
        members = cfg[i:end + 1]
        if any(m.checked for m in members):
            values = [m.value for m in members if m.checked]
            num_vals = sorted(v for v in values if isinstance(v, (int, float)))
            if PHASE_DATE.get("active"):
                parts = []
                for v in num_vals:
                    o = PHASE_DATE["byOrdinal"].get(v)
                    parts.append(o["dateStr"] if o else js_str(v))
                label = parts[0] if len(parts) <= 1 else " + ".join(parts)
            else:
                if len(num_vals) <= 1:
                    label = f"{t_label('phase.phase')} {js_str(num_vals[0])}"
                elif len(num_vals) == 2:
                    label = f"{t_label('phase.phase')} {'+'.join(js_str(v) for v in num_vals)}"
                else:
                    label = f"{t_label('phase.phase')} {js_str(num_vals[0])}"
            groups.append({"label": label, "phases": values, "isEnd": False, "isBest": False})
        i = end + 1
    groups.append({"label": t_label("phase.endzustand"), "phases": ["Endzustand"], "isEnd": True, "isBest": False})
    return groups


def fallback_phase_groups(phase_values: list) -> list[dict]:
    """Fallback wie im HTML (keine Phase-Config): [0, ...phases, 'Endzustand'] einzeln."""
    raw = [0] + sorted(phase_values) + ["Endzustand"]
    return [{"label": fmt_phase_label(p),
             "phases": [p],
             "isBest": p == 0,
             "isEnd": p == "Endzustand"} for p in raw]


# ── Annotationen kombinieren (JS _combineAnnotations/_bcfTitleForGroup/_bcfDescriptionForGroup) ──
def group_phase_keys(group: dict) -> list[str]:
    if group.get("isBest"):
        return ["Bestand"]
    if group.get("isEnd"):
        return ["Endzustand"]
    return [phase_key(p) for p in group["phases"] if isinstance(p, (int, float)) and p > 0]


def combine_annotations(group: dict, annotations: dict) -> dict:
    keys = group_phase_keys(group)
    descriptions = []
    total = 0.0
    has_dur = False
    for k in keys:
        ann = annotations.get(k) or {}
        if ann.get("description"):
            descriptions.append({"key": k, "text": ann["description"]})
        dd = ann.get("durationDays")
        if dd is not None:
            try:
                f = float(dd)
                if math.isfinite(f) and f >= 0:
                    total += f
                    has_dur = True
            except (TypeError, ValueError):
                pass
    return {"keys": keys, "descriptions": descriptions,
            "totalDurationDays": total if has_dur else None}


def bcf_title_for_group(group: dict) -> str:
    if group.get("isBest"):
        return t_label("phase.bestand")
    if group.get("isEnd"):
        return t_label("phase.endzustand")
    nums = [p for p in group["phases"] if isinstance(p, (int, float)) and p > 0]
    if nums:
        return f"{t_label('phase.phase')} {js_str(min(nums))}"
    return group["label"]


def bcf_description_for_group(group: dict, annotations: dict) -> str:
    combined = combine_annotations(group, annotations)
    parts = []
    descs = ", ".join(d["text"] for d in combined["descriptions"])
    if descs:
        parts.append(descs)
    if combined["totalDurationDays"] is not None:
        parts.append(f"Dauer: {js_str(combined['totalDurationDays'])} Tage")
    return "\n\n".join(parts)
