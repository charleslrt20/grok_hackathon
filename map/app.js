/* Massachusetts bridges map: lenses, detail panel, ranked lists, table, Grok assistant.
   Data: data/bridge_status.json (built by scripts/build_map_data.py). Re-read every REFRESH_MS. */
"use strict";

const REFRESH_MS = 5 * 60 * 1000;
const COLORS = {
  good: "#0aac23", fair: "#8d99a6", watch: "#fbb315", poor: "#dc3c3d", serious: "#f18a59",
  blueRamp: ["#84b9f3", "#519ced", "#257de0", "#1b64be", "#0f4a96"],
  owner: { "MassDOT": "#257de0", "Town": "#f47230", "City": "#00b894", "DCR / other state agency": "#f2a600", "Other": "#9aa3ad" },
};
const OWNER_LETTER = { "MassDOT": "M", "Town": "T", "City": "C", "DCR / other state agency": "D", "Other": "O" };
const STATUS_BADGE = { K: "✕", P: "P", R: "P", D: "S", E: "T" };
const VIEWS = { all: [[41.95, -73.55], [42.78, -70.85]], boston: [[42.32, -71.13], [42.41, -71.0]], western: [[42.02, -73.5], [42.75, -72.55]] };

let DATA = null, byId = {}, markers = {}, map, lens = "condition", sizeBy = "adt", selectedId = null;
let BG = null, bgLayer = null, bgRenderer = null, bgOn = true;
let highlightIds = new Set(), year = 2025, playTimer = null, tableSort = { key: "lowest_rating", asc: true }, grokOnline = false;

const $ = (s) => document.querySelector(s);
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const fmtInt = (n) => (n == null ? "–" : Math.round(n).toLocaleString("en-US"));
const fmtMoney = (n) => (n == null ? "–" : n >= 1e9 ? `$${(n / 1e9).toFixed(1)}B` : n >= 1e6 ? `$${(n / 1e6).toFixed(1)}M` : `$${Math.round(n / 1e3)}k`);
const plural = (n, w) => `${fmtInt(n)} ${w}${n === 1 ? "" : "s"}`;
const textColorFor = (hex) => ([COLORS.watch, COLORS.blueRamp[0], COLORS.blueRamp[1], COLORS.owner["DCR / other state agency"]].includes(hex) ? "dark-text" : "");

/* ---------------- lens definitions: each returns {color, letter, badge, label, hollow} for a bridge */
function conditionClass(lowest, cond) {
  if (lowest == null) return null;
  if (cond === "P" || lowest <= 4) return { key: "poor", label: "Poor (rated 4 or less)", color: COLORS.poor, letter: "P" };
  if (lowest === 5) return { key: "watch", label: "Fair, rated 5: one step from Poor", color: COLORS.watch, letter: "5" };
  if (lowest === 6) return { key: "fair", label: "Fair (rated 6)", color: COLORS.fair, letter: "F" };
  return { key: "good", label: "Good (rated 7+)", color: COLORS.good, letter: "G" };
}
function inspectionClass(b) {
  const m = b.months_to_due;
  if (m == null) return { key: "unknown", label: "No date", color: "#ccc", letter: "?" };
  if (m < -12) return { key: "over12", label: "Overdue by more than 12 months", color: COLORS.poor, letter: "!!" };
  if (m < 0) return { key: "over", label: "Overdue (up to 12 months)", color: COLORS.serious, letter: "!" };
  if (m <= 6) return { key: "soon", label: "Due within 6 months", color: COLORS.watch, letter: "" };
  return { key: "ok", label: "On schedule", color: COLORS.blueRamp[0], letter: "" };
}
function workClass(b) {
  const h = b.open_wo_hours || 0;
  if (!b.open_wo_count) return { key: "none", label: "No open work order", color: "#fff", hollow: true, letter: "" };
  if (h <= 10) return { key: "h1", label: "Up to 10 h open", color: COLORS.blueRamp[0], letter: "" };
  if (h <= 25) return { key: "h2", label: "10-25 h open", color: COLORS.blueRamp[1], letter: "" };
  if (h <= 50) return { key: "h3", label: "25-50 h open", color: COLORS.blueRamp[3], letter: "" };
  return { key: "h4", label: "More than 50 h open", color: COLORS.blueRamp[4], letter: "" };
}
function historyRow(b, y) { return (b.history || []).find((r) => r[0] === y) || null; }

const LENSES = {
  condition: {
    cls: (b) => conditionClass(b.lowest_rating, b.condition),
    badge: (b) => STATUS_BADGE[b.status_code] || "",
    tip: (b) => `${conditionClass(b.lowest_rating, b.condition).label} · ${b.status}`,
    note: "Condition from the 2025 National Bridge Inventory (DERIVED).",
  },
  inspections: {
    cls: inspectionClass,
    badge: (b) => (b.fracture_critical ? "FC" : ""),
    tip: (b) => `Next inspection due ${b.next_due || "?"} (${b.months_to_due < 0 ? Math.abs(b.months_to_due).toFixed(0) + " months overdue" : "in " + b.months_to_due.toFixed(0) + " months"})`,
    note: "Due date = last inspection + frequency. 2025 federal snapshot unless a newer report is in the repo: overdue means “check the log”.",
  },
  work: {
    cls: workClass,
    badge: (b) => (b.open_emergency ? "⚠" : b.winter_deferred ? "❄" : ""),
    badgeClass: (b) => (b.open_emergency ? "red" : b.winter_deferred ? "ice" : ""),
    tip: (b) => (b.open_wo_count ? `${plural(b.open_wo_count, "open work order")}, ${fmtInt(b.open_wo_hours)} h, oldest ${fmtInt(b.oldest_open_days)} days` : "No open work order"),
    note: "Work orders and crews are SIMULATED stand-ins for MassDOT's internal records.",
  },
  owner: {
    cls: (b) => ({ key: b.owner, label: b.owner, color: COLORS.owner[b.owner] || "#9aa3ad", letter: OWNER_LETTER[b.owner] || "" }),
    badge: (b) => STATUS_BADGE[b.status_code] || "",
    tip: (b) => `Owner: ${b.owner}`,
    note: "Owner (NBI Item 22) funds and orders the work.",
  },
  history: {
    cls: (b) => {
      const r = historyRow(b, year);
      if (!r) return { key: "none", label: "No record that year", color: "#fff", hollow: true, letter: "" };
      return conditionClass(r[6], null);
    },
    badge: () => "",
    tip: (b) => { const r = historyRow(b, year); return r ? `${year}: lowest rating ${r[6] ?? "?"}` : `${year}: no NBI record`; },
    note: "Real NBI history, 1997-2025 (DERIVED). Drag the slider or press Play.",
  },
};

