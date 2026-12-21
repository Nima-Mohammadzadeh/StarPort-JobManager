# 10. New-hire training program

New hires complete a two-week, ten-day program and then a month of mentored work before running jobs alone. A written score never replaces a hands-on demonstration. Every trainee must handle the stop-work and serial-integrity scenarios 100% correctly.

Trainees learn each task from its work instruction, and each hands-on sign-off in 10.5 names the WI it tests.

### 10.1 The ten days

| Day | Morning | Afternoon | Trainee shows they can |
|---|---|---|---|
| 1 | RFID basics; RFID vs barcode | Encoding schemes (section 4) with practice exercises | Explain the memory banks, convert a serial to hex, and name the three outputs of every job |
| 2 | Printer models; setup and media loading | Job ticket walkthrough; practice reading tickets | Load a roll and ribbon correctly and pull size, inlay, quantity and scheme from three tickets |
| 3 | Building proofs on the standard template; mock approvals | Who to contact (section 2); role-play common customer questions | Build a complete proof from a mock ticket and name the right contact for three scenarios |
| 4 | Pre-encoding checks and job pre-check | Creating jobs in Job Manager and starting them in the Radius DCU; using the encoding checklist | Pre-check a mock job, create it in Job Manager, start it in the DCU, and check its data files for count and duplicates |
| 5 | Media and RFID calibration on each printer model; calibration faults | GS1 and ISO basics; QC checks | Calibrate media with three correct label advances in a row, and log a QC check |
| 6 | BarTender Print Station hands-on | NiceLabel; label design rules | Print an approved template with the right records and quantity, and explain copies vs serials |
| 7 | Scan Fob, Zebra Wedge, the MC3300R with 123RFID, and the Job Manager rewind page | Rewind process, replacement labels, Radius rework and closeout report | Find a label's roll on the rewind page, replace labels with authorized serials, and write a closeout report |
| 8 | Firmware, drivers and diagnostic tools (overview) | Tag memory; simulated faults | Work simulated faults with the symptom table and write a clear shift handoff |
| 9 | Supervised real jobs | Supervised real jobs | Run one full job from ticket to closeout with real records |
| 10 | Written test and hands-on assessment | Review results; plan follow-up training | Pass the written check and every hands-on item below |

### 10.2 Qualification levels

| Level | Who | Can do | Signed off |
|---|---|---|---|
| 1. Foundation | New operators, supervised | Prepare a job, load, calibrate, run a controlled first article, follow stop rules | End of week 2 |
| 2. Independent | Qualified operators | Identify the fault layer, keep evidence, do approved recovery, reconcile physical vs system counts | Before working alone |
| 3. Lead | Encoding Leads and supervisors | Read Media Profiles, diagnose RFID and host problems, control setting changes, authorize restarts | Before lead duties |

Qualification covers specific printers, options and workflows only. Being qualified to run a printer does not include editing BarTender templates.

### 10.3 After the first two weeks

- **First production week:** three completed preflights and first-article records on different jobs.
- **First month:** daily check-ins with a mentor and weekly team meetings to discuss problems and fixes.
- **Before working alone:** Level 2 assessment, a fault-isolation exercise and a safe-restart scenario, then Encoding Lead sign-off.
- **30-day follow-up:** review recurring faults, documentation quality and any refresher needs.
- **Refresher training:** after any major firmware, driver, inlay family or workflow change.

Keep training print files and test EPCs separate from customer production data.

### 10.4 Written knowledge check

| Question | Expected answer |
|---|---|
| 1. What three things does a first-article check prove? | Visible print, barcode and RFID data, each checked separately and recorded |
| 2. Why can a successful BarTender print still produce bad labels? | Software success is not physical success: the tag, print or data can still be wrong |
| 3. What do you record before clearing a printer fault? | Error text, printer, job, material lot and the last good label |
| 4. What is the difference between a gap sensor and a mark sensor? | Gap is transmissive and sees the liner gap; mark is reflective and sees a black mark |
| 5. Why does media calibration come before RFID tag profiling? | Profiling depends on the printer knowing exactly where each label starts |
| 6. The barcode reads correctly but the EPC is wrong. What do you do? | Stop, segregate the labels and escalate; keep the evidence |
| 7. What is the risk of pressing Print again after an interrupted serialized job? | Duplicate or skipped serials and EPCs |
| 8. Why don't copies per record guarantee unique serials? | Copies can repeat the same data unless serial rules generate new values |
| 9. Which settings can't operators change? | Printer configuration, driver, RFID power, emulation, firmware and templates |
| 10. What makes a good RFID first article? | Independent EPC read matches, layout and barcode correct, all recorded |
| 11. What must be accounted for at a roll change? | Last accepted serial, roll ID, new lot checks and re-profiling if needed |
| 12. How do you handle a suspect label while the cause is unknown? | Keep it segregated and out of accepted stock until reconciled |

### 10.5 Hands-on sign-off

| Demonstration | Work instruction | Pass when the trainee |
|---|---|---|
| Job ticket review | WI-ENC-702, WI-ENC-703 | Finds the right work order, count, printer, stock, template and encoding scheme |
| Load and feed | WI-ENC-503 | Loads media and ribbon with guides set and feeds without faults |
| Media calibration | WI-ENC-504 | Picks the right sensor type and proves one label per FEED |
| BarTender job | WI-ENC-602 | Selects the right template, records and quantity without changing the design |
| First article | WI-ENC-705 | Checks visible print, scans the barcode and reads the EPC independently |
| Fault containment | WI-ENC-901 | Stops, captures the error, quarantines output and hands off accurately |
| Safe recovery | WI-ENC-905 | Identifies the last accepted and next authorized serial and gets release approval |
| Job Manager | WI-ENC-605 | Creates a job, copies its paths into BarTender and marks rolls complete |
| Radius DCU | WI-ENC-607 | Logs on, starts the job in Make Ready, records good and bad quantities with the right codes, prints trace tags, and ends or suspends the task |

Record each trainee's sign-off with the level, date, trainer and result (pass or retrain).

### 10.6 Read-and-sign record

Everyone who works in encoding reads the current revision and signs below before working to it. Repeat this for each new revision, and keep the signed sheet with the training records.

| Name | Shift | Revision | Date | Signature |
|---|---|---|---|---|
| ______________________ | _______ | _______ | ___________ | ______________________ |
| ______________________ | _______ | _______ | ___________ | ______________________ |
| ______________________ | _______ | _______ | ___________ | ______________________ |
| ______________________ | _______ | _______ | ___________ | ______________________ |
| ______________________ | _______ | _______ | ___________ | ______________________ |
| ______________________ | _______ | _______ | ___________ | ______________________ |
| ______________________ | _______ | _______ | ___________ | ______________________ |
| ______________________ | _______ | _______ | ___________ | ______________________ |
| ______________________ | _______ | _______ | ___________ | ______________________ |
| ______________________ | _______ | _______ | ___________ | ______________________ |
| ______________________ | _______ | _______ | ___________ | ______________________ |
| ______________________ | _______ | _______ | ___________ | ______________________ |
| ______________________ | _______ | _______ | ___________ | ______________________ |
| ______________________ | _______ | _______ | ___________ | ______________________ |
| ______________________ | _______ | _______ | ___________ | ______________________ |
