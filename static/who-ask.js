/* Who do I ask? Pick what it is about, see the person for this shift and who comes next, and copy a message with the
   job's details in it (jobmanager/contacts.py). Nothing is sent from here.
   whoAsk({topic, job, roll}) opens it from any screen; all three may be left out. */
/* who-ask-logic:start (tests/who_ask_test.js) */
const WA_SHIFTS = {day: 'Day shift', night: 'Night shift'};
/* The steps for one topic: [{role, name, people, only}]. shift '' shows both shifts.
   The first Encoding Lead is the one the shift board names, when it names one for that shift. */
function waSteps(topic, data, shift) {
  const same = (a, b) => a.trim().toLowerCase() === b.trim().toLowerCase();
  const names = Object.fromEntries(data.roles.map(r => [r.key, r.name]));
  return topic.steps.map(role => {
    const all = data.people.filter(p => p.role === role);
    let people = all.filter(p => !shift || p.shift === 'both' || p.shift === shift);
    if (role === 'lead' && data.now && data.now.shift === shift && data.now.leads.length)
      people = data.now.leads.map(n => all.find(p => same(p.name, n)) || data.people.find(p => same(p.name, n)) || {role, name: n, shift, phone: '', email: '', note: ''});
    return {role, name: names[role], people, other: !people.length && all.length > 0};
  });
}
/* The message, without the greeting. Only what is known is in it. */
function waMessage({topic, text, job, roll, from}) {
  const n = v => Number(v).toLocaleString('en-US'), out = [];
  out.push(`I need help with: ${topic}`);
  if ((text || '').trim()) out.push('', text.trim());
  if (job) {
    const rows = [['Ticket', job.job_ticket], ['Job', job.job_number], ['Customer', job.customer], ['Item', job.title], ['Item code', job.part_number],
      ['UPC', job.upc], ['PO', job.po_number], ['Label size', job.label_size], ['Inlay', job.inlay_type],
      ['Quantity ordered', job.quantity ? n(job.quantity) : ''], ['Due', (job.due_date || '').replace(/^(\d{4}-\d\d-\d\d).*/, '$1')], ['Status', job.status],
      ['Roll', roll ? `${roll.number} of ${roll.of}${roll.printer ? ', ' + roll.printer : ''}` : '']];
    out.push('', ...rows.filter(([, v]) => v).map(([k, v]) => `${k}: ${v}`));
  }
  if (from) out.push('', `From ${from}`);
  return out.join('\n');
}
/* who-ask-logic:end */

