// bauphasen.js — WebForm "Bauphasen" fuer VDC Manager 4.2 (ab bauablauf 0.3.0).
// Alle API-Aufrufe per Live-Probe am VDC 4.2 verifiziert (Plan 0.3.0, probe.module v1-v4):
//  - vdcApp ist globale Variable (nicht window.vdcApp), erst nach 'load' verfuegbar
//  - Property-Namen: "Pset:Property"; filterByProperty(all, name, dt, raw, false, "geometry")
//  - setElementsVisible/Selected mit JS-Array; zoomToObjects mit Semikolon-String
//  - ColorScheme: addColorScheme({name}) -> {id}; addColorItem(schemeId, {color:{r,g,b,a} als
//    FLOATS 0..1 — VDC clampt Werte >1 auf 1, sonst wird alles ausser Rot weiss —, name,
//    outline:true}) -> {id}; removeColorItem(id) + Neu-Anlegen statt setColorItemData;
//    addElementsToColorItem(itemId, jsArray) (NICHT String!); setActiveColorScheme(schemeId);
//    Reset: setActiveColorScheme(""); Reuse per getColorSchemeList/getColorSchemeData
function A() {
  if (typeof vdcApp !== "undefined" && vdcApp) return vdcApp;
  if (typeof desiteAPI !== "undefined" && desiteAPI) return desiteAPI;
  if (typeof desiteMD !== "undefined" && desiteMD) return desiteMD;
  return null;
}
const DATA = window.BAUPHASEN_DATA || { groups: [], colors: {}, properties: { bau: [], rueck: [] } };
let activeLabel = null;
let LOG_ENABLED = false;
let SHOW_UNCLASSIFIED = false;                          // Default: unclassified ausblenden

// Logging in die VDC-Debug-Konsole (sichtbar via showConsole), mit Zeitstempel
function log(msg) {
  if (!LOG_ENABLED) return;
  const d = new Date();
  const ts = d.toISOString().substr(11, 12);   // HH:MM:ss.mmm (UTC)
  try { console.log("[Bauphasen " + ts + "] " + msg); } catch (e) {}
}
function now() { return (typeof performance !== "undefined" && performance.now) ? performance.now() : Date.now(); }

function setInfo(t) { const el = document.getElementById("info"); if (el) el.textContent = t; }

async function showConsole() {
  const api = A();
  if (api && api.showConsole) { await api.showConsole(true); log("Konsole geoeffnet"); }
}

async function idsForRaws(all, raws) {
  const api = A();
  let ids = [];
  // DESITE-Filter: Leerzeichen = OR, * = Wildcard, nicht case-sensitiv.
  // -> saubere Rohwerte (keine Leerzeichen/*/?) buendeln wir in EINEN Call pro Property,
  //    Rohwerte mit Sonderzeichen filtern wir einzeln (sonst false positives).
  const cleanByProp = {}, single = [];
  for (const r of (raws || [])) {
    if (/[\s*?]/.test(r.raw)) single.push(r);
    else {
      const key = r.prop + "|" + r.dt;
      (cleanByProp[key] = cleanByProp[key] || []).push(r.raw);
    }
  }
  for (const key of Object.keys(cleanByProp)) {
    const sep = key.indexOf("|");
    const prop = key.slice(0, sep), dt = key.slice(sep + 1);
    const pattern = cleanByProp[key].join(" ");          // "10 20 30" = 10 ODER 20 ODER 30
    const t0 = now();
    // checkInherited=false: 3,7x schneller (674 ms vs 2463 ms, probe v7)
    const part = await api.filterByProperty(all, prop, dt, pattern, false, "geometry");
    log("filterByProperty OR '" + pattern + "' -> " + part.length + " Treffer (" + (now() - t0).toFixed(0) + " ms)");
    ids = ids.concat(part);
  }
  for (const r of single) {
    const t0 = now();
    const part = await api.filterByProperty(all, r.prop, r.dt, r.raw, false, "geometry");
    log("filterByProperty '" + r.prop + "' = '" + r.raw + "' -> " + part.length + " Treffer (" + (now() - t0).toFixed(0) + " ms)");
    ids = ids.concat(part);
  }
  return [...new Set(ids)];   // Duplikate entfernen (Raw kann unter mehreren dt matchen)
}

function union() { const s = new Set(); for (const a of arguments) for (const id of a) s.add(id); return [...s]; }
function minus(a) { const s = new Set(); for (let i = 1; i < arguments.length; i++) for (const id of arguments[i]) s.add(id); return a.filter(id => !s.has(id)); }
const EPS = 1e-4;
const inP = (P, r) => P.some(p => Math.abs(p - r.ph) < EPS);

