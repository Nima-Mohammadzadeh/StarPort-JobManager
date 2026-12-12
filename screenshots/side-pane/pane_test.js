const {chromium}=require('playwright');
const OUT='/home/user/StarPort-JobManager/screenshots/side-pane/';
const results=[];const ok=(name,cond,info='')=>{results.push(`${cond?'PASS':'FAIL'}  ${name}${info?'  — '+info:''}`)};
(async()=>{
const b=await chromium.launch();const ctx=await b.newContext({viewport:{width:1440,height:900}});
const p=await ctx.newPage();const errs=[];p.on('pageerror',e=>errs.push('pageerror: '+e.message));p.on('console',m=>{if(m.type()==='error')errs.push('console: '+m.text())});
await p.addInitScript(()=>{localStorage.setItem('jm_operator','Sam');localStorage.setItem('jm-theme','light')});
await p.goto('http://127.0.0.1:5051');await p.waitForSelector('#jobs-body tr[data-id]');
await p.evaluate(()=>{window.askName=async()=> 'Sam'});
await p.screenshot({path:OUT+'0-list-closed.png'});
const rows=async()=>p.$$eval('#jobs-body tr[data-id]',r=>r.filter(x=>x.offsetParent).map(x=>+x.dataset.id));
const R=await rows();
// 1 open by click
await p.click(`#jobs-body tr[data-id="${R[0]}"]`);await p.waitForSelector('#job-pane.on');await p.waitForTimeout(300);
const st=await p.evaluate(()=>({pane:document.querySelector('#job-pane').getBoundingClientRect().toJSON(),app:document.querySelector('.app').getBoundingClientRect().toJSON(),sel:[...document.querySelectorAll('#jobs-body tr.sel')].map(r=>+r.dataset.id),title:document.querySelector('#jm-title').textContent,cur:CURRENT.job.id,overlay:!!document.querySelector('.ov.on'),hscroll:document.documentElement.scrollWidth>innerWidth}));
ok('click row opens docked pane',st.pane.right===1440&&st.pane.width>400,`pane ${Math.round(st.pane.width)}px`);
ok('list shrinks beside pane, not covered',Math.round(st.app.right)<=Math.round(st.pane.left)+1,`app right ${Math.round(st.app.right)}, pane left ${Math.round(st.pane.left)}`);
ok('no backdrop overlay',!st.overlay);ok('row highlighted',st.sel.length===1&&st.sel[0]===R[0]);ok('no horizontal scroll',!st.hscroll);
await p.screenshot({path:OUT+'1-pane-open.png'});
// 2 click another row while open
await p.click(`#jobs-body tr[data-id="${R[2]}"]`);await p.waitForFunction(id=>CURRENT&&CURRENT.job.id===id,R[2]);
ok('clicking another row swaps pane in place',await p.evaluate(()=>document.querySelectorAll('#jobs-body tr.sel').length===1));
// 3 keyboard: row focused -> ArrowDown
await p.focus(`#jobs-body tr[data-id="${R[2]}"]`);await p.keyboard.press('ArrowDown');await p.waitForFunction(id=>CURRENT&&CURRENT.job.id===id,R[3]);
ok('ArrowDown on focused row opens next job',true);ok('focus follows to next row',await p.evaluate(id=>document.activeElement.dataset&&+document.activeElement.dataset.id===id,R[3]));
await p.keyboard.press('ArrowUp');await p.waitForFunction(id=>CURRENT&&CURRENT.job.id===id,R[2]);ok('ArrowUp opens previous job',true);
await p.focus('#job-pane');await p.keyboard.press('j');await p.waitForFunction(id=>CURRENT&&CURRENT.job.id===id,R[3]);ok('J from pane opens next',true);
await p.keyboard.press('k');await p.waitForFunction(id=>CURRENT&&CURRENT.job.id===id,R[2]);ok('K opens previous',true);
// rapid J presses: last wins
for(let i=0;i<4;i++)await p.keyboard.press('j');await p.waitForTimeout(800);
ok('rapid J presses settle on the right job',await p.evaluate(id=>CURRENT.job.id===id&&document.querySelector('#d-body').dataset.job==id,R[6]),`expected ${R[6]}`);
// prev/next buttons
await p.click('#job-pane [aria-label="Next job"]');await p.waitForFunction(id=>CURRENT&&CURRENT.job.id===id,R[7]);ok('› button opens next job',true);
await p.click('#job-pane [aria-label="Previous job"]');await p.waitForFunction(id=>CURRENT&&CURRENT.job.id===id,R[6]);ok('‹ button opens previous job',true);
// J typed inside note textarea must not navigate
await p.fill('#d-note-body','half typed note j k');await p.focus('#d-note-body');await p.keyboard.press('j');await p.waitForTimeout(400);
ok('J inside note field types, does not navigate',await p.evaluate(id=>CURRENT.job.id===id,R[6]));
// draft per job
await p.click(`#jobs-body tr[data-id="${R[0]}"]`);await p.waitForFunction(id=>CURRENT.job.id===id,R[0]);
ok('note draft does not carry to another job',await p.$eval('#d-note-body',t=>t.value)==='');
await p.click(`#jobs-body tr[data-id="${R[6]}"]`);await p.waitForFunction(id=>CURRENT.job.id===id,R[6]);
ok('note draft comes back on its own job',(await p.$eval('#d-note-body',t=>t.value)).startsWith('half typed note'));
await p.fill('#d-note-body','');
// 4 Escape closes, focus returns to the row
await p.focus(`#jobs-body tr[data-id="${R[6]}"]`);await p.keyboard.press('Escape');await p.waitForTimeout(300);
ok('Esc closes pane',!(await p.evaluate(()=>jobOpen()))&&!(await p.evaluate(()=>document.body.classList.contains('pane-open'))));
ok('list returns to full width',await p.evaluate(()=>Math.round(document.querySelector('.app').getBoundingClientRect().right)===innerWidth));
ok('closed pane is not tabbable',await p.evaluate(()=>getComputedStyle(document.querySelector('#job-pane')).visibility==='hidden'));
// Enter on row opens
await p.focus(`#jobs-body tr[data-id="${R[1]}"]`);await p.keyboard.press('Enter');await p.waitForSelector('#job-pane.on');ok('Enter on focused row opens pane',true);
// ✕ close button
await p.click('#job-pane [aria-label="Close job details"]');await p.waitForTimeout(250);ok('✕ closes pane',!(await p.evaluate(()=>jobOpen())));
// 5 Actions: find a Pending job
const jobs=(await (await p.request.get('http://127.0.0.1:5051/api/jobs')).json()).jobs;
const pend=jobs.find(j=>j.status==='Pending'&&!j.archived_at&&j.upc);
await p.evaluate(id=>openJob(id),pend.id);await p.waitForSelector('#job-pane.on');await p.waitForTimeout(300);
const btns=await p.$$eval('#d-head .d-actions > button, #d-head .d-actions summary',bs=>bs.map(b=>b.textContent.trim()));
ok('action buttons present',['Start job','Open folder','Print roll sheet','Edit','More ▾'].every(x=>btns.includes(x)),btns.join(' | '));
await p.click('#d-head button:has-text("Start job")');await p.waitForFunction(()=>CURRENT&&CURRENT.job.status==='In Progress');
ok('Start job works from pane, pane stays open',await p.evaluate(()=>jobOpen()));
ok('list row status updated live',await p.waitForFunction(id=>{const r=document.querySelector(`#jobs-body tr[data-id="${id}"] .pill`);return r&&r.textContent==='In Progress'},pend.id).then(()=>true).catch(()=>false));
await p.click('#d-head button:has-text("Put on hold")');await p.waitForFunction(()=>CURRENT.job.status==='On Hold');ok('Put on hold works',true);
await p.click('#d-head button:has-text("Resume job")');await p.waitForFunction(()=>CURRENT.job.status==='In Progress');ok('Resume works',true);
// Edit modal above pane, Esc closes only modal
await p.click('#d-head button:has-text("Edit")');await p.waitForSelector('#ov-edit.on');
const zOk=await p.evaluate(()=>{const r=document.querySelector('#ov-edit .modal').getBoundingClientRect();const el=document.elementFromPoint(r.left+r.width/2,r.top+20);return document.querySelector('#ov-edit').contains(el)});
ok('Edit dialog shows above the pane',zOk);
await p.screenshot({path:OUT+'4-edit-over-pane.png'});
await p.keyboard.press('Escape');await p.waitForTimeout(200);
ok('Esc closes Edit dialog but keeps pane',!(await p.$('#ov-edit.on'))&&await p.evaluate(()=>jobOpen()));
// Edit save
await p.click('#d-head button:has-text("Edit")');await p.waitForSelector('#ov-edit.on');
const poSel=await p.$('#ov-edit [id$="po_number"]');
if(poSel){await poSel.fill('PO-PANE-1');await p.click('#ov-edit .m-foot .btn.primary');await p.waitForFunction(()=>CURRENT.job.po_number==='PO-PANE-1').then(()=>ok('Edit save updates pane',true)).catch(()=>ok('Edit save updates pane',false));}else ok('Edit save updates pane',false,'po field not found');
// More menu: priority add/remove, archive/unarchive, set status
await p.click('#jm-more summary');ok('More menu opens',await p.evaluate(()=>$('#jm-more').open));
await p.click('#jm-more button:has-text("Add to priority")');await p.waitForFunction(()=>CURRENT&&CURRENT.job.priority_rank).then(()=>ok('Add to priority',true)).catch(()=>ok('Add to priority',false));
await p.click('#jm-more summary');await p.click('#jm-more button:has-text("Remove from priority")');await p.waitForFunction(()=>CURRENT&&!CURRENT.job.priority_rank).then(()=>ok('Remove from priority',true)).catch(()=>ok('Remove from priority',false));
await p.click('#jm-more summary');await p.selectOption('#jm-status','Pending');await p.waitForFunction(()=>CURRENT.job.status==='Pending').then(()=>ok('Set status from menu',true)).catch(()=>ok('Set status from menu',false));
// Notes: add one
await p.fill('#d-note-body','Pane test note');
const addBtn=await p.$('#d-body .composer button.primary, #d-body .composer button:has-text("Add")');
if(addBtn){await addBtn.click();await p.waitForFunction(()=>document.querySelector('#d-notes').textContent.includes('Pane test note')).then(()=>ok('Add note from pane',true)).catch(()=>ok('Add note from pane',false));}else ok('Add note from pane',false,'button not found');
// Files: add template opens picker above pane
const at=await p.$('#d-body button:has-text("Add template")');if(at&&await at.isEnabled()){await at.click();await p.waitForSelector('#ov-tpick.on');ok('Add template picker opens',true);await p.keyboard.press('Escape');}else ok('Add template picker opens',false,'disabled/no folder');
const rw=await p.$('#d-body button:has-text("Rewrite checklist")');if(rw&&await rw.isEnabled()){await rw.click();await p.waitForTimeout(800);ok('Rewrite checklist runs',true)}
// upload
const fi=await p.$('#d-body input[type=file]');if(fi){await fi.setInputFiles({name:'pane-test.txt',mimeType:'text/plain',buffer:Buffer.from('hi')});await p.waitForFunction(()=>document.querySelector('#d-body .files').textContent.includes('pane-test')).then(()=>ok('Upload file from pane',true)).catch(()=>ok('Upload file from pane',false));}
// print roll sheet opens new tab
const job40121=jobs.find(j=>j.job_ticket==='40121');await p.evaluate(id=>openJob(id),job40121.id);await p.waitForFunction(id=>CURRENT.job.id===id,job40121.id);
const [tab]=await Promise.all([ctx.waitForEvent('page'),p.click('#d-head button:has-text("Print roll sheet")')]);await tab.waitForLoadState();ok('Print roll sheet opens tab',tab.url().includes('/roll-sheet'));await tab.close();
await p.waitForTimeout(300);await p.screenshot({path:OUT+'2-pane-40121.png'});
// scroll pane to see full
await p.evaluate(()=>document.querySelector('#job-pane').scrollTop=99999);await p.waitForTimeout(200);await p.screenshot({path:OUT+'3-pane-scrolled.png'});
ok('pane header sticky while scrolling',await p.evaluate(()=>document.querySelector('#d-top').getBoundingClientRect().top===0));
// Open in roll tracking
await p.click('#d-body button:has-text("Open in roll tracking")');await p.waitForTimeout(800);
ok('Open in roll tracking switches view and closes pane',await p.evaluate(()=>document.querySelector('#v-rolls').classList.contains('on')&&!jobOpen()));
// from roll tracking: Job details
const jd=await p.$('button:has-text("Job details")');if(jd){await jd.click();await p.waitForSelector('#job-pane.on');ok('Job details from roll tracking opens pane',true);
ok('no ‹ › buttons outside the jobs list',!(await p.$('#job-pane [aria-label="Next job"]')));await p.screenshot({path:OUT+'5-pane-over-rolltracking.png'});await p.keyboard.press('Escape');}
// archive view
await p.evaluate(()=>showView('archive'));await p.waitForTimeout(800);const ar=await p.$("#archive-body tr[tabindex]");if(ar){await ar.click();await p.waitForSelector('#job-pane.on').then(()=>ok('Archive row opens pane',true)).catch(()=>ok('Archive row opens pane',false));await p.keyboard.press('Escape');}else ok('Archive row opens pane',false,'no archived rows in demo');
// view switch closes pane
await p.evaluate(()=>showView('jobs'));await p.waitForSelector('#jobs-body tr[data-id]');
await p.click(`#jobs-body tr[data-id="${R[0]}"]`);await p.waitForSelector('#job-pane.on');
await p.click('.sidenav button[data-view="templates"]');await p.waitForTimeout(300);ok('switching section closes pane',!(await p.evaluate(()=>jobOpen())));
await p.click('.sidenav button[data-view="jobs"]');await p.waitForSelector('#jobs-body tr[data-id]');
// live refresh while open
await p.click(`#jobs-body tr[data-id="${R[0]}"]`);await p.waitForSelector('#job-pane.on');
const other=(await rows())[4];await p.request.patch(`http://127.0.0.1:5051/api/jobs/${other}`,{data:{status:'On Hold'}});
ok('list refreshes live while pane is open',await p.waitForFunction(id=>{const r=document.querySelector(`#jobs-body tr[data-id="${id}"] .pill`);return r&&r.textContent==='On Hold'},other,{timeout:20000}).then(()=>true).catch(()=>false));
ok('pane still on same job after refresh',await p.evaluate(id=>jobOpen()&&CURRENT.job.id===id,R[0]));
// resize
const before=await p.evaluate(()=>document.querySelector('#job-pane').getBoundingClientRect().width);
const hb=await p.$eval('#jp-resize',e=>e.getBoundingClientRect().toJSON());
await p.mouse.move(hb.x+4,450);await p.mouse.down();await p.mouse.move(hb.x-150,450,{steps:8});await p.mouse.up();
const after=await p.evaluate(()=>document.querySelector('#job-pane').getBoundingClientRect().width);
ok('drag edge resizes pane',after-before>120,`${Math.round(before)} → ${Math.round(after)}`);
await p.reload();await p.waitForSelector('#jobs-body tr[data-id]');await p.click(`#jobs-body tr[data-id="${R[0]}"]`);await p.waitForSelector('#job-pane.on');await p.waitForTimeout(300);
ok('pane width remembered after reload',Math.abs(await p.evaluate(()=>document.querySelector('#job-pane').getBoundingClientRect().width)-after)<2);
await p.dblclick('#jp-resize');await p.waitForTimeout(300);ok('double-click resets width',Math.abs(await p.evaluate(()=>document.querySelector('#job-pane').getBoundingClientRect().width)-before)<2);
// dark
await p.evaluate(()=>toggleTheme());await p.waitForTimeout(300);await p.screenshot({path:OUT+'6-dark.png'});await p.evaluate(()=>toggleTheme());
// wide 1920
await p.setViewportSize({width:1920,height:1080});await p.waitForTimeout(300);await p.screenshot({path:OUT+'7-wide-1920.png'});
// tablet
await p.setViewportSize({width:820,height:1180});await p.waitForTimeout(400);
const tb=await p.evaluate(()=>({w:document.querySelector('#job-pane').getBoundingClientRect().width,h:document.documentElement.scrollWidth>innerWidth}));
ok('tablet: pane is on top of the side nav',await p.evaluate(()=>document.querySelector('#job-pane').contains(document.elementFromPoint(20,300))));ok('tablet: pane goes full width, no horizontal scroll',Math.round(tb.w)===820&&!tb.h,JSON.stringify(tb));await p.screenshot({path:OUT+'8-tablet.png'});
await p.keyboard.press('Escape');
// a11y labels
ok('pane labelled by job title',await p.evaluate(()=>document.querySelector('#job-pane').getAttribute('aria-labelledby')==='jm-title'));
ok('no console errors',errs.length===0,errs.join(' || '));
console.log(results.join('\n'));await b.close()})().catch(e=>{console.log(results.join('\n'));console.log('SCRIPT ERROR',e.message);process.exit(1)});
