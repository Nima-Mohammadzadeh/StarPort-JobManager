// The job's main button follows where the job is (templates/index.html, jpNext).
const test = require('node:test');
const assert = require('node:assert');
const fs = require('node:fs');
const path = require('node:path');

const html = fs.readFileSync(path.join(__dirname, '..', 'templates', 'index.html'), 'utf8');
const m = html.match(/\/\* job-next-action:start \*\/([\s\S]*?)\/\* job-next-action:end \*\//);
assert.ok(m, 'job-next-action markers not found in templates/index.html');
const {jpNext} = new Function(m[1] + '; return {jpNext};')();

const R = (...st) => st.map((status, i) => ({roll_number: i + 1, status}));

test('not started: Start job', () => {
  assert.deepStrictEqual(jpNext({status: 'Pending'}, R('pending', 'pending')), {label: 'Start job', kind: 'status', status: 'In Progress'});
});

test('rolls left: Roll tracking, never Mark complete', () => {
  const n = jpNext({status: 'In Progress'}, R('complete', 'complete', 'running', 'pending'));
  assert.strictEqual(n.label, 'Roll tracking'); assert.strictEqual(n.kind, 'track');
  assert.match(n.why, /2 of 4 rolls to do/);
});

test('Pending but a roll already started (another PC): Roll tracking', () => {
  assert.strictEqual(jpNext({status: 'Pending'}, R('running', 'pending')).label, 'Roll tracking');
});

test('every roll done: Mark complete', () => {
  assert.deepStrictEqual(jpNext({status: 'In Progress'}, R('complete', 'verified')), {label: 'Mark complete', kind: 'status', status: 'Complete'});
});

test('database change not cleared keeps Complete off', () => {
  const n = jpNext({status: 'In Progress'}, R('complete'), {clear: false, action: 'Confirm DB2 is loaded on Printer 2.'});
  assert.strictEqual(n.label, 'Roll tracking'); assert.strictEqual(n.why, 'Confirm DB2 is loaded on Printer 2.');
  assert.strictEqual(jpNext({status: 'In Progress'}, R('complete'), {clear: true}).label, 'Mark complete');
});

test('no roll tracker: Start job then Mark complete', () => {
  assert.strictEqual(jpNext({status: 'Pending'}, []).label, 'Start job');
  assert.strictEqual(jpNext({status: 'In Progress'}, []).label, 'Mark complete');
});

test('complete, on hold, cancelled, archived', () => {
  assert.deepStrictEqual(jpNext({status: 'Complete'}, R('complete')).label, 'View completed job');
  assert.deepStrictEqual(jpNext({status: 'On Hold'}, R('running')), {label: 'Resume job', kind: 'status', status: 'In Progress'});
  assert.deepStrictEqual(jpNext({status: 'Cancelled'}, R('pending')), {label: 'Reopen job', kind: 'status', status: 'Pending'});
  assert.strictEqual(jpNext({status: 'Complete', archived_at: '2026-12-01'}, R('complete')), null);
});
