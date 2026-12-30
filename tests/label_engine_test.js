// Tests for the label engine (static/proofs/label-engine.js): encoding, drawing and the proof's rows.
// The expected EPCs come from the unchanged prototype (docs/proofs/Label_Spec_Builder.html).
// UPDATE_FIXTURES=1 rewrites the saved drawings: do that only when a change to the print look is meant.
const test = require('node:test');
const assert = require('node:assert');
const fs = require('node:fs');
const path = require('node:path');
const E = require('../static/proofs/label-engine.js');

const ART = path.join(__dirname, 'fixtures', 'label_art');
E.setMeasurer((t, fs) => t.length * fs * 0.55);

const MCC = {customer: 'Central', qty: '5000', desc: '3D PRO FINCH', item: '134-A', upc: '719195001340',
             gcp: '0719195', locking: 'Permalock'};
const SHOW = [{sd: true, sn: true, su: true, sb: false}, {sd: true, sn: false, su: false, sb: true}, {sd: true, sn: true, su: false, sb: true}];
function specFor(size, v, fields = {}, checks = {}) {
  const s = E.newSpec(size);
  const show = size === 'S' && v === 1 ? {sd: true, sn: false, su: true, sb: false} : SHOW[v - 1];
  Object.assign(s.fields, MCC, fields);
  Object.assign(s.checks, show, checks);
  return s;
}
function fixture(name, art) {
  const file = path.join(ART, name + '.svg');
  if (process.env.UPDATE_FIXTURES) { fs.mkdirSync(ART, {recursive: true}); fs.writeFileSync(file, art); }
  return fs.readFileSync(file, 'utf8');
}
const labels = spec => E.pdfRows(spec, E.render(spec)).map(r => r[0]);
const row = (spec, name) => (E.pdfRows(spec, E.render(spec)).find(r => r[0] === name) || [])[1];
const hex = (scheme, o, serial) => E.epcPlan(scheme, o).make(BigInt(serial)).hex;

// ---- encoding ----
test('MCC sample EPC', () => {
  const c = E.parseCode('719195001340');
  const plan = E.epcPlan('SGTIN-96', {filter: 1, plen: 7, prefix: '0719195', gtin14: c.g14});
  assert.strictEqual(plan.make(26000000001n).hex, '30342BE56C0021860DB88401');
});
test('11 digits gets its check digit', () => assert.strictEqual(E.parseCode('71919500134').upc, '719195001340'));
test('a wrong check digit is named', () => assert.match(E.parseCode('719195001341').bad, /should be 0/));
test('one EPC per scheme', () => {
  const p = {filter: 3, plen: 7, prefix: '0614141'};
  assert.strictEqual(hex('SGTIN-96', {...p, gtin14: '80614141123458'}, 6789), '3074257BF7194E4000001A85');
  assert.strictEqual(hex('SGTIN-198', {filter: 1, plen: 7, prefix: '0719195', gtin14: '00719195001340', serText: 'A'}, 26000000001),
    '36342BE56C0021A0B26CC183060C183060C40000000000000000');
  assert.strictEqual(hex('SSCC-96', {...p, ext: '1'}, 234567890), '3174257BF4499602D2000000');
  assert.strictEqual(hex('GRAI-96', {...p, assetType: '12345'}, 400), '3374257BF40C0E4000000190');
  assert.strictEqual(hex('GIAI-96', p, 12345400), '3474257BF400000000BC6038');
  assert.strictEqual(hex('PFX', {hexPrefix: 'E2801190', bits: 96, fmt: 'hex'}, 26000000001), 'E2801190000000060DB88401');
  assert.strictEqual(hex('PFX', {hexPrefix: 'E2801190', bits: 128, fmt: 'dec'}, 26000000001), 'E2801190000000000000026000000001');
});

