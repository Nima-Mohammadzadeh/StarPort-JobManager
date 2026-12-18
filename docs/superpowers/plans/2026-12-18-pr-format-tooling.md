# PR and commit format tooling Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** One concise format for commits and PRs, applied automatically by contributors' Claude and offered to humans by GitHub.

**Architecture:** A GitHub PR template, a project skill that tells Claude how to write commits and PRs, and a short `CLAUDE.md` section pointing at it. No CI or hooks.

**Tech Stack:** Markdown only.

**Spec:** `docs/superpowers/specs/2026-12-18-pr-format-tooling-design.md`

## Global Constraints

- Each new file stays under about 40 lines.
- Commit and PR title style: `Area: imperative summary`, 60 characters or fewer.
- Delete template sections that don't apply; never fill them with "N/A".
- Keep session-required attribution trailers on commits and PR bodies.
- Per `CLAUDE.md`: this change is not user-visible to operators, so no CHANGELOG line; no version bump.

## Review Focus

- Release PR: template must not push a version bump onto feature PRs.
- Doc-only or test-only PR: Changelog section should read "not user-visible", not demand a line.
- Claude creating a PR through `gh api` with its own body: skill must say to follow the template headings.
- Merge commits and attribution trailers must not be flagged as format violations.
- Very small fixes: Summary may be one line.

---

### Task 1: PR template

**Files:**
- Create: `.github/pull_request_template.md`

- [ ] **Step 1:** Write headings `## Summary` (1-3 lines: what and why), `## What users will see` (or "Nothing"), `## Tested` (what was run), `## Changelog` (`- [ ] Line added under Unreleased in CHANGELOG.md` / `- [ ] Not user-visible`), `## Screenshots` (UI changes only), `## Release PR` (`- [ ] APP_VERSION, VERSION, README title and CHANGELOG match; tag vX.Y.Z after merge`). Each has a one-line HTML comment hint.
- [ ] **Step 2:** Verify: `wc -l .github/pull_request_template.md` is under 40 and `grep -c '^## ' .github/pull_request_template.md` prints 6.
- [ ] **Step 3:** Commit `PR template: add concise sections`.

### Task 2: write-pull-request skill

**Files:**
- Create: `.claude/skills/write-pull-request/SKILL.md`

**Interfaces:** Consumes the headings from Task 1.

- [ ] **Step 1:** Frontmatter `name: write-pull-request`, description: use when committing, or opening or updating a pull request in this repo.
- [ ] **Step 2:** Body sections: **Commits** (`Area: summary`, body 0-3 short lines on why, attribution trailers kept), **PR title** (same style), **PR body** (use `.github/pull_request_template.md` headings exactly, remove inapplicable sections), **Before opening** (CHANGELOG line present for user-visible changes; no version bump unless release PR), **Style** (plain words, no emojis, no file-by-file lists, no "This PR" openers, no restating the diff).
- [ ] **Step 3:** Verify: file under 40 lines; frontmatter parses (`head -5`).
- [ ] **Step 4:** Commit `Skill: write-pull-request`.

### Task 3: CLAUDE.md pointer

**Files:**
- Modify: `CLAUDE.md`

- [ ] **Step 1:** Append `# Commits and pull requests`: 3 lines: follow the `write-pull-request` skill and PR template; keep messages, PR text and docs short and plain; say what changed and why, not what the diff already shows.
- [ ] **Step 2:** Verify existing Release rules text unchanged: `git diff CLAUDE.md` shows additions only.
- [ ] **Step 3:** Commit `CLAUDE.md: point at PR and commit format`, then push `claude/zealous-clarke-g1debi`.

### Follow-up (separate PR, not in this plan)

README de-bloat with before/after for review.
