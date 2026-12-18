// Tests for choosing the Tools / Settings section from the saved choice (templates/index.html).
const test = require('node:test');
const assert = require('node:assert');
const fs = require('node:fs');
const path = require('node:path');

const html = fs.readFileSync(path.join(__dirname, '..', 'templates', 'index.html'), 'utf8');
const m = html.match(/\/\* sections-logic:start \*\/([\s\S]*?)\/\* sections-logic:end \*\//);
assert.ok(m, 'sections-logic markers not found in templates/index.html');
const {pickSection} = new Function(m[1] + '; return {pickSection};')();
const TOOLS = ['roll', 'db', 'serial'];

test('a saved section that exists is kept', () => {
  assert.strictEqual(pickSection('db', TOOLS, 'roll'), 'db');
});
test('nothing saved or an unknown section falls back', () => {
  assert.strictEqual(pickSection(null, TOOLS, 'roll'), 'roll');
  assert.strictEqual(pickSection('', TOOLS, 'roll'), 'roll');
  assert.strictEqual(pickSection('bogus', TOOLS, 'roll'), 'roll');
});
test('the old Backup schedule section opens Backups', () => {
  assert.strictEqual(pickSection('backup', ['data', 'printers'], 'data'), 'data');
});
