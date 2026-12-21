# 9. Troubleshooting and safe restart

Contain first, change one thing at a time, and never restart a serialized job until what was actually produced is reconciled. A stopped job may already have used a serial or programmed a chip, even if the label never became good.

### 9.1 WI-ENC-901: Respond to any fault in seven steps

| Purpose | Handle any fault the same way, so no uncertain label or serial slips through. |
|---|---|
| Who | Everyone. The Encoding Lead approves the release. |
| When | Any fault, error message or doubtful label. |
| Tools and materials | A camera for photos; a separate RFID reader; known-good labels, files or printers; the shift handoff (Card C). |
| Safety and cautions | Change one thing at a time. Never restart a serialized job until what was produced is reconciled. |

1. **Pause.** Keep uncertain labels from mixing with good stock.
2. **Record.** Write down the full display message, printer, job, time, label or roll lot and last accepted label. Take photos.
3. **Classify.** Is it media feed, print appearance, RFID, data and serials, driver, network or print queue?
4. **Isolate.** Test one variable at a time against a known-good label, file or printer.
5. **Prove.** Reproduce a good result and compare it with the job standard.
6. **Reconcile.** Account for every label and serial in the affected window.
7. **Release.** Resume only after a new first-article check and your Encoding Lead's approval.

**Check and record.** The fault record from step 2 is complete, every label in the affected window is accounted for, and a new first article has passed before release.

### 9.2 WI-ENC-902: Run first checks by symptom

| Purpose | Find the first thing to check for a symptom, and know when to escalate. |
|---|---|
| Who | Operators. Escalate to the Encoding Lead as the table says. |
| When | After pausing and recording a fault (WI-ENC-901). |
| Tools and materials | Cleaning supplies (WI-ENC-511); known-good labels; the print queue. |
| Safety and cautions | Don't resend a stopped job. RFID power changes are for the Encoding Lead. |

1. Find the symptom in the table and work through the Check first items.
2. Escalate to your Encoding Lead as soon as the right-hand column applies.
3. For a message during RFID calibration, use the calibration messages table.

| Symptom | Check first | Escalate when |
|---|---|---|
| Nothing prints | Printer online; correct printer and queue selected; job actually sent | Queue or driver problem, or it keeps happening |
| Blank labels | Thermal mode; ribbon loaded correctly on thermal-transfer jobs; stock orientation | Good media and ribbon still print blank |
| Several labels per FEED, extra blanks | Sensor over the true gap or mark; correct sensor mode; auto calibrate | Calibration keeps failing (Media Profile needed) |
| Faint, dark or smeared print | Ribbon matches stock and lies flat; visible debris on the head | Heat, speed or pressure needs changing |
| Thin white line down every label | Clean the printhead (WI-ENC-511) and reprint | Line stays: likely a failed printhead dot, so call maintenance |
| Image cut off or shifted | Template size vs driver page size vs loaded stock; offset and shift settings | Printer and software still disagree |
| Barcode scans wrong data | Template, prompts and selected records | Data file or template revision doesn't match |
| RFID VOID or failed write | Inlay lot, media calibration, RFID profile; set failed tags aside | Failures repeat, or any wrong or duplicate EPC |
| Queue says printed, nothing came out | Correct physical printer, offline status, queue history, network | Spooler, port or driver investigation |
| Job stopped mid-run | Don't resend. Keep the queue and count the physical output | Always: the Encoding Lead sets the restart range |

#### Calibration messages

| Message | What to do |
|---|---|
| Tag Not Found | Check media loading, inlay placement and antenna position |
| Weak Tag Signal | Look for nearby metal and try another tag from the lot. Power changes are for the Encoding Lead, with a neighbor-tag check |
| Calibration Failed | Clean the printer and sensors, check for damaged tags, retry with a new roll |

**Check and record.** Note what you checked and the result on the fault record and the shift handoff.

### 9.3 WI-ENC-903: Isolate an RFID problem

| Purpose | Find whether an RFID failure comes from the tag, the printer, the file or the setup, by changing one thing at a time. |
|---|---|
| Who | RFID-qualified operators and Encoding Leads. Factory reloads and firmware are for the Encoding Lead or vendor. |
| When | Repeated RFID failures or VOIDs, or any wrong or missing EPC. |
| Tools and materials | A camera; known-good tags and a known-good file; another validated printer; a separate RFID reader. |
| Safety and cautions | If a neighboring tag was written, stop production. |

