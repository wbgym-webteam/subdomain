# subdomain\src\app\backup.py
# Backups of the SQLite database: create, list, clean up, compare and restore.
# This file knows nothing about Flask. The routes are in backup_views.py.
#
# All modules share one database file, so every backup contains everything.
# Comparing and restoring always work on the tables of one module only.

import json
import os
import re
import sqlite3
import tempfile
from collections import namedtuple
from contextlib import closing, contextmanager
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

BERLIN = ZoneInfo("Europe/Berlin")
KEEP_DAYS = 30
KEEP_AT_LEAST = 20
PAGE_SIZE = 50

_STAMP = "%Y-%m-%d_%H-%M-%S"
_NAME = re.compile(r"(\d{4}-\d\d-\d\d_\d\d-\d\d-\d\d)(?:_(\d+))?_bu\.db")

# These are never shown, only reported as changed
_PERSONAL = {"first_name", "last_name", "email", "password_hash", "logincode"}


class BackupError(Exception):
    """A backup could not be created, read or restored."""


Backup = namedtuple("Backup", "name time size")

# key:     the columns that identify an entry. The row ids of choices and assignments
#          can't be used, because they change whenever a student submits again.
# student: the key column holding the student id
# item:    the key column holding the course or presentation id
# ignore:  columns that mean nothing to a person (those row ids)
Table = namedtuple("Table", "name label key student item ignore", defaults=(None, None, ()))

# students: (table, id column), items: (table, id column, title column)
Module = namedtuple("Module", "label students items tables")

MODULES = {
    "pt": Module("PT", ("pt_students", "id"), ("pt_presentations", "id", "title"), (
        Table("pt_selections", "Choices", ("student_id", "presentation_id"), "student_id", "presentation_id", ("id",)),
        Table("pt_assignments", "Assignments", ("student_id", "presentation_id", "slot"), "student_id", "presentation_id", ("id",)),
        Table("pt_students", "Students", ("id",), student="id"),
        Table("pt_presentations", "Courses", ("id",), item="id"),
    )),
    "tdw": Module("TdW", ("students", "id"), ("presentations", "id", "title"), (
        Table("selections", "Choices", ("student_id", "presentation_id"), "student_id", "presentation_id", ("id",)),
        Table("blocked_presentations", "Blocked presentations", ("student_id", "presentation_id"), "student_id", "presentation_id", ("id",)),
        Table("students", "Students", ("id",), student="id"),
        Table("presentations", "Presentations", ("id",), item="id"),
    )),
    "sms": Module("SmS", ("students_sms", "Student_id"), ("courses", "course_id", "course_title"), (
        Table("student_course", "Choices", ("Student_id", "Course_id"), "Student_id", "Course_id"),
        Table("sms_assignment", "Assignments", ("student_id", "course_id", "session"), "student_id", "course_id", ("id",)),
        Table("students_sms", "Students", ("Student_id",), student="Student_id"),
        Table("courses", "Courses", ("course_id",), item="course_id"),
    )),
}


# ------------------------------------------------------------------
# Creating, listing and cleaning up


def create_backup(live_path, folder, now=None, prune=True):
    """Copy the live database into the folder and return the name of the new file."""
    now = now or datetime.now(BERLIN)
    tmp = None
    try:
        os.makedirs(folder, mode=0o700, exist_ok=True)
        # mkstemp creates the file so that only the app's own user can read it
        handle, tmp = tempfile.mkstemp(suffix=".tmp", dir=folder)
        os.close(handle)
        # SQLite's own backup function also works while a student is saving
        with closing(sqlite3.connect(_uri(live_path, "ro"), uri=True)) as live, closing(sqlite3.connect(tmp)) as copy:
            live.backup(copy)
        name = _publish(tmp, folder, now.strftime(_STAMP))
    except (OSError, sqlite3.Error) as e:
        raise BackupError(f"The backup could not be created: {e}") from e
    finally:
        if tmp and os.path.exists(tmp):
            os.remove(tmp)

    if prune:
        prune_backups(folder, now)
    return name


def _publish(tmp, folder, stamp):
    """Give the finished copy its final name. os.link never overwrites an existing file."""
    number = 1
    while True:
        name = f"{stamp}_bu.db" if number == 1 else f"{stamp}_{number}_bu.db"
        try:
            os.link(tmp, os.path.join(folder, name))
            return name
        except FileExistsError:
            number += 1


