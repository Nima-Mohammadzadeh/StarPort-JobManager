# Inventory, suggestions box, Fill from ticket #

## Why
Ribbon and inlay stock should be counted and exported in one place.

## Decided
- "Inventory" sits under Roll tracking. Everyone can see and change it; there is no sign-in.
- Two sections you click between, **Ribbon** and **Inlays**. Another can be added.
- Ribbon: ribbon, width, color, On hand, + In, − Out, Reorder at, Status (OK / Reorder, 12 unless changed),
  Recent changes.
- Inlays: the same, counted in rolls. Listed from the Inlays list and the stock list (each name once, whatever its
  case), plus anything already counted. No reorder point until one is set, so Status is blank.
- Each change is kept with the name the browser sends (set per PC in Settings). Not in the activity log.
- Export to Excel: sheets "Ribbon", "Ribbon history", "Inlays", "Inlay history".
- A restore keeps the counts and history that are here; ribbon and inlays are decided separately.
- Jobs keep the ribbon call-out they already had.
- Completing a roll takes off the ribbon and inlays it used, and open jobs that will run short say so
  (`jobmanager/stock_use.py`). Asked for on 12/29. It replaces "nothing works out how much ribbon a job uses" from 12/28.
- Backup zips are never served by the app, and the backup folder can't be inside the job folders.
- Suggestions box: its own section in Settings, for everyone.
- Fill from ticket #: on the Tools forms.

## Not doing
Sign-in or roles.
