// Tests for the New job window logic (templates/index.html): required fields, template folder, name list.
const test = require('node:test');
const assert = require('node:assert');
const fs = require('node:fs');
const path = require('node:path');

const html = fs.readFileSync(path.join(__dirname, '..', 'templates', 'index.html'), 'utf8');
const m = html.match(/\/\* new-job-logic:start \*\/([\s\S]*?)\/\* new-job-logic:end \*\//);
assert.ok(m, 'new-job-logic markers not found in templates/index.html');
const {njProblems, njAttention, tplWhere, njNames, comboMatches} = new Function(m[1] + '; return {njProblems, njAttention, tplWhere, njNames, comboMatches};')();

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

test('in-app dropdown: starts-with first, then contains, then the hint text; blank shows all', () => {
  const o = ['Acme Apparel', 'Tops Products', 'Macme', 'Contoso'].map(value => ({value, label: ''}));
  assert.deepStrictEqual(comboMatches(o, 'acme').map(x => x.value), ['Acme Apparel', 'Macme']);
  assert.deepStrictEqual(comboMatches(o, '  ').length, 4);
  assert.deepStrictEqual(comboMatches(o, 'zzz'), []);
  const parts = [{value: '106-STK006E', label: '2 x 1 · EOS-300-M730'}, {value: '106-STK007E', label: ''}];
  assert.deepStrictEqual(comboMatches(parts, 'm730').map(x => x.value), ['106-STK006E']);
  assert.strictEqual(comboMatches(o, '', 2).length, 2);
});

const rib = html.match(/\/\* ribbon-pick:start \*\/([\s\S]*?)\/\* ribbon-pick:end \*\//);
assert.ok(rib, 'ribbon-pick markers not found in templates/index.html');
const {ribbonChoices, ribbonFields, ribbonPicked} = new Function(rib[1] + '; return {ribbonChoices, ribbonFields, ribbonPicked};')();

test('the Ribbon list: the automatic ribbon, each colored one, then Other', () => {
  const blue = {name: 'RL GENIUS CSO RC3 110mmx300m', color: 'Blue'};
  assert.deepStrictEqual(ribbonChoices({code: 'AWXFH', width: '4.33"'}, [blue]).map(c => c.label),
    ['Automatic: AWXFH 4.33"', 'Blue: RL GENIUS CSO RC3 110mmx300m', 'Other (type it)']);
  assert.strictEqual(ribbonChoices({code: 'AXR1', width: null}, [])[0].label, 'Automatic: AXR1');
  assert.strictEqual(ribbonChoices(null, [])[0].label, 'Automatic (from the material)');
});
test('a ribbon choice fills one field only, and the list shows it again', () => {
  assert.deepStrictEqual(ribbonFields('', 'AXR7+'), {color: '', typed: ''});
  assert.deepStrictEqual(ribbonFields('c:H-GLD-80-Z', 'AXR7+'), {color: 'H-GLD-80-Z', typed: ''});
  assert.deepStrictEqual(ribbonFields('other', 'AXR7+'), {color: '', typed: 'AXR7+'});
  assert.deepStrictEqual([ribbonPicked('', '', false), ribbonPicked('H-GLD-80-Z', '', false), ribbonPicked('', 'AXR7+', false), ribbonPicked('', '', true)],
    ['', 'c:H-GLD-80-Z', 'other', 'other']);
});

const over = html.match(/\/\* overage-suggest:start \*\/([\s\S]*?)\/\* overage-suggest:end \*\//);
assert.ok(over, 'overage-suggest markers not found in templates/index.html');
const {overageSay} = new Function(over[1] + '; return {overageSay};')();

test('the overage line offers its number, unless it is already set', () => {
  const s = {jobs: 14, average: 1.8, most: 3.1, overage: 3};
  assert.strictEqual(overageSay(s, 'BOPP 2 x 3', '2').text, "The last 14 BOPP 2 x 3 jobs with every stop's damaged labels counted lost 1.8% on average, 3.1% at most.");
  assert.strictEqual(overageSay(s, 'BOPP 2 x 3', '2').use, 3);
  assert.strictEqual(overageSay(s, 'BOPP 2 x 3', '').use, 3);
  assert.strictEqual(overageSay(s, 'BOPP 2 x 3', '3.0').use, null);
  assert.strictEqual(overageSay(s, 'BOPP 2 x 3', '3.0').tail, '3% covers most of them.');
});
