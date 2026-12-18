// Before/after screenshots of the Jobs screen in the sandbox (http://127.0.0.1:5051).
// Usage: node shoot.js before|after   (checks run only for "after")
const {chromium} = require('playwright');
const path = require('path');
const PREFIX = process.argv[2] || 'shot';
const OUT = __dirname;
const BASE = 'http://127.0.0.1:5051';
const results = [], errs = [];
const ok = (name, cond, info = '') => results.push(`${cond ? 'PASS' : 'FAIL'}  ${name}${info ? '  — ' + info : ''}`);

async function page(b, {width = 1920, height = 1080, theme = 'light'} = {}) {
  const ctx = await b.newContext({viewport: {width, height}});
  const p = await ctx.newPage();
  p.on('pageerror', e => errs.push('pageerror: ' + e.message));
  p.on('console', m => { if (m.type() === 'error') errs.push('console: ' + m.text()); });
  await p.addInitScript(t => {
    if (!sessionStorage.getItem('seeded')) {
      localStorage.clear(); sessionStorage.setItem('seeded', '1');
      localStorage.setItem('jm_group', 'customer'); localStorage.setItem('jm_density', 'compact');
    }
    localStorage.setItem('jm_operator', 'Sam'); localStorage.setItem('jm-theme', t);
  }, theme);
  await p.goto(BASE);
  await p.waitForSelector('#jobs-body tr[data-id]');
  await p.waitForTimeout(600);
  return p;
}
const shot = (p, name, full = false) => p.screenshot({path: path.join(OUT, `${PREFIX}-${name}.png`), fullPage: full});
const vis = (p, sel) => p.evaluate(s => { const e = document.querySelector(s); return !!(e && e.checkVisibility({visibilityProperty: true})); }, sel);
const isOpen = (p, sel) => p.evaluate(s => !!(document.querySelector(s) || {}).open, sel);

(async () => {
  const b = await chromium.launch();
  const check = PREFIX === 'after';

  let p = await page(b);
  await shot(p, '1-jobs');
  if (check) {
    ok('bar controls', (await vis(p, '#q-jobs')) && (await vis(p, '#status-sel')) && (await vis(p, '#view-menu summary')) && !(await vis(p, '#group-by')));
    await p.click('#view-menu summary'); await p.waitForTimeout(150);
    ok('view menu opens', (await isOpen(p, '#view-menu')) && (await vis(p, '#group-by')) && (await vis(p, '#density-seg')) && (await vis(p, '#grp-toggle-all')));
    await shot(p, '2-view-menu');
    await p.selectOption('#group-by', 'status'); await p.waitForTimeout(150);
    ok('change keeps menu open', (await isOpen(p, '#view-menu')) && (await p.$eval('#jobs-table', t => t.className)).includes('g-status'));
    await p.selectOption('#group-by', 'none'); await p.waitForTimeout(150);
    const hidNone = !(await vis(p, '#grp-toggle-all'));
    await p.selectOption('#group-by', 'customer'); await p.waitForTimeout(150);
    ok('groups row follows group by', hidNone && (await vis(p, '#grp-toggle-all')));
    await p.keyboard.press('Escape'); await p.waitForTimeout(150);
    ok('esc closes view menu', !(await isOpen(p, '#view-menu')));
    await p.click('#view-menu summary'); await p.waitForTimeout(150);
    await p.click('#jobs-table thead th:first-child'); await p.waitForTimeout(150);
    ok('click outside closes', !(await isOpen(p, '#view-menu')));
    const tabs = await p.$$eval('#side-tabs [role=tab]', t => t.map(x => x.textContent.trim()));
    await p.click('#side-tabs [role=tab]:nth-child(2)'); await p.waitForTimeout(400);
    ok('tabs', tabs[0].startsWith('Priority') && tabs[1].startsWith('Activity') && (await vis(p, '#feed-list')) && !(await vis(p, '#pc-list')) &&
      (await p.$eval('#side-tabs [role=tab]:nth-child(2)', t => t.getAttribute('aria-selected'))) === 'true', JSON.stringify(tabs));
    await shot(p, '3-activity');
    await p.reload(); await p.waitForSelector('#jobs-body tr[data-id]'); await p.waitForTimeout(400);
    ok('tab remembered', (await p.$eval('#side-tabs [role=tab]:nth-child(2)', t => t.getAttribute('aria-selected'))) === 'true');
    await p.focus('#side-tabs [role=tab]:nth-child(2)'); await p.keyboard.press('ArrowLeft'); await p.waitForTimeout(200);
    ok('arrow keys switch tabs', (await p.$eval('#side-tabs [role=tab]:nth-child(1)', t => t.getAttribute('aria-selected'))) === 'true');
  } else {
    await shot(p, '2-view-menu');
    await p.evaluate(() => document.querySelector('#feed-list').scrollIntoView({block: 'center'}));
    await p.waitForTimeout(200);
    await shot(p, '3-activity');
  }
  await p.context().close();

  p = await page(b, {theme: 'dark'});
  await shot(p, '4-dark');
  await p.context().close();

  p = await page(b, {width: 820, height: 1180});
  await shot(p, '5-tablet', true);
  if (check) ok('tablet', (await p.evaluate(() => document.documentElement.scrollWidth <= innerWidth)) && (await vis(p, '#side-tabs [role=tab]:nth-child(2)')));
  await b.close();

  results.forEach(r => console.log(r));
  errs.forEach(e => console.log('ERR ' + e));
  process.exit(results.some(r => r.startsWith('FAIL')) || errs.length ? 1 : 0);
})().catch(e => { console.error(e.message.split('\n')[0]); results.forEach(r => console.log(r)); process.exit(2); });
