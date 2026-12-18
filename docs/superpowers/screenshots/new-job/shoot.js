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

async function page(b, {width = 1920, height = 1080, theme = 'light', operator = 'Priya'} = {}) {
  const ctx = await b.newContext({viewport: {width, height}});
  const p = await ctx.newPage();
  p.on('pageerror', e => errs.push('pageerror: ' + e.message));
  p.on('console', m => { if (m.type() === 'error') errs.push('console: ' + m.text()); });
  p.on('response', r => { if (r.status() >= 400) errs.push('http ' + r.status() + ' ' + r.request().method() + ' ' + r.url()); });
  await p.addInitScript(([t, who]) => { if (who) localStorage.setItem('jm_operator', who); localStorage.setItem('jm-theme', t); }, [theme, operator]);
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
  await p.fill('#n-part', '106-STK051E'); await p.fill('#n-ribbon', 'AXR7+');   // size and inlay come from the stock list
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
    ok('about 10% larger', box.w >= 1095 && box.w <= 1105 && box.h <= 680, JSON.stringify(box));
    const mid = await p.evaluate(() => { const m = document.querySelector('#ov-new .modal').getBoundingClientRect(); return {x: Math.round(m.left + m.width / 2), y: Math.round(m.top + m.height / 2)}; });
    ok('centred', Math.abs(mid.x - 960) <= 2 && Math.abs(mid.y - 540) <= 2, JSON.stringify(mid));
    const names = await p.evaluate(() => { const s = document.querySelector('#n-by'); return {tag: s.tagName, value: s.value, opts: [...s.options].map(o => o.textContent)}; });
    ok('name is a dropdown', names.tag === 'SELECT' && names.value === 'Priya' && ['Sam', 'Dana'].every(n => names.opts.includes(n)) && !names.opts.includes('System'), JSON.stringify(names));
    const st = async () => p.evaluate(() => ({size: document.querySelector('#n-size').value, inlay: document.querySelector('#n-inlay').value, msg: document.querySelector('#n-stock-msg').textContent}));
    const s1 = await st();
    ok('stock fills size and inlay', s1.size === '1.764 x 0.7188' && s1.inlay === 'EOS-241-M830' && /stock list/.test(s1.msg), JSON.stringify(s1));
    await p.fill('#n-part', '106-stk052e'); const s2 = await st();
    ok('another stock part replaces them', s2.size === '1.85 x 0.91' && s2.inlay === 'EOS-261-M830', JSON.stringify(s2));
    await p.fill('#n-size', '2 x 1'); await p.fill('#n-part', '106-STK006E'); const s3 = await st();
    ok('a typed size is kept', s3.size === '2 x 1' && s3.inlay === 'EOS-241-M730' && s3.msg === '', JSON.stringify(s3));
    await p.fill('#n-size', ''); await p.fill('#n-part', '106-STK051E');
    ok('no totals strip', await p.evaluate(() => !document.querySelector('#n-strip') && document.querySelector('#ov-new .m-head').children.length === 2));
    const rowH = await p.evaluate(() => Math.max(...[...document.querySelectorAll('#n-tlist label')].map(l => Math.round(l.getBoundingClientRect().height))));
    ok('one-line template rows', rowH <= 30, 'tallest ' + rowH);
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
    const made = await p.evaluate(async () => { const j = await (await fetch('/api/jobs')).json(); const row = (j.jobs || j).find(x => x.ribbon === 'AXR7+'); const m = await (await fetch('/api/meta')).json(); return {ribbon: row && row.ribbon, ribbons: m.ribbons, parts: m.parts}; });
    ok('ribbon saved, lists offered', made.ribbon === 'AXR7+' && ['AWR1', 'AWXFH', 'AXR1', 'AXR7+'].every(r => made.ribbons.includes(r)) && made.parts.includes('106-STK032E'), JSON.stringify(made).slice(0, 160));
    const lists = await p.evaluate(() => ({part: document.querySelector('#n-part').getAttribute('list'), ribbon: document.querySelector('#n-ribbon').getAttribute('list'), n: document.querySelectorAll('#dl-ribbons option').length}));
    ok('part and ribbon pick or type', lists.part === 'dl-parts' && lists.ribbon === 'dl-ribbons' && lists.n >= 4, JSON.stringify(lists));
    await p.evaluate(() => openBatch()); await p.waitForTimeout(300);
    const bb = await p.evaluate(() => { const s = document.querySelector('#b-by'); return {tag: s.tagName, value: s.value, opts: [...s.options].map(o => o.textContent), part: document.querySelector('#b-body input[data-k=part_number]').getAttribute('list')}; });
    ok('batch add name dropdown', bb.tag === 'SELECT' && bb.value === 'Priya' && bb.opts.includes('Sam') && bb.part === 'dl-parts', JSON.stringify(bb));
    const bc = await p.evaluate(() => ({last: document.querySelector('#b-head th:nth-last-child(2)').textContent, list: document.querySelector('#b-body tr td:nth-last-child(2) input').getAttribute('list'), wide: document.querySelector('#ov-batch .modal').scrollWidth - document.querySelector('#ov-batch .modal').clientWidth}));
    ok('batch add ribbon column, last', bc.last === 'Ribbon' && bc.list === 'dl-ribbons' && bc.wide <= 1, JSON.stringify(bc));
    await p.screenshot({path: path.join(OUT, `${PREFIX}-5-batch.png`)});
  }
  await p.context().close();

  if (check) {   // a long customer name must not widen the window or make it scroll
    p = await page(b);
    await fillStandard(p, 'Tops Products International Packaging Division Holdings');
    const f = await fit(p);
    ok('fits with a long name', f.bottom <= 1080 && f.inner <= 1 && f.page <= 1 && f.width <= 1105, JSON.stringify(f));
    await p.context().close();
  }

  if (check) {   // nobody's name saved on this PC: Create asks for it, picking one clears it, and a new name can be added
    p = await page(b, {operator: ''});
    await p.click('#n-type button[data-t=special]');
    await p.fill('#n-customer', 'Contoso Footwear'); await p.fill('#n-title', 'Shoe box label');
    await p.click('#n-create'); await p.waitForTimeout(300);
    ok('asks for a name', await text(p, '#n-msg') === '1 field needs attention: Your name' && await p.evaluate(() => document.querySelector('#n-by').classList.contains('bad')), await text(p, '#n-msg'));
    await p.selectOption('#n-by', 'Sam'); await p.waitForTimeout(100);
    ok('picking a name clears it', await text(p, '#n-msg') === '' && !(await p.evaluate(() => document.querySelector('#n-by').classList.contains('bad'))), await text(p, '#n-msg'));
    await p.click('#n-by-add'); await p.waitForTimeout(200);
    const blank = await p.evaluate(() => document.querySelector('#nm-input').value);
    await p.keyboard.press('Tab'); await p.keyboard.press('Escape'); await p.waitForTimeout(200);   // Escape away from the box still cancels
    ok('cancel keeps the name', blank === '' && await p.evaluate(() => document.querySelector('#n-by').value === 'Sam' && !document.querySelector('#ov-name').classList.contains('on') && document.querySelector('#ov-new').classList.contains('on')));
    await p.click('#n-by-add'); await p.waitForTimeout(200);
    await p.fill('#nm-input', 'Lee'); await p.click('#nm-ok'); await p.waitForTimeout(200);
    const v = await p.evaluate(() => ({value: document.querySelector('#n-by').value, open: document.querySelector('#ov-new').classList.contains('on'), first: document.querySelector('#n-by').options[1].textContent, focus: document.activeElement.id}));
    ok('add a name', v.value === 'Lee' && v.open && v.first === 'Lee' && v.focus === 'n-by', JSON.stringify(v));
    await p.context().close();
  }

  if (check) {   // a short laptop screen keeps the normal size, so Create stays in view
    p = await page(b, {width: 1366, height: 768});
    await fillStandard(p);
    const c = await p.evaluate(() => ({create: Math.round(document.querySelector('#n-create').getBoundingClientRect().bottom), w: Math.round(document.querySelector('#ov-new .modal').getBoundingClientRect().width)}));
    ok('short screen', c.create <= 768 && c.w === 1000, JSON.stringify(c));
    await p.context().close();
  }

  p = await page(b);
  await p.click('#n-type button[data-t=special]');
  await p.fill('#n-customer', 'Contoso Footwear'); await p.fill('#n-title', 'Shoe box label'); await p.fill('#n-qty', '500');
  await p.waitForTimeout(500);
  await shot(p, '2-special');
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
