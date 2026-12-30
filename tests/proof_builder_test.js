// Tests for the proof builder's logic that doesn't touch the page (static/proofs/builder.js).
const test = require('node:test');
const assert = require('node:assert');
const E = require('../static/proofs/label-engine.js');
const B = require('../static/proofs/builder.js');

E.setMeasurer((t, fs) => t.length * fs * 0.55);
const full = () => { const s = E.newSpec('L'); Object.assign(s.fields, {customer: 'Central', desc: 'FINCH', item: '134-A', upc: '719195001340', gcp: '0719195', locking: 'Permalock'}); return s; };

test('a new label is filled from a proof that has none', () => {
  const s = B.specFromProof({customer: 'Central', kind: 'upc', item: '719195001340', description: 'FINCH', client_item_code: '134-A', width: 1.764, height: 0.718, inlay: 'EOS-241-M830'});
  assert.strictEqual(s.size, 'L');
  assert.deepStrictEqual([s.fields.customer, s.fields.upc, s.fields.item, s.fields.desc, s.fields.clientcode, s.fields.inlay],
    ['Central', '719195001340', '', 'FINCH', '134-A', 'EOS-241-M830']);
});
test("a label started from a job has the job's EPC filter value, else the usual 1", () => {
  const of = epc_filter => E.render(B.specFromProof({kind: 'upc', item: '719195001340', epc_filter})).filter;
  assert.deepStrictEqual([of(2), of(0), of(null), of(undefined)], [2, 0, 1, 1]);
});
test('an old registry inlay name finds its full name, and an unknown one is kept', () => {
  assert.strictEqual(B.specFromProof({kind: 'item', item: 'x', inlay: 'EOS-430'}).fields.inlay, 'EOS-430');
  assert.strictEqual(B.specFromProof({kind: 'item', item: 'x', inlay: 'EOS-241'}).fields.inlay, 'EOS-241-M830');
  assert.strictEqual(B.specFromProof({kind: 'item', item: 'x', inlay: 'Odd one'}).fields.inlay, 'Odd one');
});
test('a size that is not a standard one becomes a custom size', () => {
  const s = B.specFromProof({customer: 'A', kind: 'item', item: 'Hang tag', width: 4, height: 2});
  assert.deepStrictEqual([s.size, s.fields.cw, s.fields.ch, s.fields.item, s.fields.upc], ['C', '4', '2', 'Hang tag', '']);
});
test('revise starts from the newest version that has a label', () => {
  const p = {customer: 'Central', kind: 'item', item: 'x', description: 'FINCH'}, text = JSON.stringify(full());
  const from = versions => B.startFrom({proof: {id: 7, ...p}, versions});
  const draft = from([{id: 3, n: 2, state: 'draft', spec: text}, {id: 1, n: 1, state: 'approved', spec: null}]);
  assert.deepStrictEqual([draft.proofId, draft.versionId, draft.base], [7, 3, text]);
  const revise = from([{id: 3, n: 2, state: 'awaiting', spec: null}, {id: 1, n: 1, state: 'superseded', spec: text}]);
  assert.deepStrictEqual([revise.versionId, revise.base, revise.spec.fields.desc], [null, null, 'FINCH']);
  assert.strictEqual(from([{id: 1, n: 1, state: 'approved', spec: null}]).spec.fields.customer, 'Central');
});
test('a spec file saved by the prototype opens with the new fields filled in', () => {
  const s = B.readSpecFile('\uFEFF' + JSON.stringify({app: 'Label Spec Builder', format: 1, state: {v: 1, size: 'S', fields: {customer: 'Acme', desc: 'Tag', serial: '26000000000'}, checks: {sd: true}}}));
  assert.deepStrictEqual([s.size, s.fields.customer, s.fields.serial, s.fields.dmnumber, s.fields.printcolor, s.fields.locking], ['S', 'Acme', '26000000000', 'N/A', 'Black', '']);
});
test('any other file is refused', () => {
  for (const t of ['', 'x', '[]', 'null', '{}', '{"app":"Other","state":{"fields":{}}}', '{"app":"Label Spec Builder","state":{}}', '{"app":"Label Spec Builder"}'])
    assert.throws(() => B.readSpecFile(t), {message: 'That is not a Label Spec Builder file.'});
});
test('what stops the PDF', () => {
  const why = (f = {}, c = {}) => { const s = full(); Object.assign(s.fields, f); Object.assign(s.checks, c); return B.pdfBlock(E.render(s)); };
  assert.strictEqual(why(), '');
  assert.strictEqual(why({locking: ''}), '1 thing to fix first.');
  assert.strictEqual(why({}, {nsPlen: true}), 'Waiting on the customer.');
  assert.match(why({xtra: '[{"id":"x1","k":"desc","t":""}]'}), /placeholder/);
});
test('undo and redo', () => {
  let t = 0;
  const h = B.history(() => t);
  h.push('a'); t += 1000; h.push('b'); t += 1000; h.push('c');
  assert.deepStrictEqual([h.go(-1), h.go(-1), h.go(-1), h.go(1)], ['b', 'a', null, 'b']);
  t += 1000; h.push('d');
  assert.deepStrictEqual([h.can(1), h.go(-1)], [false, 'b']);
});
test('typing quickly is one undo step, and the first state is never lost', () => {
  let t = 0;
  const h = B.history(() => t);
  h.push('a'); t += 100; h.push('ab'); t += 100; h.push('abc');
  assert.strictEqual(h.go(-1), 'a');
  assert.strictEqual(h.go(-1), null);
});
test('revise keeps what was corrected with Edit details', () => {
  const old = JSON.stringify(full());
  const from = p => B.startFrom({proof: {id: 7, customer: 'Central', kind: 'upc', item: '719195001340', description: 'FINCH', client_item_code: null, width: 1.764, height: 0.718, inlay: 'EOS-241-M830', ...p},
    versions: [{id: 1, n: 1, state: 'approved', spec: old}]}).spec;
  assert.deepStrictEqual(from({}), E.cleanSpec(JSON.parse(old)));
  const s = from({customer: 'Central Pet', description: 'FINCH CLUB', client_item_code: 'NEW', item: '036000291452', width: 1.85, height: 0.91, inlay: 'EOS-261-M830'});
  assert.deepStrictEqual([s.fields.customer, s.fields.desc, s.fields.clientcode, s.fields.upc, s.size, s.fields.inlay], ['Central Pet', 'FINCH CLUB', 'NEW', '036000291452', 'Y', 'EOS-261-M830']);
  const plain = from({kind: 'item', item: 'Tray tag', width: 4, height: 2});
  assert.deepStrictEqual([plain.fields.item, plain.fields.upc, plain.size, plain.fields.cw, plain.fields.ch], ['Tray tag', '', 'C', '4', '2']);
});
test('revise keeps a flipped inlay, unless Edit details changed which inlay it is', () => {
  const s = full(); s.fields.orient = '2';
  const from = inlay => B.startFrom({proof: {id: 7, customer: 'Central', kind: 'upc', item: '719195001340', width: 1.764, height: 0.718, inlay}, versions: [{id: 1, n: 1, state: 'approved', spec: JSON.stringify(s)}]}).spec.fields.orient;
  assert.deepStrictEqual([from('EOS-241-M830'), from('EOS-241'), from('EOS-261-M830')], ['2', '2', '1']);
});
test('a draft whose size was corrected with Edit details opens at that size', () => {
  const s = {...full(), w: 3, h: 1};
  const d = B.startFrom({proof: {id: 7}, versions: [{id: 3, n: 1, state: 'draft', spec: JSON.stringify(s)}]});
  assert.deepStrictEqual([d.spec.size, d.spec.fields.customer], ['W', 'Central']);
});

