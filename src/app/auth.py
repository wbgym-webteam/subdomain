#subdomain\src\app\auth.py
from flask import Blueprint, render_template, request, redirect, session, flash, url_for
from flask_sqlalchemy import SQLAlchemy
import json
import os
import secrets

from .models import Student, PTStudent

auth = Blueprint("auth", __name__)
from . import db


def logincode_exists(c):
    student_id = db.session.execute(
        db.select(Student.id).filter_by(logincode=c)
    ).one_or_none()
    if student_id == None:
        return False
    return str(student_id[0])


def pt_logincode_exists(c):
    student_id = db.session.execute(
        db.select(PTStudent.id).filter_by(logincode=c)
    ).one_or_none()
    if student_id == None:
        return False
    return str(student_id[0])


# Get the directory where auth.py is located
_current_dir = os.path.dirname(os.path.abspath(__file__))


@auth.route("/login", methods=["GET", "POST"])
def login():
    session["logged_in"] = False

    # --- FIX: Load module status at the top ---
    # This makes it available for both GET and POST
    module_status_path = os.path.join(_current_dir, "data", "module_status.json")
    try:
        with open(module_status_path, "r") as f:
            module_status = json.load(f)
    except FileNotFoundError:
        # Default status if file doesn't exist
        module_status = {"modules": {"TdW": "inactive", "SmS": "inactive", "PT": "inactive"}}

    if request.method == "POST":
        print(f"Form data: {request.form}")      # Debug print
        print(f"Module status: {module_status}") # Debug print

        if (
            request.form.get("event") == "tdw"
            and module_status["modules"]["TdW"] == "active"
        ):
            logincode = request.form.get("logincode")
            student_id = logincode_exists(logincode)
            print(f"TdW login attempt - student_id: {student_id}")
            if student_id:
                session["tdw_student_id"] = student_id
                session["logged_in"] = True
                return redirect("/tdw")
            else:
                flash("Falscher Login-Code")
                return redirect(url_for("auth.login"))
        elif (
            request.form.get("event") == "pt"
            and module_status["modules"].get("PT", "inactive") == "active"  # Use .get() with default
        ):
            logincode = request.form.get("logincode")
            student_id = pt_logincode_exists(logincode)
            print(f"PT login attempt - logincode: {logincode}, student_id: {student_id}")
            if student_id:
                session["pt_student_id"] = student_id
                session["logged_in"] = True
                print(f"PT login successful, redirecting to /pt")
                return redirect("/pt")
            else:
                flash("Falscher Login-Code")
                return redirect(url_for("auth.login"))
        elif (
            request.form.get("event") == "sms"
            and module_status["modules"]["SmS"] == "active"
        ):
            pass
        else:
            print(f"No matching event or module inactive")
            return render_template(
                "login.html", 
                status=module_status["modules"], 
                error="Falscher Login-Code"
            )
    else:
        # --- FIX: Pass status on initial page load (GET request) ---
        return render_template("login.html", status=module_status["modules"])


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
            session.permanent = True  # Make session permanent
            session["admin_logged_in"] = True
            return redirect("/admin/pt/panel")

    return render_template("admin/admin_login.html")
