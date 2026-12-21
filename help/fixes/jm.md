# Job Manager problems

Fixes for messages and problems in Job Manager itself. For printer, RFID and BarTender faults, start with WI-ENC-901 and the symptom table in WI-ENC-902.

Three rules from the work instructions apply here too: never edit data files, registry files or serial numbers by hand; one job per ticket; and if Job Manager asks you to confirm a start serial or flags a conflict, stop and get your Encoding Lead (WI-ENC-605).

### Jobs won't load or the screen says "no answer from the server" {#server}

**What you see.** "Couldn't load jobs: no answer from the server" with a **Retry** button, or the header says **Connecting…** and never changes.

**What it means.** This browser can't reach the Job Manager host PC. The jobs on screen may be out of date.

**Fix it**

1. Press **Retry**. A short network blip clears on its own.
2. Open another job list or reload the page (F5).
3. Ask someone at another PC whether Job Manager works for them.
   - Works for them: check this PC's network cable or Wi-Fi, then reload.
   - Down for everyone: the host PC is off, asleep or the app window was closed. Tell your Encoding Lead.
4. Don't create jobs or mark rolls on paper "to enter later" without telling your Encoding Lead. Write down what you did so it can be entered when the app is back.

**Still not fixed?** The Encoding Lead restarts the app on the host PC with `run.bat` (WI-ENC-606). Never run `new_install.bat` to fix this: it is only for a brand new install.

### Header says "Job folders not reachable" or "this PC only" {#job-folders}

**What you see.** The header shows **Job folders not reachable** or **Job folders: this PC only, not shared** in red.

**What it means.** The host PC can't reach the customer encoding folders on the shared drive (Z:). New jobs can't get their folder, data files and template copy until it's back.

**Fix it**

1. Don't create new jobs until the header shows **Job folders connected**.
2. On the host PC, open File Explorer and check that the shared drive opens.
3. If the drive asks for a password or shows a red X, reconnect it, then reload Job Manager.
4. If the share is down for everyone, call IT.

**Still not fixed?** "This PC only" means `z_drive_base` in `config.ini` isn't set to the share. That is an Encoding Lead fix (WI-ENC-606).

### Serial registry offline {#registry-offline}

**What you see.** The header shows **Serial registry offline**, or New job opens a **Serial registry offline** window asking you to confirm the start serial.

**What it means.** The serial registry on the share can't be reached. Job Manager still knows every range from its own database and the serial journal, but it won't hand out serials until someone confirms the start serial.

**Fix it**

