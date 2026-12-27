from flask import Blueprint, redirect

views = Blueprint("views", __name__, static_folder="static")


@views.route("/")
def hello_world():
    return redirect("/login")