1. Gather the details: photos of the label front and back showing the chip, and the tag ID. Add the printer model, firmware and configuration, the exact error text and profile result, and a job capture if you can.
2. Confirm the basics: the media is calibrated, the RFID is calibrated, and an adjustable antenna sits at the center of the loop.
3. Test one thing at a time, using the table below.

| Test | If it passes | If it fails |
|---|---|---|
| Known-good tag on the same printer | The printer's RFID works; suspect the tag or lot | Antenna, encoder, configuration or firmware |
| Known-good file with the current media | Suspect the template, driver or application | Tag, position, calibration or printer |
| Same file and media on another validated printer | The original printer's setup differs | The file or material lot is the problem |
| Independent EPC read after printing | Encoded identity is correct | Wrong target, bad chip or missed tag |
| Scan of neighboring tags | Neighbors were not written | Stop production; RF power or position problem |

If a printer has had too many unknown changes, saving its configuration and reloading the factory configuration can be the fastest fix. If a chip isn't supported, load the latest Point Release firmware after saving the configuration. Both are Encoding Lead or vendor tasks.

**Check and record.** Record the test that isolated the problem and the fix. The details gathered in step 1 go with any vendor support request.

### 9.4 WI-ENC-904: Tell a printer problem from a BarTender problem

| Purpose | Decide whether a bad label comes from the printer or from BarTender, the data or the queue. |
|---|---|
| Who | Operators. Driver and settings changes are for the Encoding Lead. |
| When | Labels print wrong, or nothing prints. |
| Tools and materials | The printer's built-in test print; BarTender print preview; the print queue. |
| Safety and cautions | On serialized or RFID jobs, confirm what was accepted before resending anything. |

1. Print the printer's built-in test. If it fails, the problem is physical; leave BarTender alone.
2. Preview the exact record in BarTender. If the preview is wrong, look at the template, prompts, data and filters.
3. If the preview is right but the label is wrong, compare driver and media settings, emulation (PGL or ZGL), fonts and the active configuration.
4. If nothing prints, compare the queue, port and printer state.
5. On serialized or RFID jobs, confirm what was actually accepted before resending anything.

| Data problem | Likely cause |
|---|---|
| Last job's data on the label | Old record still selected, cached prompt or stale database connection |
| Some records skipped | Filter, sort or blank fields in the data |
| Extra repeated records | Copies × records math, or the job was sent twice |
| Barcode and text disagree | The objects are bound to different fields |
| Serials repeat after a restart | Reprint without reconciliation, or a serial database reset |
| Print offset | Printer settings and margins |
| Database connection error | File path or permissions |
| RFID encoding fails from BarTender | Wrong tag type in the RFID settings |

**Check and record.** The cause matches a row in the data problem table, it is fixed, and it is recorded on the fault record.

### 9.5 WI-ENC-905: Restart a stopped job

| Purpose | Restart a stopped serialized job with no duplicate or skipped serials. |
|---|---|
| Who | Operators prepare the restart; the Encoding Lead sets the restart range and approves it. |
| When | Any job that stopped mid-run. |
| Tools and materials | A separate RFID reader; Card D (serial reconciliation); the BarTender and printer queues; the handoff note. |
| Safety and cautions | Never resend a stopped job. Keep the queue until the Encoding Lead has captured what it needs. |

1. Pause the BarTender and printer queues, and keep the failed job's details.
2. Identify every accepted label and read its serial or EPC with a separate reader.
3. Account for used media, RFID failures, duplicates and anything still queued.
4. The Encoding Lead sets the exact replacements or the next starting serial.
5. Run a small controlled test, record the approval, then resume.

The Encoding Lead confirms all of these before production restarts:

- Suspect labels are identified, secured and counted.
- Any failed or possibly duplicated serial range is recorded.
- The cause is isolated well enough for a controlled retest.
- Calibration and configuration match the approved record.
- A known-good sample passes print, barcode and RFID checks.
- Replacement or remaining serials are authorized and recorded.

A good handoff note reads like this example: "Job 4821 on printer P-04 stopped at 10:14 for RFID write faults. Last verified good EPC ends in serial 007852. Eight labels are quarantined, three of them overstruck. Material lot L-221, configuration C2. No restart authorized pending reconciliation."

**Check and record.** All six confirmations are met, Card D is filled in, the approval is recorded, and the handoff note is written.

