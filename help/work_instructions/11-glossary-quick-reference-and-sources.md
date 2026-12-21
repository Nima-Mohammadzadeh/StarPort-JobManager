# 11. Glossary, quick reference and sources

The terms below come up daily. The four workstation cards are meant to be printed and posted at each encoding station.

### 11.1 Glossary

| Term | Meaning |
|---|---|
| 123RFID Mobile | Zebra app on the MC3300R for rapid reads, inventory lists and locating tags |
| Add data | Job Manager action that adds labels to an existing job, with new serials that are never reused |
| Auto calibration | Printer routine that finds label length and sensor thresholds |
| Auto Stop | DCU entry logged when a stop has no status code; must be corrected before ending, suspending or logging off |
| BarTender | Label design and printing software (Seagull Scientific) |
| BarTender Librarian | BarTender's version-controlled template store with check-out, check-in and approval |
| CCM | Printronix utility that loads a configuration package from SD card or USB |
| Chip table | List of RFID chips a printer's firmware supports |
| CST / PAA | Character Substitution Table, the program run by the Printronix Application Adapter to change incoming data |
| Data sheet | A customer-specific data format built by Job Manager: GO2 random EPCs or CDO running serials |
| DataWedge | Zebra utility on the MC3300R that sends tag and barcode reads to other apps as keystrokes |
| DCU | Data Collection Unit: the Radius shop floor software where operators record jobs |
| Direct thermal / thermal transfer | Printing with heat-sensitive stock (no ribbon) or with a ribbon |
| DoD | Department of Defense tag format |
| Driver Wizard | Seagull's DriverWizard.exe, the only tool we use to install, upgrade or remove printer drivers |
| Emulation | The printer language the printer interprets: PGL, ZGL (ZPL) or TSPL on TSC |
| EPC | Electronic Product Code: the unique ID we encode on the tag |
| First article | The first sample labels, fully checked before production |
| FMR | Full Manufacturer Release firmware, about twice a year |
| GTIN / UPC | Product number; a 12-digit UPC is a GTIN-12 |
| Inlay | The chip and antenna inside the label |
| Job Manager | Our job tracking app: creates jobs, data files and serial ranges, and tracks rolls |
| LineLogixPC | GlueLogix software that reads every tag on a roll and logs pass or fail with RSSI |
| Media Profiler | Graph of the light the sensor sees as stock moves |
| NPSH | Printronix internal command shell for network settings |
| Overrun | Extra labels added to the order: 2% retail, 7% insertion |
| PNE | PrintNet Enterprise, Printronix's management and diagnostic software |
| Point Release | Latest RFID firmware from the vendor, newer than FMR |
| Print Station | BarTender's print-only screen for operators |
| Proof | Approval document with a sample label, scan results and specs |
| Radius | Our ERP system (EFI Radius), which replaced M1 |
| Rewind | Rewinding and verifying finished rolls, replacing failed labels |
| Rewind page | Job Manager's tablet page for rewind operators; scan a tag to find its roll and label |
| RSSI | Received signal strength of a tag read, in dBm; closer to 0 is stronger |
| Serial journal | Copy of every serial range, kept in Job Manager's backup folder |
| Serial Magic | App that types a fob-scanned tag into the rewind page |
| Serial registry | Job Manager's per-UPC record of every serial range issued |
| SFDC | Shop floor data collection, the part of Radius the DCU belongs to |
| SGTIN-96 | GS1 serialized product ID in 96 bits |
| Special job | Job Manager job with no UPC, such as GO2 and CDO jobs |
| SSCC-96 | GS1 shipping container ID in 96 bits |
| Status code | Radius code for what a work center is doing: 100 Make Ready, 200 Run, N01 no job, Bad codes for stops |
| Tag clutter | Duplicate or non-standard tag IDs that confuse readers; also "tag pollution" |
| Tag profiling | RFID calibration: finds chip position and sets read/write power |
| TID | Factory-written chip ID; read only |
| TOF | Top of form: where the printer thinks a label starts |
| TPH | Thermal printhead |
| Trace tag | Radius bar code label that identifies a material or output roll |
| UHF | 860–960 MHz, the RFID band we use |
| UPC2EPC | Earlier software for building EPC data files from UPCs |
| VOID / overstrike | Mark the printer prints on a label whose tag failed; always a reject |
| WIP trace | A trace tag still in work in progress; can be moved from Final to Intermediate for rework |
| Work center | A machine or station in Radius. Dedicated ones count automatically; pseudo ones need quantities entered by hand |
| Work instruction (WI) | Step-by-step instructions for one task, numbered WI-ENC-### to match its section in this document |

