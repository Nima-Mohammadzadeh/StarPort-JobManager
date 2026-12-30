// Tests for the window that shows what is in a data file (templates/index.html, look-logic).
const test = require('node:test');
const assert = require('node:assert');
const fs = require('node:fs');
const path = require('node:path');

const html = fs.readFileSync(path.join(__dirname, '..', 'templates', 'index.html'), 'utf8');
const m = html.match(/\/\* look-logic:start \*\/([\s\S]*?)\/\* look-logic:end \*\//);
assert.ok(m, 'look-logic markers not found in templates/index.html');
const esc = s => String(s).replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/"/g, '&quot;');
const {canLook, lookSerials, lookHtml} = new Function('fmt', 'esc', m[1] + '; return {canLook, lookSerials, lookHtml};')(n => Number(n).toLocaleString('en-US'), esc);

test('only data files in the Data folder open in the window', () => {
  assert.ok(canLook({folder: 'Data', name: '0123_DB1.XLSX'}));
  assert.ok(canLook({folder: 'Data', name: 'customer.csv'}));
  assert.ok(!canLook({folder: 'Data', name: 'notes.pdf'}));
  assert.ok(!canLook({folder: 'Data', name: '~copy.xlsx'}));
  assert.ok(!canLook({folder: 'Proof', name: 'list.xlsx'}));
});

test('serials in words', () => {
  assert.deepStrictEqual(lookSerials({serials: null}), {text: 'No serial column', note: ''});
  assert.deepStrictEqual(lookSerials({serials: {first: '1', last: '5,000', in_order: true, blank: 0}}), {text: '1 – 5,000', note: ''});
  assert.strictEqual(lookSerials({serials: {first: '7', last: '7', in_order: true, blank: 0}}).text, '7');
  assert.match(lookSerials({serials: {first: '1', last: '9', in_order: false, blank: 0}}).note, /one by one/);
  assert.match(lookSerials({serials: {first: '1', last: '9', in_order: false, blank: 1}}).note, /^1 row has no serial/);
});

test('the rows left out are counted, and what is in the file is escaped', () => {
  const d = {header: ['Serial', ''], rows: 5000, more_columns: 0, saved: '', serials: null,
    first: [[1, ['1', '<img>']]], last: [[5000, ['5000']]]};
  const h = lookHtml(d);
  assert.match(h, /… 4,998 more rows …/); assert.match(h, /Column 2/); assert.ok(!h.includes('<img>'));
  assert.ok(!lookHtml({...d, rows: 2}).includes('more row'));
  assert.match(lookHtml({...d, rows: 0, first: [], last: []}), /no rows/);
});
