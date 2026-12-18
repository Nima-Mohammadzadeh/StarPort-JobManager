# Tools and Settings layout Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Tools gets a left menu like Settings and shows one tool at a time. Settings merges "Data and backups" and "Backup schedule" into one **Backups** section, leaving 6 sections.

**Architecture:** All changes are in `templates/index.html`.
- A pure `pickSection(saved, keys, fallback)` chooses which section to show from the saved preference. It lives between the `/* sections-logic:start */` and `/* sections-logic:end */` markers and is tested in Node. Settings and Tools both use it.
- Tools reuses the Settings layout classes (`.set-layout`, `.set-nav`).
- Before and after screenshots, plus checks, come from a Playwright script in the sandbox.

**Spec:** `docs/superpowers/specs/2026-12-18-ui-layout-refactor-design.md`, section 3.

## Global Constraints

- Settings menu order: **Backups, Printers, This PC, Tablets and handhelds, Shared settings, Import old app.**
- **Backups section:** the backup status table (the old Data and backups panel) is followed by the schedule panel (folder, every, keep, automatic). The schedule panel's duplicate **Back up now** button is removed, and the one next to "Check the latest backup" stays.
- **Section keys:** Backups keeps the key `data`. A saved `setsec=backup` maps to `data`, and an unknown key falls back to `data`.
- **"This PC"** keeps its three panels unchanged.
- **User decision (2026-12-18): the Tools menu shows only on narrow screens.** When the app area is 1600px wide or less (`@container app (max-width:1600px)`), the menu shows one tool at a time. On wider screens, the three tools stay side by side as today and the menu is hidden. The checks run the menu at 1280x900 and the side-by-side view at 1920x1080.
- **Tools menu:** **Print roll sheet** (key `roll`), **Encoding database** (`db`) and **Serial numbers** (`serial`). One panel shows at a time. The choice is saved as `jm_toolsec` and defaults to `roll`.
- **Serial chip:** `openSerialTool()` (the top-bar chip) opens Tools on Serial numbers and focuses the UPC field.
- **Unchanged:** every id inside the panels stays the same, so the existing handlers keep working.
- **Menu buttons:** both menus use `aria-current="page"` on the selected button, as Settings does today.
- **Jinja:** never write `${{` inside a JS template literal.
- **Release rules:** add one CHANGELOG line under Unreleased → Changed, with no version bump.
- **Testing:** use the sandbox only.
- **Screenshot sizes:** 1920x1080 and 820x1180.

## Review Focus

- **Old saved Settings choice:** someone whose browser saved "Backup schedule" lands on Backups. Covered by a Node test and the "old backup choice" check.
- **Serial chip in the top bar:** it opens Serial numbers even when a different tool was last chosen. Covered by the "serial chip" check.
- **Back up now:** it appears exactly once in the Backups section. Covered by the "one back up now" check.
- **Tablet width:** the menu stacks above the panel with no horizontal scroll. Covered by the "tablet" check.
- **Hidden tools keep their typed values** when you switch tools and come back. Covered by the "values kept" check.

---

### Task 0: Before screenshots
- [ ] Write `docs/superpowers/screenshots/tools-settings/shoot.js <prefix>` in the style of the jobs-screen script.
  - Shots: `1-tools`, `2-tools-serial` (after `openSerialTool()`), `3-settings-backups` (Settings, Data and backups, before; Backups, after), `4-dark` (Tools) and `5-tablet` (Tools, full page).
  - Checks run only for `after`.
- [ ] Start the sandbox with `--reset` and run `node .../shoot.js before`. Expected: 5 PNGs and no errors. Commit with the message "Tools and Settings: before screenshots".

### Task 1: Section picker, Tools menu, merged Backups
- [ ] **Failing Node tests** in `tests/tools_settings_test.js`:
  - `pickSection('db', ['roll','db','serial'], 'roll') === 'db'`.
  - `pickSection(null, …, 'roll') === 'roll'` and `pickSection('bogus', …, 'roll') === 'roll'`.
  - `pickSection('backup', ['data','printers'], 'data') === 'data'`, because of the alias.
  - Add `test_tools_settings_node_tests` to `tests/test_roll_tracker.py`.
- [ ] **Failing checks** in `shoot.js`, each followed by its expected result:
  - `tools menu`: the `#tool-nav button` texts are `['Print roll sheet','Encoding database','Serial numbers']`, and exactly one `#v-tools .panel` is visible.
  - `switch tool`: clicking Encoding database shows `#db-upc` and hides `#t-customer`.
  - `values kept`: type `Acme` in `#t-customer`, switch to Encoding database and back, and the value is still `Acme`.
  - `tool remembered`: after a reload, Encoding database is still selected.
  - `serial chip`: `openSerialTool()` selects Serial numbers, shows `#ser-upc` and focuses it.
  - `settings menu`: the `#set-nav button` texts (ignoring the hidden egg button) are exactly the 6 names, in order.
  - `one back up now`: in the Backups section, exactly one visible button reads "Back up now", and `#s-bdir` and `#dp-rows` are both visible.
  - `old backup choice`: with `jm_setsec=backup` set before load, opening Settings shows Backups.
  - `tablet`: at 820, `scrollWidth <= innerWidth`.
- [ ] Run both. Expected: FAIL. Delete any `after-*.png` files that run wrote.
- [ ] **Implement `pickSection`** between the markers. Aliases: `{backup: 'data'}`. The Node tests pass.
- [ ] **Settings:**
  - Reorder the nav. Rename "Data and backups" to **Backups**, and remove the "Backup schedule" button.
  - Give the schedule panel `data-sec="data"`, move it straight after the status panel, rename its `h2` to "Backup schedule", and remove its "Back up now" button.
  - Rename the status panel's `h2` to "Backups".
  - `setSettingsSection` uses `pickSection` with the nav's keys.
- [ ] **Tools:**
  - Wrap `.tools` in `.set-layout` with `<nav class="set-nav" id="tool-nav" aria-label="Tools">` holding three buttons.
  - Give the panels `data-tool="roll|db|serial"`.
  - Add `setToolsSection(k)`, which saves `toolsec`, toggles `.show` and sets `aria-current`, plus CSS `#v-tools .panel[data-tool]{display:none}` and `.show{display:block}`.
  - Call `setToolsSection` on load with `pickSection(pref('toolsec',''), keys, 'roll')`.
  - `openSerialTool` calls `setToolsSection('serial')` and then focuses `#ser-upc`.
- [ ] Add the CHANGELOG line: "Tools: one tool at a time with a left menu. Settings: Data and backups and Backup schedule are one Backups section."
- [ ] Restart the sandbox and run `node .../shoot.js after`. Expected: all checks pass. Then run the full pytest suite. Expected: everything passes. Look at each before and after pair, stop the sandbox, and commit with the message "Tools and Settings: one section at a time, merged Backups".
