/* builder.js: the proof builder screen (templates/_proof_builder.html). label-engine.js draws, label-editor.js handles the
   mouse and keyboard on the label. The first part doesn't touch the page and is tested by tests/proof_builder_test.js. */
(function (root, make) {
  const inNode = typeof module === 'object' && module.exports;
  const logic = make(inNode ? require('./label-engine.js') : root.LabelEngine);
  if (inNode) module.exports = logic; else root.BuilderLogic = logic;
})(typeof self !== 'undefined' ? self : this, function (E) {
  'use strict';

  const stdSize = (w, h) => E.SIZES.find(s => !s.custom && Math.abs(s.w - w) < 0.011 && Math.abs(s.h - h) < 0.011);
  const inlayName = t => E.INLAYS.find(i => i === t) || E.INLAYS.find(i => t && i.startsWith(t + '-')) || t;
  /* Give a label this size, if it isn't that size already. Moved items go back to their places. */
  function fitSize(spec, w, h) {
    const now = E.render(spec).size, std = stdSize(w, h), f = spec.fields;
    if (!(w > 0 && h > 0) || (Math.abs(now.w - w) < 0.011 && Math.abs(now.h - h) < 0.011)) return;
    spec.size = std ? std.k : 'C'; f.cw = std ? '' : String(w); f.ch = std ? '' : String(h); f.offs = '';
  }
  /* Another inlay starts the normal way round. Says so (true) when the orientation picked for the one before it was dropped. */
  function putInlay(f, name) {
    const back = f.orient === '2' && name !== f.inlay;
    f.inlay = name;
    if (back) f.orient = '1';
    return back;
  }
  /* A picked size brings its inlay and EPC mark, keeps the layout number (v), and puts moved items back. Returns what putInlay says. */
  function pickSize(spec, k, v, inlay) {
    const s = E.SIZES.find(x => x.k === k), f = spec.fields;
    spec.size = k; f.offs = ''; f.epcmark = s.epc;
    const turned = putInlay(f, inlay || s.inlay);
    if (!s.custom) { f.cw = ''; f.ch = ''; }
    if (v) Object.assign(spec.checks, E.showChecks(E.PRESETS(k, v)));
    return turned;
  }
  /* What the server makes the PDF from. */
  function pdfBody(spec, r, base, drawing, css) {
    return {base, art: E.proofArt(r, drawing, css), rows: E.pdfRows(spec, r), page2: E.productionDetails(spec, r), roll: E.rollArt(spec, r, css)};
  }
  /* A copied label with the proof's details as they are now: they may have been corrected since the label was saved. */
  function withDetails(spec, p) {
    const f = spec.fields, code = E.parseCode(f.upc), item = code.ok && !spec.checks.nsUpc ? code.shown : f.item.trim() || f.desc.trim();
    fitSize(spec, +p.width, +p.height);
    if (p.customer) f.customer = p.customer;
    f.desc = p.description || ''; f.clientcode = p.client_item_code || '';
    if (p.inlay) { if (inlayName(p.inlay) !== inlayName(f.inlay)) f.orient = '1'; f.inlay = inlayName(p.inlay); }
    if (p.item && p.item !== item) {
      if (p.kind !== 'item' && E.parseCode(p.item).ok) { f.upc = p.item; spec.checks.nsUpc = false; } else { f.item = p.item; f.upc = ''; }
    }
    return spec;
  }
  /* A new label filled from a proof's own details, for a proof that has a PDF but no label saved here. */
  /* A new label starts in Bogle, which comes with the app. A saved label keeps the font it has. */
  const NEW_FONT = 'Bogle';
  function blank() { const s = E.newSpec('L'); s.fields.font = NEW_FONT; return s; }
  function specFromProof(p) {
    const w = +p.width, h = +p.height, full = inlayName(String(p.inlay || '').trim()), std = stdSize(w, h);
    const spec = E.newSpec(std ? std.k : w > 0 && h > 0 ? 'C' : E.INLAY_SIZE[full] || 'L'), f = spec.fields;
    if (spec.size === 'C') { f.cw = String(w); f.ch = String(h); }
    if (full) f.inlay = full;
    const code = p.kind !== 'item' && E.parseCode(String(p.item || '')).ok;
    f.customer = p.customer || ''; f.desc = p.description || ''; f.clientcode = p.client_item_code || '';
    f[code ? 'upc' : 'item'] = p.item || '';
    if (p.serial) f.serial = String(p.serial);          // a job's own first serial
    if (p.epc_filter != null) f.filter = String(p.epc_filter);
    f.font = NEW_FONT;
    return spec;
  }
  /* What the builder opens with for a proof (from /api/proofs/<id>): its draft, else a copy of the newest label with the proof's
     details as they are now. A draft gets corrected details on the server, except the size, which is fitted here. */
  function startFrom(d) {
    const v = d.versions.find(x => x.spec), draft = !!v && v.state === 'draft';
    const raw = v && JSON.parse(v.spec), spec = v ? E.cleanSpec(raw) : specFromProof(d.proof);
    if (draft) fitSize(spec, +raw.w, +raw.h); else if (v) withDetails(spec, d.proof);
    return {proofId: d.proof.id, versionId: draft ? v.id : null, base: draft ? v.spec : null, spec};
  }
  function readSpecFile(text) {
    try {
      const o = JSON.parse(String(text).replace(/^\uFEFF/, ''));
      if (o.app !== 'Label Spec Builder') throw 0;
      return E.cleanSpec(o.state);
    } catch (_) { throw new Error('That is not a Label Spec Builder file.'); }
  }
  /* Why the PDF can't be made yet, or ''. `r` comes from LabelEngine.render. */
  function pdfBlock(r) {
    const bad = r.issues.filter(i => i.lv === 'bad').length;
    if (r.open.length) return 'Waiting on the customer.';
    if (bad) return `${bad} thing${bad > 1 ? 's' : ''} to fix first.`;
    return r.placeholders.length ? `The ${r.placeholders.join(', ')} on the label ${r.placeholders.length > 1 ? 'are placeholders' : 'is a placeholder'}.` : '';
  }
  /* Adds what is wrong when a font the label uses isn't loaded: a proof must not go out in another one. */
  function withFont(r, names, ready) {
    names.filter(n => !ready(n)).forEach(n => r.issues.push({lv: 'bad', text: `The ${n} font is not on the host PC. Add its file to the label_fonts folder, or choose Standard.`, step: 1, field: 'font'}));
    return r;
  }
  /* Undo and redo. Changes less than 0.6 s apart are one step. */
  function history(now = Date.now) {
    let list = [], at = -1, last = 0;
    return {
      push(s) {
        if (list[at] === s) return;
        const t = now(); list.length = at + 1;
        if (at > 0 && t - last < 600) list[at] = s;
        else { list.push(s); at++; if (list.length > 100) { list.shift(); at--; } }
        last = t;
      },
      can: d => at + d >= 0 && at + d < list.length,
      go(d) { if (!this.can(d)) return null; at += d; last = 0; return list[at]; },
    };
  }
  /* "c8102e" -> "#c8102e", or '' when it isn't a color */
  const hexOf = t => { const m = /^\s*#?([0-9a-f]{6})\s*$/i.exec(t); return m ? '#' + m[1].toLowerCase() : ''; };
  /* What to say under a template's picture, and whether to offer making one. p comes from /api/templates/<id>/picture. */
  function pictureText(p) {
    if (p.making) return {text: 'BarTender is making the picture. This can take a minute.', make: false};
    if (p.has) return {text: p.older ? 'The template was changed after this picture was made.' : '', make: false};
    return {text: p.why ? 'No picture: ' + p.why : p.can_make ? 'There is no picture of this template yet.' : '', make: p.can_make};
  }
  /* The changes the customer asked for that are not in a PDF yet, each with `done` as it is ticked on this screen.
     had: the list as it was here. A tick that isn't saved yet is kept. */
  function askList(rows, had = []) {
    return (rows || []).filter(r => !r.filed_id).map(r => {
      const h = had.find(x => x.id === r.id), mine = !!h && h.done !== !!h.done_at;
      return {...r, done: mine ? h.done : !!r.done_at};
    });
  }
  /* The ticks to save with the label: {id: done} for the ones that changed, or null. */
  function askTicks(asks) {
    const c = asks.filter(a => a.done !== !!a.done_at);
    return c.length ? Object.fromEntries(c.map(a => [a.id, a.done])) : null;
  }
  const askOpen = asks => asks.filter(a => !a.done);
  const stillOpen = n => `${n} change${n === 1 ? ' is' : 's are'} still open`;
  return {askList, askTicks, askOpen, stillOpen, hexOf, stdSize, putInlay, pickSize, pdfBody, blank, specFromProof, startFrom, readSpecFile, pdfBlock, withFont, history, pictureText};
});

/* ---------------------------------------------------------------- the screen ---------------------------------------------------------------- */
if (typeof document !== 'undefined') (function () {
  'use strict';
  const E = window.LabelEngine, L = window.BuilderLogic, esc = E.esc;
  const el = id => document.getElementById('pb-' + id), view = document.getElementById('v-proofbuilder');
  const STD_SERIAL = '26000000001', STEPS = ['', 'Label', 'Encoding', 'Review and proof'];
  /* B: the open label. saved is the label as last saved or opened (null: never), base the draft text the server has. */
  let B = null, R = null, INLAYS = [], PANTONE = [], HOST_FONTS = [], HIST = null, qrAsked = false, allInlays = false;
  const text = () => JSON.stringify(B.spec), dirty = () => !!B && (text() !== B.saved || !!L.askTicks(B.asks));
  const fonts = window.LabelFonts, render = spec => L.withFont(E.render(spec), E.fontsUsed(spec), fonts.ready), fontCss = spec => E.fontsUsed(spec).map(fonts.css).join('');
  const F = () => B.spec.fields, inlayRow = () => INLAYS.find(i => i.name === F().inlay) || {};
  const options = (list, cur) => list.map(([v, t]) => `<option value="${esc(v)}"${String(v) === String(cur) ? ' selected' : ''}>${esc(t)}</option>`).join('');

  /* ---------- open, leave, save ---------- */
  function builderSpec() { const s = E.cleanSpec(B.spec), z = E.render(s).size; return {...s, w: z.w, h: z.h}; }
  async function builderOpen({proofId = null, versionId = null, spec = null, base = null, title = '', request = null, asks = [], canAsk = false, jobId = null, pictureJob = jobId} = {}) {
    const b = {proofId, versionId, base, title, jobId, spec: spec ? E.cleanSpec(spec) : L.blank(), step: 1, touched: new Set(), visited: new Set(), busy: false, asks: L.askList(asks), canAsk};
    b.saved = JSON.stringify(b.spec);
    B = b; allInlays = false; HIST = L.history(); editor.reset(); sizeMsg(''); say(''); lock(false); sheet(false);
    showView('proofbuilder'); fillForm(); showStep(1); showRequest(request); showAsks(); el('pic').hidden = true;
    if (pictureJob) showPicture(b, pictureJob);
    window.scrollTo(0, 0);
    fonts.list().then(() => { if (B === b) fillFonts(); }).catch(() => {});
    api('/api/proofs/pantone').then(d => { PANTONE = d.colors || []; if (B === b) fillColors(); }).catch(e => toast(e.message, true));
    try { const rows = await api('/api/inlays'); if (B !== b) return; INLAYS = rows; fillInlays(); draw(); if (!el('sheet').hidden) sheetRows(); } catch (e) { toast(e.message, true); }
    api('/api/proofs?per=1').then(d => { document.getElementById('dl-pr-customers').innerHTML = (d.customers || []).map(c => `<option value="${esc(c)}">`).join(''); }).catch(() => {});
  }
  /* The email this proof was asked for in, beside the label while it is typed. */
  function showRequest(r) {
    const html = r && window.proofReqHtml ? window.proofReqHtml(r) : '';
    el('req').hidden = !html; el('req').innerHTML = html;
  }
  /* What the customer wants changed, beside the label while it is revised. Ticks are saved with the label; lines are added and
     taken off at once. canAsk: the customer has seen a version of this proof. */
  function showAsks() {
    const a = B.asks, box = el('asks'), done = a.length - L.askOpen(a).length, day = a.length && window.proofDay ? window.proofDay(a[0].added_at, localIso()) : '';
    box.hidden = !B.canAsk && !a.length;
    box.innerHTML = box.hidden ? '' : `<div class="pb-askhead"><b>What the customer asked for</b>${a.length ? `<span class="pb-hint">${day ? `Asked ${esc(day)}, ` : ''}${done} of ${a.length} done</span>` : ''}</div>
      ${a.length ? `<ul>${a.map(x => `<li><label><input type="checkbox" data-ask="${x.id}"${x.done ? ' checked' : ''}><span>${esc(x.body)}</span></label><button type="button" class="btn quiet sm" data-askdel="${x.id}" title="Take this line off the list" aria-label="Take off the list: ${esc(x.body)}">✕</button></li>`).join('')}</ul>` : ''}
      <button type="button" class="btn sm" id="pb-askadd">${a.length ? 'Add a change' : 'Add what the customer asked for'}</button>`;
  }
  el('asks').addEventListener('change', e => {
    const a = B && B.asks.find(x => String(x.id) === e.target.dataset.ask); if (!a) return;
    a.done = e.target.checked; const id = e.target.dataset.ask; showAsks(); showState();
    const box = el('asks').querySelector(`[data-ask="${id}"]`); if (box) box.focus({preventScroll: true});
  });
  el('asks').addEventListener('click', async e => {
    const btn = e.target.closest('button'), b = B; if (!btn || !b || b.busy) return;
    e.stopPropagation();
    const show = rows => { b.asks = L.askList(rows, b.asks); if (B === b) { showAsks(); showState(); } };
    if (btn.id === 'pb-askadd') { const rows = await window.proofAskAdd({id: b.proofId, title: b.title}); if (rows) show(rows); return; }
    const a = b.asks.find(x => String(x.id) === btn.dataset.askdel);
    if (!a || !await ask({title: 'Take this line off the list?', text: a.body, ok: 'Take off'}) || !(await proofWho())) return;
    try { show((await api('/api/proofs/asks/' + a.id, {method: 'DELETE'})).asks); } catch (x) { toast(x.message, true); }
  });
  /* What the job's template prints, to copy from. BarTender may still be making the picture, so look again for a while. */
  async function showPicture(b, job, tries = 0) {
    let p; try { p = await api(`/api/jobs/${job}/label-picture`); } catch (e) { return; }
    if (B !== b || !p.id) return;
    const t = L.pictureText(p);
    el('pic').hidden = !p.has && !t.text && !t.make;
    el('picin').innerHTML = (p.has ? `<img src="/api/templates/${p.id}/thumbnail?v=${Date.now()}" alt="Print preview of ${esc(p.name)}">` : '') + `<p>${esc(p.name)}${t.text ? '. ' + esc(t.text) : ''}</p>`
      + (t.make ? '<button type="button" class="btn sm">Make a picture with BarTender</button>' : '');
    if (t.make) el('picin').querySelector('button').onclick = async e => {
      e.stopPropagation(); e.target.disabled = true;
      try { await api(`/api/templates/${p.id}/picture`, {method: 'POST', body: {}}); showPicture(b, job); } catch (x) { toast(x.message, true); e.target.disabled = false; }
    };
    if (p.making && tries < 40) setTimeout(() => { if (B === b) showPicture(b, job, tries + 1); }, 4000);
  }
  /* One row of "Many from this design" open for editing. The design waits in B.row and comes back as it was.
     done gets the edited label, or null when it was cancelled. */
  function refresh() { editor.reset(); sizeMsg(''); say(''); lock(false); sheet(false); fillForm(); showStep(B.step); window.scrollTo(0, 0); }
  function builderRow({spec, title, done}) {
    if (!B || B.busy || B.row) return;
    B = {title, spec: E.cleanSpec(spec), step: 1, touched: new Set(), visited: new Set(), busy: false, row: {design: B, hist: HIST, done}};
    B.saved = text(); HIST = L.history(); refresh();
  }
  function rowBack(spec) { const {design, hist, done} = B.row; B = design; HIST = hist; refresh(); done(spec); }
  async function builderRowEnd(keep) {
    const b = B; if (!b || !b.row) return;
    if (!keep && dirty() && !await ask({title: 'Drop your changes?', text: 'This label goes back to how it was.', ok: 'Drop changes', danger: true})) return;
    if (B === b) rowBack(keep ? E.cleanSpec(b.spec) : null);
  }
  /* Called by showView before it leaves the builder. With unsaved changes it asks and returns false; leaving anyway drops them and calls go. */
  function builderLeave(go) {
    if (B && B.row) {
      const b = B;
      ask({title: 'Leave this label?', text: 'Your changes to it, and the list of items it belongs to, will be lost.', ok: 'Leave', danger: true})
        .then(yes => { if (yes && B === b) { B = b.row.design; HIST = b.row.hist; refresh(); go(); } });
      return false;
    }
    if (dirty()) {
      const b = B;
      ask({title: 'Leave without saving?', text: 'Your changes to this label will be lost.', ok: 'Leave without saving', danger: true})
        .then(yes => { if (yes && B === b) { b.saved = text(); b.asks = []; go(); } });
      return false;
    }
    if (B && B.proofId && window.proofsSelect) window.proofsSelect('p' + B.proofId);
    B = null; editor.reset(); document.body.classList.remove('pb-sheeting'); return true;
  }
  window.addEventListener('beforeunload', e => { if (dirty()) e.preventDefault(); });

  function say(t, bad = true) { const m = el('msg'); m.textContent = t; m.classList.toggle('bad', !!t && bad); }
  function lock(on) { if (B) B.busy = on; el('work').inert = on; el('head').inert = on; view.setAttribute('aria-busy', on); showState(); }
  async function save() {
    if (!F().customer.trim()) { showStep(3); goTo('customer'); say('Enter the customer to save this.'); return false; }
    if (!(await proofWho()) || !B) return false;
    const b = B, sent = text(), ticks = L.askTicks(b.asks);
    let again = false;
    lock(true); say('Saving…', false);
    try {
      const d = await api('/api/proofs/drafts', {method: 'POST', body: {proof_id: b.proofId, spec: builderSpec(), base: b.base, ...(b.jobId ? {job_id: b.jobId} : {}), ...(ticks ? {asks: ticks} : {})}});
      Object.assign(b, {proofId: d.proof_id, versionId: d.version_id, base: d.spec, saved: sent, title: b.title || 'Draft', asks: L.askList(d.asks)});
      if (B === b) { say(''); showAsks(); } return B === b;
    } catch (e) {
      if (B !== b) return false;
      say(e.message);
      again = b.proofId === null && !!(e.data && e.data.proof_id) && await joinProof(b, e.data.proof_id);
    } finally { if (B === b) lock(false); }
    return again && B === b ? save() : false;
  }
  /* The customer already has a proof for this item: offer to make this label its next version. */
  async function joinProof(b, id) {
    let d; try { d = await api('/api/proofs/' + id); } catch (e) { return false; }
    if (B !== b) return false;
    if (d.versions.some(v => v.state === 'draft')) { say('This customer already has a proof for that item, and it already has a draft. Open that proof to continue the draft.'); return false; }
    if (!await ask({title: 'Save as a new version?', text: 'This customer already has a proof for that item. This label becomes its next version.', ok: 'Save new version'}) || B !== b) return false;
    b.proofId = id; b.asks = L.askList(d.asks); b.canAsk = true; showAsks(); return true;
  }
  async function builderSave() { if (B && B.row) return builderRowEnd(true); if (await save()) toast('Draft saved'); }
  async function builderMakePdf() {
    if (!B || B.busy || L.pdfBlock(R)) return;
    if (!(await proofWho()) || !B || B.busy) return;
    if ((dirty() || !B.versionId) && !(await save())) return;
    const b = B, spec = E.cleanSpec(b.spec), r = render(spec);
    if (L.pdfBlock(r) || !(await asksDone(b))) return;
    lock(true); say('Making the PDF…', false);
    try {
      const d = await api(`/api/proofs/versions/${b.versionId}/make-pdf`, {method: 'POST',
        body: L.pdfBody(spec, r, b.base, inlayRow().drawing, fontCss(spec))});
      toast(`Proof ${d.pf_number} made`);
      if (B === b) showView('proofs');
    } catch (e) { if (B === b) { lock(false); say(e.message); } else toast(e.message, true); }
  }
  /* Asks before a PDF is made with a change still open. Another PC may have added one since the proof was opened. */
  async function asksDone(b) {
    try { b.asks = L.askList((await api(`/api/proofs/${b.proofId}/asks`)).asks, b.asks); } catch (e) { /* then the list as it is here */ }
    if (B !== b) return false;
    showAsks(); showState();
    const open = L.askOpen(b.asks);
    if (!open.length) return true;
    return await ask({title: L.stillOpen(open.length), danger: true, ok: 'Make PDF anyway',
      html: `<ul class="pb-asklist">${open.map(a => `<li>${esc(a.body)}</li>`).join('')}</ul><p>What is still open stays on the list for the next version.</p>`}) && B === b && !b.busy;
  }
  async function openFile(input) {
    const file = input.files[0]; input.value = '';
    if (!file) return;
    let spec; try { spec = L.readSpecFile(await file.text()); } catch (e) { say(e.message); return; }
    if (!B || (dirty() && !await ask({title: 'Open this file instead?', text: 'Your unsaved changes to this label will be lost.', ok: 'Open file', danger: true}))) return;
    builderOpen({spec});          // a label of its own, not a change to the proof that was open
    B.saved = null; showState(); say(`Opened ${file.name}. Save it to keep it.`, false);
  }

  /* ---------- form ---------- */
  function fillInlays() {
    const offer = INLAYS.filter(i => allInlays || i.shown !== false), more = INLAYS.length > offer.length;      // the stock list's; the rest are one pick away
    const names = INLAYS.length ? offer.map(i => i.name) : E.INLAYS.filter(i => i !== 'Custom');
    if (!names.includes('Custom')) names.push('Custom');
    if (F().inlay && !names.includes(F().inlay)) names.push(F().inlay);
    // the list is long: the ones that go with a standard label size come first
    const std = new Set(INLAYS.filter(i => i.size_key).map(i => i.name)), opts = l => options(l.map(n => [n, n]), F().inlay);
    const first = names.filter(n => std.has(n)), rest = names.filter(n => !std.has(n));
    el('inlay').innerHTML = first.length && rest.length > 1 ? `<optgroup label="Standard sizes">${opts(first)}</optgroup><optgroup label="Other inlays">${opts(rest)}</optgroup>` : opts(names);
    if (more) el('inlay').insertAdjacentHTML('beforeend', '<option value="+">Show all inlays…</option>');
  }
  /* Fonts the host PC has, and the label's own even when it hasn't. */
  function fillFonts() {
    fonts.list().catch(() => []).then(have => {
      if (!B) return;
      HOST_FONTS = have;
      const show = E.LABEL_FONTS.filter(n => have.includes(n) || n === F().font);
      el('font').innerHTML = options([['', 'Standard'], ...show.map(n => [n, have.includes(n) ? n : n + ' (not on the host PC)'])], F().font);
      el('fontbox').hidden = !show.length;
    });
  }
  const fontAsked = new Set();
  function needFont() {
    E.fontsUsed(B.spec).filter(n => !fonts.ready(n) && !fontAsked.has(n)).forEach(n => {
      fontAsked.add(n); fonts.load(n).then(ok => { if (ok && B && E.fontsUsed(B.spec).includes(n)) draw(); }).finally(() => fontAsked.delete(n));
    });
  }
  /* The ribbon colors, then the team's Pantone list, and the label's own color even when it has left the list. */
  function fillColors() {
    const f = F(), cur = f.printcolor, plain = RIBBONS(), mine = {name: cur, hex: f.printhex, ribbon: f.printribbon};
    const pantone = PANTONE.map(c => c.name === cur ? mine : c), other = cur && !plain.includes(cur) && !pantone.includes(mine);
    if (other) pantone.push(mine);
    const group = (t, list) => list.length ? `<optgroup label="${t}">${options(list, cur)}</optgroup>` : '';
    el('printcolor').innerHTML = group('Ribbon', plain.map(c => [c, c])) + group('Pantone', pantone.map(c => [c.name, c.name]))
      + '<option value="+">Add a Pantone color…</option>';
    const on = cur.startsWith('PANTONE ');
    el('pantone').hidden = !on; if (on) { el('swatch').style.background = f.printhex; el('panrib').textContent = f.printribbon ? `${f.printribbon} ribbon` : 'No ribbon picked'; }
    el('pandrop').hidden = !PANTONE.some(c => c.name === cur);
  }
  const RIBBONS = () => ['Black', ...((META && META.colored_ribbons) || []).map(c => c.color)];
  function pickColor(name) {
    const c = PANTONE.find(x => x.name === name) || {};
    Object.assign(F(), {printcolor: name, printhex: c.hex || '', printribbon: c.ribbon || ''}); fillColors(); draw();
  }
  async function pantoneForm(c) {
    const b = B, box = id => document.getElementById(id);
    const html = `<div class="pb-fld"><label class="f">Pantone number or name<input class="i" id="pan-name" maxlength="50" placeholder="186 C" autocomplete="off" value="${esc(c.name || '')}"${c.name ? ' readonly' : ''}></label>
      <label class="f">Screen color<span class="pb-hex"><input type="color" id="pan-pick" aria-label="Pick the screen color" value="${esc(c.hex || '#000000')}"><input class="i data" id="pan-hex" maxlength="7" placeholder="#C8102E" autocomplete="off" value="${esc(c.hex || '')}"></span></label>
      <div class="pb-hint">Copy the hex value from your Pantone guide or Pantone Connect.</div>
      <label class="f">Ribbon to print it with<select class="i" id="pan-ribbon">${options([['', 'Not picked yet'], ...RIBBONS().map(r => [r, r])], c.ribbon || '')}</select></label>
      <div class="pb-hint">The label prints in the ribbon's own color, so check that it is close enough.</div></div>`;
    let body;
    const asked = ask({title: c.name ? `Edit ${c.name}` : 'Add a Pantone color', html, ok: 'Save color', run: () => {
      const name = box('pan-name').value.trim(), hex = L.hexOf(box('pan-hex').value);
      if (!name) throw new Error('Type the Pantone number or name.');
      if (!hex) throw new Error('The screen color must look like #C8102E.');
      body = {name, hex, ribbon: box('pan-ribbon').value};
    }});
    box('pan-pick').oninput = () => { box('pan-hex').value = box('pan-pick').value; };
    box('pan-hex').oninput = () => { const h = L.hexOf(box('pan-hex').value); if (h) box('pan-pick').value = h; };
    if (!await asked) return;
    try {
      const d = await api('/api/proofs/pantone', {method: 'POST', body}); PANTONE = d.colors;
      if (B === b) pickColor(d.color.name);
    } catch (e) { toast(e.message, true); }
  }
  el('panedit').onclick = () => pantoneForm({name: F().printcolor, hex: F().printhex, ribbon: F().printribbon});
  el('pandrop').onclick = async () => {
    const b = B, name = F().printcolor;
    if (!await ask({title: `Remove ${name} from the list?`, text: 'Labels that already use it keep it.', ok: 'Remove'})) return;
    try { PANTONE = (await api('/api/proofs/pantone', {method: 'DELETE', body: {name}})).colors; if (B === b) fillColors(); } catch (e) { toast(e.message, true); }
  };
  function fillForm() {
    fillColors(); fillInlays(); fillFonts();
    view.querySelectorAll('[data-f]').forEach(i => { i.value = F()[i.dataset.f]; });
    view.querySelectorAll('[data-c]').forEach(i => { i.checked = B.spec.checks[i.dataset.c]; });
  }
  function setShow(p) { Object.assign(B.spec.checks, E.showChecks(p)); }
  function moved() { return Object.keys(R.off).length ? ' Items you moved by hand were put back; press Undo to keep them.' : ''; }
  /* Another inlay starts the normal way round: the orientation was picked for the one before it. */
  function sayTurned(turned) {
    if (!turned) return;
    el('orient').value = '1';
    sizeMsg(`${el('sizemsg').textContent || ''} The inlay changed, so its orientation went back to 1, normal.`.trim());
  }
  function setSize(k, v, inlay) {
    const turned = L.pickSize(B.spec, k, v, inlay);
    if (k !== 'C') { el('cw').value = ''; el('ch').value = ''; }
    sayTurned(turned);
    fillInlays();
  }
  function sizeMsg(t) { el('sizemsg').textContent = t; el('sizemsg').hidden = !t; }
  function onInput(e) {
    const i = e.target, f = i.dataset.f;
    if (!B) return;
    if (f === 'printcolor') { if (i.value === '+') { fillColors(); pantoneForm({}); } else pickColor(i.value); return; }
    if (f === 'inlay' && i.value === '+') { allInlays = true; fillInlays(); sizeMsg('Every saved inlay is in the list now. Open it again to pick one.'); return; }
    if (f) {
      if ((f === 'cw' || f === 'ch') && B.spec.size !== 'C') { sizeMsg('Switched to a custom size.' + moved()); setSize('C', R.v, F().inlay); }
      if (f !== 'inlay') F()[f] = i.value;
      if (f === 'scheme' && (E.SCHEMES[i.value] || {}).fam !== R.fam) F().filter = '';     // each kind of tag has its own filter values
      if (f === 'inlay') {
        const k = (INLAYS.find(x => x.name === i.value) || {}).size_key;
        if (k && B.spec.size !== 'C' && k !== B.spec.size && E.SIZES.some(s => s.k === k)) {
          sizeMsg(`Inlay ${i.value} fits size ${k}, so the label size changed to ${k}.${moved()}`); setSize(k, R.v, i.value);
        } else { sizeMsg(''); sayTurned(L.putInlay(F(), i.value)); }
      }
    } else if (i.dataset.c) B.spec.checks[i.dataset.c] = i.checked;
    else return;
    draw();
  }
  view.addEventListener('input', onInput);
  /* A field shows its own error only once it has been left. */
  view.addEventListener('focusout', e => { const f = e.target.dataset && e.target.dataset.f; if (B && f && !B.touched.has(f)) { B.touched.add(f); setTimeout(() => B && showIssues(), 0); } });

  function syncForm() {
    const f = F(), un = B.spec.checks, hide = (id, h) => { el(id).hidden = h; };
    el('sizes').querySelectorAll('button').forEach(b => { const on = b.dataset.k === B.spec.size; b.classList.toggle('on', on); b.setAttribute('aria-pressed', on); });
    el('vars').querySelectorAll('button').forEach(b => { const on = +b.dataset.v === R.v; b.classList.toggle('on', on); b.setAttribute('aria-pressed', on); });
    el('code').textContent = R.lcode;
    el('bcsrc').innerHTML = options(E.BC_SRC[f.bctype] || [], R.bcsrc);
    const fl = E.FILTERS[R.fam] || [];
    el('filter').innerHTML = options(fl, R.filter); hide('filterbox', R.fam === 'pfx' || fl.length < 2);
    view.querySelectorAll('[data-fam]').forEach(x => { x.hidden = !x.dataset.fam.split(' ').includes(R.fam); });
    hide('sertextbox', R.scheme !== 'SGTIN-198');
    el('seriallabel').textContent = {sscc: 'Starting serial reference', giai: 'Starting asset reference'}[R.fam] || 'Starting serial number';
    hide('bcbox', !R.show.b); hide('bcsrcbox', !(f.bctype in E.BC_SRC)); hide('bctextbox', !(f.bctype in E.BC_SRC && R.bcsrc === 'text'));
    el('desc').disabled = un.nsDesc; el('item').disabled = un.nsItem; el('upc').disabled = un.nsUpc; el('hexprefix').disabled = un.nsPfx; el('gcp').disabled = un.nsPlen;
    el('plen').disabled = un.nsPlen || R.fromPrefix; el('plen').value = R.fromPrefix ? String(R.plen) : f.plen;
    const h = R.hints;
    el('upchint').textContent = h.upc; el('bchint').textContent = h.barcode; el('athint').textContent = h.assettype; el('pfxhint').textContent = h.hexprefix;
    el('gcphint').textContent = h.gcp;
    hide('split', !h.split);
    if (h.split) el('split').innerHTML = `With a ${h.split.plen}-digit prefix: company prefix <b class="data">${esc(h.split.prefix)}</b>, item reference <b class="data">${esc(h.split.ref)}</b>`;
    const std = R.serial === STD_SERIAL;
    el('serialnote').textContent = R.fam !== 'sgtin' || R.serial === null ? '' : std ? 'The standard start.' : `Changed from the standard start of ${STD_SERIAL}. Make sure the customer asked for this.`;
    el('serialnote').classList.toggle('pb-warn', !std);
    extraList();
  }
  const XNAME = {desc: 'Text', item: 'Text', upc: 'Text', bc: 'Barcode', epc: 'EPC mark', img: 'Image'};
  function extraList() {
    const box = el('xlist'), sig = JSON.stringify(R.xtra.map(x => [x.id, x.k, x.ty]));
    el('xbox').hidden = !R.xtra.length;
    if (box.dataset.sig !== sig) {
      box.dataset.sig = sig;
      box.innerHTML = R.xtra.map(x => `<div class="pb-xrow" data-id="${x.id}"><span>${XNAME[x.k]}</span>
        ${x.k === 'bc' ? `<select class="i" data-x="ty" aria-label="Barcode type">${options(Object.entries(E.BC_NAMES), x.ty || 'c128')}</select>` : ''}
        ${x.k === 'epc' || x.k === 'img' || x.ty === 'upca' || x.ty === 'ean13' ? '' : `<input class="i" data-x="t" autocomplete="off" aria-label="${x.k === 'bc' ? 'Barcode text' : 'Text on the label'}">`}
        <button type="button" class="btn sm danger" data-x="del">Remove</button></div>`).join('');
    }
    box.querySelectorAll('[data-x=t]').forEach(i => { const x = R.xtra.find(y => y.id === i.closest('.pb-xrow').dataset.id); if (i.value !== x.t) i.value = x.t; });
  }
  el('xlist').addEventListener('input', e => {
    const id = e.target.closest('.pb-xrow').dataset.id, a = R.xtra.map(x => ({...x})), x = a.find(y => y.id === id);
    x[e.target.dataset.x] = e.target.value; F().xtra = JSON.stringify(a); draw();
  });
  el('xlist').addEventListener('click', e => { if (e.target.dataset.x === 'del') editor.remove(e.target.closest('.pb-xrow').dataset.id); });

  /* ---------- drawing ---------- */
  function needQr() {
    if (qrAsked || !E.usesQr(B.spec)) return;
    qrAsked = true;
    const s = document.createElement('script'); s.src = '/static/proofs/qr.js';
    s.onload = () => { E.setQr(window.qrcode); if (B) draw(); }; s.onerror = () => { qrAsked = false; s.remove(); };
    document.head.appendChild(s);
  }
  function draw() {
    needQr(); needFont();
    R = render(B.spec);
    syncForm();
    const {W, H, size} = R, mm = x => (x * 25.4).toFixed(1), href = inlayRow().drawing, px = 2 * 0.96;      // shown at twice its real size
    el('stage').innerHTML = `<div class="pb-sized"><div class="pb-dimw"><span>${size.w} in (${mm(size.w)} mm)</span></div>
      <svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 ${W} ${H}" width="${(W * px).toFixed(1)}" height="${(H * px).toFixed(1)}" font-family="${E.FONT}" role="group" aria-label="Label preview">${E.artInner(R, href)}</svg>
      <div class="pb-dimh"><span>${size.h} in<br>(${mm(size.h)} mm)</span></div></div>`;
    if (B.step === 3) proofPreview(href);
    el('rollbox').hidden = B.step !== 2 || !F().rewind;
    el('rollbox').innerHTML = B.step === 2 ? E.rollArt(B.spec, R, '', 'pb-rolllabel') : '';
    HIST.push(text());
    editor.drawn();
    el('undo').disabled = !HIST.can(-1); el('redo').disabled = !HIST.can(1);
    el('resetpos').hidden = !Object.keys(R.off).length;
    showIssues(); showState();
  }
  /* The same drawing and rows the PDF gets. */
  function proofPreview(href) {
    const art = E.proofArt(R, href), more = E.productionDetails(B.spec, R);
    el('proof').innerHTML = `<div class="pb-pbar">RFID Tag: ${esc(F().inlay.replace(/^([A-Za-z]+)-(\d+)(-\w+)?$/, '$1 $2') || '-')}</div><div class="pb-part">${art}</div>
      <div class="pb-pline">${E.placementLine(B.spec)}</div>${F().rewind ? `<div class="pb-part">${E.rollArt(B.spec, R, '', 'pb-prooflabel')}</div>` : ''}
      <dl>${[...E.pdfRows(B.spec, R), ...(more ? more.rows : [])].map(([k, v]) => `<dt>${esc(k)}</dt><dd>${esc(v)}</dd>`).join('')}</dl>${more && more.notes ? `<div class="pb-note"><b>Notes</b><p>${esc(more.notes)}</p></div>` : ''}`;
  }
  function showState() {
    if (!B) return;
    const block = R ? L.pdfBlock(R) : '', d = dirty();
    view.classList.toggle('pb-row-on', !!B.row);
    el('title').textContent = B.title || 'New proof';
    el('state').textContent = d && !B.row ? 'Unsaved changes' : B.versionId ? 'Saved' : B.row ? 'Changes here are for this item only' : '';
    el('save').disabled = B.busy; el('pdf').disabled = B.busy || !!block; el('pdfwhy').textContent = block || (L.askOpen(B.asks).length ? L.stillOpen(L.askOpen(B.asks).length) + '.' : '');
  }
  function errLine(i) {
    const id = i.id + '-err'; let m = document.getElementById(id);
    if (!m) {
      m = document.createElement('div'); m.className = 'pb-err'; m.id = id; (i.closest('label') || i).insertAdjacentElement('afterend', m);
      i.setAttribute('aria-describedby', ((i.getAttribute('aria-describedby') || '') + ' ' + id).trim());
    }
    return m;
  }
  function showIssues() {
    const bad = R.issues.filter(i => i.lv === 'bad'), all = B.step === 3 || B.visited.has(3), by = {};
    el('status').className = 'pb-status ' + (bad.length ? 'bad' : R.open.length ? 'wait' : 'ok');
    el('status').textContent = bad.length ? `${bad.length} thing${bad.length > 1 ? 's' : ''} to fix` : R.open.length ? `Waiting on ${R.open.length} answer${R.open.length > 1 ? 's' : ''} from the customer` : 'Ready to make the PDF';
    el('openq').hidden = !R.open.length;
    el('openq').innerHTML = `<b>Still needed from the customer</b><ul>${R.open.map(x => `<li>${esc(x)}</li>`).join('')}</ul>`;
    el('checks').innerHTML = R.issues.map((i, n) => i.lv !== 'ok' && i.field ? `<button type="button" class="pb-iss ${i.lv}" data-issue="${n}">${esc(i.text)}</button>` : `<span class="pb-iss ${i.lv}">${esc(i.text)}</span>`).join('');
    const un = B.spec.checks, wait = {1: un.nsDesc || un.nsItem || un.nsUpc, 2: un.nsPlen || un.nsPfx};
    el('steps').querySelectorAll('button').forEach(b => {
      const n = +b.dataset.step, nb = bad.filter(i => i.step === n).length, seen = B.visited.has(n) || all;
      b.querySelector('small').textContent = nb && seen ? `${nb} to fix` : wait[n] ? 'Waiting' : '';
      b.classList.toggle('fix', !!nb && seen);
    });
    bad.forEach(i => { if (i.field && !by[i.field]) by[i.field] = i.text; });
    view.querySelectorAll('[data-f]').forEach(i => {
      const t = (all || B.touched.has(i.dataset.f)) && by[i.dataset.f];
      if (t) { i.classList.add('bad'); i.setAttribute('aria-invalid', 'true'); errLine(i).textContent = t; }
      else if (i.hasAttribute('aria-invalid')) { i.classList.remove('bad'); i.removeAttribute('aria-invalid'); errLine(i).textContent = ''; }
    });
  }

  /* ---------- steps ---------- */
  function showStep(n) {
    if (B.step !== n) B.visited.add(B.step);
    B.step = n; editor.disarm();
    view.querySelectorAll('.pb-step').forEach(s => { s.hidden = +s.dataset.step !== n; });
    el('design').hidden = n === 3; el('proofbox').hidden = n !== 3; el('design').classList.toggle('pb-look', n === 2);
    el('back').hidden = n === 1; el('next').hidden = n === 3; el('next').textContent = n < 3 ? `Next: ${STEPS[n + 1].toLowerCase()}` : '';
    el('steps').querySelectorAll('button').forEach(b => { const on = +b.dataset.step === n; b.classList.toggle('on', on); if (on) b.setAttribute('aria-current', 'step'); else b.removeAttribute('aria-current'); });
    draw();
  }
  function goTo(field) {
    const i = view.querySelector(`[data-f="${field}"]`); if (!i) return;
    const d = i.closest('details'); if (d) d.open = true;
    i.focus(); i.scrollIntoView({block: 'center'});
  }
  /* The spec sheet: every standard layout with its inlay's antenna, drawn by the same engine. */
  function sheet(on) {
    document.body.classList.toggle('pb-sheeting', on);
    el('sheet').hidden = !on; el('work').hidden = on; el('sheetbtn').textContent = on ? 'Back to the label' : 'Spec sheet';
    if (on) sheetRows();
  }
  function sheetRows() {
    const drawing = s => (INLAYS.find(i => i.name === s.inlay) || {}).drawing;
    el('sheetrows').innerHTML = E.SIZES.filter(s => !s.custom).map(s => `<section class="pb-srow"><div class="pb-sside"><b>${s.k}</b><span>${s.w} x ${s.h} in</span><span>Inlay ${esc(s.inlay)}</span></div>
      ${[1, 2, 3].map(v => {
        const spec = E.newSpec(s.k); Object.assign(spec.fields, {desc: 'Item Description', item: 'Item Number', upc: '012345678905'}); Object.assign(spec.checks, E.showChecks(E.PRESETS(s.k, v)));
        const r = E.render(spec);
        return `<button type="button" class="pb-scell" data-use="${s.k}${v}"><span><b>${s.k}${v}</b> ${esc(E.layoutName(s.k, v, r.show))}</span>
          <svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 ${r.W} ${r.H}" style="max-width:${(r.W * 0.96).toFixed(1)}px" font-family="${E.FONT}" aria-hidden="true">${drawing(s) ? E.artInner(r, drawing(s)) : r.inner}</svg></button>`;
      }).join('')}</section>`).join('');
  }

  view.addEventListener('click', e => {
    const b = e.target.closest('button'); if (!b || !B) return;
    const d = b.dataset;
    if (d.step) showStep(+d.step);
    else if (b.id === 'pb-next') showStep(B.step + 1);
    else if (b.id === 'pb-back') showStep(B.step - 1);
    else if (d.k) { sizeMsg(''); setSize(d.k, R.v); draw(); }
    else if (d.v) { F().offs = ''; setShow(E.PRESETS(B.spec.size, +d.v)); draw(); }
    else if (d.use) { sizeMsg(''); setSize(d.use[0], +d.use[1]); sheet(false); showStep(1); }
    else if (d.issue) { const i = R.issues[+d.issue]; showStep(i.step); goTo(i.field); }
    else if (b.id === 'pb-sheetbtn') sheet(el('sheet').hidden);
    else if (b.id === 'pb-resetpos') { F().offs = ''; draw(); }
    else if (b.id === 'pb-undo') undo(-1);
    else if (b.id === 'pb-redo') undo(1);
  });
  function undo(d) { const s = HIST.go(d); if (s === null) return; B.spec = JSON.parse(s); editor.disarm(); fillForm(); draw(); }
  document.addEventListener('keydown', e => {
    if (!B || B.busy || !view.classList.contains('on') || !(e.ctrlKey || e.metaKey) || e.altKey || document.querySelector('.ov.on')) return;
    const k = e.key.toLowerCase();
    if (k === 's') { e.preventDefault(); if (!e.repeat) builderSave(); return; }
    if (B.step !== 1 || !el('sheet').hidden || e.target.closest('input,textarea,select')) return;
    if (k === 'z') { e.preventDefault(); undo(e.shiftKey ? 1 : -1); } else if (k === 'y') { e.preventDefault(); undo(1); }
  });

  el('sizes').innerHTML = E.SIZES.filter(s => !s.custom).map(s => `<button type="button" data-k="${s.k}"><b>${s.k}</b> ${s.w} x ${s.h}</button>`).join('');
  el('vars').innerHTML = [1, 2, 3].map(n => `<button type="button" data-v="${n}">${E.VARS[n][0]}</button>`).join('');
  el('scheme').innerHTML = options(Object.entries(E.SCHEMES).map(([k, s]) => [k, s.label]));
  el('bctype').innerHTML = options(Object.entries(E.BC_NAMES));
  el('plen').innerHTML = options([['', 'Choose…'], ...[6, 7, 8, 9, 10, 11, 12].map(n => [n, `${n} digits`])]);
  el('rewind').innerHTML = '<option value="">Choose…</option>' + [['out', 'Print on the outside of the roll'], ['in', 'Print on the inside of the roll']]
    .map(([w, t]) => `<optgroup label="${t}">${options(E.REWIND.filter(x => x.startsWith(`Wound ${w},`)).map(x => [x, x]))}</optgroup>`).join('');
  el('locking').innerHTML = options([['', 'Choose…'], ...E.LOCKING.map(x => [x, x])]);
  const editor = window.LabelEditor({stage: el('stage'), toolbar: el('toolbar'), hint: el('armhint'), file: el('imgfile'), live: el('live'),
    spec: () => B && B.spec, result: () => R, draw, fill: fillForm, active: () => !!B && B.step === 1 && !B.busy, fonts: () => [...HOST_FONTS, ...E.TEXT_FONTS]});

  /* The open label for "Many from this design" (many.js). key is the same for as long as this label stays open. */
  const builderDesign = () => B && !B.busy && !B.row && {key: B, spec: E.cleanSpec(B.spec), inlays: INLAYS};

  Object.assign(window, {builderDesign, builderRow, builderRowEnd, builderOpen, builderLeave, builderSpec, builderSave, builderMakePdf, builderOpenFile: openFile, builderDirty: dirty});
})();
