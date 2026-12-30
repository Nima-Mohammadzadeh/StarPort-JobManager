/* many.js: many proofs from one design (templates/_proof_many.html). The design is the label open in the builder. Each row pasted
   from Excel gets a copy of it with the row's own details, and that copy goes through the builder's checks and the builder's two
   server calls, as if it had been typed. The first part doesn't touch the page and is tested by tests/proof_many_test.js. */
(function (root, make) {
  const inNode = typeof module === 'object' && module.exports;
  const logic = inNode ? make(require('./label-engine.js'), require('./builder.js')) : make(root.LabelEngine, root.BuilderLogic);
  if (inNode) module.exports = logic; else root.ManyLogic = logic;
})(typeof self !== 'undefined' ? self : this, function (E, L) {
  'use strict';
  const COLS = [
    {k: 'item', label: 'Item number', w: 118}, {k: 'upc', label: 'UPC / EAN', w: 128, data: true}, {k: 'size', label: 'Label size', w: 104},
    {k: 'desc', label: 'Description', w: 190}, {k: 'inlay', label: 'Inlay', w: 134}, {k: 'clientcode', label: 'Client item code', w: 116, max: 80},
    {k: 'serial', label: 'First serial', w: 116, data: true}];
  const NAMES = {      // what a pasted header row may call each column (lower case)
    item: ['item number', 'item', 'item #', 'item no', 'item no.', 'sku', 'sku #', 'sku number', 'style', 'style #', 'style number'],
    upc: ['upc / ean', 'upc', 'upc code', 'upc number', 'upc #', 'ean', 'upc/ean', 'gtin', 'gtin-14', 'barcode'],
    size: ['label size', 'size', 'tag size'], desc: ['description', 'item description', 'product', 'product name', 'desc'],
    inlay: ['inlay', 'inlay type'], clientcode: ['client item code', 'item code', 'client code', 'customer item code'],
    serial: ['first serial', 'starting serial', 'starting serial number', 'serial', 'start serial', 'first serial number']};
  const MAX_ROWS = 100;
  const plain = s => String(s).toLowerCase().replace(/[\s_-]+/g, '');

  /* "L", "1.764 x 0.718" or '3" x 1"' -> {k} or {k: 'C', w, h}, else null */
  function sizeOf(text) {
    const t = text.trim(), std = E.SIZES.find(s => !s.custom && s.k === t.toUpperCase());
    if (std) return {k: std.k};
    const m = /^(\d*\.?\d+)\s*(?:"|”|in\.?|inch(?:es)?)?\s*[x×]\s*(\d*\.?\d+)\s*(?:"|”|in\.?|inch(?:es)?)?$/i.exec(t);
    if (!m) return null;
    const s = L.stdSize(+m[1], +m[2]);
    return s ? {k: s.k} : {k: 'C', w: +m[1], h: +m[2]};
  }
  /* What is wrong with a pasted UPC beyond the builder's own checks. Excel drops a leading zero, and the builder would take the
     11 digits left for a UPC without its check digit: another product's number. */
  function upcTrouble(text) {
    if (/\d[eE]\+?\d/.test(text)) return `Excel shortened this UPC to ${text}. Format the column as text or a whole number and copy it again`;
    if (!/^[\d\s-]*$/.test(text)) return 'A UPC has digits only';
    const d = text.replace(/\D/g, '');
    if (d.length !== 11) return '';
    const zero = E.parseCode('0' + d);
    return 'This UPC has 11 digits. ' + (zero.ok ? `Excel may have dropped a 0 in front: ${zero.shown}. ` : '') + 'Type all 12';
  }

  /* The design's own item number, UPC and description, and what this row has in their place. */
  function ids(spec) {
    const f = spec.fields, code = spec.checks.nsUpc ? {ok: false} : E.parseCode(f.upc);
    return {item: f.item.trim(), desc: f.desc.trim(), upc: f.upc.trim(), shown: code.ok ? code.shown : '', u12: code.ok && code.upc || '', ean: code.ok && code.ean || '', g14: code.ok ? code.g14 : ''};
  }
  const WHAT = {item: 'item number', desc: 'description', upc: 'UPC', shown: 'UPC', u12: 'UPC', ean: 'UPC', g14: 'UPC'};
  const rx = s => s.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
  /* A text typed on the design (added text, a barcode's own text, the notes) with the design's item swapped for the row's.
     Inside a longer text only 4 characters or more are swapped, so size "M" leaves "Made in USA" alone.
     lost: what the text needs and the row doesn't have. */
  function swap(text, was, now) {
    const t = text.trim(), lost = new Set();
    const pick = k => { if (!now[k]) lost.add(WHAT[k]); return now[k]; };
    const keys = Object.keys(WHAT).filter(k => was[k]).sort((a, b) => was[b].length - was[a].length);
    const whole = keys.find(k => was[k].toLowerCase() === t.toLowerCase());
    let out = text;
    if (whole) out = pick(whole);
    else {
      const parts = keys.filter(k => was[k].length >= 4);
      if (parts.length) out = text.replace(new RegExp(`(?<![A-Za-z0-9])(?:${parts.map(k => `(${rx(was[k])})`).join('|')})(?![A-Za-z0-9])`, 'gi'), (m, ...g) => pick(parts[g.findIndex((x, i) => i < parts.length && x !== undefined)]));
      const digits = out.replace(/[\s-]/g, '');      // the design's UPC written with spaces or dashes
      if (was.u12 && was.shown !== now.shown && digits.includes(was.u12)) lost.add('UPC');
    }
    return {text: out, lost: [...lost]};
  }
  const TEXTS = {bctext: 'barcode text', dmnumber: 'Data Matrix number', notes: 'notes'};
  const typed = f => ['c128', 'qr', 'dm'].includes(f.bctype) && f.bcsrc === 'text';
  const extras = f => { try { return JSON.parse(f.xtra || '[]'); } catch (_) { return []; } };

  /* A row whose layout was edited keeps what that label looks like and says; the encoding and the rest still come from the design. */
  const LAYOUT = ['cw', 'ch', 'offs', 'xtra', 'sty', 'epcmark', 'font', 'printcolor', 'printhex', 'printribbon', 'bctype', 'bcsrc', 'bctext', 'inlay', 'desc', 'item', 'upc', 'clientcode'];
  const LOOK = ['sd', 'sn', 'su', 'sb', 'nsDesc', 'nsItem', 'nsUpc'];
  function withLayout(design, layout) {
    if (!layout) return design;
    const s = E.cleanSpec(design), pick = (keys, from) => Object.fromEntries(keys.map(k => [k, from[k]]));
    s.size = layout.size; Object.assign(s.fields, pick(LAYOUT, layout.fields)); Object.assign(s.checks, pick(LOOK, layout.checks));
    return s;
  }
  /* What editing the layout changed that the row has a box for: {box: text}. */
  function boxesFrom(before, after, inlays) {
    const a = before.fields, b = after.fields, out = {}, za = E.render(before).size, zb = E.render(after).size;
    ['desc', 'item', 'upc', 'clientcode'].forEach(k => { if (a[k].trim() !== b[k].trim()) out[k] = b[k].trim(); });
    if (za.w !== zb.w || za.h !== zb.h) out.size = `${zb.w} x ${zb.h}`;
    if (a.inlay !== b.inlay) out.inlay = inlays.some(i => i.name === b.inlay) ? b.inlay : '';
    return out;
  }
  /* Wording that runs off the label or into something else. boxes: [{key, kind, x, y, w, h}] as drawn, in label units.
     known: the same for the design, whose trouble was already seen there; it counts again only when it is worse here.
     Returns {id: {msg, by}}, by is how far in label units. gap: how much room to ask for between two things. */
  const THING = {desc: 'description', item: 'item number', upc: 'UPC number', bc: 'barcode', epc: 'EPC mark'};
  function fitProblems(boxes, W, H, known = {}, gap = 0) {
    const out = {}, name = b => b.key[0] === 'x' ? 'added ' + (b.kind === 'bc' ? 'barcode' : b.kind === 'epc' ? 'EPC mark' : 'text') : THING[b.key], slack = 0.75;
    const add = (id, msg, by) => { if (by > slack + (known[id] ? known[id].by : 0)) out[id] = {msg, by}; };
    const list = boxes.filter(b => b.kind !== 'img' && b.w > 0 && b.h > 0);      // a picture may be a background
    list.forEach((a, i) => {
      add(a.key, `The ${name(a)} runs off the label`, Math.max(-a.x, -a.y, a.x + a.w - W, a.y + a.h - H));
      list.slice(i + 1).forEach(b => {
        const dx = Math.min(a.x + a.w, b.x + b.w) - Math.max(a.x, b.x), dy = Math.min(a.y + a.h, b.y + b.h) - Math.max(a.y, b.y);
        add(a.key + '+' + b.key, `The ${name(a)} runs into the ${name(b)}`, Math.min(dx, dy) + gap);
      });
    });
    return out;
  }

  /* Shrinks a row's text until it fits, and keeps it centered where the design has it. Text made bigger goes back towards its
     standard size first, then towards its standard place, then down to 5 pt. Only text changes, never a barcode or the EPC mark.
     boxes as for fitProblems, with natural: {x, y, w, h} before the hand move, s: its size against the standard one, and pt.
     like: the design's boxes. Returns {offs, keys: [what was changed]}, or null when nothing has to change or nothing helps. */
  function fitText(boxes, W, H, off, like = boxes, known = {}) {
    const text = b => ['desc', 'item', 'upc'].includes(b.kind), keys = boxes.filter(text).map(b => b.key);
    if (!Object.keys(fitProblems(boxes, W, H, known)).some(id => id.split('+').some(k => keys.includes(k)))) return null;
    return shrink(boxes, W, H, off, like, known, 2) || shrink(boxes, W, H, off, like, known, 0);      // with some air around it if there is room
  }
  function shrink(boxes, W, H, off, like, known, gap) {
    const mid = (b, n) => b.x + b.w / 2 - n.x - n.w / 2, items = {}, list = boxes.map(b => ({...b}));
    list.forEach(b => {
      if (!['desc', 'item', 'upc'].includes(b.kind)) return;
      const n = b.natural, own = b.key[0] !== 'x', d = like.find(x => x.key === b.key) || b, dx = mid(d, d.natural), dy = d.y - d.natural.y, path = [];
      const std = Math.min(b.s, 1), least = Math.min(std, 5 / b.pt), down = (from, to, t) => { for (let v = from - 0.05; v > to; v -= 0.05) path.push([v, t]); if (to < from) path.push([to, t]); };
      down(b.s, std, 1);
      if (own && (Math.abs(dx) > 0.01 || Math.abs(dy) > 0.01)) [0.75, 0.5, 0.25, 0].forEach(t => path.push([std, t]));
      down(std, least, own ? 0 : 1);
      items[b.key] = {b, at: -1, s: b.s, path, put: ([s, t]) => { const w = n.w * s; Object.assign(b, {x: n.x + n.w / 2 + dx * t - w / 2, y: n.y + dy * t, w, h: n.h * s}); return [dx * t, dy * t, s, n.x + n.w / 2, n.y]; }};
    });
    const more = i => i && i.at + 1 < i.path.length;
    for (;;) {
      const ids = Object.keys(fitProblems(list, W, H, known, gap)).map(id => id.split('+').map(k => items[k]).filter(Boolean)).filter(p => p.length);
      if (!ids.length) break;
      const go = new Set();
      ids.forEach(p => { const can = p.filter(more), top = Math.max(...can.map(i => i.s)); can.filter(i => i.s > top - 0.01).forEach(i => go.add(i)); });      // the bigger of two gives way
      if (!go.size) return null;
      go.forEach(i => { i.at++; i.s = i.path[i.at][0]; i.o = i.put(i.path[i.at]); });
    }
    const offs = {...off}, keys = Object.keys(items).filter(k => items[k].o), r3 = n => Math.round(n * 1000) / 1000;
    keys.forEach(k => { const o = items[k].o.map(r3); if (o[2] !== 1) offs[k] = o; else if (o[0] || o[1]) offs[k] = o.slice(0, 2); else delete offs[k]; });
    return keys.length ? {offs, keys} : null;
  }

  function fittedText(keys) {
    const n = [...new Set(keys.map(k => THING[k] || 'added text'))], t = n.length > 1 ? n.slice(0, -1).join(', ') + ' and ' + n[n.length - 1] : n[0];
    return `The ${t} ${n.length > 1 ? 'were' : 'was'} changed to fit this label. Check the picture.`;
  }

  /* The design with one row's details: {spec, errors: [{k, msg}], warns: [{k, msg}]}. */
  function rowSpec(design, row, inlays = []) {
    const spec = E.cleanSpec(design), f = spec.fields, un = spec.checks, errors = [], warns = [], was = ids(spec);
    const bad = (k, msg) => errors.push({k, msg}), at = k => (row[k] || '').trim();
    f.item = at('item'); if (f.item) un.nsItem = false;
    f.upc = at('upc'); if (f.upc) un.nsUpc = false;
    f.clientcode = at('clientcode');
    if (at('desc')) { f.desc = at('desc'); un.nsDesc = false; }
    if (at('serial')) f.serial = at('serial').replace(/[,\s]/g, '');
    if (upcTrouble(f.upc)) { bad('upc', upcTrouble(f.upc)); f.upc = ''; }

    const inlay = at('inlay') ? inlays.find(i => plain(i.name) === plain(at('inlay'))) : null;
    if (at('inlay') && !inlay) bad('inlay', `${at('inlay')} is not on the Inlays list in Settings`);
    let size = at('size') ? sizeOf(at('size')) : null;
    if (at('size') && !size) bad('size', `${at('size')} is not a size. Type it like 3 x 1, or L, Y, S, B or W`);
    if (!at('size') && inlay && inlay.size_key && spec.size !== 'C') size = {k: inlay.size_key};      // as when it is picked in the builder
    const old = E.render(spec), same = size && (size.k === 'C' ? L.stdSize(size.w, size.h) || Math.abs(old.size.w - size.w) < 0.011 && Math.abs(old.size.h - size.h) < 0.011
      : size.k === spec.size || (z => z && z.k === size.k)(L.stdSize(old.size.w, old.size.h)));
    let turned = false;
    if (size && !same) {
      const moved = Object.keys(old.off).length;
      turned = L.pickSize(spec, size.k, old.v, inlay ? inlay.name : size.k === 'C' ? f.inlay : '');
      if (size.k === 'C') { f.cw = String(size.w); f.ch = String(size.h); }
      if (moved) warns.push({k: 'size', msg: 'Another size than the design, so items moved by hand went back to their places. Check the picture'});
    } else if (inlay) turned = L.putInlay(f, inlay.name);
    if (turned) warns.push({k: 'inlay', msg: 'Another inlay than the design, so its orientation went back to 1, normal'});
    if (inlay && inlay.size_key && spec.size !== 'C' && inlay.size_key !== spec.size) warns.push({k: 'inlay', msg: `Inlay ${inlay.name} fits size ${inlay.size_key}, not ${spec.size}`});

    const now = ids(spec), change = (text, name) => {
      const s = swap(text, was, now);
      s.lost.forEach(w => bad(w === 'UPC' ? 'upc' : w === 'description' ? 'desc' : 'item', `The design's ${name} has its ${w} in it, so this row needs one too`));
      return s.text;
    };
    if (typed(f)) f.bctext = change(f.bctext, TEXTS.bctext);
    f.dmnumber = change(f.dmnumber, TEXTS.dmnumber); f.notes = change(f.notes, TEXTS.notes);
    const list = extras(f);
    if (list.length) f.xtra = JSON.stringify(list.map(x => x && typeof x.t === 'string' && x.t ? {...x, t: change(x.t, 'added text')} : x));
    return {spec, errors, warns};
  }
  /* What every proof gets just as the design has it, for the person to look over: [[name, text]]. */
  function sameOnAll(design) {
    const f = E.cleanSpec(design).fields, was = ids(E.cleanSpec(design)), out = [];
    const none = {item: '', desc: was.desc, upc: '', shown: '', u12: '', ean: '', g14: ''}, fixed = t => t.trim() && !swap(t, was, none).lost.length;
    const add = (name, t) => { if (fixed(t)) out.push([name, t.trim()]); };
    if (typed(f)) add('barcode text', f.bctext);
    if (f.dmnumber.trim().toUpperCase() !== 'N/A') add('Data Matrix number', f.dmnumber);
    extras(f).forEach(x => { if (x && x.k !== 'epc' && x.k !== 'img' && !(x.k === 'bc' && ['upca', 'ean13'].includes(x.ty))) add(x.k === 'bc' ? 'added barcode' : 'added text', String(x.t || '')); });
    add('kill password', f.killpw); add('access password', f.accesspw); add('PO or reference', f.ref); add('notes', f.notes);
    return out;
  }

  /* The item as the server names the proof: its UPC, else the item number, else the description. */
  function itemOf(spec, r) { return r.code.ok && !spec.checks.nsUpc ? r.code.shown : spec.fields.item.trim() || spec.fields.desc.trim(); }
  const OWN = new Set(['desc', 'item', 'upc']), OWN_WAIT = {'Item description': 'desc', 'Item number': 'item', 'UPC / EAN': 'upc'};
  const COL_OF = {desc: 'desc', item: 'item', upc: 'upc', gcp: 'upc', serial: 'serial', cw: 'size', ch: 'size'};
  /* rows: [{item, upc, size, …, layout: the row's edited label} or null for an empty row]. ctx: {inlays, render (the builder's), taken: {item (lower case): {id, pf_number, state}}}.
     Returns {shared: [what to fix on the design itself], rows: [null or {spec, r, item, errors, warns, small}]}. small: text
     that had to get too small to fit. */
  function check(design, rows, ctx = {}) {
    const render = ctx.render || E.render, taken = ctx.taken || {}, r0 = render(design), shared = new Set(), seen = {}, runs = {};
    const own = new Set(r0.issues.map(i => i.text));      // what the design has too is not said again on every row
    const range = (spec, r) => { const n = BigInt(Math.min(1e12, Math.max(1, Math.floor(+spec.fields.qty || 1)))), a = BigInt(r.serial); return [a, a + n - 1n]; };
    r0.issues.filter(i => i.lv === 'bad' && !OWN.has(i.field) && i.field !== 'gcp' && i.field !== 'serial').forEach(i => shared.add(i.text));
    r0.open.filter(t => !OWN_WAIT[t]).forEach(t => shared.add(`${t}: waiting on the customer`));
    const out = rows.map((row, n) => {
      if (!row) return null;
      const {spec, errors, warns} = rowSpec(withLayout(design, row.layout), row, ctx.inlays), r = render(spec), small = [], bad = (k, msg) => { if (!errors.some(e => e.msg === msg)) errors.push({k, msg}); };
      const upcBad = errors.some(e => e.k === 'upc');
      r.issues.forEach(i => {
        if (i.lv === 'bad') {
          if (upcBad && i.field === 'upc') return;                 // already said, and better
          if (own.has(i.text) && !OWN.has(i.field) && !(i.field === 'serial' && row.serial)) shared.add(i.text); else bad(COL_OF[i.field] || '', i.text);
        } else if (i.lv === 'warn' && i.field === 'desc' && !own.has(i.text)) small.push(i.text.replace(/\.$/, ''));
        else if (i.lv === 'warn' && (!own.has(i.text) || OWN.has(i.field))) warns.push({k: COL_OF[i.field] || '', msg: i.text});
      });
      r.open.forEach(t => { if (OWN_WAIT[t]) bad(OWN_WAIT[t], `${t}: the design is waiting on the customer for it. Type this row's`); });
      const item = itemOf(spec, r), key = item.toLowerCase();
      if (!row.item && !row.upc && !row.desc) bad('item', 'Enter an item number or a UPC');
      else if (key) {
        const dup = r.code.ok ? 'g' + r.code.g14 : key;
        if (seen[dup] !== undefined) bad(r.code.ok ? 'upc' : 'item', `${item} is also on row ${seen[dup] + 1}`); else seen[dup] = n;
        const t = taken[key];
        if (t && t.id !== row.draftId) bad(r.code.ok ? 'upc' : 'item', `${spec.fields.customer.trim()} already has a proof for ${item}: ${[t.pf_number, t.state.toLowerCase()].filter(Boolean).join(', ')}. Change that one with Revise`);
      }
      /* Only an SGTIN has the item in it. With the other schemes two items that start at one serial would get the same tags. */
      if (r.encoding && !errors.length) {
        const k = r.encoding.plan.key, [a, b] = range(spec, r), list = runs[k] = runs[k] || (r0.encoding && r0.encoding.plan.key === k && itemOf(design, r0).toLowerCase() !== key ? [[...range(design, r0), 'the design']] : []);
        const hit = r.fam === 'sgtin' ? null : list.find(x => a <= x[1] && x[0] <= b);
        if (hit) bad('serial', `Same tag numbers as ${hit[2]}. ${r.scheme} tags don't hold the item, so give each row its own first serial`);
        else list.push([a, b, `row ${n + 1}`]);
      }
      if (!errors.length && !shared.size && L.pdfBlock(r)) bad('', L.pdfBlock(r));
      return {spec, r, item, errors, warns, small};
    });
    return {shared: [...shared], rows: out};
  }
  return {COLS, NAMES, MAX_ROWS, sizeOf, upcTrouble, swap, rowSpec, sameOnAll, withLayout, boxesFrom, fitProblems, fitText, fittedText, check};
});

