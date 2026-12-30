---
name: write-pull-request
description: Use when committing, or opening or updating a pull request, in this repo. Keeps commits short, and has every PR list all its changes in detail.
---

# Writing commits and pull requests

Commits are short. A pull request lists every change in detail, so the reviewer knows what is changing in the app
without working it out from the code.

## Commits
- Subject: `Area: imperative summary`, 60 characters or fewer. Example: `Jobs screen: add priority tab`.
- Body: a short bullet list that reads like patch notes, one line per thing a user would notice. No paragraphs.
  Leave the body out when the subject says it all.
- Keep any attribution trailers the session requires.

## Merge commits
- Title: the PR title and number, for example `Release 3.9.0 (#65)`.
- Message: the same patch-notes bullet list, not GitHub's default text.

## Branches
- Name: `type/short-topic`, lowercase, hyphens, 2-4 words.
- Types: `feat`, `fix`, `docs`, `chore`, `release`.
- Examples: `feat/new-job-window`, `fix/roll-sheet-print`, `docs/readme-trim`, `release/3.6.0`.
- No random suffixes or session ids.

## PR title
Same style as a commit subject.

## PR body
- Use the headings in `.github/pull_request_template.md` exactly.
- Delete sections that don't apply (Behind the screens, What does not change, Screenshots, Release PR). Never write "N/A".
- Summary: 1-3 lines on what changed and why.
- What users will see: list every change. Give each one its own `###` heading when there is more than one, and say:
  - what it does, and which screen, button or message it touches
  - its limits, numbers and defaults, and what happens when something is wrong
  - the number of the pull request it came from, when several were combined
- Behind the screens: database tables, columns and version, settings, folders on the share, new files and what each is for.
- What does not change: what a reviewer would worry about, such as serials, EPCs, data files and backups.
- Tested: what you ran and the result, and what was not tested.
- Check every line against the code, not against an older description.
- After every push that changes what the pull request does, update the description too.
- Detailed means complete, not wordy. A one-line fix still needs only a few lines.

## Before opening
- User-visible change: a line exists under **Unreleased** in `CHANGELOG.md`.
- No version bump unless this is a release PR.

## Style
- Plain words. No emojis, no marketing language, no "This PR..." openers.
- Describe changes by what they do. Name a file to say where to look, not as a list of every file touched.
