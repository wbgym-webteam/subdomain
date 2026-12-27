from flask import Flask, render_template, request, redirect, url_for, Blueprint, session, flash
import sqlalchemy
from sqlalchemy import text
from .models import PTStudent, PTPresentation, PTSelection, PTAssignment
from .module_status import is_module_active

# Importing DB for sqlalchemy
from . import db
import json
# Blueprint
pt = Blueprint("pt", __name__)


def visible_courses(student_gender):
    """The courses a student may rank, by column. Presentations with the same title,
    description and gender are shown as one course."""
    presentations_by_column = {}
    db_presentations = db.session.execute(db.select(PTPresentation)).all()

    for presentation in db_presentations:
        pres = presentation[0]

        pres_gender = pres.gender.strip() if pres.gender else 'u'
        stud_gender = student_gender.strip() if student_gender else 'u'

        is_visible = False

        if pres_gender == 'u':
            is_visible = True

        elif pres_gender == stud_gender:
            is_visible = True

        elif pres_gender == 'f' and stud_gender == 'w':
            is_visible = True

        if not is_visible:
            continue

        column = pres.column
        if column not in presentations_by_column:
            presentations_by_column[column] = {}

        merge_key = f"{pres.title}|{pres.description}|{pres.gender}"

        if merge_key not in presentations_by_column[column]:
            presentations_by_column[column][merge_key] = {
                'id': f"merged_{hash(merge_key)}",
                'presentation_ids': [],
                'title': pres.title,
                'description': pres.description,
                'teacher': pres.teacher,
                'hosts': pres.presenter,
                'rooms': [pres.room],
                'gender': pres.gender
            }
        else:
            if pres.room not in presentations_by_column[column][merge_key]['rooms']:
                presentations_by_column[column][merge_key]['rooms'].append(pres.room)
        presentations_by_column[column][merge_key]['presentation_ids'].append(pres.id)

    for column in presentations_by_column:
        presentations_by_column[column] = list(presentations_by_column[column].values())
    return presentations_by_column


def read_rankings(form, courses_by_column):
    """The rank of every presentation, or None if the form breaks the rules of the page:
    every visible course has a rank, and each column uses the ranks 1, 2, 3, ... once."""
    try:
        rankings = {
            int(key.removeprefix("ranking_")): int(rank)
            for key, rank in form.items()
            if key.startswith("ranking_")
        }
    except ValueError:
        return None

    visible = set()
    for courses in courses_by_column.values():
        column_ranks = []
        for course in courses:
            visible.update(course["presentation_ids"])
            ranks = {rankings.get(presentation_id) for presentation_id in course["presentation_ids"]}
            if len(ranks) != 1 or None in ranks:
                return None
            column_ranks.append(ranks.pop())
        if sorted(column_ranks) != list(range(1, len(courses) + 1)):
            return None
    return rankings if set(rankings) == visible else None


# ---------------------------------------------------------------
# PT Routes
# ---------------------------------------------------------------
#
# This is the view that the logged in PT student will see


@pt.route("/", methods=["GET", "POST"])
def selection():
    # Checks if the user is logged in
    if session.get("logged_in", True) == True:
        if request.method == "POST":
            pass
        else:
            # Get the student id from the session storage
            student_id = session.get("pt_student_id")
            if student_id is None:
                return redirect("/login")
            student_id = str(student_id)

            
            with open("app/data/module_status.json", "r") as f:
                module_status = json.load(f)
                ms = module_status["modules"]["PT"]


            if ms == "inactive":
                assignments_query = db.session.execute(
                    text("""
                        SELECT p.title, p.presenter, p.slot, p.column, p.room, p.description
                        FROM pt_assignments a
                        JOIN pt_presentations p ON a.presentation_id = p.id
                        WHERE a.student_id = :student_id
                        ORDER BY p.slot
                    """),
                    {"student_id": student_id}
                ).all()

                db_current_student = db.session.execute(
                        db.select(
                            PTStudent.first_name, PTStudent.last_name, PTStudent.grade
                        ).filter_by(id=student_id)
                    ).one_or_none()
                
                full_name = "Student"
                if db_current_student:
                    current_student = dict(db_current_student._mapping)
                    full_name = (
                        f'{current_student["first_name"]} {current_student["last_name"]}'
                    )
            
            db_current_student = db.session.execute(
                db.select(
                    PTStudent.first_name, PTStudent.last_name, PTStudent.grade, PTStudent.gender
                ).filter_by(id=student_id)
            ).one_or_none()

            current_student = dict(db_current_student._mapping)
            full_name = (
                f'{current_student["first_name"]} {current_student["last_name"]}'
            )
            grade = current_student["grade"]

            student_gender = current_student["gender"]

            # Get the presentations organized by columns
            presentations_by_column = visible_courses(student_gender)

            # Get existing selections with rankings
            existing_selections = {}
            rows = db.session.execute(
                text("SELECT presentation_id, ranking FROM pt_selections WHERE student_id = :sid"),
                {"sid": student_id},
            ).all()
            
            for presentation_id, ranking in rows:
                for column_presentations in presentations_by_column.values():
                    for merged_course in column_presentations:
                        if presentation_id in merged_course['presentation_ids']:
                            existing_selections[merged_course['id']] = int(ranking or 0)
                            break

            return render_template(
                "pt/pt_selection.html",
                student=full_name,
                presentations_by_column=presentations_by_column,
                existing_selections=existing_selections,
            )
    else:
        return redirect("/login")


#
# This view will never be displayed, because the only accepted method is POST (not to confuse w/ the classic GET Method)
# But it does the magic behind the selection :o in the pt_selection_engine.py file


@pt.route("/submit_selection", methods=["POST"])
def submit_selection():
    if request.method == "POST":
        student = db.session.get(PTStudent, session.get("pt_student_id") or 0)
        if student is None:
            return redirect("/login")
        student_id = student.id

        if not is_module_active("PT"):
            flash("Die Auswahl ist geschlossen. Ihre Änderungen wurden nicht gespeichert.", "error")
            return redirect("/pt")

        # The page only sends valid rankings, but anyone can send a manipulated form.
        # So check the same rules here and change nothing if one is broken.
        rankings = read_rankings(request.form, visible_courses(student.gender))
        if rankings is None:
            flash("Ihre Auswahl war ungültig und wurde nicht gespeichert. Bitte ordnen Sie die Kurse erneut.", "error")
            return redirect("/pt")

        # Clear existing selections for this student. This is only committed together
        # with the new ones, so a backup can never catch a student without choices.
        db.session.execute(
            text("DELETE FROM pt_selections WHERE student_id = :student_id"),
            {"student_id": student_id},
        )

        for presentation_id, ranking in rankings.items():
            db.session.add(
                PTSelection(student_id=student_id, presentation_id=presentation_id, ranking=ranking)
            )

        db.session.commit()
        flash("Ihre Auswahl wurde erfolgreich gespeichert!", "success")

    return redirect("/pt")


@pt.route("/logout", methods=["POST"])
def logout():
    # Remove the user's session
    session.pop("pt_student_id", None)
    return redirect("/login")