// ---- drawing ----
test('each standard layout draws as saved', () => {
  for (const k of ['L', 'Y', 'S', 'B', 'W']) for (const v of [1, 2, 3]) {
    const r = E.render(specFor(k, v));
    assert.strictEqual(r.inner, fixture(k + v, r.inner), k + v);
    assert.strictEqual(r.lcode, k + v);
  }
});
test('typed markup stays text', () => {
  const r = E.render(specFor('L', 1, {desc: 'A <b> & "C"'}));
  assert.ok(r.inner.includes('&lt;b&gt;') && !r.inner.includes('<b>'));
});
test('a spec file cannot put markup in the drawing', () => {
  const bad = '"><script>x</script>';
  const r = E.render(specFor('L', 1, {
    epcmark: bad,
    offs: JSON.stringify({desc: [bad, 1], item: [1, 2, 3], upc: [4, 5]}),
    xtra: JSON.stringify([{id: 'x1', k: 'img', src: 'https://example.com/a.png', ar: 1}, {id: bad, k: 'desc', t: 'q'}, {id: 'x2', k: 'desc', t: bad}])}));
  assert.ok(!r.inner.includes('<script>') && !r.inner.includes('example.com'));
  assert.ok(r.inner.includes('translate(4 5)'));
  assert.ok(r.inner.includes('&lt;script&gt;'));
});
test('a complete label has an encoding and nothing to fix', () => {
  const r = E.render(specFor('L', 1));
  assert.strictEqual(r.encoding.first.hex, '30342BE56C0021860DB88401');
  assert.strictEqual(r.encoding.last.hex, hex('SGTIN-96', {filter: 1, plen: 7, prefix: '0719195', gtin14: '00719195001340'}, 26000005000));
  assert.deepStrictEqual([r.issues.filter(i => i.lv === 'bad'), r.open, r.placeholders, r.W, r.H], [[], [], [], 176.4, 71.8]);
});
test('waiting ticks are listed', () => {
  assert.ok(E.render(specFor('L', 1, {}, {nsUpc: true})).open.includes('UPC / EAN'));
  assert.ok(E.render(specFor('L', 1, {}, {nsPlen: true})).open.includes('GS1 company prefix'));
  assert.ok(E.render(specFor('L', 1, {scheme: 'PFX'}, {nsPfx: true})).open.includes('Customer EPC prefix'));
});
test('made-up data is listed, with no mark on the label', () => {
  const r = E.render(specFor('L', 1, {desc: ''}));
  assert.deepStrictEqual(r.placeholders, ['description']);
  assert.ok(!r.inner.includes('SAMPLE'));
  const extra = E.render(specFor('L', 1, {scheme: 'PFX', hexprefix: 'E280', upc: '', xtra: JSON.stringify([{id: 'x1', k: 'bc', ty: 'upca', t: ''}])}, {su: false}));
  assert.deepStrictEqual(extra.placeholders, ['barcode']);
});
test('problems name the field to fix', () => {
  const bad = (f, c) => E.render(specFor('L', 1, f, c)).issues.filter(i => i.lv === 'bad').map(i => `${i.step}:${i.field}`);
  assert.deepStrictEqual(bad({customer: ''}), ['3:customer']);
  assert.deepStrictEqual(bad({locking: ''}), ['2:locking']);
  assert.deepStrictEqual(bad({serial: '12x'}), ['2:serial']);
  assert.deepStrictEqual(bad({gcp: '0614141'}), ['2:gcp']);
  assert.deepStrictEqual(bad({upc: '719195001341'}), ['1:upc']);
});
test('the number of labels is only a reminder', () => {
  const r = E.render(specFor('L', 1, {qty: ''}));
  assert.deepStrictEqual(r.issues.filter(i => i.field === 'qty').map(i => i.lv), ['warn']);
});
test('a QR label says so until the QR library is loaded', () => {
  const spec = specFor('L', 2, {bctype: 'qr', bcsrc: 'epc'});
  E.setQr(null);
  assert.ok(E.usesQr(spec) && !E.usesQr(specFor('L', 2)));
  assert.ok(E.render(spec).issues.some(i => i.lv === 'bad' && /QR/.test(i.text)));
  E.setQr(require('../static/proofs/qr.js'));
  const r = E.render(spec);
  assert.ok(!r.issues.some(i => i.lv === 'bad') && r.inner.length > 3000);
});

