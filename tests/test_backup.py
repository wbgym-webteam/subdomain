"""Tests for the backup core. They only ever use databases in temporary folders."""

import os
import sqlite3
import tempfile
import threading
import unittest
from contextlib import closing
from datetime import datetime
from pathlib import Path
from unittest import mock

import support  # noqa: F401  (has to come before the app)
from app import backup
from app.backup import BERLIN, BackupError

SCHEMA = """
CREATE TABLE pt_students (id INTEGER PRIMARY KEY, first_name TEXT, email TEXT, grade INT, grade_selector INT, logincode TEXT, gender TEXT);
CREATE TABLE pt_presentations (id INTEGER PRIMARY KEY, title TEXT, slot INT, room TEXT);
CREATE TABLE pt_selections (id INTEGER PRIMARY KEY, student_id INT, presentation_id INT, ranking INT);
CREATE TABLE pt_assignments (id INTEGER PRIMARY KEY, student_id INT, presentation_id INT, slot INT);
CREATE TABLE students (id INTEGER PRIMARY KEY, last_name TEXT, first_name TEXT, grade INT, grade_selector INT, logincode TEXT);
CREATE TABLE presentations (id INTEGER PRIMARY KEY, title TEXT, presenter TEXT, abstract TEXT, grades TEXT);
CREATE TABLE selections (id INTEGER PRIMARY KEY, student_id INT, presentation_id INT);
CREATE TABLE blocked_presentations (id INTEGER PRIMARY KEY, student_id INT, presentation_id INT);
CREATE TABLE students_sms (Student_id INTEGER PRIMARY KEY, grade INT, grade_selector INT, logincode TEXT, gender TEXT);
CREATE TABLE courses (course_id INTEGER PRIMARY KEY, course_title TEXT, course_maximum_people INT);
CREATE TABLE student_course (Student_id INT, Course_id INT, weight INT, PRIMARY KEY (Student_id, Course_id));
CREATE TABLE sms_assignment (id INTEGER PRIMARY KEY, student_id INT, course_id INT, session INT);

INSERT INTO pt_students VALUES (1, NULL, NULL, 9, 2, 'baum11111', 'm'), (2, NULL, NULL, 8, 1, 'haus22222', 'w');
INSERT INTO pt_presentations VALUES (10, 'Yoga', 1, 'A1'), (11, 'Kochen', 2, 'A2');
INSERT INTO pt_selections VALUES (1, 1, 10, 3), (2, 1, 11, 1), (3, 2, 10, 2);
INSERT INTO pt_assignments VALUES (1, 1, 10, 1);
INSERT INTO students VALUES (1, NULL, NULL, 10, 3, 'buch33333');
INSERT INTO presentations VALUES (20, 'Physik', 'X', NULL, '10');
INSERT INTO selections VALUES (1, 1, 20);
INSERT INTO students_sms VALUES (1, 7, 1, 'stuhl44444', NULL);
INSERT INTO courses VALUES (30, 'Schach', 12);
INSERT INTO student_course VALUES (1, 30, 4);
INSERT INTO sms_assignment VALUES (1, 1, 30, 1);
"""


def berlin(*args):
    return datetime(*args, tzinfo=BERLIN)


class BackupCase(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)
        self.live = self.dir / "wbgym.db"
        self.folder = self.dir / "backup"
        self.sql(SCHEMA)

    def sql(self, script, path=None):
        with closing(sqlite3.connect(path or self.live)) as conn:
            conn.executescript(script)
            conn.commit()

    def rows(self, query, path=None):
        with closing(sqlite3.connect(path or self.live)) as conn:
            return conn.execute(query).fetchall()

    def names(self):
        return [b.name for b in backup.list_backups(self.folder)]

    def snapshot(self):
        """Back up the live database and return the path of the copy."""
        return self.folder / backup.create_backup(self.live, self.folder)

    def counts(self, module, copy):
        """Only the tables with differences, as {table: (back, lost, changed)}."""
        return {
            t["table"]: (t["back"], t["lost"], t["changed"])
            for t in backup.compare_counts(self.live, copy, module)
            if t["back"] or t["lost"] or t["changed"]
        }


