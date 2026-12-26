"""Tests for the backup routes, the timer command, the admin panels and the
automatic backups around imports, engine runs and module switches.

Not every branch has every module, so tests for a missing panel are skipped."""

import io
import json
import sqlite3
import unittest
from contextlib import closing
from datetime import datetime, timedelta
from unittest import mock

import support
from openpyxl import Workbook
from sqlalchemy import event

from app import backup, create_app, db
from app.backup import BERLIN, BackupError

app = create_app()
FOLDER = support.WORK / "instance" / "backup"
LIVE = support.WORK / "instance" / "wbgym.db"
STATUS = support.WORK / "app" / "data" / "module_status.json"

PANELS = [m for m in ("pt", "tdw", "sms") if f"/admin/{m}/panel" in {r.rule for r in app.url_map.iter_rules()}]
needs = lambda module: unittest.skipUnless(module in PANELS, f"no {module} panel on this branch")

# module: (table with choices, statement that adds one)
CHOICES = {
    "pt": ("pt_selections", "INSERT INTO pt_selections (student_id, presentation_id, ranking) VALUES (1, 10, 3)"),
    "tdw": ("selections", "INSERT INTO selections (student_id, presentation_id) VALUES (1, 20)"),
    "sms": ("student_course", "INSERT INTO student_course (Student_id, Course_id, weight) VALUES (1, 30, 4)"),
}


class ViewCase(unittest.TestCase):
    def setUp(self):
        with closing(sqlite3.connect(LIVE)) as conn:
            for (table,) in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'").fetchall():
                conn.execute(f'DELETE FROM "{table}"')
            conn.commit()
        for path in FOLDER.glob("*"):
            path.unlink()
        self.set_status("active")
        self.client = app.test_client()
        self.client.post("/admin_login", data={"username": "admin", "password": "test"})

    def set_status(self, status):
        STATUS.write_text(json.dumps({"modules": {"TdW": status, "SmS": status, "PT": status}}))

    def status(self, name):
        return json.loads(STATUS.read_text())["modules"][name]

    def sql(self, *statements, path=LIVE):
        with closing(sqlite3.connect(path)) as conn:
            for statement in statements:
                conn.execute(statement)
            conn.commit()

    def rows(self, query, path=LIVE):
        with closing(sqlite3.connect(path)) as conn:
            return conn.execute(query).fetchall()

    def names(self):
        """Names of all backups, oldest first."""
        return [b.name for b in backup.list_backups(FOLDER)][::-1]

    def snapshot(self):
        return backup.create_backup(LIVE, FOLDER)

    def no_backups_possible(self):
        return mock.patch("app.backup_views.create_backup", side_effect=BackupError("disk full"))


class AccessTests(ViewCase):
    def test_everything_needs_the_admin_login(self):
        name = self.snapshot()
        visitor = app.test_client()
        m = PANELS[0]
        calls = [
            ("POST", f"/admin/backups/{m}/create", {}),
            ("POST", f"/admin/backups/{m}/restore", {"file": name}),
            ("GET", f"/admin/backups/{m}/compare?file={name}", None),
            ("GET", f"/admin/backups/{m}/compare/{CHOICES[m][0]}?file={name}", None),
            ("GET", f"/admin/backups/download/{name}", None),
        ]
        for method, url, data in calls:
            with self.subTest(url):
                page = visitor.open(url, method=method, data=data)
                self.assertEqual((page.status_code, page.location), (302, "/admin_login"))
                script = visitor.open(url, method=method, data=data, headers={"X-Requested-With": "XMLHttpRequest"})
                self.assertEqual(script.status_code, 401)
        self.assertEqual(self.names(), [name])

    def test_links_cannot_create_or_restore(self):
        for action in ("create", "restore"):
            self.assertEqual(self.client.get(f"/admin/backups/{PANELS[0]}/{action}").status_code, 405)
        self.assertEqual(self.names(), [])


