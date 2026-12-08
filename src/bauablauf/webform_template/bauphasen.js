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

function bucketsFor(g, ids, bauIds, rueckIds) {
  if (g.isBest) return { bestand: ids };
  if (g.isEnd) return { already_built: ids };
  const b = new Set(bauIds), r = new Set(rueckIds);
  return {
    current_build: ids.filter(id => b.has(id)),
    current_demolish: ids.filter(id => r.has(id) && !b.has(id)),
    already_built: ids.filter(id => !b.has(id) && !r.has(id))
  };
}

async function showGroup(g) {
  const api = A();
  if (!api) { setInfo("kein API-Objekt (vdcApp) gefunden"); return; }
  setInfo("lädt …");
  activeLabel = g.label;
  document.querySelectorAll("button.phase").forEach(b =>
    b.classList.toggle("active", b.textContent === g.label));

  const all = await api.getAllElements("geometry");
  let ids, bauIds = [], rueckIds = [];
  if (g.isEnd) {
    ids = all.slice();
  } else {
    bauIds = await idsForRaws(all, g.bauRaws);
    rueckIds = await idsForRaws(all, g.rueckRaws);
    ids = [...new Set(bauIds.concat(rueckIds))];
  }

  await ensureSmartSet(g);

  await api.setAllElementsVisible(false, "geometry");
  await api.setElementsVisible(true, ids);
  await api.setElementsSelected(true, ids);
  if (ids.length) await api.zoomToObjects(ids.join(";"));

  // einfärben: ColorScheme mit THEME-Farben pro Bucket
  const buckets = bucketsFor(g, ids, bauIds, rueckIds);
  const sch = await api.addColorScheme({ name: "Bauphasen " + g.label });
  const sid = sch && sch.id ? sch.id : sch;
  for (const [bucket, bucketIds] of Object.entries(buckets)) {
    if (!bucketIds.length) continue;
    const color = (DATA.colors && DATA.colors[bucket]) || "#888888";
    const item = await api.addColorItem(sid, { color, name: bucket });
    const iid = item && item.id ? item.id : item;
    await api.addElementsToColorItem(iid, bucketIds);   // JS-Array!
  }
  await api.setActiveColorScheme(sid);

  setInfo(g.label + ": " + ids.length + " Objekte");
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
  for (const [k, hex] of Object.entries(DATA.colors || {})) {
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