/* ---------------- data loading (works from the local server or straight from disk) */
async function loadData() {
  try {
    const r = await fetch(`data/bridge_status.json?t=${Date.now()}`, { cache: "no-store" });
    if (!r.ok) throw new Error(r.status);
    return await r.json();
  } catch (e) {
    return new Promise((resolve, reject) => {
      const s = document.createElement("script");
      s.src = `data/bridge_status.js?t=${Date.now()}`;
      s.onload = () => { resolve(window.BRIDGE_STATUS); s.remove(); };
      s.onerror = reject;
      document.head.appendChild(s);
    });
  }
}

async function refresh(first) {
  const d = await loadData();
  DATA = d; byId = Object.fromEntries(d.bridges.map((b) => [b.id, b]));
  renderHeader(); renderTiles(); renderSources();
  if (first) buildMarkers(); else Object.keys(markers).forEach((id) => byId[id] || (markers[id].remove(), delete markers[id]));
  renderMarkers(); renderLegend(); renderTable();
  if (selectedId && byId[selectedId]) showDetail(selectedId, false); else renderList();
}

/* ---------------- header, tiles, sources */
function renderHeader() {
  const s = DATA.summary;
  $("#headline").innerHTML =
    `Today, <b>${s.poor} of ${s.bridges}</b> bridges are in Poor condition and <b>${s.watch}</b> more are one step away. ` +
    `<b>${s.closed}</b> are closed and <b>${s.posted}</b> posted. <b>${fmtInt(s.open_wo)}</b> work orders are open, ` +
    `including <b>${s.open_emergency}</b> emergencies, and ${s.overdue_12m} bridges are more than a year past their inspection date in the federal record.` +
    (s.statewide ? ` Statewide, <b>${fmtInt(s.statewide.poor)} of ${fmtInt(s.statewide.bridges)}</b> Massachusetts bridges are Poor and ${fmtInt(s.statewide.rated_5)} are rated 5.` : "");
  const t = new Date();
  $("#asof").innerHTML = `<span class="live-dot"></span>Data as of ${esc(s.as_of)} · file built ${esc(s.built_at.replace("T", " "))} · ` +
    `page refreshed ${t.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" })}, re-reads every 5 min · ` +
    `<span class="tag">DERIVED</span>NBI 2025 <span class="tag sim">SIMULATED</span>work orders, crews`;
}
function renderTiles() {
  const s = DATA.summary;
  const tiles = [
    ["Poor condition", s.poor, `of ${s.bridges} bridges · ${s.chronic_poor_10y} Poor for 10+ years`],
    ["One step from Poor", s.watch, "rated 5 · ~8% turn Poor within 2 years"],
    ["Closed / posted", `${s.closed} / ${s.posted}`, `${s.shored} on temporary shoring`],
    ["Inspection > 12 months late", s.overdue_12m, "per the 2025 federal record · check the log"],
    ["Open work orders", fmtInt(s.open_wo), `${fmtInt(s.open_wo_hours)} h on ${s.open_wo_bridges} bridges · SIMULATED`],
    ["Open emergencies", s.open_emergency, `${s.winter_deferred} work orders deferred for winter`],
    ["Est. improvement cost", fmtMoney(s.est_cost_total_usd), "NBI Item 96 planning estimates"],
    ["Brought back from Poor", s.recovered, "were Poor at some point since 1997, not today"],
    ["Inspection reports in repo", s.with_documents, "bridges with a report to open"],
  ];
  if (s.statewide) tiles.unshift(["All MA bridges (NBI 2025)", fmtInt(s.statewide.bridges),
    `${fmtInt(s.statewide.poor)} Poor · ${fmtInt(s.statewide.rated_5)} rated 5 · ${s.statewide.closed} closed · ${s.statewide.posted} posted`]);
  $("#tiles").innerHTML = tiles.map(([k, v, d]) => `<div class="tile"><div class="k">${k}</div><div class="v">${v}</div><div class="d">${d}</div></div>`).join("");
}
function renderSources() {
  $("#sources").innerHTML = DATA.summary.sources.map((x) => `<li>${esc(x.name)} <span class="tag ${x.label.includes("SIM") ? "sim" : ""}">${esc(x.label)}</span></li>`).join("") +
    `<li>Winter restriction: ${esc(DATA.summary.winter_restriction)} <span class="tag sim">SIMULATED</span></li>`;
}

