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

The list on **Jobs** shows what is stuck: rolls left running overnight, finished jobs not marked complete, holds, jobs due soon, missing proofs, questions and late jobs.

1. Press the button on a line to deal with it.
2. Not now? Press **Later**. That hides the line for everyone, so pick how long.

**Hidden** brings a line back early.

A question has no **Later**. It stays until someone answers it.

### Ask someone about a job {#ask}

1. Open the job, or the roll in **Roll tracking**. Type the question where you would type a note.
2. Press **Ask someone…**, pick who should answer and press **Ask**.

- The question sits in **Needs attention**. On a PC set to that person's name it says **For you** and goes on top.
- Anyone who knows the answer can press **Answer**.
- The answer shows in your **Needs attention** until you press **Got it**. It stays on the job, under **Notes**.

The app knows whose PC it is by the name last used on it. Change it in **Settings**, **This PC**.

### What changed while you were away {#away}

When a PC hasn't been used for an hour or more, **Jobs** shows what others changed since then: new jobs, holds, moved due dates and finished jobs.

- Click a ticket to open the job.
- **Clear all** empties the list on this PC only. A list nobody clears goes after a week.
- Changes made under this PC's own name are left out. So is anything that is no longer true, like a hold that has ended.

### Job details {#job-details}

Click a job to open it on the right.

- The main button is the job's next step.
- Completing a job with rolls not done? Pick **Mark rolls complete** or **Leave not complete**. **✕** goes back.
- **Edit** changes the ticket details.
- A line at the top says who else has the job open or is editing it. You can still work on it, but talk to them first. The line goes away by itself, within 2 minutes if their PC was switched off.
- If someone else saves the job while you are editing it, the Edit window shows what they changed before you can save. Press **Use theirs** to drop your change to a box.
- **⋯** has Put on hold, Print roll sheet, Add data, Add to priority, Archive and Set status.
- **Notes** are for the next person. Tick **Important** to show one at the top of Roll tracking.
- **History** lists what happened to the job, with the old and new value of each changed detail. **Put back** returns the old value. Quantity and labels per roll are only shown, because the serials and data files go with them.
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

Everyone sees the reason. **Change** updates it. **Resume job** ends the hold.

### Who do I ask? {#who-ask}

Press **Who do I ask?** at the top of the page, in Roll tracking, or in a job's **⋯** menu.

1. Pick what it is about. The list shows who to go to first and who comes next.
2. Pick your shift if it isn't picked yet. Until then, both shifts show.
3. If a job is open it is already filled in. If not, type its ticket.
4. Type what you need, press **Copy message** next to the person, and paste it into Teams or an email.

Nothing is sent by the app. Click a phone number or an email to copy it. If someone doesn't answer, go to the next step.

**No name listed yet** means nobody has been added for that role. The lead adds people in **Settings > Who to ask**.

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

Search for a BarTender template by customer, UPC or name, or pick a customer on the left. Templates show as pictures, newest first, each with the date it was last changed. **List** shows the same templates as rows.

Name templates **Customer_UPC_LabelSize**, or **Customer_NoUPC_LabelSize** when there is no UPC (for example Shopify_NoUPC_1.764x0.719). The customer list is read from the part before the first underscore. Files whose name has no customer go under **Other**.

**Older version** means a newer file exists for the same label. Open it to get a link to the newest.

To add a picture, open the template, copy the picture and press Ctrl+V. **Import pictures** takes a zip of pictures named like the templates.

In New job, **Preview label** shows the picture of the picked template.

Open a template to see **Other files for the same label**, newest first.

**Remove added picture** takes off a wrong picture. The template file isn't changed.

BarTender can also make pictures. This is off until **Make template pictures with BarTender** is ticked in Settings. Then open a template with no picture and press **Make it with BarTender**. It works when the host PC has BarTender.

To change one:

1. Open it and press **Download .btw to edit in BarTender**.
2. Change it in BarTender and save it.
3. Press **Replace file**. The old one is kept under **Previous versions**.

**Add template** adds a new one. **Rescan folder** finds files added on the shared drive.

### Tools {#tools}

Nothing here creates a job.

- **Print roll sheet:** a roll tracker or checklist from details you type in.
- **Encoding database:** Serial, UPC and EPC files. A new range is recorded, so it's never used again. Pick the **EPC filter value** here too.
- **Roll tracker from data file:** cuts a job's data file into rolls. Check the preview before you replace the tracker.
- **Serial numbers:** look up every range used for a UPC. Only the Encoding Lead reserves or records serials.

**Customer data sheets** is for a customer whose labels carry their own numbers instead of a UPC. Set the columns and the first serial once. New job then picks the sheet when you type that customer. It shows the saved prefix and the next label's numbers, so nothing is made up or typed again.

The first serial is the last number the customer ever used, plus 1. Check their last sheet or proof first.

### Tell everyone something {#notices}

A notice is one line at the top of every screen on every PC, such as "Use the new AXR1 rolls from today".

1. Open **Settings > Notices** and write the line.
2. Choose how long it shows, enter your name and press **Show on every screen**. It is on every open PC within 15 seconds.
3. The same page lists who pressed **Got it** and who hasn't. **Take down** removes the notice early.

**When you see a notice:** read it and press **Got it**. It then shrinks to one line and stays until its time is up, so the next person at that PC can read it too.

Got it counts for the name set on that PC. If that isn't you, press **Not (name)?** and enter yours.

Up to three notices can show at once. A notice can't be changed: take it down and write a new one, so nobody has pressed Got it on words they didn't read.

### Settings {#settings}

Mostly for the Encoding Lead.

| Section | What's there |
|---|---|
| Backups | Back up now, check the latest backup, and the schedule |
| Printers | Printer names for Roll tracking |
| This PC | Your name, roll sheet printing and Open folder setup |
| Appearance | Themes |
| Encoder names | The names encoders pick in Roll tracking and New job |
| Notices | A line that shows at the top of every PC, and who has seen it |
| Who to ask | The people Who do I ask? shows, with their role, shift, phone and email |
| Stock list | Item codes with their label size and inlay |
| Inlays | Every inlay with its antenna drawing for proofs, and the label size it fits. Find one by name |
| Shared settings | Templates folder, default overage and when jobs archive |
| Changes | Who changed a shared setting, when, and what it was before |
| Import old app | Bringing data over from the old app |

**Changes** covers Backups, Printers, Encoder names and Shared settings. **Put back** returns the old value for everyone, and is listed as a change too. For printers and encoder names only the newest change can be put back, so names added later aren't lost. The name is the one set on that PC. Stock list changes are in the activity list on **Jobs**.
