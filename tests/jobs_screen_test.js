// Tests for the Jobs screen side tab choice (templates/index.html).
const test = require('node:test');
const assert = require('node:assert');
const fs = require('node:fs');
const path = require('node:path');

const html = fs.readFileSync(path.join(__dirname, '..', 'templates', 'index.html'), 'utf8');
const m = html.match(/\/\* jobs-screen-logic:start \*\/([\s\S]*?)\/\* jobs-screen-logic:end \*\//);
assert.ok(m, 'jobs-screen-logic markers not found in templates/index.html');
const {jsSideTab} = new Function(m[1] + '; return {jsSideTab};')();

test('a saved tab is kept', () => {
  assert.strictEqual(jsSideTab('activity'), 'activity');
  assert.strictEqual(jsSideTab('priority'), 'priority');
});
test('nothing saved or a bad value falls back to Priority', () => {
  assert.strictEqual(jsSideTab(null), 'priority');
  assert.strictEqual(jsSideTab(''), 'priority');
  assert.strictEqual(jsSideTab('bogus'), 'priority');
});
