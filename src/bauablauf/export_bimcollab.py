"""BIMcollab-Exporte: SmartViews (.bcsv) und Clash Rules (.bcr).

1:1-Port aus dem HTML-Tool V2.0.1 (_doSmartview Z. 2996-3210, _doBCR Z. 3437-3640).
bcsv: LF-Zeilenumbrueche.  bcr: CRLF (von BIMcollab so verlangt).
"""
from __future__ import annotations

import math
from datetime import datetime, timezone

from .util import uuid4, esc_xml, js_str, log
from . import phases as _ph
from .phases import fmt_phase_label
from .categorize import THEME, effective_statuses, status_sv_color

SET_TITLE = "UC_Modellbasierte_Planung_Bauablauf"   # im HTML hartkodiert


def now_str() -> str:
    """JS: new Date().toISOString().replace(/\\.\\d+Z$/,'') -> UTC ohne Millis/Z."""
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S")


def _status_rule(indent: str, status_value: str, action: str, color, src: dict, str_cond="StringEquals") -> str:
    """JS writeStatusRule (StringValue-Regel fuer Status-Matching)."""
    t = (src or {}).get("type", "pset")
    if t == "pset":
        ifc_type, prop_name = "Any", (src.get("propertyName") or "Status")
        prop_set, prop_type = (src.get("psetName") or "CH_Ing_Uebergeordnet"), "PropertySet"
    elif t == "name":
        ifc_type, prop_name, prop_set, prop_type = "Any", "Name", "Summary", "Summary"
    else:  # ifcClass
        ifc_type = str(status_value).upper()
        prop_name, prop_set, prop_type = "GUID", "Summary", "Summary"
        str_cond, status_value = "StringIsDefined", ""
    l = indent + "<RULE>"
    l += f"<IFCTYPE>{esc_xml(ifc_type)}</IFCTYPE>"
    l += (f"<PROPERTY><NAME>{esc_xml(prop_name)}</NAME><PROPERTYSETNAME>{esc_xml(prop_set)}</PROPERTYSETNAME>"
          f"<TYPE>{prop_type}</TYPE><VALUETYPE>StringValue</VALUETYPE><UNIT>None</UNIT></PROPERTY>")
    l += f"<CONDITION><TYPE>{str_cond}</TYPE><VALUE>{esc_xml(status_value)}</VALUE></CONDITION>"
    l += f"<ACTION><TYPE>{action}</TYPE>"
    if color:
        l += f"<R>{color[0]}</R><G>{color[1]}</G><B>{color[2]}</B><A>{color[3]}</A>"
    l += "</ACTION></RULE>"
    return l


def _sv_rule(prop, pset, cond, val, action, color, string_value=False) -> str:
    """JS writeSmartviewRule / writeSmartviewRuleStr — eine Zeile, Indent 20 Spaces."""
    vt = "StringValue" if string_value else "DoubleValue"
    if string_value:
        prop, pset, val = esc_xml(prop), esc_xml(pset), esc_xml(val)
    l = '                    <RULE><IFCTYPE>Any</IFCTYPE><PROPERTY>'
    l += f"<NAME>{prop}</NAME><PROPERTYSETNAME>{pset}</PROPERTYSETNAME>"
    l += f'<TYPE>PropertySet</TYPE><VALUETYPE>{vt}</VALUETYPE><UNIT>None</UNIT></PROPERTY>'
    l += f"<CONDITION><TYPE>{cond}</TYPE><VALUE>{val}</VALUE></CONDITION>"
    l += f"<ACTION><TYPE>{action}</TYPE>"
    if color:
        l += f"<R>{color[0]}</R><G>{color[1]}</G><B>{color[2]}</B><A>{color[3]}</A>"
    l += "</ACTION></RULE>"
    return l


GRAY = [153, 153, 153, 255]
DKGRAY = [85, 85, 85, 255]
RED = [255, 0, 0, 255]
YEL = [255, 249, 10, 255]
ZERO = "0.00000000000"


