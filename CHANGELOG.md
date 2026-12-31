# Changelog

Versions follow `MAJOR.MINOR.PATCH`:
- **MAJOR**: a breaking change (data format, config, or a workflow operators must relearn)
- **MINOR**: new features, backwards compatible
- **PATCH**: bug fixes or hardening only

`APP_VERSION` in `app.py` is the source of truth. `VERSION`, the README title and this file must match it
(`tests/test_version.py` checks this).

Each pull request adds its lines under **Unreleased**. Releasing moves them under a new version heading,
bumps the version, and tags the merge commit `vX.Y.Z`.

## [Unreleased]

### Added
- Proofs: **Many from this design** makes a proof for each item from one label. Paste item numbers, UPCs and sizes from Excel. Every row gets the same checks as a label you type, and shows its own picture before the PDFs are made. Text that is too big for a label is made smaller and stays centered. A label whose wording still doesn't fit waits until you edit its layout or say it is right.
- Proof builder: pick the rewind orientation (print on the outside or inside of the roll, and which edge comes off first). The proof shows a picture of the customer's own label coming off the roll.
- Proof builder: set the size of the numbers under a barcode. Click the barcode and press **Aa**. The bars keep their width.
- Proofs: a large, very faint "RFID" (5%) in the middle of the proof page, behind everything else. It is on the proof only, not on the label.
- Proofs: **Customer wants changes** on a proof keeps a list of what the customer asked for. Type or paste it, one change on each line. It opens the next version with the list beside the label, to tick off as you go. **Make PDF** asks first if a line is still open, and that line stays on the list for the next version. The proof's details show what was asked for and which version it was done in. The list is never printed on the proof.
- Jobs: **Change proof** in a job swaps its proof for another one, and moves the old PDF to Replaced in the job's Proof folder so it isn't used by mistake. **Revise proof** opens the job's proof in the builder to change what is on it.
- Roll tracking: jobs with more than one data file show a Database box. It says which file each printer should have loaded, when the next change comes, and has a Report a problem button.
- Starting, moving or resuming a roll asks for the right data file when that printer had something else last. A roll that runs over into the next file asks before it can be completed.
- Roll tracking: Stop asks why the roll stopped (ribbon, jam, bad tags, wrong data, end of day or other), with an optional count of damaged labels. Both show in the stopped roll's details and history.
- Tools: Why rolls stopped adds up each month's stops by reason, with the time lost and labels damaged.
- Printer line-up: a new screen with a column for each printer, showing what is running and which rolls come next. Drag a job, or one roll, to a printer or to a new place in line. Move does the same without dragging.
- Roll tracking: a lined-up roll has its printer already picked, and finishing a roll says what is next on that printer.
- Roll tracking: starting a roll asks for the ribbon and the first tag. Scan the tag, or type the last 5 of its EPC; a tag from another roll or job is refused. A check that can't be done is skipped with a reason. The job's history keeps what was checked.
- Roll tracking: the data file is part of the same start window, between the ribbon and the first tag. It can't be skipped.
- Settings, Printers: a switch to turn the roll start checks off.
- Printer line-up: each printer's column counts the labels and label jams since it was cleaned, and says when cleaning is close or due. Cleaned records who did it; Undo takes it back the same day.
- Settings, Printers: how many labels a printer runs between cleanings. It starts at 250,000, and 0 turns it off.
- New job: once five finished jobs of the same material and label size have every stop's damaged labels counted, a line under Overage % says what they lost and suggests an overage. You still choose the number.
- Roll tracking: Start and Resume check that the roll's data file is still the one Job Manager made. If someone changed it, for example by saving it in Excel, the roll doesn't start and a window shows what is different.
- Make it again brings the file back with the same serials. No new serials are taken, and the changed file is kept in Changed data in the job folder.
- A customer's file is checked the same way once the roll tracker is made from it. You can put the old file back or use the changed one.
- Roll tracking: Problem on a running roll asks what you see at the printer, such as VOID, faint print or nothing printing, and gives the first checks from the work instructions one at a time. It says when to stop and get the Encoding Lead.
- A roll stopped for the Encoding Lead shows at the top of the job. It can't be resumed or completed until someone says what fixed it and who approved. What was tried is kept in the roll's details and the job's history.
- Why rolls stopped: Printer problem is a new reason.
- Each new job keeps a copy of its data files in Original data in the job folder. Jobs made before this update have no copy and start as before.
- Roll tracking: a box above the rolls shows the last RFID calibration that passed for the job's inlay on each printer: antenna, slide position, tag position and the name the settings were saved under. **Record calibration** saves a new one. You still run the calibration.
- **Find ticket** at the top of every screen, or Ctrl+K: type or scan a ticket, then open the job, go to a roll, put it on hold, resume it or print its roll sheet. Typing `40133 4` goes to roll 4.
- Check a tag, at the top of every screen: scan or paste an EPC to see its job, roll and label number, then go to the roll. It also says when a tag has the wrong filter value or was not made here.
- Check a tag: "What this EPC says" takes any EPC apart, a customer's own too: filter value, company prefix, item number, UPC and serial, with a Copy button.
- One page per customer. Click a customer's name in the jobs list, Archive, Proofs, Roll tracking or an open job to see their open and past jobs, proofs, templates and data sheet together. Proofs to renew or still to be approved come first.
- New job and Batch add ask before making a job when the same customer, PO and item are already on another ticket. The question shows the earlier job and opens it. No serials are taken until someone says it's a new order. Blank POs and cancelled jobs are never asked about.
- Job details: a job whose PO has other jobs shows them all under "Jobs on PO", with how many jobs and labels are done, what is on hold and the latest due date. Click one to open it. Finished and archived jobs count, cancelled ones don't. Only the same customer's jobs are shown.
- One name per customer, in Tools, Customer names. It lists customer names that look like the same company and you pick the one to use. New job, search and the customer lists use it from then on. You can also join two names yourself, and undo any of it.
- Jobs: press a data file under Files to look inside it: its first and last rows, how many rows it has and its serials. It only reads, so there is no need to open the file in Excel. **Download a copy** is in the same window.
- New job and Batch add ask before creating a job of more than 500,000 labels, overage included. Change the number in Settings, then Shared settings.
- Print packing list, on the job and in Roll tracking: a sheet for the customer that goes with the job, listing its rolls with labels, first and last serial and EPC, and totals. It looks like the Quality Control sheet.
- Packing list: choose Partial shipment to list only some rolls. The sheet says it is partial, and how many of the job's rolls it covers.
- Calendar: a new screen with the week's jobs on the day they are due, and how many labels fall on each day. Drag a job to another day to change its due date, or press Move. Undo puts it back. Late jobs and jobs with no due date are on the left.
- Jobs: saved views. Save view keeps a search, status and grouping as a tab over the jobs list, on that PC.
- Jobs: tick several jobs, then print their roll sheets, add them to priority, put them on hold or change their due date together.
- Jobs: a Due this week choice under Status, for open jobs due in the next 7 days.
- Settings: a Closed and overtime list, for Day shift, Night shift or both. Closed is for holidays and other days off. Overtime is for a weekend or closed day that a shift works. It starts empty.
- Tools: Overtime sign-up. Each overtime day has a reason, and people sign up for a shift with their name and why they are working. The record keeps who signed up, who was taken off and when, and downloads for Excel.
- New job and Edit job: a due date on a closed day gets a warning with the last working day before it. Use that day or keep the date. Batch add shows the same warning on the row. When only one shift is closed it says which one, and the day still counts as a working day. An overtime day can be the day it offers.
- Jobs: Match schedule compares a schedule saved from Radius with the jobs here. It shows tickets with no job yet, quantities that differ and due dates that moved, with a button to open New job filled in, add the missing labels or use the new date. You say once which column is which.
- Ready to run: **Compare** shows the job's template next to its approved proof, and **They match** closes the Template check. A job that has a proof and a template with a picture can't start until someone has compared them. It asks again when the template or the proof changes.
- The same window warns when the template was changed after it was copied into the job, when there is a newer file for the label, or when the template's name has another UPC or size than the job.
- Jobs say **First run** when the item was not found in Job Manager for that customer, and **Changed since last time** when its size, inlay or proof is not what it was on the last job.
- Ready to run: those jobs get one more check, **First label**. Someone other than the person who printed the sample looks at it, and their name is saved. When someone works alone, QA looks at it: press **QA checked it**. It asks again when the size, inlay or proof changes. New jobs that haven't started yet get it too. Settings has a switch to turn it off.
- Needs attention lists open jobs whose template was replaced after it was copied into the job. **Use new one** swaps in the new template and keeps the old copy in the job, under Files. The job and the template's own page show it too.
- A job that has started is only warned, never swapped. If someone edited the job's copy by hand, the app says so and asks first. **Keep this copy** hides the warning until the template changes again.
- Training: a new screen with each person on the encoding team, the nine hands-on sign-offs from the work instructions, who signed each one and when. New hires see what is left to learn.
- Training: when a work instruction changes, send it to everyone to read and sign. A line at the top of the screen stays until the person named on that PC has signed, and you see who hasn't.
- Quality problems: log what went wrong on a job, with photos, the rolls and serials affected, the cause, the fix and who follows up by when. The list is in Tools, Quality problems. You can also log one from a job's details or from a roll's notes.
- New job shows what went wrong last time with the same UPC, customer or item code, and what to check first. So do the job's details and Roll tracking.
- Needs attention lists a quality problem when its follow-up date comes, or when nobody is following it up.
- Jobs: when nobody has used a PC for an hour or more, the screen shows what others changed since then: new jobs, holds, moved due dates and finished jobs. Click a ticket to open it, or **Clear all**. Each PC keeps its own list.
- Jobs: a job has a History section, also in Roll tracking. An edit shows the old and new value of each detail with the name and time, and **Put back** returns the old value. It goes through the same checks as Edit. Quantity and labels per roll are only shown. Edits made before this update don't have their old values.
- Activity: an edit says what changed, such as "Due date Jan 8 to Jan 15".
- Job details and Roll tracking say who else has the job open or is editing it, by the name set on their PC. It is only a warning: nobody is locked out. It goes away when they close the job, or within 2 minutes if their PC drops off.
- Edit job: if someone else saves the job while you are typing, the window shows what they changed before you can save. Boxes you didn't touch take their change. For a box you both changed, you choose.
- Jobs: ask one person a question about a job or a roll. Type it where notes go, press Ask someone and pick a name. It stays in Needs attention until it is answered, on top for that person. The answer goes back to whoever asked and stays on the job.
- Settings, Changes: who changed a shared setting, when, and what it was before, with **Put back** to return the old value. A PC with no name set asks for one before it saves.
- A notice on every screen: write one line in Settings > Notices and it shows at the top of every PC until the time you choose. Each person presses Got it, and you see who has and who hasn't.
- Encoding certificate, in the job's ⋯ menu once a roll is complete: a one-page PDF for the customer with their PO, item, quantity, first and last EPC and chip. Our company name is not on it.
- The certificate mentions a checked sample only when the job's Ready to run checklist has one, and says it was one label. If there is none, you are told before you save it. Rolls that aren't complete are left out, and it says so.
- Jobs, Priority: **Run together** shows open jobs that use the same ribbon, label size and inlay. **Put together** places them next to each other in the list. A job never goes behind one that is due later.
- A copy of the job list for when the app is down. While Job Manager is open on a PC, its browser keeps the open jobs, their priority, rolls and file paths, newest every two minutes. It opens and prints with the host PC off, and says how old it is.
- On that copy, mark the rolls you finish. They are kept on that PC. When Job Manager is back it shows them for a check, then saves them as done with your name and the time.
- When Job Manager stops answering, the screens offer that copy. Settings, This PC has its address to bookmark.
- Closeout report: when a job is completed, its report opens already written, with the customer PO, ticket, start and stop numbers, added labels and notes. Read it, fix anything and press Copy for email. A copy is kept with the job, and the job says so if something changes after that.
- Whole job in one PDF, in the job's ⋯ menu: the proof and its approval, the checks, every roll with its times, names and printer, serial ranges, holds, notes and every change, with the proof itself at the end. It is marked internal. Where something was never recorded, it says so.
- The same window makes a customer copy: the order, approved proof, sample check and complete rolls. It leaves out our company name, names, printers, notes and changes, and tells you first if the proof or a roll is left out.
- Who is on what: a new screen with who works on each printer, on rewind and as shift lead, for each Day and Night shift. Drag a name to a place, or press Pick. Your own places come first on your PC, a printer with nobody on it stands out, and it warns when someone isn't signed off in Training for that work. It never stops anyone.
- Who is on what: **Same as** copies the last plan for that shift, and **Shift times** sets when each shift starts for everyone.
- Job details and Roll tracking: the app reads every row of the job's data file and compares it with the approved proof (UPC, filter, company prefix, first and last tag). If they differ, you see both side by side before the job or a roll starts. It works for proofs made in the proof builder; for any other proof the job says the data was not compared.
- Who do I ask? Pick what it is about (proof, quality, schedule, printer or encoding, customer or order) and see who to go to first and who comes next, for the day or night shift. Copy message puts the job's details in a message for that person. The app sends nothing.
- Settings, Who to ask: the people it shows, with their role, shift, phone and email. The list starts empty.
- Where is my order? A look-only page at `/orders` for Customer Service, Scheduling and Sales: type a PO, ticket or customer and see where it is, how many rolls are done, and why it is on hold. Copy its address in Tools > Where is my order?
- Tools: Customer items. Import a customer's items from Excel or CSV: UPC, description, label size, inlay, item code, template and proof. You say which column is which, and see what will change before it is saved.
- New job: pick an item from the customer's list and it fills in, even the first time it runs. A UPC that isn't on their list gets a warning, here and in Batch add. Customers without a list work as before.
- Job Manager has its own window on the host PC instead of a command window: whether it is running, the address for other PCs, and buttons to open, stop, restart and update it. `run.bat` opens it. Stopping lets saves finish first. Closing the window can leave Job Manager running.
- A Job Manager icon on the desktop. The host PC gets it by itself the first time the Job Manager window opens, and it starts the app. Other PCs get it with **Put the icon on this PC's desktop** in Settings > This PC.
- **Who's on this PC today?** Each PC asks once a day. That name is filled in for the day, shows at the top with a press to switch, and brings the person's own theme, filters and list layout, on any PC. It can be skipped, or turned off in Settings > This PC on a PC only one person uses.
- A logo, on the window, the browser tab, the side menu and the desktop shortcuts.
- One address that stays the same: `http://<host PC name>:5050` keeps working when the host PC's IP address changes. The Job Manager window shows it, and Settings > This PC shows it with a check that it opens on that PC.
- `config.ini` `[server]` `address` for a name IT gives the app. Blank uses the host PC's name.

