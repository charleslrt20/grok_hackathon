"""Two custom components (st.components.v2, inline HTML/CSS/JS, nothing to install).

reports_table: the All reports list. Drag rows by the ☰ handle (or focus it and use the arrow keys)
               to reorder; click a row to open it; click "Map" to see the bridge on the map.
bridge_map:    a Leaflet map (OpenStreetMap tiles, Mass511-like layout) of the bridges, coloured by urgency.

All text goes into the DOM with textContent, never innerHTML: report text comes from PDFs.
"""

import streamlit as st

TABLE_CSS = """
:host { display:block; font-family: inherit; }
.rt table { width:100%; border-collapse:collapse; font-size:.95rem; color:#141414; background:#fff;
  border:1px solid #dcdcdc; }
.rt th { text-align:left; font-weight:700; font-size:.82rem; letter-spacing:.04em; text-transform:uppercase;
  color:#535353; background:#f2f2f2; padding:.7rem .6rem; border-bottom:2px solid #dcdcdc; white-space:nowrap; }
.rt td { padding:.65rem .6rem; border-bottom:1px solid #dcdcdc; vertical-align:middle; }
.rt tbody tr { cursor:pointer; }
.rt tbody tr:hover td:not(.urg):not(.bad):not(.done) { background:#e8eef4; }
.rt tbody tr:hover td.bridge { text-decoration:underline; }
.rt td.h, .rt th.h { width:34px; text-align:center; padding:0 .2rem; }
.rt .grip { cursor:grab; color:#707070; font-size:1.1rem; user-select:none; display:inline-block; padding:.3rem .35rem;
  border-radius:3px; line-height:1; }
.rt .grip:hover, .rt .grip:focus { background:#dcdcdc; color:#141414; outline:none; }
.rt .grip:focus-visible { outline:3px solid #3e94cf; }
.rt td.urg { font-weight:700; white-space:nowrap; width:110px; }
.rt td.u-Immediate { background:#cd0d0d; color:#fff; }
.rt td.u-ASAP { background:#c75000; color:#fff; }
.rt td.u-Prioritize { background:#f6c51b; color:#141414; }
.rt td.u-Schedule, .rt td.u-none { background:#f2f2f2; color:#535353; }
.rt td.bridge { font-weight:700; white-space:nowrap; color:#14558f; }
.rt td.nowrap { white-space:nowrap; }
.rt td.num { text-align:center; white-space:nowrap; }
.rt td.bad { background:#fcf3f3; color:#cd0d0d; font-weight:700; }
.rt td.done { background:#d7e7dd; color:#1c432c; font-weight:600; }
.rt td.money { white-space:nowrap; font-variant-numeric: tabular-nums; }
.rt td.m { white-space:nowrap; width:70px; }
.rt a.maplink { color:#14558f; font-weight:600; text-decoration:underline; padding:.2rem 0; }
.rt a.maplink:hover { color:#0e3c64; }
.rt .na { color:#9a9a9a; }
.rt tr.dragging td { opacity:.4; }
.rt tr.over-top td { box-shadow: inset 0 3px 0 #14558f; }
.rt tr.over-bot td { box-shadow: inset 0 -3px 0 #14558f; }
"""

