/* Who is on what: the people on each printer, on rewind and in the lead, for one shift. Loaded after the page's own script and
   lineup.js and uses their helpers ($, api, esc, ask, toast, operator, closedDate, SHIFT_NAMES, luBlocks, luRollText) and trnSame.
   The server keeps the plan and works out the warnings (jobmanager/crew.py). Nothing here starts a roll or stops anyone. */
/* crew-logic:start (tests/crew_test.js) */
/* The shift before (-1) or after (1): Day, Night, then the next Day. */
function crNext(day, shift, dir) {
  if (dir > 0 ? shift === 'day' : shift === 'night') return {day, shift: shift === 'day' ? 'night' : 'day'};
  const d = new Date(day + 'T12:00:00Z'); d.setUTCDate(d.getUTCDate() + dir);
  return {day: d.toISOString().slice(0, 10), shift: dir > 0 ? 'day' : 'night'};
}
/* Is this shift on now, still to come, or over? While the start times are not entered, all of today counts as on now. */
function crWhen(d) {
  if (!d.now) return d.day === d.today ? 'now' : d.day > d.today ? 'later' : 'over';
  const at = x => x.day + (x.shift === 'day' ? 0 : 1), a = at(d), b = at(d.now);
  return a === b ? 'now' : a > b ? 'later' : 'over';
}
/* The places of the person this PC belongs to come first; the rest keeps its order. */
function crSplit(places, isMe) {
  const mine = places.filter(p => p.people.some(x => isMe(x.name)));
  return {mine, rest: places.filter(p => !mine.includes(p))};
}
/* What an empty printer says: {text, busy}, or null when it doesn't need anybody (a closed or finished shift, or not a printer). */
function crEmpty(p, d) {
  if (p.place !== 'printer' || !p.listed || p.people.length || d.calendar.closed || crWhen(d) === 'over') return null;
  const on = crWhen(d) === 'now' ? p.now.length : 0, n = p.next.length;
  const has = [on && 'a roll on it', n && `${n} roll${n === 1 ? '' : 's'} lined up`].filter(Boolean).join(' and ');
  return {text: 'Nobody yet' + (has ? `, ${has}` : ''), busy: !!has};
}
/* crew-logic:end */
let CR = null, CR_AT = null, CR_REQ = 0, CR_DRAG = null, CR_BUSY = false;      // CR_AT: the shift picked here, null: follow the one that is on
const CR_NEXT = 3;                   // jobs in line shown on a card
const crMe = name => trnSame(name, operator());
const crKey = p => ({place: p.place, printer: p.printer});
const crDay = iso => closedDate(iso, {weekday: 'short', ...(iso.slice(0, 4) === localIso().slice(0, 4) ? {} : {year: 'numeric'})});

async function loadCrew() {
  const req = ++CR_REQ; let d;
  const q = CR_AT ? `?day=${CR_AT.day}&shift=${CR_AT.shift}` : `?shift=${pref('crewshift', 'day') === 'night' ? 'night' : 'day'}`;
  try { d = await api('/api/crew' + q); }
  catch (e) { if (req === CR_REQ) loadErr('cr-err', 'who is on what', e, loadCrew); return; }
  if (req !== CR_REQ) return;
  loadErr('cr-err'); CR = d;
  if (!CR_DRAG) crDraw();            // a drag under way is drawn again when it ends
}
function crNow() { CR_AT = null; loadCrew(); }
function crGo(day, shift) {
  if (!day || !shift) { if (CR) $('#cr-day').value = CR.day; return; }
  CR_AT = {day, shift}; setPref('crewshift', shift); loadCrew();
}
function crStep(dir) { if (CR) { const n = crNext(CR.day, CR.shift, dir); crGo(n.day, n.shift); } }

