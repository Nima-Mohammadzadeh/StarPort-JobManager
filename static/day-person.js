/* Who is on this PC today. Asked once a day; the name is then filled in everywhere, and the person's own theme, filters
   and list layout come with it. Loaded after the page's own script. Nothing here is a login. */

/* day-logic:start (tests/day_person_test.js runs this block) */
const DAY_IDLE = 2 * 60 * 60 * 1000;      // someone working through midnight is not asked; a PC left overnight is
/* st: {day: when a name was picked (YYYY-MM-DD), used: last click or key (ms), always: "always me on this PC"}. */
function dayDue(st, today, now) {
  if (st.always) return false;
  if (!st.day) return true;
  return st.day !== today && !(now >= st.used && now - st.used < DAY_IDLE);
}
/* What to send: settings that differ from what the server has. null: back to the usual. */
function dayChanges(have, saved) {
  const out = {};
  new Set([...Object.keys(have), ...Object.keys(saved)]).forEach(k => {
    const a = k in have ? have[k] : null, b = k in saved ? saved[k] : null; if (a !== b) out[k] = a;
  });
  return out;
}
/* The names to press: whoever was here last comes first. A typed name matches the list whatever its capitals. */
function dayNames(names, last) {
  const same = (a, b) => a.toLowerCase() === b.toLowerCase();
  return last ? [names.find(n => same(n, last)) || last, ...names.filter(n => !same(n, last))] : [...names];
}
function dayMatch(typed, names) {
  const t = typed.trim().replace(/\s+/g, ' '); return names.find(n => n.toLowerCase() === t.toLowerCase()) || t;
}
/* day-logic:end */

/* What follows the person. Everything else belongs to the PC: printing, Open folder, and which section was open. */
const PERSON_KEYS = ['jm-theme', 'jm-theme-light', 'jm-theme-dark', 'jm_status', 'jm_group', 'jm_density', 'jm_collapsed', 'jm_sidetab',
  'jm_floor_filter', 'jm_ar_sort', 'jm_ar_dir', 'jm_ar_size', 'jm_pr_sort', 'jm_pr_dir', 'jm_tpl_view', 'jm_tpl_by', 'jm_rt_panel', 'jm_attn_folded'];
const dayDrop = k => { try { localStorage.removeItem(k); } catch (_) { /* not saved */ } };
const dayPerson = () => lsGet('jm_person') || '';        // whose settings are in use; '' when nobody was picked
const dayState = () => ({day: lsGet('jm_day') || '', used: +(lsGet('jm_day_used') || 0), always: lsGet('jm_day_always') === '1'});
const dayIsDue = () => dayDue(dayState(), localIso(), Date.now());
const dayHave = () => Object.fromEntries(PERSON_KEYS.map(k => [k, lsGet(k)]).filter(([, v]) => v !== null));
function daySaved() { try { return JSON.parse(lsGet('jm_person_saved') || '{}'); } catch (_) { return {}; } }

/* Put a person's settings on the page without loading it again, so nothing half typed is lost. */
function dayApply(saved) {
  PERSON_KEYS.forEach(k => k in saved ? lsSet(k, saved[k]) : dayDrop(k));
  setTheme(lsGet('jm-theme') || 'ocean');
  ['jm-theme', 'jm-theme-light', 'jm-theme-dark'].forEach(k => { if (!(k in saved)) dayDrop(k); });   // setTheme writes them
  STATUS_FILTER = savedFilter('status', FILTERS, 'all'); FLOOR_FILTER = savedFilter('floor_filter', FFILTERS, 'running');
  GROUP_BY = pref('group', 'customer'); DENSITY = pref('density', 'compact');
  try { COLLAPSED = new Set(JSON.parse(pref('collapsed', '[]'))); } catch (_) { COLLAPSED = new Set(); }
  Object.assign(AR, {page: 1, size: +pref('ar_size', '50'), sort: pref('ar_sort', 'archived'), dir: pref('ar_dir', 'desc')});
  Object.assign(PR, {page: 1, sort: pref('pr_sort', 'customer'), dir: pref('pr_dir', 'asc')});
  const by = lsGet('jm_tpl_by') === 'folder' ? 'folder' : 'customer';
  if (TL.by !== by) { TL.customer = TL.folder = null; TL.page = 1; }
  TL.layout = lsGet('jm_tpl_view') === 'list' ? 'list' : 'grid'; TL.by = by;
  PANEL_OPEN = lsGet('jm_rt_panel') !== '0';
  const tab = jsSideTab(pref('sidetab', '')), kept = lsGet('jm_sidetab'); setSideTab(tab); if (kept === null) dayDrop('jm_sidetab');
  renderJobs(); loadAttention();
  const on = v => $('#v-' + v).classList.contains('on');
  if (on('rolls')) loadFloor(true); if (on('archive')) loadArchive(); if (on('proofs')) loadProofs(); if (on('templates')) loadTemplates();
}

