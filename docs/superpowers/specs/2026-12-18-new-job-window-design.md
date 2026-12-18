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
- No running totals: the user found the Total / Serials / Rolls · DB files / Folder strip "not useful information", so it was removed. The only total-related text left is the warning about a nearly empty last DB file.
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
- Window width `min(1000px, 100%)` (the user found 1440px, then 1120px, too large: tighter spacing, shorter hints, one-line template rows, Notes fills the left column so there is no empty space); the template list scrolls inside itself so the window keeps its height.
- On screens at least 1200px wide and 800px tall the window and everything in it is scaled up 10% (CSS `zoom:1.1`, so 1100px wide and about 650px tall) and sits in the centre of the screen (`margin:auto`). Shorter screens keep the normal size so Create stays in view. The two columns keep a minimum height so the window does not shift much when the job type changes.
- "Your name" is a dropdown: the name saved on this PC first, then the Encoder names from Settings, then names used recently (never the app's own "System" or "Import"). The "Add name" button beside it asks for a new name, saves it on this PC and selects it. With no name saved on this PC the dropdown says "Pick your name" and Create asks for it.
- The DB-file overflow warning shows under the title bar when it applies.
- The required-field checks (customer, item, your name, UPC for a standard job, quantity when there
  is a UPC or a data sheet) are collected together. The other checks (duplicate ticket, bad UPC,
  serial choice, start serial, data sheet) keep today's footer message.
- Below about 900px wide the columns stack and the four-number row becomes two by two.
- Dark theme supported.
- Before/after screenshots at 1920×1080: standard job with Item missing (like the mock), special job,
  dark, tablet. Checks: fits without scrolling, strip values, inline error and footer count, Create
  still makes the job.

## Follow-up: Ribbon, Part # list, Batch add name (after #47)

- Ribbon is a new job field (`jobs.ribbon`, database version 2), shown on the New job and Edit windows and in the job details.
- Part # and Ribbon are pick-or-type: a text box with a suggestion list. The lists start from `lists.py` (`PART_NUMBERS`, `RIBBONS`, given by the user) and grow with whatever is typed on a job, so nothing has to be maintained in Settings.
- Batch add uses the same "Your name" dropdown and "Add name" button as the New job window.
- Stock list: `lists.py` `STOCK` holds the 23 rows of the user's "Encoding Stock Radius.xlsx" (part number, size, inlay). On the New job window a Part # that matches a stock row fills Label size and Inlay type, but only into a field that is empty or still holds what the previous stock row put there (`stockFor`, `stockFill`, tested in Node). Three part numbers written "SKT" in the sheet are entered as "STK", confirmed by the user. The field is labelled "Item code" (it was "Part #").
