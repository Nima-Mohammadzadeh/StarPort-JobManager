# Inventory and sign-in Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: superpowers:subagent-driven-development.

**Goal:** Optional sign-in that unlocks a ribbon Inventory page, plus the suggestions box and Fill from ticket #.

**Architecture:** New modules in `jobmanager/`; routes in `app.py`; UI in `templates/index.html`. Most code is
ported from PR 81: `git diff 0ab807e...49bf755`, `git show 49bf755:<path>`. Main has moved since (modules now in
`jobmanager/`, `restore_backup.py` in `tools/`), so port by hand, don't cherry-pick.

**Tech Stack:** Flask, SQLite, openpyxl, werkzeug.security. No new dependencies.

**Spec:** `docs/superpowers/specs/2026-12-28-inventory-signin-design.md`

## Global Constraints
- Read `CLAUDE.md`. Never run the real `app.py` or anything in `tools/` against a real install; UI checks use `mock_demo` (port 5051).
- New modules live in `jobmanager/`, imported as `from jobmanager import x`. Tests use the `jm` fixture.
- No database migration step and no version bump: new tables are made on first use (`init_schema(conn)`).
- Tools that restore backups keep what is in the current database for every new table.
- Each user-visible change adds a line under **Unreleased** in `CHANGELOG.md` and updates `help/app/guide.md`.
- UI wording is short and plain. Escape all user text with `esc()`.
- Test run: `python -m pytest -q -n auto --basetemp=<scratch>`.
- Commit messages are `Area: imperative summary`, ending with:
  `Co-Authored-By: Claude Sonnet 5.6 <noreply@anthropic.com>` and
  `Claude-Session: https://claude.ai/code/session_01UeGnj8kPA7eoWhzkb32WKi`

## Review Focus
- Ribbon counts leaking to someone not signed in (activity log, job detail, meta, export URL).
- A sign-in surviving sign out, password reset or account removal.
- A restore bringing back a removed account or an old password, or dropping the current counts.
- Signing out while the Inventory page is open: it must leave the page and drop the data.
- Fill from ticket # leading to new serials for work that already has a range.

---

### Task 1: Optional sign-in

**Files:** Create `jobmanager/signin.py`, `tools/users.py`, `users.bat` (model: `restore_backup.bat`), `tests/test_signin.py`.
Modify `app.py`, `templates/index.html`, `tools/restore_backup.py`, `mock_demo/seed_demo.py`, `CHANGELOG.md`, `help/app/guide.md`, `README.md`.

**Interfaces (produces):**
- `signin.init_schema(conn)`; tables `signin_users(name PK COLLATE NOCASE, password_hash, created_at)`,
  `signin_sessions(token_hash PK, name, created_at, expires_at)`.
- `signin.set_password(conn, name, password)` (add or reset, ends that user's sessions; password 8+ characters),
  `signin.remove(conn, name)`, `signin.users(conn) -> list[str]`, `signin.check(conn, name, password) -> str|None`,
  `signin.start(conn, name, keep) -> token`, `signin.who(conn, token) -> str|None`, `signin.end(conn, token)`.
- `app.signed_in() -> str|None` and decorator `app.require_signin` (401 `{"error": "Sign in first."}`).
- `GET /api/me -> {"user": name|null}`, `POST /api/signin {name,password,keep}`, `POST /api/signout`.
- JS: `ME` (name or null), `onSignInChange()` called after load, sign in and sign out; CSS/HTML hook for Task 2.

**Values:** cookie `jm_signin_<port>`, HttpOnly, SameSite=Strict; keep = 90 days, otherwise browser-session cookie with 12 h
server expiry. Only the token's SHA-256 is stored. 5 wrong tries for a name from one address = 429 for 5 minutes.
Same message for a wrong name and a wrong password.

- [ ] Tests first: `test_signin_and_out`, `test_wrong_password_and_unknown_name_look_alike`, `test_five_wrong_tries_pause`,
  `test_reset_or_remove_ends_sessions`, `test_expired_session`, `test_nothing_else_needs_signin`,
  `test_restore_keeps_current_accounts` (a removed account stays removed; a reset password stays reset; no sessions carried).
- [ ] `tools/users.py`: `add <name>`, `remove <name>`, `list`; password typed with `getpass`, twice. `users.bat` prompts for these.
  Test it through its functions against the `jm` copy.
- [ ] UI: button at the bottom of `#sidenav`, below Help (works in the collapsed nav too); a small dialog with name,
  password, "Keep me signed in". Signed in: name and Sign out.
- [ ] Demo seed makes one account: `demo` / `demo-inventory`.
- [ ] Run tests, check in the sandbox with a screenshot, commit.

### Task 2: Ribbon inventory page and export

**Files:** Create `jobmanager/ribbon_stock.py`, `tests/test_ribbon_stock.py`, `tests/ribbon_use_test.js`.
Modify `jobmanager/ribbon.py`, `app.py`, `templates/index.html`, `tools/restore_backup.py`, `mock_demo/seed_demo.py`, docs.

**Consumes:** `require_signin`, `signed_in()`, `ME`, `onSignInChange()`.
**Produces:** `GET/POST /api/ribbon/inventory`, `GET /api/ribbon/inventory/export` (all `require_signin`), view `inventory`.

- [ ] Port PR 81's ribbon catalog, estimate, stock module, routes, settings (Shared settings) and the "pull N rolls"
  lines in New job, job details and Roll tracking. Port its tests, signed in.
- [ ] Differences from PR 81: it is its own page (not a Tools section); `who` is the signed-in name; **no
  `log_activity` for stock changes** (the stock log is the history).
- [ ] Nav button "Inventory" directly under Roll tracking, hidden unless `ME`. Signing out on the page returns to Jobs
  and clears the table. A 401 from any inventory call does the same.
- [ ] Export: `.xlsx` named `ribbon-inventory-YYYY-MM-DD.xlsx`. Sheet "Stock": Ribbon, Width, Color, On hand, Needed,
  Left, Reorder at, Status. Sheet "History": Date, Ribbon, Width, Change, On hand, Who, Why (all rows). Bold header,
  frozen top row, fitted column widths, numbers as numbers, text starting with `=` stored as text.
- [ ] Tests: `test_inventory_needs_signin` (GET, POST, export all 401), `test_no_counts_outside_inventory`
  (activity and job detail carry no on-hand figure), `test_export_has_both_sheets`, `test_restore_keeps_ribbon_count`.
- [ ] Run tests, sandbox screenshots signed in and out, commit.

### Task 3: Suggestions box and Fill from ticket #

**Files:** Create `jobmanager/suggestions.py`, `tests/test_suggestions.py`, `tests/test_tool_fill.py`.
Modify `app.py`, `templates/index.html`, `tools/restore_backup.py`, `mock_demo/seed_demo.py`, docs.

- [ ] Port PR 81's module, routes, UI and tests. Difference: the box and hub are a section of **Settings**
  (follow the other `data-sec` sections), not Tools. No sign-in needed.
- [ ] Port Fill from ticket # as it is (`/api/tools/from-ticket`, the Tools forms) with its tests.
- [ ] `test_restore_keeps_suggestions`.
- [ ] Run tests, sandbox screenshots, commit.
