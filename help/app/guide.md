# Using Job Manager

Job Manager keeps track of each job, its serial numbers and its rolls. Pick a topic.

### Find a job {#jobs}

Type a ticket number, customer or UPC in the search box on **Jobs**, then click the job.

- **Status** shows only some jobs. Set it back to **All** if a job seems to be missing.
- **Group by** sorts the list by status, customer or due date.
- **Priority** on the right is what runs next. Type a ticket there to add it, and drag to change the order.

### Needs attention {#attention}

The list on **Jobs** shows what is stuck: rolls left running overnight, finished jobs not marked complete, holds, jobs due soon, missing proofs and late jobs.

1. Press the button on a line to deal with it.
2. Not now? Press **Later**. That hides the line for everyone, so pick how long.

**Hidden** brings a line back early.

### Job details {#job-details}

Click a job to open it on the right.

- The main button starts, resumes, completes or reopens the job.
- Completing a job with rolls not done? Pick **Mark rolls complete** or **Leave not complete**. **✕** goes back.
- **Edit** changes the ticket details.
- **⋯** has Put on hold, Print roll sheet, Add data, Add to priority, Archive and Set status.
- **Notes** are for the next person. Tick **Important** to show one at the top of Roll tracking.
- **Files** has the job's files. Click a path to copy it for BarTender.

### Create a job {#new-job}

1. Press **New job**.
2. Fill in the ticket details. A stock item code fills in the label size and inlay.
3. Type the UPC and leave serials on **Automatic: next free**. No UPC? Pick **Special: no UPC**.
4. Check the BarTender template it picked.
5. Pick your name and press **Create job**.

GO2, CDO, Venture Research and Excelta jobs get their customer data sheet by themselves.

