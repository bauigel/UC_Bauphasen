// bauphasen.js — WebForm "Bauphasen" fuer VDC Manager 4.2 (ab bauablauf 0.3.0).
// Alle API-Aufrufe per Live-Probe am VDC 4.2 verifiziert (Plan 0.3.0, probe.module v1-v4):
//  - vdcApp ist globale Variable (nicht window.vdcApp), erst nach 'load' verfuegbar
//  - Property-Namen: "Pset:Property"; filterByProperty(all, name, dt, raw, true, "geometry")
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

function setInfo(t) { const el = document.getElementById("info"); if (el) el.textContent = t; }

async function idsForRaws(all, raws) {
  const api = A();
  let ids = [];
  for (const r of (raws || []))
    ids = ids.concat(await api.filterByProperty(all, r.prop, r.dt, r.raw, true, "geometry"));
  return ids;
}

// SmartSet pro Phase persistent anlegen (ueberlebt IFC-Reload) + aktivieren
async function ensureSmartSet(g) {
  const api = A();
  const name = "Bauphasen/" + g.label;
  try {
    const list = await api.getPropertyTypeBookmarkList();
    for (const b of (list || [])) {
      if ((b.name || b.Name) === name) {
        await api.activatePropertyTypeBookmark(b.id || b.ID || b.name);
        return;
      }
    }
    // Regeln gruppiert nach Property
    const byProp = {};
    for (const r of (g.bauRaws || []).concat(g.rueckRaws || [])) {
      (byProp[r.prop] = byProp[r.prop] || []).push({ op: "eq", value: String(r.raw) });
    }
    const geometry = Object.entries(byProp).map(([prop, rules]) => ({ name: prop, rules }));
    const add = await api.addPropertyTypeBookmark({ name, PropertyTypes: { geometry } });
    const bid = add && add.id ? add.id : add;
    await api.activatePropertyTypeBookmark(bid);
  } catch (e) { console.log("SmartSet: " + e); }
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
  setInfo("lädt …");
  activeLabel = g.label;
  document.querySelectorAll("button.phase").forEach(b =>
    b.classList.toggle("active", b.textContent === g.label));

  const all = await api.getAllElements("geometry");
  const allRaws = (DATA.allBauRaws || []).concat(DATA.allRueckRaws || []);

  let buckets;
  if (g.isBest) {
    // Bestand: alles grau
    buckets = { bestand: all.slice() };
  } else if (g.isEnd) {
    // Endzustand: alles mit Phaseninfo = bereits gebaut, Rest = ohne Phaseninfo
    const withPhase = await idsForRaws(all, allRaws);
    const s = new Set(withPhase);
    buckets = { already_built: withPhase, unclassified: all.filter(id => !s.has(id)) };
  } else {
    const curBau = await idsForRaws(all, g.bauRaws);          // bp = Phase -> in Erstellung
    const curRueck = await idsForRaws(all, g.rueckRaws);      // rp = Phase -> Abbruch
    const before = await idsForRaws(all, g.bauBeforeRaws || []); // 0 < bp < Phase -> bereits gebaut
    const best = await idsForRaws(all, g.bestandRaws || []);  // bp = 0 -> Bestand
    const withPhase = await idsForRaws(all, allRaws);
    const sBau = new Set(curBau), sR = new Set(curRueck), sBef = new Set(before),
          sBest = new Set(best), sAll = new Set(withPhase);
    buckets = {
      current_build: curBau,
      current_demolish: curRueck.filter(id => !sBau.has(id)),
      already_built: before.filter(id => !sBau.has(id) && !sR.has(id)),
      bestand: best.filter(id => !sBau.has(id) && !sR.has(id) && !sBef.has(id)),
      unclassified: all.filter(id => !sAll.has(id))
    };
  }
  const activeIds = (buckets.current_build || []).concat(buckets.current_demolish || []);
  const total = Object.values(buckets).reduce((n, a) => n + a.length, 0);

  await ensureSmartSet(g);

  // ALLE Objekte sichtbar (Bestand/bereits gebaut inklusive), nur aktive selektieren
  await api.setAllElementsVisible(true, "geometry");
  await api.setElementsSelected(true, activeIds);
  if (activeIds.length) await api.zoomToObjects(activeIds.join(";"));
  else await api.zoomToVisible();

  // einfärben: Scheme + Items wiederverwenden, Element-Zuordnung neu aufbauen
  const sid = await ensureScheme(api, "Bauphasen " + g.label);
  await api.removeAllElementsFromColorScheme(sid);      // alte Zuordnungen weg
  for (const [bucket, bucketIds] of Object.entries(buckets)) {
    if (!bucketIds.length) continue;
    const colorObj = (DATA.colors && DATA.colors[bucket]) || { r: 136, g: 136, b: 136, a: 255 };
    const iid = await ensureColorItem(api, sid, bucket, colorObj);
    await api.addElementsToColorItem(iid, bucketIds);   // JS-Array!
  }
  await api.setActiveColorScheme(sid);

  setInfo(g.label + ": " + total + " Objekte");
}

async function showAll() {
  const api = A();
  if (!api) return;
  activeLabel = null;
  document.querySelectorAll("button.phase").forEach(b => b.classList.remove("active"));
  await api.setAllElementsVisible(true, "geometry");
  await api.setActiveColorScheme("");   // Reset
  setInfo("alle Objekte sichtbar");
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
});