/* The screen itself, on a stand-in page: only what the person's actions send to the server. */
function screen(answers = {}) {
  const vm = require('node:vm'), fs = require('node:fs'), path = require('node:path');
  const node = () => ({value: '', dataset: {}, style: {}, on: {}, classList: {toggle() {}, add() {}, remove() {}, contains: () => false}, setAttribute() {}, getAttribute: () => null, removeAttribute() {},
    hasAttribute: () => false, addEventListener(t, f) { this.on[t] = f; }, querySelectorAll: () => [], querySelector: () => null, closest: () => null, focus() {}, scrollIntoView() {}, appendChild() {}, insertAdjacentElement() {}, insertAdjacentHTML(_, h) { this.innerHTML += h; }});
  const nodes = {}, w = {calls: [], confirms: [], names: 0, LabelEngine: E, LabelFonts: {list: async () => [], load: async () => false, ready: n => !n, css: () => ''}, LabelEditor: () => ({reset() {}, drawn() {}, disarm() {}, remove() {}}), META: {}, setTimeout, console,
    addEventListener() {}, scrollTo() {}, toast() {}, showView() {}, openProof() {}, proofWho: async () => { w.names++; return true; }, ask: async q => { w.confirms.push(q.title); return answers.confirm !== false; },
    api: async (url, o) => {
      if (url === '/api/inlays') return [{name: 'EOS-241-M830', size_key: 'L', drawing: 'data:image/png;base64,AAAA'}, {name: 'EOS-261-M830', size_key: 'Y'}, {name: 'BT359', shown: false}];
      if (o) w.calls.push([url, o.body]);
      const a = answers[url]; if (typeof a === 'function') return a(o && o.body);
      return a || {proof_id: 1, version_id: 2, spec: 'saved', pf_number: 'PF-1'};
    },
    document: {addEventListener() {}, getElementById: id => nodes[id] || (nodes[id] = node()), createElement: node, body: node(), head: node()}};
  w.window = w.self = w; vm.createContext(w);
  vm.runInContext(fs.readFileSync(path.join(__dirname, '..', 'static', 'proofs', 'builder.js'), 'utf8'), w);
  w.type = (f, value) => nodes['v-proofbuilder'].on.input({target: {value, dataset: {f}}});
  w.node = id => w.document.getElementById('pb-' + id);
  return w;
}
const plain = x => JSON.parse(JSON.stringify(x));

