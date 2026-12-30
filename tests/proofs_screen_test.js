// Tests for the Proofs list state text (templates/index.html).
const test = require('node:test');
const assert = require('node:assert');
const fs = require('node:fs');
const path = require('node:path');

const html = fs.readFileSync(path.join(__dirname, '..', 'templates', 'index.html'), 'utf8');
const m = html.match(/\/\* proofs-logic:start \*\/([\s\S]*?)\/\* proofs-logic:end \*\//);
assert.ok(m, 'proofs-logic markers not found in templates/index.html');
const {proofStateText, proofStateClass, proofDay, proofPickVersion, proofVersionLine, proofApprovalLine, proofLogText, proofImportSummary, proofUndoText, proofSizeProblem, proofInbox, renewalText, renewalTone, followRow, jobProofText, newFile, filesState, proofAskGroups} =
  new Function(m[1] + '; return {proofStateText, proofStateClass, proofDay, proofPickVersion, proofVersionLine, proofApprovalLine, proofLogText, proofImportSummary, proofUndoText, proofSizeProblem, proofInbox, renewalText, renewalTone, followRow, jobProofText, newFile, filesState, proofAskGroups};')();

const p = (approved_n, pending_n, pending_state, versions) => ({approved_n, pending_n, pending_state, versions});

test('proofStateText', () => {
  assert.strictEqual(proofStateText(p(1, null, null, 1)), 'Approved');
  assert.strictEqual(proofStateText(p(2, null, null, 3)), 'Approved (v2)');
  assert.strictEqual(proofStateText(p(2, 3, 'awaiting', 3)), 'Approved (v2), v3 awaiting approval');
  assert.strictEqual(proofStateText(p(2, 3, 'draft', 3)), 'Approved (v2), v3 in draft');
  assert.strictEqual(proofStateText(p(null, 1, 'awaiting', 1)), 'Awaiting approval');
  assert.strictEqual(proofStateText(p(null, 2, 'awaiting', 2)), 'Awaiting approval (v2)');
  assert.strictEqual(proofStateText(p(null, 1, 'draft', 1)), 'Draft');
  assert.strictEqual(proofStateText(p(null, null, null, 2)), 'Superseded');
});

test('proofStateClass', () => {
  assert.strictEqual(proofStateClass(p(2, 3, 'awaiting', 3)), 'wait');
  assert.strictEqual(proofStateClass(p(null, 1, 'draft', 1)), 'draft');
  assert.strictEqual(proofStateClass(p(1, null, null, 1)), 'ok');
});

test('proofDay', () => {
  assert.strictEqual(proofDay('2026-12-21 14:03:22', '2026-12-21'), '12/21');
  assert.strictEqual(proofDay('2026-05-04', '2026-12-21'), '5/4');
  assert.strictEqual(proofDay('2023-05-14', '2026-12-21'), '5/14/23');
  assert.strictEqual(proofDay(null, '2026-12-21'), '');
});

test('proofPickVersion opens on the newest live version, or keeps the one asked for', () => {
  const vs = [{id: 3, state: 'superseded'}, {id: 2, state: 'awaiting'}, {id: 1, state: 'approved'}];
  assert.strictEqual(proofPickVersion(vs).id, 2);
  assert.strictEqual(proofPickVersion(vs, 1).id, 1);
  assert.strictEqual(proofPickVersion(vs, 99).id, 2);
  assert.strictEqual(proofPickVersion([{id: 5, state: 'superseded'}]).id, 5);
  assert.strictEqual(proofPickVersion([]), null);
});

test('proofVersionLine and proofApprovalLine', () => {
  const v = {n: 3, pf_number: 'PF-AB', state: 'awaiting', source: 'upload', proof_date: '2026-12-21', made_by: 'Dana'};
  assert.strictEqual(proofVersionLine(v, '2026-12-21'), 'v3 · PF-AB · Awaiting approval · 12/21 · Dana');
  assert.strictEqual(proofVersionLine({...v, source: 'registry', made_by: null}, '2026-12-21'), 'v3 · PF-AB · Awaiting approval · 12/21 · From the old registry');
  assert.strictEqual(proofApprovalLine(v, '2026-12-21'), '');
  const a = {...v, state: 'approved', approved_on: '2026-12-21', approved_by: 'Kim (CS)', approval_ref: 'RE: Finch proof'};
  assert.strictEqual(proofApprovalLine(a, '2026-12-21'), 'Approved 12/21 by Kim (CS) · RE: Finch proof');
});

test('proofLogText', () => {
  assert.strictEqual(proofLogText({kind: 'created'}), 'Proof added');
  assert.strictEqual(proofLogText({kind: 'unapproved', detail: 'x'}), 'Approval undone');
  assert.strictEqual(proofLogText({kind: 'imported'}), 'Imported from the old registry');
  assert.strictEqual(proofLogText({kind: 'file', detail: 'Moved to _Superseded_Proofs'}), 'Moved to _Superseded_Proofs');
});

test('proofImportSummary', () => {
  const r = proofImportSummary({added: 12, revisions: 1, skipped: 0, problems: Array.from({length: 23}, (_, i) => 'p' + i)});
  assert.strictEqual(r.text, 'Added 12 proofs and 1 older version. Skipped 0 already here.');
  assert.strictEqual(r.problems.length, 20);
  assert.strictEqual(r.more, 3);
  assert.strictEqual(proofImportSummary({added: 0, revisions: 0, skipped: 4, problems: []}).more, 0);
});

test('proofUndoText says what undoing really does', () => {
  const v = {id: 7, n: 2};
  const line = sup => ({kind: 'approved', version_id: 7, detail: JSON.stringify({on: '2026-12-21', by: 'Kim', reference: 'x', superseded: sup})});
  const back = 'Undo the approval of v2? It goes back to awaiting approval.';
  // (a) the approval replaced an approved version
  assert.strictEqual(proofUndoText(v, [line([{id: 6, state: 'approved', pdf_path: 'a.pdf'}])]),
    'Undo the approval of v2? The version it replaced becomes the approved one again.');
  // (b) it replaced nothing, though an older superseded version exists
  assert.strictEqual(proofUndoText(v, [line([]), {kind: 'superseded', version_id: 6}]), back);
  // (c) no approved line, or a detail that isn't JSON
  assert.strictEqual(proofUndoText(v, []), back);
  assert.strictEqual(proofUndoText(v, [{kind: 'approved', version_id: 7, detail: 'not json'}]), back);
  // (d) it replaced only an awaiting or draft version
  assert.strictEqual(proofUndoText(v, [line([{id: 6, state: 'awaiting'}, {id: 5, state: 'draft'}])]), back);
  // the newest approved line for this version counts, not an older one or another version's
  assert.strictEqual(proofUndoText(v, [line([]), line([{id: 6, state: 'approved'}])]), back);
  assert.strictEqual(proofUndoText(v, [{...line([{id: 6, state: 'approved'}]), version_id: 9}]), back);
});

test('proofSizeProblem: width and height go together', () => {
  assert.strictEqual(proofSizeProblem('4', '2'), '');
  assert.strictEqual(proofSizeProblem('', ''), '');
  assert.strictEqual(proofSizeProblem('4', ''), 'Enter both width and height, or neither.');
  assert.strictEqual(proofSizeProblem('', '2'), 'Enter both width and height, or neither.');
});

test('the builder log lines read plainly', () => {
  assert.strictEqual(proofLogText({kind: 'saved'}), 'Draft saved');
  assert.strictEqual(proofLogText({kind: 'pdf'}), 'PDF made');
});

test('proofInbox', () => {
  const base = {id: 1, customer: 'Acme', description: 'Hang tag', item: 'x', n: 1, waiting: [], since: '2026-12-20 09:00:00', by: 'Dana', when: null, needed_by: null, asked_by: null, late: false, soon: false};
  const g = proofInbox({
    need: [{job_id: 5, ticket: '40121', jobs: 1, due: '2026-10-31', late: true, customer: 'Acme', description: 'Care label'}, {job_id: 6, ticket: '40130', jobs: 3, due: null, late: false, customer: 'Acme', description: ''}],
    drafts: [{...base, asked_by: 'Maria', needed_by: '2026-12-22', when: '2026-12-22', soon: true, waiting: ['item number']}, {...base, id: 2, when: '2026-12-19', late: true, n: 2}, {...base, id: 3}],
    awaiting: [{...base, id: 4, days: 0, slow: false}, {...base, id: 7, days: 1, slow: false, asked_by: 'Joe'}, {...base, id: 8, days: 6, slow: true, n: 2}]}, '2026-12-21');
  assert.deepStrictEqual(g.map(x => [x.title, x.rows.length]), [['Drafts', 3], ['With the customer', 3], ['Jobs with no proof', 2]]);
  assert.deepStrictEqual(g.flatMap(x => x.rows.map(r => [r.key, r.chip, r.tone, r.sub])), [
    ['p1', 'Needed 12/22', 'warn', 'Asked by Maria · needs item number'], ['p2', 'Job due 12/19', 'bad', 'v2 · Saved 12/20 by Dana'], ['p3', '', '', 'Saved 12/20 by Dana'],
    ['p4', 'Today', '', ''], ['p7', '1 day', '', 'Asked by Joe'], ['p8', '6 days', 'warn', 'v2'],
    ['j5', 'Due 10/31', 'bad', 'Job 40121'], ['j6', '', '', 'Job 40130 and 2 more']]);
  assert.deepStrictEqual(proofInbox({need: [], drafts: [], awaiting: []}, '2026-12-21'), []);
});

test('what the customer asked for, in the inbox and in proof details', () => {
  const r = (id, asks) => ({id, customer: 'Acme', description: 'Tag', item: 'x', n: 2, waiting: [], since: '2026-12-20 09:00:00', by: 'Dana', days: 0, asks});
  const g = proofInbox({need: [], drafts: [r(1, [{body: 'a', done: true}, {body: 'b', done: false}])], awaiting: [r(2, [{body: 'b', done: false}]), r(3, [])]}, '2026-12-21');
  assert.deepStrictEqual(g.flatMap(x => x.rows.map(y => y.sub)), ['v2 · 1 of 2 changes done · Saved 12/20 by Dana', 'v2 · 1 change still open', 'v2']);
  assert.deepStrictEqual(proofAskGroups([{body: 'a', done_at: 'x', filed_id: 5, filed_n: 2}, {body: 'b', done_at: null, filed_id: 9, filed_n: 3}, {body: 'c', done_at: null, filed_id: null}]),
    [{title: 'On the list now', rows: [{body: 'c', done: false}]}, {title: 'Version 3', rows: [{body: 'b', done: false}]}, {title: 'Version 2', rows: [{body: 'a', done: true}]}]);
  assert.deepStrictEqual(proofAskGroups([]), []);
});

test('renewal and follow-up lines', () => {
  const r = (status, due, label) => ({status, due, label});
  assert.strictEqual(renewalText(null, '2026-12-22'), '');
  assert.strictEqual(renewalText(r('current', '2028-01-01', 'Current'), '2026-12-22'), '');
  assert.strictEqual(renewalText(r('soon', '2027-01-05', 'Renew soon'), '2026-12-22'), 'Renew by 1/5/27');
  assert.strictEqual(renewalText(r('required', '2025-01-05', 'Renewal required'), '2026-12-22'), 'Renewal required');
  assert.deepStrictEqual(['current', 'soon', 'required', 'missing', 'undocumented'].map(s => renewalTone(r(s))), ['ok', '', 'bad', 'bad', '']);
  assert.deepStrictEqual(followRow({proof_id: 4, tracked_id: 2, overdue: true, renewal: r('current'), followup: {status: 'Sent to customer', owner: 'Sam', next_date: '2026-12-20', note: null}}, '2026-12-22'),
    {key: 'p4', proof: 'Current', tone: 'ok', status: 'Sent to customer', owner: 'Sam', next: '12/20', late: true, note: ''});
  assert.strictEqual(followRow({proof_id: null, tracked_id: 2, renewal: r('new', null, 'New customer, proof needed'), followup: null}, '2026-12-22').key, 't2');
  assert.strictEqual(proofLogText({kind: 'followup', detail: 'Follow-up: To do'}), 'Follow-up: To do');
  assert.strictEqual(proofLogText({kind: 'documented'}), 'Approval recorded');
});

test("a job's proof in one line", () => {
  const t = s => { const r = jobProofText(s, '2026-12-22'); return r && [r.text, r.tone]; };
  const s = {status: 'found', proof_id: 4, pf_number: 'PF-900001', customer: 'Acme', item: 'HT-1', description: 'HT-1', date: '2026-12-01', renewal: {status: 'current'}};
  assert.strictEqual(jobProofText(null, '2026-12-22'), null);
  assert.deepStrictEqual(t(s), ['PF-900001 approved 12/1', 'ok']);
  assert.strictEqual(jobProofText(s, '2026-12-22').who, 'Acme · HT-1');
  assert.deepStrictEqual(t({...s, status: 'revising'}), ['PF-900001 approved 12/1, newer version waiting for approval', 'wait']);
  assert.deepStrictEqual(t({...s, renewal: {status: 'required', label: 'Renewal required'}}), ['PF-900001 approved 12/1. Renewal required', 'bad']);
  assert.deepStrictEqual(t({...s, renewal: {status: 'undocumented', label: 'Approval not documented'}}), ['PF-900001 approved. Approval not documented', 'wait']);
  assert.deepStrictEqual(t({...s, status: 'draft'}), ['Draft, not sent to the customer yet', 'wait']);
  assert.deepStrictEqual(t({...s, status: 'unapproved'}), ['Waiting for the customer to approve it', 'wait']);
  assert.deepStrictEqual(t({status: 'missing', proof_id: null}), ['No proof found', 'bad']);
  assert.deepStrictEqual(t({status: 'missing', proof_id: null, chosen: true}), ['The chosen proof was deleted', 'bad']);
  assert.deepStrictEqual(t({status: null}), ['No proof chosen', 'sub']);
});

test('a found PDF says what it is and offers the right step', () => {
  const r = {problem: null, signed: null, proof: null}, act = x => { const n = newFile({...r, ...x}); return [n.chip, n.act]; };
  const signed = {pf_number: 'PF-1', n: 2, customer: 'Acme', item: 'A', state: 'awaiting'};
  assert.deepStrictEqual(act({}), ['', 'file']);
  assert.deepStrictEqual(act({problem: 'Locked with a password'}), ["Can't file", '']);
  assert.deepStrictEqual(act({signed}), ['Signed copy', 'approve']);
  assert.match(newFile({...r, signed: {...signed, state: 'approved'}}).text, /PF-1 v2, Acme A, which is approved already/);
  assert.deepStrictEqual(act({proof: {customer: 'Acme', item: 'A'}}), ['New version?', 'file']);
});
test('what the New PDFs tab says about looking', () => {
  const d = (scan, more) => filesState({scan: {running: false, done: 0, total: 0, at: null, error: null, ...scan}, rows: [], total: 0, import_first: false, ...more}, '2026-12-22');
  assert.strictEqual(d({}), '');
  assert.strictEqual(d({running: true, done: 2, total: 9}), 'Reading 3 of 9 new files…');
  assert.strictEqual(d({error: 'The proofs folder can\'t be reached: Z'}), "The proofs folder can't be reached: Z");
  assert.strictEqual(d({at: '2026-12-22 09:30:00'}), 'Last looked 12/22 09:30.');
  assert.match(d({}, {import_first: true}), /^Import the old registry first/);
});
test('a job whose proof was replaced says so', () => {
  assert.strictEqual(jobProofText({status: 'missing', proof_id: 4, note: 'The proof chosen for this job was replaced. Choose another.', chosen: true}, '2026-12-22').text,
    'The proof chosen for this job was replaced. Choose another.');
});