### Changed
- Proof builder: text made bigger or smaller on the label grows from its middle, so centered text stays centered.
- Proof builder: the rewind box under Print settings is now a list under Encoding. A rewind already typed as words, such as "Out, top first", is kept. Anything else, such as a position number, has to be picked again.
- The Inlay boxes offer the inlays on the stock list. Every other inlay stays saved: type its name, pick **Show all inlays** in the proof builder, or press **Show in lists** in Settings, Inlays to offer it to everyone. Jobs and proofs that use one keep it.
- Proof builder: size S starts with inlay EOS-430-M730, the one on the stock list, instead of EOS-430.
- Settings, Inlays: adding an inlay that is already listed under another spelling says so.
- The first start after this update upgrades the database to version 19 and saves a copy of it first. 4.3.0 and older can't open the upgraded database.
- The first start after this update upgrades the database to version 19 and saves a copy of it first. 4.2.0 and older can't open the upgraded database.
- Jobs list grouped by customer: the name opens the customer's page. The arrow and the rest of the bar still fold the group.
- Needs attention: jobs due around a closed day show before it, and closed days don't count in how long a job has been on hold.
- Adding a template to a job no longer overwrites a different file with the same name. The old one is kept in the Print folder, under _Previous versions.
- Templates: the page opens as a short list with every template closed. Click one to open its picture, details and buttons right under it, and click it again to close it. **Previews** still shows the pictures as cards.
- Settings: saving sends only what you changed on that PC, so it no longer overwrites a setting someone else changed while your screen was open.
- The desktop shortcut setup uses that address when it opens on the PC, and otherwise the address in use. Shortcuts made before keep the old address until the setup is run again.

