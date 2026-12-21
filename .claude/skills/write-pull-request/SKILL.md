---
name: write-pull-request
description: Use when committing, or opening or updating a pull request, in this repo. Keeps commits and PRs short and in one format.
---

# Writing commits and pull requests

Say what changed and why. Don't restate the diff.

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
- Delete sections that don't apply (Screenshots, Release PR). Never write "N/A".
- A tiny fix can have a one-line Summary.

## Before opening
- User-visible change: a line exists under **Unreleased** in `CHANGELOG.md`.
- No version bump unless this is a release PR.

## Style
- Plain words. No emojis, no marketing language, no "This PR..." openers.
- No file-by-file lists.
