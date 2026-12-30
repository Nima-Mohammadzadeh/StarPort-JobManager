// Tests for which job pane actions go out front and which go in the ⋯ menu (templates/index.html).
const test = require('node:test');
const assert = require('node:assert');
const fs = require('node:fs');
const path = require('node:path');

const html = fs.readFileSync(path.join(__dirname, '..', 'templates', 'index.html'), 'utf8');
const m = html.match(/\/\* job-pane-actions:start \*\/([\s\S]*?)\/\* job-pane-actions:end \*\//);
assert.ok(m, 'job-pane-actions markers not found in templates/index.html');
const {jpActions} = new Function(m[1] + '; return {jpActions};')();

const R = (...st) => st.map((status, i) => ({roll_number: i + 1, status}));

test('in progress, every roll done: Mark complete', () => {
  assert.deepStrictEqual(jpActions({status: 'In Progress', upc: '0123', folder_path: 'x'}, R('complete', 'verified')), {
    primary: {label: 'Mark complete', status: 'Complete'},
    front: ['roll_tracking', 'open_folder', 'edit'],
    menu: ['hold', 'roll_sheet', 'packing_list', 'job_record', 'add_data', 'priority_add', 'archive', 'set_status', 'delete'],
  });
});

test('rolls left: Roll tracking is the main button, once, and never Mark complete', () => {
  const a = jpActions({status: 'In Progress'}, R('complete', 'running', 'paused', 'pending'));
  assert.deepStrictEqual(a.primary, {label: 'Roll tracking', track: true, why: '3 of 4 rolls left'});
  assert.deepStrictEqual(a.front, ['open_folder', 'edit']);
  assert.strictEqual(jpActions({status: 'Pending'}, R('running', 'pending')).primary.label, 'Roll tracking');
  assert.strictEqual(jpActions({status: 'Pending'}, R('pending')).primary.label, 'Start job');
});

test('no rolls: no Roll tracking button, hold is offered when pending', () => {
  const a = jpActions({status: 'Pending'}, []);
  assert.deepStrictEqual(a.front, ['open_folder', 'edit']);
  assert.strictEqual(a.primary.label, 'Start job');
  assert.ok(a.menu.includes('hold'));
  assert.strictEqual(jpActions({status: 'In Progress'}, []).primary.label, 'Mark complete');
});

test('archived: no status button, no hold or priority, can move back', () => {
  const a = jpActions({status: 'Complete', archived_at: '2026-12-01', upc: '1'}, R('complete'));
  assert.strictEqual(a.primary, null);
  assert.deepStrictEqual(a.menu, ['roll_sheet', 'packing_list', 'job_record', 'unarchive', 'set_status', 'delete']);
});

test('in priority offers remove, not add', () => {
  const a = jpActions({status: 'Pending', priority_rank: 2}, R('pending'));
  assert.ok(a.menu.includes('priority_remove'));
  assert.ok(!a.menu.includes('priority_add'));
});

test('Print proof is offered when the job has a proof PDF', () => {
  assert.deepStrictEqual(jpActions({status: 'Complete', archived_at: '2026-12-01'}, [], true).menu, ['roll_sheet', 'print_proof', 'job_record', 'unarchive', 'set_status', 'delete']);
  assert.ok(!jpActions({status: 'Pending'}, [], false).menu.includes('print_proof'));
});

test('each status label', () => {
  assert.deepStrictEqual(jpActions({status: 'On Hold'}, R('running')).primary, {label: 'Resume job', status: 'In Progress'});
  assert.deepStrictEqual(jpActions({status: 'On Hold', resume_to: 'Pending'}, R('pending')).primary, {label: 'Resume job', status: 'Pending'});
  assert.ok(!jpActions({status: 'On Hold'}, R('running')).menu.includes('hold'));
  const done = jpActions({status: 'Complete'}, R('complete'));
  assert.strictEqual(done.primary.label, 'View completed job'); assert.ok(done.primary.track);
  assert.ok(done.menu.includes('reopen'));
  const noRolls = jpActions({status: 'Complete'}, []);
  assert.deepStrictEqual(noRolls.primary, {label: 'Reopen job', status: 'In Progress'});
  assert.ok(!noRolls.menu.includes('reopen'));
  assert.deepStrictEqual(jpActions({status: 'Cancelled'}, R('pending')).primary, {label: 'Reopen job', status: 'Pending'});
});

test('add data needs a UPC or a data sheet', () => {
  assert.ok(jpActions({status: 'Pending', data_sheet: 'go2'}, []).menu.includes('add_data'));
  assert.ok(!jpActions({status: 'Pending'}, []).menu.includes('add_data'));
  assert.ok(jpActions({status: 'Pending'}, []).menu.includes('add_sheet'));
  assert.ok(!jpActions({status: 'Pending', data_sheet: 'go2'}, []).menu.includes('add_sheet'));
  assert.ok(!jpActions({status: 'Pending', archived_at: '2026-12-01'}, []).menu.includes('add_sheet'));
});

test('Encoding certificate is offered once a roll with EPCs is complete, archived or not', () => {
  const E = (...st) => R(...st).map(r => ({...r, epc_start: '30'})), has = (job, rolls) => jpActions(job, rolls).menu.includes('certificate');
  assert.ok(has({status: 'In Progress'}, E('complete', 'pending')));
  assert.ok(has({status: 'Complete', archived_at: '2026-12-01'}, E('verified')));
  assert.ok(has({status: 'Complete', data_sheet: 'go2_rand'}, R('complete')));
  assert.ok(!has({status: 'In Progress'}, E('running')) && !has({status: 'Complete'}, R('complete')) && !has({status: 'Cancelled'}, E('complete')));
});
