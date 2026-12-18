// Before/after screenshots of the New job window in the sandbox (http://127.0.0.1:5051).
// Usage: node shoot.js before|after   (checks run only for "after")
const {chromium} = require('playwright');
const path = require('path');
const PREFIX = process.argv[2] || 'shot';
const check = PREFIX === 'after';
const OUT = __dirname;
const BASE = 'http://127.0.0.1:5051';
const results = [], errs = [];
const ok = (name, cond, info = '') => results.push(`${cond ? 'PASS' : 'FAIL'}  ${name}${info ? '  — ' + info : ''}`);

async function page(b, {width = 1920, height = 1080, theme = 'light'} = {}) {
  const ctx = await b.newContext({viewport: {width, height}});
  const p = await ctx.newPage();
  p.on('pageerror', e => errs.push('pageerror: ' + e.message));
  p.on('console', m => { if (m.type() === 'error') errs.push('console: ' + m.text()); });
  p.on('response', r => { if (r.status() >= 400) errs.push('http ' + r.status() + ' ' + r.request().method() + ' ' + r.url()); });
  await p.addInitScript(t => { localStorage.setItem('jm_operator', 'Priya'); localStorage.setItem('jm-theme', t); }, theme);
  await p.goto(BASE);
  await p.waitForSelector('#jobs-body tr[data-id]');
  await p.evaluate(() => openNewJob());
  await p.waitForTimeout(400);
  return p;
}
const shot = (p, name) => p.screenshot({path: path.join(OUT, `${PREFIX}-${name}.png`)});
const vis = (p, sel) => p.evaluate(s => { const e = document.querySelector(s); return !!(e && e.checkVisibility({visibilityProperty: true})); }, sel);
const text = (p, sel) => p.evaluate(s => { const e = document.querySelector(s); return e ? e.textContent.trim() : null; }, sel);

// The mock's job: everything but Item / description, then Create.
async function fillStandard(p, customer = 'Tops Products') {
  const upc = await p.evaluate(async () => { const j = await (await fetch('/api/jobs')).json(); return (j.jobs || j).find(x => x.upc).upc; });
  await p.fill('#n-ticket', '2022880'); await p.fill('#n-po', '4500128833');
  await p.fill('#n-customer', customer);
  await p.fill('#n-part', '106-STK006E'); await p.fill('#n-size', '1" x 2"'); await p.fill('#n-inlay', 'Dogbone');
  await p.fill('#n-notes', 'Customer wants rolls wound out.');
  await p.fill('#n-upc', upc); await p.waitForTimeout(700);
  await p.click('#n-smode button[data-m=auto]');
  await p.fill('#n-qty', '10000'); await p.fill('#n-ov', '2'); await p.fill('#n-lpr', '1000');
  await p.waitForTimeout(700);
  await p.click('#n-create'); await p.waitForTimeout(300);
}
// The window's box, and whether its body scrolls inside itself.
const fit = p => p.evaluate(() => {
  const m = document.querySelector('#ov-new .modal').getBoundingClientRect(), b = document.querySelector('#ov-new .m-body');
  return {bottom: Math.round(m.bottom), width: Math.round(m.width), inner: b.scrollHeight - b.clientHeight, page: document.querySelector('#ov-new').scrollHeight - innerHeight};
});

(async () => {
  const b = await chromium.launch();

  let p = await page(b);
  await fillStandard(p);
  await shot(p, '1-standard');
  if (check) {
    const f = await fit(p);
    ok('fits', f.bottom <= 1080 && f.inner <= 1 && f.page <= 1, JSON.stringify(f));
    const box = await p.evaluate(() => { const m = document.querySelector('#ov-new .modal').getBoundingClientRect(); return {w: Math.round(m.width), h: Math.round(m.height)}; });
    ok('compact', box.w <= 1000 && box.h <= 600, JSON.stringify(box));
    ok('totals in the title bar', await p.evaluate(() => !!document.querySelector('#ov-new .m-head #n-strip')));
    const rowH = await p.evaluate(() => Math.max(...[...document.querySelectorAll('#n-tlist label')].map(l => Math.round(l.getBoundingClientRect().height))));
    ok('one-line template rows', rowH <= 30, 'tallest ' + rowH);
    ok('strip', await text(p, '#ns-total .v') === '10,200' && await text(p, '#ns-rolls .v') === '11',
      `${await text(p, '#ns-total')} | ${await text(p, '#ns-rolls')}`);
    const tops = await p.evaluate(() => ['#n-ticket', '#n-due', '#n-po'].map(s => Math.round(document.querySelector(s).getBoundingClientRect().top)));
    ok('three across', Math.max(...tops) - Math.min(...tops) <= 2, tops.join(','));
    ok('inline error', await p.evaluate(() => document.querySelector('#n-title').classList.contains('bad')) && await vis(p, '.nj-err[data-for=title]'));
    ok('footer', await text(p, '#n-msg') === '1 field needs attention: Item / description', await text(p, '#n-msg'));
    await p.fill('#n-title', 'Hang tag'); await p.waitForTimeout(100);
    ok('fix clears', !(await p.evaluate(() => document.querySelector('#n-title').classList.contains('bad'))) && !(await vis(p, '.nj-err[data-for=title]')) && await text(p, '#n-msg') === '',
      await text(p, '#n-msg'));
    await p.fill('#n-ticket', String(2000000 + Date.now() % 1000000)); await p.waitForTimeout(500);   // its own ticket, so later shots don't see a duplicate
    await p.click('#n-create');
    await p.waitForFunction(() => !document.querySelector('#ov-new').classList.contains('on'), null, {timeout: 8000}).catch(() => {});
    const closed = await p.evaluate(() => !document.querySelector('#ov-new').classList.contains('on'));
    const toast = await p.evaluate(() => [...document.querySelectorAll('.toast, #toasts *')].map(e => e.textContent).join(' | '));
    ok('creates', closed && /created/.test(toast), toast.slice(0, 120));
  }
  await p.context().close();

  if (check) {   // a long customer name must not widen the window or make it scroll
    p = await page(b);
    await fillStandard(p, 'Tops Products International Packaging Division Holdings');
    const f = await fit(p);
    ok('fits with a long name', f.bottom <= 1080 && f.inner <= 1 && f.page <= 1 && f.width <= 1000, JSON.stringify(f));
    await p.context().close();
  }

  p = await page(b);
  await p.click('#n-type button[data-t=special]');
  await p.fill('#n-customer', 'Contoso Footwear'); await p.fill('#n-title', 'Shoe box label'); await p.fill('#n-qty', '500');
  await p.waitForTimeout(500);
  await shot(p, '2-special');
  if (check) ok('special strip', await text(p, '#ns-serials .v') === 'None', await text(p, '#ns-serials'));
  await p.context().close();

  p = await page(b, {theme: 'dark'});
  await fillStandard(p);
  await shot(p, '3-dark');
  await p.context().close();

  p = await page(b, {width: 820, height: 1180});
  await fillStandard(p);
  await shot(p, '4-tablet');
  if (check) ok('tablet', await p.evaluate(() => document.documentElement.scrollWidth <= innerWidth && document.querySelector('#ov-new').scrollWidth <= innerWidth));
  await p.context().close();
  await b.close();

  results.forEach(r => console.log(r));
  errs.forEach(e => console.log('ERR ' + e));
  process.exit(results.some(r => r.startsWith('FAIL')) || errs.length ? 1 : 0);
})().catch(e => { console.error(e.message.split('\n')[0]); results.forEach(r => console.log(r)); process.exit(2); });
