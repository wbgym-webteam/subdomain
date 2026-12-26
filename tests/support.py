"""Runs the app from a throwaway copy, so tests never touch the real database,
module status or uploads."""

import atexit
import os
import shutil
import sys
import tempfile
from pathlib import Path

SOURCE = Path(__file__).resolve().parents[1] / "src" / "app"
WORK = Path(tempfile.mkdtemp(prefix="subdomain-tests-"))

shutil.copytree(SOURCE, WORK / "app", ignore=shutil.ignore_patterns("__pycache__", ".env", "uploads", "downloads"))
for module in ("pt", "tdw", "sms"):
    (WORK / "app" / "data" / module / "uploads").mkdir(parents=True)

os.environ.update(SECRET_KEY="test", ADMIN_USERNAMES="admin", ADMIN_PASSWORDS="test")
os.chdir(WORK)
sys.path.insert(0, str(WORK))


@atexit.register
def _clean_up():
    os.chdir(SOURCE.parent)
    shutil.rmtree(WORK, ignore_errors=True)