TABLE_JS = """
export default function (component) {
  const { parentElement, data, setStateValue, setTriggerValue } = component;
  const root = parentElement.querySelector('.rt');
  let rows = (data && data.rows ? data.rows : []).slice();
  const cols = data && data.columns ? data.columns : [];
  let dragFrom = null;

  const td = (text, cls) => { const c = document.createElement('td'); if (cls) c.className = cls; c.textContent = text ?? ''; return c; };
  const commit = () => { render(); setStateValue('order', rows.map(r => r.id)); };
  const move = (from, to) => {
    if (to < 0 || to >= rows.length || from === to) return;
    const [r] = rows.splice(from, 1); rows.splice(to, 0, r); commit();
    const g = root.querySelectorAll('.grip')[to]; if (g) g.focus();
  };

  function render() {
    const table = document.createElement('table');
    const thead = table.createTHead().insertRow();
    const th = (t, cls) => { const h = document.createElement('th'); h.textContent = t; if (cls) h.className = cls; thead.appendChild(h); };
    th('', 'h'); cols.forEach(c => th(c.label)); th('Map');
    const body = table.createTBody();
    rows.forEach((r, i) => {
      const tr = body.insertRow();
      tr.dataset.i = i;
      const h = document.createElement('td'); h.className = 'h';
      const grip = document.createElement('span');
      grip.className = 'grip'; grip.textContent = '☰'; grip.tabIndex = 0;
      grip.title = 'Drag to move this report up or down (or use the arrow keys)';
      grip.setAttribute('aria-label', 'Move report ' + (r.label || ''));
      grip.addEventListener('mousedown', () => { tr.draggable = true; });
      grip.addEventListener('click', e => e.stopPropagation());
      grip.addEventListener('keydown', e => {
        if (e.key === 'ArrowUp') { e.preventDefault(); move(i, i - 1); }
        if (e.key === 'ArrowDown') { e.preventDefault(); move(i, i + 1); }
      });
      h.appendChild(grip); tr.appendChild(h);
      cols.forEach(c => { const cell = r.cells[c.key] || {}; tr.appendChild(td(cell.text, cell.cls)); });
      const m = document.createElement('td'); m.className = 'm';
      if (r.map) {
        const a = document.createElement('a'); a.href = '#'; a.className = 'maplink'; a.textContent = 'Map';
        a.title = 'Show this bridge on the map';
        a.addEventListener('click', e => { e.preventDefault(); e.stopPropagation(); setTriggerValue('map', r.id); });
        m.appendChild(a);
      } else { const s = document.createElement('span'); s.className = 'na'; s.textContent = '–'; m.appendChild(s); }
      tr.appendChild(m);

      tr.addEventListener('click', () => setTriggerValue('open', r.id));
      tr.addEventListener('dragstart', e => { dragFrom = i; tr.classList.add('dragging'); e.dataTransfer.effectAllowed = 'move'; e.dataTransfer.setData('text/plain', String(i)); });
      tr.addEventListener('dragend', () => { tr.draggable = false; tr.classList.remove('dragging'); clear(); });
      tr.addEventListener('dragover', e => {
        if (dragFrom === null) return;
        e.preventDefault(); clear();
        const box = tr.getBoundingClientRect();
        tr.classList.add(e.clientY < box.top + box.height / 2 ? 'over-top' : 'over-bot');
      });
      tr.addEventListener('drop', e => {
        e.preventDefault();
        if (dragFrom === null) return;
        const box = tr.getBoundingClientRect();
        let to = e.clientY < box.top + box.height / 2 ? i : i + 1;
        if (dragFrom < to) to -= 1;
        const from = dragFrom; dragFrom = null; clear();
        move(from, to);
      });
    });
    root.replaceChildren(table);
  }
  const clear = () => root.querySelectorAll('tr').forEach(t => t.classList.remove('over-top', 'over-bot'));
  render();
}
"""

MAP_CSS = """
.bm { width:100%; border:1px solid #dcdcdc; }
.bm .leaflet-popup-content { font-family: "Noto Sans", Helvetica, Arial, sans-serif; margin:.8rem 1rem; min-width:210px; }
.bm .pp-u { display:inline-block; color:#fff; font-size:.72rem; font-weight:700; letter-spacing:.04em;
  text-transform:uppercase; padding:.1rem .45rem; border-radius:2px; }
.bm .pp-b { font-size:1.15rem; font-weight:700; margin-top:.35rem; color:#141414; }
.bm .pp-b span { font-weight:500; color:#535353; font-size:.95rem; margin-left:.3rem; }
.bm .pp-p { color:#535353; font-size:.88rem; margin:.1rem 0 .3rem 0; }
.bm .pp-c { color:#cd0d0d; font-weight:600; font-size:.85rem; }
.bm .pp-btn { margin-top:.6rem; width:100%; background:#14558f; color:#fff; border:none; border-radius:3px;
  padding:.5rem .7rem; font-weight:600; font-size:.85rem; letter-spacing:.06em; text-transform:uppercase; cursor:pointer; }
.bm .pp-btn:hover { background:#0e3c64; }
"""

