---
name: write-pull-request
description: Use when committing, or opening or updating a pull request, in this repo. Keeps commits and PRs short and in one format.
---

# Writing commits and pull requests

Say what changed and why. Don't restate the diff.

## Commits
- Subject: `Area: imperative summary`, 60 characters or fewer. Example: `Jobs screen: add priority tab`.
- Body is optional: 1-3 short lines on why, not what.
- Keep any attribution trailers the session requires.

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
