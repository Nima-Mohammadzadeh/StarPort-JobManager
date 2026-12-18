# UI layout refactor: job pane, Jobs screen, Tools and Settings

## Why

Operators and office staff use Job Manager all day. Three places feel cluttered:

- The job pane shows up to seven equal-weight buttons in a row.
- The Jobs screen crowds five controls above the table, with the Priority card and Recent activity stacked beside it.
- Tools is one long scroll of three big forms, and Settings has overlapping backup sections.

The goal is less clutter and fewer clicks. Nothing operators use is removed.

## Goals

1. **Job pane:** next to the status button, only the three daily actions are out front:
   Roll tracking, Open folder and Edit details. Everything else goes in a ⋯ menu.
2. **Jobs screen:** search and Status stay out front. Group by, row density and collapse-all move into one
   **View** menu. Priority and Recent activity share one side column as two tabs.
3. **Tools and Settings:** Tools gets a left menu like Settings, showing one tool at a time. Settings merges
   "Data and backups" and "Backup schedule" into one **Backups** section, leaving 6 sections.

## Non-goals

- Jobs and Roll tracking stay separate pages. No merging.
- No split of `templates/index.html` into smaller files. That is a separate, later project.
- No change to what any action does, or to the Floor and Rewind pages.

## Anti-goals (a failure even if it works)

- An action people use daily ends up behind a menu, other than the ones the user chose to move.
- The Jobs table loses width or readability when the job pane opens.
- A setting or tool becomes harder to find than it is today.

## Approaches considered

- **A. Three small changes, one per area (chosen).** Each one is reviewed, shipped and reverted on its own,
  each with its own CHANGELOG "Changed" line. Order: job pane, then the Jobs screen, then Tools and Settings.
- **B. Split `index.html` into partials first.** This was rejected for now: a large change operators never see,
  touching every screen.
- **C. One combined change.** This was rejected because it is harder to review and one part's rework blocks the others.

## Design

### 1. Job pane (`renderDrawer` actions row in `templates/index.html`)

```
[ <status button> ]  [ Roll tracking ]  [ Open folder ]  [ Edit ]  ⋯
```

- The status button is unchanged: Start job, Mark complete, Resume job or Reopen job, depending on status.
- Roll tracking shows only when the job has rolls (as today). Open folder is disabled with no folder (as today).
- The ⋯ menu, in this order: Put on hold (In Progress only), Print roll sheet (disabled with no rolls), Add data,
  Add to or Remove from priority, Archive or Move back to jobs, Set status, then a separator and Delete job record….
- The button labelled "Edit" stays the same action and is named "Edit details" in the menu tooltip and aria-label.

### 2. Jobs screen

> **Update 2026-12-18 (user decision):** the View menu was built, reviewed in screenshots and dropped. Group by, row density
> and collapse-all stay in the bar where they were. Only the Priority/Activity tabs ship. The job pane is left as it is
> (it floats over the page), so the "covers the side column" line below no longer applies.

```
Jobs  [search………………]  Status ▾   View ▾
┌──────────────── table ────────────────┬─ Priority | Activity ─┐
```

- The View menu holds Group by, Row density and Collapse/expand all, with the current values shown.
  Choices are still remembered as they are today.
- The side column has two tabs, Priority and Activity. The last chosen tab is remembered per browser.
  The Activity filter tabs (Main, Notes, Rolls, All) stay inside the Activity tab.
- When the job pane opens, it covers the side column, not the table.

### 3. Tools and Settings

- Tools: a left menu with Print roll sheet, Encoding database and Serial numbers. One panel shows at a time,
  and the last tool used is remembered. The serial status chip in the top bar still opens Serial numbers.
- Settings: Backups (status, folder and schedule together), Printers, This PC, Tablets and handhelds,
  Shared settings, Import old app. "This PC" keeps its three parts under separate headings.

## Verification and review

- Each change is checked in the encoding-floor-sandbox with demo jobs, never the live database.
- **Each change ships with before and after screenshots** of the affected screen, at the same size and
  with the same demo data, plus dark theme and a tablet width where the layout changes.
- Existing tests pass. Each PR adds its CHANGELOG line under Unreleased → Changed and does not bump the version.

## Left to the builder

- Exact styling of the ⋯ and View menus, reusing the existing `jm-more` menu styles.
- Keyboard and focus behaviour for the new menus and tabs. They must work with the keyboard and close on Esc.
