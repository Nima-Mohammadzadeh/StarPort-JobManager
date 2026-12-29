// Tests for the UPC and GTIN-14 check on the page (templates/index.html, upc-logic block).
const test = require('node:test');
const assert = require('node:assert');
const fs = require('node:fs');
const path = require('node:path');

const html = fs.readFileSync(path.join(__dirname, '..', 'templates', 'index.html'), 'utf8');
const m = html.match(/\/\* upc-logic:start[^\n]*\n([\s\S]*?)\/\* upc-logic:end \*\//);
assert.ok(m, 'upc-logic markers not found in templates/index.html');
const {upcProblem, upcFix, usualFilter} = new Function(m[1] + '; return {upcProblem, upcFix, usualFilter};')();

test('a 12-digit UPC and a 14-digit case GTIN are fine', () => {
  for (const u of ['', '719195001340', '012345678905', '10073286654790']) assert.strictEqual(upcProblem(u), null, u);
});
test('anything else says what is wrong', () => {
  assert.match(upcProblem('7191950013'), /10 of 12/);
  assert.match(upcProblem('1007328665479'), /13 digits/);
  assert.match(upcProblem('719195001341'), /should be 0/);
  assert.match(upcProblem('10073286654791'), /should be 0/);
  assert.match(upcProblem('00719195001340'), /00 in front/);
  assert.match(upcProblem('12a'), /Digits/);
});
test('the offered fix is right', () => {
  assert.strictEqual(upcFix('719195001341'), '719195001340');
  assert.strictEqual(upcFix('10073286654791'), '10073286654790');
  assert.strictEqual(upcFix('00719195001340'), '719195001340');
});
test('the usual EPC filter value is 2 for a case GTIN, else 1', () => {
  assert.strictEqual(usualFilter('10073286654790'), 2);
  for (const u of ['', '719195001340', '1007328665479', '04006381333931']) assert.strictEqual(usualFilter(u), 1, u);
});
