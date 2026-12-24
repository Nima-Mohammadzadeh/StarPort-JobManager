# Screens: developer reference

One page per screen, for people and Claude changing the code. How to *use* a screen is in `help/app/guide.md`; don't
repeat it here.

| Screen | Page |
| --- | --- |
| Jobs | [jobs.md](jobs.md) |
| Job details pane, New job and Batch add, Roll tracking, Archive, Proofs, Templates, Tools, Settings, Help, Floor, Rewind | not written yet |

## What each page has

1. **Parts**: what is on the screen, and the element, functions and routes behind each part.
2. **Data**: what it reads, what it saves, and what is kept on the PC only.
3. **Refreshing**: when it reloads.
4. **What breaks**: what else depends on it.
5. **Known problems**: faults seen in the code that nobody has fixed yet. Delete the line when one is fixed.
6. **Tests** to run after a change.

Name functions, element ids and routes, not line numbers: line numbers go stale with every edit. A pull request that
changes a screen updates its page.

## Shared by every desktop screen

All desktop screens are in `templates/index.html`. Each is a `<section class="view" id="v-...">`.

| What | Where | Notes |
| --- | --- | --- |
| Switching screens | `showView()` | Closes the open pane, then calls that screen's load function. |
| Calling the server | `api()` | Adds the `X-Operator` name and turns failures into an `Error` with `status` and `data`. |
| Escaping | `esc()` | Use it on all text put into HTML. |
| Saved choices | `pref()`, `setPref()` | `localStorage` keys that start with `jm_`. Kept per browser, never on the server. |
| Live refresh | `poll()` | Asks `GET /api/stamp` every 15 seconds and reloads the open screen when the stamp changes. |

**A save must change the stamp, or other PCs won't see it.** `api_stamp()` watches the number of jobs, the newest
`jobs.updated_at`, the newest `activity` row, the priority version, hidden Needs attention lines and `proof_log`. It does
not watch `job_rolls`, `job_ready` or `job_holds`. A route that only writes to those must also call `log_activity()` or
set `jobs.updated_at`.
