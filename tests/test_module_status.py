"""Tests for the module status file. It is not in Git, so the app has to create it."""

import json
import shutil
import unittest

import support
from app import create_app

STATUS = support.WORK / "app" / "data" / "module_status.json"


class ModuleStatusTests(unittest.TestCase):
    def modules_after_start(self):
        create_app()
        return json.loads(STATUS.read_text())["modules"]

    def test_missing_file_is_created_with_everything_closed(self):
        STATUS.unlink(missing_ok=True)
        self.assertEqual(self.modules_after_start(), {"TdW": "inactive", "SmS": "inactive", "PT": "inactive"})

    def test_missing_folder_is_created_too(self):
        shutil.move(STATUS.parent, support.WORK / "data-away")
        try:
            self.assertEqual(set(self.modules_after_start().values()), {"inactive"})
        finally:
            shutil.rmtree(STATUS.parent, ignore_errors=True)
            shutil.move(support.WORK / "data-away", STATUS.parent)

    def test_module_missing_in_the_file_is_added_closed(self):
        STATUS.write_text('{"modules": {"TdW": "inactive", "SmS": "active"}}')
        self.assertEqual(self.modules_after_start(), {"TdW": "inactive", "SmS": "active", "PT": "inactive"})

    def test_complete_file_is_left_alone(self):
        content = '{"modules": {"PT": "active", "TdW": "inactive", "SmS": "active"}}'
        STATUS.write_text(content)
        self.modules_after_start()
        self.assertEqual(STATUS.read_text(), content)

    def test_unreadable_file_is_not_overwritten(self):
        STATUS.write_text('{"modules": {"PT": "act')
        create_app()
        self.assertEqual(STATUS.read_text(), '{"modules": {"PT": "act')


if __name__ == "__main__":
    unittest.main()