function crRolls(p) {
  const when = crWhen(CR); if (when === 'over') return '';
  const name = id => { const j = CR.jobs[id]; return `<b>${esc(j.job_ticket || j.job_number)}</b>`; }, who = id => esc(CR.jobs[id].customer);
  const open = (r, n) => `<button class="lu-open" onclick="luOpen(${r.job_id},${n})" title="Open in Roll tracking">`;
  const now = when === 'now' ? p.now.map(r => `<li><span>${r.status === 'paused' ? 'Stopped' : 'Now'}</span>${open(r, r.roll_number)}${name(r.job_id)} roll ${r.roll_number}, ${who(r.job_id)}</button></li>`) : [];
  const blocks = luBlocks(p.next);
  const next = blocks.slice(0, CR_NEXT).map((b, i) => `<li><span>${i ? '' : when === 'now' ? 'Next' : 'Lined up'}</span>${open(b, b.rolls[0])}${name(b.job_id)} ${esc(luRollText(b.rolls).toLowerCase())}, ${who(b.job_id)}</button></li>`);
  if (blocks.length > CR_NEXT) next.push(`<li><span></span><button class="lu-open" onclick="showView('lineup')">${blocks.length - CR_NEXT} more in Printer line-up</button></li>`);
  return now.length || next.length ? `<ul class="cr-rolls">${now.join('')}${next.join('')}</ul>` : p.place === 'printer' && p.listed ? '<p class="cr-sub">No rolls lined up</p>' : '';
}
function crCard(p) {
  const i = CR.places.indexOf(p), empty = crEmpty(p, CR), can = CR.can_change;
  const people = p.people.map(x => `<li class="cr-p ${x.warning ? 'warn' : ''}" ${can ? 'draggable="true"' : ''} data-id="${x.id}"><span><b>${esc(x.name)}</b>${crMe(x.name) ? ' <span class="cr-you">You</span>' : ''}${x.warning ? `<small>${esc(x.warning)}</small>` : ''}</span>${can
    ? `<button class="cr-x" onclick="crOff(${i},${x.id})" title="Take off" aria-label="Take ${esc(x.name)} off ${esc(p.name)}">&times;</button>` : ''}</li>`).join('');
  return `<section class="cr-card ${empty ? empty.busy ? 'none busy' : 'none' : ''}" data-p="${i}" aria-label="${esc(p.name)}">
    <h3><span>${esc(p.name)}</span>${can && p.listed ? `<button class="btn sm ${empty ? 'primary' : ''}" onclick="crPick(${i})" aria-label="Pick someone for ${esc(p.name)}">Pick</button>` : ''}</h3>
    ${p.listed ? '' : '<p class="cr-sub">Not in the printer list in Settings</p>'}
    ${people ? `<ul class="cr-on">${people}</ul>` : `<p class="cr-nobody">${empty ? esc(empty.text) : CR.calendar.closed || crWhen(CR) === 'over' ? 'Nobody' : 'Nobody yet'}</p>`}${crRolls(p)}</section>`;
}
function crNotes() {
  const c = CR.calendar, name = SHIFT_NAMES[CR.shift], out = [], over = crWhen(CR) === 'over';
  if (!CR.can_change) out.push('This shift is over. The plan is shown as it was.');
  if (c.closed) out.push(`${name} is closed on ${crDay(CR.day)}${c.why ? ` (${esc(c.why)})` : ''}. People can still be put on it.`);
  if (c.overtime) out.push(`Overtime: ${esc(c.why)}. People who signed up are at the top of the list.`);
  if (CR.signed_up_only.length) out.push(`Signed up for overtime but not on the list in Training: ${esc(CR.signed_up_only.join(', '))}. <button class="btn sm" onclick="showView('training')">Open Training</button>`);
  if (CR.last && CR.can_change && CR.people.length) out.push(`Nobody is on this shift yet. <button class="btn sm primary" onclick="crCopy()">Same as ${esc(crDay(CR.last))}</button>`);
  if (!CR.starts && !over) out.push('Enter when each shift starts, and this screen opens on the shift that is on. <button class="btn sm" onclick="crTimes()">Shift times</button>');
  return out.map(t => `<div class="cr-note">${t}</div>`).join('');
}
function crDraw() {
  if (!CR) return;
  $('#cr-day').value = CR.day;
  document.querySelectorAll('#cr-shift button').forEach(b => { const on = b.dataset.shift === CR.shift; b.classList.toggle('on', on); b.setAttribute('aria-pressed', on); });
  $('#cr-now').hidden = !CR_AT || (CR.now ? crWhen(CR) === 'now' : CR.day === CR.today);
  $('#cr-now').textContent = CR.now ? 'Shift on now' : 'Today';
  $('#cr-notes').innerHTML = crNotes();
  const list = [...CR.people].sort((a, b) => b.overtime - a.overtime);
  $('#cr-people').innerHTML = `<h3>People</h3>${list.length ? `${CR.can_change ? '<p class="cr-sub">Drag a name to a place, or press Pick there.</p>' : ''}<ul>${list.map(p => `<li class="cr-p ${p.places.length ? '' : 'free'}" ${CR.can_change ? 'draggable="true"' : ''} data-id="${p.id}"><span><b>${esc(p.name)}</b>${crMe(p.name) ? ' <span class="cr-you">You</span>' : ''}<small>${[p.overtime ? 'Signed up for overtime' : '', p.places.length ? esc(p.places.join(', ')) : 'Not on a place'].filter(Boolean).join('. ')}</small></span></li>`).join('')}</ul>`
    : '<p class="cr-sub">Nobody is on the list yet. The people here are the ones in Training.</p><button class="btn primary" onclick="showView(\'training\')">Add people in Training</button>'}`;
  const {mine, rest} = crSplit(CR.places, crMe), group = (t, l) => l.length ? `${t ? `<h2>${t}</h2>` : ''}<div class="cr-grid">${l.map(crCard).join('')}</div>` : '';
  $('#cr-places').innerHTML = mine.length ? group('Your places', mine) + group('Everyone else', rest) : group('', rest);
}

