# Jobs list: running jobs first, clearer Rolls column

**Why:** running jobs sat among everything else, and the Rolls column (tiny squares) did not show progress well.

## Sort order
- Group by customer: customers with a job in progress, then customers with a pending job, then the rest; A to Z
  inside each set.
- Inside a group and with no grouping: In Progress, Pending, On Hold, Complete, Cancelled. Jobs with the same
  status keep the old order (priority, due date, ticket).
- Group by status uses the same order. Group by due date is unchanged.

## Rolls column
    1,500 of 5,000 · 30%
    [bar: done, running, left partway]
    3 of 10 rolls · roll 4 running

The total is the sum of the job's roll quantities; only finished rolls count as encoded. Qty is hidden on narrow
screens.

## Approaches considered
- Sort: customers stay together (picked) or status first, which splits a customer into several groups.
- Rolls: one bar with a roll count, numbered squares (only fits about 12 rolls), or labels encoded (picked).
