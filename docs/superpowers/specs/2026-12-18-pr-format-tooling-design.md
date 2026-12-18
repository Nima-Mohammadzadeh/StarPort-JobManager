# PR and commit format tooling

## Why
Contributors use their own Claude to open PRs. Today there is no template, so titles, descriptions and commit
messages vary and run long. Goal: every PR and commit comes out short, consistent and easy to review, with no
effort from the contributor.

## Goals
- One PR format and one commit format, applied automatically by Claude and offered to humans by GitHub.
- Concise by rule: say what changed and why; no restating the diff, no filler, no marketing words.
- Enforce what `CLAUDE.md` already requires (CHANGELOG line, no version bump outside release PRs).

## Non-goals
- No CI check or commit hook (adds friction; revisit if the format drifts).
- No rewriting of existing history.
- README de-bloat is a separate follow-up PR (see below), not part of this change.

## Approaches
1. **Template + project skill + CLAUDE.md pointer (chosen).** Humans get the template in GitHub; Claude gets the
   skill and is pointed at it from `CLAUDE.md`. Light, no tooling to maintain.
2. Template only. Claude may ignore it when `gh` creates the PR body itself.
3. CI lint of titles/bodies. Strongest, but blocks PRs on wording and needs upkeep.

## Design
- `.github/pull_request_template.md`: Summary (1-3 lines, what and why), What users will see (or "Nothing"),
  Tested (what was run), Changelog (`[ ]` line added under Unreleased), Screenshots (UI only),
  Release PR (`[ ]` version/tag steps, only for releases).
- `.claude/skills/write-pull-request/SKILL.md`: how Claude writes commits and PRs.
  - Commit: `Area: imperative summary` (<=60 chars), optional body of 1-3 short lines on why. Keep any
    attribution trailers the session requires.
  - PR title: same style as the commit. Body: the template, with sections that don't apply deleted, not filled
    with "N/A".
  - Before opening: confirm CHANGELOG line exists and no version bump unless it is a release PR.
  - Style rules: plain words, no emojis or headings beyond the template, no file-by-file lists, no
    "this PR" openers.
- `CLAUDE.md`: a short "Commits and pull requests" section pointing at the skill and stating the
  concise-by-default rule for messages and docs.

## Follow-up (my call)
`README.md` is 155 lines of dense bullets that operators rely on. Trimming it risks losing setup detail, so it
gets its own PR after this lands, with a before/after you review. Specs under `docs/superpowers/` are left alone.

## Left to the builder
Exact wording of the template prompts and skill text; keep each file under about 40 lines.
