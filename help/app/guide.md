# Using Job Manager

Job Manager tracks every encoding job from ticket to shipment. It makes each job's folder, data files and serial range, and tracks every roll. One host PC runs it; everyone else opens it in a browser. The full work instruction is WI-ENC-605.

**Nobody signs in.** When the app needs to know who did something (starting or completing a roll, adding a note, creating a job), it asks for your name. **Settings > This PC** sets the name filled in on this PC.

| Screen | What it's for |
|---|---|
| Jobs | Open jobs, search, status, roll progress, the Priority list and recent activity |
| Roll tracking | Start and complete each roll of a job |
| Archive | Finished and old jobs |
| Templates | The BarTender Master Templates |
| Tools | Roll sheets, encoding databases and serial lookups outside a job |
| Help | This guide, the work instructions and fixes |
| Settings | Backups, printers, names, tablets and handhelds, stock list |

### Your shift in Job Manager {#shift}

The app side of the daily flow (WI-ENC-701 to WI-ENC-708).

**Start of shift**

1. Open **Jobs** and look at the **Priority** tab: that is what runs next.
2. Open your job and read **Notes from the ticket** and any **Important** notes before you set up.
3. Read the handoff from the last shift: rolls marked **Left in progress** carry a note saying where they stopped.

**During the job**