async function idsForPhasedRaws(all, raws, pred) { return idsForRaws(all, (raws || []).filter(pred)); }

// Buckets + hidden nach Logik aus categorize.py (categorize_for_phase_group):
// hidden = bp > phaseMax ODER 0 < rp < phaseMin (noch nicht gebaut / bereits abgerissen)
async function computeBuckets(api, g, all, allPh) {
  const bau = g.bauRaws || [], rueck = g.rueckRaws || [];
  if (!allPh) allPh = await idsForRaws(all, DATA.allRaws || []);   // buildAllSchemes legt allPh einmalig vor
  const uncl = minus(all, allPh);
  // Bestand (Phase 0): nur bp==0 (+ ohne Phaseninfo); bp>0 -> hidden
  if (g.isBest) {
    const B_gt = await idsForPhasedRaws(all, bau, r => r.ph > EPS);
    const B_0 = await idsForPhasedRaws(all, bau, r => Math.abs(r.ph) < EPS);
    return { buckets: { bestand: B_0, unclassified: uncl }, hidden: B_gt };
  }
  // Endzustand: rp>0 -> abgerissen -> hidden; bp>0 -> bereits gebaut; bp==0 ohne rp -> Bestand
  if (g.isEnd) {
    const R_pos = await idsForPhasedRaws(all, rueck, r => r.ph > EPS);
    const B_pos = await idsForPhasedRaws(all, bau, r => r.ph > EPS);
    const B_0 = await idsForPhasedRaws(all, bau, r => Math.abs(r.ph) < EPS);
    return { buckets: { already_built: minus(B_pos, R_pos), bestand: minus(B_0, R_pos), unclassified: uncl },
             hidden: R_pos };
  }
  const P = g.phases || [];
  const pMin = P.length ? Math.min(...P) : 0;
  const pMax = P.length ? Math.max(...P) : 0;
  const B_eq = await idsForPhasedRaws(all, bau, r => inP(P, r));
  const R_eq = await idsForPhasedRaws(all, rueck, r => inP(P, r));
  const B_gt = await idsForPhasedRaws(all, bau, r => r.ph > pMax + EPS);          // noch nicht gebaut
  const R_lt = await idsForPhasedRaws(all, rueck, r => r.ph > EPS && r.ph < pMin - EPS); // bereits abgerissen
  const B_lt = await idsForPhasedRaws(all, bau, r => r.ph > EPS && r.ph < pMin - EPS);
  const B_0  = await idsForPhasedRaws(all, bau, r => Math.abs(r.ph) < EPS);
  const hidden = union(B_gt, R_lt);
  const buckets = {
    current_build: B_eq,
    current_demolish: minus(R_eq, B_eq),
    already_built: minus(B_lt, R_eq, R_lt, B_eq),
    bestand: minus(B_0, R_eq, R_lt, B_eq),
    unclassified: uncl
  };
  return { buckets, hidden };
}

// Einmalig alle Farbschemas mit verlinkten Objekten erzeugen (persistentes Refresh bei Modell-Aenderung)
async function buildAllSchemes() {
  const api = A();
  if (!api) { setInfo("kein API-Objekt (vdcApp) gefunden"); return; }
  const t0 = now();
  setInfo("erzeuge Farbschemas …");
  log("buildAllSchemes gestartet (" + DATA.groups.length + " Gruppen)");
  const all = await api.getAllElements("geometry");
  log("getAllElements -> " + all.length + " Elemente (" + (now() - t0).toFixed(0) + " ms)");
  const tAll = now();
  const allPh = await idsForRaws(all, DATA.allRaws || []);   // einmalig fuer ALLE Gruppen (teuerster Filter)
  log("allRaws-Filter -> " + allPh.length + " Objekte mit Phaseninfo (" + (now() - tAll).toFixed(0) + " ms)");
  for (const g of DATA.groups) {
    const tg = now();
    const { buckets } = await computeBuckets(api, g, all, allPh);   // hidden ist nicht im Scheme
    const sid = await ensureScheme(api, "Bauphasen " + g.label);
    await api.removeAllElementsFromColorScheme(sid);
    for (const [bucket, bucketIds] of Object.entries(buckets)) {
      if (!bucketIds.length) continue;
      const colorObj = (DATA.colors && DATA.colors[bucket]) || { r: 136, g: 136, b: 136, a: 255 };
      const iid = await ensureColorItem(api, sid, bucket, colorObj);
      await api.addElementsToColorItem(iid, bucketIds);
    }
    log("Scheme '" + g.label + "' aufgebaut (" + (now() - tg).toFixed(0) + " ms)");
  }
  setInfo("Farbschemas bereit");
  log("buildAllSchemes fertig (" + (now() - t0).toFixed(0) + " ms)");
}

