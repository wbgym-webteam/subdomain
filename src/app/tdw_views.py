# subdomain\src\app\tdw_views.py
# Module Import
from flask import Flask, render_template, request, redirect, url_for, Blueprint, session, flash
import sqlalchemy
from sqlalchemy import text
from .models import Student, Presentation, Selection, BlockedPresentation
from .module_status import is_module_active

# Importing DB for sqlalchemy
from . import db

# Blueprint
tdw = Blueprint("tdw", __name__)

# The page has the same limit in templates/tdw/tdw_selection.html
MAX_CHOICES = 7


def visible_presentations(student_id, grade):
    """The presentations a student may choose: for their grade and not blocked for them."""
    blocked = set(
        db.session.scalars(
            db.select(BlockedPresentation.presentation_id).filter_by(student_id=student_id)
        )
    )
    return [
        presentation
        for presentation in db.session.scalars(db.select(Presentation))
        if str(grade) in presentation.grades and presentation.id not in blocked
    ]


# ---------------------------------------------------------------
# TDW Routes
# ---------------------------------------------------------------
#
# This is the view that the logged in student will see


@tdw.route("/", methods=["GET", "POST"])
def selection():
    # Checks if the user is logged in
    if session.get("logged_in", True) == True:
        if request.method == "POST":
            pass  # idk you can delete this but be careful pls :D
        else:
            # Get the student id from the session storage
            student_id = session.get("tdw_student_id")
            if student_id is None:
                return redirect("/login")
            student_id = str(student_id)

            # DB Query to get the student's name and grade
            db_current_student = db.session.execute(
                db.select(
                    Student.first_name, Student.last_name, Student.grade
                ).filter_by(id=student_id)
            ).one_or_none()

            # It creates a dictoionary from the query result to access the values by key
            current_student = dict(db_current_student._mapping)

            # Extraction of the student's name for display on the template
            full_name = (
                f'{current_student["first_name"]} {current_student["last_name"]}'
            )

            # The grade is relevant for the options that will be displayed
            grade = current_student["grade"]

            # Get the presentations
            #
            # So the dictionary will be having the presentation_id as the key and the value will be a list of the presentation's title, presenter and abstract
            presentations_dict = dict()
            presentations_list = list()

            for presentation in visible_presentations(student_id, grade):
                presentations_list.append(str(presentation.title))
                presentations_list.append(str(presentation.presenter))
                presentations_list.append(str(presentation.abstract))
                # Here it enters the presentation (list) into the dictionary
                presentations_dict[str(presentation.id)] = presentations_list
                # Now it clears up the list for the next presentation
                presentations_list = list()

            # Get the ALREADY chosen presentations
            chosen_presentations = list()
            results = db.session.execute(
                text(
                    f"SELECT presentation_id FROM selections WHERE student_id = {student_id}"
                )
            ).all()

            if results is None:
                chosen_presentations = []
            else:
                for result in results:
                    chosen_presentations.append(str(result[0]))

            # When rendering the template, the student's name, the presentations and the already chosen presentations are passed as arguments, so they will be displayed on the site
            return render_template(
                "tdw/tdw_selection.html",
                student=full_name,
                presentations=presentations_dict,
                chosen_presentations=chosen_presentations,
            )
    else:
        return redirect("/login")


#
# This view will never be displayed, because the only accepted method is POST (not to confuse w/ the classic GET Method)
# But it does the magic behind the selection :o


@tdw.route("/submit_selection", methods=["POST"])
def submit_selection():
    if request.method == "POST":
        # Check if the user is logged in and has a valid session
        student = db.session.get(Student, session.get("tdw_student_id") or 0)
        if student is None:
            return redirect("/login")
        student_id = student.id

        if not is_module_active("TdW"):
            flash("Die Auswahl ist geschlossen. Ihre Änderungen wurden nicht gespeichert.", "error")
            return redirect("/login")

        # The page only offers allowed presentations, but anyone can send a manipulated
        # form. So check the same rules here and change nothing if one is broken.
        options = set(request.form.getlist("options"))
        allowed = {str(p.id) for p in visible_presentations(student_id, student.grade)}
        if not options <= allowed or len(options) > MAX_CHOICES:
            flash("Ihre Auswahl war ungültig und wurde nicht gespeichert. Bitte melden Sie sich an und wählen Sie erneut.", "error")
            return redirect("/login")
        chosen = {int(option) for option in options}

        already_saved = set(
            db.session.scalars(
                db.select(Selection.presentation_id).filter_by(student_id=student_id)
            )
        )

        # Insert new Presentation Selections
        for presentation_id in sorted(chosen - already_saved):
            db.session.add(Selection(student_id=student_id, presentation_id=presentation_id))

        # Remove the ones that are not chosen anymore
        db.session.execute(
            db.delete(Selection).where(
                Selection.student_id == student_id,
                Selection.presentation_id.not_in(chosen),
            )
        )

        # One commit for everything, so a backup can never catch half a selection
        db.session.commit()
    return redirect("/tdw")


@tdw.route("/logout", methods=["POST"])
def logout():
    # Remove the user's session
    session.pop("tdw_student_id", None)
    return redirect("/login")
