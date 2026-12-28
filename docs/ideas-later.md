# Ideas for later

Picked from the idea board (https://claude.ai/artifact/RfBeFhx7rbrYrP2DztaZyT) and the samples page
(https://claude.ai/artifact/Kh8L5y6pDTve2tp11pvJYv). Each one gets its own design before it is built. Listed in the
suggested order.

**Built:** Hold asks why and the Ready to run checklist (12/21).

Next, in the suggested order:

1. **Ctrl+K: type a ticket, act on it** (like Linear). From any screen, open a box, type or scan a ticket, then open
   the job, jump to a roll, hold it or print its roll sheet. Small.
2. **Job progress line** (like parcel tracking). Steps at the top of the job pane: created, proof printed, roll sheet
   printed, encoding N of M, checked, complete. Small, uses the activity log.
3. **Saved views and acting on several jobs** (like Shopify orders). Tabs over the jobs list, plus a bar for ticked
   jobs: print roll sheets, add to Priority, hold, change due date, complete. Nothing that takes serials or touches
   files. Medium. Samples page, second section.
4. **Rolls lined up per printer** (like Odoo Shop Floor). A column per printer with the running roll and its queue.
   Drag a roll to another printer to move it. Needs a new record of which printer each queued roll goes to. Large.
5. **Guided roll start, the rest** (like Tulip). Starting a roll in Roll tracking checks the ribbon and the first tag
   (`jobmanager/roll_start.py`). Left: the same checks in the Android app (7), the data file check, and anything else
   encoders check today. Small.
6. **Proof required at job setup.** Builds on the proof result that Needs attention starts recording
   (`jobs.proof_status`).
7. **One Android app for rewinders and encoders.** Rewinders check labels and mark bad ones for reprint. Encoders scan a tag
   and start, pause or complete its roll. It replaces the browser pages for handhelds, removed on 12/28. Started, not
   finished. Reprints design: [specs/2026-11-14-rewind-reprints-design.md](superpowers/specs/2026-11-14-rewind-reprints-design.md).
