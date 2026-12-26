# Backup system for PT, TdW and SmS: design

Status: approved and implemented on 2026-12-26. Items marked _(proposal)_ were suggested by Claude and not explicitly decided by the team.

## Why

If data is lost or overwritten (failed import, wrong click, broken database), the choices students have already made must be recoverable. An Excel import can't do that: it wipes the module's data and generates new login codes. A copy of the database keeps both the choices and the codes.

## Goals

- Save the SQLite database automatically as a `.db` file while a module is running.
- Offer the same backup section in all three admin panels: PT, TdW and SmS.
- Show what differs between a backup and the current site before restoring.
- Keep the comparison fast. Read it live from the two `.db` files, never store it, and send only the differences to the browser.
- Use no space for scheduled backups while nothing is running.

## Not included

- Uploading a backup file, or copying backups to another server automatically.
- Encrypting the backup files.
- Merging the `pt-module` and `sms-module` branches (see "Branches").

## When a backup is made

**On schedule (Berlin time):** every hour from 05:00 to 23:00, plus 02:00.

**Only while a module is running:** a scheduled backup is made only if at least one module is `active` in `src/app/data/module_status.json`. Any module counts, because all modules share one database file _(proposal)_. If the status file can't be read, the backup is made anyway: one file too many is better than one missing.

**At important moments, even if no module is running** _(proposal)_: some data changes while the module is off, so the schedule alone would miss it.

| Moment | Applies to | Why |
|---|---|---|
| Module is switched on or off | PT, TdW, SmS | Switching off saves the final choices |
| Before and after an Excel import | PT, TdW, SmS | The import wipes the module's data and creates new login codes |
| After the selection engine has saved its result | PT, SmS | This usually happens after the module is switched off |
| Before a restore | PT, TdW, SmS | So that a restore can be undone |
| "Back up now" is clicked | PT, TdW, SmS | Manual backup |

If the backup before an import or a restore fails, the import or restore is cancelled and the panel shows an error. If any other backup fails, the action itself still goes through and the panel or log shows a warning.

## Files

- Every backup contains the whole database, so all three panels show the same list.
- Location: `src/instance/backup/`. Git already ignores `instance` on `pt-module`; check this on `sms-module` too.
- Name: `2026-12-26_14-00-00_bu.db`, in Berlin time. If the name is already taken, a number is added.
- Backups contain login codes, so on the server only the app's user may read them.
- Copies are made with SQLite's backup function, not by copying the file, so a student saving at that moment can't break the backup. The copy gets its final name only once it is complete. This took about 15 ms on the current database.

## Cleanup _(proposal)_

After each successful backup, files older than 30 days are deleted, but the newest 20 are always kept. Nothing is deleted while no backups are being made. At today's size (about 0.36 MB) and 20 backups a day, that is about 220 MB per 30 days of running.

## Restore

Each panel restores only its own module _(proposal)_. Restoring in the PT panel never changes TdW or SmS.

| Panel | Tables |
|---|---|
| PT | `pt_students`, `pt_presentations`, `pt_selections`, `pt_assignments` |
| TdW | `students`, `presentations`, `selections`, `blocked_presentations` |
| SmS | `students_sms`, `courses`, `student_course`, `sms_assignment` |

- The backup is checked first: the file is intact and the module's tables have the same columns as the live ones. Otherwise nothing is changed.
- Everything happens in one step. Either all of the module's tables are restored or none.
- Whether a module is on or off is not restored, because that is not stored in the database.
- Login codes go back to those in the backup. Codes from a later import stop working.

## Comparison

"Compare" shows what restoring this backup would change in this module:

- **Comes back:** in the backup, but not on the site.
- **Is lost:** on the site, but not in the backup.
- **Changes:** in both, but different (for example another ranking).

### What counts as the same entry

Row ids can't be used. When a student submits the same choices again, PT and SmS delete and re-create the rows, and PT gives them new ids. In a test, comparing by id reported 52 differences where only 27 were real. Entries are matched like this instead:

| Data | Matched by | Compared |
|---|---|---|
| PT choices | student + course | ranking |
| TdW choices, blocked presentations | student + presentation | nothing else |
| SmS choices | student + course | weight |
| PT assignments | student + course + slot | nothing else |
| SmS assignments | student + course + session | nothing else |
| Students, courses, presentations | their own id | all other columns |

Students are shown by ID and class. Login codes, names, emails and password hashes are never displayed; the page only says that they changed.

### Performance

