from flask import Blueprint, render_template, request, redirect, session
from flask_sqlalchemy import SQLAlchemy
import json
import os
import secrets

from .models import Student, StudentSMS

auth = Blueprint("auth", __name__)
from . import db

_current_dir = os.path.dirname(os.path.abspath(__file__))
_module_status_path = os.path.join(_current_dir, "data", "module_status.json")


def logincode_exists(c):
    student_id = db.session.execute(
        db.select(Student.id).filter_by(logincode=c)
    ).one_or_none()
    if student_id == None:
        return False
    return str(student_id[0])


def sms_logincode_exists(c):
    student_id = db.session.execute(
        db.select(StudentSMS.Student_id).filter_by(logincode=c)
    ).one_or_none()
    if student_id == None:
        return False
    return str(student_id[0])


@auth.route("/login", methods=["GET", "POST"])
def login():
    session["logged_in"] = False
    # Load module status for both POST and GET requests
    with open(_module_status_path, "r") as f:
        module_status = json.load(f)
        tdw_module_status = module_status["modules"]["TdW"]
        sms_module_status = module_status["modules"]["SmS"]

    if request.method == "POST":
        if request.form.get("event") == "tdw" and tdw_module_status == "active":
            logincode = request.form.get("logincode")
            student_id = logincode_exists(logincode)
            print(student_id)
            if student_id:
                session["tdw_student_id"] = student_id
                session["logged_in"] = True
                return redirect("/tdw")
            else:
                return render_template(
                    "login.html",
                    tdw_module_status=tdw_module_status,
                    sms_module_status=sms_module_status,
                    error="Ungültiger Login-Code für TdW",
                )
        elif request.form.get("event") == "sms" and sms_module_status == "active":
            logincode = request.form.get("logincode")
            student_id = sms_logincode_exists(logincode)
            print(student_id)
            if student_id:
                session["sms_student_id"] = student_id
                session["logged_in"] = True
                return redirect("/sms")
            else:
                return render_template(
                    "login.html",
                    tdw_module_status=tdw_module_status,
                    sms_module_status=sms_module_status,
                    error="Ungültiger Login-Code für SmS",
                )
        else:
            return render_template(
                "login.html",
                tdw_module_status=tdw_module_status,
                sms_module_status=sms_module_status,
                error="Bitte wählen Sie ein aktives Modul",
            )
    else:
        return render_template(
            "login.html",
            tdw_module_status=tdw_module_status,
            sms_module_status=sms_module_status,
        )


def is_valid_admin(username, password):
    # The lists are matched by position: first username with first password, etc.
    # Blank entries never count, so unset variables can't let anyone in.
    if not username or not password:
        return False

    admin_usernames = os.getenv("ADMIN_USERNAMES", "").split(",")
    admin_passwords = os.getenv("ADMIN_PASSWORDS", "").split(",")

    return any(
        username == u.strip()
        and secrets.compare_digest(password.encode("utf-8"), p.strip().encode("utf-8"))
        for u, p in zip(admin_usernames, admin_passwords)
    )


@auth.route("/admin_login", methods=["GET", "POST"])
def adminLogin():
    if request.method == "POST":
        username = request.form.get("username")
        password = request.form.get("password")

        if is_valid_admin(username, password):
            session.permanent = True
            session["admin_logged_in"] = True
            next_page = request.args.get('next')
            if next_page:
                from urllib.parse import urlparse
                parsed = urlparse(next_page)
                path = parsed.path if parsed.scheme else next_page
                if path.startswith('/admin/'):
                    return redirect(path)
            return redirect("/admin/sms/panel")
        else:
            return render_template("admin/admin_login.html", error="Invalid credentials")

    return render_template("admin/admin_login.html")


# When the SmS module comes, we need a normal admin panel which links to the sms admin panel and the tdw admin panel
