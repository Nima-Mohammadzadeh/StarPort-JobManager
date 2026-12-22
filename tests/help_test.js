// Tests for the Help page renderer and search (templates/_help_md.html, shared by the desktop and handheld Help).
const test = require('node:test');
const assert = require('node:assert');
const fs = require('node:fs');
const path = require('node:path');

const html = fs.readFileSync(path.join(__dirname, '..', 'templates', '_help_md.html'), 'utf8');
const m = html.match(/\/\* help-md:start \*\/([\s\S]*?)\/\* help-md:end \*\//);
assert.ok(m, 'help-md markers not found in templates/_help_md.html');
const {mdToHtml, mdPlain, helpSearch} = new Function(m[1] + '; return {mdToHtml, mdPlain, helpSearch};')();

const pages = {'5.3': 1, '11.3': 1, '11.5': 1};
const ref = (kind, key) => kind === 'wi' ? (key === '503' ? '5.3' : '') : (pages[key] ? key : '');

test('a work instruction header table renders down the left', () => {
  const h = mdToHtml('| Purpose | Load stock. |\n|---|---|\n| Who | Operators. |');
  assert.match(h, /<table class="md-kv"><tr><th scope="row">Purpose<\/th><td>Load stock\.<\/td><\/tr><tr><th scope="row">Who<\/th>/);
});

test('ordinary tables keep their header row, and escaped pipes stay in the cell', () => {
  const h = mdToHtml('| A | B |\n|---|---|\n| x \\| y | z |');
  assert.match(h, /<thead><tr><th>A<\/th><th>B<\/th><\/tr><\/thead><tbody><tr><td>x \| y<\/td><td>z<\/td><\/tr><\/tbody>/);
});

test('numbered steps with bullets nested inside them', () => {
  const h = mdToHtml('1. One\n2. Two:\n   - **Standard:** UPC\n   - Special\n3. Three');
  assert.strictEqual(h, '<ol><li>One</li><li>Two:<ul><li><strong>Standard:</strong> UPC</li><li>Special</li></ul></li><li>Three</li></ol>');
});

test('text is escaped and only web or Help links are made', () => {
  const h = mdToHtml('Open http://<host-ip>:5050 and `C:\\JobManager` <script>x</script> [bad](javascript:alert(1)) [GS1](https://www.gs1.org/) [fix](#help/jm/backups)');
  assert.ok(!h.includes('<script>') && !h.includes('<host-ip>'));
  assert.match(h, /&lt;host-ip&gt;/);
  assert.match(h, /<code>C:\\JobManager<\/code>/);
  assert.ok(!/href="javascript/.test(h));
  assert.match(h, /<a href="https:\/\/www\.gs1\.org\/" target="_blank" rel="noopener noreferrer">GS1<\/a>/);
  assert.match(h, /<a href="#help\/jm\/backups" class="xref">fix<\/a>/);
});

test('WI numbers, sections and cards link to their pages; unknown ones stay text', () => {
  const h = mdToHtml('See WI-ENC-503 and WI-ENC-999, Card B (section 11.3) and Card D, section 4.', ref);
  assert.match(h, /<a href="#help\/5\.3" class="xref">WI-ENC-503<\/a>/);
  assert.match(h, /WI-ENC-999/); assert.ok(!/help\/WI-ENC-999/.test(h));
  assert.match(h, /<a href="#help\/11\.3" class="xref">Card B<\/a>/);
  assert.match(h, /section <a href="#help\/11\.3" class="xref">11\.3<\/a>/);
  assert.match(h, /<a href="#help\/11\.5" class="xref">Card D<\/a>/);
  assert.match(h, /section 4\./);
});

test('no link inside code or an existing link', () => {
  const h = mdToHtml('`WI-ENC-503` [WI-ENC-503](https://example.com/)', ref);
  assert.strictEqual((h.match(/<a /g) || []).length, 1);
});

test('code blocks, pictures and captions', () => {
  const h = mdToHtml('```\n!PTX_SETUP\nstore <x>\n```\n\n![](img/wi-page-53.png)\n\n*encoding job flow*');
  assert.match(h, /<pre><code>!PTX_SETUP\nstore &lt;x&gt;<\/code><\/pre>/);
  assert.match(h, /<figure><img src="\/help\/img\/wi-page-53\.png"/);
  assert.match(h, /<p class="md-cap">encoding job flow<\/p>/);
});

test('plain text drops markup for search', () => {
  assert.strictEqual(mdPlain('**Bold** `code` [link](https://x.y) | a | b |\n|---|---|'), 'Bold code link a b');
});

const P = [
  {id: '5.3', num: '5.3', wi: '503', title: 'WI-ENC-503: Load media and ribbon', text: 'Pause the printer. Thread the stock above the guide bar.', area: {title: 'Equipment'}},
  {id: '9.2', num: '9.2', wi: '902', title: 'WI-ENC-902: Run first checks by symptom', text: 'Blank labels: thermal mode, ribbon loaded. Nothing prints.', area: {title: 'Troubleshooting'}},
  {id: '9.8', num: '9.8', wi: '908', title: 'WI-ENC-908: Clear a Printronix front-panel message', text: 'RIBBON LOW. PAPER OUT. Load ribbon.', area: {title: 'Troubleshooting'}},
];

test('every word must match; title hits rank first', () => {
  const r = helpSearch(P, 'ribbon');
  assert.deepStrictEqual(r.map(x => x.page.id), ['5.3', '9.8', '9.2']);
  assert.deepStrictEqual(helpSearch(P, 'blank labels').map(x => x.page.id), ['9.2']);
  assert.deepStrictEqual(helpSearch(P, 'ribbon xyzzy'), []);
});

test('a WI or section number goes straight to its page', () => {
  assert.strictEqual(helpSearch(P, '503')[0].page.id, '5.3');
  assert.strictEqual(helpSearch(P, 'WI-ENC-908')[0].page.id, '9.8');
  assert.strictEqual(helpSearch(P, 'wi enc 902')[0].page.id, '9.2');
  assert.strictEqual(helpSearch(P, '9.8')[0].page.id, '9.8');
});

test('results carry a snippet around the first hit', () => {
  const r = helpSearch(P, 'guide bar');
  assert.strictEqual(r.length, 1);
  assert.match(r[0].snippet, /guide bar/);
  assert.deepStrictEqual(helpSearch(P, '   '), []);
});

test('the whole phrase, as typed, ranks above pages that only have the words apart', () => {
  const pp = [
    {id: '5.3', num: '5.3', wi: '503', title: 'WI-ENC-503: Load media and ribbon', text: 'Ribbon goes here. Labels with wrinkles are bad.', area: {title: 'Equipment'}},
    {id: '9.7', num: '9.7', wi: '907', title: 'WI-ENC-907: Fix common problems', text: 'Ribbon wrinkles or scuffing: adjust the tension.', area: {title: 'Troubleshooting'}},
  ];
  const r = helpSearch(pp, 'ribbon wrinkles');
  assert.strictEqual(r[0].page.id, '9.7');
  assert.match(r[0].snippet, /^Ribbon wrinkles/);
});

test('photos added in the app show from the app, and only by number', () => {
  const h = mdToHtml('![Loading path](upload/12)\n\n![x](upload/../../etc)');
  assert.match(h, /<figure><img src="\/help\/upload\/12" alt="Loading path"/);
  assert.ok(!/src="\/help\/upload\/\.\./.test(h));
});

test('the page named like the search comes first and release notes come last', () => {
  const page = (id, area, title, text) => ({id, num: '', title, wi: '', text, area: {id: area, title: area}});
  const hits = helpSearch([page('news/1', 'news', 'Version 1', "can't start ".repeat(9)), page('guide/ready', 'guide', 'Ready', "A job can't start, start, start."),
    page('jm/cant-start', 'jm', "Job can't start yet", 'Close the checks.')], "can't start");
  assert.deepStrictEqual(hits.map(h => h.page.id), ['jm/cant-start', 'guide/ready', 'news/1']);
});