/* Use this person's settings from now on. Someone new keeps what the PC shows, and that becomes theirs. */
async function dayLoadPerson(name) {
  await daySend();                                       // the person before: their last change
  dayDrop('jm_person');
  let saved;
  try { saved = (await api('/api/person-settings?name=' + encodeURIComponent(name))).settings; }
  catch (_) { toast(`${name}'s own settings could not be loaded. This PC's are used for now.`, true); return; }
  if (operator() !== name) return;                       // switched again while it loaded
  if (saved && Object.keys(dayChanges(dayHave(), saved)).length) dayApply(saved);
  lsSet('jm_person_saved', JSON.stringify(saved || {})); lsSet('jm_person', name);
  daySend();
}
let DAY_SENDING = null;
function daySend() {
  const name = dayPerson(); if (!name) return Promise.resolve();
  if (DAY_SENDING) return DAY_SENDING;
  const have = dayHave(), changes = dayChanges(have, daySaved());
  if (!Object.keys(changes).length) return Promise.resolve();
  DAY_SENDING = api('/api/person-settings', {method: 'POST', body: {name, changes}})
    .then(() => { if (dayPerson() === name) lsSet('jm_person_saved', JSON.stringify(have)); })
    .catch(() => { /* sent again at the next look */ }).finally(() => { DAY_SENDING = null; });
  return DAY_SENDING;
}

/* The question. due: nobody was picked today, so there is no Cancel. */
let DAY_DUE = false;
async function dayAsk(due) {
  if ($('#ov-day').classList.contains('on')) return;
  DAY_DUE = due;
  $('#day-title').textContent = due ? "Who's on this PC today?" : 'Who is using this PC now?';
  $('#day-skip').textContent = due ? 'Skip for today' : 'Cancel';
  $('#day-other').value = ''; $('#day-msg').textContent = ''; $('#day-always').checked = dayState().always;
  dayDraw(); openOv('ov-day'); $('#day-box').focus();     // not a text box: a scan must not be taken for a name
  await loadEncoders(); dayDraw();
}
function dayDraw() {
  const names = dayNames(ENCODERS, operator());
  $('#day-names').innerHTML = names.map(n => `<button type="button" class="btn" data-name="${esc(n)}" onclick="dayPick(this.dataset.name)">${esc(n)}</button>`).join('');
}
async function dayPick(name) {
  name = dayMatch(name, ENCODERS);
  if (!name) { $('#day-msg').textContent = 'Pick or type a name'; return; }
  lsSet('jm_operator', name); lsSet('jm_day_always', $('#day-always').checked ? '1' : '0'); dayDone();
  await dayLoadPerson(name);
}
/* Nobody in particular: yesterday's name must not sign today's work, so the app asks each time instead. */
function daySkip() {
  if (DAY_DUE) { daySend(); dayDrop('jm_operator'); dayDrop('jm_person'); dayDone(); }
  else closeOv('ov-day');
}
function dayDone() {
  lsSet('jm_day', localIso()); lsSet('jm_day_used', Date.now()); closeOv('ov-day'); dayShow(true);
  if ($('#v-rolls').classList.contains('on') && WORK && !workBusy()) renderWorkKeep();
}
/* Other screens that mark things as yours listen for jm-person. It comes before the new person's settings are put on.
   detail.switched: someone else is on this PC now (picked, skipped, or set in Settings). Otherwise only the name changed:
   one thing signed with another name, or a change made in another tab. */
let DAY_SHOWN = operator(), DAY_ON = dayPerson();
function dayShow(picked) {
  const who = operator(); $('#day-who').textContent = who || 'No name'; $('#day-btn').title = who ? `${who} is on this PC. Press to switch.` : 'Press to pick who is on this PC';
  const switched = picked === true && who !== DAY_ON;
  if (switched) DAY_ON = who;
  if (switched || who !== DAY_SHOWN) { DAY_SHOWN = who; document.dispatchEvent(new CustomEvent('jm-person', {detail: {switched}})); }
}
function setDayAlways(on) { lsSet('jm_day_always', on ? '0' : '1'); toast(on ? 'This PC asks who is on it each day' : 'This PC keeps its name'); }

/* A page left open overnight keeps showing its list. The first click or key asks, and does nothing else. */
function dayUsed(e) {
  if ($('#ov-day').classList.contains('on')) return;
  if (dayIsDue()) {
    if (document.querySelector('.ov.on') || !$('#v-proofbuilder') || $('#v-proofbuilder').classList.contains('on')) return;   // after what is open
    e.preventDefault(); e.stopPropagation(); dayAsk(true); return;
  }
  const now = Date.now(); if (now - dayState().used > 60000) lsSet('jm_day_used', now);
}
document.addEventListener('pointerdown', dayUsed, true);
document.addEventListener('keydown', dayUsed, true);
document.addEventListener('visibilitychange', () => { if (document.hidden) daySend(); });
/* A PC that isn't asked still takes in, once a day, what its person changed on another PC. */
function dayAlways() {
  const st = dayState(); if (!st.always || !operator() || !dayDue({...st, always: false}, localIso(), Date.now())) return;
  lsSet('jm_day', localIso()); dayLoadPerson(operator());
}
setInterval(() => { dayShow(); if (!document.hidden && !document.querySelector('.ov.on')) dayAlways(); daySend(); }, 5000);
$('#day-other').addEventListener('keydown', e => { if (e.key === 'Enter') { e.preventDefault(); dayPick(e.target.value); } });

dayShow();
if (dayIsDue()) dayAsk(true);
else dayAlways();