/* ---------------- map */
function initMap() {
  map = L.map("map", { zoomControl: true, zoomSnap: 0.25 }).fitBounds(VIEWS.all);
  // Keyless basemaps: Esri light gray (base + labels); fall back to OpenStreetMap if Esri fails.
  const esri = "https://server.arcgisonline.com/ArcGIS/rest/services/Canvas/";
  const base = L.tileLayer(esri + "World_Light_Gray_Base/MapServer/tile/{z}/{y}/{x}", {
    attribution: "Basemap © Esri, HERE, Garmin, © OpenStreetMap contributors", maxZoom: 16,
  }).addTo(map);
  const labels = L.tileLayer(esri + "World_Light_Gray_Reference/MapServer/tile/{z}/{y}/{x}", { maxZoom: 16 }).addTo(map);
  let errors = 0;
  base.on("tileerror", () => {
    if (++errors !== 5) return;
    map.removeLayer(base); map.removeLayer(labels);
    L.tileLayer("https://tile.openstreetmap.org/{z}/{x}/{y}.png", { attribution: "© OpenStreetMap contributors", maxZoom: 19 }).addTo(map);
  });
  map.on("click", () => { if (selectedId) { selectedId = null; renderMarkers(); renderList(); updateAboutSel(); } });
}
function sizeFor(b) {
  if (sizeBy === "none") return 14;
  const maxAdt = 177033, maxCost = 225226000;
  const v = sizeBy === "adt" ? (b.adt || 0) / maxAdt : (b.est_improvement_cost_usd || 0) / maxCost;
  return Math.round(9 + 21 * Math.sqrt(Math.max(0, Math.min(1, v))));
}
function iconFor(b) {
  const L_ = LENSES[lens], c = L_.cls(b) || { color: "#ccc", letter: "" };
  const d = sizeFor(b), badge = L_.badge(b), bcls = L_.badgeClass ? L_.badgeClass(b) : "";
  const cls = ["mk", c.hollow ? "hollow" : "", textColorFor(c.color), selectedId === b.id ? "sel" : "",
    highlightIds.size && !highlightIds.has(b.id) ? "dim" : "", highlightIds.has(b.id) ? "hl" : ""].join(" ");
  const letter = d >= 15 ? esc(c.letter || "") : "";
  const html = `<div class="${cls}" style="width:${d}px;height:${d}px;background:${c.color}">${letter}${badge ? `<span class="badge ${bcls}">${badge}</span>` : ""}</div>`;
  return L.divIcon({ html, className: "", iconSize: [d, d], iconAnchor: [d / 2, d / 2] });
}
function buildMarkers() {
  DATA.bridges.forEach((b) => {
    const m = L.marker([b.lat, b.lon], { icon: iconFor(b), keyboard: true, title: b.report_id });
    m.bindTooltip(() => tipFor(byId[b.id]), { className: "tip", direction: "top", offset: [0, -8] });
    m.on("click", (e) => { L.DomEvent.stopPropagation(e); showDetail(b.id, true); });
    m.addTo(map); markers[b.id] = m;
  });
}
function tipFor(b) {
  return `<b>${esc(b.carries)}</b> over ${esc(b.crosses)}<br>${esc(b.report_id)} · ${esc(b.town)}<br>${esc(LENSES[lens].tip(b))}`;
}
function renderMarkers() {
  DATA.bridges.forEach((b) => {
    const m = markers[b.id]; if (!m) return;
    m.setIcon(iconFor(b));
    m.setZIndexOffset(selectedId === b.id ? 2000 : highlightIds.has(b.id) ? 1000 : -Math.round(sizeFor(b) * 10));
  });
}
function renderLegend() {
  const L_ = LENSES[lens], counts = {}, order = [], sample = {};
  DATA.bridges.forEach((b) => { const c = L_.cls(b); if (!c) return; if (!(c.key in counts)) { counts[c.key] = 0; order.push(c.key); sample[c.key] = c; } counts[c.key]++; });
  const pref = { condition: ["poor", "watch", "fair", "good"], inspections: ["over12", "over", "soon", "ok", "unknown"], work: ["h4", "h3", "h2", "h1", "none"],
    owner: ["MassDOT", "Town", "City", "DCR / other state agency", "Other"], history: ["poor", "watch", "fair", "good", "none"] }[lens];
  const keys = pref.filter((k) => k in counts);
  const titles = { condition: "Condition (lowest rating)", inspections: "Next inspection", work: "Open work (est. hours)", owner: "Owner: who acts", history: `Condition in ${year}` };
  const badges = { condition: "✕ closed · P posted · S shored · T temporary", inspections: "FC fracture-critical (extra hands-on inspection)",
    work: "⚠ open emergency · ❄ deferred for winter", owner: "✕ closed · P posted · S shored", history: "" }[lens];
  const sizeNote = sizeBy === "none" ? "" : `Dot size: ${sizeBy === "adt" ? "daily traffic" : "est. improvement cost"}.`;
  $("#legend").innerHTML = `<h4>${titles[lens]}</h4>` + keys.map((k) => {
    const c = sample[k];
    return `<div class="row"><span class="sw ${c.hollow ? "" : ""}" style="background:${c.color};${c.hollow ? "border-color:#9aa3ad" : ""}"></span>${esc(c.label)}<span class="cnt">${counts[k]}</span></div>`;
  }).join("") + `<div class="note">${badges ? badges + "<br>" : ""}${sizeNote}` +
    (bgOn && BG ? `<br>Small faint dots: the other ${fmtInt(BG.rows.length)} MA bridges (NBI 2025${lens === "condition" || lens === "owner" ? "" : ", not colored in this view"}).` : "") + `</div>`;
  $("#lensNote").textContent = L_.note;
}
function focusBridge(id) {
  const b = byId[id]; if (!b) return;
  map.flyTo([b.lat, b.lon], Math.max(map.getZoom(), 14), { duration: 0.8 });
}

