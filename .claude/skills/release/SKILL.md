---
name: release
description: Use when asked to release, ship or publish a new version of Job Manager.
---

# Release

The person saying "release it" is the go-ahead for steps 1 to 5. Every tag goes straight to the host PC's updater.

1. `git fetch`. Start `release/X.Y.Z` from `origin/main`. Features = MINOR, fixes only = PATCH, breaking = MAJOR.
2. Move the **Unreleased** lines of `CHANGELOG.md` under `## [X.Y.Z] - date`. Check they are the lines merged since the last
   tag (`git log vA.B.C..origin/main`): a merge can leave them under an already released version.
3. Set `APP_VERSION` in `app.py`, `VERSION` and the README title to X.Y.Z. Run the full suite.
4. Open the pull request (`write-pull-request` skill).
5. Merge it with a normal merge once its checks pass. If GitHub refuses, say so and stop.
6. `.github/workflows/release.yml` tests the merge commit and tags it. Don't push tags yourself.
   Check the run passed, then that the updater finds the tag:
   `python -c "import update; print(update.latest_release())"`.

Report what was run, and what was not (Windows, the host PC).