class CreateTests(BackupCase):
    def test_backup_is_a_full_database_named_after_berlin_time(self):
        name = backup.create_backup(self.live, self.folder, berlin(2026, 12, 26, 14, 0, 0))
        self.assertEqual(name, "2026-12-26_14-00-00_bu.db")
        self.assertEqual(self.rows("SELECT logincode FROM pt_students", self.folder / name), [("baum11111",), ("haus22222",)])
        self.assertEqual(self.rows("SELECT weight FROM student_course", self.folder / name), [(4,)])

    def test_same_second_never_overwrites_a_backup(self):
        now = berlin(2026, 12, 26, 14, 0, 0)
        backup.create_backup(self.live, self.folder, now)
        self.sql("DELETE FROM pt_selections")
        backup.create_backup(self.live, self.folder, now)
        self.assertEqual(self.names(), ["2026-12-26_14-00-00_2_bu.db", "2026-12-26_14-00-00_bu.db"])
        self.assertEqual(self.rows("SELECT count(*) FROM pt_selections", self.folder / "2026-12-26_14-00-00_bu.db"), [(3,)])

    def test_unsaved_changes_of_a_running_write_are_not_in_the_backup(self):
        with closing(sqlite3.connect(self.live)) as writer:
            writer.execute("DELETE FROM pt_selections")
            copy = self.snapshot()
            writer.rollback()
        self.assertEqual(self.rows("SELECT count(*) FROM pt_selections", copy), [(3,)])

    def test_failed_backup_raises_and_leaves_no_file(self):
        with self.assertRaises(BackupError):
            backup.create_backup(self.dir / "missing.db", self.folder)
        self.assertEqual(list(self.folder.iterdir()), [])
        self.assertFalse((self.dir / "missing.db").exists())

    def test_unusable_folder_raises_backup_error(self):
        self.folder.write_text("a file, not a folder")
        with self.assertRaises(BackupError):
            backup.create_backup(self.live, self.folder)

    def test_parallel_backups_all_survive(self):
        now = berlin(2026, 12, 26, 14, 0, 0)
        threads = [threading.Thread(target=backup.create_backup, args=(self.live, self.folder, now)) for _ in range(6)]
        [t.start() for t in threads]
        [t.join() for t in threads]
        self.assertEqual(len(self.names()), 6)


class ListTests(BackupCase):
    def test_lists_only_backups_newest_first(self):
        self.assertEqual(self.names(), [])
        for hour in (9, 14, 11):
            backup.create_backup(self.live, self.folder, berlin(2026, 12, 26, hour))
        (self.folder / "notes.txt").write_text("x")
        (self.folder / "half.tmp").write_text("x")
        self.assertEqual([b.time.hour for b in backup.list_backups(self.folder)], [14, 11, 9])

    def test_a_file_vanishing_while_listing_does_not_hide_the_others(self):
        self.folder.mkdir()
        for hour in (9, 10, 11):
            path = self.folder / f"2026-12-26_{hour:02d}-00-00_bu.db"
            path.write_bytes(b"x")
        with os.scandir(self.folder) as found:
            entries = sorted(found, key=lambda e: e.name)
        gone = mock.Mock(stat=mock.Mock(side_effect=FileNotFoundError))
        gone.name = entries[0].name
        with mock.patch("app.backup.os.scandir") as scandir:
            scandir.return_value.__enter__.return_value = [gone, *entries[1:]]
            self.assertEqual([b.time.hour for b in backup.list_backups(self.folder)], [11, 10])

    def test_only_listed_names_resolve_to_a_path(self):
        name = backup.create_backup(self.live, self.folder)
        self.assertEqual(Path(backup.backup_path(self.folder, name)), self.folder / name)
        for bad in ("../wbgym.db", "..\\wbgym.db", str(self.live), "2020-01-01_00-00-00_bu.db", "", None):
            with self.subTest(bad), self.assertRaises(BackupError):
                backup.backup_path(self.folder, bad)


class PruneTests(BackupCase):
    def fill(self, *stamps):
        self.folder.mkdir(exist_ok=True)
        for stamp in stamps:
            (self.folder / f"{stamp}_bu.db").write_bytes(b"")

    def test_deletes_old_backups_beyond_the_newest_20(self):
        self.fill(*[f"2026-01-01_{h:02d}-00-00" for h in range(5)])
        self.fill(*[f"2026-12-20_{h:02d}-00-00" for h in range(19)])
        backup.create_backup(self.live, self.folder, berlin(2026, 12, 26, 14))
        self.assertEqual(len(self.names()), 20)
        self.assertNotIn("2026-01-01_04-00-00_bu.db", self.names())

    def test_keeps_the_newest_20_however_old(self):
        self.fill(*[f"2025-01-01_{h:02d}-00-00" for h in range(22)])
        backup.create_backup(self.live, self.folder, berlin(2026, 12, 26, 14))
        self.assertEqual(len(self.names()), 20)
        self.assertEqual(self.names()[-1], "2025-01-01_03-00-00_bu.db")

    def test_keeps_everything_from_the_last_30_days(self):
        self.fill(*[f"2026-11-27_{h:02d}-00-00" for h in range(24)], *[f"2026-12-01_{h:02d}-00-00" for h in range(24)])
        backup.create_backup(self.live, self.folder, berlin(2026, 12, 26, 14))
        self.assertEqual(len(self.names()), 49)


