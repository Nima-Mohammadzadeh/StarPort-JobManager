---
name: idea-board
description: Use when the user wants feature ideas, a dashboard overhaul, ease-of-use or workflow improvements, or "examples from professional software" for this app, and wants to see and choose between options before planning. Triggers include "show me ideas", "look at what other software does", "at least 10 examples", "let's plan features", "what could we add", or "show me samples of these".
---

# Idea board

## Overview

Ideas are shown, not listed. Each idea is a card with a small mock-up drawn
with the app's own data, and the user picks cards with a button and copies
the picks back into the chat. Picks then get a second page of full-size
samples before any spec is written.

Run it inside superpowers:brainstorming: the board is how you present
options, and brainstorming still owns the design and the spec.

## Round 1: the board

1. **Read the app first.** Before you think of ideas, find out:
   - what each screen does;
   - what the database already records, and what it does not;
   - what features are missing;
   - the real names it uses: customers, statuses, ticket numbers.

   Find past mock-ups too (screenshots, docs, old plans) so that ideas the
   user has already seen get tagged.
2. **Find 10 or more real products** whose pattern fits this kind of work.
   For a shop floor app, look at MES and shop-floor tools, production
   scoreboards, kitchen displays, triage inboxes and parcel tracking, not
   only generic project tools. Read each product page with WebSearch or a
   fetch. Cite only pages you read.
3. **Build the page from [board.html](board.html).** Copy it to the
   scratchpad, fill in `IDEAS`, set `KEY`, and replace every `TODO`. Each
   idea has these fields:

   | Field | What goes in it |
   |---|---|
   | `from`, `fromWhat` | The product, and the one pattern borrowed from it |
   | `title`, `idea` | What it becomes in this app, in two or three plain sentences |
   | `mock` | HTML built from the template's pieces (`.row`, `.chip`, `.tiles`, `.kpis`, `.steps`, `.toast`, `.tabs`, `.sel`, `.chk`, `.pal`), filled with the app's own names, numbers and statuses |
   | `area` | One of the areas the user named; it must match a filter button |
   | `size` | `s` (a day or two), `m` (about a week) or `l` (more) |
   | `data` | "Uses what's recorded now", or what new data it needs |
   | `seen` | `true` if a mock-up of this idea already exists |

   Fill in the three bottom panels: what the app records, what it lacks,
   and the source links.
4. **Check it in a browser**, light and dark, at desktop and phone widths,
   with no console errors. Then create the artifact: read
   `guide(topic: "pages")` and `guide(topic: "design")` first, and publish
   it with `publish_files`.
5. **Reply in three lines:** the link, how to pick ("Pick, then Copy my
   picks and paste them here"), and any idea that needs data the app does
   not record yet.

## Round 2: samples of the picks

When the user pastes their picks:

1. Build one samples page. Give each pick a full-width section that shows
   the idea as it would sit in the real screen, at real size, with real
   data, and with its states (empty, busy, after the action).
2. Under each sample, list **Decisions still open**: the two to four
   questions that change what gets built, such as where it goes, which
   rules count, and what the button does. Give each a **My pick** answer
   and a one-line reason.
3. Create it as a separate artifact and link it. The user's answers to the
   open decisions are the input to the design, which goes back to
   brainstorming.
4. Write picks the user puts off to a reminder file (for example,
   `docs/ideas-later.md`) in their order, each with its source and size.

## Quick reference

| Do | Because |
|---|---|
| Draw every mock-up with the app's own data | The user judges the idea in their own world, not a stock photo |
| Name the product and the one pattern taken from it | Users trust and remember "Linear's triage inbox" more than "an inbox" |
| Use a Pick button and Copy my picks, stored in `localStorage` | Choosing takes one click and survives a reload; the paste-back is exact |
| Tag size and data needed on every card | The hidden cost shows before the user commits |
| Run a samples round before the spec | Open decisions come out while they are cheap to change |

## Common mistakes

- Listing the ideas in chat with "I can build a page if you like". The page
  is the deliverable.
- Using generic products (Jira, Trello) when a closer industry tool exists.
- Making the user type numbers, or capping their picks at three. Let them
  pick freely and copy.
- Going from picks straight to a spec without the samples round.
- Filling mock-ups with lorem ipsum or invented features the app could not
  support without new data, without saying so on the card.
