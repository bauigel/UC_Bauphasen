// bauphasen.js — WebForm "Bauphasen" fuer VDC Manager 4.2 (ab bauablauf 0.3.0).
// Alle API-Aufrufe per Live-Probe am VDC 4.2 verifiziert (Plan 0.3.0, probe.module v1-v4):
//  - vdcApp ist globale Variable (nicht window.vdcApp), erst nach 'load' verfuegbar
//  - Property-Namen: "Pset:Property"; filterByProperty(all, name, dt, raw, false, "geometry")
//  - setElementsVisible/Selected mit JS-Array; zoomToObjects mit Semikolon-String
//  - ColorScheme: addColorScheme({name}) -> {id}; addColorItem(schemeId,{color,name}) -> {id};
//    addElementsToColorItem(itemId, jsArray) (NICHT String!); setActiveColorScheme(schemeId);
//    Reset: setActiveColorScheme("")
//  - SmartSet: addPropertyTypeBookmark({name, PropertyTypes:{geometry:[{name, rules:[{op:"eq",value}]}]}})
//    -> GUID; activatePropertyTypeBookmark(guid)
function A() {
  if (typeof vdcApp !== "undefined" && vdcApp) return vdcApp;
  if (typeof desiteAPI !== "undefined" && desiteAPI) return desiteAPI;
  if (typeof desiteMD !== "undefined" && desiteMD) return desiteMD;
  return null;
}
const DATA = window.BAUPHASEN_DATA || { groups: [], colors: {}, properties: { bau: [], rueck: [] } };
let activeLabel = null;
let LOG_ENABLED = false;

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
  return ids;
}

// Buckets pro Gruppe berechnen (einmalig via filterByProperty, siehe buildAllSchemes)
async function computeBuckets(api, g, all) {
  const allRaws = (DATA.allBauRaws || []).concat(DATA.allRueckRaws || []);
  if (g.isBest) return { bestand: all.slice() };
  if (g.isEnd) {
    const withPhase = await idsForRaws(all, allRaws);
    const s = new Set(withPhase);
    return { already_built: withPhase, unclassified: all.filter(id => !s.has(id)) };
  }
  const curBau = await idsForRaws(all, g.bauRaws);
  const curRueck = await idsForRaws(all, g.rueckRaws);
  const before = await idsForRaws(all, g.bauBeforeRaws || []);
  const best = await idsForRaws(all, g.bestandRaws || []);
  const withPhase = await idsForRaws(all, allRaws);
  const sBau = new Set(curBau), sR = new Set(curRueck), sBef = new Set(before),
        sBest = new Set(best), sAll = new Set(withPhase);
  return {
    current_build: curBau,
    current_demolish: curRueck.filter(id => !sBau.has(id)),
    already_built: before.filter(id => !sBau.has(id) && !sR.has(id)),
    bestand: best.filter(id => !sBau.has(id) && !sR.has(id) && !sBef.has(id)),
    unclassified: all.filter(id => !sAll.has(id))
  };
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
  for (const g of DATA.groups) {
    const tg = now();
    const buckets = await computeBuckets(api, g, all);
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

// ColorItem pro Bucket-Name wiederverwenden UND aktualisieren (setColorItemData),
// damit alte Items mit a:0 aus frueheren Laeufen nicht haengen bleiben
async function ensureColorItem(api, sid, bucket, colorObj) {
  // Farbe als Objekt {r,g,b,a} (0-255) im Feld "color" — String-"#hex" wird nicht geparst (a:0 -> weiss)
  const data = { color: { r: colorObj.r, g: colorObj.g, b: colorObj.b, a: colorObj.a },
                 name: bucket, outline: false };
  const items = await api.getColorItemsFromColorScheme(sid);   // Item-GUIDs
  for (const iid of (items || [])) {
    const d = await api.getColorItemData(iid);
    if (d && d.name === bucket) {
      await api.setColorItemData(iid, data);                  // Farbe/Alpha aktualisieren
      return iid;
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
  await api.setAllElementsVisible(true, "geometry");
  log("Scheme aktiv + alle sichtbar (" + (now() - t0).toFixed(0) + " ms)");

  // aktive Objekte = Elemente der Items current_build/current_demolish des aktiven Schemes
  const t1 = now();
  const items = await api.getColorItemsFromColorScheme(sid);
  let activeIds = [], total = 0;
  for (const iid of (items || [])) {
    const d = await api.getColorItemData(iid);
    const els = await api.getElementsFromColorItem(iid);
    total += els.length;
    if (d && (d.name === "current_build" || d.name === "current_demolish"))
      activeIds = activeIds.concat(els);
  }
  await api.setElementsSelected(true, activeIds);
  if (activeIds.length) await api.zoomToObjects(activeIds.join(";"));
  else await api.zoomToVisible();

  setInfo(g.label + ": " + total + " Objekte");
  log("showGroup '" + g.label + "' fertig: " + total + " Objekte, aktiv " + activeIds.length +
      ", Selektion/Zoom " + (now() - t1).toFixed(0) + " ms, gesamt " + (now() - t0).toFixed(0) + " ms");
}

async function showAll() {
  const api = A();
  if (!api) return;
  const t0 = now();
  activeLabel = null;
  document.querySelectorAll("button.phase").forEach(b => b.classList.remove("active"));
  await api.setAllElementsVisible(true, "geometry");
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

window.addEventListener("load", () => {
  render();
  const chk = document.getElementById("logchk");
  if (chk) chk.addEventListener("change", async () => {
    LOG_ENABLED = chk.checked;
    if (LOG_ENABLED) { const api = A(); if (api && api.showConsole) await api.showConsole(true); }
    log("Logging " + (LOG_ENABLED ? "aktiviert" : "deaktiviert"));
  });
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