// ---- specs ----
test('a prototype file opens with the new fields at their defaults', () => {
  const s = E.cleanSpec({v: 1, size: 'W', fields: {customer: 'A', apname: 'Bob', apdate: '2026-01-01', serial: 26000000000}, checks: {sd: true}});
  assert.strictEqual(s.size, 'W');
  assert.deepStrictEqual([s.fields.dmnumber, s.fields.printcolor, s.fields.locking, s.fields.serial], ['N/A', 'Black', '', '26000000000']);
  assert.ok(!('apname' in s.fields) && s.checks.sd === true && s.checks.nsUpc === false);
  assert.throws(() => E.cleanSpec({hello: 1}));
});
test('a new spec starts at the serial jobs start at', () => assert.strictEqual(E.newSpec('L').fields.serial, '26000000001'));

// ---- the proof ----
test('PDF rows for an SGTIN', () => {
  const spec = specFor('L', 1);
  assert.deepStrictEqual(labels(spec),
    ['Customer', 'UPC Number', 'Datamatrix Number', 'Data Format', 'Company Prefix', 'Item Reference',
     'Initial Serial No', 'EPC Hex Value', 'Locking Status', 'Filter Value']);
  assert.deepStrictEqual(E.pdfRows(spec, E.render(spec)).map(r => r[1]),
    ['Central', '719195001340', 'N/A', 'SGTIN-96', '0719195', '000134', '26000000001', '30342BE56C0021860DB88401', 'Permalock', '1']);
});
test('every SGTIN filter value can be picked; 1 is used until one is', () => {
  assert.deepStrictEqual(E.FILTERS.sgtin.map(f => f[0]).sort(), [0, 1, 2, 3, 4, 5, 6, 7]);
  const of = filter => { const s = specFor('L', 1, {filter}); return [row(s, 'Filter Value'), row(s, 'EPC Hex Value')]; };
  assert.deepStrictEqual(of(''), ['1', '30342BE56C0021860DB88401']);
  assert.deepStrictEqual(of('0'), ['0', '30142BE56C0021860DB88401']);
  assert.deepStrictEqual(of('2'), ['2', '30542BE56C0021860DB88401']);
  assert.deepStrictEqual(of('7'), ['7', '30F42BE56C0021860DB88401']);
});
test('a UPC label saved before the filter could be picked stays on 1', () => {
  const saved = (v, fields) => E.cleanSpec({...specFor('L', 1, fields), v});
  const filter = s => E.render(s).filter;
  assert.strictEqual(filter(saved(1, {filter: '2'})), 1);                               // left over, and never shown
  assert.strictEqual(filter(saved(1, {filter: '2', scheme: 'SSCC-96'})), 2);            // those kinds always used it
  const now = E.cleanSpec(specFor('L', 1, {filter: '2'}));
  assert.strictEqual(filter(E.cleanSpec(JSON.parse(JSON.stringify(now)))), 2);          // picked since: kept on reopening
});
test('a case number and filter 2 give the EPC of the GS1 example', () => {
  const s = specFor('L', 1, {upc: '10073286654790', gcp: '0073286', filter: '2', serial: '408958'});
  assert.strictEqual(row(s, 'EPC Hex Value'), '3054047918A199C000063D7E');
});
test('a label with no UPC has an Item row and its own scheme parts', () => {
  const spec = specFor('L', 1, {upc: '', scheme: 'GIAI-96', gcp: '0614141', serial: '7'}, {su: false});
  assert.strictEqual(labels(spec)[1], 'Item');
  assert.strictEqual(row(spec, 'Item'), '134-A');
  assert.ok(!labels(spec).includes('Item Reference') && labels(spec).includes('Initial Asset Reference'));
  assert.ok(labels(specFor('L', 1, {scheme: 'SSCC-96', gcp: '0614141', serial: '7'})).includes('Extension Digit'));
  assert.strictEqual(row(specFor('L', 1, {scheme: 'GRAI-96', gcp: '0614141', assettype: '12345', serial: '7'}), 'Asset Type'), '12345');
  const pfx = specFor('L', 1, {scheme: 'PFX', hexprefix: 'e280', serial: '7'});
  assert.ok(!labels(pfx).includes('Filter Value') && row(pfx, 'Customer EPC Prefix') === 'E280');
});
test('the label is drawn in its print color, and black again after it', () => {
  const plain = E.render(specFor('L', 3)).inner, red = specFor('L', 3, {printcolor: 'Red'}), r = E.render(red), art = E.proofArt(r, null);
  assert.match(texts(r, 'desc'), /fill="#c1272d"/); assert.match(texts(r, 'bc'), /fill="#c1272d"/);
  assert.match(art, /<path fill="#c1272d" fill-rule/);                                  // the EPC mark
  assert.ok(!r.inner.includes('#1a1a1a') && !r.inner.includes('#000'));
  assert.strictEqual(E.render(specFor('L', 3)).inner, plain);
  assert.strictEqual(E.render(specFor('L', 3, {printcolor: ''})).inner, plain);
  assert.ok(!JSON.stringify(E.pdfRows(red, r)).includes('Red'));                        // named under them
  assert.deepStrictEqual(E.productionDetails(red, r).rows, [['Print Color', 'Red']]);
  const white = E.render(specFor('L', 1, {printcolor: 'White'}));
  assert.match(white.inner, /^<rect [^>]*fill="#4b5563"/);
  assert.match(E.artInner(white, 'data:image/png;base64,AAAA'), /class="antenna"[^>]*opacity="0.45"/);
  assert.match(E.artInner(r, 'data:image/png;base64,AAAA'), /class="antenna"[^>]*opacity="0.15"/);
});
test('a color that may not scan, or is not listed, is a warning', () => {
  const warned = (v, printcolor) => E.render(specFor('L', v, {printcolor})).issues.filter(i => i.field === 'printcolor').map(i => i.lv + ' ' + i.text.split(' ')[0]);
  assert.deepStrictEqual([warned(3, 'Black'), warned(3, 'Blue'), warned(1, 'Red')], [[], [], []]);
  assert.deepStrictEqual([warned(3, 'Red'), warned(1, '"><b>')], [['warn A'], ['warn "><b>']]);
  assert.ok(!E.render(specFor('L', 1, {printcolor: '"><b>'})).inner.includes('<b>'));
});
test('a Pantone color brings its own screen color and says when it has no ribbon', () => {
  const pan = (printhex, v = 1, more = {}) => specFor('L', v, {printcolor: 'PANTONE 186 C', printhex, printribbon: 'Red', ...more});
  const issues = s => E.render(s).issues.filter(i => i.field === 'printcolor').map(i => i.text);
  assert.match(texts(E.render(pan('#c8102e')), 'desc'), /fill="#c8102e"/);
  assert.deepStrictEqual(E.productionDetails(pan('#c8102e'), E.render(pan('#c8102e'))).rows, [['Print Color', 'PANTONE 186 C']]);
  assert.deepStrictEqual(issues(pan('#c8102e')), []);
  assert.match(issues(pan('#c8102e', 1, {printribbon: ''})).join(), /No ribbon is picked for PANTONE 186 C/);
  assert.match(issues(pan('#c8102e', 3)).join(), /PANTONE 186 C barcode may not scan/);
  assert.deepStrictEqual(issues(pan('#10069f', 3)), []);                               // dark blue scans
  const pale = E.render(pan('#f6eb61'));
  assert.ok(pale.onGray && /fill="#4b5563"/.test(pale.inner));
  assert.ok(E.render(specFor('L', 1, {printcolor: 'constructor'})).inner);
  const bad = E.render(pan('"><script>'));
  assert.ok(!bad.inner.includes('script') && bad.issues.some(i => /not a listed print color/.test(i.text)));
  assert.deepStrictEqual(E.cleanSpec(pan('#c8102e', 1, {printcolor: 'Red'})).fields.printhex, '');
  assert.strictEqual(E.cleanSpec(pan('#c8102e')).fields.printhex, '#c8102e');
});
test('arrows give inches and millimetres', () =>
  assert.match(E.proofArt(E.render(specFor('W', 1)), null), /3 in[\s\S]*76\.2 mm/));