def list_backups(folder):
    """All finished backups, newest first."""
    found = []
    try:
        with os.scandir(folder) as entries:
            for entry in entries:
                match = _NAME.fullmatch(entry.name)
                if not match:
                    continue
                try:
                    size = entry.stat().st_size
                except FileNotFoundError:
                    continue  # cleaned up while listing
                time = datetime.strptime(match[1], _STAMP).replace(tzinfo=BERLIN)
                found.append((match[1], int(match[2] or 1), Backup(entry.name, time, size)))
    except FileNotFoundError:
        pass  # no backup has been made yet
    return [backup for _, _, backup in sorted(found, reverse=True)]


def backup_path(folder, name):
    """The path of a listed backup. Any other name is refused."""
    if name not in {backup.name for backup in list_backups(folder)}:
        raise BackupError("This backup does not exist (anymore).")
    return os.path.join(folder, name)


def prune_backups(folder, now=None):
    """Delete backups older than KEEP_DAYS, but always keep the newest KEEP_AT_LEAST."""
    oldest = (now or datetime.now(BERLIN)) - timedelta(days=KEEP_DAYS)
    for backup in list_backups(folder)[KEEP_AT_LEAST:]:
        if backup.time < oldest:
            try:
                os.remove(os.path.join(folder, backup.name))
            except OSError as e:
                print(f"Could not delete old backup {backup.name}: {e}")


def any_module_active(status_path):
    """Whether a module is running. If that can't be read, rather back up once too often."""
    try:
        with open(status_path, "r") as f:
            return "active" in json.load(f)["modules"].values()
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return True


# ------------------------------------------------------------------
# Comparing and restoring


def _uri(path, mode):
    return f"{Path(path).resolve().as_uri()}?mode={mode}"


def _q(name):
    return f'"{name}"'


def _module(key):
    if key not in MODULES:
        raise BackupError("Unknown module.")
    return MODULES[key]


def _columns(conn, schema, table):
    return [row[1] for row in conn.execute(f"PRAGMA {schema}.table_info({_q(table)})")]


@contextmanager
def _both(live_path, copy_path, module, mode):
    """Open the live database (main) and a backup (bak) together, in one transaction."""
    try:
        with closing(sqlite3.connect(_uri(live_path, mode), uri=True, timeout=30, isolation_level=None)) as conn:
            conn.execute("ATTACH ? AS bak", (_uri(copy_path, "ro"),))
            for table in module.tables:
                live_columns = _columns(conn, "main", table.name)
                if not live_columns or set(live_columns) != set(_columns(conn, "bak", table.name)):
                    raise BackupError(f"This backup does not fit the current database (table {table.name}).")
            conn.execute("BEGIN" if mode == "ro" else "BEGIN IMMEDIATE")
            # Without the commit, closing the connection undoes everything
            yield conn
            conn.execute("COMMIT")
    except sqlite3.Error as e:
        raise BackupError(f"The backup could not be used: {e}") from e


def _differences(conn, table):
    """SQL that yields only the differing rows: g = gone from the site, n = new on the site."""
    values = [c for c in _columns(conn, "main", table.name) if c not in table.key + table.ignore]
    columns = ", ".join(_q(c) for c in (*table.key, *values))
    name = _q(table.name)
    same = " AND ".join(f"g.{_q(k)} = n.{_q(k)}" for k in table.key)
    with_sql = f"""WITH
        g AS (SELECT {columns} FROM bak.{name} EXCEPT SELECT {columns} FROM main.{name}),
        n AS (SELECT {columns} FROM main.{name} EXCEPT SELECT {columns} FROM bak.{name})"""
    return with_sql, f"FROM g FULL JOIN n ON {same}", values


def compare_counts(live_path, copy_path, module_key):
    """Per table: how many entries a restore would bring back, lose and change."""
    module = _module(module_key)
    result = []
    with _both(live_path, copy_path, module, "ro") as conn:
        for table in module.tables:
            with_sql, from_sql, _ = _differences(conn, table)
            key = _q(table.key[0])
            back, lost, changed = conn.execute(f"""{with_sql}
                SELECT count(*) FILTER (WHERE n.{key} IS NULL),
                       count(*) FILTER (WHERE g.{key} IS NULL),
                       count(*) FILTER (WHERE g.{key} = n.{key})
                {from_sql}""").fetchone()
            result.append({"table": table.name, "label": table.label, "back": back, "lost": lost, "changed": changed})
    return result