def _group_rules_sv(group, bau_props, rueck_props, valid_demo, status_src):
    """Regeln einer Gruppe im numerischen Modus (JS _doSmartview)."""
    rules = []
    num_phases = [p for p in group["phases"] if isinstance(p, (int, float))]
    is_best = group.get("isBest")
    is_end = group.get("isEnd")
    phase_max = 999999 if is_end else (0 if is_best else (max(num_phases) if num_phases else 0))
    phase_min = 0 if is_best else (min(num_phases) if num_phases else 0)

    if _ph.PHASE_DATE.get("active"):
        rules.extend(_date_group_rules_sv(group, bau_props, rueck_props, valid_demo))
    elif is_best:
        for bp in bau_props:
            rules.append(_sv_rule(bp[1], bp[0], "Equals", 0, "AddSetColored", GRAY))
    elif is_end:
        for bp in bau_props:
            for rp in rueck_props:
                rules.append(_sv_rule(bp[1], bp[0], "Equals", ZERO, "And...", GRAY))
                rules.append(_sv_rule(rp[1], rp[0], "Equals", ZERO, "AddSetColored", GRAY))
        for bp in bau_props:
            rules.append(_sv_rule(bp[1], bp[0], "Greater", ZERO, "AddSetColored", DKGRAY))
        for rp in rueck_props:
            rules.append(_sv_rule(rp[1], rp[0], "Greater", ZERO, "Remove", None))
    else:
        # Bestand: bp=0 AND (rp=0 OR rp>phaseMax)
        for bp in bau_props:
            for rp in rueck_props:
                rules.append(_sv_rule(bp[1], bp[0], "Equals", ZERO, "And...", GRAY))
                rules.append(_sv_rule(rp[1], rp[0], "Equals", ZERO, "AddSetColored", GRAY))
                rules.append(_sv_rule(bp[1], bp[0], "Equals", ZERO, "And...", GRAY))
                rules.append(_sv_rule(rp[1], rp[0], "Greater", js_str(phase_max), "AddSetColored", GRAY))
        # Bereits gebaut: 0 < bp < phaseMax
        for bp in bau_props:
            rules.append(_sv_rule(bp[1], bp[0], "Less", js_str(phase_max), "And...", None))
            rules.append(_sv_rule(bp[1], bp[0], "Greater", ZERO, "AddSetColored", DKGRAY))
        # Aktuelle Erstellung: bp == pv fuer jede Sub-Phase
        for bp in bau_props:
            for pv in num_phases:
                rules.append(_sv_rule(bp[1], bp[0], "Equals", js_str(pv), "AddSetColored", RED))
        # Aktueller Abbruch: rp == pv -> gelb + transparent
        for rp in rueck_props:
            for pv in num_phases:
                rules.append(_sv_rule(rp[1], rp[0], "Equals", js_str(pv), "AddSetColored", YEL))
                rules.append(_sv_rule(rp[1], rp[0], "Equals", js_str(pv), "SetTransparent", None))
        # Bereits abgebrochen: 0 < rp < phaseMin -> Remove
        for rp in rueck_props:
            rules.append(_sv_rule(rp[1], rp[0], "Less", js_str(phase_min), "And...", None))
            rules.append(_sv_rule(rp[1], rp[0], "NotEquals", ZERO, "Remove", None))
        # Abbruch in Luecken zwischen Sub-Phasen (nur verkettete Gruppen)
        if len(num_phases) > 1:
            for rp in rueck_props:
                rules.append(_sv_rule(rp[1], rp[0], "Greater", ZERO, "And...", None))
                rules.append(_sv_rule(rp[1], rp[0], "Less", js_str(phase_max), "And...", None))
                for k, pv in enumerate(num_phases):
                    action = "Remove" if k == len(num_phases) - 1 else "And..."
                    rules.append(_sv_rule(rp[1], rp[0], "NotEquals", js_str(pv), action, None))
    # Status-Regeln NACH allen Phasenregeln (SetColored ueberlagert, blendet nicht ein)
    for s in effective_statuses():
        rules.append(_status_rule("                    ", s["value"], "SetColored",
                                  status_sv_color(s), status_src, str_cond="Is"))
    return rules


