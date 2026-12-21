# 6. Software: Job Manager, Radius, BarTender and NiceLabel

Job Manager creates each job, its data files and its serial numbers, and tracks every roll. Radius, our ERP system, records each job's status, quantities and trace tags. The label design comes from BarTender (or NiceLabel). Operators print from approved templates and never save edits to a production master. Each piece below can fail on its own, which is why every job is checked end to end.

| Piece | Its job | Main risk |
|---|---|---|
| Job Manager | Creates the job folder and data files, assigns serials that are never reused, and tracks rolls | Wrong ticket, customer, UPC or quantity entered on the new job |
| Radius DCU | Records which job is running, its status, good and bad quantities, and material trace tags | Wrong job or status code; quantities not entered; uncorrected Auto Stops |
| BarTender template | Holds layout, text, barcodes, RFID object and data links | Wrong revision or dimensions |
| Data source (Excel, CSV, SQL) | Supplies one record per label | Missing or extra rows, an old file, an unexpected sort or filter |
| Driver and print queue | Turns the job into printer commands | Wrong port, emulation or page size; a duplicate job left in the queue |
| Printer and encoder | Prints the label and writes the tag | Physical print defects; failed or wrong tag writes |

### 6.1 WI-ENC-601: Build and check the job database

| Purpose | Create the data for every label and prove it is complete, unique and correctly structured before printing. |
|---|---|
| Who | Operators. |
| When | Every new job, after the ticket is read and pre-checked (WI-ENC-702, WI-ENC-703). |
| Tools and materials | The approved job ticket; Job Manager; Excel or another viewer for the data files; an RFID reader for the test encode. |
| Safety and cautions | Never edit data files, registry files or serial numbers by hand. If the row count or any serial looks wrong, stop and call your Encoding Lead. |

The ticket tells you which type of database the job needs:

- **UPC to EPC:** converts the customer's UPC to SGTIN EPCs.
- **DoD:** Department of Defense format.
- **Serialized:** sequential or random unique numbers.
1. Create the job in Job Manager (WI-ENC-605). It writes the data files into the job's Data folder and takes the serial range.
2. Open the data files and check the row count against the ticket quantity plus the overrun.
3. Check for duplicate serial numbers.
4. Run a test encode and read it back to confirm the data structure.

