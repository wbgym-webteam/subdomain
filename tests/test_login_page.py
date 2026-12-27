"""Tests for the login page, which only shows the form while a module is open."""

import json
import unittest
from pathlib import Path

import support
from app import create_app

app = create_app()
STATUS = Path(support.WORK) / "app" / "data" / "module_status.json"
CLOSED = "Zurzeit ist keine Anmeldung möglich"


class LoginPageTests(unittest.TestCase):
    def setUp(self):
        self.client = app.test_client()
        old = STATUS.read_text()
        self.addCleanup(STATUS.write_text, old)

    def set_active(self, *names):
        modules = {name: "active" if name in names else "inactive" for name in ("TdW", "SmS", "PT")}
        STATUS.write_text(json.dumps({"modules": modules}))

    def test_closed_message_replaces_the_form_if_nothing_is_open(self):
        self.set_active()
        for page in (self.client.get("/login"), self.client.post("/login", data={"event": "pt", "logincode": "x"})):
            self.assertIn(CLOSED, page.text)
            self.assertIn("Webteam_Logo.png", page.text)
            self.assertNotIn("logincode", page.text)

    def test_form_is_shown_as_soon_as_one_module_is_open(self):
        for name in ("TdW", "SmS", "PT"):
            with self.subTest(name):
                self.set_active(name)
                page = self.client.get("/login").text
                self.assertNotIn(CLOSED, page)
                self.assertIn('name="logincode"', page)

    def test_messages_are_still_shown_while_everything_is_closed(self):
        self.set_active()
        with self.client.session_transaction() as session:
            session["_flashes"] = [("error", "Nicht gespeichert")]
        self.assertIn("Nicht gespeichert", self.client.get("/login").text)


if __name__ == "__main__":
    unittest.main()