def _date_group_rules_sv(group, bau_props, rueck_props, valid_demo):
    """JS _emitDateGroupRulesSV — StringEquals-Regeln auf die rohen IfcDateTime-Strings."""
    rules = []
    raws_of = lambda o: _ph.PHASE_DATE["ordToRaws"].get(o, [])
    max_ord = len(_ph.PHASE_DATE["info"])
    is_demo = lambda o: (valid_demo is None) or (o in valid_demo)

    def built(upto_ord):
        for o in range(0, upto_ord + 1):
            col = GRAY if o == 0 else DKGRAY
            for raw in raws_of(o):
                for bp in bau_props:
                    rules.append(_sv_rule(bp[1], bp[0], "StringEquals", raw, "AddSetColored", col, string_value=True))

    if group.get("isBest"):
        for raw in raws_of(0):
            for bp in bau_props:
                rules.append(_sv_rule(bp[1], bp[0], "StringEquals", raw, "AddSetColored", GRAY, string_value=True))
        return rules
    if group.get("isEnd"):
        built(max_ord)
        for o in range(1, max_ord + 1):
            if not is_demo(o):
                continue
            for raw in raws_of(o):
                for rp in rueck_props:
                    rules.append(_sv_rule(rp[1], rp[0], "StringEquals", raw, "Remove", None, string_value=True))
        return rules
    num_phases = [p for p in group["phases"] if isinstance(p, (int, float))]
    if not num_phases:
        return rules
    phase_max = int(max(num_phases))   # Ordnungszahlen sind ganzzahlig
    phase_min = int(min(num_phases))
    built(phase_max)
    for o in range(1, phase_min):
        if not is_demo(o):
            continue
        for raw in raws_of(o):
            for rp in rueck_props:
                rules.append(_sv_rule(rp[1], rp[0], "StringEquals", raw, "Remove", None, string_value=True))
    for pv in num_phases:
        for raw in raws_of(int(pv)):
            for bp in bau_props:
                rules.append(_sv_rule(bp[1], bp[0], "StringEquals", raw, "AddSetColored", RED, string_value=True))
    for pv in num_phases:
        if not is_demo(int(pv)):
            continue
        for raw in raws_of(int(pv)):
            for rp in rueck_props:
                rules.append(_sv_rule(rp[1], rp[0], "StringEquals", raw, "AddSetColored", YEL, string_value=True))
                rules.append(_sv_rule(rp[1], rp[0], "StringEquals", raw, "SetTransparent", None, string_value=True))
    return rules


def export_bcsv(path: str, groups: list, bau_props: list, rueck_props: list,
                user: str, valid_demo=None, status_src=None) -> None:
    """Schreibt <pfx>_Smartviews.bcsv (LF)."""
    now = now_str()
    w = []
    w.append('<?xml version="1.0"?>')
    w.append("<bimcollabsmartviewfile>")
    w.append("    <version>6</version>")
    w.append("    <applicationversion>Win - Version: 9.2 (build 9.2.12.0)</applicationversion>")
    w.append("</bimcollabsmartviewfile>")
    w.append("<SMARTVIEWSETS>")
    w.append("    <SMARTVIEWSET>")
    w.append(f"        <TITLE>{SET_TITLE}</TITLE>")
    w.append(f"        <DESCRIPTION>{SET_TITLE}</DESCRIPTION>")
    w.append(f"        <GUID>{uuid4()}</GUID>")
    w.append(f"        <MODIFICATIONDATE>{now}</MODIFICATIONDATE>")
    w.append("        <SMARTVIEWS>")
    for group in groups:
        w.append("            <SMARTVIEW>")
        w.append(f"                <TITLE>Bauablauf {group['label']}</TITLE>")
        w.append("                <DESCRIPTION></DESCRIPTION>")
        w.append(f"                <CREATOR>{user}</CREATOR>")
        w.append(f"                <CREATIONDATE>{now}</CREATIONDATE>")
        w.append(f"                <MODIFIER>{user}</MODIFIER>")
        w.append(f"                <MODIFICATIONDATE>{now}</MODIFICATIONDATE>")
        w.append(f"                <GUID>{uuid4()}</GUID>")
        w.append("                <RULES>")
        w.extend(_group_rules_sv(group, bau_props, rueck_props, valid_demo, status_src))
        w.append("                </RULES>")
        w.append("                <INFORMATIONTAKEOFF><PROPERTYSETNAME>None</PROPERTYSETNAME><PROPERTYNAME>None</PROPERTYNAME><OPERATION>0</OPERATION></INFORMATIONTAKEOFF>")
        w.append("                <EXPLODEMODE>KeepParentsAndChildren</EXPLODEMODE>")
        w.append("            </SMARTVIEW>")
    w.append("        </SMARTVIEWS>")
    w.append("    </SMARTVIEWSET>")
    w.append("</SMARTVIEWSETS>")
    with open(path, "w", encoding="utf-8", newline="") as fh:
        fh.write("\n".join(w) + "\n")
    log(f"SmartView-Export: {path} ({len(groups)} SmartViews)", "ok")


# ── BCR (Clash Rules, CRLF) ──────────────────────────────────────────────
def _fmt_val(v) -> str:
    return f"{float(v):.11f}"


