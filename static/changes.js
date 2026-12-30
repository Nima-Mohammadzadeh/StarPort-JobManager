/* What others changed while nobody was at this PC (Jobs screen). Nobody signs in, so "last here" is kept on the PC.
   Loaded before the page's own script: it uses its helpers ($, api, esc, pref, setPref, dueMD, dueIso) once the page runs. */
/* changes-logic:start (tests/changes_test.js) */
const NEWS_AWAY = 60 * 60e3;          // this long without a touch counts as away
const NEWS_HERE = 2 * 60e3;           // someone who touched the page this recently has seen what is on it
const NEWS_KEEP = 7 * 864e5;          // a list nobody clears goes after a week
/* seen: {id: newest activity there, at: when} from the last time someone was here, or null on a new PC.
   spans: the times away still on the list, each {from, to, at: when they left, back: when they returned}.
   touched: the last mouse move, tap or key. newest: the newest activity id now. Returns both as they are now. */
function newsStep(seen, spans, touched, now, newest) {
  spans = spans.filter(s => now - s.back < NEWS_KEEP && s.to <= newest);         // ids go down when a backup is restored
  if (now - touched > NEWS_HERE) return {seen, spans};
  if (seen && touched - seen.at >= NEWS_AWAY && newest > seen.id) spans = [...spans, {from: seen.id, to: newest, at: seen.at, back: now}];
  return {seen: {id: newest, at: touched}, spans};
}
/* "today 09:12", "yesterday 16:40" or "Fri 12/26 16:40" */
function newsWhen(at, now) {
  const d = new Date(at), t = new Date(now), y = new Date(t.getFullYear(), t.getMonth(), t.getDate() - 1), two = n => String(n).padStart(2, '0');
  const day = d.toDateString() === t.toDateString() ? 'today' : d.toDateString() === y.toDateString() ? 'yesterday'
    : `${['Sun', 'Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat'][d.getDay()]} ${d.getMonth() + 1}/${d.getDate()}`;
  return `${day} ${two(d.getHours())}:${two(d.getMinutes())}`;
}
/* The words beside the ticket numbers. */
function newsText(l, dueText) {
  const by = l.who ? ` by ${l.who}` : '', who = l.who ? ` (${l.who})` : '';
  if (l.kind === 'new') return (l.jobs.length > 1 ? `${l.jobs.length} jobs for ` : 'Added for ') + l.customer + by;
  if (l.kind === 'hold') return `${l.customer}: ${l.hold}${who}`;
  if (l.kind === 'due') return `${l.customer}: ${l.due ? 'now due ' + dueText(l.due) : 'due date removed'}${who}`;
  return `${l.customer}: completed${by}`;
}
/* changes-logic:end */
const NEWS_KIND = {new: ['New', 'running'], hold: ['On hold', 'hold'], due: ['Due date', 'due'], done: ['Finished', 'complete']};
const NEWS_LINES = 5, NEWS_TICKETS = 6;
let NEWS = [], NEWS_ALL = false, NEWS_FOR = '', NEWS_TOUCH = Date.now();        // opening the page counts as being here

function newsSaved(key, empty) { try { return JSON.parse(pref(key, '')) || empty; } catch (_) { return empty; } }
function newsTouch() {
  const last = NEWS_TOUCH; NEWS_TOUCH = Date.now();
  if (NEWS_TOUCH - last >= NEWS_AWAY) poll();                                   // back at the PC: show the list now
}
['pointermove', 'pointerdown', 'keydown', 'wheel'].forEach(e => document.addEventListener(e, newsTouch, {capture: true, passive: true}));

/* Called with every stamp the page fetches. */
async function newsCheck(stamp) {
  const step = newsStep(newsSaved('seen', null), newsSaved('news', []), NEWS_TOUCH, Date.now(), stampActivity(stamp));
  setPref('seen', JSON.stringify(step.seen)); setPref('news', JSON.stringify(step.spans));
  const want = step.spans.length ? stamp + JSON.stringify(step.spans) : '';
  if (want === NEWS_FOR) return;
  if (!want) { NEWS_FOR = ''; NEWS = []; newsDraw(); return; }
  let d; try { d = await api('/api/changes?between=' + step.spans.map(s => `${s.from}-${s.to}`).join(',')); } catch (_) { return; }
  NEWS_FOR = want; NEWS = d.items;
  if (!NEWS.length) setPref('news', '[]');
  newsDraw();
}
function newsDraw() {
  const box = $('#news'), spans = newsSaved('news', []); box.hidden = !NEWS.length || !spans.length;
  if (box.hidden) { box.innerHTML = box.dataset.html = ''; return; }
  const shown = NEWS_ALL ? NEWS : NEWS.slice(0, NEWS_LINES), cut = NEWS.length > NEWS_LINES || NEWS.some(l => l.jobs.length > NEWS_TICKETS);
  const dueText = s => dueIso(s) ? dueMD(s) : s;
  const html = `<div class="news-hd"><b>Since ${newsWhen(Math.min(...spans.map(s => s.at)), Date.now())}</b><span class="sub">What others changed since this PC was last used</span>
      <button class="btn sm" onclick="newsClear()">Clear all</button></div>
    ${shown.map(l => { const [word, color] = NEWS_KIND[l.kind], jobs = NEWS_ALL ? l.jobs : l.jobs.slice(0, NEWS_TICKETS), more = l.jobs.length - jobs.length;
      return `<div class="news-row"><span class="attn-kind k-${color}">${word}</span><div class="attn-w">${jobs.map(j =>
        `<button class="attn-tk" onclick="openJob(${j.id})">${esc(j.ticket)}</button>`).join(' ')}${more ? ` and ${more} more` : ''} ${esc(newsText(l, dueText))}</div></div>`; }).join('')}
    ${cut ? `<button class="attn-link" aria-expanded="${NEWS_ALL}" onclick="NEWS_ALL=!NEWS_ALL;newsDraw()">${NEWS_ALL ? 'Show less' : `Show all (${NEWS.length})`}</button>` : ''}`;
  if (box.dataset.html !== html) { box.innerHTML = html; box.dataset.html = html; }     // a refresh leaves the focus alone
}
function newsClear() { setPref('news', '[]'); NEWS = []; NEWS_FOR = ''; NEWS_ALL = false; newsDraw(); }