/* ---------------- statewide background layer: all other MA bridges (PUBLIC NBI 2025, condition only) */
async function loadBackground() {
  try {
    const r = await fetch(`data/ma_background.json?t=${Date.now()}`, { cache: "no-store" });
    if (!r.ok) throw new Error(r.status);
    return await r.json();
  } catch (e) {
    return new Promise((resolve) => {
      const s = document.createElement("script");
      s.src = `data/ma_background.js?t=${Date.now()}`;
      s.onload = () => { resolve(window.MA_BACKGROUND); s.remove(); };
      s.onerror = () => resolve(null);
      document.head.appendChild(s);
    });
  }
}
function bgRecord(row) { return Object.fromEntries(BG.fields.map((f, i) => [f, row[i]])); }
function bgColor(b) {
  if (lens === "condition") { const c = conditionClass(b.lowest, b.condition); return c ? c.color : "#9aa3ad"; }
  if (lens === "owner") return COLORS.owner[b.owner] || "#9aa3ad";
  return "#9aa3ad";
}
function bgRadius() { const z = map.getZoom(); return z < 9 ? 2 : z < 11 ? 2.6 : z < 13 ? 3.5 : 5; }
function buildBackground() {
  if (!BG) return;
  bgRenderer = L.canvas({ padding: 0.5 });
  bgLayer = L.layerGroup();
  BG.rows.forEach((row) => {
    const b = bgRecord(row);
    const m = L.circleMarker([b.lat, b.lon], { renderer: bgRenderer, radius: bgRadius(), stroke: false, fillOpacity: 0.5, fillColor: bgColor(b) });
    m._bg = b;
    m.bindTooltip(() => `<b>${esc(b.carries)}</b> over ${esc(b.crosses)}<br>${esc(b.report_id)} · ${esc(b.county)} County<br>` +
      `${esc((conditionClass(b.lowest, b.condition) || { label: "No rating" }).label)} · statewide NBI record`, { className: "tip", direction: "top" });
    m.on("click", (e) => { L.DomEvent.stopPropagation(e); showBackgroundDetail(b); });
    bgLayer.addLayer(m);
  });
  if (bgOn) bgLayer.addTo(map);
  map.on("zoomend", () => { const r = bgRadius(); bgLayer.eachLayer((m) => m.setRadius(r)); });
}
function restyleBackground() {
  if (!bgLayer) return;
  const dim = lens !== "condition" && lens !== "owner";
  bgLayer.eachLayer((m) => m.setStyle({ fillColor: bgColor(m._bg), fillOpacity: dim ? 0.25 : 0.5 }));
}
function showBackgroundDetail(b) {
  selectedId = null; renderMarkers(); updateAboutSel(); updateHash();
  const cc = conditionClass(b.lowest, b.condition) || { color: "#ccc", label: "No rating", letter: "?" };
  $("#panel").innerHTML = `
    <button class="back" id="back">← Back to the list</button>
    <h3>${esc(b.carries)}</h3><div class="muted">over ${esc(b.crosses)}</div>
    <div class="muted">${esc(b.report_id)} · ${esc(b.county)} County · owner <b>${esc(b.owner)}</b></div>
    <div><span class="status-chip ${textColorFor(cc.color)}" style="background:${cc.color}">${esc(cc.letter)} · ${esc(cc.label)}</span>
      <span class="status-chip" style="background:${b.status_code === "A" ? "#5b6670" : "#191919"}">${esc(ITEM41_TEXT[b.status_code] || b.status_code)}</span></div>
    <dl class="kv" style="margin-top:10px"><dt>Lowest rating</dt><dd>${b.lowest ?? "?"}</dd><dt>Daily traffic</dt><dd>${fmtInt(b.adt)}</dd><dt>Built</dt><dd>${b.year_built ?? "?"}</dd></dl>
    <p class="muted" style="margin-top:12px">Statewide NBI 2025 record only <span class="tag pub">PUBLIC</span>. This bridge is not one of the 200 in the hackathon dataset, so there is no history, work order, report or Grok detail for it yet.</p>`;
  $("#back").addEventListener("click", () => renderList());
}
const ITEM41_TEXT = { A: "Open", B: "Open, pending action", D: "Open, temporary shoring", E: "Temporary structure", K: "Closed", P: "Posted for load", R: "Posted, other reasons" };

