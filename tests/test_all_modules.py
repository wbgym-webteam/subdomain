"""Tests that TdW, SmS and PT work next to each other in one app."""

import os
import unittest
from unittest import mock

import support  # noqa: F401  (has to come before the app)
from test_backup_views import ViewCase, app

from app import create_app

PANELS = ("/admin/tdw/panel", "/admin/sms/panel", "/admin/pt/panel")
ADMIN = {"username": "admin", "password": "test"}


class PanelTests(ViewCase):
    def test_every_panel_opens_and_links_to_the_others(self):
        for url in PANELS:
            with self.subTest(url):
                page = self.client.get(url)
                self.assertEqual(page.status_code, 200)
                for other in PANELS:
                    if other != url:
                        self.assertIn(f'href="{other}"', page.text)

    def test_tdw_admin_is_not_served_under_the_student_address(self):
        self.assertEqual(self.client.get("/tdw/panel").status_code, 404)


class AdminLoginTests(ViewCase):
    def log_in_after(self, method, url):
        """Where an admin ends up who opened the url without being logged in."""
        visitor = app.test_client()
        login = visitor.open(url, method=method).location
        self.assertTrue(login.startswith("/admin_login"), login)
        return visitor.post(login, data=ADMIN).location

    def test_login_leads_back_to_the_page_you_wanted(self):
        for url in PANELS:
            with self.subTest(url):
                self.assertEqual(self.log_in_after("GET", url), url)

    def test_login_never_leads_to_an_address_that_only_accepts_forms(self):
        for url in ("/admin/tdw/upload_file", "/admin/sms/upload_file", "/admin/pt/upload_file"):
            with self.subTest(url):
                self.assertIn(self.log_in_after("POST", url), PANELS)

    def test_login_never_leads_to_another_site(self):
        for target in ("https://example.com/", "//example.com/admin/"):
            with self.subTest(target):
                page = app.test_client().post("/admin_login", query_string={"next": target}, data=ADMIN)
                self.assertIn(page.location, PANELS)

    def test_first_panel_is_sms_only_while_sms_is_open_and_pt_is_not(self):
        for active, panel in (("SmS", "sms"), ("PT", "pt"), ("TdW", "pt"), (None, "pt")):
            with self.subTest(active), mock.patch("app.auth.is_module_active", lambda name: name == active):
                self.assertEqual(app.test_client().post("/admin_login", data=ADMIN).location, f"/admin/{panel}/panel")


class StudentLoginTests(ViewCase):
    ERRORS = {"tdw": "Falscher Login-Code", "sms": "Ungültiger Login-Code für SmS", "pt": "Falscher Login-Code"}

    def setUp(self):
        super().setUp()
        self.sql(
            "INSERT INTO students (id, grade, grade_selector, logincode) VALUES (1, 9, 1, 'tdw1')",
            "INSERT INTO students_sms (Student_id, grade, grade_selector, logincode) VALUES (1, 9, 1, 'sms1')",
            "INSERT INTO pt_students (id, password_hash, grade, grade_selector, logincode, gender) VALUES (1, 'x', 9, 1, 'pt1', 'm')",
        )

    def log_in(self, event, code):
        self.client = app.test_client()
        return self.client.post("/login", data={"event": event, "logincode": code})

    def test_a_code_only_opens_its_own_module(self):
        for event in self.ERRORS:
            for code in ("tdw1", "sms1", "pt1", "wrong"):
                with self.subTest(event=event, code=code):
                    page = self.log_in(event, code)
                    if code == f"{event}1":
                        self.assertEqual(page.location, f"/{event}")
                        self.assertEqual(self.client.get(f"/{event}/").status_code, 200)
                    else:
                        self.assertEqual(page.location, "/login")
                        self.assertIn(self.ERRORS[event], self.client.get("/login").text)
                        self.assertEqual(self.client.get(f"/{event}/").location, "/login")

    def test_a_closed_module_refuses_its_codes(self):
        for name, event in (("TdW", "tdw"), ("SmS", "sms"), ("PT", "pt")):
            with self.subTest(event):
                self.set_status("active")
                self.client = app.test_client()
                with self.client.session_transaction() as session:
                    session["admin_logged_in"] = True
                self.client.post(f"/admin/{event}/module_status")
                self.assertIn("Bitte wählen Sie ein aktives Modul", self.log_in(event, f"{event}1").text)


class SetupTests(unittest.TestCase):
    def test_app_does_not_start_without_a_secret_key(self):
        with mock.patch.dict(os.environ, SECRET_KEY=""):
            self.assertRaises(RuntimeError, create_app)


if __name__ == "__main__":
    unittest.main()
