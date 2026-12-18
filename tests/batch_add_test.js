// Tests for the Batch add window logic (templates/index.html): header rows, result text, footer summary.
const test = require('node:test');
const assert = require('node:assert');
const fs = require('node:fs');
const path = require('node:path');

const html = fs.readFileSync(path.join(__dirname, '..', 'templates', 'index.html'), 'utf8');
const m = html.match(/\/\* batch-logic:start \*\/([\s\S]*?)\/\* batch-logic:end \*\//);
assert.ok(m, 'batch-logic markers not found in templates/index.html');
const {BCOLS, BALIASES, bHeaderKeys, bRowText, bSummary, bKindOptions, bKindValue} = new Function(m[1] + '; return {BCOLS, BALIASES, bHeaderKeys, bRowText, bSummary, bKindOptions, bKindValue};')();

test('every column has header names, and every column title is one of them', () => {
  BCOLS.forEach(([k, title]) => {
    assert.ok(BALIASES[k], k);
    assert.ok(BALIASES[k].includes(title.toLowerCase()), `${k}: ${title}`);
  });
});
test('a header row in any order maps to the columns', () => {
  assert.deepStrictEqual(bHeaderKeys(['UPC', 'Qty', 'Job Ticket #', 'Customer', 'Mystery', 'Due Date:']),
    ['upc', 'quantity', 'job_ticket', 'customer', null, 'due_date']);
});
test('a data row is not a header row', () => {
  assert.strictEqual(bHeaderKeys(['40121', 'Acme', 'Shirt', '2 x 1']), null);
  assert.strictEqual(bHeaderKeys(['Size', '012345678905']), null);       // a UPC in the row: data
  assert.strictEqual(bHeaderKeys(['Customer']), null);                   // one match is not enough
});
test('result text', () => {
  assert.deepStrictEqual(bRowText(null), {cls: '', text: ''});
  assert.deepStrictEqual(bRowText({errors: ['Customer is required', 'Item is required'], missing: []}),
    {cls: 'bad', text: 'Customer is required. Item is required.'});
  assert.strictEqual(bRowText({errors: ['UPC: Did you mean 012345678905?', 'Same ticket as row 1'], missing: []}).text,
    'UPC: Did you mean 012345678905? Same ticket as row 1.');
  assert.deepStrictEqual(bRowText({errors: [], missing: ['Ticket', 'Template'], template: null, data_sheet: 'CDO: serial + EPC'}),
    {cls: 'warn', text: 'Ready. Special, CDO data sheet. Blank: Ticket, Template'});
  assert.deepStrictEqual(bRowText({errors: [], missing: [], template: {name: 'Acme.btw'}, data_sheet: null}),
    {cls: 'ok', text: 'Ready. Template Acme.btw'});
});
test('footer summary', () => {
  assert.strictEqual(bSummary(0, 0, 0), '');
  assert.strictEqual(bSummary(3, 0, 0), '3 rows ready');
  assert.strictEqual(bSummary(1, 1, 0), '1 row, 1 need fixing');
  assert.strictEqual(bSummary(4, 1, 2), '4 rows, 1 need fixing, 2 with blank fields');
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
