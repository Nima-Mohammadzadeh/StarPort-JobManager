// Tests for which job pane actions go out front and which go in the ⋯ menu (templates/index.html).
const test = require('node:test');
const assert = require('node:assert');
const fs = require('node:fs');
const path = require('node:path');

const html = fs.readFileSync(path.join(__dirname, '..', 'templates', 'index.html'), 'utf8');
const m = html.match(/\/\* job-pane-actions:start \*\/([\s\S]*?)\/\* job-pane-actions:end \*\//);
assert.ok(m, 'job-pane-actions markers not found in templates/index.html');
const {jpActions, jpLoadLines} = new Function(m[1] + '; return {jpActions, jpLoadLines};')();

test('in progress with rolls', () => {
  assert.deepStrictEqual(jpActions({status: 'In Progress', upc: '0123', folder_path: 'x'}, 10), {
    primary: {label: 'Mark complete', status: 'Complete'},
    front: ['roll_tracking', 'roll_sheet', 'open_folder', 'edit'],
    menu: ['hold', 'add_data', 'priority_add', 'archive', 'set_status', 'delete'],
  });
});

test('no rolls: no Roll tracking button, no hold when pending', () => {
  const a = jpActions({status: 'Pending'}, 0);
  assert.deepStrictEqual(a.front, ['open_folder', 'edit']);
  assert.strictEqual(a.primary.label, 'Start job');
  assert.ok(!a.menu.includes('hold'));
});

test('archived: no status button, no hold or priority, can move back', () => {
  const a = jpActions({status: 'Complete', archived_at: '2026-12-01', upc: '1'}, 3);
  assert.strictEqual(a.primary, null);
  assert.deepStrictEqual(a.menu, ['unarchive', 'set_status', 'delete']);
  assert.deepStrictEqual(a.front, ['roll_tracking', 'roll_sheet', 'open_folder', 'edit']);
});

test('in priority offers remove, not add', () => {
  const a = jpActions({status: 'Pending', priority_rank: 2}, 1);
  assert.ok(a.menu.includes('priority_remove'));
  assert.ok(!a.menu.includes('priority_add'));
});

test('each status label', () => {
  assert.deepStrictEqual(jpActions({status: 'On Hold'}, 1).primary, {label: 'Resume job', status: 'In Progress'});
  assert.deepStrictEqual(jpActions({status: 'Complete'}, 1).primary, {label: 'Reopen job', status: 'In Progress'});
  assert.deepStrictEqual(jpActions({status: 'Cancelled'}, 1).primary, {label: 'Reopen job', status: 'Pending'});
});

test('add data needs a UPC or a data sheet', () => {
  assert.ok(jpActions({status: 'Pending', data_sheet: 'go2'}, 0).menu.includes('add_data'));
  assert.ok(!jpActions({status: 'Pending'}, 0).menu.includes('add_data'));
});

test('Print proof sits in the menu only when the Proof folder has a PDF', () => {
  const files = [{folder: 'Data', name: 'x.xlsx'}, {folder: 'Proof', name: 'Acme PF-1.PDF'}];
  const a = jpActions({status: 'In Progress', upc: '1'}, 4, files);
  assert.deepStrictEqual(a.menu.slice(0, 2), ['hold', 'print_proof']);
  assert.ok(!jpActions({status: 'Pending'}, 0, [{folder: 'Data', name: 'x.pdf'}]).menu.includes('print_proof'));
  assert.ok(!jpActions({status: 'Pending'}, 0).menu.includes('print_proof'));
});

test('jpLoadLines after Create: one line per data file with its records and rolls', () => {
  const files = [{folder: 'Data', name: '036_DB1.xlsx', path: 'Data/036_DB1.xlsx'}, {folder: 'Data', name: '036_DB2.xlsx', path: 'Data/036_DB2.xlsx'},
                 {folder: 'Print', name: 'T.btw', path: 'Print/T.btw'}];
  assert.deepStrictEqual(jpLoadLines(files.filter(f => f.folder === 'Data').map(f => f.name), 1500, 1000, 500, 1), [
    {file: '036_DB1.xlsx', records: [1, 1000], rolls: [1, 2]},
    {file: '036_DB2.xlsx', records: [1, 500], rolls: [3, 3]},
  ]);
});

test('jpLoadLines after Add data: rolls continue after the existing ones', () => {
  assert.deepStrictEqual(jpLoadLines(['036_ADD1.xlsx'], 1500, 0, 500, 13), [
    {file: '036_ADD1.xlsx', records: [1, 1500], rolls: [13, 15]},
  ]);
});

test('jpLoadLines with file count not matching the split: names only', () => {
  assert.deepStrictEqual(jpLoadLines(['a.xlsx'], 1500, 1000, 500, 1), [{file: 'a.xlsx', records: null, rolls: null}]);
  assert.deepStrictEqual(jpLoadLines(['a.xlsx'], 1500, 0, 0, 1), [{file: 'a.xlsx', records: [1, 1500], rolls: null}]);
});