### Fixed
- Settings, Inlays: the inlays that 4.2.0 listed twice, turned the other way or under a second name, are listed once. One that a job, a proof or the stock list uses stays, and so does one you changed. AD SONIC M830 has its drawing.
- The Inlay boxes offer each inlay once, however it was typed on a job.
- Roll tracking: opening a job during a background refresh could switch back to the job before it.
- Batch add: a row that wasn't created keeps its red note saying why. The note disappeared right away for anything but a repeated ticket.
- Roll tracker from data file: a spreadsheet that gives the wrong size for its own sheet is read to the end. Before, rows past that size were left out.
- A UPC scanned into Quantity is refused in New job, Batch add, Add data and Tools, before any serials are taken. One job can have at most 9,999,999 labels.
- Batch add: the reason a row was not created stays on the row.

## [4.3.0] - 2026-12-29

### Added
- Proof builder: choose the inlay orientation, 1 (normal) or 2 (flipped). A flipped inlay is drawn upside down on the label and on the proof, and the proof names it instead of saying the orientation may vary.

### Changed
- Proof builder: the inlay behind the print is fainter, on the label and on the proof.

## [4.2.1] - 2026-12-29

### Changed
- Pages and lists are sent compressed, so they load faster on other PCs. The Jobs page goes from about 620 KB to 170 KB.

### Fixed
- Priority list: deleting a job that is on the list closes the gap it left, so the numbers no longer skip.
- Priority list: a new order that can't be read is refused, and jobs left out of one keep their place in line.
- Templates: a rename is saved even when an older version in `_Previous versions` can't be renamed, and the app says how many stayed under the old name. Before, the file was renamed but the app lost track of it until the next rescan.
- New job: a template or number the app can't read is refused before the job number, folder and serials are taken.
- Edit job, Priority list, Batch add and Tools: a value of the wrong kind gets a plain message instead of "Server error".