async function crSend(url, body, done) {
  if (CR_BUSY) return;
  CR_BUSY = true; const at = {day: CR.day, shift: CR.shift};
  try {
    const d = await api(url, {method: 'POST', body: {...at, ...body}});
    ++CR_REQ; CR = d; if (!CR_AT && d.now && crWhen(d) !== 'now') CR_AT = at;      // stay on the shift that was just changed
    crDraw(); toast(done(d));
  } catch (e) { toast(e.message, true); loadCrew(); }
  finally { CR_BUSY = false; }
}
function crMove(id, to, from) {
  const p = CR.people.find(x => x.id === id), name = p ? p.name : CR.places.flatMap(x => x.people).find(x => x.id === id).name;
  crSend('/api/crew', {person_id: id, to: to && crKey(to), from: from && crKey(from)}, () => {
    if (!to) return `${name} taken off ${from.name}`;
    const warn = p && p.warnings[to.place];
    return `${name} is on ${to.name}${warn ? `. ${warn}` : ''}`;
  });
}
function crOff(i, id) { crMove(id, null, CR.places[i]); }
function crCopy() { crSend('/api/crew/copy', {}, () => 'Copied. Now change what is different.'); }
/* The same without dragging: for a tablet or the keyboard. */
async function crPick(i) {
  const at = CR.places[i], free = CR.people.filter(p => !at.people.some(x => x.id === p.id));
  if (!free.length) { toast(CR.people.length ? `Everyone is on ${at.name} already` : 'Add people in Training first', true); return; }
  const order = [...free].sort((a, b) => b.overtime - a.overtime || !!a.places.length - !!b.places.length);
  let id = 0;
  const box = ask({title: `Who is on ${at.name}?`, ok: 'Put on', html: `<label class="f">Name<select class="i" id="cr-who"><option value="">Pick a name</option>${order.map(p => `<option value="${p.id}">${esc(p.name)}${p.places.length ? ` (on ${esc(p.places.join(', '))})` : ''}</option>`).join('')}</select></label><p class="cr-why" id="cr-why" role="status"></p>`,
    run: () => { id = +$('#cr-who').value; if (!id) throw new Error('Pick a name'); }});
  $('#cr-who').addEventListener('change', e => {
    const p = free.find(x => x.id === +e.target.value), w = p && p.warnings[at.place];
    $('#cr-why').textContent = w ? `${w}. You can still put ${p.name} here.` : '';
  });
  if (await box) crMove(id, at, null);
}
async function crTimes() {
  if (!CR) return;
  const at = CR.starts || {day: '', night: ''}; let v = '';
  const ok = await ask({title: 'When does each shift start?', ok: 'Save', html: `<p>The same for everyone. A shift lasts until the other one starts. After midnight, Night shift still counts under the day it started.</p>
      <div class="lu-two"><label class="f">Day shift starts<input class="i" id="cr-t-day" type="time" value="${esc(at.day)}"></label><label class="f">Night shift starts<input class="i" id="cr-t-night" type="time" value="${esc(at.night)}"></label></div>`,
    run: () => {
      const d = $('#cr-t-day').value, n = $('#cr-t-night').value;
      if (!d !== !n) throw new Error('Enter both times, or leave both empty');
      if (d && d === n) throw new Error('The shifts can\'t start at the same time');
      v = d ? `${d} / ${n}` : '';
    }});
  if (!ok || !await settingsWho()) return;
  try { await api('/api/settings', {method: 'POST', body: {shift_starts: v}}); toast('Shift times saved'); } catch (e) { toast(e.message, true); }
  loadCrew();
}
/* Dragging. From the list a name is added to a place; from a place it moves, or comes off when dropped on the list. */
{
  const board = $('#cr-board'), clear = () => board.querySelectorAll('.over').forEach(x => x.classList.remove('over')), spot = e => e.target.closest('.cr-card,.cr-people');
  board.addEventListener('dragstart', e => {
    const el = e.target.closest('.cr-p'); if (!el) return;
    const card = el.closest('.cr-card');
    CR_DRAG = {id: +el.dataset.id, from: card ? CR.places[+card.dataset.p] : null};
    e.dataTransfer.effectAllowed = 'move'; e.dataTransfer.setData('text/plain', el.querySelector('b').textContent); el.classList.add('drag');
  });
  const ok = s => s && CR_DRAG && (s.dataset.p === undefined ? !!CR_DRAG.from : CR.places[+s.dataset.p].listed);
  board.addEventListener('dragover', e => { const s = spot(e); clear(); if (!ok(s)) return; e.preventDefault(); e.dataTransfer.dropEffect = 'move'; s.classList.add('over'); });
  board.addEventListener('dragleave', e => { if (!board.contains(e.relatedTarget)) clear(); });
  board.addEventListener('drop', e => {
    const s = spot(e); if (!ok(s)) return;
    e.preventDefault(); const d = CR_DRAG, to = s.dataset.p === undefined ? null : CR.places[+s.dataset.p]; CR_DRAG = null; clear();
    if (to && d.from && to.name === d.from.name && to.place === d.from.place) return;
    crMove(d.id, to, d.from);
  });
  board.addEventListener('dragend', () => { CR_DRAG = null; clear(); if (!CR_BUSY) loadCrew(); });
}
/* Someone else took over this PC (the name at the top of every screen): their places come first now. */
document.addEventListener('jm-person', () => { if (CR && !CR_DRAG && $('#v-crew').classList.contains('on')) crDraw(); });
/* The clock alone moves on to the next shift. */
setInterval(() => { if ($('#v-crew').classList.contains('on') && !document.hidden && !document.querySelector('.ov.on')) loadCrew(); }, 60000);
