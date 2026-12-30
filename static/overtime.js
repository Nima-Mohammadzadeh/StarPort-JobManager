/* Tools, Overtime sign-up: who works each overtime shift, and why. Loaded after the page's own script and uses its
   helpers ($, api, ask, esc, toast, operator, closedDate, localIso). The days come from Settings, Closed and overtime. */
let OT = null;
const otDate = iso => closedDate(iso, {weekday: 'long', ...(iso.slice(0, 4) === localIso().slice(0, 4) ? {} : {year: 'numeric'})});
function otShift(day, s) {
  const who = s.people.map(p => `<li><span><b>${esc(p.name)}</b> ${esc(p.why)}</span><button type="button" class="btn sm quiet" data-off="${p.id}" aria-label="Take ${esc(p.name)} off ${SHIFT_NAMES[s.shift]}">Take off</button></li>`).join('');
  return `<div class="ot-shift"><div class="ot-h"><b>${SHIFT_NAMES[s.shift]}</b><span class="sub">${s.listed ? esc(s.why) : 'Not on the overtime list any more'}</span>
    ${s.listed ? `<button type="button" class="btn sm" data-day="${day}" data-shift="${s.shift}">Sign up</button>` : ''}</div>${who ? `<ul>${who}</ul>` : '<p class="sub">Nobody signed up yet</p>'}</div>`;
}
const otDay = d => `<section class="ot-day"><h3>${otDate(d.day)}</h3>${d.shifts.map(s => otShift(d.day, s)).join('')}</section>`;
function otDraw(d) {
  OT = d; const open = !!$('#ot-list details[open]');
  $('#ot-list').innerHTML = (d.coming.map(otDay).join('') || '<p class="d">No overtime coming up. Add an overtime day in Settings, Closed and overtime.</p>')
    + (d.past.length ? `<details class="more"${open ? ' open' : ''}><summary>Last 90 days (${d.past.length})</summary>${d.past.map(otDay).join('')}</details>` : '');
}
async function otLoad() {
  try { otDraw(await api('/api/overtime')); loadErr('ot-err', 'the overtime list'); } catch (e) { loadErr('ot-err', 'the overtime list', e, otLoad); }
}
async function otSend(url, body, done) {
  try { otDraw(await api(url, {method: 'POST', body})); toast(done); } catch (e) { toast(e.message, true); otLoad(); }
}
async function otSignUp(day, shift) {
  const s = OT[day < localIso() ? 'past' : 'coming'].find(d => d.day === day)?.shifts.find(x => x.shift === shift); if (!s) return otLoad();
  let name, why;
  const ok = await ask({title: `Overtime, ${otDate(day)}, ${SHIFT_NAMES[shift]}`, ok: 'Sign up',
    html: `<label class="f">Your name<input class="i" id="ot-name" list="dl-names" maxlength="40" autocomplete="off" value="${esc(operator())}"></label>
      <label class="f" style="margin-top:10px">Why you are working<textarea class="i" id="ot-why" rows="2" maxlength="200">${esc(s.why)}</textarea></label>`,
    run: () => {
      name = $('#ot-name').value.trim(); why = $('#ot-why').value.trim();
      if (!name) throw new Error('Pick your name'); if (!why) throw new Error('Say why you are working');
    }});
  if (ok) await otSend('/api/overtime', {day, shift, name, why}, `${name} is signed up`);
}
$('#ot-list').addEventListener('click', async e => {
  const b = e.target.closest('button'); if (!b) return;
  if (b.dataset.day) return otSignUp(b.dataset.day, b.dataset.shift);
  const p = [...OT.coming, ...OT.past].flatMap(d => d.shifts.flatMap(s => s.people)).find(x => x.id === +b.dataset.off); if (!p) return;
  if (await ask({title: `Take ${p.name} off this shift?`, text: 'The record keeps that they had signed up, who took them off and when.', ok: 'Take off', danger: true}))
    await otSend(`/api/overtime/${p.id}/take-off`, {}, `${p.name} was taken off`);
});
