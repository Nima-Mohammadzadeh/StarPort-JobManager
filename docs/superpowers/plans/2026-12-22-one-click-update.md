# One-click update and revert Implementation Plan

**Goal:** `update.bat` installs the latest tagged release; `revert.bat` goes back to the one before.

**Architecture:** `update.py` uses only the standard library and runs from a temporary copy, so it can replace itself. It asks the
installed app for its paths, backup and database upgrade through short child processes. The app itself doesn't change.

**Spec:** `docs/superpowers/specs/2026-12-22-one-click-update-design.md`

## Constraints
- Only `api.github.com` and `codeload.github.com`, no token. Tags are `X.Y.Z` or `vX.Y.Z`; the highest number wins.
- The saved database goes back only when nothing was entered since the upgrade.
- Tests use temporary folders and fake downloads: no real install, network or port 5050.
- No version bump; one line under Unreleased in `CHANGELOG.md`.

## Tasks
- [x] **1. Get a release:** `latest_release`, `download`, `unpack` (refuses damaged, wrong version, protected files, paths outside).
- [x] **2. Replace and put back:** `apply_files`, `put_back`, `same_data`, the saved folder and `.update.json`.
- [x] **3. Update and revert:** `update(root)`, `revert(root)`, `update.bat`, `revert.bat`.
- [x] **4. Rehearse** on a throwaway install on port 5052: update, revert, and a revert that must stop.
- [x] **5. Docs:** README, `CHANGELOG.md`, `CLAUDE.md`. Full suite, review, commit.
