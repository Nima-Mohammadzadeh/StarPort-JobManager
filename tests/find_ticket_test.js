// Ctrl+K: what was typed, which job it means and what can be done with it (templates/_find_ticket.html).
const test = require('node:test');
const assert = require('node:assert');
const fs = require('node:fs');
const path = require('node:path');

const html = fs.readFileSync(path.join(__dirname, '..', 'templates', '_find_ticket.html'), 'utf8');
const m = html.match(/\/\* find-ticket-logic:start \*\/([\s\S]*?)\/\* find-ticket-logic:end \*\//);
assert.ok(m, 'find-ticket-logic markers not found in templates/_find_ticket.html');
const {kfSplit, kfExact, kfSort, kfActions} = new Function(m[1] + '; return {kfSplit, kfExact, kfSort, kfActions};')();
const labels = (j, roll) => kfActions(j, roll).map(a => a.label);

test('a roll can be named after the ticket', () => {
  for (const q of ['40133 4', ' 40133  r4 ', '40133 roll 4', '40133 Roll #4', '40133 r 4'])
    assert.deepStrictEqual(kfSplit(q), {ticket: '40133', roll: 4}, q);
  for (const q of ['40133', '40133 ', '', 'Acme Apparel', '40133 0', '40133 roll', '4 rolls left'])
    assert.strictEqual(kfSplit(q), null, q);
});
test('only the whole ticket or job number is an exact match', () => {
  const jobs = [{id: 1, job_ticket: '140133'}, {id: 2, job_ticket: ' 40133 '}, {id: 3, job_ticket: null, job_number: 'JOB-0007'}];
  assert.deepStrictEqual(kfExact(jobs, '40133').map(j => j.id), [2]);
  assert.deepStrictEqual(kfExact(jobs, 'job-0007').map(j => j.id), [3]);
  assert.deepStrictEqual(kfExact(jobs, '4013'), []);
  assert.deepStrictEqual(kfExact(jobs, ' '), []);
});
test('a cancelled job counts only when it is the only one', () => {
  const old = {id: 1, job_ticket: '40133', status: 'Cancelled'}, now = {id: 2, job_ticket: '40133', status: 'Pending'};
  assert.deepStrictEqual(kfExact([old, now], '40133').map(j => j.id), [2]);
  assert.deepStrictEqual(kfExact([old], '40133').map(j => j.id), [1]);
});
test('two open jobs on one ticket are both kept, so the person picks', () => {
  assert.strictEqual(kfExact([{job_ticket: '7', status: 'Pending'}, {job_ticket: '7', status: 'On Hold'}], '7').length, 2);
});
test('tickets that start with the typed text come first', () => {
  const jobs = [{id: 1, job_ticket: '14013'}, {id: 2, job_ticket: '40133'}, {id: 3, job_ticket: ''}, {id: 4, job_ticket: '40139'}];
  assert.deepStrictEqual(kfSort(jobs, '4013').map(j => j.id), [2, 4, 1, 3]);
});

const running = {status: 'In Progress', roll_total: 12, roll_done: 8, roll_running_nos: '10,9', roll_paused_nos: '3'};
test('a running job: open it first, then its rolls, hold and roll sheet', () => {
  assert.deepStrictEqual(labels(running), ['Open job', 'Roll tracking', 'Go to roll 9', 'Go to roll 10', 'Go to roll 3', 'Put on hold', 'Print roll sheet']);
  assert.strictEqual(kfActions(running)[1].what, '8 of 12 rolls done');
});
test('a named roll is first, and is not listed twice', () => {
  assert.deepStrictEqual(labels(running, 9), ['Go to roll 9', 'Open job', 'Roll tracking', 'Go to roll 10', 'Go to roll 3', 'Put on hold', 'Print roll sheet']);
});
test('Enter never changes anything by itself: the first action only opens something', () => {
  for (const status of ['Pending', 'In Progress', 'On Hold', 'Complete', 'Cancelled'])
    for (const roll of [undefined, 2]) for (const roll_total of [0, 5])
      assert.ok(['open', 'roll'].includes(kfActions({status, roll_total}, roll)[0].key));
});
test('hold and resume follow the status', () => {
  assert.ok(labels({status: 'Pending'}).includes('Put on hold'));
  assert.deepStrictEqual(labels({status: 'On Hold'}), ['Open job', 'Resume job']);
  assert.deepStrictEqual(labels({status: 'Complete'}), ['Open job']);
  assert.deepStrictEqual(labels({status: 'Cancelled'}), ['Open job']);
});
test('an archived job can be opened and printed, not held', () => {
  assert.deepStrictEqual(labels({status: 'On Hold', archived_at: '2026-12-01', roll_total: 2}), ['Open job', 'Roll tracking', 'Print roll sheet']);
});
test('a job with no rolls has no roll actions, even when a roll is named', () => {
  assert.deepStrictEqual(labels({status: 'Pending', roll_total: 0}, 4), ['Open job', 'Put on hold']);
});
