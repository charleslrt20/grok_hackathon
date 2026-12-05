"""The Map tab's live map: a deck.gl map and its diagram in one custom component (st.components.v2).

Streamlit's own pydeck chart can't tell Python where the map is, so the diagram could not follow
panning and zooming. Here both live in the browser: every time the map moves, the panel beside it
recounts the bridges inside the visible area (donut by urgency or NBI condition, columns by part of
the bridge, "act first" list). Filters still rerun the page, but the component keeps its map and
flies smoothly to the bridges left instead of reloading.

deck.gl and MapLibre load from unpkg; the basemap is CARTO's light vector style, as with pydeck before.
All report text goes into the DOM with textContent or escaped, never as raw HTML: it comes from PDFs.
"""

import hashlib

import streamlit as st

from ui.map_panel import (CONDITION, CONDITION_ORDER, CONDITION_STYLE, FINDINGS, ORDER, URGENCY_STYLE, _boundary,
                          _inventory, _statewide, _view, map_points, nbi_points)

DECK_URL = "https://unpkg.com/deck.gl@9.1.14/dist.min.js"
MAPLIBRE_URL = "https://unpkg.com/maplibre-gl@4.7.1/dist/maplibre-gl"  # + .js / .css
BASEMAP = "https://basemaps.cartocdn.com/gl/positron-gl-style/style.json"  # CARTO light, no key
PARTS = {"DECK": "Deck", "SUPER": "Superstructure", "SUB": "Substructure", "CHANNEL": "Channel / scour",
         "CULVERT": "Culvert"}
PART_ORDER = [*PARTS.values(), "Other"]

CSS = """
:host { display:block; font-family:"Noto Sans VF","Noto Sans",Helvetica,Arial,sans-serif; color:#141414; }
.lm { display:grid; grid-template-columns:minmax(0,3fr) minmax(300px,2fr); gap:1.6rem; align-items:start; }
@media (max-width: 900px) { .lm { grid-template-columns:1fr; } }
.lm-map { position:relative; width:100%; border:1px solid #dcdcdc; background:#f2f2f2; overflow:hidden; }
.lm-map canvas { outline:none; }
.lm-map .maplibregl-ctrl-attrib { font-size:11px; }
.lm-wait { position:absolute; inset:0; display:flex; align-items:center; justify-content:center; color:#535353; }
.lm-side { background:#fff; border:1px solid #dcdcdc; box-shadow:0 .25rem .5rem rgba(0,0,0,.08); padding:0 1.2rem 1.1rem; }
.lm-h { text-align:center; font-size:1.3rem; font-weight:500; padding:.9rem 0 .8rem; margin:0 -1.2rem .3rem;
  border-bottom:2px solid #dcdcdc; }
.lm-h small { display:block; font-size:.9rem; color:#535353; margin-top:.15rem; }
.lm-sub { font-size:.76rem; font-weight:700; letter-spacing:.06em; text-transform:uppercase; color:#535353;
  margin:.85rem 0 .35rem; }
.lm-donut { display:flex; align-items:center; gap:1.1rem; }
.lm-donut svg { flex:none; width:170px; height:170px; }
.lm-donut circle.s { fill:none; transition: stroke-dasharray .45s ease, stroke-dashoffset .45s ease; }
.lm-num { font-size:34px; font-weight:700; fill:#141414; }
.lm-cap { font-size:12px; fill:#535353; }
.lm-leg { list-style:none; margin:0; padding:0; flex:1; min-width:0; }
.lm-leg li { display:flex; align-items:center; gap:.5rem; padding:.28rem 0; border-bottom:1px solid #f2f2f2;
  font-size:.92rem; transition: opacity .3s; }
.lm-leg li.zero { opacity:.38; }
.lm-leg i { width:12px; height:12px; border-radius:50%; flex:none; }
.lm-leg span { flex:1; font-weight:600; }
.lm-leg em { font-style:normal; color:#535353; font-size:.82rem; font-weight:400; margin-left:.25rem; }
.lm-leg b { font-variant-numeric:tabular-nums; min-width:1.6rem; text-align:right; }
.lm-cols { display:flex; align-items:flex-end; gap:.6rem; height:130px; border-bottom:1px solid #dcdcdc; padding-top:1.2rem; }
.lm-col { flex:1; display:flex; flex-direction:column; align-items:center; justify-content:flex-end; height:100%; }
.lm-col b { font-size:.9rem; margin-bottom:.15rem; font-variant-numeric:tabular-nums; }
.lm-col div { width:70%; max-width:42px; background:#14558f; border-radius:2px 2px 0 0; transition: height .45s ease;
  min-height:0; }
.lm-coll { display:flex; gap:.6rem; }
.lm-coll span { flex:1; text-align:center; font-size:.74rem; color:#535353; line-height:1.2; padding-top:.3rem; }
.lm-foot { font-size:.88rem; color:#535353; border-top:1px solid #dcdcdc; padding-top:.6rem; margin-top:.8rem; line-height:1.5; }
.lm-foot b { color:#141414; } .lm-foot b.bad { color:#cd0d0d; }
.lm-crit { border-left:8px solid #cd0d0d; background:#fff; margin-top:.8rem; padding:.55rem .8rem;
  box-shadow:0 .2rem .4rem rgba(0,0,0,.1); }
.lm-crit h4 { margin:0 0 .25rem; font-size:.76rem; letter-spacing:.06em; text-transform:uppercase; color:#cd0d0d; }
.lm-crit button { display:block; width:100%; text-align:left; background:none; border:none; padding:.22rem 0;
  font:inherit; font-size:.92rem; font-weight:600; color:#141414; text-decoration:underline; text-underline-offset:3px;
  cursor:pointer; }
.lm-crit button:hover { color:#14558f; }
.lm-crit button:focus-visible { outline:3px solid #3e94cf; }
.lm-empty { color:#535353; font-size:.95rem; padding:1rem 0; }
.lm-hint { font-size:.82rem; color:#707070; margin-top:.6rem; }
"""

