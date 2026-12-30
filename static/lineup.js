/* Printer line-up: a column per printer with what is running and what comes next. Loaded after the page's own script and
   uses its helpers ($, api, esc, toast, ask). The server keeps the order (jobmanager/lineup.py); this only shows and moves it.
   A roll is started in Roll tracking, never from here. */
/* lineup-logic:start */
/* Back-to-back rolls of one job, counting up, show as one block. */
function luBlocks(line) {
  const out = [];
  line.forEach(r => {
    const b = out[out.length - 1];
    if (b && b.job_id === r.job_id && b.rolls[b.rolls.length - 1] + 1 === r.roll_number) { b.rolls.push(r.roll_number); b.labels += r.quantity; }
    else out.push({job_id: r.job_id, rolls: [r.roll_number], labels: r.quantity});
  });
  return out;
}
/* [1,2,3,5] -> "Rolls 1–3, 5" */
function luRollText(nums) {
  const parts = []; let a = null, p = null;
  [...nums, null].forEach(n => {
    if (a === null) a = p = n;
    else if (n !== null && n === p + 1) p = n;
    else { parts.push(a === p ? `${a}` : `${a}\u2013${p}`); a = p = n; }
  });
  return `Roll${nums.length > 1 ? 's' : ''} ${parts.join(', ')}`;
}
/* The roll that ends up right after the drop: the first one of the block pointed at (top half), or the one after it. null: at the end. */
function luBefore(line, block, after) {
  if (!block) return null;
  const at = line.findIndex(r => r.job_id === block.job_id && r.roll_number === (after ? block.rolls[block.rolls.length - 1] : block.rolls[0]));
  const r = at < 0 ? null : line[at + (after ? 1 : 0)];
  return r ? {job_id: r.job_id, roll_number: r.roll_number} : null;
}
/* A printer's cleaning line: {tag, text, tip}. c: what the server counted since its last cleaning (jobmanager/printer_care.py). */
function luCare(c, when) {
  const n = x => x.toLocaleString('en-US');
  return {tag: {due: 'Cleaning due', soon: 'Clean soon'}[c.state] || '',
    text: `${n(c.labels)} label${c.labels === 1 ? '' : 's'}${c.jams ? `, ${n(c.jams)} jam${c.jams === 1 ? '' : 's'}` : ''} since cleaning`,
    tip: `${c.at ? `Last cleaned ${when(c.at)} by ${c.by}.` : `No cleaning recorded yet. Counting since ${when(c.since)}.`} Due every ${n(c.every)} labels.`};
}
const luMatch = (j, q) => !q || [j.job_ticket, j.job_number, j.customer, j.title, j.upc].join(' ').toLowerCase().includes(q.toLowerCase().trim());
/* lineup-logic:end */
const LU_CHIPS = 12;                 // a longer block shows this many rolls to drag one by one; Move reaches the rest
let LU = null, LU_REQ = 0, LU_DRAG = null, LU_BUSY = false, LU_BOXES = [];      // LU_BOXES: what each block on screen holds, by its data-b

