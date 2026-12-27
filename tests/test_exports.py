"""Tests for the files an admin can export from the TdW and PT panels."""

import io
import unittest
import zipfile

import support  # noqa: F401  (has to come before the app)
from docx import Document
from openpyxl import load_workbook
from test_backup_views import ViewCase, workbook

# (id, grade, class, login code), in the order the export has to sort them by name
NAMES = [[1, "Beta", "Ben"], [2, "Alpha", "Ana"], [3, "Gamma", "Gus"], [4, "Delta", "Dana"]]


class LogincodeTests(ViewCase):
    MODULES = {
        "tdw": ("/admin/tdw/export_logincodes", "TdW_Logincodes",
                "INSERT INTO students (id, grade, grade_selector, logincode) VALUES ({0}, {1}, '{2}', 'code{0}')"),
        "pt": ("/admin/pt/export_logincodes_secure", "PT_Logincodes",
               "INSERT INTO pt_students (id, password_hash, grade, grade_selector, logincode, gender)"
               " VALUES ({0}, 'x', {1}, '{2}', 'code{0}', 'm')"),
    }

    def export(self, module, students):
        """The exported codes as {file name: [login codes]}."""
        url, prefix, insert = self.MODULES[module]
        self.sql(*(insert.format(*s) for s in students))
        page = self.client.post(url, data={"file": (workbook(NAMES), "names.xlsx")})
        self.assertEqual(page.status_code, 200, f"redirected to {page.location}")
        files = {}
        with zipfile.ZipFile(io.BytesIO(page.data)) as archive:
            for name in archive.namelist():
                rows = Document(io.BytesIO(archive.read(name))).tables[0].rows
                files[name.removeprefix(prefix + "_")] = [row.cells[-1].text for row in rows[1:]]
        return files

    def test_one_file_per_class_sorted_by_name(self):
        for module in self.MODULES:
            with self.subTest(module):
                files = self.export(module, [(1, 9, 1), (2, 9, 1), (3, 9, 2), (4, 5, 1)])
                self.assertEqual(files, {"5.docx": ["code4"], "9_1.docx": ["code2", "code1"], "9_2.docx": ["code3"]})

    def test_classes_may_have_letters(self):
        for module in self.MODULES:
            with self.subTest(module):
                self.assertEqual(self.export(module, [(1, 9, "a"), (3, 9, "b")]),
                                 {"9_a.docx": ["code1"], "9_b.docx": ["code3"]})


class PTAssignmentTests(ViewCase):
    HEADER = ("First Name", "Last Name", "Grade", "Login Code", "Course Title", "Presenter", "Teacher",
              "Description", "Slot", "Column", "Room", "Max Students")

    def test_excel_has_all_assignments_and_one_sheet_per_slot(self):
        self.sql(
            "INSERT INTO pt_students (id, password_hash, grade, grade_selector, logincode, gender) VALUES (1, 'x', 9, 1, 'pt1', 'm')",
            "INSERT INTO pt_presentations (id, title, presenter, teacher, description, slot, max_students, \"column\", room, gender)"
            " VALUES (10, 'Yoga', 'P', 'T', 'D', 1, 20, 1, 'A1', 'u'), (11, 'Judo', 'Q', NULL, NULL, 2, 15, 3, 'B2', 'u')",
            "INSERT INTO pt_assignments (student_id, presentation_id, slot) VALUES (1, 11, 2), (1, 10, 1)",
        )
        page = self.client.get("/admin/pt/export_assignments")
        self.assertEqual(page.status_code, 200, f"redirected to {page.location}")
        book = load_workbook(io.BytesIO(page.data))
        yoga = (None, None, 9, "pt1", "Yoga", "P", "T", "D", 1, 1, "A1", 20)
        judo = (None, None, 9, "pt1", "Judo", "Q", None, None, 2, 3, "B2", 15)
        self.assertEqual({s.title: list(s.values) for s in book.worksheets}, {
            "All Assignments": [self.HEADER, yoga, judo],
            "Slot 1": [self.HEADER, yoga],
            "Slot 2": [self.HEADER, judo],
            "Slot 3": [self.HEADER],
        })


if __name__ == "__main__":
    unittest.main()
