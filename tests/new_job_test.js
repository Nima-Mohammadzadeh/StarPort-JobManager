// Tests for the New job window logic (templates/index.html): totals strip, required fields, template folder.
const test = require('node:test');
const assert = require('node:assert');
const fs = require('node:fs');
const path = require('node:path');

const html = fs.readFileSync(path.join(__dirname, '..', 'templates', 'index.html'), 'utf8');
const m = html.match(/\/\* new-job-logic:start \*\/([\s\S]*?)\/\* new-job-logic:end \*\//);
assert.ok(m, 'new-job-logic markers not found in templates/index.html');
const {njSummary, njProblems, njAttention, tplWhere} = new Function(m[1] + '; return {njSummary, njProblems, njAttention, tplWhere};')();

test('total shows the overage under it', () => {
  const s = njSummary({type: 'standard', qty: 10000, ov: 2, total: 10200, lpr: 1000, files: [10200], serials: {from: 26000049301, to: 26000059500, note: ''}, folder: 'Tops \\ 1" x 2"'});
  assert.deepStrictEqual(s.total, {main: '10,200', sub: '10,000 + 2%'});
  assert.deepStrictEqual(s.serials, {main: '26,000,049,301 – 26,000,059,500', sub: ''});
  assert.deepStrictEqual(s.rolls, {main: '11', sub: 'last 200 · 1 file'});
  assert.strictEqual(s.folder, 'Tops \\ 1" x 2"');
});
test('nothing filled shows dashes', () => {
  const s = njSummary({type: 'standard', qty: 0, ov: 0, total: 0, lpr: 0, files: null, serials: null, folder: ''});
  assert.deepStrictEqual([s.total.main, s.serials.main, s.rolls.main, s.folder], ['—', '—', '—', '—']);
});
test('special job without a sheet has no serials', () => {
  assert.deepStrictEqual(njSummary({type: 'special', qty: 500, ov: 0, total: 500, lpr: 0, files: null, serials: null, folder: 'X'}).serials, {main: 'None', sub: 'special job'});
});
test('random EPC sheet', () => {
  assert.strictEqual(njSummary({type: 'special', qty: 500, ov: 0, total: 500, lpr: 0, files: [500], serials: null, sheetRandom: true, folder: 'X'}).serials.main, '500 random EPCs');
});
test('no labels per roll still counts files', () => {
  assert.deepStrictEqual(njSummary({type: 'standard', qty: 900, ov: 0, total: 900, lpr: 0, files: [500, 400], serials: null, folder: 'X'}).rolls, {main: '—', sub: '2 files'});
});
test('even rolls have no last-roll note', () => {
  assert.strictEqual(njSummary({type: 'standard', qty: 2000, ov: 0, total: 2000, lpr: 1000, files: [2000], serials: null, folder: 'X'}).rolls.sub, '1 file');
});
test('required fields in screen order', () => {
  const p = njProblems({type: 'standard', customer: '', title: ' ', by: '', upc: '', qty: '', sheet: ''});
  assert.deepStrictEqual(p.map(x => x.field), ['customer', 'title', 'upc', 'by']);
  assert.strictEqual(p[1].msg, 'Item / description is required');
});
test('quantity needed with a UPC or a data sheet', () => {
  assert.deepStrictEqual(njProblems({type: 'standard', customer: 'a', title: 'b', by: 'c', upc: '012345678905', qty: '', sheet: ''}).map(x => x.field), ['qty']);
  assert.strictEqual(njProblems({type: 'special', customer: 'a', title: 'b', by: 'c', upc: '', qty: '', sheet: 'cdo'})[0].msg, 'Quantity is required for a data sheet');
  assert.deepStrictEqual(njProblems({type: 'special', customer: 'a', title: 'b', by: 'c', upc: '', qty: '', sheet: ''}), []);
});
test('footer text', () => {
  assert.strictEqual(njAttention([]), '');
  assert.strictEqual(njAttention([{label: 'Item / description'}]), '1 field needs attention: Item / description');
  assert.strictEqual(njAttention([{label: 'Customer'}, {label: 'UPC'}]), '2 fields need attention: Customer, UPC');
});
test('template rows show the last two folder names', () => {
  assert.strictEqual(tplWhere('Z:\\Master Templates\\Tops Products\\a.btw'), 'Master Templates \\ Tops Products');
  assert.strictEqual(tplWhere('/srv/site/Master Templates/Acme Apparel/Archive 2024/a.btw'), 'Acme Apparel / Archive 2024');
  assert.strictEqual(tplWhere('Z:\\a.btw'), 'Z:');
  assert.strictEqual(tplWhere('a.btw'), '');
});
