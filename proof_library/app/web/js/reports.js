// Reports: CSV downloads built from the live registry (signed-in administrators only).
import { $, el, put } from './core.js';

const REPORTS = [
  ['/manage/age-report.csv', 'Artwork age review', 'Every proof with its age and review status.'],
  ['/manage/coverage.csv', 'Current proof actions', 'Coverage check of the proof folders.'],
  ['/manage/customer-control.csv?scope=actions', 'Customer actions', 'Renewals, missing items and approval checks.'],
  ['/manage/customer-history.csv', 'Follow-up history', 'Every saved customer follow-up.'],
];

export function show() {
  $('#panel-reports').replaceChildren(el('div', { class: 'panel' },
    el('h2', { class: 'title', text: 'Reports' }),
    el('p', { class: 'lead', text: 'Downloads use the live registry.' }),
    el('div', { class: 'ws-reports' }, REPORTS.map(([href, title, sub]) =>
      el('a', { class: 'ws-report', href }, el('b', { text: title }), el('small', { text: sub }))))));
}
