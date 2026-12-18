// Tests for the New job window logic (templates/index.html): required fields, template folder, name list.
const test = require('node:test');
const assert = require('node:assert');
const fs = require('node:fs');
const path = require('node:path');

const html = fs.readFileSync(path.join(__dirname, '..', 'templates', 'index.html'), 'utf8');
const m = html.match(/\/\* new-job-logic:start \*\/([\s\S]*?)\/\* new-job-logic:end \*\//);
assert.ok(m, 'new-job-logic markers not found in templates/index.html');
const {njProblems, njAttention, tplWhere, njNames, stockFor, stockFill} = new Function(m[1] + '; return {njProblems, njAttention, tplWhere, njNames, stockFor, stockFill};')();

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

test('name list: this PC first, then the saved names, then recent ones, no repeats', () => {
  assert.deepStrictEqual(njNames('Priya', ['Sam', ' priya ', 'Dana', ''], ['dana', 'Lee', null]), ['Priya', 'Sam', 'Dana', 'Lee']);
  assert.deepStrictEqual(njNames('', ['Sam'], []), ['Sam']);
  assert.deepStrictEqual(njNames('', [], []), []);
});

test('a missing name asks to pick one', () => {
  const p = njProblems({type: 'special', customer: 'a', title: 'b', by: '', upc: '', qty: '', sheet: ''});
  assert.deepStrictEqual(p, [{field: 'by', label: 'Your name', msg: 'Pick your name'}]);
});

const STOCK = [{part: '106-STK006E', size: '1.764 x 0.7188', inlay: 'EOS-241-M730'}, {part: '106-STK052E', size: '1.85 x 0.91', inlay: 'EOS-261-M830'}];
test('a stock part number is found whatever the case or spacing', () => {
  assert.deepStrictEqual(stockFor(' 106-stk006e ', STOCK), STOCK[0]);
  assert.strictEqual(stockFor('106-STK006', STOCK), null);
  assert.strictEqual(stockFor('', STOCK), null);
});

test('stock fills size and inlay, but never over something typed by hand', () => {
  // empty fields are filled
  assert.deepStrictEqual(stockFill(STOCK[0], {size: '', inlay: ''}, null), {size: '1.764 x 0.7188', inlay: 'EOS-241-M730'});
  // values the last stock item put there are replaced when the part changes
  assert.deepStrictEqual(stockFill(STOCK[1], {size: '1.764 x 0.7188', inlay: 'EOS-241-M730'}, STOCK[0]), {size: '1.85 x 0.91', inlay: 'EOS-261-M830'});
  // a hand-typed size stays; the empty inlay is still filled
  assert.deepStrictEqual(stockFill(STOCK[0], {size: '2 x 1', inlay: ''}, null), {size: '2 x 1', inlay: 'EOS-241-M730'});
  // a part that is not stock changes nothing
  assert.deepStrictEqual(stockFill(null, {size: '2 x 1', inlay: 'Dogbone'}, STOCK[0]), {size: '2 x 1', inlay: 'Dogbone'});
});
