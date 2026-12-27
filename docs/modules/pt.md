# PT - Module

This module is for the event "Präventionstag" (Prevention Day) at the Weinberg Secondary School. The courses are sorted into columns and time slots (blocks). Every student should get one course per block, each from a different column.

## How a student chooses

1. The student logs in on `/login` with a login code and is sent to `/pt`.
2. The page shows the courses by column. Courses that are only for the other gender are hidden, and the same course in several blocks is shown once.
3. The student ranks the courses within each column.
4. The ranking can be changed until the module is deactivated.

The server checks the same rules again before saving (`pt_views.py`).

## Steps for the admins

Everything happens on `/admin/pt/panel`:

1. **Upload Initial Data**: import the students and courses. This deletes all PT data that was there before, so a [backup](../backups.md) is made first.
2. **Export Login Codes**: creates a `.zip` with one Word file per class. Grades 5, 6, 11 and 12 get one file per grade.
3. **Activate** the module, and **deactivate** it when the selection phase is over.
4. **Export Wishes**: an Excel file with all rankings.
5. **Run Selection Engine**: assigns the students to the courses.
6. **View Assignment Results**: shows the result. It can also be downloaded there as an Excel file without names.
7. **Export the PDFs**: timetables for the students and a list for each room.

### Names

Names and email addresses are never saved in the database. For the exports with names you upload an Excel file, which is only read into memory. Its first sheet needs a header row and these columns: A = student ID, B = last name, C = first name.

### Excel file for the import

Both sheets need a header row. Rows without an ID are skipped. Everything is required unless noted.

**Sheet 1, students:**

| Column | Content |
|---|---|
| A | Student ID |
| B - D | Name and email, not read |
| E | Grade |
| F | Class within the grade, for example 2 for 9/2 |
| G | Gender: `m` or `f` |

**Sheet 2, courses:**

| Column | Content |
|---|---|
| A | Course ID |
| B | Title |
| C | Presenter |
| D | Teacher (can be empty) |
| E | Description (can be empty) |
| F | Block |
| G | Maximum number of participants |
| H | Column |
| I | Room |
| J | Gender: `m`, `f` or `u` for everyone |

## How the selection engine works

The engine (`pt_selection_engine.py`) starts with a simple assignment by wishes and improves it step by step (simulated annealing). It takes the maximum number of participants, the columns and the gender into account. Courses with fewer than 7 participants are dissolved if the students can be moved to other courses. The log on the panel shows every step and a summary at the end.

## Files

- `pt_views.py`: the page for the students
- `pt_admin_views.py`: the admin panel and the exports
- `pt_filehandler_secure.py`: the import without names
- `pt_selection_engine.py`: the selection engine
- `templates/pt/`, `templates/admin/pt_panel.html`, `templates/admin/pt_assignments.html`: the pages

`pt_filehandler.py`, `pt_logincode_export.py` and `pt_selection_export.py` belong to an older version that saves the names in the database. The panel doesn't use them.

The tables `pt_students`, `pt_presentations`, `pt_selections` and `pt_assignments` are defined in `models.py`.

## Postponed features

- Notifying the students about their courses by email

See also the [deployment guide](./deployments/pt.md).
