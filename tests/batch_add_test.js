// Tests for Batch add's header rows, Type drop-down and how the server check is shown (templates/index.html, batch-logic block).
const test = require('node:test');
const assert = require('node:assert');
const fs = require('node:fs');
const path = require('node:path');

const html = fs.readFileSync(path.join(__dirname, '..', 'templates', 'index.html'), 'utf8');
const m = html.match(/\/\* batch-logic:start \*\/([\s\S]*?)\/\* batch-logic:end \*\//);
assert.ok(m, 'batch-logic markers not found in templates/index.html');
const {BCOLS, BALIASES, bHeaderKeys, bKindOptions, bKindValue, batchMerge} =
  new Function(m[1] + '; return {BCOLS, BALIASES, bHeaderKeys, bKindOptions, bKindValue, batchMerge};')();

test('every column has header names, and every column title is one of them', () => {
  BCOLS.forEach(({k, label}) => {
    assert.ok(BALIASES[k], k);
    assert.ok(BALIASES[k].includes(label.toLowerCase()), `${k}: ${label}`);
  });
});
test('a header row in any order maps to the columns', () => {
  assert.deepStrictEqual(bHeaderKeys(['UPC', 'Qty', 'Job Ticket #', 'Customer', 'Mystery', 'Due Date:', 'Stock #']),
    ['upc', 'quantity', 'job_ticket', 'customer', null, 'due_date', 'part_number']);
});
test('a data row is not a header row', () => {
  assert.strictEqual(bHeaderKeys(['40121', 'Acme', 'Shirt', '2 x 1']), null);
  assert.strictEqual(bHeaderKeys(['Size', '012345678905']), null);       // a UPC in the row: data
  assert.strictEqual(bHeaderKeys(['Customer']), null);                   // one match is not enough
});

const SHEETS = [{key: 'go2_rand', customer: 'GO2'}, {key: 'cdo_seq', customer: 'CDO'}, {key: 'venture_seq', customer: 'Venture Research'}];
test('Type drop-down: Auto, UPC item, each database, Special', () => {
  assert.deepStrictEqual(bKindOptions(SHEETS).map(o => o[1]), ['Auto', 'UPC item', 'GO2 database', 'CDO database', 'Venture Research database', 'Special (no UPC)']);
  assert.deepStrictEqual(bKindOptions(SHEETS).map(o => o[0]), ['', 'upc', 'go2_rand', 'cdo_seq', 'venture_seq', 'special']);
});
test('a pasted Type cell picks the matching option', () => {
  assert.strictEqual(bKindValue('UPC Item', SHEETS), 'upc');
  assert.strictEqual(bKindValue(' cdo ', SHEETS), 'cdo_seq');
  assert.strictEqual(bKindValue('Venture Research database', SHEETS), 'venture_seq');
  assert.strictEqual(bKindValue('Special', SHEETS), 'special');
  assert.strictEqual(bKindValue('whatever', SHEETS), '');
  assert.deepStrictEqual(bHeaderKeys(['Type', 'Customer', 'Qty']), ['kind', 'customer', 'quantity']);
});

const C = (o = {}) => ({errors: [], warns: [], fill: {}, ...o});
const S = (o = {}) => ({errors: [], warns: [], missing: [], filled: {}, template: null, data_sheet: null, ...o});
test('before the server answers, the quick check is shown', () => {
  assert.strictEqual(batchMerge(null, null), null);
  const r = batchMerge(C({errors: [{k: 'customer', msg: 'Customer is required'}]}), null);
  assert.deepStrictEqual(r.errors, [{k: 'customer', msg: 'Customer is required'}]);
  assert.deepStrictEqual(r.info, []);
});
test('server errors say which box they are about', () => {
  const r = batchMerge(C(), S({errors: ['Type isn\'t one of the choices', 'This type has no UPC. Clear the UPC, or choose UPC item',
    'The GO2 database is only for customer GO2', 'Same ticket as row 1', 'A start serial needs a UPC', 'Material must be one of Paper, BOPP']}));
  assert.deepStrictEqual(r.errors.map(e => e.k), ['kind', 'upc', 'customer', 'job_ticket', 'start_serial', 'material']);
  assert.deepStrictEqual(r.blanks, []);
});
test('blank fields, data sheet, template and fills', () => {
  const r = batchMerge(C({warns: [{k: 'label_size', msg: 'Stock list says X is 2 x 1, Dogbone'}]}),
    S({missing: ['Ticket', 'Label size / inlay', 'Template'], data_sheet: 'CDO: serial + EPC', warns: ['Item code 1-X isn\'t on the stock list, so its label size and inlay aren\'t filled in'],
      filled: {overage_pct: {value: '2', from: 'the default in Settings'}}}));
  assert.deepStrictEqual(r.blanks, ['job_ticket', 'label_size', 'inlay_type']);
  assert.deepStrictEqual(r.warns.map(w => w.k), ['label_size', 'part_number']);
  assert.deepStrictEqual(r.info, ['Special, CDO data sheet', 'Blank: Ticket, Label size / inlay, Template']);
  assert.strictEqual(r.filled.overage_pct.value, '2');
  assert.deepStrictEqual(batchMerge(C(), S({template: {name: 'Acme.btw'}})).info, ['Template Acme.btw', 'Ready']);
});
test('once the server answers, its errors replace the quick check (it knows what it fills in)', () => {
  const r = batchMerge(C({errors: [{k: 'customer', msg: 'Customer is required'}]}), S({filled: {customer: {value: 'Acme', from: 'last job'}}}));
  assert.deepStrictEqual(r.errors, []);
  assert.deepStrictEqual(r.info, ['Ready']);
});