### 11.2 Card A: job start

Short form of WI-ENC-701 to WI-ENC-706.

1. Identify the physical printer, its active configuration and any fault message.
2. Check the job, customer, approved template revision, stock and ribbon lot.
3. Inspect the media path and guides, the gap or mark sensor, and one-label FEED.
4. Calibrate the media after any stock change; run the RFID profile when required.
5. In BarTender, confirm the document, printer, records, serial source and quantity.
6. Print a small sample: check the text, scan the barcode and read the EPC with a separate reader.
7. Get first-article approval, then start counted production with the roll and serial log.

### 11.3 Card B: hard stops

Short form of the stop rules in WI-ENC-706 and WI-ENC-901.

Stop and set the labels aside for any of these:

- A duplicate or wrong EPC
- An unreadable barcode
- An unknown job or template
- Repeated RFID VOIDs
- A print count you can't explain
- A damaged machine
- Any doubt about which serials were accepted

Restart only after a new first article passes and your Encoding Lead approves.

### 11.4 Card C: shift handoff

Used in WI-ENC-701 (start of shift) and WI-ENC-708 (jobs that carry over).

Write down:

- Date, shift and operator
- Job and printer
- Template revision and configuration
- Media, ribbon and inlay lots
- Last accepted serial or EPC
- Accepted, rejected, calibration and unknown counts
- Open alarms, plus quarantined roll IDs and where they are
- The next authorized action and who approved it

### 11.5 Card D: serial reconciliation

Used in WI-ENC-905 (restart) and WI-ENC-801 (quality problems).

| Bucket | Count | Serial or EPC range |
|---|---|---|
| Authorized for the job |  |  |
| Accepted and physically verified |  |  |
| Rejected or voided |  |  |
| Used for calibration or tests |  |  |
| Printed or encoded, status unknown |  |  |
| Approved replacements |  |  |
| Not yet produced |  |  |

The authorized restart range is set by the Encoding Lead once every bucket is filled in.

### 11.6 Where things live

| What | Where |
|---|---|
| Job schedule | The Radius schedule (built into Radius); the DCU Work List shows each work center's jobs |
| Proof template | Z:\\3 Encoding and Printing Files\\Checklists & Spreadsheets\\Proof V3.docx |
| Employee handbook | Z:\\11 Starport Company Information\\Employee Handbook v2.3.pdf |
| UPC2EPC software | Encoding workstations |
| Rush jobs | The whiteboard |
| Job Manager | http://<host-ip>:5050 in any browser |
| Rewind page | http://<host-ip>:5050/rewind on the rewind tablets |
| Customer job folders | Z:\\3 Encoding and Printing Files\\Customers Encoding Files\\Customer\\Label size\\MM.DD.YY - ticket |
| Rework trace updates | Radius: Production > WIP Trace Update |
| Printer driver packages (Seagull) | Z:\\3 Encoding and Printing Files\\RFID Printer - Reader Files\\Printronix\\Seagull Driver |