class RouteTests(ViewCase):
    def test_back_up_now_creates_a_backup_and_reports_it_in_the_panel(self):
        for module in PANELS:
            with self.subTest(module):
                before = len(self.names())
                response = self.client.post(f"/admin/backups/{module}/create")
                self.assertEqual(response.location, f"/admin/{module}/panel#backups")
                self.assertEqual(len(self.names()), before + 1)
                self.assertIn("Backup created", self.client.get(f"/admin/{module}/panel").text)
                self.assertNotIn("Backup created", self.client.get(f"/admin/{module}/panel").text)

    def test_back_up_now_reports_a_failure(self):
        with self.no_backups_possible():
            self.client.post(f"/admin/backups/{PANELS[0]}/create")
        self.assertIn("disk full", self.client.get(f"/admin/{PANELS[0]}/panel").text)

    def test_compare_returns_counts_and_rows(self):
        for module in PANELS:
            with self.subTest(module):
                table, insert = CHOICES[module]
                self.sql(insert)
                name = self.snapshot()
                self.sql(f"DELETE FROM {table}")
                counts = self.client.get(f"/admin/backups/{module}/compare?file={name}").json["tables"]
                self.assertEqual([(t["back"], t["lost"], t["changed"]) for t in counts], [(1, 0, 0)] + [(0, 0, 0)] * 3)
                page = self.client.get(f"/admin/backups/{module}/compare/{table}?file={name}&offset=0").json
                self.assertEqual([r["kind"] for r in page["rows"]], ["back"])

    def test_compare_errors_are_reported_as_json(self):
        name = self.snapshot()
        for url in (f"{PANELS[0]}/compare?file=nope.db", f"nope/compare?file={name}", f"{PANELS[0]}/compare/nope?file={name}"):
            with self.subTest(url):
                response = self.client.get(f"/admin/backups/{url}")
                self.assertEqual(response.status_code, 409)
                self.assertTrue(response.json["error"])

    def test_restore_brings_data_back_and_can_be_undone(self):
        for module in PANELS:
            with self.subTest(module):
                table, insert = CHOICES[module]
                self.sql(insert)
                name = self.snapshot()
                self.sql(f"DELETE FROM {table}")
                response = self.client.post(f"/admin/backups/{module}/restore", data={"file": name})
                self.assertEqual(response.location, f"/admin/{module}/panel#backups")
                self.assertEqual(self.rows(f"SELECT count(*) FROM {table}"), [(1,)])
                self.assertEqual(self.rows(f"SELECT count(*) FROM {table}", FOLDER / self.names()[-1]), [(0,)])
                self.assertIn("restored", self.client.get(f"/admin/{module}/panel").text)

    def test_restore_is_cancelled_when_the_safety_backup_fails(self):
        module = PANELS[0]
        table, insert = CHOICES[module]
        name = self.snapshot()
        self.sql(insert)
        with self.no_backups_possible():
            self.client.post(f"/admin/backups/{module}/restore", data={"file": name})
        self.assertEqual(self.rows(f"SELECT count(*) FROM {table}"), [(1,)])
        self.assertIn("disk full", self.client.get(f"/admin/{module}/panel").text)

    def test_the_safety_backup_does_not_clean_up_the_backup_being_restored(self):
        module = PANELS[0]
        table, insert = CHOICES[module]
        self.sql(insert)
        long_ago = datetime.now(BERLIN) - timedelta(days=90)
        oldest = backup.create_backup(LIVE, FOLDER, long_ago, prune=False)
        for hour in range(1, 21):
            backup.create_backup(LIVE, FOLDER, long_ago + timedelta(hours=hour), prune=False)
        self.sql(f"DELETE FROM {table}")
        self.client.post(f"/admin/backups/{module}/restore", data={"file": oldest})
        self.assertEqual(self.rows(f"SELECT count(*) FROM {table}"), [(1,)])

    def test_unknown_files_are_neither_restored_nor_downloaded(self):
        self.client.post(f"/admin/backups/{PANELS[0]}/restore", data={"file": "../wbgym.db"})
        self.assertEqual(self.names(), [])
        self.assertEqual(self.client.get("/admin/backups/download/nope.db").status_code, 404)

    def test_download_delivers_the_file(self):
        name = self.snapshot()
        response = self.client.get(f"/admin/backups/download/{name}")
        self.assertEqual(response.data, (FOLDER / name).read_bytes())
        self.assertIn(f"filename={name}", response.headers["Content-Disposition"])
        response.close()


class TimerCommandTests(ViewCase):
    def run_command(self):
        return app.test_cli_runner().invoke(args=["backup"])

    def test_backs_up_only_while_a_module_is_active(self):
        self.set_status("inactive")
        self.assertEqual(self.run_command().exit_code, 0)
        self.assertEqual(self.names(), [])
        self.set_status("active")
        self.assertEqual(self.run_command().exit_code, 0)
        self.assertEqual(len(self.names()), 1)

    def test_a_failure_is_visible_to_the_timer(self):
        with self.no_backups_possible():
            result = self.run_command()
        self.assertNotEqual(result.exit_code, 0)
        self.assertIn("disk full", result.output)


