# Roll groups implementation plan

**Goal:** show which database file each roll prints from, and keep jobs over 100 rolls readable.
**Spec:** `docs/superpowers/specs/2026-12-22-roll-groups-design.md`
**Architecture:** pure functions between the `roll-tracker-logic` markers in `templates/index.html` build a tree of
groups; `rollBatchesHtml` draws it. No server or database change.

## Review focus
- A file smaller than a roll: one section per roll is noise, so no sections, only row tags.
- A ten that straddles two files: split between the two sections, with separate fold state.
- The selected roll sits in a group the user closed: selecting it opens every group above it.
- Added data on an unsplit job: sections "Original" and "ADD1".
- A filter with matches in closed groups: they open.

## Task 1: grouping logic (test first, `tests/roll_tracker_test.js`)
- [x] `rtGroups(rolls, fileOf) -> [{key, kind: 'file'|'hundred'|'ten', file, rolls, kids}] | null`; null means plain rows
- [x] `rtGroupPath(groups, n) -> [key]`: every group above roll n
- [x] `rtGroupOpen(rolls, state, selected, big) -> bool`: the default before the user opens or closes it

## Task 2: draw it (`templates/index.html`)
- [x] Nested headers with progress and running count; file tag and second range on rows; fold state per filter
- [x] Demo jobs in `mock_demo/seed_demo.py`: 240 rolls in two files with a crossing roll, and 230 rolls in one file
- [x] `CHANGELOG.md` and `help/app/guide.md`
- [x] Check in the sandbox at desktop and tablet width, then run the full test suite