Outside resources: [GS1 EPC/RFID standards](https://www.gs1.org/standards/epc-rfid), [GS1 check digit calculator](https://www.gs1.org/services/check-digit-calculator), [RAIN RFID Alliance](https://rainrfid.org/), [Printronix Auto ID support](https://printronixautoid.com/support/), [TSC support](https://www.tscprinters.com/EN/support), [Zebra support](https://www.zebra.com/us/en/support-downloads.html), [BarTender](https://www.seagullscientific.com/), [NiceLabel](https://www.nicelabel.com/).

### 11.7 Source documents

These work instructions consolidate:

- Detailed Starport Encoding Team Training Guide, including the updated version with the new contact list
- Condensed Starport Encoding Team Training Plan (2 weeks)
- RFID Technology Overview
- Encoding Schemes Overview
- RFID Printer Selection
- PTX Training Doc V1.3
- PTX Notes Day 1 (title page only)
- PTX Notes Day 2
- PTX Notes Day 2, RFID Class
- TSC Notes for MH241 Printer
- TSC Notes Level 2
- Master Printronix BarTender RFID Training Manual v2
- Job Manager 3.3 README (encoding team edition)
- Radius SFDC – DCU Operations, operator instructions (12 pages)
- Inline Rework – Updating WIP Trace (3 pages)
- Encoding SOPs package: SOP Base Encoding; BarTender Print Station, Librarian and Administration Console SOPs; Installing Printers SOP; Loading Media On the Printer; Printronix Auto ID PrintNet Enterprise (PNE) Software SOP; Printronix Trouble Shooting Guide; SOPs for the Zebra MC3300R, 123RFID Mobile and TagMatiks AT Lite
- Seagull Printronix Auto ID driver packages 2024.2 and 2025.1, with their installation instructions
- GlueLogix LineLogixPC read-test logs, May–June 2025 (Larry V3 job and All-Tag RMA 25-49)
- Printronix T6000e Administrator's Manual (p180122k) and T4000 Administrator's Manual (p180105i)
- Printronix RFID Labeling Reference Manual (T800, T4000, T6000e)
- PrintNet Ethernet User's Manual (257367h, May 2024) and PGL Programmer's Reference Manual (June 2024)
- TSC MH241, TX210 and Alpha-30L/40L user manuals, and the MH241, TX210 and Alpha-40L service manuals

Corrected from the sources:

- The SGTIN-96 worked example now carries the right serial.
- NPSH is the Printronix command shell, not "Network Printer Server HTML".
- SSCC-96 now shows its 24 unallocated bits.

### 11.8 Revision log

| Revision | Date | Change |
|---|---|---|
| 1.0 | Nov 11, 2026 | First master SOP, consolidated from the 12 source documents |
| 1.1 | Nov 11, 2026 | Added Job Manager (6.5, 6.6) and its workflow steps; updated contacts from the revised training guide; renamed Encoding Manager to Encoding Lead |
| 1.2 | Nov 11, 2026 | Replaced M1 with Radius: new 6.7 (DCU) and 6.8 (rework), and Radius steps throughout the workflow |
| 1.3 | Nov 11, 2026 | Added the encoding SOPs package: drivers (5.8), MC3300R and 123RFID (5.9), PNE (5.10), BarTender Print Station and Librarian (6.2.1, 6.3.1), GlueLogix roll verification (8.3) and Printronix quick fixes (9.7) |
| 1.4 | Nov 11, 2026 | Proofs go to Customer Service; serials tracked in Job Manager, not Radius; Radius schedule replaces the M1 schedule files; driver package path; workstation list; GlueLogix described as a verification machine |
| 1.5 | Nov 11, 2026 | Added from the manufacturer manuals: printer safety, corrected printer specs and antennas, TX210 and Alpha models, T6000e calibration and RFID settings, RFID job report, TSC LEDs and power-on utilities, cleaning schedule (5.11) and front-panel messages (9.8). Corrected: no alcohol on the lower media sensor |
| 2.0 | Nov 17, 2026 | Rewritten as work instructions: new title and document number (WI-ENC); every task numbered WI-ENC-### with a header (purpose, who, when, tools and materials, safety and cautions), numbered steps and a check-and-record step; work instruction index in section 1; cross-references and the hands-on sign-off now point to WI numbers |
| 2.1 | Nov 17, 2026 | Stacie replaces Billi Short as Customer Service Manager; closeout reports now go to Stacie (WI-ENC-708 and the records table) |
| 2.2 | Nov 17, 2026 | Rollout edits: in-run QC sampling (every 15 minutes or 100 labels, and 10 per 1,000) replaced by a cross-check of every roll on the Job Manager rewind page; approval block and effective date added (Encoding Leads and Quality Manager); read-and-sign record (10.6); cards point to their WIs; T6000e menu paths corrected (Auto Calibrate, RFID Calibrate, hex dump, factory configuration, error log) |