/* ---------------- ranked lists (side panel when nothing is selected) */
function listItem(b, i, val, sub) {
  const c = LENSES[lens].cls(b) || { color: "#ccc" };
  return `<div class="list-item" data-id="${esc(b.id)}"><span class="rank">${i + 1}</span><span class="dot" style="background:${c.color}"></span>` +
    `<span class="main"><b>${esc(b.carries)} · ${esc(b.town)}</b><span>${esc(b.report_id)} · ${esc(sub)}</span></span><span class="val">${val}</span></div>`;
}
function renderList() {
  const B = DATA.bridges.slice(), p = $("#panel");
  let html = "";
  if (lens === "condition") {
    const rows = B.filter((b) => b.lowest_rating != null && b.lowest_rating <= 5)
      .sort((a, b) => a.lowest_rating - b.lowest_rating || (b.adt || 0) * (b.detour_km || 1) - (a.adt || 0) * (a.detour_km || 1));
    html = `<h3>Poor and one-step-from-Poor</h3><p class="muted">${rows.length} bridges, worst rating first, then by traffic × detour (what a closure would cost).</p>` +
      rows.slice(0, 60).map((b, i) => listItem(b, i, `rated ${b.lowest_rating}`, `${b.status} · ${fmtInt(b.adt)} vehicles/day`)).join("");
  } else if (lens === "inspections") {
    const rows = B.filter((b) => b.months_to_due != null).sort((a, b) => a.months_to_due - b.months_to_due);
    html = `<h3>Inspections, most overdue first</h3><p class="muted">From the 2025 federal record unless a newer report is in the repo.</p>` +
      rows.slice(0, 60).map((b, i) => listItem(b, i, b.months_to_due < 0 ? `${Math.abs(b.months_to_due).toFixed(0)} mo late` : `in ${b.months_to_due.toFixed(0)} mo`,
        `last ${b.last_inspection || "?"} · every ${b.frequency_months} mo${b.fracture_critical ? " · FC" : ""}`)).join("");
  } else if (lens === "work") {
    const rows = B.filter((b) => b.open_wo_count).sort((a, b) => b.open_emergency - a.open_emergency || (b.oldest_open_days || 0) - (a.oldest_open_days || 0));
    html = `<h3>Work backlog</h3><p class="muted">Open emergencies first, then the oldest open work order. SIMULATED data.</p>` +
      rows.slice(0, 60).map((b, i) => listItem(b, i, `${fmtInt(b.open_wo_hours)} h`,
        `${plural(b.open_wo_count, "open WO")} · oldest ${fmtInt(b.oldest_open_days)} d${b.open_emergency ? " · ⚠ emergency" : ""}${b.winter_deferred ? " · ❄ " + b.winter_deferred : ""}`)).join("");
  } else if (lens === "owner") {
    const owners = {};
    B.forEach((b) => { const o = (owners[b.owner] ||= { n: 0, poor: 0, watch: 0, wo: 0, cost: 0 }); o.n++; o.poor += b.condition === "P"; o.watch += b.watch; o.wo += b.open_wo_count; o.cost += b.est_improvement_cost_usd || 0; });
    html = `<h3>Who has to act</h3><p class="muted">Owner (NBI Item 22). Towns and cities fund their own bridges.</p><div class="owner-cards">` +
      Object.entries(owners).sort((a, b) => b[1].n - a[1].n).map(([k, o]) =>
        `<div class="owner-card"><b><span class="dot" style="width:12px;height:12px;border-radius:50%;background:${COLORS.owner[k]}"></span>${esc(k)}</b>` +
        `${plural(o.n, "bridge")} · <b style="display:inline">${o.poor}</b> Poor · ${o.watch} rated 5<br>${fmtInt(o.wo)} open WOs · ${fmtMoney(o.cost)} est.</div>`).join("") + "</div>" +
      `<h4>Local bridges in Poor condition</h4>` +
      B.filter((b) => ["Town", "City"].includes(b.owner) && b.condition === "P").sort((a, b) => a.lowest_rating - b.lowest_rating)
        .map((b, i) => listItem(b, i, b.owner, `${b.status} · ${plural(b.open_wo_count, "open WO")}`)).join("");
  } else if (lens === "history") {
    const chronic = B.filter((b) => b.years_poor >= 5).sort((a, b) => b.years_poor - a.years_poor);
    const rec = B.filter((b) => b.recovered).sort((a, b) => (b.first_poor_year || 0) - (a.first_poor_year || 0));
    html = `<h3>Chronic Poor</h3><p class="muted">Poor without a break, up to 2025.</p>` +
      chronic.map((b, i) => listItem(b, i, `${b.years_poor} yrs`, `Poor since ${2026 - b.years_poor} · ${b.status}`)).join("") +
      `<h4>Brought back from Poor</h4>` + rec.map((b, i) => listItem(b, i, `now ${b.lowest_rating}`, `first Poor in ${b.first_poor_year}${b.year_reconstructed ? " · rebuilt " + b.year_reconstructed : ""}`)).join("");
  }
  p.innerHTML = html;
  p.querySelectorAll(".list-item").forEach((el) => el.addEventListener("click", () => { showDetail(el.dataset.id, true); }));
}

