# Using Job Manager

Job Manager keeps track of each job, its serial numbers and its rolls. Pick a topic.

### Find a job {#jobs}

Type a ticket number, customer or UPC in the search box on **Jobs**, then click the job. The status you filter by is remembered on this PC. **Show all jobs** clears it when the list is empty.

The job's main button is the next step: **Start job**, **Roll tracking**, then **Mark complete** once every roll is done. To reopen a completed job, choose **⋯ > Reopen job**.

- **Status** shows only some jobs. Set it back to **All** if a job seems to be missing.
- **Group by** sorts the list by status, customer or due date. Jobs in progress come first, then pending; by
  customer, the customers with a job in progress are at the top.
- **Rolls** shows the labels encoded out of the total (finished rolls only), how many rolls are done, and which
  rolls are running or were left in progress.
- **Priority** on the right is what runs next. Type a ticket there to add it, and drag to change the order.

### Needs attention {#attention}

The list on **Jobs** shows what is stuck: rolls left running overnight, finished jobs not marked complete, holds, jobs due soon, missing proofs, old templates, quality problems to follow up and late jobs.

1. Press the button on a line to deal with it.
2. Not now? Press **Later**. That hides the line for everyone, so pick how long.

**Hidden** brings a line back early.

### Job details {#job-details}

Click a job to open it on the right.

- The main button is the job's next step.
- Completing a job with rolls not done? Pick **Mark rolls complete** or **Leave not complete**. **✕** goes back.
- **Edit** changes the ticket details.
- **⋯** has Put on hold, Print roll sheet, Add data, Add to priority, Archive and Set status.
- **Notes** are for the next person. Tick **Important** to show one at the top of Roll tracking.
- **Files** has the job's files. Click a path to copy it for BarTender.

### Create a job {#new-job}

1. Press **New job**.
2. Fill in the ticket details. A stock item code fills in the label size and inlay. **Ribbon** is automatic from the material and label size. Pick a colored ribbon or **Other** only when the job needs it.
3. Type the UPC and leave serials on **Automatic: next free**. For a case label, type the 14-digit GTIN instead. No UPC? Pick **Special: no UPC**.
4. Leave **EPC filter value** on **1 - item sold at checkout**, unless the customer asks for another. A case label is usually **2 - full case**.
5. Check the BarTender template it picked.
6. Pick your name and press **Create job**.

The filter value can't be changed after the job is made, because the data file already has it. Cancel the job and make a new one.

GO2, CDO, Venture Research and Excelta jobs get their customer data sheet by themselves.