- Nothing is compared when a panel opens. It runs only on a click, for one backup and one module.
- SQLite does the comparison itself: both files are opened read-only in one connection (`ATTACH`), and per table one query takes `backup EXCEPT live` and `live EXCEPT backup` and joins the two results on the matching columns. Unchanged rows never reach Python or the browser.
- The first answer contains only counts per table. The individual differences load when a table is opened, 50 at a time.

Measured on a copy of the current database (counts for all four tables of a module, best of 5 runs on a development PC):

| Data | PT | TdW | SmS |
|---|---|---|---|
| Today | about 3 ms | about 4 ms | about 3 ms |
| 20 times the PT and TdW choices (about 45,000 PT rows) | about 38 ms | about 42 ms | not enlarged |

Extra indexes, caching or stored differences are therefore not needed.

## Admin panels

The same section appears in all three panels:

```
Backups                                        [ Back up now ]
Last backup: 26.12.2026 14:00
Scheduled backups: running (a module is active)

26.12.2026 14:00   0.36 MB   [ Compare ] [ Restore ] [ Download ]
26.12.2026 13:00   0.36 MB   [ Compare ] [ Restore ] [ Download ]
  | Restoring this backup for PT would change:
  |                 comes back   is lost   changes
  | Choices             25          0          2     [ Show ]
  | Assignments          0          0          0
  | Students             0          0          0
  | Courses              0          0          0
  |
  | Student 1042 (9/2)   Course 17   ranking 3 -> 1
  | Student 1077 (8/1)   Course 4    comes back
[ Show older backups ]
```

- The list shows the newest 20 backups first.
- If nothing differs, the section says "No differences for this module".
- When no module is active, the second line reads "paused (no module is active)".
- Restore always shows the counts first and then asks for confirmation. The final yes restores the backup and reports the result.
- All backup routes require the admin login. They only accept file names that are in the list. Backing up and restoring work by POST only.

## Fixes that belong to this

Saving choices must be one commit, otherwise a backup in between catches half of a student's choices:

- PT: `submit_selection` in `src/app/pt_views.py` commits the deletion before the new choices.
- TdW: `submit_selection` in `src/app/tdw_views.py` commits every single row.
- SmS already does this correctly.

## Branches

`sms-module` and `pt-module` have drifted far apart: 53 and 52 commits of their own, and a trial merge conflicts in 15 files. SmS code exists only on `sms-module`, PT code only on `pt-module`, and TdW on both.

- The backup system is built as its own self-contained files: own routes, one shared template section, own styles. It addresses tables by name and skips modules whose tables or panel don't exist on that branch. Each panel only includes the shared section _(proposal)_.
- Order _(proposal)_:
  1. Merge the TdW login fix (`claude/elegant-ellis-e9f49d`) into `pt-module`, because the TdW panel gets restore and download buttons.
  2. Build on `pt-module` with the PT and TdW panels, with SmS already defined and tested.
  3. Bring the same files to `sms-module` and add the section to its SmS and TdW panels.
- The admin login on `sms-module` still accepts empty credentials. The fix made on `pt-module` has to go there as part of step 3.
- If the branches run as separate installations, each has its own database, its own backups and its own timer.

## Approaches

**Starting the backups**

1. **systemd timer _(proposal)_:** a timer on the server runs a Flask command that checks the module status and makes the backup. It runs exactly once per slot, works even if the website is down, and understands Berlin time including daylight saving. It needs a one-time setup on the server. While no module is running, the command still starts once per slot and exits right away.
2. **Timer inside Flask:** no server setup, but all 6 gunicorn workers would run it, so it needs locking. It also stops whenever the site does.
3. **Switching the systemd timer on and off with the module:** avoids even the short check, but the website would need permission to control system services. Not worth the risk.

**Comparing**

1. **SQLite compares both files _(proposal)_:** fast, little memory, only differences leave the database.
2. **Python loads both and compares:** reads the whole content into memory each time.
3. **Logging every change:** fast to show, but it stores the differences, which is not wanted.

**All three modules**

1. **Self-contained files added to both branches _(proposal)_:** no big merge needed first, and identical files don't conflict later.
2. **Merge the branches first:** cleaner in the long run, but 15 conflicting files would have to be resolved before any backup exists.

## Left to the builder

- Names of the module, functions and routes, and the styling within the existing panels.
- Tests cover: running and paused schedule, unreadable status file, backup during a write, cleanup, restore leaving the other modules untouched, comparison (comes back, is lost, changes, resubmitted without changes), a damaged backup, missing module tables, and access without login. They never use the real `wbgym.db`.
- `tzdata` is added as a dependency, because Python on Windows has no Berlin time zone data without it.
- The deployment guide gets the timer setup. It also gets a warning that `module_status.json` is tracked by Git, so a deployment can change which modules count as running.
