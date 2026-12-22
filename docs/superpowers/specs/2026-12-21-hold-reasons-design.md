# Hold asks why (design)

**Why:** a job on hold today shows no reason and nobody to chase. The hold is one click, no name is asked for, and
the app only notices after 2 days if nobody wrote a note. This makes every hold say why it is waiting and on whom, and shows that
wherever the job shows.
Samples: https://claude.ai/artifact/CzVwC77BM6oeAMLQeydRhH (second section).

**Goals:** see why a job is stuck and who has the next step without asking around. Keep a record of each hold so
they can be counted later.
**Non-goals:** the ready to run checklist (next, see `docs/ideas-later.md`), a holds-by-reason chart, emails or
alerts to the person being waited on, escalation after 3 days.
**Anti-goals:** a hold that takes so long to enter that people stop using it. The window has two required answers.

## Decided by the user (12/21)
- A hold needs a reason and who it is waiting on.
- Waiting on is typed each time. There is no list of names.
- A job can be put on hold before it starts and while it runs.
- Starting a roll on a held job shows the reason and asks first.
- A hold shows in Needs attention after 1 working day, even if the job has a note.

## Approaches (picked: A)
- **A. A table of holds, one row per hold.** Keeps every hold with its start, end and reason, so a job held twice
  has two records and later counts are simple. Picked.
- B. Reason columns on the job. Less to build, but each new hold overwrites the last one.
- C. Save the reason as a job note. Nothing new to store, but it can't be counted or shown reliably, and a note can
  be deleted.

## The hold window
- Title: "Why is 41004 on hold?"
- **Reason** (required), one of: Material, Missing info, Proof, Setup error, Equipment, Quality, Customer change.
- **Waiting on** (required), typed, up to 60 characters.
- **What is missing** (optional), up to 500 characters.
- **Your name**, filled in with the name last used on this PC, like the other name prompts.
- **Put on hold** stays off until reason, waiting on and name are filled in. Cancel changes nothing, and the Set
  status box goes back to the real status.

It opens from all three places that can hold a job: **Put on hold** in the job pane's ⋯ menu, **Set status**, and
**Hold job** in Roll tracking. Put on hold and Hold job now also show for Pending jobs.

## Where the reason shows
- **Job pane and Roll tracking:** a band under the job header: "Proof: waiting on Dana", what is missing, who held it and
  when, and a **Change** button. Change opens the same window filled in and keeps the original start time.
- **Jobs table:** under the On Hold label, "Proof, waiting on Dana".
- **Handheld:** the same line on the job page and on the roll card.
- **Activity:** "41004 set to On Hold: Proof, waiting on Dana", and lines for a changed reason and for the end of
  the hold, with how long it lasted.

A job already on hold when this ships has no record. It shows "No reason yet" with an **Add reason** button and
otherwise works as before. Adding a reason keeps the old hold time from the activity log.

## Ending a hold
- **Resume job** puts the job back to Pending if it was held before starting and no roll has started since.
  Otherwise it goes to In Progress. Today it always goes to In Progress. A held job with no record also goes to
  In Progress, as now.
- Any other status change (Complete, Cancelled, Set status) ends the hold too.
- Archiving does not end a hold. It stops counting in Needs attention, as now.

## Starting a roll on a held job
- The server refuses the start and sends back the hold. The page shows "41004 is on hold: Proof, waiting on Dana.
  Start roll 3 anyway?" with **Go back** and **Start anyway**.
- Start anyway starts the roll, leaves the job On Hold, and logs "started while on hold" with the name.
- It applies to anything that sets a roll running: choosing a printer for a roll that has not started, starting,
  resuming a paused roll, and reopening a finished one, for one roll or several, on the desktop and the handheld.
- It does not ask when a roll is paused, reset, marked done, or moved to another printer while running.

## Needs attention
- The hold line shows once 1 working day has passed: the same clock time on the next working day. Held Monday 14:00
  shows Tuesday 14:00; held Friday 14:00 shows Monday 14:00. Saturdays and Sundays don't count. Holidays do, because
  the app has no holiday list.
- Text: "Waiting on Dana for 2 working days", with customer, reason and what is missing on the detail line. Button:
  **Update**, which opens the hold window.
- With no record: "On hold for 2 working days with no reason". Button: **Add reason**.
- Notes no longer hide the line. **Later** still does. "Until something changes" compares the start time, reason,
  waiting on and what is missing, not the day count.

## Server and data
- Migration 8 adds `job_holds`: `id, job_id, reason, waiting_on, note, held_at, held_by, from_status, ended_at,
  ended_by`. `job_id` deletes with the job. A unique index allows one open hold (`ended_at` empty) per job.
- `PATCH /api/jobs/<id>` with status On Hold needs `hold: {reason, waiting_on, note}`. Without it the answer is 400
  "Choose a reason and who the job is waiting on. Refresh the page if you don't see these boxes.", which covers a PC
  with an old page open. If the job is already On Hold, the same call changes the open record, or adds the missing one.
- The status, the hold record and the activity line are saved together or not at all.
- `/api/jobs`, `/api/jobs/<id>` and `/api/floor` return `hold` (or null) for a held job. The job detail also returns
  `resume_to`, so the Resume button and the server agree.
- The roll routes (`_set_rolls`, `api_roll_printer`) answer 409 with `hold` unless the request has `hold_ok: true`. The
  check runs after the job is locked. The handheld's `api()` must keep the answer's data so it can show the reason.
- `attention.py`: `_hold` reads `job_holds`, falling back to the activity log. `HOLD_DAYS` goes away.
- `restore_backup.py`: holds are copied and compared with their job, like notes, and a backup made before this table
  existed still restores.

## Tests
- pytest:
  - hold needs both answers, and an unknown reason is refused;
  - hold from Pending and from In Progress, change a reason, add one to an old hold;
  - Resume to Pending and to In Progress, including when a roll started during the hold;
  - Complete and Cancelled end the hold, and a second hold makes a second record;
  - each roll route asks on a held job, passes with `hold_ok`, and does not ask for pause, reset, done or a move;
  - the 1 working day edge on a weekday, over a weekend and for a hold made on Saturday;
  - a note does not hide the line, and Later until something changes stays hidden as days pass;
  - migration 8, and a restore with and without the table.
- Update the current tests that expect 2 days, a note hiding the line, and no Hold on Pending jobs.
- Browser test in the sandbox: all three ways to hold, change, resume, start anyway on desktop and handheld, light and
  dark, phone width.
- `CHANGELOG.md`: one Added line and one Changed line under Unreleased.

## Calls I made (check these)
- The seven reasons are fixed in code, with no "Other".
- **Your name** is asked for. The samples showed "Held by Sam" but had no box for it.
- Start anyway leaves the job On Hold, because one roll can run while the rest still wait.
- Marking rolls done on a held job never asks, because that work has already happened.
- Old holds that were quiet because they had a note will show in Needs attention on the first day.

**Left to the builder:** spacing and type within the existing styles, and exact wording of the log lines.
