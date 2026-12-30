/* Settings > Changes: who changed a shared setting, what it was before, and Put back (jobmanager/setting_changes.py).
   Loaded before the page's own script: it uses its helpers ($, api, esc, ago, toast) once the page runs. */
/* setting-changes-logic:start (tests/setting_changes_test.js) */
/* One value in words. */
function settingWords(v) {
  if (v === true) return 'On';
  if (v === false) return 'Off';
  if (v === null || v === undefined || v === '') return 'not set';
  if (typeof v === 'object') return JSON.stringify(v);
  return String(v);
}
/* What a change did, as [text, is it the new value] parts. A list of names says only which names came and went. */
function settingParts(c) {
  if (c.hidden) return [['changed (the value is never shown)', false]];
  if (!c.list) return [[settingWords(c.old) + ' to ', false], [settingWords(c.new), true]];
  const day = d => {
    if (typeof d !== 'object' || !d) return String(d);
    const about = [d.kind === 'overtime' ? 'overtime' : 'closed', d.shift && d.shift !== 'both' ? d.shift + ' shift' : '', d.from + (d.to && d.to !== d.from ? ' to ' + d.to : '')];
    return (d.name ? d.name + ' ' : '') + '(' + about.filter(Boolean).join(', ') + ')';
  };
  const names = v => {
    if (typeof v === 'string' && v.startsWith('[')) { try { v = JSON.parse(v); } catch (_) {} }
    return Array.isArray(v) ? v.map(day) : String(v || '').split('\n').filter(Boolean);
  };
  const was = names(c.old), now = names(c.new);
  const added = now.filter(n => !was.includes(n)), gone = was.filter(n => !now.includes(n));
  if (added.length === 1 && gone.length === 1 && was.length === now.length && was.indexOf(gone[0]) === now.indexOf(added[0]))
    return [[gone[0] + ' to ', false], [added[0], true]];
  if (!added.length && !gone.length) return [['put in another order', false]];
  const out = [];
  if (added.length) out.push(['added ', false], [added.join(', '), true]);
  if (gone.length) out.push([(added.length ? ', ' : '') + 'removed ' + gone.join(', '), false]);
  return out;
}
/* Only what was changed on this screen, so saving never undoes, or takes the blame for, what another PC saved meanwhile.
   shown: the settings the boxes were filled from. */
function changedSettings(body, shown) {
  const flat = v => v === true ? '1' : v === false ? '0' : String(v === null || v === undefined ? '' : v).trim();
  return Object.fromEntries(Object.entries(body).filter(([k, v]) => !shown || !(k in shown) || flat(v) !== flat(shown[k])));
}
/* setting-changes-logic:end */

let SETTINGS_SHOWN = null;                 // the shared settings as the boxes were last filled
let SETTING_LOG_LIMIT = 30;
const settingBoxes = () => [...document.querySelectorAll('#v-settings input[id^="s-"], #v-settings select[id^="s-"], #v-settings textarea[id^="s-"]')];
const boxValue = el => el.type === 'checkbox' ? el.checked : el.value;
function settingsFilled(settings) {
  SETTINGS_SHOWN = {...settings};
  settingBoxes().forEach(el => { el.filled = boxValue(el); });
}
/* Fill the boxes again after a save, and keep what is typed but not saved in the other sections. */
async function refillSettings(savedSection) {
  const typed = settingBoxes().filter(el => boxValue(el) !== el.filled && el.closest('.panel').dataset.sec !== savedSection).map(el => [el, boxValue(el)]);
  await loadSettings();
  typed.forEach(([el, v]) => { if (el.type === 'checkbox') el.checked = v; else el.value = v; });
  picSwitch();
}
async function settingsWho() { return operator() || !!(await askName('Who is changing the settings?', 'Saved on this PC and shown in Settings, Changes.')); }
/* Save what changed in one section of Settings. True when it was saved. */
async function saveSettings(section, body, done) {
  const changed = changedSettings(body, SETTINGS_SHOWN);
  if (!Object.keys(changed).length) { await refillSettings(section); toast('Nothing was changed'); return false; }
  if (!await settingsWho()) return false;
  await api('/api/settings', {method: 'POST', body: changed});
  await refillSettings(section);
  toast(done);
  return true;
}
function settingRow(c) {
  const words = settingParts(c).map(([t, isNew]) => isNew ? `<b>${esc(t)}</b>` : esc(t)).join('');
  return `<li class="setchg"><div class="setchg-what"><span class="setchg-name">${esc(c.label)}</span> <span>${words}</span>
    <span class="meta">${esc(c.actor || 'No name')}, ${ago(c.ts)}${c.undo ? ', put back' : ''}</span></div>${c.put_back
    ? `<button type="button" class="btn sm" data-label="${esc(c.label)}" aria-label="Put back ${esc(c.label)}: ${esc(c.list ? 'the list before this change' : settingWords(c.old))}" onclick="putSettingBack(this, ${+c.id}, ${+c.latest})">Put back</button>` : ''}</li>`;
}
async function loadSettingChanges(more) {
  if (more) SETTING_LOG_LIMIT += 100;
  const box = $('#set-log');
  try {
    const d = await api('/api/settings/changes?limit=' + SETTING_LOG_LIMIT);
    box.innerHTML = d.items.length ? `<ul class="setlog">${d.items.map(settingRow).join('')}</ul>`
      + (d.more ? '<button type="button" class="btn sm quiet" onclick="loadSettingChanges(true)">Show older changes</button>' : '')
      : '<div class="bk-empty">No changes yet. The list starts with the next setting someone changes.</div>';
  } catch (e) { box.innerHTML = `<div class="bk-bad">${esc(e.message)}</div>`; }
}
async function putSettingBack(btn, id, latest) {
  if (!await settingsWho()) return;
  btn.disabled = true;
  try { await api(`/api/settings/changes/${id}/put-back`, {method: 'POST', body: {latest}}); toast(`${btn.dataset.label} put back`); await refillSettings(''); }
  catch (e) { toast(e.message, true); loadSettingChanges(); }
}
