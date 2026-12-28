# Inventory, optional sign-in, suggestions box, Fill from ticket #

## Why
Ribbon stock should be tracked and exported by two people only. Operators keep working with no sign-in.
Rebuilds parts of PR 81 (head 49bf755) on main 3.17.0.

## Approaches
- Lock by PC (setup code, two places): nothing to type, but breaks on another PC or a cleared browser.
- PIN: one shared secret.
- **Optional sign-in (picked):** an account each; works from any PC; can protect more later.

## Decided
- A small "Sign in" button at the bottom left of the side nav (below Help). Signed in, it shows the name and Sign out.
- Nothing else in the app needs sign-in.
- "Inventory" sits under Roll tracking and is not shown unless signed in. The server refuses inventory and export
  requests without a sign-in, so hiding is not the only guard.
- Accounts are created, reset and removed on the host PC only. Passwords are stored hashed. "Keep me signed in".
  Repeated wrong tries are paused. The cookie is `jm_signin_<port>`, so the sandbox and the app keep their own. A restore keeps the accounts that are there now.
- Inventory: rolls on hand, needed by open jobs, left, reorder state, In / Out / count; Excel export with a stock
  sheet and a history sheet.
- Operators still see how many rolls to pull on a job, but no stock counts anywhere, the activity log included.
- Suggestions box: its own section in Settings, for everyone.
- Fill from ticket #: kept on the Tools forms as in PR 81.

## Not doing
Roles, password change in the browser, HTTPS, protecting other screens.