## [4.2.0] - 2026-12-29

### Added
- Templates: pictures also come from the Template Pictures folder. BarTender on the host PC can also make missing ones. That is off until you switch it on in Settings.
- Proof builder: the label is drawn in the print color, on screen and on the proof. A color other than black is also named in the proof's details.
- Proof builder: pick the print color by Pantone number from a list your team fills in, with its screen color and the ribbon to print it with. The label is drawn in that color and the proof names it.
- Proof builder: print settings (font, print method, speed, darkness, rewind, human readable). They print on the proof when filled in, and show in the proof's details.
- Proofs: a proof can replace another item's proof when an item number changes. The old one is superseded when the new one is approved, and undoing the approval brings it back. A replaced proof takes no new version until then.
- Proofs: opening a proof warns when its PDF was changed after it was filed. The Proofs screen won't print a changed PDF.
- Proofs: search by job number or ticket number. It finds that customer's proof.
- Settings, Inlays has 273 more inlays with their antenna drawings, from Alien, Avery, BoingTech, BeonTag, Hana, Identiv, Laxcen, SML, Tageos and others, and a box to find one by name. Inlays already on the list keep their name, size and drawing.
- The Inlay boxes on jobs, proofs and the stock list offer every inlay on that list. The ones already used on jobs or in the stock list come first.

### Changed
- Templates: the page opens on pictures, newest first, and each card says when the file was last changed. The list view has a Last modified column. Customers on the left have initials and when they were last updated. The Folders switch only shows when templates are kept in folders.
- Proofs are always one page. Passwords, print settings and notes print under the other details instead of on a second page.
- The first start after this update upgrades the database to version 18 and saves a copy of it first. 4.1.0 and older can't open the upgraded database.

### Fixed
- Templates: the customer list reads the team's naming, Customer_UPC_LabelSize and Customer_NoUPC_LabelSize. Before, almost every template was listed under Other, and a job's saved copy (JOB-0104 - ...) showed as its own customer. Names that follow no pattern go by a known customer name at the start, or by the jobs that used the file or its UPC.
- New job and Batch add: files named Customer_UPC_LabelSize now count as versions of the same label as older "Customer - UPC" files, so the newest one is picked.

## [4.1.0] - 2026-12-29

### Added
- New job, Batch add and the Encoding database tool: choose the EPC filter value, 0 to 7. It stays on 1 (item sold at checkout) unless changed. Use 2 for a full case. Added data, rebuilt files, the sample check, the roll sheet and the checklist follow the job's value.
- UPC boxes also take a 14-digit GTIN, the number on a case label. Its data file, rolls and serial numbers work like a UPC's, with a serial series of its own.
- Proof builder: choose the filter value for UPC labels. A proof started from a job uses the job's value.

### Removed
- The `seed_serials` tool in the `tools` folder, which recorded serials used before Job Manager. To record them now, use Tools, then Serial numbers.

## [4.0.0] - 2026-12-29

### Changed
- Settings: Tablets and handhelds is now Encoder names. The names are kept.

### Removed
- The rewind page for tablets and the floor page for Zebra handhelds, with their QR signs, settings and Help. Start, pause and complete rolls in Roll tracking.

## [3.21.0] - 2026-12-28

### Changed
- Big screens (1600px wide and up), such as the host PC, show the app at 110%.

## [3.20.0] - 2026-12-28

### Added
- Other PCs can start an update from the Update required alert with a password, set in `config.ini` on the host PC.

## [3.19.0] - 2026-12-28

### Added
- Proofs: a two-year renewal check. An approved proof whose artwork or approval is over two years old shows Renewal required, one with 90 days left shows its renew by date, and one with no approval date shows Approval not documented. The Archive has a Renewal filter, and the proof says what to do.
- Proofs: Record approval writes down the date a customer approved an imported proof. It doesn't renew a proof that is over two years old.
- Proofs: a Follow-ups tab lists what needs chasing, most urgent first, each with a status, owner, next date and note. Track items adds something a customer orders that has no proof yet, one at a time or from a CSV file.
- Proofs: Reports for follow-ups, follow-up history, artwork age and what is missing, as CSV files.
- Proofs: a New PDFs tab lists proof PDFs found in the customer folders that are not on the Proofs screen, checked every 30 minutes (Settings can switch it off). File one as a new proof or a new version, or hide it. A signed copy that comes back can approve its proof. A Word file with no PDF is flagged.
- New job: a Proof line shows whether the proof is approved, waiting for the customer, a draft or missing before the job is made.
- Jobs with no UPC can have a proof. Choose proof picks one from the Proofs screen, and Job Manager offers it again for the next job with that customer and item code.
- Job pane: a Proof section to open, build, choose or get the job's proof. Print proof is in the ⋯ menu.
- Proof builder: a proof started from a job shows the picture of the job's BarTender template beside the label, when the template has one.
- Proof builder: kill and access passwords, and a Permanently unlocked choice. Passwords print on a second page of the proof when filled in, and show in the proof's details.
- Proof builder: the notes can be shown on the proof's second page.
- Proof builder: change the words, size, font, bold, italic and underline of a text item on the label. Double-click it, or click it and press Aa.
- Proof builder: the Bogle fonts come with Job Manager, so Bogle, Bogle Bold and Bogle Black are always offered, and a new label starts in Bogle. Italic text in Bogle uses Bogle's own italic.

### Changed
- Ready to run: a job with no UPC and no proof now shows an open Proof line. Choose its proof, or close it with No proof needed.
- The first start after this update upgrades the database to version 15 and saves a copy of it first. 3.18.0 and older can't open the upgraded database.

## [3.18.0] - 2026-12-28

### Added
- **Update now** button in the Update required alert, on the host PC. It opens the same window as `update.bat`.

### Changed
- When the updater refuses a git copy, it now says how to fix it.

## [3.17.0] - 2026-12-27

