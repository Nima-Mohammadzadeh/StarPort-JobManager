// Tests for the logic of the RFID calibration box in Roll tracking (static/calibration.js).
const test = require('node:test');
const assert = require('node:assert');
const fs = require('node:fs');
const path = require('node:path');

const src = fs.readFileSync(path.join(__dirname, '..', 'static', 'calibration.js'), 'utf8');
const m = src.match(/\/\* calibration-logic:start \*\/([\s\S]*?)\/\* calibration-logic:end \*\//);
assert.ok(m, 'calibration-logic markers not found in static/calibration.js');
const {calSplit, calFacts} = new Function(m[1] + '; return {calSplit, calFacts};')();
const known = ['Printer 1', 'Printer 2'].map(printer => ({printer, passed: {}, failed: null}));
const names = l => l.map(p => p.printer);

test('the printer in use comes first, once, whatever its case', () => {
  const s = calSplit(known, ['printer 2', 'Printer 2']);
  assert.deepStrictEqual([names(s.mine), names(s.others)], [['Printer 2'], ['Printer 1']]);
});
test('a printer with nothing saved is still named', () => {
  const s = calSplit(known, ['Printer 3']);
  assert.deepStrictEqual(s.mine, [{printer: 'Printer 3', passed: null, failed: null}]);
  assert.strictEqual(s.others.length, 2);
});
test('with no printer picked, everything known shows', () => {
  assert.deepStrictEqual(calSplit(known, []), {mine: known, others: []});
  assert.deepStrictEqual(calSplit([], []), {mine: [], others: []});
});
test('only what was filled in shows', () => {
  assert.deepStrictEqual(calFacts({antenna: 'External', slide: null, position: '0.8', settings: ''}), [['Antenna', 'External'], ['Tag position', '0.8']]);
});