test('an opened spec file is a new label, whatever proof was open', async () => {
  const w = screen(), spec = full(); spec.fields.customer = 'Beta';
  await w.builderOpen({proofId: 7, versionId: 3, base: 'alpha', spec: full(), title: 'Alpha 719195001340'});
  await w.builderOpenFile({files: [{name: 'beta.json', text: async () => JSON.stringify({app: 'Label Spec Builder', state: spec})}], value: ''});
  assert.strictEqual(w.node('title').textContent, 'New proof');
  assert.strictEqual(w.builderDirty(), true);
  await w.builderSave();
  assert.deepStrictEqual([w.calls[0][1].proof_id, w.calls[0][1].base, w.calls[0][1].spec.fields.customer], [null, null, 'Beta']);
});
test('a custom size keeps its inlay, and an inlay can be picked for it', async () => {
  const w = screen();
  await w.builderOpen({spec: full()});
  w.type('cw', '2'); w.type('ch', '1');
  assert.deepStrictEqual([w.builderSpec().size, w.builderSpec().fields.inlay], ['C', 'EOS-241-M830']);
  w.type('inlay', 'EOS-261-M830');
  assert.deepStrictEqual([w.builderSpec().size, w.builderSpec().fields.cw, w.builderSpec().fields.inlay], ['C', '2', 'EOS-261-M830']);
});
test('sizes S and W start with their M730 inlay', () => {
  assert.deepStrictEqual(['S', 'W'].map(k => E.newSpec(k).fields.inlay), ['EOS-430-M730', 'EOS-450-M730']);
});
test('the inlay list offers the stock list, and the rest on request', async () => {
  const w = screen(), list = () => w.node('inlay').innerHTML;
  await w.builderOpen({spec: full()});
  assert.ok(!list().includes('BT359') && list().includes('EOS-261-M830') && list().includes('Show all inlays'));
  w.type('inlay', '+');
  assert.ok(list().includes('BT359') && !list().includes('Show all inlays'));
  assert.strictEqual(w.builderSpec().fields.inlay, 'EOS-241-M830');
  const used = full(); used.fields.inlay = 'BT359';
  await w.builderOpen({spec: used});                 // a label that uses one keeps it, picked
  assert.ok(list().includes('<option value="BT359" selected>') && list().includes('Show all inlays'));
});
test('a new label for an item that has a proof can become its next version', async () => {
  const taken = b => { if (b.proof_id === null) throw Object.assign(new Error('taken'), {status: 409, data: {proof_id: 9}}); return {proof_id: 9, version_id: 4, spec: 'saved'}; };
  const yes = screen({'/api/proofs/drafts': taken, '/api/proofs/9': {proof: {id: 9}, versions: [{state: 'approved'}]}});
  await yes.builderOpen({spec: full()}); await yes.builderSave();
  assert.deepStrictEqual(plain(yes.calls.map(c => c[1].proof_id)), [null, 9]);
  const no = screen({confirm: false, '/api/proofs/drafts': taken, '/api/proofs/9': {proof: {id: 9}, versions: [{state: 'approved'}]}});
  await no.builderOpen({spec: full()}); await no.builderSave();
  assert.deepStrictEqual([no.calls.length, no.node('msg').textContent], [1, 'taken']);
  const draft = screen({'/api/proofs/drafts': taken, '/api/proofs/9': {proof: {id: 9}, versions: [{state: 'draft'}]}});
  await draft.builderOpen({spec: full()}); await draft.builderSave();
  assert.deepStrictEqual([draft.calls.length, draft.confirms.length], [1, 0]);
  assert.match(draft.node('msg').textContent, /already has a draft/);
});
test('leaving with unsaved changes asks first, and only leaves on yes', async () => {
  for (const [confirm, left] of [[false, 0], [true, 1]]) {
    const w = screen({confirm}); let gone = 0;
    await w.builderOpen({spec: full()});
    w.type('customer', 'Changed');
    assert.strictEqual(w.builderLeave(() => { gone += w.builderLeave() ? 1 : 0; }), false);
    await new Promise(r => setTimeout(r));
    assert.deepStrictEqual([gone, w.confirms, w.builderDirty()], [left, ['Leave without saving?'], !left]);
  }
});
test('another inlay goes back to the normal orientation and says so', async () => {
  const flipped = () => { const s = full(); s.fields.orient = '2'; return s; };
  const w = screen();
  await w.builderOpen({spec: flipped()});
  w.type('desc', 'Other');
  assert.strictEqual(w.builderSpec().fields.orient, '2');
  w.type('inlay', 'EOS-261-M830');                                             // also changes the size
  assert.strictEqual(w.builderSpec().fields.orient, '1');
  assert.match(w.node('sizemsg').textContent, /orientation went back to 1/);
  const c = screen(), s = flipped(); s.size = 'C'; s.fields.cw = '2'; s.fields.ch = '1';
  await c.builderOpen({spec: s});
  c.type('cw', '3');                                                           // same inlay
  assert.strictEqual(c.builderSpec().fields.orient, '2');
  c.type('inlay', 'EOS-261-M830');
  assert.strictEqual(c.builderSpec().fields.orient, '1');
  assert.match(c.node('sizemsg').textContent, /orientation went back to 1/);
});
test('the proof preview drops "may vary" for a flipped inlay', async () => {
  const w = screen(), s = full(); s.fields.orient = '2';
  await w.builderOpen({spec: s});
  w.document.getElementById('v-proofbuilder').on.click({target: {closest: () => ({id: '', dataset: {step: '3'}})}});
  assert.match(w.node('proof').innerHTML, /2 \(flipped\)/);
  assert.doesNotMatch(w.node('proof').innerHTML, /MAY VARY/);
});
test('Make PDF asks who is doing it, even when the draft is already saved', async () => {
  const w = screen();
  await w.builderOpen({proofId: 7, versionId: 3, base: 'x', spec: full()});
  await w.builderMakePdf();
  assert.deepStrictEqual([w.names, w.calls[0][0]], [1, '/api/proofs/versions/3/make-pdf']);
});
test('the spec sheet shows the antenna of each size that has a drawing', async () => {
  const w = screen();
  await w.builderOpen();
  w.document.getElementById('v-proofbuilder').on.click({target: {closest: () => ({id: 'pb-sheetbtn', dataset: {}})}});
  const rows = w.node('sheetrows').innerHTML.split('<section').slice(1);
  assert.deepStrictEqual(rows.map(r => r.split('class="antenna"').length - 1), [3, 0, 0, 0, 0]);
});
test("a label started from a job keeps the job's first serial", () => {
  assert.strictEqual(B.specFromProof({kind: 'upc', item: '036000291452', serial: '26000005001'}).fields.serial, '26000005001');
  assert.strictEqual(B.specFromProof({kind: 'upc', item: '036000291452', serial: null}).fields.serial, '26000000001');
});
test('a font whose file is not on the host PC stops the PDF', () => {
  const s = full(); s.fields.font = 'Bogle';
  const missing = B.withFont(E.render(s), E.fontsUsed(s), () => false);
  assert.match(missing.issues.find(i => i.field === 'font').text, /Bogle/);
  assert.notStrictEqual(B.pdfBlock(missing), '');
  assert.strictEqual(B.pdfBlock(B.withFont(E.render(s), E.fontsUsed(s), () => true)), B.pdfBlock(E.render(full())));
  assert.strictEqual(B.withFont(E.render(full()), E.fontsUsed(full()), () => false).issues.some(i => i.field === 'font'), false);
  const one = full(); one.fields.sty = '{"desc":{"f":"Bogle Black"}}';            // only one item uses it
  assert.match(B.withFont(E.render(one), E.fontsUsed(one), () => false).issues.find(i => i.field === 'font').text, /Bogle Black/);
});
test('Make PDF sends the passwords, print settings and notes', async () => {
  const w = screen(), s = full(); s.fields.speed = '4 ips';
  await w.builderOpen({proofId: 7, versionId: 3, base: 'x', spec: s});
  await w.builderMakePdf();
  const two = plain(w.calls[0][1].page2);
  assert.deepStrictEqual([two.notes, two.rows[0]], ['', ['Printer Speed', '4 ips']]);
});

