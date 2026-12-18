# New job window: layout (design)

Short design. Approved approach: do the layout from the user's mock first; Ribbon, Material,
the stock list and the proof ribbon hint come later, once we know where that data lives.

## Why
Operators and office staff create jobs all day on 1920×1080 PCs. Today's window is 980px wide and
almost the full screen tall (1030px), with a tall right column, a long template list and one
error message in the footer. The mock puts a whole job on one screen in the order people fill it
in, and shows each problem where it is.

## Goals
- The window fits a 1920×1080 screen with no scrolling for a normal standard job.
- The running totals sit in the title bar, beside "New job": Total, Serials, Rolls · DB files, Folder.
- Left column "Ticket and product": Job ticket # | Due date | PO # on one row; ticket message;
  Customer; Item / description; Part # | Label size | Inlay type; Notes.
- Right column "Encoding": job type; UPC and its message; Serial numbers; Quantity | Overage % |
  Labels per roll | Qty per DB file on one row ("One file" as the placeholder); BarTender template.
- Template rows are short: file name and tags on one line, the folder (not the full file path) under it.
- Missing required fields get a red outline and a message under the field. The footer says
  "N field(s) need attention: …", and each name there jumps to its field. Typing in a field clears its mark.

## Non-goals
- No Ribbon, Material, stock list or proof ribbon hint (next step).
- No change to what gets saved, the API, serial rules or template matching.
- "Your name" stays a text box with suggestions, not a fixed dropdown (my call: a dropdown would
  stop a new person from entering their name).

## Anti-goals
- Anything that makes a check weaker than today: every check in `submitNewJob` still runs.
- A window that needs scrolling at 1920×1080 for a normal job.

## Approaches
1. **Rearrange the existing window (picked).** Same fields and IDs, new grid, CSS and a top strip;
   the totals and the required-field checks move into small pure functions tested in Node.
   Least risk: every handler keeps working.
2. Rebuild the window as a new component. More freedom, but re-wires every handler and check. No gain.
3. CSS only. Can't move the totals to the top or show errors under fields.

## Calls left to the builder (mine, stated)
- Window width `min(1000px, 100%)`, about 580px tall for a standard job (the user found 1440px, then 1120px, too large: totals moved into the title bar, tighter spacing, shorter hints, one-line template rows, Notes fills the left column so there is no empty space); the template list scrolls inside itself so the window keeps its height.
- Totals strip cells show "—" until there is something to show. Special jobs show their own text
  (no serials, or the data sheet series) in the Serials cell. The DB-file overflow warning shows under the strip.
- The required-field checks (customer, item, your name, UPC for a standard job, quantity when there
  is a UPC or a data sheet) are collected together. The other checks (duplicate ticket, bad UPC,
  serial choice, start serial, data sheet) keep today's footer message.
- Below about 900px wide the columns stack and the four-number row becomes two by two.
- Dark theme supported.
- Before/after screenshots at 1920×1080: standard job with Item missing (like the mock), special job,
  dark, tablet. Checks: fits without scrolling, strip values, inline error and footer count, Create
  still makes the job.
