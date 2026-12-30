// The data file beside the approved proof (static/proofs/data-check.js).
const test = require('node:test');
const assert = require('node:assert');
const {band, line, table} = require('../static/proofs/data-check.js');

const c = o => ({state: 'different', title: 'The data file does not match the approved proof', text: 'Different: Filter', key: 'k', asks: true, ok: null, proof: 'PF-1 (v1)',
  files: ['a.xlsx'], lines: [{name: 'Filter', proof: '2', file: '1', same: false, note: ''}, {name: 'First tag', proof: '30A', file: '30B', same: null, note: 'An earlier <order>'}], ...o});

test('the band shows only while someone still has to look', () => {
  assert.strictEqual(band(null, 1), ''); assert.strictEqual(band(undefined, 1), '');
  assert.strictEqual(band(c({asks: false}), 1), '');
  assert.match(band(c(), 7), /dataCheckOpen\(7\)/); assert.match(band(c(), 7), /Different: Filter\./);
});
test('a proof that is only a PDF never reads as passed', () => {
  const h = line(c({state: 'pdf', title: 'Data not compared with the proof', text: 'Only a PDF', key: null, asks: false, lines: []}), 1);
  assert.match(h, /^<p class="sub">Data not compared/); assert.ok(!h.includes('button'));
});
test('the Proof section says who accepted the difference', () => {
  assert.match(line(c({asks: false, ok: {by: 'Sam', at: ''}}), 1), /Sam said the data is right\./);
  assert.match(line(c({state: 'same', title: 'Data matches the approved proof', text: '1,020 rows checked', asks: false}), 1), /^<p class="ok">Data matches the approved proof, 1,020 rows checked\.<\/p>/);
});
test('the table marks each line and escapes what the file says', () => {
  const h = table(c({lines: [...c().lines, {name: 'UPC', proof: '1', file: '<b>', same: true, note: ''}]}));
  assert.match(h, />Different</); assert.match(h, />Not compared</); assert.match(h, />Same</);
  assert.ok(h.includes('&lt;b&gt;') && h.includes('An earlier &lt;order&gt;'));
  assert.match(table(c({lines: [], text: 'It is open in Excel'})), /It is open in Excel/);
});
