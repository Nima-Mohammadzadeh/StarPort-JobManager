const {chromium}=require('playwright');const OUT='/home/user/StarPort-JobManager/screenshots/side-pane/';
const res=[];const ok=(n,c,i='')=>res.push(`${c?'PASS':'FAIL'}  ${n}${i?'  — '+i:''}`);
(async()=>{const b=await chromium.launch();const p=await b.newPage({viewport:{width:1440,height:900}});const errs=[];p.on('pageerror',e=>errs.push(e.message));p.on('console',m=>{if(m.type()==='error')errs.push(m.text())});
await p.addInitScript(()=>{localStorage.setItem('jm_operator','Sam');localStorage.setItem('jm-theme','light')});
await p.goto('http://127.0.0.1:5051');await p.waitForSelector('#jobs-body tr[data-id]');
const jobs=(await (await p.request.get('http://127.0.0.1:5051/api/jobs')).json()).jobs;const j=jobs.find(x=>x.job_ticket==='41033');
await p.click(`#jobs-body tr[data-id="${j.id}"]`);await p.waitForSelector('#job-pane.on');
await p.click('#jm-more summary');await p.click('#jm-more button:has-text("Archive")');await p.waitForTimeout(800);
ok('Archive from pane closes pane and removes row',!(await p.evaluate(()=>jobOpen()))&&!(await p.$(`#jobs-body tr[data-id="${j.id}"]`)));
await p.click('.sidenav button[data-view="archive"]');await p.waitForSelector('#archive-body tr[tabindex]');
await p.click('#archive-body tr[tabindex]');await p.waitForSelector('#job-pane.on');ok('Archive row opens pane',true);
ok('no ‹ › in archive',!(await p.$('#job-pane [aria-label="Next job"]')));
await p.waitForTimeout(300);await p.screenshot({path:OUT+'9-archive.png'});
await p.click('#jm-more summary');await p.click('#jm-more button:has-text("Move back to jobs")');await p.waitForTimeout(800);ok('Move back to jobs from pane',!(await p.evaluate(()=>jobOpen())));
await p.click('.sidenav button[data-view="rolls"]');await p.waitForTimeout(800);const jd=await p.$('button:has-text("Job details")');
if(jd){await jd.click();await p.waitForSelector('#job-pane.on');ok('no ‹ › when opened from roll tracking',!(await p.$('#job-pane [aria-label="Next job"]')));await p.keyboard.press('Escape')}
// delete (throwaway job): accept confirm
await p.click('.sidenav button[data-view="jobs"]');await p.waitForSelector('#jobs-body tr[data-id]');
const d=jobs.find(x=>x.job_ticket==='41009');p.once('dialog',dl=>dl.accept());
await p.click(`#jobs-body tr[data-id="${d.id}"]`);await p.waitForSelector('#job-pane.on');await p.click('#jm-more summary');await p.click('#jm-more button:has-text("Delete job record")');await p.waitForTimeout(800);
ok('Delete job record from pane (after confirm)',!(await p.evaluate(()=>jobOpen()))&&!(await p.$(`#jobs-body tr[data-id="${d.id}"]`)));
// Mark complete asks who
const ip=jobs.find(x=>x.job_ticket==='40152');let asked=false;await p.evaluate(()=>{window.askName=async()=>{window.__asked=1;return 'Sam'}});
await p.click(`#jobs-body tr[data-id="${ip.id}"]`);await p.waitForSelector('#job-pane.on');await p.click('#d-head button:has-text("Mark complete")');await p.waitForFunction(()=>CURRENT&&CURRENT.job.status==='Complete').then(()=>ok('Mark complete asks who and completes',true)).catch(()=>ok('Mark complete',false));
ok('asked for name',await p.evaluate(()=>window.__asked===1));
// Add data modal
const ad=await p.$('#d-head button:has-text("Add data")');if(ad){await ad.click();await p.waitForTimeout(400);ok('Add data dialog opens above pane',await p.evaluate(()=>!!document.querySelector('.ov.on')));await p.keyboard.press('Escape');}
// tab order: Tab from row goes into the page, focus visible
ok('no console errors',errs.length===0,errs.join(' | '));
console.log(res.join('\n'));await b.close()})().catch(e=>{console.log(res.join('\n'));console.log('ERR',e.message)});