/* ---------------------------------------------------------------- the window ---------------------------------------------------------------- */
if (typeof document !== 'undefined') (function () {
  'use strict';
  const E = window.LabelEngine, L = window.BuilderLogic, X = window.ManyLogic, fonts = window.LabelFonts, esc = E.esc;
  const el = id => document.getElementById('mp-' + id), table = el('table'), bodies = () => [...table.tBodies];
  /* M: the design the rows are for, the proofs the customer already has, and whether PDFs are being made. */
  let M = {key: null, design: null, inlays: [], known: {}, taken: {}, asked: new Set(), busy: false, stop: false};
  const render = spec => L.withFont(E.render(spec), E.fontsUsed(spec), fonts.ready), done = tb => tb.classList.contains('done');
  const css = spec => E.fontsUsed(spec).map(fonts.css).join(''), drawing = spec => (M.inlays.find(i => i.name === spec.fields.inlay) || {}).drawing;
  const open = () => document.getElementById('ov-many').classList.contains('on');

  /* Where everything on a label is drawn: the browser measures it, so the fonts and hand moves count. */
  function boxes(r) {
    const at = el('measure'); at.innerHTML = `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 ${r.W} ${r.H}" width="${r.W}" height="${r.H}" font-family="${E.FONT}">${r.inner}</svg>`;
    const kinds = Object.fromEntries(r.xtra.map(x => [x.id, x.k])), out = [...at.querySelectorAll('g[data-obj]')].map(g => {
      const key = g.dataset.obj, b = g.getBBox(), [dx = 0, dy = 0, s = 1, ox = 0, oy = 0] = r.off[key] || [];
      const t = g.querySelector('text');
      return {key, kind: kinds[key] || key, natural: {x: b.x, y: b.y, w: b.width, h: b.height}, s, pt: t ? t.getAttribute('font-size') / E.PT : 0, x: ox + (b.x - ox) * s + dx, y: oy + (b.y - oy) * s + dy, w: b.width * s, h: b.height * s};
    });
    at.innerHTML = ''; return out;
  }
  const lookOf = r => r.inner + r.W + 'x' + r.H;
  /* Every row as it will be printed: checked, and its text shrunk where it doesn't fit. A layout someone edited is left as it is.
     w.fitted: what was shrunk. */
  function checked(taken) {
    const res = X.check(M.design, readRows(), {inlays: M.inlays, render, taken});
    bodies().forEach((tb, i) => {
      const w = res.rows[i]; if (!w || tb.layout) return;
      const look = lookOf(w.r);
      if (!tb.fit || tb.fit.look !== look) {
        const b = boxes(w.r), like = w.r.W === M.size.W && w.r.H === M.size.H ? M.boxes : b;
        tb.fit = {look, to: X.fitText(b, w.r.W, w.r.H, w.r.off, like) || X.fitText(b, w.r.W, w.r.H, w.r.off, like, M.known)};
      }
      const to = tb.fit.to; if (!to) return;
      w.spec.fields.offs = Object.keys(to.offs).length ? JSON.stringify(to.offs) : ''; w.r = render(w.spec); w.fitted = to.keys;
    });
    return res;
  }
  /* What doesn't fit on a row's label. */
  function unfit(tb, w) {
    const look = (tb.layout ? 'own ' : '') + lookOf(w.r);
    if (tb.look !== look) { tb.look = look; tb.trouble = X.fitProblems(boxes(w.r), w.r.W, w.r.H, tb.layout ? {} : M.known); }
    return [...Object.values(tb.trouble).map(x => x.msg), ...w.small];
  }

  async function manyOpen() {
    const d = window.builderDesign && window.builderDesign(); if (!d) return;
    if (d.key !== M.key) { bodies().forEach(tb => tb.remove()); M = {...M, key: d.key, taken: {}, asked: new Set()}; el('paste').textContent = ''; }
    if (!d.inlays.length) { try { d.inlays = await api('/api/inlays'); } catch (e) { return toast(e.message, true); } }
    await Promise.all(E.fontsUsed(d.spec).map(fonts.load));
    if (d.spec.fields.customer !== (M.design && M.design.fields.customer)) { M.taken = {}; M.asked = new Set(); }
    M.design = d.spec; M.inlays = d.inlays; M.known = {}; bodies().forEach(tb => { tb.look = ''; tb.fit = null; });      // measured again, against the design as it is now
    el('cols').innerHTML = '<col style="width:40px"><col style="width:134px">' + X.COLS.map(c => `<col style="width:${c.w + 6}px">`).join('') + '<col style="width:34px">';
    table.style.width = (40 + 134 + 34 + X.COLS.reduce((t, c) => t + c.w + 6, 0)) + 'px';
    el('head').innerHTML = '<th class="bn" scope="col">#</th><th scope="col">Label</th>' + X.COLS.map(c => `<th scope="col">${c.label}</th>`).join('') + '<th class="bx" aria-label="Remove row"></th>';
    const f = d.spec.fields, z = E.render(d.spec), same = X.sameOnAll(d.spec), short = t => t.length > 60 ? t.slice(0, 57) + '…' : t;
    el('design').innerHTML = `<b>Design:</b> ${esc([f.customer.trim() || 'no customer yet', f.desc.trim(), `${z.size.w} x ${z.size.h} in`, f.inlay, z.scheme].filter(Boolean).join(' · '))}`
      + (same.length ? `<br><b>Same on every proof:</b> ${same.map(([k, t]) => `${esc(k)} "${esc(short(t))}"`).join(', ')}` : '');
    if (!bodies().length) addRows(6);
    el('msg').textContent = ''; openOv('ov-many'); { const r = render(d.spec); M.boxes = boxes(r); M.size = {W: r.W, H: r.H}; M.known = X.fitProblems(M.boxes, r.W, r.H); } validate();
    const own = Object.values(M.known).map(x => x.msg);      // rows are only told when theirs is worse
    if (own.length) el('design').innerHTML += `<div class="mp-own"><b>On the design itself:</b> ${esc(own.join('. '))}. Every row starts from that.</div>`;
    const first = table.querySelector('tbody:not(.done) input'); if (first) first.focus();
  }
  function manyClose() {
    if (M.busy) { el('msg').textContent = 'PDFs are still being made. Press Stop first.'; return; }
    closeOv('ov-many');
  }

  function addRows(n) {
    for (let i = 0; i < n && bodies().length < X.MAX_ROWS; i++) {
      const tb = document.createElement('tbody'); tb.className = 'brow';
      tb.innerHTML = '<tr class="in"><th class="bn" scope="row"></th><td class="mp-pic"></td>' + X.COLS.map(c => `<td><input data-k="${c.k}"${c.max ? ` maxlength="${c.max}"` : ''}${c.data ? ' class="data"' : ''} autocomplete="off"></td>`).join('')
        + `<td class="bx"><button type="button" tabindex="-1">✕</button></td></tr><tr class="note" hidden><td colspan="${X.COLS.length + 3}"><div class="nt" aria-live="polite"></div></td></tr>`;
      table.appendChild(tb);
    }
    number();
  }
  function number() {
    bodies().forEach((tb, i) => {
      tb.querySelector('.bn').textContent = done(tb) ? '✓' : i + 1; tb.querySelector('.bx button').setAttribute('aria-label', `Remove row ${i + 1}`);
      tb.querySelectorAll('input').forEach(x => x.setAttribute('aria-label', `${X.COLS.find(c => c.k === x.dataset.k).label}, row ${i + 1}`));
    });
    el('add').disabled = bodies().length >= X.MAX_ROWS;
  }
  function note(tb, html) { const n = tb.querySelector('tr.note'); n.hidden = !html; n.querySelector('.nt').innerHTML = html; }
  /* Every row in screen order; empty ones and those already made are null. */
  function readRows() {
    return bodies().map(tb => {
      if (done(tb)) return null;
      const o = {}; tb.querySelectorAll('input').forEach(i => { o[i.dataset.k] = i.value.trim(); });
      return X.COLS.some(c => o[c.k]) ? {...o, draftId: tb.draft && tb.draft.proofId, layout: tb.layout} : null;
    });
  }
  const pdfs = n => `${n} PDF${n === 1 ? '' : 's'}`;
  /* w.held: the wording doesn't fit and nobody has said yet that it is right, so its PDF waits.
     quiet: leave the message at the bottom as it is */
  function validate(quiet) {
    const all = bodies(), res = checked(M.taken);
    let ready = 0, bad = 0, look = 0;
    el('shared').hidden = !res.shared.length;
    el('shared').innerHTML = res.shared.length ? `<b>Fix this on the design first.</b> Close this window to change it; your rows stay.<ul>${res.shared.map(t => `<li>${esc(t)}</li>`).join('')}</ul>` : '';
    all.forEach((tb, i) => {
      if (done(tb)) return;
      const w = res.rows[i], bn = tb.querySelector('.bn'), pic = tb.querySelector('.mp-pic');
      const gray = w ? {desc: w.spec.fields.desc, inlay: w.spec.fields.inlay, size: `${w.r.size.w} x ${w.r.size.h}`, serial: w.spec.fields.serial} : {};
      tb.querySelectorAll('input').forEach(x => {
        const k = x.dataset.k, e = !!w && w.errors.some(y => y.k === k);
        x.classList.toggle('bad', e); x.toggleAttribute('aria-invalid', e); x.classList.toggle('warn', !!w && w.warns.some(y => y.k === k)); x.placeholder = gray[k] || '';
      });
      bn.className = 'bn' + (w && w.errors.length ? ' bad' : '');
      const {r, spec} = w || {}, art = w ? `<button type="button" title="See it bigger"><svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 ${r.W} ${r.H}" font-family="${E.FONT}" role="img" aria-label="Label for ${esc(w.item)}">${E.artInner(r, drawing(spec))}</svg></button><button type="button" class="mp-lay" data-do="edit">${tb.layout ? 'Edit layout again' : 'Edit layout'}</button>` : '';
      if (tb.art !== art) { tb.art = art; pic.innerHTML = art; }
      if (!w) { if (!tb.failed) note(tb, ''); return; }
      const fit = unfit(tb, w); w.held = fit.length > 0 && tb.accepted !== tb.look;
      if (w.errors.length) bad++; else if (w.held) look++; else ready++;
      if (w.held && !w.errors.length) bn.className = 'bn look';
      const lines = (list, c) => [...new Set(list.map(x => x.msg))].map(m => `<span class="${c}">${esc(m)}.</span>`).join('').replace(/\.\.<\/span>/g, '.</span>');
      note(tb, (tb.failed ? `<span class="e">Not made: ${esc(tb.failed)}</span>` : '') + lines(w.errors, 'e') + lines(fit.map(msg => ({msg})), 'w') + lines(w.warns, 'w')
        + (w.fitted ? `<span class="k">${esc(X.fittedText(w.fitted))}</span>` : '')
        + (w.held ? '<span><button type="button" class="btn sm" data-do="edit">Edit layout</button><button type="button" class="btn sm" data-do="accept">Use it as it is</button></span>' : ''));
    });
    if (!quiet) el('msg').textContent = !ready && !bad && !look ? '' : `${ready} ready` + (look ? `, ${look} where the wording doesn't fit` : '') + (bad ? `, ${bad} with something to fix` : '');
    el('go').textContent = ready ? `Make ${pdfs(ready)}` : 'Make PDFs'; el('go').disabled = M.busy || !ready || res.shared.length > 0;
    askTaken(res.rows);
    return res;
  }
  /* Which items the customer already has a proof for, looked up once each. */
  async function askTaken(rows) {
    const customer = M.design.fields.customer.trim(), asked = M.asked, items = [...new Set(rows.filter(w => w && w.item).map(w => w.item))].filter(i => !asked.has(i.toLowerCase()));
    if (!items.length || !customer) return;
    items.forEach(i => asked.add(i.toLowerCase()));
    let d; try { d = await api('/api/proofs/taken', {method: 'POST', body: {customer, items}}); } catch (e) { items.forEach(i => asked.delete(i.toLowerCase())); return; }      // the save checks it again
    if (M.asked !== asked) return;
    Object.entries(d.taken).forEach(([i, t]) => { M.taken[i.toLowerCase()] = t; });
    if (Object.keys(d.taken).length && open() && !M.busy) validate();
  }

  /* Open one row's label in the builder. What comes back is that row's own layout, and has been looked at. */
  function editRow(tb, w) {
    closeOv('ov-many');
    builderRow({spec: w.spec, title: `Row ${bodies().indexOf(tb) + 1}: ${w.item || 'no item yet'}`, done: spec => {
      openOv('ov-many');
      if (spec) {
        tb.layout = spec;
        Object.entries(X.boxesFrom(w.spec, spec, M.inlays)).forEach(([k, v]) => { tb.querySelector(`[data-k="${k}"]`).value = v; });
        const now = checked().rows[bodies().indexOf(tb)];
        if (now) { unfit(tb, now); tb.accepted = tb.look; }
      }
      validate(); tb.scrollIntoView({block: 'nearest'}); const again = tb.querySelector('.mp-lay'); if (again) again.focus();
    }});
  }

  /* ---------- making them, one after the other ---------- */
  async function makeOne(tb, w) {
    const at = tb.draft || {proofId: null, base: null}, z = w.r.size;
    const s = await api('/api/proofs/drafts', {method: 'POST', body: {proof_id: at.proofId, spec: {...w.spec, w: z.w, h: z.h}, base: at.base}});
    tb.draft = {proofId: s.proof_id, base: s.spec};                 // if the PDF fails, the next try goes on from this draft
    return api(`/api/proofs/versions/${s.version_id}/make-pdf`, {method: 'POST', body: L.pdfBody(w.spec, w.r, s.spec, drawing(w.spec), css(w.spec))});
  }
  function busy(on) {
    M.busy = on; table.inert = on; ['add', 'clear', 'close'].forEach(i => { el(i).disabled = on; }); el('stop').hidden = !on; el('stop').disabled = false;
    if (!on) number();
  }
  async function manyGo() {
    if (M.busy || !(await proofWho()) || M.busy || !open()) return;
    const res = validate(); if (res.shared.length) return;
    const todo = bodies().map((tb, i) => ({tb, w: res.rows[i]})).filter(x => x.w && !x.w.errors.length && !x.w.held);
    if (!todo.length) return;
    let made = 0, failed = 0, row = 0, why = ''; M.stop = false; busy(true); el('go').disabled = true;
    for (const [i, {tb, w}] of todo.entries()) {
      if (M.stop) { why = 'Stopped.'; break; }
      el('msg').textContent = `Making ${i + 1} of ${todo.length}: ${w.item}`;
      tb.failed = '';
      try {
        const d = await makeOne(tb, w);
        made++; row = 0; tb.classList.add('done'); tb.querySelectorAll('input').forEach(x => { x.readOnly = true; x.classList.remove('bad', 'warn'); });
        const bn = tb.querySelector('.bn'); bn.className = 'bn ok'; bn.textContent = '✓';
        M.taken[w.item.toLowerCase()] = {id: d.proof_id, pf_number: d.pf_number, state: 'Awaiting approval'};
        note(tb, `<span class="k">Made ${esc(d.pf_number)}. <a href="/api/proofs/versions/${+d.version_id}/pdf" target="_blank" rel="noopener">Open PDF</a></span>`);
      } catch (e) {
        failed++; tb.failed = e.message;
        if (e.data && e.data.proof_id && !tb.draft) M.asked.delete(w.item.toLowerCase());      // someone made it since: look it up again
        if (++row === 2 && i + 1 < todo.length) { why = 'Stopped after two in a row failed.'; break; }      // most likely the host PC, not the rows
      }
      tb.scrollIntoView({block: 'nearest'});
    }
    busy(false); validate(true);
    el('msg').textContent = [made ? `${pdfs(made)} made. ${made === 1 ? 'It is' : 'They are'} on Proofs, waiting for approval.` : 'No PDFs were made.', failed ? `${failed} not made: see the red notes.` : '', why].filter(Boolean).join(' ');
  }

  el('go').onclick = manyGo;
  el('stop').onclick = () => { M.stop = true; el('stop').disabled = true; };
  el('add').onclick = () => addRows(5);
  el('clear').onclick = async () => {
    const n = readRows().filter(Boolean).length;
    if (n && !await ask({title: `Clear ${n} row${n > 1 ? 's' : ''}?`, text: 'What was typed or pasted is lost. Proofs already made stay.', ok: 'Clear rows', danger: true})) return;
    bodies().forEach(tb => tb.remove()); addRows(6); el('paste').textContent = ''; validate();
  };
  table.addEventListener('click', e => {
    const b = e.target.closest('button'), tb = b && b.closest('tbody'); if (!tb) return;
    if (b.closest('.bx')) { tb.remove(); if (!bodies().length) addRows(1); number(); validate(); return; }
    const w = checked().rows[bodies().indexOf(tb)];
    if (w && b.dataset.do === 'accept') { unfit(tb, w); tb.accepted = tb.look; validate(); }
    else if (w && b.dataset.do === 'edit') editRow(tb, w);
    else if (w && !done(tb)) ask({title: w.item || 'Label', html: `<div class="mp-big">${E.proofArt(w.r, drawing(w.spec))}</div>`, ok: 'Close', look: true});
  });
  table.addEventListener('keydown', e => {      // Enter moves down a row, like a spreadsheet
    if (e.key !== 'Enter' || e.target.tagName !== 'INPUT') return;
    e.preventDefault();
    const at = e.target.closest('tbody'); if (!at.nextElementSibling) addRows(1);
    if (at.nextElementSibling) at.nextElementSibling.querySelector(`[data-k="${e.target.dataset.k}"]`).focus();
  });
  table.addEventListener('input', debounce(e => { if (open() && !M.busy) validate(); }, 250));
  table.addEventListener('input', e => { const tb = e.target.closest('tbody'); if (tb) tb.failed = ''; });
  table.addEventListener('paste', e => {
    const t = e.target; if (t.tagName !== 'INPUT' || t.readOnly) return;
    const text = (e.clipboardData || window.clipboardData).getData('text');
    if (!text.includes('\t') && !text.includes('\n')) return;
    e.preventDefault();
    let lines = batchSplit(text); const said = [], cols = X.COLS.map(c => c.k);
    const head = lines.length ? batchHeader(lines[0], X.NAMES, Math.min(2, lines[0].length)) : null, keys = head || cols.slice(cols.indexOf(t.dataset.k));
    if (head) {
      const left = lines[0].filter((v, i) => v && !head[i]); lines = lines.slice(1);
      if (left.length) said.push(`Left out: ${left.join(', ')}.`);
    }
    const extra = head ? 0 : Math.max(0, ...lines.map(l => l.length - keys.length));
    let tb = t.closest('tbody'), n = 0;
    for (const line of lines) {
      while (tb && done(tb)) tb = tb.nextElementSibling;
      if (!tb) { const had = bodies().length; addRows(1); if (bodies().length === had) break; tb = table.lastElementChild; }
      line.forEach((v, i) => { const x = keys[i] && tb.querySelector(`[data-k="${keys[i]}"]`); if (x) x.value = v; });
      tb.failed = ''; n++; tb = tb.nextElementSibling;
    }
    said.unshift(`Pasted ${n} row${n === 1 ? '' : 's'}${head ? ', matched by the header row' : ''}.`);
    if (n < lines.length) said.push(`${lines.length - n} more did not fit: paste ${X.MAX_ROWS} at a time.`);
    if (extra) said.push(`${extra} column${extra > 1 ? 's' : ''} on the right ${extra > 1 ? 'were' : 'was'} left out.`);
    el('paste').textContent = said.join(' '); validate();
  });
  window.addEventListener('beforeunload', e => { if (M.busy) e.preventDefault(); });

  Object.assign(window, {manyOpen, manyClose});
})();