### Added
- Jobs screen: when someone else changes something while you have a window open or are typing, a note slides into the bottom-right corner and leaves by itself. It never takes clicks or the cursor.

### Fixed
- Priority: adding a ticket said "No open job with that ticket" when a search was typed and the job wasn't in the results.
- A change made while a window was open could stay off your screen until the next change. It now shows when you close the window.
- Jobs: a slow answer to an earlier search could replace the results of a newer one.

## [3.16.0] - 2026-12-26

### Added
- Roll tracking: a progress bar for the whole job with labels left, and on wide windows each roll's latest note and when it was started or stopped.
- Jobs and Roll tracking: changes made by someone else glow briefly, and buttons show when they are saving.

### Changed
- Jobs: the table is easier to read, with rounded corners, clearer rows and tighter columns.
- Roll tracking: Start, Stop, Resume, Complete and Reopen are all on the roll's own row, beside its printer and name. **Stop** replaces the "In progress" button and asks where the roll stopped.
- Roll tracking: click a roll to open its details right under it, instead of in a panel on the right. One roll is open at a time, and a half-typed note is kept for each roll.
- Roll tracking: completing a roll fills in the same printer on the next waiting roll.
- Roll tracking: the job list shows shorter cards with the ticket beside the customer, and how late a job is.
- History says "resumed" when a stopped roll is started again.

## [3.15.3] - 2026-12-26

### Changed
- `import_old.bat` and `seed_serials.bat` are now in the `tools` folder. `restore_backup.bat` stays where it was.

### Fixed
- Restore: with "keep new work", jobs lost their ribbon, material and ribbon color when the backup was made before 3.8.0.
- Restore: changes since the backup to the stock list, Help tips and photos, page feedback and "Later" reminders were lost with any backup. They are now kept, and what only the backup has is added.

## [3.15.2] - 2026-12-26

### Changed
- Updates install only what the app runs, not the tests, design documents and demo sandbox. On a PC that has used `update.bat` before, the next update also removes the old copies and keeps them with that update's saved files. Close anything opened from the Job Manager folder before updating.

### Fixed
- Serials: a registry line that was typed by hand, is in an older format or was cut short now always counts as used. Before, a typed start serial could land inside such a range, and with commas, a missing end or swapped numbers an automatic one could too.
- Templates: adding pictures from a zip failed with a server error when the host PC runs Python 3.10.
- Start-up installs `pypdf` when it is missing. The check looked for four of the five packages, so an install without it could not read a proof's print color.

## [3.15.1] - 2026-12-23

### Changed
- All pages: corners now follow one set of sizes. Cards are a little squarer, and boxes, buttons and tags inside them are squarer again.
- Rewind and Floor: cards, buttons and scan boxes are less round, to match the main app. The Rewind filter buttons no longer look like status labels.
- Boxes with a colored stripe on one edge (backup status, important notes, rolls on Rewind and Floor) have a straight stripe instead of one that bends around the corners.

## [3.15.0] - 2026-12-23

### Changed
- Jobs: customers with a job in progress are listed first, then customers with pending jobs. Inside each customer the order is in progress, pending, on hold, complete, cancelled.
- Jobs: the Rolls column shows labels encoded out of the total with a progress bar, the rolls done, and which rolls are running or left in progress. On smaller screens the Qty column is hidden.

## [3.14.3] - 2026-12-23

### Changed
- The app checks for a new release every 10 minutes instead of every half hour.

## [3.14.2] - 2026-12-23

### Fixed
- Copy buttons say when a copy did not work, instead of saying it did.

## [3.14.1] - 2026-12-23

### Fixed
- Templates: adding a template with no customer or folder picked now puts it at the top level. It was refused as "outside Master Templates".
- Templates on a network drive: a new or replaced template gets its date again. Without it, New job and Batch add could pick an older version of a label, and Older version was missing on the Templates page.
- Starting a roll on a completed job puts the job back to In Progress. It stayed Complete with a roll running, so it was missing from Roll tracking.

## [3.14.0] - 2026-12-23

### Added
- Archive: tick jobs and move them all back to jobs with one button.
- Archive: Export CSV downloads every archived job that matches the search and filters, for Excel.
- Cancelled jobs move to the Archive by themselves after the same hours as completed jobs. Turn it off in Settings, Shared settings.
- Archive: when the list can't be loaded, a message says so with a Retry button. The jobs already on screen stay there.
- Templates: Remove added picture takes a picture off a template. The template file isn't changed.
- Templates: Other files for the same label lists files with the same customer and label, newest first. Click one to open it.
- Templates: a customer list on the left, with how many templates each has, when one last changed and how many are older versions. Folders are still there beside it.
- Templates: a file is marked Older version when a newer one exists for the same customer and label, with a link to the newest.
- Templates: Import pictures adds label pictures for many templates from a zip, matched by name, and shows what matches before saving. A copied picture can be pasted on a template with Ctrl+V.
- New job: Preview label shows the picked template's picture and when the template last changed. Picking an older version says so and offers Use the newest.

### Changed
- Archive: sorting by ticket, customer or item is much faster on a large archive.
- New job and Batch add no longer pick an older version of a template by themselves. The newest file for the same label ranks first, even when the older one was used last time.
- Settings > Appearance shows each theme in its own colors, with a small picture of the app.
- Forest and Vice: job statuses and late dates are easier to tell apart. Several of them were close to the same color.
- Vice theme: its icon is now a beach (palm tree, sun and waves) in plain lines, like the other theme icons.
- When the connection drops, messages say "No answer from the server" and what to check, instead of "Failed to fetch". If something was being saved, the message says to check whether it was saved before trying again.
- New job: one Ribbon list instead of the Ribbon box and the Colored ribbon list. It shows the automatic ribbon for the material and label size, each stocked colored ribbon, and Other to pick or type one.
- Job details: the main button follows the job. It says Start job before any roll starts, Roll tracking while rolls are left, Mark complete once every roll is done, and View completed job after that. Reopen job is in the ⋯ menu.
- Questions like "Delete this note?" open in the app's own window, in your theme, and say what will happen. Esc cancels, and Cancel is the one selected when something would be lost.
- Jobs and Roll tracking remember the status you filter by on each PC. An empty list says why and offers Show all jobs.
- Roll tracking: the job list is wider on larger screens, a desktop opens the job at the top of the list, and the job's header shows its status, due date and whether it is late.