async function loadLineup() {
  const req = ++LU_REQ; let d;
  try { d = await api('/api/lineup'); }
  catch (e) { loadErr('lu-err', 'the line-up', e, loadLineup); return; }
  if (req !== LU_REQ) return;
  loadErr('lu-err'); LU = d;
  if (!LU_DRAG) renderLineup();      // a drag under way is drawn again when it ends
}
function luJob(id) { return LU.jobs[id]; }
function luMeta(j) {
  const due = typeof floorDue === 'function' ? floorDue(j) : '';
  const tags = (j.status === 'On Hold' ? '<span class="lu-tag hold">On hold</span>' : '') + (j.ready ? `<span class="lu-tag">Checklist ${j.ready.done}/${j.ready.total}</span>` : '');
  return `<span class="lu-meta">${[j.label_size, j.ribbon && j.ribbon.text].filter(Boolean).map(esc).join(' \u00b7 ')}</span>${due || tags ? `<span class="lu-tags">${due}${tags}</span>` : ''}`;
}
function luBlockHtml(b, printer, first) {
  const j = luJob(b.job_id), i = LU_BOXES.push({...b, printer}) - 1, name = `${j.job_ticket || j.job_number} ${luRollText(b.rolls)}`;
  const chips = b.rolls.length > 1 ? `<span class="lu-chips">${b.rolls.slice(0, LU_CHIPS).map(n => `<span class="lu-chip" draggable="true" data-n="${n}" title="Drag to move only roll ${n}">${n}</span>`).join('')}${b.rolls.length > LU_CHIPS ? `<span class="lu-more">+${b.rolls.length - LU_CHIPS} more</span>` : ''}</span>` : '';
  return `<div class="lu-b ${first ? 'first' : ''}" role="listitem" draggable="true" data-b="${i}" style="--sc:${STATUS_COLOR[j.status] || 'var(--line-strong)'}">
    <span class="lu-h"><button class="lu-open" onclick="luOpen(${j.id},${b.rolls[0]})" title="Open in Roll tracking" aria-label="Open ${esc(name)} in Roll tracking"><b>${esc(j.job_ticket || j.job_number)}</b> ${esc(j.customer)}</button>
      <button class="btn sm" onclick="luMove(${i})" aria-label="Move ${esc(name)}">Move</button></span>
    <span class="lu-r"><b>${esc(luRollText(b.rolls))}</b> \u00b7 ${fmt(b.labels)} labels</span>${luMeta(j)}${chips}</div>`;
}
function luNowHtml(r) {
  const j = luJob(r.job_id), still = r.status === 'paused';
  return `<div class="lu-now">${ringHtml(still, true)}<button class="lu-open" onclick="luOpen(${j.id},${r.roll_number})" title="Open in Roll tracking"><b>${esc(j.job_ticket || j.job_number)} roll ${r.roll_number}</b> ${esc(j.customer)}</button>
    <small>${[still ? 'Stopped partway' : 'Running', r.started_by && esc(r.started_by)].filter(Boolean).join(' \u00b7 ')}</small></div>`;
}
function luCareHtml(p, i) {
  const c = p.care; if (!c) return '';
  const w = luCare(c, ago);
  return `<div class="lu-care ${c.state}" title="${esc(w.tip)}"><span>${w.tag ? `<b>${w.tag}</b>` : ''}${esc(w.text)}${c.undo ? `<small>Cleaned ${esc(ago(c.at))} by ${esc(c.by)} <button class="lu-undo" onclick="luUndoClean(${i})" aria-label="Undo the cleaning of ${esc(p.name)}">Undo</button></small>` : ''}</span>
    <button class="btn sm ${c.state === 'due' ? 'primary' : ''}" onclick="luCleaned(${i})" aria-label="Record that ${esc(p.name)} was cleaned">Cleaned</button></div>`;
}
async function luCleaned(i) {
  const p = LU.printers[i], who = await askName(`Who cleaned ${p.name}?`, 'The label and jam counts start again from 0.'); if (!who) return;
  try { await api('/api/printers/cleaned', {method: 'POST', body: {printer: p.name, operator: who, last: p.care.id}}); toast(`${p.name} cleaned`); }
  catch (e) { toast(e.message, true); }
  loadLineup();
}
async function luUndoClean(i) {
  const p = LU.printers[i];
  try { await api(`/api/printers/cleaned/${p.care.id}/undo`, {method: 'POST'}); toast(`${p.name}: cleaning undone`); }
  catch (e) { toast(e.message, true); }
  loadLineup();
}
function renderLineup() {
  if (!LU) return;
  LU_BOXES = [];
  const board = $('#lu-board'), keep = [board.scrollLeft, ...[...board.querySelectorAll('.lu-list')].map(l => l.scrollTop)];
  const q = $('#q-lineup').value, free = LU.free.filter(f => luMatch(luJob(f.job_id), q));
  $('#lu-free-n').textContent = LU.free.length ? LU.free.reduce((a, f) => a + f.rolls.length, 0) : '';
  $('#lu-free').innerHTML = free.map(f => luBlockHtml(f, '')).join('') || `<div class="lu-none">${q.trim() ? 'No jobs match.' : 'Every waiting roll is lined up.'}</div>`;
  $('#lu-cols').innerHTML = LU.printers.map((p, i) => `<section class="lu-col" data-p="${i}" aria-label="${esc(p.name)}">
      <h3><span>${esc(p.name)}</span><small>${p.next.length ? `${p.next.length} next` : ''}</small></h3>
      ${p.listed ? '' : '<div class="lu-gone">Not in the printer list in Settings</div>'}
      ${luCareHtml(p, i)}
      ${p.now.map(luNowHtml).join('') || '<div class="lu-now idle">Nothing running</div>'}
      <div class="lu-list" role="list" aria-label="Next on ${esc(p.name)}">${luBlocks(p.next).map((b, k) => luBlockHtml(b, p.name, !k)).join('') || '<div class="lu-none">Drag rolls here</div>'}</div></section>`).join('')
    || '<div class="empty">No printers yet. Add them in Settings, Printers.</div>';
  [board.scrollLeft] = keep; board.querySelectorAll('.lu-list').forEach((l, i) => { l.scrollTop = keep[i + 1] || 0; });
}
async function luOpen(id, n) {
  showView('rolls'); await openWork(id);
  if (WORK && WORK.job.id === id) { openRoll(n); showRoll(n); }
}
async function luSend(job_id, nums, printer, before) {
  if (LU_BUSY) return;
  LU_BUSY = true;
  try {
    await api('/api/lineup', {method: 'POST', body: {rolls: nums.map(n => ({job_id, roll_number: n})), printer, before}});
    toast(`${luJob(job_id).job_ticket || luJob(job_id).job_number} ${luRollText(nums).toLowerCase()} ${printer ? `lined up for ${printer}` : 'taken out of the line-up'}`);
  } catch (e) { toast(e.message, true); }
  finally { LU_BUSY = false; }
  await loadLineup();
}
/* The same without dragging: for a tablet, the keyboard, or part of a long run of rolls. */
async function luMove(i) {
  const b = LU_BOXES[i], j = luJob(b.job_id), opt = (n, on) => `<option ${on ? 'selected' : ''}>${n}</option>`;
  const names = LU.printers.filter(p => p.listed || p.name === b.printer).map(p => p.name);
  let to = '', nums = [], spot = '';
  const ok = await ask({title: `Move ${j.job_ticket || j.job_number}, ${j.customer}`, ok: 'Move', html: `<div class="stack">
      <div class="lu-two"><label class="f">From roll<select class="i" id="lu-a">${b.rolls.map(n => opt(n)).join('')}</select></label>
        <label class="f">To roll<select class="i" id="lu-z">${b.rolls.map((n, k) => opt(n, k === b.rolls.length - 1)).join('')}</select></label></div>
      <label class="f">Printer<select class="i" id="lu-to"><option value="?">Pick a printer</option>${names.map(n => `<option value="p:${esc(n)}" ${n === b.printer ? 'selected' : ''}>${esc(n)}</option>`).join('')}${b.printer ? '<option value="">Not lined up</option>' : ''}</select></label>
      <label class="f">Place<select class="i" id="lu-spot"><option value="last">Last in line</option><option value="first">Next</option></select></label></div>`,
    run: () => {
      const a = +$('#lu-a').value, z = +$('#lu-z').value;
      to = $('#lu-to').value; spot = $('#lu-spot').value; nums = b.rolls.filter(n => n >= Math.min(a, z) && n <= Math.max(a, z));
      if (to === '?') throw new Error('Pick a printer');
    }});
  if (!ok) return;
  const name = to.slice(2), p = LU.printers.find(x => x.name === name), first = p && p.next[0];
  luSend(b.job_id, nums, name, spot === 'first' && first ? {job_id: first.job_id, roll_number: first.roll_number} : null);
}
/* Dragging. A block moves all its rolls, a numbered chip only that roll. */
{
  const board = $('#lu-board'), clear = () => board.querySelectorAll('.over,.up,.down').forEach(x => x.classList.remove('over', 'up', 'down'));
  const spot = e => {
    const col = e.target.closest('.lu-col'); if (!col) return null;
    const el = col.dataset.p !== undefined && e.target.closest('.lu-b'), r = el && el.getBoundingClientRect();
    return {col, el, after: !!el && e.clientY > r.top + r.height / 2};
  };
  board.addEventListener('dragstart', e => {
    const el = e.target.closest('.lu-b'); if (!el) return;
    const b = LU_BOXES[+el.dataset.b], chip = e.target.closest('.lu-chip');
    LU_DRAG = {job_id: b.job_id, rolls: chip ? [+chip.dataset.n] : b.rolls, printer: b.printer};
    e.dataTransfer.effectAllowed = 'move'; e.dataTransfer.setData('text/plain', luRollText(LU_DRAG.rolls));
    (chip || el).classList.add('drag');
  });
  board.addEventListener('dragover', e => {
    const s = LU_DRAG && spot(e); if (!s) return;
    e.preventDefault(); e.dataTransfer.dropEffect = 'move'; clear(); s.col.classList.add('over');
    if (s.el) s.el.classList.add(s.after ? 'down' : 'up');
  });
  board.addEventListener('dragleave', e => { if (!board.contains(e.relatedTarget)) clear(); });
  board.addEventListener('drop', e => {
    const s = LU_DRAG && spot(e); if (!s) return;
    e.preventDefault(); const d = LU_DRAG; LU_DRAG = null; clear();
    if (s.col.dataset.p === undefined) { if (d.printer) luSend(d.job_id, d.rolls, '', null); else renderLineup(); return; }
    const p = LU.printers[+s.col.dataset.p];
    luSend(d.job_id, d.rolls, p.name, luBefore(p.next, s.el && LU_BOXES[+s.el.dataset.b], s.after));
  });
  board.addEventListener('dragend', () => { LU_DRAG = null; clear(); if (!LU_BUSY) renderLineup(); });
  $('#q-lineup').addEventListener('input', debounce(renderLineup, 150));
}
