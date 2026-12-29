/* Run together: jobs with the same ribbon, label size and inlay, offered above the priority list on the Jobs screen.
   The server works out the groups and keeps the due dates (jobmanager/run_together.py). Tests: tests/run_together_test.js. */
/* run-together-logic:start */
function rtMove(j) {
  if (!j.rank) return `new, #${j.new_rank}`;
  return j.rank === j.new_rank ? `stays #${j.rank}` : `#${j.rank} to #${j.new_rank}`;
}
function rtSaves(n) { return `Saves ${n} printer changeover${n === 1 ? '' : 's'}.`; }
function rtPassed(tickets) {
  if (!tickets.length) return '';
  const some = tickets.slice(0, 3).join(', '), more = tickets.length - 3;
  return ` Goes ahead of ${some}${more > 0 ? ` and ${more} more` : ''}. ${tickets.length > 1 ? 'None of them is' : "It isn't"} due sooner.`;
}
/* run-together-logic:end */
let RT_GROUPS = [], RT_N = 0;
const RT_SKIP = new Set();                             // jobs left out on this page, until it is reloaded
async function loadTogether() {
  const n = ++RT_N;
  let got;
  try { got = (await api('/api/priority/together?skip=' + [...RT_SKIP].join(','))).groups; } catch (_) { return; }
  if (n !== RT_N) return;                              // a newer list is on its way
  RT_GROUPS = got; renderTogether();
}
function renderTogether() {
  const box = $('#rt');
  box.hidden = !RT_GROUPS.length && !RT_SKIP.size;
  if (box.hidden) { box.innerHTML = ''; return; }
  const top = box.scrollTop;
  box.innerHTML = `<details ${pref('rt_open', '0') === '1' ? 'open' : ''} ontoggle="setPref('rt_open', this.open ? '1' : '0')">
    <summary>Run together <span class="pc-count">${RT_GROUPS.length || ''}</span></summary>${RT_GROUPS.map((g, i) => `<div class="rt-g">
      <div class="rt-h"><h3>${esc(g.ribbon)} · ${esc(g.size)} · ${esc(g.inlay)}</h3>
        <button class="btn sm primary" onclick="putTogether(${i}, this)">Put together</button></div>
      <ul>${g.jobs.map(j => `<li><button onclick="openJob(${j.id})">${esc(j.ticket)}</button>
        <span class="w">${esc(j.customer)}</span><span class="to">${j.due_date ? `due ${esc(j.due_date)}` : 'no due date'}</span><span class="to mv">${rtMove(j)}</span>
        <button class="x" title="Leave this job out" aria-label="Leave ${esc(j.ticket)} out" onclick="rtSkip(${j.id})">✕</button></li>`).join('')}</ul>
      <p>${rtSaves(g.saves)}${esc(rtPassed(g.passed))}</p></div>`).join('')}
    ${RT_SKIP.size ? `<button class="rt-back" onclick="rtSkip()">Bring back ${RT_SKIP.size} left out</button>` : ''}</details>`;
  box.scrollTop = top;
}
/* Leave one job out of its group, or bring them all back. The server works the places out again. */
function rtSkip(id) { if (id) RT_SKIP.add(id); else RT_SKIP.clear(); loadTogether(); }
async function putTogether(i, btn) {
  const g = RT_GROUPS[i];
  btn.disabled = true;
  try {
    PRIORITY = (await api('/api/priority/together', {method: 'POST', body: {ids: g.jobs.map(j => j.id), skip: [...RT_SKIP]}})).jobs;
    toast(`${g.jobs.length} jobs put together in priority`);
    renderPriority(); loadTogether(); loadJobs();
  } catch (e) { toast(e.message, true); btn.disabled = false; loadPriority(); }
}
