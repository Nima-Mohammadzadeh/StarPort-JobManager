// Tests for which job pane actions go out front and which go in the ⋯ menu (templates/index.html).
const test = require('node:test');
const assert = require('node:assert');
const fs = require('node:fs');
const path = require('node:path');

const html = fs.readFileSync(path.join(__dirname, '..', 'templates', 'index.html'), 'utf8');
const m = html.match(/\/\* job-pane-actions:start \*\/([\s\S]*?)\/\* job-pane-actions:end \*\//);
assert.ok(m, 'job-pane-actions markers not found in templates/index.html');
const {jpActions} = new Function(m[1] + '; return {jpActions};')();

test('in progress with rolls', () => {
  assert.deepStrictEqual(jpActions({status: 'In Progress', upc: '0123', folder_path: 'x'}, 10), {
    primary: {label: 'Mark complete', status: 'Complete'},
    front: ['roll_tracking', 'open_folder', 'edit'],
    menu: ['hold', 'roll_sheet', 'add_data', 'priority_add', 'archive', 'set_status', 'delete'],
  });
});

test('no rolls: no Roll tracking button, hold is offered when pending', () => {
  const a = jpActions({status: 'Pending'}, 0);
  assert.deepStrictEqual(a.front, ['open_folder', 'edit']);
  assert.strictEqual(a.primary.label, 'Start job');
  assert.ok(a.menu.includes('hold'));
});

test('archived: no status button, no hold or priority, can move back', () => {
  const a = jpActions({status: 'Complete', archived_at: '2026-12-01', upc: '1'}, 3);
  assert.strictEqual(a.primary, null);
  assert.deepStrictEqual(a.menu, ['roll_sheet', 'unarchive', 'set_status', 'delete']);
});

test('in priority offers remove, not add', () => {
  const a = jpActions({status: 'Pending', priority_rank: 2}, 1);
  assert.ok(a.menu.includes('priority_remove'));
  assert.ok(!a.menu.includes('priority_add'));
});

test('Print proof is offered when the job has a proof PDF', () => {
  assert.deepStrictEqual(jpActions({status: 'Complete', archived_at: '2026-12-01'}, 3, true).menu, ['roll_sheet', 'print_proof', 'unarchive', 'set_status', 'delete']);
  assert.ok(!jpActions({status: 'Pending'}, 1, false).menu.includes('print_proof'));
});

test('each status label', () => {
  assert.deepStrictEqual(jpActions({status: 'On Hold'}, 1).primary, {label: 'Resume job', status: 'In Progress'});
  assert.deepStrictEqual(jpActions({status: 'On Hold', resume_to: 'Pending'}, 1).primary, {label: 'Resume job', status: 'Pending'});
  assert.ok(!jpActions({status: 'On Hold'}, 1).menu.includes('hold'));
  assert.deepStrictEqual(jpActions({status: 'Complete'}, 1).primary, {label: 'Reopen job', status: 'In Progress'});
  assert.deepStrictEqual(jpActions({status: 'Cancelled'}, 1).primary, {label: 'Reopen job', status: 'Pending'});
});

test('add data needs a UPC or a data sheet', () => {
  assert.ok(jpActions({status: 'Pending', data_sheet: 'go2'}, 0).menu.includes('add_data'));
  assert.ok(!jpActions({status: 'Pending'}, 0).menu.includes('add_data'));
  assert.ok(jpActions({status: 'Pending'}, 0).menu.includes('add_sheet'));
  assert.ok(!jpActions({status: 'Pending', data_sheet: 'go2'}, 0).menu.includes('add_sheet'));
  assert.ok(!jpActions({status: 'Pending', archived_at: '2026-12-01'}, 0).menu.includes('add_sheet'));
});