### 9.6 WI-ENC-906: Use advanced tools and control changes (Encoding Leads and technicians)

| Purpose | Diagnose deeper printer and data problems, and make any setting, firmware, driver or template change under control. |
|---|---|
| Who | Encoding Leads and technicians. TCF files are released only to technicians. |
| When | A fault the operator tables don't solve, or any planned change. |
| Tools and materials | Printronix: PrintNet Enterprise, Job Capture, Hex Dump, CST Manager. TSC: Diag Tool, Comm Tool, Console File Manager. |
| Safety and cautions | Captures hold customer data, so store them securely. Never change a live serialized job, and never let a CST change an EPC or serial without an approved design. |

#### Printronix

- **PrintNet Enterprise (PNE)** finds printers and captures Media and RFID profiles. It also backs up configurations, shows error logs and collects AutoID data.
- **AutoID data capture setup:** on the printer, set RFID/Control/AutoID Mgr. Rpt to Enable. Set System/Printer Mgmt./PNE Port Choice to Ethernet and note the IP. In PNE, open Applications > AutoID Data Manager and add the printer. Select a .dm Data Capture file, then start and view the capture with Auto Scroll on. Telemetry doesn't prove physical acceptance; keep independent reads.
- **Job Capture:** Tools > Diagnostics > Job Capture. Enable it, send one test job, disable it, and retrieve the Job_XX.cap file. Captures contain customer data, so store them securely.
- **Hex Dump** shows incoming bytes for command-level problems. Use it only with training, and turn it off afterwards.
- **PAA and CST:** the Printronix Application Adapter can add, change or delete parts of the incoming data stream. A Character Substitution Table is its program, built in CST Manager (part of PNE) for one printer language. Treat a CST as controlled software, and never let one change an EPC or serial without an approved design.
- **Emulations:** PGL (Printronix), ZGL (Zebra), STGL (Sato) and MGL (Monarch) support RFID commands; DGL and TGL support is limited.

#### TSC

- **Diag Tool** is for quick troubleshooting. **Comm Tool** sends TSPL commands and debugs print jobs.
- **Dump mode** captures the print file to show the emulation and code the printer received. Send a job first, then save the capture. It saves with no extension, so name it .txt. You can print it or save it to SD, USB or a file; the default capture window is 5 seconds.
- **File Manager** (Console > Tools > File Manager): select the printer and press Get to list its files. Store fonts in flash, not DRAM, which is erased at power-off. Keep the connection stable while sending files. Load only the font sizes you need: one size is about 19.5 KB, all sizes about 1 MB.
- **Bootloader** recovers firmware. In Comm Tool, select the printer over USB and press Get USB ID. Power on holding FEED and wait for the green blinks. Release, then hold FEED again until the printer shows "USB Printing Support", then force-load the firmware. Holding too long starts a calibration instead.
- **TSPL** commands run in capitals. A job starts with setup: size, gap, direction, reference, offset and post-print action. Then CLS clears memory, the barcode and text commands follow, and PRINT ends the job. DOWNLOAD F "name" … EOP stores a program on the printer.
- **TCF** files change factory-level settings and are released only to technicians.

#### Changing any setting, firmware, driver or template

1. Save or export the printer's configuration, firmware version, IP and emulation first.
2. Write down the problem and what a pass looks like, including barcode and RFID checks.
3. Make sure the change is authorized and done off a live serialized job.
4. Change one thing only.
5. Test the printer's built-in print, a known-good file, real job data, barcode and RFID reads, and serial reconciliation.
6. Record the new version, test evidence, owner, date and approval. Pilot on one printer before rolling out to the rest.

For driver updates, use Upgrade in the Seagull Driver Wizard (WI-ENC-508), never Windows Add a Device, and restart the computer afterwards.

**Check and record.** Fill in the technical change record: before and after settings, the one variable changed, test results, approver and rollback.

### 9.7 WI-ENC-907: Fix common Printronix T6304e problems

| Purpose | Fix the usual T6000e-family problems at the printer. |
|---|---|
| Who | Operators for rows marked Operator; an Encoding Lead or technician for rows marked Lead. |
| When | A T6000e-family printer misbehaves. |
| Tools and materials | Cleaning supplies (WI-ENC-511); a known-good roll; the front panel. |
| Safety and cautions | Switch off before reaching inside, and never use alcohol on the lower sensor. Clean the printhead and media path before any mechanical adjustment. |

