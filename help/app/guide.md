# Using Job Manager

Job Manager keeps track of each job, its serial numbers and its rolls. Pick a topic.

### Find a job {#jobs}

Type a ticket number, customer or UPC in the search box on **Jobs**, then click the job. The status you filter by is remembered for you. **Show all jobs** clears it when the list is empty.

The job's main button is the next step: **Start job**, **Roll tracking**, then **Mark complete** once every roll is done. To reopen a completed job, choose **⋯ > Reopen job**.

- **Status** shows only some jobs. Set it back to **All** if a job seems to be missing.
- **Group by** sorts the list by status, customer or due date. Jobs in progress come first, then pending; by
  customer, the customers with a job in progress are at the top.
- **Rolls** shows the labels encoded out of the total (finished rolls only), how many rolls are done, and which
  rolls are running or were left in progress.
- **Save view** shows once you search or pick a status. It keeps that search, status and grouping as a tab over the
  list, on this PC. Open the tab and press **✕** to remove it.
- **Priority** on the right is what runs next. Type a ticket there to add it, and drag to change the order.

### Change several jobs at once {#several-jobs}

1. Tick the jobs on **Jobs**. The box on a group's line ticks the whole group, also when it is folded.
2. In the bar under the list, choose **Print roll sheets**, **Add to priority**, **Put on hold** or **Change due date**.

A hold gives every ticked job the same reason. Finished jobs, and jobs already on hold, are left as they are. A new
search or status unticks the jobs it hides.

### Needs attention {#attention}

The list on **Jobs** shows what is stuck: rolls left running overnight, finished jobs not marked complete, holds, jobs due soon, missing proofs, old templates, quality problems to follow up, questions and late jobs.

1. Press the button on a line to deal with it.
2. Not now? Press **Later**. That hides the line for everyone, so pick how long.

**Hidden** brings a line back early.

### Due date calendar {#calendar}

**Calendar** shows the week's jobs on the day they are due. Each day says how many labels its open jobs need. The bar compares the days, and its green part is already encoded.

1. To change a due date, drag the job to another day. **Undo** at the top puts it back.
2. For another week, hold the job over **‹** or **›** until the week changes, then drop it on a day.
3. On a tablet, or to type a date, press **Move**.

Late jobs from other weeks and jobs with no due date are on the left. Saturday and Sunday only show when a job is due then. Click a job's ticket to open it.

Jobs due soon show one working day ahead. Weekends and the days listed in **Settings > Closed and overtime** are skipped, so jobs due around a long weekend show before it.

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

### Run similar jobs together {#run-together}

**Run together**, at the top of **Priority**, opens a list of open jobs that use the same ribbon, label size and inlay. It only shows when there is something to put together.

1. Check the jobs and the places they would move to. **✕** leaves a job out.
2. Press **Put together**. The jobs go next to each other in Priority. Jobs that weren't on the list are added.

- Nothing moves until you press the button. To change the order afterwards, drag a job or press **✕**.
- A job never goes behind one that is due later, and nothing goes in front of a job that is due today or late.
- A job is missing? Fill in its material or ribbon, its label size and its inlay. Jobs on hold and finished jobs are left out.

### Job details {#job-details}

Click a job to open it on the right.

- The main button is the job's next step.
- Completing a job with rolls not done? Pick **Mark rolls complete** or **Leave not complete**. **✕** goes back.
- **Edit** changes the ticket details.
- A line at the top says who else has the job open or is editing it. You can still work on it, but talk to them first. The line goes away by itself, within 2 minutes if their PC was switched off.
- If someone else saves the job while you are editing it, the Edit window shows what they changed before you can save. Press **Use theirs** to drop your change to a box.
- **⋯** has Put on hold, Print roll sheet, Print packing list, Whole job in one PDF, Add data, Add to priority, Archive and Set status.
- **Notes** are for the next person. Tick **Important** to show one at the top of Roll tracking.
- **Jobs on PO** shows the customer's other jobs on the same PO: labels done, what is on hold and the last due date. Click one to open it.
- **History** lists what happened to the job, with the old and new value of each changed detail. **Put back** returns the old value. Quantity and labels per roll are only shown, because the serials and data files go with them.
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

