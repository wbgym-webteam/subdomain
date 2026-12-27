from flask import Blueprint, render_template, request, redirect, url_for, session, flash

# TODO: Import the models from the models.py file
from .models import StudentSMS, Course, Student_course
from .module_status import is_module_active

from . import db

sms = Blueprint("sms", __name__)

# The page has the same limit in templates/sms/sms_selection.html
WISHES = 6

NOT_SAVED = "Ihre Auswahl konnte nicht gespeichert werden. Bitte versuchen Sie es erneut."


def visible_courses(grade):
    """The courses a student may choose: the ones for their grade."""
    return [
        course
        for course in db.session.scalars(db.select(Course))
        if (course.course_minimum_grade or 1) <= grade <= (course.course_maximum_grade or 13)
    ]


def read_wishes(form, courses):
    """The wishes as {course id: priority}, or None if the page can't have sent them.

    Every priority from 1 to 6 has to be there exactly once. A 0 would even be a
    guaranteed place for the selection engine.
    """
    course_ids = {f"wish_{course.course_id}": course.course_id for course in courses}
    sent = {key: value for key, value in form.items() if key.startswith("wish_") and value}
    if not sent.keys() <= course_ids.keys():
        return None
    if sorted(sent.values()) != [str(n) for n in range(1, WISHES + 1)]:
        return None
    return {course_ids[key]: int(value) for key, value in sent.items()}


# ---------------------------------------------------------------
# SMS Routes
# ---------------------------------------------------------------
#
# This is the view that the logged in student will see


@sms.route("/", methods=["GET", "POST"])
def selection():
    # Checks if the user is logged in
    if session.get("logged_in", True) == True:
        if request.method == "POST":
            pass  # idk you can delete this but be careful pls :D
        else:
            # Get the student id from the session storage
            student_id = session.get("sms_student_id")
            if student_id is None:
                return redirect("/login")
            student_id = str(student_id)

            # DB Query to get the student's grade (no names stored)
            try:
                db_current_student = db.session.execute(
                    db.select(
                        StudentSMS.grade
                    ).filter_by(Student_id=student_id)
                ).one_or_none()

                if db_current_student is None:
                    print(f"No student found with ID: {student_id}")
                    return redirect("/login")

                # It creates a dictionary from the query result to access the values by key
                current_student = dict(db_current_student._mapping)

                # Use student ID as display name since no names are stored
                full_name = f"Student {student_id}"

                # The grade is relevant for the options that will be displayed
                grade = current_student["grade"]
            except Exception as e:
                print(f"Error fetching student data: {e}")
                return redirect("/login")

            # Get the courses - create list of dictionaries for template
            courses_list = []

            try:
                for course_obj in visible_courses(grade):
                    # Create course dictionary matching template expectations
                    courses_list.append({
                        'id': course_obj.course_id,
                        'name': course_obj.course_title or 'Unnamed Course',
                        'hosts': course_obj.course_hosts or 'TBD',
                        'teacher': course_obj.course_Overseers or 'TBD',
                        'available_spots': course_obj.course_maximum_people or 0,
                        'description': course_obj.course_description or 'No description available'
                    })
            except Exception as e:
                print(f"Error fetching courses: {e}")
                courses_list = []

            # Get the ALREADY chosen courses with priorities - use correct table name
            chosen_courses = {}
            try:
                # Use ORM query instead of raw SQL
                results = db.session.execute(
                    db.select(Student_course.Course_id, Student_course.weight)
                    .filter_by(Student_id=int(student_id))
                ).all()

                if results:
                    for result in results:
                        chosen_courses[str(result[0])] = result[1]
                        print(f"Found existing selection: Course {result[0]}, Priority {result[1]}")
            except Exception as e:
                print(f"Error fetching existing selections: {e}")
                chosen_courses = {}

            # When rendering the template, pass courses as list for the template
            return render_template(
                "sms/sms_selection.html",
                student=full_name,
                courses=courses_list,
                chosen_courses=chosen_courses,
            )
    else:
        return redirect("/login")


#
# This view will never be displayed, because the only accepted method is POST (not to confuse w/ the classic GET Method)
# But it does the magic behind the selection :o


@sms.route("/submit_selection", methods=["POST"])
def submit_selection():
    try:
        student = db.session.get(StudentSMS, session.get("sms_student_id") or 0)
        if student is None:
            return redirect("/login")
        student_id = student.Student_id

        if not is_module_active("SmS"):
            flash("Die Auswahl ist geschlossen. Ihre Änderungen wurden nicht gespeichert.", "error")
            return redirect("/login")

        # The page only offers allowed courses, but anyone can send a manipulated
        # form. So check the same rules here and change nothing if one is broken.
        wish_selections = read_wishes(request.form, visible_courses(student.grade))
        if wish_selections is None:
            flash("Ihre Auswahl war ungültig und wurde nicht gespeichert. Bitte melden Sie sich an und wählen Sie erneut.", "error")
            return redirect("/login")

        try:
            # Clear existing selections for this student - use correct table name
            db.session.execute(
                db.delete(Student_course).filter_by(Student_id=student_id)
            )

            # Insert new wish-based selections using ORM
            for course_id, priority in wish_selections.items():
                new_selection = Student_course(
                    Student_id=student_id,
                    Course_id=course_id,
                    weight=priority
                )
                db.session.add(new_selection)

            db.session.commit()
            print(f"Successfully saved {len(wish_selections)} selections for student {student_id}")

        except Exception as e:
            print(f"Error saving selections: {e}")
            db.session.rollback()
            flash(NOT_SAVED, "error")
            return redirect(url_for('sms.selection'))

        return redirect(url_for('sms.selection', success='true'))

    except Exception as e:
        print(f"Unexpected error: {e}")
        flash(NOT_SAVED, "error")
        return redirect("/login")


@sms.route("/logout")
def logout():
    # Remove the user's session
    session.pop("sms_student_id", None)
    session.pop("logged_in", None)
    return redirect("/login")
