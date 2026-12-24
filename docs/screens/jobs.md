# Jobs screen

The first screen: every job that isn't archived, what needs attention, what runs next and what just happened. Markup is
`#v-jobs` in `templates/index.html`. The job details pane that opens from it is shared with other screens and isn't
covered here.

## Parts

| Part | Element | Browser code | Server |
| --- | --- | --- | --- |
| Search | `#q-jobs` | `loadJobs()`, 250 ms after typing stops | `GET /api/jobs?view=active&q=` in `api_jobs()` |
| Status filter | `#status-sel` | `FILTERS`, `filterFn()`, `setStatusFilter()` | none, filters the loaded jobs |
| Group by, row density, fold all | `#group-by`, `#density-seg`, `#grp-toggle-all` | `setGroupBy()`, `setDensity()`, `toggleAllGroups()` | none |
| Job table | `#jobs-table`, `#jobs-body` | `renderJobs()`, `groupJobs()`, `dueHtml()`, `rollProgress()` | same as Search |
| Load error | `#jobs-err` | `loadErr()` | none |
| Needs attention | `#attn`, count `#attn-count` in the side menu | `loadAttention()`, `renderAttention()`, `attnAct()`, `attnLater()` | `attention.py`; `/api/attention`, `/api/attention/hide`, `/api/attention/unhide` |
| Priority | `#sp-priority`, `#pc-list`, `#pc-add` | `loadPriority()`, `renderPriority()`, `priorityChange()`, `prioritySave()` | `/api/priority` in `api_priority()` and `api_priority_change()` |
| Activity | `#sp-activity`, `#feed-list` | `loadFeed()`, `feedGroups()`, `feedBlocks()`, `feedWhat()` | `GET /api/activity?limit=150` in `api_activity()` |
| Priority and Activity tabs | `#side-tabs` | `setSideTab()` | none |

### Job table

- The server finds the jobs. The browser filters, groups and sorts them.
- Each word in the search must match one of: job number, customer, item, ticket, PO, UPC, item code or inlay.
- "Active" means not archived, so complete and cancelled jobs are listed until they are archived.
- Order inside a group: status (`JS_STATUS_ORDER`), priority, due date, ticket. Grouped by due date, status is skipped.
- Customer groups with a running job come first, then those with a pending one, then the rest (`jsCustomerOrder()`).
- Roll numbers and label counts come from `ROLL_SUMMARY` in `app.py`. Only finished rolls (`complete` or `verified`) count
  as encoded.
- Clicking a row calls `openJob()`. With the pane open, J and K step through the rows on screen (`stepJob()`).

### Needs attention

`attention.items()` works the list out from the database on every request. Nothing is stored except the hidden lines.
Each rule is a function in `RULES`:

| Rule | Shows when | Button |
| --- | --- | --- |
| `_running` | a roll was started before today and is still running or paused | Open roll |
| `_complete` | every roll is done but the job is still open | Mark complete |
| `_hold` | the job has been on hold for a working day or more | Update, or Add reason |
| `_due` | due by the next working day and no roll has started | Add to Priority, or Open job |
| `_proof` | the job's proof is missing, not approved, or not the current one | depends on the proof |
| `_late` | any job is past its due date (one line for all of them) | Show them |

**Later** saves the line's key and its `facts` in `attention_hidden`, for everyone. "Until something changes" compares the
facts, so changing what a rule puts in `facts` brings back every line hidden that way.

To add a rule: write the function, add it to `RULES` and its kind to `KINDS`, then add the words to `ATTN_KIND` and, for a
new button, `ATTN_ACT` and `attnAct()` in `index.html`.

### Priority

- The order is `jobs.priority_rank`, from 1. `_renumber_priority()` closes gaps and clears the rank of archived jobs.
- A new order sends every id. Ids the server doesn't have in the list are dropped, and ones the browser left out go last.
- Every change calls `_bump_priority()`, so other PCs refresh.

### Activity

- `log_activity()` writes the rows. `kind` decides where they show: kinds starting with `note` or `roll` have their own tab,
  and kinds in `FEED_ROUTINE` show only under **All**. Any other new kind shows under **Main**.
- `feedWhat()` shortens the message by cutting the job's name off the front and anything after " — " or "; ". Rolls read
  their count from a message ending in `(3 of 9)`. Changing how messages are worded can change what the feed shows.

## Data

| | |
| --- | --- |
| Reads | `jobs`, `job_rolls`, `job_holds` (through `holds.py`), `job_ready` (through `ready.py`), `activity`, `attention_hidden`, `proofs`, `proof_versions` |
| Saves | `jobs.priority_rank`, `attention_hidden`, `activity`, `app_settings.priority_version` |
| Kept on this PC | `jm_status`, `jm_group`, `jm_density`, `jm_collapsed`, `jm_sidetab`, `jm_attn_folded` |

This screen never takes or changes serial numbers. Its buttons can open windows that change a job, such as **Mark complete**;
those save through the job routes.

## Refreshing

- Opening the screen loads the jobs, activity and priority. Needs attention loads when the app starts.
- `poll()` calls `refreshList()` when the stamp changes. That reloads all four.
- Needs attention also reloads every 5 minutes, because time alone can add a line.

## What breaks if you change it

| Change | Also affects |
| --- | --- |
| `ROLL_SUMMARY` | Archive, Priority and Roll tracking (`api_floor()`) use the same fields |
| The answer from `/api/jobs?view=active` | Tools fills its job pickers from it (`loadTools()`) |
| `JOBS` | The Priority box looks tickets up in it |
| `#jobs-body tr[data-id]` | The job pane uses it for the selected row and J/K |
| `dueIso()` | `due_iso()` in `attention.py` is the same rule in Python. Change both. |
| A status name | `STATUS_COLOR`, `JS_STATUS_ORDER`, `FILTERS`, `jsIsLate()` and the `st-` classes here; `OPEN` in `attention.py` |
| Code between `jobs-screen-logic:start` and `:end` | `tests/jobs_screen_test.js` cuts out that block and runs it alone, so it can't use anything outside it |

## Known problems

Seen in the demo sandbox on 3.15.0.

- **Priority can't find a ticket while a search is typed.** `loadJobs()` replaces `JOBS` with the matches, and
  `priorityAddFromInput()` looks only there. It says "No open job with that ticket" for a job that is open.
- **A change made while a window is open can be missed.** `poll()` skips the refresh while a window (`.ov.on`) is open but
  still saves the new stamp. The screen stays out of date until the next change.
- **A slow search answer can replace a newer one.** `loadJobs()` doesn't check that an answer is for the latest search.
  `loadArchive()` does, with `AR_REQ`.

Limits rather than faults:

- The Status filter has no Cancelled choice. Cancelled jobs show only under **All**.
- Activity loads the newest 150 entries and filters after that, so **Notes** can look empty on a busy day.
- "Late" in the filter uses this PC's date. Needs attention uses the host PC's date.

## Tests

```bash
node --test tests/jobs_screen_test.js
python -m pytest -q tests/test_jobs_list.py tests/test_attention.py tests/test_holds.py tests/test_ready.py
```

No test covers adding, removing or reordering Priority jobs.
