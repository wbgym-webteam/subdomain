"""Tests for the admin login. Usernames and passwords are matched by position."""

import os
import unittest
from unittest import mock

import support  # noqa: F401  (has to come before the app)
from app import create_app

app = create_app()
USERS, PASSWORDS = "anna, ben", "pwA, pwBä"


class AdminLoginTests(unittest.TestCase):
    def logs_in(self, users, passwords, username, password):
        with mock.patch.dict(os.environ, ADMIN_USERNAMES=users, ADMIN_PASSWORDS=passwords):
            client = app.test_client()
            client.post("/admin_login", data={"username": username, "password": password})
            with client.session_transaction() as session:
                return bool(session.get("admin_logged_in"))

    def test_each_admin_gets_in_with_their_own_password(self):
        self.assertTrue(self.logs_in(USERS, PASSWORDS, "anna", "pwA"))
        self.assertTrue(self.logs_in(USERS, PASSWORDS, "ben", "pwBä"))

    def test_wrong_credentials_are_refused(self):
        for username, password in (("anna", "wrong"), ("eve", "pwA"), ("anna", "pwBä"), ("anna", ""), ("", "pwA")):
            with self.subTest(f"{username}/{password}"):
                self.assertFalse(self.logs_in(USERS, PASSWORDS, username, password))

    def test_blank_login_never_works(self):
        for users, passwords in (("", ""), ("anna,", "pwA,"), ("anna", "")):
            with self.subTest(users=users, passwords=passwords):
                self.assertFalse(self.logs_in(users, passwords, "", ""))
                self.assertFalse(self.logs_in(users, "", "anna", ""))


if __name__ == "__main__":
    unittest.main()
