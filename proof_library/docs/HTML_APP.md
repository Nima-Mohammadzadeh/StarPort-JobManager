# The Proof Library HTML app (V3.0)

Since V3.0 every browser screen of Proof Library is **one HTML app in one folder, `app/web`**.
It is plain HTML, CSS and JavaScript: no frameworks, no build step, nothing to install.
A small Python host (`app/web_host.py`) on the server PC does only the jobs a browser can't:
it reads `Z:\Proofs` and the registry workbook, serves those files and PDFs, and answers a JSON API.

This guide is for the people changing the app. For using it, see [ONE_PAGE_WORKSPACE.md](ONE_PAGE_WORKSPACE.md).

## What is in `app/web`

| File | What it is |
| --- | --- |
| `index.html` | The page: header, the tab row, and one `<section id="panel-…">` per tab. |
| `css/app.css` | All styling. Colours are CSS variables at the top (`--accent`, `--ok`, `--warn`, ...). |
| `js/main.js` | Starts the app: reads `/api/info`, shows one Admin tab on a management host until sign-in, then the four admin tabs, switches tabs, sign-in and sign-out, refreshes every 15 seconds. |
| `js/core.js` | Shared helpers: `el()` builds elements, `put()` fills one, `api()` calls the host (adds the sign-in token), `msg()` shows a status line, `go()` opens another tab. |
| `js/find.js` | **Find a proof** (everyone, read-only). |
| `js/holds.js` | **Proofs on hold** (admin): approve and publish, or take off hold. |
| `js/newpdfs.js` | **New PDFs** (admin): the list, step 1 review, step 2 confirm and publish. |
| `js/followups.js` | **Follow-ups** (admin): renewals, missing items, approvals, active item list. |
| `js/reports.js` | **Reports** (admin): CSV downloads. |
| `label-spec/` | The **Label Spec Builder** (Build a proof tab). Still one self-contained HTML file, shown in the tab in a frame. |

Each tab's module exports `show()`, which fetches its data and draws the panel. To add a tab: add a
`<a class="ws-tab" data-tab="x">` and a `<section id="panel-x">` to `index.html`, write `js/x.js` with `show()`,
and add it to `ADMIN` (or the tab switch) in `js/main.js`.

Build pages with `el('tag', {attrs, text}, ...children)` rather than `innerHTML`. `text` is always plain text,
so customer names and file names can never inject HTML. The page's Content-Security-Policy also blocks inline
scripts, so keep all JavaScript in `js/`.

## Working on it on your own PC

You do not need the shared host, the Z: drive, or live data:

```sh
python tools/dev_server.py --demo
```

Then open <http://127.0.0.1:8765/>. It uses a temporary copy of the bundled sample registry (808 proofs) and an
empty proof folder, and turns Proof Management on with the temporary admin sign-in (user `Admin`, password `ADMIN1234`). `--demo` adds one
new PDF, one proof on hold and three linked jobs (10001-10003) so every tab has something to show. Other options: `--port 9000`, `--password "..."`,
`--read-only` (to see what QA PCs see).

Edit any file in `app/web` and refresh the browser: HTML, CSS and JavaScript changes need no restart.
Restart the dev server after changing a `.py` file. On Windows use the same Python as the launcher
(3.10 or newer); on a Mac or Linux any Python 3.10+ works.

## The host's API

Everyone (read-only):

