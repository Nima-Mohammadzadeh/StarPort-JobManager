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

The list on **Jobs** shows what is stuck: rolls left running overnight, finished jobs not marked complete, holds, jobs due soon, missing proofs and late jobs.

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
- **Jobs on PO** shows the customer's other jobs on the same PO: labels done, what is on hold and the last due date. Click one to open it.
- **Files** has the job's files. Click a path to copy it for BarTender. Press a data file to [look inside it](#help/guide/look-inside).

### Find a ticket from any screen {#find-ticket}

1. Press **Ctrl+K**, or **Find ticket** at the top.
2. Type or scan the ticket. A customer, UPC or PO works too.
3. Press **Enter** to open the job, or use the arrow keys to pick something else: its rolls, **Put on hold**, **Resume job** or **Print roll sheet**.

Type a roll number after the ticket, like `40133 4`, to go straight to that roll. Archived jobs are found too. **Esc** closes the box.

### Customer page {#customer}

Click a customer's name to see everything for them on one page: open and past jobs, proofs, templates and their data sheet. The name works in the jobs list, Archive, Proofs, Roll tracking and an open job.

- Click a job, proof or template to open it.
- A proof that needs renewing or approval comes first.
- A template is listed when its file name starts with the customer's name, or when one of their jobs used it.
- In the jobs list grouped by customer, click the arrow or the bar beside the name to fold a customer's jobs away.

The button at the top left goes back to the screen you came from.

### Create a job {#new-job}

1. Press **New job**.
2. Fill in the ticket details. If the customer has an [item list](#help/guide/customer-items), pick the item under **From their item list** and it fills in the UPC and the rest. A stock item code fills in the label size and inlay. **Ribbon** is automatic from the material and label size. Pick a colored ribbon or **Other** only when the job needs it.
3. Type the UPC and leave serials on **Automatic: next free**. For a case label, type the 14-digit GTIN instead. No UPC? Pick **Special: no UPC**.
4. Leave **EPC filter value** on **1 - item sold at checkout**, unless the customer asks for another. A case label is usually **2 - full case**.
5. Check the BarTender template it picked.
6. Pick your name and press **Create job**.

**You may already have this order** means the same customer, PO and item are on another ticket. Press **Open** to look at that job, or **It's a new order** to go on. No serials are taken until you answer.

The filter value can't be changed after the job is made, because the data file already has it. Cancel the job and make a new one.

GO2, CDO, Venture Research and Excelta jobs get their customer data sheet by themselves.

Then close the [Ready to run](#help/guide/ready) checks.

### Add many jobs at once {#batch-add}

1. Press **Batch add**.
2. Paste rows from Excel.
3. Fix anything marked, then press **Create jobs**.

Rows that weren't created stay there to fix and try again. Rows that may already be ordered are asked about together, after the others are made.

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

### Track rolls {#rolls}

1. Open **Roll tracking** and pick the job.
2. Pick the printer and your name beside the roll, then press **Start** when it goes on the printer.
3. Press **Complete** when it's done and checked. The next roll is filled in with the same printer, so check it before you press Start.

If the job has more than one database file, rolls are listed under their file (**DB1**, **DB2**). Record numbers start again at 1 in each file, so load the file shown on the roll. Jobs with over 100 rolls fold into groups; press a group to open it.

Click a roll number to see its serials, first and last EPC and notes.

Stopping before a roll is done? Press **Stop** beside the roll and say where it stopped. Press **Resume** to carry on.

**Reopen** (beside a finished roll) and **Reset** (in the details of a started one) undo a roll. Ask your Encoding Lead first.

### Check a tag {#tag}

Found a loose label, or not sure which roll one came from? Press **Check a tag** at the top of any screen, then scan the tag or paste its EPC. You see its job, roll and label number. Nothing is changed.

- **Go to roll** opens the roll in Roll tracking. **Open job** opens the job, archived ones too.
- **Wrong filter value:** the serial is on that roll, but the tag was encoded with another filter. Check that BarTender has this job's data file.
- **Not made here:** no job has that serial.
- **What this EPC says** takes the number apart: filter value, company prefix, item number, UPC and serial. It works for a customer's own EPC too, and for case, pallet and asset tags. **Copy** puts it on the clipboard, to paste in an answer to the customer.
- **Not an EPC:** the reader sent the chip's own number (TID). Set it to send the EPC.

A GO2 tag shows its job but not its roll, because its numbers are random. If a job's data came from the customer's own file, a tag is found when that roll's numbers count up by one, or when it is the roll's first or last.

You can also type a job ticket.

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

### Look inside a data file {#look-inside}

Open the job, open **Files** and press the data file's name. You see its first and last rows, how many rows it has, its serials and when it was last saved.

Use this instead of opening the file in Excel, which can change it by accident. It only reads, and BarTender can keep the file open.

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

### Customer names {#customer-names}

When a customer has been typed in more than one way, join the names in **Tools > Customer names**.

1. Look through **Are these the same customer?** Click a name to see its jobs and proofs.
2. Press **Use this name** beside the right one and enter your name. Press **They're different** if they are two customers.
3. For names that don't look alike, such as an old company name, use **Join two names yourself**.

From then on:

- New job changes the old name to the one you picked. It also picks the proofs and templates filed under either name.
- Searching for one name finds the jobs and proofs of both. They share one customer page and one group in the jobs list.
- Older jobs, proofs, files and folders keep the name they had. New jobs go in the folder of the name you picked.

**Undo** is under **Chosen before**. Jobs made in the meantime keep the name they got. A customer with a data sheet keeps that name, so its numbers stay together.

### Where is my order? {#orders}

A page for Customer Service, Scheduling and Sales, so they can look instead of calling.

1. Open **Tools > Where is my order?** on any PC except the host PC.
2. Press **Copy address** and send it to them. They can bookmark it.
3. They type a PO, ticket or customer.

They see if it is waiting for a proof, printing (14 of 24 rolls done), on hold, or finished, and when it is due. The page checks again every minute.

- For a hold they see the reason you picked and the date. The hold's note, who it is waiting on, job notes, names, folders and serials are not shown.
- **Finished** means encoding is done. Shipping isn't tracked in Job Manager.
- The page can't change anything, but it isn't a lock. Nobody signs in to Job Manager, so anyone who has its main address can open the full app.

### Customer items {#customer-items}

A list of what a customer orders, so New job can fill itself in, even the first time an item runs.

1. Open **Tools**, then **Customer items**, and press **Import a list**.
2. Type the customer and choose their Excel or CSV file. Or copy the rows and paste them.
3. Check which column is which. Only the UPC is required. The app remembers your answer for that customer.
4. Look at what is new, what changes and which lines can't be used. Then press **Save**.

In New job, type the customer and pick the item under **From their item list**. Typing a UPC that is on the list fills in the blank fields too.

- What you typed stays, unless you pick an item. A size, inlay or template on the item list comes before the stock list, the UPC match and the last job.
- **Not on the item list** means the UPC may be wrong. Check the number on the ticket. If it's right, press **Add it to the list**. You can still create the job.
- Import the list again when the customer sends a new one. A blank cell keeps what was there. Items missing from the new file stay, unless you tick the box to remove them.
- **Open** shows each item and what it still needs, such as a proof or a template.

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