class PanelTests(ViewCase):
    def test_every_panel_lists_backups_and_the_schedule(self):
        for hour in range(25):
            backup.create_backup(LIVE, FOLDER, datetime(2026, 12, 1, 0, 0, tzinfo=BERLIN) + timedelta(hours=hour), prune=False)
        for module in PANELS:
            with self.subTest(module):
                self.set_status("active")
                page = self.client.get(f"/admin/{module}/panel").text
                self.assertIn("02.12.2026 00:00", page)
                self.assertEqual(page.count('class="backup-row"'), 20)
                self.assertEqual(page.count('class="backup-row" hidden'), 0)
                self.assertEqual(page.count('class="backup-row backup-older" hidden'), 5)
                self.assertIn("running", page)
                self.set_status("inactive")
                self.assertIn("paused", self.client.get(f"/admin/{module}/panel").text)

    def test_panels_work_without_any_backup(self):
        for module in PANELS:
            self.assertIn("No backups yet", self.client.get(f"/admin/{module}/panel").text)


class SwitchTests(ViewCase):
    def test_switching_a_module_makes_a_backup(self):
        for module in PANELS:
            with self.subTest(module):
                before = len(self.names())
                self.client.post(f"/admin/{module}/module_status")
                self.assertEqual(len(self.names()), before + 1)

    def test_switching_still_works_when_the_backup_fails(self):
        for module, name in (("pt", "PT"), ("tdw", "TdW"), ("sms", "SmS")):
            if module not in PANELS:
                continue
            with self.subTest(module), self.no_backups_possible():
                self.client.post(f"/admin/{module}/module_status")
                self.assertEqual(self.status(name), "inactive")
                self.assertIn("disk full", self.client.get(f"/admin/{module}/panel").text)


def workbook(*sheets):
    """An Excel file with a header row on every sheet."""
    book = Workbook()
    book.remove(book.active)
    for rows in sheets:
        sheet = book.create_sheet()
        sheet.append(["header"])
        for row in rows:
            sheet.append(row)
    data = io.BytesIO()
    book.save(data)
    data.seek(0)
    return data


class ImportTests(ViewCase):
    # module: (students table, workbook with one student)
    IMPORTS = {
        "pt": ("pt_students", lambda: workbook(
            [[5, None, None, None, 9, 1, "m"]], [[10, "Yoga", "P", "T", "D", 1, 20, 1, "A1", "u"]])),
        "tdw": ("students", lambda: workbook(
            [[5, "Muster", "Max", None, 9, 1]], [], [[20, "Physik", "P", None, -1]], [])),
        "sms": ("students_sms", lambda: workbook(
            [[5, None, None, None, 9, 1]], [[30, "Schach", "D", "T", 5, 12, 20, "H", 1, 1]])),
    }

    def upload(self, module):
        return self.client.post(f"/admin/{module}/upload_file", data={"file": (self.IMPORTS[module][1](), "w.xlsx")})

    def test_import_is_backed_up_before_and_after(self):
        for module in PANELS:
            with self.subTest(module):
                table, insert = CHOICES[module]
                students = self.IMPORTS[module][0]
                self.sql(insert)
                before = len(self.names())
                self.upload(module)
                old, new = [FOLDER / n for n in self.names()[before:]]
                self.assertEqual(self.rows(f"SELECT count(*) FROM {table}", old), [(1,)])
                self.assertEqual(self.rows(f"SELECT count(*) FROM {students}", new), [(1,)])
                self.assertEqual(self.rows(f"SELECT count(*) FROM {table}", new), [(0,)])

    def test_import_is_cancelled_when_the_backup_fails(self):
        for module in PANELS:
            with self.subTest(module):
                table, insert = CHOICES[module]
                self.sql(insert)
                with self.no_backups_possible():
                    self.upload(module)
                self.assertEqual(self.rows(f"SELECT count(*) FROM {table}"), [(1,)])
                self.assertIn("disk full", self.client.get(f"/admin/{module}/panel").text)