| Call | Returns |
| --- | --- |
| `GET /api/info` | version, whether management is on |
| `GET /api/search?q=&customer=&size=&classification=&age=&review=&sort=&dir=&page=` | reviewed proofs, 50 a page, plus counts and filter choices |
| `GET /api/proof/<id>` | one proof's details |
| `GET /api/job/<job number>` | the proofs linked to a job, for Job Manager (see [Job numbers](#job-numbers)) |
| `GET /?job=<job number>` | opens the app already searching for that job |
| `GET /pdf/<id>` | the verified PDF (hash checked against the registry) |
| `GET /revision` | a number that changes when the registry changes |

Administrators (management host, signed in). All `POST`s send JSON with the header `X-CSRF-Token`
(`api()` in `core.js` does this for you) and must come from the same address as the page:

| Call | Does |
| --- | --- |
| `POST /manage/api/login` `{password}` / `POST /manage/api/logout` | sign in (sets a cookie, returns the CSRF token) / out |
| `GET /manage/api/session`, `GET /manage/api/summary` | signed in? / tab counts |
| `GET /manage/api/queue?q=&page=`, `POST /manage/api/scan` | new PDFs waiting / check folders now |
| `GET /manage/api/candidate?t=` | one new PDF and its detected fields |
| `POST /manage/api/preview` `{token, customer, item, size, classification, description}` | step 1: checks the fields, lists proofs it could replace, returns a one-time `plan` token |
| `POST /manage/api/publish` `{plan, choice, approval_date, artwork_confirmed}` | step 2: publishes (`choice` is `keep` or the number of the proof to replace) |
| `GET /manage/api/holds`, `POST /manage/api/holds/release` `{id, approval_date, approved_by, confirmed}`, `POST /manage/api/holds/cancel` `{id, reason}` | proofs on hold |
| `GET /manage/api/followups?q=&scope=&page=&selected=`, `POST /manage/api/followups/save`, `/item`, `/remove`, `/approval` | customer follow-ups (each change sends the `revision` it was based on, so two people can't overwrite each other) |

Errors come back as `{"error": "..."}` with an HTTP status; `api()` turns them into an exception with that message.
The server code is `app/web_api.py` (management) and `app/workspace.py` (search), wired up in `app/web_host.py`.

## Rules that stay in the host, not the page

The page only collects input. Every rule is checked again on the host, so changing the JavaScript can never
publish something it shouldn't:

- QA calls are read-only; held proofs never appear in search.
- Publishing needs an approval date within the rules and an explicit "I verified this exact proof" tick.
- A new PDF is rechecked (same file, same hash, same matching proofs) at the moment of publishing.
- Replaced PDFs are archived, never deleted; every workbook write is backed up first.
- Only files inside `app/web` are served, and only `.html .js .css .svg .png .ico .json`.

## Working together on GitHub

1. Add your partner as a collaborator: on GitHub open the repository, then **Settings > Collaborators > Add people**.
2. Each change on its own branch, then a pull request into `main`. Ask the other person to review it.
3. Run the tests before merging: in `app`, `python -m unittest test_v300_html_app test_v225_workspace`
   (the full list is in [DEVELOPER.md](DEVELOPER.md)).
4. Bump `app/version.py` when you cut a release, as before.

## What is still Python on purpose

- The **host** itself (`web_host.py`, `web_api.py`, the registry, scanner and publish code): browsers can't read
  `Z:\Proofs` or write the workbook.
- The **launcher** (`Launch_Proof_Library.bat` > Start everything): it starts the host and opens the app.
  Its right-click menu still has the older desktop windows and the setup dialogs (registry source, room network,
  hosted access). The browser app covers all daily work, so those desktop windows can be retired later.
- The older server-rendered pages (`/search`, `/manage/...`) still work for old bookmarks but the app no longer uses them.

## Job numbers

Since V3.3 the search box also takes a job number (`12345`, `Job 12345`, `job #12345`; since V3.4.2 also Job Manager's `JOB-0777`). Job Manager does not send job
numbers yet, so jobs are linked to proofs in **`<proof root>\_Job_Links\Job_Links.csv`**, which the host only reads:

```text
Job Number,Proof ID,UPC / Item,Customer,Label Size
12345,PF-87CC81B2C2E6CBFE,,,
12346,,087818100634,,
12347,,,AB&R,4 x 2
```

Only *Job Number* is required. A row finds its proof by Proof ID if it has one, otherwise by UPC / Item, otherwise by
Customer and Label Size. When Job Manager is linked up it can either write this file, open
`http://<host>:<port>/?job=12345`, or call `GET /api/job/12345` for JSON. The code is `app/job_links.py`.