// Scheme-ID per Name suchen
async function schemeIdByName(api, name) {
  const list = await api.getColorSchemeList();
  for (const id of (list || [])) {
    const d = await api.getColorSchemeData(id);
    if (d && d.name === name) return id;
  }
  return null;
}

// ColorScheme per Name wiederverwenden (sonst Duplikate bei jedem Klick)
async function ensureScheme(api, name) {
  const list = await api.getColorSchemeList();          // GUID-Liste
  for (const id of (list || [])) {
    const d = await api.getColorSchemeData(id);
    if (d && d.name === name) return id;
  }
  const sch = await api.addColorScheme({ name });
  return sch && sch.id ? sch.id : sch;
}

// ColorItem pro Bucket-Name: vorhandene Items mit gleichem Namen ENTFERNEN und neu
// anlegen — setColorItemData aendert die Farbe in VDC 4.2 nicht zuverlaessig; alte
// Items mit a:0 aus frueheren Laeufen wuerden sonst weiss bleiben.
async function ensureColorItem(api, sid, bucket, colorObj) {
  // WICHTIG: VDC interpretiert die Farbkanäle als Floats 0..1 und clampt Werte >1 auf 1.
  // (255,0,0) -> rot, aber (153,153,153) -> (1,1,1) = WEISS. Daher r/g/b/a durch 255 teilen!
  const data = { color: { r: colorObj.r / 255, g: colorObj.g / 255, b: colorObj.b / 255,
                          a: (colorObj.a == null ? 255 : colorObj.a) / 255 },
                 name: bucket, outline: true };   // Außenkanten zeichnen (Default lt. v5/v6)
  const items = await api.getColorItemsFromColorScheme(sid);   // Item-GUIDs
  for (const iid of (items || [])) {
    const d = await api.getColorItemData(iid);
    if (d && d.name === bucket) {
      try { await api.removeColorItem(iid); }                 // Altlast (a:0) entfernen
      catch (e) { await api.setColorItemData(iid, data); return iid; }  // Fallback
    }
  }
  const it = await api.addColorItem(sid, data);
  return it && it.id ? it.id : it;
}

async function showGroup(g) {
  const api = A();
  if (!api) { setInfo("kein API-Objekt (vdcApp) gefunden"); return; }
  const t0 = now();
  setInfo("lädt …");
  activeLabel = g.label;
  document.querySelectorAll("button.phase").forEach(b =>
    b.classList.toggle("active", b.textContent === g.label));
  log("showGroup '" + g.label + "' gestartet");

  // nur noch Scheme umschalten — kein filterByProperty pro Klick
  const name = "Bauphasen " + g.label;
  let sid = await schemeIdByName(api, name);
  if (!sid) {
    log("Scheme '" + name + "' fehlt -> buildAllSchemes");
    await buildAllSchemes();
    sid = await schemeIdByName(api, name);
  }
  if (!sid) { setInfo("kein Farbschema gefunden"); return; }
  await api.setActiveColorScheme(sid);
  log("Scheme aktiv (" + (now() - t0).toFixed(0) + " ms)");

  // sichtbare Objekte = Elemente des aktiven Schemes (hidden ist dort nicht verlinkt)
  const t1 = now();
  const items = await api.getColorItemsFromColorScheme(sid);
  let visible = [], activeIds = [], unclIds = [], total = 0;
  for (const iid of (items || [])) {
    const d = await api.getColorItemData(iid);
    const els = await api.getElementsFromColorItem(iid);
    total += els.length;
    if (d && d.name === "unclassified") unclIds = unclIds.concat(els);
    visible = visible.concat(els);
    if (d && (d.name === "current_build" || d.name === "current_demolish"))
      activeIds = activeIds.concat(els);
  }
  visible = [...new Set(visible)];
  if (!SHOW_UNCLASSIFIED) {                             // Checkbox: unclassified ausblenden
    const u = new Set(unclIds);
    visible = visible.filter(id => !u.has(id));
    log("unclassified ausgeblendet: " + unclIds.length + " Objekte");
  }
  await api.setAllElementsVisible(false, "geometry");
  await api.setElementsVisible(true, visible);          // hidden bleibt unsichtbar
  await api.clearSelection();                           // nach Phasenwahl nichts selektiert
  if (activeIds.length) await api.zoomToObjects(activeIds.join(";"));
  else await api.zoomToVisible();

  setInfo(g.label + ": " + total + " Objekte");
  log("showGroup '" + g.label + "' fertig: " + total + " Objekte, Zoom auf " + activeIds.length +
      " aktive, " + (now() - t1).toFixed(0) + " ms, gesamt " + (now() - t0).toFixed(0) + " ms");
}

