# SmS - Module

This module is for the event "Schüler machen Schule" at the Weinberg Secondary School. Students offer courses for other students. The module collects the wishes and assigns every student to two courses, one per session.

## How a student chooses

1. The student logs in on `/login` with a login code and is sent to `/sms`.
2. The page shows all courses for the student's grade.
3. The student picks exactly six courses and gives each a different priority from 1 (first choice) to 6.
4. The wishes can be changed until the module is deactivated.

The server checks the same rules again before saving (`submit_selection` in `sms_views.py`). If a rule is broken or the module is closed, nothing is changed and the student sees a message on the login page.

## Steps for the admins

Everything happens on `/admin/sms/panel`:

1. **Upload Initial Data**: import the students and courses. This deletes all SmS data that was there before, so a [backup](../backups.md) is made first.
2. **Export Login Codes**: creates a `.zip` with one Word file per class. Grades 5, 6 and 12 get one file per grade.
3. **Activate** the module, so that students can log in.
4. **Deactivate** it when the selection phase is over.
5. **Run Selection Engine**: assigns the students to the courses. Running it again replaces the old assignment.
6. **Export Wish Selections** and **Export Course Assignments**: Excel files for the organisation team.

### Names

Names are never saved in the database. For every export you upload an Excel file with the names, which is only read into memory. Its first sheet needs a header row and these columns: A = student ID, B = last name, C = first name.

### Excel file for the import

Both sheets need a header row. If a sheet is missing or has no usable rows, nothing is changed. A row is left out if a required value is missing, if an ID, grade or number of participants is not a whole number, or if its ID was there before. The panel lists the rows that were left out. Empty rows are ignored.

**Sheet 1, students:**

| Column | Content |
|---|---|
| A | Student ID (required) |
| B - D | Not read |
| E | Grade (required) |
| F | Class within the grade, for example 2 for 9/2 (required) |

**Sheet 2, courses** (A to H are required):

| Column | Content |
|---|---|
| A | Course ID |
| B | Title |
| C | Description |
| D | Supervising teacher |
| E, F | Lowest and highest grade |
| G | Maximum number of participants per session |
| H | Hosts |
| I, J | Runs in session 1 / session 2: 1 for yes, 0 or empty for no |

A course that runs in neither session is never assigned.

## How the selection engine works

The engine (`sms_selection_engine.py`) gives points for every fulfilled wish: 100 for the first choice, then 70, 50, 30, 15 and 5. A course the student didn't choose costs 50 points. It assigns the students in random order by their wishes, improves the result step by step (simulated annealing), and does this 10 times. The best result is saved.

The panel then shows how many places were a first choice, a second or third choice, another wish, or no wish at all.

### Guaranteed places

A student can be given a fixed place in a course, for example the hosts of a course. There is no button for this. Set the weight to `0` directly in the database **after deactivating the module**, because a student who saves again replaces all their wishes:

```sql
INSERT OR REPLACE INTO student_course (Student_id, Course_id, weight) VALUES (123, 45, 0);
```

Create a backup first. The engine skips a guarantee and prints a warning to the log if the course isn't for the student's grade or there is no free session.

## Files

- `sms_views.py`: the page for the students
- `admin_views.py`: the admin panel (together with TdW)
- `sms_filehandler.py`: the import
- `sms_logincode_export.py`, `sms_selection_export.py`, `sms_assignment_export.py`: the exports
- `sms_selection_engine.py`: the selection engine
- `templates/sms/`, `templates/admin/sms_panel.html`, `static/sms/`: the pages

The tables `students_sms`, `courses`, `student_course` (wishes) and `sms_assignment` (results) are defined in `models.py`.
