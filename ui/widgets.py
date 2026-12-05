"""Two custom components (st.components.v2, inline HTML/CSS/JS, nothing to install).

reports_table: the All reports list. Drag rows by the ☰ handle (or focus it and use the arrow keys)
               to reorder; click a row to open it; click "Map" to see the bridge on the map.
nav_drawer:    the "Menu" button in the blue bar; it slides a panel of every page in from the left.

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
.rt { overflow-x:auto; }
@media (max-width: 1300px) {
  .rt table { font-size:.88rem; }
  .rt th { font-size:.74rem; letter-spacing:.02em; padding:.6rem .4rem; }
  .rt td { padding:.55rem .4rem; }
  .rt td.urg { width:auto; }
  .rt th { white-space:normal; }
  .rt td.money { white-space:normal; min-width:4.5rem; }
}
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

NAV_CSS = """
:host { display:block; }
.nd-btn { background:transparent; border:none; color:#fff; font: inherit; font-size:1.35rem; font-weight:700;
  display:inline-flex; align-items:center; gap:.55rem; padding:.3rem .2rem; cursor:pointer; line-height:1; }
.nd-btn:hover span { text-decoration: underline; text-underline-offset: 4px; }
.nd-btn:focus-visible { outline:3px solid #3e94cf; outline-offset:2px; }
.nd-bars { display:inline-flex; flex-direction:column; gap:4px; }
.nd-bars i { display:block; width:20px; height:3px; background:#fff; border-radius:1px; }
.nd-scrim { position:fixed; inset:0; background:rgba(20,20,20,.45); opacity:0; pointer-events:none;
  transition: opacity .25s ease; z-index:999990; }
.nd-panel { position:fixed; top:0; left:0; bottom:0; width:min(360px, 88vw); background:#fff; z-index:999991;
  transform: translateX(-105%); transition: transform .3s cubic-bezier(.2,.7,.2,1); box-shadow: 4px 0 18px rgba(0,0,0,.25);
  display:flex; flex-direction:column; font-family:"Noto Sans", Helvetica, Arial, sans-serif; color:#141414;
  visibility:hidden; }
.nd.open .nd-scrim { opacity:1; pointer-events:auto; }
.nd.open .nd-panel { transform:none; visibility:visible; }
.nd.closing .nd-panel { visibility:visible; }
.nd-head { background:#14558f; color:#fff; display:flex; align-items:center; justify-content:space-between;
  padding:1rem 1.2rem; }
.nd-head b { font-size:1.25rem; font-weight:700; }
.nd-x { background:transparent; border:2px solid rgba(255,255,255,.6); color:#fff; font-size:1.1rem; width:36px; height:36px;
  border-radius:3px; cursor:pointer; line-height:1; }
.nd-x:hover { background:rgba(255,255,255,.15); }
.nd-x:focus-visible, .nd-item:focus-visible { outline:3px solid #3e94cf; outline-offset:-3px; }
.nd-body { overflow-y:auto; padding:.6rem 0 1.5rem; }
.nd-group { font-size:.78rem; font-weight:700; letter-spacing:.08em; text-transform:uppercase; color:#535353;
  padding:1rem 1.2rem .4rem; }
.nd-item { display:flex; align-items:center; justify-content:space-between; width:100%; text-align:left; background:#fff;
  border:none; border-left:5px solid transparent; border-bottom:1px solid #dcdcdc; padding:.85rem 1.2rem .85rem 1rem;
  font: inherit; font-size:1.08rem; font-weight:600; color:#14558f; cursor:pointer; }
.nd-item:hover { background:#e8eef4; }
.nd-item .nd-arrow { color:#707070; font-weight:400; transition: transform .15s ease; }
.nd-item:hover .nd-arrow { transform: translateX(3px); color:#14558f; }
.nd-item.on { border-left-color:#f6c51b; background:#f2f2f2; color:#141414; }
.nd-foot { margin-top:auto; padding:1rem 1.2rem; font-size:.85rem; color:#535353; border-top:1px solid #dcdcdc; }
"""

NAV_JS = """
export default function (component) {
  const { parentElement, data, setTriggerValue } = component;
  const root = parentElement.querySelector('.nd');
  if (!root._built) {
    root._built = true;
    const btn = document.createElement('button');
    btn.className = 'nd-btn'; btn.type = 'button';
    btn.setAttribute('aria-haspopup', 'true'); btn.setAttribute('aria-expanded', 'false');
    const bars = document.createElement('span'); bars.className = 'nd-bars';
    for (let i = 0; i < 3; i++) bars.appendChild(document.createElement('i'));
    const word = document.createElement('span'); word.textContent = 'Menu';
    btn.append(bars, word);
    const scrim = document.createElement('div'); scrim.className = 'nd-scrim';
    const panel = document.createElement('nav'); panel.className = 'nd-panel'; panel.setAttribute('aria-label', 'Pages');
    const head = document.createElement('div'); head.className = 'nd-head';
    const title = document.createElement('b'); title.textContent = 'Bridge Triage';
    const x = document.createElement('button'); x.className = 'nd-x'; x.type = 'button'; x.textContent = '✕';
    x.setAttribute('aria-label', 'Close the menu');
    head.append(title, x);
    const body = document.createElement('div'); body.className = 'nd-body';
    const foot = document.createElement('div'); foot.className = 'nd-foot';
    foot.textContent = 'Esc or a click outside closes this menu.';
    panel.append(head, body, foot);
    root.append(btn, scrim, panel);

    let timer = null;
    root._open = () => {
      clearTimeout(timer); root.classList.remove('closing'); root.classList.add('open');
      btn.setAttribute('aria-expanded', 'true');
      const first = body.querySelector('.nd-item.on') || body.querySelector('.nd-item');
      setTimeout(() => first && first.focus(), 120);
    };
    root._close = (refocus) => {
      if (!root.classList.contains('open')) return;
      root.classList.remove('open'); root.classList.add('closing');
      btn.setAttribute('aria-expanded', 'false');
      timer = setTimeout(() => root.classList.remove('closing'), 320);
      if (refocus) btn.focus();
    };
    btn.addEventListener('click', () => root.classList.contains('open') ? root._close(true) : root._open());
    x.addEventListener('click', () => root._close(true));
    scrim.addEventListener('click', () => root._close(true));
    document.addEventListener('keydown', e => { if (e.key === 'Escape') root._close(true); });
    root._body = body;
  }
  const body = root._body;
  body.replaceChildren();
  (data.groups || []).forEach(g => {
    const h = document.createElement('div'); h.className = 'nd-group'; h.textContent = g.label; body.appendChild(h);
    g.items.forEach(label => {
      const b = document.createElement('button'); b.type = 'button';
      b.className = 'nd-item' + (label === data.current ? ' on' : '');
      if (label === data.current) b.setAttribute('aria-current', 'page');
      const t = document.createElement('span'); t.textContent = label;
      const a = document.createElement('span'); a.className = 'nd-arrow'; a.textContent = '›';
      b.append(t, a);
      b.addEventListener('click', () => { root._close(false); setTriggerValue('go', label); });
      body.appendChild(b);
    });
  });
}
"""

_table = st.components.v2.component("bt_reports_table", html='<div class="rt"></div>', css=TABLE_CSS, js=TABLE_JS)
_nav = st.components.v2.component("bt_nav_drawer", html='<div class="nd"></div>', css=NAV_CSS, js=NAV_JS)


def _noop() -> None:
    pass


def reports_table(columns: list[dict], rows: list[dict], key: str):
    """columns: [{key, label}]; rows: [{id, label, map: bool, cells: {key: {text, cls}}}].
    Returns the result: .order (ids after a drag), .open / .map (id clicked, one-shot)."""
    return _table(data={"columns": columns, "rows": rows}, key=key, height="content",
                  on_order_change=_noop, on_open_change=_noop, on_map_change=_noop)


def nav_drawer(groups: list[tuple[str, list[str]]], current: str, key: str):
    """groups: [(group label, [page names])]. Returns the result: .go (page name clicked, one-shot)."""
    return _nav(data={"groups": [{"label": g, "items": items} for g, items in groups], "current": current},
                key=key, height="content", on_go_change=_noop)