test('the antenna is behind the print; without a drawing it is an outline', () => {
  const r = E.render(specFor('W', 1)), href = 'data:image/png;base64,AAAA';
  const art = E.proofArt(r, href);
  assert.ok(art.indexOf(href) > art.indexOf('fill="#fff" stroke="#333"') && art.indexOf(href) < art.indexOf('data-obj'));
  assert.match(art, /class="antenna"[^>]* opacity="0\.15"/);
  assert.ok(!art.includes('stroke-dasharray') && E.proofArt(r, null).includes('stroke-dasharray'));
  assert.ok(!E.proofArt(r, 'https://example.com/x.png').includes('example.com'));
});
test('a flipped inlay is upside down behind the print, and the proof says so', () => {
  const href = 'data:image/png;base64,AAAA', of = orient => { const s = E.cleanSpec(specFor('W', 1, {orient})), r = E.render(s); return {art: E.proofArt(r, href), outline: E.proofArt(r, null), rows: E.productionDetails(s, r), line: E.placementLine(s)}; };
  const one = of('1'), two = of('2'), turn = ' transform="matrix(-1 0 0 -1 300 100)"';
  assert.ok(!one.art.includes('matrix(-1') && one.rows === null && one.line.endsWith('TAG ORIENTATION MAY VARY.'));
  assert.match(two.art, /class="antenna"[^>]* transform="matrix\(-1 0 0 -1 300 100\)"/);
  assert.strictEqual(two.art.replace(turn, ''), one.art);                       // nothing else on the label moves
  assert.strictEqual(two.outline.replace(turn, ''), one.outline);
  assert.deepStrictEqual(two.rows, {rows: [['Inlay Orientation', '2 (flipped)']], notes: ''});
  assert.strictEqual(two.line, 'TAG PLACEMENT AS SEEN THROUGH THE FACE OF THE LABEL.');
});
test('an older label, or one with an orientation that is not on the list, has the normal one', () => {
  const s = specFor('W', 1); delete s.fields.orient;
  assert.strictEqual(E.cleanSpec(s).fields.orient, '1');
  assert.strictEqual(E.cleanSpec(specFor('W', 1, {orient: '"><script>'})).fields.orient, '1');
});
test('an antenna drawn in mm is shown at its real size, whatever the label', () => {
  const svg = (w, h) => 'data:image/svg+xml;base64,' + Buffer.from(`<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 ${w} ${h}" width="${w}mm" height="${h}mm"/>`).toString('base64');
  const box = (size, fields, href) => E.artInner(E.render(specFor(size, 1, fields)), href).match(/class="antenna"[^>]* x="([\d.]+)" y="([\d.]+)" width="([\d.]+)" height="([\d.]+)"/).slice(1).map(Number);
  assert.deepStrictEqual(box('L', {}, svg(42, 16)), [5.52, 4.4, 165.35, 62.99]);
  assert.deepStrictEqual(box('C', {cw: '4', ch: '2'}, svg(42, 16)).slice(2), [165.35, 62.99]);
  assert.deepStrictEqual(box('L', {}, svg(80, 16)), box('L', {}, null));      // too big for the label: fitted, as before
});