def _bcr_rule(d, prop, pset, cond, val, action, string_value=False) -> list[str]:
    """JS writeRule/writeRuleStr — mehrzeiliger RULE-Block."""
    p = d + "    "
    vt = "StringValue" if string_value else "DoubleValue"
    if string_value:
        val = esc_xml(val)
    return [
        d + "<RULE>",
        p + "<IFCTYPE>Any</IFCTYPE>",
        p + "<PROPERTY>",
        p + f"    <NAME>{esc_xml(prop)}</NAME>",
        p + f"    <PROPERTYSETNAME>{esc_xml(pset)}</PROPERTYSETNAME>",
        p + "    <TYPE>PropertySet</TYPE>",
        p + f"    <VALUETYPE>{vt}</VALUETYPE>",
        p + "    <UNIT>None</UNIT>",
        p + "</PROPERTY>",
        p + "<CONDITION>",
        p + f"    <TYPE>{cond}</TYPE>",
        p + f"    <VALUE>{val}</VALUE>",
        p + "</CONDITION>",
        p + "<ACTION>",
        p + f"    <TYPE>{action}</TYPE>",
        p + "</ACTION>",
        d + "</RULE>",
    ]


_GUID_ADD_RULE = [
    "{r}<RULE>",
    "{ri}<IFCTYPE>Any</IFCTYPE>",
    "{ri}<PROPERTY>",
    "{rp}<NAME>GUID</NAME>",
    "{rp}<PROPERTYSETNAME>Summary</PROPERTYSETNAME>",
    "{rp}<TYPE>Summary</TYPE>",
    "{rp}<VALUETYPE>StringValue</VALUETYPE>",
    "{rp}<UNIT>None</UNIT>",
    "{ri}</PROPERTY>",
    "{ri}<CONDITION>",
    "{rp}<TYPE>StringIsDefined</TYPE>",
    "{rp}<VALUE></VALUE>",
    "{ri}</CONDITION>",
    "{ri}<ACTION>",
    "{rp}<TYPE>Add</TYPE>",
    "{ri}</ACTION>",
    "{r}</RULE>",
]


def _bcr_smartview(d, phase, bau_props, rueck_props, valid_demo, status_src) -> list[str]:
    """JS writeSmartview (BCR-intern): Add-alle + Remove-Regeln + Status-Add."""
    p = d + "    "
    r = p + "    "
    ri = r + "    "
    rp = ri + "    "
    lines = [d + "<SMARTVIEW>", p + "<TITLE></TITLE>", p + "<DESCRIPTION></DESCRIPTION>",
             p + "<CREATOR></CREATOR>", p + f"<CREATIONDATE>{now_str()}</CREATIONDATE>",
             p + "<MODIFIER></MODIFIER>", p + f"<MODIFICATIONDATE>{now_str()}</MODIFICATIONDATE>",
             p + f"<GUID>{uuid4()}</GUID>", p + "<RULES>"]
    for tpl in _GUID_ADD_RULE:
        lines.append(tpl.format(r=r, ri=ri, rp=rp))
    if _ph.PHASE_DATE.get("active"):
        mo = len(_ph.PHASE_DATE["info"])
        rw = lambda o: _ph.PHASE_DATE["ordToRaws"].get(o, [])
        for o in range(int(phase) + 1, mo + 1):
            for raw in rw(o):
                for bp in bau_props:
                    lines.extend(_bcr_rule(r, bp[1], bp[0], "StringEquals", raw, "Remove", string_value=True))
        for o in range(1, int(phase) + 1):
            if valid_demo is not None and o not in valid_demo:
                continue
            for raw in rw(o):
                for rp_ in rueck_props:
                    lines.extend(_bcr_rule(r, rp_[1], rp_[0], "StringEquals", raw, "Remove", string_value=True))
        for raw in rw(0):
            for bp in bau_props:
                lines.extend(_bcr_rule(r, bp[1], bp[0], "StringEquals", raw, "Remove", string_value=True))
    else:
        for bp in bau_props:
            lines.extend(_bcr_rule(r, bp[1], bp[0], "Greater", _fmt_val(phase), "Remove"))
        for rp_ in rueck_props:
            lines.extend(_bcr_rule(r, rp_[1], rp_[0], "LessEqual", _fmt_val(phase), "And..."))
            lines.extend(_bcr_rule(r, rp_[1], rp_[0], "Greater", _fmt_val(0), "Remove"))
        for bp in bau_props:
            for rp_ in rueck_props:
                lines.extend(_bcr_rule(r, bp[1], bp[0], "Equals", _fmt_val(0), "And..."))
                lines.extend(_bcr_rule(r, rp_[1], rp_[0], "Equals", _fmt_val(0), "Remove"))
    for s in effective_statuses():
        lines.append(_status_rule(r, s["value"], "Add", None, status_src, str_cond="StringEquals"))
    lines += [p + "</RULES>", p + "<INFORMATIONTAKEOFF>",
              p + "    <PROPERTYSETNAME>None</PROPERTYSETNAME>",
              p + "    <PROPERTYNAME>None</PROPERTYNAME>",
              p + "    <OPERATION>0</OPERATION>",
              p + "</INFORMATIONTAKEOFF>",
              p + "<EXPLODEMODE>KeepParentsAndChildren</EXPLODEMODE>",
              d + "</SMARTVIEW>"]
    return lines