MAP_JS = """
const LEAFLET_JS = 'https://unpkg.com/leaflet@1.9.4/dist/leaflet-src.esm.js';
const LEAFLET_CSS = 'https://unpkg.com/leaflet@1.9.4/dist/leaflet.css';

export default function (component) {
  const { parentElement, data, setTriggerValue } = component;
  if (!document.querySelector('link[data-leaflet]')) {
    const l = document.createElement('link');
    l.rel = 'stylesheet'; l.href = LEAFLET_CSS; l.dataset.leaflet = '1';
    document.head.appendChild(l);
  }
  const el = parentElement.querySelector('.bm');
  el.style.height = (data.height || 600) + 'px';

  import(LEAFLET_JS).then((L) => {
    if (!el._map) {
      el._map = L.map(el, { zoomControl: true });
      L.tileLayer('https://tile.openstreetmap.org/{z}/{x}/{y}.png', {
        attribution: '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors', maxZoom: 19,
      }).addTo(el._map);
      el._layer = L.layerGroup().addTo(el._map);
    }
    const map = el._map;
    el._layer.clearLayers();
    const markers = {};
    const pts = data.points || [];
    pts.forEach(p => {
      const focus = p.id === data.focus;
      if (p.conflicts) {
        L.circleMarker([p.lat, p.lon], { radius: focus ? 18 : 14, color: '#cd0d0d', weight: 2, dashArray: '3 3',
          fill: false, interactive: false }).addTo(el._layer);
      }
      const m = L.circleMarker([p.lat, p.lon], { radius: focus ? 12 : 8, color: focus ? '#141414' : '#fff',
        weight: focus ? 3 : 2, fillColor: p.color, fillOpacity: 1 }).addTo(el._layer);

      const div = document.createElement('div');
      const u = document.createElement('span'); u.className = 'pp-u'; u.style.background = p.color; u.textContent = p.urgency;
      const b = document.createElement('div'); b.className = 'pp-b'; b.textContent = p.bdept;
      const t = document.createElement('span'); t.textContent = p.town; b.appendChild(t);
      const pl = document.createElement('div'); pl.className = 'pp-p'; pl.textContent = p.place || '';
      div.append(u, b, pl);
      if (p.conflicts) { const c = document.createElement('div'); c.className = 'pp-c'; c.textContent = '⚠ ' + p.conflicts + ' conflict(s) in the records'; div.appendChild(c); }
      const btn = document.createElement('button'); btn.className = 'pp-btn'; btn.textContent = 'Review this report';
      btn.addEventListener('click', () => setTriggerValue('open', p.report));
      div.appendChild(btn);
      m.bindPopup(div);
      m.bindTooltip(p.bdept + ' · ' + p.town + ' · ' + p.urgency);
      m.on('click', () => setTriggerValue('select', p.id));
      markers[p.id] = m;
    });

    if (el._viewKey !== data.view_key) {
      el._viewKey = data.view_key;
      if (data.focus && markers[data.focus]) {
        map.setView(markers[data.focus].getLatLng(), 16);
      } else if (pts.length) {
        map.fitBounds(pts.map(p => [p.lat, p.lon]), { padding: [40, 40], maxZoom: 14 });
      } else {
        map.setView([42.25, -71.8], 8);
      }
    }
    if (data.focus && markers[data.focus]) markers[data.focus].openPopup();
    setTimeout(() => map.invalidateSize(), 60);
  });
}
"""

_table = st.components.v2.component("bt_reports_table", html='<div class="rt"></div>', css=TABLE_CSS, js=TABLE_JS)
_map = st.components.v2.component("bt_bridge_map", html='<div class="bm"></div>', css=MAP_CSS, js=MAP_JS,
                                  isolate_styles=False)


def _noop() -> None:
    pass


def reports_table(columns: list[dict], rows: list[dict], key: str):
    """columns: [{key, label}]; rows: [{id, label, map: bool, cells: {key: {text, cls}}}].
    Returns the result: .order (ids after a drag), .open / .map (id clicked, one-shot)."""
    return _table(data={"columns": columns, "rows": rows}, key=key, height="content",
                  on_order_change=_noop, on_open_change=_noop, on_map_change=_noop)


def bridge_map(points: list[dict], focus: str | None, view_key: str, height: int, key: str):
    """points: [{id, report, lat, lon, color, urgency, bdept, town, place, conflicts}].
    Returns the result: .select (bridge id clicked) and .open (report id), both one-shot."""
    return _map(data={"points": points, "focus": focus, "view_key": view_key, "height": height}, key=key,
                height=height + 4, on_select_change=_noop, on_open_change=_noop)