Use this table on the T6000e family. Rows marked Lead change settings or mechanics, so an Encoding Lead or technician does them. Clean the printhead and media path before any mechanical adjustment.

1. Find the symptom in the table.
2. If the Who column says Operator, apply the fix. If it says Lead, call your Encoding Lead.
3. Confirm the fix with a test page (Tools > Print Tests).

| Symptom | Likely cause | Fix | Who |
|---|---|---|---|
| Won't power on | Rear switch off, loose cord, dead outlet | Switch on, reseat both ends of the cord, try another outlet | Operator |
| Display blank or frozen | Firmware lock or corrupted configuration | Power cycle; hold PAUSE for 10+ seconds. If it stays frozen, the Encoding Lead contacts PTX Support | Lead |
| Paper Out or Gap Not Detected | Sensor not under the gap, wrong sensing mode, dirty sensor | Move the sensor's ▽ mark under the gap, notch or black mark. Set Sensors > Control > Gap/Mark Sensor and run Auto Calibrate. Brush or vacuum the sensors; never use alcohol on the lower sensor | Operator |
| RFID Error: Check Media | RFID off, antenna misplaced, not calibrated, bad tag roll, metal or static nearby | Check RFID > Control > RFID Active = Enable. Slide the antenna to the chip or loop and run RFID > Tag Calibration > RFID Calibrate. Try a known-good roll; remove metal and discharge static | Operator; RFID settings Lead |
| Encoding fails under Zebra emulation | ZPL/ZGL encoding commands not accepted | Check the commands in the print stream against the ZGL Programmer's Manual | Lead |
| Labels skip, overlap or drift | Not calibrated, wrong label length or handling mode, liner buckling | Run Auto Calibrate. Media > Image > Label Length must match the stock, and Media > Handling must suit the job (Tear-Off, Continuous, Peel or Cut) | Operator; settings Lead |
| Light print on one side | Uneven head pressure | Balance the printhead pressure knobs | Lead |
| Smudged or faded print | Too fast or too light | Lower print speed and raise intensity | Lead |
| Ribbon wrinkles or scuffing | Ribbon tension, head alignment, thick labels | Adjust the ribbon tension screw, Z-axis screw or burn line. For scuffing, lower tension or change ribbon | Lead |
| Labels won't peel | Previous label still in the peel area, slack liner, wrong mode | Clear the peel area, check the rewind spindle is tight and turning, follow the threading label, set Media Handling = Peel-Off | Operator |
| Fault screen at boot | Old fault not cleared, jam or open cover, firmware or setup issue | Press PAUSE to clear and check for debris or misfed media. Then check Tools > Diagnostics > Print Error Log, or re-run the Wizard from the Home screen | Operator; wizard Lead |
| Repeated overstrikes or retries | Retry setting too high, poor inlay position | Set RFID > Control > Label Retry no higher than 10 and Overstrike Style = Fine Grid. Change tag orientation or antenna position | Lead |

| Test | Menu | Shows |
|---|---|---|
| Print test page | Tools > Print Tests | Printhead and motor work |
| Media profile print | Sensors > Diagnostics | Gap or mark sensor readings as a graph |
| Hex dump | Tools > Diagnostics > Hex Dump Mode; turn it off afterwards | Raw data from the host, for driver problems |
| Factory reset | Configs > Control > Load Config > Factory | All settings back to default; save the configuration first |

**Check and record.** The test page prints correctly, and the configuration is saved after every successful calibration.

### 9.8 WI-ENC-908: Clear a Printronix front-panel message

| Purpose | Clear a front-panel fault the right way, and know when to call for help. |
|---|---|
| Who | Operators. Service messages, firmware and settings go to the Encoding Lead. |
| When | The status LED flashes and the screen names a fault. |
| Tools and materials | The front panel and the message table below. |
| Safety and cautions | Let a hot printhead cool 5 minutes before pressing PAUSE. |

1. Read the message on the screen.
2. Find it in the table, fix the cause, then press PAUSE to clear it.
3. If the message ends in \*, it needs service: power off for 15 seconds and retry once. If it returns, call the Encoding Lead.
4. If the message starts with "Fatal Error", power cycle and rerun the job. If it repeats, the Encoding Lead loads the latest firmware and turns on Tools > Diagnostics > Auto Dump for support.