test("what is said under a template's picture", () => {
  const p = {has: false, older: false, making: false, why: null, can_make: true};
  assert.deepStrictEqual(B.pictureText(p), {text: 'There is no picture of this template yet.', make: true});
  assert.deepStrictEqual(B.pictureText({...p, can_make: false}), {text: '', make: false});
  assert.strictEqual(B.pictureText({...p, why: 'The picture is blank.'}).text, 'No picture: The picture is blank.');
  assert.strictEqual(B.pictureText({...p, making: true}).make, false);
  assert.deepStrictEqual(B.pictureText({...p, has: true}), {text: '', make: false});
  assert.match(B.pictureText({...p, has: true, older: true}).text, /changed after/);
});

test('a new label starts in Bogle, a saved one keeps its own font', () => {
  assert.strictEqual(B.blank().fields.font, 'Bogle');
  assert.strictEqual(B.specFromProof({kind: 'item', item: 'x'}).fields.font, 'Bogle');
  assert.strictEqual(E.cleanSpec(full()).fields.font, '');
});

const ASKS = [{id: 1, body: 'Logo bigger', done_at: null, added_at: '2026-12-29 09:00:00'}, {id: 2, body: 'UPC ends in 4', done_at: '2026-12-29 10:00:00', added_at: '2026-12-29 09:00:00'}];
const tickAsk = (w, id, checked) => w.node('asks').on.change({target: {checked, dataset: {ask: String(id)}}});
test('the list from the server keeps ticks that are not saved yet', () => {
  const had = B.askList(ASKS); had[0].done = true;
  const now = B.askList([...ASKS, {id: 3, body: 'New', done_at: null}, {id: 4, body: 'Old', done_at: 'x', filed_id: 9}], had);
  assert.deepStrictEqual(now.map(a => [a.id, a.done]), [[1, true], [2, true], [3, false]]);
  assert.deepStrictEqual(B.askTicks(now), {1: true});
  assert.strictEqual(B.askTicks(B.askList(ASKS)), null);
});
test('what the customer asked for is beside the builder, and a tick is saved with the label', async () => {
  const w = screen({'/api/proofs/drafts': () => ({proof_id: 7, version_id: 3, spec: 'y', asks: [{...ASKS[0], done_at: 'now'}, ASKS[1]]})});
  await w.builderOpen({proofId: 7, versionId: 3, base: 'x', spec: full(), asks: ASKS, canAsk: true});
  assert.match(w.node('asks').innerHTML, /1 of 2 done[\s\S]*Logo bigger/);
  assert.strictEqual(w.builderDirty(), false);
  tickAsk(w, 1, true);
  assert.strictEqual(w.builderDirty(), true);
  await w.builderSave();
  assert.deepStrictEqual(plain(w.calls[0][1].asks), {1: true});
  assert.strictEqual(w.builderDirty(), false);
  assert.match(w.node('asks').innerHTML, /2 of 2 done/);
});
test('Make PDF asks when a change is still open, and can go on', async () => {
  for (const confirm of [false, true]) {
    const w = screen({confirm, '/api/proofs/7/asks': {asks: ASKS}});
    await w.builderOpen({proofId: 7, versionId: 3, base: 'x', spec: full(), canAsk: true});        // the line was added on another PC since
    await w.builderMakePdf();
    assert.deepStrictEqual(w.confirms, ['1 change is still open']);
    assert.deepStrictEqual(w.calls.map(c => c[0]), confirm ? ['/api/proofs/versions/3/make-pdf'] : []);
    if (confirm) assert.ok(!JSON.stringify(w.calls[0][1]).includes('Logo bigger'));                // never on the proof
  }
});
test('Make PDF asks nothing when every change is done', async () => {
  const w = screen({'/api/proofs/7/asks': {asks: [ASKS[1]]}});
  await w.builderOpen({proofId: 7, versionId: 3, base: 'x', spec: full(), asks: [ASKS[1]], canAsk: true});
  await w.builderMakePdf();
  assert.deepStrictEqual([w.confirms, w.calls.length], [[], 1]);
});
test('a proof no customer has seen has no list', async () => {
  const w = screen();
  await w.builderOpen({spec: full()});
  assert.deepStrictEqual([w.node('asks').hidden, w.node('asks').innerHTML], [true, '']);
});