### Removed
- The Sunset and Ember themes. A PC that used Sunset now gets Ocean, and one that used Ember gets Dark.

### Fixed
- Themes: text is easier to read in every theme, on every screen and on the handhelds. This covers status labels, main buttons, small grey text, hint text in boxes and switched-off buttons.
- Themes: error messages stand out in the dark themes. In Midnight and Vice they looked like ordinary messages, and in Dark the text was hard to see.

## [3.13.0] - 2026-12-23

### Added
- Every desktop screen shows "Update required" with what's new when a newer release is out. `[updates] check = no` in `config.ini` turns it off.
- After an update, pages left open say Job Manager was updated and offer Reload.

### Changed
- `update.bat` and `revert.bat` close Job Manager themselves, after running saves, backups and roll sheets have finished. While it closes, new saves are refused with a short message. A Job Manager on 3.12.0 or older is still closed by hand.

### Fixed
- A very long number typed as a label size can no longer tie up the app. File names built from typed text are checked to stay inside their folder.

## [3.12.0] - 2026-12-22

### Added
- Double-click `update.bat` on the host PC to install the latest release. It makes a backup first and keeps your data and settings.
- Double-click `revert.bat` to go back to the version before. It stops if that would lose work entered since the update.
- Tools > Customer data sheets: set up a customer's own data sheet without code. Columns are fixed text, a serial that counts up, or other columns joined; pick the EPC column and the first serial, and see the first rows before saving. New job, Batch add, Add data, tag scans and the sample check then treat it like CDO, Venture Research and Excelta. A sheet whose EPCs could repeat another's is refused. One that jobs have used can only be retired, and its EPC can't change.
- Job > ⋯ > Add data sheet: gives an existing job without a UPC its customer's data sheet. It takes the next numbers, writes the data file and makes the roll tracker, with a preview first. A customer with no sheet yet can be set up from there. Refused once a roll has been started.
- New job shows what is saved for the customer: each column of its data sheet, such as the prefix, and the next label's values. A customer with nothing saved can be set up from there once.
- Restoring a backup keeps the customer data sheets that are there now.
- Roll tracking: a job split into several database files shows a section for each file (DB1, DB2, added data), and every roll shows which file it prints from. A roll that runs from one file into the next shows both record ranges.
- `[printing] roll_sheet = off` in `config.ini` stops roll sheets printing by themselves, on the host PC and in browsers. The demo sandbox and the tests use it.
- Each job remembers which proof version it got and shows it in Job info. If a newer version is approved, or the approval is undone, open jobs with the old one show a warning in the job, Roll tracking, the handheld page and Needs attention, with Get approved proof and Keep this proof. A job that hasn't started can't start until one of them is done; a running job is only warned. Jobs made before this are filled in from their history where possible.
- The Approved proof check stays open until someone confirms it when the proof is for another customer, UPC, size or inlay than the job, or its PDF was changed after it was saved. Blanks and different spellings don't count. Only proofs copied from now on are compared.
- Editing the UPC, size or inlay on an approved proof sends it back for approval. Filling in a blank one doesn't.

### Changed
- Roll tracking: jobs with over 100 rolls fold into hundreds, then tens. Only the groups with a running roll or the selected roll start open.
- Roll tracking: the Left in progress button on a roll now says In progress, so it fits beside roll numbers of 100 and up.
- Ready to run checklist: the checks are numbered 1 to 6. A check keeps its number when only the open ones are shown.

### Fixed
- Restoring a backup over a damaged database works on Windows. It could stop with "The process cannot access the file because it is being used by another process". The damaged files now go into the safety copy exactly as they were, including the newest work in `local.db-wal`.

## [3.11.0] - 2026-12-22

### Added
- Help: new pages for Needs attention, job details, the Ready to run checklist, holds, statuses, Proofs and the proof builder, and 17 more fixes, such as "Job can't start yet", "Can't find a job" and "Template not found".
- "?" buttons on Proofs, the proof builder, job details, Needs attention, Edit job, the hold window, the Ready to run checklist and Roll tracker from data file.

### Changed
- Marking a job Complete while rolls are not done asks what to do with them: Mark rolls complete, or Leave not complete. It says when one is still running. Closing the question leaves the job as it is.
- Help: the pages for finding and creating jobs, rolls, templates, tools, the handheld and rewind pages and Settings say more.
- Help search: the page that matches best comes first, and release notes come last.
- Handheld Help starts with "Job can't start yet" and "Job is on hold" too.

### Fixed
- Editing a job no longer clears a due date stored like 10/31/26. The box shows the date, and it is only saved when you change it.
- Batch add: a paste with a header row goes in the columns the header names, in any order. It used to go in from left to right, so a customer could land under Ticket. Names it doesn't know are listed as left out.
- Editing a job no longer logs a change, or reopens a Ready to run check, when only spaces differ.
- Two Settings saves close together can't leave two backup timers running, and two template scans can't run at once.
- Print checklist in Tools works for a ticket number with a slash in it, and the file can only be saved in its own folder.
- A UPC typed in non-English digits is refused.
- A very long label size no longer freezes the Proofs screen.
- Help: a made-up page name sent as page feedback could run script when the feedback list was opened. Page names are now checked.

## [3.10.0] - 2026-12-22

