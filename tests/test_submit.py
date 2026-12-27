"""Tests for saving choices. The server has to apply the same rules as the page,
because anyone who is logged in can send a manipulated form."""

import unittest
from unittest import mock

import support  # noqa: F401  (has to come before the app)
from sqlalchemy import event
from test_backup_views import ViewCase, app, needs

from app import db


class SubmitCase(ViewCase):
    module = None
    query = None

    def submit(self, form, student="1"):
        with self.client.session_transaction() as session:
            session[f"{self.module}_student_id"] = student
        return self.client.post(f"/{self.module}/submit_selection", data=form)

    def saved(self):
        return self.rows(self.query)

    def committed_states(self, submit):
        """What is stored after each commit. A backup can run between any two of them."""
        seen = []
        with app.app_context():
            session_class = db.session.session_factory.class_
        listener = lambda session: seen.append(self.saved())
        event.listen(session_class, "after_commit", listener)
        try:
            submit()
        finally:
            event.remove(session_class, "after_commit", listener)
        return seen


@needs("pt")
class PTSubmitTests(SubmitCase):
    module = "pt"
    query = "SELECT student_id, presentation_id, ranking FROM pt_selections ORDER BY 1, 2"
    # Column 1: Yoga (two rooms, shown as one course), Kochen, Selbstverteidigung (only f). Column 2: Sport
    VALID = {"ranking_10": "1", "ranking_11": "1", "ranking_12": "2", "ranking_14": "1"}
    OLD = [(1, 10, 2), (1, 11, 2), (1, 12, 1), (1, 14, 1), (2, 14, 1)]
    NEW = [(1, 10, 1), (1, 11, 1), (1, 12, 2), (1, 14, 1), (2, 14, 1)]

    def setUp(self):
        super().setUp()
        student = "INSERT INTO pt_students (id, password_hash, grade, grade_selector, logincode, gender) VALUES "
        course = 'INSERT INTO pt_presentations (id, title, presenter, slot, max_students, "column", room, gender) VALUES '
        self.sql(
            student + "(1, 'x', 9, 1, 'a', 'm'), (2, 'x', 9, 1, 'b', 'w')",
            course + """(10, 'Yoga', 'P', 1, 20, 1, 'A1', 'u'), (11, 'Yoga', 'P', 2, 20, 1, 'A2', 'u'),
                        (12, 'Kochen', 'P', 1, 20, 1, 'A3', 'u'), (13, 'Selbstverteidigung', 'P', 1, 20, 1, 'A4', 'f'),
                        (14, 'Sport', 'P', 1, 20, 2, 'A5', 'u')""",
            "INSERT INTO pt_selections (student_id, presentation_id, ranking) VALUES (1, 10, 2), (1, 11, 2), (1, 12, 1), (1, 14, 1), (2, 14, 1)",
        )

    def test_valid_ranking_replaces_the_old_one_in_one_step(self):
        self.assertEqual(self.committed_states(lambda: self.submit(self.VALID)), [self.NEW])
        self.assertIn("erfolgreich gespeichert", self.client.get("/pt/").text)

    def test_girls_can_rank_the_courses_only_shown_to_them(self):
        self.submit({**self.VALID, "ranking_12": "3", "ranking_13": "2"}, student="2")
        self.assertIn((2, 13, 2), self.saved())

    def test_forms_breaking_the_rules_change_nothing(self):
        forms = {
            "SQL in the course": {**self.VALID, "ranking_12, 1), (2, 12": "1"},
            "SQL in the rank": {**self.VALID, "ranking_12": "(SELECT 2)"},
            "course hidden from this student": {**self.VALID, "ranking_12": "3", "ranking_13": "2"},
            "unknown course": {**self.VALID, "ranking_99": "3"},
            "two courses on rank 1": {**self.VALID, "ranking_12": "1"},
            "rank too high": {**self.VALID, "ranking_12": "5"},
            "rank 0": {**self.VALID, "ranking_12": "0"},
            "merged course ranked twice": {**self.VALID, "ranking_11": "2"},
            "course missing": {"ranking_10": "1", "ranking_11": "1", "ranking_14": "1"},
            "nothing": {},
        }
        for name, form in forms.items():
            with self.subTest(name):
                self.submit(form)
                self.assertEqual(self.saved(), self.OLD)
                page = self.client.get("/pt/").text
                self.assertIn("nicht gespeichert", page)
                self.assertNotIn("erfolgreich gespeichert", page)

    def test_nothing_is_saved_after_the_module_was_closed(self):
        self.set_status("inactive")
        self.submit(self.VALID)
        self.assertEqual(self.saved(), self.OLD)
        self.assertIn("nicht gespeichert", self.client.get("/pt/").text)

    def test_without_a_valid_student_you_are_sent_to_the_login(self):
        self.assertEqual(self.client.post("/pt/submit_selection", data=self.VALID).location, "/login")
        self.assertEqual(self.submit(self.VALID, student="999").location, "/login")
        self.assertEqual(self.saved(), self.OLD)


