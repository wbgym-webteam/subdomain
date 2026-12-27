# Imports

import os

from sqlalchemy.exc import DBAPIError
from sqlalchemy.sql import text

from openpyxl import load_workbook

import random as r
import string as s

from .models import StudentSMS, Course  # Removed Hosts

# CONSTANTS
CHARACTERS = s.ascii_letters + s.digits

_APP_DIR = os.path.dirname(os.path.abspath(__file__))
GERMAN_WORDS_PATH = os.path.join(_APP_DIR, "german_words.txt")

from . import db


# --------------------------------------------------
# Helper Functions


# Load German words from a separate file
def load_german_words():
    try:
        with open(GERMAN_WORDS_PATH, "r", encoding="utf-8") as file:
            words = [line.strip() for line in file if line.strip()]
            return words
    except FileNotFoundError:
        print(f"Error: german_words.txt not found at {GERMAN_WORDS_PATH}!")
        return ["defaultword"]  # Fallback in case file is missing
    

GERMAN_WORDS = load_german_words()



def is_empty(value):
    return value is None or str(value).strip() == ""


def whole_number(value):
    """The value as int (Excel may store 9 as 9.0 or as text), or None if it isn't one."""
    try:
        number = float(str(value))
    except ValueError:
        return None
    return int(number) if number.is_integer() else None


# These two don't save anything yet. FileHandler saves everything together at the end,
# so that an error can't leave half an import behind.


def create_student(student_id, grade, grade_selector, logincode):
    new_student = StudentSMS(
        Student_id=student_id,
        grade=grade,
        grade_selector=grade_selector,
        logincode=logincode
    )
    db.session.add(new_student)


def create_course(Course_id, Course_title, Course_description, Course_teacher, Course_min_grade, Course_max_grade, Course_max_people, Course_hosts, Course_slot_1, Course_slot_2):
    new_Course = Course(
        course_id = Course_id,
        course_title = Course_title,
        course_description = Course_description,
        course_Overseers = Course_teacher,
        course_minimum_grade = Course_min_grade,
        course_maximum_grade = Course_max_grade,
        course_maximum_people = Course_max_people,
        course_hosts = Course_hosts,
        course_availibility_slot_1 = Course_slot_1,
        course_availibility_slot_2 = Course_slot_2,
    )
    db.session.add(new_Course)


def generate_login_code(used_logincodes):
    # Select a random German word
    word = r.choice(GERMAN_WORDS)

    # Generate 5 random digits
    numbers = "".join(r.choices(s.digits, k=5))

    logincode = f"{word}{numbers}"

    # Ensure uniqueness
    if logincode in used_logincodes:
        return generate_login_code(used_logincodes)

    used_logincodes.add(logincode)
    return logincode


# ----------------------------------------------------------------------------
# This is the place where the magic happens ✨✨✨

def FileHandler(file_source):
    """Process an uploaded SMS workbook entirely in memory.

    `file_source` is anything openpyxl accepts: a Werkzeug FileStorage,
    a BytesIO, or any binary file-like object. The workbook is never
    written to disk — required for privacy of student data.

    Either the whole import is saved or, if this raises an error, nothing is changed.
    Returns the rows that could not be imported, for example ["Schüler Zeile 3"].
    """
    # Always start from a clean session state. When running under gunicorn,
    # the same worker process handles many requests in a row and the
    # SQLAlchemy session may carry stale objects from a prior upload — that
    # is what was preventing a second upload from replacing the data on
    # Docker (Flask's dev server creates a fresh request scope each time, so
    # the bug only showed up under gunicorn).
    db.session.rollback()
    db.session.expire_all()
    db.session.close()

    workbook = load_workbook(file_source, read_only=True, data_only=True)
    try:
        print("Loaded File...")

        if len(workbook.worksheets) < 2:
            raise ValueError("Die Datei braucht zwei Tabellenblätter: Schüler und Kurse.")

        # First only read and check the file, so that a wrong one can't delete anything
        students = {}
        courses = {}
        skipped = []

        # Get the Students
        sheet1 = workbook.worksheets[0]

        for row_index, row in enumerate(
            sheet1.iter_rows(min_row=2, values_only=True), start=2
        ):
            if all(is_empty(value) for value in row):
                continue
            row = row + (None,) * (6 - len(row))  # Missing columns count as empty

            student_id = whole_number(row[0])  # Column A (ID)
            # Skip name columns - row[1] and row[2]
            grade = whole_number(row[4])  # Column E (Grade)
            grade_selector = row[5]  # Column F (Grade Selector)

            if (
                student_id is None
                or grade is None
                or is_empty(grade_selector)
                or student_id in students
            ):
                skipped.append(f"Schüler Zeile {row_index}")
                continue

            students[student_id] = (student_id, grade, grade_selector)

        # Get the Courses
        Course_sheet = workbook.worksheets[1]

        for row_index, row in enumerate(
            Course_sheet.iter_rows(min_row=2, values_only=True), start=2
        ):
            if all(is_empty(value) for value in row):
                continue
            row = row + (None,) * (10 - len(row))  # Missing columns count as empty

            course_id = whole_number(row[0])
            course_title = row[1]
            course_discription = row[2]
            course_teacher = row[3]
            course_min_grade = whole_number(row[4])
            course_max_grade = whole_number(row[5])
            course_max_people = whole_number(row[6])
            course_hosts = row[7]
            course_slot_1 = bool(row[8])
            course_slot_2 = bool(row[9])

            if (
                course_id is None
                or is_empty(course_title)
                or is_empty(course_discription)
                or is_empty(course_teacher)
                or course_min_grade is None
                or course_max_grade is None
                or course_max_people is None
                or is_empty(course_hosts)
                or course_id in courses
            ):
                skipped.append(f"Kurse Zeile {row_index}")
                continue

            courses[course_id] = (course_id, course_title, course_discription, course_teacher, course_min_grade, course_max_grade, course_max_people, course_hosts, course_slot_1, course_slot_2)

        if not students:
            raise ValueError("Das erste Tabellenblatt enthält keine gültigen Schüler.")
        if not courses:
            raise ValueError("Das zweite Tabellenblatt enthält keine gültigen Kurse.")

        # Now replace the old data. There is only one commit, at the very end.
        db.session.execute(text("DELETE FROM sms_assignment"))
        db.session.execute(text("DELETE FROM student_course"))
        db.session.execute(text("DELETE FROM students_sms"))
        db.session.execute(text("DELETE FROM courses"))

        used_logincodes = set()
        for student in students.values():
            create_student(*student, generate_login_code(used_logincodes))
        for course in courses.values():
            create_course(*course)

        db.session.commit()
        print(f"Imported {len(students)} students and {len(courses)} courses, skipped {len(skipped)} rows")
        return skipped

    except DBAPIError as e:
        db.session.rollback()
        # Only the reason, because the full message contains the new login codes
        raise RuntimeError(f"Datenbankfehler: {e.orig}") from None
    except Exception as e:
        print(f"Critical error in FileHandler: {e}")
        db.session.rollback()
        raise
    finally:
        try:
            workbook.close()
        except Exception:
            pass


def FileHandlerNames(file_source):
    """Validate an uploaded names file in memory. Never written to disk."""
    try:
        workbook = load_workbook(file_source, read_only=True, data_only=True)
        try:
            print("Names file uploaded successfully...")
        finally:
            workbook.close()
        return True
    except Exception as e:
        print(f"Error processing names file: {e}")
        return False