### Added
- Proofs opens on what you are working on: drafts, proofs with the customer and jobs with no proof, with the selected one beside the list. New request saves an emailed request as a draft, with who asked, when it is needed and the email. The full list is under Archive. A draft that is no longer needed can be deleted.
- Proof builder: pick a layout, type the label and Job Manager makes the proof PDF.
- Proof builder: a Label font choice with Bogle, Bogle Bold and Bogle Black, once their files are in the `label_fonts` folder on the host PC.
- Settings has an Inlays list: each inlay's label size and the antenna drawing shown on proofs. The antennas of the six Tageos inlays are included.
- Ready to run checklist: a new job can't start until six checks are closed (material counted with its stock number, material location, approved proof, layout, encoding, template). Encoding is closed by typing the last 5 of a printed sample's EPC, which is checked against the job's serials. The app fills in proof, layout and template; people close the rest and their name is saved. A button on the job, in Roll tracking and in the jobs table shows how many are closed and opens the checklist in its own window. Jobs made before this are not affected. `[checklist] new_jobs = no` in `config.ini` stops giving it to new jobs.
- New jobs use the proof approved on the Proofs screen, and the Excel registry for proofs that were never imported. If the proof is approved after the job was made, or a newer version is, Needs attention offers Get approved proof.
- Hold asks why: putting a job on hold now asks for a reason, who it is waiting on and your name. The reason shows on the job, in the jobs table, in Roll tracking and on the handheld, and it can be changed later. Jobs can be put on hold before they start. Starting a roll on a held job shows the reason and asks first.
- Proofs: a new Proofs screen under Jobs. Search every proof by any of its details (customer, UPC, item, size, inlay, notes, proof number), with small typos in words forgiven, filter with one entry per size however it was typed, preview and print its PDF, add a proof or a new version from a PDF, and mark a version approved with the date, who approved it and a reference. Older versions stay viewable and every change is logged. Import old registry brings in the Excel proof registry once, and Export writes it back out as a workbook.
- Jobs: a Needs attention list beside the job table, above Priority and Activity (above the table on narrow windows), shows rolls left running overnight, jobs with every roll done but not completed, holds after 1 working day and who they are waiting on, jobs due soon that haven't started, jobs whose proof wasn't found, and how many jobs are late. It shows 3 lines until Show all is pressed. Each line has one button to deal with it, and Later hides it for everyone until tomorrow, for 3 days, or until something changes. New jobs now record whether their proof was found.
- Help at the bottom of the left menu: short how-tos and fixes, with search.
- "?" buttons on each screen, the floor page and the rewind tablet open Help.
- Team tips: anyone can add one, with photos. Tips show in search.
- Help page feedback and What's new.
- Tools > Roll tracker from data file: build a job's rolls from its Excel or CSV file, with a preview.

### Changed
- The first start after this update upgrades the database to version 10 and saves a copy of it first. 3.9.0 can't open the upgraded database. When updating, copy the `static` folder too.
- Resume puts a job that never started back to Pending.
- Themes: Ocean is now the default. The button at the top switches between light and dark, and the other themes moved to Settings -> Appearance. The phone pages keep the light/dark button and follow the theme last used on that device.
- Removed the hidden Roll Runner game and its leaderboard.

### Fixed
- Batch add: a blank Over % now takes the default from Settings, as New job does. It used to be 0%.
- Batch add: a row with no UPC for GO2, CDO, Venture Research or Excelta now gets that customer's data sheet, and the row says so. It used to become a plain special job with no data file.
- Settings refuse a backup or overage number that isn't one. A bad one already saved no longer breaks other pages.
- A request with the wrong kind of data gets a plain message instead of a server error.
- Restoring a backup keeps the proofs, approvals and inlays added since it was made.
- Roll sheets: on some PCs Edge closed before the PDF was ready, so the sheet did not print. Job Manager now waits for it.

## [3.9.0] - 2026-12-20

### Changed
- Roll tracking: the Name box on a roll starts on this PC's name when it is one of the encoder names, and picking a name makes it this PC's name, so the same person isn't picked again for every roll. The name is still shown on each roll and can be changed before Start or Complete.
- Job details: Set status in the ⋯ menu changes nothing until Apply is pressed.
- Jobs screen: a roll left unfinished reads "left in progress", the same words Roll tracking uses, instead of "paused".
- The serial and backup notes at the top are buttons that work from the keyboard, and a warning there stays visible on narrow screens.