Then close the [Ready to run](#help/guide/ready) checks.

### Add many jobs at once {#batch-add}

1. Press **Batch add**.
2. Paste rows from Excel.
3. Fix anything marked, then press **Create jobs**.

Rows that weren't created stay there to fix and try again.

### Ready to run checklist {#ready}

A new job can't start until six checks are closed. Press **Ready to run** on the job to see them.

| Check | How to close it |
|---|---|
| Material counted | Count it, then press **Check** |
| Material location | Pick Stage 1, Stage 2 or Shelf |
| Approved proof | The app finds it. Press **Find proof** if it was approved later |
| Layout | The app closes it once the job has a label size and inlay |
| Encoding | Print a sample and type the last 5 of its EPC |
| Template | The app closes it once a template is in the job |

Your name is saved with each check. **Undo** opens one again. If something is missing, press **Hold for this**.

Job needs no proof or template? Press **Close by hand** on that line and pick why.

### Put a job on hold {#hold}

1. Open the job and choose **⋯ > Put on hold**, or press **Hold job** on Roll tracking.
2. Pick the reason and type who it is waiting on.
3. Say what is missing, enter your name and press **Put on hold**.

Everyone sees the reason, also on the handheld. **Change** updates it. **Resume job** ends the hold.

### Track rolls {#rolls}

1. Open **Roll tracking** and pick the job.
2. Press **Start** when a roll goes on the printer.
3. Press **Complete** when it's done and checked.

If the job has more than one database file, rolls are listed under their file (**DB1**, **DB2**). Record numbers start again at 1 in each file, so load the file shown on the roll. Jobs with over 100 rolls fold into groups; press a group to open it.

Click a roll number to see its serials, first and last EPC and notes.

Stopping before a roll is done? Open the roll, press **In progress** and say where it stopped.

**Reopen** and **Reset** undo a roll. Ask your Encoding Lead first. Both clear a roll's **Rewound** mark.

**Reset** means the whole roll is made again. If it has labels marked for reprint, the app asks first. Going ahead removes those marks, sent or not, unless already printed. Reprint files are built again without them. **Reopen** keeps the marks.

### What the statuses mean {#statuses}

| Job | Means |
|---|---|
| Pending | Created, not started |
| In Progress | Running in encoding |
| On Hold | Waiting on something. The reason is on the job |
| Complete | Finished. [Moves to Archive](#help/guide/archive) by itself |
| Cancelled | Stopped for good. Its serials are never used again |

| Roll | Means |
|---|---|
| Not started | Waiting for a printer |
| In progress | On a printer, or left with a note |
| Done | Encoded and checked |

### Add labels to a job {#add-data}

Open the job, choose **⋯ > Add data**, type how many more labels and why, and check the preview.

If the job has no UPC and no data yet, choose **⋯ > Add data sheet**. It writes the customer's data file and makes the roll tracker. This works until a roll has been started.

### Archive {#archive}

Finished jobs move to **Archive** by themselves, after the time set in **Settings > Shared settings**. **Move back to jobs** brings one back.

- A job waits for every roll to be rewound, but no more than 7 days after it was completed. A set time longer than 7 days counts instead.
- A job with marked labels that are not printed yet stays until they are printed.
- With the time set to 0, jobs don't move by themselves.

### Proofs {#proofs}

**Working on** lists drafts, proofs with the customer and jobs with no proof. **Archive** has every proof.

- **Find a proof:** search by customer, UPC, item, size or proof number. Small typos are fine.
- **New request:** save a customer's email as a draft, with who asked and when it's needed.
- **New proof:** make the label. See [Make a proof](#help/guide/proof-builder).
- **Add PDF:** add a proof that was made somewhere else.

**Customer said yes?** Press **Mark approved**, then enter the date, who approved it and the email subject or ticket. New jobs with that UPC use the approved proof. Older versions stay in the history.

**Changes needed?** Press **Revise** to start a new version.

### Make a proof {#proof-builder}

1. On **Proofs**, press **New proof**, or **Make proof** on a job that has none.
2. **Label:** type the item, UPC and inlay. Pick a size and layout. Drag items to move them.
3. **Encoding:** pick the scheme and fill in what it asks for.
4. **Review and proof:** enter the customer and fix anything listed.
5. Press **Make PDF**, then send it to the customer.

Don't have a detail yet? Tick **Waiting on customer** and press **Save draft**. The PDF can be made once everything is filled in.

### Templates {#templates}

Search for a BarTender template by customer, UPC or name.

To change one:

1. Open it and press **Download .btw to edit in BarTender**.
2. Change it in BarTender and save it.
3. Press **Replace file**. The old one is kept under **Previous versions**.

**Add template** adds a new one. **Rescan folder** finds files added on the shared drive.

### Tools {#tools}

Nothing here creates a job.

- **Print roll sheet:** a roll tracker or checklist from details you type in.
- **Encoding database:** Serial, UPC and EPC files. A new range is recorded, so it's never used again.
- **Roll tracker from data file:** cuts a job's data file into rolls. Check the preview before you replace the tracker.
- **Serial numbers:** look up every range used for a UPC. Only the Encoding Lead reserves or records serials.

**Customer data sheets** is for a customer whose labels carry their own numbers instead of a UPC. Set the columns and the first serial once. New job then picks the sheet when you type that customer. It shows the saved prefix and the next label's numbers, so nothing is made up or typed again.

The first serial is the last number the customer ever used, plus 1. Check their last sheet or proof first.

### Handheld floor page {#floor}

1. Scan the floor page QR sign and pick your name.
2. Pull the trigger on a tag. Its roll opens with one big button for the next step.
3. No tag? Press **Browse jobs**, or scan the ticket's barcode.

**Checks still open** means the job can't start yet. Tap it to close the ones you can. The rest are fixed on a PC.

### Rewind a roll {#rewind}

The rewind page is for checking finished rolls. Scan the rewind QR sign and add the page to the home screen.

Just looking? Pick the job, then scan a tag to see its roll and which label it is. Nothing is saved and you don't need a name. Finished jobs are under **Completed**.

To check a roll and mark bad labels:

1. Pick the job and the roll, then press **Rewind this roll**.
2. Pick your name. The device remembers it. Press the name at the top to change it.
3. Pull the trigger on a label. The [card](#help/guide/rewind-colours) says whether it belongs on this roll.
4. [Mark](#help/guide/rewind-mark) any bad label. A scan by itself never marks one.
5. Press a [finish button](#help/guide/rewind-finish) at the bottom.

**Leave** goes back without finishing. Your marks are kept.

**Rewinder names** are set up on a PC: **Settings > Tablets and handhelds**, one name per line, then **Save names**.

### Rewind colours and messages {#rewind-colours}

| Card | Means |
|---|---|
| Green **Right roll** | The label belongs here. It shows the label number, and FIRST or LAST |
| Red **Label 40 is from roll 4** | Right job, other roll. **Leave and open roll 4** takes you there |
| Red **Other job** | The label is from a different job |
| Red **Wrong product**, **Not issued**, **Not valid**, **TID, not an EPC**, **In more than one job**, **Job archived** or **Not accepted** | Not accepted on this roll. Read the line under it |
| Red **Not a label** | You scanned a job ticket. To open that job, press **Leave**, then scan it again |
| Red **Several labels** | Two or more tags were read. Move closer to one label and pull again |
| Amber **Right job. A GO2 tag doesn't say which roll** | The job is right. The roll can't be checked |
| Grey **Not checked** | Job Manager couldn't check the tag, usually because the connection is down |
| Framed **Marked bad** | Your mark is kept |
| Red **Not saved on this device. Scan it again.** | The mark was not kept. Scan the label and mark it again |

### Mark a bad label {#rewind-mark}

1. Scan the label.
2. Pick a reason if you want one: **No read**, **Bad print**, **Damaged** or **Other**. With **Other**, you can type what is wrong.
3. Press **Mark bad**.

**Several in a row:** scan one end, press **Range from**, then scan the other end. Either order works. Press the **Mark labels … to …** button to confirm, or **Cancel**. A range needs a connection.

**Marked by mistake?** Press **×** on the line, then **Remove**. You can't remove it after it has been sent for reprint.

| On a line | Means |
|---|---|
| Not sent yet | The mark is on this device. It sends itself when the connection is back |
| Removing… | The mark is being removed. With no connection, it waits |
| Not saved | Job Manager refused it. Read the reason, then press **Dismiss** |

**Not checked** tags can be marked too. Job Manager checks the tag when the mark arrives.

Some rolls have no label numbers that can be trusted, such as GO2, CDO, Venture Research and Excelta rolls. The page says **Labels can't be marked on this roll. You can still finish it.**

### Finish a roll {#rewind-finish}

| Button | Does |
|---|---|
| **Finish roll** | Shown when you have nothing to send. Marks the roll rewound |
| **Finish and send** | Marks the roll rewound and sends your marks for reprint |
| **Finish, send later** | Marks the roll rewound and keeps your marks |

Your marks on one job go together, even from several rolls. To send kept marks, open the job on the rewind page and press **Send reprint request**.

If encoding hasn't marked the roll done, the page asks first. **Finish anyway** does not change the roll in encoding.

A greyed out button has the reason above it, such as marks still waiting to be sent.

**Finished by mistake?** Press **Undo** next to **Rewound**, then **Undo** again. A request already sent stays sent.

### Print a reprint {#reprints}

A sent request shows under **Reprints** when you open the job, and on **Roll tracking**. The lists on **Jobs** and **Roll tracking** say how many are waiting.

1. Wait for **Ready to print**.
2. Press **Copy path** and use that file as the data in BarTender, with the job's template. It holds only the marked labels.
3. Print. If the request has two files, print both.
4. Press **Mark printed** and enter your name.

**Open folder** opens the job folder. The files are in its **Reprints** folder.

**Dana collecting: 4 labels** means a rewinder has marks that are not sent yet.

**Failed?** Read the reason, fix it, then press **Retry**. See [Reprint says Failed](#help/jm/reprint-failed).

On **Roll tracking**, open a roll the rewinder finished. It shows **Rewound**, who did it and how many bad labels it has. **Undo** takes that back.

### Settings {#settings}

Mostly for the Encoding Lead.

| Section | What's there |
|---|---|
| Backups | Back up now, check the latest backup, and the schedule |
| Printers | Printer names for Roll tracking |
| This PC | Your name, roll sheet printing and Open folder setup |
| Appearance | Themes |
| Tablets and handhelds | Encoder and rewinder names, and the QR signs |
| Stock list | Item codes with their label size and inlay |
| Inlays | Label size and antenna drawing for proofs |
| Shared settings | Templates folder, default overage and when jobs archive |
| Import old app | Bringing data over from the old app |
