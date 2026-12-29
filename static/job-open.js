/* Who else has this job open, and what someone else saved while the Edit window was open. It warns; it never locks.
   Loaded before the page's own script: the names it uses from there ($, api, CURRENT...) are read when it runs. */
/* who-logic:start (tests/job_open_test.js runs this block) */
const WHO_BEAT = 15000, WHO_BEAT_EDIT = 5000;      // how often a page says it still has the job open
const WHO_IDLE = 15 * 60000;                       // nobody at this PC for this long: stop telling the others
const whoList = names => names.length < 2 ? names.join('') : names.slice(0, -1).join(', ') + ' and ' + names[names.length - 1];
/* others: [{name, doing}] from the server. me: the name on this PC, which another PC may use too. */
function whoText(others, me) {
  const said = {editing: ' editing this job now.', rolls: ' in Roll tracking on this job.', open: ' this job open.'};
  return Object.keys(said).map(doing => {
    const here = others.filter(o => o.doing === doing), unnamed = here.filter(o => !o.name).length;
    const names = [...new Set(here.filter(o => o.name).map(o => o.name === me ? `${o.name} (another PC)` : o.name))];
    if (unnamed) names.push(unnamed > 1 ? `${unnamed} other PCs` : 'another PC');
    if (!names.length) return '';
    const many = names.length > 1 || unnamed > 1, t = whoList(names) + (doing === 'open' ? (many ? ' have' : ' has') : many ? ' are' : ' is') + said[doing];
    return t[0].toUpperCase() + t.slice(1);
  }).filter(Boolean).join(' ');
}
/* Someone else saved fields that are in the Edit window. A box nobody touched here takes the new value.
   A box changed here keeps what was typed, and is listed as `mine` so the person can choose. */
function whoMerge(fields, typed, start, now) {
  return fields.filter(f => f in now).map(f => ({field: f, was: start[f], now: now[f], mine: typed[f] !== start[f] && typed[f] !== now[f]}));
}
/* who-logic:end */

const WHO = {key: '', job: null, at: 0, seq: 0, others: [], touched: Date.now(), auto: null};
let EDITING = null;                                // the open Edit window: {id, was (as saved), start (as shown), news, by, at}
const whoPc = (() => {
  try { let id = localStorage.getItem('jm_pc'); if (!id) localStorage.setItem('jm_pc', id = Math.random().toString(36).slice(2)); return id; }
  catch (_) { return ''; }
})();
const whoOn = id => $('#' + id).classList.contains('on');
function whoNow() {
  const away = Date.now() - WHO.touched > WHO_IDLE;
  if (jobOpen() && CURRENT) return {job: CURRENT.job.id, doing: away ? null : whoOn('ov-edit') || whoOn('ov-add') ? 'editing' : 'open'};
  // Roll tracking opens its first job by itself. That is nobody working on it until they press something there.
  if (whoOn('v-rolls') && WORK) return {job: WORK.job.id, doing: away || WHO.auto === WORK.job.id ? null : 'rolls'};
  return {job: null, doing: null};
}
function whoTick() {
  const s = whoNow(), key = [s.job, s.doing, operator()].join('|'), edit = EDITING && whoOn('ov-edit');
  if (s.job !== WHO.job) { WHO.job = s.job; WHO.others = []; }
  whoPaint();
  if (key !== WHO.key || (s.job && Date.now() - WHO.at >= (edit ? WHO_BEAT_EDIT : WHO_BEAT))) { WHO.key = key; whoSend(s); }
}
async function whoSend(s, leaving) {
  const seq = ++WHO.seq, e = EDITING && whoOn('ov-edit') && !EDITING.saving ? EDITING : null;
  WHO.at = Date.now();
  const body = {job: s.job, doing: s.doing, name: operator(), pc: whoPc, ...(e ? {was: e.was} : {})};
  let d;
  try { d = await api('/api/job-open', {method: 'POST', body, keepalive: !!leaving}); } catch (_) { d = {others: []}; }
  if (seq !== WHO.seq || leaving) return;
  WHO.others = d.others; whoPaint();
  if (d.saved && e && e === EDITING && !e.saving && whoOn('ov-edit')) editNews(d.saved);
}
function whoPaint() {
  const text = whoText(WHO.others, operator()), edit = WHO.others.some(o => o.doing === 'editing');
  [['jp-who', CURRENT && CURRENT.job.id], ['e-who', CURRENT && CURRENT.job.id], ['ad-who', CURRENT && CURRENT.job.id], ['w-who', WORK && WORK.job.id]].forEach(([id, job]) => {
    const el = $('#' + id), t = job === WHO.job ? text : ''; if (!el) return;
    if (el.textContent !== t) el.textContent = t;
    el.hidden = !t; el.classList.toggle('edit', edit);
  });
}
/* ── the Edit window ── */
const E_LABEL = {title: 'Item / description', job_ticket: 'Job ticket #', customer: 'Customer', due_date: 'Due date', notes: 'Notes', inlay_type: 'Inlay type',
  part_number: 'Item code', po_number: 'PO #', label_size: 'Label size', ribbon: 'Ribbon', material: 'Material', ribbon_color: 'Colored ribbon'};