class StatusTests(BackupCase):
    def active(self, content):
        path = self.dir / "status.json"
        path.write_text(content)
        return backup.any_module_active(path)

    def test_any_active_module_counts(self):
        self.assertTrue(self.active('{"modules": {"TdW": "inactive", "SmS": "active"}}'))
        self.assertFalse(self.active('{"modules": {"TdW": "inactive", "SmS": "inactive", "PT": "inactive"}}'))

    def test_unreadable_status_counts_as_active(self):
        self.assertTrue(backup.any_module_active(self.dir / "missing.json"))
        for broken in ("", "{", "[]", "{}", '{"modules": null}'):
            with self.subTest(broken):
                self.assertTrue(self.active(broken))


class CompareTests(BackupCase):
    def test_identical_databases_have_no_differences(self):
        copy = self.snapshot()
        for module in ("pt", "tdw", "sms"):
            self.assertEqual(self.counts(module, copy), {})

    def test_counts_what_comes_back_is_lost_and_changes(self):
        copy = self.snapshot()
        self.sql("""DELETE FROM pt_selections WHERE student_id = 2;
                    UPDATE pt_selections SET ranking = 1 WHERE id = 1;
                    INSERT INTO pt_selections VALUES (9, 2, 11, 1);
                    DELETE FROM pt_assignments;""")
        self.assertEqual(self.counts("pt", copy), {"pt_selections": (1, 1, 1), "pt_assignments": (1, 0, 0)})

    def test_resubmitting_the_same_choices_is_no_difference(self):
        copy = self.snapshot()
        self.sql("""DELETE FROM pt_selections WHERE student_id = 1;
                    INSERT INTO pt_selections VALUES (50, 1, 11, 1), (51, 1, 10, 3);
                    DELETE FROM selections; INSERT INTO selections VALUES (70, 1, 20);""")
        self.assertEqual(self.counts("pt", copy), {})
        self.assertEqual(self.counts("tdw", copy), {})

    def test_each_module_only_sees_its_own_differences(self):
        copy = self.snapshot()
        self.sql("DELETE FROM selections; UPDATE student_course SET weight = 1; UPDATE courses SET course_maximum_people = 9")
        self.assertEqual(self.counts("pt", copy), {})
        self.assertEqual(self.counts("tdw", copy), {"selections": (1, 0, 0)})
        self.assertEqual(self.counts("sms", copy), {"student_course": (0, 0, 1), "courses": (0, 0, 1)})

    def test_change_from_or_to_an_empty_value_is_found(self):
        copy = self.snapshot()
        self.sql("UPDATE pt_presentations SET room = NULL WHERE id = 10")
        self.assertEqual(self.counts("pt", copy), {"pt_presentations": (0, 0, 1)})

    def test_rows_name_student_class_course_and_change(self):
        copy = self.snapshot()
        self.sql("UPDATE pt_selections SET ranking = 1 WHERE id = 1; DELETE FROM pt_selections WHERE id = 3")
        page = backup.compare_rows(self.live, copy, "pt", "pt_selections")
        self.assertEqual(page, {"more": False, "rows": [
            {"kind": "changed", "entry": "Student 1 (9/2), 10 Yoga", "changes": ["ranking: 1 → 3"]},
            {"kind": "back", "entry": "Student 2 (8/1), 10 Yoga", "changes": []},
        ]})

    def test_rows_still_name_a_student_deleted_from_the_site(self):
        copy = self.snapshot()
        self.sql("DELETE FROM students_sms; DELETE FROM courses; DELETE FROM student_course")
        page = backup.compare_rows(self.live, copy, "sms", "student_course")
        self.assertEqual(page["rows"], [{"kind": "back", "entry": "Student 1 (7/1), 30 Schach", "changes": []}])

    def test_personal_values_are_only_reported_as_changed(self):
        copy = self.snapshot()
        self.sql("UPDATE pt_students SET logincode = 'neu99999', first_name = 'Anna', email = 'a@b.de', grade = 10 WHERE id = 1")
        page = backup.compare_rows(self.live, copy, "pt", "pt_students")
        self.assertEqual(page["rows"], [{"kind": "changed", "entry": "Student 1 (10/2)",
                                         "changes": ["first_name changed", "email changed", "grade: 10 → 9", "logincode changed"]}])

    def test_rows_come_in_pages_of_50_without_gaps(self):
        copy = self.snapshot()
        self.sql("WITH RECURSIVE n(i) AS (SELECT 100 UNION ALL SELECT i + 1 FROM n WHERE i < 219) INSERT INTO selections (student_id, presentation_id) SELECT i, 20 FROM n")
        pages = [backup.compare_rows(self.live, copy, "tdw", "selections", offset) for offset in (0, 50, 100)]
        self.assertEqual([(len(p["rows"]), p["more"]) for p in pages], [(50, True), (50, True), (20, False)])
        self.assertEqual(len({r["entry"] for p in pages for r in p["rows"]}), 120)
        self.assertEqual({r["kind"] for p in pages for r in p["rows"]}, {"lost"})

    def test_unknown_module_or_table_is_refused(self):
        copy = self.snapshot()
        with self.assertRaises(BackupError):
            backup.compare_counts(self.live, copy, "nope")
        with self.assertRaises(BackupError):
            backup.compare_rows(self.live, copy, "pt", "selections")

    def test_comparing_changes_neither_file(self):
        copy = self.snapshot()
        self.sql("DELETE FROM pt_selections")
        before = self.live.read_bytes(), copy.read_bytes()
        backup.compare_counts(self.live, copy, "pt")
        backup.compare_rows(self.live, copy, "pt", "pt_selections")
        self.assertEqual((self.live.read_bytes(), copy.read_bytes()), before)


