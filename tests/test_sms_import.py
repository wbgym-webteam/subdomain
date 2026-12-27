"""Tests for importing the SmS workbook: a broken file changes nothing, and rows that
can't be imported are named in the panel."""

import contextlib
import io
import unittest
from unittest import mock

import support  # noqa: F401  (has to come before the app)
from test_backup_views import ViewCase, workbook

from app import db

STUDENTS = [[5, None, None, None, 9, 1], [6, None, None, None, 9, 2]]
COURSES = [[30, "Schach", "D", "T", 5, 12, 20, "H", 1, 1], [31, "Judo", "D", "T", 5, 12, 20, "H", 1, 0]]


class SmSImportTests(ViewCase):
    TABLES = ("students_sms", "courses", "student_course", "sms_assignment")

    def setUp(self):
        super().setUp()
        self.sql(
            "INSERT INTO students_sms (Student_id, grade, grade_selector, logincode) VALUES (1, 9, 1, 'old')",
            "INSERT INTO courses VALUES (40, 'Alt', 'B', 'H', 'O', 5, 12, 20, 1, 1)",
            "INSERT INTO student_course (Student_id, Course_id, weight) VALUES (1, 40, 1)",
            "INSERT INTO sms_assignment (student_id, course_id, session) VALUES (1, 40, 1)",
        )

    def content(self):
        return {table: self.rows(f"SELECT * FROM {table}") for table in self.TABLES}

    def upload(self, *sheets):
        """Import the sheets and return the panel page that follows."""
        self.client.post("/admin/sms/upload_file", data={"file": (workbook(*sheets), "w.xlsx")})
        return self.client.get("/admin/sms/panel").text

    def ids(self):
        return (
            [row[0] for row in self.rows("SELECT Student_id FROM students_sms ORDER BY 1")],
            [row[0] for row in self.rows("SELECT course_id FROM courses ORDER BY 1")],
        )

    def test_a_good_file_replaces_everything(self):
        page = self.upload(STUDENTS, COURSES)
        self.assertIn("erfolgreich", page)
        self.assertNotIn("Nicht importiert", page)
        self.assertEqual(self.ids(), ([5, 6], [30, 31]))
        self.assertEqual(self.rows("SELECT * FROM student_course"), [])
        self.assertEqual(self.rows("SELECT * FROM sms_assignment"), [])
        self.assertEqual(
            self.rows("SELECT * FROM courses WHERE course_id = 31"),
            [(31, "Judo", "D", "H", "T", 5, 12, 20, 1, 0)],
        )

    def test_a_broken_file_changes_nothing(self):
        before = self.content()
        files = {
            "no course sheet": (STUDENTS,),
            "too few columns": ([[5, "Muster", "Max"]], [["x"]]),
            "no students": ([], COURSES),
            "no courses": (STUDENTS, []),
        }
        for name, sheets in files.items():
            with self.subTest(name):
                page = self.upload(*sheets)
                self.assertIn("Upload fehlgeschlagen", page)
                self.assertNotIn("erfolgreich", page)
                self.assertEqual(self.content(), before)

    def test_a_database_error_changes_nothing(self):
        before = self.content()
        with mock.patch.object(db.session, "commit", side_effect=Exception("disk I/O error")):
            page = self.upload(STUDENTS, COURSES)
        self.assertIn("Upload fehlgeschlagen", page)
        self.assertEqual(self.content(), before)

    def test_rows_that_cannot_be_imported_are_named(self):
        page = self.upload(
            [STUDENTS[0], [7, None, None, None, 9, None], [5, None, None, None, 8, 1], STUDENTS[1]],
            [COURSES[0], [32, "Yoga", "D", "T", 5, 12, "viele", "H", 1, 1], COURSES[1]],
        )
        self.assertEqual(self.ids(), ([5, 6], [30, 31]))
        self.assertEqual(self.rows("SELECT grade FROM students_sms WHERE Student_id = 5"), [(9,)])
        self.assertIn("Nicht importiert: Schüler Zeile 3, Schüler Zeile 4, Kurse Zeile 3", page)

    def test_empty_rows_are_ignored(self):
        page = self.upload([STUDENTS[0], [None], STUDENTS[1]], [COURSES[0], [None], COURSES[1]])
        self.assertEqual(self.ids(), ([5, 6], [30, 31]))
        self.assertNotIn("Nicht importiert", page)

    def test_a_long_list_of_rows_is_shortened(self):
        # The message is kept in the session cookie, which has room for 4 KB only
        broken = [[n, None, None, None, None, None] for n in range(100, 1100)]
        page = self.upload(STUDENTS + broken, COURSES)
        self.assertIn("Schüler Zeile 4", page)
        self.assertIn("und 990 weitere", page)

    def test_login_codes_are_unique_and_never_printed(self):
        log = io.StringIO()
        with contextlib.redirect_stdout(log), mock.patch("app.sms_filehandler.r.choice", return_value="haus"), \
                mock.patch("app.sms_filehandler.r.choices", side_effect=[list("11111"), list("11111"), list("22222")]):
            self.upload(STUDENTS, COURSES)
        codes = [row[0] for row in self.rows("SELECT logincode FROM students_sms ORDER BY 1")]
        self.assertEqual(codes, ["haus11111", "haus22222"])
        for code in codes:
            self.assertNotIn(code, log.getvalue())

    def test_a_database_error_never_shows_login_codes(self):
        self.sql("CREATE TRIGGER broken BEFORE INSERT ON students_sms BEGIN SELECT RAISE(ABORT, 'disk full'); END")
        self.addCleanup(self.sql, "DROP TRIGGER broken")
        before, log = self.content(), io.StringIO()
        with contextlib.redirect_stdout(log), mock.patch("app.sms_filehandler.r.choice", return_value="haus"):
            page = self.upload(STUDENTS, COURSES)
        self.assertIn("disk full", page)
        self.assertNotRegex(page + log.getvalue(), r"haus\d")
        self.assertEqual(self.content(), before)


if __name__ == "__main__":
    unittest.main()
