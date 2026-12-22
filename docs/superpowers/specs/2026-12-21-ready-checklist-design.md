# Ready to run checklist (design)

**Status:** approved 12/21.

**Why:** today a job can start with no material counted, no proof or an open question, and the encoder finds out at the
printer. This puts seven checks on each new job and keeps it from starting until all seven are closed.
Samples: https://claude.ai/artifact/CzVwC77BM6oeAMLQeydRhH (first section). They were drawn before the answers below, so
they still show "Start anyway"; this design has none.

**Goals:** a job that starts can be finished. Anyone can see what a waiting job still needs, and who checked what.
**Non-goals:** core and wind direction (the app has no field for them), stock counts, a list of who may tick, changing
the printed checklist in the job folder, checks on each roll.
**Anti-goals:** a job that can never start because a line doesn't apply to it. People ticking all seven without looking.

## Decided by the user (12/21)
- Starting is blocked until every line is closed. There is no Start anyway.
- All seven lines count.
- Only jobs made after it goes live get the checklist.
- Anyone can tick a line, and their name is saved.

## Approaches (recommended: A)
- **A. Save what people tick; work out the app's lines each time.** One small table of ticks. The proof, layout and
  template lines are read from the job, so they can't disagree with it.
- B. Seven columns on the job. Fewer parts, but no room for who and when without 21 columns, and the app's lines go stale.
- C. Save all seven as rows when the job is made. Simple to read, but every edit has to remember to update them.

## The seven lines

| Line | Closed by | How |
|---|---|---|
| Material counted | a person | One tick. Shows "Needs 5,100 labels": the job's total with overage and added data. With no quantity it says "No quantity set". |
| Material location | a person | Press **Stage 1**, **Stage 2** or **Shelf**. The choice is shown on the line. |
| Approved proof | the app | The approved proof was found and copied into the job. |
| Layout | the app | Label size and inlay are filled in. The ribbon is shown but not required (decided 12/21). |
| Encoding | a person | Press **Permalock**, **Locked** or **Not locked**. Shows the serial range, or "No serials". |
| Template | the app | A template was copied into the job. |
| Radius questions answered | a person | One tick: nothing on the ticket is waiting for a reply. |

An open app line has a button that fixes it: **Find proof** looks again and copies the proof in, without printing it;
**Edit job**; **Add template**.

### When a line doesn't apply
The proof and template lines can also be closed by a person, with **Close by hand**. It asks for one of these, so
the job shows why:
- Proof: "Proof is in the folder" or "No proof needed".
- Template: "Made a new template" or "No template needed".

The other five always apply, so they have no such button. A job with no UPC can't be matched to a proof, so the app closes
its proof line with "No UPC, no proof to match".

Adding a file to the Proof folder does not close the proof line by itself, because the file could be anything. A person
still picks "Proof is in the folder".

## Changed after the first build
- The **Radius questions answered** line was removed, so there are six lines. Where this page says seven, read six.
- **Material counted** also shows the job's stock number (its item code), or "No stock number set".
- **Encoding** no longer asks Permalock, Locked or Not locked. A person types the last 5 of a printed sample's EPC (or scans
  it) and the server checks it against the job's serials; GO2's random EPCs are looked up in the job's data file. The
  line keeps the serial and roll it matched. A job that prints no EPCs has the line closed by the app.

## Where it shows
**Changed after the first build:** the checklist takes no room on the pages. The job pane, Roll tracking and the jobs table
show a button with the count ("5 of 7"), which opens all seven lines in a window. After the job starts, the job pane's
button says "Checked 12/21 14:05" and the window only shows the names. The notes below on boxes that fold are the first build.

- **Job pane:** a **Ready to run** box under the job's buttons with "5 of 7" or "Ready". Each closed line shows who closed it
  and when, or "Filled in by the app". One **Your name** box at the top is used for every tick, so nobody is asked seven
  times. A tick can be undone until the job starts.
- **Hold for this**, on each open line, opens the hold window with the reason chosen: Material for the two material
  lines, Proof for proof, Missing info for the rest.
- **Jobs table:** under the Pending or On Hold label, "5 of 7 ready" or "Ready to run". No new column.
- **Roll tracking:** the same box above the rolls until the job starts. It folds up once all seven are closed.
- **Handheld:** "2 checks still open" on the job page and roll card, with the list. The four person lines can be closed
  there under the name already picked. The app's lines say "Fix this on a PC".
- **After the job starts** the box folds to one line, "Ready: checked 12/21 14:05", which opens to show the names. It
  can no longer be changed.