class RestoreTests(BackupCase):
    def test_restores_the_module_and_leaves_the_others_alone(self):
        copy = self.snapshot()
        self.sql("""DELETE FROM pt_students; DELETE FROM pt_presentations; DELETE FROM pt_selections; DELETE FROM pt_assignments;
                    INSERT INTO pt_students VALUES (7, NULL, NULL, 5, 1, 'neu77777', 'm');
                    DELETE FROM selections; UPDATE student_course SET weight = 1;""")
        backup.restore_module(self.live, copy, "pt")
        self.assertEqual(self.rows("SELECT id, logincode FROM pt_students"), [(1, "baum11111"), (2, "haus22222")])
        self.assertEqual(self.rows("SELECT * FROM pt_selections"), [(1, 1, 10, 3), (2, 1, 11, 1), (3, 2, 10, 2)])
        self.assertEqual(self.rows("SELECT * FROM pt_assignments"), [(1, 1, 10, 1)])
        self.assertEqual(self.rows("SELECT * FROM pt_presentations"), [(10, "Yoga", 1, "A1"), (11, "Kochen", 2, "A2")])
        self.assertEqual(self.rows("SELECT * FROM selections"), [])
        self.assertEqual(self.rows("SELECT weight FROM student_course"), [(1,)])

    def test_restores_columns_by_name_when_their_order_differs(self):
        copy = self.snapshot()
        self.sql("""DROP TABLE pt_presentations;
                    CREATE TABLE pt_presentations (id INTEGER PRIMARY KEY, room TEXT, slot INT, title TEXT);""")
        backup.restore_module(self.live, copy, "pt")
        self.assertEqual(self.rows("SELECT title, room FROM pt_presentations WHERE id = 10"), [("Yoga", "A1")])

    def assert_refused_unchanged(self, copy):
        before = self.live.read_bytes()
        with self.assertRaises(BackupError):
            backup.restore_module(self.live, copy, "pt")
        self.assertEqual(self.live.read_bytes(), before)

    def test_refuses_a_file_that_is_no_database(self):
        copy = self.snapshot()
        copy.write_bytes(b"not a database" * 500)
        self.assert_refused_unchanged(copy)

    def test_refuses_a_damaged_backup(self):
        self.sql("WITH RECURSIVE n(i) AS (SELECT 100 UNION ALL SELECT i + 1 FROM n WHERE i < 5000) INSERT INTO selections (student_id, presentation_id) SELECT i, 20 FROM n")
        copy = self.snapshot()
        data = bytearray(copy.read_bytes())
        data[-8192:] = b"\xff" * 8192
        copy.write_bytes(data)
        self.assert_refused_unchanged(copy)

    def test_refuses_a_backup_with_other_columns_or_missing_tables(self):
        for change in ("ALTER TABLE pt_students ADD COLUMN extra TEXT", "DROP TABLE pt_assignments"):
            with self.subTest(change):
                copy = self.snapshot()
                self.sql(change, copy)
                self.assert_refused_unchanged(copy)

    def test_failure_halfway_restores_nothing(self):
        copy = self.snapshot()
        self.sql("""DELETE FROM pt_selections;
                    CREATE TRIGGER stop BEFORE INSERT ON pt_assignments BEGIN SELECT RAISE(ABORT, 'stop'); END;""")
        with self.assertRaises(BackupError):
            backup.restore_module(self.live, copy, "pt")
        self.assertEqual(self.rows("SELECT count(*) FROM pt_selections"), [(0,)])
        self.assertEqual(self.rows("SELECT count(*) FROM pt_students"), [(2,)])


if __name__ == "__main__":
    unittest.main()