@needs("tdw")
class TdWSubmitTests(SubmitCase):
    module = "tdw"
    query = "SELECT student_id, presentation_id FROM selections ORDER BY 1, 2"
    OLD = [(1, 20), (1, 21), (2, 20)]

    def setUp(self):
        super().setUp()
        presentations = ", ".join(f"({i}, 'T{i}', 'P', '9, 10')" for i in range(20, 29))
        self.sql(
            "INSERT INTO students (id, first_name, last_name, grade, grade_selector, logincode) VALUES (1, 'A', 'B', 9, 1, 'a'), (2, 'A', 'B', 9, 1, 'b')",
            f"INSERT INTO presentations (id, title, presenter, grades) VALUES {presentations}, (30, 'Older', 'P', '11, 12')",
            "INSERT INTO blocked_presentations (student_id, presentation_id) VALUES (1, 28)",
            "INSERT INTO selections (student_id, presentation_id) VALUES (1, 20), (1, 21), (2, 20)",
        )

    def test_valid_choices_replace_the_old_ones_in_one_step(self):
        states = self.committed_states(lambda: self.submit({"options": ["21", "22", "23"]}))
        self.assertEqual(states, [[(1, 21), (1, 22), (1, 23), (2, 20)]])

    def test_choosing_nothing_only_clears_the_own_choices(self):
        self.submit({})
        self.assertEqual(self.saved(), [(2, 20)])

    def test_seven_choices_are_allowed(self):
        self.submit({"options": ["20", "21", "22", "23", "24", "25", "26"]})
        self.assertEqual(len(self.saved()), 8)

    def test_forms_breaking_the_rules_change_nothing(self):
        forms = {
            "SQL": ["22", "0 OR 1=1"],
            "SQL that breaks out of the list": ["22", "x') OR ('1'='1"],
            "other grade": ["22", "30"],
            "blocked": ["22", "28"],
            "unknown": ["22", "99"],
            "more than seven": ["20", "21", "22", "23", "24", "25", "26", "27"],
        }
        for name, options in forms.items():
            with self.subTest(name):
                response = self.submit({"options": options})
                self.assertEqual(self.saved(), self.OLD)
                self.assertEqual(response.location, "/login")
                self.assertIn("nicht gespeichert", self.client.get("/login").text)

    def test_nothing_is_saved_after_the_module_was_closed(self):
        self.set_status("inactive")
        response = self.submit({"options": ["22"]})
        self.assertEqual(self.saved(), self.OLD)
        self.assertEqual(response.location, "/login")
        self.assertIn("nicht gespeichert", self.client.get("/login").text)

    def test_without_a_valid_student_you_are_sent_to_the_login(self):
        self.assertEqual(self.client.post("/tdw/submit_selection", data={"options": ["22"]}).location, "/login")
        self.assertEqual(self.submit({"options": ["22"]}, student="999").location, "/login")
        self.assertEqual(self.saved(), self.OLD)