## What is blocked
- The job can't be set to In Progress or Complete from any status, and none of its rolls can be started, paused or marked
  done. This holds on the desktop and the handheld, for one roll or many, and through Set status. (The rewind page only
  shows rolls, so it needs no change.)
- The page shows "41044 can't start yet" with the open lines, each with its button. On the desktop: **Close** and **Put on
  hold**. An older open page shows the same facts as a plain message.
- Holding, cancelling, archiving, editing and deleting are never blocked.
- A job held before it started is still blocked while on hold. If all seven lines are closed, starting a roll then asks
  about the hold as it does now.
- Once a job has started it is never blocked again, even if it is reopened, gets more data or has its rolls reset.

## When a tick is taken back
Before the start, some changes make a check untrue, so the app opens the line again and logs it:
- Data is added: Material counted.
- Material, label size, inlay or item code changes: Material counted and Material location.
- Clearing the size or inlay opens Layout, because that line is always read from the job.

## Server and data
- The next free migration (9 today) adds:
  - `jobs.ready_state`: empty for jobs without a checklist, `open`, or `passed`; and `jobs.ready_at`.
  - `job_ready`: `id, job_id, line, answer, done_by, done_at`, one row per job and line. `job_id` deletes with the job.
- `ready_state = 'open'` is saved in the same step that reserves the job number, so a job whose later steps fail can't
  slip past the checklist. All new jobs go through that step, so New job and Batch add both get the checklist. Imported and
  existing jobs
  stay empty and work as they do now.
- `config.ini` gets `[checklist] new_jobs = yes`. `no` stops giving it to new jobs; jobs that already have one keep it.
- New `ready.py`, shaped like `holds.py`: the lines, `view`, `attach`, `tick`, `untick`, `reopen`, `gate`.
- `POST /api/jobs/<id>/ready` with `{line, answer, done, operator}` closes or opens a line. A name is required.
  An unknown line or answer gets 400. A job that has started gets 409. Ticks and starts take the same lock, so a job can't
  start on a tick that is being undone.
- `POST /api/jobs/<id>/proof` is Find proof. The proofs work (stage 3) plans **Get approved proof** and new
  `proof_status` values. Whichever is built second uses the first one's route; `unapproved` keeps the line open and
  `revising` closes it.
- One `gate(conn, job)` runs after the job is locked in all four places that can start a job: `api_job_edit`,
  `_set_rolls`, `api_roll_printer` and `api_rolls_done_through`. It answers 409 with `ready` and a sentence naming the
  open lines, or sets `passed`. It runs before the hold question, and `hold_ok` does not skip it.
- `ready` is returned wherever `hold` is now.
- `restore_backup.py` copies and compares `job_ready` like holds. A backup from before the table still restores.

## Tests
- pytest:
  - each line closes and opens, with name and time; a missing name and a bad answer are refused;
  - every route in "What is blocked" refuses with six lines closed and works with seven;
  - an old job, an imported job and `new_jobs = no` are never blocked;
  - a special job with no UPC, and one with no rolls, can be closed and started;
  - hold and cancel work with lines open, a held Pending job can't start through Resume or Set status, and `hold_ok` doesn't
    get past the gate;
  - a passed job is not blocked after a reopen, added data or a roll reset;
  - each change under "When a tick is taken back" opens the right lines, and does nothing after the start;
  - an uploaded file alone does not close the proof line;
  - the migration, and a restore with and without the table.
- Many current tests make a job and start it straight away. `tests/conftest.py` sets `new_jobs = no`, and the new tests
  turn it on.
- Browser test in the sandbox: ticking, closing by hand, the blocked message and hold for this, on desktop and handheld,
  light and dark, phone width. The demo data gets jobs at 1, 5 and 7 of 7.
- `CHANGELOG.md`: one Added line under Unreleased.

## Calls I made (check these)
1. **Close by hand** on the proof and template lines. Without it, a job that needs no proof could never start. It is not
   a Start anyway: it covers one line, needs a reason and saves the name.
2. Jobs with no UPC (CDO, GO2 and other special jobs) have the proof line closed for them.
3. Rolls can't be marked done either, so work done on paper can't be caught up until the lines are closed.
4. Location and lock status are one-press choices, not plain ticks. It is the same one click and tells the floor more.
5. The four person lines can be closed on the handheld, because that is where the material is.
6. The count shown is the app's own total. The samples said "plus 2% replacers and setup waste", which the app doesn't record.
7. The `config.ini` switch, so you can choose the day it goes live and stop it for new jobs if the floor gets stuck.

**Left to the builder:** spacing and type within the existing styles, and exact wording of the log lines.