| Message | Cause | Fix |
|---|---|---|
| GAP NOT DETECTED | Wrong sensor type, sensor misplaced, or thresholds off | Check Gap/Mark Sensor matches the media, position and clean the sensor, run Auto Calibrate, then Media Profile or Manual Calibrate |
| PAPER OUT / Load Paper | Media out, broken or misrouted, or the sensor not seeing it | Reload media and press PAUSE; check the lower sensor sits under the media; run Auto Calibrate |
| PRINT HEAD UP | Pivoting deck not latched | Close and latch the deck |
| PRINT HEAD HOT | Printhead overheated | Let it cool 5 minutes and press PAUSE; lower print intensity if possible |
| Half Speed Mode | Printhead or power supply getting hot | Keep printing; full speed returns when it cools. Lower intensity or speed if it keeps happening |
| PWR SUPPLY HOT or PRINTER HOT | Blocked vents or a warm room | Clear the vents and move to a cooler spot; power off for 15 seconds |
| PRINT HEAD COLD | Cold room or a loose printhead cable | Move somewhere warmer; the Encoding Lead reseats the cable |
| RIBBON OUT | Ribbon empty or broken | Replace or rethread the ribbon |
| Ribbon Low | Supply spool getting low | Have a new ribbon ready; if the spool is still full, the warning is false |
| DIRECT THERMAL Remove Ribbon | Print Mode changed to Direct | Remove the ribbon, or set Print Mode back to Transfer if ribbon is needed |
| CANNOT CALIBRATE | Peel-Off handling selected | Choose another Media Handling mode first |
| CALIBRATION FAIL | Manual Calibrate values rejected | Run Manual Calibrate again |
| Invalid Data (while ONLINE) | Data arrived in the wrong emulation | Check the Active IGP Emulation matches what BarTender sends (PGL or ZGL) |
| LABEL MISSING or Remove Label | Peel-Off: label taken early, or wrong handling mode | Wait for Remove Label before taking a label; set the right Media Handling mode |
| CUTTER FAULT | Cutter open or jammed | Close the cutter, clear the jam, wait for its breaker to reset, press PAUSE |
| Replace printhead for optimal print quality | Printhead at end of its warranty life | Tell the Encoding Lead to plan a replacement |
| PRINTER UNDER REMOTE CONTROL | PNE is controlling the printer | Press any key |
| RFID MAX RETRY | Label Retry count used up in Overstrike mode | Set the failed labels aside and run the checks in WI-ENC-903 |
| RFID TAG FAILED | Tag couldn't be read with Error Handling = Stop | Press PAUSE; check label alignment (Auto Calibrate) and tag position; try another tag |
| Tag R/W Err x | Encoder couldn't write or read the tag | Check the media and tag position; recalibrate RFID |
| RFID Comm Err or Tag Comm Err x | Printer lost contact with the RFID encoder | Press PAUSE; if it repeats, the Encoding Lead checks RFID Active and runs Diagnostics > Read Tag |
| RFID TAG ERR: Read-Only Tag | Write attempted on a locked tag | Set the label aside; check the media and the job |
| RFID FW ERR: Version Mismatch | Encoder firmware doesn't match the printer software | The Encoding Lead reloads the printer firmware |

#### Other T6000e problems

| Problem | Fix |
|---|---|
| Several labels feed per FEED | Check loading and Label Length, run Auto Calibrate and move the sensor; then Media Profile or Manual Calibrate |
| Label wrapped around the platen | Open the deck, unwrap it slowly and clean the adhesive off the platen with an alcohol wipe. Tear labels off cleanly at the tear bar to prevent it |
| Ribbon doesn't advance | Check ribbon loading, that ribbon and media match, Print Mode = Transfer and printhead pressure; clean the printhead |
| Ribbon melts through | Lower print intensity; check Print Mode = Transfer |
| Every other label skipped, or an occasional blank label | Leave about 8 dot rows blank at the top of the label design; check Media > Image > Clip Page |
| Image cut off and the next label starts on the same label | Run Auto Calibrate; the Encoding Lead lowers Gap/Mark Thresh 2–3 steps or turns off Clip Page |
| Serialized labels lost, or the image starts in the gap | The Encoding Lead sets Sensors > Calibrate > Gap Windowing to Enable and Gap Length to the real gap |
| Pivoting deck hard to close on heavy tag stock | Turn printhead pressure to MIN, close the deck, then reset the pressure |

**Check and record.** The printer is back ONLINE and the job continues. Record any message that keeps coming back on the shift handoff.