/* ---------------- bridge detail */
function sparkline(b) {
  const H = b.history || []; if (!H.length) return "<p class='muted'>No rating history.</p>";
  const W = 380, Ht = 110, x0 = 22, x1 = W - 6, y = (v) => 8 + (9 - v) * ((Ht - 24) / 9), x = (yr) => x0 + (yr - 1997) / (2025 - 1997) * (x1 - x0);
  const series = [[1, "#257de0", "Deck"], [2, "#f47230", "Super"], [3, "#00b894", "Sub"], [6, "#191919", "Lowest"]];
  let svg = `<svg class="spark" viewBox="0 0 ${W} ${Ht}" role="img" aria-label="Rating history">`;
  [9, 7, 5, 4, 2].forEach((v) => { svg += `<line x1="${x0}" x2="${x1}" y1="${y(v)}" y2="${y(v)}" stroke="${v === 4 ? "#dc3c3d" : "#eee"}" ${v === 4 ? 'stroke-dasharray="3 3"' : ""}/><text x="2" y="${y(v) + 4}" font-size="10" fill="#999">${v}</text>`; });
  series.forEach(([i, col, name]) => {
    const pts = H.filter((r) => r[i] != null).map((r) => `${x(r[0]).toFixed(1)},${y(r[i]).toFixed(1)}`);
    if (pts.length) svg += `<polyline points="${pts.join(" ")}" fill="none" stroke="${col}" stroke-width="${i === 6 ? 2.5 : 1.5}" opacity="${i === 6 ? 1 : 0.7}"/>`;
  });
  [1997, 2005, 2015, 2025].forEach((yr) => { svg += `<text x="${x(yr)}" y="${Ht - 2}" font-size="10" fill="#999" text-anchor="middle">${yr}</text>`; });
  svg += "</svg>";
  return svg + `<div class="muted">${series.map(([, c, n]) => `<span style="color:${c}">━</span> ${n}`).join(" &nbsp; ")} · dashed line = 4 (Poor)</div>`;
}
function showDetail(id, fly) {
  const b = byId[id]; if (!b) return;
  selectedId = id; renderMarkers(); updateAboutSel(); updateHash();
  if (fly) focusBridge(id);
  const cc = conditionClass(b.lowest_rating, b.condition) || { color: "#ccc", label: "?" };
  const rbox = (k, lab) => { const v = b.ratings[k]; const cls = v == null ? "" : v <= 4 ? "poor" : v === 5 ? "watch" : ""; return `<div class="rbox ${cls}"><div class="v">${v ?? "N"}</div><div class="l">${lab}</div></div>`; };
  const due = b.months_to_due == null ? "?" : b.months_to_due < 0 ? `<b style="color:var(--critical)">${Math.abs(b.months_to_due).toFixed(0)} months overdue</b>` : `in ${b.months_to_due.toFixed(0)} months`;
  const extras = [b.fracture_critical && `fracture-critical every ${b.fracture_critical} mo`, b.underwater && `underwater dive every ${b.underwater} mo`, b.special && `special every ${b.special} mo`].filter(Boolean);
  const wo = b.open_work_orders.length
    ? `<table class="mini"><tr><th>Work</th><th>Status</th><th>Crew</th><th>h</th><th>Age</th></tr>` + b.open_work_orders.map((w) =>
      `<tr><td>${w.category === "Emergency" ? "⚠ " : ""}${esc(w.type)}<br><span class="muted">${esc(w.id)} · ${esc(w.category)}</span></td><td>${w.status === "Deferred - winter" ? "❄ " : ""}${esc(w.status)}</td><td>${esc(w.crew)}</td><td>${fmtInt(w.est_hours)}</td><td>${fmtInt(w.age_days)} d</td></tr>`).join("") + "</table>"
    : `<p class="muted">No open work order.${b.condition === "P" ? " <b style='color:var(--critical)'>Poor bridge with nothing open.</b>" : ""}</p>`;
  const elems = b.elements.length ? b.elements.map((e) =>
    `<div style="margin:4px 0"><div style="display:flex;justify-content:space-between;font-size:13px"><span>${esc(e.element)}</span><span>${Math.round(e.poor_or_severe_share * 100)}% poor/severe</span></div>` +
    `<div class="bar"><span style="width:${(e.poor_or_severe_share - e.severe_share) * 100}%;background:${COLORS.serious}"></span><span style="width:${e.severe_share * 100}%;background:${COLORS.poor}"></span></div></div>`).join("") +
    `<div class="muted">orange = poor (CS3), red = severe (CS4) share of the element</div>` : "";
  const docs = b.documents.length ? b.documents.map((d) =>
    `<div class="doc"><a href="${esc(d.path)}" target="_blank" rel="noopener">${esc(d.file)}</a> <span class="tag ${d.source === "PUBLIC" ? "pub" : "sim"}">${d.source}</span><span class="tag">${esc(d.kind)}</span></div>`).join("") : `<p class="muted">No report in the repo for this bridge.</p>`;
  const constraints = [b.historic_flag && `Historic: ${b.historic}`, b.scour && b.scour !== "Stable" && `Scour: ${b.scour} (Item 113 = ${b.scour_code})`,
    b.low_clearance && `Low clearance under: ${b.under_clearance_m} m`, b.over_water && "Crosses water", b.nhs && "National Highway System", b.strahnet && "Strategic (STRAHNET) route"].filter(Boolean);
  $("#panel").innerHTML = `
    <button class="back" id="back">← Back to the list</button>
    <h3>${esc(b.carries)}</h3>
    <div class="muted">over ${esc(b.crosses)}</div>
    <div class="muted">${esc(b.report_id)} · ${esc(b.town)} · ${esc(b.district)} · owner <b>${esc(b.owner)}</b></div>
    <div><span class="status-chip ${textColorFor(cc.color)}" style="background:${cc.color}">${esc(cc.letter)} · ${esc(cc.label)}</span>
      <span class="status-chip" style="background:${b.status_code === "A" ? "#5b6670" : "#191919"}">${STATUS_BADGE[b.status_code] ? STATUS_BADGE[b.status_code] + " · " : ""}${esc(b.status)}</span></div>
    ${b.years_poor ? `<div class="muted">Poor for <b>${b.years_poor}</b> consecutive NBI years.</div>` : b.recovered ? `<div class="muted">Was Poor (first in ${b.first_poor_year}); no longer Poor.</div>` : ""}
    <h4>Ratings (2025 NBI, 0-9) <span class="tag">DERIVED</span></h4>
    <div class="ratings">${rbox("deck", "Deck 58")}${rbox("superstructure", "Super 59")}${rbox("substructure", "Sub 60")}${rbox("channel", "Channel 61")}${rbox("culvert", "Culvert 62")}</div>
    <h4>Rating history 1997-2025</h4>${sparkline(b)}
    <h4>Inspection</h4>
    <dl class="kv"><dt>Last inspection</dt><dd>${esc(b.last_inspection || "?")}<br><span class="muted">${esc(b.last_inspection_source)}</span></dd>
      <dt>Frequency</dt><dd>every ${b.frequency_months} months</dd><dt>Next due</dt><dd>${esc(b.next_due || "?")} · ${due}</dd>
      ${extras.length ? `<dt>Extra regimes</dt><dd>${extras.join("<br>")}</dd>` : ""}</dl>
    <h4>Open work orders <span class="tag sim">SIMULATED</span></h4>${wo}
    ${b.closed_last_12m ? `<div class="muted">${plural(b.closed_last_12m, "work order")} closed in the last 12 months.</div>` : ""}
    ${elems ? `<h4>Worst elements <span class="tag">DERIVED</span></h4>${elems}` : ""}
    <h4>Cost and consequence</h4>
    <dl class="kv"><dt>Est. improvement cost</dt><dd>${fmtMoney(b.est_improvement_cost_usd)} <span class="muted">(NBI Item 96, planning estimate)</span></dd>
      ${b.work_proposed ? `<dt>Work proposed</dt><dd>${esc(b.work_proposed)}</dd>` : ""}
      <dt>Daily traffic</dt><dd>${fmtInt(b.adt)} vehicles · ${b.truck_pct ?? "?"}% trucks</dd><dt>Detour if closed</dt><dd>${b.detour_km ?? "?"} km</dd></dl>
    <h4>Structure and constraints</h4>
    <dl class="kv"><dt>Built</dt><dd>${b.year_built ?? "?"}${b.year_reconstructed ? ` · rebuilt ${b.year_reconstructed}` : ""}</dd><dt>Material</dt><dd>${esc(b.material)}</dd><dt>Length</dt><dd>${b.length_m ?? "?"} m</dd></dl>
    ${constraints.length ? `<div style="margin-top:6px">${constraints.map((c) => `<span class="tag">${esc(c)}</span>`).join("")}</div>` : ""}
    <h4>Documents</h4>${docs}
  `;
  $("#back").addEventListener("click", () => { selectedId = null; renderMarkers(); renderList(); updateAboutSel(); updateHash(); });
}