// ---- fonts ----
test('a label font is put on the text and measured, and the barcode digits stay standard', () => {
  const seen = new Set();
  E.setMeasurer((t, fs, face) => { seen.add(face); return t.length * fs * 0.55; });
  try {
    const r = E.render(specFor('L', 3, {font: 'Bogle Bold'}));
    const texts = k => (r.inner.match(new RegExp(`<g data-obj="${k}"[^>]*>(.*?)</g>`)) || ['', ''])[1];
    assert.match(texts('desc'), /<text [^>]*font-family="'Bogle Bold', Helvetica, Arial, sans-serif"/);
    assert.match(texts('item'), /Bogle Bold/);
    assert.doesNotMatch(texts('bc'), /Bogle/);
    assert.ok(seen.has("'Bogle Bold', Helvetica, Arial, sans-serif"));
  } finally { E.setMeasurer((t, fs) => t.length * fs * 0.55); }
});
test('added text takes the label font too', () => {
  const r = E.render(specFor('L', 1, {font: 'Bogle', xtra: JSON.stringify([{id: 'x1', k: 'desc', t: 'NEW'}])}));
  assert.match(r.inner, /<g data-obj="x1"><text [^>]*font-family="'Bogle', /);
});
test('the standard font changes nothing, and an unknown one is dropped', () => {
  assert.strictEqual(E.render(specFor('L', 1, {font: ''})).inner, E.render(specFor('L', 1)).inner);
  assert.strictEqual(E.cleanSpec(specFor('L', 1, {font: '"><script>'})).fields.font, '');
  assert.strictEqual(E.cleanSpec(specFor('L', 1, {font: 'Bogle Black'})).fields.font, 'Bogle Black');
});
test('the proof drawing carries the font inside it', () => {
  const r = E.render(specFor('L', 1, {font: 'Bogle'}));
  assert.match(E.proofArt(r, null, '@font-face{x}'), /^<svg [^>]*><style>@font-face\{x\}<\/style>/);
  assert.doesNotMatch(E.proofArt(r, null), /<style>/);
});

// ---- an item's own text style ----
const texts = (r, k) => (r.inner.match(new RegExp(`<g data-obj="${k}"[^>]*>(.*?)</g>`)) || ['', ''])[1];
test('bold, italic, underline and a font go on one item only', () => {
  const r = E.render(specFor('L', 1, {sty: JSON.stringify({desc: {b: 1, i: 1, u: 1, f: 'Courier New'}})}));
  assert.match(texts(r, 'desc'), /font-family="'Courier New', Helvetica[^"]*" font-weight="700" font-style="italic" text-decoration="underline"/);
  assert.strictEqual(texts(r, 'item'), texts(E.render(specFor('L', 1)), 'item'));
});
test('bold text is measured bold', () => {
  const seen = new Set();
  E.setMeasurer((t, fs, face, look) => { seen.add(look); return t.length * fs * (look ? 0.75 : 0.55); });
  try {
    const wide = {desc: 'ONELONGDESCRIPTIONWITHNOPLACETOWRAPIT'};
    const size = sty => +texts(E.render(specFor('S', 1, {...wide, sty})), 'desc').match(/font-size="([\d.]+)"/)[1];
    assert.ok(size('{"desc":{"b":1}}') < size(''));
    assert.ok(seen.has('bold ') && seen.has(''));
  } finally { E.setMeasurer((t, fs) => t.length * fs * 0.55); }
});
test('added text has its own style, and made-up styles are dropped', () => {
  const r = E.render(specFor('L', 1, {xtra: '[{"id":"x1","k":"desc","t":"NEW"}]', sty: '{"x1":{"b":1}}'}));
  assert.match(texts(r, 'x1'), /font-weight="700"/);
  assert.deepStrictEqual(E.readStyles('{"desc":{"f":"\\"><script>","b":0},"bc":{"b":1},"item":{"u":true,"z":1}}'), {item: {u: 1}});
  assert.strictEqual(E.cleanSpec(specFor('L', 1, {sty: '[1]'})).fields.sty, '');
});

// ---- tag passwords, print settings and notes ----
test('passwords are 8 hex digits', () => {
  assert.deepStrictEqual(['', '0x1a2b3c4d', '1A2B 3C4D', '1234', 'zzzzzzzz'].map(E.cleanPassword), ['', '1A2B3C4D', '1A2B3C4D', null, null]);
  const fields = f => E.render(specFor('L', 1, f)).issues.filter(i => i.lv !== 'ok' && /pw$/.test(i.field || '')).map(i => i.lv + ':' + i.field);
  assert.deepStrictEqual(fields({killpw: '12', accesspw: 'xyz'}), ['bad:killpw', 'bad:accesspw']);
  assert.deepStrictEqual(fields({locking: 'Locked'}), ['warn:accesspw']);
  assert.deepStrictEqual(fields({locking: 'Locked', accesspw: '00000000'}), ['warn:accesspw']);
  assert.deepStrictEqual(fields({locking: 'Locked', accesspw: '1A2B3C4D'}), []);
  assert.deepStrictEqual(E.render(specFor('L', 1, {locking: 'Permanently unlocked'})).issues.filter(i => i.lv === 'bad'), []);
});
test('the proof adds only what was filled in or ticked', () => {
  const two = (f, c) => { const s = specFor('L', 1, f, c); return E.productionDetails(s, E.render(s)); };
  assert.strictEqual(two({notes: 'Call first'}), null);
  assert.deepStrictEqual(two({notes: ' Call first '}, {shownotes: true}), {rows: [], notes: 'Call first'});
  assert.deepStrictEqual(two({killpw: '0x1a2b3c4d', darkness: '18'}).rows,
    [['Kill Password', '1A2B3C4D'], ['Printer Darkness', '18'], ['Human Readable', 'Item description, Item number, UPC / EAN']]);
  assert.strictEqual(two({human: 'EPC only', darkness: '18'}).rows[1][1], 'EPC only');
});
test('notes too long for the page are named before the PDF is made', () => {
  const bad = c => E.render(specFor('L', 1, {notes: 'x\n'.repeat(30)}, c)).issues.some(i => i.field === 'notes');
  assert.deepStrictEqual([bad({}), bad({shownotes: true})], [false, true]);
  const fits = (lines, f) => !E.render(specFor('L', 1, {notes: 'x\n'.repeat(lines), ...f}, {shownotes: true})).issues.some(i => i.field === 'notes');
  const all = {killpw: '1A2B3C4D', accesspw: '1A2B3C4D', printcolor: 'Red', fontsize: 'a', printmethod: 'b', speed: 'c', darkness: 'd', human: 'f'}, rewind = E.REWIND[0];
  assert.deepStrictEqual([fits(20, {}), fits(20, all), fits(10, all), fits(10, {rewind}), fits(10, {...all, rewind})], [true, false, true, true, false]);      // less room when there is more above them
});

// ---- rewind orientation: how the labels come off the roll ----
const rolled = (rewind, size = 'L') => { const s = specFor(size, 3, {rewind}); return E.rollArt(s, E.render(s)); };
test('the edge that leads points away from the roll', () => {
  const turn = e => +/rotate\((-?\d+)\)/.exec(rolled(`Wound out, ${e} edge first`))[1];
  const lead = {top: [0, -1], bottom: [0, 1], right: [1, 0], left: [-1, 0]};
  for (const e of Object.keys(lead)) {         // the strip runs to the right, so each edge has to end up on the right
    const a = turn(e) * Math.PI / 180, [x, y] = lead[e];
    assert.deepStrictEqual([Math.round(x * Math.cos(a) - y * Math.sin(a)) + 0, Math.round(x * Math.sin(a) + y * Math.cos(a)) + 0], [1, 0], e);
  }
});
test('wound in leaves from behind the roll, wound out from the front', () => {
  const stripFirst = t => { const a = rolled(t); return a.indexOf('<use') < a.indexOf('<ellipse'); };
  assert.deepStrictEqual([stripFirst('Wound in, top edge first'), stripFirst('Wound out, top edge first')], [true, false]);
  assert.match(rolled('Wound in, left edge first'), /Left edge first[\s\S]*Print on the inside/);
});
test('the roll picture shows the label itself and fits every size', () => {
  for (const k of ['L', 'Y', 'S', 'B', 'W']) for (const t of E.REWIND) {
    const a = rolled(t, k), h = +/viewBox="0 0 770 ([\d.]+)"/.exec(a)[1];
    assert.ok(a.includes('134-A') && h <= 150, k + t + h);
  }
  assert.strictEqual(rolled(''), '');
});
test('a rewind typed in words is read, and one that says nothing is dropped', () => {
  const of = rewind => E.cleanSpec(specFor('L', 1, {rewind})).fields.rewind;
  assert.deepStrictEqual(['Out, top first', 'wound IN left', 'e', E.REWIND[6]].map(of), [E.REWIND[0], 'Wound in, left edge first', '', E.REWIND[6]]);
});
test('rewind is its own row, and its absence is only a warning', () => {
  const s = specFor('L', 1, {rewind: E.REWIND[0]}), warn = x => E.render(x).issues.filter(i => i.field === 'rewind').map(i => i.lv);
  assert.deepStrictEqual(E.productionDetails(s, E.render(s)).rows, [['Rewind Orientation', E.REWIND[0]]]);
  assert.deepStrictEqual([warn(s), warn(specFor('L', 1))], [[], ['warn']]);
});

// ---- the size of the numbers under a barcode ----
const numbers = (f, v = 2) => { const r = E.render(specFor('L', v, f)), g = /<g data-obj="bc">([\s\S]*?)<\/g>/.exec(r.inner)[1];
  return {r, g, size: +/font-size="([\d.]+)"/.exec(g)[1] / E.PT, bars: [...g.matchAll(/<rect x="([\d.]+)" y="[\d.]+" width="([\d.]+)"/g)].map(m => m[1] + ':' + m[2]).join()}; };
const near = (a, b) => assert.ok(Math.abs(a - b) < 0.02, `${a} is not ${b}`);
test('barcode numbers take the picked size and the bars keep their width', () => {
  for (const f of [{}, {bctype: 'ean13'}, {bctype: 'c128', bcsrc: 'item'}]) {
    const plain = numbers(f), small = numbers({...f, sty: '{"bc":{"s":3.5}}'});
    near(small.size, 3.5); near(small.r.digits.bc.pt, 3.5); near(plain.size, plain.r.digits.bc.pt);
    assert.strictEqual(small.bars, plain.bars);
    const big = numbers({...f, sty: '{"bc":{"s":40}}'});
    near(big.size, big.r.digits.bc.max); assert.ok(big.size > plain.size); assert.strictEqual(big.bars, plain.bars);
  }
});
test('the biggest numbers stay clear of each other and of the guard bars', () => {
  const {g, r} = numbers({sty: '{"bc":{"s":40}}'}), m = r.W * 0.4 / 95, x0 = +/<rect x="([\d.]+)"/.exec(g)[1];
  const at = [...g.matchAll(/<text x="([-\d.]+)"/g)].map(t => (+t[1] - x0) / m).sort((a, b) => a - b), half = 0.5562 * r.digits.bc.max * E.PT / m / 2;
  assert.strictEqual(at.length, 12);
  at.slice(1).forEach((x, i) => assert.ok(x - at[i] >= 2 * half, `${i}`));
  at.slice(1, 11).forEach((x, i) => assert.ok(i < 5 ? x - half > 10 && x + half < 46 : x - half > 49 && x + half < 85.01, `${i}`));
});
test('an added barcode has its own number size, and a QR code has none', () => {
  const xtra = '[{"id":"x1","k":"bc","ty":"c128","t":"A-1"},{"id":"x2","k":"bc","ty":"dm","t":"A-1"}]';
  const d = E.render(specFor('L', 1, {xtra, sty: '{"x1":{"s":3}}'})).digits;
  assert.deepStrictEqual(Object.keys(d), ['x1']); near(d.x1.pt, 3);
  assert.deepStrictEqual(E.readStyles('{"bc":{"s":"><x","b":1},"desc":{"s":9},"x1":{"s":4}}'), {x1: {s: 4}});
});
