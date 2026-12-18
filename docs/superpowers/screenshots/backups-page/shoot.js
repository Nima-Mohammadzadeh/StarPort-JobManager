// Before/after screenshots of Settings > Backups in the sandbox (http://127.0.0.1:5051).
// Usage: node shoot.js before|after   (checks run only for "after")
const {chromium} = require('playwright');
const path = require('path');
const PREFIX = process.argv[2] || 'shot';
const OUT = __dirname;
const BASE = 'http://127.0.0.1:5051';
const results = [], errs = [];
const ok = (name, cond, info = '') => results.push(`${cond ? 'PASS' : 'FAIL'}  ${name}${info ? '  — ' + info : ''}`);

async function page(b, {width = 1920, height = 1080, theme = 'light', route} = {}) {
  const ctx = await b.newContext({viewport: {width, height}});
  const p = await ctx.newPage();
  p.on('pageerror', e => errs.push('pageerror: ' + e.message));
  p.on('console', m => { if (m.type() === 'error') errs.push('console: ' + m.text()); });
  p.on('response', r => { if (r.status() >= 400) errs.push('http ' + r.status() + ' ' + r.request().method() + ' ' + r.url()); });
  if (route) await route(p);
  await p.addInitScript(t => { localStorage.setItem('jm_operator', 'Sam'); localStorage.setItem('jm-theme', t); localStorage.setItem('jm_setsec', 'data'); }, theme);
  await p.goto(BASE);
  await p.waitForSelector('#jobs-body tr[data-id]');
  await p.evaluate(() => showView('settings'));
  await p.waitForFunction(() => document.querySelector('#dp-rows') && document.querySelector('#dp-rows').children.length > 0);
  await p.waitForTimeout(600);
  return p;
}
const shot = (p, name, full = false) => p.screenshot({path: path.join(OUT, `${PREFIX}-${name}.png`), fullPage: full});
const vis = (p, sel) => p.evaluate(s => { const e = document.querySelector(s); return !!(e && e.checkVisibility({visibilityProperty: true})); }, sel);
// Fake responses so empty and many-backups states are the same on every run.
const fakeList = n => ({reachable: true, dir: '/sandbox/backups', backups: Array.from({length: n}, (_, i) =>
  ({file: `backup_2026-12-${String(17 - i).padStart(2, '0')}_0400.zip`, modified: `2026-12-${String(17 - i).padStart(2, '0')} 04:00`, size_kb: 1200 + i}))});  // newest first, like the API
const routeEmpty = async p => {
  await p.route('**/api/backups', r => r.request().method() === 'GET' ? r.fulfill({json: fakeList(0)}) : r.continue());
  await p.route('**/api/data/status', async r => { const res = await r.fetch(); const j = await res.json(); j.backups.newest = null; j.backups.count = 0; j.backups.verify = null; r.fulfill({json: j}); });
};
const routeMany = async p => {
  await p.route('**/api/backups', r => r.request().method() === 'GET' ? r.fulfill({json: fakeList(8)}) : r.continue());
};

(async () => {
  const b = await chromium.launch();
  const check = PREFIX === 'after';

  let p = await page(b, {route: routeEmpty});
  await shot(p, '1-backups');
  await shot(p, '2-backups-full', true);
  if (check) {
    const order = await p.evaluate(() => { const c = document.querySelector('#bk-card'), t = document.querySelector('#dp-where');
      return !!(c && t) && c.getBoundingClientRect().top < t.getBoundingClientRect().top; });
    ok('card first', order);
    const n = await p.$$eval('#v-settings button', bs => bs.filter(x => x.checkVisibility() && x.textContent.trim() === 'Back up now').length);
    ok('one back up now', n === 1, 'count ' + n);
    ok('table folded', (await p.evaluate(() => !document.querySelector('#dp-where').open)) && !(await vis(p, '#dp-rows')) &&
      /Where your data lives \(7 places\)/.test(await p.textContent('#dp-where summary')));
    const card = await p.textContent('#bk-card');
    ok('this PC warning', /Backups (need attention|are not safe)/.test(card) && !/healthy/.test(card) && /on this PC only/.test(card));
    ok('empty state', /No backups yet/.test(card) && /No backups yet/.test(await p.textContent('#blist')));
    ok('schedule beside list', await p.evaluate(() => { const a = document.querySelector('#s-bdir').getBoundingClientRect(), l = document.querySelector('#blist').getBoundingClientRect();
      return a.bottom < innerHeight && l.top < innerHeight && Math.abs(a.top - l.top) < 200 && a.right <= l.left + 1; }));
  }
  await p.context().close();

  if (check) {
    p = await page(b);
    await p.click('#bk-card button:has-text("Back up now")');
    await p.waitForFunction(() => /Last backup/.test(document.querySelector('#dp-bk').textContent), null, {timeout: 30000});
    ok('back up now updates the card', /Last backup/.test(await p.textContent('#dp-bk')) && (await p.$$eval('#blist .bk-row', r => r.length)) >= 1);
    await p.click('#bk-card button:has-text("Check the latest backup")');
    await p.waitForFunction(() => (document.querySelector('#dp-verify').textContent || '').length > 0, null, {timeout: 20000}).catch(() => {});
    ok('check result', await p.evaluate(() => { const m = document.querySelector('#dp-verify'); return /^✓/.test(m.textContent) && document.querySelector('#bk-card').contains(m) && /Last check passed/.test(document.querySelector('#dp-bk').textContent); }));
    await p.context().close();

    p = await page(b, {route: routeMany});
    const before = await p.$$eval('#blist .bk-row', r => r.filter(x => x.checkVisibility()).length);
    const first = await p.$eval('#blist .bk-row', r => r.textContent);
    await p.click('#blist button:has-text("Show 3 more")'); await p.waitForTimeout(150);
    const after = await p.$$eval('#blist .bk-row', r => r.filter(x => x.checkVisibility()).length);
    const focused = await p.evaluate(() => document.activeElement === document.querySelectorAll('#blist .bk-row')[5]);
    ok('show more', before === 5 && after === 8 && /12-17/.test(first) && focused, `${before} -> ${after}, focus on 6th row ${focused}, first ${first}`);
    await p.context().close();
  }

  p = await page(b, {width: 820, height: 1180, route: routeEmpty});
  await shot(p, '3-tablet', true);
  if (check) ok('tablet', await p.evaluate(() => document.documentElement.scrollWidth <= innerWidth));
  await p.context().close();

  p = await page(b, {theme: 'dark', route: routeEmpty});
  await shot(p, '4-dark');
  await b.close();

  results.forEach(r => console.log(r));
  errs.forEach(e => console.log('ERR ' + e));
  process.exit(results.some(r => r.startsWith('FAIL')) || errs.length ? 1 : 0);
})().catch(e => { console.error(e.message.split('\n')[0]); results.forEach(r => console.log(r)); process.exit(2); });
