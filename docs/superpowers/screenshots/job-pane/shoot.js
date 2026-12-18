// Before/after screenshots of the job pane in the sandbox (http://127.0.0.1:5051).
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
  await p.addInitScript(t => { localStorage.setItem('jm_operator', 'Sam'); localStorage.setItem('jm-theme', t); }, theme);
  await p.goto(BASE);
  await p.waitForSelector('#jobs-body tr[data-id]');
  await p.evaluate(() => { window.askName = async () => 'Sam'; });
  return p;
}
async function openTicket(p, ticket) {
  await p.evaluate(() => { if (jobOpen()) closeDrawer(); });
  await p.waitForTimeout(250);
  await p.locator('#jobs-body tr[data-id]', {hasText: ticket}).first().click();
  await p.waitForSelector('#job-pane.on');
  await p.waitForFunction(t => { try { return CURRENT.job.job_ticket === t; } catch (e) { return false; } }, ticket);
  await p.waitForTimeout(300);
}
const shot = (p, name) => p.screenshot({path: path.join(OUT, `${PREFIX}-${name}.png`)});
const frontTexts = p => p.$$eval('#job-pane .d-actions > .btn', bs => bs.filter(b => b.offsetParent).map(b => b.textContent.trim()));

(async () => {
  const b = await chromium.launch();
  const check = PREFIX === 'after';

  let p = await page(b);
  await openTicket(p, '40121');
  await shot(p, '1-in-progress');
  if (check) {
    const c = await p.evaluate(() => {
      const bg = e => getComputedStyle(e).backgroundColor;
      const pane = document.querySelector('#job-pane'), secs = [...document.querySelectorAll('#job-pane .d-sec')];
      return {pane: bg(pane), secs: secs.map(bg), radius: secs.map(e => parseFloat(getComputedStyle(e).borderTopLeftRadius)), head: bg(document.querySelector('#job-pane .d-head'))};
    });
    ok('sections are cards on a darker background', c.secs.length >= 2 && c.secs.every(b => b !== c.pane && b !== 'rgba(0, 0, 0, 0)') && c.radius.every(r => r >= 8) && c.head !== c.pane, JSON.stringify(c));
  }
  if (check) ok('front buttons', JSON.stringify(await frontTexts(p)) === JSON.stringify(['Mark complete', 'Roll tracking', 'Open folder', 'Edit']), JSON.stringify(await frontTexts(p)));
  await p.click('#jm-more summary');
  await p.waitForTimeout(150);
  await shot(p, '2-more-open');
  if (check) ok('desktop menu inside pane', await p.evaluate(() => document.querySelector('#jm-more .menu').getBoundingClientRect().right <= document.querySelector('#job-pane').getBoundingClientRect().right + 1));
  if (check) {
    await p.keyboard.press('Escape');
    await p.waitForTimeout(150);
    ok('esc closes menu only', await p.evaluate(() => !document.querySelector('#jm-more').open && !!document.querySelector('#job-pane.on')));
    await p.click('#jm-more summary');
    await p.locator('#jm-more .menu .btn', {hasText: 'Add to priority'}).click();
    await p.waitForTimeout(400);
    ok('pick closes menu', await p.evaluate(() => !(document.querySelector('#jm-more') || {}).open));
    await p.click('#jm-more summary');
    await p.evaluate(() => openOv('ov-add'));
    await p.keyboard.press('Escape');
    await p.waitForTimeout(150);
    ok('esc closes a dialog before the menu', await p.evaluate(() => !document.querySelector('#ov-add').classList.contains('on')));
    await p.evaluate(() => { closeOv('ov-add'); document.querySelector('#jm-more').open = false; });
    await p.click('#jm-more summary');
    const realSet = await p.evaluate(() => { window._setStatus = setStatus; window.setStatus = () => {}; return true; });
    await p.selectOption('#jm-status', 'Complete');
    await p.waitForTimeout(150);
    ok('choosing a status closes the menu', await p.evaluate(() => !document.querySelector('#jm-more').open));
    await p.evaluate(() => { window.setStatus = window._setStatus; document.querySelector('#jm-more').open = true; });
    const rm = p.locator('#jm-more .menu .btn', {hasText: 'Remove from priority'});
    if (await rm.count()) { await rm.click(); await p.waitForTimeout(400); }
  }
  await openTicket(p, '40161');
  await shot(p, '3-pending');
  await openTicket(p, '40170');
  await shot(p, '4-special');
  if (check) ok('special job front buttons', JSON.stringify(await frontTexts(p)) === JSON.stringify(['Start job', 'Roll tracking', 'Open folder', 'Edit']), JSON.stringify(await frontTexts(p)));
  await p.context().close();

  p = await page(b, {theme: 'dark'});
  await openTicket(p, '40121');
  await shot(p, '5-dark');
  await p.context().close();

  p = await page(b, {width: 820, height: 1180});
  await openTicket(p, '40121');
  await shot(p, '6-tablet');
  if (check) {
    await p.click('#jm-more summary');
    await p.waitForTimeout(150);
    const fit = await p.evaluate(() => {
      const m = document.querySelector('#jm-more .menu').getBoundingClientRect();
      const pane = document.querySelector('#job-pane').getBoundingClientRect();
      return {hs: document.documentElement.scrollWidth <= innerWidth, menu: m.right <= pane.right + 1, m: Math.round(m.right), pr: Math.round(pane.right)};
    });
    ok('tablet fit', fit.hs && fit.menu, JSON.stringify(fit));
  }
  await b.close();

  results.forEach(r => console.log(r));
  errs.forEach(e => console.log('ERR ' + e));
  process.exit(results.some(r => r.startsWith('FAIL')) || errs.length ? 1 : 0);
})().catch(e => { console.error(e); process.exit(2); });
