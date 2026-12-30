// Tests for "Many proofs from one design": the row checks that don't touch the page (static/proofs/many.js).
const test = require('node:test');
const assert = require('node:assert');
const E = require('../static/proofs/label-engine.js');
const M = require('../static/proofs/many.js');

E.setMeasurer((t, fs) => t.length * fs * 0.55);
const UPC = ['719195001340', '719195001357', '719195001364'], INLAYS = [{name: 'EOS-241-M830', size_key: 'L'}, {name: 'EOS-430', size_key: 'S'}, {name: 'AD SONIC M830'}];
const design = (f = {}, c = {}) => { const s = E.newSpec('L'); Object.assign(s.fields, {customer: 'Central', desc: 'FINCH', item: '134-A', upc: UPC[0], gcp: '0719195', locking: 'Permalock', ...f}); Object.assign(s.checks, c); return s; };
const check = (rows, d = design(), ctx = {}) => M.check(d, rows, {inlays: INLAYS, ...ctx});
const one = (row, d, ctx) => check([row], d, ctx).rows[0];
const errs = w => w.errors.map(e => e.k + ': ' + e.msg).join(' | ');
const row = (n, o = {}) => ({item: 'IT-' + n, upc: UPC[n], ...o});

test('each row is the design with its own item number, UPC and size', () => {
  const {rows, shared} = check([row(1), null, row(2, {size: '2.91 x 0.47', desc: 'WREN', clientcode: 'C2'})]);
  assert.deepStrictEqual([shared, errs(rows[0]), rows[1], errs(rows[2])], [[], '', null, '']);
  const f = rows[0].spec.fields;
  assert.deepStrictEqual([f.item, f.upc, f.desc, f.locking, rows[0].spec.size], ['IT-1', UPC[1], 'FINCH', 'Permalock', 'L']);
  const g = rows[2].spec.fields;
  assert.deepStrictEqual([rows[2].spec.size, g.inlay, g.epcmark, g.desc, g.clientcode], ['S', 'EOS-430-M730', 'reg', 'WREN', 'C2']);
});
test('a row gives the same label as typing it in the builder', () => {
  const typed = design({item: 'IT-1', upc: UPC[1], desc: 'WREN'});
  const w = one(row(1, {desc: 'WREN'}));
  assert.strictEqual(w.r.inner, E.render(typed).inner);
  assert.deepStrictEqual(E.pdfRows(w.spec, w.r), E.pdfRows(typed, E.render(typed)));
});
test("the design's item number and UPC never carry over to a row that has none", () => {
  const w = one({desc: 'WREN'});
  assert.deepStrictEqual([w.spec.fields.item, w.spec.fields.upc], ['', '']);
  assert.match(errs(w), /upc: UPC is needed/); assert.match(errs(w), /item: Item number is needed/);
});
test('wrong UPCs are listed', () => {
  assert.match(errs(one(row(1, {upc: '719195001358'}))), /check digit should be 7/);
  assert.match(errs(one(row(1, {upc: '012345678905'}))), /prefix does not match/);
  assert.match(errs(one(row(1, {upc: '7.19195E+11'}))), /Excel shortened/);
  assert.match(errs(one(row(1, {upc: 'n/a'}))), /digits only/);
});
test('a UPC that lost its leading zero in Excel is not taken for one without a check digit', () => {
  const w = one(row(1, {upc: '12345678905'}), design({gcp: '', plen: '7'}));
  assert.match(errs(w), /11 digits.*dropped a 0 in front: 012345678905/);
  assert.strictEqual(w.spec.fields.upc, '');
});
test('the same item twice, and an item that has a proof', () => {
  const {rows} = check([row(1), row(2, {upc: '0' + UPC[1]}), row(2)], design(), {taken: {[UPC[2]]: {id: 5, pf_number: 'PF-00005', state: 'Approved'}}});
  assert.strictEqual(errs(rows[0]), ''); assert.match(errs(rows[1]), /also on row 1/); assert.match(errs(rows[2]), /already has a proof for 719195001364: PF-00005, approved/);
  assert.strictEqual(errs(one({...row(2), draftId: 5}, design(), {taken: {[UPC[2]]: {id: 5, pf_number: 'PF-00005', state: 'Draft'}}})), '', 'its own draft from a first try');
});
test('sizes as people type them', () => {
  assert.deepStrictEqual(['l', '1.764x0.718', '3" x 1"', '3 in × 1 in', '3.00 X 1.00'].map(t => M.sizeOf(t).k), ['L', 'L', 'W', 'W', 'W']);
  assert.deepStrictEqual(M.sizeOf('4 x 2'), {k: 'C', w: 4, h: 2});
  for (const t of ['big', '3', '3 x', '1.2.3 x 4']) assert.strictEqual(M.sizeOf(t), null, t);
  const w = one(row(1, {size: '4 x 2'}));
  assert.deepStrictEqual([w.r.size.w, w.r.size.h, w.spec.fields.inlay, errs(w)], [4, 2, 'EOS-241-M830', '']);
  assert.match(errs(one(row(1, {size: '40 x 2'}))), /Custom size must be/); assert.match(errs(one(row(1, {size: 'big'}))), /not a size/);
});
test('items moved by hand stay on the same size, and go back on another one', () => {
  const d = design({offs: '{"desc":[3,2]}'});
  for (const size of ['', 'L', '1.76 x 0.72']) assert.strictEqual(one(row(1, {size}), d).spec.fields.offs, '{"desc":[3,2]}');
  const w = one(row(1, {size: 'W'}), d);
  assert.strictEqual(w.spec.fields.offs, ''); assert.match(w.warns.map(x => x.msg).join(), /went back/);
});
test('inlays come from the list, and bring their size', () => {
  const w = one(row(1, {inlay: 'eos 430'})); assert.deepStrictEqual([w.spec.size, w.spec.fields.inlay, errs(w)], ['S', 'EOS-430', '']);
  assert.strictEqual(one(row(1, {inlay: 'AD Sonic M830'})).spec.size, 'L');
  assert.match(errs(one(row(1, {inlay: 'EOS-999'}))), /not on the Inlays list/);
  assert.match(one(row(1, {inlay: 'EOS-430', size: 'L'})).warns[0].msg, /fits size S, not L/);
});
test('another inlay than the design goes back to the normal orientation and says so', () => {
  const d = design({inlay: 'EOS-430', orient: '2'}); d.size = 'S';
  const w = one(row(1, {inlay: 'AD Sonic M830'}), d);
  assert.strictEqual(w.spec.fields.orient, '1'); assert.match(w.warns.map(x => x.msg).join(), /orientation went back to 1/);
  assert.strictEqual(one(row(1, {size: 'L'}), d).spec.fields.orient, '1');
  const same = one(row(1, {inlay: 'EOS-430'}), d); assert.deepStrictEqual([same.spec.fields.orient, same.warns], ['2', []]);
});
test("text typed on the design with its item in it gets the row's", () => {
  const d = design({bctype: 'qr', bcsrc: 'text', bctext: `https://x.com/${UPC[0]}?i=134-A`, notes: 'Made in USA', xtra: JSON.stringify([{id: 'x1', k: 'item', t: '134-A'}, {id: 'x2', k: 'bc', ty: 'c128', t: UPC[0]}, {id: 'x3', k: 'desc', t: 'Made in USA'}])});
  const w = one(row(1), d);
  assert.strictEqual(w.spec.fields.bctext, `https://x.com/${UPC[1]}?i=IT-1`);
  assert.deepStrictEqual(JSON.parse(w.spec.fields.xtra).map(x => x.t), ['IT-1', UPC[1], 'Made in USA']);
  assert.match(errs(one({upc: UPC[1]}, d)), /added text has its item number in it/);
  assert.match(errs(one(row(1), design({notes: 'UPC 7 19195 00134 0'}))), /notes has its UPC in it/);
  assert.deepStrictEqual(M.sameOnAll(d), [['added text', 'Made in USA'], ['notes', 'Made in USA']]);
});
test('a short item number is only swapped when it is the whole text', () => {
  const was = {item: 'M', desc: '', upc: '', shown: '', u12: '', ean: '', g14: ''}, now = {...was, item: 'XL'};
  assert.strictEqual(M.swap('M', was, now).text, 'XL'); assert.strictEqual(M.swap('Size M shirt', was, now).text, 'Size M shirt');
});
test('what is wrong with the design is said once, not on every row', () => {
  const {shared, rows} = check([row(1), row(2)], design({locking: '', customer: ''}));
  assert.deepStrictEqual(shared.sort(), ['Choose the locking status', 'Customer name is needed']); assert.deepStrictEqual(rows.map(errs), ['', '']);
  assert.match(check([row(1)], design({}, {nsPlen: true})).shared.join(), /company prefix: waiting/i);
});
test("a detail the design is waiting for is filled by the row's own", () => {
  const d = design({upc: ''}, {nsUpc: true});
  assert.strictEqual(errs(one(row(1), d)), ''); assert.match(errs(one({item: 'IT-1'}, d)), /waiting on the customer for it/);
});
test("tags that don't hold the item need a first serial for each row", () => {
  const d = design({scheme: 'PFX', hexprefix: 'E2801190', serial: '1', qty: '500'}, {su: false});
  const same = check([{item: 'A1'}, {item: 'A2'}], d).rows.map(errs);
  assert.match(same[0], /Same tag numbers as the design/); assert.match(same[1], /Same tag numbers as the design/);
  assert.deepStrictEqual(check([{item: 'A1', serial: '501'}, {item: 'A2', serial: '1,001'}], d).rows.map(errs), ['', '']);
  assert.match(errs(check([{item: 'A1', serial: '501'}, {item: 'A2', serial: '1000'}], d).rows[1]), /as row 1/);
  assert.match(errs(check([{item: '134-A'}, {item: 'A2'}], {...d, fields: {...d.fields, upc: ''}}).rows[1]), /as row 1/, "the design's own item may be on the list");
});
test("a row's edited layout stays, and its encoding still comes from the design", () => {
  const layout = one(row(1)).spec; layout.fields.offs = '{"desc":[4,1]}'; layout.fields.locking = 'Locked'; layout.checks.su = false;
  const w = one(row(1, {layout}));
  assert.deepStrictEqual([w.spec.fields.offs, w.spec.checks.su, w.spec.fields.locking, errs(w)], ['{"desc":[4,1]}', false, 'Permalock', '']);
  assert.strictEqual(one(row(2)).spec.fields.offs, '', 'the other rows are left alone');
  assert.strictEqual(one(row(2, {layout})).spec.fields.upc, UPC[2], 'the boxes still win');
  assert.strictEqual(one(row(1, {layout, size: 'W'})).spec.fields.offs, '');
});
test("what was changed on the label goes back into the row's boxes, and only that", () => {
  const before = one(row(1)).spec, after = E.cleanSpec(before);
  assert.deepStrictEqual(M.boxesFrom(before, after, INLAYS), {});
  Object.assign(after.fields, {desc: 'FIN', inlay: 'EOS-430'}); after.size = 'S';
  assert.deepStrictEqual(M.boxesFrom(before, after, INLAYS), {desc: 'FIN', size: '2.91 x 0.47', inlay: 'EOS-430'});
  after.fields.inlay = 'Custom'; assert.strictEqual(M.boxesFrom(before, after, INLAYS).inlay, '');
});
test('wording off the label or on top of something is found', () => {
  const box = (key, x, y, w, h, kind = key) => ({key, kind, x, y, w, h}), said = o => Object.fromEntries(Object.entries(o).map(([k, v]) => [k, v.msg])), fit = (...b) => said(M.fitProblems(b, 100, 50));
  assert.deepStrictEqual(fit(box('desc', 5, 5, 60, 10), box('item', 5, 15, 60, 10), box('epc', 70, 20, 25, 25)), {}, 'touching is fine');
  assert.deepStrictEqual(fit(box('desc', 5, 5, 60, 10), box('epc', 60, 10, 25, 25)), {'desc+epc': 'The description runs into the EPC mark'});
  assert.deepStrictEqual(fit(box('desc', -4, 5, 108, 10), box('x1', 0, 45, 20, 9, 'item')), {desc: 'The description runs off the label', x1: 'The added text runs off the label'});
  assert.deepStrictEqual(fit(box('x1', 0, 0, 100, 50, 'img'), box('desc', 5, 5, 60, 10)), {});
  const known = M.fitProblems([box('desc', 5, 5, 60, 12), box('item', 5, 15, 60, 10)], 100, 50), again = h => said(M.fitProblems([box('desc', 5, 5, 60, h), box('item', 5, 15, 60, 10)], 100, 50, known));
  assert.deepStrictEqual([again(12), again(16)], [{}, {'desc+item': 'The description runs into the item number'}], "the design's own closeness is fine, worse is not");
});
test('text that had to get too small is reported apart from the other warnings', () => {
  const w = one(row(1, {desc: 'A very long product name that can not be read any more at the size it needs to fit on two lines of this label'}));
  assert.strictEqual(errs(w), ''); assert.match(w.small.join(), /Text had to drop/); assert.deepStrictEqual(one(row(1)).small, []);
});
test('text that does not fit is shrunk, and stays centered', () => {
  const W = 176, H = 72, box = (key, y, w, h, s = 1, move = 0) => ({key, kind: key, natural: {x: 88 - w / 2, y, w, h}, s, pt: 5, x: 88 + move - w * s / 2, y, w: w * s, h: h * s});
  const epc = {key: 'epc', kind: 'epc', natural: {x: 140, y: 36, w: 26, h: 26}, s: 1, pt: 0, x: 140, y: 36, w: 26, h: 26};
  const middle = o => o[3] + o[0], fit = (b, off, like, known) => M.fitText(b, W, H, off, like, known);
  const design = [box('desc', 14, 30, 8, 2), box('item', 32, 20, 8), epc];
  assert.strictEqual(fit([box('desc', 14, 30, 8, 2), box('item', 32, 20, 8), epc], {}, design), null, 'one that fits is left alone');
  const long = fit([box('desc', 10, 90, 20, 2), box('item', 33, 20, 8), epc], {epc: [1, 1]}, design), d = long.offs.desc;
  assert.deepStrictEqual([long.keys, middle(d), long.offs.epc], [['desc'], 88, [1, 1]]);
  assert.ok(d[2] > 1 && d[2] < 1.25 && 10 + d[1] + 20 * d[2] <= 33.76, 'as big as fits above the item number');
  const aside = [box('desc', 14, 30, 8, 2, 6), box('item', 32, 20, 8), epc];
  assert.strictEqual(middle(fit([box('desc', 10, 90, 20, 2, 6), box('item', 33, 20, 8), epc], {}, aside).offs.desc), 94, 'where the design has it');
  assert.strictEqual(fit([epc, {...epc, key: 'bc', kind: 'bc'}], {}), null, 'a barcode and the EPC mark are never changed');
  assert.strictEqual(fit([{...box('x1', 40, 100, 8), kind: 'item'}, epc], {}), null, 'nothing goes under 5 pt');
  assert.match(M.fittedText(['desc', 'item']), /^The description and item number were/);
});