/* ---------------- table */
const COLS = [
  ["report_id", "Report ID"], ["town", "Town"], ["carries", "Carries"], ["owner", "Owner"], ["condition", "Cond."],
  ["lowest_rating", "Lowest", true], ["status", "Status"], ["months_to_due", "Due (months)", true], ["open_wo_count", "Open WOs", true],
  ["open_wo_hours", "Open h", true], ["adt", "Traffic/day", true], ["est_improvement_cost_usd", "Est. cost", true],
];
function renderTable() {
  const q = $("#search").value.trim().toLowerCase();
  let rows = DATA.bridges.filter((b) => !q || [b.report_id, b.town, b.carries, b.crosses, b.owner].join(" ").toLowerCase().includes(q));
  const { key, asc } = tableSort;
  rows.sort((a, b) => { const x = a[key], y = b[key]; if (x == null) return 1; if (y == null) return -1; return (x > y ? 1 : x < y ? -1 : 0) * (asc ? 1 : -1); });
  $("#table").innerHTML = `<thead><tr>${COLS.map(([k, l]) => `<th data-k="${k}" class="${k === key ? "sorted" + (asc ? " asc" : "") : ""}">${l}</th>`).join("")}</tr></thead><tbody>` +
    rows.map((b) => `<tr data-id="${esc(b.id)}">${COLS.map(([k, , n]) => {
      let v = b[k];
      if (k === "est_improvement_cost_usd") v = fmtMoney(v); else if (k === "adt" || k === "open_wo_hours") v = fmtInt(v);
      else if (k === "months_to_due") v = v == null ? "–" : v.toFixed(0);
      return `<td class="${n ? "num" : ""}">${esc(v ?? "–")}</td>`;
    }).join("")}</tr>`).join("") + "</tbody>";
  $("#table").querySelectorAll("th").forEach((th) => th.addEventListener("click", () => {
    tableSort = { key: th.dataset.k, asc: tableSort.key === th.dataset.k ? !tableSort.asc : true }; renderTable();
  }));
  $("#table").querySelectorAll("tbody tr").forEach((tr) => tr.addEventListener("click", () => {
    showDetail(tr.dataset.id, true); document.getElementById("tool").scrollIntoView({ behavior: "smooth" });
  }));
}

/* ---------------- history slider */
function setYear(y) {
  year = y; $("#year").value = y; $("#yearLabel").textContent = y;
  let n = 0, poor = 0, watch = 0;
  DATA.bridges.forEach((b) => { const r = historyRow(b, y); if (r && r[6] != null) { n++; poor += r[6] <= 4; watch += r[6] === 5; } });
  $("#yearStats").textContent = `${n} bridges on record · ${poor} Poor · ${watch} rated 5`;
  renderMarkers(); renderLegend(); updateHash();
}
function togglePlay() {
  if (playTimer) { clearInterval(playTimer); playTimer = null; $("#play").textContent = "▶ Play"; return; }
  if (year >= 2025) setYear(1997);
  $("#play").textContent = "❚❚ Pause";
  playTimer = setInterval(() => { if (year >= 2025) return togglePlay(); setYear(year + 1); }, 700);
}