JS = r"""
const DECK_URL = '__DECK_URL__', ML_URL = '__ML_URL__', BASEMAP = '__BASEMAP__';
function script(url, ready) {
  if (ready()) return Promise.resolve();
  window.__btLibs = window.__btLibs || {};
  if (!window.__btLibs[url]) window.__btLibs[url] = new Promise((res, rej) => {
    const s = document.createElement('script'); s.src = url; s.async = true;
    s.onload = () => res(); s.onerror = rej; document.head.appendChild(s);
  });
  return window.__btLibs[url];
}
const loadLibs = () => Promise.all([script(DECK_URL, () => window.deck && window.deck.MapboxOverlay),
                                    script(ML_URL + '.js', () => window.maplibregl)]).then(() => window.deck);
const esc = t => String(t ?? '').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const el = (tag, cls, text) => { const e = document.createElement(tag); if (cls) e.className = cls; if (text != null) e.textContent = text; return e; };
const SVGNS = 'http://www.w3.org/2000/svg';
const WORLD = [[-179.9, -85], [179.9, -85], [179.9, 85], [-179.9, 85]];

function tooltip({object}) {
  if (!object || !object.title) return null;
  const o = object;
  return { html: `<div style="font-size:13px;line-height:1.45;max-width:340px">
      <b style="font-size:14px">${esc(o.title)}</b><br/><span style="color:#5b6472">${esc(o.sub)}</span><br/>
      <b>${esc(o.l1b)}</b>${esc(o.l1)}<br/>${esc(o.l2)}<br/>${esc(o.l3)}${o.l4 ? '<br/>' + esc(o.l4) : ''}
      <div style="color:#5b6472">NBI condition: ${esc(o.nbi)}</div><div style="color:#b45309">${esc(o.foot)}</div></div>`,
    style: { backgroundColor:'#fff', color:'#141414', border:'1px solid #dcdcdc', borderRadius:'4px',
             padding:'8px 10px', boxShadow:'0 .25rem .5rem rgba(0,0,0,.15)', fontFamily:'inherit' } };
}

export default function (component) {
  const { parentElement, data, setTriggerValue } = component;
  const root = parentElement.querySelector('.lm');
  const S = root._s || (root._s = {});
  S.data = data; S.setTrigger = setTriggerValue;

  if (!S.built) {
    S.built = true;
    const css = document.createElement('link'); css.rel = 'stylesheet'; css.href = ML_URL + '.css';
    root.parentNode.insertBefore(css, root);
    S.mapEl = el('div', 'lm-map'); S.mapEl.appendChild(el('div', 'lm-wait', 'Loading the map…'));
    S.side = el('div', 'lm-side');
    root.append(S.mapEl, S.side);
  }
  S.mapEl.style.height = (data.height || 560) + 'px';

  loadLibs().then(deck => {
    try { draw(deck, S); } catch (e) { console.error('live map', e); S.mapEl.replaceChildren(el('div', 'lm-wait', 'Map error: ' + e.message)); }
  }, () => S.mapEl.replaceChildren(el('div', 'lm-wait', 'The map library could not load (no internet?).')));
}

function layers(deck, S) {
  const d = S.data, k = d.mode === 'condition' ? 'c' : 'f';
  const morph = S.lastMode && S.lastMode !== d.mode;  // colour switch only: fade the dots between views
  const tr = morph ? { getFillColor: 450, getLineColor: 450, getRadius: 450 } : {};
  const upd = { getFillColor: d.mode, getLineColor: d.mode, getRadius: d.mode };
  const pos = p => [p.lon, p.lat];
  const L = [];
  if (d.rings && d.rings.length) {
    L.push(new deck.PolygonLayer({ id: 'outside_ma', data: [{ polygon: [WORLD, ...d.rings] }], getPolygon: o => o.polygon,
      getFillColor: [255, 255, 255, 255], stroked: false, pickable: false }));
    L.push(new deck.PathLayer({ id: 'ma_outline', data: d.rings.map(r => ({ path: [...r, r[0]] })), getPath: o => o.path,
      getColor: [100, 116, 139, 200], widthMinPixels: 1.2, pickable: false }));
  }
  const dots = (id, data, extra) => new deck.ScatterplotLayer({ id, data, getPosition: pos, radiusUnits: 'pixels',
    pickable: true, stroked: true, getFillColor: p => p['color_' + k], getRadius: p => p['radius_' + k],
    getLineColor: p => p['line_' + k] || p.line_c, lineWidthMinPixels: 1.5, updateTriggers: upd, transitions: tr, ...extra });
  if (d.statewide && d.statewide.length) L.push(dots('statewide', d.statewide, { stroked: false }));
  L.push(dots('nbi', d.nbi, { getLineColor: p => p.line_c, lineWidthMinPixels: 1 }));
  L.push(dots('other_districts', d.other, {}));
  const ring = (id, data, alpha, w, add) => new deck.ScatterplotLayer({ id, data, getPosition: pos, filled: false,
    stroked: true, radiusUnits: 'pixels', getLineColor: [17, 24, 39, alpha], lineWidthMinPixels: w,
    getRadius: p => p['radius_' + k] + add, updateTriggers: { getRadius: d.mode }, pickable: false });
  L.push(ring('other_rings', d.other.filter(p => p.ring), 120, 1.5, 3.5));
  L.push(ring('rings', d.points.filter(p => p.ring), 235, 2.5, 4.5));
  L.push(dots('cases', d.points, { lineWidthMinPixels: k === 'f' ? 2 : 1.5 }));
  if (d.focus) L.push(new deck.ScatterplotLayer({ id: 'focus', data: [d.focus], getPosition: pos, filled: false,
    stroked: true, radiusUnits: 'pixels', getRadius: 17, getLineColor: [246, 197, 27, 255], lineWidthMinPixels: 4 }));
  return L;
}

function fly(S, v) {
  S.map.flyTo({ center: [v.longitude, v.latitude], zoom: v.zoom, speed: 1.4, curve: 1.3, essential: true });
}

function draw(deck, S) {
  const d = S.data;
  if (!S.map) {
    S.mapEl.replaceChildren();
    const ml = window.maplibregl;
    S.map = new ml.Map({ container: S.mapEl, style: BASEMAP, center: [d.view.longitude, d.view.latitude],
      zoom: d.view.zoom, minZoom: d.min_zoom, maxZoom: d.max_zoom, dragRotate: false, pitchWithRotate: false,
      attributionControl: { compact: true } });
    S.map.touchZoomRotate.disableRotation();
    S.map.addControl(new ml.NavigationControl({ showCompass: false }), 'top-right');
    S.overlay = new deck.MapboxOverlay({ interleaved: false, layers: [], getTooltip: tooltip,
      onHover: info => { S.map.getCanvas().style.cursor = info.object && info.layer && info.layer.id === 'cases' ? 'pointer' : ''; },
      onClick: info => { if (info.layer && info.layer.id === 'cases' && info.object) S.setTrigger('open', info.object.report_id); } });
    S.map.addControl(S.overlay);
    S.map.on('move', () => recount(S));
    S.map.on('load', () => recount(S));
    S.fitKey = d.view_key;
  } else if (S.fitKey !== d.view_key) {  // filters or focus changed: fly to the bridges left, no reload
    S.fitKey = d.view_key;
    fly(S, d.view);
  }
  S.overlay.setProps({ layers: layers(deck, S) });
  S.lastMode = d.mode;
  S.bounds = null; S.panelMode = null;  // redraw the panel for the new data
  recount(S);
}

function inBounds(p, b) { return p.lon >= b[0] && p.lon <= b[2] && p.lat >= b[1] && p.lat <= b[3]; }

function recount(S) {
  if (!S.map) return;
  const g = S.map.getBounds();
  const b = [g.getWest(), g.getSouth(), g.getEast(), g.getNorth()];
  const key = b.map(x => x.toFixed(4)).join(',');
  if (key === S.bounds) return;
  S.bounds = key;
  cancelAnimationFrame(S.raf);
  S.raf = requestAnimationFrame(() => panel(S, b));
}

function panel(S, b) {
  const d = S.data, cond = d.mode === 'condition';
  const all = [...d.points, ...d.other];
  const seen = all.filter(p => inBounds(p, b));
  const cats = cond ? d.cond_cats : d.urg_cats;
  if (S.panelMode !== d.mode + '|' + d.view_key) build(S, cats, cond);
  S.head.textContent = '';
  S.head.append('In view now', el('small', null,
    `${seen.length} of ${all.length} bridges with reports · drag or zoom the map`));

  // donut
  const total = seen.length, C = S.circ;
  let start = 0;
  cats.forEach(c => {
    const n = seen.filter(p => (cond ? p.cls : (p.urgency_key ?? 'none')) === c.key).length;
    const len = total ? n / total * C : 0, gap = n && n < total ? 2 : 0;
    const arc = S.arcs[c.key];
    arc.setAttribute('stroke-dasharray', `${Math.max(0, len - gap)} ${C}`);
    arc.setAttribute('stroke-dashoffset', String(-start));
    start += len;
    S.legend[c.key].count.textContent = n;
    S.legend[c.key].li.classList.toggle('zero', !n);
  });
  S.num.textContent = total;

  // columns by part
  const counts = d.parts.map(p => seen.filter(x => x.part === p).length);
  const max = Math.max(1, ...counts);
  d.parts.forEach((p, i) => { S.cols[p].bar.style.height = (counts[i] / max * 100) * 0.82 + '%';
    S.cols[p].num.textContent = counts[i]; });

  const wait = seen.filter(p => !p.done).length, conf = seen.filter(p => p.ring).length,
        deckN = seen.filter(p => p.part === 'Deck').length;
  S.foot.replaceChildren(el('b', null, String(wait)), ' waiting for sign-off · ', el('b', 'bad', String(conf)),
    ' with conflicts in the records · ', el('b', null, String(deckN)), ' deck findings (no deck or joint work before Apr 1)');

  // act first: the most urgent bridges in view; a click flies there
  const crit = seen.filter(p => p.urgency_key === 'Immediate');
  const list = (crit.length ? crit : seen.filter(p => p.urgency_key === 'ASAP')).slice(0, 4);
  S.crit.style.display = list.length ? '' : 'none';
  S.critList.replaceChildren(...list.map(p => {
    const bt = el('button', null, `${p.bdept} ${p.town} · ${p.urgency_key}: ${(p.element || '').toLowerCase()}`);
    bt.type = 'button'; bt.title = 'Zoom the map to this bridge';
    bt.addEventListener('click', () => fly(S, { longitude: p.lon, latitude: p.lat, zoom: 13.5 }));
    return bt;
  }));
  S.empty.style.display = total ? 'none' : '';
}

function build(S, cats, cond) {
  const d = S.data;
  S.panelMode = d.mode + '|' + d.view_key;
  const keepArcs = S.arcs && S.arcMode === d.mode;  // same categories: keep the circles so slices animate
  S.side.replaceChildren();
  S.head = el('div', 'lm-h'); S.side.appendChild(S.head);
  S.side.appendChild(el('div', 'lm-sub', cond ? 'Federal NBI condition (PUBLIC)'
                                             : 'Most urgent finding per bridge (SIMULATED reports)'));
  const wrap = el('div', 'lm-donut');
  if (!keepArcs) {
    const svg = document.createElementNS(SVGNS, 'svg'); svg.setAttribute('viewBox', '0 0 200 200');
    const R = 74, W = 34; S.circ = 2 * Math.PI * R;
    const bg = document.createElementNS(SVGNS, 'circle');
    Object.entries({ cx: 100, cy: 100, r: R, fill: 'none', stroke: '#f2f2f2', 'stroke-width': W }).forEach(([a, v]) => bg.setAttribute(a, v));
    const g = document.createElementNS(SVGNS, 'g'); g.setAttribute('transform', 'rotate(-90 100 100)');
    S.arcs = {};
    cats.forEach(c => { const a = document.createElementNS(SVGNS, 'circle');
      Object.entries({ cx: 100, cy: 100, r: R, stroke: c.color, 'stroke-width': W, class: 's',
        'stroke-dasharray': `0 ${S.circ}` }).forEach(([k, v]) => a.setAttribute(k, v));
      const t = document.createElementNS(SVGNS, 'title'); t.textContent = c.name; a.appendChild(t);
      g.appendChild(a); S.arcs[c.key] = a; });
    const num = document.createElementNS(SVGNS, 'text');
    Object.entries({ x: 100, y: 104, 'text-anchor': 'middle', class: 'lm-num' }).forEach(([k, v]) => num.setAttribute(k, v));
    const cap = document.createElementNS(SVGNS, 'text');
    Object.entries({ x: 100, y: 126, 'text-anchor': 'middle', class: 'lm-cap' }).forEach(([k, v]) => cap.setAttribute(k, v));
    cap.textContent = 'bridges in view';
    svg.append(bg, g, num, cap);
    S.svg = svg; S.num = num; S.arcMode = d.mode;
  }
  const leg = el('ul', 'lm-leg'); S.legend = {};
  cats.forEach(c => { const li = el('li'); const dot = el('i'); dot.style.background = c.color;
    const name = el('span', null, c.name); if (c.note) name.appendChild(el('em', null, c.note));
    const count = el('b', null, '0'); li.append(dot, name, count); leg.appendChild(li); S.legend[c.key] = { li, count }; });
  wrap.append(S.svg, leg); S.side.appendChild(wrap);

  S.side.appendChild(el('div', 'lm-sub', 'Part of the bridge with that finding'));
  const cols = el('div', 'lm-cols'), labels = el('div', 'lm-coll'); S.cols = {};
  d.parts.forEach(p => { const c = el('div', 'lm-col'); const num = el('b', null, '0'); const bar = el('div');
    bar.style.height = '0%'; c.append(num, bar); cols.appendChild(c); labels.appendChild(el('span', null, p));
    S.cols[p] = { bar, num }; });
  S.side.append(cols, labels);
  S.foot = el('div', 'lm-foot'); S.side.appendChild(S.foot);
  S.empty = el('div', 'lm-empty', 'No bridge with a report in this part of the map. Zoom out or drag the map.');
  S.side.appendChild(S.empty);
  S.crit = el('div', 'lm-crit'); S.crit.appendChild(el('h4', null, 'Act first in view'));
  S.critList = el('div'); S.crit.appendChild(S.critList); S.side.appendChild(S.crit);
  S.side.appendChild(el('div', 'lm-hint', 'Hover a dot for details, click it to open its report.'));
}
""".replace("__DECK_URL__", DECK_URL).replace("__ML_URL__", MAPLIBRE_URL).replace("__BASEMAP__", BASEMAP)

