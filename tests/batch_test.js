// Tests for Batch add's paste parsing and row checks (templates/index.html, batch-logic block).
const test = require('node:test');
const assert = require('node:assert');
const fs = require('node:fs');
const path = require('node:path');

const html = fs.readFileSync(path.join(__dirname, '..', 'templates', 'index.html'), 'utf8');
const m = html.match(/\/\* batch-logic:start \*\/([\s\S]*?)\/\* batch-logic:end \*\//);
assert.ok(m, 'batch-logic markers not found in templates/index.html');
const L = new Function(m[1] + '; return {BCOLS, batchSplit, batchHeader, batchDate, batchValues, batchCheck, batchSummary};')();
const upcProblem = u => (!u || /^\d{12}$/.test(u) ? null : 'Digits only');
const row = o => ({customer: 'Acme', title: 'Tag', ...o});
const check = (rows, ctx = {}) => L.batchCheck(rows, {upcProblem, ...ctx});

test('columns keep the order spreadsheets are laid out in; new ones are last', () => {
  assert.deepStrictEqual(L.BCOLS.map(c => c.k).slice(0, 13), ['job_ticket', 'customer', 'title', 'label_size', 'inlay_type', 'part_number',
    'po_number', 'upc', 'quantity', 'lpr', 'qty_db', 'overage_pct', 'ribbon']);
  assert.deepStrictEqual(L.BCOLS.map(c => c.k).slice(13), ['due_date', 'notes', 'epc_filter']);
});
test('paste: tabs, Windows line ends, blank lines and quoted cells', () => {
  assert.deepStrictEqual(L.batchSplit('a\tb\r\n\r\nc\t d \r\n'), [['a', 'b'], ['c', 'd']]);
  assert.deepStrictEqual(L.batchSplit('1\t"two\nlines"\t"say ""hi"""\n2\tx'), [['1', 'two lines', 'say "hi"'], ['2', 'x']]);
  assert.deepStrictEqual(L.batchSplit('a\t\tc'), [['a', '', 'c']]);
});
test('a header row says which column each cell goes in, in any order', () => {
  assert.deepStrictEqual(L.batchHeader(['Customer', 'Ticket', 'Qty']), ['customer', 'job_ticket', 'quantity']);
  assert.deepStrictEqual(L.batchHeader(['Job ticket #', 'SHIP TO', '', 'Label  size:']), ['job_ticket', null, null, 'label_size']);
  assert.deepStrictEqual(L.batchHeader(['Item', 'Description', 'UPC']), ['title', null, 'upc'], 'two names for one column: the first wins');
  assert.deepStrictEqual(L.batchHeader(L.BCOLS.map(c => c.label)), L.BCOLS.map(c => c.k), 'every column by its own label');
});
test('another grid can use its own column names, and one column when it asks for that', () => {
  const names = {item: ['sku'], upc: ['upc']};
  assert.deepStrictEqual(L.batchHeader(['UPC', 'SKU'], names), ['upc', 'item']);
  assert.deepStrictEqual([L.batchHeader(['UPC'], names, 1), L.batchHeader(['UPC'], names)], [['upc'], null]);
});
test('a data row is not a header', () => {
  assert.strictEqual(L.batchHeader(['50001', 'Acme', 'Tag', '012345678905']), null);
  assert.strictEqual(L.batchHeader(['Customer', 'Item', '012345678905']), null);
  assert.strictEqual(L.batchHeader(['Item', 'Acme']), null);
});
test('a customer with its own data sheet is told it gets one, and needs a quantity', () => {
  const sheets = [{key: 'go2_rand', customer: 'GO2'}], one = o => check([row(o)], {sheets})[0];
  assert.deepStrictEqual(one({customer: 'go2'}).errors.map(e => e.k), ['quantity']);
  assert.match(one({customer: 'go2', quantity: '10'}).warns[0].msg, /GO2 data sheet/);
  assert.deepStrictEqual(one({customer: 'GO2', quantity: '10', upc: '012345678905'}).warns, []);
  assert.deepStrictEqual(one({}).warns, []);
});
test('the EPC filter is 0 to 7, blank for the usual one, and only for a UPC', () => {
  const one = o => check([row({upc: '012345678905', quantity: '10', ...o})])[0];
  for (const f of ['', '0', '2', '7']) assert.deepStrictEqual([one({epc_filter: f}).errors, one({epc_filter: f}).warns], [[], []]);
  for (const f of ['8', '-', 'x']) assert.deepStrictEqual(one({epc_filter: f}).errors.map(e => e.k), ['epc_filter']);
  assert.deepStrictEqual(one({epc_filter: '2', upc: ''}).warns.map(e => e.k), ['epc_filter']);
  assert.strictEqual(L.batchValues({epc_filter: '0'}).epc_filter, '0');
});
test('due dates from Excel become ISO; nonsense is refused', () => {
  assert.strictEqual(L.batchDate(''), '');
  assert.strictEqual(L.batchDate('2026-12-31'), '2026-12-31');
  assert.strictEqual(L.batchDate('1/5/2027'), '2027-01-05');
  assert.strictEqual(L.batchDate('01-05-27'), '2027-01-05');
  assert.strictEqual(L.batchDate('2/30/2027'), null);
  assert.strictEqual(L.batchDate('next week'), null);
});
test('values sent: commas and % stripped, date as ISO', () => {
  const v = L.batchValues({quantity: '5,000', overage_pct: '2%', due_date: '12/31/2026', customer: 'Acme'});
  assert.strictEqual(v.quantity, '5000'); assert.strictEqual(v.overage_pct, '2'); assert.strictEqual(v.due_date, '2026-12-31');
  assert.strictEqual(v.customer, 'Acme'); assert.strictEqual(v.notes, '');
});
test('required fields, UPC and numbers', () => {
  const [a, b, blank] = check([{upc: '123'}, row({upc: '012345678905', quantity: 'abc', lpr: '0', overage_pct: '120', qty_db: '1,000'}), null]);
  assert.deepStrictEqual(a.errors.map(x => x.k), ['customer', 'title', 'upc', 'quantity']);
  assert.deepStrictEqual(b.errors.map(x => x.k), ['quantity', 'lpr', 'overage_pct']);
  assert.strictEqual(blank, null);
  assert.deepStrictEqual(check([row({upc: '012345678905'})])[0].errors.map(x => x.msg), ['Qty is required when there is a UPC']);
});
test('tickets: repeated in the paste, or already used by a job', () => {
  const r = check([row({job_ticket: '50001'}), null, row({job_ticket: '50001 '.trim()}), row({job_ticket: '40121'})], {existing: {'40121': ['JOB-0001']}});
  assert.strictEqual(r[0].errors.length, 0);
  assert.deepStrictEqual(r[2].errors.map(x => x.msg), ['Ticket 50001 is also on row 1']);
  assert.deepStrictEqual(r[3].errors.map(x => x.msg), ['Ticket 40121 already has JOB-0001']);
});
test('stock item code fills blank size and inlay, warns on a typed difference, and undoes its own fill', () => {
  const stock = [{part: '106-STK006E', size: '1.764 x 0.7188', inlay: 'EOS-241-M730'}, {part: '106-NEW', size: '', inlay: ''}];
  let r = check([row({part_number: '106-stk006e'})], {stock})[0];
  assert.deepStrictEqual(r.fill, {label_size: '1.764 x 0.7188', inlay_type: 'EOS-241-M730'}); assert.strictEqual(r.warns.length, 0);
  r = check([row({part_number: '106-STK006E', label_size: '2 x 1', inlay_type: 'eos-241-m730'})], {stock})[0];
  assert.deepStrictEqual(r.fill, {}); assert.deepStrictEqual(r.warns.map(x => x.k), ['label_size']);
  r = check([row({part_number: '106-OTHER', label_size: '1.764 x 0.7188', _auto: {label_size: '1.764 x 0.7188'}})], {stock})[0];
  assert.deepStrictEqual(r.fill, {label_size: ''});
  r = check([row({part_number: '106-NEW'})], {stock})[0];
  assert.deepStrictEqual(r.fill, {});
});
test('summary line', () => {
  assert.strictEqual(L.batchSummary(0, 0), '');
  assert.strictEqual(L.batchSummary(3, 0), '3 rows ready');
  assert.strictEqual(L.batchSummary(3, 1), '4 rows, 1 needs fixing');
  assert.strictEqual(L.batchSummary(0, 2), '2 rows, 2 need fixing');
  assert.strictEqual(L.batchSummary(1, 0), '1 row ready');
});
test('a joined customer name is noted, and the sheet of the name in use is picked', () => {
  const [r] = check([{customer: 'CDO Tech', title: 'Tag', quantity: '5'}], {custNow: n => n === 'CDO Tech' ? 'CDO' : n, sheets: [{customer: 'CDO'}]});
  assert.deepStrictEqual(r.errors, []);
  assert.deepStrictEqual(r.warns.map(w => w.k), ['customer', 'upc']);
});
