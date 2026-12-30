// What Settings, This PC says about the address that stays the same (templates/index.html).
const test = require('node:test');
const assert = require('node:assert');
const fs = require('node:fs');
const path = require('node:path');

const html = fs.readFileSync(path.join(__dirname, '..', 'templates', 'index.html'), 'utf8');
const m = html.match(/\/\* address-logic:start[^\n]*\n([\s\S]*?)\/\* address-logic:end \*\//);
assert.ok(m, 'address-logic markers not found in templates/index.html');
const {addressState} = new Function(m[1] + '; return {addressState};')();
const NAME = 'http://encoding-pc:5050', word = (here, opens) => addressState(NAME, here, opens)[1];

test('a window already on the name has nothing to change', () => {
  assert.strictEqual(word('http://encoding-pc:5050/#settings', null), 'In use');
});
test('the host PC is not told the name works everywhere', () => {
  assert.strictEqual(word('http://localhost:5050/', true), 'Host PC');
});
test('a PC on the IP address is told what its own check found', () => {
  assert.strictEqual(word('http://10.0.0.5:5050/', null), 'Checking');
  assert.strictEqual(word('http://10.0.0.5:5050/', true), 'Works on this PC');
  assert.strictEqual(word('http://10.0.0.5:5050/', false), "Didn't open from here");
});