_component = st.components.v2.component("bt_live_map", html='<div class="lm"></div>', css=CSS, js=JS)


def _noop() -> None:
    pass


def _part(p: dict) -> str:
    return PARTS.get(p.get("component") or "", "Other")


def payload(cases, all_cases, view: str, focus: str | None, show_all: bool, height: int) -> dict:
    """Everything the browser needs: dots for both colour views, hover cards, categories, where to look."""
    points = map_points(cases)
    in_view = {c.report_id for c in cases}
    other = map_points([c for c in all_cases or [] if c.report_id not in in_view], in_view=False,
                       skip={c.lead.structure_number for c in cases})
    element = {c.report_id: c.lead.finding.element for c in [*cases, *(all_cases or [])]}
    for p in [*points, *other]:
        p["part"] = _part(p)
        p["element"] = element.get(p["report_id"], "")
    shown = {c.lead.structure_number for c in [*cases, *(all_cases or [])]}
    spot = _inventory().get(focus or "")
    if spot:
        vs = {"latitude": spot["lat"], "longitude": spot["lon"], "zoom": 13.5}
    else:
        v = _view(points + other)
        vs = {"latitude": v.latitude, "longitude": v.longitude, "zoom": v.zoom}
    sig = ",".join(sorted(p["sn"] for p in points + other)) + f"|{focus or ''}"
    from ui.map_panel import MAX_ZOOM, MIN_ZOOM

    return {
        "mode": "condition" if view == CONDITION else "findings",
        "points": points, "other": other, "nbi": nbi_points(shown),
        "statewide": list(_statewide()) if show_all else [],
        "rings": _boundary(),
        "view": vs, "view_key": hashlib.md5(sig.encode()).hexdigest()[:12],
        "min_zoom": MIN_ZOOM, "max_zoom": MAX_ZOOM, "height": height,
        "focus": {"lat": spot["lat"], "lon": spot["lon"]} if spot else None,
        "urg_cats": [{"key": u, "name": u, "note": URGENCY_STYLE[u][1], "color": URGENCY_STYLE[u][0]} for u in ORDER]
        + [{"key": "none", "name": "Not stated", "note": "", "color": URGENCY_STYLE[None][0]}],
        "cond_cats": [{"key": c, "name": CONDITION_STYLE[c][1], "note": CONDITION_STYLE[c][2],
                       "color": CONDITION_STYLE[c][0]} for c in [*CONDITION_ORDER, "none"]],
        "parts": PART_ORDER,
    }


def live_map(cases, all_cases, view: str = FINDINGS, focus: str | None = None, show_all: bool = False,
             height: int = 600, key: str = "live_map"):
    """Draw the map and its live diagram. Returns the result: .open (report id clicked, one-shot).
    Keep `key` fixed so reruns update the same map (smooth fly) instead of drawing a new one."""
    return _component(data=payload(cases, all_cases, view, focus, show_all, height), key=key,
                      height="content", on_open_change=_noop)
