// Something's wrong at the printer (static/trouble.js, trouble-logic block).
const test = require('node:test');
const assert = require('node:assert');
const fs = require('node:fs');
const path = require('node:path');

const m = fs.readFileSync(path.join(__dirname, '..', 'static', 'trouble.js'), 'utf8').match(/\/\* trouble-logic:start \*\/([\s\S]*?)\/\* trouble-logic:end \*\//);
const {trNext, trGroups, trOpenOn, trGuess, trEndNeeds, trForLog} = new Function(m[1] + '; return {trNext, trGroups, trOpenOn, trGuess, trEndNeeds, trForLog};')();
const fault = {steps: ['a', 'b', 'c']};

test('steps come one at a time, and running out means the lead', () => {
  assert.strictEqual(trNext(fault, []), 0);
  assert.strictEqual(trNext(fault, ['a', 'from another fault']), 1);
  assert.strictEqual(trNext(fault, ['c', 'a', 'b']), -1);
});
test('faults keep their order inside their group', () => {
  assert.deepStrictEqual(trGroups([{group: 'X', k: 1}, {group: 'Y', k: 2}, {group: 'X', k: 3}]).map(([g, f]) => [g, f.map(x => x.k)]), [['X', [1, 3]], ['Y', [2]]]);
});
test('only a problem that has not ended counts as open on its roll', () => {
  const ps = [{roll_number: 4, ended_at: 'x'}, {roll_number: 4, ended_at: null, id: 2}];
  assert.strictEqual(trOpenOn(ps, 4).id, 2);
  assert.strictEqual(trOpenOn(ps, 5), null);
  assert.strictEqual(trOpenOn(undefined, 5), null);
});
test('ending one that went to the lead needs the name of who approved', () => {
  assert.match(trEndNeeds({result: 'open'}, {fix: ' ', approved_by: ''}), /what fixed it/);
  assert.strictEqual(trEndNeeds({result: 'open'}, {fix: 'x', approved_by: ''}), '');
  assert.match(trEndNeeds({result: 'lead'}, {fix: 'x', approved_by: ' '}), /Encoding Lead/);
  assert.strictEqual(trGuess({result: 'open', checks: ['a', 'b']}), 'b');
  assert.strictEqual(trGuess({result: 'lead', checks: ['a']}), '');
});
test('a quality problem starts with what was saved here', () => {
  assert.deepStrictEqual(trForLog({id: 12, job_id: 3, roll_number: 4, what: 'RFID VOID', message: 'MAX RETRY', printer: 'P1', fix: null}),
    {job_id: 3, rolls: '4', what: 'RFID VOID: MAX RETRY (P1)', cause: '', fix: '', ref: 'fault:12'});
});