def export_bcr(path: str, groups: list, bau_props: list, rueck_props: list,
               valid_demo=None, status_src=None) -> None:
    """Schreibt <pfx>_ClashRules.bcr (CRLF). Bestand/Endzustand werden uebersprungen."""
    now = now_str()
    w = []
    w.append('<?xml version="1.0"?>')
    w.append("<bimcollabclashrulefile>")
    w.append("    <version>7</version>")
    w.append("    <applicationversion>Win - Version: 9.7 (build 9.7.34.0)</applicationversion>")
    w.append("</bimcollabclashrulefile>")
    w.append("")
    w.append("<CLASHRULESETS>")
    w.append("    <CLASHRULESET>")
    w.append(f"        <TITLE>{SET_TITLE}</TITLE>")
    w.append("        <DESCRIPTION></DESCRIPTION>")
    w.append(f"        <GUID>{uuid4()}</GUID>")
    w.append(f"        <MODIFICATIONDATE>{now}</MODIFICATIONDATE>")
    w.append("        <CLASHRULES>")
    count = 0
    for group in groups:
        if group.get("isBest") or group.get("isEnd"):
            continue
        num_phases = [p for p in group["phases"] if isinstance(p, (int, float))]
        if not num_phases:
            continue
        phase = max(num_phases)
        count += 1
        w.append("            <CLASHRULE>")
        w.append(f"                <TITLE>{esc_xml(group['label'])}</TITLE>")
        w.append("                <DESCRIPTION></DESCRIPTION>")
        w.append("                <CREATOR></CREATOR>")
        w.append(f"                <CREATIONDATE>{now}</CREATIONDATE>")
        w.append("                <MODIFIER></MODIFIER>")
        w.append(f"                <MODIFICATIONDATE>{now}</MODIFICATIONDATE>")
        w.append(f"                <GUID>{uuid4()}</GUID>")
        w.append("                <SOURCESET>")
        w.extend(_bcr_smartview("                    ", phase, bau_props, rueck_props, valid_demo, status_src))
        w.append("                </SOURCESET>")
        w.append("                <TARGETSET>")
        w.extend(_bcr_smartview("                    ", phase, bau_props, rueck_props, valid_demo, status_src))
        w.append("                </TARGETSET>")
        w.append("                <CLASHTYPE>true</CLASHTYPE>")
        w.append("                <DUPLICATETYPE>true</DUPLICATETYPE>")
        w.append("                <DISTANCETYPE>false</DISTANCETYPE>")
        w.append("                <MINIMUMDISTANCE>0</MINIMUMDISTANCE>")
        w.append("                <PENETRATIONDEPTHTOLERANCEENABLED>false</PENETRATIONDEPTHTOLERANCEENABLED>")
        w.append("                <PENETRATIONDEPTHTOLERANCE>0</PENETRATIONDEPTHTOLERANCE>")
        w.append("                <PENETRATIONDEPTHTOLERANCEUSESHORTEST>true</PENETRATIONDEPTHTOLERANCEUSESHORTEST>")
        w.append("                <VOLUMETOLERANCEENABLED>true</VOLUMETOLERANCEENABLED>")
        w.append("                <VOLUMETOLERANCE>0.02</VOLUMETOLERANCE>")
        w.append("                <CLASHSAMEMODEL>true</CLASHSAMEMODEL>")
        w.append("                <CLASHSAMESYSTEM>false</CLASHSAMESYSTEM>")
        w.append("                <CLASHSUBPARTS>false</CLASHSUBPARTS>")
        w.append("            </CLASHRULE>")
    w.append("        </CLASHRULES>")
    w.append("    </CLASHRULESET>")
    w.append("</CLASHRULESETS>")
    with open(path, "w", encoding="utf-8", newline="") as fh:
        fh.write("\r\n".join(w) + "\r\n")
    log(f"Clash-Rule-Export: {path} ({count} Clash Rules)", "ok")
