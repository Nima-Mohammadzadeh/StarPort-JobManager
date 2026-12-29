/* Due date calendar: the week's jobs on the day they are due. Loaded after the page's own script and uses its helpers
   ($, api, esc, fmt, toast, ask, dueIso, localIso). A move saves the job's due date the same way Edit does. */
/* calendar-logic:start */
const CAL_OPEN = ['Pending', 'In Progress', 'On Hold'];
const calDate = iso => { const [y, m, d] = iso.split('-').map(Number); return new Date(y, m - 1, d); };
/* n days after a YYYY-MM-DD date. Counted in calendar days, so a clock change never moves it. */
function calAdd(iso, n) { const d = calDate(iso); d.setDate(d.getDate() + n); return localIso(d); }
function calMonday(iso) { return calAdd(iso, -((calDate(iso).getDay() + 6) % 7)); }
/* The job's due date, or null when it has none or it isn't a real date (ASAP, 13/45/26). */
function calDue(j) {
  const iso = dueIso(String(j.due_date || ''));
  return iso && /^\d{4}-\d{2}-\d{2}$/.test(iso) && calAdd(iso, 0) === iso ? iso : null;
}
function calOrder(a, b) {
  return CAL_OPEN.includes(b.status) - CAL_OPEN.includes(a.status) || (a.priority_rank || 1e9) - (b.priority_rank || 1e9)
    || String(a.job_ticket || a.job_number).localeCompare(String(b.job_ticket || b.job_number), undefined, {numeric: true});
}
/* The week that starts on monday. Saturday and Sunday only show when a job is due then, or when it is that day.
   late: open jobs from other weeks whose date has passed. none: open jobs with no date that can be read.
   A day's labels and share done count its open jobs only. */
function calWeek(jobs, monday, today) {
  const days = [0, 1, 2, 3, 4, 5, 6].map(n => ({iso: calAdd(monday, n), jobs: []})), late = [], none = [];
  jobs.forEach(j => {
    if (j.status === 'Cancelled') return;
    const due = calDue(j), day = days.find(d => d.iso === due), open = CAL_OPEN.includes(j.status);
    if (day) day.jobs.push(j); else if (open && !due) none.push(j); else if (open && due < today) late.push(j);
  });
  days.forEach(d => {
    d.jobs.sort(calOrder); d.open = d.jobs.filter(j => CAL_OPEN.includes(j.status));
    d.labels = d.open.reduce((a, j) => a + (j.quantity || 0), 0);
    d.done = d.open.reduce((a, j) => a + (j.roll_qty ? (j.quantity || 0) * j.roll_done_qty / j.roll_qty : 0), 0);
  });
  const byDue = (a, b) => calDue(a).localeCompare(calDue(b)) || calOrder(a, b);
  return {days: days.filter((d, i) => i < 5 || d.jobs.length || d.iso === today), late: late.sort(byDue), none: none.sort(calOrder)};
}
const calJobs = n => `${n} job${n === 1 ? '' : 's'}`;
/* calendar-logic:end */
const calShort = (iso, o = {month: 'short', day: 'numeric'}) => calDate(iso).toLocaleDateString('en-US', o);
const calDayName = iso => calShort(iso, {weekday: 'short', month: 'short', day: 'numeric'});
const calName = j => j.job_ticket || j.job_number;
let CAL = null, CAL_REQ = 0, CAL_FROM = null, CAL_DRAG = null, CAL_BUSY = false, CAL_UNDO = null;   // CAL_FROM: the Monday shown, null for this week