async function showAll() {
  const api = A();
  if (!api) return;
  const t0 = now();
  activeLabel = null;
  document.querySelectorAll("button.phase").forEach(b => b.classList.remove("active"));
  await api.setAllElementsVisible(true, "geometry");
  await api.clearSelection();
  await api.setActiveColorScheme("");   // Reset
  setInfo("alle Objekte sichtbar");
  log("showAll fertig (" + (now() - t0).toFixed(0) + " ms)");
}

function render() {
  const wrap = document.getElementById("buttons");
  for (const g of DATA.groups) {
    const b = document.createElement("button");
    b.className = "phase";
    b.textContent = g.label;
    b.onclick = () => showGroup(g);
    wrap.appendChild(b);
  }
  const leg = document.getElementById("legend");
  const labels = { bestand: "Bestand", already_built: "Bereits gebaut", current_build: "In Erstellung",
                   current_demolish: "Abbruch", unclassified: "Ohne Phaseninfo" };
  for (const [k, c] of Object.entries(DATA.colors || {})) {
    const hex = (c && c.hex) || "#888888";
    const s = document.createElement("span");
    s.innerHTML = '<i style="background:' + hex + '"></i>' + (labels[k] || k);
    leg.appendChild(s);
  }
}

// Footer: nur die Programmversion, rechtsbuendig
function renderFooter() {
  const el = document.getElementById("footer");
  if (!el) return;
  el.textContent = "bauablauf" + (DATA.bauablaufVersion ? " " + DATA.bauablaufVersion : "");
}

// verwendete Bauteileigenschaften (Pset:Property, xs-Datentypen) ins Logging —
// log() gibt nur aus, wenn LOG_ENABLED (Checkbox "Logging") gesetzt ist
function logProperties() {
  log("bauablauf " + (DATA.bauablaufVersion || "?") + " — Bauteileigenschaften:");
  const byName = {};
  for (const key of ["bau", "rueck"]) {
    for (const p of ((DATA.properties || {})[key] || [])) {
      const rec = byName[p.name] || (byName[p.name] = { dts: new Set() });
      for (const dt of (p.datatypes || [p.datatype])) if (dt) rec.dts.add(dt);
    }
  }
  for (const n of Object.keys(byName).sort())
    log("  " + n + " (" + Array.from(byName[n].dts).join(", ") + ")");
}

window.addEventListener("load", () => {
  render();
  renderFooter();
  const chk = document.getElementById("logchk");
  if (chk) chk.addEventListener("change", async () => {
    LOG_ENABLED = chk.checked;
    if (LOG_ENABLED) { const api = A(); if (api && api.showConsole) await api.showConsole(true); }
    log("Logging " + (LOG_ENABLED ? "aktiviert" : "deaktiviert"));
    if (LOG_ENABLED) logProperties();
  });
  const uncl = document.getElementById("unclchk");
  if (uncl) {
    SHOW_UNCLASSIFIED = uncl.checked;                    // Default lt. HTML (nicht angehakt)
    uncl.addEventListener("change", async () => {
      SHOW_UNCLASSIFIED = uncl.checked;
      log("unclassified anzeigen = " + SHOW_UNCLASSIFIED);
      // aktive Phase neu anwenden (nur Sichtbarkeit, kein Rebuild)
      const g = (DATA.groups || []).find(g => g.label === activeLabel);
      if (g) await showGroup(g);
    });
  }
  const api = A();
  if (api) {
    if (api.visibilityChanged) api.visibilityChanged.connect(() => {});
    if (api.selectionChanged) api.selectionChanged.connect(async () => {
      // Klick auf ein Objekt: Info aktualisieren
      try {
        const sel = await api.getSelectedElements("geometry");
        if (sel && sel.length) setInfo((activeLabel ? activeLabel + ": " : "") + sel.length + " selektiert");
      } catch (e) {}
    });
  }
  setInfo(DATA.groups.length + " Phasen");
  log("WebForm geladen: " + DATA.groups.length + " Phasen-Gruppen, dateMode=" + DATA.dateMode);
});
