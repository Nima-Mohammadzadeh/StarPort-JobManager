// Tests for the Reprints section and the Rewound line drawn by templates/index.html.
const test = require('node:test');
const assert = require('node:assert');
const fs = require('node:fs');
const path = require('node:path');

const html = fs.readFileSync(path.join(__dirname, '..', 'templates', 'index.html'), 'utf8');
const m = html.match(/\/\* reprints-logic:start \*\/([\s\S]*?)\/\* reprints-logic:end \*\//);
assert.ok(m, 'reprints-logic markers not found in templates/index.html');
const helpers = html.match(/^const (?:esc|fmt) = .*$/gm).join('\n');       // the page's own escaping
const {reprintsWaiting, reprintsShown, reprintsHtml, rewoundHtml, waitingHead} =
  new Function(helpers + m[1] + '; return {reprintsWaiting, reprintsShown, reprintsHtml, rewoundHtml, waitingHead};')();

const JOB = {id: 7, status: 'In Progress', archived_at: null, folder_path: 'Z:\\Jobs\\Acme'};
const item = (n, reason = null) => ({serial_from: 1, serial_to: n, reason});
const request = (id, status, extra) => ({id, seq: id, status, created_by: 'Dana', sent_by: 'Dana', sent_at: '2026-12-22 10:05:00',
  printed_by: null, printed_at: null, rev: 4, error: null, files: [], items: [item(2)], labels: 2, rolls: [3], ...extra});
const FILE = 'Z:\\Jobs\\Acme\\Reprints\\Reprint 2 - roll 3.xlsx';
const ready = extra => request(2, 'ready', {files: [FILE], ...extra});
const printed = (id, at) => request(id, 'printed', {printed_by: 'Pat', printed_at: at, files: [FILE]});
const buttons = h => [...h.matchAll(/<button[^>]*>([^<]*)<\/button>/g)].map(b => b[1]);
const text = h => h.replace(/<[^>]*>/g, ' ').replace(/\s+/g, ' ');

test('the count reads as a sentence, and nothing is said when none wait', () => {
  assert.deepStrictEqual([0, undefined, 1, 2].map(reprintsWaiting), ['', '', '1 reprint waiting', '2 reprints waiting']);
});

test('failed, ready, building, drafts with marks, then printed newest first', () => {
  const list = [request(9, 'draft', {seq: null}), request(8, 'draft', {labels: 0, items: []}), request(7, 'cancelled'), request(6, 'building'),
    printed(5, '2026-12-20 08:00:00'), printed(4, '2026-12-21 08:00:00'), ready(), request(1, 'failed')];
  assert.deepStrictEqual(reprintsShown(list).map(r => r.id), [1, 2, 6, 9, 4, 5]);
});

test('a job with nothing to show has no section', () => {
  assert.strictEqual(reprintsHtml(JOB, [request(1, 'cancelled'), request(2, 'draft', {labels: 0, items: []})]), '');
});

test('each status is told in words', () => {
  const says = r => text(reprintsHtml(JOB, [r]));
  assert.ok(says(request(1, 'building')).includes('Building file…'));
  assert.ok(says(ready()).includes('Ready to print'));
  assert.ok(says(request(1, 'failed', {error: 'No Data folder.'})).includes('Failed: No Data folder.'));
  assert.ok(says(printed(1, '2026-12-22 11:30:00')).includes('Printed 12/22 11:30 by Pat'));
});

test('a request shows its number, labels, rolls, reasons, who and when', () => {
  const h = text(reprintsHtml(JOB, [ready({labels: 1203, rolls: [1, 3], items: [item(1200, 'Bad print'), item(1, 'No read'), item(2)]})]));
  for (const part of ['Reprint 2', '1,203 labels on rolls 1, 3', '1,200 Bad print, 1 No read, 2 no reason', 'Sent by Dana 12/22 10:05', 'Reprint 2 - roll 3.xlsx']) {
    assert.ok(h.includes(part), part + ' in ' + h);
  }
  const one = text(reprintsHtml(JOB, [ready({labels: 1, items: [item(1, 'No read')]})]));
  assert.ok(one.includes('1 label on roll 3 · No read '), one);
});

test('a draft says who is collecting, with no buttons', () => {
  const h = reprintsHtml(JOB, [request(1, 'draft', {seq: null, labels: 4, items: [item(4)]})]);
  assert.ok(text(h).includes('Dana collecting: 4 labels'));
  assert.deepStrictEqual(buttons(h), []);
});

test('the buttons follow the status and the job', () => {
  const list = [request(1, 'failed', {error: 'x'}), ready({files: [FILE, FILE + '2']}), request(3, 'building'), printed(4, '2026-12-22 11:30:00')];
  const files = ['Copy path', 'Copy path', 'Mark printed', 'Open folder'], done = ['Copy path', 'Open folder'];
  assert.deepStrictEqual(buttons(reprintsHtml(JOB, list)), ['Retry', ...files, ...done]);
  assert.deepStrictEqual(buttons(reprintsHtml({...JOB, archived_at: '2026-12-22'}, list)), [...files, ...done]);
  const cancelled = reprintsHtml({...JOB, status: 'Cancelled'}, [...list, ...[5, 6, 7, 8, 9].map(n => printed(n, '2026-12-01 08:00:00'))]);
  assert.deepStrictEqual(buttons(cancelled), []);
  assert.strictEqual(cancelled.match(/<b>Reprint /g).length, 9);           // every row, since there is no button to ask for more
  assert.ok(text(cancelled).includes('Ready to print'));
});

test('Mark printed sends the rev that is on screen, and Copy path the whole path', () => {
  const h = reprintsHtml(JOB, [ready({rev: 11})]);
  assert.ok(h.includes('reprintPrinted(7, 2, 11)'), h);
  assert.ok(h.includes(`data-path="${FILE}"`), h);
});

test('only the last 5 printed are shown until all are asked for', () => {
  const list = [1, 2, 3, 4, 5, 6, 7].map(n => printed(n, `2026-12-0${n} 08:00:00`));
  const seen = h => [...h.matchAll(/<b>Reprint (\d+)<\/b>/g)].map(x => +x[1]);
  const few = reprintsHtml(JOB, list), all = reprintsHtml(JOB, list, {open: true});
  assert.deepStrictEqual([seen(few), buttons(few).includes('Show all')], [[7, 6, 5, 4, 3], true]);
  assert.deepStrictEqual([seen(all), buttons(all).includes('Show all')], [[7, 6, 5, 4, 3, 2, 1], false]);
  assert.ok(!buttons(reprintsHtml(JOB, list.slice(2))).includes('Show all'));
});

test('Roll tracking keeps printed requests behind a link that opens and closes', () => {
  const list = [ready(), ...[3, 4, 5, 6, 7, 8].map(n => printed(n, `2026-12-0${n} 08:00:00`))];
  const shown = h => h.match(/<b>Reprint /g).length;
  const shut = reprintsHtml(JOB, list, {panel: true}), open = reprintsHtml(JOB, list, {panel: true, open: true});
  assert.deepStrictEqual([shown(shut), buttons(shut).includes('Show printed (6)'), shut.includes('aria-expanded="false"')], [1, true, true]);
  assert.deepStrictEqual([shown(open), buttons(open).includes('Hide printed'), open.includes('aria-expanded="true"')], [7, true, true]);
  assert.ok(!buttons(open).includes('Show all'));
  assert.ok(buttons(reprintsHtml(JOB, list.slice(1), {panel: true})).includes('Show printed (6)'));      // nothing else to list
  assert.ok(!/printed \(/.test(reprintsHtml(JOB, [ready()], {panel: true})));
  const cancelled = reprintsHtml({...JOB, status: 'Cancelled'}, list, {panel: true});
  assert.deepStrictEqual([shown(cancelled), buttons(cancelled)], [7, []]);
});

test('the heading counts what waits, but not on a cancelled job', () => {
  const reprints = [request(1, 'failed'), ready(), request(3, 'building'), request(4, 'draft'), printed(5, 'x')];
  assert.strictEqual(waitingHead({job: JOB, reprints}), '3 waiting');
  assert.strictEqual(waitingHead({job: {...JOB, status: 'Cancelled'}, reprints}), '');
  assert.strictEqual(waitingHead({job: JOB, reprints: []}), '');
});

test('each Copy path names its file', () => {
  assert.ok(reprintsHtml(JOB, [ready()]).includes('aria-label="Copy path of Reprint 2 - roll 3.xlsx"'));
});

test('a rewound roll shows name, time, bad labels and Undo, but no Undo on a closed job', () => {
  const roll = {roll_number: 3, rewound_at: '2026-12-22 10:05:00', rewound_by: 'Dana', bad_labels: 1204};
  assert.ok(text(rewoundHtml(JOB, roll)).includes('Rewound 12/22 10:05 by Dana · 1,204 bad labels'));
  assert.ok(text(rewoundHtml(JOB, {...roll, bad_labels: 1})).includes('· 1 bad label '));
  assert.ok(text(rewoundHtml(JOB, {...roll, bad_labels: 0})).includes('· no bad labels'));
  assert.deepStrictEqual(buttons(rewoundHtml(JOB, roll)), ['Undo']);
  assert.deepStrictEqual(buttons(rewoundHtml({...JOB, archived_at: 'x'}, roll)), []);
  assert.deepStrictEqual(buttons(rewoundHtml({...JOB, status: 'Cancelled'}, roll)), []);
  assert.strictEqual(rewoundHtml(JOB, {...roll, rewound_at: null}), '');
});

test('names, reasons, errors and paths are escaped', () => {
  const bad = '<img src=x onerror=alert(1)>"\'&', job = {...JOB, folder_path: 'Z:\\' + bad};
  const extra = {created_by: bad, sent_by: bad, sent_at: bad, printed_by: bad, printed_at: bad, error: bad, files: ['Z:\\' + bad], items: [item(1, 'Other: ' + bad)]};
  const h = ['failed', 'ready', 'building', 'draft', 'printed'].map((s, i) => reprintsHtml(job, [request(i + 1, s, extra)])).join('') +
    rewoundHtml(job, {roll_number: 3, rewound_at: bad, rewound_by: bad, bad_labels: 1});
  assert.ok(!h.includes('<img'), h);
  assert.ok(!h.includes('"\''), h);
  for (const tag of h.match(/<[^>]*>/g)) assert.ok(!/onerror/.test(tag.replace(/"[^"]*"/g, '')), tag);
});

test('a path that could not be copied is shown in its row, escaped', () => {
  const odd = 'Z:\\A&B <x>\\Reprint 2 - roll 3.xlsx';
  const list = [ready({files: [odd, FILE]})];
  assert.ok(!reprintsHtml(JOB, list).includes('rpq-path'));
  const h = reprintsHtml(JOB, list, {byHand: new Set([odd])});
  assert.deepStrictEqual([...h.matchAll(/<div class="rpq-path">([^<]*)<\/div>/g)].map(x => x[1]), ['Z:\\A&amp;B &lt;x&gt;\\Reprint 2 - roll 3.xlsx']);
});

/* copyReprint with the page around it stubbed. works: whether the copy succeeds. */
function copier(works) {
  const fn = html.match(/^async function copyReprint\([\s\S]*?^}/m);
  assert.ok(fn, 'copyReprint not found');
  const made = [], row = {querySelector: () => made[0] || null, append: el => made.push(el)};
  const press = new Function('copyThis', 'document', 'RPQ_BYHAND', fn[0] + '; return copyReprint;');
  const kept = new Set(), btn = {dataset: {path: FILE}, closest: () => row};
  const run = press(async () => works, {createElement: () => ({})}, kept);
  return {press: () => run(btn), made, kept};
}

test('Copy path puts the path in the row only when the copy failed, and only once', async () => {
  const good = copier(true);
  await good.press();
  assert.deepStrictEqual([good.made.length, good.kept.size], [0, 0]);
  const bad = copier(false);
  await bad.press();
  await bad.press();
  assert.deepStrictEqual(bad.made, [{className: 'rpq-path', textContent: FILE}]);
  assert.deepStrictEqual([...bad.kept], [FILE]);
});

test('the next action forgets the shown paths', () => {
  for (const name of ['reprintsRefresh', 'reprintsMore']) {
    assert.ok(html.match(new RegExp(`^(?:async )?function ${name}\\([\\s\\S]*?^}`, 'm'))[0].includes('RPQ_BYHAND.clear()'), name);
  }
});