VIEW_TITLES.calendar = 'Due date calendar';
async function loadCalendar(live) {
  const req = ++CAL_REQ; let d;
  try { d = await api('/api/jobs?view=active'); }
  catch (e) { if (req === CAL_REQ) loadErr('cal-err', 'the calendar', e, loadCalendar); return; }
  if (req !== CAL_REQ) return;
  loadErr('cal-err');
  if (live === true && CAL) glowChanges(CAL, d.jobs, j => 'j' + j.id, jobFacts);
  CAL = d.jobs;
  if (!CAL_DRAG) renderCalendar();       // a drag under way is drawn again when it ends
}
const calMondayShown = () => CAL_FROM || calMonday(localIso());
function calWeekGo(n) {
  const m = n ? calAdd(calMondayShown(), 7 * n) : null;
  CAL_FROM = m === calMonday(localIso()) ? null : m; renderCalendar();
}
function calCard(j, today, showDue) {
  const open = CAL_OPEN.includes(j.status), due = calDue(j), name = esc(calName(j));
  const tags = [j.status === 'On Hold' ? '<span class="cal-tag hold">On hold</span>' : '',
    showDue && j.due_date ? `<span class="${due ? 'due-late' : ''}">${due ? 'due ' + esc(calShort(due)) : esc(j.due_date)}</span>` : '',
    open && j.roll_total ? `<span>${j.roll_done}/${j.roll_total} rolls</span>` : ''].join('');
  return `<div class="cal-b${open ? '' : ' fin'}" role="listitem" data-id="${j.id}" data-fx="j${j.id}" ${open ? 'draggable="true"' : ''} style="--sc:${STATUS_COLOR[j.status] || 'var(--line-strong)'}">
    <span class="cal-h"><button class="cal-open" onclick="openJob(${j.id})" title="Open the job"><b>${name}</b>${j.priority_rank && open ? ` <span class="rank" title="Priority">#${j.priority_rank}</span>` : ''}</button></span>
    <span>${esc(j.customer)}</span><span class="cal-t" title="${esc(j.title)}">${esc(j.title)}</span>
    <span class="cal-m">${open ? `<span><b>${fmt(j.quantity || 0)}</b> labels</span>` : '✓ Complete'}${tags}
      ${open ? `<button class="btn sm" onclick="calMove(${j.id})" aria-label="Move ${name} to another day">Move</button>` : ''}</span></div>`;
}
function calDayHtml(d, today, most) {
  const past = d.iso < today, n = d.open.length, fin = d.jobs.length - n, pct = d.labels ? Math.round(d.done / d.labels * 100) : 0;
  const total = n ? `<b>${fmt(d.labels)}</b> labels` : 'No open jobs';
  return `<section class="cal-col${d.iso === today ? ' today' : ''}" ${past ? '' : `data-day="${d.iso}"`} aria-label="${esc(calDayName(d.iso))}">
    <h3>${esc(d.iso === today ? 'Today, ' + calShort(d.iso) : calDayName(d.iso))}</h3>
    <div class="cal-sum"><span>${total}</span><span>${n ? calJobs(n) : ''}${fin ? `${n ? ', ' : ''}${fin} done` : ''}</span>
      <div class="cal-bar" title="${pct}% of these labels are encoded" aria-hidden="true"><i style="width:${most ? d.labels / most * 100 : 0}%"><i style="width:${pct}%"></i></i></div></div>
    <div class="cal-list" role="list">${d.jobs.map(j => calCard(j, today)).join('') || `<div class="cal-none">${past ? 'Nothing due' : 'Drag a job here'}</div>`}</div></section>`;
}
function renderCalendar() {
  if (!CAL) return;
  const today = localIso(), monday = calMondayShown(), w = calWeek(CAL, monday, today), board = $('#cal-board');
  const keep = Object.fromEntries([...board.querySelectorAll('.cal-list[data-k],[data-day] .cal-list')].map(l => [l.dataset.k || l.parentNode.dataset.day, l.scrollTop])), left = board.scrollLeft;
  const most = Math.max(...w.days.map(d => d.labels)), end = calAdd(monday, 6), sum = w.days.reduce((a, d) => [a[0] + d.open.length, a[1] + d.labels], [0, 0]);
  $('#cal-week').textContent = `${calShort(monday)} to ${calShort(end, {month: 'short', day: 'numeric', year: 'numeric'})}`;
  $('#cal-total').textContent = sum[0] ? `${calJobs(sum[0])}, ${fmt(sum[1])} labels` : 'No open jobs';
  $('#cal-now').disabled = !CAL_FROM;
  const tray = (key, title, list, empty) => `<h3><span>${title}</span><small>${list.length || ''}</small></h3>
    <div class="cal-list" data-k="${key}" role="list" aria-label="${title}">${list.map(j => calCard(j, today, true)).join('') || `<div class="cal-none">${empty}</div>`}</div>`;
  $('#cal-tray').innerHTML = tray('late', CAL_FROM ? 'Late' : 'Late from before', w.late, 'Nothing late') + tray('none', 'No due date', w.none, 'Every job has a date');
  $('#cal-days').innerHTML = w.days.map(d => calDayHtml(d, today, most)).join('');
  board.scrollLeft = left;
  board.querySelectorAll('.cal-list').forEach(l => { l.scrollTop = keep[l.dataset.k || l.parentNode.dataset.day] || 0; });
  const u = CAL_UNDO; $('#cal-undo').hidden = !u;
  if (u) $('#cal-undo-t').textContent = `${u.name} moved to ${calDayName(u.to)}.`;
  playFx(board);
}
/* Saves the new date. undo: put the old one back, whatever it was. */
async function calSave(id, due, undo) {
  if (CAL_BUSY) return;
  const j = CAL.find(x => x.id === id), was = j.due_date || '';
  CAL_BUSY = true;
  try {
    await api('/api/jobs/' + id, {method: 'PATCH', body: {due_date: due}});
    CAL_UNDO = undo ? null : {id, name: calName(j), was, to: due};
    if (undo) toast(`${calName(j)} is back to ${calDue({due_date: due}) ? calDayName(calDue({due_date: due})) : due || 'no due date'}`);
    j.due_date = due; fxStart('glow:j' + id);
  } catch (e) { toast(e.message, true); }
  finally { CAL_BUSY = false; }
  renderCalendar(); loadCalendar(); loadAttention();
}
async function calUndo() {
  const u = CAL_UNDO; if (!u) return;
  await loadCalendar();
  const j = CAL.find(x => x.id === u.id);
  if (!j || j.due_date !== u.to) { CAL_UNDO = null; renderCalendar(); return toast(`${u.name} was changed since, so it was left as it is`, true); }
  calSave(u.id, u.was, true);
}
/* The same without dragging: for a tablet, the keyboard, or a day further away. */
async function calMove(id) {
  const j = CAL.find(x => x.id === id), was = calDue(j), today = localIso(); let to = '';
  const ok = await ask({title: `Move ${calName(j)}, ${j.customer}`, ok: 'Move',
    html: `<label class="f">New due date<input class="i" id="cal-to" type="date" min="${today}" value="${was || ''}"></label>`,
    run: () => {
      to = $('#cal-to').value;
      if (!to) throw new Error('Pick a due date');
      if (to < today && to !== was) throw new Error('That day has passed. Pick today or later.');
    }});
  if (ok && to !== was) calSave(id, to);
}
/* Dragging. Days that have passed take no jobs. Holding a job over the week arrows turns the page. */
{
  const view = $('#v-calendar'), clear = () => view.querySelectorAll('.over').forEach(x => x.classList.remove('over'));
  let turn = null, arrow = null;
  const stopTurn = () => { clearTimeout(turn); turn = arrow = null; };
  const end = () => { stopTurn(); clear(); if (!CAL_DRAG) return; CAL_DRAG.el.remove(); CAL_DRAG = null; if (!CAL_BUSY) renderCalendar(); };
  view.addEventListener('dragstart', e => {
    const el = e.target.closest('.cal-b'); if (!el || CAL_BUSY) return e.preventDefault();
    CAL_DRAG = {id: +el.dataset.id, el};
    e.dataTransfer.effectAllowed = 'move'; e.dataTransfer.setData('text/plain', el.querySelector('.cal-open b').textContent);
    el.classList.add('drag');
  });
  view.addEventListener('dragover', e => {
    if (!CAL_DRAG) return;
    const btn = e.target.closest('[data-turn]'), day = e.target.closest('[data-day]');
    clear();
    if (btn) {
      e.preventDefault(); btn.classList.add('over');
      if (arrow !== btn) {
        stopTurn(); arrow = btn;
        turn = setTimeout(function go() {
          $('#cal-held').appendChild(CAL_DRAG.el);      // the browser only reports the end of a drag while its card is still on the page
          calWeekGo(+btn.dataset.turn); turn = setTimeout(go, 1100);
        }, 600);
      }
      return;
    }
    stopTurn();
    if (day) { e.preventDefault(); e.dataTransfer.dropEffect = 'move'; day.classList.add('over'); }
  });
  view.addEventListener('dragleave', e => { if (!view.contains(e.relatedTarget)) { stopTurn(); clear(); } });
  view.addEventListener('drop', e => {
    const day = CAL_DRAG && e.target.closest('[data-day]'); if (!CAL_DRAG) return;
    e.preventDefault(); const id = CAL_DRAG.id, j = CAL.find(x => x.id === id);
    if (day && j && calDue(j) !== day.dataset.day) calSave(id, day.dataset.day);
    end();
  });
  view.addEventListener('dragend', end);
}
