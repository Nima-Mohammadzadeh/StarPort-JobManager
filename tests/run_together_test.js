// The wording of Run together (static/run-together.js).
const test = require('node:test');
const assert = require('node:assert');
const fs = require('node:fs');
const path = require('node:path');

const js = fs.readFileSync(path.join(__dirname, '..', 'static', 'run-together.js'), 'utf8');
const m = js.match(/\/\* run-together-logic:start \*\/([\s\S]*?)\/\* run-together-logic:end \*\//);
const {rtMove, rtSaves, rtPassed} = new Function(m[1] + '; return {rtMove, rtSaves, rtPassed};')();

test('each job says where it goes', () => {
  assert.strictEqual(rtMove({rank: 1, new_rank: 1}), 'stays #1');
  assert.strictEqual(rtMove({rank: 4, new_rank: 2}), '#4 to #2');
  assert.strictEqual(rtMove({rank: null, new_rank: 3}), 'new, #3');
});
test('what it saves', () => {
  assert.strictEqual(rtSaves(1), 'Saves 1 printer changeover.');
  assert.strictEqual(rtSaves(2), 'Saves 2 printer changeovers.');
});
test('which jobs it goes ahead of', () => {
  assert.strictEqual(rtPassed([]), '');
  assert.strictEqual(rtPassed(['1']), " Goes ahead of 1. It isn't due sooner.");
  assert.strictEqual(rtPassed(['1', '2', '3', '4', '5']), ' Goes ahead of 1, 2, 3 and 2 more. None of them is due sooner.');
});
