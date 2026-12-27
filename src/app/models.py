from werkzeug.security import generate_password_hash, check_password_hash

from . import db


# # ------------------------------------------------------
# TdW


class Presentation(db.Model):
    __tablename__ = "presentations"

    id = db.Column(db.Integer, primary_key=True)
    title = db.Column(db.String(120), nullable=False)
    presenter = db.Column(db.String(80), nullable=False)
    abstract = db.Column(db.String(250))
    grades = db.Column(
        db.String(20), nullable=False
    )  # Which grades the presentation is for


class Student(db.Model):
    __tablename__ = "students"

    id = db.Column(db.Integer, primary_key=True)
    last_name = db.Column(db.String(80), nullable=True)
    first_name = db.Column(db.String(80), nullable=True)
    grade = db.Column(db.Integer, nullable=False)
    grade_selector = db.Column(db.Integer, nullable=False)
    logincode = db.Column(db.String(20), nullable=False)


class Selection(db.Model):
    __tablename__ = "selections"

    id = db.Column(db.Integer, primary_key=True)
    student_id = db.Column(db.Integer, db.ForeignKey("students.id", name="fk_selection_student_id"), nullable=False)
    presentation_id = db.Column(db.Integer, db.ForeignKey("presentations.id", name="fk_selection_presentation_id"), nullable=False)


class BlockedPresentation(db.Model):
    __tablename__ = "blocked_presentations"

    id = db.Column(db.Integer, primary_key=True)
    student_id = db.Column(db.Integer, nullable=False)
    presentation_id = db.Column(db.Integer, nullable=False)



## # ------------------------------------------------------
# P-Modules

class PTStudent(db.Model):
    __tablename__ = "pt_students"  # Fixed: was __table__name

    id = db.Column(db.Integer, primary_key=True)
    first_name = db.Column(db.String(80), nullable=True)
    last_name = db.Column(db.String(80), nullable=True)
    email = db.Column(db.String(120), nullable=True, unique=True)
    password_hash = db.Column(db.String(128), nullable=False)
    grade = db.Column(db.Integer, nullable=False)
    grade_selector = db.Column(db.Integer, nullable=False)
    logincode = db.Column(db.String(20), nullable=False)
    gender = db.Column(db.String(20), nullable=False) # eather m for male or f for female

class PTPresentation(db.Model):
    __tablename__ = "pt_presentations"

    id = db.Column(db.Integer, primary_key=True)
    title = db.Column(db.String(120), nullable=False)
    presenter = db.Column(db.String(80), nullable=False)
    teacher = db.Column(db.String(80), nullable=True)
    description = db.Column(db.String(250), nullable=True)
    slot = db.Column(db.Integer, nullable=False)
    max_students = db.Column(db.Integer, nullable=False)
    column = db.Column(db.Integer, nullable=False)
    room = db.Column(db.String(20), nullable=False)
    gender = db.Column(db.String(20), nullable=False) # eather m for male, f for female or u for unisex
class PTSelection(db.Model):
    __tablename__ = "pt_selections"

    id = db.Column(db.Integer, primary_key=True)
    student_id = db.Column(db.Integer, db.ForeignKey('pt_students.id'), nullable=False)
    presentation_id = db.Column(db.Integer, db.ForeignKey('pt_presentations.id'), nullable=False)
    ranking = db.Column(db.Integer, nullable=True)  # Add ranking column for weighted selection
    # Relationships
    student = db.relationship("PTStudent", backref=db.backref("selections", lazy=True))
    presentation = db.relationship("PTPresentation", backref=db.backref("selections", lazy=True))

class PTAssignment(db.Model):
    __tablename__ = "pt_assignments"
    
    id = db.Column(db.Integer, primary_key=True)
    student_id = db.Column(db.Integer, db.ForeignKey('pt_students.id'), nullable=False)
    presentation_id = db.Column(db.Integer, db.ForeignKey('pt_presentations.id'), nullable=False)
    slot = db.Column(db.Integer, nullable=False)
    
    # Relationships
    student = db.relationship("PTStudent", backref=db.backref("assignments", lazy=True))
    presentation = db.relationship("PTPresentation", backref=db.backref("assignments", lazy=True))


# # ------------------------------------------------------
# SmS

class StudentSMS(db.Model):
    __tablename__ = "students_sms"

    Student_id = db.Column(db.Integer, primary_key=True)
    grade = db.Column(db.Integer, nullable=False)
    grade_selector = db.Column(db.Integer, nullable=False)
    logincode = db.Column(db.String(20), nullable=False)
    gender = db.Column(db.String(10), nullable=True)  # Made nullable
    
    #relationship for the Student_course table
    courses_in_Student_course = db.relationship(
        "Course", 
        secondary="student_course",  # Use the actual table name
        backref="students_in_Student_course"
    )

class Student_course(db.Model):
    __tablename__ = "student_course"

    Student_id = db.Column(db.Integer, db.ForeignKey("students_sms.Student_id", name="fk_student_course_student_id"), primary_key=True)
    Course_id = db.Column(db.Integer, db.ForeignKey("courses.course_id", name="fk_student_course_course_id"), primary_key=True)
    weight = db.Column(db.Integer, nullable=False)


class Course(db.Model):
    __tablename__ = "courses"

    course_id = db.Column(db.Integer, primary_key=True)
    course_title = db.Column(db.String, nullable=False)
    course_description = db.Column(db.String, nullable=False)
    course_hosts = db.Column(db.String, nullable=False)
    course_Overseers = db.Column(db.String, nullable=False)
    course_minimum_grade = db.Column(db.Integer, nullable=False)
    course_maximum_grade = db.Column(db.Integer, nullable=False)
    course_maximum_people = db.Column(db.Integer, nullable=False)
    course_availibility_slot_1 = db.Column(db.Boolean, nullable=False)
    course_availibility_slot_2 = db.Column(db.Boolean, nullable=False)


class SMSAssignment(db.Model):
    __tablename__ = "sms_assignment"

    id = db.Column(db.Integer, primary_key=True, autoincrement=True)
    student_id = db.Column(
        db.Integer,
        db.ForeignKey("students_sms.Student_id", name="fk_sms_assignment_student_id"),
        nullable=False,
    )
    course_id = db.Column(
        db.Integer,
        db.ForeignKey("courses.course_id", name="fk_sms_assignment_course_id"),
        nullable=False,
    )
    session = db.Column(db.Integer, nullable=False)  # 1 or 2
