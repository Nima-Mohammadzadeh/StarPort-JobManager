// Tests for how the job progress line is drawn (templates/_job_progress.html).
const test = require('node:test');
const assert = require('node:assert');
const fs = require('node:fs');
const path = require('node:path');

const html = fs.readFileSync(path.join(__dirname, '..', 'templates', '_job_progress.html'), 'utf8');
const m = html.match(/\/\* job-progress:start \*\/([\s\S]*?)\/\* job-progress:end \*\//);
assert.ok(m, 'job-progress markers not found');
const esc = v => String(v == null ? '' : v).replace(/[&<>"']/g, c => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}[c]));
const {jobLineHtml} = new Function('esc', m[1] + '; return {jobLineHtml};')(esc);

const P = {now: 'encoding', label: 'Encoding', next: {text: 'Finish roll 4', go: 'rolls'}, outstanding: ['2 rolls not done'], stages: [
  {key: 'created', title: 'Job created', short: 'Created', state: 'done', at: '2026-12-23 07:40:00', by: '<b>Dana</b>', detail: '', go: null},
  {key: 'encoding', title: 'Encoding', short: 'Encoding', state: 'active', at: null, by: null, detail: '7 of 10 rolls done', go: 'rolls'}]};

test('nothing to draw without progress', () => assert.strictEqual(jobLineHtml(undefined), ''));

test('handhelds get the line and the next step, with nothing to press', () => {
  const h = jobLineHtml(P);
  assert.match(h, /Finish roll 4/); assert.match(h, /12\/23/);
  assert.doesNotMatch(h, /<button|<details/);
  assert.strictEqual((h.match(/aria-current="step"/g) || []).length, 1);
});

test('the job pane gets links and every step, with names escaped', () => {
  const h = jobLineHtml(P, {id: 12, links: true, all: true, open: true});
  assert.match(h, /data-go="rolls" data-id="12"/); assert.match(h, /<details open/);
  assert.match(h, /7 of 10 rolls done/); assert.match(h, /Still open:<\/b> 2 rolls not done/);
  assert.doesNotMatch(h, /<b>Dana/);
});