def compare_rows(live_path, copy_path, module_key, table_name, offset=0):
    """One page of the differences in a table, described for the admin panel."""
    module = _module(module_key)
    table = next((t for t in module.tables if t.name == table_name), None)
    if table is None:
        raise BackupError("Unknown table.")

    with _both(live_path, copy_path, module, "ro") as conn:
        with_sql, from_sql, values = _differences(conn, table)
        keys = [f"COALESCE(g.{_q(k)}, n.{_q(k)}) AS k{i}" for i, k in enumerate(table.key)]
        first = _q(table.key[0])
        picked = ", ".join([
            f"CASE WHEN n.{first} IS NULL THEN 'back' WHEN g.{first} IS NULL THEN 'lost' ELSE 'changed' END AS kind",
            *keys,
            *(f"n.{_q(v)} AS live{i}, g.{_q(v)} AS copy{i}" for i, v in enumerate(values)),
        ])
        order = ", ".join(f"k{i}" for i in range(len(table.key)))
        # Class and title are looked up last, so only for the rows of this page
        rows = conn.execute(f"""{with_sql},
            page AS (SELECT {picked} {from_sql} ORDER BY {order} LIMIT {PAGE_SIZE + 1} OFFSET ?)
            SELECT page.*, {_class_sql(module, table)} AS class, {_title_sql(module, table)} AS title
            FROM page ORDER BY {order}""", (max(0, offset),))
        names = [column[0] for column in rows.description]
        found = [dict(zip(names, row)) for row in rows]

    return {
        "rows": [_describe(table, values, row) for row in found[:PAGE_SIZE]],
        "more": len(found) > PAGE_SIZE,
    }


def _lookup(table_name, id_column, value_sql, key_index):
    """Look a value up on the site, or in the backup if the entry is gone from the site."""
    select = f"SELECT {value_sql} FROM {{}}.{_q(table_name)} WHERE {_q(id_column)} = page.k{key_index}"
    return f"COALESCE(({select.format('main')}), ({select.format('bak')}))"


def _class_sql(module, table):
    if table.student is None:
        return "NULL"
    return _lookup(*module.students, "grade || '/' || grade_selector", table.key.index(table.student))


def _title_sql(module, table):
    if table.item is None:
        return "NULL"
    name, id_column, title = module.items
    return _lookup(name, id_column, _q(title), table.key.index(table.item))


def _describe(table, values, row):
    parts = []
    for i, key in enumerate(table.key):
        if key == table.student:
            parts.append(f"Student {row[f'k{i}']} ({row['class'] or '?'})")
        elif key == table.item:
            parts.append(f"{row[f'k{i}']} {row['title'] or '?'}")
        else:
            parts.append(f"{key} {row[f'k{i}']}")

    changes = []
    if row["kind"] == "changed":
        for i, column in enumerate(values):
            live, copy = row[f"live{i}"], row[f"copy{i}"]
            if live == copy:
                continue
            if column in _PERSONAL:
                changes.append(f"{column} changed")
            else:
                changes.append(f"{column}: {_show(live)} → {_show(copy)}")
    return {"kind": row["kind"], "entry": ", ".join(parts), "changes": changes}


def _show(value):
    return "(empty)" if value in (None, "") else str(value)


def restore_module(live_path, copy_path, module_key):
    """Replace the tables of one module with those from a backup: all of them or none."""
    module = _module(module_key)
    with _both(live_path, copy_path, module, "rw") as conn:
        if conn.execute("PRAGMA bak.integrity_check").fetchone()[0] != "ok":
            raise BackupError("This backup file is damaged.")
        for table in module.tables:
            name = _q(table.name)
            columns = ", ".join(_q(c) for c in _columns(conn, "main", table.name))
            conn.execute(f"DELETE FROM main.{name}")
            conn.execute(f"INSERT INTO main.{name} ({columns}) SELECT {columns} FROM bak.{name}")