**Went wrong before** shows up when this UPC, customer or item code had a [quality problem](#help/guide/quality). Read it before you create the job.

Then close the [Ready to run](#help/guide/ready) checks.

### Add many jobs at once {#batch-add}

1. Press **Batch add**.
2. Paste rows from Excel.
3. Fix anything marked, then press **Create jobs**.

Rows that weren't created stay there to fix and try again.

### Ready to run checklist {#ready}

A new job can't start until its checks are closed. Press **Ready to run** on the job to see them.

| Check | How to close it |
|---|---|
| Material counted | Count it, then press **Check** |
| Material location | Pick Stage 1, Stage 2 or Shelf |
| Approved proof | The app finds it. Press **Find proof** if it was approved later |
| Layout | The app closes it once the job has a label size and inlay |
| Encoding | Print a sample and type the last 5 of its EPC |
| Template | Press **Compare**, look at the template next to the approved proof, then press **They match** |
| First label | Only for a new or changed item. See below |

Your name is saved with each check. **Undo** opens one again. If something is missing, press **Hold for this**.

Is the template wrong or old? Press **Pick another template** in the Compare window. The app closes the Template check by itself when the template has no picture or the job needs no proof. It asks again when the template or the proof changes.

Job needs no proof or template? Press **Close by hand** on that line and pick why.

### First run of an item {#first-run}

The job says **First run** when the item was not found in Job Manager for that customer. It says **Changed since last time** when the size, inlay or proof is not what it was on the last job. Then Ready to run has one more check, **First label**:

1. Print a sample and close **Encoding**.
2. Ask someone else to look at that label next to the approved proof.
3. Enter their name on **First label** and press **Looks right**. It can't be the person who closed Encoding.

Working alone? Have QA look at the label, then press **QA checked it**. The job shows that QA checked it.

It asks again if the size, inlay or proof changes, or if Encoding is undone. Is the label wrong? Press **Hold for this**.

Old jobs that were imported may lack details, so an item that ran long ago can still show as a first run. An Encoding Lead can turn this check off in **Settings**.

### Put a job on hold {#hold}

1. Open the job and choose **⋯ > Put on hold**, or press **Hold job** on Roll tracking.
2. Pick the reason and type who it is waiting on.
3. Say what is missing, enter your name and press **Put on hold**.

Everyone sees the reason. **Change** updates it. **Resume job** ends the hold.

### Track rolls {#rolls}

1. Open **Roll tracking** and pick the job.
2. Pick the printer and your name beside the roll, then press **Start** when it goes on the printer.
3. Press **Complete** when it's done and checked. The next roll is filled in with the same printer, so check it before you press Start.

If the job has more than one database file, rolls are listed under their file (**DB1**, **DB2**). Record numbers start again at 1 in each file, so load the file shown on the roll. Jobs with over 100 rolls fold into groups; press a group to open it.

Click a roll number to see its serials, first and last EPC and notes.

Stopping before a roll is done? Press **Stop** beside the roll and say where it stopped. Press **Resume** to carry on.

**Reopen** (beside a finished roll) and **Reset** (in the details of a started one) undo a roll. Ask your Encoding Lead first.

### What the statuses mean {#statuses}

| Job | Means |
|---|---|
| Pending | Created, not started |
| In Progress | Running in encoding |
| On Hold | Waiting on something. The reason is on the job |
| Complete | Finished. Moves to Archive by itself |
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

Finished jobs move to **Archive**. **Move back to jobs** brings one back.

- **Several at once:** tick them, then press **Move … back to jobs** at the top.
- **Export CSV** downloads every job that matches the search and filters, for Excel.
- Cancelled jobs move here by themselves too, unless that is turned off in Settings.

If the list can't be loaded, press **Retry**.

### Proofs {#proofs}

**Working on** lists drafts, proofs with the customer and jobs with no proof. **Archive** has every proof.

- **Find a proof:** search by customer, UPC, item, size, proof number, or a whole job or ticket number. Small typos are fine.
- **New request:** save a customer's email as a draft, with who asked and when it's needed.
- **New proof:** make the label. See [Make a proof](#help/guide/proof-builder).
- **Add PDF:** add a proof that was made somewhere else.

**Customer said yes?** Press **Mark approved**, then enter the date, who approved it and the email subject or ticket. New jobs with that UPC use the approved proof. Older versions stay in the history.

**Changes needed?** Press **Revise** to start a new version.

A proof is good for two years. **Renewal required** means don't encode from it yet: ask your lead.

- **Follow-ups** lists the proofs to renew and the items with no proof. Click a line to set who is chasing it and when.
- **New PDFs** lists proofs saved in the customer folders by hand. File each one, or hide it. A signed copy approves the proof it belongs to.
- **Replaces another item:** when an item number changes, open the new proof and choose the old one. The old proof stays in use until the new one is approved. After that it takes no new version unless you undo that approval.

A job with no UPC can't find its proof by itself. Open the job, press **Choose proof** and pick it. The next job for the same customer and item code is offered the same one.

### Make a proof {#proof-builder}

1. On **Proofs**, press **New proof**, or **Make proof** on a job that has none.
2. **Label:** type the item, UPC and inlay. Pick a size and layout. Drag items to move them.
3. **Encoding:** pick the scheme and fill in what it asks for.
4. **Review and proof:** enter the customer and fix anything listed.
5. Press **Make PDF**, then send it to the customer.

To change a text item's words, size, font, bold, italic or underline, double-click it, or click it and press **Aa**. The label is drawn in the **Print color** you choose, here and on the proof.

To use a Pantone color, choose **Add a Pantone color** under **Print color**. Type its number, the hex value from your Pantone guide or Pantone Connect, and the ribbon to print it with. Everyone can then pick it from the list. The label still prints in the ribbon's own color.

**Inlay orientation** is 1, normal, unless you change it. Pick 2 to flip the inlay: its antenna is drawn upside down on the label and on the proof, and the proof says "Inlay Orientation: 2 (flipped)". Picking another inlay puts it back to 1.

Fill in **Print settings** to print them on the proof, under the other details.

Don't have a detail yet? Tick **Waiting on customer** and press **Save draft**. The PDF can be made once everything is filled in.

### Templates {#templates}

Search for a BarTender template by customer, UPC or name, or pick a customer on the left. Templates are listed newest first, each with the date it was last changed. They all start closed: click one to open its picture, details and buttons under it, and click it again to close it. **Previews** shows the same templates as pictures.

Name templates **Customer_UPC_LabelSize**, or **Customer_NoUPC_LabelSize** when there is no UPC (for example Shopify_NoUPC_1.764x0.719). The customer list is read from the part before the first underscore. Files whose name has no customer go under **Other**.

**Older version** means a newer file exists for the same label. Open it to get a link to the newest.

To add a picture, open the template, copy the picture and press Ctrl+V. **Import pictures** takes a zip of pictures named like the templates.

In New job, **Preview label** shows the picture of the picked template.

Open a template to see **Other files for the same label**, newest first.

#### When a template is replaced

Each job prints from its own copy, so replacing a template doesn't change jobs that already have it. The app looks every two minutes and lists open jobs with an older copy under Needs attention, on the job, and on the template's page.

- **Use new one** swaps in the new template. The old copy stays in the job under Files, in _Previous versions.
- A job that has started is only warned. Check the label before you print more.
- If the job's copy was edited by hand, the app says so and asks first. The new template doesn't have those edits.
- **Keep this copy** hides the warning until the template changes again.

**Remove added picture** takes off a wrong picture. The template file isn't changed.

BarTender can also make pictures. This is off until **Make template pictures with BarTender** is ticked in Settings. Then open a template with no picture and press **Make it with BarTender**. It works when the host PC has BarTender.

To change one:

1. Open it and press **Download .btw to edit in BarTender**.
2. Change it in BarTender and save it.
3. Press **Replace file**. The old one is kept under **Previous versions**.

**Add template** adds a new one. **Rescan folder** finds files added on the shared drive.

### Log a quality problem {#quality}

For a defect found in labels that are already made. Stop first: pull aside everything that could be affected and tell the Encoding Lead. Then log it.

1. Open the job and press **Log a quality problem**. It's also under a roll's notes in Roll tracking, and in **Tools > Quality problems**.
2. Say what went wrong and which rolls. The serials fill in from the rolls. Change them if only some labels are affected.
3. Add photos.
4. Say who follows up and by when. **Needs attention** on Jobs shows it when the date comes, or when nobody was named.
5. Press **Save**. The cause and the fix can wait until you know them.

When it's solved, open it again, write the cause, the fix and **What to check next time**, then press **Save and mark fixed**.

New job shows it the next time the same UPC, customer or item code is set up. It also shows on the job itself and in Roll tracking while the job runs.

Logging a problem doesn't put the job on hold and doesn't change any serials. To stop the job, [put it on hold](#help/guide/hold).

Logged by mistake? Press **Remove**. It stays under **Removed** and can be put back.

### Tools {#tools}

Nothing here creates a job.

- **Print roll sheet:** a roll tracker or checklist from details you type in.
- **Encoding database:** Serial, UPC and EPC files. A new range is recorded, so it's never used again. Pick the **EPC filter value** here too.
- **Roll tracker from data file:** cuts a job's data file into rolls. Check the preview before you replace the tracker.
- **Serial numbers:** look up every range used for a UPC. Only the Encoding Lead reserves or records serials.

**Customer data sheets** is for a customer whose labels carry their own numbers instead of a UPC. Set the columns and the first serial once. New job then picks the sheet when you type that customer. It shows the saved prefix and the next label's numbers, so nothing is made up or typed again.

**Quality problems** is the log of what went wrong. See [Log a quality problem](#help/guide/quality).

The first serial is the last number the customer ever used, plus 1. Check their last sheet or proof first.

### Training {#training}

Who has shown what, and who has read each changed work instruction.

**Start the list:** press **Add people** and enter everyone who works in encoding, one name on each line. Use the same name as on the person's PC.

**Sign someone off**

1. Press the person's name. **Left to learn** lists what they still have to show, with what counts as a pass.
2. Watch them do it, then press **Sign off**.
3. Choose **Pass** or **Retrain** and the level, and enter the trainer who watched and the date. Nobody can sign off themselves.

The newest record counts. Earlier ones stay under it. To bring in the old paper sheets, enter the date and trainer on the sheet.

**When a work instruction changes**

1. Open **Training > Work instructions** and press **A work instruction changed**.
2. Pick which one, and enter the new revision, what changed and where to read all of it.
3. Everyone on the list gets it. A line at the top of the screen asks the person named on that PC to read and sign, until they have.

Read it, press **I have read it** and pick your name. The same page lists who hasn't signed yet.

**What a signature shows:** the name someone picked, the day, and the name set on that PC. Nobody signs in to Job Manager, so it doesn't prove who pressed the button. Keep the signed paper sheet too. Nothing on this screen stops anyone from working.

**Made a mistake?** Press **Take back** next to it. When someone leaves, open their page and press **Take off the list**. Their record is kept.

### Settings {#settings}

Mostly for the Encoding Lead.

| Section | What's there |
|---|---|
| Backups | Back up now, check the latest backup, and the schedule |
| Printers | Printer names for Roll tracking |
| This PC | Your name, roll sheet printing and Open folder setup |
| Appearance | Themes |
| Encoder names | The names encoders pick in Roll tracking and New job |
| Stock list | Item codes with their label size and inlay |
| Inlays | Every inlay with its antenna drawing for proofs, and the label size it fits. Find one by name |
| Shared settings | Templates folder, default overage and when jobs archive |
| Import old app | Bringing data over from the old app |