1. Press **▶ Start** on each roll as it goes on the printer, with the right printer picked.
2. Press **✓ Complete** only when the roll is done and checked on the rewind page.
3. Add a note for anything the next person should know. Tick important for anything they must see.
4. Anything odd with serials, EPCs or counts: stop and see [When to stop and call your Encoding Lead](#help/guide/stop).

**End of shift**

1. Every roll is either **Complete** or **Left in progress** with a note. No roll should sit in progress without one.
2. When every roll is done, press **Mark complete** on the job.
3. Fill in Card C (section 11.4) for anything carrying over.

### When to stop and call your Encoding Lead {#stop}

Stop, set the labels aside and call your Encoding Lead when Job Manager:

- asks you to confirm or type a **start serial**,
- shows **Serial registry offline** or a **serial conflict**,
- shows a tag from a **different job** on the rewind or floor page,
- created a job with a warning about the **encoding database** or serials,
- has a **UPC or quantity** that doesn't match the ticket,
- needs **Add data**, **Reopen**, **Reset**, **Cancel** or **Delete** on a serialized job.

Also stop for anything on Card B (section 11.3). Never edit data files, registry files or serial numbers by hand, and never reprint a serialized roll until it's reconciled (WI-ENC-905).

### Statuses and roll states {#statuses}

**Job status**

| Status | Means |
|---|---|
| Pending | Created, not started yet |
| In Progress | Running in encoding |
| On Hold | Paused on purpose; read the notes for why |
| Complete | Every roll done; moves to Archive after a set time |
| Cancelled | Stopped for good; its serials are never reused |

**Roll state**

| Mark | State | Means |
|---|---|---|
| ○ | Not started | Waiting for a printer |
| ▶ | In progress | On a printer now, or left in progress with a note |
| ✓ | Done | Encoded and checked |

**Job types**

| Type | Means |
|---|---|
| Standard | Has a UPC; serials come from the registry and are never reused |
| Special | No UPC and no serials, or a customer data sheet (GO2, CDO) that numbers its own tags |

### Find a job {#jobs}

The **Jobs** screen lists every open job.

- **Search:** type a ticket number, customer, UPC, PO or item code in the search box.
- **Status:** pick a status to see only those jobs. This PC remembers it; **Show all jobs** clears it. **Group by** sorts them into groups by status, customer or due date.
- **Open a job:** click its row. Its details open on the right. Use **J** and **K**, or the arrows on a selected row, to step through jobs. **Esc** closes it.
- **Priority:** the Priority tab on the right is the shared list of what runs next. Add a job from its details (**⋯ > Add to priority**).
- **Activity:** the Activity tab shows what changed recently. **Main** hides routine roll steps; **All** shows everything.

### Create a job {#new-job}

1. Press **New job** at the top right.
2. Type the **Job ticket #**. If the ticket already has a job, the form says so right away. One job per ticket.
3. Fill in the ticket and product details: due date, PO, customer, item, **Item code**, label size, inlay, material and ribbon. A known item code fills in its label size and inlay.
4. Choose the encoding type:
   - **Standard: UPC + serials.** Type the UPC. Leave serials on **Automatic: next free** unless your Encoding Lead gives you a start serial.
   - **Special: no UPC.** For jobs outside the normal process. No serials and no encoding database. GO2 and CDO jobs pick their **Customer data sheet** here.
5. Enter the **Quantity**, **Overage %** and **Labels per roll**. **Qty per DB file** splits the data into several files; leave it blank for one file.
6. Pick the **BarTender template** from the suggestions, and attach any customer files.
7. Pick **Your name** and press **Create job**.

Job Manager makes the folder `Customer\Label size\MM.DD.YY - ticket`, writes the data files and checklist, takes the serial range and copies the template into the job's `Print` folder. Any step that didn't finish shows as a warning at the top of the job (see [Job created with warnings](#help/jm/job-warnings)).

### Add many jobs at once {#batch-add}

1. Press **Batch add** at the top right.
2. Copy rows from Excel and paste them into any cell. Columns fill left to right in the order shown, and a header row is skipped.
3. Rows without a UPC become special jobs. A stock item code fills in its label size and inlay.
4. Read the note under each row and fix anything marked.
5. Pick **Your name** and press **Create jobs**. Rows that weren't created stay in the grid to fix and retry. **Remove created rows** clears the ones that worked.

### Job details {#job-details}

Click a job to open its details.

- **The big button** follows the job: **Start job** before any roll starts, **Roll tracking** while rolls are left, **Mark complete** once every roll is done, **View completed job** after, and **Resume job** or **Reopen job** for jobs on hold or cancelled.
- Marking a job complete while rolls are not done asks first. OK marks those rolls done with the job; Cancel leaves the job as it is.
- **Roll tracking** opens the job's rolls. **Open folder** opens the job folder (see [Open folder doesn't work](#help/jm/open-folder)). **Edit** changes the ticket details; the folder keeps its name and the UPC and quantities can't change.
- **⋯ (more)** holds **Put on hold**, **Print roll sheet**, **Add data**, **Add to priority**, **Archive**, **Set status** (changes nothing until you press **Apply**) and **Delete job record**.
- **Notes:** add a note for the whole job or one roll. Tick important to pin it on Roll tracking.
- **Job info:** UPC, quantities, data files, material, ribbon, item code and template.
- **Files:** click the path to copy it for BarTender. **Add files** saves files into Proof, Print or Data; existing files are never overwritten. **Add template** copies a template into the job, and **Rewrite checklist** makes the checklist and QC sheet again.

### Track rolls {#rolls}

Open **Roll tracking**, or **Roll tracking** in a job's details, and pick the job.

1. Pick the **printer** on the roll, and your **name** if the name list is on.
2. Press **▶ Start** when the roll goes on the printer.
3. Press **✓ Complete** when it's done and checked. The row turns green.
4. Watch the **database** card above the rolls. It names the file to print from, and each database shows **In use**, **Next**, **Later** or **Done** with the records left.
   - **Clear to print:** carry on.
   - **Change soon:** get the next file ready. A line in the roll list shows where to switch.
   - **Action needed:** confirm the database you loaded.
   - **Stop:** don't print. A file is missing or doesn't match, so tell your lead.
5. **Check files** compares every data file with the plan. **Report a problem** saves a torn, partial or mismatched roll in the history without changing serials. A reported mismatch stays on **Stop** until **Check files** passes.
6. Click a roll number to see its serials and first and last EPC, with copy buttons, plus its notes.
7. At the end of a shift, open an unfinished roll and choose **Left in progress…** with a note for the next shift (Card C).

**Reopen** sends a finished roll back to in progress, and **Reset** puts a started roll back to not started. Ask your Encoding Lead before using either on a serialized job. The roll sheet (**⋯ > Print roll sheet**) is the same layout on paper.

### Add labels to a job {#add-data}

When a job needs more labels than it was made with (Encoding Lead):

1. Open the job and choose **⋯ > Add data**.
2. Type exactly how many more labels to encode, and a reason.
3. Check the preview. It shows the new serial range, rolls and files before anything is taken.
4. Press **Add data**. New rolls continue the numbering and new `_ADD` data files are written. Existing files and rolls never change.

The new serials are never reused, but they may not sit next to the original range. A completed job reopens. Archived jobs can't take more data until they're moved back to jobs.

### Archive {#archive}

Completed and cancelled jobs move to **Archive** by themselves after a set time (**Settings > Shared settings**), or press **⋯ > Archive** on a job. A completed job with rolls still open is never archived by itself.

- Filter by customer, status and when it was archived, or search.
- Open a job to see everything it had. **Move back to jobs** brings it back to the Jobs screen.
- Tick several jobs to move them all back with one button. **Export CSV** downloads every job that matches the search and filters, for Excel.

### Templates {#templates}

The **Templates** screen is the Master Templates folder for BarTender.

- Search by customer, UPC or name. Switch between **List** and **Previews**, and sort by name, date or most used.
- **Add template** uploads a new .btw file. **Rescan folder** picks up files added or removed on the share.
- Open a template to **Rename**, **Move to folder**, **Duplicate**, **Replace file** (the old file is kept under previous versions) or **Remove from library** (it moves to a `_Removed` folder).
- New jobs pick the right template by UPC. New or changed templates follow WI-ENC-603.

### Tools {#tools}

Helpers that never create a job.

- **Print roll sheet:** print a roll tracker (QC sheet) or an encoding checklist from details you type in. For a real job, use its own **Print roll sheet**.
- **Encoding database:** download Serial / UPC / EPC files for a new serial range, or again for an existing job. A new range is recorded in the registry like a job, so it is never reused.
- **Serial numbers:** look up every range used for a UPC. An Encoding Lead can **Reserve** a range or **Record** serials used outside the app. Nothing here ever lowers the next serial.
- **Fill from ticket #** (in Print roll sheet and Encoding database): type a job's ticket to copy its details in. Change any box you like; it never changes the job. In Encoding database it picks the job's recorded serials, never a new range.
- **Customer data sheets:** set up a new customer's data sheet (text, serial and combined columns, EPC column, first serial).
- **Suggestions box:** send an idea or problem, with or without your name. The Suggestions hub lists them until someone completes or clears them.

### Handheld floor page {#floor}

Encoders with a Zebra RFID handheld use the floor page.

1. Scan the handheld QR sign (printed from **Settings > Tablets and handhelds**) with the handheld camera.
2. Pick your name.
3. Pull the trigger on a tag. Its roll appears with one big button for the next step: **Start**, **Complete**, **Resume** or **Reopen**.
4. No tag? Use **Browse jobs**, or scan the traveler's barcode.

If a scan turns red, see [Handheld scan is red](#help/jm/handheld-scan). Handheld setup is in WI-ENC-509.

### Rewind page {#rewind}

Rewind operators use a tablet page (WI-ENC-707).

1. Scan the handheld QR sign (the same sign the encoders use, printed from **Settings > Tablets and handhelds**), tap **Open Rewind**, and add the page to the tablet's home screen.
2. Pick a job. Its rolls show as they do on the roll sheet.
3. Scan a tag with the fob. The page jumps to that roll and shows which label it is, and calls out the FIRST and LAST tags.

The rewind page only reads; it never changes a job.

### Settings {#settings}

Most settings are for the Encoding Lead.

| Section | What's there |
|---|---|
| Backups | Back up now, check the latest backup, the backup folder and schedule, and where each kind of data lives |
| Printers | The printer names roll tracking offers |
| This PC | Your default name, the Open folder setup and the roll sheet auto-print shortcut |
| Tablets and handhelds | Encoder names and the one QR sign for the floor and rewind pages |
| Stock list | Item codes with their label size and inlay; import from a spreadsheet |
| Shared settings | Master Templates folder, default overage, and when completed jobs archive |
| Import old app | Bringing data over from the old app (host PC only) |

### Shortcuts and time savers {#tips}

- **J** and **K** step to the next or previous job while a job is open. **Esc** closes the job or a window.
- On New job, a UPC that ran before offers **Fill from last job**, which copies customer, size, inlay, item and labels per roll.
- An item code on the stock list fills in label size and inlay by itself.
- Click a job's folder path to copy it, and use the copy buttons beside serials, EPCs and roll records on Roll tracking.
- In Batch add, Enter moves down a row like a spreadsheet, and you can paste a whole block from Excel at once.
- Type a ticket in the **Priority** tab's box and press Enter to add that job to the list.
- The theme button at the top right (a sun icon on light themes) changes the colors for this PC.
- The lists update by themselves about every 15 seconds. Press F5 if something looks out of date.

