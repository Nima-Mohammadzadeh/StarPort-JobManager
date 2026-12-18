# Release rules

- Every user-visible change adds a line to `CHANGELOG.md` under **Unreleased** (Added / Changed / Fixed),
  in the same pull request. Do not bump the version in feature PRs; that keeps open PRs from conflicting.
- A release is its own small PR: move the Unreleased lines under `## [X.Y.Z] - date`, set `APP_VERSION`
  in `app.py`, `VERSION` and the README title to the same number, then tag the merge commit `vX.Y.Z`.
- Features = MINOR, fixes only = PATCH, breaking = MAJOR.

# Commits and pull requests

- Follow the `write-pull-request` skill and `.github/pull_request_template.md`.
- Keep commit messages, PR text and docs short and plain.
- Say what changed and why, not what the diff already shows.
- Name branches `type/short-topic` (see the skill).
