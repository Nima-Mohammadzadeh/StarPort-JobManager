/* Tools > Customer names: names that look like the same company, a person picks the one to use, and each choice can be undone.
   Uses the helpers of templates/index.html. The server side is jobmanager/customer_names.py. */
const CN = {data: null, all: false, req: 0}, CN_FEW = 15;

async function cnLoad() {
  const req = ++CN.req;
  let d; try { d = await api('/api/customer-names'); }
  catch (e) { if (req === CN.req) $('#cn-list').innerHTML = `<div class="fieldmsg bad">${esc(e.message)}</div>`; return; }
  if (req === CN.req) { CN.data = d; cnDraw(); }
}
function cnDraw() {
  const {suggestions, chosen} = CN.data, shown = CN.all ? suggestions : suggestions.slice(0, CN_FEW), left = suggestions.length - shown.length;
  $('#cn-list').innerHTML = suggestions.length ? shown.map((s, i) => `<div class="cn-pair" role="group" aria-label="${esc(s.names[0].name)} and ${esc(s.names[1].name)}">
      <div class="cn-why"><span>${esc(s.why)}</span><button type="button" class="btn sm quiet" onclick="cnApart(${i})">They're different</button></div>
      ${s.names.map((n, k) => `<div class="cn-name"><span class="grow">${custLink(n.name)}<small>${n.jobs ? `${fmt(n.jobs)} job${n.jobs === 1 ? '' : 's'}` : 'No jobs'}</small></span>
        ${n.can_keep ? `<button type="button" class="btn sm" aria-label="Use ${esc(n.name)}" onclick="cnUse(${i}, ${k})">Use this name</button>` : '<small>The other name has a data sheet, so that one stays</small>'}</div>`).join('')}</div>`).join('')
      + (left ? `<button type="button" class="btn sm" onclick="CN.all = true; cnDraw()">Show ${fmt(left)} more</button>` : '')
    : '<p class="cs-note">No names look alike.</p>';
  $('#cn-chosen').innerHTML = chosen.length ? chosen.map(c => `<div class="cs-row"><span class="grow">${c.joined ? `<b>${esc(c.goes_by)}</b> is used for ${esc(c.name)}` : `${esc(c.name)} and ${esc(c.goes_by)} are different`}<br>
      <small>${esc([c.set_by, day(c.set_at)].filter(Boolean).join(', '))}</small></span><button type="button" class="btn sm" aria-label="Undo ${esc(c.name)} and ${esc(c.goes_by)}" onclick="cnUndo(${c.id})">Undo</button></div>`).join('')
    : '<p class="cs-note">Nothing joined yet.</p>';
}
async function cnSend(url, body, title, sub, done) {
  const who = await askName(title, sub); if (!who) return false;
  try { await api(url, {method: 'POST', body: {...body, operator: who}}); }
  catch (e) { toast(e.message, true); cnLoad(); return false; }
  toast(done); cnLoad(); await loadMeta().catch(() => {}); return true;
}
const cnJoin = (name, goes_by) => cnSend('/api/customer-names', {name, goes_by}, `Use ${goes_by} for ${name}?`,
  'New jobs, search and the customer lists use it from now on. Older jobs, files and folders keep their name. You can undo this.', `${name} is joined to ${goes_by}`);
function cnUse(i, k) { const n = CN.data.suggestions[i].names; cnJoin(n[1 - k].name, n[k].name); }
function cnApart(i) {
  const [a, b] = CN.data.suggestions[i].names;
  cnSend('/api/customer-names', {name: a.name, goes_by: b.name, different: true}, 'Are these different customers?', `${a.name} and ${b.name} won't be suggested again. You can undo this.`, 'Marked as different');
}
function cnUndo(id) {
  const c = CN.data.chosen.find(x => x.id === id);
  cnSend(`/api/customer-names/${id}/undo`, {}, c.joined ? `Stop using ${c.goes_by} for ${c.name}?` : 'Suggest these names again?',
    c.joined ? 'They are two customers again. Jobs made since then keep the name they got.' : '', 'Undone');
}
async function cnManual() {
  const name = $('#cn-old').value.trim(), use = $('#cn-new').value.trim(), msg = $('#cn-msg');
  msg.className = 'fieldmsg bad'; msg.textContent = !name || !use ? 'Enter both names' : '';
  if (name && use && await cnJoin(name, use)) { $('#cn-old').value = $('#cn-new').value = ''; }
}
if (document.querySelector('#tool-nav button[data-tool="names"]').classList.contains('on')) cnLoad();
