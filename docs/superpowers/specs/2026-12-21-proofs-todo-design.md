# Proofs page: the inbox, and the Archive

**Why:** the page opened on every proof (about 870 once the old registry is in), so the few that need work were hidden.
Requests come by email from customer service, and the work often starts as a draft that is saved and finished later.

**Approaches:** first a To do list with a button per row (built, then replaced). Then, once we knew requests come by
email: 1, an inbox; 2, a board by stage; 3, a quick-start bar over one list. Picked with the team: **1, the inbox**.

## Working on (the page opens here)
A list on the left, the selected proof on the right. The count is on the tab and in the sidebar.

| Group | What is in it | Order |
|---|---|---|
| Drafts | Proofs whose newest open version is a draft | Needed by or job due, soonest first |
| With the customer | Proofs with a PDF not yet approved, and the days since it was made. Amber after 5 | Longest wait first |
| Jobs with no proof | Open jobs whose proof was missing or unapproved, one line per UPC, unless a proof for that UPC is approved or under way | Job due date |

- The right side shows the label for a draft and the PDF for one with the customer, what the customer still owes, the request,
  the job, and the buttons for the next step. Details and history opens the pane.
- **New request:** customer, item or UPC, description, asked by, needed by, and the email's text. Customer and an item
  or description are required. Saving makes a draft. If the customer already has a proof for the item, it offers to
  start that proof's next version, from its newest label.
- The request (`asked_by`, `needed_by`, `request` on `proof_versions`) belongs to that version. Revise starts with none.
  It can be changed later, and it shows in the builder and on the pane.
- **Delete draft** deletes that version, and the proof too when it has no other. It asks first and is logged. Anything with
  a PDF can't be deleted.
- Jobs and proofs are matched by UPC only: customer names often differ.

## Archive
The table as it was, with its search, filters, Import, Export and Add PDF. It lists every proof, whatever its state.
Typing in Search on Working on shows the archive's results. Clearing it goes back.

## Not in it
- Jobs with no UPC: there is nothing to match them by until stage 3.
- Reading the mailbox. The email's text is pasted in.