/* ---------------- Grok */
const EXAMPLES = [
  "Which bridges should District 1 look at first this winter, and why?",
  "Town-owned bridges that are Poor with no open work order",
  "Which open emergency work orders are oldest, and what are they for?",
  "Which bridges rated 5 carry the most traffic?",
];
async function checkGrok() {
  try {
    const r = await fetch("/api/health", { cache: "no-store" });
    const j = await r.json();
    grokOnline = !!j.grok;
    $("#grokStatus").textContent = grokOnline ? `connected · ${j.model}` : "server running, but no XAI_API_KEY in .env";
  } catch (e) {
    grokOnline = false;
    $("#grokStatus").textContent = "offline: run python map/server.py";
  }
}
function md(text) {
  const lines = esc(text).replace(/\*\*(.+?)\*\*/g, "<b>$1</b>").split(/\n/);
  let out = "", inList = false;
  lines.forEach((l) => {
    const m = l.match(/^\s*[-*•]\s+(.*)/);
    if (m) { if (!inList) { out += "<ul>"; inList = true; } out += `<li>${m[1]}</li>`; }
    else { if (inList) { out += "</ul>"; inList = false; } if (l.trim()) out += `<p>${l}</p>`; }
  });
  return out + (inList ? "</ul>" : "");
}
function updateAboutSel() {
  const b = selectedId && byId[selectedId];
  $("#aboutSelWrap").hidden = !b;
  if (b) $("#aboutSelName").textContent = b.report_id;
}
async function askGrok(question) {
  const box = $("#grokAnswer");
  if (!question) return;
  box.hidden = false;
  if (!grokOnline) { box.innerHTML = `<p>Grok needs the local server. In a terminal at the repo root run <b>python map/server.py</b>, then open http://localhost:8000.</p>`; return; }
  const bridgeId = selectedId && $("#aboutSel").checked ? selectedId : null;
  $("#grokAsk").disabled = true; box.innerHTML = `<p class="muted">Grok is reading the bridge data…</p>`;
  try {
    const r = await fetch("/api/ask", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ question, bridge_id: bridgeId }) });
    const j = await r.json();
    if (!r.ok) throw new Error(j.error || r.status);
    highlightIds = new Set(j.bridge_ids || []);
    renderMarkers();
    box.innerHTML = md(j.answer) + `<div class="grok-meta">${esc(j.model)} · advisory, an engineer decides` +
      (j.bridge_ids && j.bridge_ids.length ? ` · <button class="chip" id="showHl">Show ${j.bridge_ids.length} on map</button> <button class="chip" id="clearHl">Clear</button>` : "") + "</div>";
    const show = $("#showHl"), clear = $("#clearHl");
    if (show) show.onclick = () => { const pts = [...highlightIds].map((i) => [byId[i].lat, byId[i].lon]); if (pts.length) map.fitBounds(pts, { padding: [40, 40], maxZoom: 15 }); };
    if (clear) clear.onclick = () => { highlightIds = new Set(); renderMarkers(); };
  } catch (e) {
    box.innerHTML = `<p style="color:var(--critical)">Grok error: ${esc(e.message)}</p>`;
  } finally { $("#grokAsk").disabled = false; }
}

/* ---------------- shareable links: #lens=work&bridge=<id>&year=2010&zoom=boston */
function updateHash() {
  const p = new URLSearchParams();
  if (lens !== "condition") p.set("lens", lens);
  if (selectedId) p.set("bridge", selectedId);
  if (lens === "history") p.set("year", year);
  history.replaceState(null, "", p.toString() ? "#" + p.toString() : location.pathname);
}
function applyHash() {
  const p = new URLSearchParams(location.hash.slice(1));
  if (p.get("year")) year = +p.get("year");
  if (p.get("lens") && LENSES[p.get("lens")]) setLens(p.get("lens"));
  if (p.get("zoom") && VIEWS[p.get("zoom")]) map.fitBounds(VIEWS[p.get("zoom")]);
  if (p.get("bridge") && byId[p.get("bridge")]) showDetail(p.get("bridge"), !p.get("zoom"));
}

/* ---------------- wiring */
function setLens(l) {
  lens = l;
  document.querySelectorAll(".lenses button").forEach((b) => b.classList.toggle("active", b.dataset.lens === l));
  $("#historyBar").hidden = l !== "history";
  if (l === "history") setYear(year);
  renderMarkers(); renderLegend(); restyleBackground();
  if (!selectedId) renderList();
  updateHash();
}
document.addEventListener("DOMContentLoaded", async () => {
  initMap();
  document.querySelectorAll(".lenses button").forEach((b) => b.addEventListener("click", () => setLens(b.dataset.lens)));
  document.querySelectorAll("[data-zoom]").forEach((b) => b.addEventListener("click", () => map.flyToBounds(VIEWS[b.dataset.zoom], { duration: 0.8 })));
  $("#bgToggle").addEventListener("change", (e) => { bgOn = e.target.checked; if (bgLayer) bgOn ? bgLayer.addTo(map) : map.removeLayer(bgLayer); renderLegend(); });
  $("#sizeBy").addEventListener("change", (e) => { sizeBy = e.target.value; renderMarkers(); renderLegend(); });
  $("#fullscreen").addEventListener("click", () => { const t = $("#tool"); document.fullscreenElement ? document.exitFullscreen() : t.requestFullscreen(); });
  document.addEventListener("fullscreenchange", () => setTimeout(() => map.invalidateSize(), 200));
  $("#year").addEventListener("input", (e) => setYear(+e.target.value));
  $("#play").addEventListener("click", togglePlay);
  $("#search").addEventListener("input", renderTable);
  $("#grokAsk").addEventListener("click", () => askGrok($("#grokQ").value.trim()));
  $("#grokQ").addEventListener("keydown", (e) => { if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); askGrok($("#grokQ").value.trim()); } });
  $("#grokExamples").innerHTML = EXAMPLES.map((q) => `<button>${esc(q)}</button>`).join("");
  $("#grokExamples").querySelectorAll("button").forEach((b) => b.addEventListener("click", () => { $("#grokQ").value = b.textContent; askGrok(b.textContent); }));
  try {
    await refresh(true);
    BG = await loadBackground(); buildBackground(); renderLegend();
    const pts = BG ? BG.rows.map((r) => [r[2], r[3]]) : DATA.bridges.map((b) => [b.lat, b.lon]);
    VIEWS.all = L.latLngBounds(pts).pad(0.03); map.fitBounds(VIEWS.all);
  } catch (e) { $("#headline").textContent = "Could not load map/data/bridge_status.json. Run: python scripts/build_map_data.py"; return; }
  applyHash();
  checkGrok();
  setInterval(() => refresh(false).catch(() => {}), REFRESH_MS);
});