### Fixed
- Settings, This PC: "Default name on this PC" is now saved when you leave the box. It was never saved before.
- Roll tracking on tablets and narrow windows no longer scrolls sideways, and opening a job brings it into view below the job list.
- When the job list can't be loaded, the Jobs and Roll tracking screens say so with a Retry button instead of quietly showing old rows. Both show "Loading jobs…" until the first list arrives.
- Warnings from creating a job (a file that wasn't written, the serial registry offline) stay at the top of the job's details until dismissed, not only in a message that disappears.
- Messages at the bottom of the screen and six dialogs are announced by screen readers.
- Stock list help text: "an item code".

## [3.8.0] - 2026-12-18

### Added
- Batch add has Due date and Notes columns, after Ribbon so spreadsheets already laid out for pasting still line up. Dates like 1/15/2027, 1/15/27 and 2027-01-15 are understood.

### Changed
- New job: Customer, Item code, Label size, Inlay type and Ribbon now open the app's own dropdown instead of the browser's suggestion list. Click to see every choice, type to narrow it (matches at the start come first), pick with the mouse or the arrow keys and Enter. Item codes show their size and inlay beside them. Anything typed that isn't on the list is still kept.
- New job: the Item code label is shorter so its box lines up with Label size and Inlay type.
- New job and Batch add: the Item code list offers only the stock list. Codes typed on earlier jobs are no longer suggested, though any code can still be typed.
- New job and Batch add: Your name lists the names in Settings → Encoder names, plus this PC's name. Names picked up from the activity log (anything once typed in a "who" box) are only offered while that list is empty.
- Batch add, reworked:
  - Columns have fixed widths, so results are no longer cut off at the right edge. Each row has a number and a remove button, and the header stays in view while scrolling.
  - Problems show under the row they belong to, before anything is created: a missing customer or item, a bad UPC, numbers that aren't whole numbers, a ticket used twice in the paste, and a ticket that already has a job.
  - A stock item code fills in its label size and inlay, and a typed size or inlay that differs from the stock list is pointed out.
  - Created rows link to their job and keep their warnings. "Remove created rows" clears them, and "Clear all" asks first.
  - Pasting skips a header row, keeps quoted cells together, accepts 5,000 and 2%, and says when columns were left out. Enter moves down a row.
  - Customer, Label size, Inlay, Item code and Ribbon use the in-app dropdown.

## [3.7.0] - 2026-12-18

### Added
- Ribbon: each job says which ribbon to load. Material picks the type (Paper AWXFH, BOPP and HDPE AXR1, Clear Wet AWR1) and the label width picks the size (up to 2.56" wide takes the 2.56" ribbon, wider takes 4.33"). A job can use one of the 5 stocked colored ribbons instead, and a label wider than that ribbon is flagged. A ribbon typed or picked by hand in the Ribbon box (AWR1, AWXFH, AXR1, AXR7+ or anything else; typed ones are offered again) replaces the automatic one. When the UPC's approved proof has a Print Color, it sets the colored ribbon and a mismatch is warned about. The ribbon shows in the job pane, roll tracking, the floor tablet and the rewind page.
- Stock list: on a new job, a stock item code fills in its label size and inlay (anything typed by hand is left alone), and the letters after the number show Clear Wet (CW), White Wet (WW) and Removable (R); Clear Wet sets Material to Clear Wet and White Wet sets Paper. Starts from the team's Encoding Stock Radius sheet (23 parts). A number that isn't on the list can be added right from the form, with or without its size and inlay; without them it waits as "waiting for details". Settings → Stock list has search, add, edit, remove and spreadsheet import (an import never overwrites a part already on the list).
- Ribbon is printed on the encoding checklist when the job has one (the line stays blank to write on when it does not).
- Batch add has a Ribbon column. It is the last column, so spreadsheets already laid out for pasting still line up.

## [3.6.0] - 2026-12-18

### Added
- Ribbon is saved with each job: a new field on the New job and Edit windows, shown in the job details. Pick AWR1, AWXFH, AXR1 or AXR7+ from the list or type another; anything typed is offered again on later jobs.
- Part # is now labelled "Item code" on every window, the checklist and the QC sheet. It now offers the encoding stock list (23 part numbers, each shown with its size and inlay) plus any part number used on an earlier job, on the New job, Edit and Batch add windows. On a new job, choosing a stock part fills in its label size and inlay; anything typed by hand is left alone. Typing an item code that is not on the list still works and adds it to the list.

### Changed
- New job window: redesigned to be compact and centred on the screen. Ticket, due date and PO share one row, template rows are one line (name, tags, folder), hints are shorter, and missing fields are marked in red where they are (the footer says how many need attention). The running totals box is gone. Fits a 1920×1080 screen without scrolling.
- New job window: "Your name" is a dropdown of the saved names (this PC's name, the Encoder names from Settings and recently used names), with an "Add name" button for someone new.
- Batch add: "Your name" is the same dropdown of saved names as the New job window, with an "Add name" button.

### Fixed
- The "Who is doing this?" name prompt now cancels properly when Escape is pressed outside its text box.

## [3.5.0] - 2026-12-18

Layout refresh: less clutter and fewer clicks (#39, #40, #41, #44, #45).

### Changed
- Job pane: status button plus Roll tracking, Open folder and Edit out front; everything else moved into the ⋯ menu. Esc closes the menu without closing the job, and the menu stays inside the pane.
- Job pane: stronger contrast between areas. The header and buttons sit on a white band, and Notes, Job info and Files are separate cards on a darker background.
- Jobs screen: Priority and Recent activity share the side column as tabs in one card (the last one used is remembered).
- Tools: on narrower screens, a left menu shows one tool at a time (wide screens keep the three side by side). Settings: Data and backups and Backup schedule are now one Backups section with a single Back up now button.
- Settings → Backups: a card at the top says whether backups are safe (last backup, last check, where they go, the schedule), with Back up now and Check the latest backup. The schedule and recent backups sit side by side (newest five, with Show all), and where your data lives is folded away. The Backups chip in the top bar opens this section.

## [3.4.1] - 2026-12-18

Data sheet serial safety fixes (#42).

### Fixed
- Backups now include each customer data sheet series (CDO, Venture Research, Excelta): their logs, journal and
  highest number, and the backup check fails if any is missing. A restore keeps every data sheet range made after
  the backup, puts lost data sheet logs back, and stops if a series would go backwards. Before, a restore could
  reissue data sheet numbers already on tags. The series is also read from the jobs' rolls as a fourth record.
- A job that fails after taking serials or data sheet numbers no longer hands its job number to the next job.
  Before, a failed CDO, Venture or Excelta sheet left its voided range under a job number that the next job then
  reused, so two jobs shared one number in the serial records. A job refused before any number is taken still
  frees its number.

## [3.4.0] - 2026-12-18

Everything merged to `main` since 3.3.

### Added
- New look: side nav, grouped jobs, color themes picker and dark theme, docked three-pane job view (#15, #24, #27).
- Compact roll tracker with per-row printer, operator, EPC tail, serial range, and Start/Complete (#21, #30).
- Add data to an existing job: extra labels, serials, rolls and files (#4).
- Floor page for Zebra RFID handhelds, with scan as the front door; scan or type a job ticket to open a job (#6 to #9).
- Roll tracking sheet prints when a job is created, silently on the host PC (#10, #14).
- Approved customer proof is copied and printed when a UPC job is created, with SumatraPDF or Adobe fallback (#12, #13).
- Data sheets: GO2 (sequential and random EPC), CDO sequential, Venture Research, Excelta (#1, #11).
- New job: operator chooses automatic or specified serials; a specified start serial only has to be unused for that UPC.
- Templates: browse folders; view, rename, move, replace or remove Master Templates.
- Auto-archive of completed jobs; paged, sortable Archive.
- Confetti when a job is marked complete; hidden Roll Runner break-room game with a shared top 5 (#32 to #34).
- CODEOWNERS: the owner reviews every change (#36).

### Changed
- Safer database handling: versioned migrations, no auto-created database, step-based job creation (#5).
- Jobs page: simpler Recent activity and back to the Status dropdown (#23, #31).

### Fixed
- False "serial registry offline" when two threads checked at once.
- Hardened CDO and GO2 job creation, with safety tests.

## [3.3] - 2026-10-28
- Baseline (initial commit).
