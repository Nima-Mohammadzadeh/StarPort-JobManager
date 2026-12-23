# Job Manager problems

Never edit data files or serial numbers by hand. If you're not sure, stop and call your Encoding Lead.

### Jobs won't load {#server}

1. Press **Retry**, or reload the page (F5).
2. If it's down for everyone, tell your Encoding Lead.

### Job folders not reachable {#job-folders}

Check that the shared drive opens on the host PC. Wait to create jobs until the header says **Job folders connected**.

### Serial registry offline {#registry-offline}

Stop. Don't confirm a start serial yourself. Call your Encoding Lead.

### Serial conflict {#serial-conflict}

Two jobs may have the same serials. Stop both jobs, set their labels aside and call your Encoding Lead.

The Lead checks it in **Tools > Serial numbers**. Never edit the serial files by hand.

### Backup warning {#backups}

Click the note in the header and read what it says. If it stays, tell your Encoding Lead.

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
3. Open the roll, press **In progress** and put that EPC in the note.
4. Call your Encoding Lead, who says where to start again.

### Roll sheet didn't print {#roll-sheet}

Open the job and choose **⋯ > Print roll sheet**.

To have it print by itself, see **Settings > This PC**.

### Open folder doesn't work {#open-folder}

Each PC needs a one-time setup.

1. Go to **Settings > This PC** and press **Download setup for this PC**.
2. Run the file, then press **I've run the setup**.

Until then, **Open folder** copies the path. Paste it into File Explorer.

### Handheld scan is red {#handheld-scan}

Scan one tag again, away from other rolls. If it's still red, set the label aside and tell your Encoding Lead.

### Rewind page can't find a tag {#rewind-scan}

Check you picked the right job, then scan the tag again on its own.

Red card while rewinding a roll? See what each [colour and message](#help/guide/rewind-colours) means. If the label doesn't belong on the roll, set it aside and tell your Encoding Lead.

Grey **Not checked**? Check the Wi-Fi, then scan again. If the roll allows marking, you can mark it bad and it is checked later.

### Rewind mark won't send {#rewind-mark}

- **Not sent yet:** get the device back on the Wi-Fi and leave the page open. It sends by itself.
- **Not saved:** read the reason on the line, press **Dismiss**, then scan and mark the label again.
- **Finish** greyed out: the reason is above it. It waits for marks that are still being sent or removed.

### Reprint says Failed {#reprint-failed}

Read the reason on the request.

- **Close …, then Retry:** close that file on whichever PC has it open.
- **Can't reach** or **Can't open** a folder: check that the shared drive opens on the host PC.
- **Formulas that were never calculated:** open the data file it names in Excel and save it.
- Anything else about the data files: don't edit them. Call your Encoding Lead.

Then press **Retry**.

### Tablet or handheld lost the page {#lost-page}

Scan the QR sign again and add the page to the home screen.
