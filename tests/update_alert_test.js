// Tests for the update alert on the desktop screens (templates/index.html).
const test = require('node:test');
const assert = require('node:assert');
const fs = require('node:fs');
const path = require('node:path');

const html = fs.readFileSync(path.join(__dirname, '..', 'templates', 'index.html'), 'utf8');
const m = html.match(/\/\* update-logic:start \*\/([\s\S]*?)\/\* update-logic:end \*\//);
assert.ok(m, 'update-logic markers not found in templates/index.html');
const alertHtml = new Function(m[1] + '; return updateAlertHtml;')();
const esc = s => String(s).replace(/&/g, '&amp;').replace(/</g, '&lt;');

test('nothing is shown when the app is up to date', () => {
  assert.strictEqual(alertHtml('3.11.0', null, '3.11.0', esc), '');
  assert.strictEqual(alertHtml(undefined, undefined, '3.11.0', esc), '');
});
test('a newer version says what to do and what is new', () => {
  const h = alertHtml('3.11.0', {version: '3.12.0', notes: ['Faster <Archive>']}, '3.11.0', esc);
  assert.ok(h.includes('Update required: Job Manager 3.12.0') && h.includes('update.bat'));
  assert.ok(h.includes('Faster &lt;Archive>') && !h.includes('<Archive>'));
});
test('a page left open over an update asks to reload instead', () => {
  const h = alertHtml('3.12.0', {version: '3.13.0', notes: []}, '3.11.0', esc);
  assert.ok(h.includes('updated to 3.12.0') && h.includes('Reload') && !h.includes('update.bat'));
});
test('only the host PC gets the Update now button', () => {
  const update = {version: '3.12.0', notes: []};
  const host = alertHtml('3.11.0', update, '3.11.0', esc, true);
  assert.ok(host.includes('Update now') && host.includes('runUpdate(this)') && !host.includes('update.bat'));
  assert.ok(!alertHtml('3.11.0', update, '3.11.0', esc, false).includes('Update now'));
});
test('another PC gets a password box when the host has a password', () => {
  const h = alertHtml('3.11.0', {version: '3.12.0', notes: []}, '3.11.0', esc, 'password');
  assert.ok(h.includes('type="password"') && h.includes('runUpdate(') && h.includes('Update now'));
});
