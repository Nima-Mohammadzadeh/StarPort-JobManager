/* The job pane's "Jobs on this PO" part: every job on the same customer's PO (jobmanager/po_jobs.py). Uses the helpers of
   templates/index.html. */
/* po-logic:start (tests/po_jobs_test.js runs this block) */
/* The words over the list: how far the whole PO is, then the line under it. n: how a number is written. */
function poWords(p, n) {
  const jobs = k => `${n(k)} job${k === 1 ? '' : 's'}`;
  if (!p.total) return {head: `${jobs(p.cancelled)}, all cancelled`, line: ''};
  return {
    head: p.done === p.total ? `All ${jobs(p.total)} done` : `${n(p.done)} of ${jobs(p.total)} done`,
    line: [`${n(p.labels_done)} of ${n(p.labels)} labels`, p.on_hold && `${n(p.on_hold)} on hold`, p.last_due && `last one due ${p.last_due}`,
      p.no_due && `${n(p.no_due)} without a due date`, p.cancelled && `${n(p.cancelled)} cancelled, not counted`].filter(Boolean).join(' · ')};
}
/* Labels done as a bar width. Never full while labels are left. */
function poPercent(p) { return !p.labels ? 0 : p.labels_done >= p.labels ? 100 : Math.min(99, p.labels_done / p.labels * 100); }
/* The first `cap` jobs, unless all are asked for. One job over is shown instead of a button. */
function poShown(jobs, all, cap = 6) { return all || jobs.length <= cap + 1 ? jobs : jobs.slice(0, cap); }
/* po-logic:end */
let PO_ALL = null;                                     // the PO whose whole list is open, as customer and number

function poHtml(p, job) {
  const t = poWords(p, fmt), shown = poShown(p.jobs, PO_ALL === poId(p, job)), today = localIso();
  const row = j => {
    const own = j.id === job.id, tag = own ? 'div' : 'button';
    const facts = [j.labels ? `${fmt(j.labels_done)} of ${fmt(j.labels)} labels` : '', j.archived ? 'archived' : ''].filter(Boolean).join(' · ');
    return `<${tag} class="po-row${own ? ' own' : ''}"${own ? '' : ` type="button" onclick="openJob(${j.id})"`}>
      <span class="po-main"><b class="data">${esc(j.job_ticket || j.job_number)}</b> ${esc([j.title, j.label_size].filter(Boolean).join(', '))}${own ? ' <span class="sub">(this job)</span>' : ''}
        ${facts ? `<span class="sub po-facts">${facts}</span>` : ''}${j.hold ? `<span class="hold-why">${esc(holdText(j.hold))}</span>` : ''}</span>
      <span class="po-end"><span class="pill ${stc(j.status)}">${esc(j.status)}</span>${j.due_date ? `<span class="po-due">${dueHtml(j, today)}</span>` : ''}</span></${tag}>`;
  };
  return `<p class="po-head">${t.head}</p>
    ${p.total ? `<div class="progress" aria-hidden="true"><i style="width:${poPercent(p)}%"></i></div><p class="sub">${esc(t.line)}</p>` : ''}
    <div class="po-list">${shown.map(row).join('')}</div>
    ${shown.length < p.jobs.length ? `<button type="button" class="btn sm" onclick="poShowAll()">Show all ${fmt(p.jobs.length)} jobs</button>` : ''}`;
}
const poId = (p, job) => JSON.stringify([job.customer, p.po]);
function poShowAll() {
  PO_ALL = poId(CURRENT.job.po_jobs, CURRENT.job); $('#d-po').innerHTML = poHtml(CURRENT.job.po_jobs, CURRENT.job);
  const next = $('#d-po').querySelectorAll('.po-row')[6]; if (next) next.focus({preventScroll: true});
}