let WA = null, WA_SEQ = 0;       // {data, topic, shift, job, roll} while the window is open
/* The job on screen: the open job, or the one in Roll tracking with the roll whose details are open. */
function waHere() {
  if (jobOpen() && CURRENT) return {job: CURRENT.job};
  if (WORK && $('#v-rolls').classList.contains('on')) {
    const r = OPEN_ROLL && WORK.rolls.find(x => x.roll_number === OPEN_ROLL);
    return {job: WORK.job, roll: r ? {number: r.roll_number, of: WORK.rolls.length, printer: r.printer} : null};
  }
  return {};
}
async function whoAsk({topic = '', job = null, roll = null} = {}) {
  const here = job ? {job, roll} : waHere(), seq = ++WA_SEQ;
  let data;
  try { data = await api('/api/who-ask'); } catch (e) { return toast(e.message, true); }
  if (seq !== WA_SEQ) return;                    // pressed twice
  WA = {data, topic: data.topics.some(t => t.key === topic) ? topic : '', shift: data.now ? data.now.shift : '', job: here.job || null, roll: here.roll || null};
  $('#wa-text').value = ''; $('#wa-job').value = '';
  $('#wa-topics').innerHTML = data.topics.map(t => `<button type="button" class="btn" data-k="${t.key}" onclick="waTopic('${t.key}')">${esc(t.name)}</button>`).join('');
  if (!OPEN_JOBS.length) loadOpenJobs().then(waJobs).catch(() => {});
  waJobs(); waDraw(); openOv('ov-whoask');
  ($(`#wa-topics [data-k="${WA.topic}"]`) || $('#wa-topics button')).focus();
}
function waJobs() {
  $('#dl-wajobs').innerHTML = OPEN_JOBS.map(j => `<option value="${esc(j.job_ticket || j.job_number)}">${esc([j.customer, j.title].filter(Boolean).join(' \u00b7 '))}</option>`).join('');
}
function waTopic(k) { WA.topic = k; waDraw(); }
function waShift(k) { WA.shift = WA.shift === k ? '' : k; waDraw(); }
function waNoJob() { WA.job = WA.roll = null; waDraw(); $('#wa-job').focus(); }
async function waPickJob() {
  const box = $('#wa-job'), v = box.value.trim().toLowerCase(), seq = WA_SEQ;
  if (!v) return;
  const find = () => OPEN_JOBS.filter(j => (j.job_ticket || '').toLowerCase() === v || j.job_number.toLowerCase() === v);
  let hit = find();
  if (!hit.length) { try { await loadOpenJobs(); } catch (e) { return toast(e.message, true); } hit = find(); }
  if (seq !== WA_SEQ || !WA || box.value.trim().toLowerCase() !== v) return;      // moved on while it was looking
  const m = $('#wa-jobmsg');
  if (hit.length !== 1) { m.className = 'fieldmsg bad'; m.textContent = hit.length ? 'More than one job has that ticket. Type the job number (JOB-…).' : 'No open job with that ticket.'; return; }
  WA.job = hit[0]; WA.roll = null; box.value = ''; waDraw();
}
const waText = () => waMessage({topic: (WA.data.topics.find(t => t.key === WA.topic) || {}).name || '', text: $('#wa-text').value, job: WA.job, roll: WA.roll, from: operator()});
function waPreview() { if (WA) $('#wa-msg').textContent = waText(); }
function waDraw() {
  const {data, shift, job, roll} = WA, topic = data.topics.find(t => t.key === WA.topic);
  document.querySelectorAll('#wa-topics button').forEach(b => b.setAttribute('aria-pressed', b.dataset.k === WA.topic));
  $('#wa-about').textContent = topic ? topic.about : 'Pick what it is about.';
  document.querySelectorAll('#wa-shift button').forEach(b => { const on = b.dataset.k === shift; b.classList.toggle('on', on); b.setAttribute('aria-pressed', on); });
  $('#wa-shift-hint').textContent = !shift ? 'Showing both shifts. Pick yours.' : data.now && data.now.shift === shift ? 'On now' : '';
  $('#wa-jobrow').hidden = !!job; $('#wa-jobon').hidden = !job; $('#wa-jobmsg').textContent = '';
  if (job) $('#wa-jobname').textContent = [job.job_ticket || job.job_number, job.customer, roll ? 'roll ' + roll.number : ''].filter(Boolean).join(' \u00b7 ');
  $('#wa-rest').hidden = !topic;
  if (!topic) return;
  WA.steps = waSteps(topic, data, shift);
  const reach = (v, what) => v ? `<button type="button" title="Copy" aria-label="Copy ${what} ${esc(v)}" data-copy="${esc(v)}" onclick="copyAndSay(this.dataset.copy, 'Copied', 'text')">${esc(v)}</button>` : '';
  $('#wa-steps').innerHTML = WA.steps.map((s, i) => `<li><span class="wa-when">${i ? 'Then' : 'First'}</span><div><div class="wa-role">${esc(s.name)}</div>${s.people.map((p, k) => `
    <div class="wa-person"><div class="wa-who"><b>${esc(p.name)}</b>${p.shift !== 'both' && !shift ? `<span class="wa-tag">${WA_SHIFTS[p.shift]}</span>` : ''}${p.note ? `<span class="wa-tag">${esc(p.note)}</span>` : ''}
      <div class="wa-reach">${reach(p.phone, 'phone')}${reach(p.email, 'email')}</div></div>
      <button type="button" class="btn sm ${i || k ? '' : 'primary'}" aria-label="Copy message for ${esc(p.name)}" onclick="waCopy(${i}, ${k})">Copy message</button></div>`).join('')
    || `<div class="wa-none">${s.other ? `Nobody listed for the ${shift} shift.` : 'No name listed yet.'}</div>`}</div></li>`).join('');
  waPreview();
}
function waCopy(i, k) {
  return copyAndSay(`Hi ${WA.steps[i].people[k].name},\n\n${waText()}`, `Message for ${WA.steps[i].people[k].name} copied. Paste it into Teams or an email.`, 'text');
}
function waToSettings() { closeOv('ov-whoask'); if (jobOpen()) closeDrawer(); showView('settings'); setSettingsSection('contacts'); }
$('#wa-job').addEventListener('keydown', e => { if (e.key === 'Enter') { e.preventDefault(); waPickJob(); } });
$('#wa-job').addEventListener('change', waPickJob);
$('#wa-text').addEventListener('input', waPreview);

