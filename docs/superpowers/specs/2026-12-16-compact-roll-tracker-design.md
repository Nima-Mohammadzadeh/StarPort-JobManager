# Compact roll tracker (Roll tracking page revamp)

Date: 2026-12-16. Source mock: "Compact roll tracker" (1440x900 desktop).

## Intent
Make the Roll tracking page a compact work sheet: encoders start and complete rolls straight from the roll
table by picking a printer and their name on the row, without a "who did this" popup. Desktop only.

## Goals
- Job list: compact rows (customer + status pill, ticket + title + done/total, thin done/running bar, one
  "Roll 7 on P3, cash · due 11/26" line). Show filter select (All/Active/Queued/On hold) + search stay.
- Job header, two lines: customer, ticket · title · job number, status pill, stacked progress bar and
  "6/11 done · 1 running · 4 not started"; then chips (UPC, size, inlay, labels · rolls) and the buttons
  Start job / Hold job / Resume job (by status), Open folder, Print roll sheet, Job details.
- Important notes and ticket notes stay as a banner under the header; "All N rolls done · Mark job complete"
  stays above the table.
- Roll table: filter All / Not started / In progress / Done with counts; columns # + records, EPC last 5 hex
  (first–last) with the serial range under it, Printer, Name, Action; batches of 10 with header progress.
  - Not started row: Printer + Name pickers, "▶ Start" (dashed until both are picked). Start = put on printer.
  - In progress row: Printer shows its printer (changing it moves the roll), Name picker, "✓ Complete".
  - Done row: pickers disabled showing printer and who, time done instead of a button.
  - Pressing a button with a missing pick selects the row, outlines the missing picker in red and shows
    "Roll 9: pick a printer and your name first." Busy printers are marked in the picker and still confirm.
  - Clicking the row's number/records selects it for the panel.
- Roll panel on the right, hideable (» / « "Roll N details"): ‹ Roll N of M ›, status chip, Reset and
  "Left in progress…" (running) or Reopen (done); status line; panel Name picker that signs those actions;
  inline pause note; BarTender records with file + Copy; labels; Serials / First EPC / Last EPC with Copy;
  tabs Roll N notes / Job notes / History (existing note composer and history).
- Complete moves selection to the next unfinished roll (as today).

## Non-goals
Tablet/phone layout, /rewind, /floor, the tag check (scan box), BarTender copy-path buttons, server changes.

## Anti-goals
Any change to serials, registry, journal or roll APIs. Losing an existing roll action
(start, move printer, take off printer, complete, pause with note, reset, reopen, notes, history, job status).

## Approaches
1. Re-skin in place: rewrite the roll tracking markup/CSS and render functions in templates/index.html,
   reuse every existing API call. **Picked**: no server risk, smallest diff.
2. New separate page/template: duplicates helpers (records, notes, printers). Rejected.

## Decided
- Names come from Settings > Encoder names (/api/floor/config). If the list is empty, the Name pickers are
  hidden and actions fall back to the existing askName popup.
- Row picks are per row, in memory, cleared after the action (shared desktop: pick deliberately).
- Taking a roll off its printer: "No printer" option in the running row's printer picker.

## Left to the builder
Exact CSS values (follow the mock's sizes/colours using existing CSS variables), dark mode parity.
