# Roll tracking: database sections and nested groups

**Why:** record numbers restart at 1 in each database file, and the table only names the file on hover, so an encoder can
print from the wrong file. A big job also opens every unfinished block of ten, so 200 rolls means 200 rows.

**Design**
- A job split into several files, or with added data, gets one section per file (DB1, DB2, ADD1), at any size. The header
  shows its rolls, records, how many are done and how many are running. Rows show a file tag.
- A roll that crosses files sits under the file it starts in and shows both ranges.
- Over 100 rolls in the job: a section with more than 100 rolls folds into hundreds, then tens. Only groups with a running
  roll or the selected roll start open.
- 100 rolls or fewer: tens open and close as before. One file and 100 rolls or fewer: no change at all.
- A filter other than All opens the groups that have matches. A group the user opened or closed stays that way under All.

**Not changing:** serials, data files, the database, the printed roll sheet, `/floor`, `/rewind`.

**Approaches:** database file outside (picked: encoders load one file at a time, no group mixes files), or hundreds outside
(even groups, but one group can mix two files with repeating record numbers).
