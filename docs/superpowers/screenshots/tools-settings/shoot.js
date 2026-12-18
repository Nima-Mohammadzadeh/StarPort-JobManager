// Before/after screenshots of Tools and Settings in the sandbox (http://127.0.0.1:5051).
// Usage: node shoot.js before|after   (checks run only for "after")
const {chromium} = require('playwright');
const path = require('path');
const PREFIX = process.argv[2] || 'shot';
const OUT = __dirname;
const BASE = 'http://127.0.0.1:5051';
const results = [], errs = [];
const ok = (name, cond, info = '') => results.push(`${cond ? 'PASS' : 'FAIL'}  ${name}${info ? '  — ' + info : ''}`);

async function page(b, {width = 1920, height = 1080, theme = 'light', extra = {}} = {}) {
  const ctx = await b.newContext({viewport: {width, height}});
  const p = await ctx.newPage();
  p.on('pageerror', e => errs.push('pageerror: ' + e.message));
  p.on('console', m => { if (m.type() === 'error') errs.push('console: ' + m.text()); });
  await p.addInitScript(([t, extra]) => {
    if (!sessionStorage.getItem('seeded')) {
      localStorage.clear(); sessionStorage.setItem('seeded', '1');
      for (const [k, v] of Object.entries(extra)) localStorage.setItem(k, v);
    }
    localStorage.setItem('jm_operator', 'Sam'); localStorage.setItem('jm-theme', t);
  }, [theme, extra]);
  await p.goto(BASE);
  await p.waitForSelector('#jobs-body tr[data-id]');
  return p;
}
const view = async (p, v) => { await p.evaluate(v => showView(v), v); await p.waitForTimeout(500); };
const shot = (p, name, full = false) => p.screenshot({path: path.join(OUT, `${PREFIX}-${name}.png`), fullPage: full});
const vis = (p, sel) => p.evaluate(s => { const e = document.querySelector(s); return !!(e && e.checkVisibility({visibilityProperty: true})); }, sel);
const texts = (p, sel) => p.$$eval(sel, bs => bs.filter(b => b.checkVisibility()).map(b => b.textContent.trim()).filter(Boolean));

(async () => {
  const b = await chromium.launch();
  const check = PREFIX === 'after';

  let p = await page(b);
  await view(p, 'tools');
  await shot(p, '1-tools');
  if (check) ok('wide: tools side by side, no menu', !(await vis(p, '#tool-nav')) && (await p.$$eval('#v-tools .panel', ps => ps.filter(x => x.checkVisibility()).length)) === 3);
  await p.evaluate(() => openSerialTool()); await p.waitForTimeout(700);
  await shot(p, '2-tools-serial');
  if (check) ok('serial chip', (await vis(p, '#ser-upc')) && (await p.evaluate(() => document.activeElement && document.activeElement.id === 'ser-upc')));
  await view(p, 'settings');
  await p.evaluate(() => setSettingsSection('data')); await p.waitForTimeout(300);
  await shot(p, '3-settings-backups');
  if (check) {
    ok('settings menu', JSON.stringify(await texts(p, '#set-nav button')) === JSON.stringify(['Backups', 'Printers', 'This PC', 'Tablets and handhelds', 'Shared settings', 'Import old app']), JSON.stringify(await texts(p, '#set-nav button')));
    const n = await p.$$eval('#v-settings .panel button', bs => bs.filter(x => x.checkVisibility() && x.textContent.trim() === 'Back up now').length);
    ok('one back up now', n === 1 && (await vis(p, '#s-bdir')) && (await vis(p, '#dp-rows')), 'count ' + n);
  }
  await p.context().close();

  if (check) {
    p = await page(b, {extra: {jm_setsec: 'backup'}});
    await view(p, 'settings');
    ok('old backup choice', (await vis(p, '#dp-rows')) && (await vis(p, '#s-bdir')));
    await p.context().close();
  }

  p = await page(b, {width: 1280, height: 900});
  await view(p, 'tools');
  await shot(p, '6-narrow');
  if (check) {
    ok('tools menu', JSON.stringify(await texts(p, '#tool-nav button')) === JSON.stringify(['Print roll sheet', 'Encoding database', 'Serial numbers']) &&
      (await p.$$eval('#v-tools .panel', ps => ps.filter(x => x.checkVisibility()).length)) === 1, JSON.stringify(await texts(p, '#tool-nav button')));
    await p.fill('#t-customer', 'Acme');
    await p.click('#tool-nav button:nth-child(2)'); await p.waitForTimeout(150);
    ok('switch tool', (await vis(p, '#db-upc')) && !(await vis(p, '#t-customer')));
    await p.click('#tool-nav button:nth-child(1)'); await p.waitForTimeout(150);
    ok('values kept', (await p.inputValue('#t-customer')) === 'Acme');
    await p.click('#tool-nav button:nth-child(2)'); await p.waitForTimeout(150);
    await p.reload(); await p.waitForSelector('#jobs-body tr[data-id]'); await view(p, 'tools');
    ok('tool remembered', await vis(p, '#db-upc'));
    await p.evaluate(() => openSerialTool()); await p.waitForTimeout(700);
    ok('serial chip (narrow)', (await vis(p, '#ser-upc')) && (await p.evaluate(() => document.activeElement && document.activeElement.id === 'ser-upc')));
  }
  await p.context().close();

  p = await page(b, {theme: 'dark'});
  await view(p, 'tools');
  await shot(p, '4-dark');
  await p.context().close();

  p = await page(b, {width: 820, height: 1180});
  await view(p, 'tools');
  await shot(p, '5-tablet', true);
  if (check) ok('tablet', await p.evaluate(() => document.documentElement.scrollWidth <= innerWidth));
  await b.close();

  results.forEach(r => console.log(r));
  errs.forEach(e => console.log('ERR ' + e));
  process.exit(results.some(r => r.startsWith('FAIL')) || errs.length ? 1 : 0);
})().catch(e => { console.error(e.message.split('\n')[0]); results.forEach(r => console.log(r)); process.exit(2); });