Before Job Manager, data files were generated with the UPC2EPC software on the encoding computers ([how-to](https://tinyurl.com/mutfv2uv)).

**Check and record.** The row count equals the ticket quantity plus overrun, there are no duplicate serials, and the test encode reads back in the right structure. Record the data file used (WI-ENC-602).

### 6.2 WI-ENC-602: Print a job from an approved template

| Purpose | Print the job from the approved template with the right data, quantity and serials, without changing the design. |
|---|---|
| Who | Operators, with print-only access. The Encoding Lead or an admin does the one-time Print Station setup. |
| When | After the data is built and the printer is loaded and calibrated (WI-ENC-601, WI-ENC-503 to WI-ENC-505). |
| Tools and materials | The job ticket; the approved template in the job's Print folder; BarTender or Print Station; the calibrated printer; a separate RFID reader and barcode scanner for the first article. |
| Safety and cautions | Never save edits to a production master. Copies are not serials. On an interrupted job, don't clear the print queue until the Encoding Lead has captured what it needs. |

1. Read the job ticket: label size, template revision, printer, RFID encoding and quantity.
2. Open the approved document from the job's Print folder (Job Manager's Copy path button gives the path). If you have to open it in Designer, don't save changes to the production master.
3. Confirm the selected printer, the loaded stock size and the approved driver.
4. Review every prompt. Know which value prints as text, which goes into the barcode, and which becomes the RFID EPC.
5. Confirm the data file, table and records selected. Don't trust whichever record was last open.
6. Confirm the quantity, copies per record and how serials are assigned. On a serialized job, every saleable label needs its own unique serial.
7. Print a small first-article sample and run the first-article checks in WI-ENC-705.
8. After approval, print the rest and track the counter against the physical labels you accept.

**Copies are not serials.** Four records × five copies = 20 labels, but five copies of one record may carry identical data. Never assume uniqueness from a quantity.

#### Save and close discipline

- Don't overwrite production templates or change revisions without approval.
- Record which template revision and data file you used.
- If a job is interrupted, don't clear the print queue until your Encoding Lead has captured what it needs for reconciliation.
- At the end of the job, record the approved total and keep rejected and calibration labels separate.

#### 6.2.1 Print with BarTender Print Station

Print Station is BarTender's print-only screen: operators pick an approved template and print it without being able to change the design. It comes with BarTender Professional and Enterprise Automation.

#### One-time setup (Encoding Lead or admin)

1. Open Print Station and go to Settings > Default Folder.
2. Select the folder that holds the label templates (.btw files), then click Apply > OK.
3. In the BarTender Administration Console, give operators Print-Only access (Security Center > User Permissions).

#### Printing a job

1. Open Print Station and browse or search for the template. For Job Manager jobs, use the copy in the job's Print folder.
2. Fill in the data entry form if one appears, for example serial, lot or expiration date. For a database template, pick the record on the selection screen. Click Preview to check the label.
3. Choose the printer from the Printer Selection list.
4. Enter the print quantity and click Apply.
5. Click Print, watch the print queue, and check the labels against the template.

On an RFID label, confirm RFID Settings shows the EPC format the job calls for (for example SGTIN-96, hex or ASCII) before printing.

| Problem | Check |
|---|---|
| Print errors | Printer connection, template page size and barcode placement, correct printer driver |
| Template missing | The Default Folder setting and your access to the label folder |
| RFID encoding fails | Printer calibrated; template tag type matches the media; RFID field mapped in the design |

**Check and record.** The first article passes WI-ENC-705 before the rest prints, and the counter matches the physical labels accepted. Record the template revision, the data file and the approved total, and keep rejected and calibration labels separate.

### 6.3 WI-ENC-603: Design a new label (authorized designers)

| Purpose | Build a new label template that prints and encodes correctly, under revision control. |
|---|---|
| Who | Authorized designers only. Changes to production templates are controlled changes approved by the Encoding Lead. |
| When | A new label, or a customer-approved design change. |
| Tools and materials | BarTender Designer (Enterprise Automation for Librarian); the label spec and approved proof; isolated test stock; an RFID reader and barcode verifier. |
| Safety and cautions | Never put a barcode over the chip. Test only on isolated stock, and never overwrite a production template. |

How-to links from the old training guide: [BarTender 1](https://tinyurl.com/2n7s7rbu), [BarTender 2](https://tinyurl.com/yckxrdv5), [BarTender 3](https://tinyurl.com/mv7spz5x).

1. In BarTender, choose New Document, pick the printer and stock, and set the page size to the label dimensions.
2. Add text, barcodes (for example UPC-A or EAN-13) and images from the toolbox. Align and size every element.
3. Go to File > Database Connection Setup. Choose the source type (Excel, CSV or SQL) and map each field to its label object.
4. Set the RFID object to the correct tag type and EPC data structure.
5. Lock critical elements (right-click > Lock) so they can't move by accident.
6. Test on isolated stock with two or three records. Include leading zeros and the longest text. Read every sample.
7. Save as a new revision and record the change, the test results and who approved it.

#### Design rules

- High contrast (black on white) and quiet zones around every barcode.
- Product information at the top, barcodes at the bottom, and room left for the inlay. Never put a barcode over the chip.
- Allow for curvature when the label goes on a round product.
- Include every required GS1 Application Identifier, plus optional ones like lot or expiration date when the spec asks.

**Drivers.** Run the latest BarTender service release and the latest printer drivers. When a Printronix printer is driven through the Zebra driver, use ZPL emulation (ZGL on the printer). Leave the driver's own RFID settings alone. Not every Zebra command maps the same way to PGL, so prove RFID encoding on each printer.

#### 6.3.1 Control templates in BarTender Librarian and Administration Console

These BarTender Enterprise Automation tools keep production templates under version control and let leads see every print job. Both run on the BarTender System Database (SQL Server).

#### Librarian (version control)

- Templates are uploaded into Librarian folders (New > Upload File, with a description).
- Only approved versions can be printed. Print Station can print straight from Librarian with Browse Librarian.
- Librarian roles are administrator, designer, reviewer and print operator.

#### To change a template in Librarian

1. Right-click the template and choose Check Out.
2. Change it in Designer and save.
3. Check it back in with a version comment. Each check-in is a new version, and older versions can be compared or restored.
4. Submit it for review. A reviewer approves or rejects it; only an approved version can be printed.

#### Administration Console (leads and IT)

| Task | Where |
|---|---|
| See active print jobs: printer, user, status, time sent | Print Scheduler > Active Jobs |
| Cancel a job | Select it in Active Jobs, then Cancel Print Job |
| Print history for audits and reconciliation | Print History > Logs; filter by user, date, printer or status, then export |
| Set who can print or edit | Security Center > Permissions: Print Only, Modify Templates or Access System Database |
| Turn on job logging | Logging > Enable Logging; choose the database and how long to keep logs |
| Email alerts for printer errors and failed jobs | Alerts & Notifications |

Print history shows what was sent, not which tags passed, so reconcile it against physical reads (WI-ENC-905). If jobs stop processing, check the queue isn't paused and restart the BarTender Print Scheduler service. For database errors, check SQL Server is running and the credentials in the Administration Console, then restart the BarTender System Service. Back up the System Database regularly.

**Check and record.** Two or three test records print, scan and read correctly, including leading zeros and the longest text. The template is saved as a new revision and, in Librarian, checked in with a version comment and approved. Step 7 records the change, the test results and the approver.

### 6.4 WI-ENC-604: Design and print with NiceLabel

| Purpose | Build and print an RFID label in NiceLabel when a job uses it instead of BarTender. |
|---|---|
| Who | Authorized designers. |
| When | Jobs set up in NiceLabel. |
| Tools and materials | NiceLabel with a current license; the job's data source; the fonts the design uses; current print drivers; test stock. |
| Safety and cautions | Follow the BarTender design rules (WI-ENC-603): never put a barcode over the chip, and never overwrite a production label. |

NiceLabel follows the same flow as BarTender.

1. Start a new label and set its dimensions and printer.
2. Add text, barcodes and shapes from the object toolbar.
3. In the RFID tag dialog, choose the tag type and memory layout, and define the EPC data structure.
4. Connect data with the Database Wizard, adding query filters if needed, and link fields to objects.
5. Check Print Preview, then print a small test batch to verify encoding and print quality.

Common NiceLabel problems are an expired license, broken database connections, missing fonts and out-of-date print drivers.

**Check and record.** Print Preview is correct and the test batch verifies encoding and print quality. Record the revision and test results as for BarTender (WI-ENC-603).

### 6.5 WI-ENC-605: Create and track jobs in Job Manager

| Purpose | Create each job's folder, data files and serial range, track every roll, and keep every serial unique. |
|---|---|
| Who | Operators create jobs and record roll status. The Encoding Lead adds data to a job or cancels one. |
| When | Every new job (WI-ENC-704), at each roll status change, and at rewind (WI-ENC-707). |
| Tools and materials | The job ticket; a browser at `http://<host-ip>:5050`; a rewind tablet and Scan Fob for the rewind page. |
| Safety and cautions | One job per ticket. Never edit data files, registry files or serial numbers by hand. If Job Manager asks you to confirm a start serial or flags a conflict, stop and get your Encoding Lead. |

Job Manager (version 3.3, encoding team edition) is our job tracking app. It creates each job's folder, data files and serial range, and tracks every roll. It also makes sure no serial number is ever used twice. One host PC runs it; everyone else opens it in a browser at `http://<host-ip>:5050`. Nobody signs in: the app asks who did each action at the moment it is done.

| Screen | What it's for |
|---|---|
| Jobs | Open jobs, search, status, roll progress, a Priority card you can reorder, and a recent activity feed |
| New job | Creates the job with its folder, data files and serial range |
| Job page | Copy path buttons for BarTender, Add data, and roll tracking |
| Tools | Roll tracker sheet, checklist, encoding database and serial lookup |
| Templates | The Master Templates index; the right template is picked automatically by UPC |
| Settings | Data and backups panel, backup folder, and the rewind page QR sign |
| Rewind page | Tablet page for the rewind operators (below) |

#### Creating a job

1. Open **New job** and type the ticket number. Each ticket gets one job. The form warns as soon as you type a ticket that already has a job, and the server refuses a duplicate even if two people enter it at once. To redo a job, cancel the old one first.
2. Type the customer and choose the job type:
   - **Standard:** UPC plus serial numbers.
   - **Special:** no UPC, and nothing outside the normal process gets serials.
3. Fill in the rest of the form from the job ticket.
4. Create the job. Job Manager makes the job folder in the customer encoding files as `Customer\Label size\MM.DD.YY - <ticket>`. It writes the data files, takes the serial range and copies the BarTender template into the job's `Print` folder.
5. In BarTender, use the job's **Copy path** buttons to paste the template and encoding database paths into the file box.

**Customer data sheets.** Two customers have their own data formats. Typing GO2 or CDO as the customer (any capitalization) switches the job to Special and selects that customer's sheet. A sheet only works for its own customer; choose **None** to skip it.

| Customer | What Job Manager writes | Safeguards |
|---|---|---|
| GO2 | Random EPCs: `E2004` plus 19 random hex digits, all unique, in the job's Data folder (split by Qty per DB file if set) | Values only, never formulas. Every file is re-read and checked before the job is created, so the prefix can't drift the way the old sheet did past row 100,000 |
| CDO | `Serial` and `EPC` columns; the EPC is the serial written as 8 hex digits | One running series for all CDO jobs, starting at 3,768,677,565; each job continues where the last ended. A failed job leaves a marked gap, never a repeat. The series stops at `FFFFFFFF` |

**Adding labels to a job.** If a job needs more labels after it was made, open it and choose **Add data**. This works on standard, CDO and GO2 jobs, but not archived ones.

1. Check the preview. It shows the new serial range, rolls and files before anything is taken.
2. Confirm. The extra labels get new serials that are never reused, though they may not sit next to the original range.
3. New rolls continue the numbering, and new `_ADD<n>` data files are written. Existing files and rolls never change.

A completed job reopens when data is added. The job keeps its ordered quantity and start serial; each addition is recorded separately.

**Tracking rolls.** Pick any roll and mark it **Complete**, **Left in progress** (with a note) or **Reopen**. The app asks who did it.

**Rewind page (tablets).** Rewind operators use a separate page at `http://<host-ip>:5050/rewind`. It isn't in the desktop menu.

1. Scan the QR sign (printed from Settings > Rewind page > Print QR sign) and add the page to the tablet's home screen.
2. Pick a job from the open jobs in encoding. New jobs appear within seconds.
3. Every roll shows as it does on the printed roll sheet.
4. Scan a tag with the fob. Serial Magic types it in, and the page jumps to that roll and shows which label it is. It calls out the FIRST and LAST tag.

The job list's search box also accepts a scan. Rewind lookups are read-only.

**How serial numbers stay unique.** Every serial range is kept in three places: the serial registry (`serial_registry\<UPC>.txt`), the app database, and the serial journal in the backup folder. The next serial always starts past the highest end in any of the three, so one lost or rolled-back record can't cause reuse. If the registry can't be reached, a job gets serials only after someone confirms the start serial. The range is written to the registry once it's back, and any overlap is flagged as a conflict.

Rules for operators:

- Never edit data files, registry files or serial numbers by hand. Use Add data when a job needs more labels.
- If Job Manager asks you to confirm a start serial or flags a conflict, stop and get your Encoding Lead.
- If the header shows a backup warning, tell your Encoding Lead.

**Check and record.** The job folder, data files and serial range exist, and the template is in the job's Print folder. Every roll is marked Complete, or Left in progress with a note. Job Manager records who did each action.

### 6.6 WI-ENC-606: Install, back up and update Job Manager (host PC)

| Purpose | Keep the Job Manager host running, backed up and current without losing any serial history. |
|---|---|
| Who | Encoding Lead, with IT's help. |
| When | First install, each update, and whenever the header shows a backup warning. |
| Tools and materials | The host PC; the Job Manager folder and `config.ini`; a backup folder on the shared drive; `RESTORE.md` for restores. |
| Safety and cautions | Run `new_install.bat` only on a new install. An update must never overwrite `local.db`, `serial_registry`, `config.ini` or `backups`. |

This part is for whoever looks after the host PC. The full guide is the separate Job Manager 3.0 documentation, which covers how it works, where everything is stored and a test checklist.

#### First install

1. Copy the Job Manager folder to the host PC, for example `C:\JobManager`.
2. Edit `config.ini` (created from `config.ini.example` on first start):
   - Set `z_drive_base` to the shared customer folder as a network path: `\\10.44.4.15\Starport Tech Shared Drive\3 Encoding and Printing Files\Customers Encoding Files`.
   - Leave `database` and `serial_registry` blank to keep them next to `app.py` on the host.
3. New install only: double-click `new_install.bat` once. It creates the empty database.
4. Double-click `run.bat`. The first time, it installs Flask, openpyxl and waitress.
5. In Settings, set the **Backup folder** on the shared drive. This also turns on the serial journal.

#### Backups

- Backups run every 6 hours by default, and the interval can be changed. Each zip is a full snapshot, kept as a good backup only if its serial history checks out.
- Every backup (database, registry, previews, config.ini) is checked by opening its copy of the database. **Check the latest backup** repeats that check on demand.
- With no backup folder set, backups go to a `backups` folder next to the app. Set a folder on the share for real protection.
- The **Data and backups** panel, first in Settings, shows where each kind of data lives, whether it can be reached and whether backups cover it. It warns plainly about no backup, an overdue backup, backups only on this PC, or the serial registry being offline. A header warning appears whenever backups need attention.
- To restore, follow `RESTORE.md`.

#### Updating

1. Close the app.
2. Copy the new files over the existing Job Manager folder.
3. Start `run.bat`. The first start brings the database up to date by itself and prints "updated to version N".

Updates leave `local.db`, `serial_registry`, `config.ini` and `backups` alone, because they are not part of the app files. Job Manager never creates a database by itself. Started from a folder with no database, such as a fresh copy unzipped elsewhere, it stops and says so instead of starting a second, empty one. It refuses a database newer than the app the same way.

**Check and record.** The backup folder is on the share, the Data and backups panel shows no warnings, and Check the latest backup passes. After an update, the first start prints "updated to version N".

### 6.7 WI-ENC-607: Record jobs in the Radius DCU

| Purpose | Record in Radius which job is running, its status, good and bad quantities, and material trace tags. |
|---|---|
| Who | Operators. |
| When | Every shift and every job, from logon to End Task or Suspend. |
| Tools and materials | The SFDC (DCU) at your work center; your operator password from IT; the job number; trace tags and a scanner. |
| Safety and cautions | Give every stop a status code, or the DCU logs an Auto Stop that must be corrected. Radius doesn't track serials; Job Manager does. |

Radius (EFI Radius) is our ERP system, replacing M1. On the floor, every job is recorded through its shop floor data collection (SFDC) software, called the DCU (Data Collection Unit). The DCU records which job you're running and your status: setup, running or stopped. It also records good and bad quantities and material trace tags. Radius does not track serial numbers; Job Manager does that (WI-ENC-605).

#### Log on

1. Start the SFDC icon on the desktop, then click **Enter** on the start screen.
2. Click **Logon**. Enter the operator password IT gave you and press Tab.
3. Verify or enter your shift code and click OK.
4. Pick a non-running status code, usually **N01 – Lack of Work/No Job**. That time isn't charged to a job. The DCU screen then opens.

#### Start a job

1. Click **Work List** to see the jobs available at your work center.
2. Select the job and click **Start**. If it isn't listed, click **Search**, choose Job, enter the job number, set Dept. Work Center to All and click OK.
3. The job opens in status **100 – Make Ready**. Use it for all setup and preparation of the job.
4. Check that the process step on screen matches the job.

#### Material trace tags

- Click **Trace** to scan the trace tag of the starting material. **Mat Usage** shows what is left on the running trace, and **Mat Input** queues the next material.
- When an output roll is full or partial, open Trace, click **Output** and confirm the change of output roll. The Trace ID bar code window opens with one trace ID per output. Click **Print**.

#### While running

- Click **Good** to switch the status to 200 Run.
- Click **Bad** for any stop or bad labels, then pick the matching status code. If you don't pick one, the DCU logs an **Auto Stop**. You must correct Auto Stops before you can end, suspend or log off.
- On a pseudo (non-dedicated) work center, click the number area next to a status and enter the quantity, then click OK. Units are sheets, feet or labels, depending on the job. Repeat throughout the job. Dedicated work centers count automatically as material moves.

| Code | Meaning | Use it for |
|---|---|---|
| 100 | Make Ready | All setup and preparation for a job |
| 200 | Run | Producing good labels |
| N01 | Lack of Work / No Job | Logged on with no job running; not charged to a job |
| Bad codes | For example 019 Roll Change, 017 Missed Splice, 022 Misc. Print Defect, 008 Waiting for QA Approval, 013 Substrate Related, N06 Lunch/Break | Any stop or bad labels during a job |

These codes come from the Radius training screens; check the list on your own DCU.

#### Finish or pause the job

- Click **End Task** when the job is finished and won't run again at this work center.
- Click **Suspend** when the job didn't run complete.
- A pseudo work center asks "Have you entered the final quantity?". Enter it if you haven't, then click Yes.
- The DCU then asks for a non-working code, usually N01.

#### Fixing a mistake

1. Click **Modify** to open the job's events.
2. Select the wrong transaction and click **Amend**.
3. Right-click the status or quantity field. Use the filters to find the right code, or type the corrected quantity, then click OK.

**Check and record.** The right job and process step are on screen, quantities are entered on pseudo work centers, each output roll has a trace tag, no Auto Stops are left, and the task is ended or suspended with the final quantity.

### 6.8 WI-ENC-608: Update WIP trace and run rework in Radius

| Purpose | Move finished rolls back into work in progress and record the rework run. |
|---|---|
| Who | Operators, on rework the Encoding Lead has approved (WI-ENC-801). |
| When | Finished rolls go back for rework. |
| Tools and materials | Radius Production > WIP Trace Update; the rolls' trace IDs; the DCU; the job number. |
| Safety and cautions | Only traces still in WIP can be updated; a trace already used at the DCU or picked can't. |

When finished rolls go back for rework, their trace tags must move from Final to Intermediate before the rework run. Only traces still in work in progress (WIP) can be updated. A trace already used at the DCU or picked is no longer available. The inventory date, work center and warehouse, rack, row and bin codes are information only.

**Update the trace tags** in Production > WIP Trace Update:

1. Search by trace ID or job.
2. Click the trace ID, then click **Update**.
3. Change Process Type from Final to Intermediate.
4. Click **Save**. Repeat for every rework tag.

#### Run the rework in the DCU:

1. Log on and open Work List > Search. Tick **Full Job View** and **Re-work**, and enter the job number. The work center changes to All; click OK.
2. Select the job and click **Start**.
3. When asked whether you are re-starting or reworking the job, choose **Re-Work**. This creates a rework step.
4. Before scanning material, confirm the feed stands and outputs are set to 1 and you are in Final Process.
5. Scan the trace tag, or queue it in material trace.
6. Click Good and work through each roll, printing new trace tags as you go.

**Check and record.** Every rework tag shows Process Type Intermediate before the run, and each reworked roll has a new trace tag.
