# The updater closes Job Manager itself

**Why:** updating should be one double-click that never cuts off a save.

**Goals**
- `update.bat` and `revert.bat` ask the running app to stop, after the `Y`.
- While stopping, saves are refused with "Job Manager is updating. Try again in a few minutes."
- Saves, backups and roll sheet printing already running finish first.
- Not finished within 60 seconds: the app carries on and nothing is updated.
- Only the host PC can ask.

**Not goals:** saving what an operator typed but never submitted; forcing the app closed.

**Approaches**
- Ask the app to stop (picked): it knows what it is doing, so nothing is cut off.
- Kill the window: less code, but can interrupt a job halfway.

**Limit:** an app without this (3.12.0 and older) is still closed by hand.
