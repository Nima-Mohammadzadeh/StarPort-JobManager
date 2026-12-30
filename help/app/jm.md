# Job Manager problems

Never edit data files or serial numbers by hand. If you're not sure, stop and call your Encoding Lead.

### Jobs won't load {#server}

1. Press **Retry**, or reload the page (F5).
2. If it's down for everyone, tell your Encoding Lead.
3. Work from the [copy of the job list](#help/jm/down-copy) until it's back.

### Working while the app is down {#down-copy}

Each PC keeps its own copy of the open jobs, with priority, rolls, record ranges and file paths. It is as new as the last time Job Manager was open on that PC.

1. Press **Open the copy** in the message at the top. If Job Manager is closed, open the bookmark to its **/downtime** page.
2. Read the top line first. It says when the copy was saved and how old it is.
3. Ask the others what they started or finished since then.
4. Press **Mark done** on each roll you finish. It is kept on this PC only: the others don't see it.
5. When the app is back, open it on this PC. It lists your rolls. Check them, then save them.

Use the browser you use Job Manager in. If you refreshed the copy and got an error page, open its address again.

If the host PC is off, folders and templates on Z: may not open. Working on paper? **Print this job** has a column for the name and time.

Rolls that can't be saved say why. Enter those in **Roll tracking**, then press **Remove**.

Don't make new jobs or serial numbers by hand. Wait for the app.

Make the bookmark on each PC now, while the app works. **Settings > This PC** has the address.

### Job folders not reachable {#job-folders}

Check that the shared drive opens on the host PC. Wait to create jobs until the header says **Job folders connected**.

### Serial registry offline {#registry-offline}

Stop. Don't confirm a start serial yourself. Call your Encoding Lead.

### Serial conflict {#serial-conflict}

Two jobs may have the same serials. Stop both jobs, set their labels aside and call your Encoding Lead.

The Lead checks it in **Tools > Serial numbers**. Never edit the serial files by hand.

### Backup warning {#backups}

Click the note in the header and read what it says. If it stays, tell your Encoding Lead.

### Update required {#update}

A new version of Job Manager is out. Keep working. Whoever looks after the host PC installs it:

1. Pick a time when nobody is adding jobs. Everyone is disconnected for a few minutes.
2. On the host PC, click **Update now** in the alert, or open **update.bat** in the Job Manager folder. Answer **Y** in its window. From another PC, type the update password in the alert, if one has been set. It closes Job Manager once saves have finished. On 3.12.0 or older, close the Job Manager window when it asks.
3. When your page says Job Manager was updated, click **Reload**.

If the new version causes trouble, **revert.bat** goes back to the one before.

### Can't find a job {#job-missing}

1. Clear the search box and set **Status** to **All**.
2. Search by ticket number only.
3. Look in **Archive**.

Still missing? Check with whoever enters tickets before you make a new job.

### Ticket already has a job {#ticket-taken}

Each ticket gets one job. Open the job that's there. If it needs more labels, ask your Encoding Lead about [Add data](#help/guide/add-data).

### Item code isn't on the stock list {#item-code}

1. Check the code for a typo.
2. If it's right, press **+ Add to stock list**. Leave the size and inlay blank if you don't know them.
3. Type the label size and inlay on the job yourself.

### Job created with warnings {#job-warnings}

Read each yellow note. For a checklist, press **Rewrite checklist**. For anything about data or serials, call your Encoding Lead.

### Wrong details on a job {#wrong-details}

Open the job and press **Edit**. The job folder keeps its first name.

Changed by mistake? Open the job's **History**. It shows what each detail was before, who changed it and when. **Put back** returns the old value. It is only there while nobody has changed that detail again.

The UPC and quantities can't change, because the serials are already taken. If one is wrong, don't print. Call your Encoding Lead.

### Job made by mistake {#made-by-mistake}

Don't print from it. Tell your Encoding Lead, who can cancel it. Its serials are never used again.

### Job can't start yet {#cant-start}

Some [Ready to run](#help/guide/ready) checks are still open. The window lists them. Close each one, then start the job or roll again.

Can't close one? Press **Hold for this**, so everyone knows what the job is waiting on.

### Sample EPC is not in this job {#sample-epc}

1. Read the last 5 characters of the sample's EPC again. They are 0 to 9 and A to F.
2. Check that BarTender is using this job's data file.
3. Print a new sample and check it.

Still refused? Don't run the job. Set the samples aside and call your Encoding Lead.

### Data file doesn't match the proof {#data-proof}

The app reads every row of the job's data file and compares it with the approved proof: UPC, filter, company prefix, first and last tag. If anything is different, the job details say so, and starting the job or a roll shows it first.

1. Press **See the difference**. The lines marked **Different** are the ones to look at.
2. Don't print. Call your Encoding Lead.
3. Only if the data really is right, enter your name and press **The data is right**. If you were starting the job, the button says **Data is right, start the job**.

Your name goes in the job's activity. If the file or the proof changes, the app asks again.

**Not compared** beside the first and last tag is normal on a repeat order. Serials are never used twice, so a new order goes on after the last one.

This only works for proofs made in the proof builder. Any other proof is only a PDF, which the app can't read. The Proof section in the job details then says **Data not compared with the proof**, so compare them by eye.

If it says the file can't be read, close it in Excel and open the job again.

### Job is on hold {#on-hold}

Read the reason and who it's waiting on. Press **Go back** unless you know it's sorted out. **Start anyway** starts the roll, but the job stays on hold until someone presses **Resume job**.

### No approved proof was found {#proof-missing}

1. Search the UPC on **Proofs**.
2. If it's with the customer, wait for the approval. If there is none, press **Make proof** on **Proofs**.
3. Once it's approved, press **Find proof** in the job's Ready to run checklist.

Don't run a job from a proof that isn't approved.

### Can't make the proof PDF {#proof-pdf}

The reason is next to **Make PDF**.

- **Waiting on the customer:** fill in the missing detail and untick **Waiting on customer**.
- **Things to fix:** open **Review and proof** and click each line.
- **Placeholder:** the UPC or another value on the label is only an example. Type the real one.

### Proof PDF can't be read {#proof-file}

Check that the shared drive opens on the host PC, then open the proof again. If the file was moved or deleted, tell your Encoding Lead.

### Template not found {#template-missing}

1. On **Templates**, press **Rescan folder** and search again.
2. Found it? Open the job and press **Add template** under **Files**.
3. Not there? Don't use one that looks close. Tell your Encoding Lead.

### First tag doesn't match the roll {#first-tag}

1. **It's on another roll:** check the record numbers in BarTender against the ones on the roll.
2. **It's not in this job, or it's from another job:** check that BarTender has this job's data file open.
3. Print a new first label and scan it.

Still refused? Don't start the roll. Set the labels aside and call your Encoding Lead.

### Data file was changed {#data-file-changed}

A data file can lose zeros or get different EPCs when it is opened in Excel and saved. The app keeps a copy of each file as it was made, in **Original data** in the job folder. If the file is different when you press **Start** or **Resume**, the roll doesn't start and the window shows what changed. Saving the file again without changing anything is fine.

1. Don't print from the file.
2. Close it in Excel and BarTender.
3. Press **Make it again**. You get the same file with the same serials. No new serials are taken. The changed file moves to **Changed data** in the job folder.
4. Open the file again in BarTender, then press **Start**.

If the roll tracker was made from a customer's file, choose **Put the old file back**, or **Use the changed file** if the new one is right. Your name goes in the job's history. The roll tracker still shows the old EPCs, so check them first.

Jobs made before this check was added have no saved copy, so their files aren't checked. Neither is a file you put in the Data folder yourself, until you build the roll tracker from it in Tools.

### Start or Complete is greyed out on a roll {#roll-needs-name}

Pick the printer and your name on the roll, then press the button again.

Not on the list? Your Encoding Lead adds printers and names in **Settings**.

### A roll can't be changed {#roll-refused}

- **Job is archived:** open it from **Archive** and press **Move back to jobs**.
- **Job is cancelled:** don't run it. Ask your Encoding Lead.
- **Roll is done:** press **Reopen** on the roll first. Ask your Encoding Lead before you do.

### Printer or PC stopped in the middle of a roll {#mid-roll}

1. Don't send the job to the printer again.
2. Find the last good label and write down its EPC.
3. Press **Problem** on the roll, pick **Job stopped in the middle** and follow the steps. Type that EPC under the printer's message.
4. Press **Stop roll** and get your Encoding Lead, who says where to start again.

### Roll sheet didn't print {#roll-sheet}

Open the job and choose **⋯ > Print roll sheet**.

To have it print by itself, see **Settings > This PC**.

### Open folder doesn't work {#open-folder}

Each PC needs a one-time setup.

1. Go to **Settings > This PC** and press **Download setup for this PC**.
2. Run the file, then press **I've run the setup**.

Until then, **Open folder** copies the path. Paste it into File Explorer.