### Whole job in one PDF {#job-record}

For questions about an old order. Open the job, press **⋯**, then **Whole job in one PDF**. The file is saved to this PC's downloads.

- **Our record** has everything: proof and approval, checks, rolls, serials, holds, notes and changes, with names. It is marked internal. Don't send it to a customer.
- **Customer copy** has the order, approved proof, sample check and complete rolls. It has no company name and none of our names, printers, notes or changes.
- **Not recorded** means the app has nothing on it. Older jobs have more of these.
- The proof is left out of the customer copy when the app can't tell it is this customer's approved one. The window says so first.

### Create a job {#new-job}

1. Press **New job**.
2. Fill in the ticket details. If the customer has an [item list](#help/guide/customer-items), pick the item under **From their item list** and it fills in the UPC and the rest. A stock item code fills in the label size and inlay. **Ribbon** is automatic from the material and label size. Pick a colored ribbon or **Other** only when the job needs it.
3. Type the UPC and leave serials on **Automatic: next free**. For a case label, type the 14-digit GTIN instead. No UPC? Pick **Special: no UPC**.
4. Leave **EPC filter value** on **1 - item sold at checkout**, unless the customer asks for another. A case label is usually **2 - full case**.
5. Check the BarTender template it picked.
6. Pick your name and press **Create job**.

**You may already have this order** means the same customer, PO and item are on another ticket. Press **Open** to look at that job, or **It's a new order** to go on. No serials are taken until you answer.

A UPC scanned into **Quantity** is refused. A job of more than 500,000 labels asks you to check the quantity first. The number is in Settings, under Shared settings.

A due date on a day you are closed gets a warning. Press **Use** for the last working day before it, or **Keep** to leave the date. If only one shift is closed that day, it just says so. An overtime day can be the last working day it offers.

The filter value can't be changed after the job is made, because the data file already has it. Cancel the job and make a new one.

**Overage %** may show what earlier jobs of the same material and label size lost, and suggest a number. Press **Use** to take it, or keep your own. It needs five finished jobs where every stop has a **Damaged labels** count, so type 0 when none were damaged.

GO2, CDO, Venture Research and Excelta jobs get their customer data sheet by themselves.

**Went wrong before** shows up when this UPC, customer or item code had a [quality problem](#help/guide/quality). Read it before you create the job.

Then close the [Ready to run](#help/guide/ready) checks.

### Add many jobs at once {#batch-add}

1. Press **Batch add**.
2. Paste rows from Excel.
3. Fix anything marked, then press **Create jobs**.

Rows that weren't created stay there to fix and try again. Rows that may already be ordered are asked about together, after the others are made.

### Match the Radius schedule {#match-schedule}

Shows where the Radius schedule and the jobs here don't agree.

1. On **Jobs**, press **Match schedule**.
2. Drop in the schedule saved from Radius (.xlsx or .csv). You can also copy the rows and paste them.
3. The first time, say which column is which. Only the ticket is required. The app remembers it for everyone.
4. Does the schedule list other departments too? Use **Only lines where** to keep the encoding jobs.
5. Press **Compare**.

| It says | What to do |
|---|---|
| No job yet | **New job** opens with what the schedule says. Check it, add the rest and press **Create job** |
| Quantity | Find out which number is right. **Add labels** opens Add data for the missing ones. A job's quantity can't be lowered |
| Due date | **Use** puts the schedule's date on the job |
| Check by hand | The file says two things for one ticket, or something can't be read |

Nothing is created or changed until you press a button. The app doesn't connect to Radius, so save a new file to see new changes.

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
2. Pick the printer and your name beside the roll, then press **Start** when it goes on the printer. The [start checks](#help/guide/roll-start) open.
3. Press **Complete** when it's done and checked. The next roll is filled in with the same printer, so check it before you press Start.

If the job has more than one database file, rolls are listed under their file (**DB1**, **DB2**). Record numbers start again at 1 in each file, so load the file shown on the roll. Jobs with over 100 rolls fold into groups; press a group to open it.

Before a roll starts, the app checks that its data file is still the one it made. If it was changed, [this says what to do](#help/jm/data-file-changed).

Those jobs also show a **Database** box above the rolls. It says which file each printer should have loaded and when the next change comes.

- When you start a roll and that printer had something else last, the [start checks](#help/guide/roll-start) ask for the file too.
- **Load DB2 on Printer 1** opens when you move or resume a roll and that printer had something else last. Load the file, then press **DB2 is loaded**.
- When a roll runs over into the next file, press **I switched to DB2** after you change it. You can't complete the roll until someone has.
- **Check now** means nobody has said the right file is on that printer. Look at the printer first, then confirm it.
- **Report a problem** starts an important note on the roll.

Click a roll number to see its serials, first and last EPC and notes.

Something wrong at the printer? Press **Problem** on the roll (**!** on smaller screens) and [it says what to check first](#help/guide/printer-problem).

Stopping before a roll is done? Press **Stop** beside the roll and pick why. You can also say where it stopped and how many labels were damaged. Press **Resume** to carry on.

**Reopen** (beside a finished roll) and **Reset** (in the details of a started one) undo a roll. Ask your Encoding Lead first.

### Something's wrong at the printer {#printer-problem}

1. Pause the printer. Keep any label you're not sure about away from the good ones.
2. In **Roll tracking**, press **Problem** on the roll (**!** on smaller screens) and pick what you see.
3. Type the printer's message if there is one. Do the step shown, then press **That fixed it** or **Didn't help**.
4. Fixed? Check a new first label, account for every label and serial, and get your Encoding Lead's approval. Then say what fixed it.
5. Not fixed, or not sure? Press **Get my lead**, then **Stop roll**. The red box says when to stop checking.

A roll that waits for the Encoding Lead shows at the top of the job. **Resume** asks what fixed it and who approved. The roll's details and the job's history keep what was tried.

Never send a stopped job again. Your Encoding Lead sets where it starts.

### Line up rolls for each printer {#lineup}

**Printer line-up** has a column for each printer: what it is running, then the rolls that come next.

1. Drag a job from **Not lined up** to a printer. Drop it on the top or bottom half of another card to go before or after it.
2. To move one roll, drag its number. On a tablet, or for part of a long job, press **Move**.
3. To take rolls out, drag them back to **Not lined up**.

Lining up doesn't start a roll. In **Roll tracking**, a lined-up roll has its printer already picked. When it starts, it leaves the line. **Reset** puts it back.

**Cleaning:** each column counts the labels and label jams since that printer was cleaned. It says **Clean soon**, then **Cleaning due**. Press **Cleaned** after you clean it and enter your name. Wrong printer? Press **Undo** the same day. A roll counts when it's completed. Your Encoding Lead sets the number of labels in **Settings**, **Printers**.

### Who is on what {#crew}

**Who is on what** shows who works on each printer, on rewind and as shift lead, for one shift. Everyone sees the same board.

1. Pick the day and **Day shift** or **Night shift**. The arrows go to the shift before or after.
2. Drag a name from **People** to a place, or press **Pick** on the place. One person can have more than one printer.
3. To move someone, drag their name to another place. To take them off, press **×** or drag them back to **People**.

**Same as** fills an empty shift with the people from the last time that shift was planned.

- **Your places come first** on your PC, with the rolls on that printer and what is next. The app goes by the name in **Settings**, **This PC**.
- **Nobody yet:** a printer with nobody on it has an orange dashed edge. It turns red when there are rolls on it or lined up for it.
- **Not signed off:** the person has no pass in **Training** for something that place needs. It is only a warning. A printer needs Job ticket, Load and feed, Calibrate, BarTender, First article and Faults. The lead needs a level 3 sign-off. There is no sign-off for rewind.

The names are the ones in **Training**. Press **Shift times** once to enter when each shift starts. Then the screen opens on the shift that is on, and Night shift stays under the day it started after midnight. A shift from before yesterday can't be changed.

The board is only a plan. It doesn't start a roll or stop anyone from working.

### Start a roll {#roll-start}

**Start** opens the checks for the roll. They pass in order:

1. **Ribbon:** load the ribbon shown, then press **Loaded**.
2. **Database:** load the file shown, then press **Loaded**. You only see this when the job has more than one file and that printer had something else last.
3. **First tag:** print the first label and scan it. No scanner? Type the last 5 of its EPC and press **Check**.
4. Press **Start roll**.

The tag has to be from this roll. If it isn't, the window says which roll or job it's from. GO2 tags are only checked against the job.

A job with no ribbon or no EPCs skips that check. **Can't do a check?** starts the roll without it once you pick why. The database can't be skipped. The job's history keeps what was checked and what wasn't.

**Resume** and **Reopen** don't ask again.

### RFID calibration that worked {#calibration}

**Roll tracking** shows a box above the rolls with the last RFID calibration that passed for the job's inlay. Pick a printer on a roll to see that printer first.

1. Set the antenna and slide to what the box shows.
2. Run the calibration on the printer as usual. The box is a starting point, it doesn't replace the calibration.
3. Press **Record calibration** and pick **Passed** or **Did not pass**. Fill in the antenna, the slide position if the printer has one, the tag position and the name you saved the settings under.

Save the settings on the printer too, or they are lost when it is turned off.

If the box says **another label size**, the tag may sit in a different place. **Remove** takes back one recorded by mistake. A job with no inlay has no box.

Still not passing? Move the antenna slide and calibrate again. Never raise the RFID power yourself, call your Encoding Lead.

### Check a tag {#tag}

Found a loose label, or not sure which roll one came from? Press **Check a tag** at the top of any screen, then scan the tag or paste its EPC. You see its job, roll and label number. Nothing is changed.

- **Go to roll** opens the roll in Roll tracking. **Open job** opens the job, archived ones too.
- **Wrong filter value:** the serial is on that roll, but the tag was encoded with another filter. Check that BarTender has this job's data file.
- **Not made here:** no job has that serial.
- **What this EPC says** takes the number apart: filter value, company prefix, item number, UPC and serial. It works for a customer's own EPC too, and for case, pallet and asset tags. **Copy** puts it on the clipboard, to paste in an answer to the customer.
- **Not an EPC:** the reader sent the chip's own number (TID). Set it to send the EPC.

A GO2 tag shows its job but not its roll, because its numbers are random. If a job's data came from the customer's own file, a tag is found when that roll's numbers count up by one, or when it is the roll's first or last.

You can also type a job ticket.

### Print a packing list {#packing}

1. Open the job and choose **⋯ > Print packing list**, or press **Print packing list** in Roll tracking.
2. Keep **All rolls**, or pick **Partial shipment** and type the rolls, such as **1-5, 8**. The finished rolls are filled in.
3. Press **Print** and send the sheet along with the job.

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

### Closeout report {#closeout}

When you mark a job complete, its closeout report opens already written. Job Manager doesn't send it.

1. Read it and fix anything that isn't right.
2. Type the replacement labels and their serials, or press **None were replaced**. Job Manager doesn't know about replacements.
3. Press **Copy for email** and paste it into an email to Stacie.

A copy stays with the job. To see it again, open the job and press **Open report** under **Closeout report**. If labels or notes are added later, the job says the report may need sending again.

### Add labels to a job {#add-data}

Open the job, choose **⋯ > Add data**, type how many more labels and why, and check the preview.

If the job has no UPC and no data yet, choose **⋯ > Add data sheet**. It writes the customer's data file and makes the roll tracker. This works until a roll has been started.

### Look inside a data file {#look-inside}

Open the job, open **Files** and press the data file's name. You see its first and last rows, how many rows it has, its serials and when it was last saved.

Use this instead of opening the file in Excel, which can change it by accident. It only reads, and BarTender can keep the file open.

### Make an encoding certificate {#certificate}

A PDF the customer can file, with their PO, item, quantity, first and last EPC and chip. Our company name is not on it.

1. Open the job and choose **⋯ > Encoding certificate**. It is there once a roll is complete.
2. Read what it will say. It covers completed rolls only.
3. Check the chip. It comes from the inlay's name. Leave it blank to leave it out.
4. Press **Save PDF**. It goes to this PC's downloads.

The sample comes from the **Encoding** check on the Ready to run checklist. If none was checked, the certificate doesn't mention one.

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
- **New proof:** make the label. See [Make a proof](#help/guide/proof-builder). For many items on one label, see [Many proofs from one design](#help/guide/many-proofs).
- **Add PDF:** add a proof that was made somewhere else.

**Customer said yes?** Press **Mark approved**, then enter the date, who approved it and the email subject or ticket. New jobs with that UPC use the approved proof. Older versions stay in the history.

**Changes needed?** Press **Customer wants changes** and type or paste what they asked for, one change on each line. The next version opens with that list beside the label. Tick each line when it is done. **Make PDF** asks first if one is still open. To change a proof for another reason, press **Revise**.

A proof is good for two years. **Renewal required** means don't encode from it yet: ask your lead.

- **Follow-ups** lists the proofs to renew and the items with no proof. Click a line to set who is chasing it and when.
- **New PDFs** lists proofs saved in the customer folders by hand. File each one, or hide it. A signed copy approves the proof it belongs to.
- **Replaces another item:** when an item number changes, open the new proof and choose the old one. The old proof stays in use until the new one is approved. After that it takes no new version unless you undo that approval.

**Wrong proof on a job?** Open the job and press **Change proof**, then pick the right one. The old PDF moves to **Replaced** in the job's Proof folder. To change what is on the proof itself, press **Revise proof**. The job keeps the proof it has until the new version is approved, then offers it.

A job with no UPC can't find its proof by itself. Open the job, press **Choose proof** and pick it. The next job for the same customer and item code is offered the same one.

### Make a proof {#proof-builder}

1. On **Proofs**, press **New proof**, or **Make proof** on a job that has none.
2. **Label:** type the item, UPC and inlay. Pick a size and layout. Drag items to move them.
   The inlays on the stock list are offered. Pick **Show all inlays** for any other.
3. **Encoding:** pick the scheme and fill in what it asks for.
4. **Review and proof:** enter the customer and fix anything listed.
5. Press **Make PDF**, then send it to the customer.

When you change a proof the customer has seen, the list of what they asked for is beside the label. Ticks are saved with the draft. **Add a change** adds more lines, and ✕ takes one off. A line you leave open stays on the list for the next version. Nothing on the list is printed on the proof.

To change a text item's words, size, font, bold, italic or underline, double-click it, or click it and press **Aa**. The label is drawn in the **Print color** you choose, here and on the proof.

To use a Pantone color, choose **Add a Pantone color** under **Print color**. Type its number, the hex value from your Pantone guide or Pantone Connect, and the ribbon to print it with. Everyone can then pick it from the list. The label still prints in the ribbon's own color.

To change the size of the numbers under a barcode, click the barcode and press **Aa**. The box says the biggest size that fits. For bigger numbers, make the barcode bigger first. Empty the box to go back to the standard size.

Pick the **Rewind orientation** under **Encoding**: whether the print is on the outside or the inside of the roll, and which edge of the label comes off first. The proof shows a picture of the label coming off the roll that way.

**Inlay orientation** is 1, normal, unless you change it. Pick 2 to flip the inlay: its antenna is drawn upside down on the label and on the proof, and the proof says "Inlay Orientation: 2 (flipped)". Picking another inlay puts it back to 1.

Fill in **Print settings** to print them on the proof, under the other details.

Don't have a detail yet? Tick **Waiting on customer** and press **Save draft**. The PDF can be made once everything is filled in.

### Many proofs from one design {#many-proofs}

For a customer with many items on the same label. Make the label once, then get a proof for each item.

1. Open the label: **New proof**, or a proof that was made here.
2. Press **Many from this design**.
3. Copy the rows from Excel and paste them into any box. A header row (Item number, UPC, Size, Description, Inlay, Client item code, First serial) says which column is which.
4. Fix what is listed in red. Click a label's picture to see it bigger.
5. Where the wording doesn't fit, press **Edit layout**. Move, resize or shorten it, then press **Done, back to the list**.
6. Press **Make PDFs**. Each proof goes to **Working on**, waiting for approval.

Every row gets the same checks as a label you type. Rows with something in red are left out until you fix them. An item that already has a proof is left out too: change that one with **Revise**.

An empty size, description, inlay or first serial uses the design's, shown in gray. An empty item number or UPC stays empty, so the design's own is never printed on another item. Text on the label with the design's item number or UPC in it gets the row's. **Same on every proof** lists what doesn't change.

Text that is too big for a row's label is made smaller until it fits, and stays centered where the design has it. The row says so. A row is held only when that isn't enough. Edit its layout, or press **Use it as it is** when it looks right. **Edit layout** changes that label only. To change every label, close the window and change the design; your rows stay.

If a PDF can't be made, the label is kept as a draft. Press **Make PDFs** again to retry.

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
- **Why rolls stopped:** each month's stops by reason, with the time and damaged labels.
- **Serial numbers:** look up every range used for a UPC. Only the Encoding Lead reserves or records serials.
- **Overtime sign-up:** who is working each overtime shift, and why.

To sign up for overtime:

1. The lead adds the day in **Settings > Closed and overtime**: pick **Overtime**, the day, the shift and why it is needed.
2. Press **Sign up** on the shift, check your name and the reason, and press **Sign up** again.

Made a mistake? Press **Take off**. The record keeps both, and **Download the record** opens in Excel.

**Customer data sheets** is for a customer whose labels carry their own numbers instead of a UPC. Set the columns and the first serial once. New job then picks the sheet when you type that customer. It shows the saved prefix and the next label's numbers, so nothing is made up or typed again.

**Quality problems** is the log of what went wrong. See [Log a quality problem](#help/guide/quality).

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

### Tell everyone something {#notices}

A notice is one line at the top of every screen on every PC, such as "Use the new AXR1 rolls from today".

1. Open **Settings > Notices** and write the line.
2. Choose how long it shows, enter your name and press **Show on every screen**. It is on every open PC within 15 seconds.
3. The same page lists who pressed **Got it** and who hasn't. **Take down** removes the notice early.

**When you see a notice:** read it and press **Got it**. It then shrinks to one line and stays until its time is up, so the next person at that PC can read it too.

Got it counts for the name set on that PC. If that isn't you, press **Not (name)?** and enter yours.

Up to three notices can show at once. A notice can't be changed: take it down and write a new one, so nobody has pressed Got it on words they didn't read.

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
| Printers | Printer names for Roll tracking, labels between cleanings, and the checks before a roll starts |
| This PC | Your name and the daily question, the address and desktop icon, roll sheet printing, Open folder setup and the job list for when the app is down |
| Appearance | Themes |
| Encoder names | The names encoders pick in Roll tracking and New job |
| Notices | A line that shows at the top of every PC, and who has seen it |
| Who to ask | The people Who do I ask? shows, with their role, shift, phone and email |
| Stock list | Item codes with their label size and inlay |
| Inlays | Every inlay with its antenna drawing for proofs, and the label size it fits. Find one by name. The Inlay boxes offer the ones on the stock list; **Show in lists** offers another one too |
| Closed and overtime | Holidays and other days off, and weekends or closed days that a shift works. Pick Day shift, Night shift or both |
| Shared settings | Templates folder, default overage, when jobs archive and how large a job is before New job asks |
| Changes | Who changed a shared setting, when, and what it was before |
| Import old app | Bringing data over from the old app |

**Changes** covers Backups, Printers, Encoder names and Shared settings. **Put back** returns the old value for everyone, and is listed as a change too. For printers and encoder names only the newest change can be put back, so names added later aren't lost. The name is the one set on that PC. Stock list changes are in the activity list on **Jobs**.

**Who's on this PC today?** Each PC asks once a day. Press your name and it is filled in wherever the app needs one. Your theme, filters and list layout come with you to any PC. Your name shows at the top of every screen; press it to switch when someone else takes over. **Skip for today** leaves the name empty. It is not a login and has no password. On a PC only you use, tick **It's always me on this PC**, or turn the question off in **Settings > This PC**.