1. Stop. Don't confirm a start serial yourself. Get your Encoding Lead.
2. Check the shared drive from the host PC, as in [Job folders not reachable](#help/jm/job-folders).
3. When the share is back, the header returns to normal. Any range given out while offline is written to the registry by itself.

**Still not fixed?** The Encoding Lead checks **Tools > Serial numbers** for conflicts afterwards. Never edit a file in `serial_registry` by hand.

### Serial conflict needs review {#serial-conflict}

**What you see.** A red note says one or more serial conflicts need review on the Tools page.

**What it means.** Two records claim overlapping serial numbers, usually after the registry was offline. Labels with those serials could be duplicates.

**Fix it**

1. Stop any job that uses the UPC in the conflict, and set its labels aside (Card B, section 11.3).
2. Call your Encoding Lead. Only the Encoding Lead resolves a conflict, in **Tools > Serial numbers**.
3. Fill in Card D (section 11.5) for any labels already printed in the affected range.

**Still not fixed?** Follow WI-ENC-801 to contain any finished labels that could carry a duplicate serial.

### Backup warning in the header {#backups}

**What you see.** A backup note in the header (for example backups on this PC only, overdue, or the last backup failed).

**What it means.** The app's database, serial registry and journal may not be safely copied to the share.

**Fix it**

1. Click the note. It opens **Settings > Backups**.
2. Read the warning at the top of that page. It says what is wrong in plain words.
3. If the backup folder is on the share and the share is reachable, press **Back up now**, then **Check the latest backup**.
4. Tell your Encoding Lead if the warning stays.

**Still not fixed?** Backups and restores belong to the Encoding Lead (WI-ENC-606 and `RESTORE.md`). A restore never moves serial numbers backwards.

### "Ticket already has a job" {#ticket-taken}

**What you see.** New job or Batch add says the ticket already has a job, or that this looks like the job that was just created.

**What it means.** Each ticket gets one job. The server refuses a second one, even if two people type it at the same time.

**Fix it**

1. Search the ticket number on the Jobs screen and open the job that already exists.
2. If it needs more labels, use **Add data** on that job (Encoding Lead).
3. To redo a job from scratch, the Encoding Lead cancels the old one first. Its serials are never reused.

### Template not found, or Master Templates not reachable {#template-missing}

**What you see.** "Template not found in Master Templates", "Master Templates folder not reachable", or the job was created with "Template not copied".

**Fix it**

1. Open **Templates** and press **Rescan folder**. A template added or renamed on disk shows up after a rescan.
2. Search for the customer or UPC. If the template isn't there, it hasn't been made or approved yet. Don't use a look-alike (Card B: an unknown template is a hard stop).
3. If the whole folder isn't reachable, check the shared drive, as in [Job folders not reachable](#help/jm/job-folders).
4. Once the template is there, open the job and press **Add template** in the job's files to copy it into the job's Print folder.

**Still not fixed?** New or changed templates go through WI-ENC-603.

### A job was created with warnings {#job-warnings}

**What you see.** Yellow notes at the top of the job's details, such as "Encoding database not written", "Checklist not written" or "Created while the serial registry was offline".

**What it means.** The job and its serial range were saved, but a file or copy step didn't finish. The note stays until it's dismissed.

**Fix it**

1. Read each note. It names the file that wasn't written.
2. For the checklist or QC sheet, press **Rewrite checklist** in the job's files.
3. For anything about the encoding database or serials, stop and get your Encoding Lead. Don't print from a data file that may be missing rows (WI-ENC-601).

### Can't start, complete or change a roll {#roll-refused}

**What you see.** One of these messages when you press a roll button:

| Message | Fix |
|---|---|
| This job is archived. Move it back to jobs before changing its rolls. | Open the job from **Archive** and move it back to jobs. |
| This job is cancelled. Reopen it before changing its rolls. | Ask your Encoding Lead. A cancelled job usually shouldn't run. |
| This roll is done. Reopen it before changing its printer. | Press **Reopen** on the roll, change it, then mark it **Complete** again. |

**Your name isn't in the Name list?** The Encoding Lead adds it in **Settings > Tablets and handhelds > Encoder names**.

**Remember.** At the end of a shift, mark unfinished rolls **Left in progress** with a note, and fill in Card C (WI-ENC-706 and section 11.4).

### Open folder doesn't open File Explorer {#open-folder}

**What you see.** **Open folder** copies a path instead of opening the folder, or says it only works on the host PC.

**What it means.** A browser can't open File Explorer by itself. Each PC needs a one-time setup.

**Fix it**

1. Go to **Settings > This PC** and press **Download setup for this PC**.
2. Run the downloaded file once. If Windows warns about it, choose **More info**, then **Run anyway**. No admin rights are needed.
3. Press **I've run the setup**.
4. The first time you click **Open folder**, the browser asks to open Job Manager links. Tick **Always allow**.

Until then, paste the copied path into File Explorer's address bar.

### Handheld scan shows red or nothing happens {#handheld-scan}

**What you see.** On the Zebra handheld's floor page, a scan turns red, shows the wrong thing, or nothing happens.

**What it means.** Red means the scan couldn't be used: the tag wasn't found, or two tags were read together. No button can act on the wrong roll, so nothing was changed.

**Fix it**

1. Move the handheld away from other rolls and scan one tag again.
2. Tap the gear icon and open **Scan test** to see what the Zebra sent. A 24-character EPC is a good read.
3. If Scan test shows nothing, the DataWedge profile is off. Check WI-ENC-509, or ask your Encoding Lead to check the profile (RFID input on, EPC memory bank only, Keystroke output with Enter).
4. A good EPC that still shows red may be from a job that isn't open, or a label that shouldn't be on this roll. Set the label aside and tell your Encoding Lead (Card B).

### Rewind page can't find a tag {#rewind-scan}

**What you see.** On the rewind tablet, a scanned tag doesn't jump to a roll.

**Fix it**

1. Check you picked the right job. If the tag belongs to a different job, the page says so and names that job.
2. Scan the tag again, alone, away from other rolls.
3. Check the scan reached the search box: Serial Magic must be running on the tablet and typing into the page.
4. A tag that doesn't match or doesn't read goes to your Encoding Lead (WI-ENC-706 step 3 and WI-ENC-707).