/* Settings > Who to ask */
let WA_SET = null;
async function loadContacts() {
  try { WA_SET = await api('/api/who-ask'); } catch (e) { $('#wa-contacts').innerHTML = `<div class="loaderr">${esc(e.message)}</div>`; return; }
  const {roles, people} = WA_SET;
  $('#wa-contacts').innerHTML = people.length ? `<div class="wa-scroll"><table class="wa-list"><thead><tr><th>Role</th><th>Name</th><th>Shift</th><th>Phone and email</th><th aria-label="Actions"></th></tr></thead><tbody>${roles.map(r => people.map((p, i) => p.role !== r.key ? '' : `
    <tr><td>${esc(r.name)}</td><td>${esc(p.name)}${p.note ? `<div class="wa-role">${esc(p.note)}</div>` : ''}</td><td>${WA_SHIFTS[p.shift] || 'Both'}</td><td>${[p.phone, p.email].filter(Boolean).map(esc).join('<br>') || '—'}</td>
      <td><button type="button" class="btn sm" aria-label="Edit ${esc(p.name)}" onclick="contactEdit(${i})">Edit</button> <button type="button" class="btn sm quiet" aria-label="Remove ${esc(p.name)}" onclick="contactRemove(${i})">Remove</button></td></tr>`).join('')).join('')}</tbody></table></div>`
    : '<p class="d">Nobody is listed yet.</p>';
}
async function contactSave(was, now, done) {
  try { await api('/api/who-ask/people', {method: 'POST', body: {was, now}}); toast(done); }
  catch (e) { toast(e.message, true); await loadContacts(); return false; }
  await loadContacts(); return true;
}
async function contactEdit(i) {
  const was = i === undefined ? null : WA_SET.people[i];
  let p = was || {role: '', name: '', shift: 'both', phone: '', email: '', note: ''};
  for (;;) {                                         // a refused save opens the box again with what was typed
    const opt = (v, t, cur) => `<option value="${v}" ${v === cur ? 'selected' : ''}>${esc(t)}</option>`;
    let got = null;
    const ok = await ask({title: was ? 'Edit contact' : 'Add contact', ok: 'Save', html: `
      <label class="f">Role<select class="i" id="ct-role">${opt('', 'Pick one', p.role)}${WA_SET.roles.map(r => opt(r.key, r.name, p.role)).join('')}</select></label>
      <label class="f">Name<input class="i" id="ct-name" maxlength="60" autocomplete="off" value="${esc(p.name)}"></label>
      <label class="f">Shift<select class="i" id="ct-shift">${opt('both', 'Both', p.shift)}${opt('day', 'Day shift', p.shift)}${opt('night', 'Night shift', p.shift)}</select></label>
      <label class="f">Phone (optional)<input class="i" id="ct-phone" maxlength="40" autocomplete="off" value="${esc(p.phone)}"></label>
      <label class="f">Email (optional)<input class="i" id="ct-email" maxlength="120" autocomplete="off" value="${esc(p.email)}"></label>
      <label class="f">Note (optional)<input class="i" id="ct-note" maxlength="80" autocomplete="off" placeholder="e.g. the building they work in" value="${esc(p.note)}"></label>`,
      run: () => {
        got = Object.fromEntries(['role', 'name', 'shift', 'phone', 'email', 'note'].map(k => [k, $('#ct-' + k).value.trim()]));
        if (!got.role) throw new Error('Pick what this person does.');
        if (!got.name) throw new Error('Enter a name.');
      }});
    if (!ok) return;
    if (await contactSave(was, got, `${got.name} saved`)) return;
    if (was && !WA_SET.people.some(x => JSON.stringify(x) === JSON.stringify(was))) return;    // changed by someone else: the new list is on screen
    p = got;
  }
}
async function contactRemove(i) {
  const was = WA_SET.people[i];
  if (await ask({title: `Remove ${was.name}?`, text: 'They no longer show in "Who do I ask?".', ok: 'Remove', danger: true})) contactSave(was, null, `${was.name} removed`);
}
