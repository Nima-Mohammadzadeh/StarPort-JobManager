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
- Archive: tick jobs and move them all back to jobs with one button.
- Archive: Export CSV downloads every archived job that matches the search and filters, for Excel.
- Cancelled jobs move to the Archive by themselves after the same hours as completed jobs. Turn it off in Settings, Shared settings.
- Tools > Suggestions box: anyone can send an idea or problem, name optional; the box clears once it is recorded. The Suggestions hub lists open suggestions. Complete records who worked on it (operator list) and the date it was taken care of, and keeps it under Completed. Clear drops one without work; cleared ones can be put back for 30 days.
- Tools > Customer data sheets: set up a new customer's data sheet in the app (fixed text, serial and combined columns, EPC column, first serial) with a live preview. It follows the same rules as CDO, Venture and Excelta (24 hex characters, counts up, never repeats, scan lookup works) and is checked by the same shared tests.
- Tools > Roll tracker from data file (also in a job's ⋯ menu): reads the job's Data file(s) (Excel or CSV, upload from the window), cuts the rows into rolls and takes each roll's first and last EPC from the file. Preview first; refused once a roll has started.
- Batch add: a Type drop-down on each row: Auto (decides from the UPC and customer as before), UPC item, one of the customer databases (GO2, CDO, Venture Research, Excelta) or Special (no UPC). A database fills in its customer and refuses a UPC or another customer's name.
- Batch add: Material and Start serial columns, after Notes so spreadsheets already laid out for pasting still line up. A start serial means "I'll specify the start", as in the New job window. A stock item code also fills in Material (Clear Wet / White Wet from its letters).
- Batch add: paste with a header row (Ticket, Customer, UPC, Qty, ...) and the columns can be in any order.
- Batch add: each row is also checked the way Create will make it. Blank customer, item, item code, label size, inlay, material and LPR are filled from the last job with the same UPC and shown in grey. Amber marks a blank ticket, item code, material, LPR, due date or template, and Create asks once before making rows that still have them. The note under each row says when it gets a customer data sheet and which template it picks.
- Help at the bottom of the left menu: short how-tos and fixes, with search.
- A "?" in the top bar opens Help for the screen you are on. New job, Add data, Batch add, the floor page and the rewind tablet have their own.
- Team tips: anyone can add one, with photos. Tips show in search.
- Help page feedback and What's new.
- Roll tracking: a Database card above the rolls says whether you're clear to print and the one thing to do next, with a tile for each database (In use, Next, Later, Done or Missing, records left, which rolls, copy the file path). It uses the same cards, status labels and buttons as the rest of the app, in every theme.
- Roll tracking and handheld: a line in the roll list marks where each database change happens, including a switch part way through a roll.
- Roll tracking: a mismatch reported on a database keeps the job on Stop until Check files passes.
- Roll tracking and handheld: starting a roll on a printer that doesn't have that roll's database loaded asks "I loaded DB 2" first, and a roll that crosses into the next database can't be completed until the switch is confirmed.
- Roll tracking: Report a problem (partial roll, damaged labels, reprint, quantity change, database mismatch) saves it in a database history and as a roll note without changing serials, rolls or files.
- Roll tracking: Check files reads every data file and compares its records and serials with the plan.
- Handheld: the roll card shows which database and records the roll uses, and which record a scanned label is.
- Ribbon estimate: each job shows about how many ribbon rolls it uses and how many to pull (labels x label length plus a 0.125" gap, none for hang tags, plus a setup/waste allowance, over the roll length). Shown in New job, the job pane and roll tracking. Roll length, gap and waste are in Settings; colored ribbons use the length in their name (300 m).
- Ribbon inventory (Tools): rolls on hand for every stocked ribbon, what open jobs still need, what is left after them and a reorder point. Count, Received and Used update the stock and every change is logged. Short ribbons show red; fewer rolls left than the reorder point (12 by default) shows Reorder in amber. Standard ribbon rolls are 450 m.
- Proofs tab: the Proof Library now runs inside Job Manager (one server on port 5050). Search, Build a proof, Proofs on hold and the admin pages open in the Proofs tab; the old stand-alone Proof Library install is no longer needed.
- Job pane: Proof section shows whether the job's proof is approved, on hold or missing, with "Build a proof for this job" or "Open in Proofs".
- New job: proof status is checked as the UPC is entered and shown as one green or red check box; jobs whose proof is missing or waiting for approval start On hold and move to Pending once the proof is approved.
- Proofs: the RFID tag lock is on the proof. The proof template has Tag Lock (Locked or Unlocked, Permanent or Non-permanent), Kill Password and Access Password (8 hex digits); Build a proof fills them and carries them over from the proof being replaced; Proof details show them.
- `[proofs]` settings in config.ini: `library` (builtin or off), `proof_root`, `admin_password`, `hold_jobs`, `job_links`.
- Templates page: customers listed on the left, label pictures as cards (List view still there), each template's last-modified date read from the file, and an "Older version" flag when a newer file exists for the same customer and UPC. Click a picture to see it full size.
- Template pictures are read from the Template Pictures folder (new shared setting, default `Z:\3 Encoding and Printing Files\Template Pictures`), matched by name. Pictures can also be pulled from inside the .btw, uploaded, pasted with Ctrl+V or imported in bulk from a zip.
- New job window: a "Preview label" button next to the template search shows the picked template's picture and date, and offers "Use the newest" when an older file is picked.

### Changed
- The first start after this update upgrades the database for the ribbon inventory and saves a copy of it first. 3.9.0 can't open the upgraded database; the README says how to go back.
- Pages and job lists load faster: the app sends them compressed (the main page drops from about 380 KB to about 100 KB).
- Handheld Floor page: reloads its jobs only when something changed, instead of every 8 seconds, and stops checking while the screen is off.
- Main page: a tab in the background stops checking for changes and catches up as soon as it is shown again.
- Marking a job Complete while some rolls are not done asks first: OK marks those rolls done with the job, Cancel leaves the job as it is. Auto-archive no longer meets Complete jobs with open rolls.
- Handhelds: one QR sign. The Floor page links to Rewind (on the name screen and the scan screen) and Rewind links back. Settings, Tablets and handhelds shows one panel for both.
- Empty values read the same on Floor and Rewind.
- Main page: its styles and script are now separate files the browser keeps between visits, so later page loads only fetch the page itself (about 57 KB instead of 460 KB).
- Roll tracking on a desktop: the job list is wider (names no longer cut off), and the screen opens the job at the top of the list instead of an empty panel. On a narrow screen, hovering a roll's serial range shows it in full.
- Settings, Backups: the card title uses the same words as the note at the top of the screen (for example "Backups are on this PC only").
- Job details: the main button follows the job. Start job before any roll starts, Roll tracking while rolls are left (hover shows how many), Mark complete only once every roll is done, and View completed job after. Reopen stays under Set status.
- Tools: Fill from ticket # copies an existing job's details into Print roll sheet, or picks the job in Encoding database (its recorded serials, never a new range). Filled boxes are tinted until edited; editing them never changes the job. An unknown ticket, missing details or no connection each say so.
- Vice theme: its icon is now a beach (palm tree, sun and waves) drawn in plain lines like the other theme icons, with no colors.
- Theme menu: each theme is shown in its own colors, with a small picture of the app in those colors.
- Four new themes: Lilac and Rose (light), Graphite and Pine (dark).
- Completing a job now rains confetti over the whole screen after the burst from the button.
- Removed the hidden Roll Runner game in Settings and its shared top 5 leaderboard.
- Archive: sorting by ticket, customer or item is much faster on a large archive.
- Main page: its script and styles files are sent compressed too (the script drops from 275 KB to about 80 KB), and the browser still reuses its copy when they haven't changed.
- Behind the scenes: app.py is split into `services/` (what the app does) and `routes/` (one file of web calls per area), with the layout in docs/architecture.md. When updating, copy the `services`, `routes`, `static` and `proof_library` folders too.
- Questions like "Delete this job?" now open in the app's own window, in your theme, and say what will happen. Cancel is the safe default for deletes, Esc closes, and a form that can't be saved stays open with what you typed.
- Dates read MM/DD/YY on every screen.
- Jobs and Roll tracking remember the status you filter by on each PC. An empty list says why and offers Show all jobs.
- Roll tracking: the header shows the job's status, its due date and whether it's late.
- Text and status colors are easier to read in the Light, Forest and Sunset themes and on the handheld pages.
- Narrow windows: the top bar, Tools and the roll list no longer run off the side or cut serial numbers in half.
- "No answer from the server" in plain words when the connection drops, and Retry on the Archive.
- New job: one Ribbon list instead of the Ribbon box and the Colored ribbon list. It shows the automatic ribbon from the material and label size, each stocked colored ribbon, and Other to type one.
- Template matching in New job and Batch add never auto-picks an older file for the same label; the newest one is listed first.

### Fixed
- Tools > Print checklist: a ticket # with a slash works, and the file can only be saved in the checklist's own folder.
- Error messages say what went wrong in plain words. The technical detail goes to the Job Manager window on the host PC.
- A UPC typed in non-English digits is refused.
- Editing a job whose due date was typed like 10/31/26 (batch add, older jobs) no longer clears the due date.
- A web call with the wrong kind of data gets a message instead of a server error, everywhere.
- Editing a job no longer logs "changed notes" (or another field) when only spaces differ.
- A bad number stored in Settings (backup hours, backups kept, auto-archive hours) no longer stops pages from loading; it falls back to its default and saved values are kept in range.
- Template sync and backup timer restarts can no longer run twice at the same time (two Settings saves close together could start a second sync).
- Tools, Encoding database: a bad Overage % now says so instead of a server error. No serials are taken.
- Tools, Print roll sheet and Print checklist: a bad Overage % is read as 0 instead of a server error.
- The activity list answers a bad number with a message instead of a server error.
- Batch add: a blank Over % now takes the default overage from Settings (it used to make the job with 0%).
- Batch add: a row without a UPC for a customer with a data sheet (GO2, CDO, ...) now gets that data sheet, as the New job window does. It used to become a plain special job with no data file.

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
