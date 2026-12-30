/* label-editor.js: moving, resizing and adding items on the label with the mouse or keyboard. Ported from the prototype
   (docs/proofs/Label_Spec_Builder.html). It changes the spec's offs, xtra, sty, checks and EPC mark, then asks the host to draw.

   LabelEditor(host), host = {stage, toolbar, hint, file, live, spec(), result(), draw(), fill(), active(), fonts()}. */
window.LabelEditor = function (host) {
  'use strict';
  const E = window.LabelEngine, {stage, toolbar, hint} = host, NS = 'http://www.w3.org/2000/svg', IMG_MAX = 600, IMG_CHARS = 900000;
  const ITEM = {desc: 'Item description', item: 'Item number', upc: 'UPC number', bc: 'Barcode', epc: 'EPC mark'};
  const EXTRA = {desc: 'text', item: 'text', upc: 'text', bc: 'barcode', epc: 'EPC mark', img: 'image'};
  const NAME = {desc: 'item description', item: 'item number', upc: 'UPC number', bc: 'barcode', epc: 'EPC mark', img: 'image'};
  const SHOW = {desc: 'sd', item: 'sn', upc: 'su', bc: 'sb'};
  const f = () => host.spec().fields, getOffs = () => JSON.parse(JSON.stringify(host.result().off)), getXtra = () => host.result().xtra.map(x => ({...x}));
  const setOffs = o => { f().offs = Object.keys(o).length ? JSON.stringify(o) : ''; };
  const setXtra = a => { f().xtra = a.length ? JSON.stringify(a) : ''; };
  const r2 = n => Math.round(n * 100) / 100, clamp = (v, lo, hi) => Math.min(Math.max(v, lo), Math.max(lo, hi));
  const svgOf = () => stage.querySelector('svg'), items = () => [...stage.querySelectorAll('g[data-obj]')], itemEl = k => stage.querySelector(`g[data-obj="${k}"]`);
  const make = (tag, at, cls) => { const n = document.createElementNS(NS, tag); if (cls) n.setAttribute('class', cls); for (const k in at) n.setAttribute(k, at[k]); return n; };
  /* label units per screen pixel, and a pointer event as a point on the label */
  const unit = svg => { const rc = svg.getBoundingClientRect(); return rc.width ? svg.viewBox.baseVal.width / rc.width : 0; };
  const point = (svg, e) => { const rc = svg.getBoundingClientRect(), k = unit(svg); return [(e.clientX - rc.left) * k, (e.clientY - rc.top) * k]; };
  let SEL = new Set(), ARM = null, ACT = null, actT = 0, actW, KFOCUS = null, drag = null, marq = null, rsz = null, pop = null, noteT = 0;

  function put(key, o) { const off = getOffs(); if (o) off[key] = o; else delete off[key]; setOffs(off); }
  /* an offset is [dx,dy] or [dx,dy,scale,originX,originY]: scale about the origin, then move */
  const offset = (dx, dy, sc, ox, oy) => sc && Math.abs(sc - 1) >= 0.001 ? [dx, dy, sc, r2(ox), r2(oy)] : dx || dy ? [dx, dy] : null;
  function geo(hit, o) {
    const n = a => +hit.getAttribute(a), lx = n('x') + 2, ly = n('y') + 2, lw = n('width') - 4, lh = n('height') - 4;
    const sc = (o && o[2]) || 1, ox = o && o.length > 2 ? o[3] : lx, oy = o && o.length > 2 ? o[4] : ly;
    return {x: ox + (lx - ox) * sc, y: oy + (ly - oy) * sc, w: lw * sc, h: lh * sc, lx, ly, lw, lh, sc, ox, oy};
  }
  /* An item at another size, as an offset. Text grows and shrinks from its middle, so centered text stays centered (whatever
     is typed later); it only moves sideways to stay on the label. Its top stays where it is. The rest goes from its corner. */
  function sized(key, b, sc, W, dx, dy) {
    if (!isText(key)) return [dx, dy, sc, b.ox, b.oy];
    const mid = b.lx + b.lw / 2, w = b.lw * sc, at = b.x + b.w / 2 + dx;
    return [r2((w < W ? clamp(at, w / 2, W - w / 2) : at) - mid), r2(b.y + dy - b.ly), sc, r2(mid), r2(b.ly)];
  }
  function boxOf(g, off) {
    const h = g.querySelector('.hit'); if (!h) return null;
    const o = off[g.dataset.obj] || [0, 0], b = geo(h, o); return {x: b.x + o[0], y: b.y + o[1], w: b.w, h: b.h};
  }
  function announce(t) { host.live.textContent = ''; setTimeout(() => { host.live.textContent = t; }, 30); }
  function note(t) { hint.textContent = t; hint.hidden = false; clearTimeout(noteT); noteT = setTimeout(() => { if (!ARM) hint.hidden = true; }, 6000); }

  /* a barcode with numbers under it: {pt, max}, the size they are drawn at and the biggest that fits, before the barcode's own scale */
  const digitsOf = key => (host.result().digits || {})[key];
  const isText = key => { const x = getXtra().find(y => y.id === key); return ['desc', 'item', 'upc'].includes(x ? x.k : key); };

  /* ---------- after each drawing: the frame, handle and corner buttons of every item ---------- */
  const BTN = {
    rb: ['Put this item back', '<path d="M-3.6 -2.2 A4.2 4.2 0 1 1 -4.1 1.4"/><path d="M-3.6 -5.2 L-3.6 -2.2 L-0.6 -2.2"/>'],
    fz: ['Edit text', '<text y="2.8" font-size="8" font-weight="700" text-anchor="middle" font-family="system-ui,sans-serif">Aa</text>'],
    tr: ['Remove from label', '<path d="M-3.6 -2.6 H3.6 M-1.4 -2.6 V-3.8 H1.4 V-2.6 M-2.6 -2.6 L-2.1 3.8 H2.1 L2.6 -2.6 M-0.8 -1 V2.3 M0.8 -1 V2.3"/>'],
  };
  function drawn() {
    const svg = svgOf(), k = svg && unit(svg); updateTb();
    if (!k || !host.active()) return;
    const off = getOffs(), xs = getXtra(), p = 2;
    items().forEach(g => {
      let b; try { b = g.getBBox(); } catch (_) { return; }
      if (!b.width && !b.height) return;
      const key = g.dataset.obj, x = xs.find(y => y.id === key), o = off[key], sc = (o && o[2]) || 1, hs = 9 * k / sc;
      g.setAttribute('tabindex', '0'); g.setAttribute('role', 'button');
      g.setAttribute('aria-label', `${x ? 'Added ' + EXTRA[x.k] : ITEM[key]} on the label. Arrow keys move it, plus and minus resize, Delete removes.${isText(key) ? ' Enter edits the text.' : digitsOf(key) ? ' Enter sets the size of its numbers.' : ''}`);
      g.insertBefore(make('rect', {x: b.x - p, y: b.y - p, width: b.width + 2 * p, height: b.height + 2 * p}, 'hit'), g.firstChild);
      const right = b.x + b.width + p, low = b.y + b.height + p;
      g.appendChild(make('circle', {cx: right, cy: low, r: hs}, 'rh rhhit'));
      g.appendChild(make('rect', {x: right - hs / 2, y: low - hs / 2, width: hs, height: hs}, 'rh'));
      const corner = (cls, cx, cy) => {
        const n = make('g', {transform: `translate(${cx} ${cy}) scale(${6.4 * k / sc / 8})`}, cls);
        n.innerHTML = `<title>${cls === 'fz' && digitsOf(key) ? 'Size of the numbers' : BTN[cls][0]}</title><circle class="wide" r="20"/><circle r="8"/>${BTN[cls][1]}`; g.appendChild(n);
      };
      if (o) corner('rb', right, b.y - p);
      if (isText(key) ? g.querySelector(':scope>text') : digitsOf(key)) corner('fz', b.x - p, b.y - p);
      corner('tr', b.x - p, low);
    });
    markSel(); markAct(!KFOCUS); focusItem();
  }
  function markSel() { items().forEach(o => o.classList.toggle('sel', SEL.has(o.dataset.obj))); }
  /* One active item at a time. It sits on top of its neighbours, so its buttons can be reached. */
  function markAct(raise) {
    const g = ACT && itemEl(ACT); if (ACT && !g) ACT = null;
    items().forEach(o => o.classList.toggle('act', o === g));
    if (raise && g && g !== document.activeElement) { const all = items(); if (all[all.length - 1] !== g) all[all.length - 1].after(g); }
  }
  function setAct(k) { clearTimeout(actT); actT = 0; if (k !== ACT) { ACT = k; markAct(true); } }
  function focusItem() { if (!KFOCUS) return; const g = itemEl(KFOCUS); KFOCUS = null; if (g) { g.focus({preventScroll: true}); ACT = g.dataset.obj; markAct(); } }
  function remove(key) {
    if (/^x\d+$/.test(key)) { setXtra(getXtra().filter(x => x.id !== key)); put(key, null); dropStyle(key); }
    else if (key === 'epc') f().epcmark = 'none';
    else host.spec().checks[SHOW[key]] = false;
    SEL.delete(key); host.draw();
  }

  /* ---------- drag, snap and guides ----------
     An edge or centre that comes close to another item's (or the label's centre) locks onto it, with a line. Otherwise it
     snaps to twelfths of the label. Shift or Alt turns snapping off. */
  function snap(d, b, len, size) {
    const step = size / 12; let best = null;
    [b, b + len / 2, b + len].forEach(a => { const p = a + d, diff = Math.round(p / step) * step - p; if (best === null || Math.abs(diff) < Math.abs(best)) best = diff; });
    return d + best;
  }
  function align(pos, len, d, targets, T) {
    let best = null;
    [pos, pos + len / 2, pos + len].forEach(a => { for (const t of targets) { const df = t.v - a - d; if (Math.abs(df) < T && (!best || Math.abs(df) < Math.abs(best.df))) best = {df, v: t.v}; } });
    return best;
  }
  const noGuides = svg => { const g = svg.querySelector('.guides'); if (g) g.remove(); };
  function guides(d, gx, gy) {
    noGuides(d.svg); if (gx === null && gy === null) return;
    const g = make('g', {}, 'guides'), me = {x: d.bx + d.dx, y: d.by + d.dy, w: d.bw, h: d.bh};
    const span = (targets, v, a, len) => { let lo = me[a], hi = me[a] + me[len]; targets.forEach(t => { if (Math.abs(t.v - v) < 0.05) { lo = Math.min(lo, t.b[a]); hi = Math.max(hi, t.b[a] + t.b[len]); } }); return [lo - 3, hi + 3]; };
    if (gx !== null) { const [a, b] = span(d.tx, gx, 'y', 'h'); g.appendChild(make('line', {x1: gx, x2: gx, y1: a, y2: b})); }
    if (gy !== null) { const [a, b] = span(d.ty, gy, 'x', 'w'); g.appendChild(make('line', {y1: gy, y2: gy, x1: a, x2: b})); }
    d.svg.appendChild(g);
  }
  const shift = (o, dx, dy) => o.length > 2 ? [r2(dx), r2(dy), o[2], o[3], o[4]] : [r2(dx), r2(dy)];
  function startDrag(e, g) {
    const svg = svgOf(), k = unit(svg), off = getOffs(), vb = svg.viewBox.baseVal; if (!k || !g.querySelector('.hit')) return;
    if (SEL.size && !SEL.has(g.dataset.obj)) { SEL.clear(); markSel(); }
    const mem = SEL.size > 1 ? items().filter(o => SEL.has(o.dataset.obj)) : [g];
    const lab = {x: 0, y: 0, w: vb.width, h: vb.height}, tx = [{v: vb.width / 2, b: lab}], ty = [{v: vb.height / 2, b: lab}];
    items().forEach(o => {
      const b = !mem.includes(o) && boxOf(o, off); if (!b) return;
      [b.x, b.x + b.w / 2, b.x + b.w].forEach(v => tx.push({v, b})); [b.y, b.y + b.h / 2, b.y + b.h].forEach(v => ty.push({v, b}));
    });
    const bs = mem.map(o => boxOf(o, off)).filter(Boolean), bx = Math.min(...bs.map(b => b.x)), by = Math.min(...bs.map(b => b.y));
    drag = {svg, k, tx, ty, x0: e.clientX, y0: e.clientY, dx: 0, dy: 0, W: vb.width, H: vb.height, bx, by,
      bw: Math.max(...bs.map(b => b.x + b.w)) - bx, bh: Math.max(...bs.map(b => b.y + b.h)) - by, mem: mem.map(o => ({g: o, key: o.dataset.obj, o: off[o.dataset.obj] || [0, 0]}))};
    svg.classList.add('dragging'); g.focus({preventScroll: true});
  }
  function moveDrag(e) {
    const d = drag, free = e.shiftKey || e.altKey; let nx = (e.clientX - d.x0) * d.k, ny = (e.clientY - d.y0) * d.k, gx = null, gy = null;
    if (!free) {
      const ax = align(d.bx, d.bw, nx, d.tx, 7 * d.k), ay = align(d.by, d.bh, ny, d.ty, 7 * d.k);
      if (ax) { nx += ax.df; gx = ax.v; } else nx = snap(nx, d.bx, d.bw, d.W);
      if (ay) { ny += ay.df; gy = ay.v; } else ny = snap(ny, d.by, d.bh, d.H);
    }
    d.dx = clamp(nx, -d.bx, d.W - d.bx - d.bw); d.dy = clamp(ny, -d.by, d.H - d.by - d.bh);
    if (Math.abs(d.dx - nx) > 0.01) gx = null; if (Math.abs(d.dy - ny) > 0.01) gy = null;
    d.moved = d.moved || Math.hypot(e.clientX - d.x0, e.clientY - d.y0) > 3;      // a plain click must not snap the item
    if (!d.moved) return;
    d.mem.forEach(m => m.g.setAttribute('transform', E.offTf(shift(m.o, m.o[0] + d.dx, m.o[1] + d.dy))));
    guides(d, gx, gy);
  }
  function endDrag(ok) {
    const d = drag; drag = null; d.svg.classList.remove('dragging'); noGuides(d.svg);
    if (!d.moved) return;
    if (ok) { const off = getOffs(); d.mem.forEach(m => { const o = shift(m.o, m.o[0] + d.dx, m.o[1] + d.dy); if (o.length > 2 || o[0] || o[1]) off[m.key] = o; else delete off[m.key]; }); setOffs(off); }
    host.draw();
  }

  /* ---------- resize from the corner: keeps proportions, so barcodes and the EPC mark stay true. 5% steps, Shift for any size ---------- */
  function limit(key, sc, b, W, H, dx, dy) {
    if (isText(key)) return Math.min(4, Math.max(0.3, Math.min(sc, W / b.lw, (H - b.y - dy) / b.lh)));
    const ex = (b.lx - b.ox) + b.lw, ey = (b.ly - b.oy) + b.lh;
    if (ex > 0) sc = Math.min(sc, (W - dx - b.ox) / ex); if (ey > 0) sc = Math.min(sc, (H - dy - b.oy) / ey);
    return Math.min(4, Math.max(0.3, sc));
  }
  function startResize(e, g) {
    const svg = svgOf(), o = getOffs()[g.dataset.obj] || [0, 0], b = geo(g.querySelector('.hit'), o), vb = svg.viewBox.baseVal;
    rsz = {g, svg, key: g.dataset.obj, k: unit(svg), x0: e.clientX, y0: e.clientY, W: vb.width, H: vb.height, dx: o[0], dy: o[1], s: b.sc, b};
    g.classList.add('sizing');
  }
  function moveResize(e) {
    const r = rsz, b = r.b, both = isText(r.key) ? 2 : 1; let sc = Math.max((b.w + both * (e.clientX - r.x0) * r.k) / b.lw, (b.h + (e.clientY - r.y0) * r.k) / b.lh);
    if (!e.shiftKey) sc = Math.round(sc * 20) / 20;
    r.s = limit(r.key, sc, b, r.W, r.H, r.dx, r.dy); const [dx, dy, , ox, oy] = sized(r.key, b, r.s, r.W, r.dx, r.dy);
    r.g.setAttribute('transform', E.offTf([dx, dy, r.s, ox, oy]));
    noGuides(r.svg); const g = make('g', {}, 'guides'), fs = 11 * r.k;
    const t = make('text', {x: ox + (b.lx - ox + b.lw) * r.s + dx + 9 * r.k, y: oy + (b.ly - oy + b.lh) * r.s + dy + fs, 'font-size': fs}); t.textContent = Math.round(r.s * 100) + '%';
    g.appendChild(t); r.svg.appendChild(g);
  }
  function endResize(ok) {
    const r = rsz; rsz = null; r.g.classList.remove('sizing'); noGuides(r.svg);
    if (ok && Math.abs(r.s - r.b.sc) >= 0.001) put(r.key, offset(...sized(r.key, r.b, Math.round(r.s * 1000) / 1000, r.W, r.dx, r.dy)));
    host.draw();
  }

  /* ---------- a box dragged over empty space selects items; then dragging one moves them all ---------- */
  function startMarq(e) {
    const svg = svgOf(), add = e.shiftKey || e.ctrlKey || e.metaKey, box = make('rect', {}, 'marq'); svg.appendChild(box);
    if (!add) SEL.clear(); markSel();
    marq = {svg, box, p: point(svg, e), base: new Set(SEL), off: getOffs()};
  }
  function moveMarq(e) {
    const m = marq, [x1, y1] = m.p, [x2, y2] = point(m.svg, e), x = Math.min(x1, x2), y = Math.min(y1, y2), w = Math.abs(x2 - x1), h = Math.abs(y2 - y1);
    Object.entries({x, y, width: w, height: h}).forEach(([k, v]) => m.box.setAttribute(k, v));
    SEL = new Set(m.base);
    items().forEach(o => { const b = boxOf(o, m.off); if (b && b.x < x + w && b.x + b.w > x && b.y < y + h && b.y + b.h > y) SEL.add(o.dataset.obj); }); markSel();
  }

  stage.addEventListener('pointerdown', e => {
    const svg = svgOf(); if (e.button || !svg || !host.active()) return;
    if (ARM) { e.preventDefault(); if (e.target.closest('svg')) place(...point(svg, e)); return; }
    const g = e.target.closest('g[data-obj]'); if (g) setAct(g.dataset.obj);
    if (e.target.closest('.rb,.fz,.tr')) return;
    e.preventDefault();
    if (g && e.target.classList.contains('rh')) startResize(e, g); else if (g) startDrag(e, g); else startMarq(e);
    try { stage.setPointerCapture(e.pointerId); } catch (_) {}
  });
  stage.addEventListener('pointermove', e => { if (drag) moveDrag(e); else if (rsz) moveResize(e); else if (marq) moveMarq(e); else if (!ARM && host.active()) hover(e); });
  const end = ok => { if (drag) endDrag(ok); else if (rsz) endResize(ok); else if (marq) { marq.box.remove(); marq = null; } };
  stage.addEventListener('pointerup', () => end(true)); stage.addEventListener('pointercancel', () => end(false));
  stage.addEventListener('click', e => {
    const b = e.target.closest('.rb,.fz,.tr'); if (!b || !host.active()) return;
    const key = b.closest('g[data-obj]').dataset.obj;
    if (b.classList.contains('rb')) { put(key, null); host.draw(); } else if (b.classList.contains('tr')) remove(key); else editText(b, key);
  });
  stage.addEventListener('dblclick', e => {
    const g = ACT && host.active() && !ARM && (isText(ACT) || digitsOf(ACT)) && itemEl(ACT), b = g && boxOf(g, getOffs()); if (!b) return;
    const [x, y] = point(svgOf(), e); if (x >= b.x && x <= b.x + b.w && y >= b.y && y <= b.y + b.h) editText(g, ACT);
  });
  /* The active item's buttons stay put while the pointer moves toward them. */
  function hover(e) {
    const svg = svgOf(), k = svg && unit(svg); if (!k) return;
    const [px, py] = point(svg, e), off = getOffs(), near = (b, pad) => b && px >= b.x - pad && px <= b.x + b.w + pad && py >= b.y - pad && py <= b.y + b.h + pad;
    let want = null, area = Infinity;
    items().forEach(g => { const b = boxOf(g, off); if (near(b, 3 * k) && b.w * b.h < area) { area = b.w * b.h; want = g.dataset.obj; } });
    if (!want && ACT) { const g = itemEl(ACT); if (g && near(boxOf(g, off), 22 * k)) want = ACT; }
    if (want === ACT) { clearTimeout(actT); actT = 0; return; }
    if (!ACT) { setAct(want); return; }
    if (actT && actW === want) return;
    clearTimeout(actT); actW = want; actT = setTimeout(() => setAct(want), want ? 130 : 260);
  }
  stage.addEventListener('pointerleave', () => { if (drag || rsz) return; clearTimeout(actT); actT = setTimeout(() => setAct(null), 300); });

  /* ---------- edit text: the words, size in points (it scales the text from its middle), font, bold, italic, underline ---------- */
  const wordsOf = key => { const x = getXtra().find(y => y.id === key); return x ? x.t : f()[key]; };
  function setWords(key, t) {
    const xs = getXtra(), x = xs.find(y => y.id === key);
    if (x) { x.t = t; setXtra(xs); } else f()[key] = t;
    host.fill(); host.draw();
  }
  const basePt = key => { const t = stage.querySelector(`g[data-obj="${key}"]>text`); return t ? +t.getAttribute('font-size') : 0; };
  function setPt(key, pt) {
    const g = itemEl(key), fs = basePt(key); if (!g || !fs || !(pt >= 2 && pt <= 40)) return;
    const o = getOffs()[key] || [0, 0], b = geo(g.querySelector('.hit'), o);
    put(key, offset(...sized(key, b, Math.round(Math.min(4, Math.max(0.3, pt * E.PT / fs)) * 1000) / 1000, svgOf().viewBox.baseVal.width, o[0], o[1]))); host.draw();
  }
  function dropStyle(key) { const all = E.readStyles(f().sty); delete all[key]; f().sty = Object.keys(all).length ? JSON.stringify(all) : ''; }
  const styleOf = key => E.readStyles(f().sty)[key] || {};
  function setStyle(key, ch) {
    const all = E.readStyles(f().sty); all[key] = {...all[key], ...ch};
    const clean = E.readStyles(JSON.stringify(all)); f().sty = Object.keys(clean).length ? JSON.stringify(clean) : ''; host.draw();
  }
  function closePop(revert) {
    if (!pop) return; const p = pop; pop = null; p.el.remove();
    if (revert && JSON.stringify(f()) !== JSON.stringify(p.was)) { Object.assign(f(), p.was); host.fill(); host.draw(); }
  }
  /* The numbers under a barcode: only their size changes, never the bars' width. An empty box puts the standard size back. */
  function editDigits(btn, key) {
    const scale = () => (getOffs()[key] || [])[2] || 1, shown = n => (n * scale()).toFixed(1);
    const d = openPop(btn, 'Size of the barcode numbers', `<label>Number size <input class="i" type="number" min="2" max="40" step="0.5" value="${shown(digitsOf(key).pt)}"> pt</label>
      <span class="pb-hint" role="status"></span>`), i = d.querySelector('input'), hint = d.querySelector('.pb-hint');
    const tell = () => { const big = Math.floor(digitsOf(key).max * scale() * 10) / 10; hint.textContent = parseFloat(i.value) > big ? `${big} pt is the biggest that fits. Make the barcode bigger for more.` : `Up to ${big} pt fits. Empty the box for the standard size.`; };
    tell(); i.focus(); i.select();
    i.addEventListener('input', () => { const n = parseFloat(i.value); if (!i.value || (n >= 2 && n <= 40)) setStyle(key, {s: i.value ? Math.round(n / scale() * 100) / 100 : 0}); tell(); });
    popKeys(d, key, [i]);
  }
  function openPop(btn, name, html) {
    closePop(false);
    const r = btn.getBoundingClientRect(), d = document.createElement('div'); d.className = 'pb-pop';
    d.setAttribute('role', 'dialog'); d.setAttribute('aria-label', name); d.innerHTML = html; document.body.appendChild(d);
    const z = +getComputedStyle(document.documentElement).getPropertyValue('--z') || 1;      // the page is scaled up on big screens
    d.style.left = Math.max(8, Math.min(r.left / z, innerWidth / z - d.offsetWidth - 8)) + 'px'; d.style.top = r.bottom / z + 6 + 'px';
    pop = {el: d, was: {...f()}}; return d;
  }
  function popKeys(d, key, boxes) {
    d.addEventListener('keydown', e => {
      if (e.key !== 'Escape' && !(e.key === 'Enter' && boxes.includes(e.target))) return;
      e.preventDefault(); e.stopPropagation(); KFOCUS = key; closePop(e.key === 'Escape'); focusItem();
    });
  }
  function editText(btn, key) {
    if (digitsOf(key)) { editDigits(btn, key); return; }
    const st = styleOf(key), fonts = host.fonts().concat(st.f && !host.fonts().includes(st.f) ? [st.f] : []);
    const pt = () => (basePt(key) * ((getOffs()[key] || [])[2] || 1) / E.PT).toFixed(1), waiting = host.spec().checks[{desc: 'nsDesc', item: 'nsItem', upc: 'nsUpc'}[key]];
    const d = openPop(btn, 'Edit text', `<label class="words">Text <input class="i" autocomplete="off"${key === 'upc' ? ' inputmode="numeric" maxlength="14"' : ''}${waiting ? ' disabled title="Waiting on customer"' : ''}></label>
      <label>Size <input class="i" type="number" min="2" max="40" step="0.5" value="${pt()}"> pt</label>
      <span class="seg sm">${[['b', 'Bold', 'B'], ['i', 'Italic', 'I'], ['u', 'Underline', 'U']].map(([k, n, t]) => `<button type="button" data-st="${k}" aria-label="${n}" title="${n}" class="${st[k] ? 'on' : ''}" aria-pressed="${!!st[k]}"><${k}>${t}</${k}></button>`).join('')}</span>
      <label>Font <select class="i"><option value="">Same as the label</option>${fonts.map(n => `<option${n === st.f ? ' selected' : ''}>${E.esc(n)}</option>`).join('')}</select></label>`);
    const [w, i] = d.querySelectorAll('input'), start = w.disabled ? i : w; w.value = wordsOf(key); start.focus(); start.select();
    w.addEventListener('input', () => { setWords(key, w.value); i.value = pt(); });      // long text may be fitted to a smaller size
    i.addEventListener('input', () => setPt(key, parseFloat(i.value)));
    d.querySelector('select').addEventListener('change', e => setStyle(key, {f: e.target.value}));
    d.addEventListener('click', e => {
      const b = e.target.closest('[data-st]'); if (!b) return;
      const on = !styleOf(key)[b.dataset.st]; setStyle(key, {[b.dataset.st]: on ? 1 : 0}); b.classList.toggle('on', on); b.setAttribute('aria-pressed', on);
    });
    popKeys(d, key, [w, i]);
  }
  document.addEventListener('pointerdown', e => { if (pop && !pop.el.contains(e.target)) closePop(false); }, true);
  document.addEventListener('focusin', e => { if (pop && !pop.el.contains(e.target)) closePop(false); });
  window.addEventListener('scroll', () => closePop(false));

  /* ---------- keyboard: arrows move 0.01 in (Shift 0.1 in), + and - resize by 5%, Delete removes ---------- */
  stage.addEventListener('focusin', e => { const g = e.target.closest('g[data-obj]'); if (g) { ACT = g.dataset.obj; markAct(); } });
  stage.addEventListener('keydown', e => {
    const g = e.target.closest('g[data-obj]'); if (!g || e.ctrlKey || e.metaKey || e.altKey || !host.active()) return;
    const key = g.dataset.obj, o = getOffs()[key] || [0, 0], hit = g.querySelector('.hit'); if (!hit) return;
    const {width: W, height: H} = svgOf().viewBox.baseVal, b = geo(hit, o), step = e.shiftKey ? 10 : 1;
    const mv = {ArrowLeft: [-1, 0], ArrowRight: [1, 0], ArrowUp: [0, -1], ArrowDown: [0, 1]}[e.key];
    if (mv) {
      e.preventDefault(); const n = shift(o, clamp(o[0] + mv[0] * step, -b.x, W - b.x - b.w), clamp(o[1] + mv[1] * step, -b.y, H - b.y - b.h));
      put(key, n.length > 2 || n[0] || n[1] ? n : null); KFOCUS = key; host.draw();
    } else if (['+', '=', '-', '_'].includes(e.key)) {
      e.preventDefault(); const sc = Math.round(limit(key, b.sc + (e.key === '+' || e.key === '=' ? 0.05 : -0.05), b, W, H, o[0], o[1]) * 1000) / 1000;
      put(key, offset(...sized(key, b, sc, W, o[0], o[1]))); KFOCUS = key; host.draw(); announce(Math.round(sc * 100) + '%');
    } else if (e.key === 'Enter' && (isText(key) || digitsOf(key))) { e.preventDefault(); editText(g, key); }
    else if (e.key === 'Delete' || e.key === 'Backspace') { e.preventDefault(); remove(key); announce(`${ITEM[key] || 'Item'} removed. Press Ctrl+Z to undo.`); }
  });

  /* ---------- toolbar: pick an item, then click the label where it goes (Enter again puts it in the middle) ---------- */
  const line = d => `<svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${d}</svg>`;
  const TB = [
    {key: 'desc', label: 'Description', icon: line('<path d="M12 4v16M8.5 4h7M8.5 20h7"/>')},
    {key: 'item', label: 'Item no.', icon: line('<path d="M9.5 4 8 20M16 4l-1.5 16M5 9h15M4 15h15"/>')},
    {key: 'upc', label: 'UPC no.', icon: line('<text x="12" y="16.5" font-size="11.5" font-weight="700" text-anchor="middle" fill="currentColor" stroke="none">123</text>')},
    {key: 'bc', label: 'Barcode', icon: line('<path d="M4 4v16M7 4v16M10 4v16M13.5 4v16M16 4v16M20 4v16"/>'), menu: () => Object.entries(E.BC_NAMES), cur: () => f().bctype, set: v => { f().bctype = v; }},
    {key: 'epc', label: 'EPC mark', icon: `<svg width="20" height="20" viewBox="${E.EPC_VEC.tm.vb.join(' ')}" aria-hidden="true">${E.EPC_VEC.tm.inner}</svg>`,
      menu: () => [['tm', 'With TM'], ['reg', 'With ®'], ['none', 'No EPC mark']], cur: () => f().epcmark, set: v => { f().epcmark = v; }},
    {key: 'img', label: 'Image', icon: line('<rect x="3.5" y="4.5" width="17" height="15" rx="2"/><circle cx="9" cy="10" r="1.6"/><path d="M4 17l5-4.5 3.5 3 3-2.5 4.5 4"/>')}];
  const on = t => t.key === 'img' ? false : t.key === 'epc' ? f().epcmark !== 'none' : host.spec().checks[SHOW[t.key]];
  toolbar.insertAdjacentHTML('afterbegin', TB.map(t => `<div class="pb-tg"><button type="button" class="pb-tb" data-tb="${t.key}">${t.icon}<span>${t.label}</span></button>${t.menu
    ? `<button type="button" class="pb-tb pb-caret" data-tbm="${t.key}" aria-label="${t.label} options" aria-haspopup="menu" aria-expanded="false">▾</button><div class="pb-menu" role="menu" hidden></div>` : ''}</div>`).join(''));
  function updateTb() { if (host.spec()) TB.forEach(t => { const b = toolbar.querySelector(`[data-tb="${t.key}"]`); if (t.key !== 'img') b.setAttribute('aria-pressed', !!on(t)); b.classList.toggle('armed', !!ARM && ARM.key === t.key); }); }
  function closeMenus() { toolbar.querySelectorAll('.pb-menu').forEach(m => { m.hidden = true; }); toolbar.querySelectorAll('[data-tbm]').forEach(b => b.setAttribute('aria-expanded', 'false')); }
  function arm(a) {
    ARM = a; stage.classList.toggle('arming', !!a); hint.hidden = !a;
    if (a) hint.textContent = `Click the label where the ${a.extra && a.key !== 'img' ? 'extra ' : ''}${NAME[a.key]} should go, or press the button again to put it in the middle. Esc cancels.`;
    updateTb();
  }
  toolbar.addEventListener('click', e => {
    const b = e.target.closest('button'); if (!b || !host.active()) return;
    const d = b.dataset, t = TB.find(x => x.key === (d.tb || d.tbm || (b.closest('.pb-tg') && b.closest('.pb-tg').querySelector('[data-tb]').dataset.tb)));
    if (d.tbm) {
      const m = b.parentNode.querySelector('.pb-menu'), open = m.hidden; closeMenus(); if (!open) return;
      const row = (v, l, a) => `<button type="button" role="${a ? 'menuitem' : 'menuitemradio'}" ${a ? `data-add="${v}"` : `data-val="${v}" aria-checked="${v === t.cur()}"`}>${E.esc(l)}</button>`;
      m.innerHTML = t.menu().map(([v, l]) => row(v, l)).join('') + (t.key === 'bc' ? '<div class="pb-sep">Add another</div>' + t.menu().map(([v, l]) => row(v, l, true)).join('') : '');
      m.hidden = false; b.setAttribute('aria-expanded', 'true'); (m.querySelector('[aria-checked=true]') || m.querySelector('button')).focus();
    } else if (d.add) { closeMenus(); arm({key: 'bc', extra: true, ty: d.add}); b.closest('.pb-tg').querySelector('[data-tb]').focus(); }
    else if (d.val) { const was = on(t); closeMenus(); t.set(d.val); host.fill(); host.draw(); if (!was && on(t)) arm({key: t.key}); b.closest('.pb-tg').querySelector('[data-tb]').focus(); }
    else if (d.tb) {
      closeMenus();
      if (ARM && ARM.key === t.key) { place(); return; }
      if (t.key === 'img') { arm(null); host.file.value = ''; host.file.click(); } else arm({key: t.key, extra: !!on(t)});
    }
  });
  document.addEventListener('click', e => { if (!e.target.closest('.pb-tg')) closeMenus(); });
  toolbar.addEventListener('keydown', e => {
    const m = e.target.closest('.pb-menu'); if (!m) return;
    const list = [...m.querySelectorAll('button')], i = list.indexOf(e.target), go = {ArrowDown: i + 1, ArrowUp: i - 1 + list.length, Home: 0, End: list.length - 1}[e.key];
    if (go !== undefined) { e.preventDefault(); list[go % list.length].focus(); }
    else if (e.key === 'Escape') { e.preventDefault(); e.stopPropagation(); closeMenus(); m.parentNode.querySelector('[data-tbm]').focus(); } else if (e.key === 'Tab') closeMenus();
  });
  document.addEventListener('keydown', e => {
    if (e.key !== 'Escape' || !host.active()) return;
    if (drag || rsz || marq) end(false); else if (ARM) arm(null); else if (SEL.size) { SEL.clear(); markSel(); } else if (stage.contains(document.activeElement)) document.activeElement.blur();
  });
  /* Put the picked item on the label at (px, py), or in the middle. */
  function place(px, py) {
    const a = ARM, vb = svgOf().viewBox.baseVal; if (px === undefined) { px = vb.width / 2; py = vb.height / 2; }
    arm(null); let key = a.key;
    if (a.extra) {
      const xs = getXtra(), v = k => f()[k].trim(); key = 'x' + (Math.max(0, ...xs.map(y => +y.id.slice(1))) + 1);
      xs.push(a.key === 'img' ? {id: key, k: 'img', t: '', ty: '', src: a.src, ar: a.ar}
        : {id: key, k: a.key, t: a.key === 'epc' ? '' : a.key === 'bc' ? v('item') || v('upc') : v(a.key), ty: a.key === 'bc' ? a.ty || f().bctype : ''}); setXtra(xs);
    } else if (key === 'epc') { if (f().epcmark === 'none') f().epcmark = 'tm'; } else host.spec().checks[SHOW[key]] = true;
    put(key, null); host.draw();
    const g = itemEl(key), b = g && boxOf(g, {});
    if (b) { put(key, offset(r2(clamp(px - b.x - b.w / 2, -b.x, vb.width - b.x - b.w)), r2(clamp(py - b.y - b.h / 2, -b.y, vb.height - b.y - b.h)))); KFOCUS = key; host.draw(); }
  }
  /* A picture is shrunk before it is kept, because it is saved inside the label. */
  host.file.addEventListener('change', async () => {
    const file = host.file.files[0]; if (!file) return;
    if (!/^image\/(png|jpeg|webp)$/.test(file.type)) return note('Choose a PNG, JPEG or WebP image.');
    const spec = host.spec(), url = URL.createObjectURL(file), im = new Image();
    try {
      im.src = url; await im.decode();
      const w = im.naturalWidth, h = im.naturalHeight, sc = Math.min(1, IMG_MAX / Math.max(w, h)), c = document.createElement('canvas');
      c.width = Math.max(1, Math.round(w * sc)); c.height = Math.max(1, Math.round(h * sc)); c.getContext('2d').drawImage(im, 0, 0, c.width, c.height);
      let src = c.toDataURL('image/png');
      if (src.length > IMG_CHARS) return note('That image has too much detail to keep. Use a smaller or simpler one.');
      if (host.spec() === spec && host.active()) arm({key: 'img', extra: true, src, ar: w / h});
    } catch (_) { note('That image could not be opened.'); } finally { URL.revokeObjectURL(url); }
  });

  function disarm() { arm(null); closeMenus(); closePop(false); }
  return {drawn, remove, disarm, reset() { SEL.clear(); ACT = KFOCUS = drag = marq = rsz = null; disarm(); }};
};
