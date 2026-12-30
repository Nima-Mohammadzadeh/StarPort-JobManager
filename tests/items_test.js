// Tests for customers' item lists on the page (static/items.js): reading the columns, finding an item, filling in New job.
const test = require('node:test');
const assert = require('node:assert');
const fs = require('node:fs');
const path = require('node:path');

const js = fs.readFileSync(path.join(__dirname, '..', 'static', 'items.js'), 'utf8');
const m = js.match(/\/\* items-logic:start[^\n]*\n([\s\S]*?)\/\* items-logic:end \*\//);
assert.ok(m, 'items-logic markers not found in static/items.js');
const {ciKey, ciFind, ciSame, ciFill, ciOption, ciLines, ciProblem} = new Function(m[1] + '; return {ciKey, ciFind, ciSame, ciFill, ciOption, ciLines, ciProblem};')();

const tag = {upc: '614141007349', description: 'Hang tag, blue', label_size: '2 x 3', inlay: 'Dogbone', part_number: '', template: '', proof: ''};
const none = {title: '', size: '', inlay: '', part: ''};

test('an item is found by its UPC, and a case of it is recognised', () => {
  assert.strictEqual(ciFind([tag], '614141007349').item, tag);
  assert.strictEqual(ciFind([tag], '614141007356').item, null);
  assert.strictEqual(ciFind([tag], '10614141007346').inCase, tag);
  assert.deepStrictEqual(ciFind([tag], '10614141007353'), {item: null, inCase: null});
  assert.strictEqual(ciKey('0 12345-678905'), '12345678905');
  assert.strictEqual(ciKey('12345'), '');
});
test('the same size and inlay written two ways', () => {
  assert.ok(ciSame('2" x 1"', '2 X 1.0') && ciSame('.5 x 1', '0.50 x 1') && ciSame('dogbone', 'Dogbone'));
  assert.ok(!ciSame('2 x 1', '1 x 2') && !ciSame('2 x 1', '2 x 10'));
});
test('a typed UPC fills only blank fields and says what differs', () => {
  assert.deepStrictEqual(ciFill(tag, {...none, size: '4 x 6'}, {}, false), {set: {title: 'Hang tag, blue', inlay: 'Dogbone'}, differs: ['size']});
});
test('a picked item replaces what is there', () => {
  assert.deepStrictEqual(ciFill(tag, {...none, size: '4 x 6', title: 'x'}, {}, true).set, {title: 'Hang tag, blue', size: '2 x 3', inlay: 'Dogbone'});
});
test("another item takes out what the app filled in, never what a person typed", () => {
  const cur = {title: 'Hang tag, blue', size: '2 x 3', inlay: 'Mine', part: '106-STK006E'}, ours = {title: ['Hang tag, blue'], size: ['2 x 3'], part: ['106-STK006E']};
  assert.deepStrictEqual(ciFill({...tag, description: 'Shelf label', label_size: '', inlay: ''}, cur, ours, true).set, {title: 'Shelf label', size: '', part: ''});
  assert.deepStrictEqual(ciFill(null, cur, ours, false).set, {title: '', size: '', part: ''});
});
test('lines and columns of a file', () => {
  const table = [['Report', '', ''], ['UPC', 'Name', 'Size'], ['614141007349', 'Hang tag', ''], ['', '', 'x']];
  assert.deepStrictEqual(ciLines(table, 1, {upc: 0, description: 1}), [{upc: '614141007349', description: 'Hang tag'}]);
  assert.match(ciProblem({description: 1}), /UPC/);
  assert.match(ciProblem({upc: 0}), /at least one/);
  assert.match(ciProblem({upc: 0, inlay: 1, template: 1}), /Inlay and Template use the same column/);
  assert.strictEqual(ciProblem({upc: 0, proof: 1}), '');
  assert.strictEqual(ciOption({upc: '1', description: ''}), 'No description · 1');
});
