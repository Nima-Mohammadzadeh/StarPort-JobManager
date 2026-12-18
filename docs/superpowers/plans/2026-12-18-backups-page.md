# Backups page Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans. Steps use checkbox (`- [ ]`) syntax.

**Goal:** Settings → Backups leads with a health card, shows the schedule and recent backups side by side, and folds the data table away.
**Architecture:**
- A pure `bkSummary(backups, health, warnings)` builds the card's level, title and lines. It sits between the `/* backups-logic:start/end */` markers and is tested in Node.
- `loadDataPanel` and `loadBackups` render into the new layout. All existing ids are kept.
- `shoot.js` takes before and after screenshots and runs the checks.
**Spec:** `docs/superpowers/specs/2026-12-18-backups-page-design.md`

## Global Constraints
- Titles, by level: ok "✓ Backups are healthy", warn "⚠ Backups need attention", bad "✗ Backups are not safe".
- Unchanged ids: `#dp-warn`, `#dp-rows`, `#dp-bk`, `#dp-verify`, `#s-bdir`, `#s-bint`, `#s-bkeep`, `#s-bauto`, `#blist`. The status panel stays `#data-panel`.
- Exactly one "Back up now" button.
- The data table goes in `<details id="dp-where">`, closed by default, with the summary "Where your data lives (N places)".
- Recent backups: newest first, 5 shown, plus a "Show all (N)" button when N > 5.
- The top-bar `#backup-status` chip runs `showView('settings'); setSettingsSection('data')`.
- CHANGELOG gets one line under Unreleased → Changed. No version bump.
- Screenshots at 1920x1080 and 820x1180. Use the sandbox only.

## Review Focus
- **No backups yet** (a fresh sandbox): the card says "No backups yet" and the list says so too. Covered by the `empty state` check before the first backup finishes.
- **Folder on this PC only** (the sandbox default): the card is amber, and the warning sentence names the fix. Covered by the `this PC warning` check.
- **More than 5 backups:** "Show all" expands the list. Covered by the `show all` check, after 6 × Back up now.
- **Check the latest backup:** the result shows under the card buttons. Covered by the `check result` check.
- **Tablet width:** the two columns stack and there is no horizontal scroll. Covered by the `tablet` check.

### Task 0: Before screenshots
- [ ] Write `docs/superpowers/screenshots/backups-page/shoot.js` with shots `1-backups` (1920, viewport), `2-backups-full` (1920, full page) and `3-tablet` (820, full page). Run `before` and commit.

### Task 1: Health card, two columns, folded table
- [ ] Write failing Node tests in `tests/backups_test.js` for `bkSummary`:
  - ok level → the ok title;
  - newest set → the first line contains the age text and file name;
  - no newest → "No backups yet";
  - `explicit:false` → the location line contains "on this PC only";
  - `auto:false` → "Automatic backups are off";
  - verify ok and failed → "Last check passed" and "Last check failed";
  - the warnings' texts are returned as `warnings`.
  - Add `test_backups_node_tests` to `tests/test_roll_tracker.py`.
- [ ] Write failing checks in `shoot.js`: `card first`, `one back up now`, `table folded`, `this PC warning`, `empty state`, `check result`, `show all`, `tablet`.
- [ ] Implement `bkSummary`, the markup and CSS, and the chip fix. Add the CHANGELOG line.
- [ ] Restart the sandbox. All checks must pass, and so must the full pytest suite. Look at the before and after pairs, then commit.
