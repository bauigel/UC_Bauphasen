"""Navisworks-Exporte: Searchsets (.xml) und TimeLiner-Aufgabenliste (.csv).

1:1-Port aus dem HTML-Tool V2.0.1 (_doNavisworksSearchsets Z. 3262-3360,
_doNavisworksTimeliner Z. 3380-3420)."""
from __future__ import annotations

import math
import re

from .util import uuid4, esc_xml, js_str, log
from .phases import coerce_phase_val

_NUMERIC_TYPE_RE = re.compile(r"REAL|INTEGER|NUMBER|MEASURE|COUNT|RATIO|PARAMETERVALUE|TIMESTAMP")


def _coerce_searchset_raw(raw: str, typ: str):
    """JS coerce: numerisch wenn Number(raw) gueltig und Typ numerisch/leer, sonst Rohwert."""
    if raw != "":
        try:
            n = float(raw.strip())
            is_num = math.isfinite(n) and (not typ or _NUMERIC_TYPE_RE.search(typ.upper()))
        except ValueError:
            n, is_num = None, False
        if is_num:
            return coerce_phase_val(n)
    return coerce_phase_val(raw)


def export_searchsets(path: str, combos: list, prefix: str, allowed: set | None,
                      valid_demo: set | None) -> None:
    """Schreibt <pfx>_Searchsets.xml (LF).

    combos: [{pset, prop, raws: {raw: type}}] (ueber alle Dateien aggregiert).
    """
    w = []
    w.append('<?xml version="1.0" encoding="UTF-8" ?>')
    w.append("")
    w.append('<exchange xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance" '
             'xsi:noNamespaceSchemaLocation="http://download.autodesk.com/us/navisworks/schemas/nw-exchange-12.0.xsd" '
             'units="m" filename="" filepath="">')
    w.append("  <selectionsets>")

    def emit(combos, prefix_name):
        multi = len(combos) > 1
        for c in combos:
            usable = []
            for raw, typ in c["raws"].items():
                num = _coerce_searchset_raw(raw, typ)
                if num is None or not math.isfinite(num) or num < 0:
                    continue
                if c.get("is_rueck") and valid_demo is not None and num not in valid_demo:
                    continue
                usable.append((raw, num))
            if allowed is not None:
                usable = [(raw, num) for raw, num in usable if num in allowed]
            usable.sort(key=lambda t: (t[1], t[0]))
            for raw, num in usable:
                name = f"{prefix_name} {raw}"
                if multi:
                    name += f" ({c['pset']}.{c['prop']})"
                w.append(f'    <selectionset name="{esc_xml(name)}" guid="{uuid4()}">')
                w.append('      <findspec mode="all" disjoint="0">')
                w.append("        <conditions>")
                w.append('          <condition test="equals" flags="0">')
                w.append("            <category>")
                w.append(f'              <name internal="lcatfconsumer_{esc_xml(c["pset"])}_tab">{esc_xml(c["pset"])}</name>')
                w.append("            </category>")
                w.append("            <property>")
                w.append(f'              <name internal="lcatfconsumer_parameter_{esc_xml(c["prop"])}">{esc_xml(c["prop"])}</name>')
                w.append("            </property>")
                w.append("            <value>")
                w.append(f'              <data type="wstring">{esc_xml(raw)}</data>')
                w.append("            </value>")
                w.append("          </condition>")
                w.append("        </conditions>")
                w.append("        <locator>/</locator>")
                w.append("      </findspec>")
                w.append("    </selectionset>")

    emit([c for c in combos if not c.get("is_rueck")], "Bauphase")
    emit([c for c in combos if c.get("is_rueck")], "Rueckbauphase")
    w.append("  </selectionsets>")
    w.append("</exchange>")
    with open(path, "w", encoding="utf-8", newline="") as fh:
        fh.write("\n".join(w) + "\n")
    log(f"Searchset-Export: {path}", "ok")


def export_timeliner(path: str, bau_values: list[float], rueck_values: list[float],
                     allowed: set | None) -> None:
    """Schreibt <pfx>_Timeliner.csv (UTF-8 BOM + LF, Kopfzeile 'SyncID,Name')."""
    bau = sorted(v for v in bau_values if v > 0)
    rueck = sorted(v for v in rueck_values if v > 0)
    if allowed is not None:
        bau = [v for v in bau if v in allowed]
        rueck = [v for v in rueck if v in allowed]
    lines = ["SyncID,Name"]
    for p in bau:
        lines.append(f"BP_{js_str(p)},Bauphase {js_str(p)}")
    for p in rueck:
        lines.append(f"RB_{js_str(p)},Rueckbauphase {js_str(p)}")
    with open(path, "w", encoding="utf-8", newline="") as fh:
        fh.write("﻿" + "\n".join(lines) + "\n")  # UTF-8-BOM wie im JS (\ufeff)
    log(f"TimeLiner-Export: {path} ({len(bau)} Bau- / {len(rueck)} Rueckbau-Aufgaben)", "ok")