class EngineTests(ViewCase):
    @needs("pt")
    def test_pt_engine_result_is_backed_up(self):
        def engine():
            self.sql("INSERT INTO pt_assignments (student_id, presentation_id, slot) VALUES (1, 10, 1)")
            yield "Successfully saved 1 assignments."

        with mock.patch("app.pt_admin_views.run_pt_selection_generator", engine):
            self.client.post("/admin/pt/run_selection").get_data()
        self.assertEqual(self.rows("SELECT count(*) FROM pt_assignments", FOLDER / self.names()[-1]), [(1,)])

    @needs("pt")
    def test_pt_engine_log_warns_when_the_backup_fails(self):
        with self.no_backups_possible(), mock.patch(
            "app.pt_admin_views.run_pt_selection_generator", lambda: iter(["Successfully saved 1 assignments."])
        ):
            log = self.client.post("/admin/pt/run_selection").text
        self.assertIn("disk full", log)
        self.assertIn("Engine run finished", log)

    @needs("pt")
    def test_pt_engine_without_a_result_makes_no_backup(self):
        log = self.client.post("/admin/pt/run_selection").text  # there are no students
        self.assertIn("ERROR", log)
        self.assertEqual(self.names(), [])

    @needs("sms")
    def test_sms_engine_result_is_backed_up(self):
        def engine(_):
            self.sql("INSERT INTO sms_assignment (student_id, course_id, session) VALUES (1, 30, 1)")
            return {"total_students": 1, "satisfaction": {}}

        with mock.patch("app.admin_views.run_sms_engine", engine):
            self.client.post("/admin/sms/run_engine")
        self.assertEqual(self.rows("SELECT count(*) FROM sms_assignment", FOLDER / self.names()[-1]), [(1,)])


class SubmitTests(ViewCase):
    """A backup can run between any two commits, so no commit may leave half a submission."""

    def committed_states(self, query, submit):
        seen = []
        with app.app_context():
            factory = db.session.session_factory
        listener = lambda session: seen.append(self.rows(query))
        event.listen(factory.class_, "after_commit", listener)
        try:
            submit()
        finally:
            event.remove(factory.class_, "after_commit", listener)
        return seen

    @needs("pt")
    def test_pt_choices_are_replaced_in_one_step(self):
        self.sql("INSERT INTO pt_selections (student_id, presentation_id, ranking) VALUES (1, 10, 1), (1, 11, 2)")
        with self.client.session_transaction() as session:
            session["pt_student_id"] = "1"
        states = self.committed_states(
            "SELECT presentation_id, ranking FROM pt_selections ORDER BY 1",
            lambda: self.client.post("/pt/submit_selection", data={"ranking_10": "2", "ranking_11": "1", "ranking_12": "0"}),
        )
        self.assertEqual(states, [[(10, 2), (11, 1)]])

    @needs("tdw")
    def test_tdw_choices_are_replaced_in_one_step(self):
        self.sql("INSERT INTO selections (student_id, presentation_id) VALUES (1, 20), (1, 21), (2, 20)")
        with self.client.session_transaction() as session:
            session["tdw_student_id"] = "1"
        states = self.committed_states(
            "SELECT student_id, presentation_id FROM selections ORDER BY 1, 2",
            lambda: self.client.post("/tdw/submit_selection", data={"options": ["21", "22", "23"]}),
        )
        self.assertEqual(states, [[(1, 21), (1, 22), (1, 23), (2, 20)]])

    def submit(self, module, form):
        with self.client.session_transaction() as session:
            session[f"{module}_student_id"] = "1"
        return self.client.post(f"/{module}/submit_selection", data=form)

    @needs("pt")
    def test_pt_form_cannot_write_choices_of_another_student(self):
        self.sql("INSERT INTO pt_selections (student_id, presentation_id, ranking) VALUES (2, 12, 1)")
        self.submit("pt", {"ranking_10, 1), (2, 11": "3", "ranking_(SELECT 13)": "2", "ranking_14": "1"})
        self.assertEqual(self.rows("SELECT student_id, presentation_id, ranking FROM pt_selections ORDER BY 1"), [(1, 14, 1), (2, 12, 1)])

    @needs("tdw")
    def test_tdw_form_values_never_run_as_sql(self):
        self.sql("INSERT INTO selections (student_id, presentation_id) VALUES (2, 20)")
        self.submit("tdw", {"options": ["21", "(SELECT 22)", "0 OR 1=1", "x') OR ('1'='1", ""]})
        self.assertEqual(self.rows("SELECT student_id, presentation_id FROM selections ORDER BY 1"), [(1, 21), (2, 20)])

    @needs("tdw")
    def test_tdw_choosing_nothing_only_clears_the_own_choices(self):
        self.sql("INSERT INTO selections (student_id, presentation_id) VALUES (1, 20), (2, 20)")
        self.submit("tdw", {})
        self.assertEqual(self.rows("SELECT student_id, presentation_id FROM selections"), [(2, 20)])


if __name__ == "__main__":
    unittest.main()
