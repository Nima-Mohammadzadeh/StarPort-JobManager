# Backups page redesign (short design)

**Why:** someone opening Settings → Backups should see in a second whether backups are safe, and act if not.
Today the page opens with a 7-row "where data lives" reference table; the health answer sits in a grey box under it,
and the schedule and backup list are below the fold at 1920.

**Approach (approved 2026-12-18):** lead with a health card, then put the schedule and recent backups side by side, and
fold the reference table away. This is front-end only: `/api/data/status` and `/api/backups` already return everything.

**Layout, top to bottom**
1. **Health card**
   - Title by level: ok "Backups are healthy", warn "Backups need attention", bad "Backups are not safe".
   - Lines under the title:
     - last backup age, file name and size (or "No backups yet");
     - last check result;
     - where backups go, marked "on the share" or "on this PC only";
     - "Automatic every N h, keeping the newest K" (or "Automatic backups are off").
   - Each warning from `/api/data/status` shows as its own plain sentence.
   - Buttons: **Back up now** and **Check the latest backup**, with the check result shown under them.
   - Colour: a green, amber or red accent bar on the left edge, and the title starts with ✓, ⚠ or ✗, so the level is not shown by colour alone.
2. **Two columns** (stacked at 900px and below):
   - **Schedule:** folder, every (hours), keep newest, automatic, Save. All ids are unchanged.
   - **Recent backups:** the newest 5 first (time, size), plus "Show all (N)" to expand. An unreachable folder shows in red.
3. **"Where your data lives (7 places)"** is a `<details>`, closed by default. Inside, the existing table is unchanged.

**Non-goals:** no change to what is backed up, how, or when, and no backend changes.
**Also (cheap, from the #41 review):** the top-bar backup chip opens Settings on Backups.
**Left to the builder:** spacing, and exact type sizes within the existing styles.
