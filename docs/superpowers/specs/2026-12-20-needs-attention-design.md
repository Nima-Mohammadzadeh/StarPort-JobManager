# Needs attention list (design)

**Why:** some things slip without anyone noticing: a roll left running overnight, a job that's done but never marked
Complete, a hold nobody explained, a job due tomorrow that hasn't started, a missing proof. Today the office finds
these by reading down the jobs list. This adds one short list at the top of Jobs. It shows only what needs someone,
and each line has the button that deals with it.
Samples: https://claude.ai/artifact/Kh8L5y6pDTve2tp11pvJYv (first section).

**Goals:** see what has slipped without scanning the list. Fix each item in one click.
**Non-goals:** email or pop-up alerts, lists per person, rules edited in Settings, saved views.
**Anti-goals:** a list that is always long, so people stop reading it (Late is one line for this reason). The list
never changes a job by itself: only its buttons do, and each button does just what it says.

## Approaches (picked: A)
- **A. The server works the list out each time Jobs asks for it.** It is always current and stores nothing that can
  go stale. Lines that depend on the clock (overnight, due soon) appear by themselves. Picked.
- B. The page works it out from the job list it already loads. Every refresh would get heavier for every PC, and
  Later would end up saved per browser.
- C. Save each alert as a record when something happens, and close it when fixed. Clock-based lines would need a
  timer job, and the stored alerts could drift from the real job state.

## Where and how it looks
- A panel to the right of the job table, above Priority and Activity (above the table on narrow windows). Its header reads "Needs attention" with the count, and it
  folds down to that one line. Each PC remembers whether it is folded.
- When nothing needs attention, the panel is not shown.
- The Jobs item in the sidebar shows the count in an amber badge.
- Each line has a kind label, the ticket number, one sentence, a smaller detail line, one main button and **Later**.
  Clicking the ticket opens the job pane.
- Lines are ordered by rule, in the table order below, then by due date. After 3 lines, a "Show all (N)" link
  shows the rest, and "Show less" folds them back.
- The panel refreshes when Jobs loads and whenever the 15-second check refreshes the job list.

## The six lines
Only open jobs count: Pending, In Progress or On Hold, and not archived. "Today" means the host PC's local date.

| Kind | Shows when | Sentence | Button |
|---|---|---|---|
| Left running | A roll is running or paused and was started before midnight today. One line per job, listing its rolls. | "Roll 4 has been in progress since yesterday 16:40", with the encoder and printer on the detail line | **Open roll**: Roll tracking at that roll |
| Ready to complete | The job has rolls, every roll is complete or verified, and the job is not Complete | "All 3 rolls are done but the job is still In Progress" | **Mark complete**: the same status change and name prompt as the job pane |
| On hold | On Hold for more than 2 days, with no note added since it was held. The hold time is the latest "set to On Hold" entry in the activity log, or `updated_at` if there is none. | "On hold for 6 days with no note saying why" | **Add note**: opens the job pane with the note box focused |
| Due soon | Pending or In Progress, due today or on the next working day (Monday counts as next for Friday), and no roll started | "Due tomorrow and no roll has started" | **Add to Priority**, or **Open job** if it is already on the Priority list |
| No proof | The job's saved proof result is "missing" (see below) | "No approved proof was found when the job was made" | **Open folder** |
| Late | Any open job is past its due date. One line for all of them. | "12 jobs are past their due date", with the oldest on the detail line | **Show them**: sets the Status filter to a new **Late** option |

## Later
- The menu has three choices: **Until tomorrow** (back at midnight), **For 3 days** and **Until something changes**.
- A hidden line is hidden on every PC. It asks for a name with the usual "who is doing this" prompt, and hovering
  over the Hidden list shows who hid it and until when.
- **Until something changes** saves the facts behind the line: roll states, hold time and note count, due date,
  proof result, or for Late the count and the oldest job. The line comes back as soon as those facts differ.
- A "Hidden (N)" link at the end of the panel lists hidden lines, each with **Show again**.
- Expired hides are deleted when the list is read.

## Recording the proof result (new)
- New column `jobs.proof_status`, set when a standard job with a UPC is made:
  - `found`: a proof was copied in;
  - `missing`: none was found, the registry wasn't reachable, or the PDF was missing.
- Also logged in the job's activity, with the warning text, as kind `proof_missing`.
- When a file is uploaded to the job's Proof folder through the app, `missing` becomes `added`.
- Jobs made before this change, and Special jobs, stay NULL and never show the line.
- A new migration step adds the column. Later, a proof may become a requirement of job setup (see `docs/ideas-later.md`).

## Server
- The rules live in a new module, `attention.py`, as plain functions taking `conn` and `now`, so tests can fix the
  clock.
- `GET /api/attention` returns `{items, hidden}`. Each item has `key`, `kind`, `job_id`, `ticket`, `text`, `detail`,
  `action` and `facts`.
- `POST /api/attention/hide` takes `{key, mode, facts, who}`. `POST /api/attention/unhide` takes `{key}`.
- New table `attention_hidden(key PRIMARY KEY, until, facts, hidden_by, hidden_at)`, added in the same migration step.
- A key is the kind plus the job id, or `late`.

## Tests
- pytest for each rule with a fixed `now`:
  - the midnight boundary;
  - Friday to Monday for Due soon;
  - a note before and after the hold;
  - verified rolls counting as done;
  - archived, Complete and Cancelled jobs never showing.
- pytest for the three Later modes and Show again, and for the migration.
- pytest for `proof_status` on job creation (found and missing) and on upload to Proof.
- A browser test in the sandbox: the panel shows and folds, each button does its job, Later hides, and the sidebar
  count is right.
- `CHANGELOG.md`: one Added line under Unreleased.

## Calls I made (check these)
- Thresholds are fixed in code, not set in Settings: midnight, 2 days on hold, the next working day.
- On Hold jobs are left out of Due soon, because the hold line already covers them.
- Rolls that never ran and are left `pending` don't count as "left running".
- A line cap of 8 before "Show all".

**Left to the builder:** spacing and type within the existing styles, the wording of detail lines, and the order of
lines that share a kind and a due date.