@needs("sms")
class SmSSubmitTests(SubmitCase):
    module = "sms"
    query = "SELECT Student_id, Course_id, weight FROM student_course ORDER BY 1, 2"
    # Courses 30 to 36 are for everyone, 40 is only for grades 11 and 12
    VALID = {f"wish_{30 + n}": str(n) for n in range(1, 7)}
    OLD = [(1, 30, 1), (1, 31, 2), (2, 30, 1)]
    OLD_CHOICES = "INSERT INTO student_course (Student_id, Course_id, weight) VALUES (1, 30, 1), (1, 31, 2), (2, 30, 1)"
    NEW = [(1, 30 + n, n) for n in range(1, 7)] + [(2, 30, 1)]

    def setUp(self):
        super().setUp()
        courses = ", ".join(f"({i}, 'K{i}', 'B', 'H', 'O', {low}, 12, 20, 1, 1)" for i, low in [(i, 5) for i in range(30, 37)] + [(40, 11)])
        self.sql(
            "INSERT INTO students_sms (Student_id, grade, grade_selector, logincode) VALUES (1, 9, 1, 'a'), (2, 9, 1, 'b')",
            f"INSERT INTO courses VALUES {courses}",
        )
        self.sql(self.OLD_CHOICES)

    def test_valid_wishes_replace_the_old_ones_in_one_step(self):
        self.assertEqual(self.saved(), self.OLD)
        states = self.committed_states(lambda: self.submit(self.VALID))
        self.assertEqual(states, [self.NEW])

    def test_courses_without_a_wish_are_ignored(self):
        response = self.submit({**self.VALID, "wish_30": ""})
        self.assertEqual(response.location, "/sms/?success=true")
        self.assertEqual(self.saved(), self.NEW)

    def test_forms_breaking_the_rules_change_nothing(self):
        without_last = {k: v for k, v in self.VALID.items() if k != "wish_36"}
        forms = {
            "guaranteed place": {**without_last, "wish_36": "0"},
            "same wish twice": {**without_last, "wish_36": "5"},
            "wish that does not exist": {**without_last, "wish_36": "7"},
            "wish that is no number": {**without_last, "wish_36": "x"},
            "other grade": {**without_last, "wish_40": "6"},
            "unknown course": {**without_last, "wish_99": "6"},
            "course that is no number": {**without_last, "wish_x": "6"},
            "five wishes": without_last,
            "seven wishes": {**self.VALID, "wish_30": "7"},
            "nothing": {},
        }
        for name, form in forms.items():
            with self.subTest(name):
                self.sql("DELETE FROM student_course", self.OLD_CHOICES)
                response = self.submit(form)
                self.assertEqual(self.saved(), self.OLD)
                self.assertEqual(response.location, "/login")
                self.assertIn("nicht gespeichert", self.client.get("/login").text)

    def test_nothing_is_saved_after_the_module_was_closed(self):
        self.set_status("inactive")
        response = self.submit(self.VALID)
        self.assertEqual(self.saved(), self.OLD)
        self.assertEqual(response.location, "/login")
        self.assertIn("nicht gespeichert", self.client.get("/login").text)

    def test_a_failed_save_is_reported_and_changes_nothing(self):
        with mock.patch.object(db.session, "commit", side_effect=Exception("database is locked")):
            response = self.submit(self.VALID)
        with self.client.session_transaction() as session:
            session["logged_in"] = True
        self.assertIn("konnte nicht gespeichert werden", self.client.get(response.location).text)
        self.assertEqual(self.saved(), self.OLD)

    def test_a_failure_before_saving_is_reported_too(self):
        with mock.patch("app.sms_views.visible_courses", side_effect=Exception("database is locked")):
            response = self.submit(self.VALID)
        self.assertIn("konnte nicht gespeichert werden", self.client.get(response.location).text)
        self.assertEqual(self.saved(), self.OLD)

    def test_without_a_valid_student_you_are_sent_to_the_login(self):
        self.assertEqual(self.client.post("/sms/submit_selection", data=self.VALID).location, "/login")
        self.assertEqual(self.submit(self.VALID, student="999").location, "/login")
        self.assertEqual(self.saved(), self.OLD)

    def test_page_offers_exactly_the_courses_that_can_be_saved(self):
        with self.client.session_transaction() as session:
            session["sms_student_id"] = "1"
        page = self.client.get("/sms/").text
        for course in range(30, 37):
            self.assertIn(f'name="wish_{course}"', page)
        self.assertNotIn('name="wish_40"', page)


if __name__ == "__main__":
    unittest.main()