const E_ALL = Object.keys(E_LABEL);
const eShown = (f, v) => f === 'due_date' ? dueIso(v || '') || '' : v || '';      // a saved value as its box shows it
const eGet = f => f === 'ribbon_color' ? ($('#e-colored').checked ? $('#e-rcolor').value : '') : $('#e-' + (f === 'title' ? 'title_' : f)).value;
function eSet(f, v) {
  if (f === 'ribbon_color') return setRibbonFields('e', $('#e-material').value, v);
  $('#e-' + (f === 'title' ? 'title_' : f)).value = v; ribbonPreview('e');
}
const eTyped = () => Object.fromEntries(E_ALL.map(f => [f, eGet(f)]));
function editStart(j) {
  EDITING = {id: j.id, was: Object.fromEntries(E_ALL.map(f => [f, (f === 'ribbon' ? j.ribbon_text : j[f]) || ''])), start: eTyped(), news: {}, by: null, at: null, saving: false};
  $('#e-saved').hidden = true; $('#e-saved').innerHTML = '';
  whoTick();
}
/* Put what someone else saved in front of the person. After this, Save changes goes through: they have seen it. */
function editNews(saved) {
  const e = EDITING, now = Object.fromEntries(Object.entries(saved.now).map(([f, v]) => [f, eShown(f, v)]));
  whoMerge(E_ALL, eTyped(), e.start, now).forEach(c => {
    e.news[c.field] = {was: c.field in e.news ? e.news[c.field].was : c.was, now: c.now, mine: c.mine};
    e.start[c.field] = c.now; if (c.field === 'due_date') E_DUE = c.now;
    if (!c.mine) eSet(c.field, c.now);
  });
  Object.assign(e.was, saved.now); e.by = saved.by; e.at = saved.at;
  editNewsDraw(); $('#e-saved').scrollIntoView({block: 'nearest'});
}
function editNewsDraw() {
  const e = EDITING, el = $('#e-saved'), list = Object.entries(e.news);
  const say = (f, v) => !v ? 'blank' : f === 'due_date' ? dueMD(v) + '/' + v.slice(0, 4) : v;
  el.innerHTML = `<b>${esc(e.by || 'Someone else')} saved this job${e.at ? ' ' + esc(ago(e.at)) : ''}, while you had it open.</b><ul>${list.map(([f, n]) =>
    `<li><b>${E_LABEL[f]}</b>: now <q>${esc(say(f, n.now))}</q>${n.mine ? `. Your change is still in the box and replaces it when you save. <button type="button" class="btn sm" onclick="editTheirs('${f}')">Use theirs</button>`
      : ` <span class="sub">(was ${esc(say(f, n.was))})</span>`}</li>`).join('')}</ul>`;
  el.hidden = !list.length;
}
function editTheirs(f) { const n = EDITING.news[f]; eSet(f, n.now); n.mine = false; editNewsDraw(); }

function whoStart() {
  const here = ev => { if (!ev.isTrusted) return; WHO.touched = Date.now(); if (ev.type !== 'pointermove' && ev.target.closest && ev.target.closest('#v-rolls')) WHO.auto = null; };
  ['pointerdown', 'pointermove', 'keydown', 'wheel'].forEach(t => document.addEventListener(t, here, {capture: true, passive: true}));
  addEventListener('pagehide', () => { if (WHO.job) { WHO.key = ''; whoSend({job: null, doing: null}, true); } });
  setInterval(whoTick, 1000);
}
